"""Read-only local Marble gallery and static index exporter."""
import argparse, csv, gzip, json, mimetypes, os, re, shutil, sqlite3, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from contextlib import closing
from catalogue import Catalogue

SITE = Path(__file__).resolve().parent/'site'
ROOT = Path('E:/MarbleArchive')
INDEX = b''
CATALOGUE = None
FILES = {}
PROMPTS = {}
GUID = r'[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}'
def connect(name):
    return closing(sqlite3.connect((ROOT/name).as_uri()+'?mode=ro', uri=True, timeout=10))

def scan():
    # Short read transactions let the two live archive workers keep writing.
    with connect('recent.db') as db:
        last = 0
        end = db.execute('select max(rowid) from worlds').fetchone()[0] or 0
        while last < end:
            group = db.execute('select rowid,id,record from worlds where rowid>? and rowid<=? order by rowid limit 400',(last,end)).fetchall()
            if not group: break
            for last,uid,record in group:
                if re.fullmatch(GUID,uid):
                    yield uid,json.loads(record)

def pack(rows,local):
    return gzip.compress(json.dumps(dict(local=local,rows=rows),ensure_ascii=False,separators=(',',':')).encode(),compresslevel=2)

def entry(uid,r):
    likes = ((r.get("marble") or {}).get("stats") or {}).get("like_count") or 0
    row = [uid,r.get('title') or 'Untitled',r.get('creator') or r.get('display_name') or '',r.get('prompt_type') or 'unknown',bool(r.get('is_pano')),r.get('model') or '',(r.get('created') or '')[:10],0,0,0,0]
    # Slots 10-13 hold optional viewer assets. Keep unliked rows compact.
    return row + [0,0,0,likes] if likes else row

def refresh():
    global INDEX,FILES,CATALOGUE
    rows={}
    last=0
    while True:
        try:
            with connect('recent.db') as db:
                end=db.execute('select max(rowid) from worlds').fetchone()[0] or 0
                while last<end:
                    group=db.execute('select rowid,id,record from worlds where rowid>? and rowid<=? order by rowid limit 400',(last,end)).fetchall()
                    if not group:break
                    prompts=[]
                    for n,uid,record in group:
                        rec=json.loads(record)
                        rows[uid]=entry(uid,rec)
                        prompts.append([uid,rec.get('text_prompt') or ''])
                    PROMPTS[group[0][0]]=gzip.compress(json.dumps(prompts,ensure_ascii=False).encode(),compresslevel=1)
                    last=group[-1][0]
            paths={}
            for row in rows.values():
                row[10:14]=[0,0,0,0] if len(row)>14 else [0]  # Reset local derivatives on every index refresh.
            with connect('downloads.sqlite') as db:
                for table,ext in [('downloads','spz'),('thumbs','webp')]:
                    for uid,p,size in db.execute(f'select id,path,bytes from {table} where path is not null').fetchall():
                        if uid not in rows:continue
                        path=Path(p)
                        if path.name!=f'{uid}.{ext}' or path.parent.name!=uid[:2] or path.parts[1:3]!=('MarbleArchive','splats'):continue
                        paths[f'{uid}.{ext}']=path
                        rows[uid][7 if ext=='spz' else 8]=size
                for uid,n in db.execute('select id,points from downloads where points is not null').fetchall():
                    if uid in rows:rows[uid][9]=n
            for path in (SITE.parent/'derived').glob('*.rad'):
                uid=path.stem
                if uid in rows and rows[uid][7] and path.is_file() and not path.is_symlink():
                    rows[uid][10]=path.stat().st_size
                    paths[path.name]=path
            for folder in (SITE.parent/'derived').glob('*.sog'):
                uid=folder.stem.removesuffix('.fine')
                if uid not in rows or not rows[uid][7] or not folder.is_dir() or folder.is_symlink():
                    continue
                index=folder/'lod-meta.json'
                if not index.is_file() or index.is_symlink():continue
                bundle={f'{folder.name}/lod-meta.json':index}
                for chunk in folder.iterdir():
                    if not re.fullmatch(r'[0-9]+_[0-9]+',chunk.name) or not chunk.is_dir() or chunk.is_symlink():
                        continue
                    for path in chunk.iterdir():
                        if (path.name=='meta.json' or path.suffix=='.webp') and path.is_file() and not path.is_symlink():
                            bundle[f'{folder.name}/{chunk.name}/{path.name}']=path
                if len(rows[uid])==11:rows[uid].extend([0,0])
                rows[uid][12 if folder.stem.endswith('.fine') else 11]=sum(path.stat().st_size for path in bundle.values())
                paths.update(bundle)
            for path in (SITE.parent/'derived').glob('*.500k.spz'):
                uid=path.name.removesuffix('.500k.spz')
                if uid in rows and rows[uid][7] and path.is_file() and not path.is_symlink():
                    row=rows[uid]
                    row.extend([0]*(14-len(row)))
                    row[13]=path.stat().st_size
                    paths[path.name]=path
            FILES=paths
            CATALOGUE=Catalogue(rows.values(),PROMPTS.values())
            INDEX=pack(list(rows.values()),True)
            time.sleep(90)
        except Exception as e:
            print(f'Index refresh failed: {e}',flush=True)
            time.sleep(10)

