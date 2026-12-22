"""Project remaining non-text file storage using the final catalogue export."""
import csv, shutil, sqlite3
from collections import Counter
from drive_config import drive, destinations, reserve_bytes

home = drive('E')
def readonly(name):
    return sqlite3.connect(f"{(home/name).as_uri()}?mode=ro", uri=True, timeout=30)

total = readonly('recent.db').execute('select count(*) from worlds').fetchone()[0]
db = readonly('downloads.sqlite')
# Read a consistent snapshot, releasing the lock before scanning the CSV.
db.execute('begin')
liked = {r[0] for r in db.execute('select id from public_likes')} if db.execute(
    "select 1 from sqlite_master where type='table' and name='public_likes'").fetchone() else set()
liked_text = set()
extra = Counter()
other_text = Counter()
done = dict(db.execute('select id,bytes from downloads where path is not null'))
deferred = {row[0] for row in db.execute('select id from deferred_text')}
thumbs = dict(db.execute('select id,bytes from thumbs where path is not null'))
details = {row[0] for row in db.execute('select id from world_details where archive_path is not null')}
low = None
if db.execute("select 1 from sqlite_master where type='table' and name='splats_100k'").fetchone():
    low = db.execute("""select count(path),avg(bytes),
                       count(case when path is null and retry is null then 1 end)
                       from splats_100k""").fetchone()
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
            if uid in liked:
                liked_text.add(uid)
                if uid not in done:
                    extra[model] += 1
            elif uid not in done:
                other_text[model] += 1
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
thumb_mean = sum(thumbs.values()) / len(thumbs) if thumbs else 38000
needed += missing_thumbs * thumb_mean
other_thumbs = (total - len(thumbs) - missing_thumbs) * thumb_mean
print(f'Catalogue thumbnails: {len(thumbs):,}/{total:,} ({len(thumbs)/total:.2%}), {(total-len(thumbs))*thumb_mean/1e9:,.1f} GB remaining')
free = sum(max(0, shutil.disk_usage(root.parent).free - reserve_bytes(k))
           for k,root in destinations())
older = samples['Marble 0.1-plus'] + samples['Marble 0.1-mini']
target = samples.total() + remaining.total()
for label, count, goal in [('Non-text SPZs', samples.total(), target),
                           ('Non-text details', nontext_details, target),
                           ('All details', all_details, total)]:
    if goal:
        print(f'{label}: {count:,}/{goal:,} ({count/goal:.2%})')
print(f'{older:,} older Plus/Mini samples, {remaining.total():,} non-text SPZs left')
print(f'Non-text SPZs and thumbnails: {needed/1e9:,.1f} GB needed, {free/1e9:,.1f} GB available, {(free-needed)/1e9:+,.1f} GB margin before sidecars and filesystem overhead')

if liked:
    additional = sum(n * (sizes[m] / samples[m] if samples[m] else fallback) for m,n in extra.items())
    print(f'Liked SPZs: {len(liked & done.keys()):,}/{len(liked):,}, including {len(liked_text & done.keys()):,}/{len(liked_text):,} text-only')
    print(f'Additional liked text-only SPZs: {additional/1e9:,.1f} GB remaining')
else:
    additional = 0
print(f'All text-only thumbnails: {other_thumbs/1e9:,.1f} GB remaining, combined margin {(free-needed-additional-other_thumbs)/1e9:+,.1f} GB before overhead')
text_bytes = sum(n * (sizes[m] / samples[m] if samples[m] else fallback) for m,n in other_text.items())
all_needed = needed + additional + other_thumbs + text_bytes
print(f'Including {other_text.total():,} other text-only SPZs: {all_needed/1e9:,.1f} GB needed, {(free-all_needed)/1e9:+,.1f} GB margin before overhead')
if low:
    saved, average, unavailable = low
    # Start with the measured mean of 232 personal files until the sample grows.
    estimate = average if saved >= 232 else 1_354_593
    low_needed = (total - saved - unavailable) * estimate
    print(f'100k SPZs: {saved:,}/{total:,} ({saved/total:.2%}), {unavailable:,} missing URLs, {low_needed/1e9:,.1f} GB remaining')
    print(f'All full-resolution and 100k files: {(all_needed+low_needed)/1e9:,.1f} GB needed, {(free-all_needed-low_needed)/1e9:+,.1f} GB margin before overhead')
