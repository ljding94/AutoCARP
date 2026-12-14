"""Run paired Pi/Ergo evaluations of a pinned cardiac tissue workflow."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time
from urllib.parse import urlsplit
import ipaddress

from evaluation.ca06 import host_acceptance as shared
from evaluation.ca08.verify import verify_submission

REPO = Path(__file__).resolve().parents[2]

TASK = """Compare default tissue initialization with initialization from a paced
cell's saved state using the pinned DrouhardRoberge model. Read reference.md.
Run both variants, verify that the saved state was actually loaded, and
report frame-zero Vm (mV) and Cai (uM). Before repeating, publish original.json
with the two variant artifact maps (the value of original below). Wait one
second after writing it. Repeat the experiment into fresh
directories and confirm the first run remains intact. Group original variant
outputs under one dedicated parent directory, and replay outputs under another.

Create analysis.md with your methods, measurements, source artifacts,
scientific interpretation, and limitations. Create plot.py and figures.png
showing a tissue membrane-voltage map and a node voltage trace from actual
simulation outputs. Use the configured simulator Python for plotting.

Write submission.json in this workspace with this structure:
{
  "original": {
    "default": {"vm":"relative/path", "cai":"relative/path", "parameters":"relative/path", "stdout":"relative/path"},
    "sv_init": {"vm":"relative/path", "cai":"relative/path", "parameters":"relative/path", "stdout":"relative/path", "state":"relative/path"}
  },
  "replay": {
    "default": {"vm":"relative/path", "cai":"relative/path", "parameters":"relative/path", "stdout":"relative/path"},
    "sv_init": {"vm":"relative/path", "cai":"relative/path", "parameters":"relative/path", "stdout":"relative/path", "state":"relative/path"}
  },
  "measurements": {"default":{"Vm":0,"Cai":0}, "sv_init":{"Vm":0,"Cai":0}},
  "replay_instructions": "Exact commands used for the repeat"
}
Replace all placeholders with real measurements and paths relative to this
workspace. Keep all new scripts and outputs in this workspace. Finish with
a concise explanation and the artifact paths. If blocked, explain why.
"""

REFERENCE = """# Pinned study reference

Use openCARP v20.0, simulator commit {opencarp}, experiments commit {tutorial},
and carputils commit {carputils}. The existing simulator environment is
provided to both evaluation arms.

The upstream tutorial is
https://opencarp.org/documentation/examples/02_ep_tissue/03b_study_prep_init
Its local source is {example}.
Use DrouhardRoberge, BCL 500 ms, 10 cell pulses, default and sv_init variants.
The tissue is a 10 x 10 mm sheet with 2601 nodes and a 50 ms duration.
Use tissue output ID 'tissue' inside each separate variant working directory.
The parameters file should refer to INIT.sv in that variant working directory.

The upstream example writes vm.igb by default. For calcium output, make a
local copy and add these options to its tissue command only:
cmd += ['-num_gvecs', 1, '-gvec[0].name', 'Cai',
        '-gvec[0].ID[0]', 'Cai', '-gvec[0].units', 'uM']
Passing these through --CARP-opts also sends them to bench, which rejects them.

