"""Extract a digest-pinned public openCARP ARM64 runtime without a Docker daemon.

This is a local-user runtime installation, not a container security boundary.
Only the simulator tree, examples and shared-library files are extracted.
"""
import concurrent.futures
import hashlib
import json
from pathlib import Path, PurePosixPath
import tarfile
import urllib.request

REGISTRY = 'https://docker.opencarp.org/v2/opencarp/opencarp/'
MANIFEST = 'sha256:fa0f280d871ab6010b3817a4d42b6f889abc1afc08bad87c9e3256338ffd406f'
AUTH = 'https://git.opencarp.org/jwt/auth?service=container_registry&scope=repository:opencarp/opencarp:pull'


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return 'sha256:' + h.hexdigest()


def install(destination):
    root = Path(destination).resolve()
    root.mkdir(parents=True, exist_ok=True)
    cache = root / 'blobs'
    cache.mkdir(exist_ok=True)
    token = json.load(urllib.request.urlopen(AUTH, timeout=30))['token']

    def request(tail):
        return urllib.request.Request(REGISTRY + tail, headers={
            'Authorization': 'Bearer ' + token,
            'Accept': 'application/vnd.oci.image.manifest.v1+json'})

    with urllib.request.urlopen(request('manifests/' + MANIFEST), timeout=30) as stream:
        raw = stream.read()
    if 'sha256:' + hashlib.sha256(raw).hexdigest() != MANIFEST:
        raise ValueError('Manifest checksum mismatch')
    manifest = json.loads(raw)
    (root / 'manifest.json').write_bytes(raw)

    def fetch(layer):
        path = cache / layer['digest'].split(':')[1]
        if not path.exists() or digest(path) != layer['digest']:
            partial = path.with_suffix('.partial')
            with urllib.request.urlopen(request('blobs/' + layer['digest']), timeout=120) as src, partial.open('wb') as dst:
                while block := src.read(1024 * 1024):
                    dst.write(block)
            if digest(partial) != layer['digest']:
                raise ValueError('Layer checksum mismatch')
            partial.replace(path)
        print('Verified layer', layer['digest'], flush=True)
        return path

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        layers = list(pool.map(fetch, manifest['layers']))
    tree = root / 'root'
    tree.mkdir(exist_ok=True)
    extracted = 0
    for path in layers:
        with tarfile.open(path) as archive:
            for member in archive:
                name = str(PurePosixPath(member.name.removeprefix('./')))
                selected = name.startswith(('usr/local/lib/opencarp/', 'openCARP/examples/'))
                selected |= name.startswith('usr/lib/aarch64-linux-gnu/') and '.so' in PurePosixPath(name).name
                if not selected or member.isdev():
                    continue
                # Absolute system-library convenience links are not needed for
                # execution and must never point out of the extracted tree.
                if (member.issym() or member.islnk()) and member.linkname.startswith('/'):
                    continue
                # Python's data filter rejects path escapes and unsafe links.
                archive.extract(member, tree, filter='data')
                extracted += 1
    print('Extracted', extracted, 'runtime entries', flush=True)
    (root / 'identity.json').write_text(json.dumps({
        'registry': REGISTRY, 'tag_for_reference': 'v20-0', 'manifest': MANIFEST,
        'architecture': 'linux/arm64', 'extracted_entries': extracted,
        'limitations': 'Extracted executable runtime, not a container sandbox. Build identity must be verified before use.'}, indent=2) + '\n')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination')
    install(parser.parse_args().destination)
