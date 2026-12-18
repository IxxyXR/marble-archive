"""Project remaining non-text file storage using the final catalogue export."""
import csv, shutil, sqlite3
from collections import Counter
from drive_config import drive, vols, reserve_bytes

home = drive('E')
def readonly(name):
    return sqlite3.connect(f"{(home/name).as_uri()}?mode=ro", uri=True, timeout=30)

total = readonly('recent.db').execute('select count(*) from worlds').fetchone()[0]
db = readonly('downloads.sqlite')
# Read a consistent snapshot, releasing the lock before scanning the CSV.
db.execute('begin')
done = dict(db.execute('select id,bytes from downloads where path is not null'))
deferred = {row[0] for row in db.execute('select id from deferred_text')}
thumbs = dict(db.execute('select id,bytes from thumbs where path is not null'))
details = {row[0] for row in db.execute('select id from world_details where archive_path is not null')}
db.close()
# Earlier downloads already have complete detail sidecars.
details.update(done)
all_details = nontext_details = 0
samples, sizes, remaining = Counter(), Counter(), Counter()
missing_thumbs = 0
csv.field_size_limit(64 * 1024 * 1024)
with (home/'Public-worlds.csv').open(encoding='utf-8-sig', newline='') as stream:
    rows = 0
    for row in csv.DictReader(stream):
        rows += 1
        uid, model = row['id'], row['model']
        all_details += uid in details
        if row['prompt_type'] == 'text' or uid in deferred:
            continue
        nontext_details += uid in details
        missing_thumbs += uid not in thumbs
        if uid in done:
            samples[model] += 1
            sizes[model] += done[uid]
        else:
            remaining[model] += 1
if rows != total:
    raise RuntimeError(f'Export has {rows} of {total} worlds. Wait for the final export.')

fallback = sum(done.values()) / len(done)
needed = sum(count * (sizes[m] / samples[m] if samples[m] else fallback)
             for m, count in remaining.items())
needed += missing_thumbs * (sum(thumbs.values()) / len(thumbs) if thumbs else 38000)
free = sum(max(0, shutil.disk_usage(drive(k).parent).free - reserve_bytes(k))
           for k in vols)
older = samples['Marble 0.1-plus'] + samples['Marble 0.1-mini']
target = samples.total() + remaining.total()
for label, count, goal in [('Non-text SPZs', samples.total(), target),
                           ('Non-text details', nontext_details, target),
                           ('All details', all_details, total)]:
    if goal:
        print(f'{label}: {count:,}/{goal:,} ({count/goal:.2%})')
print(f'{older:,} older Plus/Mini samples, {remaining.total():,} non-text SPZs left')
print(f'Non-text SPZs and thumbnails: {needed/1e9:,.1f} GB needed, {free/1e9:,.1f} GB available, {(free-needed)/1e9:+,.1f} GB margin before sidecars and filesystem overhead')
