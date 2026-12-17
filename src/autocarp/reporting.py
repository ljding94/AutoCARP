"""Evidence-bound, agent-authored report assembly.

The core validates an immutable agent specification, copies its declared source
artifacts into a fresh output directory, and delegates rendering to the configured
Python environment.  Binding a claim only checks that the supplied value is present
at the declared JSON pointer; it is not independent scientific acceptance.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile

from autocarp.science import ScienceError, fingerprint

SCHEMA_VERSION = 1
MAX_ARTIFACTS = 100
MAX_CLAIMS = 100
MAX_PARAGRAPHS = 50
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_TEXT = 20000
MAX_ID = 128
MAX_UNIT = 64
MAX_POINTER = 2048
ALLOWED_SUFFIXES = {".png", ".gif", ".pdf", ".csv", ".json"}
REQUIRED_ROLES = {"figure", "measurement", "run-manifest", "replay-evidence"}
TOP_LEVEL = {"schema_version", "title", "study_type", "summary", "methods", "results", "limitations", "conclusions", "artifacts", "claims"}
ARTIFACT_FIELDS = {"id", "label", "path", "role"}
CLAIM_FIELDS = {"label", "value", "unit", "source_id", "pointer"}
BINDING_NOTE = ("Agent-authored interpretation. Evidence binding checks file/value consistency; "
                "independent scientific acceptance is separate.")


def _fail(message):
    raise ScienceError(message)


def _text(value, name, *, nonempty=True, maximum=MAX_TEXT):
    if not isinstance(value, str):
        _fail(f"{name} must be a string")
    if "\x00" in value:
        _fail(f"{name} contains a NUL character")
    if len(value) > maximum:
        _fail(f"{name} exceeds {maximum} characters")
    if nonempty and not value.strip():
        _fail(f"{name} must be nonempty")
    return value


def _id(value, name="artifact id"):
    value = _text(value, name, maximum=MAX_ID)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", value):
        _fail(f"{name} must be a simple identifier")
    return value


def _relative_source(spec_dir, raw, artifact_id):
    """Resolve a declared input without allowing absolute paths, traversal, or symlinks."""
    _text(raw, f"artifact {artifact_id} path", maximum=4096)
    pure = PurePosixPath(raw)
    if pure.is_absolute() or "\\" in raw:
        _fail(f"artifact {artifact_id} path must be a relative POSIX path")
    if any(part in ("", ".", "..") for part in pure.parts):
        _fail(f"artifact {artifact_id} path contains traversal or empty components")
    candidate = spec_dir.joinpath(*pure.parts)
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(spec_dir)
    except (OSError, ValueError):
        _fail(f"artifact {artifact_id} escapes the spec directory or does not exist")
    if candidate.is_symlink() or not resolved.is_file():
        _fail(f"artifact {artifact_id} must be a regular non-symlink file")
    if resolved.stat().st_size > MAX_FILE_BYTES:
        _fail(f"artifact {artifact_id} exceeds 20 MiB")
    suffix = resolved.suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        _fail(f"artifact {artifact_id} suffix {suffix!r} is not allowed")
    return resolved


def _signature(path):
    raw = path.read_bytes()[:16]
    suffix = path.suffix.lower()
    if suffix == ".png" and not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        _fail(f"{path.name}: invalid PNG signature")
    if suffix == ".gif" and raw[:6] not in (b"GIF87a", b"GIF89a"):
        _fail(f"{path.name}: invalid GIF signature")


def _finite_float(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("nonfinite JSON number")
    return value


def _load_json(path, artifact_id=None):
    def bad_constant(value):
        raise ValueError(f"nonfinite JSON number {value}")
    try:
        with path.open(encoding="utf-8") as stream:
            return json.load(stream, parse_constant=bad_constant, parse_float=_finite_float)
    except (OSError, UnicodeError, ValueError) as error:
        label = f" {artifact_id}" if artifact_id else ""
        raise ScienceError(f"Invalid JSON{label}: {error}") from error


def _pointer(document, pointer):
    """RFC 6901 lookup; pointers must be empty or slash-prefixed."""
    if pointer == "":
        return document
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        _fail("JSON pointer must be empty or start with '/'")
    current = document
    for raw_part in pointer.split("/")[1:]:
        if re.search(r"~(?![01])", raw_part):
            _fail("Invalid RFC6901 escape in JSON pointer")
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict):
            if part not in current:
                _fail(f"JSON pointer does not exist: {pointer}")
            current = current[part]
        elif isinstance(current, list):
            if not re.fullmatch(r"0|[1-9][0-9]*", part):
                _fail(f"Invalid JSON array index in pointer: {pointer}")
            index = int(part)
            if index >= len(current):
                _fail(f"JSON pointer does not exist: {pointer}")
            current = current[index]
        else:
            _fail(f"JSON pointer traverses a scalar: {pointer}")
    return current


def _same_evidence_value(supplied, observed):
    """Exact type-sensitive equality; JSON int/float numbers are equivalent, bool is not."""
    if isinstance(supplied, dict) or isinstance(observed, dict):
        return False
    if isinstance(supplied, list) or isinstance(observed, list):
        return isinstance(supplied,list) and isinstance(observed,list) and len(supplied)==len(observed) and all(_same_evidence_value(a,b) for a,b in zip(supplied,observed))
    if isinstance(supplied, bool) or isinstance(observed, bool):
        return type(supplied) is type(observed) and supplied == observed
    if isinstance(supplied, (int, float)) and isinstance(observed, (int, float)):
        return math.isfinite(supplied) and math.isfinite(observed) and supplied == observed
    if supplied is None or observed is None:
        return supplied is None and observed is None
    return type(supplied) is type(observed) and supplied == observed


def _safe_asset_name(artifact_id, suffix):
    # IDs are already restricted to 128 safe ASCII characters; retaining the
    # complete ID avoids collisions from truncating or trimming valid IDs.
    return artifact_id + suffix.lower()


def _validate_spec(spec_path):
    spec_path = Path(spec_path).expanduser()
    if not spec_path.is_absolute():
        spec_path = Path.cwd() / spec_path
    try:
        spec_path = spec_path.resolve(strict=True)
    except OSError as error:
        raise ScienceError(f"Spec does not exist: {spec_path}") from error
    if not spec_path.is_file():
        _fail("Spec must be a regular file")
    if spec_path.is_symlink():
        _fail("Spec must not be a symlink")
    raw = spec_path.read_bytes()
    try:
        text = raw.decode("utf-8")
        spec = json.loads(text, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)), parse_float=_finite_float)
    except (UnicodeError, ValueError) as error:
        raise ScienceError(f"Invalid spec JSON: {error}") from error
    if not isinstance(spec, dict):
        _fail("Spec must be a JSON object")
    unknown = set(spec) - TOP_LEVEL
    if unknown:
        _fail(f"Unknown top-level fields: {sorted(unknown)}")
    if spec.get("schema_version") != SCHEMA_VERSION or isinstance(spec.get("schema_version"), bool):
        _fail("schema_version must be 1")
    for field in ("title", "summary"):
        _text(spec.get(field), field)
    if spec.get("study_type") not in {"cell", "tissue", "organ"}:
        _fail("study_type must be cell, tissue, or organ")
    for section in ("methods", "results", "limitations", "conclusions"):
        values = spec.get(section)
        if not isinstance(values, list) or not values:
            _fail(f"{section} must be a nonempty array")
        if len(values) > MAX_PARAGRAPHS:
            _fail(f"{section} exceeds {MAX_PARAGRAPHS} paragraphs")
        for i, paragraph in enumerate(values):
            _text(paragraph, f"{section}[{i}]")
    artifacts = spec.get("artifacts")
    claims = spec.get("claims")
    if not isinstance(artifacts, list) or not artifacts:
        _fail("artifacts must be a nonempty array")
    if not isinstance(claims, list) or not claims:
        _fail("claims must be a nonempty array")
    if len(artifacts) > MAX_ARTIFACTS:
        _fail(f"at most {MAX_ARTIFACTS} artifacts are allowed")
    if len(claims) > MAX_CLAIMS:
        _fail(f"at most {MAX_CLAIMS} claims are allowed")

    spec_dir = spec_path.parent
    normalized_artifacts = []
    by_id = {}
    roles = set()
    for i, artifact in enumerate(artifacts):
        if not isinstance(artifact, dict) or set(artifact) != ARTIFACT_FIELDS:
            _fail(f"artifacts[{i}] must contain exactly id, label, path, role")
        artifact_id = _id(artifact["id"], f"artifacts[{i}].id")
        if artifact_id in by_id:
            _fail(f"duplicate artifact id: {artifact_id}")
        label = _text(artifact["label"], f"artifact {artifact_id} label", maximum=1000)
        role = artifact["role"]
        if role not in {"figure", "animation", "measurement", "run-manifest", "replay-evidence", "source"}:
            _fail(f"artifact {artifact_id} has invalid role")
        path = _relative_source(spec_dir, artifact["path"], artifact_id)
        suffix = path.suffix.lower()
        if role == "figure" and suffix != ".png":
            _fail(f"figure artifact {artifact_id} must be PNG")
        if role == "animation" and suffix != ".gif":
            _fail(f"animation artifact {artifact_id} must be GIF")
        if role in {"measurement", "run-manifest", "replay-evidence"} and suffix != ".json":
            _fail(f"{role} artifact {artifact_id} must be JSON")
        if role == "source" and suffix not in {".json", ".pdf", ".csv"}:
            _fail(f"source artifact {artifact_id} must be JSON, PDF, or CSV")
        if suffix in {".png", ".gif"}:
            _signature(path)
        if suffix == ".json":
            _load_json(path, artifact_id)
        by_id[artifact_id] = {"id": artifact_id, "label": label, "path": artifact["path"],
                              "role": role, "absolute_path": path, "suffix": suffix}
        roles.add(role)
        normalized_artifacts.append(by_id[artifact_id])
    missing = REQUIRED_ROLES - roles
    if missing:
        _fail(f"Missing required artifact roles: {sorted(missing)}")

    normalized_claims = []
    for i, claim in enumerate(claims):
        if not isinstance(claim, dict) or set(claim) != CLAIM_FIELDS:
            _fail(f"claims[{i}] must contain exactly label, value, unit, source_id, pointer")
        label = _text(claim["label"], f"claims[{i}].label", maximum=500)
        unit = _text(claim["unit"], f"claims[{i}].unit", maximum=MAX_UNIT)
        source_id = claim["source_id"]
        if source_id not in by_id:
            _fail(f"claim {label!r} references unknown source_id {source_id!r}")
        source = by_id[source_id]
        if source["suffix"] != ".json":
            _fail(f"claim {label!r} must bind to a JSON artifact")
        pointer = _text(claim["pointer"], f"claims[{i}].pointer", nonempty=False, maximum=MAX_POINTER)
        if pointer and not pointer.startswith("/"):
            _fail("claim pointer must be an RFC6901 absolute pointer beginning with '/'")
        value = claim["value"]
        if isinstance(value, float) and not math.isfinite(value):
            _fail(f"claim {label!r} value must be finite")
        if isinstance(value, dict):
            _fail(f"claim {label!r} value must be a scalar or array")
        evidence = _pointer(_load_json(source["absolute_path"], source_id), pointer)
        if isinstance(evidence, dict):
            _fail(f"claim {label!r} pointer resolves to an object")
        if isinstance(evidence, float) and not math.isfinite(evidence):
            _fail(f"claim {label!r} evidence is nonfinite")
        if not _same_evidence_value(value, evidence):
            _fail(f"claim {label!r} value does not match bound evidence")
        normalized_claims.append({"label": label, "value": value, "unit": unit,
                                 "source_id": source_id, "pointer": pointer,
                                 "observed_value": evidence, "binding": "matched"})
    # Preserve the original validated spec, not normalized metadata.
    return spec_path, spec_dir, spec, normalized_artifacts, normalized_claims


def _sha256(path):
    return fingerprint(path)["sha256"]


def _write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def _renderer_python():
    configured = os.environ.get("AUTOCARP_REPORT_PYTHON")
    if configured:
        if not Path(configured).is_file() or not os.access(configured, os.X_OK):
            _fail("AUTOCARP_REPORT_PYTHON must name an executable Python with reportlab")
        return configured
    import importlib.util
    if importlib.util.find_spec("reportlab") is not None:
        return sys.executable
    scientific = os.environ.get("AUTOCARP_CARPUTILS_PYTHON")
    if scientific and Path(scientific).is_file():
        return scientific
    return sys.executable


def _render(payload_path, output_dir):
    package_parent = str(Path(__file__).resolve().parent.parent)
    env = {**os.environ, "PYTHONPATH": os.pathsep.join((package_parent, os.environ.get("PYTHONPATH", "")))}
    command = [_renderer_python(), "-m", "autocarp.report_document", str(payload_path), str(output_dir)]
    try:
        result = subprocess.run(command, env=env, text=True, capture_output=True, timeout=60, shell=False)
    except subprocess.TimeoutExpired as error:
        raise ScienceError("Report renderer timed out after 60 seconds") from error
    except OSError as error:
        raise ScienceError(f"Could not start report renderer: {error}") from error
    if result.returncode:
        diagnostic = (result.stderr or result.stdout or "renderer failed")[-4000:]
        raise ScienceError(f"Report renderer failed. Install AutoCARP[reports] or configure AUTOCARP_REPORT_PYTHON with reportlab==4.4.5. Details: {diagnostic}")
    return {"argv": command, "stdout": result.stdout[-2000:], "stderr": result.stderr[-2000:]}


def build_report(spec_path, output_dir):
    """Validate, copy, and render an evidence-bound report.

    Args:
        spec_path: Agent-authored schema-version-1 JSON specification.
        output_dir: Fresh directory, resolved to an absolute path. Existing paths
            are rejected; evidence is never overwritten.

    Returns:
        Dictionary with output paths, hashes, status, and explicit non-verification.

    Raises:
        ScienceError or ValueError for contract violations.
    """
    from autocarp.study_contract import ensure_writable
    ensure_writable(output_dir)
    spec_path, spec_dir, spec, artifacts, claims = _validate_spec(spec_path)
    destination = Path(output_dir).expanduser()
    if not destination.is_absolute():
        destination = Path.cwd() / destination
    if destination.is_symlink():
        _fail("Output directory already exists; choose a fresh path")
    destination = destination.resolve()
    if destination.exists() or destination.is_symlink():
        _fail("Output directory already exists; choose a fresh path")
    try:
        destination.relative_to(spec_dir)
    except ValueError:
        pass
    else:
        if destination == spec_dir:
            _fail("Output directory must not be the spec directory")
        # The spec's source artifact directory must never become an output parent.
        for artifact in artifacts:
            if artifact["absolute_path"].parent == spec_dir:
                continue
            try:
                destination.relative_to(artifact["absolute_path"].parent)
            except ValueError:
                continue
            _fail("Output directory must not be inside an input source artifact directory")
    # Validate the complete output parent before creating anything.
    parent = destination.parent
    if parent.exists() and not parent.is_dir():
        _fail("Output parent is not a directory")

    source_hashes = {a["id"]: _sha256(a["absolute_path"]) for a in artifacts}
    spec_hash = hashlib.sha256(spec_path.read_bytes()).hexdigest()
    asset_paths = {}
    used_names = set()
    for artifact in artifacts:
        name = _safe_asset_name(artifact["id"], artifact["suffix"])
        if name in used_names:
            name = f"{Path(name).stem}-{source_hashes[artifact['id']][:12]}{artifact['suffix']}"
        used_names.add(name)
        asset_paths[artifact["id"]] = f"assets/{name}"

    created=False
    try:
        destination.mkdir(parents=True, exist_ok=False)
        created=True
        assets_dir = destination / "assets"
        assets_dir.mkdir()
        provenance_artifacts = []
        for artifact in artifacts:
            target = destination / asset_paths[artifact["id"]]
            shutil.copyfile(artifact["absolute_path"], target)
            record = {
                "id": artifact["id"], "label": artifact["label"], "role": artifact["role"],
                "original_path": str(artifact["absolute_path"]), "sha256": source_hashes[artifact["id"]],
                "bytes": artifact["absolute_path"].stat().st_size,
                "copied_path": asset_paths[artifact["id"]],
            }
            provenance_artifacts.append(record)
        provenance = {
            "schema_version": 1,
            "author": "agent",
            "renderer": "AutoCARP",
            "scientific_verification": "not_performed",
            "binding_note": BINDING_NOTE,
            "spec": {"original_path": str(spec_path), "sha256": spec_hash, "bytes": spec_path.stat().st_size},
            "artifacts": provenance_artifacts,
            "claim_bindings": claims,
            "autograding": "not_performed",
        }
        # report.json keeps paths exactly as authored, relative to the original spec.
        report = dict(spec)
        _write_json(destination / "report.json", report)
        _write_json(destination / "provenance.json", provenance)
        payload = {"report": report, "provenance": provenance,
                   "asset_paths": asset_paths, "binding_note": BINDING_NOTE}
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as stream:
            json.dump(payload, stream, ensure_ascii=False, allow_nan=False)
            payload_path = Path(stream.name)
        try:
            diagnostics = _render(payload_path, destination)
        finally:
            payload_path.unlink(missing_ok=True)
        if _sha256(spec_path) != spec_hash or any(_sha256(a["absolute_path"]) != source_hashes[a["id"]] for a in artifacts):
            _fail("Source evidence changed while rendering")
        if any(_sha256(destination / asset_paths[a["id"]]) != source_hashes[a["id"]] for a in artifacts):
            _fail("Copied report evidence differs from its recorded source")
        outputs = {}
        for name in ("report.json", "report.html", "report.pdf", "provenance.json"):
            path = destination / name
            if not path.is_file():
                _fail(f"Renderer did not create {name}")
            outputs[name] = {"path": str(path), "sha256": _sha256(path), "bytes": path.stat().st_size}
        return {
            "status": "rendered",
            "scientific_verification": "not_performed",
            "output_dir": str(destination),
            "report": outputs["report.json"],
            "html": outputs["report.html"],
            "pdf": outputs["report.pdf"],
            "provenance": outputs["provenance.json"],
            "assets": {a["id"]: str(destination / asset_paths[a["id"]]) for a in artifacts},
            "renderer": diagnostics,
            "binding_note": BINDING_NOTE,
        }
    except Exception:
        # Never leave a partially rendered directory that looks like valid evidence.
        if created and destination.exists():
            shutil.rmtree(destination, ignore_errors=True)
        raise
