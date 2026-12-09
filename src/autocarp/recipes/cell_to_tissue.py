"""Pinned cell-to-tissue recipe: plan construction and environment checks."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone

RECIPE_ID = "cell-to-tissue"
SCHEMA_VERSION = 1
TUTORIAL_URL = "https://opencarp.org/documentation/examples/02_ep_tissue/03b_study_prep_init"

EXAMPLE_REVISION = "885ef12eda22afe5545d4181e3b189923b54b76f"
EXAMPLE_RUN_PY_SHA256 = "06c342d8d370de960a55d11ec0a1d71b8032f68f000cab4e576f8c0c87623e42"
OPENCARP_RELEASE = "v20.0"
OPENCARP_GIT_HASH = "ffce19513ca90235192fff261160f53167921877"
CARPUTILS_COMMIT = "49bc2a4eabc5efc019aab174142ddf89fda18812"
CARPUTILS_TOOLS_SHA256 = "59817d104bb74befed05f7cbf1f88abb0bf30f8e2b7489e93d291565b2389e63"
CARPUTILS_INIT_SHA256 = "58379e92280b118633455c446f9ff8279bcc2892a7fd9d18a8107fbb724ec4d4"

MODEL = "DrouhardRoberge"
BCL_MS = 500
NPLS = 10
NP = 1
TISSUE_DT_US = 100
TEND_MS = 50
TIMEDT_MS = 10
SPACEDT_MS = 1
VARIANTS = ("default", "sv_init")

ARTIFACT_PATHS = {
    "parameters": "tissue/parameters.par",
    "electrics_log": "tissue/electrics.log",
    "stdout": "stdout.log",
    "stderr": "stderr.log",
    "vm": "tissue/vm.igb",
    "cai": "tissue/Cai.igb",
    "state": "INIT.sv",
    "cell_trace": "Trace_0.dat",
    "cell_trace_header": "DrouhardRoberge_trace_header.txt",
    "cell_fout": "tissue/DrouhardRoberge_bcl_500ms.txt",
}
COMMON_ARTIFACTS = ("parameters", "electrics_log", "stdout", "stderr", "vm", "cai")
SV_INIT_ARTIFACTS = ("state", "cell_trace", "cell_trace_header", "cell_fout")
MESH_ARTIFACTS = (
    "meshes/tissue/block.pts",
    "meshes/tissue/block.elem",
    "meshes/tissue/block.lon",
    "meshes/tissue/block.vpts",
    "meshes/tissue/block.vec",
)
CELL_ARTIFACTS = (
    "INIT.sv",
    "Trace_0.dat",
    "DrouhardRoberge_trace_header.txt",
    "tissue/DrouhardRoberge_bcl_500ms.txt",
)
TISSUE_ARTIFACTS = (
    "tissue/parameters.par",
    "tissue/electrics.log",
    "tissue/vm.igb",
    "tissue/Cai.igb",
)

HELPER = Path(__file__).with_name("cell_to_tissue_helper.py")


class PlanError(RuntimeError):
    """The pinned recipe cannot be resolved in this environment."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_run_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"cell-to-tissue-{stamp}-{uuid.uuid4().hex[:6]}"


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_buildinfo(text: str) -> dict[str, str]:
    """Extract non-secret build fields from ``openCARP -buildinfo``.

    The ``GIT repo`` line is deliberately ignored: upstream CI builds can embed
    a credential in that URL.
    """
    fields = {}
    wanted = {
        "GIT tag": "git_tag",
        "GIT hash": "git_hash",
        "local index bits": "local_index_bits",
        "global index bits": "global_index_bits",
        "real precision": "real_precision",
    }
    for line in text.splitlines():
        match = re.match(r"\*\*\*\s*([^:]+):\s*(.*?)\s*$", line)
        if match and match.group(1) in wanted:
            fields[wanted[match.group(1)]] = match.group(2)
    return fields


def artifact_map(variant: str) -> dict[str, str]:
    keys = list(COMMON_ARTIFACTS)
    if variant == "sv_init":
        keys.extend(SV_INIT_ARTIFACTS)
    return {key: f"{variant}/{ARTIFACT_PATHS[key]}" for key in keys}