def detail(uid):
    with connect('recent.db') as db:
        row=db.execute('select record from worlds where id=?',(uid,)).fetchone()
    if not row:return None
    rec=json.loads(row[0])
    path=FILES.get(f'{uid}.spz')
    if path and path.with_suffix('.json').is_file():
        other=json.loads(path.with_suffix('.json').read_bytes())
        rec['marble_detail']=other.get('marble_detail')
        rec['sha256']=other.get('sha256')
    return rec

class Handler(BaseHTTPRequestHandler):
    diagnostic_log=None
    diagnostic_lock=threading.Lock()
    last_report=0
    def do_POST(self):
        if urlsplit(self.path).path=='/catalogue.json':
            if self.headers.get('Host','').split(':')[0] not in ('127.0.0.1','localhost'):
                return self.send_error(403)
            if self.headers.get_content_type()!='application/json' or 'Transfer-Encoding' in self.headers:
                return self.send_error(415)
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=1_000_000:return self.send_error(413)
                self.connection.settimeout(5)
                ids=json.loads(self.rfile.read(size))
                if not isinstance(ids,list) or any(not isinstance(uid,str) or not re.fullmatch(GUID,uid) for uid in ids):
                    return self.send_error(400)
                return self.send_catalogue(frozenset(ids))
            except (ValueError,TimeoutError):
                return self.send_error(400)
            except (ConnectionError,BrokenPipeError):
                return
        if (not self.diagnostic_log or self.path!='/diagnostics'
                or self.headers.get('Host','').split(':')[0] not in ('127.0.0.1','localhost')):
            return self.send_error(404)
        if self.headers.get_content_type()!='application/json' or 'Transfer-Encoding' in self.headers:
            return self.send_error(415)
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=128:return self.send_error(413)
            self.connection.settimeout(3)
            fields=json.loads(self.rfile.read(size))
            allowed=[('touch','no-touch'),('mobile-UA','other-UA'),('mobile','desktop'),
                     ('none','100k','150k'),('none','unknown','500k','3m','full_res','rad','ply')]
            if (not isinstance(fields,list) or len(fields)!=len(allowed)
                    or any(v not in choices for v,choices in zip(fields,allowed))):
                return self.send_error(400)
        except (ValueError,TimeoutError):
            return self.send_error(400)
        with self.diagnostic_lock:
            if time.monotonic()-Handler.last_report<1:return self.send_error(429)
            Handler.last_report=time.monotonic()
            try:
                with self.diagnostic_log.open('a',encoding='ascii') as log:
                    if log.tell()>=65536:return self.send_error(507)
                    log.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())} {' '.join(fields)}\n")
            except OSError:
                return self.send_error(500)
        self.send_response(204)
        self.end_headers()

    def log_message(self,*args):pass
    def send_catalogue(self,saved=None):
        snapshot=CATALOGUE
        if snapshot is None:return self.send_error(503)
        try:
            params=parse_qs(urlsplit(self.path).query,keep_blank_values=True,max_num_fields=20)
            data=snapshot.query(params,saved)
        except ValueError:
            return self.send_error(400)
        encoded=json.dumps(data,ensure_ascii=False,separators=(',',':')).encode()
        return self.send(gzip.compress(encoded,compresslevel=2),'application/json',True)
    def send(self,data,mime,compressed=False):
        self.send_response(200)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-cache')
        if compressed:self.send_header('Content-Encoding','gzip')
        self.end_headers()
        self.wfile.write(data)
    def send_rad(self,f):
        size=os.fstat(f.fileno()).st_size
        start,end=0,size-1
        match=re.fullmatch(r'bytes=([0-9]{0,19})-([0-9]{0,19})',self.headers.get('Range',''))
        if match:
            first,last=match.groups()
            if first:
                start=int(first)
                if last:end=min(end,int(last))
            else:
                start=max(0,size-int(last or 0))
            if start>end:
                self.send_response(416)
                self.send_header('Content-Range',f'bytes */{size}')
                self.send_header('Content-Length','0')
                self.end_headers()
                return
        remaining=end-start+1
        self.send_response(206 if match else 200)
        if match:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        self.send_header('Accept-Ranges','bytes')
        self.send_header('Content-Type','application/octet-stream')
        self.send_header('Content-Length',str(remaining))
        self.send_header('Cache-Control','private, max-age=86400, no-transform')
        self.end_headers()
        f.seek(start)
        while remaining:
            block=f.read(min(remaining,256*1024))
            if not block:break
            self.wfile.write(block)
            remaining-=len(block)

    def do_GET(self):
        try:
            if self.headers.get('Host','').split(':')[0] not in ('127.0.0.1','localhost'):return self.send_error(403)
            key=urlsplit(self.path).path.lstrip('/') or 'index.html'
            if key=='catalogue.json':return self.send_catalogue()
            if key=='prompts.json':
                chunks=list(PROMPTS.values())
                self.send_response(200)
                self.send_header('Content-Type','application/json')
                self.send_header('Content-Encoding','gzip')
                self.end_headers()
                with gzip.GzipFile(fileobj=self.wfile,mode='wb',compresslevel=1) as out:
                    out.write(b'[')
                    for i,v in enumerate(chunks):
                        if i:out.write(b',')
                        out.write(gzip.decompress(v)[1:-1])
                    out.write(b']')
                return
            if key=='index.json':
                if not INDEX:return self.send_error(503)
                return self.send(INDEX,'application/json',True)
            m=re.fullmatch(f'data/({GUID})\\.json',key)
            if m:
                r=detail(m[1])
                if r:return self.send(json.dumps(r).encode(),'application/json')
            if key=='ready' and CATALOGUE is not None:return self.send(b'MarbleBrowser','text/plain')
            if key.startswith('media/') and key[6:] in FILES:
                p=FILES[key[6:]]
                with p.open('rb') as f:
                    if p.suffix=='.rad':return self.send_rad(f)
                    self.send_response(200)
                    self.send_header('Content-Length',str(os.fstat(f.fileno()).st_size))
                    mime={'.webp':'image/webp','.json':'application/json'}.get(p.suffix,'application/octet-stream')
                    self.send_header('Content-Type',mime)
                    self.send_header('Cache-Control','private, max-age=86400')
                    self.end_headers()
                    shutil.copyfileobj(f,self.wfile,256*1024)
                return
            if re.fullmatch('[a-zA-Z0-9_.-]+',key) and (SITE/key).is_file():
                mime='text/javascript' if key.endswith(('.mjs','.js')) else mimetypes.guess_type(key)[0] or 'application/octet-stream'
                return self.send((SITE/key).read_bytes(),mime)
            self.send_error(404)
        except (ConnectionError,BrokenPipeError):pass
        except FileNotFoundError:self.send_error(404)
        except Exception as e:self.send_error(500,str(e))

