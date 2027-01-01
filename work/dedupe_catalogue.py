"""Index the local Marble thumbnails and search the pilot sample against the index."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import csv
from dataclasses import dataclass
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import sqlite3
import tempfile
import time

os.environ.setdefault("OPENBLAS_NUM_THREADS", "6")

import numpy as np
import onnxruntime as ort

from dedupe_pilot import connect, read_thumbnail


PENDING, INDEXED, UNREADABLE = 0, 1, 2
DIMENSIONS = 384
GATES = ((0.97, 6), (0.94, 10), (0.90, 14))
BATCH = 32
CHECKPOINT_SIZE = 512


@dataclass(frozen=True)
class Entry:
    index: int
    id: str
    path: str
    sha: str | None
    archived: bool
    full_url: bool


@contextmanager
def exclusive_run(output):
    with (output / "run.lock").open("a+b") as lock:
        if lock.tell() == 0:
            lock.write(b"\0")
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise SystemExit("The catalogue index is already running in this directory.") from error
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def model_checksum(path):
    with path.open("rb") as model:
        return hashlib.file_digest(model, "sha256").hexdigest()


def read_manifest(archive, path, model_hash):
    signature = (str(archive.resolve()), model_hash)
    if not path.exists():
        print("Reading the thumbnail manifest from the archive", flush=True)
        records = []
        with closing(connect(archive / "downloads.sqlite")) as db:
            after = ""
            while True:
                rows = db.execute("""
                    select t.id, t.path, t.sha256, d.path is not null, coalesce(w.full_res != '', 0)
                    from thumbs t left join downloads d on d.id=t.id
                    left join world_details w on w.id=t.id
                    where t.id > ? and t.path is not null order by t.id limit 2048
                """, (after,)).fetchall()
                if not rows:
                    break
                records.extend(rows)
                after = rows[-1][0]
        if not records:
            raise SystemExit("No saved thumbnails were found in the archive.")
        records.sort(key=lambda row: (row[1].casefold(), row[0]))
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".sqlite", delete=False) as file:
            temporary = Path(file.name)
        try:
            with closing(sqlite3.connect(temporary)) as db, db:
                db.execute("create table configuration(archive text, model_hash text)")
                db.execute("insert into configuration values (?, ?)", signature)
                db.execute("""create table thumbnails(
                    rank integer primary key, id text unique, path text, sha text, archived integer, full_url integer
                )""")
                db.executemany("insert into thumbnails values (?, ?, ?, ?, ?, ?)",
                               ((i, *row) for i, row in enumerate(records)))
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    with closing(connect(path)) as db:
        if db.execute("select archive, model_hash from configuration").fetchone() != signature:
            raise SystemExit("This index was created for a different archive or model.")
        return [Entry(*row) for row in db.execute("select * from thumbnails order by rank")]


def mapped_array(path, shape, dtype):
    if not path.exists():
        return np.lib.format.open_memmap(path, mode="w+", dtype=dtype, shape=shape)
    array = np.load(path, mmap_mode="r+")
    if array.shape != shape or array.dtype != dtype:
        raise SystemExit(f"Index size or data type does not match its manifest: {path.name}")
    return array


def import_pilot(entries, pilot, features, hashes, state):
    lookup = {entry.id: entry.index for entry in entries if state[entry.index] != INDEXED}
    reused = []
    with np.load(pilot, allow_pickle=False) as cache:
        anchor_ids = set(cache["ids"].tolist()) | set(cache["missing"].tolist())
        for uid, vector, phash in zip(cache["ids"], cache["embeddings"], cache["phashes"], strict=True):
            index = lookup.get(uid)
            if index is not None:
                features[index] = vector
                hashes[index] = phash
                reused.append(index)
    if reused:
        features.flush()
        hashes.flush()
        state[reused] = INDEXED
        state.flush()
    print(f"Reused {len(reused):,} pilot embeddings", flush=True)
    return anchor_ids


def write_json(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(temp, path)


def report_index(output, state, done_this_session, start, excluded_drives):
    counts = np.bincount(state, minlength=3)
    elapsed = time.monotonic() - start
    data = {
        "phase": "embedding", "updated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "indexed": int(counts[INDEXED]), "unreadable": int(counts[UNREADABLE]),
        "pending": int(counts[PENDING]), "total": len(state),
        "new_reads_per_second": round(done_this_session / max(elapsed, 0.001), 2),
        "unavailable_drives": excluded_drives,
    }
    write_json(output / "status.json", data)
    print(json.dumps(data), flush=True)


def decode(entry):
    try:
        return entry.index, *read_thumbnail(entry.path), None
    except OSError as error:
        return entry.index, None, None, getattr(error, "winerror", None)


def embed(entries, output, model, threads, features, hashes, state):
    excluded = {}
    available = {}
    pending = []
    for entry in entries:
        if state[entry.index] != PENDING:
            continue
        drive = Path(entry.path).anchor
        if drive not in available:
            try:
                Path(drive).stat()
                available[drive] = True
            except OSError as error:
                print(f"Cannot access thumbnail drive {drive}: {error}", flush=True)
                available[drive] = False
        if available[drive]:
            pending.append(entry)
        else:
            excluded[drive] = excluded.get(drive, 0) + 1
            state[entry.index] = UNREADABLE
    state.flush()
    start = time.monotonic()
    report_index(output, state, 0, start, excluded)
    if not pending:
        return

    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    session = ort.InferenceSession(str(model), sess_options=options, providers=["CPUExecutionProvider"])
    failures = defaultdict(int)
    blocked = set()
    last_report = start
    done = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        for offset in range(0, len(pending), CHECKPOINT_SIZE):
            block = pending[offset:offset + CHECKPOINT_SIZE]
            completed, unreadable = [], []
            for first in range(0, len(block), BATCH):
                group = block[first:first + BATCH]
                allowed = [entry for entry in group if Path(entry.path).anchor not in blocked]
                unreadable.extend(entry.index for entry in group if Path(entry.path).anchor in blocked)
                pixels = []
                indexes = []
                for entry, result in zip(allowed, pool.map(decode, allowed), strict=True):
                    index, phash, tensor, error = result
                    drive = Path(entry.path).anchor
                    if tensor is None:
                        unreadable.append(index)
                        if error in (23, 1117, 1167):
                            failures[drive] += 1
                            if failures[drive] == 5:
                                blocked.add(drive)
                                print(f"Deferring remaining {drive} thumbnails after repeated I/O errors",
                                      flush=True)
                        continue
                    failures[drive] = 0
                    indexes.append(index)
                    hashes[index] = phash
                    pixels.append(tensor)
                if pixels:
                    tokens = session.run(None, {"pixel_values": np.stack(pixels)})[0][:, 0, :]
                    features[indexes] = tokens / np.linalg.norm(tokens, axis=1, keepdims=True)
                    completed.extend(indexes)
                done += len(allowed)
            features.flush()
            hashes.flush()
            state[completed] = INDEXED
            state[unreadable] = UNREADABLE
            state.flush()
            now = time.monotonic()
            if now - last_report >= 30 or offset + CHECKPOINT_SIZE >= len(pending):
                report_index(output, state, done, start, excluded)
                last_report = now


def search(output, entries, features, hashes, state, anchor_ids):
    ready = np.flatnonzero(state == INDEXED)
    if len(ready) < 2:
        raise SystemExit("At least two readable thumbnails are required for a search.")
    indexed = [entries[i] for i in ready]
    anchors = [i for i, entry in enumerate(indexed) if entry.id in anchor_ids]
    if not anchors:
        raise SystemExit("None of the pilot anchors were found in the index.")
    vectors = np.ascontiguousarray(features[ready])
    thumbnail_hash = hashes[ready]
    saved = np.array([entry.archived for entry in indexed], dtype=bool)
    anchor_hashes = {indexed[i].sha for i in anchors if indexed[i].sha}
    identical = defaultdict(list)
    for i, entry in enumerate(indexed):
        if entry.sha in anchor_hashes:
            identical[entry.sha].append(i)

    print(f"Searching {len(anchors):,} anchors against {len(indexed):,} indexed thumbnails", flush=True)
    summary = {
        "indexed": len(indexed), "unreadable": int(np.count_nonzero(state == UNREADABLE)),
        "pilot_anchors": len(anchors), "pending_full_res_anchors": 0,
        "gates": [{"min_cosine": cutoff, "max_hash_distance": max_distance,
                   "matching_anchors": 0, "pending_matching_anchors": 0, "pending_with_saved_match": 0}
                  for cutoff, max_distance in GATES],
    }
    destination = output / "pilot-vs-catalogue.csv"
    temp = destination.with_suffix(".tmp")
    with temp.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        columns = ["anchor", "full_res_saved", "full_url", "nearest", "nearest_cosine", "nearest_hash_distance"]
        for cutoff, _ in GATES:
            prefix = f"{cutoff:.2f}"
            columns.extend(f"{prefix}_{name}" for name in ("matches", "best", "best_already_saved"))
        writer.writerow(columns)
        for offset in range(0, len(anchors), 64):
            block = anchors[offset:offset + 64]
            scores = vectors[block] @ vectors.T
            scores[np.arange(len(block)), block] = -np.inf
            for i, row_scores in zip(block, scores, strict=True):
                anchor = indexed[i]
                pending = not anchor.archived and anchor.full_url
                summary["pending_full_res_anchors"] += pending
                nearest = int(row_scores.argmax())
                close = np.flatnonzero(row_scores >= GATES[-1][0])
                distances = np.bitwise_count(thumbnail_hash[close] ^ thumbnail_hash[i])
                exact = [j for j in identical.get(anchor.sha, ()) if j != i]
                row = [anchor.id, bool(anchor.archived), bool(anchor.full_url),
                       indexed[nearest].id, f"{row_scores[nearest]:.6f}",
                       int(thumbnail_hash[nearest] ^ thumbnail_hash[i]).bit_count()]
                for gate, (cutoff, max_distance) in zip(summary["gates"], GATES, strict=True):
                    eligible = np.union1d(close[(row_scores[close] >= cutoff) & (distances <= max_distance)],
                                          np.asarray(exact, dtype=np.intp))
                    archived = eligible[saved[eligible]]
                    best = indexed[eligible[row_scores[eligible].argmax()]].id if len(eligible) else ""
                    best_saved = indexed[archived[row_scores[archived].argmax()]].id if len(archived) else ""
                    row.extend((len(eligible), best, best_saved))
                    gate["matching_anchors"] += bool(len(eligible))
                    gate["pending_matching_anchors"] += pending and bool(len(eligible))
                    gate["pending_with_saved_match"] += pending and bool(len(archived))
                writer.writerow(row)
            if offset % 1024 == 0 or offset + len(block) == len(anchors):
                done = offset + len(block)
                write_json(output / "status.json", {"phase": "searching", "searched": done,
                                                   "pilot_anchors": len(anchors), "indexed": len(indexed)})
                print(f"Searched {done:,}/{len(anchors):,} pilot anchors", flush=True)
    os.replace(temp, destination)
    write_json(output / "summary.json", summary)
    write_json(output / "status.json", {"phase": "complete", **summary})
    print(json.dumps(summary), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=Path("E:/MarbleArchive"))
    parser.add_argument("--model", type=Path, default=Path("work/dedupe-env/model_quantized.onnx"))
    parser.add_argument("--pilot", type=Path, default=Path("outputs/dedupe-pilot-25000/embeddings.npz"))
    parser.add_argument("--output", type=Path, default=Path("outputs/dedupe-catalogue"))
    parser.add_argument("--threads", type=int, default=6)
    parser.add_argument("--retry-unreadable", action="store_true")
    args = parser.parse_args()
    if args.threads < 1:
        parser.error("--threads must be positive")
    args.output.mkdir(parents=True, exist_ok=True)
    with exclusive_run(args.output):
        write_json(args.output / "status.json", {"phase": "manifest"})
        entries = read_manifest(args.archive, args.output / "manifest.sqlite", model_checksum(args.model))
        print(f"Thumbnail manifest contains {len(entries):,} files", flush=True)
        features = mapped_array(args.output / "embeddings.npy", (len(entries), DIMENSIONS), np.float32)
        hashes = mapped_array(args.output / "phashes.npy", (len(entries),), np.uint64)
        state = mapped_array(args.output / "state.npy", (len(entries),), np.uint8)
        if args.retry_unreadable:
            state[state == UNREADABLE] = PENDING
            state.flush()
        anchors = import_pilot(entries, args.pilot, features, hashes, state)
        embed(entries, args.output, args.model, args.threads, features, hashes, state)
        search(args.output, entries, features, hashes, state, anchors)


if __name__ == "__main__":
    main()
