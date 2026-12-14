import io,json,time,hashlib,uuid,shutil,os,threading
from pathlib import Path
from urllib.request import urlopen
from urllib.error import HTTPError
from urllib.parse import urlsplit
from PIL import Image
from preserve import detail

class DeferText(Exception):pass

def setup(db):
 db.executescript('''create table if not exists thumbs(id text primary key,path text,bytes integer,sha256 text,dimensions text,error text,retry real);
 create table if not exists deferred_text(id text primary key, mpi text);''')

def choose(src,db):
 t=time.time()
 skip={x[0] for x in db.execute('select id from downloads where path is not null or retry>?',(t,))}
 deferred=dict(db.execute('select id,mpi from deferred_text'))
 finished={x[0] for x in db.execute('select id from thumbs where path is not null or retry>?',(t,))}
 groups=[[],[],[],[],[]]
 rank="case json_extract(record,'$.prompt_type') when 'image' then 0 when 'multi-image' then 0 when 'text' then 2 else 1 end"
 queue=src.execute(f"select id,{rank} as class from worlds order by {rank},rowid")
 try:
  for id,kind in queue:
   if id in deferred:kind=2
   if id not in skip:
    stage=3 if kind==2 else kind
    if len(groups[stage])<40:groups[stage].append(id)
   if id not in finished:
    stage=4 if kind==2 else 2
    if len(groups[stage])<40:groups[stage].append(id)
   if len(groups[0])==40:break
 finally:queue.close()
 for mode,ids in zip(('priority','unclassified','priority-thumbs','text','remaining-thumbs'),groups):
  if not ids:continue
  batch=[]
  for id in ids:
   line=src.execute('select record from worlds where id=?',(id,)).fetchone()[0]
   if mode.endswith('-thumbs'):
    path=db.execute('select path from downloads where id=?',(id,)).fetchone()
    line=(line,path[0] if path else None,deferred.get(id))
   batch.append((id,line))
  return mode,batch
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
 if path:choices.sort(key=lambda f:f!=Path(path).with_suffix('.webp'))
 for f in choices:
  if f.exists():
   data=f.read_bytes()
   return str(f),len(data),hashlib.sha256(data).hexdigest(),validate(data)
 f=next((p for p in choices if shutil.disk_usage(p.anchor).free>10_025_000_000),None)
 if f is None:raise RuntimeError('Data drives full')
 def base(d):return ((d or {}).get('generation_output') or {}).get('mpi_url')
 mpi=mpi or base(json.loads(line).get('marble'))
 if not mpi and path:
  m=json.loads(Path(path).with_suffix('.json').read_bytes())
  mpi=base(m.get('marble_detail'))
 if not mpi:
  with urlopen(f'https://api.worldlabs.ai/api/v1/worlds/{id}',timeout=45) as r:
   mpi=base(detail(roots[0],id,r.read()))
 if not mpi or not mpi.startswith('https://cdn.marble.worldlabs.ai/'):raise ValueError('No public thumbnail base URL')
 with urlopen(f"{mpi.rstrip('/')}/thumbnail.webp",timeout=45) as r:
  data=r.read(20_000_001)
  if r.status!=200 or len(data)>20_000_000:raise ValueError('Invalid response')
 size=validate(data)
 f.parent.mkdir(exist_ok=True,parents=True)
 temp=f.with_suffix('.webp.part')
 temp.write_bytes(data)
 temp.rename(f)
 return str(f),len(data),hashlib.sha256(data).hexdigest(),size
