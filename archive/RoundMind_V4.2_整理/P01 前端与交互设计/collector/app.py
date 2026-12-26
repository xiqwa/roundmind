"""RoundMind Collector: metadata index + leased download queue.
No third-party site scraping; only explicitly approved HTTPS download hosts.
"""
import hashlib
import hmac
import ipaddress
import json
import os
import socket
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

DB = Path(os.getenv('COLLECTOR_DB', './data/collector.sqlite3'))
TOKEN = os.getenv('COLLECTOR_TOKEN', '')
ALLOWED_HOSTS = {x.strip().lower() for x in os.getenv('ALLOWED_DOWNLOAD_HOSTS', '').split(',') if x.strip()}
LEASE_SECONDS = int(os.getenv('LEASE_SECONDS', '3600'))
MAX_ATTEMPTS = int(os.getenv('MAX_ATTEMPTS', '3'))
app = FastAPI(title='RoundMind Data Collector', version='0.1.0', docs_url=None, redoc_url=None)

@contextmanager
def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(DB), timeout=15, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA journal_mode=WAL')
    c.execute('PRAGMA busy_timeout=15000')
    try:
        yield c
    finally:
        c.close()

def init_db():
    with connect() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY, source TEXT NOT NULL, source_id TEXT NOT NULL,
            url TEXT NOT NULL, filename TEXT NOT NULL, expected_sha256 TEXT,
            metadata TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'pending',
            attempts INTEGER NOT NULL DEFAULT 0, lease_token TEXT,
            leased_until INTEGER, worker TEXT, actual_sha256 TEXT, bytes INTEGER,
            error TEXT, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
            UNIQUE(source, source_id)
        );
        CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, leased_until);
        ''')

@app.on_event('startup')
def startup():
    init_db()

def auth(authorization: str | None = Header(default=None)):
    if not TOKEN:
        raise HTTPException(503, 'COLLECTOR_TOKEN not configured')
    if not authorization or not authorization.startswith('Bearer ') or not hmac.compare_digest(authorization[7:], TOKEN):
        raise HTTPException(401, 'Unauthorized')

def validate_url(url: str):
    p = urlsplit(url)
    host = (p.hostname or '').lower().rstrip('.')
    if p.scheme != 'https' or not host or p.username or p.password or p.port not in (None, 443):
        raise ValueError('Only standard HTTPS URLs are accepted')
    if host not in ALLOWED_HOSTS:
        raise ValueError('Download host is not allowlisted')
    # Defense in depth: block DNS targets that resolve to internal IPs.
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError('Hostname cannot be resolved') from exc
    for entry in addresses:
        ip = ipaddress.ip_address(entry[4][0])
        if not ip.is_global:
            raise ValueError('Non-public download address rejected')
    return url

class JobIn(BaseModel):
    source: str = Field(min_length=1, max_length=64)
    source_id: str = Field(min_length=1, max_length=256)
    url: str = Field(max_length=4096)
    filename: str = Field(min_length=1, max_length=255)
    expected_sha256: str | None = Field(default=None, pattern=r'^[a-fA-F0-9]{64}$')
    metadata: dict = Field(default_factory=dict)

class ClaimIn(BaseModel):
    worker: str = Field(min_length=1, max_length=128)

class FinishIn(BaseModel):
    lease_token: str
    sha256: str = Field(pattern=r'^[a-fA-F0-9]{64}$')
    bytes: int = Field(ge=0)

class FailIn(BaseModel):
    lease_token: str
    error: str = Field(max_length=1000)

@app.get('/health')
def health():
    return {'status': 'ok', 'version': '0.1.0'}

@app.post('/api/jobs', dependencies=[Depends(auth)])
def create_job(item: JobIn):
    try:
        validate_url(item.url)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if Path(item.filename).name != item.filename or item.filename in ('.', '..') or '\\' in item.filename:
        raise HTTPException(400, 'Filename must be a simple basename')
    now = int(time.time())
    jid = uuid.uuid4().hex
    with connect() as c:
        cur = c.execute('''INSERT OR IGNORE INTO jobs
          (id,source,source_id,url,filename,expected_sha256,metadata,created_at,updated_at)
          VALUES (?,?,?,?,?,?,?,?,?)''',
          (jid,item.source,item.source_id,item.url,item.filename,
           item.expected_sha256.lower() if item.expected_sha256 else None,
           json.dumps(item.metadata, ensure_ascii=False),now,now))
        if not cur.rowcount:
            row = c.execute('SELECT id,status FROM jobs WHERE source=? AND source_id=?',
                            (item.source,item.source_id)).fetchone()
            return {'id':row['id'], 'status':row['status'], 'duplicate':True}
    return {'id':jid,'status':'pending','duplicate':False}

@app.get('/api/jobs', dependencies=[Depends(auth)])
def list_jobs(status: str | None = None, limit: int = 100):
    limit = min(max(limit, 1), 500)
    with connect() as c:
        if status:
            rows = c.execute('SELECT * FROM jobs WHERE status=? ORDER BY created_at DESC LIMIT ?', (status,limit)).fetchall()
        else:
            rows = c.execute('SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?', (limit,)).fetchall()
    return [{'id':r['id'],'source':r['source'],'source_id':r['source_id'],
             'filename':r['filename'],'status':r['status'],'attempts':r['attempts'],
             'actual_sha256':r['actual_sha256'],'bytes':r['bytes'],'error':r['error']} for r in rows]

@app.post('/api/jobs/claim', dependencies=[Depends(auth)])
def claim(item: ClaimIn):
    now = int(time.time())
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute('''SELECT * FROM jobs WHERE
          (status='pending' OR (status='leased' AND leased_until<?)) AND attempts<?
          ORDER BY created_at ASC LIMIT 1''',(now,MAX_ATTEMPTS)).fetchone()
        if row is None:
            c.execute('COMMIT')
            return {'job':None}
        lease = uuid.uuid4().hex
        c.execute('''UPDATE jobs SET status='leased', attempts=attempts+1,
          lease_token=?, leased_until=?, worker=?, updated_at=? WHERE id=?''',
          (lease,now+LEASE_SECONDS,item.worker,now,row['id']))
        c.execute('COMMIT')
    return {'job': {'id':row['id'],'url':row['url'],'filename':row['filename'],
                    'expected_sha256':row['expected_sha256'],'lease_token':lease,
                    'lease_seconds':LEASE_SECONDS}}

def finish_or_fail(job_id, lease, success, sha=None, size=None, error=None):
    now=int(time.time())
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT * FROM jobs WHERE id=?',(job_id,)).fetchone()
        if not row or row['status']!='leased' or row['lease_token']!=lease or row['leased_until']<now:
            c.execute('ROLLBACK')
            raise HTTPException(409,'Lease is invalid or expired')
        if success and row['expected_sha256'] and row['expected_sha256']!=sha.lower():
            c.execute('ROLLBACK')
            raise HTTPException(422,'SHA-256 mismatch')
        next_status='done' if success else ('failed' if row['attempts']>=MAX_ATTEMPTS else 'pending')
        c.execute('''UPDATE jobs SET status=?, lease_token=NULL, leased_until=NULL,
          actual_sha256=?, bytes=?, error=?, updated_at=? WHERE id=?''',
          (next_status,sha.lower() if sha else None,size,error,now,job_id))
        c.execute('COMMIT')
    return {'id':job_id,'status':next_status}

@app.post('/api/jobs/{job_id}/complete', dependencies=[Depends(auth)])
def complete(job_id: str, item: FinishIn):
    return finish_or_fail(job_id,item.lease_token,True,item.sha256,item.bytes)

@app.post('/api/jobs/{job_id}/fail', dependencies=[Depends(auth)])
def fail(job_id: str, item: FailIn):
    return finish_or_fail(job_id,item.lease_token,False,error=item.error)
