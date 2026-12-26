import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evaluation.unseen import mounts


class TargetMountTests(unittest.TestCase):
    def test_spark_interpreter_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            env = root / "runtime/plugin"
            (env / "bin").mkdir(parents=True)
            (env / "pyvenv.cfg").touch()
            executable = root / "usr/bin/python3"
            executable.parent.mkdir(parents=True)
            executable.touch()
            command = env / "bin/python"
            command.symlink_to(executable)
            spec = dict(
                isolation_root=root,
                shared_runtime_paths=[],
                mcp_server=dict(command=command),
            )
            with patch.object(mounts, "SYSTEM", (str(executable),)):
                self.assertEqual(mounts.runtime_paths(spec, "autocarp"), [env])
                self.assertEqual(mounts.runtime_paths(spec, "native"), [])
                spec["mcp_server"]["command"] = executable
                with self.assertRaises(ValueError):
                    mounts.runtime_paths(spec, "autocarp")
                spec["mcp_server"]["command"] = command
            with patch.object(mounts, "SYSTEM", ()), self.assertRaises(ValueError):
                mounts.runtime_paths(spec, "autocarp")

    def test_system_mount_scope(self):
        for path in (
            "/usr/bin/wspasswd",
            "/usr/share/chrony/chrony.keys",
            "/usr/lib/netplan/00-network-manager-all.yaml",
        ):
            self.assertFalse(any(Path(path).is_relative_to(p) for p in mounts.SYSTEM))
