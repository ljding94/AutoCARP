"""Mac ledger checks use local policy text and synthetic decisions only."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from evaluation.unseen import mac
from evaluation.unseen.run import sha


class MacLedgerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        mock = patch.object(Path, "cwd", return_value=root)
        mock.start()
        self.addCleanup(mock.stop)
        self.d = root / "case"
        self.d.mkdir()
        writable = [self.d / k for k in ("workspace", "tmp", "cache", "config")]
        for path in writable:
            path.mkdir()
        settings = root / "runs/mac/runtime/settings.yaml"
        settings.parent.mkdir(parents=True)
        settings.write_text("staged")
        paths = [str(settings)]
        self.plan = {"inventory": {"scopes": {"profile": {"native": paths}}}}
        self.sb = self.d / "actor.sb"
        self.sb.write_text(mac.policy(paths, writable, 23456))
        self.net = dict(
            target="mac_sandbox",
            relay_port=23456,
            policy=sha(self.sb),
            settings=str(settings),
            settings_sha256=sha(settings),
            bench=str(root / "runs/mac/runtime/opencarp/bin/bench"),
            bench_sha256="0c1a4097b1698aeb6d535c8be0ad9ab6e6150b99d641459b748f54b155a52a44",
            listener_errno=1,
            external_errno=1,
            statuses=[403, 403, 200],
        )
        self.peer = dict(
            policy=sha(self.sb),
            kind="pi",
            pid=42,
            birth=2,
            relay_port=23456,
            peer_port=12345,
            decisions=[0, 1],
        )

    def verify(self, actors):
        mac.validate(
            self.d,
            self.net,
            actors,
            [{"expected_readable": True}, {"expected_readable": False}],
            dict(model="profile", arm="native"),
            self.plan,
            dict(tasks=[dict(inputs={})]),
        )

    def test_policy_rebuilt_even_if_hash_updated(self):
        self.verify([self.peer])
        self.sb.write_text(self.sb.read_text() + "(allow network*)")
        self.net["policy"] = self.peer["policy"] = sha(self.sb)
        with self.assertRaises(RuntimeError):
            self.verify([self.peer])

    def test_live_receipts(self):
        self.verify([self.peer, self.peer])
        for actors in (
            [],
            [dict(self.peer, decisions=[0])],
            [dict(self.peer, decisions=[0, 0])],
            [self.peer, dict(self.peer, birth=3)],
            [dict(self.peer, relay_port=23678)],
        ):
            with self.assertRaises(RuntimeError):
                self.verify(actors)

    def test_settings_and_network(self):
        self.net["listener_errno"] = 61
        with self.assertRaises(RuntimeError):
            self.verify([self.peer])
        self.net["listener_errno"] = 1
        Path(self.net["settings"]).write_text("changed")
        with self.assertRaises(RuntimeError):
            self.verify([self.peer])
