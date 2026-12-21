"""Whole-plan composition uses managed science stages and existing source delivery."""
import asyncio
from contextlib import ExitStack, redirect_stdout
import copy
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from autocarp.cli import main
from autocarp.science import ScienceError
from autocarp.workflow_completion import complete_workflow
from autocarp.workflow_storage import hashes, seal, write_json
from autocarp.workflows import manage_workflow as managed

ROOT = Path(__file__).resolve().parents[1]
NARRATIVE = {'summary':'Authored summary.','methods':['Authored method.'],'results':['Authored result.'],
             'limitations':['Authored limitation.'],'conclusions':['Authored conclusion.']}


class FixtureStages:
    """Only scientific execution and PDF rendering are synthetic; composition is real."""
    def __init__(self, root, running=False):
        self.root = Path(root).resolve();self.running = running;self.advances = 0;self.reports = 0;self.ready = False;self.failure = None
        self.job_id = 'a'*32

    def write(self, name, value):
        path = self.root/name;path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(value if isinstance(value,bytes) else json.dumps(value).encode())
        return name

    def job(self, state):
        existing=self.root/'evidence/jobs'/self.job_id/'status.json'
        if existing.exists() and json.loads(existing.read_text())['state']==state:return {'job_id':self.job_id,'state':state,'revision':1}
        write_json(self.root/'workflow-job.json',{'job_id':self.job_id})
        write_json(self.root/'evidence/jobs'/self.job_id/'status.json',{'job_id':self.job_id,'state':state,'revision':1,'created_unix':time.time(),'pid':None})
        return {'job_id':self.job_id,'state':state,'revision':1}

    def science(self):
        if self.ready:return
        data = json.loads((self.root/'workflow.json').read_text());components=[];refs={}
        for item in data['components']:
            cid = item['id'];original = 'original/'+cid;replay = 'replay/'+cid+'/v001';plot='figures/'+cid
            self.write(original+'/study.json',{'parameters':item['parameters']})
            self.write(original+'/raw.bin',b'actual fixture output '+cid.encode())
            self.write(replay+'/raw.bin',(self.root/original/'raw.bin').read_bytes())
            self.write(replay+'/managed-replay.json',{'original_preserved':True})
            metrics = self.write('analysis/'+cid+'.json',{'value':len(cid)+0.25})
            self.write(plot+'.png',b'\x89PNG\r\n\x1a\nfixture '+cid.encode());self.write(plot+'.csv',b'time,Vm\n0,-80\n');self.write(plot+'.pdf',b'%PDF fixture vector plot')
            item['attempts']=[{'path':original,'status':'completed','seal':seal(self.root/original)}]
            item['analysis']=[{'status':'completed','artifacts':[metrics,plot+'.png',plot+'.csv',plot+'.pdf']}]
            item['replays']=[{'path':replay,'status':'completed','seal':seal(self.root/replay)}]
            components.append({'id':cid,'study_id':item['study_id'],'execution':'completed','analysis':'completed','replay':'completed',
                'original_preserved':True,'numerical_equality':{'raw':True},'parameter_reference':{'path':original+'/study.json','pointer':'/parameters'},
                'output_paths':{'raw':original+'/raw.bin'},'replay_output_paths':{'raw':replay+'/raw.bin'},
                'measurement_file':str(self.root/metrics),'primary_plot':{'png':plot+'.png','csv':plot+'.csv'}})
            refs['value_'+cid]={'path':metrics,'pointer':'/value','unit':'mV'}
        write_json(self.root/'snapshot.json',hashes(self.root/'original'));write_json(self.root/'workflow.json',data)
        self.facts={'components':components,'measurement_references':refs,'ambiguous_measurements':[],
                    'snapshot_references':[{'root':'original','path':'snapshot.json','pointer':''}],
                    'report_paths':None,'narrative_template':{'summary':'','methods':[],'results':[],'limitations':[],'conclusions':[]}}
        self.ready=True

    def brief(self, root, _data):
        result=copy.deepcopy(self.facts)
        data=json.loads((self.root/'workflow.json').read_text())
        if data['reports']:
            report=data['reports'][-1]
            result['report_paths']={name:str(Path(report[key]['path']).relative_to(self.root)) for name,key in [('pdf','pdf'),('spec','report'),('html','html')]}
        return result

    def context(self, root, _data):
        component=self.facts['components'][0];cid=component['id'];measurement='analysis/'+cid+'.json'
        template={'schema_version':1,'title':'Fixture study','study_type':'cell','summary':'','methods':[],'results':[],'limitations':[],'conclusions':[],
                  'artifacts':[{'id':'plot','label':'Plot','path':'figures/'+cid+'.png','role':'figure'},
                               {'id':'actual','label':'Measured','path':measurement,'role':'measurement'},
                               {'id':'run','label':'Run','path':'original/'+cid+'/study.json','role':'run-manifest'},
                               {'id':'replay','label':'Replay','path':'replay/'+cid+'/v001/managed-replay.json','role':'replay-evidence'}],
                  'claims':[{'label':'Measured','value':json.loads((self.root/measurement).read_text())['value'],'unit':'mV','source_id':'actual','pointer':'/value'}]}
        return {'report_template':template}

    def call(self, action, root, *args, **kwargs):
        if action=='advance':
            self.advances+=1
            if self.running:return self.job('running')
            self.science();return self.job('completed')
        if action=='poll':
            if self.failure:return self.job(self.failure)
            self.science();return self.job('completed')
        if action=='report':self.reports+=1
        return managed(action,root,*args,**kwargs)

    def activate(self):
        stack=ExitStack()
        stack.enter_context(patch('autocarp.workflow_completion.manage_workflow',side_effect=self.call))
        stack.enter_context(patch('autocarp.workflow_facts.brief',side_effect=self.brief))
        stack.enter_context(patch('autocarp.workflow_finish.brief',side_effect=self.brief))
        stack.enter_context(patch('autocarp.workflows._context',side_effect=self.context))
        from autocarp.report_preflight import check_report_spec
        stack.enter_context(patch('autocarp.report_preflight.check_report_spec',side_effect=lambda spec,out:check_report_spec(spec,out,check_renderer=False)))
        def render(_payload, destination):
            (destination/'report.pdf').write_bytes(b'%PDF-1.4\nfixture')
            (destination/'report.html').write_text('<p>Authored fixture</p>')
            return {}
        stack.enter_context(patch('autocarp.reporting._render',side_effect=render))
        return stack


class CompleteWorkflowTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup);self.root=Path(temporary.name).resolve()
        self.plan={'schema_version':1,'title':'Explicit study','components':[{'id':'a','study_id':'cell-pacing'},{'id':'bb','study_id':'cell-pacing','parameters':None}]}
        self.options={'answers':'answer.json','plot_png':'figure.png','plot_csv':'figure.csv','primary_component':'a'}

    def files(self):return {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_running_action_resumes_exact_plan_and_delivers_once(self):
        stages=FixtureStages(self.root,running=True)
        with stages.activate():
            pending=complete_workflow(str(self.root),self.plan,self.options,wait_s=0)
            arguments=pending['next_action']['arguments']
            self.assertEqual(arguments['plan'],self.plan);self.assertEqual(arguments['delivery_options'],self.options)
            self.assertNotIn('narrative',arguments)
            value=complete_workflow(**arguments)
            self.assertEqual(value['state'],'completed');self.assertEqual(stages.advances,1)
            index=json.loads(Path(value['artifact_index']['path']).read_text())
            self.assertEqual(set(index['components']),{'a','bb'})
            for kind in ('png','csv'):self.assertEqual((self.root/('figure.'+kind)).read_bytes(),(self.root/index['plot'][kind]).read_bytes())
            expected={name:json.loads((self.root/ref['path']).read_text())['value'] for name,ref in index['measurements'].items()}
            self.assertEqual(json.loads((self.root/'answer.json').read_text()),expected)
            before=self.files();self.assertEqual(complete_workflow(**arguments),value);self.assertEqual(self.files(),before)
            self.assertEqual(stages.advances,1)

    def test_optional_delivery_returns_all_facts_without_implicit_index_report_or_primary(self):
        stages=FixtureStages(self.root)
        with stages.activate():
            value=complete_workflow(str(self.root),self.plan)
            self.assertEqual(value['state'],'completed');self.assertIsNone(value['artifact_index']);self.assertIsNone(value['delivery'])
            self.assertEqual(len(value['facts']['components']),2);self.assertFalse(list(self.root.rglob('report.pdf')))
            self.assertEqual(stages.reports,0);self.assertTrue((self.root/'figures/a.pdf').exists())
            before=self.files();self.assertEqual(complete_workflow(str(self.root),self.plan),value);self.assertEqual(self.files(),before)
            (self.root/'figures/a.csv').write_text('edited')
            with self.assertRaisesRegex(ScienceError,'changed'):complete_workflow(str(self.root),self.plan)

    def test_report_waits_for_authored_fields_then_verifies_original_and_copied_sources(self):
        stages=FixtureStages(self.root);options=self.options|{'report_directory':'published-report','report_spec':'published-spec.json'}
        with stages.activate():
            pending=complete_workflow(str(self.root),self.plan,options)
            self.assertEqual(pending['state'],'awaiting_narrative');self.assertEqual(stages.reports,0)
            arguments=pending['next_action']['arguments'];self.assertNotIn('narrative',arguments)
            before=self.files();self.assertEqual(complete_workflow(**arguments)['state'],'awaiting_narrative');self.assertEqual(self.files(),before)
            value=complete_workflow(**(arguments|{'narrative':NARRATIVE}))
            self.assertEqual(value['state'],'completed');self.assertEqual(stages.advances,1);self.assertEqual(stages.reports,1)
            before=self.files();self.assertEqual(complete_workflow(**arguments),value);self.assertEqual(self.files(),before)
            report=json.loads((self.root/'workflow.json').read_text())['reports'][0]
            for target in (Path(report['agent_narrative_source']['path']),Path(next(iter(report['assets'].values()))),self.root/value['delivery']['receipt']):
                original=target.read_bytes();target.write_bytes(original+b'edited')
                with self.assertRaises(ScienceError):complete_workflow(**arguments)
                target.write_bytes(original)
                self.assertEqual(self.files(),before)
            self.assertEqual(stages.advances,1);self.assertEqual(stages.reports,1)

    def test_malformed_unsafe_changed_or_unrelated_requests_never_start_science(self):
        stages=FixtureStages(self.root)
        with stages.activate():
            for plan,options in (({},self.options),(self.plan,{}),(self.plan,{'answers':'../escape','primary_component':'a'}),(self.plan,{'answers':'file'}),(self.plan,{'answers':'evidence-index-001.json','primary_component':'a'})):
                before=self.files()
                with self.assertRaises(ScienceError):complete_workflow(str(self.root),plan,options)
                self.assertEqual(self.files(),before)
            self.assertEqual(stages.advances,0)
            value=complete_workflow(str(self.root),self.plan,self.options)
            before=self.files()
            for kwargs in ({'plan':self.plan|{'title':'changed'}},{'delivery_options':self.options|{'answers':'other.json'}},{'timeout_s':901},{'narrative':NARRATIVE}):
                request={'workspace':str(self.root),'plan':self.plan,'delivery_options':self.options}|kwargs
                with self.assertRaises(ScienceError):complete_workflow(**request)
                self.assertEqual(self.files(),before)
            self.assertEqual(stages.advances,1)
        with tempfile.TemporaryDirectory() as other:
            managed('create',other,self.plan)
            with self.assertRaises(ScienceError):complete_workflow(other,self.plan,self.options)

    def test_failed_missing_job_and_interrupted_report_do_not_restart_science(self):
        stages=FixtureStages(self.root,running=True)
        with stages.activate():
            pending=complete_workflow(str(self.root),self.plan,self.options,wait_s=0)
            (self.root/'workflow-job.json').unlink()
            with self.assertRaisesRegex(ScienceError,'checkpoint'):complete_workflow(**pending['next_action']['arguments'])
            self.assertEqual(stages.advances,1)
        for phase in ('failed','reporting'):
            with tempfile.TemporaryDirectory() as directory:
                root=Path(directory);backend=FixtureStages(root,running=True)
                with backend.activate():
                    pending=complete_workflow(str(root),self.plan,self.options|{'report_directory':'report'},wait_s=0)
                    marker=root/'.autocarp-workflow-completion.json';state=json.loads(marker.read_text());state['phase']=phase;write_json(marker,state)
                    before={str(p):p.read_bytes() for p in root.rglob('*') if p.is_file()}
                    with self.assertRaises(ScienceError):complete_workflow(**(pending['next_action']['arguments']|{'narrative':NARRATIVE}))
                    self.assertEqual({str(p):p.read_bytes() for p in root.rglob('*') if p.is_file()},before)
                    self.assertEqual(backend.advances,1);self.assertEqual(backend.reports,0)

    def test_cli_and_mcp_share_whole_plan_completion(self):
        from autocarp.mcp_server import mcp
        stages=FixtureStages(self.root,running=True)
        async def first():return (await mcp.call_tool('complete_workflow',{'workspace':str(self.root),'plan':self.plan,'delivery_options':self.options,'wait_s':0}))[1]
        with stages.activate():
            pending=asyncio.run(first());self.assertEqual(pending['state'],'running')
            planfile=self.root/'plan.json';planfile.write_text(json.dumps(self.plan));output=io.StringIO()
            with redirect_stdout(output):status=main(['complete-workflow',str(self.root),'--plan',str(planfile),'--delivery-options',json.dumps(self.options),'--json'])
            self.assertEqual(status,0);self.assertEqual(json.loads(output.getvalue())['state'],'completed');self.assertEqual(stages.advances,1)

    def test_busy_after_completed_job_is_transient_and_never_restarts_science(self):
        stages=FixtureStages(self.root)
        original=stages.call;once=[True]
        def busy(action,*args,**kwargs):
            if action=='brief' and once[0]:once[0]=False;raise ScienceError('Workflow is busy; wait')
            return original(action,*args,**kwargs)
        with stages.activate(),patch('autocarp.workflow_completion.manage_workflow',side_effect=busy):
            pending=complete_workflow(str(self.root),self.plan,self.options)
            self.assertEqual(pending['state'],'running')
            self.assertEqual(complete_workflow(**pending['next_action']['arguments'])['state'],'completed')
            self.assertEqual(stages.advances,1)

    def test_cached_completion_never_repairs_deleted_delivery_outputs(self):
        stages=FixtureStages(self.root)
        with stages.activate():
            value=complete_workflow(str(self.root),self.plan,self.options)
            for marker in self.root.glob('.autocarp-delivery-*.json'):marker.unlink()
            (self.root/'figure.png').unlink()
            before=self.files()
            with self.assertRaises(ScienceError):complete_workflow(str(self.root),self.plan,self.options)
            self.assertEqual(self.files(),before)
            self.assertFalse((self.root/'figure.png').exists())
            self.assertEqual(stages.advances,1)

    def test_pending_narrative_freezes_scientific_analysis_and_plot_bytes(self):
        stages=FixtureStages(self.root);options=self.options|{'report_directory':'published-report'}
        with stages.activate():
            pending=complete_workflow(str(self.root),self.plan,options)
            self.assertEqual(pending['state'],'awaiting_narrative')
            (self.root/'analysis/a.json').write_text('{"value":99}')
            with self.assertRaisesRegex(ScienceError,'sources changed'):
                complete_workflow(**(pending['next_action']['arguments']|{'narrative':NARRATIVE}))
            self.assertEqual(stages.advances,1);self.assertEqual(stages.reports,0)
            self.assertFalse((self.root/'answer.json').exists())
            self.assertFalse(list(self.root.glob('agent-narrative-*.json')))

    def test_real_stdio_running_narrative_and_completed_actions_round_trip(self):
        code = ('from pathlib import Path\nfrom tests.test_workflow_completion import FixtureStages\n'
                'from autocarp.mcp_server import main\n'
                'import sys\nwith FixtureStages(Path(sys.argv[1]),running=True).activate(): main()\n')
        options=self.options|{'report_directory':'published-report'}
        async def exercise():
            from jsonschema import validate
            server=StdioServerParameters(command=sys.executable,args=['-c',code,str(self.root)],cwd=ROOT,
                                        env=os.environ|{'PYTHONPATH':str(ROOT/'src')+os.pathsep+str(ROOT)})
            with tempfile.TemporaryFile(mode='w+') as errors:
                async with stdio_client(server,errlog=errors) as (read,write):
                    async with ClientSession(read,write) as session:
                        await session.initialize()
                        tool=next(t for t in (await session.list_tools()).tools if t.name=='complete_workflow')
                        result=await session.call_tool('complete_workflow',{'workspace':str(self.root),'plan':self.plan,'delivery_options':options,'wait_s':0})
                        self.assertFalse(result.isError,result.content);self.assertEqual(result.structuredContent['state'],'running')
                        arguments=result.structuredContent['next_action']['arguments'];validate(arguments,tool.inputSchema)
                        pending=await session.call_tool('complete_workflow',arguments)
                        self.assertFalse(pending.isError,pending.content);self.assertEqual(pending.structuredContent['state'],'awaiting_narrative')
                        arguments=pending.structuredContent['next_action']['arguments'];validate(arguments,tool.inputSchema)
                        self.assertNotIn('narrative',arguments)
                        before=self.files();repeat=await session.call_tool('complete_workflow',arguments)
                        self.assertEqual(repeat.structuredContent,pending.structuredContent);self.assertEqual(self.files(),before)
                        completed=await session.call_tool('complete_workflow',arguments|{'narrative':NARRATIVE})
                        self.assertFalse(completed.isError,completed.content);self.assertEqual(completed.structuredContent['state'],'completed')
                        self.assertNotIn('next_action',completed.structuredContent['facts'])
                        before=self.files();cached=await session.call_tool('complete_workflow',arguments)
                        self.assertEqual(cached.structuredContent,completed.structuredContent);self.assertEqual(self.files(),before)
        asyncio.run(exercise())

    def test_failed_or_interrupted_job_status_is_never_advanced_again(self):
        for status in ('failed','interrupted'):
            with self.subTest(status=status),tempfile.TemporaryDirectory() as directory:
                root=Path(directory);backend=FixtureStages(root,running=True)
                with backend.activate():
                    pending=complete_workflow(str(root),self.plan,self.options,wait_s=0)
                    backend.failure=status
                    with self.assertRaisesRegex(ScienceError,'did not complete'):complete_workflow(**pending['next_action']['arguments'])
                    before={str(p):p.read_bytes() for p in root.rglob('*') if p.is_file()}
                    with self.assertRaises(ScienceError):complete_workflow(**pending['next_action']['arguments'])
                    self.assertEqual({str(p):p.read_bytes() for p in root.rglob('*') if p.is_file()},before)
                    self.assertEqual(backend.advances,1);self.assertEqual(backend.reports,0)

    def test_unrelated_partial_outputs_are_not_adopted(self):
        for group in ('original','replay'):
            with self.subTest(group=group),tempfile.TemporaryDirectory() as directory:
                root=Path(directory);(root/group).mkdir();(root/group/'existing.bin').write_bytes(b'keep')
                before={str(p):p.read_bytes() for p in root.rglob('*') if p.is_file()}
                with patch('autocarp.workflow_completion.manage_workflow') as execution:
                    with self.assertRaises(ScienceError):complete_workflow(str(root),self.plan,self.options)
                    execution.assert_not_called()
                self.assertEqual({str(p):p.read_bytes() for p in root.rglob('*') if p.is_file()},before)

    def test_pending_and_cached_titles_and_schema_stay_bound_to_the_explicit_plan(self):
        for pending in (True,False):
            with self.subTest(pending=pending),tempfile.TemporaryDirectory() as directory:
                root=Path(directory);stages=FixtureStages(root)
                options=self.options|{'report_directory':'report'} if pending else self.options
                with stages.activate():
                    value=complete_workflow(str(root),self.plan,options)
                    path=root/'workflow.json';data=json.loads(path.read_text())
                    for field,changed in (('title','Different title'),('schema_version',True)):
                        write_json(path,data|{field:changed})
                        before={str(p):p.read_bytes() for p in root.rglob('*') if p.is_file()}
                        with self.assertRaisesRegex(ScienceError,'ownership'):
                            complete_workflow(str(root),self.plan,options,narrative=NARRATIVE if pending else None)
                        self.assertEqual({str(p):p.read_bytes() for p in root.rglob('*') if p.is_file()},before)
                        write_json(path,data)
                    self.assertEqual(stages.advances,1);self.assertEqual(stages.reports,0)
