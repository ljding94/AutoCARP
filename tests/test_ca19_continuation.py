"""Portable no-model controller smokes; set AUTOCARP_EVALUATOR_SOURCE if needed."""
import contextlib, hashlib, importlib.util, io, json, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
SOURCE=Path(os.environ['AUTOCARP_EVALUATOR_SOURCE']) if os.environ.get('AUTOCARP_EVALUATOR_SOURCE') else next(p for p in Path(__file__).resolve().parents if (p/'evaluation/multimodel/iteration.py').is_file())
sys.path.insert(0,str(SOURCE))
from evaluation.multimodel import iteration as loop
SCRIPT=Path(os.environ.get('AUTOCARP_CONTINUATION_SCRIPT',str(HERE/'continue-final-candidate.py' if (HERE/'continue-final-candidate.py').exists() else SOURCE/'evaluation/multimodel/ca19_continuation.py')))
module_spec=importlib.util.spec_from_file_location('continuation_draft',SCRIPT);controller=importlib.util.module_from_spec(module_spec);module_spec.loader.exec_module(controller)

class ControllerTests(unittest.TestCase):
    def scenario(self,base,passes=8,qual_fail=False,mode='verify-existing',stop_after=None):
        runs=base/'runs';origin=runs/'loop';root=runs/'controller';wheel=base/'candidate.whl';wheel.write_bytes(b'synthetic-wheel')
        spec={'variants':{'revised_plugin':{'command':sys.executable,'source_commit':controller.C3,'wheel':str(wheel)}}}
        spec_path=base/'spec.json';loop.save_new(spec_path,spec)
        plan={'evaluator':{'commit':controller.EVALUATOR},'max_wall_s':21600,'models':{}}
        loop.save_new(origin/'plan.json',plan);loop.save_new(origin/'started.json',{'deadline_unix':time.time()+12000})
        def records(count):
            rows=[{'model':m,'task_id':tid,'passed':True,'cleanup_passed':True,'inputs_unchanged':True,'interrupted':False} for m,ids in loop.DIAGNOSTIC.items() for tid in ids]
            for row in rows[:8-count]:row['passed']=False
            return rows
        cohorts={'02':records(5)}
        def write_rows(candidate):
            for row in cohorts[candidate]:loop.save_new(origin/'candidates'/candidate/'diagnostic'/row['model']/row['task_id']/'result.json',row)
        write_rows('02')
        for candidate in ('01','02'):loop.save_new(origin/'candidates'/candidate/'candidate.json',{'id':candidate})
        c2job=base/'c2-job.json';loop.save_new(c2job,{'state':'succeeded'})
        qual=base/'qualify.py';qual.write_text('# Synthetic, never actually executed.\n')
        job=base/'qual-job.json';loop.save_new(job,{'argv':[sys.executable,str(qual)]})
        jobstatus=base/'qual-status.json';loop.save_new(jobstatus,{'state':'succeeded'})
        gates={role:base/(role+'.json') for role in ('core_gate','delivery_gate','completion_gate','macro_gate')}
        def write_gates():
            for path in gates.values():loop.save_new(path,{'passed':True,'candidate_commit':controller.C3,'wheel_sha256':loop.sha(wheel)})
        if mode=='verify-existing':write_gates()
        paired=base/'paired.py';paired.write_text('# Synthetic paired implementation; not executed.\n')
        policy={'manager_reviewed':True,'helper_inference_finished':True,'allow_candidate03':True,'allow_paired_only_after_fixed_gate':True,'candidate_id':'03','candidate_commit':controller.C3,'max_candidates':3,
          'controller_sha256':loop.sha(SCRIPT),'controller_root':str(root),'original_loop':str(origin),'evaluator_source':str(SOURCE),'original_plan_sha256':loop.sha(origin/'plan.json'),'original_started_sha256':loop.sha(origin/'started.json'),
          'spec_path':str(spec_path),'spec_sha256':loop.sha(spec_path),'wheel_sha256':loop.sha(wheel),'paired_script':str(paired),'paired_script_sha256':loop.sha(paired),'paired_root':str(runs/'paired'),'candidate02_job_status':str(c2job),
          'qualification_mode':mode,'qualifications':[{'script_path':str(qual),'script_sha256':loop.sha(qual),'argv':[sys.executable,str(qual)],'timeout_s':30,'cleanup_roots':[str(runs/'qual-fresh')]}],
          'qualification_jobs':[{'manifest_path':str(job),'manifest_sha256':loop.sha(job),'status_path':str(jobstatus)}],'qualified_gate_sha256':{},'gates':[str(v) for v in gates.values()],
          'reviewed_closed_results':[],'reflection_template':{'hypothesis':'Reviewed generic source changes','trace_evidence':'Only explicitly listed prior closed failures reviewed','proposed_scope':'Final fixed candidate only','cost_accounting':'Unknown control-plane costs remain unknown','builder_resources':[]},**{role:str(path) for role,path in gates.items()}}
        policy_path=base/'policy.json';loop.save_new(policy_path,policy);calls=[]
        def reflect(candidate_root,candidate,path):
            value=loop.load(path);self.assertFalse(value['manual_review_of_all_bound_outcomes'])
            loop.save_new(origin/'candidates'/candidate/'reflection.json',{'reflection':value,'diagnostic_results_sha256':loop.digest(cohorts[candidate])})
            if stop_after==candidate:loop.save_new(origin/'STOP',{})
        def register(*args):calls.append('register03');loop.save_new(origin/'candidates/03/candidate.json',{'id':'03'});return {'registered':'03'}
        def run_process(argv,log,timeout):
            self.assertEqual(os.environ['PYTHONPATH'],str(SOURCE));self.assertGreater(timeout,0);calls.append(argv)
            if str(qual) in argv:
                if qual_fail:return 1
                write_gates()
            elif 'evaluation.multimodel.iteration' in argv:
                cohorts['03']=records(passes);write_rows('03')
            elif '--run' in argv:
                paired_root=Path(policy['paired_root']);loop.save_new(paired_root/'aggregate.json',{'complete':True,'cases':[]})
            return 0
        patches=[patch.object(loop,'checked_plan',return_value=(plan,[])),patch.object(loop,'candidate_seal',return_value={'candidate_commit':controller.C3,'wheel_sha256':loop.sha(wheel)}),patch.object(loop,'model_seal',return_value={}),
                 patch.object(loop,'outcomes',side_effect=lambda root,candidate,phase:cohorts.get(candidate,[])),patch.object(loop,'reflect',side_effect=reflect),patch.object(loop,'register',side_effect=register),
                 patch.object(loop,'checked_candidate',return_value=({},spec)),patch.object(loop,'run_process',side_effect=run_process),patch.object(loop,'emergency_cleanup',return_value={'passed':True,'case_processes_alive_at_agent_exit':False})]
        def invoke(check=False):
            with contextlib.ExitStack() as stack:
                for item in patches:stack.enter_context(item)
                stack.enter_context(patch.dict(os.environ,{'PYTHONPATH':str(SOURCE)}))
                stack.enter_context(patch.object(sys,'argv',[str(SCRIPT),'--policy',str(policy_path),'--policy-sha256',loop.sha(policy_path),'--check' if check else '--run']))
                stack.enter_context(contextlib.redirect_stdout(io.StringIO()));controller.main()
        return locals()

    def test_success_wait_qualify_register_fixed_eight_and_conditional_paired(self):
        with tempfile.TemporaryDirectory() as directory:
            s=self.scenario(Path(directory));clock=loop.sha(s['origin']/'started.json');s['invoke']()
            self.assertEqual(loop.load(s['root']/'status.json')['state'],'paired_complete_awaiting_review')
            self.assertEqual(loop.sha(s['origin']/'started.json'),clock)
            self.assertEqual(s['calls'].count('register03'),1)
            self.assertFalse(any(str(s['qual']) in c for c in s['calls'] if isinstance(c,list)),'verify-existing must not rerun builder qualification')
            self.assertEqual(sum(isinstance(c,list) and 'evaluation.multimodel.iteration' in c for c in s['calls']),1)
            self.assertEqual(sum(isinstance(c,list) and '--freeze' in c for c in s['calls']),1)
            self.assertEqual(sum(isinstance(c,list) and '--run' in c for c in s['calls']),1)

    def test_target_unmet_stops_without_paired(self):
        with tempfile.TemporaryDirectory() as directory:
            s=self.scenario(Path(directory),passes=6);s['invoke']();self.assertEqual(loop.load(s['root']/'status.json')['state'],'stopped_target_unmet')
            self.assertFalse(any(isinstance(c,list) and '--freeze' in c for c in s['calls']))

    def test_qualification_failure_and_interrupted_phase_never_retry(self):
        for interrupted in (False,True):
            with self.subTest(interrupted=interrupted),tempfile.TemporaryDirectory() as directory:
                s=self.scenario(Path(directory),qual_fail=True,mode='execute-reviewed')
                if interrupted:loop.save_new(s['root']/'phases/qualify-00/started.json',{'partial':True})
                with self.assertRaises((RuntimeError,ValueError)):s['invoke']()
                count=len(s['calls'])
                with self.assertRaises(ValueError):s['invoke']()
                self.assertEqual(len(s['calls']),count);self.assertNotIn('register03',s['calls'])

    def test_stop_blocks_all_new_phases(self):
        with tempfile.TemporaryDirectory() as directory:
            s=self.scenario(Path(directory));loop.save_new(s['origin']/'STOP',{})
            with self.assertRaises(InterruptedError):s['invoke']()
            self.assertFalse(s['calls'])

    def test_external_process_cwd_and_pythonpath_are_evaluator_source(self):
        with tempfile.TemporaryDirectory() as directory,patch.dict(os.environ,{'PYTHONPATH':str(SOURCE)}):
            path=Path(directory)/'safe.log'
            code=loop.run_process([sys.executable,'-c','import os,json; print(json.dumps({"cwd":os.getcwd(),"pythonpath":os.environ.get("PYTHONPATH")}))'],path,10)
            self.assertEqual(code,0);value=json.loads(path.read_text())
            self.assertEqual(Path(value['cwd']).resolve(),SOURCE.resolve());self.assertEqual(value['pythonpath'],str(SOURCE))

    def test_stop_between_phases_blocks_qualification_registration_and_freeze(self):
        for candidate in ('02','03'):
            with self.subTest(candidate=candidate),tempfile.TemporaryDirectory() as directory:
                s=self.scenario(Path(directory),stop_after=candidate)
                with self.assertRaises(InterruptedError):s['invoke']()
                self.assertFalse(any(isinstance(c,list) and '--freeze' in c for c in s['calls']))
                if candidate=='02':self.assertFalse(s['calls'])

    def test_exhausted_original_deadline_never_starts_phase_or_resets_clock(self):
        with tempfile.TemporaryDirectory() as directory:
            s=self.scenario(Path(directory));clock=loop.sha(s['origin']/'started.json')
            with patch.object(loop,'remaining',return_value=0),self.assertRaises(RuntimeError):s['invoke']()
            self.assertFalse(s['calls']);self.assertEqual(loop.sha(s['origin']/'started.json'),clock)

    def test_code_spec_receipt_mutations_rejected(self):
        for kind in ('code','spec','receipt'):
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as directory:
                s=self.scenario(Path(directory))
                if kind=='code':
                    value=loop.load(s['policy_path']);value['controller_sha256']='0'*64;s['policy_path'].write_text(json.dumps(value))
                elif kind=='spec':s['spec_path'].write_text('{}')
                else:
                    s['invoke']();(s['root']/'phases/qualified/result.json').write_text('{}')
                count=len(s['calls'])
                with self.assertRaises((ValueError,KeyError)):s['invoke']()
                self.assertEqual(len(s['calls']),count)

if __name__=='__main__':unittest.main(verbosity=2)
