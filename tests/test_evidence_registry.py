"""Unit tests for the prospective arm-neutral evidence registry."""

import json
import tempfile
import unittest
from pathlib import Path

from evaluation.reliability.registry import ContractError, EvidenceRegistry, load_registry


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.source = self.root / "nested" / "source.json"
        self.source.parent.mkdir()
        self.source.write_text(json.dumps({
            "a/b": {"~key": [None, True, 7, 2.5, "text"]},
            "items": [{"v": 1}, {"v": 2}],
            "scalar": False,
        }), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def write_registry(self, **changes):
        data = {
            "schema_version": 1,
            "status": "complete",
            "components": {
                "arbitrary-component": {
                    "parameters": {"path": "nested/source.json", "pointer": "/a~1b/~0key"},
                    "outputs": {"any-role": "nested/source.json"},
                    "replay_outputs": {"another": "nested/source.json"},
                }
            },
            "measurements": {
                "arbitrary-measurement": {
                    "path": "nested/source.json", "pointer": "/a~1b/~0key/1", "unit": "1"
                }
            },
            "plot": {"png": "plot.png", "csv": "plot.csv"},
        }
        data.update(changes)
        (self.root / "completion.json").write_text(json.dumps(data), encoding="utf-8")
        return data

    def test_aliases_nested_pointers_and_exact_types(self):
        self.write_registry()
        reg = load_registry(self.root)
        self.assertIsInstance(reg, EvidenceRegistry)
        self.assertEqual(reg.workspace, self.root)
        self.assertEqual(reg.data["status"], "complete")
        expected = [(0, None), (1, True), (2, 7), (3, 2.5), (4, "text")]
        for index, wanted in expected:
            ref = {"path": "nested/source.json", "pointer": f"/a~1b/~0key/{index}"}
            got = reg.read_ref(ref)
            self.assertEqual(got, wanted)
            self.assertIs(type(got), type(wanted))
        self.assertEqual(reg.read_ref({"path": "nested/source.json", "pointer": "/items/1/v"}), 2)
        result = reg.measurement("arbitrary-measurement")
        self.assertIs(result["value"], True)
        self.assertEqual(result["unit"], "1")
        self.assertEqual(result["path"], str(self.source))
        self.assertEqual(result["pointer"], "/a~1b/~0key/1")
        reg.data["measurements"]["arbitrary-measurement"]["pointer"] = "/scalar"
        self.assertIs(reg.measurement("arbitrary-measurement")["value"], False)

    def test_internal_alias_and_external_whitelist(self):
        self.write_registry()
        alias = self.root / "alias.json"
        alias.symlink_to(self.source)
        reg = load_registry(self.root)
        self.assertEqual(reg.file("alias.json"), self.source)
        outside_dir = tempfile.TemporaryDirectory()
        self.addCleanup(outside_dir.cleanup)
        outside = Path(outside_dir.name).resolve() / "provided.json"
        outside.write_text('{"x": [1, 2]}', encoding="utf-8")
        external_link = self.root / "provided-link.json"
        external_link.symlink_to(outside)
        with self.assertRaises(ContractError):
            reg.file("provided-link.json")
        reg2 = load_registry(self.root, [outside])
        self.assertEqual(reg2.file("provided-link.json", allow_inputs=True), outside)
        self.assertEqual(reg2.read_ref({"path": "provided-link.json", "pointer": "/x/0"}), 1)

    def test_unsafe_paths_and_hidden_symlink_denied(self):
        self.write_registry()
        reg = load_registry(self.root)
        for path in ("", "/etc/passwd", "../x", "a/../b", "a//b", "./a", "a\\b", "a\x00b"):
            with self.assertRaises(ContractError):
                reg.file(path)
        outside_dir = tempfile.TemporaryDirectory()
        self.addCleanup(outside_dir.cleanup)
        outside = Path(outside_dir.name).resolve() / "secret.json"
        outside.write_text('{"secret": 1}', encoding="utf-8")
        hidden = self.root / "nested" / "hidden.json"
        hidden.symlink_to(outside)
        with self.assertRaises(ContractError):
            reg.read_ref({"path": "nested/hidden.json", "pointer": ""})
        self.assertTrue(hidden.is_symlink())

    def test_nonfinite_overflow_and_bad_pointers(self):
        self.write_registry()
        reg = load_registry(self.root)
        for token in ("NaN", "Infinity", "-Infinity", "1e400"):
            bad = self.root / "bad.json"
            bad.write_text('{"x": ' + token + '}', encoding="utf-8")
            with self.assertRaises(ContractError):
                reg.read_ref({"path": "bad.json", "pointer": "/x"})
        for pointer in ("x", "/~2", "/~", "/items/01", "/items/-1", "/items/9", "/missing", "/scalar/x"):
            with self.assertRaises(ContractError):
                reg.read_ref({"path": "nested/source.json", "pointer": pointer})

    def test_shape_errors_and_no_mutation(self):
        original = self.write_registry()
        before = (self.root / "completion.json").read_bytes()
        with self.assertRaises(ContractError):
            load_registry(self.root, [self.root / "does-not-exist"])
        self.assertEqual((self.root / "completion.json").read_bytes(), before)
        bad_registries = [
            {**original, "unknown": 1},
            {**original, "schema_version": True},
            {**original, "status": "done"},
            {**original, "components": {"x": {"parameters": {"path": "x"}, "outputs": {}}}},
            {**original, "measurements": {}},
            {**original, "measurements": {"x": {"path": "x", "pointer": "", "unit": ""}}},
            {**original, "plot": {"png": "x"}},
            {**original, "snapshots": [{"root": "x", "path": "y"}]},
            {**original, "report": {"pdf": "x", "spec": "y", "extra": "z"}},
        ]
        for data in bad_registries:
            (self.root / "completion.json").write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(ContractError):
                load_registry(self.root)
        self.assertEqual((self.root / "completion.json").read_text(), json.dumps(bad_registries[-1]))

    def test_incomplete_empty_and_entry_constraints(self):
        self.write_registry(status="incomplete", components={}, measurements={})
        reg = load_registry(self.root)
        self.assertEqual(reg.data["components"], {})
        entry = self.root / "completion.json"
        entry.unlink()
        entry.symlink_to(self.source)
        with self.assertRaises(ContractError):
            load_registry(self.root)

    def test_duplicate_keys_and_workspace_alias_are_rejected(self):
        self.write_registry()
        alias = self.root.parent / (self.root.name + "-alias")
        alias.symlink_to(self.root, target_is_directory=True)
        self.addCleanup(alias.unlink)
        with self.assertRaises(ContractError):
            load_registry(alias)
        (self.root / "nested/source.json").write_text('{"x": 1, "x": 2}')
        reg = load_registry(self.root)
        with self.assertRaises(ContractError):
            reg.read_ref({"path": "nested/source.json", "pointer": "/x"})


if __name__ == "__main__":
    unittest.main()
