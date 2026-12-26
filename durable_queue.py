"""Single-tenant local Loki push queue. One server per private state directory."""
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import shutil
import sqlite3
import threading
import time
import urllib.error
import urllib.request

MIB = 1024**2
PROTO = 'application/x-protobuf'
JSON = 'application/json'


class Queue:
    def __init__(self, path, limit=1536*MIB, reserve=1024*MIB):
        self.path = Path(path)
        self.limit, self.reserve = limit, reserve
        self.lock = threading.Lock()
        self.db = sqlite3.connect(str(self.path), check_same_thread=False)
        self.db.execute('PRAGMA synchronous=FULL')
        if self.db.execute('PRAGMA journal_mode=WAL').fetchone()[0] != 'wal':
            self.db.close()
            raise RuntimeError('Local WAL support required')
        self.db.execute('PRAGMA wal_autocheckpoint=4096')
        self.db.execute('PRAGMA journal_size_limit=33554432')
        self.accepted = self.delivered = 0
        self.max_commit_ms = self.max_lock_ms = 0
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS batches(
                id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL NOT NULL,
                mime TEXT NOT NULL, payload BLOB NOT NULL,
                digest TEXT UNIQUE NOT NULL, rejected INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS receipts(digest TEXT PRIMARY KEY, expires REAL);
            CREATE INDEX IF NOT EXISTS receipt_age ON receipts(expires);
        """)
        self.used = self.db.execute('SELECT coalesce(sum(length(payload)),0) FROM batches').fetchone()[0]

    def put(self, data, mime):
        digest = hashlib.sha256(mime.encode()+b'\0'+data).hexdigest()
        before = time.monotonic()
        with self.lock:
            acquired = time.monotonic()
            self.max_lock_ms = max(self.max_lock_ms, round(1000*(acquired-before)))
            with self.db:
                now = time.time()
                if self.db.execute('SELECT 1 FROM batches WHERE digest=? UNION ALL '
                                   'SELECT 1 FROM receipts WHERE digest=? AND expires>?',
                                   (digest,digest,now)).fetchone():
                    return 204
                if (self.used+len(data)>self.limit or
                        shutil.disk_usage(self.path.parent).free < self.reserve+2*len(data)):
                    return 503
                self.db.execute('INSERT INTO batches(created,mime,payload,digest) VALUES(?,?,?,?)',
                                (now,mime,data,digest))
            self.max_commit_ms = max(self.max_commit_ms, round(1000*(time.monotonic()-acquired)))
            self.used += len(data)
            self.accepted += 1
        return 204

    def step(self, post, window=1):
        # One delivery worker. Preserve FIFO, amortize durable deletes on slow disks.
        with self.lock:
            cursor = self.db.execute('SELECT id,mime,payload,digest FROM batches '
                                     'WHERE rejected=0 ORDER BY id LIMIT ?', (window,))
            items = []
            size = 0
            for row in cursor:
                items.append(row)
                size += len(row[2])
                if size >= 4*MIB:
                    break
            cursor.close()
        if not items:
            return False
        confirmed, rejected = [], []
        removed = 0
        for key,mime,data,digest in items:
            status = post(data,mime)
            if status == 204:
                confirmed.append((key,digest))
                removed += len(data)
            elif status in (400,413,422):
                rejected.append((status,key))
            else:
                break
        if not confirmed and not rejected:
            return False
        with self.lock:
            with self.db:
                now = time.time()
                self.db.executemany('UPDATE batches SET rejected=? WHERE id=?',rejected)
                self.db.execute('DELETE FROM receipts WHERE expires<=?',(now,))
                self.db.executemany('INSERT OR REPLACE INTO receipts VALUES(?,?)',
                                    [(digest,now+3600) for _,digest in confirmed])
                self.db.executemany('DELETE FROM batches WHERE id=?',[(key,) for key,_ in confirmed])
            self.used -= removed
            self.delivered += len(confirmed)
        return True

    def metrics(self):
        with self.lock:
            count, rejected, oldest = self.db.execute(
                'SELECT count(*),count(nullif(rejected,0)),min(created) FROM batches').fetchone()
            free = shutil.disk_usage(self.path.parent).free
            age = int(time.time()-oldest) if oldest else 0
            return dict(accepted_total=self.accepted, delivered_total=self.delivered,
                        max_write_ms=self.max_commit_ms, max_lock_ms=self.max_lock_ms,
                        pending=count-rejected, quarantined=rejected, payload_bytes=self.used,
                        oldest_seconds=age, free_bytes=free, capacity_bytes=self.limit,
                        capacity_alarm=int(self.used>=.8*self.limit),
                        age_alarm=int(age>=300), space_alarm=int(free<self.reserve+8*MIB))


def push(data,mime):
    req = urllib.request.Request(os.environ['LOKI_DESTINATION'],data,
                                 {'Content-Type':mime})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=8) as reply:
            return reply.status
    except urllib.error.HTTPError as error:
        return error.code
    except OSError:
        return 503


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def do_GET(self):
        if self.path!='/metrics':
            return self.send_error(404)
        stats=self.server.queue.metrics()
        stats['worker_up']=int(self.server.worker.is_alive())
        self.send_response(200)
        self.send_header('Content-Type','text/plain; version=0.0.4')
        self.end_headers()
        for key,value in stats.items():
            self.wfile.write(f'logqueue_{key} {value}\n'.encode())

    def do_POST(self):
        if self.path!='/loki/api/v1/push':
            return self.send_error(404)
        token=getattr(self.server,'token',None)
        if token is not None and not hmac.compare_digest(
                self.headers.get('Authorization','').encode('latin1'),b'Bearer '+token):
            return self.send_error(401)
        mime=self.headers.get_content_type()
        if (mime not in (JSON,PROTO) or self.headers.get('X-Scope-OrgID') or
                self.headers.get('Transfer-Encoding') or
                self.headers.get('Content-Encoding','').lower() not in
                (('', 'snappy') if mime==PROTO else ('',))):
            print('unsupported',mime,self.headers.get('Content-Encoding'),
                  self.headers.get('Transfer-Encoding'),flush=True)
            return self.send_error(415)
        try:
            length=int(self.headers.get('Content-Length','0'))
        except ValueError:
            return self.send_error(400)
        if not 0<length<=4*MIB:
            return self.send_error(413)
        data=self.rfile.read(length)
        if len(data)!=length:
            return self.send_error(400)
        try:
            status=self.server.queue.put(data,mime)
        except (sqlite3.Error,OSError):
            status=503
        self.send_response(status)
        self.end_headers()


def deliver(queue):
    while True:
        try:
            if queue.step(push,window=32):
                continue
        except (sqlite3.Error,OSError):
            pass
        time.sleep(1)


if __name__=='__main__':
    os.umask(0o077)
    server=HTTPServer(('127.0.0.1',3101),Handler)
    server.queue=Queue('/data/alloy-logforwarder/buffer.sqlite', limit=128*MIB, reserve=256*MIB)
    server.worker=threading.Thread(target=deliver,args=(server.queue,),daemon=True)
    server.worker.start()
    server.serve_forever()
