import csv
import io
import unittest
from collections import Counter

from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parents[1] / "control_center/lab-notes"
generate = run_path(str(HERE / "build.py"))["generate"]


class LabNotebookTest(unittest.TestCase):
    def test_frozen_tables_and_source_files(self):
        generated = generate()
        for name, content in generated.items():
            self.assertEqual((HERE / name).read_bytes(), content.encode(), name)
        pairs = list(csv.DictReader(io.StringIO(generated["tier1-pairs.csv"])))
        self.assertEqual(Counter((p["native_pass"], p["autocarp_pass"]) for p in pairs),
                         {("1", "1"): 76, ("0", "0"): 100, ("1", "0"): 14, ("0", "1"): 80})
        arms = list(csv.DictReader(io.StringIO(generated["tier1-arms.csv"])))
        for arm, totals in [("native", (90, 116, 8147, 158, 1953.5)),
                            ("revised_plugin", (156, 67, 7697, 204, 1576.7))]:
            selected = [row for row in arms if row["arm"] == arm]
            self.assertEqual(len(selected), 5)
            for key, expected in zip(("passed", "timeout", "calls", "usage_complete", "minutes"), totals):
                self.assertAlmostEqual(sum(float(r[key]) for r in selected), expected)
