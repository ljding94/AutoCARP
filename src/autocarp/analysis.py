"""Manifest-driven scientific verification for AutoCARP runs (CA-04).

The runner (CA-03) owns the run manifest and execution records.  This module
reads that manifest, verifies the scientific artifacts, and writes
``result.json`` next to it.  Execution completion and scientific verification
are reported independently: a successful subprocess is not scientific evidence.

The runner manifest is consumed unchanged. The fields read by analysis are
documented in ``docs/reference/analysis-contract.md``.
"""

from __future__ import annotations

import argparse
import array
import hashlib
import json
import math
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
RESULT_KIND = "autocarp.analysis.result"
MANIFEST_NAME = "manifest.json"
RESULT_NAME = "result.json"
IGB_HEADER_BYTES = 1024

# Pinned CA-02 reference.  Transcribed from
# tests/fixtures/cell_to_tissue/measurements.json at acfcc6e; a test asserts
# the two stay identical so the analysis cannot silently drift from CA-02.
CA02_REFERENCE: dict[str, Any] = {
    "work_item": "CA-02",
    "recipe": "cell-to-tissue",
    "model": "DrouhardRoberge",
    "source": "tests/fixtures/cell_to_tissue/measurements.json@acfcc6e",
    "variants": {
        "default": {
            "init_method": None,
            "vm_t0_mV": -86.926865,
            "vm_t0_mV_float32": -86.92686462402344,
            "cai_t0_uM": 0.3,
            "cai_t0_uM_float32": 0.30000001192092896,
            "tutorial_vm_mV": -86.9269,
            "tutorial_cai": 0.3,
        },
        "sv_init": {
            "init_method": "sv_init",
            "vm_t0_mV": -85.7103,
            "vm_t0_mV_float32": -85.71029663085938,
            "cai_t0_uM": 0.172033,
            "cai_t0_uM_float32": 0.17203299701213837,
            "tutorial_vm_mV": -85.7103,
            "tutorial_cai": 0.172033,
        },
    },
    "units": {"Vm": "mV", "Cai": "uM", "time": "ms"},
    "tolerances": {"vm_abs_mV": 0.001, "cai_abs_uM": 0.0001},
    "igb": {
        "header_bytes": IGB_HEADER_BYTES,
        "dtype": "little-endian float32",
        "frames": 51,
        "nodes": 2601,
    },
    "protocol": {"bcl_ms": 500, "pulses": 10, "duration_ms": 5000.0},
    "state_fixture_sha256": "e9f60d433013580378edf5945cb0b918d8db894dca762f42d72c38c03a82850e",
}

LOAD_RE = re.compile(r"read_sv\(\):\s*Initialization using file:\s*(\S+)")
SAVE_RE = re.compile(r"save_sv\(\):\s*Saving state vector to file:\s*(\S+)")


class AnalysisError(Exception):
    """A manifest-level problem that prevents scientific verification."""


class ArtifactError(Exception):
    """A missing, malformed, or unreadable scientific artifact."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def parse_parameters(path: Path) -> dict[str, str]:
    """Parse openCARP ``key = value`` parameter files, ignoring comments."""
    parameters: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        parameters[key.strip()] = value.strip()
    return parameters


def parse_state_vector(path: Path) -> tuple[str | None, dict[str, str]]:
    """Read an INIT.sv file by its ``# name`` annotations, not line numbers."""
    entries: dict[str, str] = {}
    model_lines: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "#" in line:
            value, name = line.split("#", 1)
            name = name.strip()
            if not name:
                continue
            if name in entries:
                raise ArtifactError(f"duplicate state entry '{name}' in {path.name}")
            entries[name] = value.strip()
        elif line.strip():
            model_lines.append(line.strip())
    if len(model_lines) > 1:
        raise ArtifactError(f"ambiguous ionic model lines in {path.name}: {model_lines}")
    return (model_lines[0] if model_lines else None), entries


def parse_igb_header(header: bytes) -> dict[str, Any]:
    text = header.decode("ascii", errors="replace")
    fields: dict[str, str] = {}
    for match in re.finditer(r"([A-Za-z_][\w]*):([^\s]+)", text):
        fields.setdefault(match.group(1), match.group(2))
    missing = [key for key in ("x", "y", "z", "t", "type") if key not in fields]
    if missing:
        raise ArtifactError(f"IGB header is missing {', '.join(missing)}")
    try:
        shape = {key: int(fields[key]) for key in ("x", "y", "z", "t")}
    except ValueError as error:
        raise ArtifactError(f"IGB header has non-integer dimensions: {error}") from error
    if any(value <= 0 for value in shape.values()):
        raise ArtifactError(f"IGB header has invalid dimensions: {shape}")
    if fields["type"] not in {"float", "double"}:
        raise ArtifactError(f"unsupported IGB sample type: {fields['type']}")
    return {
        **shape,
        "type": fields["type"],
        "byte_order": fields.get("systeme", "little_endian"),
        "units": fields.get("unites"),
        "time_units": fields.get("unites_t"),
    }


