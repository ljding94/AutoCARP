import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from evaluation.multimodel.scout import prepare


class ScoutPreparationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_standalone_build(self):
        template = self.root / "tool.jinja"
        template.write_text("fixture")
        target = self.root / "payload"
        with self.assertRaises(ValueError):
            prepare.assemble(target, template)
        with patch.object(prepare, "TEMPLATE", prepare.sha(template)):
            prepare.assemble(target, template)
            with self.assertRaises(FileExistsError):
                prepare.assemble(target, template)
        source = (target / "tier1.py").read_text()
        compile(source, "tier1.py", "exec")
        self.assertIn("gate(Path(__file__)", source)
        self.assertIn("check_reference(plan, load(REFERENCE))", source)
        self.assertIn("automatic_retries=False", source)
        self.assertEqual(
            json.loads((target / "scout/selection.json").read_text())["endpoint"],
            "http://127.0.0.1:18032/v1",
        )
        with self.assertRaises(FileNotFoundError):
            prepare.gate(target)

    def test_pilot_accepts_four_scientific_failures_but_rejects_broken_isolation(self):
        root = self.root
        (root / "input-integrity.json").write_text('{"passed":true}')
        rows = []
        for i, (task, arm) in enumerate(
            [
                ("cell-450", "native"),
                ("cell-450", "revised_plugin"),
                ("slab-dt10", "revised_plugin"),
                ("slab-dt10", "native"),
            ]
        ):
            d = root / str(i)
            d.mkdir()
            (d / "events.jsonl").write_text("fixture")
            (d / "isolation-probes.json").write_text(
                json.dumps(
                    [
                        dict(target=k, passed=True)
                        for k in ("arm_plugin", "hidden_reference", "grader")
                    ]
                )
            )
            case = dict(
                task_id=task,
                arm=arm,
                case_path=str(i),
                model=prepare.PROVIDER + "/" + prepare.MODEL,
                trial=1,
                tool_calls=1,
                execution_integrity=dict(cleanup_passed=True),
                checks=dict(
                    valid_timing=True,
                    project_isolation_selftest=True,
                    inputs_unchanged=True,
                    raw_science=False,
                ),
                events_sha256=prepare.sha(d / "events.jsonl"),
                passed=False,
            )
            rows.append(case)
            (d / "verification.json").write_text(json.dumps(case))
        prepare.validate_pilot(root, rows)
        (d / "isolation-probes.json").write_text("[]")
        with self.assertRaises(ValueError):
            prepare.validate_pilot(root, rows)

    def test_corrupt_shard(self):
        model = self.root / "model"
        model.mkdir()
        (model / "a").write_bytes(b"a")
        (self.root / "weights.json").write_text(
            json.dumps({"a": dict(size=1, sha256=hashlib.sha256(b"a").hexdigest())})
        )
        with patch.object(prepare, "HERE", self.root):
            prepare.verify(model)
            (model / "a").write_bytes(b"b")
            with self.assertRaises(ValueError):
                prepare.verify(model)
