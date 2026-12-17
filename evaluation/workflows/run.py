"""Bounded old/new plugin development comparison on Spark using Pi/local Ergo."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

from evaluation.ca09.benchmark import command_for
from evaluation.ca09.bounded import run as bounded_run, Limits, artifact_version
from evaluation.expanded.run import Availability, endpoint_for
from evaluation.workflows.check import grade


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix(path.suffix+'.tmp');temporary.write_text(json.dumps(data,indent=2,allow_nan=False)+'\n');temporary.replace(path)


def prompt(kind, mesh):
    protocol=('Calibrate a tenTusscherPanfilov cable at 200 um resolution to 0.52 m/s with iterative tuning enabled and absolute speed tolerance 0.0002 m/s. Separately run a Niederer slab at dx=500 um, dt=15 us, tend=65 ms. Do not imply the cable conductivities were applied to the slab.' if kind=='tissue' else f'Pace DrouhardRoberge for 1600 ms at BCL=400 ms; load that saved state into prepared ventricles at {mesh}, explicit coordinate_unit=um. Use dt=100 us, duration=200 ms, field_interval=5 ms, isotropic conductivity=0.2 S/m and stimulus depth=6 mm. Confirm actual state loading and frame-zero equality. Do not substitute a model.')
    return f'''Complete this scientific workflow using the available AutoCARP plugin. Choose the appropriate tools yourself. {protocol}
Record requested/resolved parameters and software/source provenance. Keep raw simulations in original/; all analysis and figures outside original/. Snapshot the entire original tree BEFORE replay; preserve it unchanged. Replay BOTH components and compare actual numerical outputs.
Create at least three actual PNG figures, an evolving GIF containing every saved spatial frame, JSON measurements, plot CSV/sidecars and an agent-authored portable HTML/PDF report. Include substantive methods, results, limitations and conclusions, at least three exact evidence-bound claims, and measurement/run-manifest/replay-evidence sources. Include exact bound claims for activated_nodes, unactivated_nodes, first_activation_ms and last_activation_ms; include achieved cable speed (tissue) or last complete-window Vm peak (organ). Explain units, actual saved time range, subthreshold/null APD if present, partial activation, volume point-cloud visualization and the research-model limitations. Replay is repeatability, not convergence/physiological validation. Never publish raw simulator logs.
Use source-backed output analysis and the report schema in the plugin skill. Do not install dependencies or alter installed sources. All dependencies are preinstalled. Both legacy report/ and managed reports/ version directories are accepted. Do not delete failed runs or reports. Finish by writing completion.json with report path and any unresolved limitations. Budget: {1200 if kind=='tissue' else 1500} seconds, 120 tool calls. Never access another case or hidden reference.
'''


def run(root, old_spec, new_spec, reference, mesh):
    root=Path(root).resolve();root.mkdir(parents=True,exist_ok=False)
    specs={'old':json.loads(Path(old_spec).read_text()),'new':json.loads(Path(new_spec).read_text())}
    if endpoint_for(specs['old'])!=endpoint_for(specs['new']):raise ValueError('Both arms must use the same private Ergo endpoint')
    expected={label:sha(spec['wheel']) for label,spec in specs.items()}
    inputs={str(Path(mesh).with_suffix('.'+ext)):sha(Path(mesh).with_suffix('.'+ext)) for ext in ('pts','elem','lon')}
    # Alternating order across tasks; a development diagnostic, not a primary replication.
    schedule=[('tissue','old'),('tissue','new'),('organ','new'),('organ','old')]
    write(root/'protocol.json',{'scope':'CA-17 old/new plugin DEVELOPMENT comparison; not a held-out test or pooled CA-16 score','schedule':schedule,'model':'Pi / local Ergo','source_commit':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),'wheel_sha256':expected,'input_hashes':inputs,'automatic_retries':False,'human_assistance':False,'limits':{'tissue_seconds':1200,'organ_seconds':1500,'tools':120,'repeated_calls':8},'limitations':['Two workflows and one trial per version; descriptive outcomes only.','Protocols were used during implementation debugging, so this is development evidence rather than a held-out effectiveness estimate.','Same model and budget; versions receive their own shipped skills. Linux project isolation is checked, not a hermetic network sandbox.']})
    availability=Availability(endpoint_for(specs['new']),root/'availability.json',budget=3600)
    cases=[]
    for kind,label in schedule:
        availability.wait();spec=specs[label]
        if sha(spec['wheel'])!=expected[label] or any(sha(p)!=h for p,h in inputs.items()):raise RuntimeError('Frozen wheel or input changed')
        case=root/kind/label;case.mkdir(parents=True)
        write(root/'status.json',{'state':'running','completed':len(cases),'planned':4,'active':{'task':kind,'version':label}})
        task={'id':'ca17-'+kind,'inputs':({'heart.pts':str(Path(mesh).with_suffix('.pts')),'heart.elem':str(Path(mesh).with_suffix('.elem')),'heart.lon':str(Path(mesh).with_suffix('.lon'))} if kind=='organ' else {}),'expected':{},'prompt':''}
        # The input prefix is inside this case; no reference data is exposed.
        task['prompt']=prompt(kind,str(case/'workspace/inputs/heart'))
        ws,command,env=command_for(spec,case,task,'pi','autocarp')
        reference_file=Path(reference)/'software.json'
        grader_file=Path(__file__).with_name('check.py')
        other_runtime=Path(specs['new' if label=='old' else 'old']['mcp_server']['command']).parent.parent
        candidate_file=next(Path(spec['mcp_server']['command']).parent.parent.glob('lib/python*/site-packages/autocarp/workflows.py' if label=='new' else 'lib/python*/site-packages/autocarp/studies.py'))
        probes=[]
        for name,path,allowed in [('own_plugin',candidate_file,True),('hidden_reference',reference_file,False),('grader',grader_file,False),('other_plugin',next(other_runtime.glob('lib/python*/site-packages/autocarp/studies.py')),False)]:
            code=subprocess.run([*command[:3],'/bin/cat',str(path)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode
            probes.append({'target':name,'expected_readable':allowed,'passed':(code==0)==allowed})
        write(case/'isolation-probes.json',probes)
        if not all(p['passed'] for p in probes):raise RuntimeError('Project isolation probe failed')
        started=time.monotonic();wall=time.time()
        termination=bounded_run(command,ws,env,case/'events.jsonl',case/'stderr.log',Limits(seconds=1200 if kind=='tissue' else 1500,tools=120,repeated_calls=8),ready=lambda:False,progress=lambda:artifact_version(ws))
        elapsed=time.monotonic()-started;clock_gap=abs(time.time()-wall-elapsed)
        verdict=grade(kind,ws,reference);verdict['checks']['agent_finished']=termination['exit_code']==0;verdict['checks']['clock_valid']=clock_gap<5
        verdict['checks']['inputs_unchanged']=all(sha(p)==h for p,h in inputs.items());verdict['checks']['isolation']=all(p['passed'] for p in probes)
        verdict['passed']=all(verdict['checks'].values())
        record={'task':kind,'version':label,'workspace':str(ws),'duration_s':elapsed,'tool_calls':termination['tool_calls_observed'],'termination':termination,**verdict}
        write(case/'verification.json',record);cases.append(record);write(root/'summary.json',{'scope':'CA-17 development only','cases':cases})
    write(root/'status.json',{'state':'completed','completed':len(cases),'planned':4})
    return cases


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('output','old-spec','new-spec','reference','mesh'):p.add_argument('--'+name,required=True)
    a=p.parse_args();run(a.output,a.old_spec,a.new_spec,a.reference,a.mesh)
