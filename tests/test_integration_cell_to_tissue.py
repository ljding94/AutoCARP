"""Real openCARP replay check.

Skipped unless AUTOCARP_INTEGRATION=1 and the pinned simulator environment is
provided through AUTOCARP_OPENCARP_ROOT, AUTOCARP_CARPUTILS_PYTHON, and
AUTOCARP_CARPUTILS_SETTINGS (or CARPUTILS_SETTINGS).
"""

import hashlib
import os
from pathlib import Path
import tempfile
import unittest

from autocarp.recipes.cell_to_tissue import build_plan
from autocarp.runner import execute_plan, replay

FIXTURES = Path(__file__).parent / "fixtures" / "cell_to_tissue"
EXPECTED = {
    "default/tissue/vm.igb": "default/vm.igb",
    "sv_init/tissue/vm.igb": "sv_init/vm.igb",
    "sv_init/INIT.sv": "sv_init/INIT.sv",
    "sv_init/Trace_0.dat": "sv_init/Trace_0.dat",
    "sv_init/tissue/DrouhardRoberge_bcl_500ms.txt": "sv_init/DrouhardRoberge_bcl_500ms.txt",
    "default/tissue/Cai.igb": "cai/default/Cai.igb",
    "sv_init/tissue/Cai.igb": "cai/sv_init/Cai.igb",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@unittest.skipUnless(
    os.environ.get("AUTOCARP_INTEGRATION") == "1",
    "set AUTOCARP_INTEGRATION=1 to run the real openCARP replay",
)
class RealReplayTests(unittest.TestCase):
    def test_cli_plan_run_and_replay_match_pinned_fixtures(self):
        root = os.environ.get("AUTOCARP_OPENCARP_ROOT")
        python = os.environ.get("AUTOCARP_CARPUTILS_PYTHON")
        settings = os.environ.get("AUTOCARP_CARPUTILS_SETTINGS") or os.environ.get(
            "CARPUTILS_SETTINGS"
        )
        if not (root and python and settings):
            self.skipTest("pinned simulator environment is not configured")

        with tempfile.TemporaryDirectory() as temporary:
            runs_dir = Path(temporary) / "runs"
            plan = build_plan(
                run_id="integration",
                opencarp_root=root,
                carputils_python=python,
                carputils_settings=settings,
                stage_timeout_s=120,
            )
            manifest = execute_plan(plan, runs_dir)
            self.assertEqual(manifest["execution_status"], "succeeded")
            self._assert_fixtures(runs_dir / "integration")

            replayed = replay(runs_dir, "integration", new_run_id="integration-replay")
            self.assertEqual(replayed["execution_status"], "succeeded")
            self.assertEqual(replayed["replay_of"], "integration")
            self._assert_fixtures(runs_dir / "integration-replay")

    def _assert_fixtures(self, run_root: Path) -> None:
        for relative, fixture in EXPECTED.items():
            self.assertEqual(
                sha256(run_root / relative),
                sha256(FIXTURES / fixture),
                relative,
            )


if __name__ == "__main__":
    unittest.main()
