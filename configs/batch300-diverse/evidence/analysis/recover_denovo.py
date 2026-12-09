"""Stream 500 pinned D rows, verify hashes and save only instructions as gzip JSONL."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path
import subprocess

def main():
    p=argparse.ArgumentParser()
    p.add_argument('production',type=Path)
    p.add_argument('output',type=Path)
    a=p.parse_args()
    rows=[r for f in sorted(a.production.glob('batch-??.jsonl')) for r in map(json.loads,f.read_bytes().splitlines()) if r['source']=='D']
    assert len(rows)==500
    src=json.loads((a.production/'sources.json').read_bytes())['D']['task']
    filenames={r['task']['file'] for r in rows}; assert len(filenames)==1
    url=f'https://huggingface.co/datasets/{src[0]}/resolve/{src[1]}/{filenames.pop()}?download=true'
    head=subprocess.check_output(['curl','-fsSI','--retry','2',url],text=True)
    cdn=next(s.partition(':')[2].strip() for s in head.splitlines() if s.lower().startswith('location:'))
    def fetch(r):
        t=r['task'];n=t['length'];off=t['offset']
        raw=subprocess.check_output(['curl','-fsSL','--retry','3','--max-time','90','--max-filesize',str(n),'--range',f'{off}-{off+n-1}',cdn])
        assert hashlib.sha256(raw).hexdigest()==t['sha256']
        x=json.loads(raw);assert x['instance_id']==r['task_id']
        return {'task_id':r['task_id'],'text':x['document'],'row_sha256':t['sha256']}
    with ThreadPoolExecutor(8) as pool, gzip.open(a.output,'wt') as f:
        for row in pool.map(fetch,rows):f.write(json.dumps(row,ensure_ascii=False)+'\n')
if __name__=='__main__':main()