def _env_value(*names: str) -> str | None:
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return None


def _resolve_file(path: str | Path, description: str) -> Path:
    resolved = Path(path).expanduser()
    if not resolved.is_file():
        raise PlanError(f"{description} not found: {resolved}")
    return resolved.resolve()


def _absolute(path: str | Path) -> Path:
    """Absolute path without resolving symlinks (venv Pythons are symlinks)."""
    return Path(os.path.abspath(Path(path).expanduser()))


def _resolve_executable(path: str | Path, description: str) -> Path:
    resolved = _absolute(path)
    if not resolved.is_file():
        raise PlanError(f"{description} not found: {resolved}")
    if not os.access(resolved, os.X_OK):
        raise PlanError(f"{description} is not executable: {resolved}")
    return resolved


def resolve_environment(
    *,
    opencarp_root: str | Path | None = None,
    carputils_python: str | Path | None = None,
    carputils_settings: str | Path | None = None,
    example: str | Path | None = None,
) -> dict:
    root_value = opencarp_root or _env_value("AUTOCARP_OPENCARP_ROOT")
    if root_value:
        root = Path(root_value).expanduser().resolve()
    else:
        found = shutil.which("openCARP")
        if not found:
            raise PlanError(
                "openCARP is not on PATH. Set AUTOCARP_OPENCARP_ROOT or pass "
                "--opencarp-root (for example /Users/ldq/opencarp-v20.0/root/usr/local/lib/opencarp)."
            )
        root = _absolute(found).parent.parent

    opencarp = _resolve_executable(root / "bin" / "openCARP", "openCARP executable")
    bench = _resolve_executable(root / "bin" / "bench", "bench executable")
    mesher = _resolve_executable(root / "bin" / "mesher", "mesher executable")

    python_value = carputils_python or _env_value("AUTOCARP_CARPUTILS_PYTHON")
    if not python_value:
        python_value = shutil.which("python") or shutil.which("python3")
    if not python_value:
        raise PlanError(
            "No Python interpreter found for carputils. Set AUTOCARP_CARPUTILS_PYTHON."
        )
    carputils_python = _resolve_executable(python_value, "carputils Python")

    settings_value = (
        carputils_settings
        or _env_value("AUTOCARP_CARPUTILS_SETTINGS", "CARPUTILS_SETTINGS")
    )
    if settings_value:
        settings = _resolve_file(settings_value, "carputils settings")
    else:
        candidates = [
            Path.cwd() / "settings.yaml",
            Path.home() / ".config" / "carputils" / "settings.yaml",
        ]
        settings = next((p.resolve() for p in candidates if p.is_file()), None)
        if settings is None:
            raise PlanError(
                "carputils settings not found. Run cusettings or set "
                "AUTOCARP_CARPUTILS_SETTINGS."
            )

    example_value = example or _env_value("AUTOCARP_EXAMPLE")
    if example_value:
        example_path = _resolve_file(example_value, "pinned example run.py")
    else:
        example_path = _resolve_file(
            root / "share" / "examples" / "02_EP_tissue" / "03B_study_prep_init" / "run.py",
            "pinned example run.py",
        )

    library_dirs = [root / "lib" / "petsc" / "lib", root / "lib" / "sundials" / "lib"]
    library_dirs = [str(path) for path in library_dirs if path.is_dir()]
    environment = {
        "PATH": os.pathsep.join(
            [str(root / "bin"), str(carputils_python.parent), os.environ.get("PATH", "")]
        ),
        "CARPUTILS_SETTINGS": str(settings),
    }
    for variable in ("DYLD_LIBRARY_PATH", "LD_LIBRARY_PATH"):
        previous = os.environ.get(variable)
        entries = list(library_dirs)
        if previous:
            entries.append(previous)
        if entries:
            environment[variable] = os.pathsep.join(entries)

    return {
        "root": root,
        "opencarp": opencarp,
        "bench": bench,
        "mesher": mesher,
        "carputils_python": carputils_python,
        "carputils_settings": settings,
        "example": example_path,
        "environment": environment,
    }


