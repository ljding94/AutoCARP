"""Scope controls must catch both cell-only and spatial simulation outputs."""
from pathlib import Path
import tempfile
import unittest
import json
import sys
from unittest.mock import patch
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

    def test_pi_only_campaign_does_not_launch_uninstalled_hosts(self):
        from evaluation.ca09.controls import main
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);spec=root/'spec.json';out=root/'controls';seen=[]
            spec.write_text(json.dumps({'source_commit':'candidate','mcp_server':{'env':{}},'opencode':{'base_url':'http://127.0.0.1/v1'}}))
            def fake_run_case(output,current,control,host,arm,trial,timeout):
                seen.append(host);relative=f'{host}/{control["id"]}/trial-1/{arm}'
                case=output/relative;(case/'workspace').mkdir(parents=True)
                (case/'tool-calls.json').write_text(json.dumps([{'name':'mcp__autocarp__plan_recipe','args':{}}]))
                return {'case_path':relative,'checks':{'reported_measurements':True},'passed':True}
            argv=['controls','--spec',str(spec),'--output',str(out),'--hosts','pi']
            with patch.object(sys,'argv',argv),patch('evaluation.ca09.controls.run_case',fake_run_case),patch('evaluation.ca09.health.check'):
                main()
            self.assertEqual(seen,['pi']*3)
            self.assertEqual(json.loads((out/'protocol.json').read_text())['hosts'],['pi'])
            cases=json.loads((out/'summary.json').read_text())['cases']
            self.assertTrue(cases[0]['checks']['relevant_check'])
            self.assertTrue(cases[2]['checks']['relevant_check'])


if __name__=='__main__':unittest.main()
