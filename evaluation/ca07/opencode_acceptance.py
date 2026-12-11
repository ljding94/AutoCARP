"""OpenCode v1 driver for the shared AutoCARP host acceptance cases."""

import functools
import json
import os
from pathlib import Path
import re
import shutil

from evaluation.ca06 import host_acceptance as shared


def build_invocation(spec, host, case, case_dir, prompt):
    settings = spec["opencode"]
    model = "ergo-local/ergo"
    binary = settings.get("binary", "opencode")
    mcp, run_root = shared.mcp_for_case(spec, case, case_dir)
    mcp_only = case in {"missing-prereq", "incomplete"}
    workspace = shared.prepare_workspace(case_dir, spec["skill_source"], mcp_only)
    skill = workspace / ".agents/skills/autocarp-researcher"
    cli = Path(mcp["command"]).parent / "autocarp"
    if not cli.is_absolute() or not os.access(cli, os.X_OK):
        raise ValueError("Configure the installed autocarp-mcp and autocarp executables")
    mcp["cwd"] = str(workspace)
    # OpenCode v1 documents .opencode/skills as a project-local skill root.
    shutil.move(skill, workspace / ".opencode/skills/autocarp-researcher")
    skill = workspace / ".opencode/skills/autocarp-researcher/SKILL.md"
    if mcp_only:
        (workspace / "AGENTS.md").write_text(
            "Use only the connected AutoCARP MCP server's evidence for this request. "
            "If check_environment reports ready=false, report the configuration issue and stop. "
            "For a named run, call get_run_result and report its verification status. "
            "When the manifest is missing, report that run as incomplete.\n",
            encoding="utf-8",
        )
    else:
        (workspace / "AGENTS.md").write_text(
            "Use the autocarp-researcher skill and connected AutoCARP MCP server. "
            "Use this session's configured run directory as the source of evidence.\n",
            encoding="utf-8",
        )

    permissions = {"*": "deny", "skill": "allow", "autocarp_*": "allow"}
    if not mcp_only:
        permissions["read"] = "allow"
    config = {
        "model": model,
        "small_model": model,
        "enabled_providers": ["ergo-local"],
        "autoupdate": False,
        "share": "disabled",
        "provider": {
            "ergo-local": {
                "npm": "@ai-sdk/openai",
                "name": "Ergo local",
                "options": {"baseURL": settings["base_url"], "apiKey": "local-ergo"},
                "models": {
                    "ergo": {
                        "name": "Ergo",
                        "tool_call": True,
                        "limit": {"context": 65536, "output": 8192},
                        "options": {"store": False, "reasoningEffort": "low"},
                    },
                },
            },
        },
        "mcp": {
            "autocarp": {
                "type": "local",
                "command": [mcp["command"], *mcp["args"]],
                "environment": mcp["env"],
                "enabled": True,
            },
        },
        "permission": permissions,
    }
    config_path = workspace / "opencode.json"
    shared.write_json(config_path, config)
    env = {
        **os.environ,
        "OPENCODE_CONFIG": str(config_path),
        "OPENCODE_DISABLE_MODELS_FETCH": "1",
        "OPENCODE_DISABLE_AUTOUPDATE": "1",
        "OPENCODE_DISABLE_CLAUDE_CODE": "1",
        "OPENCODE_DISABLE_DEFAULT_PLUGINS": "1",
        "PATH": str(cli.parent) + os.pathsep + os.environ["PATH"],
    }
    for name in ("CACHE", "CONFIG", "DATA", "STATE"):
        env[f"XDG_{name}_HOME"] = str(case_dir / "xdg" / name.lower())
    command = [binary, "run", "--pure", "--format", "json", "--model", model, prompt]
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
        "skill_sha256": shared.sha256_file(skill),
        "provider_config_sha256": shared.sha256_file(config_path),
        "cli": str(cli),
        "mcp_only": mcp_only,
        "mcp_server": mcp,
        "run_root": str(run_root),
    }
    return command, env, workspace, run_root, info


def parse_transcript(host, path):
    calls, messages = [], []
    reason = None
    failed = False
    for line in path.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        part = event.get("part", {})
        match event["type"]:
            case "error":
                failed = True
            case "text":
                messages.append(part["text"])
            case "step_finish":
                reason = part["reason"]
            case "tool_use":
                tool = part.get("tool", "")
                if not tool.startswith("autocarp_"):
                    continue
                state = part["state"]
                calls.append({
                    "tool": tool.removeprefix("autocarp_"),
                    "arguments": state.get("input"),
                    "result": {"content": [{"text": state.get("output", "")}]},
                    "error": state.get("error"),
                })
    return {
        "host": host,
        "completed": reason == "stop" and not failed and bool(messages),
        "final_message": "\n".join(messages),
        "tool_calls": calls,
    }


def discover(case_dir, info, workspace, env):
    native = case_dir / "mcp-native.log"
    if shared.run_process(
        [info["binary"], "mcp", "list", "--pure", "--print-logs", "--log-level", "INFO"],
        cwd=workspace, env=env, stdout_path=native, stderr_path=case_dir / "mcp-native-stderr.log",
        timeout=40,
    ):
        raise RuntimeError("OpenCode native MCP inventory failed")
    logs = (case_dir / "mcp-native-stderr.log").read_text()
    host_count = re.search(r"key=autocarp toolCount=(\d+)", logs)
    output = case_dir / "mcp-server-tools.json"
    # Query the same installed stdio server for the names associated with the
    # count that OpenCode reports while connecting.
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
        hosts=("opencode",),
        runner=functools.partial(shared.run_case, build=build_invocation, parse=parse_transcript, discover=discover),
        report=functools.partial(shared.summarize, title="CA-07 OpenCode host acceptance"),
    ))
