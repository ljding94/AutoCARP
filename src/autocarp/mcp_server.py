"""Local stdio MCP adapter for AutoCARP (CA-05).

The adapter is intentionally thin: every operation calls the same Python core
functions as the CLI. stdout is reserved for MCP protocol traffic; diagnostics
are written to stderr.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import shlex
import sys
from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, field_validator

from autocarp.analysis import analyze_run, write_result
from autocarp.cli import doctor
from autocarp.recipes.cell_to_tissue import (
    BCL_MS,
    CARPUTILS_COMMIT,
    EXAMPLE_REVISION,
    EXAMPLE_RUN_PY_SHA256,
    MODEL,
    NPLS,
    NP,
    OPENCARP_GIT_HASH,
    OPENCARP_RELEASE,
    RECIPE_ID,
    PlanError,
    build_plan,
    resolve_environment,
)
from autocarp.runner import RunError, execute_plan, manifest_path, replay, run_status

SERVER_NAME = "autocarp_mcp"
RUN_ID_PATTERN = r"^[A-Za-z0-9._-]+$"

mcp = FastMCP(
    SERVER_NAME,
    instructions=(
        "AutoCARP runs and analyzes supported cell pacing, APD restitution, conduction-velocity, Niederer slab and prepared organ studies. Read the autocarp-science skill for routing and exact schemas. "
        "Choose one route for the entire request before execution: one new study uses complete_study; supplied Vm/IGB analysis uses analyze_recording without simulation; multiple components, paced-state handoffs or requested reports use complete_workflow with one explicit plan containing every component. Call list_studies for scientific parameter schemas and restrictions. Never substitute a model or protocol without approval. "
        "workspace is the absolute task root. component_id or plan id determines original/<id>; preserve requested component names. complete_study output is a JSON artifact-index filename outside original/, not a raw directory or flat answer file. Do not append another simulation to sealed originals or bypass a snapshot failure. "
        "Include requested file paths initially in complete_study.delivery_options for one study or complete_workflow.delivery_options for a whole plan. complete_workflow returns same-tool arguments for running and awaiting_narrative; add your five authored narrative fields and resume that same tool. Use deliver_workflow for additional or legacy delivery. Delivery copies exact measured values and existing plot/report bytes. A completed job alone is not a completed report. Reporting a metric alone does not request a PDF. "
        "Keep generated indexes and originals unchanged; do not move raw trees, recalculate metrics or hand-write replacement indexes for delivery. Supplied recording indexes keep component recording. analyze_output and low-level study tools serve custom work outside the managed path. "
        "Finish requested artifacts, then send a normal assistant text reply with links, quantities and validation_scope. No shell announcement or repeated successful checks. Execution, source binding, numerical reference agreement and physiological validity are separate. Never publish raw simulator logs/buildinfo. "
        "The separately verified cell-to-tissue comparison uses the autocarp-researcher skill and list_recipes/check_environment/plan_recipe/run_recipe/get_run_status/get_run_result."
    ),
)


class RecipeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipe_id: str = Field(
        default=RECIPE_ID,
        description="Recipe identifier. Only 'cell-to-tissue' is supported.",
    )


class PlanRecipeInput(RecipeInput):
    run_id: str | None = Field(
        default=None,
        description="Optional run ID. A unique ID is generated when omitted.",
        min_length=1,
        max_length=128,
        pattern=RUN_ID_PATTERN,
    )
    model: str | None = Field(
        default=None,
        description="Ionic model. Only 'DrouhardRoberge' is pinned.",
    )
    bcl_ms: int | None = Field(
        default=None,
        gt=0,
        description="Basic cycle length in ms. The pinned reference uses 500.",
    )
    npls: int | None = Field(
        default=None,
        gt=0,
        description="Number of single-cell pacing pulses. The pinned reference uses 10.",
    )
    stage_timeout_s: float | None = Field(
        default=None,
        gt=0,
        description="Per-stage timeout in seconds. Default: 300.",
    )

    @field_validator("run_id")
    @classmethod
    def _reject_dot_segments(cls, value: str | None) -> str | None:
        if value in {".", ".."}:
            raise ValueError("run_id must not be '.' or '..'")
        return value


class RunIdInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(
        description="Run ID returned by plan_recipe, run_recipe, or the CLI.",
        min_length=1,
        max_length=128,
        pattern=RUN_ID_PATTERN,
    )

    @field_validator("run_id")
    @classmethod
    def _reject_dot_segments(cls, value: str) -> str:
        if value in {".", ".."}:
            raise ValueError("run_id must not be '.' or '..'")
        return value


def _runs_dir() -> Path:
    return Path(os.environ.get("AUTOCARP_RUNS_DIR", "runs"))


def _error(operation: str, error: Exception | str, **context: Any) -> dict[str, Any]:
    if isinstance(error, Exception):
        detail = {"type": type(error).__name__, "message": str(error)}
    else:
        detail = {"type": "Error", "message": str(error)}
    return {"ok": False, "operation": operation, "error": detail, **context}


def _require_recipe(recipe_id: str) -> None:
    if recipe_id != RECIPE_ID:
        raise PlanError(
            f"Unsupported recipe_id {recipe_id!r}. Supported recipes: {RECIPE_ID}."
        )


def _recipe_summary() -> dict[str, Any]:
    return {
        "recipe_id": RECIPE_ID,
        "title": "Cell-to-tissue initialization comparison",
        "description": (
            "Compare default tissue initialization with tissue initialized "
            "from a paced cell's saved state, then verify frame-zero Vm and Cai."
        ),
        "variants": [
            {"id": "default", "init_method": None},
            {"id": "sv_init", "init_method": "sv_init"},
        ],
        "model": MODEL,
        "defaults": {"bcl_ms": BCL_MS, "npls": NPLS, "np": NP},
        "reference": {
            "example_revision": EXAMPLE_REVISION,
            "example_run_py_sha256": EXAMPLE_RUN_PY_SHA256,
            "openCARP_release": OPENCARP_RELEASE,
            "openCARP_git_hash": OPENCARP_GIT_HASH,
            "carputils_commit": CARPUTILS_COMMIT,
        },
        "measurements": [
            {"name": "Vm", "unit": "mV"},
            {"name": "Cai", "unit": "uM"},
        ],
        "verification_status_values": ["passed", "failed", "incomplete"],
    }


def _plan_summary(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "run_id": plan["run_id"],
        "recipe_id": plan["recipe_id"],
        "recipe": plan["recipe"],
        "inputs": plan["inputs"],
        "software": {
            "openCARP": {
                "release": plan["software"]["openCARP"].get("release"),
                "git_hash": plan["software"]["openCARP"].get("git_hash"),
                "path": plan["software"]["openCARP"].get("path"),
            },
            "carputils": {
                "commit": plan["software"]["carputils"].get("commit"),
                "package_version": plan["software"]["carputils"].get("package_version"),
                "python": plan["software"]["carputils"].get("python"),
            },
        },
        "variants": {
            name: {
                "init_method": variant.get("init_method"),
                "working_directory": variant.get("working_directory"),
                "stages": [
                    {
                        "name": stage["name"],
                        "cwd": stage["cwd"],
                        "timeout_s": stage["timeout_s"],
                    }
                    for stage in variant["stages"]
                ],
                "artifacts": variant["artifacts"],
            }
            for name, variant in plan["variants"].items()
        },
    }


def _measurement_summary(measurement: dict[str, Any]) -> dict[str, Any]:
    return {
        "value": measurement.get("value"),
        "unit": measurement.get("unit"),
        "source": measurement.get("source"),
        "frame": measurement.get("frame"),
        "time": measurement.get("time"),
        "time_unit": measurement.get("time_unit"),
        "nodes": measurement.get("nodes"),
        "uniform": measurement.get("uniform"),
        "reference": measurement.get("reference"),
    }


def _variant_summary(variant: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": variant.get("status"),
        "measurements": {
            name: _measurement_summary(measurement)
            for name, measurement in variant.get("measurements", {}).items()
        },
        "state": variant.get("state"),
    }


def _replay_info(result: dict[str, Any], runs_dir: Path, run_id: str) -> dict[str, Any]:
    replay = result.get("replay") or {}
    command = replay.get("command")
    if not command:
        command = shlex.join(
            [
                "autocarp",
                "replay",
                "--runs-dir",
                str(runs_dir.resolve()),
                "--",
                run_id,
            ]
        )
    return {
        "command": command,
        "prerequisites": replay.get("prerequisites", {}),
    }


def _result_summary(
    result: dict[str, Any],
    runs_dir: Path,
    result_path: Path,
    *,
    run_id: str,
    generated_result: bool,
) -> dict[str, Any]:
    failed_checks = [
        check
        for check in result.get("checks", [])
        if check.get("status") == "fail" and check.get("required")
    ]
    summary = {
        "run_id": run_id,
        "recipe_id": result.get("recipe_id"),
        "execution_status": result.get("execution_status"),
        "verification_status": result.get("verification_status"),
        "verification": result.get("verification"),
        "references": result.get("references"),
        "variants": {
            name: _variant_summary(variant)
            for name, variant in result.get("variants", {}).items()
        },
        "failed_checks": failed_checks,
        "manifest_path": str((runs_dir / str(run_id) / "manifest.json").resolve()),
        "result_path": str(result_path.resolve()),
        "replay": _replay_info(result, runs_dir, run_id),
        "generated_result": generated_result,
    }
    if result.get("error"):
        summary["error"] = result["error"]
    return summary


def _incomplete_result(
    run_id: str,
    runs_dir: Path,
    result_path: Path,
    message: str,
    *,
    error_type: str = "AnalysisIncomplete",
    generated_result: bool = False,
    refreshed_result: bool = False,
) -> dict[str, Any]:
    """Return an actionable non-passing result without trusting stale files."""
    return {
        "ok": False,
        "run_id": run_id,
        "recipe_id": None,
        "execution_status": "unknown",
        "verification_status": "incomplete",
        "verification": {
            "summary": message,
            "counts": {"passed": 0, "failed": 0, "warnings": 0, "total": 0},
        },
        "references": None,
        "variants": {},
        "failed_checks": [],
        "manifest_path": str((runs_dir / run_id / "manifest.json").resolve()),
        "result_path": str(result_path.resolve()),
        "replay": {"command": None, "prerequisites": {}},
        "generated_result": generated_result,
        "refreshed_result": refreshed_result,
        "error": {"type": error_type, "message": message},
    }


def _list_recipes() -> dict[str, Any]:
    return {"ok": True, "recipes": [_recipe_summary()]}


def _check_environment(recipe_id: str) -> dict[str, Any]:
    try:
        _require_recipe(recipe_id)
    except Exception as error:
        return _error("check_environment", error, recipe_id=recipe_id)

    checks = doctor()
    resolved: dict[str, Any] = {}
    versions: dict[str, Any] = {}
    errors: list[str] = []
    try:
        environment = resolve_environment()
        resolved = {
            "opencarp_root": str(environment["root"]),
            "opencarp": str(environment["opencarp"]),
            "bench": str(environment["bench"]),
            "mesher": str(environment["mesher"]),
            "carputils_python": str(environment["carputils_python"]),
            "carputils_settings": str(environment["carputils_settings"]),
            "example": str(environment["example"]),
            "runs_dir": str(_runs_dir().resolve()),
        }
        try:
            plan = build_plan(run_id="environment-check")
            versions = {
                "openCARP": plan["software"]["openCARP"],
                "carputils": plan["software"]["carputils"],
            }
        except Exception as error:
            errors.append(str(error))
    except Exception as error:
        errors.append(str(error))
        resolved.setdefault("runs_dir", str(_runs_dir().resolve()))

    response = {
        "ok": not errors,
        "recipe_id": recipe_id,
        "ready": not errors,
        "checks": checks,
        "resolved": resolved,
        "versions": versions,
        "errors": errors,
        "note": (
            "ready reflects the pinned simulator environment, not whether the "
            "MCP server's own Python can import carputils."
        ),
    }
    if errors:
        response["error"] = {
            "type": "EnvironmentNotReady",
            "message": "; ".join(errors),
        }
    return response


def _plan_recipe(params: PlanRecipeInput) -> dict[str, Any]:
    try:
        _require_recipe(params.recipe_id)
        plan = build_plan(
            run_id=params.run_id,
            model=params.model if params.model is not None else MODEL,
            bcl_ms=params.bcl_ms if params.bcl_ms is not None else BCL_MS,
            npls=params.npls if params.npls is not None else NPLS,
            stage_timeout_s=(
                params.stage_timeout_s if params.stage_timeout_s is not None else 300.0
            ),
        )
    except Exception as error:
        return _error(
            "plan_recipe",
            error,
            recipe_id=params.recipe_id,
            run_id=params.run_id,
        )
    return {
        "ok": True,
        **_plan_summary(plan),
        "note": "No run directory was created. Use run_recipe with this run_id to execute.",
    }


def _run_recipe(params: PlanRecipeInput) -> dict[str, Any]:
    run_id = params.run_id
    try:
        _require_recipe(params.recipe_id)
        plan = build_plan(
            run_id=run_id,
            model=params.model if params.model is not None else MODEL,
            bcl_ms=params.bcl_ms if params.bcl_ms is not None else BCL_MS,
            npls=params.npls if params.npls is not None else NPLS,
            stage_timeout_s=(
                params.stage_timeout_s if params.stage_timeout_s is not None else 300.0
            ),
        )
        run_id = plan["run_id"]
        runs_dir = _runs_dir()
        manifest = execute_plan(plan, runs_dir)
        run_dir = runs_dir / run_id
        result = analyze_run(run_dir)
        result_path = run_dir / "result.json"
        if result.get("run_id") != run_id:
            return _incomplete_result(
                run_id,
                runs_dir,
                result_path,
                f"Analyzed run_id {result.get('run_id')!r} does not match "
                f"requested run_id {run_id!r}; result.json was not written.",
                error_type="RunIdentityMismatch",
            )
        try:
            write_result(result, result_path)
        except OSError as error:
            return _error(
                "run_recipe",
                error,
                run_id=run_id,
                execution_status=manifest.get("execution_status"),
                verification_status=result.get("verification_status"),
                manifest_path=str(manifest_path(runs_dir, run_id).resolve()),
            )
        execution_ok = manifest.get("execution_status") == "succeeded"
        verification_ok = result.get("verification_status") == "passed"
        response = {
            "ok": execution_ok and verification_ok,
            **_result_summary(
                result,
                runs_dir,
                result_path,
                run_id=run_id,
                generated_result=True,
            ),
        }
        if not execution_ok:
            failure = manifest.get("failure") or {}
            response["failure"] = failure
            response["error"] = {
                "type": "RunFailed",
                "message": (
                    f"Run {run_id} finished with execution_status="
                    f"{manifest.get('execution_status')}: "
                    f"{failure.get('reason', 'unknown failure')}"
                ),
            }
        elif not verification_ok:
            response["error"] = {
                "type": "VerificationFailed",
                "message": result.get("verification", {}).get(
                    "summary", "Scientific verification did not pass."
                ),
            }
        return response
    except Exception as error:
        return _error(
            "run_recipe",
            error,
            recipe_id=params.recipe_id,
            run_id=run_id,
        )


def _get_run_status(run_id: str) -> dict[str, Any]:
    runs_dir = _runs_dir()
    try:
        status = run_status(runs_dir, run_id)
    except Exception as error:
        return _error("get_run_status", error, run_id=run_id)
    return {
        "ok": True,
        **status,
        "manifest_path": str(manifest_path(runs_dir, run_id).resolve()),
    }


def _get_run_result(run_id: str) -> dict[str, Any]:
    runs_dir = _runs_dir()
    run_dir = runs_dir / run_id
    if not run_dir.is_dir():
        return _error(
            "get_run_result",
            RunError(f"Run directory not found: {run_dir}"),
            run_id=run_id,
        )

    result_path = run_dir / "result.json"
    manifest_file = run_dir / "manifest.json"
    if not manifest_file.is_file():
        # A result without its manifest is not scientific evidence. Do not read
        # it, do not let its embedded run_id redirect paths, and do not
        # overwrite it while reporting the problem.
        detail = f"Manifest not found for run {run_id!r}: {manifest_file}."
        if result_path.is_file():
            detail += " The existing result.json was not used or overwritten."
        return _incomplete_result(run_id, runs_dir, result_path, detail)

    try:
        manifest_data = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        return _incomplete_result(
            run_id,
            runs_dir,
            result_path,
            f"Cannot read manifest for run {run_id!r}: {error}. "
            "The existing result.json was not used or overwritten.",
        )
    if not isinstance(manifest_data, dict):
        return _incomplete_result(
            run_id,
            runs_dir,
            result_path,
            f"Manifest for run {run_id!r} is not a JSON object. "
            "The existing result.json was not used or overwritten.",
        )
    if manifest_data.get("run_id") != run_id:
        return _incomplete_result(
            run_id,
            runs_dir,
            result_path,
            f"Manifest run_id {manifest_data.get('run_id')!r} does not match "
            f"requested run_id {run_id!r}. The existing result.json was not "
            "used or overwritten.",
            error_type="RunIdentityMismatch",
        )

    # Re-analyze real runs so a deleted or replaced artifact cannot leave a
    # stale passing result. The analyzer is the canonical source of truth.
    generated = not result_path.is_file()
    refreshed = result_path.is_file()
    result = analyze_run(run_dir)
    if result.get("run_id") != run_id:
        return _incomplete_result(
            run_id,
            runs_dir,
            result_path,
            f"Analyzed run_id {result.get('run_id')!r} does not match "
            f"requested run_id {run_id!r}. The existing result.json was not "
            "used or overwritten.",
            error_type="RunIdentityMismatch",
        )
    try:
        write_result(result, result_path)
    except OSError as error:
        return _error("get_run_result", error, run_id=run_id)

    verification_status = result.get("verification_status")
    response = {
        "ok": verification_status == "passed" and not result.get("error"),
        **_result_summary(
            result,
            runs_dir,
            result_path,
            run_id=run_id,
            generated_result=generated,
        ),
        "refreshed_result": refreshed,
    }
    if not response["ok"]:
        response["error"] = {
            "type": (
                "VerificationFailed"
                if verification_status == "failed"
                else "AnalysisIncomplete"
            ),
            "message": result.get("error")
            or result.get("verification", {}).get(
                "summary",
                "Scientific verification did not pass.",
            ),
        }
    return response


@mcp.tool(
    name="list_recipes",
    annotations=ToolAnnotations(
        title="List supported AutoCARP recipes",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
def list_recipes() -> dict[str, Any]:
    """List the recipes this AutoCARP server can plan and run."""
    return _list_recipes()


@mcp.tool(
    name="check_environment",
    annotations=ToolAnnotations(
        title="Check the pinned simulator environment",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
def check_environment(params: RecipeInput) -> dict[str, Any]:
    """Check simulator paths, pinned versions, and the run directory."""
    return _check_environment(params.recipe_id)


@mcp.tool(
    name="plan_recipe",
    annotations=ToolAnnotations(
        title="Plan the cell-to-tissue comparison",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
def plan_recipe(params: PlanRecipeInput) -> dict[str, Any]:
    """Resolve and validate a run plan without creating a run directory."""
    return _plan_recipe(params)


@mcp.tool(
    name="run_recipe",
    annotations=ToolAnnotations(
        title="Run and verify the cell-to-tissue comparison",
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=False,
        openWorldHint=False,
    ),
)
def run_recipe(params: PlanRecipeInput) -> dict[str, Any]:
    """Run both variants, write manifest.json and result.json, and return evidence."""
    return _run_recipe(params)


@mcp.tool(
    name="get_run_status",
    annotations=ToolAnnotations(
        title="Inspect a run's execution status",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
def get_run_status(params: RunIdInput) -> dict[str, Any]:
    """Read a run's manifest, stage outcomes, and artifact presence by run ID."""
    return _get_run_status(params.run_id)


