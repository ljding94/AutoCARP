"""No-model acceptance, isolation, clock, cost and no-retry checks."""
import contextlib, importlib.util, io, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

SOURCE=Path(os.environ.get('AUTOCARP_EVALUATOR_SOURCE',str(Path(__file__).resolve().parents[1])))
sys.path.insert(0,str(SOURCE))
from evaluation.multimodel import iteration as loop
SCRIPT=Path(os.environ.get('AUTOCARP_ACCEPTED_SCRIPT',str(Path(__file__).resolve().parents[1]/'evaluation/multimodel/accepted_comparison.py')))
spec=importlib.util.spec_from_file_location('accepted_draft',SCRIPT);accepted=importlib.util.module_from_spec(spec);spec.loader.exec_module(accepted)

class Fixture:
    def __init__(self,base):
        self.base=Path(base).resolve();self.parent=self.base/'parent';self.root=self.base/'new';self.release=self.base/'release.json'
        self.tasks=[{'id':tid,'family':'test','seconds':seconds,'prompt':'unchanged'} for tid,seconds in zip(loop.CONFIRMATION,[300,300,480,900,240,1200])]
        self.plan={'evaluator':{'commit':accepted.EVALUATOR_COMMIT},'models':{},'data':{},'graders':{'unchanged':'seal'},'prompt_sha256':{t['id']:'promptseal' for t in self.tasks}}
        self.rows=[{'model':m,'task_id':tid,'passed':(m,tid) not in {('ergo','workflow-cell'),('gemma31b','organ-150')},'cleanup_passed':True,'inputs_unchanged':True,'interrupted':False} for m,ids in loop.DIAGNOSTIC.items() for tid in ids]
        self.record={'seal':{'candidate_commit':accepted.CANDIDATE_COMMIT,'wheel_sha256':accepted.WHEEL_SHA256},'spec_sha256':accepted.SPEC_SHA256}
        self.spec={'model_profiles':[{'key':'ergo','config':'frozen-model.json','selection':{'id':'frozen-ergo'}}], 'variants':{'revised_plugin':{'source_commit':accepted.CANDIDATE_COMMIT,'wheel':'frozen.whl','skill_source':'frozen/.agents','command':['frozen-python','-m','autocarp.mcp_server']}},'common':{'pi':{},'mcp_server':{'env':{'scientific':'same'}}}}
        loop.save_new(self.parent/'plan.json',self.plan);loop.save_new(self.parent/'started.json',{'deadline_unix':1})
        self.candidate=self.parent/'candidates/03';loop.save_new(self.candidate/'candidate.json',self.record)
        (self.candidate/'required-suite.log').write_text('passed real test fixture\n');loop.save_new(self.candidate/'required-suite.json',{'passed':True,'log_sha256':loop.sha(self.candidate/'required-suite.log')})
        self.approval={k:True for k in ('helper_inference_finished','candidate_frozen','user_accepts_six_of_eight','old_strict_gate_failed_acknowledged','new_six_hour_experiment_authorized','known_variants_not_unseen_acknowledged','historical_baseline_not_new_control_acknowledged')}
        self.approval.update(experiment_root=str(self.root),parent_loop=str(self.parent),candidate_commit=accepted.CANDIDATE_COMMIT,wheel_sha256=accepted.WHEEL_SHA256,spec_sha256=accepted.SPEC_SHA256,parent_outcomes_sha256=loop.digest(self.rows),code_sha256=loop.sha(SCRIPT),accepted_result={'passed':6,'total':8,'old_strict_gate_passed':False,'failed_required_sentinel':'ergo/workflow-cell'},qualification_gates={})
        for role in ('core','original_delivery','completion','macro'):
            path=self.base/(role+'.json');loop.save_new(path,{'passed':True,'candidate_commit':accepted.CANDIDATE_COMMIT,'wheel_sha256':accepted.WHEEL_SHA256});self.approval['qualification_gates'][role]={'path':str(path),'sha256':loop.sha(path)}
        admission=self.base/'acceptance.json';loop.save_new(admission,{'state':'accepted_product_for_separate_comparison','accepted_candidate_commit':accepted.CANDIDATE_COMMIT,'candidate_wheel_sha256':accepted.WHEEL_SHA256});self.approval['user_acceptance']={'path':str(admission),'sha256':loop.sha(admission)}
        self.write_release()
    def write_release(self):self.release.write_text(json.dumps(self.approval))
    @contextlib.contextmanager
    def patches(self):
        with patch.object(accepted,'EVALUATOR',SOURCE),patch.object(accepted,'PARENT_OUTCOMES_SHA256',loop.digest(self.rows)),patch.object(loop,'checked_plan',return_value=(self.plan,self.tasks)),patch.object(loop,'checked_candidate',return_value=(self.record,self.spec)),patch.object(loop,'outcomes',return_value=self.rows):yield
    def call(self,*extra):
        with patch.object(sys,'argv',[str(SCRIPT),'--root',str(self.root),*extra]),contextlib.redirect_stdout(io.StringIO()):accepted.main()
    def freeze(self):self.call('--freeze','--loop',str(self.parent),'--release',str(self.release),'--release-sha256',loop.sha(self.release))
    def snapshot(self):return {str(p.relative_to(self.parent)):p.read_bytes() for p in self.parent.rglob('*') if p.is_file()}
    def source(self,job,arm,passed=True):
        return {'task_id':job['task_id'],'family':'test','arm':arm,'trial':1,'model':'fixture/'+job['model'],'passed':passed,'failure_class':'accepted' if passed else 'scientific_failure','duration_s':2,'tool_calls':3,'usage':{'input':1,'output':2,'cacheRead':0,'cacheWrite':0},'usage_coverage':{'complete':True},'checks':{'inputs_unchanged':True},'execution_integrity':{'cleanup_passed':True},'case_path':'pi/'+job['task_id']+'/trial-1/'+arm}
    def fake_worker(self,command,log,timeout):
        folder=Path(log).parent;job=loop.load(folder/'started.json')['job'];loop.save_new(folder/'cohort/summary.json',{'cases':[self.source(job,arm,arm=='revised_plugin') for arm in job['arms']]});return 0

