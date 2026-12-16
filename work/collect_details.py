"""Save complete public world responses before releasing work to the CDN downloader."""
import gzip,json,msvcrt,shutil,sqlite3,time,uuid
from datetime import datetime,timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,urlopen
from drive_config import drive
from preserve import save
from thumb_queue import setup,choose

home=drive('E')
status_file=Path('outputs/Detail-status.txt')
slow_mode=Path('work/detail-slow-mode')

def now():
 return datetime.now(timezone.utc).isoformat(timespec='seconds')

def stopped():
 return any(p.exists() for p in (home/'PAUSE',Path('work/pause-downloads'),Path('work/pause-archive-only')))

def wait_until(deadline):
 while not stopped() and (left:=deadline-time.time())>0:
  time.sleep(min(left,2))

def fetch(uid):
 if str(uuid.UUID(uid))!=uid:raise ValueError('Invalid world id')
 # Recover an already persisted response after a crash between save and commit.
 folder=home/'metadata'/'details'/uid[:2]
 for path in sorted(folder.glob(f'{uid}.*.json.gz'),reverse=True):
  try:
   with gzip.open(path,'rb') as stream:data=json.load(stream)
   if data.get('id')==uid and (data.get('permission') or {}).get('public') is True:
    return data,path
  except (gzip.BadGzipFile,EOFError,ValueError):
   continue
 req=Request(f'https://api.worldlabs.ai/api/v1/worlds/{uid}',headers={'Origin':'https://marble.worldlabs.ai'})
 with urlopen(req,timeout=45) as response:raw=response.read()
 data=json.loads(raw)
 if data.get('id')!=uid or (data.get('permission') or {}).get('public') is not True:
  raise ValueError('not public')
 return data,save(home,'details',uid,raw)

def run():
 lock=(home/'collect-details.lock').open('a+b')
 msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
 src=sqlite3.connect((home/'recent.db').as_uri()+'?mode=ro',uri=True,timeout=30)
 db=sqlite3.connect(home/'downloads.sqlite',timeout=30)
 setup(db)
 db.execute('create table if not exists detail_limits(name text primary key,until real)')
 after=db.execute("select coalesce(max(until),0) from detail_limits").fetchone()[0]
 failures=0
 while not stopped():
  try:
   mode,ids=choose(src,db,collect=True)
   if not ids:
    status_file.write_text(f'{now()} Waiting for catalogue or retries\n')
    wait_until(time.time()+60)
    continue
   print(now(),mode,len(ids),flush=True)
   for uid in ids:
    wait_until(after)
    if stopped():return
    if drive('E')!=home or shutil.disk_usage(home).free<10_025_000_000:
     raise RuntimeError('Insufficient archive metadata space')
    after=time.time()+(1.5 if slow_mode.exists() else 1.0)
    try:
     data,path=fetch(uid)
     output=data.get('generation_output') or {}
     url=(output.get('spz_urls') or {}).get('full_res')
     values=(uid,str(path.relative_to(home)),url,output.get('mpi_url'),None,None)
     failures=0
    except (OSError,ValueError) as exc:
     if isinstance(exc,HTTPError) and exc.code==429:
      failures+=1
      retry=exc.headers.get('Retry-After','')
      try:
       delay=int(retry) if retry.isdigit() else parsedate_to_datetime(retry).timestamp()-time.time()
      except (TypeError,ValueError,OverflowError):delay=0
      after=time.time()+max(delay,min(3600,90*2**min(failures-1,6)))
      with db:db.execute("insert or replace into detail_limits values('api',?)",(after,))
      print(now(),'Rate limited until',datetime.fromtimestamp(after,timezone.utc),flush=True)
      break
     if isinstance(exc,OSError) and exc.errno in (13,28):raise
     failures+=1
     error=f'{type(exc).__name__} {str(exc)[:100]}'
     print(now(),uid,error,flush=True)
     values=(uid,None,None,None,error,time.time()+3600)
     if failures>=8:after=time.time()+600
    with db:db.execute('insert or replace into world_details values(?,?,?,?,?,?)',values)
    status_file.write_text(f'{now()} {mode} {uid} {values[4] or "saved"}\n')
  except (MemoryError,sqlite3.OperationalError) as exc:
   db.rollback()
   print(now(),type(exc).__name__,'retrying from checkpoint in 60s',flush=True)
   wait_until(time.time()+60)

if __name__=='__main__':run()
