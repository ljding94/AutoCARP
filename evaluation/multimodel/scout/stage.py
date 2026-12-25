"""Transfer one pinned file at a time without copying any HF credentials."""

from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
from prepare import REPO, REV, sha

os.umask(0o077)
payload = Path(sys.argv[1]).resolve()
dest = "/home/ldq/Work/AutoCARP/runs/ca19-scout-payload.1"
manifest = json.loads((payload / "payload.json").read_text())
if manifest["repo"] != REPO or manifest["revision"] != REV:
    raise ValueError("Wrong release")
for name, digest in manifest["hashes"].items():
    if sha(payload / name) != digest:
        raise ValueError(name)
# Check the existing campaign on Spark before staging even the first shard.
completed = subprocess.check_output(
    ["ssh", "Spark", "cd ~/Work/AutoCARP/runs && python3 -"],
    input=(payload / "audit_spark_continuation.py").read_bytes(),
)
if json.loads(completed)["state"] != "verified":
    raise RuntimeError("Wait for verified Nemotron results")
subprocess.run(
    ["ssh", "Spark", f"umask 077 && mkdir {dest} && mkdir {dest}/model"], check=True
)
subprocess.run(
    ["rsync", "-a", "--exclude=__pycache__", str(payload) + "/", f"Spark:{dest}/"],
    check=True,
)
for name in json.loads((payload / "weights.json").read_text()):
    if Path(name).name != name:
        raise ValueError(name)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            ["hf", "download", REPO, name, "--revision", REV, "--local-dir", tmp],
            check=True,
        )
        subprocess.run(
            ["rsync", "-a", str(Path(tmp) / name), f"Spark:{dest}/model/"], check=True
        )
subprocess.run(
    ["ssh", "Spark", f"cd {dest} && python3 prepare.py --verify"], check=True
)
