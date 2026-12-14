"""Hermes Agent v1.0.2 driver for the shared AutoCARP host acceptance cases.

Hermes writes ``hermes chat --format stream-json`` events. MCP tool results
are wrapped as ``{"result": "<json>"}`` and capped at 5000 characters, so a
successful session can still contain truncated tool output. The parser keeps
only complete top-level fields from such a result and marks it truncated; the
shared verifier's independent run-artifact checks remain authoritative.
"""

import functools
import json
import os
from pathlib import Path
import re
import shutil

from evaluation.ca06 import host_acceptance as shared

TOOL_PREFIX = "mcp__autocarp__"
RESULT_PREFIX = '{"result": "'
TOOL_OUTPUT_CAP = 5000


def build_invocation(spec, host, case, case_dir, prompt):
    settings = spec["hermes"]
    model = settings.get("model", "ergo")
    binary = settings.get("binary", "hermes")
    mcp, run_root = shared.mcp_for_case(spec, case, case_dir)
    mcp_only = case in {"missing-prereq", "incomplete"}
    workspace = shared.prepare_workspace(case_dir, spec["skill_source"], mcp_only)
    cli = Path(mcp["command"]).parent / "autocarp"
    if not cli.is_absolute() or not os.access(cli, os.X_OK):
        raise ValueError("Configure the installed autocarp-mcp and autocarp executables")
    mcp["cwd"] = str(workspace)

    # Hermes reads skills and config from HERMES_HOME, not the workspace.
    hermes_home = case_dir / "hermes-home"
    skills = hermes_home / "skills"
    skills.mkdir(parents=True)
    (hermes_home / ".no-bundled-skills").write_text(
        "CA-07 isolated profile: only the case skill is installed.\n", encoding="utf-8"
    )
    skill = skills / "autocarp-researcher"
    shutil.copytree(Path(spec["skill_source"]) / "skills" / "autocarp-researcher", skill)

    if mcp_only:
        guidance = (
            "Use only the connected AutoCARP MCP server's evidence for this request. "
            "If check_environment reports ready=false, report the configuration issue and stop. "
            "For a named run, call get_run_result and report its verification status. "
            "When the manifest is missing, report that run as incomplete.\n"
        )
    else:
        guidance = (
            "Use the preloaded autocarp-researcher skill and connected AutoCARP MCP server. "
            "Use this session's configured run directory as the source of evidence.\n"
        )
    (workspace / "AGENTS.md").write_text(guidance, encoding="utf-8")

    config = {
        "model": {
            "default": model,
            "provider": "custom",
            "base_url": settings["base_url"],
            "api_mode": settings.get("api_mode", "codex_responses"),
            "api_key": settings.get("api_key", "local-ergo"),
        },
        "mcp_servers": {
            "autocarp": {
                "command": mcp["command"],
                "args": mcp["args"],
                "cwd": mcp["cwd"],
                "env": mcp["env"],
            },
        },
        "agent": {
            "max_turns": settings.get("max_turns", 12),
            "run_budget_seconds": settings.get("run_budget_seconds", 600),
        },
        "approvals": {"single_query_mode": "deny"},
    }
    config_path = hermes_home / "config.yaml"
    shared.write_json(config_path, config)

    # A case profile must not inherit the user's Hermes config, profile, or
    # session state. The explicit local provider prevents paid fallbacks.
    env = {key: value for key, value in os.environ.items() if not key.startswith("HERMES_")}
    env["HERMES_HOME"] = str(hermes_home)
    env["PATH"] = str(cli.parent) + os.pathsep + env.get("PATH", "")
    command = [
        binary, "chat",
        "--format", "stream-json",
        "-q", prompt,
        "-t", "skills,mcp-autocarp",
        "-s", "autocarp-researcher",
        "-m", model,
        "--provider", "custom",
        "--reasoning", settings.get("reasoning", "low"),
    ]
    info = {
        "host": host,
        "version": shared.host_version([binary, "--version"]),
        "model": model,
        "transport": "stdio",
        "binary": binary,
        "source_commit": spec["source_commit"],
        "wheel_sha256": shared.sha256_file(spec["wheel"]),
        "harness_sha256": shared.sha256_file(shared.__file__),
        "adapter_sha256": shared.sha256_file(__file__),
        "skill_sha256": shared.sha256_file(skill / "SKILL.md"),
        "provider_config_sha256": shared.sha256_file(config_path),
        "cli": str(cli),
        "mcp_only": mcp_only,
        "mcp_server": mcp,
        "run_root": str(run_root),
        "hermes_home": str(hermes_home),
    }
    return command, env, workspace, run_root, info


