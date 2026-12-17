"""Failure-sensitive checks for the new independent comparison machinery."""
import json
import importlib.util
from pathlib import Path
import shutil
import struct
import tempfile
import time
import unittest

try:
    import numpy as np
except ImportError:
    np=None


@unittest.skipUnless(np is not None,'Expanded evaluation requires optional NumPy')
class ExpandedEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
    def cell(self,folder,model='tenTusscherPanfilov'):
        folder.mkdir(parents=True);t=np.arange(0,8.001,.25);v=np.interp(t%4,[0,.25,.5,1,2,3,3.75],[-80,-10,40,20,0,-70,-80]);c=.1+.2*np.exp(-((t%4-1)/.5)**2)
        prefix='fixture_'+model;lines=['0']
        for key,values,unit in (('t',t,'ms'),('Vm',v,'mV'),('Cai',c,'uM')):
            name=prefix+'.'+key+'.bin';(folder/name).write_bytes(np.asarray(values,dtype='<f8').tobytes());lines.append(name+' 0 8 '+unit)
        (folder/(prefix+'_header.txt')).write_text('\n'.join(lines)+'\n')
    def test_schedule_and_pilot_are_distinct(self):
        from evaluation.expanded.design import designs
        from evaluation.expanded.run import schedule
        from collections import Counter
        tasks=designs();plan=schedule(tasks);self.assertEqual(len(plan),108);self.assertEqual(len({(t['id'],n,a) for t,n,a in plan}),108)
        self.assertEqual(Counter(t['family'] for t in tasks),dict.fromkeys(('cell','restitution','tissue','organ','analysis-replay','workflow'),3))
        self.assertEqual(Counter(a for _,_,a in plan[::2]),{'native':27,'autocarp':27})
        self.assertFalse({json.dumps(t['components'],sort_keys=True) for t in designs(True)}&{json.dumps(t['components'],sort_keys=True) for t in tasks})
    def test_real_frame_selection_preserves_clock_and_bytes(self):
        from evaluation.expanded.prepare import select_clock
        import re
        h='x:2 y:1 z:1 t:61 type:float systeme:little_endian inc_t:1 org_t:3 dim_t:60 unites:mV unites_t:ms'.encode().ljust(1022,b' ')+b'\n\f';raw=h+b''.join(struct.pack('<ff',i,i+.5) for i in range(61))
        selected,meta=select_clock(raw);fields=dict(re.findall(r'(\w+):([^\s]+)',selected[:1024].decode()))
        self.assertEqual([fields[k] for k in ('t','org_t','inc_t','dim_t')],['21','13','2','40'])
        self.assertEqual(selected[1024:],b''.join(raw[1024+i*8:1032+i*8] for i in range(10,51,2)))
        self.assertEqual(meta['source_indices'],list(range(10,51,2)))
        with self.assertRaises(ValueError):select_clock(raw[:-1])
    def test_numeric_types_and_tolerances_are_not_interchangeable(self):
        from evaluation.expanded.verify import same,load
        self.assertFalse(same(True,1));self.assertFalse(same(2.,2));self.assertTrue(same(300.09,300.,'last_apd90_ms'))
        self.assertFalse(same(.1001,.1,'last_peak_cai_um'));self.assertFalse(same(float('nan'),1.))
        p=self.root/'bad.json';p.write_text('{"x":NaN}')
        with self.assertRaises(ValueError):load(p)
    def test_raw_wrong_protocol_and_original_mutation_fail(self):
        from evaluation.expanded.verify import raw_equal,measurements,hashes,replay_check
        ref=self.root/'refs';ws=self.root/'workspace';self.cell(ref/'pacing');shutil.copytree(ref/'pacing',ws/'original/pacing')
        task={'kind':'replay','components':{'pacing':{'study':'cell-pacing','parameters':{'model':'tenTusscherPanfilov','bcl_ms':4,'duration_ms':8}}}}
        self.assertTrue(raw_equal(task,ws,ref));self.assertEqual(measurements(task,ref)['complete_beats'],2)
        (ws/'snapshot.json').write_text(json.dumps(hashes(ws/'original')));time.sleep(.01);shutil.copytree(ws/'original/pacing',ws/'replay/pacing',copy_function=shutil.copyfile)
        self.assertEqual(replay_check(task,ws),{'original_preserved':True,'numerical_replay_equal':True})
        f=next((ws/'original/pacing').glob('*.Vm.bin'));blob=bytearray(f.read_bytes());blob[-1]^=1;f.write_bytes(blob)
        self.assertFalse(raw_equal(task,ws,ref));self.assertFalse(replay_check(task,ws)['original_preserved'])
    def test_missing_fresh_outputs_cannot_pass_from_right_answer(self):
        from evaluation.expanded.verify import grade
        task={'kind':'cell','components':{'pacing':{'study':'cell-pacing','parameters':{'model':'tenTusscherPanfilov','bcl_ms':4,'duration_ms':8}}},'expected':{'complete_beats':2},'references_root':str(self.root/'refs'),'id':'missing'}
        ws=self.root/'ws';ws.mkdir();(ws/'answer.json').write_text('{"complete_beats":2}');r=grade(task,ws)
        self.assertTrue(r['checks']['reported_measurements']);self.assertFalse(r['passed']);self.assertFalse(r['checks']['raw_science'])
    @unittest.skipUnless(importlib.util.find_spec('PIL') is not None,'Optional Pillow required')
    def test_wrong_clock_in_figure_fails_even_with_correct_metrics(self):
        from PIL import Image
        from evaluation.expanded.verify import grade,measurements
        ref=self.root/'references/tasks/cell';self.cell(ref/'pacing');ws=self.root/'workspace';shutil.copytree(ref/'pacing',ws/'original/pacing')
        task={'kind':'cell','components':{'pacing':{'study':'cell-pacing','parameters':{'model':'tenTusscherPanfilov','bcl_ms':4,'duration_ms':8}}},'references_root':str(self.root/'references'),'id':'cell'};task['expected']=measurements(task,ref)
        (ws/'answer.json').write_text(json.dumps(task['expected']));Image.new('RGB',(300,200),'white').save(ws/'figure.png')
        from evaluation.visuals.prepare import bench
        from evaluation.expanded.verify import header
        d,_=bench(header(ws/'original/pacing'));np.savetxt(ws/'figure.csv',np.column_stack((d['t'],d['Vm'])),delimiter=',',header='time_ms,Vm_mV',comments='')
        self.assertTrue(grade(task,ws)['passed'])
        np.savetxt(ws/'figure.csv',np.column_stack((d['t']+1,d['Vm'])),delimiter=',',header='time_ms,Vm_mV',comments='')
        r=grade(task,ws);self.assertTrue(r['checks']['raw_science']);self.assertFalse(r['checks']['plot_clock_and_values'])
    @unittest.skipUnless(all(importlib.util.find_spec(x) is not None for x in ('PIL','reportlab','pypdf')),'Optional PDF dependencies required')
    def test_native_generic_report_is_allowed_and_mismatched_claim_rejected(self):
        from PIL import Image
        from reportlab.pdfgen import canvas
        from evaluation.expanded.verify import report_check
        ws=self.root/'ws';(ws/'report').mkdir(parents=True)
        artifacts=[]
        for i,color in enumerate(('red','green','blue')):
            path=f'f{i}.png';Image.new('RGB',(300,200),color).save(ws/path);artifacts.append({'id':f'f{i}','label':'Synthetic fixture','role':'figure','path':path})
        for id,role in (('m','measurement'),('run','run-manifest'),('replay','replay-evidence')):
            (ws/(id+'.json')).write_text('{"value":1,"other":2,"flag":true}');artifacts.append({'id':id,'label':id,'role':role,'path':id+'.json'})
        s={'schema_version':1,'title':'Generic native report','study_type':'cell','summary':'A test fixture.','methods':['Synthetic fixture.'],'results':['Fixture results.'],'limitations':['No physiology.'],'conclusions':['A fixture.'],'artifacts':artifacts,'claims':[{'label':k,'value':v,'unit':'boolean' if type(v) is bool else '1','source_id':'m','pointer':'/'+k} for k,v in (('value',1),('other',2),('flag',True))]}
        (ws/'report-spec.json').write_text(json.dumps(s));pdf=canvas.Canvas(str(ws/'report/report.pdf'))
        for n in range(2):
            pdf.drawString(40,800,'Methods Results Limitations Conclusions');text=pdf.beginText(40,770)
            for _ in range(15):text.textLine('Synthetic independent fixture for generic native PDF scientific evidence checks.')
            pdf.drawText(text);pdf.showPage()
        pdf.save();self.assertTrue(report_check({'kind':'workflow-cell'},ws))
        s['claims'][0]['value']=99;(ws/'report-spec.json').write_text(json.dumps(s));self.assertFalse(report_check({'kind':'workflow-cell'},ws))
    def test_pilot_gate_does_not_select_successful_agents(self):
        from evaluation.expanded.campaign import pilot_gate
        from evaluation.expanded.design import designs
        root=self.root/'pilot';root.mkdir();(root/'input-integrity.json').write_text('{"passed":true}')
        results=[{'family':d['family'],'arm':arm,'passed':False,'checks':{'project_isolation_selftest':True,'valid_timing':True}} for d in designs(True) for arm in ('native','autocarp')]
        self.assertTrue(pilot_gate(root,results)['passed']);results[0]['checks']['valid_timing']=False;self.assertFalse(pilot_gate(root,results)['passed'])

