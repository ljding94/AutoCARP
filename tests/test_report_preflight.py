import json
from unittest import mock

from autocarp.report_preflight import check_report_spec


def _fixture(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "figure.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"figure")
    (source / "measurement.json").write_text('{"intensity": 12.5}', encoding="utf-8")
    (source / "run-manifest.json").write_text('{"run": "r1"}', encoding="utf-8")
    (source / "replay-evidence.json").write_text('{"replayed": true}', encoding="utf-8")
    spec = {
        "schema_version": 1,
        "title": "Preflight test",
        "study_type": "cell",
        "summary": "Synthetic fixture.",
        "methods": ["Synthetic method."],
        "results": ["Synthetic result."],
        "limitations": ["Synthetic limitation."],
        "conclusions": ["Synthetic conclusion."],
        "artifacts": [
            {"id": "figure", "label": "Figure", "path": "source/figure.png", "role": "figure"},
            {"id": "measurement", "label": "Measurement", "path": "source/measurement.json", "role": "measurement"},
            {"id": "manifest", "label": "Manifest", "path": "source/run-manifest.json", "role": "run-manifest"},
            {"id": "replay", "label": "Replay", "path": "source/replay-evidence.json", "role": "replay-evidence"},
        ],
        "claims": [
            {"label": "Intensity", "value": 12.5, "unit": "a.u.",
             "source_id": "measurement", "pointer": "/intensity"},
        ],
    }
    path = tmp_path / "report-spec.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    return path, source


import tempfile
import unittest


class ReportPreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        from pathlib import Path
        self.root = Path(tmp.name)

    def test_missing_artifact_and_mismatched_claim_are_both_reported(self):
        tmp_path = self.root
        spec_path, source = _fixture(tmp_path)
        (source / "figure.png").unlink()
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        spec["claims"][0]["value"] = 99
        spec_path.write_text(json.dumps(spec), encoding="utf-8")

        result = check_report_spec(spec_path, check_renderer=False)

        assert result["valid"] is False
        assert result["ready"] is False
        assert result["scientific_verification"] == "not_performed"
        codes = {issue["code"] for issue in result["issues"]}
        assert "ARTIFACT_MISSING" in codes
        assert "CLAIM_BINDING" in codes
        assert any(issue["path"] == "/artifacts/0/path" for issue in result["issues"])
        assert any(issue["path"] == "/claims/0/value" for issue in result["issues"])


    def test_malformed_root_returns_canonical_issue(self):
        tmp_path = self.root
        spec_path = tmp_path / "bad.json"
        spec_path.write_text("[]", encoding="utf-8")
        result = check_report_spec(spec_path, check_renderer=False)
        assert result["valid"] is False
        assert result["issues"][0]["code"] == "SPEC_INVALID"
        assert result["issues"][0]["path"] == ""


    def test_existing_output_is_preserved(self):
        tmp_path = self.root
        spec_path, _ = _fixture(tmp_path)
        output = tmp_path / "report-v1"
        output.mkdir()
        marker = output / "keep.txt"
        marker.write_text("keep", encoding="utf-8")
        before = {str(p.relative_to(tmp_path)): p.read_bytes()
                  for p in tmp_path.rglob("*") if p.is_file()}

        result = check_report_spec(spec_path, output)

        assert result["ready"] is False
        assert any(issue["code"] == "OUTPUT_EXISTS" for issue in result["issues"])
        assert marker.read_text(encoding="utf-8") == "keep"
        after = {str(p.relative_to(tmp_path)): p.read_bytes()
                 for p in tmp_path.rglob("*") if p.is_file()}
        assert before == after


    def test_valid_fixture_is_ready_and_sources_unchanged(self):
        tmp_path = self.root
        spec_path, source = _fixture(tmp_path)
        paths = [spec_path, *source.iterdir()]
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in paths}

        with mock.patch("autocarp.report_preflight._check_renderer",
                        return_value={"checked": True, "ready": True, "python": "python",
                                      "reportlab_version": "4.4.5", "message": "ok"}):
            result = check_report_spec(spec_path, tmp_path / "fresh-output")

        assert result["valid"] is True
        assert result["ready"] is True
        assert result["issues"] == []
        assert result["artifact_count"] == 4
        assert result["claim_count"] == 1
        assert before == {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in paths}
        assert not (tmp_path / "fresh-output").exists()


    def test_renderer_unavailable_has_actionable_diagnostic(self):
        tmp_path = self.root
        spec_path, _ = _fixture(tmp_path)
        failed = mock.Mock(returncode=1, stdout="", stderr="No module named reportlab")
        with mock.patch("autocarp.report_preflight.subprocess.run", return_value=failed) as run:
            result = check_report_spec(spec_path)

        assert result["valid"] is True
        assert result["ready"] is False
        assert result["renderer"]["checked"] is True
        assert "AUTOCARP_REPORT_PYTHON" in result["renderer"]["message"]
        assert run.call_args.kwargs["env"]["PYTHONDONTWRITEBYTECODE"] == "1"
        assert run.call_args.kwargs["timeout"] == 10


    def test_renderer_check_can_be_skipped(self):
        tmp_path = self.root
        spec_path, _ = _fixture(tmp_path)
        with mock.patch("autocarp.report_preflight.subprocess.run") as run:
            result = check_report_spec(spec_path, check_renderer=False)
        assert result["renderer"]["checked"] is False
        assert "not performed" in result["renderer"]["message"]
        run.assert_not_called()
