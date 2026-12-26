import collections
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from evaluation.unseen import five_model as launch, probes, isolate


class LauncherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.a = self.root / "allowed"
        self.b = self.root / "blocked"
        self.a.write_text("positive")
        self.b.write_text("protected")
        self.targets = [("allowed", self.a, True), ("blocked", self.b, False)]

    def test_exact_inventory(self):
        rows = launch.inventory("scored")
        self.assertEqual(
            [r["track"] for r in rows],
            [launch.TRACK_TIER2] * 120 + [launch.TRACK_TIER3] * 120,
        )
        groups = collections.defaultdict(list)
        for r in rows:
            groups[r["model"], r["task_id"]].append((r["trial"], r["arm"]))
        self.assertEqual(len(groups), 60)
        for group in groups.values():
            self.assertEqual([n for n, a in group], [1, 1, 2, 2])
            self.assertEqual({a for _, a in group[:2]}, {"native", "autocarp"})
            self.assertEqual([a for _, a in group[:2]], [a for _, a in group[2:]][::-1])
        for name, size in [("controls", 30), ("smoke", 20)]:
            other = launch.inventory(name)
            self.assertEqual(len(other), size)
            self.assertFalse(
                set(r["task_id"] for r in other) & set(r["task_id"] for r in rows)
            )

    def test_wrapper_faults_and_missing(self):
        with self.assertRaises(subprocess.CalledProcessError):
            probes.verify(["/usr/bin/false"], self.targets)
        self.b.unlink()
        with self.assertRaises(FileNotFoundError):
            probes.verify([], self.targets)

    def test_readable_negative_is_failure(self):
        result = probes.verify([], self.targets)
        self.assertTrue(result[0]["passed"])
        self.assertFalse(result[1]["passed"])

    def test_only_explicit_permission_errors(self):
        for value in ("EPERM", "EACCES", "ENOENT", "EIO", None, "invalid"):
            response = json.dumps([launch.sha(self.a), value])
            with patch(
                "subprocess.run",
                return_value=subprocess.CompletedProcess([], 0, response),
            ):
                if value in ("EPERM", "EACCES"):
                    self.assertTrue(
                        all(p["passed"] for p in probes.verify([], self.targets))
                    )
                else:
                    with self.assertRaises(ValueError):
                        probes.verify([], self.targets)

    def test_protected_copy_constraints(self):
        files = {k: self.root / k for k in ["cache", "checkout", "summary"]}
        for p in files.values():
            p.write_bytes(self.b.read_bytes())
        self.assertEqual(len(isolate.copies(files, self.b, self.root / "project")), 3)
        with self.assertRaises(ValueError):
            isolate.copies(
                dict(files, cache=files["checkout"]), self.b, self.root / "project"
            )
        with self.assertRaises(ValueError):
            isolate.copies(files, self.b, self.root)
        files["cache"].write_text("wrong")
        with self.assertRaises(ValueError):
            isolate.copies(files, self.b, self.root / "project")

    def test_mount_exposure_rejected(self):
        with self.assertRaises(ValueError):
            isolate.validate_mounts([self.root], [self.b], self.root.parent)
        with self.assertRaises(ValueError):
            isolate.validate_mounts([self.a], [], self.root / "elsewhere")

    def test_no_resume_past_incomplete_slot_or_gap(self):
        slots = launch.inventory("scored")
        (self.root / "slot-001").mkdir()
        with self.assertRaisesRegex(ValueError, "gap"):
            launch.prefix(self.root, slots)
        (self.root / "slot-000").mkdir()
        with self.assertRaises(FileNotFoundError):
            launch.prefix(self.root, slots)

    def test_no_release_on_owner_permission_alone(self):
        plan = {"phase": "scored"}
        launch.save(self.root / "plan.json", plan)
        release = dict(
            phase="scored",
            plan_sha256=launch.sha(self.root / "plan.json"),
            approved=True,
            evidence={},
        )
        with self.assertRaisesRegex(ValueError, "approvals"):
            launch.authorize(self.root, plan, release)

    def test_live_requires_strict_execution(self):
        with self.assertRaisesRegex(ValueError, "strict Linux"):
            launch.run_cohort(self.root / "unrestricted", {}, [])
        self.assertFalse((self.root / "unrestricted").exists())

    def test_transport_allowlist(self):
        import http.client
        import socket
        import threading
        import http.server

        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            with (
                http.server.ThreadingHTTPServer(
                    ("127.0.0.1", 0), isolate.Fixture
                ) as fixture,
                isolate.SocketServer(tmp + "/socket", isolate.Transport) as relay,
            ):
                fixture.receipt = "positive"
                relay.destination = fixture.server_address
                relay.model = "stub"
                relay.token = "local-only"
                for server in (fixture, relay):
                    threading.Thread(target=server.serve_forever, daemon=True).start()
                try:
                    for path, body, status in [
                        ("/unrelated", dict(model="stub"), 403),
                        ("/v1/chat/completions", dict(model="wrong"), 403),
                        (
                            "/v1/chat/completions",
                            dict(
                                model="stub",
                                messages=[dict(content=[dict(type="image_url")])],
                            ),
                            403,
                        ),
                        ("/v1/chat/completions", dict(model="stub"), 200),
                    ]:
                        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                            sock.settimeout(3)
                            sock.connect(tmp + "/socket")
                            encoded = json.dumps(body)
                            sock.sendall(
                                f"POST {path} HTTP/1.0\r\nContent-Length: {len(encoded)}\r\n\r\n{encoded}".encode()
                            )
                            response = http.client.HTTPResponse(sock)
                            response.begin()
                            data = response.read()
                            self.assertEqual(response.status, status)
                            if status == 200:
                                self.assertEqual(data, b"positive")
                            response.close()
                finally:
                    relay.shutdown()
                    fixture.shutdown()
