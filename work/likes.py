"""Index public like counts from the local catalogue for the archive workers."""
import sqlite3


def build(src, db):
    rows = src.execute("""
        select id, json_extract(record,'$.marble.stats.like_count') as likes
        from worlds where instr(record,'"like_count"') and likes > 0
        order by likes desc, rowid
    """).fetchall()
    with db:
        db.execute('create table if not exists public_likes(id text primary key, likes integer not null)')
        db.execute('delete from public_likes')
        db.executemany('insert into public_likes values(?,?)', rows)
    return len(rows)


if __name__ == '__main__':
    from drive_config import drive
    root = drive('E')
    src = sqlite3.connect((root/'recent.db').as_uri() + '?mode=ro', uri=True, timeout=60)
    db = sqlite3.connect((root/'downloads.sqlite').as_uri() + '?mode=rw', uri=True, timeout=60)
    print(f'{build(src, db):,} liked worlds indexed')
