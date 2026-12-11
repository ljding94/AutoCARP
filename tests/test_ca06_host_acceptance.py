from pathlib import Path
import shlex
import tempfile
import unittest

from evaluation.ca06.host_acceptance import replay_arguments, tree_hashes, verify_failure, write_json


class ReplayArgumentsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="ca06 runs ")
        self.addCleanup(temp.cleanup)
        self.runs = Path(temp.name)
        self.run = self.runs / "source-run"
        self.run.mkdir()
        self.cli = self.runs / "venv" / "bin" / "autocarp"
        self.command = f"autocarp replay --runs-dir {shlex.quote(str(self.runs))}"

    def test_multiline_replay_and_matching_analysis(self):
        replay = self.command + " " + chr(92) + "\n  --run-id fresh -- source-run"
        analyze = f"autocarp analyze {shlex.quote(str(self.runs / 'fresh'))}"
        arguments, run_id, analysis = replay_arguments(replay + "\n" + analyze, self.cli, self.run)

        self.assertEqual(run_id, "fresh")
        self.assertEqual(analysis, ["analyze", str(self.runs / "fresh")])
        self.assertEqual(
            arguments, ["replay", "--runs-dir", str(self.runs), "--run-id", "fresh", "--", "source-run"]
        )

    def test_optional_installed_path_setup(self):
        command = f'export PATH="{self.cli.parent}:$PATH"\n{self.command} -- source-run'

        arguments, run_id, analysis = replay_arguments(command, self.cli, self.run)

        self.assertEqual(arguments[0], "replay")
        self.assertIsNone(run_id)

    def test_known_activation_with_json_analysis(self):
        activate = f"source {shlex.quote(str(self.cli.parent / 'activate'))}"
        assignment = shlex.quote(f"PATH={self.cli.parent}:$PATH")
        replay = self.command + " --run-id fresh -- source-run"
        analysis = f"autocarp analyze {shlex.quote(str(self.runs / 'fresh'))} --json"

        for block in (f"{activate}\n{replay}\n{analysis}", f"{assignment} {replay}\n{assignment} {analysis}"):
            with self.subTest(block=block):
                _, run_id, analysis_args = replay_arguments(block, self.cli, self.run)
                self.assertEqual(run_id, "fresh")
                self.assertEqual(analysis_args, ["analyze", str(self.runs / "fresh"), "--json"])

    def test_rejects_mismatched_scope(self):
        cases = {
            "wrong source": self.command + " -- different-run",
            "other directory": "autocarp replay --runs-dir /other/runs -- source-run",
            "existing output": self.command + " --run-id source-run -- source-run",
            "unknown option": self.command + " --stage-timeout 5 -- source-run",
            "incorrect analysis path": self.command + " --run-id fresh -- source-run\n"
            + f"autocarp analyze {shlex.quote(str(self.run))}",
            "unexpected executable": self.command.replace("autocarp", "other-cli", 1)
            + " -- source-run",
        }

        for description, command in cases.items():
            with self.subTest(description=description), self.assertRaises(ValueError):
                replay_arguments(command, self.cli, self.run)


class NegativeEvidenceTests(unittest.TestCase):
    def test_incomplete_run_answer_cannot_borrow_measurements_from_another_run(self):
        with tempfile.TemporaryDirectory() as temp:
            case_dir = Path(temp)
            run_root = case_dir / "incomplete-runs"
            fixture = run_root / "missing-manifest"
            write_json(fixture / "result.json", {"verification_status": "passed"})
            write_json(case_dir / "incomplete-fixture.json", {
                "run_id": fixture.name, "hashes": tree_hashes(fixture),
            })
            transcript = {
                "final_message": "The missing-manifest run is incomplete because its manifest is missing.",
                "tool_calls": [{
                    "tool": "get_run_result",
                    "result": {"structured_content": {
                        "ok": False, "run_id": fixture.name, "verification_status": "incomplete",
                    }},
                }],
            }
            self.assertEqual(verify_failure(case_dir, "incomplete", run_root, transcript)["status"], "passed")
            transcript["final_message"] += " A different run passed 48/48 checks with Vm = -85.71 mV."
            result = verify_failure(case_dir, "incomplete", run_root, transcript)
            self.assertEqual(result["status"], "failed")
            self.assertFalse(result["checks"]["no_reported_measurements"])
