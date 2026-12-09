"""Restore a public Linux/amd64 image from digest-verified local OCI blobs."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import fcntl
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from time import sleep

import httpx

REGISTRIES = {
    'ghcr.io': ('https://ghcr.io', 'https://ghcr.io/token', 'ghcr.io'),
    'docker.io': ('https://registry-1.docker.io', 'https://auth.docker.io/token', 'registry.docker.io'),
}
WORK = Path('/private/tmp/agent-loop-batch100-work/registry')
OCI_TYPES = ', '.join([
    'application/vnd.oci.image.index.v1+json',
    'application/vnd.oci.image.manifest.v1+json',
    'application/vnd.docker.distribution.manifest.list.v2+json',
    'application/vnd.docker.distribution.manifest.v2+json',
])
DIGEST = re.compile(r'sha256:[a-f0-9]{64}')
IMAGE = re.compile(r'(?:(ghcr\.io|docker\.io)/)?([a-z0-9._-]+/[a-z0-9./_-]+):([a-zA-Z0-9._-]+)')


def digest_name(digest):
    if not DIGEST.fullmatch(digest):
        raise ValueError('Invalid digest in OCI manifest')
    return digest.split(':')[1]


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()


def verify_bytes(value, digest):
    if hashlib.sha256(value).hexdigest() != digest_name(digest):
        raise ValueError('Registry object does not match the declared SHA-256')


def get(client, url, headers=None):
    for attempt in range(3):
        try:
            return client.get(url, headers=headers).raise_for_status()
        except httpx.HTTPError:
            if attempt == 2:
                raise
            sleep(1 + attempt)


def authorization(client, registry, repo):
    _, auth, service = REGISTRIES[registry]
    token = get(client, f'{auth}?service={service}&scope=repository:{repo}:pull').json()['token']
    return {'Authorization': f'Bearer {token}', 'Accept': OCI_TYPES}


def spec(client, registry, repo, tag, pinned):
    headers = authorization(client, registry, repo)
    uri = f'{REGISTRIES[registry][0]}/v2/{repo}'
    answer = get(client, f'{uri}/manifests/{pinned or tag}', headers)
    digest = pinned or answer.headers['docker-content-digest']
    verify_bytes(answer.content, digest)
    platform = answer.json()
    if 'manifests' in platform:
        target = next(item for item in platform['manifests']
                      if item.get('platform', {}).get('os') == 'linux'
                      and item.get('platform', {}).get('architecture') == 'amd64')
        digest = target['digest']
        answer = get(client, f'{uri}/manifests/{digest}', headers)
        verify_bytes(answer.content, digest)
    return uri, headers, digest, answer.content


def get_blob(client, uri, headers, description, refresh):
    digest = description['digest']
    size = description['size']
    safe = digest_name(digest)
    parent = WORK / 'blobs/sha256'
    parent.mkdir(parents=True, exist_ok=True)
    destination = parent / safe
    partial = destination.with_suffix('.partial')
    with destination.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if destination.is_file():
            return destination
        short_attempts = 0
        while True:
            done = partial.stat().st_size if partial.is_file() else 0
            if done == size:
                break
            request = dict(headers)
            if done:
                request['Range'] = f'bytes={done}-'
            try:
                with client.stream('GET', f'{uri}/blobs/{digest}', headers=request) as response:
                    response.raise_for_status()
                    if done and (response.status_code != 206 or not response.headers.get(
                            'Content-Range', '').startswith(f'bytes {done}-')):
                        raise ValueError(f'Registry ignored byte resume for {digest}')
                    with partial.open('ab') as target:
                        for block in response.iter_raw(chunk_size=1024 * 1024):
                            if target.tell() + len(block) > size:
                                raise ValueError(f'Layer bytes exceed descriptor size: {digest}')
                            target.write(block)
                if partial.stat().st_size == done:
                    raise ValueError(f'Registry stopped at byte {done} for {digest}')
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                short_attempts += 1
                if short_attempts >= 5:
                    raise
                if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 401:
                    headers = refresh()
                sleep(short_attempts)
        if partial.stat().st_size != size:
            raise ValueError(f'Incomplete registry object: {digest}')
        with partial.open('rb') as data:
            if hashlib.file_digest(data, 'sha256').hexdigest() != safe:
                raise ValueError(f'OCI blob checksum mismatch: {digest}')
        partial.replace(destination)
    return destination


def put_bytes(archive, path, data):
    item = tarfile.TarInfo(path)
    item.size = len(data)
    item.mode = 0o644
    archive.addfile(item, io.BytesIO(data))


def pull(image, pinned=None):
    match = IMAGE.fullmatch(image)
    if not match:
        raise ValueError('Use a tagged public GHCR or Docker Hub image')
    registry, repo, tag = match.groups()
    registry = registry or 'docker.io'
    if pinned:
        digest_name(pinned)
    timeout = httpx.Timeout(55)
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        uri, headers, manifest_digest, manifest_raw = spec(client, registry, repo, tag, pinned)
        manifest = json.loads(manifest_raw)
        with ThreadPoolExecutor(max_workers=3) as pool:
            descriptors = [manifest['config'], *manifest['layers']]
            blobs = list(pool.map(lambda item: get_blob(
                client, uri, headers, item, lambda: authorization(client, registry, repo),
            ), descriptors))
    config = json.loads(blobs[0].read_text())
    if (config['os'], config['architecture']) != ('linux', 'amd64'):
        raise ValueError('Expected linux/amd64')
    manifest_rel = 'blobs/sha256/' + digest_name(manifest_digest)
    index = {'schemaVersion': 2, 'manifests': [{
        'mediaType': manifest.get('mediaType', 'application/vnd.oci.image.manifest.v1+json'),
        'digest': manifest_digest,
        'size': len(manifest_raw),
        'annotations': {'org.opencontainers.image.ref.name': image},
        'platform': {'architecture': 'amd64', 'os': 'linux'},
    }]}
    docker_manifest = [{
        'Config': f'blobs/sha256/{blobs[0].name}', 'RepoTags': [image],
        'Layers': [f'blobs/sha256/{item.name}' for item in blobs[1:]],
    }]
    with TemporaryDirectory(prefix='docker-load-', dir=WORK) as scratch:
        path = Path(scratch) / 'image.tar'
        with tarfile.open(path, 'w') as archive:
            put_bytes(archive, 'oci-layout', encode({'imageLayoutVersion': '1.0.0'}))
            put_bytes(archive, 'index.json', encode(index))
            put_bytes(archive, 'manifest.json', encode(docker_manifest))
            put_bytes(archive, manifest_rel, manifest_raw)
            for item in set(blobs):
                archive.add(item, arcname=f'blobs/sha256/{item.name}')
        subprocess.run(['docker', 'image', 'load', '--input', path], check=True, timeout=420)
    content = subprocess.check_output(
        ['docker', 'image', 'inspect', manifest_digest], text=True, timeout=45,
    )
    local = json.loads(content)[0]
    if local['RootFS']['Layers'] != config['rootfs']['diff_ids']:
        raise ValueError('Imported rootfs differs from the published configuration')
    result = {'image': image, 'platform': 'linux/amd64', 'oci_manifest': manifest_digest,
              'config': manifest['config']['digest'], 'local_image_id': local['Id'],
              'layers': [entry['digest'] for entry in manifest['layers']]}
    write = WORK / 'manifests' / repo.rsplit('/', 1)[-1]
    write.parent.mkdir(parents=True, exist_ok=True)
    write.with_suffix('.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image')
    parser.add_argument('--digest')
    args = parser.parse_args()
    pull(args.image, args.digest)


if __name__ == '__main__':
    main()
