import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from evaluation.ca06.host_acceptance import tool_payloads
from evaluation.ca07.hermes_acceptance import TOOL_OUTPUT_CAP, build_invocation, parse_transcript


def write_events(directory, events):
    trace = Path(directory) / "events.jsonl"
    trace.write_text("\n".join(json.dumps(event) for event in events) + "\n", encoding="utf-8")
    return trace


def tool_result(name, call_id, payload):
    return {
        "type": "tool_result",
        "name": name,
        "tool_call_id": call_id,
        "output": json.dumps({"result": json.dumps(payload)}),
    }


def truncated_tool_result(name, call_id, payload):
    output = json.dumps({"result": json.dumps(payload)})
    if len(output) <= TOOL_OUTPUT_CAP:
        raise AssertionError("fixture must exceed Hermes' tool output cap")
    return {
        "type": "tool_result",
        "name": name,
        "tool_call_id": call_id,
        "output": output[:TOOL_OUTPUT_CAP] + "...",
    }


def recorded_trace():
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "runs/ca-07-hosts/hermes/cases/positive/events.jsonl"
        if candidate.is_file():
            return candidate
    return None


class HermesTranscriptTests(unittest.TestCase):
    def test_completed_turn_exposes_structured_mcp_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            trace = write_events(directory, [
                {"type": "system", "subtype": "init", "model": "ergo"},
                {"type": "tool_use", "name": "mcp__autocarp__list_recipes",
                 "tool_call_id": "call-1", "input": {}},
                tool_result("mcp__autocarp__list_recipes", "call-1", {
                    "ok": True,
                    "recipes": [{"recipe_id": "cell-to-tissue"}],
                }),
                {"type": "text", "text": "The server replied."},
                {"type": "result", "session_id": "local-test", "exit_code": 0,
                 "text": "The server replied."},
            ])

            transcript = parse_transcript("hermes", trace)

            self.assertTrue(transcript["completed"])
            self.assertEqual(transcript["final_message"], "The server replied.")
            self.assertEqual(list(tool_payloads(transcript, "list_recipes")), [{
                "ok": True,
                "recipes": [{"recipe_id": "cell-to-tissue"}],
            }])

    def test_truncated_tool_output_keeps_complete_top_level_evidence(self):
        payload = {
            "ok": True,
            "run_id": "cell-to-tissue-20261211T181809Z-732fe4",
            "verification_status": "passed",
            "variants": {"default": {"padding": "x" * (TOOL_OUTPUT_CAP * 2)}},
        }
        with tempfile.TemporaryDirectory() as directory:
            trace = write_events(directory, [
                {"type": "tool_use", "name": "mcp__autocarp__run_recipe",
                 "tool_call_id": "call-1", "input": {}},
                truncated_tool_result("mcp__autocarp__run_recipe", "call-1", payload),
                {"type": "result", "session_id": "local-test", "exit_code": 0, "text": "Done."},
            ])

            transcript = parse_transcript("hermes", trace)

            self.assertTrue(transcript["completed"])
            self.assertTrue(transcript["tool_results_truncated"])
            self.assertEqual(list(tool_payloads(transcript, "run_recipe")), [{
                "ok": True,
                "run_id": "cell-to-tissue-20261211T181809Z-732fe4",
                "verification_status": "passed",
            }])

    def test_successful_result_with_truncated_text_is_completed(self):
        with tempfile.TemporaryDirectory() as directory:
            trace = write_events(directory, [
                {"type": "text", "text": "Partial streamed answer"},
                {"type": "result", "session_id": "local-test", "exit_code": 0, "text": ""},
            ])

            transcript = parse_transcript("hermes", trace)

            self.assertTrue(transcript["completed"])
            self.assertEqual(transcript["final_message"], "Partial streamed answer")

            trace = write_events(directory, [
                {"type": "result", "session_id": "local-test", "exit_code": 0, "text": ""},
            ])
            transcript = parse_transcript("hermes", trace)
            self.assertTrue(transcript["completed"])
            self.assertEqual(transcript["final_message"], "")

    def test_nonzero_result_is_not_completed(self):
        with tempfile.TemporaryDirectory() as directory:
            trace = write_events(directory, [
                {"type": "text", "text": "Failed"},
                {"type": "result", "session_id": "", "exit_code": 1,
                 "text": "", "error": "invalid_params"},
            ])

            transcript = parse_transcript("hermes", trace)

            self.assertFalse(transcript["completed"])
            self.assertEqual(transcript["result_exit_code"], 1)

    def test_tool_call_bridge_unwraps_autocarp_calls(self):
        with tempfile.TemporaryDirectory() as directory:
            trace = write_events(directory, [
                {"type": "tool_use", "name": "tool_call", "tool_call_id": "bridge-1",
                 "input": {"calls": [{
                     "name": "mcp__autocarp__check_environment",
                     "arguments": {"params": {}},
                 }]}},
                tool_result("tool_call", "bridge-1", {"ready": False, "errors": ["missing"]}),
                {"type": "result", "session_id": "local-test", "exit_code": 0, "text": "Done."},
            ])

            transcript = parse_transcript("hermes", trace)

            self.assertEqual(list(tool_payloads(transcript, "check_environment")), [
                {"ready": False, "errors": ["missing"]},
            ])

    def test_ambiguous_bridge_output_does_not_supply_mcp_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            trace = write_events(directory, [
                {"type": "tool_use", "name": "tool_call", "tool_call_id": "batch",
                 "input": {"calls": [
                     {"name": "mcp__autocarp__get_run_result", "arguments": {}},
                     {"name": "mcp__autocarp__run_recipe", "arguments": {}},
                 ]}},
                tool_result("tool_call", "batch", {"run_id": "unattributed", "verification_status": "passed"}),
                {"type": "result", "exit_code": 0, "text": "Done."},
            ])
            transcript = parse_transcript("hermes", trace)

            self.assertEqual(
                [call["tool"] for call in transcript["tool_calls"]],
                ["get_run_result", "run_recipe"],
            )
            self.assertEqual(list(tool_payloads(transcript, "run_recipe")), [])

    def test_malformed_lines_and_unrelated_tools_are_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            trace = Path(directory) / "events.jsonl"
            trace.write_text(
                "not json\n"
                + json.dumps({"type": "tool_use", "name": "tool_call", "tool_call_id": "c1",
                              "input": {"calls": [{"arguments": {"command": "true"}}]}})
                + "\n"
                + json.dumps({"type": "tool_result", "name": "tool_call", "tool_call_id": "c1",
                              "output": '{"error": "missing name"}', "is_error": True})
                + "\n"
                + json.dumps({"type": "result", "session_id": "local-test",
                              "exit_code": 0, "text": "Done."})
                + "\n",
                encoding="utf-8",
            )

            transcript = parse_transcript("hermes", trace)

            self.assertTrue(transcript["completed"])
            self.assertEqual(transcript["tool_calls"], [])

    @unittest.skipUnless(recorded_trace(), "recorded Hermes trace is local evidence")
    def test_recorded_successful_trace_exposes_truncated_mcp_evidence(self):
        transcript = parse_transcript("hermes", recorded_trace())

        self.assertTrue(transcript["completed"])
        self.assertTrue(transcript["tool_results_truncated"])
        payload = list(tool_payloads(transcript, "run_recipe"))[0]
        self.assertEqual(payload["run_id"], "cell-to-tissue-20261211T181809Z-732fe4")
        self.assertEqual(payload["verification_status"], "passed")
        self.assertIn("autocarp replay", transcript["final_message"])


