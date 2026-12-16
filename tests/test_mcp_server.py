import asyncio
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from mcp.server.fastmcp.exceptions import ToolError

from autocarp.mcp_server import mcp
from autocarp.recipes.cell_to_tissue import PlanError

TOOL_NAMES = {
    "list_recipes",
    "check_environment",
    "plan_recipe",
    "run_recipe",
    "get_run_status",
    "get_run_result",
}


def call_tool(name, arguments):
    _content, structured = asyncio.run(mcp.call_tool(name, arguments))
    return structured


def synthetic_plan(run_id="planned-run"):
    variants = {}
    for name in ("default", "sv_init"):
        variants[name] = {
            "init_method": "sv_init" if name == "sv_init" else None,
            "working_directory": name,
            "stages": [{"name": "mesh", "cwd": name, "timeout_s": 1.0}],
            "artifacts": {},
        }
    return {
        "run_id": run_id,
        "recipe_id": "cell-to-tissue",
        "recipe": {
            "revision": "test-revision",
            "model": "DrouhardRoberge",
            "bcl_ms": 500,
            "npls": 10,
            "variants": ["default", "sv_init"],
        },
        "inputs": {"model": {"value": "DrouhardRoberge"}},
        "software": {
            "openCARP": {"release": "v20.0", "git_hash": "hash", "path": "/bin/openCARP"},
            "carputils": {
                "commit": "commit",
                "package_version": "0.0.0",
                "python": "/usr/bin/python3",
            },
        },
        "variants": variants,
    }


def synthetic_result(run_id, *, status="passed", execution="succeeded"):
    return {
        "schema_version": 1,
        "kind": "autocarp.analysis.result",
        "run_id": run_id,
        "recipe_id": "cell-to-tissue",
        "execution_status": execution,
        "verification_status": status,
        "verification": {
            "summary": f"verification {status}",
            "counts": {"passed": 1, "failed": 0, "warnings": 0, "total": 1},
        },
        "references": {
            "source": "test",
            "model": "DrouhardRoberge",
            "units": {"Vm": "mV", "Cai": "uM", "time": "ms"},
            "tolerances": {"vm_abs_mV": 0.001, "cai_abs_uM": 0.0001},
            "protocol": {"bcl_ms": 500, "pulses": 10, "duration_ms": 5000.0},
        },
        "variants": {
            "default": {
                "status": "verified",
                "measurements": {
                    "Vm": {
                        "value": -86.92686462402344,
                        "unit": "mV",
                        "source": "default/tissue/vm.igb",
                        "frame": 0,
                        "time": 0.0,
                        "time_unit": "ms",
                        "nodes": 2601,
                        "uniform": True,
                        "reference": {"value": -86.9269, "tolerance": 0.001},
                    },
                    "Cai": {
                        "value": 0.30000001192092896,
                        "unit": "uM",
                        "source": "default/tissue/Cai.igb",
                        "frame": 0,
                        "time": 0.0,
                        "time_unit": "ms",
                        "nodes": 2601,
                        "uniform": True,
                        "reference": {"value": 0.3, "tolerance": 0.0001},
                    },
                },
                "state": None,
            },
            "sv_init": {
                "status": "verified",
                "measurements": {},
                "state": {
                    "path": "sv_init/INIT.sv",
                    "sha256": "state-hash",
                    "model": "DrouhardRoberge",
                    "load_evidence": {
                        "log": "sv_init/stdout.log",
                        "line": "read_sv(): Initialization using file: INIT.sv",
                        "file": "INIT.sv",
                    },
                },
            },
        },
        "checks": [],
        "replay": {
            "command": f"autocarp replay --runs-dir /tmp/runs -- {run_id}",
            "prerequisites": {"openCARP": "hash"},
        },
    }


