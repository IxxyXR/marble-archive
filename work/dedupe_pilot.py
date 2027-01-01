"""Read-only Marble thumbnail similarity pilot. Results are review candidates."""

import argparse
import base64
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
import csv
from html import escape
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import time

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw, ImageOps
from scipy.fft import dctn


@dataclass(frozen=True)
class World:
    id: str
    path: str
    sha: str
    full_bytes: int | None
    full_url: bool
    low_bytes: int | None
    prompt_type: str = ""


def connect(path):
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)


def sample(archive, size, seed):
    with closing(connect(archive / "downloads.sqlite")) as db:
        db.create_function("sample_rank", 1, lambda world_id: sqlite_sample_key(world_id, seed))
        rows = db.execute("""
            with selected as materialized (
                select id, path, sha256 from thumbs where path is not null
                order by sample_rank(id), id limit ?
            )
            select t.id, t.path, t.sha256,
                   case when d.path is not null then d.bytes end,
                   coalesce(w.full_res != '', 0),
                   case when s.path is not null then s.bytes end
            from selected t
            left join downloads d on d.id = t.id
            left join world_details w on w.id = t.id
            left join splats_100k s on s.id = t.id
        """, (size,)).fetchall()

    with closing(connect(archive / "recent.db")) as db:
        types = {}
        for offset in range(0, len(rows), 500):
            ids = [row[0] for row in rows[offset:offset + 500]]
            placeholders = ",".join("?" for _ in ids)
            types.update(db.execute(
                f"select id, json_extract(record, '$.prompt_type') from worlds where id in ({placeholders})",
                ids,
            ))
    return [World(*row, types.get(row[0]) or "") for row in rows]


def sqlite_sample_key(world_id, seed):
    # Integer mixing gives a repeatable sample independent of creation order.
    value = (int(world_id[:8], 16) ^ seed) & 0xFFFFFFFF
    value = ((value ^ (value >> 16)) * 0x7FEB352D) & 0xFFFFFFFF
    value = ((value ^ (value >> 15)) * 0x846CA68B) & 0xFFFFFFFF
    return value ^ (value >> 16)


def read_thumbnail(path):
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        gray = image.convert("L").resize((32, 32), Image.Resampling.LANCZOS)
        coeff = dctn(np.asarray(gray, dtype=np.float32), norm="ortho")[:8, :8].ravel()[1:]
        phash = int.from_bytes(np.packbits(coeff > np.median(coeff)).tobytes())
        pixels = np.asarray(image.resize((224, 224), Image.Resampling.BICUBIC), dtype=np.float32)
        pixels = ((pixels / 255 - MEAN) / STD).transpose(2, 0, 1)
        return phash, pixels


def thumbnail(world):
    try:
        return world, *read_thumbnail(world.path)
    except OSError:
        return world, None, None


MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def encode(worlds, model, output, batch_size, reuse=None):
    options = ort.SessionOptions()
    options.intra_op_num_threads = 6
    session = ort.InferenceSession(str(model), sess_options=options, providers=["CPUExecutionProvider"])
    seen, hashes, vectors, missing = [], [], [], []
    cached = {}
    if reuse:
        with np.load(reuse, allow_pickle=False) as data:
            cached = dict(zip(data['ids'], zip(data['phashes'], data['embeddings']), strict=True))
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=8) as pool:
        for offset in range(0, len(worlds), batch_size):
            group = worlds[offset:offset + batch_size]
            batch = []
            decoded = iter(pool.map(thumbnail, (world for world in group if world.id not in cached)))
            entries = []
            for world in group:
                previous = cached.get(world.id)
                if previous is not None:
                    phash, vector = previous
                    entries.append((world, phash, vector))
                else:
                    _, phash, pixels = next(decoded)
                    if pixels is None:
                        missing.append(world.id)
                        continue
                    entries.append((world, phash, None))
                    batch.append(pixels)
            fresh = iter(())
            if batch:
                tokens = session.run(None, {"pixel_values": np.stack(batch)})[0][:, 0, :]
                fresh = iter(tokens / np.linalg.norm(tokens, axis=1, keepdims=True))
            for world, phash, vector in entries:
                seen.append(world)
                hashes.append(int(phash))
                vectors.append(next(fresh) if vector is None else vector)
            if (offset // batch_size + 1) % 25 == 0 or offset + batch_size >= len(worlds):
                print(f"Embedded {len(seen):,} thumbnails in {time.monotonic() - start:.0f}s; "
                      f"{len(missing)} unreadable", flush=True)
    if not vectors:
        raise SystemExit("No sampled thumbnails could be read. Check the archive drives.")
    features = np.stack(vectors)
    np.savez(output / "embeddings.npz", ids=[world.id for world in seen],
             embeddings=features, phashes=np.array(hashes, dtype=np.uint64), missing=missing)
    return seen, hashes, features


def find_neighbours(features, hashes, cutoff, hash_limit):
    """Keep strong candidates and each thumbnail's nearest neighbour."""
    size = len(features)
    nearest = np.empty(size, dtype=np.intp)
    scores = np.empty(size, dtype=np.float32)
    neighbours = []
    hashes = np.asarray(hashes, dtype=np.uint64)
    for offset in range(0, size, 256):
        block = features[offset:offset + 256] @ features.T
        indices = np.arange(len(block))
        block[indices, indices + offset] = -np.inf
        best = block.argmax(axis=1)
        nearest[offset:offset + len(block)] = best
        scores[offset:offset + len(block)] = block[indices, best]
        for i, row in enumerate(block, offset):
            candidates = np.flatnonzero(row >= cutoff)
            distances = np.bitwise_count(hashes[i] ^ hashes[candidates])
            neighbours.append([
                (int(j), float(row[j]), int(distance))
                for j, distance in zip(candidates, distances, strict=True)
                if distance <= hash_limit
            ])
    return neighbours, nearest, scores


def candidate_groups(worlds, hashes, neighbours, cutoff, hash_limit):
    # A world can only join by matching its representative directly.
    remaining = np.ones(len(worlds), dtype=bool)
    identical = defaultdict(list)
    for i, world in enumerate(worlds):
        if world.sha:
            identical[world.sha].append(i)
    order = sorted(range(len(worlds)), key=lambda i: (
        worlds[i].full_bytes is None, not worlds[i].full_url, worlds[i].id
    ))
    groups = []
    for rep in order:
        if not remaining[rep]:
            continue
        remaining[rep] = False
        matches = {
            i: (distance, False)
            for i, score, distance in neighbours[rep]
            if remaining[i] and score >= cutoff and distance <= hash_limit
        }
        for i in identical.get(worlds[rep].sha, ()):
            if remaining[i]:
                matches[i] = ((hashes[rep] ^ hashes[i]).bit_count(), True)
        if matches:
            members = [(i, *matches[i]) for i in sorted(matches)]
            remaining[list(matches)] = False
            groups.append((rep, members))
    return groups


def write_review(output, worlds, hashes, similarity, review_rows):
    def image_card(world):
        try:
            with Image.open(world.path) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
                image.thumbnail((420, 260))
                buffer = BytesIO()
                image.save(buffer, format="JPEG", quality=82)
                data = base64.b64encode(buffer.getvalue()).decode("ascii")
            preview = f'<img src="data:image/jpeg;base64,{data}" alt="">'
        except OSError:
            preview = "<p>Thumbnail unavailable</p>"
        state = "Full resolution saved" if world.full_bytes else "Full resolution pending"
        return f"<div>{preview}<br>{state} · {escape(world.prompt_type)}<br><code>{world.id}</code></div>"

    cards = []
    for label, rep, member in review_rows:
        score = similarity(rep, member)
        distance = (hashes[rep] ^ hashes[member]).bit_count()
        cards.append(f"<section><h2>{label} · cosine {score:.3f} · hash distance {distance}</h2>"
                     f"<div class='pair'>{image_card(worlds[rep])}{image_card(worlds[member])}</div></section>")
    (output / "review.html").write_text(
        "<!doctype html><meta charset='utf-8'><title>Marble near-duplicate pilot</title>"
        "<style>body{font:16px system-ui;margin:32px auto;max-width:900px;background:#141719;color:#eee}"
        "h2{font-size:16px}.pair{display:grid;grid-template-columns:1fr 1fr;gap:16px}"
        "img{max-width:100%;vertical-align:bottom}section{padding:16px 0;border-top:1px solid #555}</style>"
        "<h1>Marble near-duplicate pilot</h1><p>Each pair shows the representative on the left. "
        "Thumbnails can match even when the 3D scenes differ.</p>" + "".join(cards),
        encoding="utf-8",
    )

    for offset in range(0, len(review_rows), 8):
        grid = Image.new("RGB", (940, 146 * min(8, len(review_rows) - offset)), "#141719")
        draw = ImageDraw.Draw(grid)
        for row, (label, rep, member) in enumerate(review_rows[offset:offset + 8]):
            index = offset + row + 1
            score = similarity(rep, member)
            distance = (hashes[rep] ^ hashes[member]).bit_count()
            draw.text((5, 146 * row + 4), f"{index}. {label}  {score:.3f} / {distance}", fill="white")
            for x, world in ((241, worlds[rep]), (583, worlds[member])):
                try:
                    with Image.open(world.path) as source:
                        image = ImageOps.exif_transpose(source).convert("RGB")
                        image.thumbnail((330, 140))
                        grid.paste(image, (x, row * 146))
                except OSError:
                    pass
        grid.save(output / f"review-{offset // 8 + 1}.jpg", quality=87)


def write_calibration(output, worlds, hashes, neighbours, similarity):
    """Include saved worlds in the calibration, independently of keeper ranking."""
    identical = defaultdict(list)
    for i, world in enumerate(worlds):
        if world.sha:
            identical[world.sha].append(i)
    with (output / "calibration-pairs.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("representative", "candidate", "cosine", "hash_distance",
                         "same_thumbnail_sha256", "representative_full_res_saved",
                         "both_100k_saved", "candidate_full_res_saved"))
        for i, nearby in enumerate(neighbours):
            pairs = {j: (score, distance) for j, score, distance in nearby if j > i}
            for j in identical.get(worlds[i].sha, ()):
                if j > i and j not in pairs:
                    pairs[j] = (similarity(i, j), (hashes[i] ^ hashes[j]).bit_count())
            for j, (score, distance) in pairs.items():
                first, second = worlds[i], worlds[j]
                writer.writerow((first.id, second.id, f"{score:.6f}", distance,
                                 bool(first.sha and first.sha == second.sha),
                                 bool(first.full_bytes), bool(first.low_bytes and second.low_bytes),
                                 bool(second.full_bytes)))


