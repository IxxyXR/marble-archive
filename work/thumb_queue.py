import io,json,time,hashlib,uuid,shutil,os,threading
from pathlib import Path
from urllib.request import urlopen
from urllib.error import HTTPError
from urllib.parse import urlsplit
from PIL import Image

class DeferText(Exception):pass
class MissingThumbnail(ValueError):pass

# This is a local metadata result, not a failed CDN request.
NO_FULL_RES = 'ValueError no public full_res SPZ'

def setup(db):
 db.executescript('''create table if not exists thumbs(id text primary key,path text,bytes integer,sha256 text,dimensions text,error text,retry real);
 create table if not exists public_likes(id text primary key, likes integer not null);
 create table if not exists deferred_text(id text primary key, mpi text);
 create table if not exists world_details(
  id text primary key, archive_path text, full_res text, mpi text, error text, retry real);
 create index if not exists retry_details on world_details(retry) where retry is not null;''')

rank="case json_extract(record,'$.prompt_type') when 'image' then 0 when 'multi-image' then 0 when 'text' then 2 else 1 end"

def model_queue(src):
 # The catalogue is append-only. Parse each large JSON record once per run.
 src.execute('create temp table if not exists file_order(seq integer primary key,id text,kind integer,model text)')
 order="""kind,
  case model when 'marble-1.1' then 0 when 'marble-1.1-plus' then 0
  when 'marble-1.0' then 1 when 'marble-1.0-draft' then 2
  when 'Marble 0.1-plus' then 3 when 'Marble 0.1-mini' then 4 else 5 end,seq"""
 src.execute(f"create index if not exists temp.file_priority on file_order({order})")
 last=src.execute('select coalesce(max(seq),0) from file_order').fetchone()[0]
 with src:
  src.execute(f"""insert into file_order select rowid,id,{rank},json_extract(record,'$.model')
                  from worlds where rowid>?""",(last,))
 return src.execute(f"select id,kind from file_order order by {order}")

def choose(src,db,*,collect=False):
 t=time.time()
 # Keep the lightweight liked pass independent of the full model index.
 # Continue ordinary work if no liked items are ready yet.
 condition = 'w.archive_path is null' if collect else 'w.archive_path is not null'
 liked = db.execute(f"""select l.id,w.archive_path from public_likes l
     left join downloads d on d.id=l.id left join world_details w on w.id=l.id
     where d.path is null and coalesce(d.retry,0)<=? and coalesce(w.retry,0)<=?
     and not (coalesce(d.error,'')=? and coalesce(w.full_res,'')='')
     and {condition} order by l.likes desc,l.rowid limit 40""",(t,t,NO_FULL_RES)).fetchall()
 if liked:
  if collect:return 'liked',[uid for uid,_ in liked]
  return 'liked',[(uid,(src.execute('select record from worlds where id=?',(uid,)).fetchone()[0],path))
                  for uid,path in liked]
 skip={x[0] for x in db.execute('select id from downloads where path is not null or retry>?',(t,))}
 skip.update(x[0] for x in db.execute('select id from world_details where retry>?',(t,)))
 if collect:
  skip.update(x[0] for x in db.execute('select id from world_details where archive_path is not null'))
 deferred=dict(db.execute('select id,mpi from deferred_text'))
 finished=set() if collect else {x[0] for x in db.execute('select id from thumbs where path is not null or retry>?',(t,))}
 groups=[[],[],[],[],[]]
 if not collect:
  # Do not reopen the same missing-URL sidecar every hour. A new URL
  # makes the world eligible again. Thumbnails remain independent.
  skip.update(r[0] for r in db.execute("""select d.id from downloads d
      join world_details w using(id) where d.error=? and coalesce(w.full_res,'')=''""",(NO_FULL_RES,)))
  ready={r[0] for r in db.execute('select id from world_details where archive_path is not null')}
 pending=set()
 queue=src.execute(f"select id,{rank} as class from worlds order by {rank},rowid") if collect else model_queue(src)
 try:
  for id,kind in queue:
   if id in deferred:kind=2
   if id not in skip:
    stage=3 if kind==2 else kind
    if not collect and id not in ready:pending.add(stage)
    elif len(groups[stage])<40:groups[stage].append(id)
   if not collect and id not in finished:
    stage=4 if kind==2 else 2
    if len(groups[stage])<40:groups[stage].append(id)
   if len(groups[0])==40:break
 finally:queue.close()
 for stage,(mode,ids) in enumerate(zip(('priority','unclassified','priority-thumbs','text','remaining-thumbs'),groups)):
  if not ids and stage in pending:return 'waiting-details',[]
  if not ids:continue
  if collect:return mode,ids
  batch=[]
  for id in ids:
   detail=db.execute('select archive_path,mpi from world_details where id=?',(id,)).fetchone()
   if not mode.endswith('-thumbs') and not (detail and detail[0]):continue
   line=src.execute('select record from worlds where id=?',(id,)).fetchone()[0]
   if mode.endswith('-thumbs'):
    path=db.execute('select path from downloads where id=?',(id,)).fetchone()
    line=(line,path[0] if path else None,deferred.get(id) or (detail and detail[1]))
   else:line=(line,detail[0])
   batch.append((id,line))
  return (mode,batch) if batch else ('waiting-details',[])
 return 'idle',[]