class AcceptedComparisonTests(unittest.TestCase):
    def test_freeze_and_complete_24_preserve_parent_and_primary_failed_pairs_no_retry(self):
        with tempfile.TemporaryDirectory() as d:
            f=Fixture(d);before=f.snapshot()
            with f.patches(),patch.object(loop,'run_process',side_effect=f.fake_worker) as launch,patch.object(accepted,'render_pdf'):
                f.freeze();launch.assert_not_called();f.call('--run');self.assertEqual(launch.call_count,12)
                result=loop.load(f.root/'aggregate.json');self.assertTrue(result['complete']);self.assertEqual(result['recorded_attempts'],24)
                self.assertEqual(result['per_model']['ergo']['groups']['revised_plugin']['passed'],6);self.assertEqual(result['per_model']['ergo']['groups']['native']['passed'],0)
                f.call('--run');self.assertEqual(launch.call_count,12);self.assertEqual(before,f.snapshot());self.assertFalse((f.parent/'confirmation-choice.json').exists())
                self.assertGreater(loop.load(f.root/'started.json')['deadline_unix'],1)
    def test_explicit_release_root_code_spec_and_outcomes(self):
        for field,value in [('user_accepts_six_of_eight',False),('old_strict_gate_failed_acknowledged',False),('experiment_root','/wrong'),('code_sha256','bad'),('spec_sha256','bad'),('parent_outcomes_sha256','bad')]:
            with self.subTest(field=field),tempfile.TemporaryDirectory() as d:
                f=Fixture(d);f.approval[field]=value;f.write_release()
                with f.patches(),self.assertRaisesRegex(ValueError,'acceptance release'):f.freeze()
    def test_external_release_sha_and_cross_root_reuse(self):
        with tempfile.TemporaryDirectory() as d:
            f=Fixture(d)
            with f.patches():
                with self.assertRaisesRegex(ValueError,'release SHA'):f.call('--freeze','--loop',str(f.parent),'--release',str(f.release),'--release-sha256','bad')
                f.freeze();f.root=f.base/'other'
                with self.assertRaisesRegex(ValueError,'acceptance release'):f.freeze()
    def test_clock_tamper_delete_and_full_pair_admission(self):
        for change in ('tamper','delete','expired'):
            with self.subTest(change=change),tempfile.TemporaryDirectory() as d:
                f=Fixture(d)
                with f.patches(),patch.object(loop,'remaining',return_value=0),patch.object(loop,'run_process') as launch:
                    f.freeze();f.call('--run');start=f.root/'started.json';original=start.read_bytes()
                    self.assertIn('insufficient_new',loop.load(f.root/'status.json')['state']);launch.assert_not_called()
                    if change=='tamper':start.write_text('{}')
                    elif change=='delete':start.unlink()
                    else:f.call('--run');self.assertEqual(start.read_bytes(),original);continue
                    with self.assertRaises((ValueError,FileNotFoundError)):f.call('--run')
                    launch.assert_not_called()
    def test_direct_worker_bypass_and_claim_replay_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            f=Fixture(d)
            with f.patches(),patch('evaluation.multimodel.run.run') as run:
                f.freeze()
                with self.assertRaises(FileNotFoundError):f.call('--worker','0')
                with patch.object(loop,'remaining',return_value=0):f.call('--run')
                folder=f.root/'pairs/00';loop.save_new(folder/'authorization.json',{'token':'secret','index':0});loop.save_new(folder/'worker-claim.json',{'token':'secret','index':0})
                with self.assertRaises(FileExistsError):f.call('--worker','0','--worker-token','secret')
                run.assert_not_called()
    def test_partial_costs_primary_acceptance_preserved_and_no_retry(self):
        with tempfile.TemporaryDirectory() as d:
            f=Fixture(d)
            def partial(command,log,timeout):
                folder=Path(log).parent;job=loop.load(folder/'started.json')['job'];loop.save_new(folder/'cohort/summary.json',{'cases':[f.source(job,job['arms'][0])]});(folder/'cohort/pi'/job['task_id']/'trial-1'/job['arms'][1]).mkdir(parents=True);return 1
            with f.patches(),patch.object(loop,'run_process',side_effect=partial) as launch,patch.object(loop,'emergency_cleanup',return_value={'passed':True}):
                f.freeze()
                with self.assertRaisesRegex(ValueError,'Pair infrastructure'):f.call('--run')
                result=loop.load(f.root/'aggregate.json');self.assertEqual(result['recorded_attempts'],2);self.assertTrue(result['cases'][0]['passed']);self.assertFalse(result['cases'][1]['primary_verdict_recorded']);self.assertIsNone(result['cases'][1]['tool_calls'])
                self.assertEqual(result['unattempted_slots'],22);self.assertTrue((f.root/'report.pdf').read_bytes().startswith(b'%PDF'))
                self.assertEqual(result['per_model']['ergo']['groups']['native']['passed'],1);self.assertEqual(result['per_model']['ergo']['orchestration']['groups']['native']['passed'],0)
                with self.assertRaisesRegex(ValueError,'Interrupted/incomplete'):f.call('--run')
                self.assertEqual(launch.call_count,1)
    def test_authorized_worker_uses_frozen_ca16_identical_settings_once(self):
        from evaluation.multimodel.original import FROZEN_SUMMARY
        with tempfile.TemporaryDirectory() as d:
            f=Fixture(d)
            with f.patches(),patch('evaluation.multimodel.run.run') as run:
                f.freeze()
                with patch.object(loop,'remaining',return_value=0):f.call('--run')
                folder=f.root/'pairs/00';loop.save_new(folder/'authorization.json',{'token':'secret','index':0})
                f.call('--worker','0','--worker-token','secret');args,kwargs=run.call_args
                self.assertEqual(args[1]['native'],args[1]['revised_plugin']);self.assertEqual(args[3],FROZEN_SUMMARY)
                self.assertEqual(args[2],[f.tasks[0]]);self.assertEqual(kwargs['task_protocol'],'ca16');self.assertEqual(kwargs['arms'],('native','revised_plugin'))
                jobs=loop.load(f.root/'plan.json')['jobs'];self.assertEqual(jobs[1]['arms'],['revised_plugin','native']);self.assertEqual(jobs[6]['arms'],['native','revised_plugin'])
                with self.assertRaises(FileExistsError):f.call('--worker','0','--worker-token','secret')
                self.assertEqual(run.call_count,1)
    def test_regenerated_task_prompt_budget_and_jobs_seals(self):
        for key in ('task_sha256','prompt_sha256','task_seconds','grader_seal','jobs','tools'):
            with self.subTest(key=key),tempfile.TemporaryDirectory() as d:
                f=Fixture(d)
                with f.patches():
                    f.freeze();manifest=loop.load(f.root/'plan.json');manifest[key]=None;(f.root/'plan.json').write_text(json.dumps(manifest));(f.root/'plan-seal.json').write_text(json.dumps({'sha256':loop.sha(f.root/'plan.json')}))
                    with self.assertRaisesRegex(ValueError,'Frozen tasks/prompts/graders/budgets/suite'):f.call('--run')
    def test_interruption_writes_partial_pdf_and_render_error_keeps_json(self):
        for render_error in (True,False):
            with self.subTest(render_error=render_error),tempfile.TemporaryDirectory() as d:
                f=Fixture(d)
                with f.patches(),patch.object(loop,'run_process',side_effect=TimeoutError('outer deadline')),patch.object(loop,'emergency_cleanup',return_value={'passed':False}),contextlib.ExitStack() as stack:
                    if render_error:stack.enter_context(patch.object(accepted,'render_pdf',side_effect=RuntimeError('renderer')))
                    f.freeze()
                    with self.assertRaises(TimeoutError):f.call('--run')
                    self.assertFalse(loop.load(f.root/'aggregate.json')['complete']);self.assertFalse(loop.load(f.root/'pairs/00/result.json')['outer_cleanup']['passed'])
                    if render_error:self.assertTrue(loop.load(f.root/'report-error.json')['benchmark_json_preserved'])
                    else:self.assertTrue((f.root/'report.pdf').read_bytes().startswith(b'%PDF'))
    def test_completed_summary_and_suite_mutation_blocked(self):
        for change in ('summary','suite'):
            with self.subTest(change=change),tempfile.TemporaryDirectory() as d:
                f=Fixture(d)
                with f.patches(),patch.object(loop,'run_process',side_effect=f.fake_worker),patch.object(accepted,'render_pdf'):
                    f.freeze();f.call('--run')
                    if change=='summary':(f.root/'pairs/00/cohort/summary.json').write_text('{"cases":[]}')
                    else:
                        receipt=loop.load(f.candidate/'required-suite.json');receipt['added']='mutation';(f.candidate/'required-suite.json').write_text(json.dumps(receipt))
                    with self.assertRaisesRegex(ValueError,'summary changed|suite changed'):f.call('--run')
    def test_exact_two_arms_required(self):
        with tempfile.TemporaryDirectory() as d:
            f=Fixture(d)
            def duplicate(command,log,timeout):
                folder=Path(log).parent;job=loop.load(folder/'started.json')['job'];row=f.source(job,job['arms'][0]);loop.save_new(folder/'cohort/summary.json',{'cases':[row,row]});return 0
            with f.patches(),patch.object(loop,'run_process',side_effect=duplicate):
                f.freeze()
                with self.assertRaisesRegex(ValueError,'Duplicate task/trial/arm'):f.call('--run')

if __name__=='__main__':unittest.main(verbosity=2)
