"""Price the ranked missing worlds against available space, without downloading."""

import argparse
from contextlib import closing
import csv
import json
from pathlib import Path
import shutil
from urllib.parse import urlsplit

from dedupe_catalogue import connect, write_json
from drive_config import drive, reserve_bytes, vols


def verified_links(manifest, wanted):
    links = {}
    with manifest.open(encoding="utf-8") as stream:
        for line in stream:
            record = json.loads(line)
            uid = record["id"]
            if uid not in wanted:
                continue
            variants = record["links"]
            for source in ("detail", *(key for key in variants if key != "detail")):
                link = variants.get(source, {}).get("full_res")
                if not link:
                    continue
                parsed = urlsplit(link)
                if (parsed.scheme == "https" and parsed.hostname == "cdn.marble.worldlabs.ai"
                        and parsed.path.endswith(".spz")):
                    links[uid] = link
                    break
    return links


def capacities(letters):
    ready = {}
    unavailable = []
    for letter in letters:
        try:
            root = drive(letter)
            ready[letter] = max(0, shutil.disk_usage(root.parent).free - reserve_bytes(letter))
        except (OSError, RuntimeError):
            unavailable.append(letter)
    return ready, unavailable


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=Path("E:/MarbleArchive"))
    parser.add_argument("--triage", type=Path, default=Path("outputs/triage-catalogue"))
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--benchmark-worlds-per-hour", type=float)
    args = parser.parse_args()
    if args.benchmark_worlds_per_hour is not None and args.benchmark_worlds_per_hour <= 0:
        parser.error("--benchmark-worlds-per-hour must be positive")

    with (args.triage / "download-candidates.csv").open(newline="", encoding="utf-8") as stream:
        ranked = list(csv.DictReader(stream))
    with closing(connect(args.archive / "downloads.sqlite")) as db:
        saved = {uid for uid, in db.execute("select id from downloads where path is not null")}
    pending = [row for row in ranked if row["world_id"] not in saved]
    links = verified_links(args.manifest, {row["world_id"] for row in pending})
    capacity, unavailable = capacities(letter for letter in vols if letter not in {"E", "F"})
    available = sum(capacity.values())

    planned, priced, rank = 0, 0, 0
    plan = args.triage / "gem-download-plan.csv"
    temp = plan.with_suffix(".tmp")
    with temp.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("rank", "world_id", "title", "model", "estimated_full_bytes",
                         "fits_existing_space", "public_full_res_url"))
        for row in pending:
            uid = row["world_id"]
            if uid not in links:
                continue
            size = int(row["estimated_full_bytes"])
            rank += 1
            priced += size
            fits = priced <= available
            planned += fits
            writer.writerow((rank, uid, row["title"], row["model"], size, fits, links[uid]))
    temp.replace(plan)
    summary = {
        "pending_ranked": len(pending), "with_saved_public_full_res_url": len(links),
        "fit_existing_space_in_rank_order": planned, "estimated_bytes_all_with_links": priced,
        "available_above_existing_reserves": available, "drive_capacity_bytes": capacity,
        "unavailable_configured_drives": unavailable,
    }
    if args.benchmark_worlds_per_hour:
        rate = args.benchmark_worlds_per_hour
        summary["historical_worlds_per_hour"] = rate
        summary["estimated_active_download_hours_for_fit"] = round(planned / rate, 1)
    write_json(args.triage / "gem-download-budget.json", summary)
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
