from thumb_queue import setup,choose
import sqlite3,json
db=sqlite3.connect(':memory:')
db.executescript('create table worlds(id text primary key,record);create table downloads(id text primary key,path,retry);')
setup(db)
for id,t in [('a','text'),('b',None),('c','image'),('d','multi-image'),('e',None),('f','text')]:
 db.execute('insert into worlds values(?,?)',(id,json.dumps(dict(prompt_type=t))))
db.execute("insert into deferred_text values('e','mpi')")
db.execute("insert into downloads values('f','old.spz',null)")
for expected,ids in [('priority','cd'),('unclassified','b'),('priority-thumbs','cdb'),('text','ea'),('remaining-thumbs','eaf'),('idle','')]:
 mode,b=choose(db,db)
 assert mode==expected and sorted(x[0] for x in b)==sorted(ids),(mode,b)
 for id,_ in b:
  table='thumbs' if mode.endswith('-thumbs') else 'downloads'
  db.execute(f'insert into {table}(id,path) values(?,?)',(id,'done'))
print('All five stages and idle passed')