@mcp.tool(
    name="get_run_result",
    annotations=ToolAnnotations(
        title="Read a run's scientific verification result",
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
def get_run_result(params: RunIdInput) -> dict[str, Any]:
    """Read result.json, generating it with the Python analyzer if needed."""
    return _get_run_result(params.run_id)


class AnalyzeOutputInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: str = Field(description="Prefer recording-bundle (workspace, optional output/output_dir/node) for provided IGB analysis: measures, plots and exports actual evidence without simulation. Prefer field-summary (whole-volume activation + actual IGB clock, optional output JSON) or cell-summary (bcl_ms, optional output JSON) for compact source-bound measurements. Other operations: igb-info, igb-trace (node), cell-metrics (bcl_ms, quantity Vm/Cai), mesh-info (coordinate_unit um/mm), speed (points_path, node_a, node_b, coordinate_unit), activation (output, threshold_mv), restitution-summary (bench AP stats table), cv-summary (tuneCV results.dat), plot (output_prefix, node, quantity), plot-restitution (output_prefix), plot-cv (output_prefix, target_m_per_s), plot-activation (output_prefix, points_path, coordinate_unit, threshold_mv), animate (output_prefix, points_path, coordinate_unit, fps, frame_stride). Options in parentheses go in options.")
    path: str = Field(description="Absolute input artifact path. IGB, bench *_header.txt, or mesh .pts as appropriate.")
    options: dict[str, Any] = Field(default_factory=dict)


class StudyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    study_id: str = Field(description="cell-pacing, apd-restitution, conduction-velocity, niederer, or organ-pacing (requires mesh_prefix and explicit coordinate_unit um). Call list_studies for defaults. Unsupported requests never select a substitute.")
    output_dir: str = Field(description="Fresh absolute output directory, typically under this workspace.")
    parameters: dict[str, Any] = Field(default_factory=dict)
    timeout_s: float = Field(default=300,gt=0,le=3600)


class ReplayStudyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    original_dir: str
    output_dir: str
    timeout_s: float = Field(default=300,gt=0,le=3600)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True,destructiveHint=False,idempotentHint=True,openWorldHint=False))
