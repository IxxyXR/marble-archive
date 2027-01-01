"""Measure aligned 100k SPZ geometry for thumbnail candidates, without culling."""

import argparse
from contextlib import closing
import csv
from functools import lru_cache
import gzip
import hashlib
import json
from pathlib import Path
import struct

import numpy as np
from scipy.spatial import cKDTree

from dedupe_pilot import connect


def splat_paths(archive, ids):
    ordered = sorted(ids)
    paths = {}
    with closing(connect(archive / "downloads.sqlite")) as db:
        for offset in range(0, len(ordered), 400):
            batch = ordered[offset:offset + 400]
            placeholders = ",".join("?" for _ in batch)
            paths.update(db.execute(f"""
                select id,path from splats_100k where path is not null and id in ({placeholders})
            """, batch))
    return paths


@lru_cache(maxsize=12)
def read_spz(path):
    with gzip.open(path, "rb") as file:
        payload = file.read()
    if len(payload) < 16:
        raise ValueError("Incomplete SPZ header")
    magic, version, count, _, fraction = struct.unpack_from("<4sIIBB", payload)
    if magic != b"NGSP" or version not in (2, 3) or not count or not 0 <= fraction <= 24:
        raise ValueError("Unsupported SPZ header")
    if 16 + 16 * count > len(payload):
        raise ValueError("Incomplete SPZ attribute streams")
    positions = np.frombuffer(payload, dtype=np.uint8, count=9 * count, offset=16)
    components = positions.reshape(count, 3, 3).astype(np.int32)
    unsigned = components[:, :, 0] | (components[:, :, 1] << 8) | (components[:, :, 2] << 16)
    xyz = ((unsigned ^ (1 << 23)) - (1 << 23)).astype(np.float32) / (1 << fraction)
    opacity = np.frombuffer(payload, dtype=np.uint8, count=count, offset=16 + 9 * count)
    dc = np.frombuffer(payload, dtype=np.uint8, count=3 * count, offset=16 + 10 * count)
    visible = opacity >= 16
    xyz = xyz[visible]
    dc = dc.reshape(count, 3)[visible]
    if len(xyz) < 2:
        raise ValueError("Too few visible splats")
    span = np.diff(np.percentile(xyz, [5, 95], axis=0), axis=0)
    diameter = float(np.linalg.norm(span))
    if not diameter:
        raise ValueError("Zero spatial span")
    return hashlib.sha256(payload).digest(), xyz, dc, diameter, cKDTree(xyz)


def compare(path_a, path_b):
    left = read_spz(path_a)
    right = read_spz(path_b)
    if left[0] == right[0]:
        return "identical_payload", 0.0, 0.0

    # Bidirectional distances in the saved coordinates. No automatic alignment.
    position = []
    color = []
    denominator = min(left[3], right[3])
    for source, target in ((left, right), (right, left)):
        rng = np.random.default_rng(27)
        indices = rng.choice(len(source[1]), min(8192, len(source[1])), replace=False)
        distances, neighbours = target[4].query(source[1][indices])
        position.append(float(np.percentile(distances, 95)) / denominator * 100)
        change = np.abs(source[2][indices].astype(np.int16) - target[2][neighbours])
        color.append(float(np.mean(change)) / 255 * 100)
    return "measured", max(position), max(color)


def passes_thumbnail_gate(row, cosine, distance):
    return row["same_thumbnail_sha256"] == "True" or (
        float(row["cosine"]) >= cosine and int(row["hash_distance"]) <= distance
    )


def audit(archive, candidates, output, cosine, distance):
    with candidates.open(newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        columns = reader.fieldnames or []
        rows = [row for row in reader if passes_thumbnail_gate(row, cosine, distance)]
    paths = splat_paths(archive, {row[key] for row in rows for key in ("representative", "candidate")})
    fields = ("geometry_status", "position_p95_percent_of_scene_span", "base_color_mean_percent")
    with output.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns + list(fields))
        writer.writeheader()
        for row in rows:
            try:
                status, position, color = compare(paths[row["representative"]], paths[row["candidate"]])
            except (KeyError, OSError, ValueError, EOFError):
                status, position, color = "unavailable", None, None
            row.update(zip(fields, (status, position, color), strict=True))
            writer.writerow(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidates", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--archive", type=Path, default=Path("E:/MarbleArchive"))
    parser.add_argument("--cosine-min", type=float, default=0.90)
    parser.add_argument("--hash-distance-max", type=int, default=14)
    args = parser.parse_args()
    rows = audit(args.archive, args.candidates, args.output, args.cosine_min, args.hash_distance_max)
    for cutoff, distance in ((0.97, 6), (0.94, 10), (0.90, 14)):
        if cutoff < args.cosine_min or distance > args.hash_distance_max:
            continue
        band = [row for row in rows if passes_thumbnail_gate(row, cutoff, distance)]
        measured = [row for row in band if row["geometry_status"] != "unavailable"]
        positions = [row["position_p95_percent_of_scene_span"] for row in measured]
        print(json.dumps({
            "cosine_min": cutoff, "hash_distance_max": distance, "thumbnail_pairs": len(band),
            "measured": len(measured),
            "identical_payload": sum(row["geometry_status"] == "identical_payload" for row in measured),
            "position_p95_pct_min_median_max": (
                [round(float(x), 3) for x in (min(positions), np.median(positions), max(positions))]
                if positions else None
            ),
        }), flush=True)


if __name__ == "__main__":
    main()
