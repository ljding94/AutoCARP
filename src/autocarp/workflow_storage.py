"""Atomic workflow receipts and detectable immutable simulation trees."""
from contextlib import contextmanager
import fcntl
import json
from pathlib import Path

from autocarp.science import ScienceError, fingerprint
from autocarp.study_contract import SEAL_NAME


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    import tempfile
    fd, name = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    temporary = Path(name)
    import os
    with os.fdopen(fd, 'w') as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write('\n')
        stream.flush()
        import os
        os.fsync(stream.fileno())
    temporary.replace(path)


def hashes(root, exclude_seal=False):
    root = Path(root)
    result = {}
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            raise ScienceError('Managed simulation trees cannot contain symlinks: ' + str(path))
        if path.is_file() and not (exclude_seal and path == root / SEAL_NAME):
            result[path.relative_to(root).as_posix()] = fingerprint(path)['sha256']
    return result


def seal(root):
    root = Path(root)
    write_json(root / SEAL_NAME, {'schema_version': 1, 'files': hashes(root, True)})
    return fingerprint(root / SEAL_NAME)


def verify_seal(root, receipt):
    root = Path(root)
    marker = root / SEAL_NAME
    if not marker.is_file() or fingerprint(marker)['sha256'] != receipt['sha256']:
        raise ScienceError('Simulation seal changed or is missing: ' + str(root))
    if hashes(root, True) != json.loads(marker.read_text())['files']:
        raise ScienceError('Simulation evidence changed after completion: ' + str(root))


@contextmanager
def locked(root):
    root = Path(root)
    if root.is_symlink():
        raise ScienceError('Workflow workspace must not be a symlink')
    root.mkdir(parents=True, exist_ok=True)
    with (root / '.workflow.lock').open('a') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ScienceError('Workflow is busy; inspect status and wait for its current action') from error
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)
