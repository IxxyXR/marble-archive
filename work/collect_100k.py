"""Archive the public 100k SPZs from saved details, independently of full-res files."""
import csv, gzip, hashlib, json, msvcrt, shutil, sqlite3, struct, time, uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait as wait_for_tasks
from contextlib import closing
from datetime import datetime, timezone
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import urlopen

from collect_thumbs import retry_delay
from drive_config import destinations, drive, reserve_bytes


def source(db, home, uid):
    row = db.execute('select archive_path from world_details where id=?', (uid,)).fetchone()
    if row and row[0]:
        with gzip.open(home / row[0]) as f:
            detail = json.load(f)
    else:
        row = db.execute('select path from downloads where id=?', (uid,)).fetchone()
        if not row or not row[0]:
            raise FileNotFoundError('waiting for public metadata')
        data = json.loads(Path(row[0]).with_suffix('.json').read_bytes())
        detail = data.get('marble_detail') or data.get('marble') or data
    if detail.get('id') != uid or (detail.get('permission') or {}).get('public') is not True:
        raise ValueError('unverified public detail')
    url = ((detail.get('generation_output') or {}).get('spz_urls') or {}).get('100k')
    if url:
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or parsed.hostname != 'cdn.marble.worldlabs.ai' or not parsed.path.endswith('.spz'):
            raise ValueError('unexpected 100k URL')
    return url


def verify(path):
    with gzip.open(path) as f:
        magic, version, points = struct.unpack('<4sII', f.read(12))
        if magic != b'NGSP' or not points:
            raise ValueError('bad SPZ')
        while f.read(1048576):
            pass
    with path.open('rb') as f:
        return path.stat().st_size, hashlib.file_digest(f, 'sha256').hexdigest(), points


def save(uid, url):
    target = None
    for k, root in destinations():
        path = root / 'splats-100k' / uid[:2] / f'{uid}.spz'
        if path.exists():
            return str(path), *verify(path)
        # Leave room for both concurrent full-resolution transfers.
        if target is None and shutil.disk_usage(root.parent).free > reserve_bytes(k) + 250_000_000:
            target = path
    if target is None:
        raise RuntimeError('No available 100k destination')
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix('.part')
    with urlopen(url, timeout=60) as r:
        size = int(r.headers['Content-Length'])
        if r.status != 200 or not 0 < size <= 20_000_000:
            raise ValueError('invalid response length')
        with temp.open('wb') as f:
            while block := r.read(262144):
                if f.tell() + len(block) > size:
                    raise ValueError('overlong response')
                f.write(block)
            if f.tell() != size:
                raise ValueError('short response')
    info = verify(temp)
    temp.rename(target)
    return str(target), *info


def main():
    home = drive('E')
    lock = (home / '100k.lock').open('a+b')
    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    flags = [home / 'PAUSE', *(Path('work') / f'pause-{name}' for name in
                              ('downloads', 'archive-only', 'files', '100k'))]
    def paused():
        return any(p.exists() for p in flags)

    db = sqlite3.connect(home / 'downloads.sqlite', timeout=60)
    db.execute('''create table if not exists splats_100k(
        id text primary key,path text,bytes integer,sha256 text,points integer,
        error text,retry real,updated real)''')
    csv.field_size_limit(64 * 1024 * 1024)
    with (home / 'Public-worlds.csv').open(encoding='utf-8-sig', newline='') as f:
        ids = [row['id'] for row in csv.DictReader(f)]
    src = sqlite3.connect(f"{(home/'recent.db').as_uri()}?mode=ro", uri=True)
    if len(ids) != src.execute('select count(*) from worlds').fetchone()[0] or len(set(ids)) != len(ids):
        raise RuntimeError('Incomplete catalogue export')
    src.close()
    likes = dict(db.execute('select id,likes from public_likes'))
    ids.sort(key=lambda uid: -likes.get(uid, 0))
    status = Path('outputs/100k-status.txt')
    def report(message):
        line = f'{datetime.now(timezone.utc).isoformat(timespec="seconds")} {message} saved={saved}/{len(ids)}'
        print(line, flush=True)
        status.write_text(line, encoding='utf-8')

    failures = 0
    backoff = home / '100k-backoff.txt'
    next_start = time.monotonic() + max(0, float(backoff.read_text()) - time.time()) if backoff.exists() else 0
    def transfers(pool, skip):
        remaining = (uid for uid in ids if uid not in skip)
        pending = {}
        finished = False
        nonlocal next_start
        while True:
            finished = finished or paused()
            delay = max(0, next_start - time.monotonic())
            if pending:
                timeout = None if finished or len(pending) >= 3 else delay
                done, _ = wait_for_tasks(pending, timeout=timeout, return_when=FIRST_COMPLETED)
                for task in done:
                    yield pending.pop(task), task
                if done:
                    continue
            if finished:
                return
            if time.monotonic() < next_start:
                time.sleep(min(1, max(0, next_start - time.monotonic())))
                continue
            uid = next(remaining, None)
            if uid is None:
                finished = True
                continue
            if str(uuid.UUID(uid)) != uid:
                raise ValueError('invalid ID')
            next_start = time.monotonic() + 0.55
            pending[pool.submit(fetch, uid)] = uid

    def fetch(uid):
        with closing(sqlite3.connect(f"{(home/'downloads.sqlite').as_uri()}?mode=ro", uri=True, timeout=60)) as reader:
            url = source(reader, home, uid)
        return save(uid, url) if url else None

    pool = ThreadPoolExecutor(max_workers=3)
    while not paused():
        skip = set()
        saved = 0
        now = time.time()
        for uid, path, retry in db.execute('select id,path,retry from splats_100k'):
            if path:
                saved += 1
            if path or retry is None or retry > now:
                skip.add(uid)
        report('Scanning')
        for uid, task in transfers(pool, skip):
            error = retry = None
            result = (None,) * 4
            wait = 0
            try:
                info = task.result()
                if info:
                    result = info
                    saved += 1
                    failures = 0
                else:
                    error = 'No public 100k URL'
            except (OSError, ValueError, EOFError, struct.error, HTTPException) as exc:
                error = f'{type(exc).__name__} {str(exc)[:80]}'
                if isinstance(exc, HTTPError) and (exc.code == 429 or exc.headers.get('Retry-After')):
                    wait = retry_delay(exc.headers.get('Retry-After'))
                failures += 1
                if failures >= 8:
                    wait = max(600, wait)
                    failures = 0
                retry = time.time() + max(3600, wait)
            with db:
                db.execute('insert or replace into splats_100k values(?,?,?,?,?,?,?,?)',
                           (uid, *result, error, retry, time.time()))
            if wait:
                next_start = max(next_start, time.monotonic() + wait)
                backoff.write_text(str(time.time() + next_start - time.monotonic()))
                report(f'Backoff {wait:.0f}s {error}')
            elif error or saved % 50 == 0 or saved == 1:
                report(error or 'Running')
        if paused():
            report('Paused')
            return
        report('Waiting for retries')
        for _ in range(300):
            if paused():
                return
            time.sleep(1)


if __name__ == '__main__':
    main()
