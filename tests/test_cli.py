import io
import json
import unittest
from contextlib import redirect_stdout
from importlib.machinery import ModuleSpec
from unittest.mock import patch

from carpagent.cli import main


class DoctorTests(unittest.TestCase):
    @patch("carpagent.cli.shutil.which", return_value=None)
    @patch("carpagent.cli.importlib.util.find_spec", return_value=None)
    def test_missing_dependencies_produce_a_structured_failure(self, find_spec, which):
        output = io.StringIO()
        with redirect_stdout(output):
            status = main(["doctor", "--json"])

        self.assertEqual(status, 1)
        report = json.loads(output.getvalue())
        self.assertFalse(report["dependencies_detected"])
        self.assertEqual(report["checks"], {"openCARP": None, "bench": None, "carputils": None})
        find_spec.assert_called_once_with("carputils")
        self.assertEqual({call.args[0] for call in which.call_args_list}, {"openCARP", "bench"})

    @patch("carpagent.cli.shutil.which", side_effect=lambda name: "/test/bin/" + name)
    @patch(
        "carpagent.cli.importlib.util.find_spec",
        return_value=ModuleSpec("carputils", None, origin="/test/carputils/__init__.py"),
    )
    def test_detected_dependencies_produce_a_structured_success(self, _find_spec, _which):
        output = io.StringIO()
        with redirect_stdout(output):
            status = main(["doctor", "--json"])

        self.assertEqual(status, 0)
        report = json.loads(output.getvalue())
        self.assertTrue(report["dependencies_detected"])
        self.assertEqual(report["checks"], {
            "openCARP": "/test/bin/openCARP",
            "bench": "/test/bin/bench",
            "carputils": "/test/carputils/__init__.py",
        })
