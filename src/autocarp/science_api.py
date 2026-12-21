"""Host-independent scientific operations and command definitions."""
import json
import os
from pathlib import Path
import subprocess

from autocarp import science
from autocarp.studies import run_study,replay_study,catalog,CATALOG


def analyze_output(operation,path,options=None):
    opts=options or {}
    from autocarp.study_contract import ensure_writable
    for key in ('output','output_prefix'):
        if key in opts:ensure_writable(opts[key])
    if operation=='recording-bundle':
        from autocarp.recording_bundle import recording_bundle
        return recording_bundle(path,opts)
    if operation in ('field-summary','cell-summary'):
        result=science.field_summary(path,float(opts.get('threshold_mv',0))) if operation=='field-summary' else science.cell_summary(path,float(opts['bcl_ms']))
        if opts.get('output'):
            output=Path(opts['output'])
            if output.exists() or output.is_symlink():raise science.ScienceError('Analysis output exists; choose a fresh path')
            output.parent.mkdir(parents=True,exist_ok=True)
            with output.open('x') as stream:json.dump(result,stream,indent=2,allow_nan=False);stream.write('\n')
            result['measurement_artifact']=science.fingerprint(output)
        return result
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
    p=commands.add_parser('complete',help='Complete one explicit study or provided recording, including exact analysis/plots/index')
    p.add_argument('workspace');p.add_argument('--study-id');p.add_argument('--parameters');p.add_argument('--component-id');p.add_argument('--recording')
    p.add_argument('--output',default='completion.json');p.add_argument('--wait',type=float,default=20);p.add_argument('--timeout',type=float,default=900);p.add_argument('--budget',type=float,default=3600);p.add_argument('--json',action='store_true')
    p.add_argument('--delivery-options',help='Optional JSON requested answer/plot/report destination paths to deliver after science completes')
    p=commands.add_parser('complete-workflow',help='Complete one frozen explicit plan, optionally including named delivery and authored report')
    p.add_argument('workspace');p.add_argument('--plan',required=True,help='JSON plan file')
    p.add_argument('--delivery-options',help='Optional JSON named file destinations; omitted returns all component facts/links')
    p.add_argument('--narrative-json',help='Optional five-field authored narrative for explicitly requested report outputs')
    p.add_argument('--wait',type=float,default=20);p.add_argument('--timeout',type=float,default=900);p.add_argument('--budget',type=float,default=3600);p.add_argument('--json',action='store_true')
    p=commands.add_parser('science',help='Inspect and measure cell, tissue, or organ outputs')
    p.add_argument('operation',choices=['recording-bundle','field-summary','cell-summary','igb-info','igb-trace','cell-metrics','mesh-info','speed','activation','plot','restitution-summary','cv-summary','plot-restitution','plot-cv','plot-activation','animate'])
    p.add_argument('path');p.add_argument('--options',default='{}',help='JSON options. Run without options to inspect errors.');p.add_argument('--json',action='store_true')
    p=commands.add_parser('study',help='Execute a pinned upstream cell or tissue study')
    p.add_argument('study_id',choices=list(CATALOG))
    p.add_argument('--output',required=True);p.add_argument('--parameters',default='{}');p.add_argument('--timeout',type=float,default=300);p.add_argument('--json',action='store_true')
    p=commands.add_parser('study-replay',help='Replay a study into a fresh directory and hash original files')
    p.add_argument('original');p.add_argument('--output',required=True);p.add_argument('--timeout',type=float,default=300);p.add_argument('--json',action='store_true')
    p=commands.add_parser('report',help='Assemble an agent-authored, evidence-bound HTML/PDF study report')
    p.add_argument('spec');p.add_argument('--output',required=True);p.add_argument('--json',action='store_true')
    p=commands.add_parser('report-check',help='Read-only report preflight with actionable issues')
    p.add_argument('spec');p.add_argument('--output');p.add_argument('--json',action='store_true')
    p=commands.add_parser('workflow',help='Manage immutable simulation, analysis, replay and report stages')
    from autocarp.workflows import ACTIONS
    p.add_argument('action',choices=ACTIONS);p.add_argument('workspace')
    p.add_argument('--plan',help='JSON plan file, used only for create');p.add_argument('--component')
    p.add_argument('--spec');p.add_argument('--narrative');p.add_argument('--timeout',type=float,default=900)
    p.add_argument('--narrative-json',help='Report only: inline JSON with exactly agent-authored summary/methods/results/limitations/conclusions')
    p.add_argument('--wait',type=float,default=0);p.add_argument('--since',type=int);p.add_argument('--budget',type=float,default=3600)
    p.add_argument('--retry',action='store_true');p.add_argument('--json',action='store_true')
    p.add_argument('--export-options',help='Export only: JSON output/primary_component/component_aliases/measurements/require_replay/require_report options')
    p.add_argument('--delivery-options',help='Deliver only: JSON requested answers/plot_png/plot_csv/report_directory/report_spec/measurements/primary_component paths; no scientific calculations or prose generation')
    p=commands.add_parser('studies',help='List pinned upstream studies');p.add_argument('--json',action='store_true')


def run_command(args):
    if args.command=='complete':
        from autocarp.completion import complete_study
        result=complete_study(args.workspace,args.study_id,json.loads(args.parameters) if args.parameters else None,args.component_id,args.recording,args.output,args.wait,args.timeout,args.budget,json.loads(args.delivery_options) if args.delivery_options else None)
    elif args.command=='complete-workflow':
        from autocarp.workflow_completion import complete_workflow
        result=complete_workflow(args.workspace,json.loads(Path(args.plan).read_text()),
            json.loads(args.delivery_options) if args.delivery_options else None,
            json.loads(args.narrative_json) if args.narrative_json else None,args.wait,args.timeout,args.budget)
    elif args.command=='workflow':
        from autocarp.workflows import manage_workflow
        result=manage_workflow(args.action,args.workspace,
            json.loads(Path(args.plan).read_text()) if args.plan else None,
            args.component,args.spec,args.timeout,args.retry,args.narrative,args.wait,args.since,args.budget,
            json.loads(args.export_options) if args.export_options else None,
            json.loads(args.delivery_options) if args.delivery_options else None,
            narrative=json.loads(args.narrative_json) if args.narrative_json else None)
    elif args.command=='report-check':
        from autocarp.report_preflight import check_report_spec
        result=check_report_spec(args.spec,args.output)
    elif args.command=='science':result=analyze_output(args.operation,args.path,json.loads(args.options))
    elif args.command=='report':
        from autocarp.reporting import build_report
        result=build_report(args.spec,args.output)
    elif args.command=='study':result=run_study(args.study_id,args.output,json.loads(args.parameters),args.timeout)
    elif args.command=='study-replay':result=replay_study(args.original,args.output,args.timeout)
    else:result=catalog()
    print(json.dumps(result,indent=2,allow_nan=False))
    failed=isinstance(result,dict) and (result.get('execution_status','succeeded')!='succeeded' or result.get('state') in ('failed','interrupted') or result.get('status') in ('failed','needs_revision') or result.get('ready') is False or any(c.get('status')=='failed' for c in result.get('components',[])))
    return 1 if failed else 0
