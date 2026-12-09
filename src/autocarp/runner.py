"""Run lifecycle for pinned AutoCARP recipes.

The runner executes explicit stage argument lists, writes the CA-03-owned
``manifest.json`` after every state change, and keeps execution status separate
from CA-04 scientific verification.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import shlex
import subprocess

from autocarp.recipes.cell_to_tissue import (
    ARTIFACT_PATHS,
    RECIPE_ID,
    SCHEMA_VERSION,
    VARIANTS,
    sha256_file,
    utc_now,
)


class RunError(RuntimeError):
    """A run cannot be started or inspected."""


def _safe_run_id(run_id: str) -> bool:
    return bool(run_id) and "/" not in run_id and "\\" not in run_id and run_id not in {".", ".."}


def run_root_for(runs_dir: str | Path, run_id: str) -> Path:
    if not _safe_run_id(run_id):
        raise RunError(f"Invalid run ID: {run_id!r}")
    return Path(runs_dir) / run_id


def manifest_path(runs_dir: str | Path, run_id: str) -> Path:
    return run_root_for(runs_dir, run_id) / "manifest.json"


def load_manifest(runs_dir: str | Path, run_id: str) -> dict:
    path = manifest_path(runs_dir, run_id)
    if not path.is_file():
        raise RunError(f"No manifest for run {run_id!r} at {path}")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise RunError(f"Malformed manifest for run {run_id!r}: {error}") from error
    if manifest.get("run_id") != run_id:
        raise RunError(f"Manifest run_id does not match {run_id!r}")
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise RunError(
            f"Unsupported manifest schema_version: {manifest.get('schema_version')!r}"
        )
    return manifest


def write_manifest(run_root: str | Path, manifest: dict) -> None:
    run_root = Path(run_root)
    manifest["updated_at"] = utc_now()
    temporary = run_root / "manifest.json.tmp"
    temporary.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, run_root / "manifest.json")


def _safe_relative(path: str) -> bool:
    candidate = Path(path)
    return bool(path) and not candidate.is_absolute() and ".." not in candidate.parts


def _validate_plan_paths(plan: dict) -> None:
    for variant_name, variant in plan["variants"].items():
        if not _safe_run_id(variant_name):
            raise RunError(f"Invalid variant name: {variant_name!r}")
        for stage in variant["stages"]:
            if not _safe_relative(stage["cwd"]):
                raise RunError(f"Unsafe stage working directory: {stage['cwd']!r}")
            if not stage["command"]:
                raise RunError(f"Stage {stage['name']!r} has an empty command")
            for relative in stage["expected_artifacts"]:
                if not _safe_relative(relative):
                    raise RunError(f"Unsafe artifact path: {relative!r}")
        for relative in variant["artifacts"].values():
            if not _safe_relative(relative):
                raise RunError(f"Unsafe artifact path: {relative!r}")


def _initial_manifest(plan: dict, runs_dir: Path) -> dict:
    now = utc_now()
    variants = {}
    for name in VARIANTS:
        if name not in plan["variants"]:
            continue
        variant_plan = plan["variants"][name]
        stages = []
        for stage in variant_plan["stages"]:
            stages.append(
                {
                    "name": stage["name"],
                    "command": list(stage["command"]),
                    "cwd": stage["cwd"],
                    "timeout_s": stage["timeout_s"],
                    "status": "pending",
                    "exit_code": None,
                    "started_at": None,
                    "finished_at": None,
                    "stdout": f"{name}/stages/{stage['name']}.stdout.log",
                    "stderr": f"{name}/stages/{stage['name']}.stderr.log",
                    "expected_artifacts": list(stage["expected_artifacts"]),
                    "missing_artifacts": [],
                }
            )
        variants[name] = {
            "init_method": variant_plan.get("init_method"),
            "working_directory": name,
            "stages": stages,
            "artifacts": dict(variant_plan["artifacts"]),
        }
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "recipe_id": RECIPE_ID,
        "run_id": plan["run_id"],
        "created_at": now,
        "updated_at": now,
        "execution_status": "running",
        "pid": os.getpid(),
        "recipe": plan["recipe"],
        "software": plan["software"],
        "inputs": plan["inputs"],
        "environment": plan.get("environment", {}),
        "plan": plan["variants"],
        "variants": variants,
        "replay": {
            "command": shlex.join(["autocarp", "replay", "--runs-dir", str(runs_dir.resolve()), "--", plan["run_id"]]),
            "prerequisites": {
                "openCARP": plan["software"]["openCARP"]["git_hash"],
                "example_run_py": plan["recipe"]["run_py_sha256"],
                "carputils": plan["software"]["carputils"]["commit"],
            },
        },
    }
    if plan.get("replay_of"):
        manifest["replay_of"] = plan["replay_of"]
    return manifest


def _append_stage_log(variant_dir: Path, stage_name: str) -> None:
    for stream in ("stdout", "stderr"):
        source = variant_dir / "stages" / f"{stage_name}.{stream}.log"
        destination = variant_dir / f"{stream}.log"
        with destination.open("ab") as output:
            output.write(f"\n===== stage: {stage_name} =====\n".encode())
            if source.is_file():
                output.write(source.read_bytes())


def _fail(manifest: dict, variant: str, stage: str, reason: str, **details) -> None:
    manifest["execution_status"] = "failed"
    manifest["failure"] = {
        "variant": variant,
        "stage": stage,
        "reason": reason,
        **details,
    }


def parse_state_vector(path: str | Path) -> tuple[str | None, dict[str, str]]:
    """Read the model name and ``# name``-annotated entries from an INIT.sv file."""
    model = None
    entries = {}
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if "#" in line:
            value, name = line.split("#", 1)
            entries[name.strip()] = value.strip()
        elif line.strip():
            model = line.strip()
    return model, entries