class McpToolTests(unittest.TestCase):
    def test_contract_tool_names_are_registered(self):
        tools = asyncio.run(mcp.list_tools())
        self.assertTrue(TOOL_NAMES <= {tool.name for tool in tools})
        self.assertTrue({"list_studies", "run_study", "replay_study", "analyze_output", "create_report"} <= {tool.name for tool in tools})

    def test_list_recipes_exposes_the_pinned_recipe(self):
        result = call_tool("list_recipes", {})
        self.assertTrue(result["ok"])
        recipe = result["recipes"][0]
        self.assertEqual(recipe["recipe_id"], "cell-to-tissue")
        self.assertEqual(recipe["model"], "DrouhardRoberge")
        self.assertEqual(
            [variant["id"] for variant in recipe["variants"]],
            ["default", "sv_init"],
        )

    def test_unsupported_recipe_is_actionable(self):
        result = call_tool("plan_recipe", {"params": {"recipe_id": "unknown"}})
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["type"], "PlanError")
        self.assertIn("cell-to-tissue", result["error"]["message"])

    def test_invalid_input_is_rejected_by_the_schema(self):
        with self.assertRaises(ToolError):
            call_tool("plan_recipe", {"params": {"bcl_ms": 0}})
        with self.assertRaises(ToolError):
            call_tool("get_run_status", {"params": {"run_id": ".."}})

    def test_plan_recipe_returns_resolved_inputs_without_a_run_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch.dict(os.environ, {"AUTOCARP_RUNS_DIR": temporary}):
                with patch("autocarp.mcp_server.build_plan", return_value=synthetic_plan("planned")):
                    result = call_tool("plan_recipe", {"params": {"run_id": "planned"}})
            self.assertTrue(result["ok"])
            self.assertEqual(result["run_id"], "planned")
            self.assertEqual(result["inputs"]["model"]["value"], "DrouhardRoberge")
            self.assertFalse((Path(temporary) / "planned").exists())

    def test_check_environment_reports_missing_prerequisites(self):
        with patch("autocarp.mcp_server.doctor", return_value={"openCARP": None, "bench": None, "carputils": None}):
            with patch(
                "autocarp.mcp_server.resolve_environment",
                side_effect=PlanError("openCARP is not on PATH"),
            ):
                result = call_tool("check_environment", {"params": {}})
        self.assertFalse(result["ok"])
        self.assertFalse(result["ready"])
        self.assertIn("openCARP is not on PATH", result["errors"])
        self.assertEqual(result["error"]["type"], "EnvironmentNotReady")

    def test_check_environment_reports_pinned_versions(self):
        environment = {
            "root": Path("/opt/opencarp"),
            "opencarp": Path("/opt/opencarp/bin/openCARP"),
            "bench": Path("/opt/opencarp/bin/bench"),
            "mesher": Path("/opt/opencarp/bin/mesher"),
            "carputils_python": Path("/opt/venv/bin/python"),
            "carputils_settings": Path("/opt/settings.yaml"),
            "example": Path("/opt/example/run.py"),
        }
        with patch("autocarp.mcp_server.doctor", return_value={"openCARP": "/opt/opencarp/bin/openCARP", "bench": "/opt/opencarp/bin/bench", "carputils": None}):
            with patch("autocarp.mcp_server.resolve_environment", return_value=environment):
                with patch("autocarp.mcp_server.build_plan", return_value=synthetic_plan()):
                    result = call_tool("check_environment", {"params": {}})
        self.assertTrue(result["ok"])
        self.assertTrue(result["ready"])
        self.assertEqual(result["versions"]["openCARP"]["git_hash"], "hash")

    def test_run_recipe_writes_manifest_and_result(self):
        with tempfile.TemporaryDirectory() as temporary:
            runs_dir = Path(temporary)

            def fake_execute(plan, runs):
                run_dir = Path(runs) / plan["run_id"]
                (run_dir / "default").mkdir(parents=True)
                (run_dir / "sv_init").mkdir(parents=True)
                manifest = {
                    "run_id": plan["run_id"],
                    "execution_status": "succeeded",
                    "variants": {},
                    "replay": {"command": "autocarp replay x", "prerequisites": {}},
                }
                (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
                return manifest

            result = synthetic_result("mcp-run")
            with patch.dict(os.environ, {"AUTOCARP_RUNS_DIR": temporary}):
                with patch("autocarp.mcp_server.build_plan", return_value=synthetic_plan("mcp-run")):
                    with patch("autocarp.mcp_server.execute_plan", side_effect=fake_execute):
                        with patch("autocarp.mcp_server.analyze_run", return_value=result):
                            output = call_tool("run_recipe", {"params": {"run_id": "mcp-run"}})

            self.assertTrue(output["ok"])
            self.assertEqual(output["execution_status"], "succeeded")
            self.assertEqual(output["verification_status"], "passed")
            self.assertTrue(output["generated_result"])
            self.assertTrue((runs_dir / "mcp-run" / "result.json").is_file())
            self.assertEqual(
                output["variants"]["default"]["measurements"]["Vm"]["unit"],
                "mV",
            )
            self.assertEqual(
                output["variants"]["default"]["measurements"]["Cai"]["unit"],
                "uM",
            )

    def test_failed_execution_is_actionable_and_writes_incomplete_result(self):
        with tempfile.TemporaryDirectory() as temporary:
            runs_dir = Path(temporary)

            def fake_execute(plan, runs):
                run_dir = Path(runs) / plan["run_id"]
                run_dir.mkdir(parents=True)
                manifest = {
                    "run_id": plan["run_id"],
                    "execution_status": "failed",
                    "failure": {"reason": "nonzero_exit", "stage": "cell"},
                    "variants": {},
                    "replay": {"command": "autocarp replay x", "prerequisites": {}},
                }
                (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
                return manifest

            result = synthetic_result("mcp-fail", status="incomplete", execution="failed")
            result["error"] = "run execution is failed; science requires a completed run"
            with patch.dict(os.environ, {"AUTOCARP_RUNS_DIR": temporary}):
                with patch("autocarp.mcp_server.build_plan", return_value=synthetic_plan("mcp-fail")):
                    with patch("autocarp.mcp_server.execute_plan", side_effect=fake_execute):
                        with patch("autocarp.mcp_server.analyze_run", return_value=result):
                            output = call_tool("run_recipe", {"params": {"run_id": "mcp-fail"}})

            self.assertFalse(output["ok"])
            self.assertEqual(output["execution_status"], "failed")
            self.assertEqual(output["verification_status"], "incomplete")
            self.assertEqual(output["failure"]["reason"], "nonzero_exit")
            self.assertEqual(output["error"]["type"], "RunFailed")
            self.assertTrue((runs_dir / "mcp-fail" / "result.json").is_file())

    def test_get_run_status_reads_manifest_and_artifacts(self):
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary) / "status-run"
            (run_dir / "sv_init").mkdir(parents=True)
            (run_dir / "sv_init" / "INIT.sv").write_text("state", encoding="utf-8")
            manifest = {
                "schema_version": 1,
                "recipe_id": "cell-to-tissue",
                "run_id": "status-run",
                "execution_status": "succeeded",
                "created_at": "now",
                "updated_at": "now",
                "variants": {
                    "default": {"init_method": None, "stages": [], "artifacts": {}},
                    "sv_init": {
                        "init_method": "sv_init",
                        "stages": [],
                        "artifacts": {"state": "sv_init/INIT.sv"},
                        "state_sha256": "abc",
                        "handoff": {"status": "verified"},
                    },
                },
            }
            (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with patch.dict(os.environ, {"AUTOCARP_RUNS_DIR": temporary}):
                output = call_tool("get_run_status", {"params": {"run_id": "status-run"}})
            self.assertTrue(output["ok"])
            self.assertEqual(output["execution_status"], "succeeded")
            self.assertTrue(output["variants"]["sv_init"]["artifacts"]["state"]["exists"])
            self.assertEqual(output["variants"]["sv_init"]["handoff"]["status"], "verified")

    def test_result_only_directory_is_incomplete_and_preserved(self):
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary) / "result-run"
            run_dir.mkdir()
            result = synthetic_result("result-run", status="passed")
            result_path = run_dir / "result.json"
            result_path.write_text(json.dumps(result), encoding="utf-8")
            original = result_path.read_bytes()
            with patch.dict(os.environ, {"AUTOCARP_RUNS_DIR": temporary}):
                output = call_tool("get_run_result", {"params": {"run_id": "result-run"}})
            self.assertFalse(output["ok"])
            self.assertEqual(output["run_id"], "result-run")
            self.assertEqual(output["execution_status"], "unknown")
            self.assertEqual(output["verification_status"], "incomplete")
            self.assertFalse(output["generated_result"])
            self.assertFalse(output["refreshed_result"])
            self.assertEqual(output["error"]["type"], "AnalysisIncomplete")
            self.assertIn("Manifest not found", output["error"]["message"])
            self.assertIn("not used or overwritten", output["error"]["message"])
            self.assertEqual(
                output["manifest_path"],
                str((run_dir / "manifest.json").resolve()),
            )
            self.assertEqual(
                output["result_path"],
                str(result_path.resolve()),
            )
            self.assertEqual(result_path.read_bytes(), original)

    def test_result_only_foreign_run_id_does_not_leak_identity_or_paths(self):
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary) / "requested-run"
            run_dir.mkdir()
            result_path = run_dir / "result.json"
            result_path.write_text(
                json.dumps(synthetic_result("other-run", status="passed")),
                encoding="utf-8",
            )
            original = result_path.read_bytes()
            with patch.dict(os.environ, {"AUTOCARP_RUNS_DIR": temporary}):
                output = call_tool(
                    "get_run_result", {"params": {"run_id": "requested-run"}}
                )
            self.assertFalse(output["ok"])
            self.assertEqual(output["run_id"], "requested-run")
            self.assertEqual(output["verification_status"], "incomplete")
            self.assertEqual(
                output["manifest_path"],
                str((run_dir / "manifest.json").resolve()),
            )
            self.assertEqual(output["result_path"], str(result_path.resolve()))
            self.assertEqual(result_path.read_bytes(), original)

    def test_manifest_run_id_mismatch_does_not_overwrite_result(self):
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary) / "requested-run"
            run_dir.mkdir()
            (run_dir / "manifest.json").write_text(
                json.dumps({"run_id": "other-run", "schema_version": 1}),
                encoding="utf-8",
            )
            result_path = run_dir / "result.json"
            result_path.write_text(
                json.dumps(synthetic_result("other-run", status="passed")),
                encoding="utf-8",
            )
            original = result_path.read_bytes()
            with patch.dict(os.environ, {"AUTOCARP_RUNS_DIR": temporary}):
                output = call_tool(
                    "get_run_result", {"params": {"run_id": "requested-run"}}
                )
            self.assertFalse(output["ok"])
            self.assertEqual(output["run_id"], "requested-run")
            self.assertEqual(output["verification_status"], "incomplete")
            self.assertEqual(output["error"]["type"], "RunIdentityMismatch")
            self.assertEqual(
                output["manifest_path"],
                str((run_dir / "manifest.json").resolve()),
            )
            self.assertEqual(result_path.read_bytes(), original)

    def test_analyzed_run_id_mismatch_does_not_write_result(self):
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary) / "requested-run"
            run_dir.mkdir()
            (run_dir / "manifest.json").write_text(
                json.dumps({"run_id": "requested-run", "schema_version": 1}),
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"AUTOCARP_RUNS_DIR": temporary}):
                with patch(
                    "autocarp.mcp_server.analyze_run",
                    return_value=synthetic_result("other-run", status="passed"),
                ):
                    output = call_tool(
                        "get_run_result", {"params": {"run_id": "requested-run"}}
                    )
            self.assertFalse(output["ok"])
            self.assertEqual(output["run_id"], "requested-run")
            self.assertEqual(output["verification_status"], "incomplete")
            self.assertEqual(output["error"]["type"], "RunIdentityMismatch")
            self.assertFalse((run_dir / "result.json").exists())

    def test_get_run_result_refreshes_stale_result(self):
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary) / "stale-run"
            run_dir.mkdir()
            (run_dir / "manifest.json").write_text(
                json.dumps({"run_id": "stale-run", "schema_version": 1}),
                encoding="utf-8",
            )
            (run_dir / "result.json").write_text(
                json.dumps(synthetic_result("stale-run", status="passed")),
                encoding="utf-8",
            )
            refreshed = synthetic_result("stale-run", status="failed")
            refreshed["checks"] = [
                {
                    "id": "sv_init.state.present",
                    "variant": "sv_init",
                    "status": "fail",
                    "required": True,
                    "message": "INIT.sv is missing",
                    "evidence": {},
                }
            ]
            with patch.dict(os.environ, {"AUTOCARP_RUNS_DIR": temporary}):
                with patch("autocarp.mcp_server.analyze_run", return_value=refreshed):
                    output = call_tool("get_run_result", {"params": {"run_id": "stale-run"}})
            self.assertFalse(output["ok"])
            self.assertFalse(output["generated_result"])
            self.assertTrue(output["refreshed_result"])
            self.assertEqual(output["verification_status"], "failed")
            self.assertEqual(
                json.loads((run_dir / "result.json").read_text())["verification_status"],
                "failed",
            )

    def test_missing_manifest_does_not_create_or_overwrite_result(self):
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary) / "generate-run"
            run_dir.mkdir()
            with patch.dict(os.environ, {"AUTOCARP_RUNS_DIR": temporary}):
                output = call_tool("get_run_result", {"params": {"run_id": "generate-run"}})
            self.assertFalse(output["ok"])
            self.assertEqual(output["run_id"], "generate-run")
            self.assertEqual(output["verification_status"], "incomplete")
            self.assertFalse(output["generated_result"])
            self.assertFalse(output["refreshed_result"])
            self.assertFalse((run_dir / "result.json").exists())

    def test_missing_run_is_actionable(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch.dict(os.environ, {"AUTOCARP_RUNS_DIR": temporary}):
                status = call_tool("get_run_status", {"params": {"run_id": "absent"}})
                result = call_tool("get_run_result", {"params": {"run_id": "absent"}})
        self.assertFalse(status["ok"])
        self.assertEqual(status["error"]["type"], "RunError")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["type"], "RunError")


if __name__ == "__main__":
    unittest.main()
