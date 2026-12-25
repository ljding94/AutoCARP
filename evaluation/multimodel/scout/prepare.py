"""Offline Scout payload assembly. No model invocation or service changes."""

from pathlib import Path
import hashlib
import json
import sys

HERE = Path(__file__).resolve().parent
MODEL = "llama-4-scout-17b-16e-instruct-nvfp4"
PROVIDER = "scout-local"
URL = "http://127.0.0.1:18032/v1"
REV = "9417590c9bc99b359f3ac66d1346ecd54249888e"
REPO = "nvidia/Llama-4-Scout-17B-16E-Instruct-NVFP4"
TEMPLATE = "3fe950790d033a6ee07a563fb6ad7c34e40f860b8ff99333b0b0aed6204ba258"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, obj):
    with path.open("x") as stream:
        json.dump(obj, stream, indent=2)


def verify(root):
    weights = json.loads((HERE / "weights.json").read_text())
    if {p.name for p in root.iterdir()} != set(weights):
        raise ValueError("Unexpected weight directory inventory")
    for name, item in weights.items():
        f = root / name
        if f.is_symlink() or not f.is_file() or f.stat().st_size != item["size"]:
            raise ValueError(name)
        h = (
            hashlib.sha256()
            if "sha256" in item
            else hashlib.sha1(f"blob {item['size']}\0".encode())
        )
        with f.open("rb") as stream:
            for chunk in iter(lambda: stream.read(8 << 20), b""):
                h.update(chunk)
        if h.hexdigest() != item.get("sha256", item.get("blobId")):
            raise ValueError(name)


def assemble(out, template):
    runner = HERE.parent / "tier1.py"
    if (
        sha(runner)
        != "d21c4d2b75826c070eb7008f1e049129deb81bb07290ea0d3fc45cc794935af9"
    ):
        raise ValueError("Review changed runner")
    if sha(template) != TEMPLATE:
        raise ValueError("Wrong chat template")
    out.mkdir(mode=0o700)
    source = runner.read_text()
    source = (
        source[: source.index("MODELS =")]
        + f"MODELS = {{'scout': '{PROVIDER}/{MODEL}'}}\n"
        + source[source.index("REFERENCE =") :]
    )
    source = source.replace(
        "if args.queue:\n        return queue(args.queue)",
        "if args.queue:\n        parser.error('Scout is standalone')",
    )
    source = source.replace(
        "    root = root_for(args.key)",
        """    from prepare import gate
    gate(Path(__file__).resolve().parent)
    root = root_for(args.key)""",
    )
    (out / "tier1.py").write_text(source)
    (out / "audit_spark_continuation.py").write_bytes(
        (HERE.parent / "audit_spark_continuation.py").read_bytes()
    )
    (out / "tool.jinja").write_bytes(template.read_bytes())
    for name in [
        "prepare.py",
        "weights.json",
        "pilot.py",
        "latency.py",
        "switch.sh",
        "receipt.py",
        "launch.sh",
        "results.py",
    ]:
        (out / name).write_bytes((HERE / name).read_bytes())
    cfg = out / "scout"
    cfg.mkdir()
    entry = dict(
        id=MODEL,
        name=MODEL,
        reasoning=False,
        input=["text"],
        contextWindow=114688,
        maxTokens=8192,
        cost=dict(input=0, output=0, cacheRead=0, cacheWrite=0),
    )
    write(
        cfg / "models.json",
        dict(
            providers={
                PROVIDER: dict(
                    baseUrl=URL,
                    apiKey="local-only",
                    api="openai-completions",
                    models=[entry],
                )
            }
        ),
    )
    write(
        cfg / "selection.json",
        dict(id=MODEL, provider=PROVIDER, endpoint=URL, weights_attested=False),
    )
    write(
        out / "payload.json",
        dict(
            repo=REPO,
            revision=REV,
            hashes={
                str(f.relative_to(out)): sha(f)
                for f in sorted(out.rglob("*"))
                if f.is_file()
            },
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["--verify"]:
        verify(HERE / "model")
    else:
        assemble(Path(sys.argv[1]), Path(sys.argv[2]))


def validate_pilot(root, cases):
    slots = [
        ("cell-450", "native"),
        ("cell-450", "revised_plugin"),
        ("slab-dt10", "revised_plugin"),
        ("slab-dt10", "native"),
    ]
    if [(c["task_id"], c["arm"]) for c in cases] != slots:
        raise ValueError("Pilot order or coverage")
    if not json.loads((root / "input-integrity.json").read_text())["passed"]:
        raise ValueError("Inputs changed")
    for c in cases:
        folder = root / c["case_path"]
        probes = json.loads((folder / "isolation-probes.json").read_text())
        checks = c["checks"]
        if (
            c["model"] != PROVIDER + "/" + MODEL
            or c["trial"] != 1
            or c["tool_calls"] < 1
            or not c["execution_integrity"]["cleanup_passed"]
            or not checks["valid_timing"]
            or not checks["project_isolation_selftest"]
            or not checks["inputs_unchanged"]
            or "raw_science" not in checks
            or {p["target"] for p in probes}
            != {"arm_plugin", "hidden_reference", "grader"}
            or not all(p["passed"] for p in probes)
            or sha(folder / "events.jsonl") != c["events_sha256"]
            or json.loads((folder / "verification.json").read_text()) != c
            or c["passed"] != all(checks.values())
        ):
            raise ValueError(
                f"Pilot infrastructure or grader evidence failed at {folder}"
            )


def gate(root):
    def load(name):
        return json.loads((root / name).read_text())

    if (root / "STOP").exists() or load("nemotron-audit.json")["state"] != "verified":
        raise ValueError("Prior campaign or stop marker")
    for name, expected in load("payload.json")["hashes"].items():
        if sha(root / name) != expected:
            raise ValueError(name)
    if load("pilot-receipt.json") != dict(
        sha256=sha(root / "pilot/summary.json"), attempts=4
    ):
        raise ValueError("Pilot receipt changed")
    validate_pilot(root / "pilot", load("pilot/summary.json")["cases"])