def parse_parameters(path: str | Path) -> dict[str, str]:
    parameters = {}
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        parameters[key.strip()] = value.strip()
    return parameters


def _state_handoff(variant_dir: Path, expected_model: str) -> tuple[bool, dict]:
    state_path = variant_dir / ARTIFACT_PATHS["state"]
    if not state_path.is_file():
        return False, {"reason": "state_missing", "state": ARTIFACT_PATHS["state"]}
    if state_path.stat().st_size == 0:
        return False, {"reason": "state_empty", "state": ARTIFACT_PATHS["state"]}
    model, entries = parse_state_vector(state_path)
    if model != expected_model:
        return False, {
            "reason": "state_model_mismatch",
            "state": ARTIFACT_PATHS["state"],
            "expected_model": expected_model,
            "state_model": model,
        }
    missing = [name for name in ("Vm", "Cai") if name not in entries]
    if missing:
        return False, {
            "reason": "state_incomplete",
            "state": ARTIFACT_PATHS["state"],
            "missing_entries": missing,
        }
    return True, {
        "status": "state_verified",
        "state": ARTIFACT_PATHS["state"],
        "state_sha256": sha256_file(state_path),
        "state_model": model,
        "expected_model": expected_model,
        "state_entries": {"Vm": entries["Vm"], "Cai": entries["Cai"]},
        "config_parameter": "imp_region[0].im_sv_init",
        "config_value": None,
        "config_matches": None,
        "load_confirmed": None,
    }


def _tissue_handoff(variant_dir: Path, variant: str) -> tuple[bool, dict]:
    parameters_path = variant_dir / ARTIFACT_PATHS["parameters"]
    parameters = parse_parameters(parameters_path)
    log_parts = []
    for relative in (f"stages/tissue.stdout.log", ARTIFACT_PATHS["electrics_log"]):
        path = variant_dir / relative
        if path.is_file():
            log_parts.append(path.read_text(encoding="utf-8", errors="replace"))
    log_text = "\n".join(log_parts)
    load_line = next(
        (
            line.strip()
            for line in log_text.splitlines()
            if "read_sv(): Initialization using file:" in line
        ),
        None,
    )
    config_value = parameters.get("imp_region[0].im_sv_init")

    if variant == "sv_init":
        if config_value != "INIT.sv":
            return False, {
                "reason": "state_config_mismatch",
                "config_parameter": "imp_region[0].im_sv_init",
                "config_value": config_value,
                "expected_config_value": "INIT.sv",
            }
        if load_line is None or "INIT.sv" not in load_line:
            return False, {
                "reason": "state_not_loaded",
                "config_parameter": "imp_region[0].im_sv_init",
                "config_value": config_value,
                "load_log_line": load_line,
            }
        return True, {
            "status": "verified",
            "config_parameter": "imp_region[0].im_sv_init",
            "config_value": config_value,
            "config_matches": True,
            "load_log_line": load_line,
            "load_confirmed": True,
        }

    if config_value is not None:
        return False, {
            "reason": "unexpected_state_config",
            "config_parameter": "imp_region[0].im_sv_init",
            "config_value": config_value,
        }
    if load_line is not None:
        return False, {"reason": "unexpected_state_load", "load_log_line": load_line}
    return True, {
        "status": "verified",
        "config_parameter": "imp_region[0].im_sv_init",
        "config_value": None,
        "config_matches": True,
        "load_confirmed": True,
        "note": "default initialization does not use a saved state",
    }


