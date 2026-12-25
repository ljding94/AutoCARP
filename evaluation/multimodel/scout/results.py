"""Read-only evidence checks after a detached Scout run."""

from collections import Counter
import json
from audit_spark_continuation import check, digest, load, metrics, sha
from prepare import HERE, MODEL, PROVIDER, gate
from tier1 import REFERENCE, REFERENCE_SHA, check_reference, root_for


def results():
    gate(HERE)
    root = root_for("scout")
    plan = load(root / "plan.json")
    check(sha(REFERENCE) == REFERENCE_SHA, "Reference plan")
    check_reference(plan, load(REFERENCE))
    check(
        plan["model"] == PROVIDER + "/" + MODEL
        and plan["model_sha256"] == sha(HERE / "scout/models.json")
        and plan["runner_sha256"] == sha(HERE / "tier1.py"),
        "Scout identity",
    )
    cohort = root / "cohort"
    status = load(root.parent / "ca19-tier1-scout-job.1/status.json")
    if status["state"] == "running":
        return load(cohort / "run-status.json")
    check(
        status["exit_code"] == 0
        and load(root / "complete.json")
        == dict(
            plan_sha256=sha(root / "plan.json"),
            attempts=108,
            summary_sha256=sha(cohort / "summary.json"),
        ),
        "Receipt",
    )
    rows = load(cohort / "summary.json")["cases"]
    keys = [(r["task_id"], r["trial"], r["arm"]) for r in rows]
    check(
        len(keys) == len(set(keys)) == 108 and digest(keys) == plan["schedule_sha256"],
        "Schedule",
    )
    check(load(cohort / "input-integrity.json")["passed"], "Input integrity")
    pairs = Counter()
    inventory = []
    for c in rows:
        folder = cohort / c["case_path"]
        check(
            c["model"] == plan["model"]
            and load(folder / "verification.json") == c
            and sha(folder / "events.jsonl") == c["events_sha256"]
            and c["execution_integrity"]["cleanup_passed"]
            and c["passed"] == all(c["checks"].values()),
            str(folder),
        )
        inventory.append(
            dict(
                folder=c["case_path"],
                passed=c["passed"],
                files=sorted(
                    str(f.relative_to(folder))
                    for f in (folder / "workspace").rglob("*")
                    if f.suffix in {".png", ".csv", ".pdf", ".igb", ".sv"}
                    and f.is_file()
                ),
            )
        )
    for task in plan["task_sha256"]:
        for trial in range(1, 4):
            wins = [
                r["arm"]
                for r in rows
                if r["trial"] == trial and r["task_id"] == task and r["passed"]
            ]
            pairs["both" if len(wins) == 2 else wins[0] if wins else "neither"] += 1
    return dict(
        state="verified",
        pairs=pairs,
        artifacts=inventory,
        arms={a: metrics([r for r in rows if r["arm"] == a]) for a in plan["arms"]},
    )


if __name__ == "__main__":
    print(json.dumps(results(), indent=2))
