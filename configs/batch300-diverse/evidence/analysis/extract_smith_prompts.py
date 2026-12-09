#!/usr/bin/env python3
"""Extract pinned training prompts, verify their whole source rows, then drop shards."""
import argparse
import collections
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

import pyarrow.parquet as pq


def pack(row):
    return json.dumps(row,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path);parser.add_argument('out',type=Path);parser.add_argument('--cache',type=Path,required=True)
    args=parser.parse_args()
    cloud_revision=subprocess.check_output(['git','-C',str(args.manifest.parent),'rev-parse','HEAD'],text=True).strip()
    source, revision=json.loads((args.manifest/'sources.json').read_text())['S']['task']
    selected=[json.loads(line) for path in sorted(args.manifest.glob('batch-??.jsonl')) for line in path.read_text().splitlines()]
    selected=[item for item in selected if item['source']=='S']; assert len(selected)==500
    by_shard=collections.defaultdict(lambda:collections.defaultdict(list))
    for info in selected:
        locator=info['task'];by_shard[locator['file']][locator['rg']].append(info)
    texts={}
    for name, groups in sorted(by_shard.items()):
        with tempfile.TemporaryDirectory(prefix='smith-prompt-shard-',dir=args.cache) as directory:
            path=Path(directory)/Path(name).name
            subprocess.run(['curl','-fsSL','--retry','2','--max-time','160',f'https://huggingface.co/datasets/{source}/resolve/{revision}/{name}',
                            '-o',str(path)],check=True)
            file=pq.ParquetFile(path)
            for group, targets in sorted(groups.items()):
                data=file.read_row_group(group)
                for info in targets:
                    locator=info['task'];row=data.slice(locator['row'],1).to_pylist()[0]
                    actual=hashlib.sha256(pack(row)).hexdigest()
                    if actual!=locator['sha256'] or row['instance_id']!=info['task_id'] or info['task_id'] in texts:
                        raise ValueError('source row verification failed for '+info['task_id'])
                    texts[info['task_id']]=row['problem_statement']
            print(f'{name}: {sum(map(len,groups.values()))} rows verified',flush=True)
    assert len(texts)==500
    args.out.parent.mkdir(parents=True,exist_ok=True)
    temporary=args.out.with_suffix('.partial')
    with temporary.open('wb') as output, gzip.GzipFile(filename='',mode='wb',fileobj=output,mtime=0) as compressed:
        for task_id,text in texts.items():
            compressed.write(pack({'task_id':task_id,'text':text})+b'\n')
    temporary.replace(args.out)
    proof={'owner_dataset':source,'dataset_revision':revision,'manifest_revision':cloud_revision,'source':'S',
           'prompts':len(texts),'raw_row_hashes_matched':len(texts),'shards':len(by_shard),
           'output_sha256':hashlib.sha256(args.out.read_bytes()).hexdigest(),'temporary_shards_removed':True}
    args.out.with_suffix('.audit.json').write_text(json.dumps(proof,indent=2)+'\n')
    print(proof)


if __name__=='__main__': main()
