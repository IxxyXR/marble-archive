import sqlite3,json,time,hashlib,shutil,gzip,struct,uuid,threading,concurrent.futures as cf,os
from pathlib import Path
from urllib.request import urlopen
from urllib.error import HTTPError
from urllib.parse import urlsplit
from datetime import datetime,timezone
from drive_config import vols,drive,reserve_bytes,destinations
from preserve import feed_finished
home=drive('E')
home.mkdir(exist_ok=True)
import msvcrt
lock=(home/'archive.lock').open('a+b')
msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
src=sqlite3.connect((home/'recent.db').as_uri()+'?mode=ro',uri=True,timeout=30)
src.execute('pragma temp_store=memory')
db=sqlite3.connect(home/'downloads.sqlite',timeout=30)
db.execute('create table if not exists downloads(id text primary key,path text,bytes integer,sha256 text,points integer,error text,retry real)')
from thumb_queue import setup,choose,thumbnail,DeferText,NO_FULL_RES
setup(db)
guard=threading.Lock()
reserved={k:0 for k in vols}
after=0
def stop():
 return any(p.exists() for p in (home/'PAUSE',Path('work/pause-downloads'),Path('work/pause-archive-only'),Path('work/pause-files'),Path('work/pause-full-size')))
def now():return datetime.now(timezone.utc).isoformat(timespec='seconds')
def checkpoint(sql,values):
 # A reader can block COMMIT after the file has already been saved.
 # Retry the whole transaction after rollback without repeating the download.
 delay=1
 while True:
  try:
   with db:db.execute(sql,values)
   return
  except sqlite3.OperationalError as e:
   if getattr(e,'sqlite_errorcode',0)&255 not in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED):raise
   print(now(),f'Checkpoint locked, retrying in {delay}s',flush=True)
   if stop():raise SystemExit('Paused with checkpoint pending')
   time.sleep(delay)
   delay=min(30,delay*2)
def retrieve(id,line,mode):
 global after
 if mode.endswith('-thumbs'):return thumbnail(id,line)
 assert str(uuid.UUID(id))==id
 with guard:
  for k,root in destinations():
   folder=root/'splats'/id[:2]
   file=folder/f'{id}.spz'
   if file.exists() and file.with_suffix('.json').exists():
    m=json.loads(file.with_suffix('.json').read_text(encoding='utf8'))
    if file.stat().st_size==m['bytes']:return str(file),m['bytes'],m['sha256'],m['points']
  if stop():raise InterruptedError()
  delay=max(0,after-time.time())
 while delay>0:
  if stop():raise InterruptedError()
  time.sleep(min(2,delay))
  delay=after-time.time()
 line,archive_path=line
 try:
  with gzip.open(home/archive_path,'rb') as f:d=json.load(f)
  if d.get('id')!=id or (d.get('permission') or {}).get('public') is not True:raise ValueError('not public')
  prompt=(d.get('generation_input') or {}).get('prompt') or {}
  if mode in ('priority','unclassified') and isinstance(prompt,dict) and prompt.get('type')=='text':
   raise DeferText((d.get('generation_output') or {}).get('mpi_url'))
  url=((d.get('generation_output') or {}).get('spz_urls') or {}).get('full_res') or ''
  parsed=urlsplit(url)
  if parsed.scheme!='https' or parsed.hostname!='cdn.marble.worldlabs.ai' or not parsed.path.endswith('.spz'):raise ValueError('no public full_res SPZ')
  with urlopen(url,timeout=90) as r:
   length=int(r.headers['Content-Length'])
   if r.status!=200 or length<=0:raise ValueError('invalid length')
   with guard:
    for k,root in destinations():
     if shutil.disk_usage(root.parent).free-reserved[k]>=reserve_bytes(k)+length+1_000_000:
      folder=root/'splats'/id[:2]
      folder.mkdir(exist_ok=True,parents=True)
      file=folder/f'{id}.spz'
      reserved[k]+=length
      break
    else:raise RuntimeError('Data drives full')
   try:
    temp=file.with_suffix('.part')
    digest=hashlib.sha256()
    with temp.open('wb') as f:
     while block:=r.read(512*1024):
      if f.tell()+len(block)>length:raise ValueError('overrun')
      digest.update(block)
      f.write(block)
     if f.tell()!=length:raise ValueError('short response')
    with gzip.open(temp) as g:
     magic,version,points=struct.unpack('<4sII',g.read(12))
     if magic!=b'NGSP' or points<1:raise ValueError('bad SPZ')
     while g.read(1048576):pass
    m=dict(json.loads(line),marble_detail=d,full_res=url,bytes=length,sha256=digest.hexdigest(),points=points,downloaded=now())
    file.with_suffix('.json').write_text(json.dumps(m,ensure_ascii=False),encoding='utf8')
    temp.replace(file)
    return str(file),length,digest.hexdigest(),points
   finally:
    with guard:reserved[k]-=length
 except HTTPError as e:
  if e.code==429:
   with guard:after=max(after,time.time()+max(90,int(e.headers.get('Retry-After','0'))))
  raise
