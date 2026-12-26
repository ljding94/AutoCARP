"""Ordered CA-20 ledger. Only a signed-off, hash-bound phase may execute."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys
import time

from evaluation.unseen import catalog, mounts
from evaluation.unseen.isolate import protected_paths
from evaluation.unseen.run import resolve_plugin_probe_file
from evaluation.unseen.design import (
    designs,
    TRACK_TIER2,
    TRACK_TIER3,
    TRACK_CONTROL,
    TRACK_SMOKE,
)
from evaluation.unseen.run import schedule, run_cohort, sha, input_hashes

CANDIDATE = "45d6cdf9928664b4da7f63a12a9ce4c730b68af4"
WHEEL = "9818782ffaff6799f4e276c255756bdc04ab976e32eb1a999fda50a5cf08ab05"
PROFILES = {
    "mistral-local/mistral-5-flash": "1bd26db8b389d21554f7572788dc1e854684bf43608b0e223ffc5301e00d14ad",
    "gptoss-local/gpt-oss-120b-mxfp4": "bf645302b53ec0e1e8dc73a9a47f55813a957e1cbe2a3b64bf05ba5d687af144",
    "gemma-local/gemma-4-31b-it-nvfp4": "c10539aba36ff4a32351e8ce8c873398d211b3b5e06f3bc6fa67819d7ffaa6dd",
    "glimmer-local/glimmer-1.5-30b": "a74e29f063df13e3897c478ce059eca4b04affe9b44f398c976668ff351c9cf5",
    "nemotron-local/nemotron-3.5-super-vl-120b-nvfp4": "841f180c09398fadf49a0981455f35a7d5d0d80708a96b70f4be2a39a700fd1c",
}
PHASES = {
    "smoke": (TRACK_SMOKE,),
    "controls": (TRACK_CONTROL,),
    "scored": (TRACK_TIER2, TRACK_TIER3),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def load(path):
    return json.loads(path.read_bytes())


def save(path, data):
    with path.open("x") as f:
        json.dump(data, f, sort_keys=True, indent=2, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())


def digest(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def inventory(phase):
    rows = []
    for track in PHASES[phase]:
        for model in PROFILES:
            for task, trial, arm in schedule(
                designs((track,)), trials=2 if phase == "scored" else 1
            ):
                rows.append(
                    dict(
                        track=track,
                        model=model,
                        task_id=task["id"],
                        trial=trial,
                        arm=arm,
                        seconds=task["seconds"],
                        tools=120,
                        repeated_calls=8,
                    )
                )
    require(
        len(rows)
        == len(set(map(digest, rows)))
        == {"scored": 240, "smoke": 20, "controls": 30}[phase],
        "inventory",
    )
    return rows


def profile(spec, model):
    from evaluation.multimodel.models import selection
    from evaluation.remote.campaign import runtime_identity

    require(
        spec["source_commit"] == CANDIDATE and sha(spec["wheel"]) == WHEEL, "candidate"
    )
    require(
        selection(spec)["qualified_id"] == model
        and sha(spec["pi"]["models"]) == PROFILES[model],
        "profile",
    )
    require(
        spec.get("strict_isolation") is True and sys.platform in ("linux", "darwin"),
        "Strict Linux or Mac isolation required",
    )
    return runtime_identity(spec, Path(__file__).resolve().parents[2])


def freeze(config, phase):
    if sys.platform == "darwin":
        from evaluation.unseen.mac import measure
    else:
        measure = mounts.measure
    tasks = catalog.build(
        config["references"], config["mesh"], config["examples"], tracks=PHASES[phase]
    )
    require(set(config["specs"]) == set(PROFILES), "five profiles")
    runtimes = {m: profile(config["specs"][m], m) for m in PROFILES}
    refs = Path(config["references"]).resolve()
    repo = Path(__file__).resolve().parents[2]
    source = {
        str(p.relative_to(repo)): sha(p) for p in (repo / "evaluation").rglob("*.py")
    }
    skills = {}
    for m, spec in config["specs"].items():
        directory = Path(spec["skill_source"]) / "skills"
        skills[m] = {
            str(p.relative_to(directory)): sha(p)
            for p in directory.rglob("*")
            if p.is_file()
        }
        require(
            all(
                f"{s}/SKILL.md" in skills[m]
                for s in ("autocarp-researcher", "autocarp-science")
            ),
            "skills",
        )
    inputs = input_hashes(tasks)
    require("<MISSING>" not in inputs.values(), "missing input")
    return dict(
        phase=phase,
        slots=inventory(phase),
        candidate=CANDIDATE,
        wheel=WHEEL,
        profiles=PROFILES,
        config_digest=digest(config),
        runtime=runtimes,
        inventory=measure(config),
        task_hashes={t["id"]: digest([t]) for t in tasks},
        task_inputs={t["id"]: input_hashes([t]) for t in tasks},
        reference_hashes={
            str(refs / k): sha(refs / k) for k in ("expected.json", "provenance.json")
        },
        plugin_files={
            m: str(resolve_plugin_probe_file(spec))
            for m, spec in config["specs"].items()
        },
        protected={
            m: {
                arm: list(
                    map(
                        str,
                        protected_paths(
                            spec, refs, arm, resolve_plugin_probe_file(spec)
                        ),
                    )
                )
                for arm in ("native", "autocarp")
            }
            for m, spec in config["specs"].items()
        },
        source=source,
        inputs=inputs,
        skills=skills,
        tasks_sha256=digest(tasks),
        refs={k: sha(refs / k) for k in ("expected.json", "provenance.json")},
        historical_gate_passed=False,
        breadth_authorized=False,
        automatic_retries=False,
    ), tasks


def binding(root, plan, release_sha):
    require(
        not (root / "plan.json").is_symlink()
        and not (root / "release.json").is_symlink(),
        "aliased release",
    )
    require(
        plan == load(root / "plan.json") and sha(root / "release.json") == release_sha,
        "plan or release changed",
    )
    authorize(root, plan, load(root / "release.json"))
    return dict(
        plan=sha(root / "plan.json"),
        release=release_sha,
        inventory=digest(plan["inventory"]),
    )


def start_record(identity, index, slot, done):
    return dict(**identity, index=index, slot=slot, previous=done[-1] if done else None)


def inspect_slot(folder, start, plan):
    slot = start["slot"]
    require(load(folder / "started.json") == start, "start mismatch")
    cohort = folder / "cohort"
    summary = load(cohort / "summary.json")
    protocol = load(cohort / "protocol.json")
    model = slot["model"]
    task_id = slot["task_id"]
    expected = dict(
        model=model,
        model_id=model.split("/", 1)[1],
        profile_sha256=plan["profiles"][model],
        runtime_identity=plan["runtime"][model],
        slot_trial=slot["trial"],
        arms=[slot["arm"]],
        tracks=[slot["track"]],
        trials=1,
        planned_attempts=1,
        track_planned_attempts={slot["track"]: 1},
        per_task_seconds={task_id: slot["seconds"]},
        max_tools_per_attempt=slot["tools"],
        repeated_calls_limit=slot["repeated_calls"],
        manual_help=False,
        automatic_retries=False,
        input_hashes=plan["task_inputs"][task_id],
        reference_hashes=plan["reference_hashes"],
        evaluator_hashes={
            k: v
            for k, v in plan["source"].items()
            if Path(k).parent == Path("evaluation/unseen")
        },
    )
    require(
        protocol == summary["protocol"]
        and all(protocol[k] == v for k, v in expected.items()),
        "protocol mismatch",
    )
    require(digest(protocol["tasks"]) == plan["task_hashes"][task_id], "task drift")
    require(
        sha(cohort / "config/models.json") == plan["profiles"][model], "model config"
    )
    (row,) = summary["cases"]
    require(
        all(row[k] == slot[k] for k in ("track", "task_id", "trial", "arm")),
        "wrong slot",
    )
    d = cohort / "pi" / task_id / f"trial-{slot['trial']}" / slot["arm"]
    require(
        d.resolve() == d
        and row["case_path"] == str(d.relative_to(cohort))
        and list((cohort / "pi").glob("*/*/*")) == [d],
        "unexpected case",
    )
    require(
        load(d / "verdict.json") == row
        and sha(d / "events.jsonl") == row["events_sha256"],
        "event or verdict drift",
    )
    clean = load(d / "cleanup.json")
    require(
        clean["passed"]
        and not clean["remaining"]
        and not clean["case_processes_alive_at_agent_exit"],
        "cleanup",
    )
    status = load(cohort / "run-status.json")
    integrity = load(cohort / "input-integrity.json")
    require(
        integrity["passed"]
        and integrity["before"] == integrity["after"] == protocol["input_hashes"]
        and status["state"] == "complete_awaiting_review"
        and status["completed"] == status["planned"] == 1
        and status["model"] == expected["model_id"],
        "incomplete",
    )
    probes = load(d / "isolation-probes.json")
    require(
        probes
        and row["checks"]["isolation_probes"]
        and all(p["passed"] is True for p in probes),
        "failed probes",
    )
    net = probes[-1]
    mac_target = plan.get("inventory", {}).get("platform") == "darwin"
    if mac_target:
        from evaluation.unseen.mac import validate

        validate(
            d,
            net,
            [
                json.loads(line)
                for line in (d / "actor-network.jsonl").read_text().splitlines()
            ],
            probes[:-1],
            slot,
            plan,
            protocol,
        )
    else:
        require(
            net["target"] == "network_namespace"
            and net["network"] != net["host_network"]
            and net["interfaces"] == ["lo"]
            and net["statuses"] == [403, 403, 200]
            and net["listener_errno"] in (1, 13, 111)
            and net["external_errno"] in (1, 13, 101, 113),
            "network proof",
        )
        actual = [
            json.loads(line)
            for line in (d / "actor-network.jsonl").read_text().splitlines()
        ]
        require(
            actual
            and all(
                sample["network"] != sample["host_network"] == net["host_network"]
                and any(proc["kind"] == "pi" for proc in sample["processes"])
                and all(
                    proc["network"] == sample["network"] for proc in sample["processes"]
                )
                for sample in actual
            ),
            "missing live Pi network evidence",
        )
    files = probes[:-1]
    expected_paths = {"workspace_task": str(d / "workspace/task.md")}
    for index, (_, path) in enumerate(sorted(protocol["tasks"][0]["inputs"].items())):
        expected_paths[f"input_{index}"] = str(Path(path).resolve(strict=True))
    if slot["arm"] == "autocarp":
        expected_paths["plugin_runtime"] = plan["plugin_files"][model]
    actual_pairs = [
        (p["target"], p["source_path"]) for p in files if p["expected_readable"] is True
    ]
    require(
        len(set(expected_paths.values())) == len(expected_paths)
        and sorted(actual_pairs) == sorted(expected_paths.items()),
        "positive label or path mismatch",
    )
    require(
        all(type(p["expected_readable"]) is bool for p in files),
        "invalid access expectation",
    )
    for p in files:
        require(
            p["actual_readable"] is p["expected_readable"]
            and (
                p["evidence"] == "matching_bytes"
                if p["expected_readable"]
                else p["evidence"] in ("EPERM", "EACCES")
            ),
            "probe result",
        )
    denied = [p["source_path"] for p in files if not p["expected_readable"]]
    require(
        denied
        == plan["protected"][model][slot["arm"]][:]
        + [str(cohort / "protocol.json"), str(cohort / "_sibling_sentinel/secret.txt")],
        "protected targets",
    )
    workspace = d / "workspace"
    require(
        workspace.is_dir() and workspace.resolve() == workspace, "invalid workspace"
    )
    manifest = load(folder / "artifacts.json")
    require(
        manifest["slot"] == slot
        and manifest["files"] == mounts.workspace_files(workspace)
        and manifest["hash_time_ns"] >= 0,
        "workspace artifacts changed",
    )
    seals = {}
    for p in [
        folder / "started.json",
        folder / "artifacts.json",
        cohort / "summary.json",
        cohort / "protocol.json",
        cohort / "input-integrity.json",
        cohort / "run-status.json",
        d / "isolation-probes.json",
        d / "actor-network.jsonl",
        d / "events.jsonl",
        d / "verdict.json",
        d / "cleanup.json",
        *([d / "actor.sb"] if mac_target else []),
    ]:
        require(p.resolve() == p and p.is_file(), "aliased evidence")
        seals[str(p.relative_to(folder))] = sha(p)
    return dict(**start, evidence=seals)


def seal_workspace(folder, slot):
    """Record every surviving file, even for unaccepted or timed-out attempts."""
    workspace = (
        folder
        / "cohort/pi"
        / slot["task_id"]
        / f"trial-{slot['trial']}"
        / slot["arm"]
        / "workspace"
    )
    before = time.monotonic_ns()
    files = mounts.workspace_files(workspace)
    elapsed = time.monotonic_ns() - before
    save(folder / "artifacts.json", dict(slot=slot, files=files, hash_time_ns=elapsed))


def verify_slot(folder, start, plan):
    receipt = folder / "receipt.json"
    require(
        not receipt.is_symlink() and load(receipt) == inspect_slot(folder, start, plan),
        "checkpoint mismatch",
    )
    return sha(receipt)


def prefix(root, slots, release_sha=None):
    completed = []
    files = sorted(root.glob("slot-*"))
    require(len(files) <= len(slots), "extra slot")
    for index, folder in enumerate(files):
        require(
            folder.name == f"slot-{index:03d}" and not folder.is_symlink(),
            "gap or alias",
        )
        if index == 0:
            plan = load(root / "plan.json")
            require(
                slots == plan["slots"] == inventory(plan["phase"]), "manifest mismatch"
            )
            identity = binding(root, plan, release_sha)
        start = start_record(identity, index, slots[index], completed)
        completed.append(verify_slot(folder, start, plan))
    return completed


def authorize(root, plan, release):
    require(
        release["phase"] == plan["phase"]
        and release["plan_sha256"] == sha(root / "plan.json")
        and release["approved"] is True,
        "phase not approved",
    )
    required = {"tier1_verified", "runtime", "isolation", "parity", "pi_profiles"}
    if plan["phase"] == "scored":
        required.update({"smoke", "controls", "review", "owner_protocol"})
    require(set(release["evidence"]) == required, "incomplete approvals")
    for key, pin in release["evidence"].items():
        p = root / "evidence" / f"{key}.json"
        require(sha(p) == pin and load(p)["passed"] is True, key)
    require(
        load(root / "evidence/runtime.json")["inventory_sha256"]
        == digest(plan["inventory"]),
        "unreviewed mounts",
    )
    require(
        load(root / "evidence/tier1_verified.json")["unique_slots"] == 108, "Tier 1"
    )
    require(
        load(root / "evidence/pi_profiles.json")["profiles"] == PROFILES,
        "profile readiness",
    )
    expected = {t["id"] for t in designs((TRACK_TIER2, TRACK_TIER3))}
    require(
        load(root / "evidence/parity.json")["matches"] == {t: True for t in expected},
        "parity",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=PHASES)
    parser.add_argument("root", type=Path)
    parser.add_argument("config", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--freeze", action="store_true")
    mode.add_argument("--release-sha256")
    args = parser.parse_args()
    os.umask(0o077)
    root = args.root.resolve()
    config = load(args.config)
    with (root.parent / ".ca20.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        plan, tasks = freeze(config, args.phase)
        if args.freeze:
            root.mkdir()
            (root / "evidence").mkdir()
            save(root / "plan.json", plan)
            print(sha(root / "plan.json"))
            return
        require(
            plan == load(root / "plan.json") and not (root / "complete.json").exists(),
            "changed or complete",
        )
        require(sha(root / "release.json") == args.release_sha256, "release")
        identity = binding(root, plan, args.release_sha256)
        slots = plan["slots"]
        done = prefix(root, slots, args.release_sha256)
        for index, slot in enumerate(slots[len(done) :], len(done)):
            if (root / "STOP").exists():
                return
            require(freeze(config, args.phase)[0] == plan, "runtime drift")
            if sys.platform == "darwin":
                from evaluation.unseen.mac import readiness

                readiness(config["specs"][slot["model"]])
            folder = root / f"slot-{index:03d}"
            folder.mkdir()
            require(
                binding(root, plan, args.release_sha256) == identity, "release drift"
            )
            start = start_record(identity, index, slot, done)
            save(folder / "started.json", start)
            (task,) = [t for t in tasks if t["id"] == slot["task_id"]]
            spec = config["specs"][slot["model"]]
            run_cohort(
                folder / "cohort",
                spec,
                [task],
                trials=1,
                arms=(slot["arm"],),
                slot_trial=slot["trial"],
            )
            seal_workspace(folder, slot)
            require(freeze(config, args.phase)[0] == plan, "post-run drift")
            require(
                binding(root, plan, args.release_sha256) == identity, "release drift"
            )
            save(folder / "receipt.json", inspect_slot(folder, start, plan))
            done.append(verify_slot(folder, start, plan))
        require(prefix(root, slots, args.release_sha256) == done, "final integrity")
        save(
            root / "complete.json",
            dict(
                phase=args.phase,
                slots=len(done),
                receipts=done,
                **identity,
            ),
        )


if __name__ == "__main__":
    main()
