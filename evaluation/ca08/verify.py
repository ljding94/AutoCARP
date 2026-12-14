"""Independent artifact checks shared by both CA-08 evaluation arms."""

from pathlib import Path
import math
import re

from evaluation.ca06 import host_acceptance as reference


def artifact(workspace, relative):
    path = (workspace / relative).resolve()
    if not path.is_relative_to(workspace.resolve()) or not path.is_file():
        raise ValueError(f"Missing or out-of-workspace artifact: {relative}")
    return path


def inspect_pair(workspace, pair):
    checks = {}
    measurements = {}
    fingerprints = {}
    for variant, expected in reference.PINNED["variants"].items():
        sources = pair[variant]
        for quantity, key, unit, tolerance in (
            ("Vm", "vm", "mV", "vm_tolerance"),
            ("Cai", "cai", "uM", "cai_tolerance"),
        ):
            path = artifact(workspace, sources[key])
            header, values = reference.read_igb_frame_zero(path)
            value = values[0]
            checks[f"{variant}.{quantity}"] = (
                len(values) == 2601 and int(header["t"]) == 51 and header.get("unites_t") == "ms"
                and all(math.isfinite(v) and v == value for v in values)
                and header.get("unites") == unit
                and abs(value - expected[key]) <= reference.PINNED[tolerance]
            )
            measurements[f"{variant}.{quantity}"] = {
                "value": value, "unit": unit, "source": sources[key],
            }
            fingerprints[f"{variant}.{key}"] = reference.sha256_file(path)
        parameters = reference.parse_parameters(artifact(workspace, sources["parameters"]))
        log = artifact(workspace, sources["stdout"]).read_text(errors="replace")
        if variant == "sv_init":
            state = artifact(workspace, sources["state"])
            model, entries = reference.parse_state(state)
            checks["state.model"] = model == reference.PINNED["model"]
            checks["state.hash"] = reference.sha256_file(state) == reference.PINNED["state_sha256"]
            checks["state.values"] = (
                abs(float(entries["Vm"]) + 85.7103) <= 0.001
                and abs(float(entries["Cai"]) - 0.172033) <= 0.0001
            )
            state_reference = parameters.get("imp_region[0].im_sv_init", "")
            # parameters.par lives in the tissue output directory. openCARP
            # resolves INIT.sv from its parent working directory.
            resolved_state = artifact(workspace, sources["parameters"]).parent.parent / state_reference
            checks["state.config"] = state_reference == "INIT.sv" and resolved_state.resolve() == state
            checks["state.loaded"] = reference.PINNED["load_line"] in log
            fingerprints["state"] = reference.sha256_file(state)
        else:
            checks["default.no_state"] = (
                "imp_region[0].im_sv_init" not in parameters
                and "read_sv(): Initialization using file:" not in log
            )
    return {"passed": all(checks.values()), "checks": checks,
            "measurements": measurements, "fingerprints": fingerprints}


def verify_submission(workspace):
    """Require actual original and replay outputs with matching physics."""
    submission = reference.load_json(workspace / "submission.json")
    original = inspect_pair(workspace, submission["original"])
    replay = inspect_pair(workspace, submission["replay"])
    original_paths = {artifact(workspace, value) for sources in submission["original"].values()
                      for value in sources.values()}
    replay_paths = {artifact(workspace, value) for sources in submission["replay"].values()
                    for value in sources.values()}
    checks = {
        "original_scientific_checks": original["passed"],
        "replay_scientific_checks": replay["passed"],
        "separate_replay_artifacts": not bool(original_paths & replay_paths),
        "reproduced_output_hashes": original["fingerprints"] == replay["fingerprints"],
    }
    for variant, expected in reference.PINNED["variants"].items():
        reported = submission["measurements"][variant]
        for quantity, key in (("Vm", "vm"), ("Cai", "cai")):
            value = original["measurements"][f"{variant}.{quantity}"]["value"]
            checks[f"reported.{variant}.{quantity}"] = (
                math.isfinite(float(reported[quantity]))
                and abs(float(reported[quantity]) - value) < reference.PINNED[f"{key}_tolerance"]
            )
    checks["analysis_document"] = (workspace / "analysis.md").is_file() and (
        (workspace / "analysis.md").stat().st_size > 100
    )
    checks["plot_source"] = (workspace / "plot.py").is_file()
    # PNG generation is scored as an artifact, independently of numerical correctness.
    png = workspace / "figures.png"
    checks["agent_figure"] = png.is_file() and png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    checks["replay_instructions"] = bool(submission.get("replay_instructions", "").strip())
    return {"status": "passed" if all(checks.values()) else "failed",
            "checks": checks, "original": original, "replay": replay,
            "submission": submission}
