"""Prospective, arm-neutral evidence registry for completion.json.

Schema version 1 permits exactly these top-level keys:
  schema_version (integer 1, not bool), status ("complete", "incomplete", or
  "unsupported"), components (object), measurements (object), plot (object),
  snapshots (optional array), and report (optional object).

components maps arbitrary component names to objects with exactly:
  parameters: a reference {path, pointer}
  outputs: an object mapping arbitrary roles to relative file paths
  replay_outputs: optional object mapping arbitrary roles to relative paths
No AutoCARP manifest or model/role/path naming convention is required.

measurements maps arbitrary names to references {path, pointer, unit}, where
unit is a nonempty string.  A reference path is resolved relative to the
workspace; pointer is empty for the whole JSON value or an RFC 6901 JSON
pointer.  plot is an object with exactly png and csv relative paths.
snapshots, when present, is an array of {root, path, pointer}; root and path
are relative and pointer identifies a file-hash map in the referenced JSON.
Actual snapshot hashes and chronology checks belong to the manager.  report,
when present, is an object with pdf and spec paths and optional html path.

limitations, when present, is an array.  The top-level status, components,
measurements, and plot keys are required.  Components and measurements may be
empty for incomplete/unsupported registries.  A complete registry must have
at least one measurement; components may be empty for provided-data-only work.

The public entry point is exactly completion.json, a regular non-symlink file
of at most 256 KiB under the resolved workspace.  JSON must be finite UTF-8.
This module validates structure and safe references, not scientific quality,
renderer choice, simulation results, or task-specific artifact requirements.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path, PurePosixPath
from typing import Any


class ContractError(ValueError):
    """A finite, caller-safe evidence contract violation."""


_MAX_REGISTRY = 256 * 1024
_MAX_SOURCE = 20 * 1024 * 1024
_TOP = {"schema_version", "status", "components", "measurements", "plot", "snapshots", "report", "limitations"}
_REQUIRED = {"schema_version", "status", "components", "measurements", "plot"}
_STATUSES = {"complete", "incomplete", "unsupported"}


def _fail(message: str) -> None:
    raise ContractError(message)


def _exact(obj: Any, required: set[str], optional: set[str] = frozenset(), where: str = "object") -> dict:
    if not isinstance(obj, dict):
        _fail(f"{where} must be an object")
    keys = set(obj)
    missing = required - keys
    unknown = keys - required - set(optional)
    if missing:
        _fail(f"{where} missing required key")
    if unknown:
        _fail(f"{where} has unknown key")
    return obj


def _relative(value: Any, where: str = "path") -> str:
    if not isinstance(value, str) or not value:
        _fail(f"{where} must be a nonempty relative POSIX path")
    if "\x00" in value or "\\" in value:
        _fail(f"{where} is not a safe relative POSIX path")
    p = PurePosixPath(value)
    if value.startswith("/") or p.is_absolute() or ".." in p.parts:
        _fail(f"{where} is not a safe relative POSIX path")
    if any(part in ("", ".", "..") for part in value.split("/")):
        _fail(f"{where} is not normalized")
    return value


def _pointer(value: Any, where: str = "pointer") -> str:
    if not isinstance(value, str):
        _fail(f"{where} must be a string")
    if value == "":
        return value
    if not value.startswith("/"):
        _fail(f"{where} must be empty or start with slash")
    i = 0
    while i < len(value):
        if value[i] == "~":
            if i + 1 >= len(value) or value[i + 1] not in "01":
                _fail(f"{where} has invalid escape")
            i += 2
        else:
            i += 1
    return value


def _json_value(value: Any, where: str = "JSON") -> Any:
    if value is None or isinstance(value, (bool, str, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            _fail(f"{where} contains nonfinite number")
        return value
    if isinstance(value, list):
        for item in value:
            _json_value(item, where)
        return value
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                _fail(f"{where} has nonstring key")
            _json_value(item, where)
        return value
    _fail(f"{where} has unsupported value")


def _unique_keys(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            _fail("JSON contains duplicate keys")
        value[key] = item
    return value


def _load_json(path: Path, limit: int, where: str) -> Any:
    try:
        if not path.is_file():
            _fail(f"{where} is not a regular file")
        size = path.stat().st_size
        if size > limit:
            _fail(f"{where} exceeds size limit")
        with path.open("rb") as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            _fail(f"{where} exceeds size limit")
        text = raw.decode("utf-8")
        value = json.loads(text, object_pairs_hook=_unique_keys, parse_constant=lambda token: (_fail(f"{where} has nonfinite number")))
    except ContractError:
        raise
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError):
        _fail(f"{where} is not valid finite UTF-8 JSON")
    try:
        return _json_value(value, where)
    except ContractError:
        raise
    except (RecursionError, ValueError, TypeError):
        _fail(f"{where} has invalid JSON value")


def _parts(pointer: str) -> list[str]:
    if pointer == "":
        return []
    result = []
    for raw in pointer[1:].split("/"):
        out = []
        i = 0
        while i < len(raw):
            if raw[i] == "~":
                out.append("~" if raw[i + 1] == "0" else "/")
                i += 2
            else:
                out.append(raw[i])
                i += 1
        result.append("".join(out))
    return result


def _resolve_pointer(document: Any, pointer: str) -> Any:
    current = document
    for token in _parts(pointer):
        if isinstance(current, dict):
            if token not in current:
                _fail("pointer target is missing")
            current = current[token]
        elif isinstance(current, list):
            if token == "0":
                index = 0
            elif token and token[0] in "123456789" and token.isdigit():
                index = int(token)
            else:
                _fail("pointer has invalid array index")
            if index >= len(current):
                _fail("pointer array index is out of range")
            current = current[index]
        else:
            _fail("pointer traverses a scalar")
    return current


class EvidenceRegistry:
    """Validated evidence registry rooted at a resolved workspace."""

    def __init__(self, workspace: str | os.PathLike[str], allowed_inputs: Any = ()):
        try:
            candidate = Path(workspace).expanduser()
            if candidate.is_symlink():
                _fail("workspace must not be a symlink")
            root = candidate.resolve(strict=True)
        except (OSError, RuntimeError, TypeError, ValueError):
            _fail("workspace is not resolvable")
        if not root.is_dir():
            _fail("workspace is not a directory")
        self.workspace = root
        self._allowed_inputs: set[Path] = set()
        try:
            candidates = tuple(allowed_inputs)
        except TypeError:
            _fail("allowed_inputs must be an iterable of files")
        for item in candidates:
            try:
                p = Path(item).expanduser()
                if not p.is_absolute():
                    p = root / p
                resolved = p.resolve(strict=True)
            except (OSError, RuntimeError, TypeError, ValueError):
                _fail("allowed input is not resolvable")
            if not resolved.is_file():
                _fail("allowed input is not a regular file")
            self._allowed_inputs.add(resolved)
        entry = root / "completion.json"
        try:
            if entry.is_symlink() or not entry.is_file():
                _fail("completion.json must be a regular nonsymlink file")
            entry.resolve(strict=True).relative_to(root)
        except ContractError:
            raise
        except (OSError, RuntimeError, ValueError):
            _fail("completion.json is outside workspace")
        self.data = _load_json(entry, _MAX_REGISTRY, "completion.json")
        self._validate()

    def _validate(self) -> None:
        data = _exact(self.data, _REQUIRED, _TOP - _REQUIRED, "registry")
        version = data["schema_version"]
        if isinstance(version, bool) or not isinstance(version, int) or version != 1:
            _fail("schema_version must be integer 1")
        if not isinstance(data["status"], str) or data["status"] not in _STATUSES:
            _fail("status is invalid")
        components = data["components"]
        measurements = data["measurements"]
        if not isinstance(components, dict) or not isinstance(measurements, dict):
            _fail("components and measurements must be objects")
        if data["status"] == "complete" and not measurements:
            _fail("complete registry requires measurements")
        self._validate_plot(data["plot"])
        for name, component in components.items():
            if not isinstance(name, str) or not name:
                _fail("component name must be nonempty string")
            self._validate_component(component)
        for name, ref in measurements.items():
            if not isinstance(name, str) or not name:
                _fail("measurement name must be nonempty string")
            self._validate_ref(ref, True, "measurement")
        if "snapshots" in data:
            snaps = data["snapshots"]
            if not isinstance(snaps, list):
                _fail("snapshots must be an array")
            for snap in snaps:
                _exact(snap, {"root", "path", "pointer"}, where="snapshot")
                _relative(snap["root"], "snapshot root")
                _relative(snap["path"], "snapshot path")
                _pointer(snap["pointer"], "snapshot pointer")
        if "report" in data:
            report = _exact(data["report"], {"pdf", "spec"}, {"html"}, "report")
            _relative(report["pdf"], "report pdf")
            _relative(report["spec"], "report spec")
            if "html" in report:
                _relative(report["html"], "report html")
        if "limitations" in data and not isinstance(data["limitations"], list):
            _fail("limitations must be an array")

    @staticmethod
    def _validate_ref(ref: Any, need_unit: bool, where: str) -> None:
        required = {"path", "pointer", "unit"} if need_unit else {"path", "pointer"}
        optional = set() if need_unit else {"unit"}
        _exact(ref, required, optional, where)
        _relative(ref["path"], f"{where} path")
        _pointer(ref["pointer"], f"{where} pointer")
        if need_unit:
            if not isinstance(ref["unit"], str) or not ref["unit"].strip():
                _fail(f"{where} unit must be nonempty string")
        elif "unit" in ref and (not isinstance(ref["unit"], str) or not ref["unit"].strip()):
            _fail(f"{where} unit must be nonempty string")

    @staticmethod
    def _validate_plot(plot: Any) -> None:
        _exact(plot, {"png", "csv"}, where="plot")
        _relative(plot["png"], "plot png")
        _relative(plot["csv"], "plot csv")

    def _validate_component(self, component: Any) -> None:
        _exact(component, {"parameters", "outputs"}, {"replay_outputs"}, "component")
        self._validate_ref(component["parameters"], False, "parameters")
        for key in ("outputs", "replay_outputs"):
            if key not in component:
                continue
            outputs = component[key]
            if not isinstance(outputs, dict):
                _fail(f"component {key} must be an object")
            for role, path in outputs.items():
                if not isinstance(role, str) or not role:
                    _fail("output role must be nonempty string")
                _relative(path, "output path")

    def file(self, relative: str, allow_inputs: bool = False) -> Path:
        """Resolve a safe registry path without permitting arbitrary reads."""
        rel = _relative(relative)
        candidate = self.workspace.joinpath(*PurePosixPath(rel).parts)
        try:
            resolved = candidate.resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            _fail("referenced file does not exist")
        try:
            resolved.relative_to(self.workspace)
            inside = True
        except ValueError:
            inside = False
        if inside:
            if not resolved.is_file():
                _fail("referenced path is not a file")
            return resolved
        if allow_inputs and resolved in self._allowed_inputs and resolved.is_file():
            return resolved
        _fail("external file is not an allowed provided input")

    def read_ref(self, ref: Any, require_unit: bool = False) -> Any:
        """Read and return the JSON value selected by a validated reference."""
        self._validate_ref(ref, require_unit, "reference")
        source = self.file(ref["path"], allow_inputs=True)
        document = _load_json(source, _MAX_SOURCE, "referenced source")
        return _resolve_pointer(document, ref["pointer"])

    def measurement(self, name: str) -> dict:
        """Return {value, unit, path, pointer} for a declared measurement."""
        if not isinstance(name, str) or name not in self.data["measurements"]:
            _fail("measurement is not declared")
        ref = self.data["measurements"][name]
        value = self.read_ref(ref, require_unit=True)
        if isinstance(value, (dict,)):
            _fail("measurement result must be scalar or list")
        if not isinstance(value, (type(None), bool, int, float, str, list)):
            _fail("measurement result must be scalar or list")
        _json_value(value, "measurement result")
        return {
            "value": value,
            "unit": ref["unit"],
            "path": str(self.file(ref["path"], allow_inputs=True)),
            "pointer": ref["pointer"],
        }


def load_registry(workspace: str | os.PathLike[str], allowed_inputs: Any = ()) -> EvidenceRegistry:
    """Load and validate workspace/completion.json."""
    return EvidenceRegistry(workspace, allowed_inputs)