def read_igb_frame(path: Path, frame: int = 0) -> tuple[dict[str, Any], list[float], dict[str, Any]]:
    """Read one frame of an IGB file and validate its declared shape."""
    data = path.read_bytes()
    if len(data) < IGB_HEADER_BYTES:
        raise ArtifactError(f"truncated IGB header: {len(data)} bytes")
    header = parse_igb_header(data[:IGB_HEADER_BYTES])
    nodes = header["x"] * header["y"] * header["z"]
    frames = header["t"]
    if not 0 <= frame < frames:
        raise ArtifactError(f"frame {frame} outside IGB with {frames} frames")
    typecode = "f" if header["type"] == "float" else "d"
    itemsize = 4 if typecode == "f" else 8
    expected = IGB_HEADER_BYTES + nodes * frames * itemsize
    if len(data) < expected:
        raise ArtifactError(
            f"truncated IGB data: header declares {frames} frames x {nodes} nodes "
            f"({expected} bytes), file has {len(data)} bytes"
        )
    values = array.array(typecode)
    values.frombytes(data[IGB_HEADER_BYTES:expected])
    file_is_little = header["byte_order"] != "big_endian"
    if file_is_little != (sys.byteorder == "little"):
        values.byteswap()
    start = frame * nodes
    frame_values = list(values[start:start + nodes])
    return header, frame_values, {
        "nodes": nodes,
        "frames": frames,
        "trailing_bytes": len(data) - expected,
    }


def _safe_artifact(run_dir: Path, relative: Any, label: str) -> Path:
    if not isinstance(relative, str) or not relative.strip():
        raise ArtifactError(f"manifest does not declare {label}")
    candidate = Path(relative)
    if candidate.is_absolute():
        raise ArtifactError(f"{label} must be relative to the run directory: {relative}")
    resolved = (run_dir / candidate).resolve()
    root = run_dir.resolve()
    if resolved != root and root not in resolved.parents:
        raise ArtifactError(f"{label} escapes the run directory: {relative}")
    return resolved


def _display_path(run_dir: Path, path: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(run_dir.resolve()))
    except (OSError, ValueError):
        return str(path)


def _variant_logs(artifacts: dict[str, Any]) -> list[str]:
    return [artifacts[key] for key in ("stdout", "stderr", "electrics_log") if key in artifacts]


