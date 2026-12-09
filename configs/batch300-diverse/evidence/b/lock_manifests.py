#!/usr/bin/env python3
"""Resolve public OCI manifest digests without downloading image layers."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import urllib.parse
import urllib.request
import time

ACCEPT = ', '.join(('application/vnd.oci.image.index.v1+json',
                    'application/vnd.docker.distribution.manifest.list.v2+json',
                    'application/vnd.oci.image.manifest.v1+json',
                    'application/vnd.docker.distribution.manifest.v2+json'))


@lru_cache(maxsize=256)
def token(host, repo):
    if host=='ghcr.io':
        endpoint='https://ghcr.io/token'
        service='ghcr.io'
    else:
        endpoint='https://auth.docker.io/token'
        service='registry.docker.io'
    query=urllib.parse.urlencode({'service':service,'scope':f'repository:{repo}:pull'})
    with urllib.request.urlopen(endpoint+'?'+query,timeout=18) as response:
        return json.load(response)['token']


def lock(image):
    if image.startswith('ghcr.io/'):
        host='ghcr.io'
        path=image.removeprefix('ghcr.io/')
    else:
        host='registry-1.docker.io'
        path=image
    repo, sep, tag=path.rpartition(':')
    if not sep:
        repo=path
        tag='latest'
    error=None
    for attempt in range(2):
        try:
            req=urllib.request.Request(f'https://{host}/v2/{repo}/manifests/{tag}',headers={
                'Authorization':'Bearer '+token(host,repo),'Accept':ACCEPT})
            with urllib.request.urlopen(req,timeout=24) as response:
                raw=response.read(); document=json.loads(raw)
                expected=response.headers.get('Docker-Content-Digest')
            computed='sha256:'+hashlib.sha256(raw).hexdigest()
            if expected and expected!=computed:
                raise ValueError('manifest digest does not match response bytes')
            chosen=computed
            if 'manifests' in document:
                matches=[m['digest'] for m in document['manifests']
                         if m.get('platform',{}).get('architecture')=='amd64' and m['platform'].get('os')=='linux']
                if len(matches)!=1:
                    raise ValueError('requires one linux/amd64 manifest')
                chosen=matches[0]
            return image, {'image':image,'status':'resolved','tag_manifest_sha256':computed,
                           'platform_digest':chosen,'platform':'linux/amd64','reference':image+'@'+chosen}
        except Exception as exc:
            error=f'{type(exc).__name__}: {exc}'
            if attempt==0:
                time.sleep(0.5)
    return image, {'image':image,'status':'unresolved','error':error}


def main():
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('out',type=Path);a=p.parse_args()
    source=json.loads(a.source.read_text()); previous=json.loads(a.out.read_text()) if a.out.exists() else {}
    todo=[i for i in source['images'] if previous.get(i,{}).get('status')!='resolved']
    with ThreadPoolExecutor(max_workers=10) as workers:
        for name,value in workers.map(lock,todo):
            previous[name]=value
    a.out.write_text(json.dumps(previous,ensure_ascii=False,indent=2)+'\n')
    failed=[(name,x.get('error')) for name,x in previous.items() if x['status']!='resolved']
    print(f'{len(previous)-len(failed)}/{len(previous)} manifests locked; missing {failed[:15]}')


if __name__=='__main__':main()
