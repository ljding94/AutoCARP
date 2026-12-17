"""Read-only preflight checks for evidence-bound report specifications."""
from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
import subprocess

from autocarp.reporting import (
    REQUIRED_ROLES,
    ScienceError,
    _load_json,
    _pointer,
    _relative_source,
    _renderer_python,
    _same_evidence_value,
    _signature,
    _validate_spec,
)

_RENDERER_INSTALL = (
    "Install AutoCARP[reports] or configure AUTOCARP_REPORT_PYTHON with "
    "an executable Python providing reportlab==4.4.5."
)


def _issue(code, path, message, remedy):
    return {"code": code, "path": path, "message": message, "remedy": remedy}


def _check_renderer():
    result = {"checked": True, "ready": False, "python": None,
              "reportlab_version": None, "message": ""}
    try:
        python = _renderer_python()
        result["python"] = python
        probe = (
            "import importlib.metadata, reportlab; "
            "print(importlib.metadata.version('reportlab'))"
        )
        completed = subprocess.run(
            [python, "-c", probe],
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            text=True, capture_output=True, timeout=10, shell=False,
        )
        version = completed.stdout.strip().splitlines()
        version = version[-1] if version else ""
        result["reportlab_version"] = version or None
        if completed.returncode:
            detail = (completed.stderr or completed.stdout or "renderer probe failed").strip()
            result["message"] = f"Renderer dependency probe failed: {detail[-1000:]} {_RENDERER_INSTALL}"
        elif version != "4.4.5":
            result["reportlab_version"] = version or None
            result["message"] = (
                f"reportlab version {version or 'unknown'} is not required version 4.4.5. "
                + _RENDERER_INSTALL
            )
        else:
            result.update(ready=True, message="Renderer dependencies are available.")
    except subprocess.TimeoutExpired:
        result["message"] = "Renderer dependency probe timed out after 10 seconds. " + _RENDERER_INSTALL
    except (OSError, ScienceError) as error:
        result["message"] = f"Could not check report renderer: {error} {_RENDERER_INSTALL}"
    return result


def _artifact_issues(spec, spec_dir):
    """Collect independent artifact problems without repeating scientific parsers."""
    issues = []
    artifacts = spec.get("artifacts") if isinstance(spec, dict) else None
    if not isinstance(artifacts, list):
        return issues
    seen = set()
    roles = set()
    for index, artifact in enumerate(artifacts[:100]):
        path = f"/artifacts/{index}"
        if not isinstance(artifact, dict):
            issues.append(_issue("ARTIFACT_INVALID", path,
                                 "Artifact must be an object.", "Use exactly id, label, path, and role."))
            continue
        artifact_id = artifact.get("id")
        label = artifact_id if isinstance(artifact_id, str) else str(index)
        if isinstance(artifact_id, str):
            if artifact_id in seen:
                issues.append(_issue("ARTIFACT_DUPLICATE", path + "/id",
                                     f"Duplicate artifact id {artifact_id!r}.", "Use a unique artifact id."))
            seen.add(artifact_id)
        role = artifact.get("role")
        if isinstance(role, str):
            roles.add(role)
        if not isinstance(role,str) or role not in {"figure", "animation", "measurement", "run-manifest", "replay-evidence", "source"}:
            issues.append(_issue("ARTIFACT_ROLE", path + "/role",
                                 f"Artifact {label!r} has invalid role {role!r}.",
                                 "Use figure, animation, measurement, run-manifest, replay-evidence, or source."))
        raw = artifact.get("path")
        if not isinstance(raw, str):
            issues.append(_issue("ARTIFACT_PATH", path + "/path",
                                 f"Artifact {label!r} path must be a string.",
                                 "Declare a relative POSIX path to an existing source artifact."))
            continue
        try:
            pure = PurePosixPath(raw)
            if pure.is_absolute() or "\\" in raw or any(
                    part in ("", ".", "..") for part in pure.parts):
                raise ScienceError(f"artifact {label} path must be a relative POSIX path without traversal")
            missing_candidate = spec_dir.joinpath(*pure.parts)
            if not missing_candidate.exists() and not missing_candidate.is_symlink():
                issues.append(_issue(
                    "ARTIFACT_MISSING", path + "/path",
                    f"Artifact {label!r} does not exist at its declared path.",
                    "Restore the declared source file or correct the path; do not alter evidence values.",
                ))
                continue
            source = _relative_source(spec_dir, raw, label)
            suffix = source.suffix.lower()
            if role == "figure" and suffix != ".png":
                raise ScienceError("figure artifact must be PNG")
            if role == "animation" and suffix != ".gif":
                raise ScienceError("animation artifact must be GIF")
            if role in {"measurement", "run-manifest", "replay-evidence"} and suffix != ".json":
                raise ScienceError(f"{role} artifact must be JSON")
            if role == "source" and suffix not in {".json", ".pdf", ".csv"}:
                raise ScienceError("source artifact must be JSON, PDF, or CSV")
            if suffix in {".png", ".gif"}:
                _signature(source)
            if suffix == ".json":
                _load_json(source, label)
        except (ScienceError, OSError) as error:
            text = str(error)
            code = "ARTIFACT_MISSING" if "does not exist" in text else "ARTIFACT_INVALID"
            issues.append(_issue(code, path + "/path", text,
                                 "Provide an existing, valid, non-symlink artifact within the spec directory."))
    missing = REQUIRED_ROLES - roles
    if missing:
        issues.append(_issue("ARTIFACT_ROLES_MISSING", "/artifacts",
                             f"Missing required artifact roles: {sorted(missing)}",
                             "Add artifacts for figure, measurement, run-manifest, and replay-evidence."))
    return issues