def _decode_string_prefix(text):
    """Decode a JSON string body that may stop in the middle of an escape."""
    escapes = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}
    chars = []
    index = 0
    while index < len(text):
        char = text[index]
        if char == '"':
            break
        if char != "\\":
            chars.append(char)
            index += 1
            continue
        if index + 1 >= len(text):
            break
        escape = text[index + 1]
        if escape in escapes:
            chars.append(escapes[escape])
            index += 2
            continue
        if escape != "u" or index + 6 > len(text):
            break
        try:
            chars.append(chr(int(text[index + 2:index + 6], 16)))
        except ValueError:
            break
        index += 6
    return "".join(chars)


def _complete_top_level(text):
    """Return complete top-level object members from possibly truncated JSON."""
    decoder = json.JSONDecoder()
    members = {}
    index = 0
    length = len(text)
    while index < length and text[index].isspace():
        index += 1
    if index >= length or text[index] != "{":
        return members
    index += 1
    while True:
        while index < length and (text[index].isspace() or text[index] == ","):
            index += 1
        if index >= length or text[index] == "}":
            return members
        try:
            key, index = decoder.raw_decode(text, index)
        except ValueError:
            return members
        if not isinstance(key, str):
            return members
        while index < length and text[index].isspace():
            index += 1
        if index >= length or text[index] != ":":
            return members
        index += 1
        while index < length and text[index].isspace():
            index += 1
        try:
            value, index = decoder.raw_decode(text, index)
        except ValueError:
            return members
        members[key] = value


def _tool_payload(output):
    """Return (payload, truncated) for a Hermes MCP tool_result output."""
    if not isinstance(output, str):
        return None, False
    try:
        outer = json.loads(output)
    except ValueError:
        outer = None
    if isinstance(outer, dict):
        inner = outer.get("result")
        if isinstance(inner, dict):
            return inner, False
        if isinstance(inner, str):
            try:
                payload = json.loads(inner)
            except ValueError:
                return _complete_top_level(inner), True
            return (payload, False) if isinstance(payload, dict) else (None, False)
        return outer, False

    text = output[:-3] if output.endswith("...") else output
    if text.startswith(RESULT_PREFIX):
        inner = _decode_string_prefix(text[len(RESULT_PREFIX):])
        return _complete_top_level(inner), True
    if text.startswith("{"):
        return _complete_top_level(text), True
    return None, True


def _bridge_requests(value):
    if not isinstance(value, dict):
        return []
    calls = value.get("calls")
    if isinstance(calls, str):
        try:
            calls = json.loads(calls)
        except ValueError:
            return []
    if not isinstance(calls, list):
        return []
    return [
        (entry["name"], entry.get("arguments"))
        for entry in calls
        if isinstance(entry, dict) and isinstance(entry.get("name"), str)
    ]