def _run_stage(
    stage: dict,
    runtime_stage: dict,
    *,
    run_root: Path,
    variant: str,
    manifest: dict,
    environment: dict,
    timeout_override: float | None,
) -> bool:
    variant_dir = run_root / variant
    stage_name = stage["name"]
    stdout_path = run_root / runtime_stage["stdout"]
    stderr_path = run_root / runtime_stage["stderr"]
    stdout_path.parent.mkdir(parents=True, exist_ok=True)
    timeout_s = timeout_override if timeout_override is not None else stage["timeout_s"]

    runtime_stage["status"] = "running"
    runtime_stage["started_at"] = utc_now()
    write_manifest(run_root, manifest)

    timed_out = False
    interrupted = False
    exit_code = None
    try:
        with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
            process = subprocess.Popen(
                stage["command"],
                cwd=run_root / stage["cwd"],
                env=environment,
                stdout=stdout,
                stderr=stderr,
            )
            try:
                exit_code = process.wait(timeout=timeout_s)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                timed_out = True
            except KeyboardInterrupt:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                interrupted = True
    except FileNotFoundError as error:
        runtime_stage["status"] = "failed"
        runtime_stage["finished_at"] = utc_now()
        _fail(manifest, variant, stage_name, "executable_not_found", message=str(error))
        return False
    except OSError as error:
        runtime_stage["status"] = "failed"
        runtime_stage["finished_at"] = utc_now()
        _fail(manifest, variant, stage_name, "execution_error", message=str(error))
        return False

    _append_stage_log(variant_dir, stage_name)
    runtime_stage["finished_at"] = utc_now()
    runtime_stage["exit_code"] = exit_code

    if interrupted:
        runtime_stage["status"] = "interrupted"
        manifest["execution_status"] = "interrupted"
        manifest["failure"] = {
            "variant": variant,
            "stage": stage_name,
            "reason": "interrupted",
        }
        return False
    if timed_out:
        runtime_stage["status"] = "timed_out"
        _fail(
            manifest,
            variant,
            stage_name,
            "timeout",
            timeout_s=timeout_s,
            message=f"Stage exceeded {timeout_s} s and was killed.",
        )
        return False
    if exit_code != 0:
        runtime_stage["status"] = "failed"
        _fail(manifest, variant, stage_name, "nonzero_exit", exit_code=exit_code)
        return False

    missing = [
        relative
        for relative in stage["expected_artifacts"]
        if not (variant_dir / relative).is_file()
    ]
    if missing:
        runtime_stage["status"] = "failed"
        runtime_stage["missing_artifacts"] = missing
        _fail(
            manifest,
            variant,
            stage_name,
            "missing_artifacts",
            missing_artifacts=missing,
        )
        return False

    if variant == "sv_init" and stage_name == "cell":
        ok, evidence = _state_handoff(variant_dir, manifest["inputs"]["model"]["value"])
        if not ok:
            runtime_stage["status"] = "failed"
            _fail(manifest, variant, stage_name, **evidence)
            return False
        manifest["variants"][variant]["state_sha256"] = evidence["state_sha256"]
        manifest["variants"][variant]["handoff"] = evidence

    if stage_name == "tissue":
        ok, evidence = _tissue_handoff(variant_dir, variant)
        if not ok:
            runtime_stage["status"] = "failed"
            _fail(manifest, variant, stage_name, **evidence)
            return False
        manifest["variants"][variant].setdefault("handoff", {}).update(evidence)

    runtime_stage["status"] = "succeeded"
    return True


def _mark_remaining_skipped(manifest: dict) -> None:
    for variant in manifest["variants"].values():
        for stage in variant["stages"]:
            if stage["status"] == "pending":
                stage["status"] = "skipped"


