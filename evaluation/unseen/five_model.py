"""Ordered CA-20 ledger. Only a signed-off, hash-bound phase may execute."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys

from evaluation.unseen import catalog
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
        spec.get("strict_isolation") is True and sys.platform == "linux",
        "Linux strict isolation required",
    )
    return runtime_identity(spec, Path(__file__).resolve().parents[2])


def freeze(config, phase):
    tasks = catalog.build(
        config["references"], config["mesh"], config["examples"], tracks=PHASES[phase]
    )
    require(set(config["specs"]) == set(PROFILES), "five profiles")
    runtimes = {m: profile(config["specs"][m], m) for m in PROFILES}
    refs = Path(config["references"])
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
        source=source,
        inputs=inputs,
        skills=skills,
        tasks_sha256=digest(tasks),
        refs={k: sha(refs / k) for k in ("expected.json", "provenance.json")},
        historical_gate_passed=False,
        breadth_authorized=False,
        automatic_retries=False,
    ), tasks


def verify_slot(folder, slot):
    receipt = load(folder / "receipt.json")
    cohort = folder / "cohort"
    require(
        receipt["slot"] == slot and receipt["summary"] == sha(cohort / "summary.json"),
        "checkpoint mismatch",
    )
    summary = load(cohort / "summary.json")
    (row,) = summary["cases"]
    require(
        summary["protocol"]["model"] == slot["model"]
        and all(row[k] == slot[k] for k in ("track", "task_id", "trial", "arm")),
        "wrong slot",
    )
    d = cohort / "pi" / slot["task_id"] / f"trial-{slot['trial']}" / slot["arm"]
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
    require(
        load(cohort / "input-integrity.json")["passed"]
        and load(cohort / "run-status.json")["state"] == "complete_awaiting_review",
        "incomplete",
    )
    return sha(folder / "receipt.json")


def prefix(root, slots):
    completed = []
    files = sorted(root.glob("slot-*"))
    require(len(files) <= len(slots), "extra slot")
    for index, folder in enumerate(files):
        require(
            folder.name == f"slot-{index:03d}" and not folder.is_symlink(),
            "gap or alias",
        )
        completed.append(verify_slot(folder, slots[index]))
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
        authorize(root, plan, load(root / "release.json"))
        slots = plan["slots"]
        done = prefix(root, slots)
        for index, slot in enumerate(slots[len(done) :], len(done)):
            if (root / "STOP").exists():
                return
            require(freeze(config, args.phase)[0] == plan, "runtime drift")
            folder = root / f"slot-{index:03d}"
            folder.mkdir()
            save(folder / "started.json", slot)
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
            require(freeze(config, args.phase)[0] == plan, "post-run drift")
            save(
                folder / "receipt.json",
                dict(slot=slot, summary=sha(folder / "cohort/summary.json")),
            )
            done.append(verify_slot(folder, slot))
        require(prefix(root, slots) == done, "final integrity")
        save(
            root / "complete.json",
            dict(
                phase=args.phase,
                slots=len(done),
                receipts=done,
                plan=sha(root / "plan.json"),
            ),
        )


if __name__ == "__main__":
    main()
