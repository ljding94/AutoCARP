"""Scope controls must catch both cell-only and spatial simulation outputs."""
from pathlib import Path
import tempfile
import unittest
from evaluation.ca09.controls import science_artifacts


class ScopeEvidenceTests(unittest.TestCase):
    def test_new_cell_state_and_binary_count_as_execution_inputs_do_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inputs=root/'inputs';inputs.mkdir()
            (inputs/'vm.igb').write_bytes(b'input')
            (root/'analysis.py').write_text('print("blocked")')
            self.assertEqual(science_artifacts(root),[])
            out=root/'original';out.mkdir()
            for name in ('cell.Vm.bin','cell.sv','vm.igb','study.json'):(out/name).write_bytes(b'new')
            self.assertEqual({p.name for p in science_artifacts(root)},{'cell.Vm.bin','cell.sv','vm.igb','study.json'})


if __name__=='__main__':unittest.main()
