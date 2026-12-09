import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from autocarp.recipes.cell_to_tissue import (
    CELL_ARTIFACTS,
    TISSUE_ARTIFACTS,
    PlanError,
    artifact_map,
    build_plan,
    parse_buildinfo,
)
from autocarp.runner import RunError, execute_plan, replay, run_status

FAKE_STAGE = Path(__file__).with_name("fake_stage.py")
STATE = "-85.7103            # Vm\nDrouhardRoberge\n0.172033            # Cai\n"
PARAMETERS = "imp_region[0].im_sv_init                = INIT.sv\n"
LOAD_LINE = "read_sv(): Initialization using file: INIT.sv"


def stage_command(mode="ok", *extra):
    return [sys.executable, str(FAKE_STAGE), mode, *extra]


def write_arg(path, content):
    return "--write", f"{path}={content}"


def make_plan(run_id="test-run", variants=("default", "sv_init"), *, stage_overrides=None):
    stage_overrides = stage_overrides or {}
    plan = {
        "schema_version": 1,
        "recipe_id": "cell-to-tissue",
        "run_id": run_id,
        "recipe": {
            "revision": "test-revision",
            "run_py_sha256": "test-example-hash",
            "model": "DrouhardRoberge",
            "bcl_ms": 500,
            "npls": 10,
            "variants": list(variants),
        },
        "software": {
            "openCARP": {"git_hash": "test-opencarp-hash"},
            "carputils": {"commit": "test-carputils-commit"},
        },
        "inputs": {"model": {"value": "DrouhardRoberge"}},
        "environment": {},
        "variants": {},
    }
    for variant in variants:
        stages = []
        if variant == "sv_init":
            cell = stage_overrides.get((variant, "cell"), {})
            stages.append({
                "name": "cell",
                "command": cell.get("command", stage_command(
                    "ok",
                    *write_arg("INIT.sv", STATE),
                    *write_arg("Trace_0.dat", "0 0\n5000 0\n"),
                    *write_arg("DrouhardRoberge_trace_header.txt", "IK INa IX Isi V\n"),
                    *write_arg("tissue/DrouhardRoberge_bcl_500ms.txt", "0 0\n5000 -85.7103495\n"),
                )),
                "cwd": variant,
                "timeout_s": cell.get("timeout_s", 10),
                "expected_artifacts": list(CELL_ARTIFACTS),
            })
        tissue = stage_overrides.get((variant, "tissue"), {})
        if variant == "sv_init":
            writes = [
                *write_arg("tissue/parameters.par", PARAMETERS),
                *write_arg("tissue/electrics.log", "read_sv log\n"),
                *write_arg("tissue/vm.igb", "vm"),
                *write_arg("tissue/Cai.igb", "cai"),
                "--print", LOAD_LINE,
            ]
        else:
            writes = [
                *write_arg("tissue/parameters.par", "imp_region[0].im = DrouhardRoberge\n"),
                *write_arg("tissue/electrics.log", "default log\n"),
                *write_arg("tissue/vm.igb", "vm"),
                *write_arg("tissue/Cai.igb", "cai"),
            ]
        stages.append({
            "name": "tissue",
            "command": tissue.get("command", stage_command("ok", *writes)),
            "cwd": variant,
            "timeout_s": tissue.get("timeout_s", 10),
            "expected_artifacts": list(TISSUE_ARTIFACTS),
        })
        plan["variants"][variant] = {
            "init_method": "sv_init" if variant == "sv_init" else None,
            "working_directory": variant,
            "stages": stages,
            "artifacts": artifact_map(variant),
        }
    return plan


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.runs_dir = Path(self.temporary.name) / "runs"

    def tearDown(self):
        self.temporary.cleanup()

    def test_success_writes_manifest_logs_and_state_hash(self):
        manifest = execute_plan(make_plan(), self.runs_dir)
        self.assertEqual(manifest["execution_status"], "succeeded")
        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual(manifest["recipe_id"], "cell-to-tissue")
        self.assertEqual(manifest["run_id"], "test-run")
        run_root = self.runs_dir / "test-run"
        self.assertTrue((run_root / "manifest.json").is_file())
        self.assertEqual(
            manifest["variants"]["sv_init"]["state_sha256"],
            hashlib.sha256((run_root / "sv_init" / "INIT.sv").read_bytes()).hexdigest(),
        )
        self.assertEqual(
            manifest["variants"]["sv_init"]["handoff"]["load_log_line"],
            LOAD_LINE,
        )
        for variant in manifest["variants"].values():
            for relative in variant["artifacts"].values():
                self.assertTrue((run_root / relative).is_file(), relative)
        self.assertIn("stage: cell", (run_root / "sv_init" / "stdout.log").read_text())

    def test_nonzero_exit_preserves_failed_stage_and_logs(self):
        plan = make_plan(variants=("default",), stage_overrides={
            ("default", "tissue"): {
                "command": stage_command("fail", "--exit", "7", "--print", "boom"),
            }
        })
        manifest = execute_plan(plan, self.runs_dir)
        self.assertEqual(manifest["execution_status"], "failed")
        self.assertEqual(manifest["failure"]["reason"], "nonzero_exit")
        self.assertEqual(manifest["failure"]["exit_code"], 7)
        stage = manifest["variants"]["default"]["stages"][0]
        self.assertEqual(stage["status"], "failed")
        self.assertEqual(stage["exit_code"], 7)
        run_root = self.runs_dir / "test-run"
        self.assertIn("boom", (run_root / stage["stdout"]).read_text())

    def test_timeout_kills_stage(self):
        plan = make_plan(variants=("default",), stage_overrides={
            ("default", "tissue"): {
                "command": stage_command("sleep", "--seconds", "5"),
                "timeout_s": 0.2,
            }
        })
        manifest = execute_plan(plan, self.runs_dir)
        self.assertEqual(manifest["execution_status"], "failed")
        self.assertEqual(manifest["failure"]["reason"], "timeout")
        self.assertEqual(manifest["variants"]["default"]["stages"][0]["status"], "timed_out")

    def test_missing_output_after_zero_exit_fails(self):
        plan = make_plan(variants=("default",), stage_overrides={
            ("default", "tissue"): {"command": stage_command("noop")}
        })
        manifest = execute_plan(plan, self.runs_dir)
        self.assertEqual(manifest["execution_status"], "failed")
        self.assertEqual(manifest["failure"]["reason"], "missing_artifacts")
        self.assertIn("tissue/vm.igb", manifest["failure"]["missing_artifacts"])

    def test_paths_with_spaces(self):
        runs_dir = Path(self.temporary.name) / "runs with spaces"
        manifest = execute_plan(make_plan(), runs_dir)
        self.assertEqual(manifest["execution_status"], "succeeded")
        self.assertTrue((runs_dir / "test-run" / "manifest.json").is_file())

    def test_cell_failure_prevents_tissue_execution(self):
        marker = "tissue/parameters.par"
        plan = make_plan(variants=("sv_init",), stage_overrides={
            ("sv_init", "cell"): {
                "command": stage_command("fail", "--exit", "3"),
            },
            ("sv_init", "tissue"): {
                "command": stage_command("ok", *write_arg(marker, "should not run")),
            },
        })
        manifest = execute_plan(plan, self.runs_dir)
        self.assertEqual(manifest["execution_status"], "failed")
        self.assertEqual(manifest["failure"]["stage"], "cell")
        stages = manifest["variants"]["sv_init"]["stages"]
        self.assertEqual([s["status"] for s in stages], ["failed", "skipped"])
        self.assertFalse((self.runs_dir / "test-run" / "sv_init" / marker).exists())

    def test_handoff_rejects_mismatched_state_model(self):
        bad_state = "-85.7103 # Vm\ntenTusscherPanfilov\n0.172033 # Cai\n"
        plan = make_plan(variants=("sv_init",), stage_overrides={
            ("sv_init", "cell"): {
                "command": stage_command(
                    "ok",
                    *write_arg("INIT.sv", bad_state),
                    *write_arg("Trace_0.dat", "0 0\n"),
                    *write_arg("DrouhardRoberge_trace_header.txt", "IK INa IX Isi V\n"),
                    *write_arg("tissue/DrouhardRoberge_bcl_500ms.txt", "0 0\n"),
                )
            }
        })
        manifest = execute_plan(plan, self.runs_dir)
        self.assertEqual(manifest["execution_status"], "failed")
        self.assertEqual(manifest["failure"]["reason"], "state_model_mismatch")
        self.assertEqual(manifest["variants"]["sv_init"]["stages"][1]["status"], "skipped")

    def test_handoff_rejects_wrong_tissue_configuration(self):
        plan = make_plan(variants=("sv_init",), stage_overrides={
            ("sv_init", "tissue"): {
                "command": stage_command(
                    "ok",
                    *write_arg("tissue/parameters.par", "imp_region[0].im_sv_init = WRONG.sv\n"),
                    *write_arg("tissue/electrics.log", ""),
                    *write_arg("tissue/vm.igb", "vm"),
                    *write_arg("tissue/Cai.igb", "cai"),
                    "--print", LOAD_LINE,
                )
            }
        })
        manifest = execute_plan(plan, self.runs_dir)
        self.assertEqual(manifest["execution_status"], "failed")
        self.assertEqual(manifest["failure"]["reason"], "state_config_mismatch")

    def test_handoff_requires_state_load_log(self):
        plan = make_plan(variants=("sv_init",), stage_overrides={
            ("sv_init", "tissue"): {
                "command": stage_command(
                    "ok",
                    *write_arg("tissue/parameters.par", PARAMETERS),
                    *write_arg("tissue/electrics.log", ""),
                    *write_arg("tissue/vm.igb", "vm"),
                    *write_arg("tissue/Cai.igb", "cai"),
                )
            }
        })
        manifest = execute_plan(plan, self.runs_dir)
        self.assertEqual(manifest["execution_status"], "failed")
        self.assertEqual(manifest["failure"]["reason"], "state_not_loaded")

    def test_default_variant_rejects_saved_state(self):
        plan = make_plan(variants=("default",), stage_overrides={
            ("default", "tissue"): {
                "command": stage_command(
                    "ok",
                    *write_arg("tissue/parameters.par", PARAMETERS),
                    *write_arg("tissue/electrics.log", ""),
                    *write_arg("tissue/vm.igb", "vm"),
                    *write_arg("tissue/Cai.igb", "cai"),
                )
            }
        })
        manifest = execute_plan(plan, self.runs_dir)
        self.assertEqual(manifest["execution_status"], "failed")
        self.assertEqual(manifest["failure"]["reason"], "unexpected_state_config")

    def test_replay_uses_saved_plan_and_preserves_original(self):
        original = execute_plan(make_plan(), self.runs_dir)
        original_manifest = (self.runs_dir / "test-run" / "manifest.json").read_text()
        replayed = replay(self.runs_dir, "test-run", new_run_id="replay-run")
        self.assertEqual(replayed["execution_status"], "succeeded")
        self.assertEqual(replayed["replay_of"], "test-run")
        self.assertNotEqual(replayed["run_id"], original["run_id"])
        self.assertEqual(
            (self.runs_dir / "test-run" / "manifest.json").read_text(),
            original_manifest,
        )
        self.assertTrue((self.runs_dir / "replay-run" / "sv_init" / "INIT.sv").is_file())

    def test_run_directory_collision_is_rejected(self):
        execute_plan(make_plan(), self.runs_dir)
        with self.assertRaises(RunError):
            execute_plan(make_plan(), self.runs_dir)

    def test_status_reports_missing_artifacts(self):
        execute_plan(make_plan(), self.runs_dir)
        (self.runs_dir / "test-run" / "default" / "tissue" / "vm.igb").unlink()
        status = run_status(self.runs_dir, "test-run")
        self.assertFalse(status["variants"]["default"]["artifacts"]["vm"]["exists"])
        self.assertTrue(status["variants"]["sv_init"]["artifacts"]["state"]["exists"])

    def test_plan_rejects_unpinned_inputs_before_touching_the_environment(self):
        with self.assertRaises(PlanError):
            build_plan(model="tenTusscherPanfilov")
        with self.assertRaises(PlanError):
            build_plan(bcl_ms=0)
        with self.assertRaises(PlanError):
            build_plan(npls=0)

    def test_artifact_contract_keys(self):
        self.assertEqual(
            set(artifact_map("default")),
            {"parameters", "electrics_log", "stdout", "stderr", "vm", "cai"},
        )
        self.assertEqual(
            set(artifact_map("sv_init")),
            {"parameters", "electrics_log", "stdout", "stderr", "vm", "cai",
             "state", "cell_trace", "cell_trace_header", "cell_fout"},
        )

    def test_buildinfo_parser_ignores_repository_credentials(self):
        parsed = parse_buildinfo(
            "*** GIT tag:            latest\n"
            "*** GIT hash:           abc123\n"
            "*** GIT repo:           https://token@example.invalid/repo.git\n"
            "*** real precision:     double (64-bit)\n"
        )
        self.assertEqual(parsed["git_hash"], "abc123")
        self.assertNotIn("GIT repo", parsed)
        self.assertNotIn("token", json.dumps(parsed))