def status(state):
 try:
  write_status(state)
 except MemoryError:
  # Downloads are already checkpointed. Retry reporting on the next batch.
  print(now(),'Low memory: skipped status update',flush=True)
 except sqlite3.OperationalError as e:
  # Only the optional report may be skipped. Checkpoint errors remain fatal.
  if (getattr(e,'sqlite_errorcode',0) & 255) not in (sqlite3.SQLITE_IOERR,sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED):
   raise
  print(now(),f'Skipped status update: {e}',flush=True)
def write_status(state):
 n,b,errs=db.execute('select count(path),coalesce(sum(bytes),0),count(error) from downloads').fetchone()
 msg=f'{now()}  {state}\n{n:,} checked SPZs, {b/1e9:.3f} GB, {errs:,} outstanding errors.\n'
 # Stream the totals to avoid allocating a SQLite sort buffer for every file.
 totals={}
 for k,size in db.execute('select substr(path,1,1),bytes from downloads where path is not null'):
  count,total=totals.get(k,(0,0))
  totals[k]=(count+1,total+(size or 0))
 for k,(count,size) in totals.items():
  msg+=f'{k} drive: {count:,} files, {size/1e9:.3f} GB\n'
 tc,tb,te=db.execute('select count(path),coalesce(sum(bytes),0),count(error) from thumbs').fetchone()
 msg+=f'{tc:,} WebP thumbnails, {tb/1e6:.2f} MB, {te:,} outstanding thumbnail errors.\n'
 msg+='Create E:\\MarbleArchive\\PAUSE to stop after current downloads.\n'
 (home/'status.txt').write_text(msg)
 Path('outputs/Download-status.txt').write_text(msg)
failures=0
def waiting_for_100k():
 if not db.execute("select 1 from sqlite_master where type='table' and name='splats_100k'").fetchone():
  return False
 # Allow retries to run independently. Missing URLs must not block full-res work.
 total=src.execute('select count(*) from worlds').fetchone()[0]
 attempted=db.execute('select count(*) from splats_100k').fetchone()[0]
 return attempted<total

with cf.ThreadPoolExecutor(2) as pool:
 while not stop():
  try:
   mode,batch=choose(src,db)
   while mode=='text' and not stop() and waiting_for_100k():
    status('Waiting for initial 100k pass before full-resolution text')
    for _ in range(60):
     if stop():break
     time.sleep(1)
  except MemoryError:
   print(now(),'Low memory: retrying queue selection in 60 seconds',flush=True)
   time.sleep(60)
   continue
  table='thumbs' if mode.endswith('-thumbs') else 'downloads'
  if batch:print(now(),mode,len(batch),flush=True)
  if not batch:
   if mode=='waiting-details':
    time.sleep(2)
    continue
   if feed_finished(src,'pages') and feed_finished(src,'api_pages'):break
   status('Waiting for catalogue')
   time.sleep(30)
   continue
  for j in range(0,len(batch),2):
   if stop():break
   jobs=[(id,pool.submit(retrieve,id,line,mode)) for id,line in batch[j:j+2]]
   for id,task in jobs:
    try:
     results=(*task.result(),None,None)
     failures=0
    except DeferText as e:
     checkpoint('insert or replace into deferred_text values(?,?)',(id,e.args[0]))
     continue
    except RuntimeError as e:
     status(str(e))
     raise
    except Exception as e:
     if mode.endswith('-thumbs') and isinstance(e,HTTPError) and e.code==429:time.sleep(max(90,int(e.headers.get('Retry-After','0'))))
     error=f'{type(e).__name__} {str(e)[:80]}'
     # Reading a sidecar without a public SPZ URL never contacted the CDN.
     if error!=NO_FULL_RES:failures+=1
     print(now(),id,error,flush=True)
     results=(None,None,None,None,error,time.time()+3600)
    checkpoint(f'insert or replace into {table} values(?,?,?,?,?,?,?)',(id,*results))
   status(f'Running ({mode})')
   if failures>=8:
    status('Repeated failures, backing off for 10 minutes')
    time.sleep(600)
    failures=0
status('Paused' if stop() else 'End of catalogue, see outstanding errors')
