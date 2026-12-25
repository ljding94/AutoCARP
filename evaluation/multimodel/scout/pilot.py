from pathlib import Path
import json, sys, os
from copy import deepcopy

base = Path("/home/ldq/Work/AutoCARP")
sys.path.insert(0, str(base / "campaigns/ca19-swarm-evaluator1"))
from evaluation.multimodel.iteration import (
    all_tasks,
    checked_candidate,
    checked_plan,
    sha,
    save_new,
    digest,
)
from evaluation.multimodel.original import FROZEN_SUMMARY
from evaluation.multimodel.run import run

os.umask(0o077)
d = Path(__file__).resolve().parent
parent = base / "runs/ca19-swarm-loop.1"
plan, _ = checked_plan(parent)
record, spec = checked_candidate(parent, "03", plan)
candidate = spec["variants"]["revised_plugin"]
if candidate["source_commit"] != "45d6cdf9928664b4da7f63a12a9ce4c730b68af4":
    raise ValueError("Candidate")
common = deepcopy(spec["common"])
common.update(
    source_commit=candidate["source_commit"],
    wheel=candidate["wheel"],
    skill_source=candidate["skill_source"],
)
common["mcp_server"]["command"] = candidate["command"]
keys = ["cell-450", "slab-dt10"]
tasks = [t for t in all_tasks(plan["summary_path"]) if t["id"] in keys]
if [t["id"] for t in tasks] != keys:
    raise ValueError("Tasks")
from prepare import MODEL, PROVIDER, URL

ref = json.loads((base / "runs/ca19-tier1-spark-nemotron.1/plan.json").read_text())
if not all(ref["task_sha256"][t["id"]] == digest(t) for t in tasks):
    raise ValueError("Pilot tasks changed")
probe = json.loads((d / "scout/probe.json").read_text())
cfg = d / "scout/models.json"
if (
    probe["model"] != PROVIDER + "/" + MODEL
    or probe["config_sha256"] != sha(cfg)
    or probe["results_sha256"] != sha(d / "receipts/results.json")
    or not all(probe[k] for k in ["completed", "read", "receipt"])
):
    raise ValueError("Pi receipt")
latency = json.loads((d / "latency.json").read_text())
if latency["model"] != MODEL or len(latency["attempts"]) != 3:
    raise ValueError("Latency checks")
common["pi"]["models"] = str(cfg)
common["model_selection"] = json.loads((d / "scout/selection.json").read_text())
if common["model_selection"] != dict(
    id=MODEL, provider=PROVIDER, endpoint=URL, weights_attested=False
):
    raise ValueError("Selection")
arms = ("native", "revised_plugin")
save_new(
    d / "pilot-plan.json",
    dict(
        scope="Separate unscored Spark feasibility pilot",
        tasks=keys,
        model=MODEL,
        profile=sha(cfg),
        arms=list(arms),
    ),
)
res = run(
    d / "pilot",
    {arm: deepcopy(common) for arm in arms},
    tasks,
    FROZEN_SUMMARY,
    trials=1,
    arms=arms,
    availability_budget_s=120,
    task_protocol="ca16",
)

from prepare import validate_pilot

validate_pilot(d / "pilot", res["cases"])
save_new(
    d / "pilot-receipt.json", dict(sha256=sha(d / "pilot/summary.json"), attempts=4)
)