def list_studies() -> dict[str, Any]:
    """Discover supported cell-pacing, apd-restitution, conduction-velocity, niederer slab and prepared organ-pacing protocols, parameter names and restrictions. One study uses complete_study; for multiple components, state handoffs or report documents prefer complete_workflow with one whole plan. Provided recordings use analyze_recording."""
    from autocarp.studies import catalog
    return {"ok":True,"recommended_tool":"complete_study","provided_data_tool":"analyze_recording","workflow_tool":"complete_workflow","guidance":"Supply workspace, study_id and the researcher's exact parameters; include delivery_options for requested answer/plot filenames. The core assembles actual evidence and exact file delivery. For supplied data call analyze_recording with workspace and recording_path; do not simulate or write an IGB parser. Use complete_workflow with all components for multi-component, state-handoff or report work; it resumes and delivers the whole request.","studies":catalog()}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,idempotentHint=False,openWorldHint=False))
def analyze_recording(workspace: Annotated[str, Field(description="Absolute root for the whole research task, normally the current working directory. Do not pass inputs/ or an individual simulation output directory.")],
                      recording_path: Annotated[str, Field(description="Existing provided Vm IGB file or workspace input alias; no new simulation is requested.")]) -> dict[str, Any]:
    """Use FIRST for a supplied Vm/IGB recording. TWO flat inputs only. Reads the true clock, measures the field, plots node0 and writes the FINAL read-only completion.json with component recording. It is already the requested final index, not intermediate analysis to wrap or rename. No simulation, custom parser, catalog call or PDF needed. Finish with returned links/quantities. For an explicitly requested custom index filename use complete_study(recording_path=...,output=...)."""
    from autocarp.completion import complete_study as complete
    try:
        return {'ok':True,**complete(workspace,recording_path=recording_path,output='completion.json')}
    except Exception as error:
        return _error('analyze_recording',error)


