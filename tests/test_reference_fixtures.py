import array
import hashlib
import json
import sys
import unittest
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures" / "cell_to_tissue"
IGB_HEADER_BYTES = 1024
IGB_FRAMES = 51
IGB_NODES = 2601


def read_igb_frame(path, frame=0):
    """Read one frame of the little-endian float32 IGB fixtures."""
    values = array.array("f")
    with path.open("rb") as stream:
        stream.seek(IGB_HEADER_BYTES)
        values.fromfile(stream, IGB_FRAMES * IGB_NODES)
    if sys.byteorder != "little":
        values.byteswap()
    start = frame * IGB_NODES
    return values[start:start + IGB_NODES]


def read_state_vector(path):
    """Read annotated state entries and the bare model name from an INIT.sv file."""
    entries = {}
    model = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if "#" in line:
            value, name = line.split("#", 1)
            entries[name.strip()] = value.strip()
        elif line.strip():
            model = line.strip()
    return model, entries


class ReferenceFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (FIXTURES / "provenance.json").open(encoding="utf-8") as stream:
            cls.provenance = json.load(stream)
        with (FIXTURES / "measurements.json").open(encoding="utf-8") as stream:
            cls.measurements = json.load(stream)

    def test_fixture_hashes_match_provenance(self):
        for relative, record in self.provenance["fixtures"].items():
            with self.subTest(fixture=relative):
                path = FIXTURES / relative
                self.assertEqual(path.stat().st_size, record["bytes"])
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                self.assertEqual(digest, record["sha256"])

    def test_initial_voltage_and_calcium_match_the_tutorial(self):
        tolerances = self.measurements["tolerances"]
        for name, variant in self.measurements["variants"].items():
            with self.subTest(variant=name):
                vm = read_igb_frame(FIXTURES / variant["vm_source"].split(" frame")[0])
                cai = read_igb_frame(FIXTURES / variant["cai_source"].split(" frame")[0])
                self.assertTrue(all(value == vm[0] for value in vm))
                self.assertTrue(all(value == cai[0] for value in cai))
                self.assertAlmostEqual(vm[0], variant["tutorial_vm_mV"], delta=tolerances["vm_abs_mV"])
                self.assertAlmostEqual(cai[0], variant["tutorial_cai"], delta=tolerances["cai_abs_uM"])
                self.assertEqual(vm[0], variant["vm_t0_mV_float32"])
                self.assertEqual(cai[0], variant["cai_t0_uM_float32"])

    def test_saved_state_handoff_matches_the_single_cell_protocol(self):
        model, state = read_state_vector(FIXTURES / "sv_init" / "INIT.sv")
        self.assertEqual(model, self.measurements["model"])
        self.assertEqual(float(state["Vm"]), self.measurements["variants"]["sv_init"]["vm_t0_mV"])
        self.assertEqual(float(state["Cai"]), self.measurements["variants"]["sv_init"]["cai_t0_uM"])

        header = (FIXTURES / "sv_init" / "DrouhardRoberge_trace_header.txt").read_text(encoding="utf-8").split()
        self.assertEqual(header, ["IK", "INa", "IX", "Isi", "V"])
        trace = (FIXTURES / "sv_init" / "Trace_0.dat").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(trace), 2)
        self.assertEqual(float(trace[-1].split()[0]), 5000.0)

        fout = (FIXTURES / "sv_init" / "DrouhardRoberge_bcl_500ms.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(float(fout[-1].split()[0]), 5000.0)
        self.assertAlmostEqual(float(fout[-1].split()[1]), -85.7103, places=3)


if __name__ == "__main__":
    unittest.main()
