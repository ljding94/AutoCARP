#!/usr/bin/env python3
"""Tiny stdio MCP stand-in used to self-test the CA-05 acceptance harness.

This is a test fixture, not an AutoCARP component. It speaks newline-delimited
JSON-RPC 2.0 over stdin/stdout and exposes the six shared CA-05 tool names with
canned responses. Diagnostics go to stderr only.
"""

import json
import sys

TOOLS = [
    {"name": "list_recipes", "description": "List supported recipes", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "check_environment", "description": "Check simulator prerequisites", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "plan_recipe", "description": "Resolve a recipe", "inputSchema": {"type": "object", "properties": {"recipe_id": {"type": "string"}, "run_id": {"type": "string"}}}},
    {"name": "run_recipe", "description": "Run a recipe", "inputSchema": {"type": "object", "properties": {"recipe_id": {"type": "string"}, "run_id": {"type": "string"}}}},
    {"name": "get_run_status", "description": "Inspect a run", "inputSchema": {"type": "object", "properties": {"run_id": {"type": "string"}}, "required": ["run_id"]}},
    {"name": "get_run_result", "description": "Read a result", "inputSchema": {"type": "object", "properties": {"run_id": {"type": "string"}}, "required": ["run_id"]}},
]

MEASUREMENTS = {
    "default": {
        "Vm": {"value": -86.92686462402344, "unit": "mV", "source": "default/tissue/vm.igb", "frame": 0, "nodes": 2601, "uniform": True},
        "Cai": {"value": 0.30000001192092896, "unit": "uM", "source": "default/tissue/Cai.igb", "frame": 0, "nodes": 2601, "uniform": True},
    },
    "sv_init": {
        "Vm": {"value": -85.71029663085938, "unit": "mV", "source": "sv_init/tissue/vm.igb", "frame": 0, "nodes": 2601, "uniform": True},
        "Cai": {"value": 0.17203299701213837, "unit": "uM", "source": "sv_init/tissue/Cai.igb", "frame": 0, "nodes": 2601, "uniform": True},
    },
}


def result_for(run_id):
    return {
        "schema_version": 1,
        "kind": "autocarp.analysis.result",
        "run_id": run_id,
        "recipe_id": "cell-to-tissue",
        "manifest": {"path": "manifest.json", "sha256": "0" * 64},
        "execution_status": "succeeded",
        "verification_status": "passed",
        "verification": {
            "summary": "Fake verified result for harness self-test.",
            "counts": {"passed": 48, "failed": 0, "warnings": 0, "total": 48},
        },
        "variants": {
            name: {"status": "verified", "measurements": measurements, "state": None}
            for name, measurements in MEASUREMENTS.items()
        },
        "checks": [],
        "replay": {"command": f"autocarp replay --runs-dir /tmp/fake-runs -- {run_id}"},
    }


def tool_result(payload, *, is_error=False):
    return {
        "content": [{"type": "text", "text": json.dumps(payload)}],
        "structuredContent": payload,
        "isError": is_error,
    }


def call_tool(name, arguments):
    if name == "list_recipes":
        return tool_result({"recipes": [{
            "recipe_id": "cell-to-tissue",
            "model": "DrouhardRoberge",
            "variants": ["default", "sv_init"],
        }]})
    if name == "check_environment":
        return tool_result({
            "python": sys.executable,
            "dependencies_detected": True,
            "checks": {"openCARP": "/fake/openCARP", "bench": "/fake/bench", "carputils": "/fake/carputils"},
        })
    if name == "plan_recipe":
        recipe_id = arguments.get("recipe_id", "cell-to-tissue")
        if recipe_id != "cell-to-tissue":
            return tool_result(
                {"error": f"Unsupported recipe_id {recipe_id!r}; supported: cell-to-tissue"},
                is_error=True,
            )
        run_id = arguments.get("run_id") or "fake-plan"
        return tool_result({
            "run_id": run_id,
            "recipe_id": recipe_id,
            "plan": {"run_id": run_id, "recipe_id": recipe_id, "variants": {}},
        })
    if name == "run_recipe":
        recipe_id = arguments.get("recipe_id", "cell-to-tissue")
        if recipe_id != "cell-to-tissue":
            return tool_result(
                {"error": f"Unsupported recipe_id {recipe_id!r}; supported: cell-to-tissue"},
                is_error=True,
            )
        run_id = arguments.get("run_id") or "fake-run"
        return tool_result({
            "run_id": run_id,
            "execution_status": "succeeded",
            "manifest_path": f"/tmp/fake-runs/{run_id}/manifest.json",
            "result_path": f"/tmp/fake-runs/{run_id}/result.json",
            "verification_status": "passed",
            "replay_command": f"autocarp replay --runs-dir /tmp/fake-runs -- {run_id}",
            "result": result_for(run_id),
        })
    if name == "get_run_status":
        run_id = arguments.get("run_id")
        if not run_id or run_id == "missing":
            return tool_result({"error": f"No manifest for run {run_id!r}"}, is_error=True)
        return tool_result({
            "run_id": run_id,
            "execution_status": "succeeded",
            "variants": {
                "default": {"stages": [{"name": "mesh", "status": "succeeded"}]},
                "sv_init": {"stages": [{"name": "cell", "status": "succeeded"}]},
            },
        })
    if name == "get_run_result":
        run_id = arguments.get("run_id")
        if not run_id or run_id == "missing":
            return tool_result({"error": f"No manifest for run {run_id!r}"}, is_error=True)
        return tool_result(result_for(run_id))
    return tool_result({"error": f"Unknown tool: {name}"}, is_error=True)


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            print("fake server: invalid JSON on stdin", file=sys.stderr, flush=True)
            continue
        method = message.get("method")
        request_id = message.get("id")
        if method == "initialize":
            params = message.get("params") or {}
            response = {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "protocolVersion": params.get("protocolVersion", "2025-06-18"),
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "ca05-fake", "version": "1.0"},
                },
            }
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            response = {"jsonrpc": "2.0", "id": request_id, "result": {"tools": TOOLS}}
        elif method == "tools/call":
            params = message.get("params") or {}
            response = {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": call_tool(params.get("name"), params.get("arguments") or {}),
            }
        elif request_id is not None:
            response = {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
        else:
            continue
        sys.stdout.write(json.dumps(response) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
