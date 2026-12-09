import io
import json
import shutil
import struct
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from autocarp.analysis import (
    CA02_REFERENCE,
    IGB_HEADER_BYTES,
    analyze_run,
    format_summary,
    parse_state_vector,
    write_result,
)
from autocarp.cli import main

FIXTURES = Path(__file__).parent / "fixtures" / "cell_to_tissue"
REPLAY = Path("/tmp/autocarp-ca02-review.2rQShd/checkout/runs/ca-02")
STATE_SHA256 = "e9f60d433013580378edf5945cb0b918d8db894dca762f42d72c38c03a82850e"

DEFAULT_PARAMETERS = """\
# resolved tissue parameters (subset)
num_imp_regions                         = 1
imp_region[0].im                        = DrouhardRoberge
num_gvecs                               = 1
gvec[0].name                            = Cai
gvec[0].ID[0]                           = Cai
gvec[0].units                           = uM
"""
SV_PARAMETERS = DEFAULT_PARAMETERS + "imp_region[0].im_sv_init                = INIT.sv\n"
DEFAULT_LOG = """\
Setting up ionic models and plugins
Assigning IMPS to tagged regions:
No saved state initialization requested.
"""
SV_LOG = """\
bench --imp DrouhardRoberge --bcl 500 --numstim 10 --save-ini-file INIT.sv
save_sv(): Saving state vector to file: INIT.sv
read_sv(): Initialization using file: INIT.sv
"""


def check_by_id(result, check_id):
    for check in result["checks"]:
        if check["id"] == check_id:
            return check
    raise AssertionError(f"missing check {check_id}")


def failed_ids(result):
    return {check["id"] for check in result["checks"] if check["status"] == "fail" and check["required"]}


class AnalysisTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.run_dir = Path(self._tmp.name)
        self.manifest = self.build_run(self.run_dir)

    def tearDown(self):
        self._tmp.cleanup()

    def build_run(self, run_dir, variants=("default", "sv_init")):
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest = {
            "schema_version": 1,
            "run_id": "test-run",
            "recipe": {"id": "cell-to-tissue", "revision": "test", "reference": "CA-02"},
            "execution": {"status": "succeeded"},
            "variants": {},
        }
        if "default" in variants:
            default = run_dir / "default"
            default.mkdir(exist_ok=True)
            shutil.copy(FIXTURES / "default" / "vm.igb", default / "vm.igb")
            shutil.copy(FIXTURES / "cai" / "default" / "Cai.igb", default / "Cai.igb")
            (default / "parameters.par").write_text(DEFAULT_PARAMETERS, encoding="utf-8")
            (default / "replay.log").write_text(DEFAULT_LOG, encoding="utf-8")
            (default / "electrics.log").write_text("", encoding="utf-8")
            manifest["variants"]["default"] = {
                "init_method": None,
                "cwd": "default",
                "parameters": "default/parameters.par",
                "vm": "default/vm.igb",
                "cai": "default/Cai.igb",
                "logs": ["default/replay.log", "default/electrics.log"],
            }
        if "sv_init" in variants:
            sv_init = run_dir / "sv_init"
            sv_init.mkdir(exist_ok=True)
            shutil.copy(FIXTURES / "sv_init" / "vm.igb", sv_init / "vm.igb")
            shutil.copy(FIXTURES / "cai" / "sv_init" / "Cai.igb", sv_init / "Cai.igb")
            shutil.copy(FIXTURES / "sv_init" / "INIT.sv", sv_init / "INIT.sv")
            shutil.copy(FIXTURES / "sv_init" / "Trace_0.dat", sv_init / "Trace_0.dat")
            shutil.copy(
                FIXTURES / "sv_init" / "DrouhardRoberge_trace_header.txt",
                sv_init / "DrouhardRoberge_trace_header.txt",
            )
            shutil.copy(
                FIXTURES / "sv_init" / "DrouhardRoberge_bcl_500ms.txt",
                sv_init / "DrouhardRoberge_bcl_500ms.txt",
            )
            (sv_init / "parameters.par").write_text(SV_PARAMETERS, encoding="utf-8")
            (sv_init / "replay.log").write_text(SV_LOG, encoding="utf-8")
            (sv_init / "electrics.log").write_text("", encoding="utf-8")
            manifest["variants"]["sv_init"] = {
                "init_method": "sv_init",
                "cwd": "sv_init",
                "parameters": "sv_init/parameters.par",
                "vm": "sv_init/vm.igb",
                "cai": "sv_init/Cai.igb",
                "logs": ["sv_init/replay.log", "sv_init/electrics.log"],
                "state": {
                    "path": "sv_init/INIT.sv",
                    "configured_path": "INIT.sv",
                    "sha256": STATE_SHA256,
                    "model": "DrouhardRoberge",
                },
                "traces": {
                    "trace": "sv_init/Trace_0.dat",
                    "header": "sv_init/DrouhardRoberge_trace_header.txt",
                    "fout": "sv_init/DrouhardRoberge_bcl_500ms.txt",
                },
            }
        self.write_manifest(run_dir, manifest)
        return manifest

    def write_manifest(self, run_dir, manifest):
        (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    def analyze(self):
        return analyze_run(self.run_dir)

    # -- reference integrity --------------------------------------------
    def test_embedded_reference_matches_ca02_measurements(self):
        measurements = json.loads((FIXTURES / "measurements.json").read_text(encoding="utf-8"))
        provenance = json.loads((FIXTURES / "provenance.json").read_text(encoding="utf-8"))
        self.assertEqual(CA02_REFERENCE["model"], measurements["model"])
        self.assertEqual(CA02_REFERENCE["units"]["Vm"], measurements["units"]["Vm"])
        self.assertEqual(CA02_REFERENCE["units"]["time"], measurements["units"]["time"])
        self.assertTrue(measurements["units"]["Cai"].startswith(CA02_REFERENCE["units"]["Cai"]))
        for key in ("vm_abs_mV", "cai_abs_uM"):
            self.assertEqual(CA02_REFERENCE["tolerances"][key], measurements["tolerances"][key])
        for name, variant in measurements["variants"].items():
            embedded = CA02_REFERENCE["variants"][name]
            self.assertEqual(embedded["init_method"], variant["init_method"])
            for key in ("vm_t0_mV", "vm_t0_mV_float32", "cai_t0_uM", "cai_t0_uM_float32",
                        "tutorial_vm_mV", "tutorial_cai"):
                self.assertEqual(embedded[key], variant[key], f"{name}.{key}")
        self.assertEqual(
            CA02_REFERENCE["state_fixture_sha256"],
            provenance["fixtures"]["sv_init/INIT.sv"]["sha256"],
        )

    # -- valid run -------------------------------------------------------
    def test_valid_fixture_run_verifies_both_variants(self):
        result = self.analyze()
        self.assertEqual(result["verification"]["status"], "verified", result["verification"]["summary"])
        self.assertEqual(result["execution_status"], "succeeded")
        self.assertEqual(result["verification"]["counts"]["failed"], 0)
        self.assertEqual(result["verification"]["counts"]["warnings"], 0)
        self.assertEqual(set(result["variants"]), {"default", "sv_init"})
        for variant in result["variants"].values():
            self.assertEqual(variant["status"], "verified")

        default = result["variants"]["default"]["measurements"]
        self.assertEqual(default["Vm"]["value"], -86.92686462402344)
        self.assertEqual(default["Cai"]["value"], 0.30000001192092896)
        sv_init = result["variants"]["sv_init"]["measurements"]
        self.assertEqual(sv_init["Vm"]["value"], -85.71029663085938)
        self.assertEqual(sv_init["Cai"]["value"], 0.17203299701213837)

        state = result["variants"]["sv_init"]["state"]
        self.assertTrue(state["hash_matches"])
        self.assertTrue(state["matches_pinned_fixture"])
        self.assertEqual(state["model"], "DrouhardRoberge")
        self.assertEqual(state["Vm"]["value"], -85.7103)
        self.assertEqual(state["Cai"]["value"], 0.172033)
        self.assertIn("read_sv()", state["load_evidence"]["line"])
        self.assertEqual(state["load_evidence"]["file"], "INIT.sv")

    def test_measurements_carry_units_and_sources(self):
        result = self.analyze()
        vm = result["variants"]["default"]["measurements"]["Vm"]
        cai = result["variants"]["sv_init"]["measurements"]["Cai"]
        self.assertEqual(vm["unit"], "mV")
        self.assertEqual(vm["unit_source"], "IGB header unites:mV")
        self.assertEqual(vm["source"], "default/vm.igb")
        self.assertEqual(vm["frame"], 0)
        self.assertEqual(vm["time"], 0.0)
        self.assertEqual(vm["time_unit"], "ms")
        self.assertEqual(vm["nodes"], 2601)
        self.assertTrue(vm["uniform"])
        self.assertEqual(cai["unit"], "uM")
        self.assertEqual(cai["unit_source"], "IGB header unites:uM")
        self.assertEqual(cai["source"], "sv_init/Cai.igb")
        self.assertTrue(cai["matches_pinned_float32"])
        state = result["variants"]["sv_init"]["state"]
        self.assertEqual(state["Vm"]["source"], "sv_init/INIT.sv#Vm")
        self.assertEqual(state["Cai"]["source"], "sv_init/INIT.sv#Cai")
        self.assertEqual(result["references"]["tolerances"], {"vm_abs_mV": 0.001, "cai_abs_uM": 0.0001})

    def test_result_json_round_trip(self):
        result = self.analyze()
        path = write_result(result, self.run_dir / "result.json")
        loaded = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(loaded, result)
        self.assertEqual(loaded["kind"], "autocarp.analysis.result")
        self.assertEqual(loaded["schema_version"], 1)
        self.assertEqual(loaded["manifest"]["path"], "manifest.json")
        self.assertEqual(len(loaded["manifest"]["sha256"]), 64)
        for check in loaded["checks"]:
            self.assertIn(check["status"], {"pass", "fail", "warn", "skip"})
            self.assertIn("required", check)
            self.assertIn("message", check)

    def test_execution_failure_is_independent_of_verification(self):
        self.manifest["execution"]["status"] = "failed"
        self.write_manifest(self.run_dir, self.manifest)
        result = self.analyze()
        self.assertEqual(result["execution_status"], "failed")
        self.assertEqual(result["verification"]["status"], "verified")

    def test_missing_state_fingerprint_warns_but_does_not_fail(self):
        del self.manifest["variants"]["sv_init"]["state"]["sha256"]
        self.write_manifest(self.run_dir, self.manifest)
        result = self.analyze()
        self.assertEqual(result["verification"]["status"], "verified")
        self.assertEqual(check_by_id(result, "sv_init.state.hash")["status"], "warn")
        self.assertGreaterEqual(result["verification"]["counts"]["warnings"], 1)

    def test_state_entries_are_read_by_annotation_not_line_number(self):
        state = self.run_dir / "sv_init" / "INIT.sv"
        state.write_text(
            "0.172033 # Cai\n"
            "DrouhardRoberge\n"
            "-85.7103 # Vm\n"
            "0.122811 # X\n",
            encoding="utf-8",
        )
        self.manifest["variants"]["sv_init"]["state"]["sha256"] = ""
        self.write_manifest(self.run_dir, self.manifest)
        result = self.analyze()
        self.assertEqual(result["verification"]["status"], "verified", failed_ids(result))

    # -- state handoff failures -----------------------------------------
    def test_missing_state_artifact_fails_handoff(self):
        (self.run_dir / "sv_init" / "INIT.sv").unlink()
        result = self.analyze()
        self.assertEqual(result["verification"]["status"], "failed")
        self.assertEqual(result["execution_status"], "succeeded")
        self.assertIn("sv_init.state.present", failed_ids(result))
        self.assertEqual(result["variants"]["default"]["status"], "verified")
        self.assertEqual(result["variants"]["sv_init"]["status"], "failed")
        self.assertIn("missing", check_by_id(result, "sv_init.state.present")["message"])

    def test_state_hash_mismatch_fails(self):
        self.manifest["variants"]["sv_init"]["state"]["sha256"] = "0" * 64
        self.write_manifest(self.run_dir, self.manifest)
        result = self.analyze()
        self.assertIn("sv_init.state.hash", failed_ids(result))
        self.assertIn("mismatch", check_by_id(result, "sv_init.state.hash")["message"])

    def test_state_model_mismatch_fails(self):
        state = self.run_dir / "sv_init" / "INIT.sv"
        state.write_text(
            state.read_text(encoding="utf-8").replace("DrouhardRoberge", "tenTusscher"),
            encoding="utf-8",
        )
        self.manifest["variants"]["sv_init"]["state"]["sha256"] = ""
        self.write_manifest(self.run_dir, self.manifest)
        result = self.analyze()
        self.assertIn("sv_init.state.model", failed_ids(result))
        self.assertEqual(check_by_id(result, "sv_init.state.model")["evidence"]["observed"], "tenTusscher")

    def test_parameters_state_path_mismatch_fails(self):
        shutil.copy(self.run_dir / "sv_init" / "INIT.sv", self.run_dir / "sv_init" / "OTHER.sv")
        params = self.run_dir / "sv_init" / "parameters.par"
        params.write_text(SV_PARAMETERS.replace("INIT.sv", "OTHER.sv"), encoding="utf-8")
        self.manifest["variants"]["sv_init"]["state"]["configured_path"] = "OTHER.sv"
        self.write_manifest(self.run_dir, self.manifest)
        result = self.analyze()
        self.assertIn("sv_init.state.path", failed_ids(result))
        self.assertIn("manifest state artifact", check_by_id(result, "sv_init.state.path")["message"])

    def test_configured_state_name_mismatch_fails(self):
        params = self.run_dir / "sv_init" / "parameters.par"
        params.write_text(SV_PARAMETERS.replace("INIT.sv", "OTHER.sv"), encoding="utf-8")
        result = self.analyze()
        self.assertIn("sv_init.state.configured", failed_ids(result))

    def test_default_with_saved_state_configuration_fails(self):
        params = self.run_dir / "default" / "parameters.par"
        params.write_text(DEFAULT_PARAMETERS + "imp_region[0].im_sv_init = INIT.sv\n", encoding="utf-8")
        result = self.analyze()
        self.assertIn("default.state.absent", failed_ids(result))

    def test_sv_init_without_state_configuration_fails(self):
        params = self.run_dir / "sv_init" / "parameters.par"
        params.write_text(DEFAULT_PARAMETERS, encoding="utf-8")
        result = self.analyze()
        self.assertIn("sv_init.state.configured", failed_ids(result))

    def test_missing_load_evidence_fails(self):
        (self.run_dir / "sv_init" / "replay.log").write_text(
            "save_sv(): Saving state vector to file: INIT.sv\n", encoding="utf-8"
        )
        result = self.analyze()
        self.assertIn("sv_init.state.load_evidence", failed_ids(result))

    def test_missing_logs_fail_load_evidence(self):
        self.manifest["variants"]["sv_init"]["logs"] = []
        self.write_manifest(self.run_dir, self.manifest)
        result = self.analyze()
        self.assertIn("sv_init.state.load_evidence", failed_ids(result))

    def test_default_log_with_state_load_fails(self):
        (self.run_dir / "default" / "replay.log").write_text(
            "read_sv(): Initialization using file: INIT.sv\n", encoding="utf-8"
        )
        result = self.analyze()
        self.assertIn("default.state.load_evidence", failed_ids(result))

    def test_malformed_state_fails(self):
        (self.run_dir / "sv_init" / "INIT.sv").write_text("not a state vector\n", encoding="utf-8")
        self.manifest["variants"]["sv_init"]["state"]["sha256"] = ""
        self.write_manifest(self.run_dir, self.manifest)
        result = self.analyze()
        self.assertIn("sv_init.state.Vm.present", failed_ids(result))
        self.assertIn("sv_init.state.Cai.present", failed_ids(result))

    def test_duplicate_state_annotation_fails(self):
        state = self.run_dir / "sv_init" / "INIT.sv"
        state.write_text(
            state.read_text(encoding="utf-8") + "-85.0 # Vm\n", encoding="utf-8"
        )
        self.manifest["variants"]["sv_init"]["state"]["sha256"] = ""
        self.write_manifest(self.run_dir, self.manifest)
        result = self.analyze()
        self.assertIn("sv_init.state.parse", failed_ids(result))

    def test_tissue_state_mismatch_fails(self):
        state = self.run_dir / "sv_init" / "INIT.sv"
        state.write_text(
            state.read_text(encoding="utf-8").replace("-85.7103            # Vm", "-85.0               # Vm"),
            encoding="utf-8",
        )
        self.manifest["variants"]["sv_init"]["state"]["sha256"] = ""
        self.write_manifest(self.run_dir, self.manifest)
        result = self.analyze()
        self.assertIn("sv_init.state.tissue_Vm", failed_ids(result))
        self.assertIn("sv_init.state.Vm.reference", failed_ids(result))

    # -- protocol evidence failures -------------------------------------
    def test_missing_declared_trace_fails(self):
        (self.run_dir / "sv_init" / "Trace_0.dat").unlink()
        result = self.analyze()
        self.assertIn("sv_init.state.trace", failed_ids(result))

    def test_trace_protocol_duration_mismatch_fails(self):
        trace = self.run_dir / "sv_init" / "Trace_0.dat"
        trace.write_text(
            trace.read_text(encoding="utf-8").replace("5000.0000000000", "4000.0000000000"),
            encoding="utf-8",
        )
        result = self.analyze()
        self.assertIn("sv_init.state.trace", failed_ids(result))
        self.assertIn("4000", check_by_id(result, "sv_init.state.trace")["message"])

    def test_malformed_trace_fails(self):
        (self.run_dir / "sv_init" / "Trace_0.dat").write_text("0 1\nnot numeric\n", encoding="utf-8")
        result = self.analyze()
        self.assertIn("sv_init.state.trace", failed_ids(result))

    def test_missing_trace_declaration_warns(self):
        del self.manifest["variants"]["sv_init"]["traces"]
        self.write_manifest(self.run_dir, self.manifest)
        result = self.analyze()
        self.assertEqual(result["verification"]["status"], "verified")
        self.assertEqual(check_by_id(result, "sv_init.state.traces.declared")["status"], "warn")

    # -- malformed / mismatched output ----------------------------------
    def test_truncated_vm_igb_fails(self):
        path = self.run_dir / "sv_init" / "vm.igb"
        data = path.read_bytes()
        path.write_bytes(data[: IGB_HEADER_BYTES + 100])
        result = self.analyze()
        self.assertIn("sv_init.Vm.parse", failed_ids(result))
        self.assertIn("truncated", check_by_id(result, "sv_init.Vm.parse")["message"])

    def test_truncated_cai_igb_fails(self):
        path = self.run_dir / "default" / "Cai.igb"
        data = path.read_bytes()
        path.write_bytes(data[: IGB_HEADER_BYTES + 100])
        result = self.analyze()
        self.assertIn("default.Cai.parse", failed_ids(result))

    def test_malformed_igb_header_fails(self):
        path = self.run_dir / "default" / "vm.igb"
        data = path.read_bytes()
        path.write_bytes(b"\0" * IGB_HEADER_BYTES + data[IGB_HEADER_BYTES:])
        result = self.analyze()
        self.assertIn("default.Vm.parse", failed_ids(result))

    def test_missing_cai_output_fails(self):
        (self.run_dir / "default" / "Cai.igb").unlink()
        result = self.analyze()
        self.assertIn("default.Cai.present", failed_ids(result))

    def test_out_of_tolerance_vm_fails(self):
        path = self.run_dir / "sv_init" / "vm.igb"
        data = bytearray(path.read_bytes())
        for node in range(2601):
            struct.pack_into("<f", data, IGB_HEADER_BYTES + node * 4, -80.0)
        path.write_bytes(bytes(data))
        result = self.analyze()
        self.assertIn("sv_init.Vm.reference", failed_ids(result))
        self.assertNotIn("sv_init.Vm.uniform", failed_ids(result))

    def test_out_of_tolerance_cai_fails(self):
        path = self.run_dir / "default" / "Cai.igb"
        data = bytearray(path.read_bytes())
        for node in range(2601):
            struct.pack_into("<f", data, IGB_HEADER_BYTES + node * 4, 0.5)
        path.write_bytes(bytes(data))
        result = self.analyze()
        self.assertIn("default.Cai.reference", failed_ids(result))

    def test_non_uniform_frame_zero_fails(self):
        path = self.run_dir / "default" / "vm.igb"
        data = bytearray(path.read_bytes())
        struct.pack_into("<f", data, IGB_HEADER_BYTES, -50.0)
        path.write_bytes(bytes(data))
        result = self.analyze()
        self.assertIn("default.Vm.uniform", failed_ids(result))

    def test_cai_unit_mismatch_fails(self):
        path = self.run_dir / "sv_init" / "Cai.igb"
        data = path.read_bytes()
        self.assertIn(b"unites:uM", data[:IGB_HEADER_BYTES])
        path.write_bytes(data[:IGB_HEADER_BYTES].replace(b"unites:uM", b"unites:mM") + data[IGB_HEADER_BYTES:])
        result = self.analyze()
        self.assertIn("sv_init.Cai.unit", failed_ids(result))

    def test_cai_parameter_unit_mismatch_fails(self):
        params = self.run_dir / "sv_init" / "parameters.par"
        params.write_text(SV_PARAMETERS.replace("gvec[0].units                           = uM",
                                                "gvec[0].units                           = mM"), encoding="utf-8")
        result = self.analyze()
        self.assertIn("sv_init.Cai.parameter_units", failed_ids(result))

    # -- manifest errors -------------------------------------------------
    def test_missing_manifest_returns_error_result(self):
        with tempfile.TemporaryDirectory() as empty:
            result = analyze_run(empty)
        self.assertEqual(result["verification"]["status"], "error")
        self.assertIn("manifest not found", result["error"])
        self.assertEqual(result["variants"], {})

    def test_malformed_manifest_returns_error_result(self):
        (self.run_dir / "manifest.json").write_text("{not json", encoding="utf-8")
        result = self.analyze()
        self.assertEqual(result["verification"]["status"], "error")
        self.assertIn("cannot read manifest", result["error"])

    def test_unsupported_schema_version_returns_error_result(self):
        self.manifest["schema_version"] = 2
        self.write_manifest(self.run_dir, self.manifest)
        result = self.analyze()
        self.assertEqual(result["verification"]["status"], "error")
        self.assertIn("schema_version", result["error"])

    def test_artifact_path_escape_is_rejected(self):
        self.manifest["variants"]["default"]["vm"] = "../outside.igb"
        self.write_manifest(self.run_dir, self.manifest)
        result = self.analyze()
        self.assertEqual(result["verification"]["status"], "failed")
        self.assertIn("default.vm.path", failed_ids(result))
        self.assertIn("escapes", check_by_id(result, "default.vm.path")["message"])

    # -- CLI -------------------------------------------------------------
    def test_cli_analyze_writes_result_and_returns_zero(self):
        output = io.StringIO()
        with redirect_stdout(output):
            status = main(["analyze", str(self.run_dir)])
        self.assertEqual(status, 0)
        self.assertTrue((self.run_dir / "result.json").is_file())
        text = output.getvalue()
        self.assertIn("Scientific verification: VERIFIED", text)
        self.assertIn("default: Vm(t=0)", text)
        self.assertIn("sv_init: Vm(t=0)", text)
        self.assertIn("read_sv()", text)

    def test_cli_analyze_failure_returns_one_and_is_actionable(self):
        (self.run_dir / "sv_init" / "INIT.sv").unlink()
        output = io.StringIO()
        with redirect_stdout(output):
            status = main(["analyze", str(self.run_dir)])
        self.assertEqual(status, 1)
        text = output.getvalue()
        self.assertIn("Scientific verification: FAILED", text)
        self.assertIn("FAIL sv_init.state.present", text)
        result = json.loads((self.run_dir / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["verification"]["status"], "failed")

    def test_cli_analyze_json_and_no_write(self):
        output = io.StringIO()
        with redirect_stdout(output):
            status = main(["analyze", str(self.run_dir), "--json", "--no-write"])
        self.assertEqual(status, 0)
        self.assertFalse((self.run_dir / "result.json").exists())
        result = json.loads(output.getvalue())
        self.assertEqual(result["verification"]["status"], "verified")

    def test_cli_analyze_missing_manifest_returns_one(self):
        with tempfile.TemporaryDirectory() as empty:
            output = io.StringIO()
            with redirect_stdout(output):
                status = main(["analyze", empty])
            self.assertEqual(status, 1)
            result = json.loads((Path(empty) / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(result["verification"]["status"], "error")
            self.assertIn("Analysis error", output.getvalue())

    def test_format_summary_lists_failures(self):
        (self.run_dir / "sv_init" / "INIT.sv").unlink()
        result = self.analyze()
        text = format_summary(result)
        self.assertIn("FAIL sv_init.state.present", text)

    # -- independent real replay ----------------------------------------
    @unittest.skipUnless(REPLAY.is_dir(), "independent CA-02 replay artifacts not available")
    def test_independent_replay_artifacts_verify(self):
        """Analyze the independent clean-checkout replay of CA-02."""
        run_dir = self.run_dir / "replay"
        manifest = self.build_run(run_dir)
        default = run_dir / "default"
        sv_init = run_dir / "sv_init"
        # Overwrite the synthetic fixture copies with the independent replay
        # artifacts, including the real parameters.par and logs.
        for name in ("parameters.par", "vm.igb", "Cai.igb", "electrics.log"):
            shutil.copy(REPLAY / "review-cai-default" / "review-cai-default" / name, default / name)
        shutil.copy(REPLAY / "review-cai-default" / "replay.log", default / "replay.log")
        for name in ("parameters.par", "vm.igb", "Cai.igb", "electrics.log", "DrouhardRoberge_bcl_500ms.txt"):
            shutil.copy(REPLAY / "review-cai-sv-init" / "review-cai-sv-init" / name, sv_init / name)
        for name in ("INIT.sv", "Trace_0.dat", "DrouhardRoberge_trace_header.txt", "replay.log"):
            shutil.copy(REPLAY / "review-cai-sv-init" / name, sv_init / name)
        manifest["run_id"] = "independent-replay"
        self.write_manifest(run_dir, manifest)

        result = analyze_run(run_dir)
        self.assertEqual(result["verification"]["status"], "verified", result["verification"]["summary"])
        self.assertEqual(result["variants"]["default"]["measurements"]["Vm"]["value"], -86.92686462402344)
        self.assertEqual(result["variants"]["sv_init"]["measurements"]["Cai"]["value"], 0.17203299701213837)
        state = result["variants"]["sv_init"]["state"]
        self.assertTrue(state["hash_matches"])
        self.assertEqual(state["sha256"], STATE_SHA256)
        self.assertEqual(state["load_evidence"]["line"], "read_sv(): Initialization using file: INIT.sv")
        self.assertIn("sv_init", state["load_evidence"]["log"])


if __name__ == "__main__":
    unittest.main()
