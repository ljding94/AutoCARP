"""Rebuild the offline paper notebook from public records, without querying agents."""
import argparse
import csv
import hashlib
import io
import json
from html import escape
from pathlib import Path
from string import Template

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TIER = "stages/ca-19/tier1/"
MODELS = {
    "mistral-full": "Mistral 5 Flash",
    "tier1-gemma": "Gemma 4 31B",
    "tier1-glimmer": "Muse Glimmer 1.5",
    "fleet-full": "GPT-OSS 120B",
    "tier1-spark-nemotron": "Nemotron 3.5 Super VL",
}


def csv_text(rows):
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def generate():
    sources = {}

    def evidence(name):
        path = (ROOT / name).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file():
            raise ValueError(name)
        data = path.read_bytes()
        sources[name] = hashlib.sha256(data).hexdigest()
        return data

    raw = json.loads(evidence(TIER + "comparison.json"))
    plan = json.loads(evidence(TIER + "pilot/spark-plan.json"))
    # Both sources determine the exported Tier 1 rows at 129fa79.
    frozen = {
        "comparison.json": "7a72aeba55a5174e259c7ce26f7810608d6b84de7cdcfd2f27715479a2cec8e4",
        "pilot/spark-plan.json": "fff3aca6e618d55586f36a7615d92d5dee4b0287c8288c6f1e91dbe568380af5",
    }
    for name, digest in frozen.items():
        if sources[TIER + name] != digest:
            raise ValueError(f"{name} differs from 129fa79. Record corrections separately.")
    tasks = list(plan["task_sha256"])
    expected = {(task, trial) for task in tasks for trial in range(1, 4)}
    if len(expected) != 54 or {k for k, v in raw.items() if v["state"] == "complete"} != set(MODELS):
        raise ValueError("Review the frozen Tier 1 cohort before changing the notebook")
    pairs, arms, comparisons, resources = [], [], [], []
    for key, model in MODELS.items():
        run = raw[key]
        rows = run["outcomes"]
        if (run["recorded"] != 108 or run["pairs"] != 54 or len(rows) != 54
                or {(r["task"], r["trial"]) for r in rows} != expected):
            raise ValueError(f"Missing or duplicate pair in {key}")
        groups = [0] * 4
        for row in rows:
            a, b = row["native"], row["plugin"]
            if type(a) is not bool or type(b) is not bool:
                raise ValueError("Unknown outcome")
            groups[2 * a + b] += 1
            pairs.append(dict(model=model, task=row["task"], trial=row["trial"],
                              native_pass=int(a), autocarp_pass=int(b), source_key=key))
        neither, plugin_only, native_only, both = groups
        n, p = both + native_only, both + plugin_only
        for arm, passes in (("native", n), ("revised_plugin", p)):
            data = run[arm]
            if data["passed"] != passes:
                raise ValueError(f"Pass count mismatch in {key}")
            arms.append(dict(model=model, arm=arm, attempts=54, pass_pct=round(100*passes/54, 3),
                             **data, plugin_revision=plan["candidate_commit"] if arm != "native" else "",
                             source_key=key))
        comparisons.append(f'<tr><th>{model}</th><td>{n}/54</td><td>{p}/54</td>'
                           f'<td>{100*(p-n)/54:+.1f}</td><td>{plugin_only}</td>'
                           f'<td>{native_only}</td><td>{both}</td><td>{neither}</td></tr>')
        fields = ("minutes", "calls", "timeout", "usage_complete")
        cells = "".join(f'<td>{arms[-2][k]:,} → {arms[-1][k]:,}</td>' for k in fields)
        resources.append(f'<tr><th>{model}</th>{cells}</tr>')
    if [sum(a["passed"] for a in arms[i::2]) for i in range(2)] != [90, 156]:
        raise ValueError("Reconcile results with the dated interpretation")
    matrix = []
    for task in tasks:
        cells = []
        for model in MODELS.values():
            matches = sorted((r for r in pairs if r["model"] == model and r["task"] == task),
                             key=lambda r: r["trial"])
            n, p = (sum(r[k] for r in matches) for k in ("native_pass", "autocarp_pass"))
            shade = "up" if p > n else "down" if p < n else ""
            cells.append(f'<td class="{shade}">{n} → {p}</td>')
        matrix.append(f'<tr><th>{escape(task)}</th>{"".join(cells)}</tr>')

    entries = json.loads(evidence("lab-notes/history.json"))
    supplements = {
        "Initial multiscale evaluation": "stages/ca-09/interrupted-cohort.json",
        "Review of CA-16 AutoCARP failures": "stages/ca-18/failure-inventory.json",
        "Mistral and Gemma development check": "stages/ca-19/fleet-full/results/results.json",
        "Nemotron cell and slab on Spark": "stages/ca-19/tier1/pilot/pilot.json",
    }
    records = []
    for item in entries:
        if set(item) != {"stage", "study", "kind", "result", "caveat", "source"}:
            raise ValueError("Incomplete historical record")

        source = item["source"]
        evidence(source)
        extra = item["supplement"] = supplements.pop(item["study"], "")
        link = ""
        if extra:
            evidence(extra)
            label = "JSON · gate.records" if extra.endswith("/results.json") else "Source JSON"
            link = f' · <a href="../{escape(extra)}">{label} ↗</a>'
        fields = [escape(item[k]) for k in ("stage", "study", "kind", "result", "caveat")]
        stage, study, kind, result, caveat = fields
        records.append(f'<article><small>{stage} · {kind}</small><h3>{study}</h3>'
                       f'<p>{result}</p><p class="muted">{caveat}</p>'
                       f'<a href="../{escape(source)}">View evidence ↗</a>{link}</article>')
    if supplements:
        raise ValueError("Unmatched supplemental citations")
    for source in ("stages/ca-20/spark-parity.json", "stages/ca-20/reference-summary.json"):
        evidence(source)
    def diagnostic_table(track, tasks):
        data = evidence(f"lab-notes/ca20-{track}.csv").decode()
        rows = list(csv.DictReader(io.StringIO(data)))
        expected = {(model, task) for model in ("Mistral", "GPT-OSS", "Gemma", "Glimmer", "Nemotron")
                    for task in tasks}
        n = len(expected)
        if [r["slot"] for r in rows] != [f"{i:03}" for i in range(2 * n)]:
            raise ValueError(f"Incomplete CA-20 {track} record")
        table = []
        for arm, label in (("native", "Native Pi"), ("autocarp", "Pi with AutoCARP")):
            cases = [r for r in rows if r["arm"] == arm]
            outcomes = ("accepted", "timed_out", "scientific_or_deliverable_mismatch")
            if (len(cases) != n or {(r["model"], r["task"]) for r in cases} != expected
                    or any(r["outcome"] not in outcomes for r in cases)):
                raise ValueError(f"Review {track} assignments and outcomes for {arm}")
            passed, timeout, mismatch = (sum(r["outcome"] == k for r in cases) for k in outcomes)
            seconds = sum(float(r["actor_seconds"]) for r in cases)
            tools, calls, coverage = (sum(int(r[k]) for r in cases)
                                      for k in ("tool_calls", "model_calls", "usage_complete"))
            table.append(f"<tr><th>{label}</th><td>{passed}/{n}</td><td>{timeout}</td>"
                         f"<td>{mismatch}</td><td>{seconds:,.2f}</td><td>{tools}</td>"
                         f"<td>{calls}</td><td>{coverage}/{n}</td></tr>")
        return "".join(table)

    smoke = diagnostic_table("smoke", ("smoke-cell-rate", "smoke-vclamp-pair"))
    controls = diagnostic_table("controls", ("ctrl-state-mismatch", "ctrl-subthreshold-capture",
                                             "ctrl-unsupported-model"))
    page = Template((HERE / "template.html").read_text()).substitute(
        smoke=smoke, controls=controls, results="".join(comparisons), resources="".join(resources),
        matrix="".join(matrix), history="\n".join(records))
    return {"index.html": page, "tier1-pairs.csv": csv_text(pairs),
            "tier1-arms.csv": csv_text(arms), "history.csv": csv_text(entries),
            "sources.json": json.dumps(sources, indent=2, sort_keys=True) + "\n"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for filename, content in generate().items():
        target = HERE / filename
        if args.check:
            if target.read_bytes() != content.encode():
                raise SystemExit(f"Stale notebook file: {filename}")
        else:
            target.write_bytes(content.encode())
