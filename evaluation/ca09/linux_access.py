"""Linux Landlock project isolation (ABI >= 3), applied before agent exec.

This restricts filesystem access; network and readable files outside the project
remain available, as in the macOS comparison. It is not a hostile-code sandbox.
"""
import ctypes
import json
import os
from pathlib import Path
import platform
import sys

EXECUTE = 1 << 0
WRITE_FILE = 1 << 1
READ_FILE = 1 << 2
READ_DIR = 1 << 3
REFER = 1 << 13
TRUNCATE = 1 << 14
HANDLED = (1 << 15) - 1
READ = EXECUTE | READ_FILE | READ_DIR
FILE = EXECUTE | WRITE_FILE | READ_FILE | TRUNCATE


class Ruleset(ctypes.Structure):
    _fields_ = [('handled_access_fs', ctypes.c_uint64)]


class Beneath(ctypes.Structure):
    _pack_ = 1
    _fields_ = [('allowed_access', ctypes.c_uint64), ('parent_fd', ctypes.c_int32)]


def outside_paths(root):
    """Grant siblings on the path to root, never a readable ancestor of root."""
    root = Path(root).resolve()
    if root == Path('/'):
        raise ValueError('Project isolation root must not be /')
    parent = Path('/')
    for component in root.parts[1:]:
        child = parent / component
        for sibling in parent.iterdir():
            resolved = sibling.resolve()
            if sibling == child or resolved == root or root in resolved.parents or resolved in root.parents:
                continue
            yield sibling
        parent = child


def restrict(policy):
    if sys.platform != 'linux' or platform.machine() not in ('aarch64', 'x86_64'):
        raise RuntimeError('Tested syscall numbering requires Linux aarch64 or x86_64')
    libc = ctypes.CDLL(None, use_errno=True)

    def checked(result):
        if result < 0:
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code))
        return result

    abi = checked(libc.syscall(444, 0, 0, 1))
    if abi < 3:
        raise RuntimeError('Landlock ABI >= 3 is required; refusing unrestricted execution')
    attr = Ruleset(HANDLED)
    ruleset = checked(libc.syscall(444, ctypes.byref(attr), ctypes.sizeof(attr), 0))

    def allow(path, rights):
        path = Path(path)
        fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        try:
            if not path.is_dir():
                rights &= FILE
            rule = Beneath(rights, fd)
            checked(libc.syscall(445, ruleset, 1, ctypes.byref(rule), 0))
        finally:
            os.close(fd)

    try:
        root = Path(policy['project']).resolve()
        for parent in [root, *root.parents]:
            allow(parent, READ_DIR)
        for path in outside_paths(root):
            try:
                allow(path, READ)
            except (FileNotFoundError, PermissionError):
                # Unreadable or disappearing host files cannot expose project data.
                continue
        for path in policy['read']:
            allow(path, READ)
        for path in policy['write']:
            allow(path, HANDLED)
        for name in ('/dev/null', '/dev/urandom', '/dev/random', '/dev/tty'):
            if Path(name).exists():
                allow(name, FILE)
        checked(libc.prctl(38, 1, 0, 0, 0))  # PR_SET_NO_NEW_PRIVS
        checked(libc.syscall(446, ruleset, 0))
    finally:
        os.close(ruleset)


if __name__ == '__main__':
    with open(sys.argv[1]) as stream:
        policy = json.load(stream)
    command = sys.argv[2:]
    if not command:
        raise SystemExit('Missing command')
    restrict(policy)
    os.execvpe(command[0], command, os.environ)
