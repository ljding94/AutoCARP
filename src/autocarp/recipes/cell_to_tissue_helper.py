#!/usr/bin/env python
"""Capture the pinned cell-to-tissue stage commands without running them.

This file is executed by the *carputils* Python, not by AutoCARP's own
environment. It imports the pinned upstream ``run.py``, replaces its job and
mesh generation with capture stubs, and writes the resolved commands as JSON.
It never launches mesher, bench, or openCARP.
"""

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import sys


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def clean_command(command) -> list[str]:
    """Match carputils.divertoutput.call's argument normalization.

    carputils passes commands as argument lists but strips quote characters
    from arguments that start with a quote. The upstream physics options use
    this for names such as ``"Intracellular domain"``.
    """
    cleaned = []
    for item in command:
        text = str(item)
        if text.startswith('"') or text.startswith("'"):
            text = text.replace("'", "").replace('"', "")
        cleaned.append(text)
    return cleaned


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--example", required=True, help="Pinned upstream run.py")
    parser.add_argument("--output", required=True, help="Destination JSON file")
    parser.add_argument("--variant", required=True, choices=["default", "sv_init"])
    parser.add_argument("--model", default="DrouhardRoberge")
    parser.add_argument("--bcl", type=int, default=500)
    parser.add_argument("--npls", type=int, default=10)
    parser.add_argument("--mesh-dirname", default="tissue")
    args = parser.parse_args(argv)

    from carputils import mesh, settings

    captured: dict[str, object] = {"mesh": None, "cell": None, "tissue": None}

    def capture_mesh(geom, dirname=None, rootdir="meshes"):
        meshname = os.path.join(rootdir, args.mesh_dirname, "block")
        captured["mesh"] = {
            "meshname": meshname,
            "command": [settings.execs.MESHER]
            + list(geom.mesher_opts(meshname)),
        }
        return meshname

    class CaptureJob:
        ID = "tissue"

        def mkdir(self, *args, **kwargs):
            pass

        def bench(self, cmd, *args, **kwargs):
            captured["cell"] = [settings.execs.BENCH] + list(cmd)

        def carp(self, cmd, *args, **kwargs):
            captured["tissue"] = list(cmd)

        def meshalyzer(self, *args, **kwargs):
            pass

    mesh.generate = capture_mesh

    spec = importlib.util.spec_from_file_location("pinned_cell_to_tissue", args.example)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot import pinned example: {args.example}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    run_argv = [
        "--dry-run",
        "--ID",
        "tissue",
        "--model",
        args.model,
        "--bcl",
        str(args.bcl),
        "--npls",
        str(args.npls),
    ]
    if args.variant == "sv_init":
        run_argv += ["--init-method", "sv_init"]
    module.run(run_argv, job=CaptureJob())

    # The upstream example only writes vm.igb. Add Cai as a global state-vector
    # output to the tissue command only; bench must not receive these options.
    captured["tissue"] = list(captured["tissue"]) + [
        "-num_gvecs", "1",
        "-gvec[0].name", "Cai",
        "-gvec[0].ID[0]", "Cai",
        "-gvec[0].units", "uM",
    ]

    for key in ("mesh", "cell", "tissue"):
        value = captured[key]
        if value is None:
            continue
        if isinstance(value, dict):
            value["command"] = clean_command(value["command"])
        else:
            captured[key] = clean_command(value)

    import carputils

    carputils_init = Path(carputils.__file__).resolve()
    carputils_dir = carputils_init.parent
    result = {
        "variant": args.variant,
        "example": {
            "path": str(Path(args.example).resolve()),
            "sha256": sha256_file(args.example),
        },
        "carputils": {
            "python": sys.executable,
            "module": str(carputils_init),
            "package_version": importlib.metadata.version("carputils"),
            "tools_sha256": sha256_file(carputils_dir / "tools.py"),
            "init_sha256": sha256_file(carputils_init),
            "settings": os.environ.get("CARPUTILS_SETTINGS"),
        },
        "executables": {
            "openCARP": str(settings.execs.CARP),
            "bench": str(settings.execs.BENCH),
            "mesher": str(settings.execs.MESHER),
        },
        "captured": captured,
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as error:  # pragma: no cover - reported through stderr
        print(f"cell-to-tissue helper failed: {error}", file=sys.stderr)
        raise
