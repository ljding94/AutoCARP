import json
import unittest
from graphlib import TopologicalSorter

from autocarp.cli import CONTROL_CENTER


class RoadmapTests(unittest.TestCase):
    def test_work_items_have_a_valid_dependency_graph_and_evidence(self):
        with (CONTROL_CENTER / "roadmap.json").open(encoding="utf-8") as file:
            roadmap = json.load(file)

        self.assertTrue(roadmap["milestone"])
        self.assertTrue(roadmap["goal"])
        items = roadmap["items"]
        self.assertTrue(items)
        by_id = {item["id"]: item for item in items}
        self.assertEqual(len(items), len(by_id), "Work item IDs must be unique")

        for item in items:
            with self.subTest(item=item["id"]):
                self.assertRegex(item["id"], r"^CA-\d+$")
                stage_page = CONTROL_CENTER / "stages" / item["id"].lower() / "index.html"
                self.assertTrue(stage_page.is_file(), f"Missing stage page at {stage_page}")
                for field in ("title", "area", "summary", "acceptance"):
                    self.assertTrue(item[field], field)
                self.assertIn(item["status"], {"ready", "in_progress", "blocked", "planned", "verified"})
                self.assertLessEqual(set(item["depends_on"]), set(by_id))
                if item["status"] in {"ready", "in_progress", "verified"}:
                    self.assertTrue(all(by_id[key]["status"] == "verified" for key in item["depends_on"]))
                if item["status"] == "verified":
                    self.assertTrue(item["evidence"])

        dependencies = {item["id"]: item["depends_on"] for item in items}
        self.assertEqual(set(TopologicalSorter(dependencies).static_order()), set(by_id))
