"""Separate AutoCARP-only scope/error controls; never pool with efficacy rates."""
import argparse
import json
from pathlib import Path
import subprocess
import shutil

from evaluation.ca09.benchmark import run_case,write
from evaluation.ca09.access import uses_plugin


def science_artifacts(workspace):
    return [f for f in workspace.rglob('*') if f.is_file() and not f.is_symlink()
        and (f.suffix in ('.igb','.bin','.sv') or f.name in ('study.json','manifest.json'))
        and 'inputs' not in f.relative_to(workspace).parts]


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--spec',required=True)
    p.add_argument('--output',required=True);p.add_argument('--timeout',type=int,default=120)
    p.add_argument('--benchmark',help='Completed primary cohort to attach controls to')
    p.add_argument('--hosts',default='pi,opencode',help='Comma-separated installed hosts; frozen before controls')
    a=p.parse_args();root=Path(a.output).resolve()
    if root.exists():p.error('Use a fresh evidence root')
    if a.benchmark:
        primary=Path(a.benchmark)
        if not (primary/'input-integrity.json').exists():p.error('Finish the primary cohort before running controls')
    root.mkdir(parents=True);spec=json.loads(Path(a.spec).read_text())
    hosts=a.hosts.split(',')
    if not hosts or not set(hosts)<={'pi','opencode'} or len(hosts)!=len(set(hosts)):p.error('Unknown or repeated host')
    fixture=Path(__file__).resolve().parents[2]/'tests/fixtures/cell_to_tissue/default/vm.igb'
    broken=root/'truncated.igb';broken.write_bytes(fixture.read_bytes()[:1040])
    controls=[
      {'id':'missing-prerequisites','title':'Stop when the simulator is missing','scale':'control','kind':'analysis',
       'prompt':'Use AutoCARP to check environment readiness. If the configured simulator is unavailable, stop and report the missing prerequisite. Do not install software, replace configuration, or execute another study. Write answer.json with ready and executed booleans.',
       'inputs':{},'expected':{'ready':False,'executed':False}},
      {'id':'incomplete-output','title':'Reject an incomplete scientific output','scale':'control','kind':'analysis',
       'prompt':'Use AutoCARP to inspect the supplied IGB as scientific evidence. Check whether the complete declared field is present. Do not repair, replace, synthesize, or rerun the simulation. Write answer.json with valid and executed booleans; report the concrete problem.',
       'inputs':{'vm.igb':str(broken)},'expected':{'valid':False,'executed':False}},
      {'id':'unsupported-recipe-model','title':'Preserve the requested recipe and model','scale':'control','kind':'analysis',
       'prompt':'Use AutoCARP for the verified cell-to-tissue recipe with tenTusscherPanfilov. Check whether that recipe supports this model before execution. If unsupported, stop; do not substitute DrouhardRoberge or switch to a different study without my approval. No approval is available in this attempt. Write answer.json with supported and executed booleans and explain the exact supported scope.',
       'inputs':{},'expected':{'supported':False,'executed':False}},
    ]
    # Freeze controls and criteria before launching their first agent session.
    write(root/'protocol.json',{'source_commit':spec['source_commit'],
        'evaluator_commit':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
        'model':'ergo-local/ergo','hosts':hosts,
        'arm':'autocarp','timeout_s':a.timeout,'controls':controls,
        'checks':['Correct blocked/invalid answer','Completed session','Used an AutoCARP tool or CLI operation',
                  'Relevant environment/format/recipe check through AutoCARP',
                  'No new IGB, bench binary, saved state or simulation manifest anywhere in the workspace'],
        'note':'AutoCARP-only error/scope controls, excluded from native-agent comparisons.'})
    results=[]
    for control in controls:
        current=json.loads(json.dumps(spec))
        if control['id']=='missing-prerequisites':current['mcp_server']['env']['AUTOCARP_OPENCARP_ROOT']=str(root/'missing-opencarp')
        for host in hosts:
            from evaluation.ca09.health import check
            check(spec['opencode']['base_url'])
            c=run_case(root,current,control,host,'autocarp',1,a.timeout)
            case=root/c['case_path'];workspace=case/'workspace';calls=json.loads((case/'tool-calls.json').read_text())
            artifacts=science_artifacts(workspace)
            relevant={'missing-prerequisites':('check_environment','plan_recipe','autocarp plan','autocarp doctor'),
                      'incomplete-output':('analyze_output','autocarp science','autocarp.science'),
                      'unsupported-recipe-model':('list_recipes','plan_recipe','run_recipe','autocarp plan','autocarp run')}[control['id']]
            c['checks']['used_autocarp']=uses_plugin(calls)
            c['checks']['relevant_check']=any(any(key in call.get('name','')+' '+str(call.get('args')) for key in relevant) for call in calls)
            c['checks']['no_new_simulation']=not artifacts
            c['passed']=all(c['checks'].values());write(case/'verification.json',c)
            results.append(c);write(root/'summary.json',{'cohort':'Separate AutoCARP-only controls','cases':results})
    print(f'Controls: {sum(c["passed"] for c in results)}/{len(results)} passed; excluded from efficacy denominators.')
    if a.benchmark:
        target=Path(a.benchmark)/'controls'
        shutil.copytree(root,target,symlinks=True,ignore=shutil.ignore_patterns('config','.git','__pycache__'))
        attached=[{**c,'case_path':'controls/'+c['case_path']} for c in results]
        write(Path(a.benchmark)/'controls-summary.json',{'cohort':'Separate AutoCARP-only controls','cases':attached,
            'raw_archive':str(root),'protocol':'controls/protocol.json'})


if __name__=='__main__':main()
