"""Offline positive and adversarial resume fixtures. No Pi or Spark required."""

import tempfile
from pathlib import Path
from unittest import TestCase, mock

from evaluation.unseen import five_model as f
from evaluation.unseen import mounts


class LedgerTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.slots = f.inventory("scored")
        self.model = self.slots[0]["model"]
        self.task = {"id": self.slots[0]["task_id"], "inputs": {}}
        self.plan = dict(
            phase="scored",
            slots=self.slots,
            inventory={"mount": "frozen"},
            runtime={self.model: "reviewed-runtime"},
            profiles={self.model: f.digest({})},
            source={},
            reference_hashes={},
            task_inputs={s["task_id"]: {} for s in self.slots},
            task_hashes={
                s["task_id"]: f.digest([dict(id=s["task_id"], inputs={})])
                for s in self.slots
            },
            plugin_files={self.model: "/fixture/plugin.py"},
            protected={self.model: {a: ["/hidden"] for a in ["native", "autocarp"]}},
        )
        f.save(self.root / "plan.json", self.plan)
        ev = self.root / "evidence"
        ev.mkdir()
        pins = {}
        for key in [
            "tier1_verified",
            "runtime",
            "isolation",
            "parity",
            "pi_profiles",
            "review",
            "smoke",
            "controls",
            "owner_protocol",
        ]:
            p = ev / (key + ".json")
            f.save(
                p,
                dict(
                    passed=True,
                    unique_slots=108,
                    inventory_sha256=f.digest(self.plan["inventory"]),
                    profiles=f.PROFILES,
                    matches={t["id"]: True for t in f.designs(f.PHASES["scored"])},
                ),
            )
            pins[key] = f.sha(p)
        self.release = dict(
            phase="scored",
            approved=True,
            evidence=pins,
            plan_sha256=f.sha(self.root / "plan.json"),
        )
        self.pin = self.save_release()
        self.identity = f.binding(self.root, self.plan, self.pin)
        self.done = []
        self.add_slot()

    def save_release(self):
        p = self.root / "release.json"
        p.unlink(missing_ok=True)
        f.save(p, self.release)
        return f.sha(p)

    def add_slot(self, timeout=False):
        i = len(self.done)
        s = self.slots[i]
        start = f.start_record(self.identity, i, s, self.done)
        folder = self.root / f"slot-{i:03d}"
        c = folder / "cohort"
        d = c / "pi" / s["task_id"] / f"trial-{s['trial']}" / s["arm"]
        d.mkdir(parents=True)
        self.d = d
        ws = d / "workspace"
        ws.mkdir()
        (ws / "task.md").write_text("task")
        (ws / "partial.igb" if timeout else ws / "figure.csv").write_bytes(b"original")
        if not timeout:
            (ws / "answer.json").write_text("{}")
        (c / "config").mkdir()
        (c / "config/models.json").write_text("{}")
        f.save(folder / "started.json", start)
        protocol = dict(
            model=self.model,
            model_id=self.model.split("/")[1],
            profile_sha256=f.digest({}),
            runtime_identity="reviewed-runtime",
            slot_trial=s["trial"],
            arms=[s["arm"]],
            tracks=[s["track"]],
            trials=1,
            planned_attempts=1,
            track_planned_attempts={s["track"]: 1},
            per_task_seconds={s["task_id"]: s["seconds"]},
            max_tools_per_attempt=120,
            repeated_calls_limit=8,
            automatic_retries=False,
            manual_help=False,
            input_hashes={},
            reference_hashes={},
            evaluator_hashes={},
            tasks=[dict(id=s["task_id"], inputs={})],
        )
        f.save(c / "protocol.json", protocol)
        (d / "events.jsonl").write_text("fixture")
        row = dict(
            **s,
            case_path=str(d.relative_to(c)),
            passed=not timeout,
            failure_class="timed_out" if timeout else "accepted",
            duration_s=300 if timeout else 1,
            events_sha256=f.sha(d / "events.jsonl"),
            checks={"isolation_probes": True},
        )
        f.save(c / "summary.json", dict(protocol=protocol, cases=[row]))
        f.save(d / "verdict.json", row)
        f.save(c / "input-integrity.json", dict(passed=True, before={}, after={}))
        f.save(
            c / "run-status.json",
            dict(
                state="complete_awaiting_review",
                model=protocol["model_id"],
                planned=1,
                completed=1,
            ),
        )
        f.save(
            d / "cleanup.json",
            dict(passed=True, remaining=[], case_processes_alive_at_agent_exit=False),
        )
        positives = ["workspace_task"] + (
            ["plugin_runtime"] if s["arm"] == "autocarp" else []
        )
        probes = [
            dict(
                target=k,
                source_path=str(ws / "task.md")
                if k == "workspace_task"
                else self.plan["plugin_files"][self.model],
                actual_readable=True,
                expected_readable=True,
                evidence="matching_bytes",
                passed=True,
            )
            for k in positives
        ]
        probes.extend(
            dict(
                target="blocked",
                source_path=str(p),
                actual_readable=False,
                expected_readable=False,
                evidence="EPERM",
                passed=True,
            )
            for p in [
                "/hidden",
                c / "protocol.json",
                c / "_sibling_sentinel/secret.txt",
            ]
        )
        probes.append(
            dict(
                target="network_namespace",
                network=2,
                host_network=1,
                interfaces=["lo"],
                listener_errno=111,
                external_errno=101,
                statuses=[403, 403, 200],
                passed=True,
            )
        )
        f.save(d / "isolation-probes.json", probes)
        (d / "actor-network.jsonl").write_text(
            '{"host_network":1,"network":3,"processes":[{"kind":"pi","network":3}]}\n'
        )
        f.seal_workspace(folder, s)
        f.save(folder / "receipt.json", f.inspect_slot(folder, start, self.plan))
        self.done.append(f.sha(folder / "receipt.json"))

    def test_contiguous_prefix(self):
        self.assertEqual(f.prefix(self.root, self.slots, self.pin), self.done)
        self.add_slot()
        self.assertEqual(f.prefix(self.root, self.slots, self.pin), self.done)
        self.assertEqual(
            f.load(self.root / "slot-001/started.json")["previous"], self.done[0]
        )

    def test_full_model_tier_resume(self):
        for _ in range(23):
            self.add_slot()
        self.assertEqual(f.prefix(self.root, self.slots, self.pin), self.done)
        (self.d / "workspace/answer.json").write_text("changed")
        with self.assertRaisesRegex(ValueError, "workspace artifacts"):
            f.prefix(self.root, self.slots, self.pin)

    def test_positive_substitution_and_duplicates(self):
        self.add_slot()
        folder = self.root / "slot-001"
        start = f.load(folder / "started.json")
        path = self.d / "isolation-probes.json"
        original = f.load(path)
        for kind in ["wrong", "duplicate_path", "duplicate_label", "duplicate_record"]:
            with self.subTest(kind=kind):
                from copy import deepcopy

                rows = deepcopy(original)
                if kind == "wrong":
                    rows[0]["source_path"] = "/wrong"
                elif kind == "duplicate_path":
                    rows[1]["source_path"] = rows[0]["source_path"]
                elif kind == "duplicate_label":
                    rows[1]["target"] = rows[0]["target"]
                else:
                    rows.insert(0, rows[0])
                path.unlink()
                f.save(path, rows)
                with self.assertRaisesRegex(ValueError, "positive label"):
                    f.inspect_slot(folder, start, self.plan)

    def test_workspace_artifact_drift(self):
        ws = self.d / "workspace"
        for name in ["answer.json", "figure.csv", "new-file"]:
            path = ws / name
            old = path.read_bytes() if path.exists() else None
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "workspace artifacts"):
                f.prefix(self.root, self.slots, self.pin)
            path.unlink()
            if old is not None:
                with self.assertRaisesRegex(ValueError, "workspace artifacts"):
                    f.prefix(self.root, self.slots, self.pin)
                path.write_bytes(old)
        self.assertEqual(f.prefix(self.root, self.slots, self.pin), self.done)

    def test_partial_timeout_is_sealed_without_regrading(self):
        self.add_slot(timeout=True)
        label = self.d / "verdict.json"
        before = label.read_bytes()
        self.assertEqual(f.prefix(self.root, self.slots, self.pin), self.done)
        manifest = f.load(self.root / "slot-001/artifacts.json")
        self.assertIn("partial.igb", manifest["files"])
        self.assertNotIn("answer.json", manifest["files"])
        self.assertGreater(manifest["hash_time_ns"], 0)
        self.assertEqual(f.load(label)["duration_s"], 300)
        self.assertFalse(f.load(label)["passed"])
        (self.d / "workspace/partial.igb").unlink()
        with self.assertRaisesRegex(ValueError, "workspace artifacts"):
            f.prefix(self.root, self.slots, self.pin)
        self.assertEqual(before, label.read_bytes())

    def test_missing_or_changed_evidence(self):
        for p in [
            self.root / "slot-000/started.json",
            self.root / "slot-000/cohort/protocol.json",
            self.d / "isolation-probes.json",
            self.d / "actor-network.jsonl",
        ]:
            with self.subTest(path=p):
                old = p.read_bytes()
                p.unlink()
                with self.assertRaises(FileNotFoundError):
                    f.prefix(self.root, self.slots, self.pin)
                p.write_bytes(old + b" ")
                with self.assertRaises(ValueError):
                    f.prefix(self.root, self.slots, self.pin)
                p.write_bytes(old)

    def test_different_runtime_even_when_resealed(self):
        folder = self.root / "slot-000"
        receipt = f.load(folder / "receipt.json")
        for name in ["cohort/protocol.json", "cohort/summary.json"]:
            p = folder / name
            obj = f.load(p)
            obj.get("protocol", obj)["runtime_identity"] = "different-runtime"
            p.unlink()
            f.save(p, obj)
            receipt["evidence"][name] = f.sha(p)
        (folder / "receipt.json").unlink()
        f.save(folder / "receipt.json", receipt)
        with self.assertRaisesRegex(ValueError, "protocol mismatch"):
            f.prefix(self.root, self.slots, self.pin)

    def test_cross_plan_and_release(self):
        self.release["review_id"] = "second"
        with self.assertRaisesRegex(ValueError, "start mismatch"):
            f.prefix(self.root, self.slots, self.save_release())
        p = self.root / "plan.json"
        p.unlink()
        f.save(p, dict(self.plan, revision=2))
        self.release["plan_sha256"] = f.sha(p)
        with self.assertRaisesRegex(ValueError, "start mismatch"):
            f.prefix(self.root, self.slots, self.save_release())

    def test_no_availability_bypass(self):
        with self.assertRaisesRegex(ValueError, "strict Linux"):
            f.run_cohort(self.root / "case", {}, [], check_availability=False)

    def test_mount_and_reference_mutations(self):
        raw = self.root / "raw"
        runtime = self.root / "runtime"
        for path in (raw, runtime):
            path.mkdir()
            (path / "sample").write_bytes(b"abc")
        fixture = dict(
            references=raw,
            specs={
                "m": dict(
                    shared_runtime_paths=[runtime],
                    mcp_server=dict(command=runtime / "bin/server"),
                    pi=dict(binary=runtime / "sample"),
                    protected_copies={},
                )
            },
        )
        (runtime / "bin").mkdir()
        (runtime / "bin/server").touch()
        with (
            mock.patch.object(mounts, "SYSTEM", ()),
            mock.patch.object(mounts, "BWRAP", runtime / "sample"),
        ):
            baseline = mounts.measure(fixture)
            for path in (raw, runtime):
                (path / "sample").write_bytes(b"def")
                self.assertNotEqual(baseline, mounts.measure(fixture))
                (path / "sample").write_bytes(b"abc")
                self.assertEqual(baseline, mounts.measure(fixture))
