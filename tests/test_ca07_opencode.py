import json
from pathlib import Path
import tempfile
import unittest

from evaluation.ca06.host_acceptance import tool_payloads
from evaluation.ca07.opencode_acceptance import parse_transcript


class OpenCodeTranscriptTests(unittest.TestCase):
    def test_completed_turn_exposes_structured_mcp_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            trace = Path(directory) / "events.jsonl"
            events = [
                {"type": "tool_use", "part": {
                    "tool": "autocarp_list_recipes",
                    "state": {"output": '{"ok": true, "recipes": []}'},
                }},
                {"type": "text", "part": {"text": "The server replied."}},
                {"type": "step_finish", "part": {"reason": "stop"}},
            ]
            trace.write_text("\n".join(map(json.dumps, events)), encoding="utf-8")

            transcript = parse_transcript("opencode", trace)

            self.assertTrue(transcript["completed"])
            self.assertEqual(list(tool_payloads(transcript, "list_recipes")), [
                {"ok": True, "recipes": []},
            ])

            events[-1]["part"]["reason"] = "tool-calls"
            trace.write_text("\n".join(map(json.dumps, events)), encoding="utf-8")
            self.assertFalse(parse_transcript("opencode", trace)["completed"])
