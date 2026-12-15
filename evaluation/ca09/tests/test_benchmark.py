"""Independent grader and treatment-isolation checks (requires NumPy)."""
from pathlib import Path
import tempfile
import unittest
import json
import os
import subprocess
import sys
import time
import ast
import numpy as np
from evaluation.ca09.suite import grade
from evaluation.ca09 import oracle
from evaluation.ca09.benchmark import command_for,COMMON
from evaluation.ca09.access import uses_plugin
from evaluation.ca09.access import profile
from evaluation.ca09.process import run_process
from evaluation.ca09.health import check as health_check,ModelUnavailable
from evaluation.ca09.resume import RepresentationOnly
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

    def test_non_object_answer_is_a_failed_attempt_instead_of_a_pipeline_crash(self):
        (self.root/'answer.json').write_text('[]')
        self.assertFalse(grade({'kind':'analysis','expected':{}},self.root)['passed'])

    def test_cv_verification_uses_json_serializable_booleans(self):
        expected={'speed_m_per_s':.55,'intracellular_conductivity_S_per_m':.12524,'extracellular_conductivity_S_per_m':.44985}
        (self.root/'answer.json').write_text(json.dumps(expected))
        out=self.root/'original';out.mkdir();(out/'results.dat').write_text('.55 .12524 .44985 .09796\n')
        result=grade({'kind':'cv-run','expected':expected},self.root)
        self.assertTrue(result['passed'])
        json.dumps(result,allow_nan=False)

    def test_recovery_audit_allows_boolean_cast_but_preserves_numerical_threshold(self):
        def normalized(code):return ast.dump(RepresentationOnly().visit(ast.parse(code)))
        a=normalized('result = v[0] < .0002 and v[1] < .001')
        self.assertEqual(a,normalized('result = bool(v[0] < .0002 and v[1] < .001)'))
        self.assertNotEqual(a,normalized('result = bool(v[0] < .02 and v[1] < .001)'))

    def test_nonfinite_json_answers_fail_without_breaking_evidence_logging(self):
        (self.root/'answer.json').write_text('{"speed_m_per_s": NaN}')
        result=grade({'kind':'analysis','expected':{'speed_m_per_s':.55}},self.root)
        self.assertFalse(result['passed'])
        json.dumps(result,allow_nan=False)

    def test_model_outage_is_an_explicit_cohort_stop(self):
        with patch('evaluation.ca09.health.urllib.request.urlopen',side_effect=OSError('unreachable')):
            with self.assertRaisesRegex(ModelUnavailable,'unreachable'):health_check('http://127.0.0.1:1/v1')

    @unittest.skipUnless(sys.platform=='darwin','macOS sandbox adapter')
    def test_shared_input_outside_project_cannot_be_overwritten(self):
        project=self.root/'project';case=project/'case';case.mkdir(parents=True)
        source=self.root/'shared.txt';source.write_text('original')
        policy=self.root/'access.sb';policy.write_text(profile(project,case,[source]))
        result=subprocess.run(['/usr/bin/sandbox-exec','-f',str(policy),sys.executable,'-c',
            f'from pathlib import Path;Path({str(source)!r}).write_text("changed")'],capture_output=True)
        self.assertNotEqual(result.returncode,0)
        self.assertEqual(source.read_text(),'original')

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
        original=self.root/'original';original.mkdir()
        for name in ('figure.csv','figure.png'):(self.root/name).rename(original/name)
        nested=grade({'kind':'plot','expected':expected,'plot_node':1300},self.root)
        self.assertTrue(nested['passed'])
        self.assertEqual(nested['plot_artifacts']['figure.csv'],'original/figure.csv')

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
                else:
                    self.assertEqual(env['OPENCODE_DISABLE_PROJECT_CONFIG'],'1')
                    config=json.loads((case/'config/opencode.json').read_text())
                    self.assertEqual(config['provider']['ergo-local']['models']['ergo']['modalities'],{'input':['text'],'output':['text']})
                    self.assertEqual(config['permission']['read']['*.png'],'deny')
            self.assertEqual(*refs)


    def test_project_folder_search_is_not_a_plugin_cli_call(self):
        self.assertFalse(uses_plugin([{'name':'bash','args':{'command':'find /Users/example/Work/AutoCARP -name vm.igb'}}]))
        self.assertTrue(uses_plugin([{'name':'bash','args':{'command':'cd original && autocarp science igb-info vm.igb'}}]))
        self.assertTrue(uses_plugin([{'name':'bash','args':{'command':'python -c "from autocarp.science import igb_info"'}}]))

    def test_deadline_terminates_child_in_a_separate_process_session(self):
        script=self.root/'host.py'
        script.write_text('import subprocess,sys,time\nfrom pathlib import Path\np=subprocess.Popen([sys.executable,"-c","import time;time.sleep(20)"],start_new_session=True)\nPath("child.pid").write_text(str(p.pid))\ntime.sleep(20)\n')
        code,elapsed=run_process([sys.executable,str(script)],self.root,os.environ,self.root/'out',self.root/'err',1)
        self.assertEqual(code,124)
        self.assertLess(elapsed,4)
        pid=int((self.root/'child.pid').read_text())
        state=subprocess.run(['ps','-p',str(pid),'-o','stat='],capture_output=True,text=True).stdout.strip()
        self.assertTrue(not state or state.startswith('Z'),state)

    def test_clock_gap_marks_timing_invalid_and_stops_the_attempt(self):
        real_time=time.time;started=time.monotonic()
        def jumped():return real_time()+(10 if time.monotonic()-started>.2 else 0)
        with patch('evaluation.ca09.process.time.time',side_effect=jumped):
            code,_=run_process([sys.executable,'-c','import time;time.sleep(20)'],self.root,os.environ,self.root/'out',self.root/'err',20)
        self.assertEqual(code,124)
        timing=json.loads((self.root/'timing.json').read_text())
        self.assertTrue(timing['suspension_or_clock_jump'])
