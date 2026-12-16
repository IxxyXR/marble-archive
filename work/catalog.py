from pathlib import Path
from preserve import page_data,enrich,backfill_page,feed_finished
import json,sqlite3,time,urllib.request as u,urllib.error as err,datetime,sys
import os,shutil,msvcrt,ctypes
from drive_config import vols
root=Path('E:/MarbleArchive')
serial=ctypes.c_uint()
if not ctypes.windll.kernel32.GetVolumeInformationW('E:/',None,0,ctypes.byref(serial),None,None,None,0) or serial.value!=int(vols['E'],16):raise RuntimeError('Archive volume missing')
lock=(root/'catalog.lock').open('a+b')
msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
db=sqlite3.connect((root/'recent.db').as_uri()+'?mode=rw',uri=True,timeout=30)
db.executescript('CREATE TABLE IF NOT EXISTS worlds(id TEXT PRIMARY KEY,created REAL,record TEXT);CREATE TABLE IF NOT EXISTS pages(page INTEGER PRIMARY KEY,token TEXT,seen INTEGER,added INTEGER,observed REAL);')
def stamp(t):return datetime.datetime.fromtimestamp(t,datetime.timezone.utc).isoformat(timespec='seconds') if t else None
def page(i,token,api=False):
 if not api and i<=176:
  import gzip
  for f in sorted((root/'metadata/pages'/'00').glob(f'{i:08}.*.json.gz'),reverse=True):
   try:
    with gzip.open(f) as stream:d=json.load(stream)
    if isinstance(d.get('worlds'),list):
     print('Reusing saved page',i,flush=True)
     return d,f.stat().st_mtime
   except (ValueError,OSError,EOFError):continue
 body=dict(owner_self=False,page_size=50,page_token=token,source_filter=dict(source='api',operation='include' if api else 'exclude'))
 req=u.Request('https://api.worldlabs.ai/api/v1/worlds:list',json.dumps(body).encode(),{'Content-Type':'application/json','Origin':'https://marble.worldlabs.ai'})
 for attempt in range(6):
  try:
   with u.urlopen(req,timeout=45) as r:return page_data(root,i,r.read(),'api_pages' if api else 'pages')
  except err.HTTPError as e:
   print(stamp(time.time()),i,e.code,e.read(120),flush=True)
   if e.code!=429 and e.code<500:raise
   delay=max(int(e.headers.get('Retry-After','0')),60*2**attempt)
  except (OSError,ValueError):delay=10*2**attempt
  time.sleep(delay)
 raise RuntimeError('retry limit')
def record(x,t):
 a=x.get('application_data') or {}
 g=x.get('generation_input') or {}
 p=g.get('prompt') or {}
 o=x.get('generation_output') or {}
 return dict(id=x['id'],url=f"https://marble.worldlabs.ai/world/{x['id']}",title=x.get('display_name'),creator=a.get('owner_username'),display_name=a.get('owner_display_name'),created=stamp(x.get('created_at')),updated=stamp(x.get('updated_at')),observed=stamp(t),model=g.get('model'),text_prompt=p.get('text_prompt') if isinstance(p,dict) else p,tags=x.get('tags'),preview_urls=o.get('spz_urls'),status=x.get('status'),source=x.get('source'))
def paused():
 return Path('work/stop-catalogue').exists() or (root/'PAUSE').exists() or shutil.disk_usage(root).free<3_000_000_000

def collect(api=False):
 db.execute('create table if not exists refreshed(page integer primary key,observed real)')
 table='api_pages' if api else 'pages'
 if api:
  if not feed_finished(db,'pages'):return
  db.execute('create table if not exists api_pages(page integer primary key,token text,seen integer,added integer,observed real)')
 i,token=db.execute(f'SELECT page,token FROM {table} ORDER BY page DESC LIMIT 1').fetchone() or (0,'')
 while not i or token:
  if paused():return
  i+=1
  d,t=page(i,token,api)
  if api and any(x.get('source')!='api' for x in d['worlds']):
   raise ValueError('Unexpected source in API listing. Raw page saved for inspection.')
  before=db.total_changes
  with db:
   for x in d['worlds']:
    if (x.get('permission') or {}).get('public') is True:
     db.execute('INSERT OR IGNORE INTO worlds VALUES(?,?,?)',(x['id'],x['created_at'],enrich(x,record(x,t))))
   added=db.total_changes-before
   nxt=d.get('next_page_token')
   if nxt and (nxt==token or (api and db.execute('select 1 from api_pages where token=?',(nxt,)).fetchone())):
    raise ValueError('repeated token')
   db.execute(f'INSERT INTO {table} VALUES(?,?,?,?,?)',(i,nxt,len(d['worlds']),added,t))
  token=nxt
  if i%10==0 or not token or i==1:print(table,i,added,stamp(t),bool(token),flush=True)
  if i%10==0 or not token or i==1:
   import gzip,csv,os
   with gzip.open(root/'partial.gz','wt',encoding='utf8') as f,open(root/'partial.csv','w',encoding='utf-8-sig',newline='') as c:
    writer=csv.writer(c)
    writer.writerow(['id','url','title','creator','created','model','prompt_type','is_pano'])
    for (line,) in db.execute('select record from worlds order by rowid'):
     print(line,file=f)
     r=json.loads(line)
     writer.writerow([("'" + v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v) for v in (r.get(k) for k in ['id','url','title','creator','created','model','prompt_type','is_pano'])])
   for ext in ['csv','gz']:
    name='Public-worlds.'+('jsonl.gz' if ext=='gz' else ext)
    current=root/name
    try:
     os.replace(root/f'partial.{ext}',current)
     if shutil.disk_usage('.').free>1_000_000_000+current.stat().st_size:
      tmp=Path('work')/f'copy-{name}'
      shutil.copyfile(current,tmp)
      os.replace(tmp,Path('outputs')/name)
    except OSError as e:print('snapshot',e,flush=True)
  from report import report
  report(db,stamp,t,token,api)
  if not api and i>5 and not db.execute('select sum(added) from pages where page>?',(i-5,)).fetchone()[0]:raise RuntimeError('no new records')
  if paused():
   print('Catalogue paused',stamp(time.time()),shutil.disk_usage(root).free,flush=True)
   break
  if token or not api:time.sleep(21)
  if paused():break
  if not api and backfill_page(db,page):time.sleep(21)


if __name__=='__main__':
 import gc
 while True:
  try:
   collect()
   collect(api=True)
   break
  except MemoryError:
   pass
  db.rollback()
  gc.collect()
  db.execute('pragma shrink_memory')
  print('Memory pressure, resuming from checkpoint in 90 seconds',flush=True)
  time.sleep(90)
  if Path('work/stop-catalogue').exists():break
