"""Real stdio MCP smoke test against the pinned openCARP environment.

Skipped unless AUTOCARP_INTEGRATION=1 and the pinned simulator environment is
configured. Set AUTOCARP_MCP_EVIDENCE_DIR to retain logs and tool outputs.
"""

import asyncio
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPO_ROOT = Path(__file__).resolve().parents[1]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


async def call_tool(session, name, arguments):
    result = await session.call_tool(name, arguments)
    if result.isError:
        raise AssertionError(f"{name} failed: {result.content}")
    if result.structuredContent is None:
        raise AssertionError(f"{name} returned no structured content: {result.content}")
    return result.structuredContent


@unittest.skipUnless(
    os.environ.get("AUTOCARP_INTEGRATION") == "1",
    "set AUTOCARP_INTEGRATION=1 to run the real stdio MCP smoke test",
)
class StdioMcpTests(unittest.TestCase):
    def test_real_stdio_run_and_cli_replay(self):
        required = [
            "AUTOCARP_OPENCARP_ROOT",
            "AUTOCARP_CARPUTILS_PYTHON",
            "AUTOCARP_CARPUTILS_SETTINGS",
        ]
        missing = [name for name in required if not os.environ.get(name)]
        if missing:
            self.skipTest(f"missing pinned environment: {', '.join(missing)}")

        evidence_env = os.environ.get("AUTOCARP_MCP_EVIDENCE_DIR")
        temporary = None
        if evidence_env:
            evidence = Path(evidence_env)
            evidence.mkdir(parents=True, exist_ok=True)
        else:
            temporary = tempfile.TemporaryDirectory()
            evidence = Path(temporary.name)

        runs_dir = Path(os.environ.get("AUTOCARP_RUNS_DIR", "runs"))
        run_id = os.environ.get("AUTOCARP_MCP_RUN_ID", f"ca-05-stdio-{os.getpid()}")
        replay_id = f"{run_id}-replay"
        server_env = {
            **os.environ,
            "AUTOCARP_RUNS_DIR": str(runs_dir),
            "AUTOCARP_OPENCARP_ROOT": os.environ["AUTOCARP_OPENCARP_ROOT"],
            "AUTOCARP_CARPUTILS_PYTHON": os.environ["AUTOCARP_CARPUTILS_PYTHON"],
            "AUTOCARP_CARPUTILS_SETTINGS": os.environ["AUTOCARP_CARPUTILS_SETTINGS"],
        }
        server_params = StdioServerParameters(
            command="uv",
            args=["run", "--locked", "autocarp-mcp"],
            env=server_env,
            cwd=REPO_ROOT,
        )
        commands = [
            "uv run --locked autocarp-mcp  # stdio server",
            f"uv run --locked autocarp replay --runs-dir {shlex.quote(str(runs_dir))} --run-id {replay_id} -- {run_id}",
            f"uv run --locked autocarp analyze {shlex.quote(str(runs_dir / replay_id))}",
        ]
        (evidence / "commands.txt").write_text("\n".join(commands) + "\n", encoding="utf-8")

        outputs = {}
        with (evidence / "stdio-server.log").open("w", encoding="utf-8") as errlog:
            async def exercise():
                async with stdio_client(server_params, errlog=errlog) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        tools = await session.list_tools()
                        outputs["tools"] = [tool.name for tool in tools.tools]
                        outputs["list_recipes"] = await call_tool(session, "list_recipes", {})
                        outputs["check_environment"] = await call_tool(
                            session, "check_environment", {"params": {}}
                        )
                        outputs["plan_recipe"] = await call_tool(
                            session,
                            "plan_recipe",
                            {"params": {"run_id": run_id}},
                        )
                        outputs["run_recipe"] = await call_tool(
                            session,
                            "run_recipe",
                            {"params": {"run_id": run_id}},
                        )
                        outputs["get_run_status"] = await call_tool(
                            session,
                            "get_run_status",
                            {"params": {"run_id": run_id}},
                        )
                        outputs["get_run_result"] = await call_tool(
                            session,
                            "get_run_result",
                            {"params": {"run_id": run_id}},
                        )
                        return outputs

            outputs = asyncio.run(exercise())

        (evidence / "tool-outputs.json").write_text(
            json.dumps(outputs, indent=2) + "\n", encoding="utf-8"
        )

        self.assertEqual(set(outputs["tools"]), {
            "list_recipes",
            "check_environment",
            "plan_recipe",
            "run_recipe",
            "get_run_status",
            "get_run_result",
            "list_studies",
            "run_study",
            "replay_study",
            "analyze_output",
            "create_report",
            "check_report",
            "manage_workflow",
            "complete_study",
            "complete_workflow",
            "analyze_recording",
            "deliver_workflow",
        })
        self.assertTrue(outputs["list_recipes"]["ok"])
        self.assertTrue(outputs["check_environment"]["ready"])
        self.assertTrue(outputs["plan_recipe"]["ok"])

        run = outputs["run_recipe"]
        self.assertTrue(run["ok"])
        self.assertEqual(run["execution_status"], "succeeded")
        self.assertEqual(run["verification_status"], "passed")
        self.assertTrue(Path(run["manifest_path"]).is_file())
        self.assertTrue(Path(run["result_path"]).is_file())
        self.assertEqual(run["variants"]["default"]["measurements"]["Vm"]["unit"], "mV")
        self.assertEqual(run["variants"]["default"]["measurements"]["Cai"]["unit"], "uM")
        self.assertEqual(
            run["variants"]["sv_init"]["state"]["load_evidence"]["file"],
            "INIT.sv",
        )
        self.assertEqual(outputs["get_run_status"]["execution_status"], "succeeded")
        self.assertEqual(outputs["get_run_result"]["verification_status"], "passed")
        self.assertFalse(outputs["get_run_result"]["generated_result"])

        original = runs_dir / run_id
        original_hashes = {
            str(path.relative_to(original)): sha256(path)
            for path in original.rglob("*")
            if path.is_file()
        }

        replay_command = [
            "uv", "run", "--locked", "autocarp", "replay",
            "--runs-dir", str(runs_dir),
            "--run-id", replay_id,
            "--", run_id,
        ]
        replay_result = subprocess.run(
            replay_command,
            cwd=REPO_ROOT,
            env=server_env,
            capture_output=True,
            text=True,
            timeout=300,
        )
        self.assertEqual(replay_result.returncode, 0, replay_result.stderr)
        analyze_result = subprocess.run(
            ["uv", "run", "--locked", "autocarp", "analyze", str(runs_dir / replay_id)],
            cwd=REPO_ROOT,
            env=server_env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(analyze_result.returncode, 0, analyze_result.stderr)

        for relative, digest in original_hashes.items():
            self.assertEqual(sha256(original / relative), digest, relative)

        replay_result_json = json.loads(
            (runs_dir / replay_id / "result.json").read_text(encoding="utf-8")
        )
        replay_manifest = json.loads(
            (runs_dir / replay_id / "manifest.json").read_text(encoding="utf-8")
        )
        self.assertEqual(replay_result_json["verification_status"], "passed")
        self.assertEqual(replay_result_json["run_id"], replay_id)
        self.assertEqual(replay_manifest["replay_of"], run_id)
        outputs["cli_replay"] = {
            "command": shlex.join(replay_command),
            "stdout": replay_result.stdout,
            "stderr": replay_result.stderr,
            "result": replay_result_json,
        }
        (evidence / "tool-outputs.json").write_text(
            json.dumps(outputs, indent=2) + "\n", encoding="utf-8"
        )
        print(f"CA-05 stdio evidence: {evidence}")
        print(f"Run: {original}")
        print(f"Replay: {runs_dir / replay_id}")
        if temporary is not None:
            temporary.cleanup()


if __name__ == "__main__":
    unittest.main()