def _claim_issues(spec, spec_dir):
    issues = []
    if not isinstance(spec, dict):
        return issues
    artifacts = spec.get("artifacts")
    claims = spec.get("claims")
    if not isinstance(artifacts, list) or not isinstance(claims, list):
        return issues
    sources = {}
    for artifact in artifacts[:100]:
        if isinstance(artifact, dict) and isinstance(artifact.get("id"), str):
            raw = artifact.get("path")
            if isinstance(raw, str):
                try:
                    sources[artifact["id"]] = _relative_source(spec_dir, raw, artifact["id"])
                except (ScienceError, OSError):
                    pass
    for index, claim in enumerate(claims[:100]):
        path = f"/claims/{index}"
        if not isinstance(claim, dict):
            issues.append(_issue("CLAIM_INVALID", path, "Claim must be an object.",
                                 "Use exactly label, value, unit, source_id, and pointer."))
            continue
        label = claim.get("label", str(index))
        source_id = claim.get("source_id")
        if not isinstance(source_id, str) or source_id not in sources:
            issues.append(_issue("CLAIM_UNKNOWN_SOURCE", path + "/source_id",
                                 f"Claim {label!r} references unknown or unavailable source_id {source_id!r}.",
                                 "Bind source_id to a valid declared JSON artifact."))
            continue
        source = sources[source_id]
        if source.suffix.lower() != ".json":
            issues.append(_issue("CLAIM_SOURCE_NOT_JSON", path + "/source_id",
                                 f"Claim {label!r} must bind to a JSON artifact.",
                                 "Choose a declared JSON source artifact."))
            continue
        pointer = claim.get("pointer")
        if not isinstance(pointer, str) or (pointer and not pointer.startswith("/")):
            issues.append(_issue("CLAIM_POINTER", path + "/pointer",
                                 f"Claim {label!r} pointer must be empty or an absolute RFC6901 pointer.",
                                 "Use a pointer beginning with '/'."))
            continue
        try:
            evidence = _pointer(_load_json(source, source_id), pointer)
            if isinstance(evidence, dict):
                raise ScienceError("pointer resolves to an object")
            if not _same_evidence_value(claim.get("value"), evidence):
                raise ScienceError("value does not match bound evidence")
        except ScienceError as error:
            issues.append(_issue("CLAIM_BINDING", path + "/value",
                                 f"Claim {label!r}: {error}.",
                                 "Select an existing pointer and copy its exact JSON value; do not alter source evidence."))
    return issues


def check_report_spec(spec_path, output_dir=None, check_renderer=True):
    """Validate a report spec and readiness without writing or changing sources."""
    source_path = Path(spec_path).expanduser()
    if not source_path.is_absolute():
        source_path = Path.cwd() / source_path
    issues = []
    valid = False
    try:
        _, spec_dir, spec, artifacts, claims = _validate_spec(source_path)
        valid = True
        artifact_count = len(artifacts)
        claim_count = len(claims)
    except (ScienceError, OSError, ValueError, TypeError, KeyError) as error:
        issues.append(_issue("SPEC_INVALID", "", str(error),
                             "Correct the specification structure and declared evidence bindings."))
        spec = None
        spec_dir = source_path.parent
        artifact_count = 0
        claim_count = 0
        try:
            resolved_source = source_path.resolve(strict=True)
            with source_path.open(encoding="utf-8") as stream:
                candidate = json.load(stream)
            if isinstance(candidate, dict) and not source_path.is_symlink():
                spec = candidate
                values = candidate.get("artifacts")
                artifact_count = len(values) if isinstance(values, list) else 0
                values = candidate.get("claims")
                claim_count = len(values) if isinstance(values, list) else 0
                spec_dir = resolved_source.parent
        except (OSError, ValueError, UnicodeError):
            pass
        if spec is not None:
            try:
                issues.extend(_artifact_issues(spec, spec_dir))
                issues.extend(_claim_issues(spec, spec_dir))
            except (TypeError, KeyError, ValueError):
                pass  # Canonical SPEC_INVALID above remains authoritative.

    output_ready = True
    if output_dir is not None:
        destination = Path(output_dir).expanduser()
        if not destination.is_absolute():
            destination = Path.cwd() / destination
        if destination.is_symlink() or destination.exists():
            output_ready = False
            issues.append(_issue(
                "OUTPUT_EXISTS", "", "The requested output path already exists.",
                "Choose a fresh report version directory; do not overwrite or delete existing evidence.",
            ))
        else:
            try:
                from autocarp.study_contract import ensure_writable
                destination = ensure_writable(destination)
                if destination == spec_dir.resolve():
                    raise ScienceError('Output must not be the spec directory')
                for artifact in (spec or {}).get('artifacts', []):
                    if not isinstance(artifact,dict) or not isinstance(artifact.get('path'),str):
                        continue
                    parent = (spec_dir / artifact['path']).resolve().parent
                    if parent != spec_dir.resolve() and destination.is_relative_to(parent):
                        raise ScienceError('Output must not be inside an input source artifact directory')
            except (OSError, ValueError, ScienceError) as error:
                output_ready = False
                issues.append(_issue('OUTPUT_UNSAFE', '', str(error),
                                     'Choose a fresh version outside the input evidence tree.'))
    renderer = ({"checked": False, "ready": True, "python": None,
                 "reportlab_version": None, "message": "Renderer dependency check not performed."}
                if not check_renderer else _check_renderer())
    ready = valid and output_ready and renderer["ready"]
    return {
        "valid": valid,
        "ready": ready,
        "issues": issues,
        "scientific_verification": "not_performed",
        "spec_path": str(source_path),
        "artifact_count": artifact_count,
        "claim_count": claim_count,
        "renderer": renderer,
    }