def analyse(worlds, hashes, features, output, seed):
    gates = ((0.97, 6), (0.94, 10), (0.90, 14))
    print(f"Scoring {len(worlds):,} thumbnails in blocks", flush=True)
    neighbours, nearest, scores = find_neighbours(features, hashes, *gates[-1])

    def similarity(i, j):
        return float(features[i] @ features[j])

    write_calibration(output, worlds, hashes, neighbours, similarity)
    typical_bytes = int(np.median([w.full_bytes for w in worlds if w.full_bytes])) if any(
        w.full_bytes for w in worlds
    ) else None
    stats = {"sample": len(worlds), "full_res_pending": sum(
        w.full_bytes is None and w.full_url for w in worlds
    ), "sample_median_full_res_bytes": typical_bytes, "thresholds": []}
    review = []
    for cutoff, hash_limit in gates:
        groups = candidate_groups(worlds, hashes, neighbours, cutoff, hash_limit)
        deferred = [(rep, i, distance, exact)
                    for rep, members in groups for i, distance, exact in members
                    if worlds[i].full_bytes is None and worlds[i].full_url]
        stats["thresholds"].append({
            "cosine": cutoff, "hash_limit": hash_limit, "groups": len(groups),
            "deferred": len(deferred), "of_which_exact_thumbnail": sum(row[3] for row in deferred),
            "of_which_both_100k_saved": sum(
                bool(worlds[rep].low_bytes and worlds[i].low_bytes) for rep, i, _, _ in deferred
            ),
            "estimated_bytes": typical_bytes * len(deferred) if typical_bytes else None,
        })
        if cutoff == 0.90:
            with (output / "candidates.csv").open("w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow(("representative", "candidate", "cosine", "hash_distance",
                                 "same_thumbnail_sha256", "representative_full_res_saved", "both_100k_saved"))
                for rep, i, distance, exact in deferred:
                    writer.writerow((worlds[rep].id, worlds[i].id, f"{similarity(rep,i):.6f}", distance,
                                     exact, bool(worlds[rep].full_bytes),
                                     bool(worlds[rep].low_bytes and worlds[i].low_bytes)))
        pool = [(rep, i) for rep, members in groups for i, _, _ in members]
        pending = [(rep, int(i)) for rep, i, _, _ in deferred]
        choices = pending or pool
        seen_pairs = {tuple(sorted((rep, i))) for _, rep, i in review}
        choices = [pair for pair in choices if tuple(sorted(pair)) not in seen_pairs]
        rng = np.random.default_rng(seed)
        for position in rng.choice(len(choices), min(6, len(choices)), replace=False):
            review.append((f"Gate {cutoff:.2f} / {hash_limit}", *choices[position]))

    pending_neighbours = {(min(i, int(j)), max(i, int(j))) for i, j in enumerate(nearest)
                          if worlds[i].full_bytes is None and worlds[i].full_url
                          and worlds[i].sha != worlds[j].sha}
    pending_neighbours = sorted(pending_neighbours, key=lambda pair: (-similarity(*pair), pair))
    seen_pairs = {tuple(sorted((rep, i))) for _, rep, i in review}
    model_only = [pair for pair in pending_neighbours if pair not in seen_pairs
                  and (hashes[pair[0]] ^ hashes[pair[1]]).bit_count() > 14]
    review.extend(("Model only", *pair) for pair in model_only[:8])
    stats["median_pending_nearest_cosine"] = float(np.median([
        scores[i] for i, world in enumerate(worlds) if world.full_bytes is None and world.full_url
    ])) if stats["full_res_pending"] else None
    write_review(output, worlds, hashes, similarity, review)
    (output / "summary.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print(json.dumps(stats), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=Path("E:/MarbleArchive"))
    parser.add_argument("--model", type=Path, default=Path("work/dedupe-env/model_quantized.onnx"))
    parser.add_argument("--output", type=Path, default=Path("outputs/dedupe-pilot"))
    parser.add_argument("--sample", type=int, default=5000)
    parser.add_argument("--reuse", type=Path, help="Reuse embeddings from the same archive and model")
    parser.add_argument("--analyse-only", type=Path, help="Analyse saved embeddings without reading additional thumbnails")
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--seed", type=int, default=11386)
    args = parser.parse_args()
    if not 2 <= args.sample <= 50000 or args.batch < 1:
        parser.error("use a pilot sample between 2 and 50000 and a positive batch size")
    args.output.mkdir(parents=True, exist_ok=True)
    worlds = sample(args.archive, args.sample, args.seed)
    print(f"Sampled {len(worlds):,} indexed thumbnails", flush=True)
    if args.analyse_only:
        by_id = {world.id: world for world in worlds}
        with np.load(args.analyse_only, allow_pickle=False) as data:
            worlds = [by_id[uid] for uid in data["ids"]]
            hashes = [int(value) for value in data["phashes"]]
            features = data["embeddings"]
    else:
        worlds, hashes, features = encode(worlds, args.model, args.output, args.batch, args.reuse)
    if len(worlds) < 2:
        parser.error("fewer than two sampled thumbnails could be read")
    analyse(worlds, hashes, features, args.output, args.seed)


if __name__ == "__main__":
    main()
