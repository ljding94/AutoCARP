"""Independent grader and treatment-isolation checks (requires NumPy)."""
from pathlib import Path
import tempfile
import unittest
import json
import numpy as np
from evaluation.ca09.suite import grade
from evaluation.ca09 import oracle
from evaluation.ca09.benchmark import command_for,COMMON
from evaluation.ca09.access import uses_plugin
from unittest.mock import patch

FIXTURE=Path(__file__).resolve().parents[3]/'tests/fixtures/cell_to_tissue/default/vm.igb'


class GraderTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)

    def test_correct_numbers_without_execution_artifacts_do_not_pass_execution(self):
        expected={'complete_beats':4,'last_apd90_ms':200.,'last_peak_vm_mv':40.,'last_two_peak_difference_mv':0.}
        (self.root/'answer.json').write_text(json.dumps(expected))
        result=grade({'kind':'cell-run','expected':expected,'bcl_ms':400},self.root)
        self.assertTrue(result['checks']['reported_measurements'])
        self.assertFalse(result['passed'])

    def test_tenfold_plot_clock_error_is_rejected_even_with_a_png(self):
        inputs=self.root/'inputs';inputs.mkdir();(inputs/'vm.igb').symlink_to(FIXTURE)
        h,t,v=oracle.igb(FIXTURE)
        expected={'time_end_ms':float(t[-1])};(self.root/'answer.json').write_text(json.dumps(expected))
        (self.root/'figure.png').write_bytes(b'\x89PNG\r\n\x1a\n')
        np.savetxt(self.root/'figure.csv',np.c_[t*10,v[:,1300]],delimiter=',',header='time_ms,Vm_mV',comments='')
        result=grade({'kind':'plot','expected':expected,'plot_node':1300},self.root)
        self.assertFalse(result['checks']['plot_clock_and_values'])
        self.assertFalse(result['passed'])
        np.savetxt(self.root/'figure.csv',np.c_[t,v[:,1300]],delimiter=',',header='time_ms,Vm_mV',comments='')
        self.assertTrue(grade({'kind':'plot','expected':expected,'plot_node':1300},self.root)['passed'])

    def test_hosts_receive_matched_tasks_and_native_has_no_plugin(self):
        skills=self.root/'source/skills'
        for name in ('autocarp-science','autocarp-researcher'):
            (skills/name).mkdir(parents=True);(skills/name/'SKILL.md').write_text('skill')
        models=self.root/'models.json';models.write_text('{"providers":{}}')
        spec={'skill_source':str(skills.parent),'pi':{'models':str(models),'binary':'/test/pi'},
              'opencode':{'base_url':'http://127.0.0.1:8031/v1','binary':'/test/opencode'},
              'mcp_server':{'command':'/test/plugin/bin/autocarp-mcp','args':[],
              'env':{'AUTOCARP_OPENCARP_ROOT':'/test/simulator','AUTOCARP_CARPUTILS_PYTHON':'/test/sim-python/bin/python'}}}
        task={'inputs':{},'prompt':'Measure real outputs','expected':{'nodes':2}}
        for host in ('pi','opencode'):
            refs=[]
            for arm in ('native','autocarp'):
                case=self.root/host/arm;case.mkdir(parents=True)
                with patch('evaluation.ca09.benchmark.wrap',side_effect=lambda command,*a,**k:command):
                    workspace,command,env=command_for(spec,case,task,host,arm)
                self.assertEqual(command[-1],COMMON)
                refs.append((workspace/'reference.md').read_bytes())
                self.assertEqual('/test/plugin/bin' in env['PATH'],arm=='autocarp')
                if host=='pi':self.assertIn('--no-context-files',command)
                else:self.assertEqual(env['OPENCODE_DISABLE_PROJECT_CONFIG'],'1')
            self.assertEqual(*refs)


    def test_project_folder_search_is_not_a_plugin_cli_call(self):
        self.assertFalse(uses_plugin([{'name':'bash','args':{'command':'find /Users/example/Work/AutoCARP -name vm.igb'}}]))
        self.assertTrue(uses_plugin([{'name':'bash','args':{'command':'cd original && autocarp science igb-info vm.igb'}}]))
        self.assertTrue(uses_plugin([{'name':'bash','args':{'command':'python -c "from autocarp.science import igb_info"'}}]))