def export(folder,manifest):
    # A deliberate allow-list. No local paths or raw source metadata are published.
    with manifest.open(encoding='utf-8-sig',newline='') as f:
        links={r['id']:r for r in csv.DictReader(f)}
    folder.mkdir(parents=True,exist_ok=False)
    shutil.copytree(SITE,folder,dirs_exist_ok=True)
    data=folder/'data'
    data.mkdir()
    rows=[]
    prompts=[]
    with connect('downloads.sqlite') as db:
        sizes=dict((i,(b,n)) for i,b,n in db.execute('select id,bytes,points from downloads where path is not null'))
    for uid,r in scan():
        if uid not in links:continue
        row=entry(uid,r)
        s,w=(links[uid].get(k,'').strip() for k in ('spz','webp'))
        for url in (s,w):
            if url and not (url.startswith('https://') or re.fullmatch(r'[\w/-]+\.(spz|webp)',url)):raise ValueError(uid)
        row[7],row[9]=sizes.get(uid,(0,0)) if s else (0,0)
        row[8]=bool(w)
        row[10]=[s,w]
        rows.append(row)
        prompts.append([uid,r.get('text_prompt') or ''])
        fields=['id','creator','title','prompt_type','is_pano','model','created','text_prompt']
        (data/f'{uid}.json').write_text(json.dumps({k:r.get(k) for k in fields}),encoding='utf8')
    (folder/'prompts.json').write_text(json.dumps(prompts,ensure_ascii=False),encoding='utf8')
    (folder/'index.json').write_bytes(gzip.decompress(pack(rows,False)))
    print(f'Exported {len(rows)} worlds locally.')

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--port',type=int,default=8765)
    cli.add_argument('--root',type=Path,default=ROOT)
    cli.add_argument('--export',type=Path)
    cli.add_argument('--manifest',type=Path)
    cli.add_argument('--diagnostic-log',type=Path,help='Optional local log of Marble selection predictions')
    args=cli.parse_args()
    ROOT=args.root.resolve()
    if args.export:
        if not args.manifest:cli.error('Supply --manifest links.csv')
        export(args.export,args.manifest)
    else:
        Handler.diagnostic_log=args.diagnostic_log
        server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
        threading.Thread(target=refresh,daemon=True).start()
        server.serve_forever()
