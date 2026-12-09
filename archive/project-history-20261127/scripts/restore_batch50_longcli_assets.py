"""Retain all original Docker COPY documentation/assets when migrating LongCLI."""
import hashlib,json,shlex,sys
from pathlib import Path
import yaml
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R));from scripts import batch50_native as b
for ident in sys.argv[1:]:
 task=b.TASKS/ident;case=b.read(task/'preflight-case.json');prov=b.read(task/'provenance.json');source=Path(prov['source_directory']);spec=b.read(task/'tests/batch-spec.json');project=spec['project'];extras=[]
 for line in (source/'Dockerfile').read_text().splitlines():
  parts=shlex.split(line)
  if parts and parts[0]=='COPY':
   src=parts[1];dst=parts[2]
   if src==project:continue
   if not (source/src).exists():raise RuntimeError('Missing original asset '+src)
   assert Path(dst).name==Path(src).name,(src,dst)
   p=source/src;extras.extend(p.rglob('*') if p.is_dir() else [p])
 if not extras:continue
 b.archive(source,task/'environment/context.tar.gz',extras);p=task/'environment/Dockerfile';text=p.read_text()
 if 'COPY context.tar.gz' not in text:
  text=text.replace('COPY starter.tar.gz /tmp/starter.tar.gz\n','COPY starter.tar.gz /tmp/starter.tar.gz\nCOPY context.tar.gz /tmp/context.tar.gz\n').replace(' && rm /tmp/starter.tar.gz && chown',' && tar xzf /tmp/context.tar.gz -C /app && rm /tmp/starter.tar.gz /tmp/context.tar.gz && chown');p.write_text(text)
 assets={str(Path('/app')/q.relative_to(source)):b.sha(q) for q in extras if q.is_file()};case['original_public_assets_sha256']=assets;b.write(task/'preflight-case.json',case)
 tag='hb__b50-'+hashlib.sha256(ident.encode()).hexdigest()[:16]+':local';compose=yaml.safe_load((task/'environment/docker-compose.yaml').read_text());compose['services']['main']['image']=tag;(task/'environment/docker-compose.yaml').write_text(yaml.safe_dump(compose,sort_keys=False))
 command=['docker','compose','--project-name','b50-assets-'+hashlib.sha256(ident.encode()).hexdigest()[:12],'-f',str(task/'environment/docker-compose.yaml'),'build'];r=b.run(command,timeout=180)
 code='import hashlib,json;from pathlib import Path;expected='+repr(assets)+';actual={p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in expected};assert actual==expected;print(json.dumps(actual))'
 probe=b.docker('run','--rm','--network','none','--user','1000:1000','--entrypoint',case['python'],tag,'-c',code,timeout=60)
 rev=R/'resources/batch50/task-revisions'/ident;rev.mkdir(parents=True,exist_ok=True);b.write(rev/'original-assets.json',{'original_asset_sha256':assets,'image_probe_sha256':json.loads(probe.stdout),'original_task_code_and_tests_unchanged':True,'adaptation':'Original Dockerfile public instruction/assets restored to original /app paths.','model_calls':0});b.docker('image','rm',tag,check=False);print('ORIGINAL_ASSETS_VERIFIED',ident,len(assets),flush=True)