class DeliveryOptions(BaseModel):
    """Requested destination values; all execution and path rules stay in the core."""
    model_config = ConfigDict(extra="forbid")
    answers: str | None = Field(default=None, description="Fresh relative filename for flat exact measured answers, e.g. answers.json.")
    plot_png: str | None = Field(default=None, description="Fresh relative destination filename for the existing PNG plot, e.g. figure.png.")
    plot_csv: str | None = Field(default=None, description="Fresh relative destination filename for the existing plotted CSV, e.g. figure.csv.")
    report_directory: str | None = Field(default=None, description="Fresh relative directory for an explicitly requested existing report bundle.")
    report_spec: str | None = Field(default=None, description="Fresh relative destination filename for an explicitly requested existing report specification.")
    measurements: list[str] | None = Field(default=None, description="Actual returned measurement keys to deliver; omitted selects all available quantities.")
    primary_component: str | None = Field(default=None, description="Actual managed component ID selecting the primary plot; supplied-recording analysis uses recording.")
    receipt: str | None = Field(default=None, description="Optional fresh relative delivery receipt filename; omitted uses a versioned receipt.")


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,idempotentHint=False,openWorldHint=False))
def complete_study(workspace: Annotated[str, Field(description="Absolute root for the whole research task, normally the current working directory. Do not pass original/<component> or a run output directory; the core creates original/ and figures/ itself.")], study_id: Annotated[str | None, Field(description="One supported protocol ID from list_studies. For multiple components or state handoff, use complete_workflow instead.")] = None,
                   parameters: Annotated[dict[str, Any] | None, Field(description="Exact scientific parameters supported by this study's list_studies schema; preserve the user's choices.")] = None,
                   component_id: Annotated[str | None, Field(description="Study component name, controlling original/<component_id>/. Preserve a requested component name. Not the index filename.")] = None,
                   recording_path: Annotated[str | None, Field(description="Existing supplied Vm IGB path for analysis only; alternative to study_id, never launches simulation.")] = None,
                   output: Annotated[str, Field(description="Relative JSON artifact-index filename outside original/, e.g. completion.json. Not a raw-output directory or flat measured-answer file.")] = 'completion.json', wait_s: float = 20,
                   timeout_s: Annotated[float, Field(gt=0, le=3600, strict=True, description="Existing per-study execution timeout in seconds; default 900. Does not change the calling host's independent time/tool limits.")] = 900,
                   budget_s: Annotated[float, Field(gt=0, le=14400, strict=True, description="Existing managed execution budget in seconds; default 3600. Preserved in running next_action calls.")] = 3600,
                   delivery_options: Annotated[DeliveryOptions | None, Field(description="Optional ordinary destination values for requested flat answers/PNG/CSV/report files. They are delivered before completed; missing requested reports return awaiting_narrative.")] = None) -> dict[str, Any]:
    """Complete ONE study: simulate, measure, plot, replay and export its read-only index. Supports cell pacing, restitution, CV, Niederer slab and prepared organ. For multiple components/state preparation/reports, prefer complete_workflow; do not call this repeatedly for separate components in one workspace. recording_path instead analyzes supplied Vm only. Returns completed or running with same-tool next_action. output is an index filename; component_id names original/<id>. Include delivery_options with requested answer/plot/report paths to publish them before completed; missing requested reports return awaiting_narrative for your own interpretation. Scientific choices belong to the agent."""
    from autocarp.completion import complete_study as complete
    try:
        result=complete(workspace,study_id,parameters,component_id,recording_path,output,wait_s,timeout_s,budget_s,delivery_options=DeliveryOptions.model_validate(delivery_options).model_dump(exclude_none=True) if delivery_options is not None else None)
        return {'ok':True,**result}
    except Exception as error:
        return _error('complete_study',error)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,idempotentHint=False,openWorldHint=False))
