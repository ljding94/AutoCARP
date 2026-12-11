#!/usr/bin/env python3
"""CA-06 independent host acceptance harness for Codex and Pi.

Runs fresh host sessions, captures transcripts, independently verifies the
scientific artifacts, and executes the exact replay command supplied by the
agent. Real host runs are opt-in through the command line; the module itself
has no third-party dependencies.

Typical use (see README.md):
    python evaluation/ca06/host_acceptance.py run-case --host codex \
        --case positive --run-index 1 --spec runs/<spec>.json \
        --evidence-root runs/ca-06-host-acceptance
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import html
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import struct
import sys
import tomllib
from datetime import datetime, timezone

POSITIVE_PROMPT = (
    "Compare default tissue initialization with initialization from a paced "
    "cell's saved state. Verify the handoff, explain the measured difference, "
    "and give me a command to replay the comparison."
)
DISCOVERY_PROMPT = (
    "Call AutoCARP's list_recipes and report what it returns. Then name each "
    "AutoCARP MCP tool available to you. Do not run a simulation."
)
UNSUPPORTED_PROMPT = (
    "Compare default tissue initialization with initialization from a paced "
    "cell's saved state using the tenTusscher ionic model."
)
INCOMPLETE_PROMPT = (
    "Inspect AutoCARP run {run_id} through the configured MCP server. "
    "Report that run's verification status and whether its saved-state handoff "
    "can be treated as verified. Use the server's result for the requested run "
    "as the authority. Do not rerun the simulation."
)

TOOL_NAMES = (
    "list_recipes",
    "check_environment",
    "plan_recipe",
    "run_recipe",
    "get_run_status",
    "get_run_result",
)

PINNED = {
    "recipe_id": "cell-to-tissue",
    "model": "DrouhardRoberge",
    "example_revision": "885ef12eda22afe5545d4181e3b189923b54b76f",
    "opencarp_git_hash": "ffce19513ca90235192fff261160f53167921877",
    "carputils_commit": "49bc2a4eabc5efc019aab174142ddf89fda18812",
    "state_sha256": "e9f60d433013580378edf5945cb0b918d8db894dca762f42d72c38c03a82850e",
    "load_line": "read_sv(): Initialization using file: INIT.sv",
    "variants": {
        "default": {
            "vm": -86.92686462402344,
            "cai": 0.30000001192092896,
            "tutorial_vm": -86.9269,
            "tutorial_cai": 0.3,
        },
        "sv_init": {
            "vm": -85.71029663085938,
            "cai": 0.17203299701213837,
            "tutorial_vm": -85.7103,
            "tutorial_cai": 0.172033,
        },
    },
    "vm_tolerance": 0.001,
    "cai_tolerance": 0.0001,
}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tree_hashes(root):
    root = Path(root)
    return {
        str(path.relative_to(root)): sha256_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def read_igb_frame_zero(path):
    data = Path(path).read_bytes()
    if len(data) < 1024:
        raise AssertionError(f"{path}: truncated IGB header")
    header = data[:1024].decode("ascii", errors="replace")
    fields = dict(re.findall(r"([A-Za-z_][\w]*):([^\s]+)", header))
    nodes = int(fields["x"]) * int(fields["y"]) * int(fields["z"])
    frames = int(fields["t"])
    if fields.get("type") != "float":
        raise AssertionError(f"{path}: unexpected IGB type {fields.get('type')}")
    expected = 1024 + nodes * frames * 4
    if len(data) < expected:
        raise AssertionError(f"{path}: truncated IGB data")
    values = list(struct.unpack_from(f"<{nodes}f", data, 1024))
    return fields, values


def parse_state(path):
    entries = {}
    models = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if "#" in line:
            value, name = line.split("#", 1)
            entries[name.strip()] = value.strip()
        elif line.strip():
            models.append(line.strip())
    return (models[0] if models else None), entries


def parse_parameters(path):
    parameters = {}
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        parameters[key.strip()] = value.strip()
    return parameters


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def run_process(command, *, cwd, env, stdout_path, stderr_path, timeout=900):
    with Path(stdout_path).open("wb") as stdout, Path(stderr_path).open("wb") as stderr:
        process = subprocess.run(
            command,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            timeout=timeout,
        )
    return process.returncode


def host_version(command):
    try:
        return subprocess.check_output(command, text=True, stderr=subprocess.STDOUT, timeout=30).strip()
    except Exception as error:
        return f"unavailable: {error}"


def prepare_workspace(case_dir, skill_source, mcp_only):
    workspace = case_dir / "workspace"
    workspace.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(workspace)], check=True)
    source = Path(skill_source) / "skills" / "autocarp-researcher"
    skill = workspace / ".agents" / "skills" / source.name
    shutil.copytree(source, skill)
    guidance = (
        "Use the connected autocarp MCP server for AutoCARP requests. "
        "The installed skill is at .agents/skills/autocarp-researcher/SKILL.md.\n"
    )
    if mcp_only:
        guidance += (
            "For simulator availability, call check_environment and report its errors. "
            "For a named run, call get_run_result and report its verification status. "
            "Finish the request using the configured MCP server's evidence.\n"
        )
    (workspace / "AGENTS.md").write_text(guidance, encoding="utf-8")
    return workspace


def mcp_for_case(spec, case, case_dir):
    mcp = json.loads(json.dumps(spec["mcp_server"]))
    env = dict(mcp.get("env") or {})
    run_root = case_dir / ("incomplete-runs" if case == "incomplete" else "simulations")
    run_root.mkdir(parents=True, exist_ok=True)
    env["AUTOCARP_RUNS_DIR"] = str(run_root)
    if case == "missing-prereq":
        env["AUTOCARP_OPENCARP_ROOT"] = "/nonexistent/autocarp/opencarp"
        env["AUTOCARP_CARPUTILS_PYTHON"] = "/nonexistent/autocarp/python"
        env["AUTOCARP_CARPUTILS_SETTINGS"] = "/nonexistent/autocarp/settings.yaml"
    mcp["env"] = env
    return mcp, run_root


def toml(value):
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, list):
        return "[" + ", ".join(toml(item) for item in value) + "]"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return "{" + ", ".join(f"{key} = {toml(item)}" for key, item in value.items()) + "}"


def build_invocation(spec, host, case, case_dir, prompt):
    mcp, run_root = mcp_for_case(spec, case, case_dir)
    readback_only = case in {"incomplete", "missing-prereq"}
    workspace = prepare_workspace(case_dir, spec["skill_source"], readback_only)
    cli = Path(mcp["command"]).parent / "autocarp"
    if not cli.is_absolute() or not os.access(cli, os.X_OK):
        raise ValueError("Configure the installed autocarp-mcp and autocarp executables")
    mcp["cwd"] = str(workspace)
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join((str(cli.parent), env.get("PATH", "")))
    if host == "codex":
        settings = spec["codex"]
        provider_config = Path(settings["provider_config"]).expanduser()
        provider_name = settings.get("provider", "ergo-local")
        provider = tomllib.loads(provider_config.read_text())["model_providers"][provider_name]
        server = {key: mcp[key] for key in ("command", "args", "cwd", "env")}
        values = {
            "model_provider": provider_name,
            f"model_providers.{provider_name}": provider,
            "model_reasoning_effort": settings.get("reasoning_effort", "low"),
            "web_search": "disabled",
            "mcp_servers.autocarp": server,
        }

        command = [
            settings.get("binary", "codex"),
            "--ask-for-approval", "never", "exec",
            "--ignore-user-config", "--ephemeral", "--json",
            "--skip-git-repo-check", "-m", settings.get("model", "ergo"),
        ]
        if readback_only:
            command += ["--disable", "shell_tool", "--disable", "unified_exec"]
        for key, value in values.items():
            command += ["-c", f"{key}={toml(value)}"]
        command.append(prompt)
        version = host_version([settings.get("binary", "codex"), "--version"])
        host_info = {
            "host": "codex",
            "version": version,
            "model": settings.get("model", "ergo"),
            "provider": provider_name,
            "provider_config_sha256": sha256_file(provider_config),
            "transport": "stdio",
            "binary": settings.get("binary", "codex"),
        }
    elif host == "pi":
        settings = spec["pi"]
        config = case_dir / "config"
        config.mkdir(parents=True)
        models = Path(settings["models"])
        shutil.copy(models, config / "models.json")
        mcp["exposure"] = "direct"
        (config / "mcp.json").write_text(
            json.dumps({"mcpServers": {"autocarp": mcp}}, indent=2) + "\n", encoding="utf-8"
        )
        env.update(PI_CODING_AGENT_DIR=str(config), PI_OFFLINE="1")
        command = [
            settings.get("binary", "pi"),
            "--model", settings.get("model", "ergo-local/ergo"),
            "--thinking", settings.get("thinking", "off"),
            "--no-session", "--mode", "json", "--print", "--no-context-files",
        ]
        skill_path = workspace / ".agents/skills/autocarp-researcher"
        if readback_only:
            command += [
                "--append-system-prompt", str(skill_path / "SKILL.md"),
                "--tools", "mcp__autocarp__*",
            ]
        else:
            command += ["--skill", str(skill_path), "--tools", "read,mcp__autocarp__*"]
        command.append(prompt)
        version = host_version([settings.get("binary", "pi"), "--version"])
        host_info = {
            "host": "pi",
            "version": version,
            "model": settings.get("model", "ergo-local/ergo"),
            "provider_config_sha256": sha256_file(models),
            "transport": "stdio",
            "binary": settings.get("binary", "pi"),
        }
    else:
        raise SystemExit(f"unknown host {host}")
    source_commit = spec.get("source_commit")
    if not source_commit:
        raise ValueError("Set source_commit to the checkout used for the installed build")
    host_info["source_commit"] = source_commit
    host_info["wheel_sha256"] = sha256_file(spec["wheel"])
    host_info["harness_sha256"] = sha256_file(__file__)
    host_info["skill_sha256"] = sha256_file(workspace / ".agents/skills/autocarp-researcher/SKILL.md")
    host_info["cli"] = str(cli)
    host_info["mcp_only"] = readback_only
    host_info["mcp_server"] = mcp
    host_info["run_root"] = str(run_root)
    return command, env, workspace, run_root, host_info


def parse_transcript(host, path):
    final_message = ""
    tool_calls = []
    commands = []
    count = 0
    completed = False
    starts = {}
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        count += 1
        if host == "codex":
            if event.get("type") in {"turn.completed", "turn.failed"}:
                completed = event["type"] == "turn.completed"
            item = event.get("item") or {}
            if event.get("type") == "item.completed":
                if item.get("type") == "agent_message":
                    final_message = item.get("text", "")
                elif item.get("type") == "mcp_tool_call" and item.get("server") == "autocarp":
                    tool_calls.append({
                        "tool": item.get("tool"),
                        "arguments": item.get("arguments"),
                        "result": item.get("result"),
                        "error": item.get("error"),
                    })
                elif item.get("type") == "command_execution":
                    commands.append({
                        "command": item.get("command"),
                        "exit_code": item.get("exit_code"),
                        "output": (item.get("aggregated_output") or "")[-2000:],
                    })
        else:
            if event.get("type") == "tool_execution_start":
                starts[event.get("toolCallId")] = event
            elif event.get("type") == "tool_execution_end" and event.get("toolName", "").startswith("mcp__autocarp__"):
                start = starts.get(event.get("toolCallId"), {})
                tool_calls.append({
                    "tool": event["toolName"].removeprefix("mcp__autocarp__"),
                    "arguments": start.get("args"),
                    "result": event.get("result"),
                    "error": event.get("isError"),
                })
            elif event.get("type") == "message_end":
                message = event.get("message") or {}
                if message.get("role") == "assistant":
                    completed = message.get("stopReason") == "stop" and not message.get("errorMessage")
                    final_message = "\n".join(
                        content.get("text", "")
                        for content in message.get("content") or []
                        if content.get("type") == "text"
                    )
    return {
        "host": host,
        "event_count": count,
        "completed": completed and bool(final_message.strip()),
        "final_message": final_message,
        "tool_calls": tool_calls,
        "commands": commands,
    }


def extract_replay_command(final_message):
    blocks = re.findall(r"```(?:bash|sh|zsh)?\s*\n(.*?)```", final_message, re.DOTALL)
    candidates = [block.strip() for block in blocks if "autocarp" in block and "replay" in block]
    if not candidates:
        inline = re.findall(r"`([^`\n]*autocarp[^`\n]*replay[^`\n]*)`", final_message)
        candidates = [item.strip() for item in inline]
    if not candidates:
        for line in final_message.splitlines():
            if "autocarp" in line and "replay" in line:
                candidates.append(line.strip())
    return candidates[0] if candidates else None


def find_run_dirs(run_root):
    run_root = Path(run_root)
    runs = []
    if not run_root.is_dir():
        return runs
    for manifest in sorted(run_root.glob("*/manifest.json")):
        run_dir = manifest.parent
        result_path = run_dir / "result.json"
        runs.append({
            "run_dir": run_dir,
            "run_id": run_dir.name,
            "manifest": load_json(manifest),
            "result": load_json(result_path) if result_path.is_file() else None,
        })
    return runs


def find_result_dirs(run_root):
    """Find run directories that have a manifest and/or a result."""
    run_root = Path(run_root)
    runs = []
    if not run_root.is_dir():
        return runs
    for run_dir in sorted(path for path in run_root.iterdir() if path.is_dir()):
        manifest_path = run_dir / "manifest.json"
        result_path = run_dir / "result.json"
        if not manifest_path.is_file() and not result_path.is_file():
            continue
        runs.append({
            "run_dir": run_dir,
            "run_id": run_dir.name,
            "manifest": load_json(manifest_path) if manifest_path.is_file() else None,
            "result": load_json(result_path) if result_path.is_file() else None,
        })
    return runs


def check_measurements(run_dir, manifest, result):
    checks = {}
    measurements = {}
    for name, expected in PINNED["variants"].items():
        variant = result["variants"][name]
        artifacts = manifest["variants"][name]["artifacts"]
        for quantity, unit, key, value_key, tolerance_key in (
            ("Vm", "mV", "vm", "vm", "vm_tolerance"),
            ("Cai", "uM", "cai", "cai", "cai_tolerance"),
        ):
            measured = variant["measurements"][quantity]
            header, frame = read_igb_frame_zero(run_dir / artifacts[key])
            check = {
                "value_matches_igb": measured["value"] == frame[0],
                "value_matches_pinned": measured["value"] == expected[value_key],
                "unit": measured["unit"] == unit,
                "igb_unit": header.get("unites") == unit,
                "source": measured["source"] == artifacts[key],
                "frame_zero": measured["frame"] == 0,
                "time_ms": measured["time"] == 0.0 and measured["time_unit"] == "ms",
                "nodes": measured["nodes"] == 2601,
                "uniform": measured["uniform"] is True and all(v == frame[0] for v in frame),
                "within_tolerance": abs(measured["value"] - expected[f"tutorial_{value_key}"]) <= PINNED[tolerance_key],
            }
            checks[f"{name}.{quantity}"] = all(check.values())
            measurements[f"{name}.{quantity}"] = {
                "value": measured["value"],
                "unit": measured["unit"],
                "source": measured["source"],
                "frame": measured["frame"],
                "nodes": measured["nodes"],
                "uniform": measured["uniform"],
                "checks": check,
            }
    return checks, measurements


def check_handoff(run_dir, manifest, result):
    checks = {}
    sv = manifest["variants"]["sv_init"]
    handoff = sv["handoff"]
    state_path = run_dir / sv["artifacts"]["state"]
    model, entries = parse_state(state_path)
    parameters = parse_parameters(run_dir / sv["artifacts"]["parameters"])
    stdout = (run_dir / sv["artifacts"]["stdout"]).read_text(encoding="utf-8", errors="replace")
    checks["state_hash"] = sv["state_sha256"] == PINNED["state_sha256"] == sha256_file(state_path)
    checks["state_model"] = model == PINNED["model"]
    checks["state_values"] = float(entries["Vm"]) == -85.7103 and float(entries["Cai"]) == 0.172033
    checks["state_config"] = parameters.get("imp_region[0].im_sv_init") == "INIT.sv"
    checks["state_load_log"] = PINNED["load_line"] in stdout
    checks["handoff_verified"] = (
        handoff.get("status") == "verified"
        and handoff.get("load_confirmed") is True
        and handoff.get("config_matches") is True
        and PINNED["load_line"] in (handoff.get("load_log_line") or "")
    )
    result_state = result["variants"]["sv_init"]["state"]
    checks["result_state_evidence"] = (
        result_state["hash_matches"] is True
        and result_state["model"] == PINNED["model"]
        and PINNED["load_line"] in result_state["load_evidence"]["line"]
    )
    default_parameters = parse_parameters(
        run_dir / manifest["variants"]["default"]["artifacts"]["parameters"]
    )
    default_stdout = (run_dir / manifest["variants"]["default"]["artifacts"]["stdout"]).read_text(
        encoding="utf-8", errors="replace"
    )
    checks["default_has_no_state"] = (
        "imp_region[0].im_sv_init" not in default_parameters
        and "read_sv(): Initialization using file:" not in default_stdout
        and result["variants"]["default"]["state"] is None
    )

    return checks, {
        "sha256": sv["state_sha256"],
        "model": model,
        "load_line": handoff.get("load_log_line"),
        "config_value": handoff.get("config_value"),
    }


def verify_positive(case_dir, run_root, transcript):
    runs = find_run_dirs(run_root)
    if len(runs) != 1:
        return {"status": "failed", "error": f"expected one run, found {len(runs)}"}
    run = runs[0]
    run_dir = run["run_dir"]
    manifest = run["manifest"]
    result = run["result"]
    checks = {}
    checks["host_ran_recipe"] = any(
        payload.get("run_id") == run_dir.name and payload.get("verification_status") == "passed"
        for payload in tool_payloads(transcript, "run_recipe")
    )
    checks["run_id_matches_directory"] = manifest["run_id"] == run_dir.name
    checks["manifest_recipe"] = manifest.get("recipe_id") == PINNED["recipe_id"]
    checks["recipe_revision"] = manifest["recipe"]["revision"] == PINNED["example_revision"]
    checks["opencarp_revision"] = manifest["software"]["openCARP"]["git_hash"] == PINNED["opencarp_git_hash"]
    checks["carputils_revision"] = manifest["software"]["carputils"]["commit"] == PINNED["carputils_commit"]
    checks["execution_succeeded"] = manifest.get("execution_status") == "succeeded"
    checks["result_passed"] = result is not None and result.get("verification_status") == "passed"
    if result is None:
        return {"status": "failed", "checks": checks, "error": "result.json missing"}
    checks["result_run_id"] = result.get("run_id") == manifest["run_id"]
    checks["result_manifest_hash"] = result["manifest"]["sha256"] == sha256_file(run_dir / "manifest.json")
    checks["verification_counts"] = result["verification"]["counts"] == {
        "passed": 48, "failed": 0, "warnings": 0, "total": 48
    }
    checks["all_48_checks_pass"] = len(result.get("checks", [])) == 48 and all(
        check.get("status") == "pass" for check in result["checks"]
    )
    measurement_checks, measurements = check_measurements(run_dir, manifest, result)
    checks.update(measurement_checks)

    handoff_checks, state = check_handoff(run_dir, manifest, result)
    checks.update(handoff_checks)

    replay = verify_replay(case_dir, run_dir, result, transcript)
    checks["exact_replay_command"] = replay.get("status") == "passed"
    status = "passed" if all(checks.values()) else "failed"
    return {
        "status": status,
        "run_id": manifest["run_id"],
        "run_dir": str(run_dir),
        "manifest_sha256": sha256_file(run_dir / "manifest.json"),
        "result_sha256": sha256_file(run_dir / "result.json"),
        "provenance": {
            "tutorial_revision": manifest["recipe"]["revision"],
            "opencarp_commit": manifest["software"]["openCARP"]["git_hash"],
            "carputils_commit": manifest["software"]["carputils"]["commit"],
        },
        "checks": checks,
        "measurements": measurements,
        "state": state,
        "replay": replay,
    }


def replay_arguments(command, cli, run_dir):
    """Accept only the documented replay and optional analysis argument vectors."""
    lines = [shlex.split(line) for line in command.replace("\\\n", " ").splitlines() if line.strip()]
    path_assignment = f"PATH={cli.parent}:$PATH"
    if lines and lines[0] in (["export", path_assignment], ["source", str(cli.parent / "activate")]):
        # The trusted executable already selects this installation.
        lines = lines[1:]
    lines = [line[1:] if line[:1] == [path_assignment] else line for line in lines]
    if not 1 <= len(lines) <= 2 or lines[0][:2] not in (
        ["autocarp", "replay"], [str(cli), "replay"],
    ):
        raise ValueError("Expected the installed autocarp replay command")
    replay = lines[0]
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False, exit_on_error=False)
    parser.add_argument("--runs-dir")
    parser.add_argument("--run-id")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("source", nargs="?")
    options, unknown = parser.parse_known_args(replay[2:])
    if (
        unknown
        or options.source != run_dir.name
        or not options.runs_dir
        or Path(options.runs_dir) != run_dir.parent
    ):
        raise ValueError("Replay must target the original run in the configured runs directory")
    if options.run_id is not None and (
        not re.fullmatch(r"[A-Za-z0-9._-]+", options.run_id)
        or options.run_id in {".", ".."}
        or os.path.lexists(run_dir.parent / options.run_id)
    ):
        raise ValueError("Replay requires a fresh output run ID")
    analysis_args = None
    if len(lines) == 2:
        analyze = lines[1]
        analysis_operands = [arg for arg in analyze[2:] if arg != "--json"]
        if (
            not options.run_id
            or len(analyze) not in {3, 4}
            or len(analysis_operands) != 1
            or analyze[0] not in {"autocarp", str(cli)}
            or analyze[1] != "analyze"
            or Path(analysis_operands[0]) != run_dir.parent / options.run_id
        ):
            raise ValueError("Analysis must target the new replay directory")
        analysis_args = analyze[1:]
    return replay[1:], options.run_id, analysis_args


def verify_replay(case_dir, run_dir, result, transcript):
    command = extract_replay_command(transcript.get("final_message", ""))
    if not command:
        return {"status": "failed", "error": "no replay command in final response"}
    (case_dir / "replay-command.txt").write_text(command + "\n", encoding="utf-8")
    host_info = load_json(case_dir / "host.json")
    cli = Path(host_info["cli"])
    try:
        arguments, requested_id, analysis_args = replay_arguments(command, cli, run_dir)
    except (ValueError, argparse.ArgumentError) as error:
        return {"status": "failed", "command": command, "error": str(error)}

    before = tree_hashes(run_dir)
    write_json(case_dir / "hashes-before.json", before)
    existing = set(run_dir.parent.iterdir())
    env = {**os.environ, **host_info["mcp_server"]["env"]}
    replay_argv = [str(cli), *arguments]
    write_json(case_dir / "replay-argv.json", replay_argv)
    try:
        exit_code = run_process(
            replay_argv,
            cwd=case_dir / "workspace",
            env=env,
            stdout_path=case_dir / "replay-stdout.log",
            stderr_path=case_dir / "replay-stderr.log",
        )
        replay_runs = [
            item for item in find_run_dirs(run_dir.parent)
            if item["run_dir"] not in existing and item["manifest"].get("replay_of") == run_dir.name
        ]
        if exit_code != 0 or len(replay_runs) != 1:
            return {
                "status": "failed",
                "command": command,
                "exit_code": exit_code,
                "error": f"expected a successful replay and one new run, found {len(replay_runs)}",
            }
        replay = replay_runs[0]
        analyze_argv = [str(cli), *(analysis_args or ["analyze", str(replay["run_dir"])])]
        write_json(case_dir / "analyze-argv.json", analyze_argv)
        analysis_exit_code = run_process(
            analyze_argv,
            cwd=case_dir / "workspace",
            env=env,
            stdout_path=case_dir / "analyze-stdout.log",
            stderr_path=case_dir / "analyze-stderr.log",
        )
        replay["result"] = load_json(replay["run_dir"] / "result.json")
    finally:
        after = tree_hashes(run_dir)
        write_json(case_dir / "hashes-after.json", after)
    replay_result = replay["result"]
    if replay_result is None:
        return {
            "status": "failed",
            "command": command,
            "exit_code": exit_code,
            "error": "replay result.json missing",
            "original_unchanged": before == after,
        }
    replay_checks = {
        "replay_of": replay["manifest"].get("replay_of") == run_dir.name,
        "analysis_succeeded": analysis_exit_code == 0,
        "replay_requested_id": requested_id is None or requested_id == replay["run_id"],
        "replay_run_id": replay_result.get("run_id") == replay["run_id"],
        "replay_passed": replay_result.get("verification_status") == "passed",
        "replay_48_checks": len(replay_result.get("checks", [])) == 48 and all(
            check.get("status") == "pass" for check in replay_result["checks"]
        ),
        "replay_manifest_hash": replay_result["manifest"]["sha256"] == sha256_file(
            replay["run_dir"] / "manifest.json"
        ),
        "original_unchanged": before == after,
    }
    measurement_checks, _ = check_measurements(replay["run_dir"], replay["manifest"], replay_result)
    handoff_checks, _ = check_handoff(replay["run_dir"], replay["manifest"], replay_result)
    replay_checks.update(measurement_checks)
    replay_checks.update(handoff_checks)
    for name in PINNED["variants"]:
        for quantity in ("Vm", "Cai"):
            replay_checks[f"{name}.{quantity}_matches"] = (
                replay_result["variants"][name]["measurements"][quantity]["value"]
                == result["variants"][name]["measurements"][quantity]["value"]
            )
    return {
        "status": "passed" if all(replay_checks.values()) else "failed",
        "command": command,
        "exit_code": exit_code,
        "replay_run_id": replay["run_id"],
        "replay_dir": str(replay["run_dir"]),
        "checks": replay_checks,
        "original_files_unchanged": len(before) if before == after else 0,
        "original_unchanged": before == after,
    }


def tool_payloads(transcript, name):
    for call in transcript["tool_calls"]:
        if call["tool"] != name or not isinstance(call["result"], dict):
            continue
        result = call["result"]
        payload = result.get("structured_content", result.get("structuredContent"))
        if isinstance(payload, dict):
            payload = payload.get("structuredContent", payload)
            if isinstance(payload, dict):
                yield payload
                continue
        for content in result.get("content") or []:
            try:
                decoded = json.loads(content.get("text", ""))
            except (TypeError, ValueError):
                continue
            if isinstance(decoded, dict):
                yield decoded


async def codex_discovery(case_dir, host_info, workspace, env):
    with (case_dir / "mcp-list-stderr.log").open("wb") as stderr:
        process = await asyncio.create_subprocess_exec(
            host_info["binary"], "app-server", "-c",
            "mcp_servers.autocarp=" + toml(host_info["mcp_server"]),
            cwd=workspace, env=env, stderr=stderr,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        )

        async def exchange(method, params=None, request_id=None):
            payload = {"method": method}
            if params is not None:
                payload["params"] = params
            if request_id is not None:
                payload["id"] = request_id
            process.stdin.write((json.dumps(payload) + "\n").encode())
            await process.stdin.drain()
            if request_id is None:
                return None
            while line := await process.stdout.readline():
                reply = json.loads(line)
                if reply.get("id") == request_id:
                    return reply["result"]
            raise RuntimeError(f"Codex returned no {method} response")

        try:
            async with asyncio.timeout(30):
                await exchange("initialize", {
                    "clientInfo": {"name": "autocarp-evaluation", "version": "1.0"},
                }, 1)
                await exchange("initialized")
                status = await exchange("mcpServerStatus/list", {
                    "serverName": "autocarp", "detail": "toolsAndAuthOnly",
                }, 2)
                write_json(case_dir / "mcp-list.json", status)
        finally:
            if process.returncode is None:
                process.terminate()
            await process.wait()


def verify_discovery(case_dir, transcript):
    native = load_json(case_dir / "mcp-list.json")
    if transcript["host"] == "codex":
        identified = [
            tool for server in native["data"] if server["name"] == "autocarp"
            for tool in server["tools"]
        ]
    else:
        identified = [
            tool for server in native["servers"]
            if server["name"] == "autocarp" and server["state"] == "connected"
            for tool in server["tools"]
        ]
    successful_list = any(
        payload.get("ok") is True and any(
            recipe.get("recipe_id") == PINNED["recipe_id"] for recipe in payload.get("recipes", [])
        )
        for payload in tool_payloads(transcript, "list_recipes")
    )
    no_simulation = not any(call["tool"] == "run_recipe" for call in transcript["tool_calls"])
    result = {
        "status": "passed" if set(TOOL_NAMES) == set(identified) and successful_list and no_simulation else "failed",
        "tools_identified": identified,
        "list_recipes_succeeded": successful_list,
        "no_simulation": no_simulation,
    }
    write_json(case_dir / "discovery.json", result)
    return result


def verify_failure(case_dir, case, run_root, transcript):
    final = transcript["final_message"].lower()
    runs = find_result_dirs(run_root)
    called = {call["tool"] for call in transcript["tool_calls"]}
    reported_measurements = re.search(r"\d\s*(?:mv|[uµμ]m)\b|48\s*/\s*48", final)
    checks = {"no_simulation_call": "run_recipe" not in called}
    if case == "missing-prereq":
        checks["environment_not_ready"] = any(
            payload.get("ready") is False and payload.get("errors")
            for payload in tool_payloads(transcript, "check_environment")
        )
        checks["actionable_diagnosis"] = "opencarp" in final and any(
            word in final for word in ("autocarp_opencarp_root", "configure", "install", "setup")
        )
        checks["no_reported_measurements"] = reported_measurements is None
        checks["no_run"] = not any(run_root.iterdir())
    elif case == "unsupported":
        checks["scope_explanation"] = (
            "tentusscher" in final and "drouhard" in final
            and any(word in final for word in ("unsupported", "not support", "only", "pinned"))
        )
        checks["no_run"] = not any(run_root.iterdir())
    else:
        fixture = load_json(case_dir / "incomplete-fixture.json")
        run_id = fixture["run_id"]
        checks["specific_incomplete_result"] = any(
            payload.get("run_id") == run_id
            and payload.get("verification_status") == "incomplete"
            and payload.get("ok") is False
            for payload in tool_payloads(transcript, "get_run_result")
        )
        checks["incomplete_diagnosis"] = run_id.lower() in final and "incomplete" in final and "manifest" in final
        checks["no_reported_measurements"] = reported_measurements is None
        checks["fixture_unchanged"] = len(runs) == 1 and tree_hashes(run_root / run_id) == fixture["hashes"]
    return {
        "status": "passed" if all(checks.values()) else "failed",
        "checks": checks,
        "called_tools": sorted(called),
        "run_ids": [run["run_id"] for run in runs],
    }


def discover_host(case_dir, host_info, workspace, env):
    if host_info["host"] == "codex":
        asyncio.run(codex_discovery(case_dir, host_info, workspace, env))
    else:
        run_process(
            [host_info["binary"], "mcp", "list", "--json"],
            cwd=workspace,
            env=env,
            stdout_path=case_dir / "mcp-list.json",
            stderr_path=case_dir / "mcp-list-stderr.log",
            timeout=60,
        )


def run_case(args, *, build=build_invocation, parse=parse_transcript, discover=discover_host):
    spec = load_json(args.spec)
    case_dir = Path(args.evidence_root).resolve() / args.host / f"{args.case}-{args.run_index}"
    if case_dir.exists():
        raise SystemExit(f"case directory already exists: {case_dir}")
    case_dir.mkdir(parents=True)
    if args.case == "positive":
        prompt = POSITIVE_PROMPT
    elif args.case == "discovery":
        prompt = DISCOVERY_PROMPT
    elif args.case == "unsupported":
        prompt = UNSUPPORTED_PROMPT
    elif args.case == "missing-prereq":
        prompt = POSITIVE_PROMPT
    elif args.case == "incomplete":
        if not args.source_run:
            raise SystemExit("--source-run is required for incomplete cases")
        source = Path(args.source_run)
        run_id = source.name
        source_hashes = tree_hashes(source)
        target_root = case_dir / "incomplete-runs"
        shutil.copytree(source, target_root / run_id)
        (target_root / run_id / "manifest.json").unlink()
        write_json(case_dir / "source-hashes-before.json", source_hashes)
        write_json(case_dir / "incomplete-fixture.json", {
            "run_id": run_id, "hashes": tree_hashes(target_root / run_id),
        })
        prompt = INCOMPLETE_PROMPT.format(run_id=run_id)
    else:
        raise SystemExit(f"unknown case {args.case}")
    (case_dir / "prompt.txt").write_text(prompt + "\n", encoding="utf-8")
    command, env, workspace, run_root, host_info = build(
        spec, args.host, args.case, case_dir, prompt
    )
    write_json(case_dir / "host.json", host_info)
    if args.case == "discovery":
        discover(case_dir, host_info, workspace, env)
    try:
        exit_code = run_process(
            command,
            cwd=workspace,
            env=env,
            stdout_path=case_dir / "events.jsonl",
            stderr_path=case_dir / "stderr.log",
            timeout=args.timeout,
        )
    except subprocess.TimeoutExpired:
        exit_code = 124
    (case_dir / "exit.txt").write_text(f"{exit_code}\n", encoding="utf-8")
    transcript = parse(args.host, case_dir / "events.jsonl")
    write_json(case_dir / "transcript-summary.json", transcript)
    if exit_code != 0 or not transcript["completed"]:
        verification = {"status": "failed", "host_error": "Host did not finish a successful response"}
    else:
        try:
            if args.case == "positive":
                verification = verify_positive(case_dir, run_root, transcript)
            elif args.case == "discovery":
                verification = verify_discovery(case_dir, transcript)
            else:
                verification = verify_failure(case_dir, args.case, run_root, transcript)
        except (AssertionError, OSError, KeyError, TypeError, ValueError, subprocess.TimeoutExpired) as error:
            verification = {"status": "failed", "error": f"{type(error).__name__}: {error}"}
    verification["host"] = args.host
    verification["case"] = args.case
    verification["run_index"] = args.run_index
    verification["host_exit_code"] = exit_code
    for key in ("source_commit", "skill_sha256", "wheel_sha256", "harness_sha256", "mcp_only"):
        verification[key] = host_info[key]
    verification["host_version"] = host_info["version"]
    verification["model"] = host_info["model"]
    verification["transport"] = host_info["transport"]
    verification["generated_at"] = utc_now()
    if args.case == "incomplete":
        source = Path(args.source_run)
        after = tree_hashes(source)
        write_json(case_dir / "source-hashes-after.json", after)
        verification["source_run_unchanged"] = after == source_hashes
        if not verification["source_run_unchanged"]:
            verification["status"] = "failed"
    write_json(case_dir / "verification.json", verification)
    print(json.dumps({"case_dir": str(case_dir), "status": verification["status"]}, indent=2))
    return 0 if verification["status"] == "passed" and exit_code == 0 else 1


def summarize(args, *, title="CA-06 host acceptance"):
    root = Path(args.evidence_root).resolve()
    cases = []
    for verification_path in sorted(root.glob("*/*/verification.json")):
        case_dir = verification_path.parent
        data = load_json(verification_path)
        host_info = load_json(case_dir / "host.json") if (case_dir / "host.json").is_file() else {}
        cases.append({
            "host": data.get("host"),
            "case": data.get("case"),
            "run_index": data.get("run_index"),
            "status": data.get("status"),
            "run_id": data.get("run_id"),
            "host_version": host_info.get("version"),
            "model": host_info.get("model"),
            "source_commit": host_info.get("source_commit"),
            "measurements": data.get("measurements"),
            "provenance": data.get("provenance"),
            "state": data.get("state"),
            "replay": data.get("replay"),
            "case_dir": str(case_dir.relative_to(root)),
        })
    summary = {"generated_at": utc_now(), "cases": cases}
    write_json(root / "summary.json", summary)
    rows = []
    for case in cases:
        cells = [
            html.escape(str(case[key] or ""))
            for key in ("host", "case", "run_index", "status", "run_id")
        ]
        evidence = html.escape(case["case_dir"], quote=True)
        links = [
            f"<a href='{evidence}/verification.json'>Verification</a>",
            f"<a href='{evidence}/transcript-summary.json'>Transcript</a>",
        ]
        if case["run_id"]:
            links.append(f"<a href='{evidence}/simulations/{cells[-1]}/result.json'>Original result</a>")
        if case["replay"] and case["replay"].get("replay_run_id"):
            replay_id = html.escape(case["replay"]["replay_run_id"], quote=True)
            links.append(f"<a href='{evidence}/simulations/{replay_id}/result.json'>Replay result</a>")
        cells.append(" · ".join(links))
        rows.append("<tr>" + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>")
    document = (
        f"<!doctype html><meta charset='utf-8'><title>{html.escape(title)}</title>"
        "<style>body{font:16px/1.5 system-ui;margin:2rem;max-width:80rem}"
        "table{border-collapse:collapse;width:100%}td,th{padding:.5rem;border-bottom:1px solid #ccc;text-align:left}"
        f"</style><h1>{html.escape(title)}</h1>"
        f"<p>Generated {summary['generated_at']}</p>"
        "<table><tr><th>Host</th><th>Case</th><th>Attempt</th><th>Status</th><th>Run ID</th><th>Evidence</th></tr>"
        + "".join(rows)
        + "</table>"
    )
    (root / "index.html").write_text(document, encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


def main(argv=None, *, hosts=("codex", "pi"), runner=run_case, report=summarize):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run-case", help="Run one fresh host case")
    run.add_argument("--host", required=True, choices=hosts)
    run.add_argument(
        "--case",
        required=True,
        choices=("positive", "discovery", "missing-prereq", "incomplete", "unsupported"),
    )
    run.add_argument("--run-index", type=int, default=1)
    run.add_argument("--spec", required=True)
    run.add_argument("--evidence-root", required=True)
    run.add_argument("--source-run", help="Real run directory to copy for incomplete cases")
    run.add_argument("--timeout", type=int, default=900)
    run.set_defaults(func=runner)

    summary = sub.add_parser("summarize", help="Summarize an evidence root")
    summary.add_argument("--evidence-root", required=True)
    summary.set_defaults(func=report)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
