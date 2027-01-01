"""Dry-run preservation ranking. Read the archive, write reports and caches."""

import argparse
import base64
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import csv
from dataclasses import dataclass
from html import escape
from io import BytesIO
import json
from pathlib import Path
import re
import time

import faiss
import numpy as np
from PIL import Image, ImageFilter, ImageOps

from dedupe_catalogue import Entry, INDEXED, connect, exclusive_run, mapped_array, write_json


NEIGHBOURS = 48
DUPLICATE_COSINE, DUPLICATE_HASH_DISTANCE = 0.94, 10


@dataclass(frozen=True)
class Metadata:
    title: str
    creator: str
    model: str
    kind: str
    saved_bytes: int
    points: int
    has_100k: bool


def progress(output, phase, **figures):
    data = {"phase": phase, "updated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **figures}
    write_json(output / "status.json", data)
    print(json.dumps(data), flush=True)


def load_index(directory):
    status = json.loads((directory / "status.json").read_text(encoding="utf-8"))
    if status["phase"] != "complete":
        raise SystemExit("Complete the full thumbnail index before running triage.")
    with closing(connect(directory / "manifest.sqlite")) as db:
        entries = [Entry(*row) for row in db.execute("select * from thumbnails order by rank")]
    state = np.load(directory / "state.npy", mmap_mode="r")
    features = np.load(directory / "embeddings.npy", mmap_mode="r")
    hashes = np.load(directory / "phashes.npy", mmap_mode="r")
    used = np.flatnonzero(state == INDEXED)
    if len(used) <= NEIGHBOURS:
        raise SystemExit("The index contains too few readable thumbnails for this trial.")
    return [entries[i] for i in used], np.ascontiguousarray(features[used]), hashes[used]


def catalogue_metadata(archive):
    with closing(connect(archive / "downloads.sqlite")) as db:
        saved = {uid: (size or 0, points or 0) for uid, size, points in db.execute(
            "select id,bytes,points from downloads where path is not null"
        )}
        low = {uid for uid, in db.execute("select id from splats_100k where path is not null")}
    metadata = {}
    with closing(connect(archive / "recent.db")) as db:
        cursor = 0
        while True:
            records = db.execute("""
                select rowid,id,
                    json_extract(record,'$.title'),
                    json_extract(record,'$.creator'),
                    json_extract(record,'$.model'),
                    json_extract(record,'$.prompt_type')
                from worlds where rowid>? order by rowid limit 512
            """, (cursor,)).fetchall()
            if not records:
                break
            for cursor, uid, title, creator, model, kind in records:
                metadata[uid] = Metadata(title or "", creator or "", model or "", kind or "",
                                         *saved.get(uid, (0, 0)), uid in low)
    return metadata


def validate_retrieval(index, vectors, batch, output):
    sample = np.random.default_rng(219).choice(len(vectors), min(256, len(vectors)), replace=False)
    _, found = index.search(vectors[sample], NEIGHBOURS + 1)
    exact = faiss.IndexFlatIP(vectors.shape[1])
    exact.add(vectors)
    reference_scores, reference = exact.search(vectors[sample], NEIGHBOURS + 1)
    true_matches = recovered = close_total = close_recovered = 0
    for own, observed, expected, magnitudes in zip(sample, found, reference, reference_scores, strict=True):
        expected_set = set(expected) - {own}
        close = {j for j, score in zip(expected, magnitudes, strict=True) if j != own and score >= DUPLICATE_COSINE}
        observed_set = set(observed) - {own, -1}
        true_matches += len(expected_set)
        recovered += len(expected_set & observed_set)
        close_total += len(close)
        close_recovered += len(close & observed_set)
    audit = {"exact_queries": len(sample), "top_neighbour_recall": recovered / true_matches,
             "close_reference_pairs": close_total, "close_pairs_recovered": close_recovered,
             "nprobe": index.nprobe, "scan_batch": batch}
    progress(output, "retrieval_checked", **audit)
    return audit


def neighbours(vectors, output):
    size, dimensions = vectors.shape
    checkpoint = output / "search.json"
    if checkpoint.exists():
        result = json.loads(checkpoint.read_text(encoding="utf-8"))
        if result["processed"] == size:
            return (np.load(output / "neighbours.npy", mmap_mode="r"),
                    np.load(output / "scores.npy", mmap_mode="r"), result["audit"])
    progress(output, "training_search", worlds=size)
    path = output / "catalogue.faiss"
    if path.exists():
        index = faiss.read_index(str(path))
    else:
        cells = max(4, min(2048, size // 50))
        index = faiss.IndexIVFFlat(faiss.IndexFlatIP(dimensions), dimensions, cells, faiss.METRIC_INNER_PRODUCT)
        sample = np.random.default_rng(31).choice(size, min(size, 100_000), replace=False)
        index.train(vectors[sample])
        index.add(vectors)
        faiss.write_index(index, str(path.with_suffix(".tmp")))
        path.with_suffix(".tmp").replace(path)
    if index.ntotal != size or index.d != dimensions:
        raise SystemExit("The saved search index does not match the current feature matrix.")
    index.nprobe = min(index.nlist, 32)
    batch = 4096
    audit = validate_retrieval(index, vectors, batch, output)
    max_probe = min(128, index.nlist)
    while audit["close_pairs_recovered"] < 0.95 * audit["close_reference_pairs"] and index.nprobe < max_probe:
        index.nprobe = min(max_probe, 2 * index.nprobe)
        audit = validate_retrieval(index, vectors, batch, output)
    ids = mapped_array(output / "neighbours.npy", (size, NEIGHBOURS + 1), np.int32)
    scores = mapped_array(output / "scores.npy", (size, NEIGHBOURS + 1), np.float32)
    start = 0
    if checkpoint.exists():
        previous = json.loads(checkpoint.read_text(encoding="utf-8"))
        if audit["nprobe"] == previous["audit"]["nprobe"]:
            start = previous["processed"]
    for i in range(start, size, batch):
        similarities, labels = index.search(vectors[i:i + batch], NEIGHBOURS + 1)
        end = i + len(labels)
        ids[i:end] = labels
        scores[i:end] = similarities
        ids.flush()
        scores.flush()
        write_json(checkpoint, {"processed": end, "audit": audit})
        if i % (batch * 8) == 0 or end == size:
            progress(output, "searching", processed=end, worlds=size, nprobe=index.nprobe)
    return ids, scores, audit


def preview_metrics(path):
    try:
        with Image.open(path) as source:
            image = ImageOps.exif_transpose(source).convert("L").resize((96, 96), Image.Resampling.LANCZOS)
        gray = np.asarray(image, dtype=np.float32)
        smooth = np.asarray(image.filter(ImageFilter.GaussianBlur(2)), dtype=np.float32)
        fine = float(np.abs(np.diff(gray, axis=0)).mean() + np.abs(np.diff(gray, axis=1)).mean())
        coarse = float(np.abs(np.diff(smooth, axis=0)).mean() + np.abs(np.diff(smooth, axis=1)).mean())
        return fine / max(1.0, coarse), float(gray.std())
    except OSError:
        return -1.0, -1.0


def read_quality(entries, output):
    path = output / "image-metrics.npy"
    initialize = not path.exists()
    metrics = mapped_array(path, (len(entries), 2), np.float32)
    if initialize:
        metrics[:] = np.nan
        metrics.flush()
    pending = np.flatnonzero(np.isnan(metrics[:, 0]))
    progress(output, "preview_quality", processed=len(entries) - len(pending), thumbnails=len(entries))
    with ThreadPoolExecutor(max_workers=6) as pool:
        for offset in range(0, len(pending), 1024):
            batch = pending[offset:offset + 1024]
            metrics[batch] = list(pool.map(preview_metrics, (entries[i].path for i in batch)))
            metrics.flush()
            if offset % 8192 == 0 or offset + len(batch) == len(pending):
                progress(output, "preview_quality", processed=len(entries) - len(pending) + offset + len(batch),
                         thumbnails=len(entries))
    return metrics


def percentile(values):
    _, inverse, counts = np.unique(values, return_inverse=True, return_counts=True)
    ranks = (counts.cumsum() - counts / 2) / len(values)
    return ranks[inverse]


def quality_order(entries, metadata, metrics):
    data = [metadata[entry.id] for entry in entries]
    versions = {}
    models = defaultdict(list)
    for i, world in enumerate(data):
        models[world.model].append(i)
        version = re.search(r"marble[-_ ](\d+)\.(\d+)", world.model.lower())
        if version:
            versions[world.model] = (int(version[1]), int(version[2]), "draft" not in world.model.lower())
    ordinal = {item: rank / max(1, len(set(versions.values())) - 1)
               for rank, item in enumerate(sorted(set(versions.values())))}
    model_score = np.array([ordinal.get(versions.get(world.model), 0.5) for world in data])
    count_score = np.full(len(entries), 0.5)
    for ids in models.values():
        known = [i for i in ids if data[i].points]
        if known:
            count_score[known] = percentile([data[i].points for i in known])
    clarity = np.full(len(entries), 0.5)
    readable = metrics[:, 0] >= 0
    near_blank = readable & (metrics[:, 1] < 3.0)
    measurable = readable & ~near_blank
    if np.any(measurable):
        clarity[measurable] = percentile(np.clip(metrics[measurable, 0], 0, 4))
    repeats = Counter((r.creator.lower(), r.title.strip().lower()) for r in data
                      if r.creator and r.title.strip().lower() not in ("", "untitled"))
    repetition = np.array([repeats[(r.creator.lower(), r.title.strip().lower())] >= 10 for r in data])
    quality = .63 * clarity + .30 * model_score + .07 * count_score - .35 * near_blank - .03 * repetition
    order = np.argsort(-quality, kind="stable")
    return quality, near_blank, repetition, order


def duplicate_representatives(entries, hashes, neighbours, scores, order):
    duplicate = np.full(len(entries), -1, dtype=np.int32)
    by_sha = defaultdict(list)
    for i, entry in enumerate(entries):
        if entry.sha:
            by_sha[entry.sha].append(i)
    for i in order:
        if duplicate[i] >= 0:
            continue
        duplicate[i] = i
        row = neighbours[i]
        close = row[(row >= 0) & (scores[i] >= DUPLICATE_COSINE)]
        distances = np.bitwise_count(hashes[close] ^ hashes[i])
        candidates = close[distances <= DUPLICATE_HASH_DISTANCE]
        duplicate[candidates[duplicate[candidates] < 0]] = i
        identical = by_sha.get(entries[i].sha, ())
        for j in identical:
            if duplicate[j] < 0:
                duplicate[j] = i
    return duplicate


def cover(order, representative, neighbours, scores, threshold):
    covered = np.full(len(representative), -1, dtype=np.int32)
    keep = []
    for i in order:
        if covered[i] >= 0:
            continue
        keep.append(i)
        covered[i] = i
        row = neighbours[i]
        similar = row[(row >= 0) & (scores[i] >= threshold)]
        similar = similar[representative[similar] & (covered[similar] < 0)]
        covered[similar] = i
    return np.array(keep, dtype=np.int32), covered


def variety_selection(duplicate, neighbours, scores, order, quality, budget, output):
    representative = duplicate == np.arange(len(duplicate))
    order = order[representative[order]]
    if len(order) <= budget:
        return order, duplicate.copy(), None
    low, high = -1.0, 1.0
    best = None
    for _ in range(9):
        threshold = (low + high) / 2
        keep, covered = cover(order, representative, neighbours, scores, threshold)
        progress(output, "balancing_variety", cosine_cutoff=round(threshold, 4), provisional_keep=len(keep),
                 budget=budget)
        if len(keep) <= budget:
            if best is None or len(keep) > len(best[0]):
                best = (keep, covered, threshold)
            low = threshold
        else:
            high = threshold
    if best is None:
        raise SystemExit("The neighbour graph could not meet the budget with direct coverage. Try a wider search.")
    keep, covered, threshold = best
    if len(keep) < budget:
        rank = np.full(len(quality), -np.inf)
        selected = np.zeros(len(quality), dtype=bool)
        selected[keep] = True
        for i in order:
            if selected[i]:
                continue
            row = neighbours[i]
            good = row >= 0
            kept_scores = scores[i][good][selected[row[good]]]
            similarity = float(kept_scores.max()) if len(kept_scores) else threshold
            rank[i] = 1 - similarity + .1 * quality[i]
        extra = np.argsort(-rank, kind="stable")[:budget - len(keep)]
        keep = np.concatenate((keep, extra))
        covered[extra] = extra
    return keep, covered[duplicate], threshold


def write_csv(path, header, rows):
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows(rows)
    temp.replace(path)


def closest_archived(neighbours, scores, archived, currents):
    closest = {}
    for i in currents:
        ids = neighbours[i]
        valid = (ids >= 0) & (ids != i)
        candidates = ids[valid]
        present = archived[candidates]
        if present.any():
            closest[i] = (int(candidates[present][0]), float(scores[i][valid][present][0]))
    return closest


def image_panel(entry, metadata):
    try:
        with Image.open(entry.path) as source:
            photo = ImageOps.exif_transpose(source).convert("RGB")
            photo.thumbnail((420, 260))
            buffer = BytesIO()
            photo.save(buffer, format="JPEG", quality=82)
        image = '<img alt="" src="data:image/jpeg;base64,' + base64.b64encode(buffer.getvalue()).decode() + '">'
    except OSError:
        image = "<p>Thumbnail unavailable</p>"
    title = escape(metadata.title or "Untitled")
    return f'<article>{image}<h3>{title}</h3><p>{escape(metadata.model)}</p><code>{entry.id}</code></article>'


def write_review(output, entries, metadata, reclaim, download, nearest, duplicate):
    examples = []
    # Review a few high-ranked rows and some farther down the list.
    for source, name in ((reclaim, "Space to reclaim"), (download, "Worlds to add")):
        if not source:
            continue
        positions = sorted({int(i) for i in np.linspace(0, len(source) - 1, min(6, len(source)))})
        for position in positions:
            i = source[position]
            other = int(duplicate[i]) if source is reclaim else nearest.get(i, (-1, 0.0))[0]
            panels = image_panel(entries[i], metadata[entries[i].id])
            if other >= 0 and other != i:
                panels += image_panel(entries[other], metadata[entries[other].id])
            examples.append(f"<section><h2>{name} · rank {position + 1}</h2><div>{panels}</div></section>")
    (output / "review.html").write_text(
        "<!doctype html><meta charset='utf-8'><title>Marble archive dry run</title>"
        "<style>body{max-width:940px;margin:30px auto;background:#151718;color:#eee;font:16px system-ui}"
        "section{border-top:1px solid #444;padding:14px 0}section>div{display:grid;grid-template-columns:1fr 1fr;gap:20px}"
        "img{max-width:100%}h2,h3,p{margin:8px 0}</style>"
        "<h1>Marble archive dry run</h1>"
        "<p>Candidate on the left. Proposed keeper or closest saved scene on the right.</p>"
        + "".join(examples), encoding="utf-8")


def write_reports(output, entries, vectors, metadata, metrics, duplicate, keep, keeper,
                  threshold, quality, near_blank, repetition, neighbours, scores, audit):
    chosen = np.zeros(len(entries), dtype=bool)
    chosen[keep] = True
    data = [metadata[entry.id] for entry in entries]
    sizes = np.array([world.saved_bytes for world in data], dtype=np.int64)
    archived = sizes > 0
    low = np.array([world.has_100k for world in data])
    ids = {entry.id for entry in entries}
    unscored = sorted(set(metadata) - ids)
    representatives = duplicate == np.arange(len(entries))
    verified_keeper = chosen[duplicate] & archived[duplicate]
    duplicates_for_review = (~representatives) & verified_keeper
    # A known saved fallback must exist before proposing a space-for-download swap.
    reclaim = np.flatnonzero(archived & low & duplicates_for_review).tolist()
    reclaim.sort(key=lambda i: (-sizes[i], quality[i], entries[i].id))
    low_signal = np.flatnonzero(archived & low & ~chosen & near_blank & repetition & ~duplicates_for_review)
    download = [i for i in keep.tolist() if not archived[i] and entries[i].full_url]
    nearest = closest_archived(neighbours, scores, archived, download)
    download.sort(key=lambda i: (-(.62 * quality[i] + .38 * (1 - nearest.get(i, (-1, 0))[1])), entries[i].id))

    sizes_by_model = defaultdict(list)
    for world in data:
        if world.saved_bytes:
            sizes_by_model[world.model].append(world.saved_bytes)
    all_sizes = sizes[sizes > 0]
    typical = int(np.median(all_sizes)) if len(all_sizes) else 32_000_000
    estimated = {model: int(np.median(values)) for model, values in sizes_by_model.items()}
    budget = sum(int(sizes[i]) for i in reclaim)
    budgeted = []
    used = 0
    for i in download:
        cost = estimated.get(data[i].model, typical)
        if used + cost <= budget:
            budgeted.append((i, cost))
            used += cost
    budget_set = {i for i, _ in budgeted}

    def decision_rows():
        for i, entry in enumerate(entries):
            if chosen[i]:
                reason = "keep: quality and coverage"
            elif i != duplicate[i]:
                reason = "defer: thumbnail duplicate candidate"
            else:
                reason = "defer: visually similar coverage already selected"
            yield (entry.id, "keep" if chosen[i] else "defer", reason, entries[keeper[i]].id,
                   entries[duplicate[i]].id, round(float(quality[i]), 5), data[i].model, data[i].kind,
                   int(sizes[i]), bool(entry.full_url), bool(near_blank[i]), bool(repetition[i]))
        for uid in unscored:
            world = metadata[uid]
            yield (uid, "keep", "keep: no indexed thumbnail", uid, "", "", world.model, world.kind,
                   world.saved_bytes, "", "", "")

    write_csv(output / "decisions.csv",
              ("world_id", "decision", "reason", "kept_reference", "duplicate_representative", "quality_score",
               "model", "input_type", "saved_full_bytes", "has_full_url", "near_blank_thumb", "repeated_title"),
              decision_rows())
    write_csv(output / "reclaim-candidates.csv",
              ("world_id", "title", "saved_full_bytes", "proposed_keeper", "keeper_title", "review_reason"),
              ((entries[i].id, data[i].title, int(sizes[i]), entries[duplicate[i]].id, data[duplicate[i]].title,
                "Confirm visual duplicate at full resolution") for i in reclaim))
    write_csv(output / "low-quality-review.csv", ("world_id", "title", "bytes", "reason"),
              ((entries[i].id, data[i].title, int(sizes[i]), "Near-blank thumbnail and repeated creator/title")
               for i in low_signal))
    write_csv(output / "download-candidates.csv",
              ("world_id", "title", "model", "estimated_full_bytes", "closest_archived", "closest_archived_cosine",
               "quality_score", "fits_proposed_reclaim_budget"),
              ((entries[i].id, data[i].title, data[i].model, estimated.get(data[i].model, typical),
                entries[nearest[i][0]].id if i in nearest else "",
                round(nearest[i][1], 5) if i in nearest else "", round(float(quality[i]), 5), i in budget_set)
               for i in download))
    write_review(output, entries, metadata, reclaim, download, nearest, duplicate)
    a_id = "c94c4e6d-d438-4260-b505-1414d2a9f5e9"
    b_id = "ffe2b5f1-9b53-4ea7-9a0a-ffdf552b4970"
    labels = {entry.id: i for i, entry in enumerate(entries) if entry.id in (a_id, b_id)}
    calibration = {}
    if len(labels) == 2:
        a, b = labels[a_id], labels[b_id]
        calibration = {
            "same_proposed_duplicate_group": bool(duplicate[a] == duplicate[b]),
            "thumbnail_cosine": round(float(vectors[a] @ vectors[b]), 5),
            "quality_prefers_user_choice_b": bool(quality[b] > quality[a]),
            "a_score": round(float(quality[a]), 5), "b_score": round(float(quality[b]), 5),
        }
    summary = {
        "catalogue": len(metadata), "indexed": len(entries), "unscored_kept": len(unscored),
        "keep": int(chosen.sum()) + len(unscored), "defer": int((~chosen).sum()),
        "duplicate_members_before_variety": int((~representatives).sum()),
        "variety_cutoff": threshold, "thumbnail_quality_unreadable": int(np.sum(metrics[:, 0] < 0)),
        "review_before_reclaiming_worlds": len(reclaim), "potential_reclaim_bytes": budget,
        "other_low_quality_review": len(low_signal), "download_candidates": len(download),
        "downloads_within_potential_reclaim_budget": len(budgeted),
        "estimated_download_bytes_within_budget": used,
        "search_audit": audit, "visual_calibration": calibration,
    }
    write_json(output / "summary.json", summary)
    progress(output, "complete", **summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=Path("E:/MarbleArchive"))
    parser.add_argument("--index", type=Path, default=Path("outputs/dedupe-catalogue"))
    parser.add_argument("--output", type=Path, default=Path("outputs/triage-catalogue"))
    args = parser.parse_args()
    faiss.omp_set_num_threads(6)
    args.output.mkdir(parents=True, exist_ok=True)
    with exclusive_run(args.output):
        signature = {
            name: [p.stat().st_size, p.stat().st_mtime_ns]
            for name in ("manifest.sqlite", "state.npy", "embeddings.npy", "phashes.npy")
            for p in (args.index / name,)
        }
        config = args.output / "source.json"
        if config.exists() and json.loads(config.read_text(encoding="utf-8")) != signature:
            raise SystemExit("The source index changed. Use a fresh output directory for comparison.")
        write_json(config, signature)
        entries, vectors, hashes = load_index(args.index)
        labels, scores, audit = neighbours(vectors, args.output)
        metrics = read_quality(entries, args.output)
        progress(args.output, "reading_catalogue_metadata")
        metadata = catalogue_metadata(args.archive)
        if any(entry.id not in metadata for entry in entries):
            raise SystemExit("The thumbnail index contains IDs absent from the archive catalogue.")
        capacity = (len(metadata) + 1) // 2 - (len(metadata) - len(entries))
        if capacity < 1:
            raise SystemExit("The unscored catalogue worlds already exhaust the keep budget.")
        quality, blank, repetition, order = quality_order(entries, metadata, metrics)
        duplicate = duplicate_representatives(entries, hashes, labels, scores, order)
        keep, keeper, threshold = variety_selection(duplicate, labels, scores, order, quality, capacity, args.output)
        write_reports(args.output, entries, vectors, metadata, metrics, duplicate, keep, keeper,
                      threshold, quality, blank, repetition, labels, scores, audit)


if __name__ == "__main__":
    main()