def analyze_output(params: AnalyzeOutputInput) -> dict[str, Any]:
    """Measure or plot actual cell/tissue/organ outputs using shared parsers. IGB clocks come from inc_t, never timedt. Plot writes PNG/PDF/CSV and a source-bound sidecar. No scientific convergence claim follows from execution alone."""
    from autocarp.science_api import analyze_output as analyze
    try:
        return {"ok":True,**analyze(params.operation,params.path,params.options)}
    except Exception as error:
        return _error("analyze_output",error)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,idempotentHint=False,openWorldHint=False))
def run_study(params: StudyInput) -> dict[str, Any]:
    """Low-level simulation only. Prefer complete_study for requested measurements/plots/index too. This tool records source/software hashes and outputs but does not assemble the final deliverable. Fresh directories only; no independent numerical verification."""
    from autocarp.studies import run_study as run
    try:
        result=run(params.study_id,params.output_dir,params.parameters,params.timeout_s)
        return {"ok":result["execution_status"]=="succeeded",**result}
    except Exception as error:
        return _error("run_study",error)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,idempotentHint=False,openWorldHint=False))
def replay_study(params: ReplayStudyInput) -> dict[str, Any]:
    """Replay a saved study into a fresh directory. Capture and compare original file hashes automatically."""
    from autocarp.studies import replay_study as replay_saved
    try:
        result=replay_saved(params.original_dir,params.output_dir,params.timeout_s)
        return {"ok":result["execution_status"]=="succeeded" and result["original_preserved"],**result}
    except Exception as error:
        return _error("replay_study",error)



class ReportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    spec_path: str = Field(description="Absolute path to an agent-authored study report JSON spec, with relative artifact paths and source-bound numerical claims. See the autocarp-science skill for schema_version=1.")
    output_dir: str = Field(description="Fresh absolute output directory for report.pdf, report.html and portable source assets. Existing reports are preserved.")


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,idempotentHint=False,openWorldHint=False))
def create_report(params: ReportInput) -> dict[str, Any]:
    """Only for an explicitly requested report document. Package the agent's own methods/results/limits with verified bindings. A request to report a metric does not require this tool. Rendering is not independent scientific acceptance; no narrative/data is invented."""
    from autocarp.reporting import build_report
    try:
        return {"ok":True,**build_report(params.spec_path,params.output_dir)}
    except Exception as error:
        return _error("create_report",error)


class ReportCheckInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    spec_path: str
    output_dir: str | None = None


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True,destructiveHint=False,idempotentHint=True,openWorldHint=False))
def check_report(params: ReportCheckInput) -> dict[str, Any]:
    """Read-only preflight for an explicitly requested report document. Check bindings/paths and renderer readiness; never rerun simulation. Numerical study completion alone does not require a PDF report."""
    from autocarp.report_preflight import check_report_spec
    try:
        return {"ok": True, **check_report_spec(params.spec_path,params.output_dir)}
    except Exception as error:
        return _error("check_report",error)


