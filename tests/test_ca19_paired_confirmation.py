"""No-model smoke checks for private draft; uses actual E-compatible helpers."""
import contextlib, importlib.util, io, json
from pathlib import Path
import os, sys, tempfile, unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parent
SOURCE=Path(os.environ['AUTOCARP_EVALUATOR_SOURCE']) if os.environ.get('AUTOCARP_EVALUATOR_SOURCE') else next(p for p in Path(__file__).resolve().parents if (p/'evaluation/multimodel/iteration.py').is_file())
sys.path.insert(0,str(SOURCE))
from evaluation.multimodel import iteration as loop
from evaluation.reliability.metrics import compare
SCRIPT=Path(os.environ.get('AUTOCARP_PAIRED_SCRIPT',str(BASE/'paired-confirmation.py' if (BASE/'paired-confirmation.py').exists() else SOURCE/'evaluation/multimodel/ca19_paired_confirmation.py')))
spec=importlib.util.spec_from_file_location('paired_draft',SCRIPT)
paired=importlib.util.module_from_spec(spec);spec.loader.exec_module(paired)

class PairedDraftTests(unittest.TestCase):
    def test_reservation_blocks_original_confirmation_and_second_paired_freeze(self):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory);origin=base/'loop';root=base/'paired';records=[{'closed':'diagnostic'}]
            tasks=[{'id':tid,'family':'test','seconds':1,'prompt':'unaltered'} for tid in loop.CONFIRMATION]
            plan={'evaluator':{'commit':paired.EVALUATOR_COMMIT},'models':{},'data':{},'graders':{},'max_wall_s':21600,
                  'prompt_sha256':{t['id']:'sealed' for t in tasks}}
            record={'seal':{'candidate_commit':'winner'},'spec_sha256':'specseal'}
            loop.save_new(origin/'plan.json',plan);loop.save_new(origin/'started.json',{'deadline_unix':9999999999})
            loop.save_new(origin/'candidates/01/candidate.json',record)
            loop.save_new(origin/'candidates/01/reflection.json',{'diagnostic_results_sha256':loop.digest(records)})
            release=base/'release.json';loop.save_new(release,{'helper_inference_finished':True,'candidate_frozen':True,'candidate_commit':'winner','paired_experiment_approved':True})
            args=['paired-confirmation.py','--freeze','--root',str(root),'--loop',str(origin),'--candidate','01','--release',str(release)]
            with patch.object(paired,'EVALUATOR',SOURCE),patch.object(loop,'checked_plan',return_value=(plan,tasks)),patch.object(loop,'checked_candidate',return_value=(record,{})),patch.object(loop,'diagnostic_gate',return_value=True),patch.object(loop,'outcomes',return_value=records),patch.object(loop,'run_process') as launch:
                with patch.object(sys,'argv',args),contextlib.redirect_stdout(io.StringIO()):paired.main()
                choice=loop.load(origin/'confirmation-choice.json')
                self.assertEqual(choice['candidate'],'paired-confirmation:01')
                self.assertEqual(choice['plan_sha256'],loop.sha(root/'plan.json'))
                # A failed outer pair preserves a passing recorded primary arm,
                # recovers its prepared partner, and labels orchestration separately.
                def partial_worker(command,log,timeout):
                    folder=Path(log).parent;tid=loop.CONFIRMATION[0]
                    source={'task_id':tid,'family':'test','arm':'native','trial':1,'model':'test/ergo','passed':True,'failure_class':'accepted',
                            'duration_s':2,'tool_calls':3,'usage':{'input':1,'output':2,'cacheRead':0,'cacheWrite':0},'usage_coverage':{'complete':True},
                            'checks':{'inputs_unchanged':True},'execution_integrity':{'cleanup_passed':True},'case_path':'pi/'+tid+'/trial-1/native'}
                    loop.save_new(folder/'cohort/summary.json',{'cases':[source]})
                    (folder/'cohort/pi'/tid/'trial-1/revised_plugin').mkdir(parents=True)
                    return 1
                with patch.object(loop,'remaining',return_value=10000),patch.object(loop,'emergency_cleanup',return_value={'passed':True}),patch.object(loop,'run_process',side_effect=partial_worker) as attempt_launch:
                    with patch.object(sys,'argv',['paired-confirmation.py','--run','--root',str(root)]),self.assertRaisesRegex(ValueError,'Pair infrastructure'):paired.main()
                    aggregate=loop.load(root/'aggregate.json');self.assertFalse(aggregate['complete']);self.assertEqual(aggregate['recorded_attempts'],2)
                    ergo=aggregate['per_model']['ergo'];self.assertEqual(ergo['groups']['native']['passed'],1)
                    self.assertEqual(ergo['orchestration']['groups']['native']['passed'],0)
                    self.assertIn('Derived complete-pair',ergo['orchestration']['verdict_basis'])
                    self.assertTrue(aggregate['cases'][0]['passed']);self.assertFalse(aggregate['cases'][1]['primary_verdict_recorded'])
                    with patch.object(sys,'argv',['paired-confirmation.py','--run','--root',str(root)]),self.assertRaisesRegex(ValueError,'Interrupted/incomplete pair'):paired.main()
                    self.assertEqual(attempt_launch.call_count,1)
                with self.assertRaisesRegex(ValueError,'Only one frozen winner'):
                    loop.execute(origin,'01','confirmation',release)
                args[args.index('--root')+1]=str(base/'other-paired')
                with patch.object(sys,'argv',args),self.assertRaisesRegex(ValueError,'already reserved'):paired.main()
                # Removing/tampering the reservation cannot authorize the paired runner.
                choice['candidate']='01';(origin/'confirmation-choice.json').write_text(json.dumps(choice))
                with patch.object(sys,'argv',['paired-confirmation.py','--run','--root',str(root)]),self.assertRaisesRegex(ValueError,'already reserved'):paired.main()
                launch.assert_not_called()

    def test_real_metrics_and_pdf_complete_and_missing_usage(self):
        def row(arm,known):
            return {'task_id':'known-task','trial':1,'family':'test','arm':arm,'passed':known,'failure_class':'accepted' if known else 'incomplete',
                    'duration_s':1.25 if known else None,'tool_calls':2 if known else None,
                    'usage':{'input':3,'output':4,'cacheRead':0,'cacheWrite':0} if known else {},'usage_coverage':{'complete':known}}
        self.assertEqual(paired.total(None),'unknown');self.assertEqual(paired.total(0),'0')
        for known in (True,False):
            report=compare({'protocol':{'planned_attempts':2},'cases':[row('native',known),row('revised_plugin',known)]})
            self.assertEqual(report['groups']['native']['token_usage_coverage']['complete_attempts'],int(known))
            with tempfile.TemporaryDirectory() as directory:
                root=Path(directory);paired.render_pdf(root,{'scope':'Synthetic rendering smoke; no agent inference or benchmark outcomes.'},{'per_model':{'synthetic':report}})
                self.assertTrue((root/'report.pdf').read_bytes().startswith(b'%PDF'))
                self.assertGreater((root/'report.pdf').stat().st_size,1000)

if __name__=='__main__':unittest.main(verbosity=2)
