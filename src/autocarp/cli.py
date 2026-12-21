"""Local command-line entry point."""

import argparse
import importlib.util
import json
import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import sys

from autocarp.analysis import add_analyze_parser, run_analyze_command
from autocarp.recipes.cell_to_tissue import (
    BCL_MS,
    MODEL,
    NPLS,
    build_plan,
)
from autocarp.runner import execute_plan, manifest_path, replay, run_status

CONTROL_CENTER = Path(__file__).with_name("control_center")
if not CONTROL_CENTER.is_dir():
    # Editable installs serve the dashboard from the checkout.
    CONTROL_CENTER = Path(__file__).resolve().parents[2] / "control_center"


def doctor() -> dict[str, str | None]:
    carputils = importlib.util.find_spec("carputils")
    return {
        "openCARP": shutil.which("openCARP"),
        "bench": shutil.which("bench"),
        "carputils": (carputils.origin or "importable namespace") if carputils else None,
    }


def serve_dashboard(port: int) -> None:
    if not (CONTROL_CENTER / "roadmap.json").is_file():
        raise FileNotFoundError(
            "The project control center is available from a source checkout "
            "at control_center/index.html; it is not installed with the AutoCARP runtime."
        )
    handler = partial(SimpleHTTPRequestHandler, directory=str(CONTROL_CENTER))
    with ThreadingHTTPServer(("127.0.0.1", port), handler) as httpd:
        print(f"AutoCARP control center at http://127.0.0.1:{httpd.server_port}", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


def _add_plan_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--model", default=MODEL, help="Pinned ionic model")
    parser.add_argument("--bcl", type=int, default=BCL_MS, help="Basic cycle length in ms")
    parser.add_argument("--npls", type=int, default=NPLS, help="Number of single-cell pulses")
    parser.add_argument("--opencarp-root", help="openCARP installation prefix")
    parser.add_argument("--carputils-python", help="Python interpreter that imports carputils")
    parser.add_argument("--carputils-settings", help="carputils settings.yaml")
    parser.add_argument("--example", help="Pinned upstream 03B_study_prep_init/run.py")
    parser.add_argument(
        "--stage-timeout",
        type=float,
        default=300.0,
        help="Per-stage timeout in seconds (default: 300)",
    )
    parser.add_argument(
        "--runs-dir",
        default=os.environ.get("AUTOCARP_RUNS_DIR", "runs"),
        help="Run directory root (default: runs or AUTOCARP_RUNS_DIR)",
    )
    parser.add_argument("--run-id", help="Run ID (default: generated)")
    parser.add_argument("--json", action="store_true", help="Print machine-readable output")


def _plan_from_args(args: argparse.Namespace) -> dict:
    return build_plan(
        run_id=args.run_id,
        model=args.model,
        bcl_ms=args.bcl,
        npls=args.npls,
        opencarp_root=args.opencarp_root,
        carputils_python=args.carputils_python,
        carputils_settings=args.carputils_settings,
        example=args.example,
        stage_timeout_s=args.stage_timeout,
    )


def _error(args: argparse.Namespace, error: Exception) -> int:
    if getattr(args, "json", False):
        print(json.dumps({
            "error": {"type": type(error).__name__, "message": str(error)}
        }, indent=2))
    else:
        print(f"error: {error}", file=sys.stderr)
    return 1


def _print_plan(plan: dict) -> None:
    recipe = plan["recipe"]
    print(f"Recipe: {plan['recipe_id']} @ {recipe['revision']}")
    print(f"Run ID: {plan['run_id']}")
    print(
        f"Model: {recipe['model']}; BCL {recipe['bcl_ms']} ms; "
        f"{recipe['npls']} pulses; np {plan['inputs']['np']['value']}"
    )
    print(f"openCARP: {plan['software']['openCARP']['release']} "
          f"({plan['software']['openCARP']['git_hash']})")
    for name, variant in plan["variants"].items():
        print(f"Variant {name}:")
        for stage in variant["stages"]:
            print(
                f"  {stage['name']}: {stage['command'][0]} "
                f"({len(stage['command'])} arguments; use --json for the full plan)"
            )


def _summary(manifest: dict, runs_dir: str | Path) -> dict:
    return {
        "run_id": manifest["run_id"],
        "execution_status": manifest["execution_status"],
        "manifest": str(manifest_path(runs_dir, manifest["run_id"])),
        "replay_command": manifest["replay"]["command"],
        "replay_of": manifest.get("replay_of"),
        "failure": manifest.get("failure"),
        "variants": {
            name: {
                "artifacts": variant["artifacts"],
                "state_sha256": variant.get("state_sha256"),
                "handoff": variant.get("handoff"),
            }
            for name, variant in manifest["variants"].items()
        },
    }


def _print_summary(summary: dict) -> None:
    print(f"Run ID: {summary['run_id']}")
    print(f"Execution status: {summary['execution_status']}")
    print(f"Manifest: {summary['manifest']}")
    if summary.get("replay_of"):
        print(f"Replay of: {summary['replay_of']}")
    if summary.get("failure"):
        print(f"Failure: {json.dumps(summary['failure'], sort_keys=True)}")
    for name, variant in summary["variants"].items():
        print(f"Variant {name}:")
        for key, relative in variant["artifacts"].items():
            print(f"  {key}: {relative}")
        if variant.get("state_sha256"):
            print(f"  state_sha256: {variant['state_sha256']}")
    print(f"Replay: {summary['replay_command']}")


def _print_status(status: dict) -> None:
    print(f"Run ID: {status['run_id']}")
    print(f"Execution status: {status['execution_status']}")
    if status.get("stale"):
        print("The recorded runner process is no longer alive.")
    if status.get("failure"):
        print(f"Failure: {json.dumps(status['failure'], sort_keys=True)}")
    for name, variant in status["variants"].items():
        print(f"Variant {name}:")
        for stage in variant["stages"]:
            print(f"  stage {stage['name']}: {stage['status']} "
                  f"(exit {stage['exit_code']})")
        for key, artifact in variant["artifacts"].items():
            marker = "ok" if artifact["exists"] else "missing"
            print(f"  {key}: {artifact['path']} [{marker}]")
        if variant.get("handoff"):
            print(f"  handoff: {json.dumps(variant['handoff'], sort_keys=True)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autocarp", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    doctor_parser = commands.add_parser("doctor", help="Detect local simulator dependencies")
    doctor_parser.add_argument("--json", action="store_true", help="Print machine-readable results")

    dashboard = commands.add_parser("dashboard", help="Serve the local project control center")
    dashboard.add_argument("--port", type=int, default=8765)

    plan_parser = commands.add_parser("plan", help="Resolve the pinned cell-to-tissue recipe")
    _add_plan_arguments(plan_parser)

    run_parser = commands.add_parser("run", help="Run both cell-to-tissue variants")
    _add_plan_arguments(run_parser)

    status_parser = commands.add_parser("status", help="Inspect a run by ID")
    status_parser.add_argument("run_id")
    status_parser.add_argument(
        "--runs-dir",
        default=os.environ.get("AUTOCARP_RUNS_DIR", "runs"),
        help="Run directory root (default: runs or AUTOCARP_RUNS_DIR)",
    )
    status_parser.add_argument("--json", action="store_true", help="Print machine-readable results")

    replay_parser = commands.add_parser("replay", help="Replay a saved run into a new run ID")
    replay_parser.add_argument("run_id")
    replay_parser.add_argument("--run-id", dest="new_run_id", help="New run ID (default: generated)")
    replay_parser.add_argument(
        "--stage-timeout",
        type=float,
        default=None,
        help="Override the saved per-stage timeout in seconds",
    )
    replay_parser.add_argument(
        "--runs-dir",
        default=os.environ.get("AUTOCARP_RUNS_DIR", "runs"),
        help="Run directory root (default: runs or AUTOCARP_RUNS_DIR)",
    )
    replay_parser.add_argument("--json", action="store_true", help="Print machine-readable results")

    from autocarp.science_api import add_parsers
    add_parsers(commands)
    add_analyze_parser(commands)
    args = parser.parse_args(argv)

    if args.command in {"complete", "complete-workflow", "science", "study", "study-replay", "studies", "report", "report-check", "workflow"}:
        from autocarp.science_api import run_command
        try:
            return run_command(args)
        except Exception as error:
            return _error(args,error)

    if args.command == "analyze":
        return run_analyze_command(args)

    if args.command == "dashboard":
        if not 0 <= args.port <= 65535:
            dashboard.error("port must be between 0 and 65535")
        try:
            serve_dashboard(args.port)
        except OSError as error:
            dashboard.exit(1, f"Could not start control center: {error}\n")
        return 0

    if args.command == "doctor":
        checks = doctor()
        dependencies_detected = all(checks.values())
        if args.json:
            print(json.dumps({
                "python": sys.executable,
                "dependencies_detected": dependencies_detected,
                "checks": checks,
            }, indent=2))
        else:
            print(f"Python environment: {sys.executable}")
            for name, location in checks.items():
                print(f"{name}: {location or 'missing'}")
            print("Discovery only. Executable identity, versions, and simulation readiness are unverified.")
        return 0 if dependencies_detected else 1

    if args.command == "plan":
        try:
            plan = _plan_from_args(args)
        except Exception as error:
            return _error(args, error)
        if args.json:
            print(json.dumps(plan, indent=2))
        else:
            _print_plan(plan)
        return 0

    if args.command == "run":
        try:
            plan = _plan_from_args(args)
            manifest = execute_plan(plan, args.runs_dir)
        except Exception as error:
            return _error(args, error)
        summary = _summary(manifest, args.runs_dir)
        if args.json:
            print(json.dumps(summary, indent=2))
        else:
            _print_summary(summary)
        return 0 if manifest["execution_status"] == "succeeded" else 1

    if args.command == "status":
        try:
            status = run_status(args.runs_dir, args.run_id)
        except Exception as error:
            return _error(args, error)
        if args.json:
            print(json.dumps(status, indent=2))
        else:
            _print_status(status)
        return 0

    if args.command == "replay":
        try:
            manifest = replay(
                args.runs_dir,
                args.run_id,
                new_run_id=args.new_run_id,
                stage_timeout_s=args.stage_timeout,
            )
        except Exception as error:
            return _error(args, error)
        summary = _summary(manifest, args.runs_dir)
        if args.json:
            print(json.dumps(summary, indent=2))
        else:
            _print_summary(summary)
        return 0 if manifest["execution_status"] == "succeeded" else 1

    parser.error(f"Unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