def validate(data):
 with Image.open(io.BytesIO(data)) as im:
  if im.format!='WEBP':raise ValueError('Expected WebP')
  im.load()
  return f'{im.width}x{im.height}'

def thumbnail(id,args,drive,vols):
 assert str(uuid.UUID(id))==id
 line,path,mpi=args
 roots=[drive(k) for k in vols]
 choices=[root/'splats'/id[:2]/f'{id}.webp' for root in roots]
 if path:choices.sort(key=lambda f:(f.drive.upper()=='E:',f!=Path(path).with_suffix('.webp')))
 for f in choices:
  if f.exists():
   data=f.read_bytes()
   return str(f),len(data),hashlib.sha256(data).hexdigest(),validate(data)
 from drive_config import reserve_bytes
 # Both downloader threads can select the same volume before either writes.
 f=next((p for p in choices if shutil.disk_usage(p.anchor).free>reserve_bytes(p.drive[0].upper())+40_000_000),None)
 if f is None:raise RuntimeError('Data drives full')
 def base(d):return ((d or {}).get('generation_output') or {}).get('mpi_url')
 mpi=mpi or base(json.loads(line).get('marble'))
 if not mpi and path:
  m=json.loads(Path(path).with_suffix('.json').read_bytes())
  mpi=base(m.get('marble_detail'))
 if not mpi or not mpi.startswith('https://cdn.marble.worldlabs.ai/'):raise MissingThumbnail('No public thumbnail base URL')
 with urlopen(f"{mpi.rstrip('/')}/thumbnail.webp",timeout=45) as r:
  data=r.read(20_000_001)
  if r.status!=200 or len(data)>20_000_000:raise ValueError('Invalid response')
 size=validate(data)
 f.parent.mkdir(exist_ok=True,parents=True)
 temp=f.with_suffix('.webp.part')
 temp.write_bytes(data)
 temp.rename(f)
 return str(f),len(data),hashlib.sha256(data).hexdigest(),size


def thumbnail_batch(db, src, cursor, limit=60):
    """Drain checked files first, then resume a bounded scan of the catalogue."""
    rows = db.execute("""
        select d.id,d.path,w.mpi from downloads d
        left join thumbs t on d.id=t.id left join world_details w on d.id=w.id
        where d.path is not null and t.path is null and coalesce(t.retry,0)<=unixepoch()
        order by d.rowid limit ?
    """, (limit,)).fetchall()
    if rows:
        return cursor, rows

    # Keep the catalogue read separate so its large pages never lock downloads.
    # Start from zero on restart. Existing checkpoints skip previously saved WebPs.
    while True:
        page = src.execute('select rowid,id from worlds where rowid>? order by rowid limit ?',
                           (cursor, limit)).fetchall()
        if not page:
            # Revisit expired failures even when no new catalogue rows arrive.
            rows = db.execute("""
                select t.id,d.path,w.mpi from thumbs t
                left join downloads d on d.id=t.id left join world_details w on w.id=t.id
                where t.path is null and t.retry<=unixepoch() order by t.retry limit ?
            """, (limit,)).fetchall()
            return cursor, rows
        cursor = page[-1][0]
        ids = [uid for _,uid in page]
        marks = ','.join('?' for _ in ids)
        skip = {r[0] for r in db.execute(f"""
            select id from thumbs where id in ({marks}) and (path is not null or retry>unixepoch())
        """, ids)}
        if len(skip) < len(ids):
            mpi = dict(db.execute(f'select id,mpi from world_details where id in ({marks})', ids))
            return cursor, [(uid, None, mpi.get(uid)) for uid in ids if uid not in skip]