def parse_transcript(host, path):
    calls = []
    by_id = {}
    bridges = {}
    messages = []
    result_event = None
    count = 0
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        count += 1
        event_type = event.get("type")
        name = event.get("name", "")
        call_id = event.get("tool_call_id")
        if event_type == "tool_use":
            if name.startswith(TOOL_PREFIX):
                call = {
                    "tool": name.removeprefix(TOOL_PREFIX),
                    "arguments": event.get("input"),
                    "result": None,
                    "error": None,
                }
                calls.append(call)
                if call_id:
                    by_id[call_id] = call
            elif name == "tool_call":
                requests = _bridge_requests(event.get("input"))
                if call_id:
                    bridges[call_id] = requests
                for request_name, arguments in requests:
                    if request_name.startswith(TOOL_PREFIX):
                        call = {
                            "tool": request_name.removeprefix(TOOL_PREFIX),
                            "arguments": arguments,
                            "result": None,
                            "error": None,
                        }
                        calls.append(call)
                        if call_id:
                            by_id[call_id] = call
        elif event_type == "tool_result":
            call = by_id.get(call_id)
            if call is None and name == "tool_call":
                for request_name, arguments in bridges.get(call_id, []):
                    if request_name.startswith(TOOL_PREFIX):
                        call = {
                            "tool": request_name.removeprefix(TOOL_PREFIX),
                            "arguments": arguments,
                            "result": None,
                            "error": None,
                        }
                        calls.append(call)
                        break
            if call is None and name.startswith(TOOL_PREFIX):
                call = {
                    "tool": name.removeprefix(TOOL_PREFIX),
                    "arguments": None,
                    "result": None,
                    "error": None,
                }
                calls.append(call)
            if call is None:
                continue
            payload, truncated = _tool_payload(event.get("output"))
            output = event.get("output")
            result = {
                "content": [{
                    "text": json.dumps(payload) if payload is not None else str(output or ""),
                }],
            }
            if truncated:
                result["truncated"] = True
            call["result"] = result
            call["error"] = "tool reported an error" if event.get("is_error") else None
        elif event_type == "text":
            messages.append(event.get("text", ""))
        elif event_type == "result":
            result_event = event

    streamed = "".join(messages)
    result_text = result_event.get("text") if isinstance(result_event, dict) else None
    if result_text is None or len(streamed) > len(result_text):
        final_message = streamed
    else:
        final_message = result_text
    return {
        "host": host,
        "event_count": count,
        "completed": bool(result_event) and result_event.get("exit_code") == 0,
        "final_message": final_message,
        "tool_calls": calls,
        "commands": [],
        "session_id": result_event.get("session_id") if isinstance(result_event, dict) else None,
        "result_exit_code": result_event.get("exit_code") if isinstance(result_event, dict) else None,
        "tool_results_truncated": any(
            (call.get("result") or {}).get("truncated") is True for call in calls
        ),
    }


def discover(case_dir, info, workspace, env):
    skills_log = case_dir / "skills.log"
    if shared.run_process(
        [info["binary"], "skills", "list"],
        cwd=workspace, env=env, stdout_path=skills_log,
        stderr_path=case_dir / "skills-stderr.log", timeout=60,
    ):
        raise RuntimeError("Hermes skill inventory failed")
    skills = skills_log.read_text(encoding="utf-8", errors="replace")
    if "autocarp-researcher" not in skills or "enabled" not in skills:
        raise RuntimeError("Hermes did not enable the autocarp-researcher skill")

    native = case_dir / "mcp-native.log"
    if shared.run_process(
        [info["binary"], "mcp", "test", "autocarp"],
        cwd=workspace, env=env, stdout_path=native,
        stderr_path=case_dir / "mcp-native-stderr.log", timeout=90,
    ):
        raise RuntimeError("Hermes native MCP inventory failed")
    logs = native.read_text(encoding="utf-8", errors="replace")
    logs += (case_dir / "mcp-native-stderr.log").read_text(encoding="utf-8", errors="replace")
    host_count = re.search(r"Tools discovered:\s*(\d+)", logs)

    output = case_dir / "mcp-server-tools.json"
    # Query the same installed stdio server for the names associated with the
    # count that Hermes reports while connecting.
    probe = """
import asyncio, json, sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    server = StdioServerParameters(command=sys.argv[1], args=sys.argv[2:])
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            print(json.dumps([tool.name for tool in (await session.list_tools()).tools]))

asyncio.run(main())
"""
    mcp = info["mcp_server"]
    if shared.run_process(
        [str(Path(info["cli"]).with_name("python")), "-c", probe, mcp["command"], *mcp["args"]],
        cwd=workspace, env={**env, **mcp["env"]}, stdout_path=output,
        stderr_path=case_dir / "mcp-server-tools-stderr.log", timeout=30,
    ):
        raise RuntimeError("AutoCARP stdio tool list failed")
    names = shared.load_json(output)
    connected = bool(host_count and int(host_count[1]) == len(names))
    shared.write_json(case_dir / "mcp-list.json", {"servers": [{
        "name": "autocarp",
        "state": "connected" if connected else "unverified",
        "tools": names,
    }]})


if __name__ == "__main__":
    raise SystemExit(shared.main(
        hosts=("hermes",),
        runner=functools.partial(shared.run_case, build=build_invocation, parse=parse_transcript, discover=discover),
        report=functools.partial(shared.summarize, title="CA-07 Hermes host acceptance"),
    ))
