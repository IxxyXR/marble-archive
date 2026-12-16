from pathlib import Path
import json,time,gzip,os,sqlite3,uuid
def save(root,kind,key,raw):
 folder=root/'metadata'/kind/key[:2]
 folder.mkdir(parents=True,exist_ok=True)
 dest=folder/f'{key}.{time.time_ns()}.json.gz'
 temp=dest.with_suffix('.tmp')
 with gzip.open(temp,'xb',compresslevel=3) as f:f.write(raw)
 os.replace(temp,dest)
 return dest
def detail(root,id,raw):
 assert str(uuid.UUID(id))==id
 d=json.loads(raw)
 if d.get('id')!=id or (d.get('permission') or {}).get('public') is not True:raise ValueError('not public')
 save(root,'details',id,raw)
 return d
def page_data(root,i,raw,kind='pages'):
 save(root,kind,f'{i:08}',raw)
 return json.loads(raw),time.time()
def feed_finished(db,table):
 if not db.execute('select 1 from sqlite_master where type="table" and name=?',(table,)).fetchone():return False
 row=db.execute(f'select token from {table} order by page desc limit 1').fetchone()
 return bool(row and not row[0])
def enrich(x,base):
 g=x.get('generation_input') or {}
 p=g.get('prompt') or {}
 if not isinstance(p,dict):p={}
 base.update(prompt_type=p.get('type'),is_pano=p.get('is_pano'),marble=x)
 return json.dumps(base,ensure_ascii=False)
def update(db,worlds):
 with db:
  for x in worlds:
   if (x.get('permission') or {}).get('public') is not True:continue
   row=db.execute('select record from worlds where id=?',(x['id'],)).fetchone()
   if row:
    r=json.loads(row[0])
    if not r.get('marble'):db.execute('update worlds set record=? where id=?',(enrich(x,r),x['id']))
def backfill_page(db,page):
 n=db.execute('select min(page) from pages where page not in (select page from refreshed) and page<=176').fetchone()[0]
 if not n:return False
 token=db.execute('select token from pages where page=?',(n-1,)).fetchone() if n>1 else ('',)
 d,t=page(n,token[0])
 update(db,d['worlds'])
 with db:db.execute('insert into refreshed values(?,?)',(n,t))
 print('Recovered page',n,len(d['worlds']),flush=True)
 return True
