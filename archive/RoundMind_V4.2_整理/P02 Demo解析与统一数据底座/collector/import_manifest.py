"""Import approved download metadata via API. No scraping or access-control bypass."""
import argparse
import json
import os
import httpx


def main():
    p=argparse.ArgumentParser()
    p.add_argument('manifest',help='JSON list of source/source_id/url/filename records')
    p.add_argument('--server',required=True)
    args=p.parse_args()
    token=os.environ['COLLECTOR_TOKEN']
    if not args.server.startswith('https://') and not args.server.startswith('http://127.0.0.1:'):
        p.error('Use HTTPS or local loopback for import')
    with open(args.manifest,encoding='utf-8') as f:
        records=json.load(f)
    with httpx.Client(headers={'Authorization':'Bearer '+token},timeout=30) as c:
        for item in records:
            r=c.post(args.server.rstrip('/')+'/api/jobs',json=item)
            print(item.get('source_id'),r.status_code,r.text[:300])
            r.raise_for_status()

if __name__=='__main__':
    main()