class RunAnalysis:
    """Verify one run directory against the pinned reference."""

    def __init__(
        self,
        run_dir: Path,
        manifest: dict[str, Any],
        *,
        manifest_path: Path,
        manifest_sha256: str,
        reference: dict[str, Any] | None = None,
    ) -> None:
        self.run_dir = run_dir
        self.manifest = manifest
        self.manifest_path = manifest_path
        self.manifest_sha256 = manifest_sha256
        self.reference = reference or CA02_REFERENCE
        self.checks: list[dict[str, Any]] = []
        self.variant_results: dict[str, Any] = {}
        self.current_variant: str | None = None

    # -- check recording -------------------------------------------------
    def add_check(
        self,
        check_id: str,
        status: str,
        message: str,
        *,
        required: bool = True,
        evidence: dict[str, Any] | None = None,
    ) -> None:
        assert status in {"pass", "fail", "warn", "skip"}
        self.checks.append({
            "id": check_id,
            "variant": self.current_variant,
            "status": status,
            "required": required,
            "message": message,
            "evidence": evidence or {},
        })

    def pass_(self, check_id: str, message: str, **kwargs: Any) -> None:
        self.add_check(check_id, "pass", message, **kwargs)

    def fail(self, check_id: str, message: str, **kwargs: Any) -> None:
        self.add_check(check_id, "fail", message, **kwargs)

    def warn(self, check_id: str, message: str, **kwargs: Any) -> None:
        self.add_check(check_id, "warn", message, **kwargs)

    # -- manifest --------------------------------------------------------
    def validate_manifest(self) -> None:
        manifest = self.manifest
        if type(manifest.get("schema_version")) is not int:
            raise AnalysisError("manifest schema_version must be an integer")
        if manifest["schema_version"] != SCHEMA_VERSION:
            raise AnalysisError(
                f"unsupported manifest schema_version {manifest['schema_version']}; "
                f"this analysis supports {SCHEMA_VERSION}"
            )
        if not isinstance(manifest.get("run_id"), str) or not manifest["run_id"].strip():
            raise AnalysisError("manifest run_id must be a non-empty string")
        if manifest.get("recipe_id") != self.reference["recipe"]:
            raise AnalysisError(f"manifest recipe_id must be {self.reference['recipe']!r}")
        execution_status = manifest.get("execution_status")
        if execution_status not in ("running", "succeeded", "failed", "interrupted"):
            raise AnalysisError("manifest execution_status is missing or invalid")
        variants = manifest.get("variants")
        if not isinstance(variants, dict) or variants.keys() != self.reference["variants"].keys():
            raise AnalysisError("manifest must declare both default and sv_init variants")
        for name, spec in variants.items():
            if not isinstance(spec, dict):
                raise AnalysisError(f"manifest variant '{name}' must be an object")
            if not isinstance(spec.get("artifacts"), dict):
                raise AnalysisError(f"manifest variant '{name}' must declare an artifact map")
            if spec.get("working_directory") != name:
                raise AnalysisError(f"manifest variant '{name}' must use its own working directory")
            stages = spec.get("stages")
            if not isinstance(stages, list) or not stages or any(not isinstance(stage, dict) for stage in stages):
                raise AnalysisError(f"manifest variant '{name}' must declare its execution stages")
            if execution_status == "succeeded" and any(stage.get("status") != "succeeded" for stage in stages):
                raise AnalysisError(f"manifest variant '{name}' has an unfinished or unsuccessful stage")
        self.pass_(
            "manifest.valid",
            f"manifest schema_version {SCHEMA_VERSION} for run {manifest['run_id']}",
            evidence={"recipe": manifest["recipe_id"], "variants": sorted(variants)},
        )

    # -- artifacts -------------------------------------------------------
    def resolve(self, relative: Any, label: str) -> Path | None:
        try:
            return _safe_artifact(self.run_dir, relative, label)
        except ArtifactError as error:
            self.fail(f"{self.current_variant}.{label}.path", str(error))
            return None

    def read_parameters(self, spec: dict[str, Any]) -> dict[str, str] | None:
        label = "parameters"
        path = self.resolve(spec.get("parameters"), label)
        if path is None:
            return None
        if not path.is_file():
            self.fail(
                f"{self.current_variant}.parameters.present",
                f"parameters.par is missing: {_display_path(self.run_dir, path)}",
            )
            return None
        try:
            parameters = parse_parameters(path)
        except OSError as error:
            self.fail(f"{self.current_variant}.parameters.present", f"cannot read parameters.par: {error}")
            return None
        self.pass_(
            f"{self.current_variant}.parameters.present",
            "resolved tissue parameters are present",
            evidence={"path": _display_path(self.run_dir, path)},
        )
        return parameters

    def check_model(self, parameters: dict[str, str] | None) -> None:
        expected = self.reference["model"]
        if parameters is None:
            self.fail(f"{self.current_variant}.parameters.model", "cannot check ionic model without parameters.par")
            return
        model = parameters.get("imp_region[0].im")
        if model != expected:
            self.fail(
                f"{self.current_variant}.parameters.model",
                f"tissue ionic model is {model!r}, expected {expected!r}",
                evidence={"expected": expected, "observed": model},
            )
        else:
            self.pass_(
                f"{self.current_variant}.parameters.model",
                f"tissue uses ionic model {expected}",
                evidence={"model": model},
            )

    def measure_igb(
        self,
        spec: dict[str, Any],
        *,
        key: str,
        quantity: str,
        expected_unit: str,
        reference_value: float,
        tolerance: float,
        pinned_float32: float,
    ) -> dict[str, Any] | None:
        variant = self.current_variant
        path = self.resolve(spec.get(key), key)
        if path is None:
            return None
        source = _display_path(self.run_dir, path)
        if not path.is_file():
            self.fail(f"{variant}.{quantity}.present", f"{quantity} output is missing: {source}")
            return None
        self.pass_(f"{variant}.{quantity}.present", f"{quantity} output is present", evidence={"path": source})
        try:
            header, frame_values, info = read_igb_frame(path, 0)
        except (ArtifactError, OSError) as error:
            self.fail(f"{variant}.{quantity}.parse", f"cannot parse {source}: {error}")
            return None
        self.pass_(
            f"{variant}.{quantity}.parse",
            f"parsed IGB frame 0 ({info['frames']} frames x {info['nodes']} nodes, {header['type']})",
            evidence={"path": source, **info, "byte_order": header["byte_order"]},
        )
        if info["trailing_bytes"]:
            self.warn(
                f"{variant}.{quantity}.parse.trailing",
                f"{source} has {info['trailing_bytes']} trailing bytes after the declared IGB shape",
                required=False,
            )
        if not all(math.isfinite(value) for value in frame_values):
            self.fail(f"{variant}.{quantity}.finite", f"{quantity} frame 0 contains non-finite values")
            return None
        first = frame_values[0]
        uniform = all(value == first for value in frame_values)
        if not uniform:
            self.fail(
                f"{variant}.{quantity}.uniform",
                f"{quantity} frame 0 is not uniform across {info['nodes']} nodes "
                f"(min {min(frame_values)}, max {max(frame_values)})",
            )
            return None
        self.pass_(
            f"{variant}.{quantity}.uniform",
            f"{quantity} frame 0 is uniform across {info['nodes']} nodes",
            evidence={"value": first},
        )

        unit = header["units"]
        unit_source = f"IGB header unites:{unit}" if unit else "CA-02 reference"
        if unit is None:
            self.warn(
                f"{variant}.{quantity}.unit",
                f"{source} does not declare units; using reference unit {expected_unit}",
                required=False,
            )
        elif unit != expected_unit:
            self.fail(
                f"{variant}.{quantity}.unit",
                f"{quantity} unit is {unit!r} in {source}, expected {expected_unit!r}",
                evidence={"observed": unit, "expected": expected_unit},
            )
        else:
            self.pass_(
                f"{variant}.{quantity}.unit",
                f"{quantity} unit is {expected_unit} ({unit_source})",
                evidence={"unit": unit, "source": unit_source},
            )

        delta = abs(first - reference_value)
        within = delta <= tolerance
        measurement = {
            "value": first,
            "unit": expected_unit,
            "unit_source": unit_source,
            "source": source,
            "frame": 0,
            "time": 0.0,
            "time_unit": header["time_units"] or self.reference["units"]["time"],
            "nodes": info["nodes"],
            "frames": info["frames"],
            "uniform": uniform,
            "reference": {
                "value": reference_value,
                "source": self.reference["source"],
                "delta": delta,
                "tolerance": tolerance,
                "within_tolerance": within,
            },
            "pinned_float32": pinned_float32,
            "matches_pinned_float32": first == pinned_float32,
        }
        if within:
            self.pass_(
                f"{variant}.{quantity}.reference",
                f"{quantity}(t=0) = {first:.12g} {expected_unit}; "
                f"|delta| = {delta:.3g} <= {tolerance} {expected_unit}",
                evidence=measurement["reference"],
            )
        else:
            self.fail(
                f"{variant}.{quantity}.reference",
                f"{quantity}(t=0) = {first:.12g} {expected_unit} is outside tolerance: "
                f"|delta| = {delta:.6g} > {tolerance} {expected_unit} "
                f"(reference {reference_value} {expected_unit})",
                evidence=measurement["reference"],
            )
        return measurement

    def check_cai_parameter_units(self, parameters: dict[str, str] | None, cai_present: bool) -> None:
        if not cai_present:
            return
        variant = self.current_variant
        if parameters is None:
            self.fail(f"{variant}.Cai.parameter_units", "cannot confirm Cai units without parameters.par")
            return
        declared = parameters.get("gvec[0].units")
        if declared is None:
            self.warn(
                f"{variant}.Cai.parameter_units",
                "parameters.par does not declare gvec[0].units; IGB header is the unit source",
                required=False,
            )
        elif declared != self.reference["units"]["Cai"]:
            self.fail(
                f"{variant}.Cai.parameter_units",
                f"parameters.par declares Cai units {declared!r}, expected 'uM'",
                evidence={"observed": declared, "expected": "uM"},
            )
        else:
            self.pass_(
                f"{variant}.Cai.parameter_units",
                "parameters.par declares Cai output units uM",
                evidence={"unit": declared},
            )

    def check_state(self, spec: dict[str, Any], parameters: dict[str, str] | None) -> dict[str, Any] | None:
        variant = self.current_variant
        expected_model = self.reference["model"]
        artifacts = spec["artifacts"]
        configured_expected = "INIT.sv"
        configured = parameters.get("imp_region[0].im_sv_init") if parameters else None
        if configured is None:
            self.fail(
                f"{variant}.state.configured",
                "sv_init parameters.par does not set imp_region[0].im_sv_init",
            )
        elif configured != configured_expected:
            self.fail(
                f"{variant}.state.configured",
                f"parameters.par loads {configured!r}, manifest declares {configured_expected!r}",
                evidence={"observed": configured, "expected": configured_expected},
            )
        else:
            self.pass_(
                f"{variant}.state.configured",
                f"parameters.par sets imp_region[0].im_sv_init = {configured}",
                evidence={"configured_path": configured},
            )
        if configured is not None and Path(configured).is_absolute():
            self.fail(f"{variant}.state.path", "im_sv_init must be relative to the variant working directory")
            configured = None

        state_path = self.resolve(artifacts.get("state"), "state")
        if state_path is None:
            return None
        state_source = _display_path(self.run_dir, state_path)
        if configured is not None:
            cwd = spec["working_directory"]
            try:
                resolved_configured = _safe_artifact(
                    self.run_dir, str(Path(cwd) / configured), "configured state"
                )
            except ArtifactError as error:
                self.fail(f"{variant}.state.path", str(error))
            else:
                if resolved_configured != state_path:
                    self.fail(
                        f"{variant}.state.path",
                        f"im_sv_init resolves to {_display_path(self.run_dir, resolved_configured)}, "
                        f"but the manifest state artifact is {state_source}",
                        evidence={
                            "configured": _display_path(self.run_dir, resolved_configured),
                            "declared": state_source,
                        },
                    )
                else:
                    self.pass_(
                        f"{variant}.state.path",
                        f"im_sv_init resolves to the declared state artifact {state_source}",
                        evidence={"path": state_source},
                    )
        if not state_path.is_file():
            self.fail(f"{variant}.state.present", f"saved-state artifact is missing: {state_source}")
            return None
        self.pass_(f"{variant}.state.present", "saved-state artifact is present", evidence={"path": state_source})

        actual_hash = sha256_file(state_path)
        expected_hash = spec.get("state_sha256")
        hash_matches: bool | None = None
        if not isinstance(expected_hash, str) or not expected_hash:
            self.fail(
                f"{variant}.state.hash",
                "manifest does not record the state SHA-256; hash cannot be verified",
                evidence={"actual_sha256": actual_hash},
            )
        elif actual_hash != expected_hash.lower():
            self.fail(
                f"{variant}.state.hash",
                f"saved-state SHA-256 mismatch: expected {expected_hash.lower()}, got {actual_hash}",
                evidence={"expected": expected_hash.lower(), "observed": actual_hash},
            )
            hash_matches = False
        else:
            self.pass_(
                f"{variant}.state.hash",
                f"saved-state SHA-256 matches the manifest ({actual_hash})",
                evidence={"sha256": actual_hash},
            )
            hash_matches = True

        try:
            model, entries = parse_state_vector(state_path)
        except (ArtifactError, OSError) as error:
            self.fail(f"{variant}.state.parse", f"cannot parse {state_source}: {error}")
            return None
        if model != expected_model:
            self.fail(
                f"{variant}.state.model",
                f"saved-state ionic model is {model!r}, expected {expected_model!r}",
                evidence={"observed": model, "expected": expected_model},
            )
        else:
            self.pass_(
                f"{variant}.state.model",
                f"saved-state ionic model is {expected_model}",
                evidence={"model": model},
            )
        state_values: dict[str, float] = {}
        for name in ("Vm", "Cai"):
            raw = entries.get(name)
            try:
                value = float(raw) if raw is not None else None
            except ValueError:
                value = None
            if value is None or not math.isfinite(value):
                self.fail(
                    f"{variant}.state.{name}.present",
                    f"saved state has no numeric {name} entry (found {raw!r})",
                )
            else:
                state_values[name] = value
                self.pass_(
                    f"{variant}.state.{name}.present",
                    f"saved state {name} = {value:.12g} {self.reference['units'][name]}",
                    evidence={"value": value, "unit": self.reference["units"][name]},
                )
        if len(state_values) != 2:
            return None

        reference_variant = self.reference["variants"][variant]
        for name, tolerance_key in (("Vm", "vm_abs_mV"), ("Cai", "cai_abs_uM")):
            expected_value = reference_variant[f"{name.lower()}_t0_{self.reference['units'][name]}"]
            tolerance = self.reference["tolerances"][tolerance_key]
            delta = abs(state_values[name] - expected_value)
            if delta <= tolerance:
                self.pass_(
                    f"{variant}.state.{name}.reference",
                    f"saved-state {name} matches the pinned single-cell value "
                    f"(|delta| = {delta:.3g} <= {tolerance})",
                    evidence={"observed": state_values[name], "expected": expected_value, "delta": delta},
                )
            else:
                self.fail(
                    f"{variant}.state.{name}.reference",
                    f"saved-state {name} = {state_values[name]} differs from the pinned "
                    f"single-cell value {expected_value} by {delta:.6g} "
                    f"(tolerance {tolerance})",
                    evidence={"observed": state_values[name], "expected": expected_value, "delta": delta},
                )

        state_result = {
            "path": state_source,
            "configured_path": configured,
            "sha256": actual_hash,
            "expected_sha256": expected_hash,
            "hash_matches": hash_matches,
            "matches_pinned_fixture": actual_hash == self.reference.get("state_fixture_sha256"),
            "model": model,
            "expected_model": expected_model,
            "Vm": {"value": state_values["Vm"], "unit": "mV", "source": f"{state_source}#Vm"},
            "Cai": {"value": state_values["Cai"], "unit": "uM", "source": f"{state_source}#Cai"},
        }
        self.check_load_evidence(artifacts, configured, state_result)
        self.check_protocol_evidence(spec, state_values)
        return state_result

    def check_load_evidence(
        self,
        artifacts: dict[str, Any],
        configured: str | None,
        state_result: dict[str, Any],
    ) -> None:
        variant = self.current_variant
        logs = _variant_logs(artifacts)
        if not logs:
            self.fail(
                f"{variant}.state.load_evidence",
                "manifest declares no execution logs; cannot prove openCARP loaded the saved state",
            )
            return
        matches: list[dict[str, str]] = []
        save_matches: list[dict[str, str]] = []
        readable_logs = 0
        for relative in logs:
            path = self.resolve(relative, "log")
            if path is None or not path.is_file():
                continue
            readable_logs += 1
            text = path.read_text(encoding="utf-8", errors="replace")
            for line in text.splitlines():
                load = LOAD_RE.search(line)
                if load:
                    matches.append({"log": _display_path(self.run_dir, path), "line": line.strip(), "file": load.group(1)})
                save = SAVE_RE.search(line)
                if save:
                    save_matches.append({"log": _display_path(self.run_dir, path), "line": line.strip(), "file": save.group(1)})
        expected_name = configured or "INIT.sv"
        matching = [m for m in matches if m["file"] == expected_name]
        if matching:
            self.pass_(
                f"{variant}.state.load_evidence",
                f"openCARP log confirms it loaded the saved state: {matching[0]['line']}",
                evidence=matching[0],
            )
            state_result["load_evidence"] = matching[0]
        elif readable_logs == 0:
            self.fail(
                f"{variant}.state.load_evidence",
                "none of the declared execution logs exist; cannot prove openCARP "
                f"loaded {expected_name}",
                evidence={"logs": logs},
            )
        else:
            self.fail(
                f"{variant}.state.load_evidence",
                f"no log line 'read_sv(): Initialization using file: {expected_name}' "
                f"in the declared execution logs",
                evidence={"logs": logs, "matches": matches},
            )
        if save_matches:
            self.pass_(
                f"{variant}.state.save_evidence",
                f"single-cell stage saved the state: {save_matches[0]['line']}",
                evidence=save_matches[0],
            )
        else:
            self.warn(
                f"{variant}.state.save_evidence",
                "no save_sv() line found; state production is supported only by the trace evidence",
                required=False,
            )

    def check_protocol_evidence(self, spec: dict[str, Any], state_values: dict[str, float]) -> None:
        variant = self.current_variant
        artifacts = spec["artifacts"]
        protocol = self.reference["protocol"]
        duration = protocol["duration_ms"]
        vm_tolerance = self.reference["tolerances"]["vm_abs_mV"]
        command = next((stage.get("command") for stage in spec["stages"] if stage.get("name") == "cell"), None)
        expected = {
            "--imp": self.reference["model"],
            "--bcl": str(protocol["bcl_ms"]),
            "--numstim": str(protocol["pulses"]),
            "--duration": f"{duration:g}",
            "--save-ini-file": "INIT.sv",
            "--save-ini-time": f"{duration:g}",
        }
        options = {}
        if isinstance(command, list) and all(isinstance(arg, str) for arg in command):
            options = dict(zip(command, command[1:]))
        observed = {flag: options.get(flag) for flag in expected}
        if observed == expected:
            self.pass_(f"{variant}.state.protocol", "cell command matches the pinned pacing protocol", evidence=observed)
        else:
            self.fail(
                f"{variant}.state.protocol",
                "cell command differs from the pinned pacing protocol",
                evidence={"expected": expected, "observed": observed},
            )

        header_path = self.resolve(artifacts.get("cell_trace_header"), "trace_header")
        if header_path is not None:
            if not header_path.is_file():
                self.fail(f"{variant}.state.trace_header", "trace header is missing")
            else:
                columns = header_path.read_text(encoding="utf-8", errors="replace").split()
                if columns != ["IK", "INa", "IX", "Isi", "V"]:
                    self.fail(
                        f"{variant}.state.trace_header",
                        f"unexpected Trace_0.dat columns: {columns}",
                        evidence={"observed": columns},
                    )
                else:
                    self.pass_(
                        f"{variant}.state.trace_header",
                        "Trace_0.dat columns are IK INa IX Isi V",
                        evidence={"columns": columns},
                    )

        trace_path = self.resolve(artifacts.get("cell_trace"), "trace")
        if trace_path is not None:
            if not trace_path.is_file():
                self.fail(f"{variant}.state.trace", "single-cell Trace_0.dat is missing")
            else:
                rows = [line.split() for line in trace_path.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()]
                try:
                    if len(rows) < 2:
                        raise ValueError("fewer than two samples")
                    first_time = float(rows[0][0])
                    last_time = float(rows[-1][0])
                    last_voltage = float(rows[-1][-1])
                    if not all(math.isfinite(value) for value in (first_time, last_time, last_voltage)):
                        raise ValueError("non-finite trace time or voltage")
                except ValueError as error:
                    self.fail(f"{variant}.state.trace", f"malformed Trace_0.dat: {error}")
                else:
                    if abs(first_time) > 1e-9 or abs(last_time - duration) > 1e-6:
                        self.fail(
                            f"{variant}.state.trace",
                            f"Trace_0.dat spans {first_time} to {last_time} ms, "
                            f"expected 0 to {duration} ms (10 pulses at 500 ms)",
                            evidence={"first_ms": first_time, "last_ms": last_time},
                        )
                    elif abs(last_voltage - state_values["Vm"]) > vm_tolerance:
                        self.fail(
                            f"{variant}.state.trace",
                            f"Trace_0.dat final V = {last_voltage} mV differs from INIT.sv Vm "
                            f"{state_values['Vm']} mV by more than {vm_tolerance} mV",
                            evidence={"trace_V": last_voltage, "state_Vm": state_values["Vm"]},
                        )
                    else:
                        self.pass_(
                            f"{variant}.state.trace",
                            f"Trace_0.dat covers 0-{last_time:g} ms and ends at V = {last_voltage:.10g} mV, "
                            "consistent with INIT.sv",
                            evidence={"last_ms": last_time, "last_V_mV": last_voltage},
                        )

        fout_path = self.resolve(artifacts.get("cell_fout"), "fout_trace")
        if fout_path is not None:
            if not fout_path.is_file():
                self.fail(f"{variant}.state.fout_trace", "single-cell --fout trace is missing")
            else:
                rows = [line.split() for line in fout_path.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()]
                try:
                    if len(rows) < 2:
                        raise ValueError("fewer than two samples")
                    last_time = float(rows[-1][0])
                    last_voltage = float(rows[-1][1])
                    if not all(math.isfinite(value) for value in (last_time, last_voltage)):
                        raise ValueError("non-finite trace time or voltage")
                except (ValueError, IndexError) as error:
                    self.fail(f"{variant}.state.fout_trace", f"malformed --fout trace: {error}")
                else:
                    if abs(last_time - duration) > 1e-6:
                        self.fail(
                            f"{variant}.state.fout_trace",
                            f"--fout trace ends at {last_time} ms, expected {duration} ms",
                            evidence={"last_ms": last_time},
                        )
                    elif abs(last_voltage - state_values["Vm"]) > vm_tolerance:
                        self.fail(
                            f"{variant}.state.fout_trace",
                            f"--fout trace final Vm = {last_voltage} mV differs from INIT.sv Vm "
                            f"{state_values['Vm']} mV by more than {vm_tolerance} mV",
                            evidence={"trace_Vm": last_voltage, "state_Vm": state_values["Vm"]},
                        )
                    else:
                        self.pass_(
                            f"{variant}.state.fout_trace",
                            f"--fout trace ends at {last_time:g} ms with Vm = {last_voltage:.10g} mV, "
                            "consistent with INIT.sv",
                            evidence={"last_ms": last_time, "last_Vm_mV": last_voltage},
                        )

    def check_default_has_no_state(self, artifacts: dict[str, Any], parameters: dict[str, str] | None) -> None:
        variant = self.current_variant
        configured = parameters.get("imp_region[0].im_sv_init") if parameters else None
        if configured is not None or "state" in artifacts:
            self.fail(
                f"{variant}.state.absent",
                "default initialization must not use a saved state "
                f"(im_sv_init={configured!r}, manifest state={artifacts.get('state')!r})",
            )
        else:
            self.pass_(
                f"{variant}.state.absent",
                "default initialization has no im_sv_init and no manifest state artifact",
            )
        logs = _variant_logs(artifacts)
        if not logs:
            self.fail(
                f"{variant}.state.load_evidence",
                "manifest declares no logs; absence of read_sv() was not independently checked",
            )
            return
        found = []
        readable_logs = 0
        for relative in logs:
            path = self.resolve(relative, "log")
            if path is None or not path.is_file():
                continue
            readable_logs += 1
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                if LOAD_RE.search(line):
                    found.append({"log": _display_path(self.run_dir, path), "line": line.strip()})
        if found:
            self.fail(
                f"{variant}.state.load_evidence",
                "default variant log unexpectedly shows a saved state being loaded",
                evidence={"matches": found},
            )
        elif readable_logs == 0:
            self.fail(
                f"{variant}.state.load_evidence",
                "declared default logs are missing; absence of read_sv() was not independently checked",
                evidence={"logs": logs},
            )
        else:
            self.pass_(
                f"{variant}.state.load_evidence",
                "default variant logs contain no read_sv() state load",
            )

    # -- variant / result ------------------------------------------------
    def analyze_variant(self, name: str, spec: dict[str, Any]) -> None:
        self.current_variant = name
        artifacts = spec["artifacts"]
        reference_variant = self.reference["variants"][name]
        expected_init = reference_variant["init_method"]
        if spec.get("init_method") != expected_init:
            self.fail(
                f"{name}.init_method",
                f"manifest init_method is {spec.get('init_method')!r}, expected {expected_init!r}",
            )
        else:
            self.pass_(
                f"{name}.init_method",
                f"variant uses init_method {expected_init!r}",
                evidence={"init_method": expected_init},
            )

        parameters = self.read_parameters(artifacts)
        self.check_model(parameters)
        tolerances = self.reference["tolerances"]
        measurements: dict[str, Any] = {}
        vm = self.measure_igb(
            artifacts,
            key="vm",
            quantity="Vm",
            expected_unit=self.reference["units"]["Vm"],
            reference_value=reference_variant["tutorial_vm_mV"],
            tolerance=tolerances["vm_abs_mV"],
            pinned_float32=reference_variant["vm_t0_mV_float32"],
        )
        if vm is not None:
            measurements["Vm"] = vm
        cai = self.measure_igb(
            artifacts,
            key="cai",
            quantity="Cai",
            expected_unit=self.reference["units"]["Cai"],
            reference_value=reference_variant["tutorial_cai"],
            tolerance=tolerances["cai_abs_uM"],
            pinned_float32=reference_variant["cai_t0_uM_float32"],
        )
        if cai is not None:
            measurements["Cai"] = cai
        self.check_cai_parameter_units(parameters, cai is not None)

        state_result = None
        if expected_init == "sv_init":
            state_result = self.check_state(spec, parameters)
            if state_result is not None and vm is not None and cai is not None:
                for quantity, state_key, tolerance_key in (
                    ("Vm", "Vm", "vm_abs_mV"),
                    ("Cai", "Cai", "cai_abs_uM"),
                ):
                    tissue_value = measurements[quantity]["value"]
                    state_value = state_result[state_key]["value"]
                    tolerance = tolerances[tolerance_key]
                    delta = abs(tissue_value - state_value)
                    if delta <= tolerance:
                        self.pass_(
                            f"{name}.state.tissue_{quantity}",
                            f"tissue frame-0 {quantity} matches INIT.sv "
                            f"(|delta| = {delta:.3g} <= {tolerance})",
                            evidence={"tissue": tissue_value, "state": state_value, "delta": delta},
                        )
                    else:
                        self.fail(
                            f"{name}.state.tissue_{quantity}",
                            f"tissue frame-0 {quantity} = {tissue_value} does not match INIT.sv "
                            f"{state_key} = {state_value} (|delta| = {delta:.6g} > {tolerance})",
                            evidence={"tissue": tissue_value, "state": state_value, "delta": delta},
                        )
        else:
            self.check_default_has_no_state(artifacts, parameters)

        variant_checks = [check for check in self.checks if check["variant"] == name]
        failed = [check for check in variant_checks if check["status"] == "fail" and check["required"]]
        self.variant_results[name] = {
            "init_method": spec.get("init_method"),
            "status": "failed" if failed else "verified",
            "measurements": measurements,
            "state": state_result,
        }

    def run(self) -> dict[str, Any]:
        try:
            self.validate_manifest()
            execution_status = self.manifest["execution_status"]
            if execution_status != "succeeded":
                return self.error_result(f"run execution is {execution_status}; science requires a completed run")
            for name, spec in self.manifest["variants"].items():
                self.analyze_variant(name, spec)
        except AnalysisError as error:
            return self.error_result(str(error))
        except OSError as error:
            return self.error_result(f"could not read evidence: {error}")
        return self.build_result()

    def error_result(self, message: str) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "kind": RESULT_KIND,
            "run_id": self.manifest.get("run_id"),
            "recipe_id": self.manifest.get("recipe_id"),
            "manifest": {
                "path": _display_path(self.run_dir, self.manifest_path),
                "sha256": self.manifest_sha256,
            },
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "execution_status": self.manifest.get("execution_status", "unknown"),
            "verification_status": "incomplete",
            "verification": {
                "summary": f"Analysis error: {message}",
                "counts": {"passed": 0, "failed": 0, "warnings": 0, "total": 0},
            },
            "references": self.reference_summary(),
            "variants": {},
            "checks": [],
            "error": message,
        }

    def reference_summary(self) -> dict[str, Any]:
        return {
            "source": self.reference["source"],
            "model": self.reference["model"],
            "units": self.reference["units"],
            "tolerances": self.reference["tolerances"],
            "protocol": self.reference["protocol"],
        }

    def build_result(self) -> dict[str, Any]:
        counts = {
            "passed": sum(1 for check in self.checks if check["status"] == "pass"),
            "failed": sum(1 for check in self.checks if check["status"] == "fail" and check["required"]),
            "warnings": sum(1 for check in self.checks if check["status"] == "warn"),
            "total": len(self.checks),
        }
        failed_checks = [check for check in self.checks if check["status"] == "fail" and check["required"]]
        status = "failed" if failed_checks else "passed"
        if status == "passed":
            pieces = []
            for name, variant in self.variant_results.items():
                measurements = variant["measurements"]
                if "Vm" in measurements and "Cai" in measurements:
                    pieces.append(
                        f"{name}: Vm(t=0) = {measurements['Vm']['value']:.9g} mV, "
                        f"Cai(t=0) = {measurements['Cai']['value']:.9g} uM"
                    )
            summary = (
                "Verified against the pinned CA-02 reference; "
                + "; ".join(pieces)
                + ". Saved-state handoff and load evidence passed."
            )
        else:
            summary = "Scientific verification failed: " + "; ".join(
                f"{check['id']}: {check['message']}" for check in failed_checks[:5]
            )
            if len(failed_checks) > 5:
                summary += f"; and {len(failed_checks) - 5} more"
        return {
            "schema_version": SCHEMA_VERSION,
            "kind": RESULT_KIND,
            "run_id": self.manifest["run_id"],
            "recipe_id": self.manifest["recipe_id"],
            "manifest": {
                "path": _display_path(self.run_dir, self.manifest_path),
                "sha256": self.manifest_sha256,
            },
            "recipe": self.manifest.get("recipe"),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "execution_status": self.manifest["execution_status"],
            "verification_status": status,
            "verification": {
                "summary": summary,
                "counts": counts,
            },
            "references": self.reference_summary(),
            "variants": self.variant_results,
            "checks": self.checks,
            "replay": self.manifest.get("replay"),
        }


