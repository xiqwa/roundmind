"""Windows/Linux downloader. Only use with a trusted collector server and approved hosts."""
import argparse
import hashlib
import ipaddress
import os
import socket
import time
from pathlib import Path
from urllib.parse import urlsplit
import httpx


def approved(url, hosts):
    p=urlsplit(url)
    host=(p.hostname or '').lower().rstrip('.')
    if p.scheme!='https' or p.username or p.password or p.port not in (None,443) or host not in hosts:
        raise ValueError('URL is not approved HTTPS host')
    for item in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(item[4][0]).is_global:
            raise ValueError('URL resolves to non-public IP')


def download(client, job, directory, hosts, max_bytes):
    approved(job['url'],hosts)
    name=job['filename']
    if Path(name).name!=name or name in ('.','..') or '\\' in name:
        raise ValueError('Invalid filename')
    directory.mkdir(parents=True,exist_ok=True)
    temp=directory/(job['id']+'.part')
    target=directory/(job['id']+'_'+name)
    sha=hashlib.sha256()
    total=0
    try:
        # Redirects are deliberately disabled; each redirect destination would require revalidation.
        with client.stream('GET',job['url'],follow_redirects=False,timeout=120) as r:
            r.raise_for_status()
            if r.status_code in (301,302,303,307,308):
                raise ValueError('Redirect rejected')
            with temp.open('wb') as f:
                for chunk in r.iter_bytes(chunk_size=1024*1024):
                    total+=len(chunk)
                    if total>max_bytes:
                        raise ValueError('File exceeds configured limit')
                    sha.update(chunk)
                    f.write(chunk)
        digest=sha.hexdigest()
        if job.get('expected_sha256') and digest.lower()!=job['expected_sha256'].lower():
            raise ValueError('Expected SHA-256 does not match')
        if total==0:
            raise ValueError('Empty file')
        temp.replace(target)
        return digest,total,target
    except Exception:
        temp.unlink(missing_ok=True)
        raise


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--server',required=True,help='HTTPS collector API base URL')
    p.add_argument('--output',default='./downloads')
    p.add_argument('--once',action='store_true')
    p.add_argument('--interval',type=int,default=30)
    p.add_argument('--worker',default=socket.gethostname())
    p.add_argument('--max-gb',type=float,default=2.0)
    args=p.parse_args()
    token=os.getenv('COLLECTOR_TOKEN','')
    hosts={x.strip().lower() for x in os.getenv('ALLOWED_DOWNLOAD_HOSTS','').split(',') if x.strip()}
    if not token or not hosts or not args.server.startswith('https://'):
        p.error('Set COLLECTOR_TOKEN and ALLOWED_DOWNLOAD_HOSTS; --server must use HTTPS')
    headers={'Authorization':'Bearer '+token}
    with httpx.Client(headers=headers,timeout=30,trust_env=True) as client:
        while True:
            try:
                r=client.post(args.server.rstrip('/')+'/api/jobs/claim',json={'worker':args.worker})
                r.raise_for_status()
                job=r.json()['job']
                if job:
                    try:
                        digest,size,path=download(client,job,Path(args.output),hosts,int(args.max_gb*1024**3))
                        result=client.post(args.server.rstrip('/')+f"/api/jobs/{job['id']}/complete",json={'lease_token':job['lease_token'],'sha256':digest,'bytes':size})
                        result.raise_for_status()
                        print('DONE',path,size,digest,flush=True)
                    except Exception as exc:
                        print('FAILED',job['id'],str(exc),flush=True)
                        try:
                            client.post(args.server.rstrip('/')+f"/api/jobs/{job['id']}/fail",json={'lease_token':job['lease_token'],'error':str(exc)[:1000]}).raise_for_status()
                        except Exception as report_exc:
                            print('Failed to report failure:',report_exc,flush=True)
                else:
                    print('No pending jobs',flush=True)
            except Exception as exc:
                print('Queue error:',exc,flush=True)
            if args.once:
                break
            time.sleep(max(5,args.interval))

if __name__=='__main__':
    main()
