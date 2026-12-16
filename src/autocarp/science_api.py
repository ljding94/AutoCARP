"""Host-independent scientific operations and command definitions."""
import json
import os
from pathlib import Path
import subprocess

from autocarp import science
from autocarp.studies import run_study,replay_study,catalog,CATALOG


def analyze_output(operation,path,options=None):
    opts=options or {}
    if operation=='igb-info':return science.igb_info(path)
    if operation=='igb-trace':return science.igb_trace(path,int(opts.get('node',0)))
    if operation=='cell-metrics':return science.cell_metrics(path,float(opts['bcl_ms']),opts.get('quantity','Vm'))
    if operation=='restitution-summary':return science.restitution_summary(path)
    if operation=='cv-summary':return science.cv_summary(path)
    if operation=='mesh-info':return science.mesh_info(path,opts['coordinate_unit'])
    if operation=='speed':return science.conduction_speed(path,opts['points_path'],int(opts['node_a']),int(opts['node_b']),opts['coordinate_unit'])
    if operation=='activation':
        result=science.activation_times(path,float(opts.get('threshold_mv',0)))
        if 'output' not in opts:raise science.ScienceError('Activation requires a fresh output JSON path for the node array')
        output=Path(opts['output'])
        if output.exists():raise science.ScienceError('Analysis output exists; choose a fresh path')
        output.parent.mkdir(parents=True,exist_ok=True)
        output.write_text(json.dumps(result,indent=2)+'\n')
        return {k:v for k,v in result.items() if k!='activation_ms'} | {'activation_artifact':science.fingerprint(output)}
    if operation in ('plot-restitution','plot-cv','plot-activation','animate'):
        python=os.environ.get('AUTOCARP_CARPUTILS_PYTHON')
        if not python:raise science.ScienceError('Configure AUTOCARP_CARPUTILS_PYTHON for scientific visualization')
        env={**os.environ,'PYTHONPATH':os.pathsep.join((str(Path(__file__).resolve().parent.parent),os.environ.get('PYTHONPATH','')))}
        completed=subprocess.run([python,'-m','autocarp.study_visuals',operation,str(path),json.dumps(opts,allow_nan=False)],env=env,text=True,capture_output=True,timeout=120)
        if completed.returncode:raise science.ScienceError(completed.stderr[-2000:])
        result=json.loads(completed.stdout)
        result.pop('selected_node_ids',None)
        return {**result,'sidecar':science.fingerprint(Path(opts['output_prefix']).with_suffix('.json'))}
    if operation=='plot':
        python=os.environ.get('AUTOCARP_CARPUTILS_PYTHON')
        if not python:raise science.ScienceError('Configure AUTOCARP_CARPUTILS_PYTHON for matplotlib plotting')
        env={**os.environ,'PYTHONPATH':os.pathsep.join((str(Path(__file__).resolve().parent.parent),os.environ.get('PYTHONPATH','')))}
        command=[python,'-m','autocarp.plotting',str(path),str(opts['output_prefix']),'--node',str(opts.get('node',0)),'--quantity',opts.get('quantity','Vm')]
        result=subprocess.run(command,env=env,text=True,capture_output=True,timeout=60)
        if result.returncode:raise science.ScienceError(result.stderr[-2000:])
        return json.loads(result.stdout)
    raise science.ScienceError(f'Unsupported scientific operation {operation!r}')


def add_parsers(commands):
    p=commands.add_parser('science',help='Inspect and measure cell, tissue, or organ outputs')
    p.add_argument('operation',choices=['igb-info','igb-trace','cell-metrics','mesh-info','speed','activation','plot','restitution-summary','cv-summary','plot-restitution','plot-cv','plot-activation','animate'])
    p.add_argument('path');p.add_argument('--options',default='{}',help='JSON options. Run without options to inspect errors.');p.add_argument('--json',action='store_true')
    p=commands.add_parser('study',help='Execute a pinned upstream cell or tissue study')
    p.add_argument('study_id',choices=list(CATALOG))
    p.add_argument('--output',required=True);p.add_argument('--parameters',default='{}');p.add_argument('--timeout',type=float,default=300);p.add_argument('--json',action='store_true')
    p=commands.add_parser('study-replay',help='Replay a study into a fresh directory and hash original files')
    p.add_argument('original');p.add_argument('--output',required=True);p.add_argument('--timeout',type=float,default=300);p.add_argument('--json',action='store_true')
    p=commands.add_parser('report',help='Assemble an agent-authored, evidence-bound HTML/PDF study report')
    p.add_argument('spec');p.add_argument('--output',required=True);p.add_argument('--json',action='store_true')
    p=commands.add_parser('studies',help='List pinned upstream studies');p.add_argument('--json',action='store_true')


def run_command(args):
    if args.command=='science':result=analyze_output(args.operation,args.path,json.loads(args.options))
    elif args.command=='report':
        from autocarp.reporting import build_report
        result=build_report(args.spec,args.output)
    elif args.command=='study':result=run_study(args.study_id,args.output,json.loads(args.parameters),args.timeout)
    elif args.command=='study-replay':result=replay_study(args.original,args.output,args.timeout)
    else:result=catalog()
    print(json.dumps(result,indent=2,allow_nan=False))
    return 0 if not isinstance(result,dict) or result.get('execution_status','succeeded')=='succeeded' else 1
