import hashlib,json,gzip
from pathlib import Path
import sys,re
prod=Path(sys.argv[1]);path=Path(sys.argv[2])
prompts={r['task_id']:r['text'] for f in ['denovo-recovered','smith-prompts'] for r in map(json.loads,gzip.open(path/(f+'.jsonl.gz')))}
draw=[]
for f in sorted(prod.glob('batch-??.jsonl')):
 rows=list(map(json.loads,f.read_text().splitlines()))
 for source in 'DS':
  rank=lambda r:hashlib.sha256(('diverse-difficulty-v1|'+r['task_id']).encode()).hexdigest()
  for r in sorted((r for r in rows if r['source']==source),key=rank)[:3]:
   text=prompts[r['task_id']]; seq=len(draw)+1
   heads=[l.strip().lstrip('#').strip() for l in text.splitlines() if l.startswith(('#','**')) and 'Overview' not in l][:14]
   summary=' '.join(text.split())[:470]
   print(seq,source,r['repo'],len(text),summary[:370],str(heads)[:390])
   draw.append({'seq':seq,'source':source,'task_id':r['task_id'],'batch':f.stem,'sample_hash':rank(r),'text_sha256':hashlib.sha256(text.encode()).hexdigest()})
(path/'difficulty-draw.json').write_text(json.dumps(draw,indent=2))
