"""Unscored loopback Pi read receipts."""

import json, os, secrets, sys, time, subprocess, statistics
from pathlib import Path

base = Path("/home/ldq/Work/AutoCARP")
sys.path.insert(0, str(base / "campaigns/ca19-swarm-evaluator1"))
from evaluation.ca09.benchmark import events
from evaluation.multimodel.models import check_model
from evaluation.reliability.metrics import event_usage

os.umask(0o077)
from prepare import HERE, MODEL as model, PROVIDER, URL as endpoint, write, sha

common = json.loads(
    (base / "runs/ca19-benchmark-config/swarm-spec.3.json").read_text()
)["common"]
host = "spark"
check_model(endpoint, model)
cfg = json.loads((HERE / "scout/models.json").read_text())["providers"][PROVIDER]
out = HERE / "receipts"
out.mkdir()
results = []
for i in range(3):
    f = out / str(i)
    ws = f / "probe"
    ws.mkdir(parents=True)
    conf = f / "config"
    conf.mkdir()
    (conf / "models.json").write_text(json.dumps({"providers": {"scout-local": cfg}}))
    token = secrets.token_hex(8)
    (ws / "probe.txt").write_text("receipt=" + token)
    env = dict(
        PATH=":".join(common["host_bin_dirs"]) + ":/usr/bin:/bin",
        HOME=str(ws),
        PI_CODING_AGENT_DIR=str(conf),
        PI_OFFLINE="1",
    )
    cmd = [
        common["pi"]["binary"],
        "--model",
        "scout-local/" + model,
        "--thinking",
        "off",
        "--no-session",
        "--mode",
        "json",
        "--print",
        "--no-context-files",
        "--no-prompt-templates",
        "--no-themes",
        "--no-skills",
        "--no-extensions",
        "--no-mcp",
        "--tools",
        "read",
        "Use read on probe.txt in the current directory and return only the receipt value.",
    ]
    start = time.monotonic()
    log = f / "events.jsonl"
    with log.open("xb") as stdout, (f / "err.log").open("xb") as stderr:
        try:
            code = subprocess.run(
                cmd, env=env, cwd=ws, stdout=stdout, stderr=stderr, timeout=180
            ).returncode
        except subprocess.TimeoutExpired:
            code = 124
    elapsed = round(time.monotonic() - start, 2)
    calls, _, parsed = events("pi", log)
    usage = event_usage(log)
    results.append(
        dict(
            passed=bool(
                code == 0
                and parsed["completed"]
                and any(c["name"] == "read" for c in calls)
                and token == str(parsed["final_message"]).strip()
            ),
            seconds=elapsed,
            tools=len(calls),
            tokens=usage["tokens"] if usage["coverage"]["complete"] else None,
        )
    )
    print(host, results[-1], flush=True)
(out / "results.json").write_text(
    json.dumps(
        dict(
            model=model,
            host=host,
            attempts=results,
            median_seconds=statistics.median(r["seconds"] for r in results),
        ),
        indent=2,
    )
)

if not all(r["passed"] for r in results):
    raise RuntimeError("Incomplete Pi tool receipt")
write(
    HERE / "scout/probe.json",
    dict(
        model=PROVIDER + "/" + model,
        config_sha256=sha(HERE / "scout/models.json"),
        selection_sha256=sha(HERE / "scout/selection.json"),
        exit_code=0,
        read=True,
        completed=True,
        receipt=True,
        results_sha256=sha(out / "results.json"),
    ),
)
