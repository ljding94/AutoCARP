import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from autocarp.science import ScienceError
from autocarp.workflows import manage_workflow
from autocarp import workflow_jobs as jobs
from autocarp.workflow_storage import write_json


class WorkflowJobTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name).resolve()/'workflow'
        self.plan={'schema_version':1,'title':'Test ordered execution','components':[{'id':'one','study_id':'cell-pacing'},{'id':'two','study_id':'cell-pacing'}]}
        manage_workflow('create',str(self.root),self.plan)

    def queued(self):
        with patch('autocarp.workflow_jobs.subprocess.Popen') as process:
            process.return_value.pid=os.getpid()
            value=manage_workflow('advance',str(self.root),budget_s=30)
        self.assertEqual(value['state'],'queued');return value

    def test_job_has_detached_stdio_and_second_submission_is_idempotent(self):
        with patch('autocarp.workflow_jobs.subprocess.Popen') as process:
            process.return_value.pid=os.getpid();a=manage_workflow('advance',str(self.root));b=manage_workflow('advance',str(self.root))
        process.assert_called_once();self.assertEqual(a['job_id'],b['job_id'])
        self.assertTrue(process.call_args.kwargs['start_new_session']);self.assertEqual(process.call_args.kwargs['stdin'],jobs.subprocess.DEVNULL)
        with self.assertRaisesRegex(ScienceError,'active'):
            manage_workflow('run',str(self.root))

    def test_pipeline_finishes_all_runs_before_analysis_and_replay(self):
        value=self.queued();calls=[]
        def stage(label):
            def execute(root,data,item,*args):
                calls.append((label,item['id']));record={'status':'completed','path':label+'/'+item['id']}
                if label=='run':item['attempts'].append(record)
                elif label=='analyze':item['analysis'].append(record)
                else:
                    record.update(original_preserved=True,numerical_equality={'fixture':True})
                    (root/record['path']).mkdir(parents=True)
                    write_json(root/record['path']/'managed-replay.json',record);item['replays'].append(record)
                write_json(root/'workflow.json',data);return record
            return execute
        with patch('autocarp.workflows._run',stage('run')),patch('autocarp.workflows._analyze',stage('analyze')),patch('autocarp.workflows._replay',stage('replay')):
            jobs.worker(self.root,value['job_id'])
        self.assertEqual(calls,[(s,c) for s in ('run','analyze','replay') for c in ('one','two')])
        result=manage_workflow('poll',str(self.root));self.assertEqual(result['state'],'completed');self.assertTrue(result['ready_for_report']);self.assertEqual(result['completed_steps'],6)

    def test_failed_phase_stops_without_retry_or_later_science(self):
        value=self.queued()
        with patch('autocarp.workflows._run',return_value={'status':'failed','error':{'message':'fixture failure'}}) as run,patch('autocarp.workflows._analyze') as analyze,patch('autocarp.workflows._replay') as replay:
            jobs.worker(self.root,value['job_id'])
        run.assert_called_once();analyze.assert_not_called();replay.assert_not_called()
        self.assertEqual(jobs.poll(self.root)['state'],'failed');self.assertFalse(jobs.poll(self.root)['ready_for_report'])

    def test_worker_rejects_changed_frozen_protocol(self):
        value=self.queued();path=self.root/'workflow.json';data=json.loads(path.read_text());data['components'][0]['parameters']['bcl_ms']=999;write_json(path,data)
        with patch('autocarp.workflows._run') as run:jobs.worker(self.root,value['job_id'])
        run.assert_not_called();self.assertEqual(jobs.poll(self.root)['state'],'failed')

    def test_launch_failure_is_durable_and_does_not_touch_original(self):
        with patch('autocarp.workflow_jobs.subprocess.Popen',side_effect=OSError('fixture launch failure')):
            value=manage_workflow('advance',str(self.root))
        self.assertEqual(value['state'],'failed');self.assertEqual(list((self.root/'original').iterdir()),[])

    def test_missing_process_is_interrupted_not_success(self):
        value=self.queued();directory=jobs._directory(self.root,value['job_id']);state=jobs._read(self.root);state.update(state='running');write_json(directory/'status.json',state)
        with patch('autocarp.workflow_jobs._alive',return_value=False):
            result=jobs.poll(self.root)
        self.assertEqual(result['state'],'interrupted');self.assertFalse(result['ready_for_report'])

    def test_poll_is_read_only_and_bounds_wait(self):
        self.queued();path=self.root/'workflow-job.json';before=path.read_bytes()
        value=manage_workflow('poll',str(self.root),wait_s=0,since_revision=0)
        self.assertEqual(value['state'],'queued');self.assertEqual(before,path.read_bytes())
        for value in (-1,31,float('nan'),True):
            with self.assertRaises(ScienceError):jobs.poll(self.root,value)

    def test_job_pointer_cannot_escape_workspace(self):
        write_json(self.root/'workflow-job.json',{'job_id':'../../outside'})
        with self.assertRaisesRegex(ScienceError,'identifier'):jobs.poll(self.root)


if __name__=='__main__':unittest.main()
