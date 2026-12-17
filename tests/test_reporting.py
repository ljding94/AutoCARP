import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from autocarp.reporting import BINDING_NOTE, build_report
from autocarp.science import ScienceError


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
GIF = b"GIF89a" + b"\x00" * 32


class ReportingTests(unittest.TestCase):
    def test_pdf_text_preserves_negative_values_micro_units_and_unknown_symbols(self):
        from autocarp.report_document import _text
        self.assertEqual(_text('Vm −86.9 mV; dt 100 µs; dx 500 μm; window 0–200 ms'),
                         'Vm -86.9 mV; dt 100 us; dx 500 um; window 0-200 ms')
        self.assertEqual(_text('x ≤ 2 & y ≥ 1'),'x &lt;= 2 &amp; y &gt;= 1')
        self.assertEqual(_text('λ'),r'\u03bb')

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.spec_dir = self.root / "study"
        self.spec_dir.mkdir()
        self.evidence = self.spec_dir / "evidence"
        self.evidence.mkdir()
        (self.evidence / "figure.png").write_bytes(PNG)
        (self.evidence / "animation.gif").write_bytes(GIF)
        self.measurement = {
            "last_beat": {"apd90_ms": 251.8, "upstroke": True, "note": "stable", "missing": None},
            "escaped/key": {"tilde~name": [10, 20]},
        }
        (self.evidence / "metrics.json").write_text(json.dumps(self.measurement), encoding="utf-8")
        (self.evidence / "manifest.json").write_text('{"run": "r1", "status": "succeeded"}', encoding="utf-8")
        (self.evidence / "replay.json").write_text('{"replayed": true}', encoding="utf-8")
        self.spec = {
            "schema_version": 1,
            "title": "Agent's <report> & interpretation",
            "study_type": "cell",
            "summary": "Agent-authored summary.",
            "methods": ["Measured the recorded trace.", "Second methods paragraph."],
            "results": ["APD90 was reported by the agent."],
            "limitations": ["One pacing rate only."],
            "conclusions": ["The agent interprets the recorded result."],
            "artifacts": [
                {"id": "figure", "label": "Recorded <trace>", "path": "evidence/figure.png", "role": "figure"},
                {"id": "movie", "label": "Replay animation", "path": "evidence/animation.gif", "role": "animation"},
                {"id": "metrics", "label": "Metrics JSON", "path": "evidence/metrics.json", "role": "measurement"},
                {"id": "manifest", "label": "Run manifest", "path": "evidence/manifest.json", "role": "run-manifest"},
                {"id": "replay", "label": "Replay evidence", "path": "evidence/replay.json", "role": "replay-evidence"},
            ],
            "claims": [
                {"label": "APD90", "value": 251.8, "unit": "ms", "source_id": "metrics", "pointer": "/last_beat/apd90_ms"},
                {"label": "escaped", "value": 20, "unit": "1", "source_id": "metrics", "pointer": "/escaped~1key/tilde~0name/1"},
                {"label": "flag", "value": True, "unit": "boolean", "source_id": "metrics", "pointer": "/last_beat/upstroke"},
            ],
        }
        self.spec_path = self.spec_dir / "spec.json"
        self.spec_path.write_text(json.dumps(self.spec, indent=2), encoding="utf-8")
        self.output = self.root / "report"

    def tearDown(self):
        self._tmp.cleanup()

    def fake_render(self, payload_path, output_dir):
        payload = json.loads(Path(payload_path).read_text(encoding="utf-8"))
        output_dir = Path(output_dir)
        self.assertIn("report", payload)
        (output_dir / "report.html").write_text(
            "<html><body>" + payload["report"]["title"] + payload["binding_note"] + "</body></html>",
            encoding="utf-8")
        (output_dir / "report.pdf").write_bytes(b"%PDF-1.4\nfake test pdf\n%%EOF\n")
        return {"argv": ["mocked"], "stdout": "", "stderr": ""}

    def build(self):
        with mock.patch("autocarp.reporting._render", side_effect=self.fake_render):
            return build_report(self.spec_path, self.output)

    def snapshot(self):
        return {str(p.relative_to(self.spec_dir)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.spec_dir.rglob("*") if p.is_file()}

    def rewrite(self, mutate):
        spec = json.loads(self.spec_path.read_text(encoding="utf-8"))
        mutate(spec)
        self.spec_path.write_text(json.dumps(spec), encoding="utf-8")

    def test_valid_report_binds_values_preserves_sources_and_returns_hashes(self):
        before = self.snapshot()
        result = self.build()
        self.assertEqual(result["status"], "rendered")
        self.assertEqual(result["scientific_verification"], "not_performed")
        self.assertEqual(result["binding_note"], BINDING_NOTE)
        self.assertEqual(before, self.snapshot(), "original spec and evidence must remain unchanged")
        self.assertTrue((self.output / "assets/figure.png").is_file())
        self.assertTrue((self.output / "assets/movie.gif").is_file())
        report = json.loads((self.output / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["title"], self.spec["title"])
        self.assertEqual(report["methods"], self.spec["methods"])
        self.assertEqual(report["artifacts"][0]["path"], "evidence/figure.png")
        provenance = json.loads((self.output / "provenance.json").read_text(encoding="utf-8"))
        self.assertEqual(provenance["author"], "agent")
        self.assertEqual(provenance["renderer"], "AutoCARP")
        self.assertEqual(provenance["scientific_verification"], "not_performed")
        self.assertEqual(provenance["autograding"], "not_performed")
        self.assertEqual(provenance["spec"]["sha256"], hashlib.sha256(self.spec_path.read_bytes()).hexdigest())
        self.assertEqual(len(provenance["artifacts"]), 5)
        for artifact in provenance["artifacts"]:
            self.assertTrue(Path(artifact["original_path"]).is_absolute())
            self.assertRegex(artifact["sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(artifact["copied_path"].startswith("assets/"))
        bindings = {item["label"]: item for item in provenance["claim_bindings"]}
        self.assertEqual(bindings["escaped"]["observed_value"], 20)
        self.assertEqual(bindings["flag"]["observed_value"], True)
        self.assertEqual(result["pdf"]["sha256"], hashlib.sha256((self.output / "report.pdf").read_bytes()).hexdigest())
        self.assertEqual(result["html"]["sha256"], hashlib.sha256((self.output / "report.html").read_bytes()).hexdigest())
        self.assertEqual(result["report"]["sha256"], hashlib.sha256((self.output / "report.json").read_bytes()).hexdigest())
        self.assertEqual(result["provenance"]["sha256"], hashlib.sha256((self.output / "provenance.json").read_bytes()).hexdigest())

    def test_existing_output_is_rejected_without_overwrite(self):
        self.output.mkdir()
        marker = self.output / "keep.me"
        marker.write_text("evidence", encoding="utf-8")
        with self.assertRaisesRegex(ScienceError, "already exists"):
            self.build()
        self.assertEqual(marker.read_text(encoding="utf-8"), "evidence")

    def test_value_mismatch_is_rejected_before_output(self):
        self.rewrite(lambda spec: spec["claims"][0].update(value=999.0))
        with self.assertRaisesRegex(ScienceError, "does not match"):
            self.build()
        self.assertFalse(self.output.exists())

    def test_bool_is_not_a_number(self):
        self.rewrite(lambda spec: spec["claims"][0].update(value=True))
        with self.assertRaisesRegex(ScienceError, "does not match"):
            self.build()
        self.assertFalse(self.output.exists())
        # Number supplied for a boolean evidence value must also fail.
        self.rewrite(lambda spec: spec["claims"][0].update(value=251.8))
        self.rewrite(lambda spec: spec["claims"][2].update(value=1))
        with self.assertRaisesRegex(ScienceError, "does not match"):
            self.build()

    def test_nonexistent_pointer_is_rejected(self):
        self.rewrite(lambda spec: spec["claims"][0].update(pointer="/last_beat/nope"))
        with self.assertRaisesRegex(ScienceError, "does not exist"):
            self.build()
        self.assertFalse(self.output.exists())

    def test_path_escape_absolute_and_symlink_are_rejected(self):
        self.rewrite(lambda spec: spec["artifacts"][0].update(path="../outside.png"))
        with self.assertRaisesRegex(ScienceError, "traversal"):
            self.build()
        self.rewrite(lambda spec: spec["artifacts"][0].update(path=str(self.evidence / "figure.png")))
        with self.assertRaisesRegex(ScienceError, "relative POSIX"):
            self.build()
        outside = self.root / "outside.png"
        outside.write_bytes(PNG)
        link = self.spec_dir / "linked.png"
        link.symlink_to(outside)
        self.rewrite(lambda spec: spec["artifacts"][0].update(path="linked.png"))
        with self.assertRaisesRegex(ScienceError, "symlink|escapes"):
            self.build()
        self.assertFalse(self.output.exists())

    def test_unknown_top_level_and_nonfinite_json_are_rejected(self):
        self.rewrite(lambda spec: spec.update(extra="not allowed"))
        with self.assertRaisesRegex(ScienceError, "Unknown top-level"):
            self.build()
        self.spec_path.write_text('{"schema_version": 1, "title": NaN}', encoding="utf-8")
        with self.assertRaisesRegex(ScienceError, "Invalid spec JSON"):
            self.build()
        self.assertFalse(self.output.exists())

    def test_missing_required_role_is_rejected(self):
        def remove_replay(spec):
            spec["artifacts"] = [a for a in spec["artifacts"] if a["role"] != "replay-evidence"]
            spec["claims"] = [c for c in spec["claims"] if c["source_id"] != "replay"]
        self.rewrite(remove_replay)
        with self.assertRaisesRegex(ScienceError, "Missing required artifact roles"):
            self.build()
        self.assertFalse(self.output.exists())
    def test_array_claim_checks_nested_boolean_types(self):
        self.measurement["series"]=[1,2.0,[True,None]]
        (self.evidence/"metrics.json").write_text(json.dumps(self.measurement))
        self.rewrite(lambda spec: spec["claims"].append({"label":"series","value":[1.0,2,[True,None]],"unit":"1","source_id":"metrics","pointer":"/series"}))
        self.build()
        self.output.rename(self.root/"first-report")
        self.rewrite(lambda spec: spec["claims"][-1].update(value=[1,2,[1,None]]))
        with self.assertRaisesRegex(ScienceError,"does not match"):
            self.build()

    def test_report_preserves_exact_agent_spec_and_allows_root_source(self):
        (self.spec_dir/"plan.json").write_text('{"question":"test"}')
        self.rewrite(lambda spec: spec["artifacts"].append({"id":"plan","label":"Agent plan","path":"plan.json","role":"source"}))
        self.output=self.spec_dir/"report"
        self.build()
        self.assertEqual(json.loads((self.output/"report.json").read_text()),json.loads(self.spec_path.read_text()))

    def test_nonfinite_exponent_and_invalid_pointer_escape_are_rejected(self):
        (self.evidence/"metrics.json").write_text('{"unused":1e400}')
        with self.assertRaises(ScienceError):self.build()
        (self.evidence/"metrics.json").write_text(json.dumps(self.measurement))
        self.rewrite(lambda spec: spec["claims"][0].update(pointer="/bad~2escape"))
        with self.assertRaisesRegex(ScienceError,"RFC6901"):
            self.build()


    def test_symlink_output_parent_cannot_modify_an_input_tree(self):
        link=self.spec_dir/'redirect';link.symlink_to(self.evidence,target_is_directory=True)
        self.output=link/'new-report'
        with self.assertRaisesRegex(ScienceError,'inside an input'):
            self.build()
        self.assertFalse((self.evidence/'new-report').exists())


class RealRendererSmokeTest(unittest.TestCase):
    """Optional integration check; uses the configured reportlab Python."""

    def test_real_renderer_smoke(self):
        configured = os.environ.get("AUTOCARP_CARPUTILS_PYTHON")
        if not configured or not Path(configured).is_file():
            self.skipTest("AUTOCARP_CARPUTILS_PYTHON is not configured")
        import base64
        import struct
        import zlib
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        smoke = Path(temporary.name)
        spec_dir = smoke / "spec"
        output = smoke / "report-test"
        if output.exists():
            import shutil
            shutil.rmtree(output)
        spec_dir.mkdir(parents=True, exist_ok=True)
        evidence = spec_dir / "evidence"
        evidence.mkdir(exist_ok=True)
        def chunk(kind,data):
            return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
        valid_png=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',1,1,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(b'\x00\xff\xff\xff'))+chunk(b'IEND',b'')
        expected = {
            "figure.png": valid_png,
            "metrics.json": b'{"value": 2.5}',
            "manifest.json": b'{"status": "succeeded"}',
            "replay.json": b'{"ok": true}',
        }
        for name, data in expected.items():
            target = evidence / name
            if not target.exists():
                target.write_bytes(data)
            elif target.read_bytes() != data:
                self.fail(f"refusing to replace unexpected smoke evidence: {target}")
        spec = {
            "schema_version": 1, "title": "Real renderer smoke", "study_type": "cell",
            "summary": "Smoke only.", "methods": ["Check rendering."],
            "results": ["Value bound."], "limitations": ["Not science."],
            "conclusions": ["Renderer path exercised."],
            "artifacts": [
                {"id": "fig", "label": "Figure", "path": "evidence/figure.png", "role": "figure"},
                {"id": "metrics", "label": "Metrics", "path": "evidence/metrics.json", "role": "measurement"},
                {"id": "manifest", "label": "Manifest", "path": "evidence/manifest.json", "role": "run-manifest"},
                {"id": "replay", "label": "Replay", "path": "evidence/replay.json", "role": "replay-evidence"},
            ],
            "claims": [{"label": "Value", "value": 2.5, "unit": "1", "source_id": "metrics", "pointer": "/value"}],
        }
        spec_path = spec_dir / "spec.json"
        if not spec_path.exists():
            spec_path.write_text(json.dumps(spec), encoding="utf-8")
        elif json.loads(spec_path.read_text(encoding="utf-8")) != spec:
            self.fail(f"refusing to replace unexpected smoke spec: {spec_path}")
        result = build_report(spec_path, output)
        self.assertEqual(result["status"], "rendered")
        self.assertTrue((output / "report.pdf").read_bytes().startswith(b"%PDF"))
        self.assertIn(BINDING_NOTE, (output / "report.html").read_text(encoding="utf-8"))
        self.assertEqual(result["scientific_verification"], "not_performed")



if __name__ == "__main__":
    unittest.main()
