from __future__ import annotations

import copy
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
from typing import Any

from autocarp.science import ScienceError
from autocarp.study_contract import ensure_writable

_MAX_INPUT_BYTES = 200 * 1024
_MAX_STRING_CHARS = 20_000
_MAX_PARAGRAPHS = 50
_NARRATIVE_KEYS = ("summary", "methods", "results", "limitations", "conclusions")
_SOURCE_ID = "agent-narrative-source"
_RESERVED_NAMES = {"report-spec.json", "simulation.json", "simulation-result.json", "report.json"}


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_finite_json(value: Any) -> bool:
    if value is None or isinstance(value, (str, bool, int)):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, list):
        return all(_is_finite_json(item) for item in value)
    if isinstance(value, dict):
        return all(isinstance(key, str) and _is_finite_json(item) for key, item in value.items())
    return False


def _validate_text(value: Any, *, field: str, list_item: bool = False) -> str:
    label = f"{field} entry" if list_item else field
    if not isinstance(value, str):
        raise ScienceError(f"{label} must be a string")
    if not value.strip():
        raise ScienceError(f"{label} must be nonempty")
    if len(value) > _MAX_STRING_CHARS:
        raise ScienceError(f"{label} exceeds {_MAX_STRING_CHARS} characters")
    return value


def _validate_narrative(raw: bytes) -> dict[str, Any]:
    if len(raw) > _MAX_INPUT_BYTES:
        raise ScienceError(f"narrative exceeds {_MAX_INPUT_BYTES} bytes")
    if not raw:
        raise ScienceError("narrative is empty")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ScienceError("narrative must be UTF-8 JSON") from exc
    try:
        data = json.loads(text, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
    except (json.JSONDecodeError, ValueError) as exc:
        raise ScienceError("narrative must be valid finite JSON") from exc
    if not isinstance(data, dict):
        raise ScienceError("narrative must be a JSON object")
    if set(data) != set(_NARRATIVE_KEYS):
        raise ScienceError("narrative must contain exactly the five narrative fields")
    if not _is_finite_json(data):
        raise ScienceError("narrative JSON must be finite")

    summary = _validate_text(data["summary"], field="summary")
    paragraphs: dict[str, list[str]] = {}
    for key in _NARRATIVE_KEYS[1:]:
        value = data[key]
        if not isinstance(value, list):
            raise ScienceError(f"{key} must be a list")
        if not value:
            raise ScienceError(f"{key} must be nonempty")
        if len(value) > _MAX_PARAGRAPHS:
            raise ScienceError(f"{key} exceeds {_MAX_PARAGRAPHS} paragraphs")
        paragraphs[key] = [_validate_text(item, field=key, list_item=True) for item in value]
    return {"summary": summary, **paragraphs}


def _resolve_confined_file(workspace: Path, narrative_path: str | os.PathLike[str]) -> tuple[Path, str]:
    if not isinstance(narrative_path, (str, os.PathLike)):
        raise ScienceError("narrative_path must be path-like")
    raw_path = os.fspath(narrative_path)
    if not raw_path or "\x00" in raw_path:
        raise ScienceError("invalid narrative path")
    candidate = Path(raw_path)
    if candidate.is_absolute():
        try:raw_path=candidate.relative_to(Path(os.path.abspath(workspace))).as_posix()
        except ValueError as error:raise ScienceError("narrative path escapes workspace") from error
        candidate=Path(raw_path)
    pure = PurePosixPath(raw_path)
    if any(part in ("", ".", "..") for part in pure.parts):
        raise ScienceError("narrative_path escapes workspace")
    if pure.as_posix() != raw_path:
        raise ScienceError("narrative_path must use normalized relative POSIX form")

    workspace_abs = Path(os.path.abspath(workspace))
    workspace_real = workspace_abs.resolve(strict=True)
    current = workspace_abs
    for part in pure.parts:
        current = current / part
        if current.is_symlink():
            raise ScienceError("narrative path contains a symlink")
    try:
        resolved = (workspace_abs / candidate).resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ScienceError("narrative must be an existing regular file") from exc
    try:
        resolved.relative_to(workspace_real)
    except ValueError as exc:
        raise ScienceError("narrative path escapes workspace")
    if not resolved.is_file() or resolved.is_symlink():
        raise ScienceError("narrative must be an existing regular non-symlink file")
    return resolved, pure.as_posix()


def _next_spec_path(workspace: Path) -> Path:
    for number in range(1, 10_000):
        candidate = workspace / f"report-spec-{number:03d}.json"
        if candidate.name in _RESERVED_NAMES:
            continue
        if candidate.exists() or candidate.is_symlink():
            continue
        return candidate
    raise ScienceError("no report spec version available")


def _write_exclusive(path: Path, payload: bytes) -> None:
    ensure_writable(path)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
    except FileExistsError as exc:
        raise ScienceError("report spec already exists") from exc
    except OSError as exc:
        raise ScienceError("cannot create report spec") from exc
    try:
        with os.fdopen(fd, "wb") as handle:
            fd = -1
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    except Exception as exc:
        try:
            if fd >= 0:
                os.close(fd)
        finally:
            try:
                path.unlink()
            except OSError:
                pass
        if isinstance(exc, ScienceError):
            raise
        raise ScienceError("failed to write report spec") from exc


def compose_narrative(workspace, template, narrative_path):
    workspace_path = Path(workspace)
    if workspace_path.is_symlink():raise ScienceError("workspace must not be a symlink")
    if not workspace_path.is_absolute():
        raise ScienceError("workspace must be absolute")
    try:
        workspace_path = workspace_path.resolve(strict=True)
    except OSError as exc:
        raise ScienceError("workspace must exist") from exc
    if not workspace_path.is_dir():
        raise ScienceError("workspace must be a directory")
    if not isinstance(template, dict):
        raise ScienceError("template must be a report-spec object")

    narrative_file, narrative_rel = _resolve_confined_file(Path(workspace), narrative_path)
    if narrative_file.stat().st_size>_MAX_INPUT_BYTES:raise ScienceError("narrative exceeds size limit")
    try:
        raw_narrative = narrative_file.read_bytes()
    except OSError as exc:
        raise ScienceError("cannot read narrative") from exc
    narrative = _validate_narrative(raw_narrative)

    if any(isinstance(item, dict) and item.get("id") == _SOURCE_ID for item in template.get("artifacts", [])):
        raise ScienceError("narrative source artifact id collision")

    spec = copy.deepcopy(template)
    for key in _NARRATIVE_KEYS:
        spec[key] = copy.deepcopy(narrative[key])
    artifacts = spec.get("artifacts")
    if not isinstance(artifacts, list):
        raise ScienceError("template artifacts must be a list")
    artifacts.append({
        "id": _SOURCE_ID,
        "label": "Agent narrative source",
        "path": narrative_rel,
        "role": "source",
    })

    source_info = {
        "path": str(narrative_file),
        "sha256": _sha256(raw_narrative),
        "bytes": len(raw_narrative),
    }
    try:
        payload = json.dumps(spec, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8") + b"\n"
    except (TypeError, ValueError) as exc:
        raise ScienceError("generated report spec must be finite UTF-8 JSON") from exc

    output_path = _next_spec_path(workspace_path)
    if narrative_file.read_bytes()!=raw_narrative:raise ScienceError("narrative changed during composition")
    _write_exclusive(output_path, payload)
    return {
        "spec_path": str(output_path),
        "spec_sha256": _sha256(payload),
        "narrative_source": source_info,
    }


def validate_inline_narrative(value):
    """Validate only agent-authored fields using the existing file-input rules."""
    try:raw = json.dumps(value,ensure_ascii=False,allow_nan=False,indent=2).encode('utf-8')+b'\n'
    except (TypeError,ValueError,UnicodeError) as error:raise ScienceError('narrative must be finite UTF-8 JSON') from error
    return _validate_narrative(raw)


def write_inline_narrative(workspace, value):
    """Store a validated authored source under a fresh version; never overwrite."""
    from autocarp.workflow_export import workspace_path
    value = validate_inline_narrative(value)
    root = workspace_path(workspace)
    payload = json.dumps(value,ensure_ascii=False,allow_nan=False,indent=2).encode('utf-8')+b'\n'
    _validate_narrative(payload)  # Check the exact persisted representation before writing.
    for number in range(1,10_000):
        path = root/f'agent-narrative-{number:03d}.json'
        if not path.exists() and not path.is_symlink():
            _write_exclusive(path,payload)
            return str(path)
    raise ScienceError('No narrative source version available')