class CliRunnerTests(unittest.TestCase):
    def test_run_status_and_replay_commands(self):
        from autocarp.cli import main

        with tempfile.TemporaryDirectory() as temporary:
            runs_dir = Path(temporary) / "runs"
            plan = make_plan(run_id="cli-run")
            with patch("autocarp.cli.build_plan", return_value=plan):
                output = io.StringIO()
                with redirect_stdout(output):
                    status = main(["run", "--json", "--runs-dir", str(runs_dir)])
                self.assertEqual(status, 0)
                summary = json.loads(output.getvalue())
                self.assertEqual(summary["execution_status"], "succeeded")

                output = io.StringIO()
                with redirect_stdout(output):
                    status = main(["status", "cli-run", "--json", "--runs-dir", str(runs_dir)])
                self.assertEqual(status, 0)
                self.assertEqual(json.loads(output.getvalue())["run_id"], "cli-run")

                output = io.StringIO()
                with redirect_stdout(output):
                    status = main([
                        "replay", "cli-run", "--json", "--runs-dir", str(runs_dir),
                        "--run-id", "cli-replay",
                    ])
                self.assertEqual(status, 0)
                replayed = json.loads(output.getvalue())
                self.assertEqual(replayed["run_id"], "cli-replay")
                self.assertEqual(replayed["replay_of"], "cli-run")


if __name__ == "__main__":
    unittest.main()
