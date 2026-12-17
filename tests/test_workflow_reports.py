import copy
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from autocarp.science import ScienceError
from autocarp.workflow_reports import compose_narrative


class WorkflowReportsTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tempdir.name).resolve()
        self.template = {
            "schema_version": 1,
            "title": "Study",
            "study_type": "cell",
            "summary": "",
            "methods": [],
            "results": [],
            "limitations": [],
            "conclusions": [],
            "artifacts": [{"id": "result", "label": "Result", "path": "results/out.json", "role": "measurement"}],
            "claims": [{"label": "Mean", "value": 1.25, "unit": "mM", "source_id": "result", "pointer": "/mean"}],
        }
        self.narrative = {
            "summary": "A concise summary.",
            "methods": ["Method one.", "Method two."],
            "results": ["Result one."],
            "limitations": ["Limitation one."],
            "conclusions": ["Conclusion one."],
        }
        self.narrative_path = self.workspace / "narrative.json"
        self.template_bytes = json.dumps(self.template, sort_keys=True).encode("utf-8")
        self._write_narrative(self.narrative)

    def tearDown(self):
        self.tempdir.cleanup()

    def _write_narrative(self, value, raw=None):
        data = raw if raw is not None else json.dumps(value).encode("utf-8")
        self.narrative_path.write_bytes(data)
        return data

    def _spec_files(self):
        return sorted(self.workspace.glob("report-spec-*.json"))

    def test_fill_preserves_claims_and_original_bytes(self):
        template_before = copy.deepcopy(self.template)
        raw = self.narrative_path.read_bytes()
        result = compose_narrative(self.workspace, self.template, "narrative.json")
        self.assertEqual(self.template, template_before)
        self.assertEqual(self.narrative_path.read_bytes(), raw)
        self.assertEqual(Path(result["spec_path"]).name, "report-spec-001.json")
        self.assertEqual(result["narrative_source"], {
            "path": str(self.narrative_path.resolve()),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw),
        })
        written = (self.workspace / result["spec_path"]).read_bytes()
        self.assertEqual(hashlib.sha256(written).hexdigest(), result["spec_sha256"])
        spec = json.loads(written)
        self.assertEqual(spec["claims"], self.template["claims"])
        self.assertEqual(spec["claims"][0]["value"], 1.25)
        self.assertEqual(spec["artifacts"][-1]["id"], "agent-narrative-source")
        self.assertEqual(spec["artifacts"][-1]["path"], "narrative.json")
        self.assertEqual(spec["artifacts"][-1]["role"], "source")
        self.assertEqual(spec["study_type"], self.template["study_type"])
        self.assertEqual(spec["summary"], self.narrative["summary"])

    def test_absolute_narrative_composes_a_canonically_valid_spec(self):
        from autocarp.report_preflight import check_report_spec
        template=copy.deepcopy(self.template)
        (self.workspace/'results').mkdir()
        (self.workspace/'results/out.json').write_text('{"mean":1.25}')
        (self.workspace/'figure.png').write_bytes(b'\x89PNG\r\n\x1a\nfixture')
        for name in ('run','replay'):(self.workspace/(name+'.json')).write_text('{}')
        template['artifacts'] += [{'id':'f','label':'Figure','path':'figure.png','role':'figure'}, {'id':'r','label':'Run','path':'run.json','role':'run-manifest'}, {'id':'p','label':'Replay','path':'replay.json','role':'replay-evidence'}]
        result=compose_narrative(self.workspace,template,self.narrative_path)
        checked=check_report_spec(result['spec_path'],check_renderer=False)
        self.assertTrue(checked['valid'],checked['issues'])

    def test_repeated_calls_create_versions_and_preserve_prior(self):
        first = compose_narrative(self.workspace, self.template, "narrative.json")
        first_bytes = (self.workspace / first["spec_path"]).read_bytes()
        second = compose_narrative(self.workspace, self.template, "narrative.json")
        self.assertEqual(Path(first["spec_path"]).name, "report-spec-001.json")
        self.assertEqual(Path(second["spec_path"]).name, "report-spec-002.json")
        self.assertEqual((self.workspace / first["spec_path"]).read_bytes(), first_bytes)

    def test_rejects_unknown_fields(self):
        bad = dict(self.narrative, extra="not allowed")
        self._write_narrative(bad)
        with self.assertRaises(ScienceError):
            compose_narrative(self.workspace, self.template, "narrative.json")
        self.assertEqual(self._spec_files(), [])

    def test_rejects_malformed_nonfinite_and_oversize(self):
        cases = [
            b'{"summary":',
            b'{"summary":"x","methods":["x"],"results":["x"],"limitations":["x"],"conclusions":[NaN]}',
            b'{"summary":"' + b"x" * (200 * 1024) + b'","methods":["x"],"results":["x"],"limitations":["x"],"conclusions":["x"]}',
        ]
        for raw in cases:
            with self.subTest(size=len(raw)):
                self._write_narrative(None, raw=raw)
                with self.assertRaises(ScienceError):
                    compose_narrative(self.workspace, self.template, "narrative.json")
                self.assertEqual(self._spec_files(), [])

    def test_rejects_path_escape_and_symlink(self):
        outside = self.workspace.parent / "outside-narrative.json"
        outside.write_bytes(json.dumps(self.narrative).encode("utf-8"))
        try:
            with self.assertRaises(ScienceError):
                compose_narrative(self.workspace, self.template, "../outside-narrative.json")
            self.assertEqual(self._spec_files(), [])
        finally:
            outside.unlink()

        target = self.workspace / "real-narrative.json"
        target.write_bytes(json.dumps(self.narrative).encode("utf-8"))
        link = self.workspace / "linked-narrative.json"
        link.symlink_to(target)
        with self.assertRaises(ScienceError):
            compose_narrative(self.workspace, self.template, "linked-narrative.json")
        self.assertEqual(self._spec_files(), [])

        parent_link = self.workspace / "linked-dir"
        parent_link.symlink_to(self.workspace, target_is_directory=True)
        with self.assertRaises(ScienceError):
            compose_narrative(self.workspace, self.template, "linked-dir/narrative.json")
        self.assertEqual(self._spec_files(), [])

    def test_rejects_source_id_collision_and_cleans_failed_write(self):
        template = copy.deepcopy(self.template)
        template["artifacts"].append({"id": "agent-narrative-source", "label": "x", "path": "x", "role": "x"})
        with self.assertRaises(ScienceError):
            compose_narrative(self.workspace, template, "narrative.json")
        self.assertEqual(self._spec_files(), [])

        with mock.patch("autocarp.workflow_reports.os.fsync", side_effect=OSError("disk full")):
            with self.assertRaises(ScienceError):
                compose_narrative(self.workspace, self.template, "narrative.json")
        self.assertEqual(self._spec_files(), [])


if __name__ == "__main__":
    unittest.main()