class HermesInvocationTests(unittest.TestCase):
    def test_isolated_home_and_local_provider_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            venv_bin = root / "venv" / "bin"
            venv_bin.mkdir(parents=True)
            for name in ("autocarp", "autocarp-mcp"):
                executable = venv_bin / name
                executable.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
                executable.chmod(0o755)
            hermes = root / "hermes"
            hermes.write_text("#!/bin/sh\necho 'Hermes Agent vtest'\n", encoding="utf-8")
            hermes.chmod(0o755)
            skill_source = root / "skill-source"
            skill = skill_source / "skills" / "autocarp-researcher"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text("# AutoCARP researcher\n", encoding="utf-8")
            wheel = root / "autocarp.whl"
            wheel.write_text("wheel", encoding="utf-8")
            spec = {
                "source_commit": "abc123",
                "wheel": str(wheel),
                "skill_source": str(skill_source),
                "mcp_server": {
                    "command": str(venv_bin / "autocarp-mcp"),
                    "args": [],
                    "env": {"AUTOCARP_OPENCARP_ROOT": "/nonexistent"},
                },
                "hermes": {
                    "binary": str(hermes),
                    "base_url": "http://127.0.0.1:8000/v1",
                },
            }
            case_dir = root / "case"
            case_dir.mkdir()

            with mock.patch.dict(os.environ, {"HERMES_PROFILE": "global-profile"}):
                command, env, workspace, run_root, info = build_invocation(
                    spec, "hermes", "positive", case_dir, "Run the comparison."
                )

            self.assertEqual(command[:4], [str(hermes), "chat", "--format", "stream-json"])
            self.assertIn("skills,mcp-autocarp", command)
            self.assertNotIn("--yolo", command)
            self.assertEqual(env["HERMES_HOME"], str(case_dir / "hermes-home"))
            self.assertNotIn("HERMES_PROFILE", env)
            self.assertEqual(env["PATH"].split(os.pathsep)[0], str(venv_bin))
            config = json.loads((case_dir / "hermes-home" / "config.yaml").read_text(encoding="utf-8"))
            self.assertEqual(config["model"]["base_url"], "http://127.0.0.1:8000/v1")
            self.assertEqual(config["model"]["provider"], "custom")
            self.assertEqual(config["mcp_servers"]["autocarp"]["cwd"], str(workspace))
            self.assertEqual(
                config["mcp_servers"]["autocarp"]["env"]["AUTOCARP_RUNS_DIR"], str(run_root)
            )
            self.assertTrue((case_dir / "hermes-home" / ".no-bundled-skills").is_file())
            self.assertTrue(
                (case_dir / "hermes-home" / "skills" / "autocarp-researcher" / "SKILL.md").is_file()
            )
            self.assertEqual(info["hermes_home"], str(case_dir / "hermes-home"))


if __name__ == "__main__":
    unittest.main()
