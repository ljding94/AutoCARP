"""Run one isolated interpreter, requiring explicit read or permission evidence."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys

SCRIPT = """
import errno, hashlib, json, sys
records=[]
for target in json.loads(sys.argv[1]):
    try:
        with open(target,'rb') as f:
            records.append(hashlib.sha256(f.read(4096)).hexdigest())
    except PermissionError as error:
        if error.errno not in (errno.EACCES, errno.EPERM):
            raise
        records.append(errno.errorcode[error.errno])
print(json.dumps(records))
"""


def verify(prefix, targets, python=sys.executable, env=None):
    if not any(ok for _, _, ok in targets) or not any(not ok for _, _, ok in targets):
        raise ValueError("Positive and negative controls required")
    paths = []
    expected = []
    for label, target, allowed in targets:
        path = Path(target).resolve(strict=True)
        if not path.is_file():
            raise ValueError(f"Expected regular file for {label}")
        with path.open("rb") as f:
            expected.append(hashlib.sha256(f.read(4096)).hexdigest())
        paths.append(str(path))
    result = subprocess.run(
        [*prefix, python, "-I", "-S", "-c", SCRIPT, json.dumps(paths)],
        env=env,
        capture_output=True,
        timeout=45,
        check=True,
    )
    observed = json.loads(result.stdout)
    if not isinstance(observed, list) or len(observed) != len(paths):
        raise ValueError("Incomplete isolation response")
    records = []
    for (label, _, allowed), outcome, digest in zip(targets, observed, expected):
        readable = outcome == digest
        if not readable and outcome not in ("EACCES", "EPERM"):
            raise ValueError(f"Invalid probe result for {label}")
        records.append(
            dict(
                target=label,
                expected_readable=allowed,
                actual_readable=readable,
                evidence="matching_bytes" if readable else outcome,
                passed=readable == allowed,
            )
        )
    return records
