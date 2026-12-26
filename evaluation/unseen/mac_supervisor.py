"""Detach one manager-released Mac phase. Never restart a failed slot."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import time
from evaluation.unseen.five_model import PHASES, binding, load, prefix, require


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=PHASES)
    parser.add_argument("root", type=Path)
    parser.add_argument("config", type=Path)
    parser.add_argument("--release-sha256", required=True)
    args = parser.parse_args()
    require(sys.platform == "darwin", "Mac only")
    os.umask(0o077)
    root = args.root.resolve(strict=True)
    plan = load(root / "plan.json")
    require(
        plan["phase"] == args.phase and plan["inventory"]["platform"] == "darwin",
        "phase mismatch",
    )
    binding(root, plan, args.release_sha256)
    done = prefix(root, plan["slots"], args.release_sha256)
    require(
        len(done) < len(plan["slots"])
        and not any((root / p).exists() for p in ("complete.json", "STOP")),
        "closed phase",
    )
    log = root / f"supervisor-{time.time_ns()}.log"
    with log.open("xb") as output:
        proc = subprocess.Popen(
            [
                "/usr/bin/caffeinate",
                "-i",
                sys.executable,
                "-B",
                "-u",
                "-m",
                "evaluation.unseen.five_model",
                args.phase,
                str(root),
                str(args.config.resolve(strict=True)),
                "--release-sha256",
                args.release_sha256,
            ],
            env={
                "HOME": str(Path.home()),
                "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
                "LANG": "en_US.UTF-8",
                "PYTHONDONTWRITEBYTECODE": "1",
            },
            cwd=Path(__file__).resolve().parents[2],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
        )
    print(proc.pid, log, flush=True)


if __name__ == "__main__":
    main()
