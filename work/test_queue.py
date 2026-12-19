from thumb_queue import setup,choose,NO_FULL_RES
import sqlite3,json
db=sqlite3.connect(':memory:')
db.executescript('create table worlds(id text primary key,record);create table downloads(id text primary key,path,retry,error);')
setup(db)
for id,t in [('a','text'),('b',None),('c','image'),('d','multi-image'),('e',None),('f','text')]:
 db.execute('insert into worlds values(?,?)',(id,json.dumps(dict(prompt_type=t))))
db.execute("insert into deferred_text values('e','mpi')")
db.execute("insert into downloads(id,path,retry) values('f','old.spz',null)")
assert choose(db,db,collect=True)==('priority',['c','d'])
assert choose(db,db)==('waiting-details',[])
db.execute("insert into world_details(id,archive_path) values('a','a.json.gz')")
assert choose(db,db)==('waiting-details',[])
for id in 'bcde':
 db.execute('insert into world_details(id,archive_path) values(?,?)',(id,f'{id}.json.gz'))
assert choose(db,db,collect=True)==('idle',[])
for expected,ids in [('priority','cd'),('unclassified','b'),('priority-thumbs','cdb'),('text','ea'),('remaining-thumbs','eaf'),('idle','')]:
 mode,b=choose(db,db)
 assert mode==expected and sorted(x[0] for x in b)==sorted(ids),(mode,b)
 for id,_ in b:
  table='thumbs' if mode.endswith('-thumbs') else 'downloads'
  db.execute(f'insert into {table}(id,path) values(?,?)',(id,'done'))
print('All five stages and idle passed')
for i,model in enumerate(['Marble 0.1-mini','Marble 0.1-plus','marble-1.0-draft','marble-1.0','marble-1.1-plus','marble-1.1']):
 uid=f'new{i}'
 db.execute('insert into worlds values(?,?)',(uid,json.dumps(dict(prompt_type='image',model=model))))
 if i!=4:db.execute('insert into world_details(id,archive_path) values(?,?)',(uid,'saved'))
assert [x[0] for x in choose(db,db)[1]]==['new5','new3','new2','new1','new0']
db.execute("insert into world_details(id,archive_path) values('new4','saved')")
assert [x[0] for x in choose(db,db)[1]][:2]==['new4','new5']
print('Ready files and model priority passed')

from likes import build
for uid,n in [('liked-image',2),('liked-text',11),('liked-waiting',17)]:
 record={'prompt_type':'image' if n==2 else 'text','marble':{'stats':{'like_count':n}}}
 db.execute('insert into worlds values(?,?)',(uid,json.dumps(record)))
 if n<17:db.execute('insert into world_details(id,archive_path) values(?,?)',(uid,'saved'))
assert build(db,db)==3
assert choose(db,db,collect=True)==('liked',['liked-waiting'])
mode,batch=choose(db,db)
assert mode=='liked' and [uid for uid,_ in batch]==['liked-text','liked-image']
db.execute("insert into downloads(id,path,retry) values('liked-text','saved',null)")
db.execute("insert into downloads(id,path,retry) values('liked-image',null,9999999999)")
assert choose(db,db)[0]=='priority'
print('Liked priority, text inclusion, retries and fallback passed')

db.execute("update downloads set error=?,retry=0 where id='liked-image'",(NO_FULL_RES,))
mode,batch=choose(db,db)
assert mode=='priority' and 'liked-image' not in [uid for uid,_ in batch]
db.execute("update world_details set full_res='updated' where id='liked-image'")
assert choose(db,db)[0]=='liked'
print('Missing URLs left out of both SPZ queues until available')

from thumb_queue import thumbnail_batch
q=sqlite3.connect(':memory:')
q.executescript('create table worlds(id text primary key);create table downloads(id text primary key,path);')
setup(q)
q.executemany('insert into worlds values(?)',[(uid,) for uid in 'abcdef'])
q.execute("insert into downloads values('f','f.spz')")
q.execute("insert into thumbs(id,path) values('a','a.webp')")
q.execute("insert into thumbs(id,retry) values('b',9999999999)")
q.execute("insert into world_details(id,mpi) values('c','base')")
assert thumbnail_batch(q,q,0)==(0,[('f','f.spz',None)])
q.execute("insert into thumbs(id,path) values('f','f.webp')")
assert thumbnail_batch(q,q,0,3)==(3,[('c',None,'base')])
q.execute("insert into downloads values('e','e.spz')")
assert thumbnail_batch(q,q,3)==(3,[('e','e.spz',None)])
q.execute("insert into thumbs(id,path) values('e','e.webp')")
assert thumbnail_batch(q,q,3)==(6,[('d',None,None)])
q.execute("update thumbs set retry=0 where id='b'")
assert thumbnail_batch(q,q,6)==(6,[('b',None,None)])
print('Catalogue thumbnails, SPZ precedence and due retries passed')