class WorkflowComponent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Annotated[str, Field(strict=True, pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,47}$", description="Requested component name; determines original/<id>/.")]
    study_id: Literal['cell-pacing','apd-restitution','conduction-velocity','niederer','organ-pacing']
    parameters: dict[str, Any] | None = Field(default=None,description="Exact scientific parameter values from list_studies. Omitted or null uses core defaults; values are passed without conversion.")
    initial_state_from: str | None = Field(default=None,description="For an organ component: earlier same-model cell component ID; core validates the actual state handoff.")
    acceptance: dict[str, Any] = Field(default_factory=dict,description="Optional explicit acceptance values. Core currently supports speed_abs_tolerance_m_per_s for conduction-velocity only.")


class WorkflowPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Annotated[int, Field(strict=True,ge=1,le=1)]
    title: Annotated[str, Field(strict=True,min_length=1)]
    components: Annotated[list[WorkflowComponent], Field(min_length=1,max_length=10,description="Every requested component in dependency order, before any execution.")]


class WorkflowNarrative(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: Annotated[str, Field(strict=True,min_length=1,max_length=20_000)] = Field(description="Your authored study summary; not a file path.")
    methods: Annotated[list[Annotated[str, Field(strict=True,min_length=1,max_length=20_000)]], Field(min_length=1,max_length=50)] = Field(description="Your authored methods paragraphs.")
    results: Annotated[list[Annotated[str, Field(strict=True,min_length=1,max_length=20_000)]], Field(min_length=1,max_length=50)] = Field(description="Your interpretation of the actual returned results.")
    limitations: Annotated[list[Annotated[str, Field(strict=True,min_length=1,max_length=20_000)]], Field(min_length=1,max_length=50)] = Field(description="Your authored limitations paragraphs.")
    conclusions: Annotated[list[Annotated[str, Field(strict=True,min_length=1,max_length=20_000)]], Field(min_length=1,max_length=50)] = Field(description="Your authored conclusions paragraphs.")


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,idempotentHint=False,openWorldHint=False))
def complete_workflow(workspace: str, plan: WorkflowPlan, delivery_options: DeliveryOptions | None = None,
                      narrative: WorkflowNarrative | None = None,
                      wait_s: Annotated[float, Field(ge=0,le=30,strict=True)] = 20,
                      timeout_s: Annotated[float, Field(gt=0,le=3600,strict=True)] = 900,
                      budget_s: Annotated[float, Field(ge=1,le=14400,strict=True)] = 3600) -> dict[str, Any]:
    """Complete a whole explicit plan with one resumable request: create/run/analyze/replay, optional authored report and exact file delivery. Prefer for multiple components/state handoffs/reports. Include all components and requested file options initially; multi-component delivery requires primary_component. Omitted delivery_options returns all facts/links without a report document or implicit index. Running/awaiting_narrative returns this same tool's arguments; supply your five authored narrative fields only for requested reports. Frozen plan/outputs cannot change; completed repeats verify hashes without reruns or overwrites. Legacy manage_workflow remains available for individual stages."""
    from autocarp.workflow_completion import complete_workflow as complete
    try:
        result = complete(workspace,WorkflowPlan.model_validate(plan).model_dump(exclude_unset=True),
            DeliveryOptions.model_validate(delivery_options).model_dump(exclude_none=True) if delivery_options is not None else None,
            WorkflowNarrative.model_validate(narrative).model_dump() if narrative is not None else None,wait_s,timeout_s,budget_s)
        return {'ok':result.get('state') not in ('failed','interrupted'),**result}
    except Exception as error:return _error('complete_workflow',error)


class WorkflowInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal['create','advance','poll','brief','run','analyze','replay','context','report','status','recover','export','deliver']
    workspace: str = Field(description="Absolute workspace. Simulation originals are sealed; analysis, figures, replay and reports use separate directories.")
    plan: WorkflowPlan | None = Field(default=None,description="Create only: schema_version=1,title,components [{id,study_id,parameters,initial_state_from?,acceptance?}]. Include ALL requested components before any execution. id names original/<id>/. A state dependency names an earlier same-model cell. Do not append low-level simulations after sealing. Protocol choices belong to the agent.")
    component: str | None = None
    spec_path: str | None = Field(default=None,description="Report only: agent-authored JSON directly in workspace; context returns the artifact registry and blank narrative template.")
    timeout_s: float = Field(default=900,gt=0,le=3600)
    narrative_path: str | None = Field(default=None,description="Report only: agent-written JSON with exactly summary, methods, results, limitations, conclusions. Core supplies the source registry and exact bindings. Use brief for actual facts and a small template.")
    narrative: WorkflowNarrative | None = Field(default=None,description="Report only: inline five-field agent-authored narrative. Alternative to narrative_path/spec_path; stored as an exclusive versioned source, then existing report composition binds actual facts.")
    wait_s: float = Field(default=0,ge=0,le=30,description="Poll only: wait up to 30 seconds for progress since since_revision; avoids repeated short calls.")
    since_revision: int | None = Field(default=None,ge=0)
    budget_s: float = Field(default=3600,ge=1,le=14400,description="advance only: workflow execution budget, excluding agent narrative writing. Individual studies also obey timeout_s.")
    retry: bool = Field(default=False,description="Explicitly retry a failed stage in a fresh directory. Never changes frozen parameters.")
    export_options: dict[str, Any] | None = Field(default=None,description="Export only: output (fresh relative index filename), primary_component, component_aliases, measurements (actual quantity names), require_replay, require_report. Writes exact existing source bindings without manual JSON transcription.")
    delivery_options: dict[str, Any] | None = Field(default=None,description="Deliver only: requested answers,plot_png,plot_csv,report_directory,report_spec paths; optional measurements,primary_component,receipt. Returns awaiting_narrative if a requested report is missing. Never copy files into originals.")


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,idempotentHint=False,openWorldHint=False))
def manage_workflow(params: WorkflowInput) -> dict[str, Any]:
    """Advanced individual managed stages; prefer complete_workflow for one resumable whole-plan request. Takes params: create with one plan containing ALL components, then advance to run/analyze/replay and poll(wait_s=30) while running. brief returns facts; report accepts your five-field narrative object or existing narrative_path. deliver_workflow finishes requested filenames, returning awaiting_narrative when a requested report is missing. Originals are sealed/snapshotted before replay: never append unregistered simulations or bypass integrity failures. status inspects interruptions; recover never kills or reruns an existing process. Scientific interpretation stays with the agent."""
    from autocarp.workflows import manage_workflow as manage
    try:
        plan = WorkflowPlan.model_validate(params.plan).model_dump(exclude_unset=True) if params.plan is not None else None
        narrative = WorkflowNarrative.model_validate(params.narrative).model_dump() if params.narrative is not None else None
        result=manage(params.action,params.workspace,plan,params.component,params.spec_path,params.timeout_s,params.retry,params.narrative_path,params.wait_s,params.since_revision,params.budget_s,params.export_options,params.delivery_options,narrative=narrative)
        ok=result.get('state') not in ('failed','interrupted') and result.get('status') not in ('failed','needs_revision') and all(c.get('status')!='failed' for c in result.get('components',[]))
        return {"ok":ok,**result}
    except Exception as error:
        return _error("manage_workflow",error)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,idempotentHint=True,openWorldHint=False))
def deliver_workflow(workspace: str, options: DeliveryOptions) -> dict[str, Any]:
    """Finish requested file delivery after complete_study or manage_workflow. options is an ordinary key-value object, not a JSON Schema wrapper. options: answers,plot_png,plot_csv,report_directory,report_spec (fresh relative user-requested paths),measurements (actual keys),primary_component. Copies exact measured facts and existing plot/report bytes; no manual JSON transcription,raw copying or metric recalculation. A requested missing report returns awaiting_narrative with facts/template/next report action. Write your own narrative,run that action,then repeat this call. Completed means requested files exist; finish with their links. Repeated identical completed calls verify and reuse outputs."""
    from autocarp.workflows import manage_workflow as manage
    try:
        values = DeliveryOptions.model_validate(options).model_dump(exclude_none=True)
        return {'ok':True,**manage('deliver',workspace,delivery_options=values)}
    except Exception as error:return _error('deliver_workflow',error)


def main() -> None:
    """Run the AutoCARP MCP server over stdio."""
    logging.basicConfig(
        level=os.environ.get("AUTOCARP_MCP_LOG_LEVEL", "WARNING"),
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
