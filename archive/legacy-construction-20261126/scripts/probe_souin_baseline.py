#!/usr/bin/env python3
"""Run every supplied Go test package in a Souin snapshot without networking.

Nested modules are separate invocations. Production-only broken generated
examples are reported separately by preparation; they are not called tests.
"""
import argparse,json,subprocess
from pathlib import Path

IMAGE='agent-loop-pilot-lock:36f90f5302feedca0fe35cc490c885ed06f48577fe790bb6dee8bfa61c702a69'
def packages(root):
    modules=[root]+sorted(p.parent for p in root.rglob('go.mod') if p.parent!=root and 'vendor' not in p.parts and '.git' not in p.parts)
    result=[]
    for module in modules:
        dirs=set()
        for test in module.rglob('*_test.go'):
            if any(p in ('vendor','.git') for p in test.relative_to(module).parts):continue
            if any(parent!=module and (parent/'go.mod').exists() for parent in test.parents if parent!=root.parent and parent.is_relative_to(module)):continue
            dirs.add('./'+str(test.parent.relative_to(module)))
        if dirs:result.append({'module':str(module.relative_to(root)), 'packages':sorted(dirs)})
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--image',default=IMAGE);a=p.parse_args()
    source=a.source.resolve();output=a.output.resolve();output.mkdir(parents=True,exist_ok=True)
    plan=packages(source);(output/'plan.json').write_text(json.dumps(plan,indent=2))
    commands=[]
    for entry in plan:
        name=entry['module'].replace('/','_').replace('.','root')
        commands.extend([f'echo TESTING {name}',f'cd /src/{entry["module"]}',f'go test -mod=readonly -count=1 -timeout=180s -json -coverpkg=github.com/darkweak/souin/... -coverprofile=/evidence/{name}.cover '+ ' '.join(entry['packages'])+f' > /evidence/{name}.jsonl 2> /evidence/{name}.stderr',f'echo "$?" > /evidence/{name}.exit'])
    docker=['docker','run','--rm','--network=none','--name','souin-baseline-matrix','-v',f'{source}:/src:ro','-v',f'{output}:/evidence','-e','GOTOOLCHAIN=local','-e','GOPROXY=off','-e','GOSUMDB=off',a.image,'sh','-c','\n'.join(commands)]
    return subprocess.call(docker)
if __name__=='__main__':raise SystemExit(main())
