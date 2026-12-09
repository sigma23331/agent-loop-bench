# Executed only after the agent has been quiesced, before hidden tests upload.
import hashlib,json,os,tarfile,time
from pathlib import Path
import sys
base=json.load(sys.stdin)
root=Path('/app');out=Path('/logs/artifacts')
if out.is_symlink():raise RuntimeError('artifact directory is a symlink')
out.mkdir(parents=True,exist_ok=True)
current={};omitted=[]
for p in root.rglob('*'):
 relative=str(p.relative_to(root))
 if any(part in ('.git','.claude','.codex','.opencode') for part in p.relative_to(root).parts):
  if p.is_file() or p.is_symlink():omitted.append(relative)
  continue
 if p.is_symlink():
  current[relative]={'kind':'symlink','target':os.readlink(p)}
 elif p.is_file():
  current[relative]={'kind':'file','sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'mode':p.stat().st_mode&0o777,'bytes':p.stat().st_size}
changed={k:v for k,v in current.items() if v!=base.get(k)}
deleted=sorted(set(base)-set(current))
manifest={'format':'souin-submission-delta-v1','changed':changed,'deleted':deleted,'omitted_nonproduct_metadata':omitted,'captured_after_agent_quiescence':True,'captured_before_verifier_upload':True}
with tarfile.open(out/'submission.tar.gz','w:gz') as archive:
 for relative in sorted(changed):archive.add(root/relative,arcname=relative,recursive=False)
(out/'submission-manifest.json').write_text(json.dumps(manifest,indent=2))
print(json.dumps({'changed_files':len(changed),'deleted_files':len(deleted),'archive_bytes':(out/'submission.tar.gz').stat().st_size,'manifest_sha256':hashlib.sha256((out/'submission-manifest.json').read_bytes()).hexdigest()}))