def execute_plan(
    plan: dict,
    runs_dir: str | Path,
    *,
    stage_timeout_s: float | None = None,
) -> dict:
    """Execute a resolved plan and return its manifest."""
    if not plan.get("variants"):
        raise RunError("The plan contains no variants to execute")
    _validate_plan_paths(plan)
    runs_dir = Path(runs_dir)
    run_id = plan["run_id"]
    run_root = run_root_for(runs_dir, run_id)
    if run_root.exists():
        raise RunError(f"Run directory already exists: {run_root}")
    run_root.mkdir(parents=True)

    for variant in plan["variants"]:
        variant_dir = run_root / variant
        (variant_dir / "tissue").mkdir(parents=True)
        (variant_dir / "meshes" / "tissue").mkdir(parents=True)
        (variant_dir / "stages").mkdir(parents=True)
        (variant_dir / "stdout.log").write_bytes(b"")
        (variant_dir / "stderr.log").write_bytes(b"")

    manifest = _initial_manifest(plan, runs_dir)
    write_manifest(run_root, manifest)
    environment = {**os.environ, **plan.get("environment", {})}

    for variant in VARIANTS:
        if variant not in plan["variants"]:
            continue
        if manifest["execution_status"] != "running":
            break
        stages = plan["variants"][variant]["stages"]
        for index, stage in enumerate(stages):
            if manifest["execution_status"] != "running":
                break
            runtime_stage = manifest["variants"][variant]["stages"][index]
            ok = _run_stage(
                stage,
                runtime_stage,
                run_root=run_root,
                variant=variant,
                manifest=manifest,
                environment=environment,
                timeout_override=stage_timeout_s,
            )
            write_manifest(run_root, manifest)
            if not ok:
                _mark_remaining_skipped(manifest)
                write_manifest(run_root, manifest)
                break

    if manifest["execution_status"] == "running":
        missing = []
        for variant in manifest["variants"].values():
            for relative in variant["artifacts"].values():
                if not (run_root / relative).is_file():
                    missing.append(relative)
        if missing:
            manifest["execution_status"] = "failed"
            manifest["failure"] = {
                "variant": None,
                "stage": None,
                "reason": "missing_artifacts",
                "missing_artifacts": missing,
            }
        else:
            manifest["execution_status"] = "succeeded"
        write_manifest(run_root, manifest)
    return manifest


def _pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def run_status(runs_dir: str | Path, run_id: str) -> dict:
    run_root = run_root_for(runs_dir, run_id)
    manifest = load_manifest(runs_dir, run_id)
    status = {
        "run_id": run_id,
        "execution_status": manifest["execution_status"],
        "manifest": str(manifest_path(runs_dir, run_id)),
        "created_at": manifest.get("created_at"),
        "updated_at": manifest.get("updated_at"),
        "replay_of": manifest.get("replay_of"),
        "failure": manifest.get("failure"),
        "variants": {},
    }
    for name, variant in manifest["variants"].items():
        status["variants"][name] = {
            "init_method": variant.get("init_method"),
            "stages": [
                {
                    "name": stage["name"],
                    "status": stage["status"],
                    "exit_code": stage.get("exit_code"),
                    "started_at": stage.get("started_at"),
                    "finished_at": stage.get("finished_at"),
                    "stdout": stage.get("stdout"),
                    "stderr": stage.get("stderr"),
                }
                for stage in variant["stages"]
            ],
            "artifacts": {
                key: {"path": relative, "exists": (run_root / relative).is_file()}
                for key, relative in variant["artifacts"].items()
            },
            "state_sha256": variant.get("state_sha256"),
            "handoff": variant.get("handoff"),
        }
    if manifest["execution_status"] == "running":
        alive = _pid_alive(manifest.get("pid"))
        status["process_alive"] = alive
        status["stale"] = not alive
    return status


def replay(
    runs_dir: str | Path,
    run_id: str,
    *,
    new_run_id: str | None = None,
    stage_timeout_s: float | None = None,
) -> dict:
    """Replay a saved manifest into a fresh run directory."""
    if stage_timeout_s is not None and stage_timeout_s <= 0:
        raise RunError("stage timeout must be positive")
    original = load_manifest(runs_dir, run_id)
    if not original.get("plan"):
        raise RunError(f"Run {run_id!r} has no saved plan to replay")

    for name in ("openCARP", "bench", "mesher"):
        record = original.get("software", {}).get(name)
        if not record or not record.get("path") or not record.get("sha256"):
            continue
        path = Path(record["path"])
        if not path.is_file():
            raise RunError(f"Replay prerequisite is missing: {path}")
        if sha256_file(path) != record["sha256"]:
            raise RunError(f"Replay prerequisite changed since the original run: {path}")

    plan_variants = copy.deepcopy(original["plan"])
    for variant in plan_variants.values():
        for stage in variant["stages"]:
            cwd = Path(stage["cwd"])
            if cwd.is_absolute() or ".." in cwd.parts:
                raise RunError(f"Unsafe stage working directory in saved plan: {stage['cwd']}")
            if stage_timeout_s is not None:
                stage["timeout_s"] = stage_timeout_s
            executable = stage["command"][0]
            if not Path(executable).is_file():
                raise RunError(f"Replay prerequisite is missing: {executable}")

    replay_plan = {
        "schema_version": SCHEMA_VERSION,
        "recipe_id": original["recipe_id"],
        "run_id": new_run_id or _fresh_replay_id(),
        "recipe": original["recipe"],
        "software": original["software"],
        "inputs": original["inputs"],
        "environment": original.get("environment", {}),
        "variants": plan_variants,
        "replay_of": run_id,
    }
    return execute_plan(replay_plan, runs_dir, stage_timeout_s=stage_timeout_s)


def _fresh_replay_id() -> str:
    from autocarp.recipes.cell_to_tissue import new_run_id

    return new_run_id()