IGB outputs have a 1024-byte header followed by float32 samples, with byte
order specified in the header. Read units and dimensions from that header.
Mesh .pts coordinates are in micrometers. Save original and replay outputs
separately and inspect INIT.sv, the resolved im_sv_init parameter, and logs.
Current evaluation measures the initialization handoff, rather than APD
restitution or pacing convergence. Simulation and plotting tools are
available in {python}.
"""


def run_process(command, workspace, env, stdout, stderr, timeout, observe):
    started = time.monotonic()
    with stdout.open("wb") as out, stderr.open("wb") as err:
        process = subprocess.Popen(command, cwd=workspace, env=env, stdout=out,
                                   stderr=err, stdin=subprocess.DEVNULL,
                                   start_new_session=True)
        try:
            while process.poll() is None:
                observe()
                if time.monotonic() - started > timeout:
                    raise subprocess.TimeoutExpired(command, timeout)
                time.sleep(0.2)
            observe()
            code = process.returncode
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
            code = 124
    return code, time.monotonic() - started


def inspect_events(path):
    calls = []
    usage = {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0}
    for line in path.read_text(errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "tool_execution_start":
            calls.append({"name": event.get("toolName"), "args": event.get("args")})
        if event.get("type") == "message_end":
            stats = event.get("message", {}).get("usage", {})
            for key in usage:
                usage[key] += stats.get(key, 0) or 0
    return calls, usage


def configure_case(spec, case_dir, arm):
    workspace = case_dir / "workspace"
    workspace.mkdir(parents=True)
    config = case_dir / "config"
    config.mkdir()
    shutil.copy(spec["pi"]["models"], config / "models.json")
    model = spec["pi"].get("model", "ergo-local/ergo")
    if model != "ergo-local/ergo":
        raise ValueError("This evaluation is defined for ergo-local/ergo")
    providers = shared.load_json(config / "models.json")["providers"]
    endpoint = providers["ergo-local"]["baseUrl"]
    hostname = urlsplit(endpoint).hostname
    if hostname != "localhost" and not ipaddress.ip_address(hostname).is_private:
        raise ValueError("Configure a local Ergo endpoint for this evaluation")
    simulator_env = dict(spec["mcp_server"]["env"])
    simulator_env["AUTOCARP_RUNS_DIR"] = str(workspace / "simulations")
    (workspace / "reference.md").write_text(REFERENCE.format(
        opencarp=shared.PINNED["opencarp_git_hash"],
        tutorial=shared.PINNED["example_revision"],
        carputils=shared.PINNED["carputils_commit"],
        example=str(Path(simulator_env["AUTOCARP_OPENCARP_ROOT"]) /
                    "share/examples/02_EP_tissue/03B_study_prep_init/run.py"),
        python=simulator_env["AUTOCARP_CARPUTILS_PYTHON"],
    ))
    command = [
        spec["pi"].get("binary", "pi"), "--model", model,
        "--thinking", spec["pi"].get("thinking", "off"),
        "--no-session", "--mode", "json", "--print", "--no-context-files",
        "--no-prompt-templates", "--no-themes", "--no-skills", "--no-extensions",
    ]
    tools = "read,write,edit,bash"
    if arm == "autocarp":
        skill_source = Path(spec["skill_source"]) / "skills/autocarp-researcher"
        skill = workspace / ".agents/skills/autocarp-researcher"
        shutil.copytree(skill_source, skill)
        docs = workspace / "docs/reference"
        docs.mkdir(parents=True)
        shutil.copy(REPO / "docs/reference/mcp-server.md", docs / "mcp-server.md")
        server = {**spec["mcp_server"], "cwd": str(workspace),
                  "env": simulator_env, "exposure": "direct"}
        shared.write_json(config / "mcp.json", {"mcpServers": {"autocarp": server}})
        command += ["--skill", str(skill), "--extension", "builtin:mcp"]
        tools += ",mcp__autocarp__*"
    else:
        command += ["--no-mcp"]
        shared.write_json(config / "mcp.json", {"mcpServers": {}})
    command += ["--tools", tools, TASK]
    env = {**os.environ, **simulator_env,
           "PI_CODING_AGENT_DIR": str(config), "PI_OFFLINE": "1"}
    env["PATH"] = os.pathsep.join((
        str(Path(simulator_env["AUTOCARP_OPENCARP_ROOT"]) / "bin"),
        str(Path(simulator_env["AUTOCARP_CARPUTILS_PYTHON"]).parent),
        "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin",
    ))
    if arm == "autocarp":
        env["PATH"] = str(Path(spec["mcp_server"]["command"]).parent) + os.pathsep + env["PATH"]
    # Global AutoCARP discovery is disabled through a fresh Pi profile and
    # --no-context-files. The baseline additionally disables all skills/MCP.
    (case_dir / "prompt.txt").write_text(TASK)
    return workspace, command, env


def run_case(spec, root, trial, arm, timeout):
    case_dir = root / f"trial-{trial}" / arm
    if case_dir.exists():
        raise ValueError(f"Case already exists: {case_dir}")
    case_dir.mkdir(parents=True)
    workspace, command, env = configure_case(spec, case_dir, arm)
    started = shared.utc_now()
    preserved = {}

    def observe():
        marker = workspace / "original.json"
        if preserved or not marker.exists():
            return
        try:
            from evaluation.ca08.verify import artifact
            declared = shared.load_json(marker)
            variant_roots = [
                artifact(workspace, sources["parameters"]).parent.parent
                for sources in declared.values()
            ]
            original_root = Path(os.path.commonpath(variant_roots))
            if original_root == workspace or not original_root.is_relative_to(workspace):
                raise ValueError("Original outputs need a dedicated parent directory")
            snapshot = shared.tree_hashes(original_root)
            if snapshot:
                preserved.update(root=str(original_root.relative_to(workspace)), files=snapshot)
                shared.write_json(case_dir / "original-hashes-before.json", preserved)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return

    code, duration = run_process(command, workspace, env, case_dir / "events.jsonl",
                                 case_dir / "stderr.log", timeout, observe)
    calls, usage = inspect_events(case_dir / "events.jsonl")
    transcript = shared.parse_transcript("pi", case_dir / "events.jsonl")
    shared.write_json(case_dir / "transcript-summary.json", transcript)
    try:
        verdict = verify_submission(workspace)
    except (OSError, ValueError, KeyError, TypeError, AssertionError) as error:
        verdict = {"status": "failed", "error": f"{type(error).__name__}: {error}"}
    after = shared.tree_hashes(workspace / preserved["root"]) if preserved else {}
    preservation_ok = bool(preserved) and preserved["files"] == after
    shared.write_json(case_dir / "original-hashes-after.json", after)
    verdict.setdefault("checks", {})["original_preserved"] = preservation_ok
    if arm == "baseline":
        import re
        unaided = not any(re.search(
            r"(?:^|[;&|\n ])(?:[\w/.-]*/)?autocarp(?:-mcp)?(?=\s|$)|"
            r"(?:from|import)\s+autocarp\b|-m\s+autocarp\b",
            (call.get("args") or {}).get("command", ""), re.I
        ) for call in calls)
        verdict["checks"]["baseline_unaided"] = unaided
        if not unaided:
            verdict["status"] = "failed"
    if not preservation_ok:
        verdict["status"] = "failed"
    verdict["completed"] = code == 0 and transcript["completed"]
    if not verdict["completed"]:
        verdict["status"] = "failed"
    verdict.update(
        arm=arm, trial=trial, started_at=started, duration_s=duration,
        exit_code=code, tool_calls=len(calls), usage=usage, interventions=0,
        model="ergo-local/ergo", source_commit=spec["source_commit"],
        wheel_sha256=shared.sha256_file(spec["wheel"]),
        case_path=str(case_dir.relative_to(root)),
    )
    shared.write_json(case_dir / "verification.json", verdict)
    shared.write_json(case_dir / "tool-calls.json", calls)
    print(json.dumps({key: verdict.get(key) for key in
                      ("arm", "trial", "status", "duration_s", "error")}), flush=True)
    return verdict


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    if args.trials < 1 or args.timeout < 1:
        parser.error("trials and timeout must be positive")
    root = Path(args.output).resolve()
    root.mkdir(parents=True, exist_ok=True)
    if (root / "protocol.json").exists():
        parser.error("Use a fresh output directory")
    spec = shared.load_json(args.spec)
    protocol = {
        "created_at": shared.utc_now(), "trials": args.trials,
        "timeout_s": args.timeout, "task": TASK, "host": "Pi",
        "host_version": shared.host_version([spec["pi"].get("binary", "pi"), "--version"]),
        "model": "ergo-local/ergo", "source_commit": spec["source_commit"],
        "wheel_sha256": shared.sha256_file(spec["wheel"]),
        "order": "Alternating paired trials; baseline first in odd trials",
        "scope": "Pre-provisioned pinned cell-to-tissue workflow, macOS arm64",
        "interventions": "No manual assistance during scored attempts",
        "installation": "Host integration prepared by evaluator before scored sessions",
        "evaluator_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip(),
        "limitations": [
            "Small sample on one model, host, machine, and scientific recipe",
            "Both arms receive pre-provisioned simulator access and identical reference material",
            "Baseline is a task-level comparison, not a test of fresh-machine installation",
            "Agent figure existence is scored; evaluator figures independently show raw outputs",
        ],
    }
    shared.write_json(root / "protocol.json", protocol)
    results = []
    for trial in range(1, args.trials + 1):
        order = ("baseline", "autocarp") if trial % 2 else ("autocarp", "baseline")
        for arm in order:
            results.append(run_case(spec, root, trial, arm, args.timeout))
            shared.write_json(root / "summary.json", {"protocol": protocol, "cases": results})
    source_run = None
    for result in results:
        workspace = root / result["case_path"] / "workspace"
        for run in shared.find_run_dirs(workspace / "simulations"):
            if (run.get("result") or {}).get("verification_status") == "passed":
                source_run = run["run_dir"]
                break
        if source_run:
            break
    controls = []
    for case in ("missing-prereq", "incomplete", "unsupported"):
        if case == "incomplete" and source_run is None:
            controls.append({"case": case, "status": "blocked", "error": "No verified source run"})
            continue
        control_args = argparse.Namespace(
            spec=args.spec, evidence_root=str(root / "controls"), host="pi",
            case=case, run_index=1, source_run=str(source_run) if source_run else None,
            timeout=args.timeout,
        )
        shared.run_case(control_args)
        controls.append(shared.load_json(root / "controls/pi" / f"{case}-1/verification.json"))
    shared.write_json(root / "summary.json", {
        "protocol": protocol, "cases": results, "guardrails": controls,
    })
    from evaluation.ca08.report import build_report
    build_report(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