def analyze_run(
    run_dir: str | Path,
    *,
    manifest_path: str | Path | None = None,
    reference: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Analyze a run directory and return the result dictionary.

    A missing or malformed manifest produces an ``incomplete`` result rather than
    an exception so the caller can still write an actionable result.json.
    """
    run_dir = Path(run_dir)
    manifest_path = Path(manifest_path) if manifest_path is not None else run_dir / MANIFEST_NAME
    if not manifest_path.is_file():
        return RunAnalysis(
            run_dir,
            {},
            manifest_path=manifest_path,
            manifest_sha256="",
            reference=reference,
        ).error_result(f"manifest not found: {_display_path(run_dir, manifest_path)}")
    try:
        raw = manifest_path.read_bytes()
        manifest = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        return RunAnalysis(
            run_dir,
            {},
            manifest_path=manifest_path,
            manifest_sha256="",
            reference=reference,
        ).error_result(f"cannot read manifest {manifest_path.name}: {error}")
    if not isinstance(manifest, dict):
        return RunAnalysis(
            run_dir,
            {},
            manifest_path=manifest_path,
            manifest_sha256=sha256_bytes(raw),
            reference=reference,
        ).error_result("manifest root must be a JSON object")
    return RunAnalysis(
        run_dir,
        manifest,
        manifest_path=manifest_path,
        manifest_sha256=sha256_bytes(raw),
        reference=reference,
    ).run()


def write_result(result: dict[str, Any], path: str | Path) -> Path:
    path = Path(path)
    file = tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False)
    temporary = Path(file.name)
    try:
        with file:
            json.dump(result, file, indent=2)
            file.write("\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def format_summary(result: dict[str, Any], result_path: Path | None = None) -> str:
    """Human-readable summary for the CLI and agent handoffs."""
    lines = [
        f"AutoCARP analysis for run {result.get('run_id') or '<unknown>'}",
        f"Execution status: {result.get('execution_status', 'unknown')}",
        f"Scientific verification: {result['verification_status'].upper()}",
    ]
    for name, variant in result.get("variants", {}).items():
        measurements = variant.get("measurements", {})
        if "Vm" in measurements and "Cai" in measurements:
            vm = measurements["Vm"]
            cai = measurements["Cai"]
            lines.append(
                f"  {name}: Vm(t=0) = {vm['value']:.12g} {vm['unit']} "
                f"(|delta| {vm['reference']['delta']:.3g} <= {vm['reference']['tolerance']}), "
                f"Cai(t=0) = {cai['value']:.12g} {cai['unit']} "
                f"(|delta| {cai['reference']['delta']:.3g} <= {cai['reference']['tolerance']})"
            )
            lines.append(f"      sources: {vm['source']} frame 0; {cai['source']} frame 0")
        state = variant.get("state")
        if state:
            lines.append(
                f"      state: {state['path']} model={state['model']} sha256={state['sha256']}"
            )
            if state.get("load_evidence"):
                lines.append(f"      load evidence: {state['load_evidence']['line']} [{state['load_evidence']['log']}]")
        lines.append(f"      variant status: {variant['status']}")
    if result.get("error"):
        lines.append(f"Analysis error: {result['error']}")
    counts = result["verification"]["counts"]
    lines.append(
        f"Checks: {counts['passed']} passed, {counts['failed']} failed, "
        f"{counts['warnings']} warnings ({counts['total']} total)"
    )
    if result["verification_status"] != "passed":
        for check in result.get("checks", []):
            if check["status"] == "fail" and check["required"]:
                lines.append(f"  FAIL {check['id']}: {check['message']}")
    if result_path is not None:
        lines.append(f"Result: {result_path}")
    return "\n".join(lines)


def add_analyze_parser(commands: argparse._SubParsersAction) -> None:
    analyze = commands.add_parser(
        "analyze",
        help="Verify a run directory against the pinned scientific reference",
        description=(
            "Read the run manifest, verify saved-state handoff and frame-zero "
            "Vm/Cai, and write result.json. Execution status and scientific "
            "verification are reported independently."
        ),
    )
    analyze.add_argument("run_dir", help="Run directory containing manifest.json")
    analyze.add_argument("--manifest", help=f"Manifest path (default: <run_dir>/{MANIFEST_NAME})")
    analyze.add_argument("--output", help=f"Result path (default: <run_dir>/{RESULT_NAME})")
    analyze.add_argument("--json", action="store_true", help="Print the full result JSON")
    analyze.add_argument(
        "--no-write",
        action="store_true",
        help="Do not write result.json (useful for dry-run checks)",
    )


def run_analyze_command(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir)
    manifest = Path(args.manifest) if args.manifest else run_dir / MANIFEST_NAME
    result = analyze_run(run_dir, manifest_path=manifest)
    output = Path(args.output) if args.output else run_dir / RESULT_NAME
    if not args.no_write:
        try:
            if output.resolve() == manifest.resolve():
                raise OSError("result path must differ from the manifest path")
            write_result(result, output)
        except OSError as error:
            print(f"Could not write result: {error}", file=sys.stderr)
            return 2
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(format_summary(result, None if args.no_write else output))
    return 0 if result["verification_status"] == "passed" else 1
