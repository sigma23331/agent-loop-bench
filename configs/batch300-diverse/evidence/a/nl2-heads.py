"""Resolve public GHCR image metadata without fetching image layers."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import sys

REGISTRY = 'ghcr.io'
PREFIX = 'multimodal-art-projection/nl2repobench/'
ACCEPT = ', '.join(['application/vnd.oci.image.index.v1+json', 'application/vnd.oci.image.manifest.v1+json',
                    'application/vnd.docker.distribution.manifest.list.v2+json',
                    'application/vnd.docker.distribution.manifest.v2+json'])


def head(tag):
    namespace = PREFIX + tag.lower()
    endpoint = f'https://{REGISTRY}/token?service={REGISTRY}&scope=repository:{namespace}:pull'
    token_request = subprocess.run(['curl', '-fsSL', '--retry', '1', '--max-time', '15', endpoint], capture_output=True)
    if token_request.returncode:
        return tag, {'image': f'{REGISTRY}/{namespace}:1.0', 'status': 'token_unavailable'}
    token = json.loads(token_request.stdout)['token']
    config = f'header = "Authorization: Bearer {token}"\n'
    result = subprocess.run(['curl', '--config', '-', '-sSLI', '--retry', '1', '--max-time', '18',
                             '-H', 'Accept: ' + ACCEPT,
                             f'https://{REGISTRY}/v2/{namespace}/manifests/1.0'],
                            input=config, capture_output=True, text=True)
    fields = {line.partition(':')[0].lower(): line.partition(':')[2].strip()
              for line in result.stdout.splitlines() if ':' in line}
    digest = fields.get('docker-content-digest', '')
    statuses = [line.split()[1] for line in result.stdout.splitlines() if line.startswith('HTTP/')]
    status = statuses[-1] if statuses else 'missing'
    record = {'image': f'{REGISTRY}/{namespace}:1.0', 'status': status,
              'content_type': fields.get('content-type'), 'registry_date': fields.get('date')}
    if status == '200' and re.fullmatch(r'sha256:[a-f0-9]{64}', digest):
        record['digest'] = digest
        record['pinned'] = f'{REGISTRY}/{namespace}@{digest}'
    return tag, record


def main():
    tags = Path(sys.argv[1]).read_text().splitlines()
    assert all(re.fullmatch(r'[A-Za-z0-9_.-]+', tag) for tag in tags)
    with ThreadPoolExecutor(max_workers=8) as workers:
        evidence = dict(workers.map(head, tags))
    Path(sys.argv[2]).write_text(json.dumps(evidence, indent=2) + '\n')
    print('GHCR HEAD digests:', sum('digest' in item for item in evidence.values()), '/', len(tags))


if __name__ == '__main__':
    main()
