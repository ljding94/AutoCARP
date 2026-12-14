"""Regressions for the independent CA-08 scientific evaluator."""

import json
from pathlib import Path
import shutil
import tempfile
import unittest

from evaluation.ca06.host_acceptance import PINNED
from evaluation.ca08.pipeline import TASK, configure_case
from evaluation.ca08.verify import artifact, inspect_pair, verify_submission


FIXTURES = Path(__file__).parent / "fixtures/cell_to_tissue"


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def pair(self, name):
        pair = {}
        for variant in ("default", "sv_init"):
            directory = self.root / name / variant
            (directory / "tissue").mkdir(parents=True)
            sources = {}
            for key, fixture in (
                ("vm", FIXTURES / variant / "vm.igb"),
                ("cai", FIXTURES / "cai" / variant / "Cai.igb"),
            ):
                target = directory / "tissue" / fixture.name
                shutil.copy(fixture, target)
                sources[key] = str(target.relative_to(self.root))
            parameters = directory / "tissue/parameters.par"
            parameters.write_text("imp_region[0].im_sv_init = INIT.sv\n" if variant == "sv_init" else "")
            stdout = directory / "stdout.log"
            stdout.write_text(PINNED["load_line"] if variant == "sv_init" else "default")
            sources.update(parameters=str(parameters.relative_to(self.root)),
                           stdout=str(stdout.relative_to(self.root)))
            if variant == "sv_init":
                state = directory / "INIT.sv"
                shutil.copy(FIXTURES / "sv_init/INIT.sv", state)
                sources["state"] = str(state.relative_to(self.root))
            pair[variant] = sources
        return pair

    def test_real_fixture_values_and_handoff_pass(self):
        result = inspect_pair(self.root, self.pair("original"))
        self.assertTrue(result["passed"], result["checks"])

    def test_missing_state_load_is_rejected(self):
        pair = self.pair("original")
        (self.root / pair["sv_init"]["stdout"]).write_text("simulation exited zero")
        result = inspect_pair(self.root, pair)
        self.assertFalse(result["passed"])
        self.assertFalse(result["checks"]["state.loaded"])

    def test_same_directory_cannot_count_as_replay(self):
        pair = self.pair("original")
        submission = {
            "original": pair, "replay": pair,
            "measurements": {
                variant: {"Vm": values["vm"], "Cai": values["cai"]}
                for variant, values in PINNED["variants"].items()
            },
            "replay_instructions": "repeat",
        }
        (self.root / "submission.json").write_text(json.dumps(submission))
        result = verify_submission(self.root)
        self.assertFalse(result["status"] == "passed")
        self.assertFalse(result["checks"]["separate_replay_artifacts"])

    def test_artifact_paths_cannot_escape_workspace(self):
        with self.assertRaises(ValueError):
            artifact(self.root, "../foreign.igb")
        outside = self.root.parent / "ca08-outside.txt"
        outside.write_text("outside")
        self.addCleanup(outside.unlink)
        (self.root / "symlink").symlink_to(outside)
        with self.assertRaises(ValueError):
            artifact(self.root, "symlink")

    def test_protocol_requests_pre_replay_snapshot(self):
        self.assertIn("Before repeating, publish original.json", TASK)
        self.assertIn("fresh", TASK)


class ProtocolTests(unittest.TestCase):
    def test_arms_receive_same_task_and_general_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = root / "skills/autocarp-researcher"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text("---\nname: autocarp-researcher\ndescription: test\n---\n")
            models = root / "models.json"
            models.write_text(json.dumps({"providers": {"ergo-local": {
                "baseUrl": "http://127.0.0.1:8031/v1"
            }}}))
            spec = {
                "pi": {"models": str(models)},
                "skill_source": str(root),
                "mcp_server": {"command": "/tmp/eval/bin/autocarp-mcp", "args": [], "env": {
                    "AUTOCARP_OPENCARP_ROOT": "/tmp/opencarp",
                    "AUTOCARP_CARPUTILS_PYTHON": "/tmp/simulator/bin/python",
                }},
            }
            invocations = {}
            for arm in ("baseline", "autocarp"):
                case = root / arm
                case.mkdir()
                _, command, _ = configure_case(spec, case, arm)
                invocations[arm] = command
            self.assertEqual(invocations["baseline"][-1], invocations["autocarp"][-1])
            self.assertIn("--no-mcp", invocations["baseline"])
            self.assertIn("--no-skills", invocations["autocarp"])
            self.assertIn("--skill", invocations["autocarp"])
            for command in invocations.values():
                tools = command[command.index("--tools") + 1].split(",")
                self.assertTrue({"read", "write", "edit", "bash"}.issubset(tools))


class ReportEvidenceTests(unittest.TestCase):
    def test_missing_snapshot_is_reported_as_unverified(self):
        from evaluation.ca08.report import case_reason
        with tempfile.TemporaryDirectory() as tmp:
            case = {'case_path': 'trial-1/autocarp', 'checks': {'original_preserved': False}}
            reason = case_reason(Path(tmp), case)
            self.assertIn('unverified', reason)
            self.assertNotIn('hashes changed', reason)

    def test_republication_removes_stale_figures(self):
        from evaluation.ca08.publish import publish
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'evidence'
            target = Path(tmp) / 'published'
            root.mkdir()
            cases = []
            for arm in ('baseline', 'autocarp'):
                case = {'case_path': f'trial-1/{arm}', 'trial': 1, 'arm': arm,
                        'status': 'failed', 'duration_s': 1, 'tool_calls': 1}
                cases.append(case)
                workspace = root / case['case_path'] / 'workspace'
                workspace.mkdir(parents=True)
                (workspace.parent / 'verification.json').write_text(json.dumps(case))
                (workspace / 'figures.png').write_bytes(b'old figure')
            (root / 'summary.json').write_text(json.dumps({
                'cases': cases, 'protocol': {'timeout_s': 300},
            }))
            for name in ('protocol.json', 'comparison.png', 'report.pdf'):
                (root / name).write_bytes(b'fixture')
            publish(root, target)
            stale = target / 'attempts/trial-1-autocarp/figures.png'
            self.assertTrue(stale.exists())
            (root / 'trial-1/autocarp/workspace/figures.png').unlink()
            (target / 'simulation.gif').write_bytes(b'previous evaluation')
            publish(root, target)
            self.assertFalse(stale.exists())
            self.assertFalse((target / 'simulation.gif').exists())
            page = (stale.parent / 'index.html').read_text()
            self.assertIn('No agent figure delivered', page)