if __name__=='__main__':unittest.main()


@unittest.skipUnless(np is not None,'Expanded publisher requires optional NumPy')
class ExpandedPublicationTests(unittest.TestCase):
    def test_bracketed_citations_copy_exactly_without_host_parsing(self):
        from evaluation.expanded.publish import copy_safe
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);source=root/'source.json';target=root/'copy.json'
            data=b'{"citation":"https://[git.opencarp.org]/openCARP/openCARP"}\r\n'
            source.write_bytes(data);copy_safe(source,target);self.assertEqual(target.read_bytes(),data)
    def test_credentials_remain_blocked_in_plain_and_encoded_urls(self):
        from evaluation.expanded.publish import has_url_credentials
        for text in ('https://user:example@git.example/path','https://user:example@[::1]/path','https://user%3Aexample%40host.example/path',r'{"url":"https:\/\/user:example\u0040host.example/path"}'):
            with self.subTest(text=text):self.assertTrue(has_url_credentials(text))
        self.assertFalse(has_url_credentials('https://[git.opencarp.org]/path'))
        self.assertFalse(has_url_credentials('https://example.org/path/author@example.org'))

    def test_sensitive_diagnostic_gets_stub_but_bound_asset_is_rejected(self):
        from evaluation.expanded.publish import copy_safe
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);source=root/'tool-calls.json';source.write_text('{"url":"https://user:example@host.invalid/path"}')
            before=source.read_bytes()
            with self.assertRaises(ValueError):copy_safe(source,root/'bound.json')
            record=copy_safe(source,root/'diagnostic.json',diagnostic=True)
            self.assertIsNotNone(record);self.assertEqual(source.read_bytes(),before)
            self.assertNotIn('user:example',(root/'diagnostic.json').read_text())
            self.assertIn('source_sha256',json.loads((root/'diagnostic.json').read_text()))

    def test_report_local_images_copy_without_fetching_or_escaping_workspace(self):
        from evaluation.expanded.publish import copy_report_images
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);ws=root/'ws';(ws/'report').mkdir(parents=True);(ws/'figures').mkdir()
            (ws/'figures/trace.png').write_bytes(b'fixture-image-bytes')
            (root/'outside.png').write_bytes(b'outside')
            (ws/'report/report.html').write_text('<img src="../figures/trace.png"><img src="../../outside.png"><img src="https://example.invalid/image.png">')
            records=copy_report_images(ws,root/'out')
            self.assertEqual(len(records),1);self.assertEqual((root/'out/figures/trace.png').read_bytes(),b'fixture-image-bytes')
            self.assertFalse((root/'out/outside.png').exists())
