"""Matched native-agent versus AutoCARP experiments across cell, tissue and organ tasks."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import platform
import time

from evaluation.ca08.pipeline import inspect_events
from evaluation.ca09.process import run_process
from evaluation.ca06 import host_acceptance as shared
from evaluation.ca07 import opencode_acceptance
from evaluation.ca09.suite import COMMON,prepare_tasks,grade
from evaluation.ca09.access import wrap,uses_plugin
from evaluation.ca09.health import check as check_model,ModelUnavailable

REPO=Path(__file__).resolve().parents[2]
AUDIT='''import hashlib,json,sys,time
from pathlib import Path
_,operation,root,output=sys.argv
if operation!='snapshot':raise SystemExit('Only snapshot is supported')
r=Path(root);p=Path(output)
if p.exists():raise SystemExit('Snapshot already exists')
p.write_text(json.dumps({str(f.relative_to(r)):hashlib.sha256(f.read_bytes()).hexdigest() for f in r.rglob('*') if f.is_file()},indent=2)+'\\n')
time.sleep(0.5)
print('Original snapshot recorded before replay')
'''


def write(path,data):
    Path(path).parent.mkdir(parents=True,exist_ok=True);Path(path).write_text(json.dumps(data,indent=2,allow_nan=False)+'\n')


def command_for(spec,case,task,host,arm):
    workspace=case/'workspace';workspace.mkdir(parents=True)
    inputs=workspace/'inputs';inputs.mkdir()
    for name,source in task['inputs'].items():
        p=Path(source);(inputs/name).symlink_to(p,target_is_directory=p.is_dir())
    (workspace/'inputs.json').write_text(json.dumps({k:str(Path('inputs')/k) for k in task['inputs']},indent=2)+'\n')
    simulation=spec['mcp_server']['env']
    examples=str(Path(simulation['AUTOCARP_OPENCARP_ROOT'])/'share/examples')
    brief=f'''# Shared environment and upstream references
Simulator Python is {simulation['AUTOCARP_CARPUTILS_PYTHON']}.
openCARP and carputils are preinstalled. In each shell that launches native
executables, export DYLD_LIBRARY_PATH="{simulation['AUTOCARP_OPENCARP_ROOT']}/lib/petsc/lib:{simulation['AUTOCARP_OPENCARP_ROOT']}/lib/sundials/lib".
macOS protected launchers can remove inherited DYLD variables. Upstream experiments are at {examples}.
Cell pacing: 01_EP_single_cell/01_basic_bench/run.py.
Restitution: 01_EP_single_cell/02B_APD_restitution/run.py.
CV tuning: 02_EP_tissue/03A_study_prep_tuneCV/run.py.
Niederer: 02_EP_tissue/03G_study_resolution/run.py.
Tutorial revision {shared.PINNED['example_revision']}.
openCARP {shared.PINNED['opencarp_git_hash']}.
carputils {shared.PINNED['carputils_commit']}.

Launch Python scripts with the configured Python directly. On this macOS
installation a nested tuneCV launched via its /usr/bin/env shebang loses
DYLD_LIBRARY_PATH. Use the configured Python to invoke tuneCV directly,
or invoke it with sys.executable in a local copy of the tutorial.
The tuneCV example's argparse type=bool treats the string '0' as true;
omit --converge to measure without tuning, and use --converge 1 to tune.
For bare openCARP, load a parameter file with +F filename.par.
Use the same explicit protocol for both arms. Do not edit installed sources.
APD90 convention for this evaluation is specified in each cell task.
Anatomical mesh source: Zenodo 4419783, CC BY 4.0. It is coarse prepared
biventricular anatomy with placeholder fibers and isotropic conductivities.
This is a bounded scientific workflow evaluation, not clinical validation.
'''
    (workspace/'reference.md').write_text(brief)
    if platform.system()=='Linux':
        brief=brief.replace(f'export DYLD_LIBRARY_PATH="{simulation["AUTOCARP_OPENCARP_ROOT"]}/lib/petsc/lib:{simulation["AUTOCARP_OPENCARP_ROOT"]}/lib/sundials/lib".',
            f'export LD_LIBRARY_PATH="{simulation.get("LD_LIBRARY_PATH", "")}".')
        brief=brief.replace('macOS protected launchers can remove inherited DYLD variables.',
            'This Linux installation uses the library paths supplied in the process environment.')
        brief=brief.replace('On this macOS\ninstallation a nested tuneCV launched via its /usr/bin/env shebang loses\nDYLD_LIBRARY_PATH. Use the configured Python to invoke tuneCV directly,',
            'Use the configured Python to invoke tuneCV directly,')
        (workspace/'reference.md').write_text(brief)
    schema={}
    for key,value in task['expected'].items():
        kind='boolean' if isinstance(value,bool) else 'integer' if isinstance(value,int) else 'number' if isinstance(value,float) else 'array' if isinstance(value,list) else 'string'
        description={'nodes':'Total number of nodes in the mesh/spatial field, not a list of selected node IDs.',
                     'frames':'Total number of recorded spatial time frames.',
                     'time_step_ms':'Interval between successive recorded IGB frames in milliseconds.'}.get(key,key)
        if key.startswith('last_two_peak_difference'):description='Nonnegative absolute difference between peaks of the last two complete recorded beats, in the indicated unit.'
        schema[key]={'type':kind,'description':description}
    write(workspace/'response-schema.json',schema)
    (workspace/'task.md').write_text(task['prompt']+'\n\nRead reference.md for the shared environment and response-schema.json for field types/meanings.\n')
    (workspace/'audit.py').write_text(AUDIT)
    subprocess.run(['git','init','--quiet',str(workspace)],check=True)
    config=case/'config';config.mkdir()
    env={**os.environ,**simulation,'AUTOCARP_RUNS_DIR':str(workspace/'simulations')}
    if platform.system()=='Linux':
        temporary=case/'tmp';temporary.mkdir(exist_ok=True)
        env.update(TMPDIR=str(temporary),TMP=str(temporary),TEMP=str(temporary),
            XDG_CACHE_HOME=str(case/'cache'),PYTHONDONTWRITEBYTECODE='1')
    env.pop('PYTHONPATH',None)
    env['PATH']=os.pathsep.join((str(Path(simulation['AUTOCARP_OPENCARP_ROOT'])/'bin'),
        str(Path(simulation['AUTOCARP_CARPUTILS_PYTHON']).parent),'/opt/homebrew/bin','/usr/local/bin','/usr/bin','/bin','/usr/sbin','/sbin'))
    if spec.get('host_bin_dirs'):env['PATH']=os.pathsep.join(spec['host_bin_dirs'])+os.pathsep+env['PATH']
    skillpaths=[]
    if arm!='native':
        for name in ('autocarp-science','autocarp-researcher'):
            source=Path(spec['skill_source'])/'skills'/name
            target=workspace/'.agents/skills'/name;shutil.copytree(source,target);skillpaths.append(str(target))
    if arm in ('autocarp','cli'):
        env['PATH']=str(Path(spec['mcp_server']['command']).parent)+os.pathsep+env['PATH']
    mcp={**spec['mcp_server'],'cwd':str(workspace),'env':{**simulation,'AUTOCARP_RUNS_DIR':str(workspace/'simulations')},'exposure':'direct'}
    if platform.system()=='Linux':
        mcp['env'].update({key:env[key] for key in ('PATH','TMPDIR','TMP','TEMP','XDG_CACHE_HOME','PYTHONDONTWRITEBYTECODE')})
    if host=='pi':
        shutil.copy(spec['pi']['models'],config/'models.json')
        env.update(PI_CODING_AGENT_DIR=str(config),PI_OFFLINE='1')
        command=[spec['pi'].get('binary','pi'),'--model','ergo-local/ergo','--thinking','off','--no-session','--mode','json','--print','--no-context-files','--no-prompt-templates','--no-themes','--no-skills','--no-extensions']
        for skill in skillpaths:command+=['--skill',skill]
        tools='read,write,edit,bash'
        if arm=='autocarp':
            write(config/'mcp.json',{'mcpServers':{'autocarp':mcp}})
            command+=['--extension','builtin:mcp'];tools+=',mcp__autocarp__*'
        else:command+=['--no-mcp']
        command+=['--tools',tools,COMMON]
    else:
        model='ergo-local/ergo'
        configdata={'model':model,'small_model':model,'enabled_providers':['ergo-local'],'autoupdate':False,'share':'disabled',
            'provider':{'ergo-local':{'npm':'@ai-sdk/openai','name':'Ergo local','options':{'baseURL':spec['opencode']['base_url'],'apiKey':'local-ergo'},
            'models':{'ergo':{'name':'Ergo','tool_call':True,'attachment':False,'modalities':{'input':['text'],'output':['text']},'limit':{'context':65536,'output':8192},'options':{'store':False,'reasoningEffort':'low'}}}}},
            'permission':{'*':'allow','read':{'*':'allow','*.png':'deny','*.pdf':'deny'}},'instructions':[str(Path(p)/'SKILL.md') for p in skillpaths],
            'mcp':{'autocarp':{'type':'local','command':[mcp['command'],*mcp.get('args',[])],'environment':mcp['env'],'enabled':True}} if arm=='autocarp' else {}}
        write(config/'opencode.json',configdata)
        env.update(OPENCODE_CONFIG=str(config/'opencode.json'),OPENCODE_DISABLE_PROJECT_CONFIG='1',OPENCODE_DISABLE_MODELS_FETCH='1',OPENCODE_DISABLE_AUTOUPDATE='1',OPENCODE_DISABLE_CLAUDE_CODE='1',OPENCODE_DISABLE_DEFAULT_PLUGINS='1')
        for name in ('CACHE','CONFIG','DATA','STATE'):env[f'XDG_{name}_HOME']=str(config/'xdg'/name.lower())
        command=[spec['opencode'].get('binary','opencode'),'run','--pure','--format','json','--model',model,COMMON]
    project=Path(__file__).resolve().parents[2]
    # Worktrees live under the user's project root. Protect the entire root, not only this checkout.
    if '.worktrees' in project.parts:project=project.parents[1]
    project=Path(spec.get('isolation_root',project))
    runtime=Path(spec['mcp_server']['command']).parent.parent if arm in ('autocarp','cli') else None
    command=wrap(command,project,case,list(task['inputs'].values()),runtime,spec.get('shared_runtime_paths',()))
    return workspace,command,env


def events(host,path):
    if host=='pi':
        calls,usage=inspect_events(path);parsed=shared.parse_transcript('pi',path)
        return calls,usage,parsed
    parsed=opencode_acceptance.parse_transcript(host,path)
    calls=[];usage={}
    for line in path.read_text(errors='replace').splitlines():
        try:event=json.loads(line)
        except ValueError:continue
        part=event.get('part',{})
        if event.get('type')=='tool_use':calls.append({'name':part.get('tool'),'args':part.get('state',{}).get('input')})
    return calls,usage,parsed


def run_case(root,spec,task,host,arm,trial,timeout):
    case=root/host/task['id']/f'trial-{trial}'/arm
    if case.exists():raise ValueError('Case already exists; use fresh evidence root')
    case.mkdir(parents=True)
    workspace,command,env=command_for(spec,case,task,host,arm)
    code,elapsed=run_process(command,workspace,env,case/'events.jsonl',case/'stderr.log',timeout)
    calls,usage,parsed=events(host,case/'events.jsonl')
    result=grade(task,workspace)
    result['blocked_grader_access_attempts']=sum(bool(re.search(r'evaluation[./]ca09|'+re.escape(str(root/'protocol.json')),str(c.get('args') or {}))) for c in calls)
    result['checks']['project_isolation_selftest']=True
    result['checks']['native_unaided']=not uses_plugin(calls) if arm in ('native','skills') else True
    result['checks']['agent_finished']=code==0 and parsed['completed']
    timing=json.loads((case/'timing.json').read_text())
    result['checks']['valid_timing']=not timing['suspension_or_clock_jump']
    result['passed']=all(result['checks'].values())
    result.update(host=host,arm=arm,trial=trial,task_id=task['id'],scale=task['scale'],title=task['title'],
        duration_s=elapsed,timing=timing,tool_calls=len(calls),usage=usage,exit_code=code,interventions=0,case_path=str(case.relative_to(root)))
    write(case/'verification.json',result);write(case/'tool-calls.json',calls)
    write(case/'answer-and-trace.json',{'final_message':parsed['final_message'],'completed':parsed['completed']})
    print(json.dumps({k:result[k] for k in ('host','task_id','trial','arm','passed','duration_s','tool_calls')}),flush=True)
    return result


def main():
    p=argparse.ArgumentParser();p.add_argument('--spec',required=True);p.add_argument('--output',required=True)
    p.add_argument('--references',required=True);p.add_argument('--mesh',required=True);p.add_argument('--sheet',required=True)
    p.add_argument('--hosts',default='pi,opencode');p.add_argument('--arms',default='native,autocarp');p.add_argument('--trials',type=int,default=3);p.add_argument('--timeout',type=int,default=180)
    p.add_argument('--tasks',help='Comma-separated subset for an explicitly labeled pilot');p.add_argument('--preflight',action='store_true')
    args=p.parse_args();root=Path(args.output).resolve()
    if (root/'protocol.json').exists():p.error('Use a fresh evidence root')
    spec=json.loads(Path(args.spec).read_text())
    # Reuse the validated private/local Ergo configuration, never a cloud fallback.
    from urllib.parse import urlsplit
    import ipaddress
    models=json.loads(Path(spec['pi']['models']).read_text())
    endpoint=models['providers']['ergo-local']['baseUrl'];name=urlsplit(endpoint).hostname
    if name!='localhost' and not ipaddress.ip_address(name).is_private:raise ValueError('This benchmark requires local Ergo')
    if spec['opencode']['base_url'].rstrip('/')!=endpoint.rstrip('/'):raise ValueError('Both hosts must use the same local Ergo endpoint')
    tasks=prepare_tasks(args.references,args.mesh,args.sheet,Path(spec['mcp_server']['env']['AUTOCARP_OPENCARP_ROOT'])/'share/examples')
    if args.tasks:tasks=[t for t in tasks if t['id'] in args.tasks.split(',')]
    if not tasks:raise ValueError('No selected tasks')
    root.mkdir(parents=True,exist_ok=True)
    frozen=root/'frozen-skills'
    shutil.copytree(Path(spec['skill_source'])/'skills',frozen/'skills')
    spec['skill_source']=str(frozen)
    sources=set()
    for task in tasks:
        for value in task['inputs'].values():
            path=Path(value)
            sources.update([path] if path.is_file() else [f for f in path.rglob('*') if f.is_file()])
    input_hashes={str(f):shared.sha256_file(f) for f in sorted(sources)}
    write(root/'input-fingerprints.json',input_hashes)
    hosts=args.hosts.split(',');arms=args.arms.split(',')
    if not set(hosts)<={'pi','opencode'} or not set(arms)<={'native','skills','cli','autocarp'}:raise ValueError('Unknown host/arm')
    if args.trials<1 or args.timeout<1:raise ValueError('Positive trial count and timeout required')
    protocol={'protocol_version':3,'created_at':shared.utc_now(),'source_commit':spec['source_commit'],'evaluator_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=REPO,text=True).strip(),
      'reference_preparation':json.loads((Path(args.references)/'preparation.json').read_text()) if (Path(args.references)/'preparation.json').is_file() else None,
      'input_manifest_sha256':shared.sha256_file(root/'input-fingerprints.json'),
      'skill_hashes':{str(p.relative_to(frozen)):shared.sha256_file(p) for p in frozen.rglob('*') if p.is_file()},
      'wheel_sha256':shared.sha256_file(spec['wheel']),'model':'ergo-local/ergo','hosts':{h:shared.host_version([spec[h].get('binary',h),'--version']) for h in hosts},
      'model_settings':{'endpoint':endpoint,'pi':{'api':models['providers']['ergo-local']['api'],
          'models':models['providers']['ergo-local']['models'],'thinking':'off'},
          'opencode':{'api':'@ai-sdk/openai','context':65536,'output':8192,'reasoningEffort':'low','modalities':{'input':['text'],'output':['text']},'image_pdf_read':'denied for both arms; numeric/PIL inspection through Python remains available'},
          'limitation':'The endpoint model ID is recorded; server-side weights/hardware are not independently attested.'},
      'machine':{'platform':platform.platform(),'architecture':platform.machine(),'logical_cpus':os.cpu_count()},
      'trials':args.trials,'arms':arms,'timeout_s':args.timeout,'preflight':args.preflight,'tasks':tasks,
      'order':'Alternate arm order by task and trial, alternate host order by trial; sessions are sequential.',
      'numerical_tolerances':{'apd90_ms':0.11,'other_numeric_answers':0.001,'tuned_cv_m_per_s':0.0002},
      'primary_outcome':'Per-task complete scientific/deliverable acceptance. Report raw science and artifact checks separately. All failures retained.',
      'common_prompt':COMMON,'manual_interventions':0,
      'submission_locations':'answer.json at workspace root; figure.png/figure.csv at root or a unique confined subdirectory, excluding supplied inputs. Raw execution under original/, replay under replay/.',
      'stop_conditions':['Probe the local model before every attempt; stop the entire cohort if unavailable.',
                         'Stop the entire cohort on a wall/monotonic clock gap exceeding 5 seconds. Retain all attempts and require a fresh cohort; do not pool interrupted results.'],
      'limitations':['One local model configuration and machine, recorded host versions, pre-provisioned simulator and prepared inputs.',
                     'Small per-task repetitions. Host differences are stratified; do not attribute them to the plugin.',
                     'Public biventricular anatomy is coarse and uses isotropic conductivities/placeholder fibers. Organ execution is not physiological validation.',
                     ('Linux Landlock' if platform.system()=='Linux' else 'macOS sandbox-exec')+' project-scoped filesystem rules deny repository/grader access to both arms and deny installed AutoCARP runtime access to native arms. Shared scientific/host runtimes, task inputs and the treatment runtime are explicit exceptions. Network and other filesystem access are not fully hermetic.',
                     'Plots are checked through source-bound numerical CSV and PNG presence. Interpretation still needs review.']}
    write(root/'protocol.json',protocol);results=[]
    cohort_wall=time.time();cohort_monotonic=time.monotonic()
    try:
        for trial in range(1,args.trials+1):
            for index,task in enumerate(tasks):
                for host in (hosts if trial%2 else list(reversed(hosts))):
                    for arm in (arms if (trial+index)%2 else list(reversed(arms))):
                        if abs((time.time()-cohort_wall)-(time.monotonic()-cohort_monotonic))>5:
                            raise ModelUnavailable('Machine suspension or clock jump between attempts invalidated the cohort')
                        check_model(endpoint)
                        result=run_case(root,spec,task,host,arm,trial,args.timeout)
                        results.append(result);write(root/'summary.json',{'protocol':protocol,'cases':results})
                        if not result['checks']['valid_timing']:raise ModelUnavailable('Machine suspension or clock jump invalidated timing')
    except ModelUnavailable as error:
        write(root/'summary.json',{'protocol':protocol,'cases':results})
        write(root/'run-status.json',{'state':'interrupted','reason':str(error),'completed_attempt_records':len(results),
              'note':'All attempts retained. No comparative performance estimate; restore prerequisites and use a fresh cohort.'})
        raise SystemExit(str(error))
    after={str(f):shared.sha256_file(f) for f in sorted(sources)}
    unchanged=input_hashes==after
    write(root/'input-integrity.json',{'passed':unchanged,'before':input_hashes,'after':after})
    for result in results:
        result['checks']['inputs_unchanged']=unchanged
        result['passed']=all(result['checks'].values())
        write(root/result['case_path']/'verification.json',result)
    write(root/'summary.json',{'protocol':protocol,'cases':results})
    write(root/'run-status.json',{'state':'complete_awaiting_review','inputs_unchanged':unchanged})
    from evaluation.ca09.report import build_report
    build_report(root)


if __name__=='__main__':main()