def _probe_opencarp(executable: Path, environment: dict[str, str]) -> dict[str, str]:
    try:
        result = subprocess.run(
            [str(executable), "-buildinfo"],
            env={**os.environ, **environment},
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise PlanError(f"Could not run openCARP -buildinfo: {error}") from error
    if result.returncode != 0:
        raise PlanError(
            f"openCARP -buildinfo exited {result.returncode}: {result.stderr.strip()}"
        )
    build = parse_buildinfo(result.stdout)
    if build.get("git_hash") != OPENCARP_GIT_HASH:
        raise PlanError(
            "openCARP build mismatch: expected "
            f"{OPENCARP_RELEASE} ({OPENCARP_GIT_HASH}), found "
            f"{build.get('git_tag', 'unknown')} ({build.get('git_hash', 'unknown')})."
        )
    return build


def _capture_variant(
    variant: str,
    *,
    environment: dict,
    model: str,
    bcl_ms: int,
    npls: int,
) -> dict:
    with tempfile.TemporaryDirectory(prefix="autocarp-plan-") as temp_dir:
        output = Path(temp_dir) / f"{variant}.json"
        command = [
            str(environment["carputils_python"]),
            "-B",
            str(HELPER),
            "--example",
            str(environment["example"]),
            "--output",
            str(output),
            "--variant",
            variant,
            "--model",
            model,
            "--bcl",
            str(bcl_ms),
            "--npls",
            str(npls),
        ]
        try:
            result = subprocess.run(
                command,
                cwd=temp_dir,
                env={**os.environ, **environment["environment"]},
                capture_output=True,
                text=True,
                timeout=120,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise PlanError(f"Could not resolve the {variant} plan: {error}") from error
        if result.returncode != 0:
            raise PlanError(
                f"Could not resolve the {variant} plan with the carputils Python "
                f"({environment['carputils_python']}): {result.stderr.strip() or result.stdout.strip()}"
            )
        try:
            return json.loads(output.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise PlanError(f"Invalid plan helper output for {variant}: {error}") from error


def _verify_capture(capture: dict, environment: dict, variant: str) -> None:
    if capture["example"]["sha256"] != EXAMPLE_RUN_PY_SHA256:
        raise PlanError(
            f"Pinned example hash mismatch for {environment['example']}: "
            f"expected {EXAMPLE_RUN_PY_SHA256}, found {capture['example']['sha256']}."
        )
    carputils = capture["carputils"]
    if carputils["tools_sha256"] != CARPUTILS_TOOLS_SHA256:
        raise PlanError("carputils tools.py does not match the pinned CA-02 revision.")
    if carputils["init_sha256"] != CARPUTILS_INIT_SHA256:
        raise PlanError("carputils __init__.py does not match the pinned CA-02 revision.")
    expected_executables = {
        "openCARP": environment["opencarp"],
        "bench": environment["bench"],
        "mesher": environment["mesher"],
    }
    for name, expected_path in expected_executables.items():
        captured_path = _absolute(capture["executables"][name])
        if captured_path != expected_path:
            raise PlanError(
                f"carputils settings resolve {name} to {captured_path}, "
                f"but the plan resolved {expected_path}."
            )
    captured = capture["captured"]
    if captured["mesh"] is None or captured["tissue"] is None:
        raise PlanError(f"The {variant} plan is missing its mesh or tissue command.")
    if variant == "sv_init" and captured["cell"] is None:
        raise PlanError("The sv_init plan is missing its single-cell command.")


def _stage(name: str, variant: str, command: list[str], expected: tuple[str, ...], timeout_s: float) -> dict:
    return {
        "name": name,
        "command": [str(part) for part in command],
        "cwd": variant,
        "timeout_s": timeout_s,
        "expected_artifacts": list(expected),
    }


def build_plan(
    *,
    run_id: str | None = None,
    model: str = MODEL,
    bcl_ms: int = BCL_MS,
    npls: int = NPLS,
    opencarp_root: str | Path | None = None,
    carputils_python: str | Path | None = None,
    carputils_settings: str | Path | None = None,
    example: str | Path | None = None,
    stage_timeout_s: float = 300.0,
) -> dict:
    """Resolve the pinned recipe into a side-effect-free execution plan."""
    if model != MODEL:
        raise PlanError(f"Unsupported model {model!r}; CA-03 pins {MODEL!r}.")
    if not isinstance(bcl_ms, int) or isinstance(bcl_ms, bool) or bcl_ms <= 0:
        raise PlanError("bcl must be a positive integer in ms.")
    if not isinstance(npls, int) or isinstance(npls, bool) or npls <= 0:
        raise PlanError("npls must be a positive integer.")
    if stage_timeout_s <= 0:
        raise PlanError("stage timeout must be positive.")

    environment = resolve_environment(
        opencarp_root=opencarp_root,
        carputils_python=carputils_python,
        carputils_settings=carputils_settings,
        example=example,
    )
    build = _probe_opencarp(environment["opencarp"], environment["environment"])

    captures = {
        variant: _capture_variant(
            variant,
            environment=environment,
            model=model,
            bcl_ms=bcl_ms,
            npls=npls,
        )
        for variant in VARIANTS
    }
    for variant, capture in captures.items():
        _verify_capture(capture, environment, variant)

    variants = {}
    for variant in VARIANTS:
        captured = captures[variant]["captured"]
        stages = [
            _stage("mesh", variant, captured["mesh"]["command"], MESH_ARTIFACTS, stage_timeout_s),
        ]
        if variant == "sv_init":
            stages.append(
                _stage("cell", variant, captured["cell"], CELL_ARTIFACTS, stage_timeout_s)
            )
        stages.append(
            _stage("tissue", variant, captured["tissue"], TISSUE_ARTIFACTS, stage_timeout_s)
        )
        variants[variant] = {
            "init_method": "sv_init" if variant == "sv_init" else None,
            "working_directory": variant,
            "stages": stages,
            "artifacts": artifact_map(variant),
        }

    fingerprints = {
        "example_run_py": {
            "path": str(environment["example"]),
            "sha256": EXAMPLE_RUN_PY_SHA256,
        },
        "carputils_settings": {
            "path": str(environment["carputils_settings"]),
            "sha256": sha256_file(environment["carputils_settings"]),
        },
    }
    software = {
        "openCARP": {
            "path": str(environment["opencarp"]),
            "sha256": sha256_file(environment["opencarp"]),
            "release": OPENCARP_RELEASE,
            "git_tag": build.get("git_tag"),
            "git_hash": build.get("git_hash"),
            "build": build,
        },
        "bench": {
            "path": str(environment["bench"]),
            "sha256": sha256_file(environment["bench"]),
        },
        "mesher": {
            "path": str(environment["mesher"]),
            "sha256": sha256_file(environment["mesher"]),
        },
        "carputils": {
            "python": str(environment["carputils_python"]),
            "package_version": captures["default"]["carputils"]["package_version"],
            "commit": CARPUTILS_COMMIT,
            "module": captures["default"]["carputils"]["module"],
            "tools_sha256": captures["default"]["carputils"]["tools_sha256"],
            "init_sha256": captures["default"]["carputils"]["init_sha256"],
        },
        "carputils_settings": fingerprints["carputils_settings"],
        "helper": {
            "path": str(HELPER),
            "sha256": sha256_file(HELPER),
        },
    }
    inputs = {
        "model": {"value": model},
        "bcl": {"value": bcl_ms, "unit": "ms"},
        "npls": {"value": npls, "unit": "1"},
        "np": {"value": NP, "unit": "processes"},
        "tissue_dt": {"value": TISSUE_DT_US, "unit": "us"},
        "tend": {"value": TEND_MS, "unit": "ms"},
        "timedt": {"value": TIMEDT_MS, "unit": "ms"},
        "spacedt": {"value": SPACEDT_MS, "unit": "ms"},
        "fingerprints": fingerprints,
    }
    recipe = {
        "revision": EXAMPLE_REVISION,
        "run_py": str(environment["example"]),
        "run_py_sha256": EXAMPLE_RUN_PY_SHA256,
        "tutorial": TUTORIAL_URL,
        "model": model,
        "bcl_ms": bcl_ms,
        "npls": npls,
        "variants": list(VARIANTS),
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "recipe_id": RECIPE_ID,
        "run_id": run_id or new_run_id(),
        "recipe": recipe,
        "software": software,
        "inputs": inputs,
        "environment": environment["environment"],
        "variants": variants,
    }
