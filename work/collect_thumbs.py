"""Fetch WebPs only for checked SPZs, alongside the main archive worker."""
import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait as wait_for_tasks
import msvcrt
import sqlite3
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.error import HTTPError

from drive_config import drive, vols
from thumb_queue import thumbnail


def retry_delay(value):
    try:
        return max(90, int(value))
    except (ValueError, TypeError):
        try:
            return max(90, parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            return 90


def main(baseline):
    home = drive('E')
    lock = (home / 'thumbs.lock').open('a+b')
    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    db = sqlite3.connect((home / 'downloads.sqlite').as_uri() + '?mode=rw', uri=True, timeout=60)
    src = sqlite3.connect((home / 'recent.db').as_uri() + '?mode=ro', uri=True, timeout=30)
    flags = [home / 'PAUSE', *(Path('work') / f'pause-{name}' for name in
                              ('downloads', 'archive-only', 'files', 'thumbs'))]
    status = Path('outputs/Thumb-status.txt')
    main_status = Path('outputs/Download-status.txt')

    def report(message):
        stamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
        line = f'{stamp} {message} cap={rate}/s saved_this_run={saved} baseline={baseline}/h'
        print(line, flush=True)
        status.write_text(line + '\n')

    def stopped():
        if any(p.exists() for p in flags):
            return True
        # Hand back to the normal thumbnail stages when SPZ stages finish.
        with main_status.open() as f:
            state = f.readline()
        return '-thumbs)' in state or 'Running (text)' in state or 'Complete' in state

    def count():
        return db.execute('select count(path) from downloads').fetchone()[0]

    rate, saved, failures = 2, 0, 0
    start, initial = time.monotonic(), count()
    next_request = last_report = start
    report('Starting')
    def completed(pool):
        nonlocal next_request
        pending = {}
        rows = iter(())
        cursor = 0
        while True:
            # Only dispatch work when a request is due. No queue of unstarted
            # requests can run through a rate-limit response.
            stopping = stopped()
            delay = next_request - time.monotonic()
            if pending:
                timeout = None if stopping or len(pending) >= 6 else max(0, delay)
                done, _ = wait_for_tasks(pending, timeout=timeout, return_when=FIRST_COMPLETED)
                if done:
                    for future in done:
                        yield pending.pop(future), future
                    continue
            if stopping:
                return
            if delay > 0:
                time.sleep(min(1, delay))
                continue
            row = next(rows, None)
            if row is None:
                # Short reads so the other workers can commit while requests are in flight.
                rows = db.execute("""
                    select d.rowid,d.id,d.path,w.mpi from downloads d
                    left join thumbs t on d.id=t.id left join world_details w on d.id=w.id
                    where d.rowid>? and d.path is not null and t.path is null
                    and coalesce(t.retry,0)<=unixepoch() order by d.rowid limit 500
                """, (cursor,)).fetchall()
                if not rows:
                    rows = iter(())
                    if pending:
                        done, _ = wait_for_tasks(pending)
                        for future in done:
                            yield pending.pop(future), future
                    cursor = 0
                    report('Checking for new SPZs and due retries')
                    next_request = time.monotonic() + 15
                    continue
                rows = iter(rows)
                continue
            cursor, uid, path, mpi = row
            record = None if mpi else src.execute('select record from worlds where id=?', (uid,)).fetchone()
            args = (record[0] if record else '{}', path, mpi)
            next_request = time.monotonic() + 1 / rate
            pending[pool.submit(thumbnail, uid, args, drive, vols)] = uid

    with ThreadPoolExecutor(max_workers=6) as pool:
        for uid, task in completed(pool):
            now = time.monotonic()
            if now - start >= 600:
                current = count()
                speed = round((current - initial) * 3600 / (now - start))
                if speed < baseline * 0.9:
                    rate = max(1, rate // 2)
                elif speed >= baseline * 0.95:
                    rate = 5 if rate >= 2 else 2
                report(f'SPZ throughput {speed}/h')
                start, initial = now, current
            if now - last_report >= 60:
                report('Running')
                last_report = now
            wait = 0
            try:
                result = task.result()
                values = (*result, None, None)
                saved += 1
                failures = 0
            except (RuntimeError, PermissionError, FileExistsError):
                raise
            except Exception as exc:
                if isinstance(exc, OSError) and exc.errno == 28:
                    raise
                failures += 1
                if isinstance(exc, HTTPError) and (exc.code == 429 or exc.headers.get('Retry-After')):
                    wait = retry_delay(exc.headers.get('Retry-After'))
                    rate = 1
                if failures >= 8:
                    wait = max(wait, 600)
                    failures = 0
                error = f'{type(exc).__name__} {str(exc)[:80]}'
                report(f'{uid} {error}')
                values = (None, None, None, None, error, time.time() + max(wait, 3600))
            with db:
                db.execute("""insert or replace into thumbs
                    select ?,?,?,?,?,?,? where not exists
                    (select 1 from thumbs where id=? and path is not null)""", (uid, *values, uid))
            if wait:
                report(f'Backoff {wait:.0f}s')
                next_request = max(next_request, time.monotonic() + wait)
                start, initial = next_request, count()
    report('Paused or handed back to main queue')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--baseline', type=int, required=True, help='Recent SPZ saves per hour')
    main(parser.parse_args().baseline)
