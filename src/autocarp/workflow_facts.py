"""Compact measured facts for an agent; scientific interpretation stays with it."""
import json
from pathlib import Path
from autocarp.science import ScienceError, fingerprint
from autocarp.workflow_storage import read_snapshot


def _inside(root, relative):
    path=(Path(root)/relative).resolve()
    if not path.is_relative_to(Path(root).resolve()):raise ScienceError('Fact source escapes the workflow')
    return path


def analysis_summary(root,item,record,contract):
    directory=_inside(root,record['path']);metrics={};units={};sources=[];warnings=[]
    def read(name):
        path=directory/(name+'.json')
        if not path.is_file():return None
        sources.append(fingerprint(path));return json.loads(path.read_text())
    def add(key,value,unit):metrics[key]=value;units[key]=unit
    vm=read('vm-metrics')
    if vm:
        add('complete_beats',len(vm['beats']),'1')
        last=vm.get('last_beat')
        if last:
            add('last_apd90_ms',last.get('apd90_ms'),'ms');add('last_peak_vm_mv',last['peak'],'mV')
            add('last_two_peak_difference_mv',vm['last_two_peak_difference'],'mV')
            excursion=last['peak']-last['baseline'];add('last_window_voltage_excursion_mv',excursion,'mV')
            if last.get('apd90_ms') is None:
                warnings.append('APD90 is undefined: '+('the last complete-window voltage excursion does not exceed 40 mV.' if excursion<=40 else 'no qualifying complete repolarization was detected.'))
        else:warnings.append('No complete pacing window is recorded; no last-beat APD or peak can be reported.')
    cai=read('cai-metrics')
    if cai and cai.get('last_beat'):
        add('last_peak_cai_um',cai['last_beat']['peak'],'uM');add('last_minimum_cai_um',cai['last_beat']['minimum'],'uM')
        add('last_two_peak_difference_cai_um',cai['last_two_peak_difference'],'uM')
    rest=read('restitution')
    if rest:
        captured=[r for r in rest['rows'] if r['prematurity']=='P']
        add('captured_s2_beats',len(captured),'1');add('di_ms',[r['di_ms'] for r in captured],'ms');add('apd90_ms',[r['apd90_ms'] for r in captured],'ms')
        if not captured:warnings.append('No captured S2 beats: no measured DI/APD curve can be inferred.')
    cv=read('cv')
    if cv:
        for key in ('speed_m_per_s','intracellular_conductivity_S_per_m','extracellular_conductivity_S_per_m','monodomain_conductivity_S_per_m','full_precision_speed_m_per_s'):
            if key in cv:add(key,cv[key],'m/s' if 'speed' in key else 'S/m')
        target=item['parameters']['velocity_m_per_s'];achieved=cv.get('full_precision_speed_m_per_s',cv['speed_m_per_s'])
        add('absolute_target_difference_m_per_s',abs(achieved-target),'m/s')
        if not item['parameters']['converge']:warnings.append('CV tuning was disabled; this is a velocity measurement, not a calibrated target result.')
        warnings.append('results.dat values are formatted; use full-precision tuning evidence when available for a tolerance decision.')
    clock=read('field-clock')
    if clock:
        for key in ('nodes','frames','time_start_ms','time_end_ms','time_step_ms'):add(key,clock[key],'ms' if key.endswith('_ms') else '1')
    activation=read('activation')
    if activation:
        for key in ('activated_nodes','unactivated_nodes','first_activation_ms','last_activation_ms','threshold_mv'):
            if key in activation:add(key,activation[key],'ms' if key.endswith('_ms') else 'mV' if key.endswith('_mv') else '1')
        if activation.get('unactivated_nodes'):warnings.append('Activation is partial at the specified threshold and saved observation window.')
    state=contract.get('state_load')
    if state and state.get('requested'):
        for key,new,unit in (('model','state_model','1'),('load_marker_found','state_loaded','boolean'),('frame_zero_vm_mv','frame_zero_vm_mv','mV'),('all_initial_nodes_match','all_initial_nodes_match','boolean'),('state_transfer_verified','state_transfer_verified','boolean'),('maximum_initial_difference_mv','maximum_initial_difference_mv','mV')):
            if key in state:add(new,state[key],unit)
        warnings.append('State-transfer evidence establishes the copied state hash, load marker and frame-zero Vm; it is not physiological validation or independent spatial measurement of all internal variables.')
    return {'schema_version':1,'component':item['id'],'study_id':item['study_id'],'resolved_parameters':item['attempts'][-1].get('resolved_parameters',item['parameters']),
            'metrics':metrics,'units':units,'sources':sources,'warnings':warnings,'analysis_status':record['status'],
            'scientific_verification':'not_performed','binding_note':'Facts extracted by AutoCARP from actual saved outputs. Independent reference acceptance and scientific interpretation are separate.'}


def _relative_path(root,path):
    value=Path(path)
    try:return value.absolute().relative_to(Path(root).resolve()).as_posix()
    except ValueError:return None


def _output_paths(root,directory,contract,parameters):
    result={}
    for key,record in contract['outputs'].items():
        if isinstance(record,dict) and record.get('path'):
            relative=_relative_path(root,record['path'])
            if relative:result[key]=relative
    cv=contract['outputs'].get('cv_results')
    if cv:
        table=Path(cv['path']).with_name('table.dat')
        if table.is_file():result['cv_table']=_relative_path(root,table)
        tuning=Path(cv['path']).with_name('tune.json')
        if tuning.is_file():result['cv_tuning']=_relative_path(root,tuning)
    initial=Path(directory)/'INIT.sv'
    if initial.is_file():result['loaded_state']=_relative_path(root,initial)
    log=Path(directory)/'stdout.log'
    if log.is_file():result['load_log']=_relative_path(root,log)
    if parameters.get('mesh_prefix'):
        points=Path(parameters['mesh_prefix']).with_suffix('.pts')
        relative=_relative_path(root,points)
        if relative and points.is_file():result['mesh_points']=relative
    return result


def brief(root,data):
    root=Path(root);components=[];global_refs={};duplicates=set();snapshots=[]
    for item in data['components']:
        out={'id':item['id'],'study_id':item['study_id'],'requested_parameters':item['requested_parameters'],'resolved_parameters':item['parameters'],'execution':'not_started','analysis':'not_started','replay':'not_started'}
        if item['attempts']:
            attempt=item['attempts'][-1];out['execution']=attempt['status'];out['resolved_parameters']=attempt.get('resolved_parameters',item['parameters'])
            path=_inside(root,attempt['path'])/'study-result.json'
            if path.is_file() and item['analysis']:
                record=item['analysis'][-1];out['analysis']=record['status'];summary=analysis_summary(root,item,record,json.loads(path.read_text()))
                summary_path=_inside(root,record['path'])/'summary.json'
                if summary_path.is_file() and json.loads(summary_path.read_text())!=summary:raise ScienceError('Stored scientific summary differs from its current evidence; inspect analysis before reporting')
                references={key:{'path':_relative_path(root,summary_path),'pointer':'/metrics/'+key,'unit':unit} for key,unit in summary['units'].items()} if summary_path.is_file() else {}
                out.update(measurements=summary['metrics'],units=summary['units'],warnings=summary['warnings'],measurement_file=str(summary_path) if summary_path.is_file() else None,measurement_references=references)
                contract=json.loads(path.read_text());directory=path.parent
                out['parameter_reference']={'path':_relative_path(root,directory/'study.json'),'pointer':'/parameters'}
                out['output_paths']=_output_paths(root,directory,contract,out['resolved_parameters'])
                prefix=_inside(root,record['figures']);plot_name={'cell-pacing':'vm','apd-restitution':'restitution','conduction-velocity':'cv'}.get(item['study_id'],'node-zero')
                out['primary_plot']={key:_relative_path(root,(prefix/plot_name).with_suffix('.'+ext)) for key,ext in (('png','png'),('csv','csv'))}
                out['figure_directory']=_relative_path(root,prefix)
                if attempt.get('seal') and not directory.is_relative_to(root/'original'):
                    snapshots.append({'root':_relative_path(root,directory),'path':_relative_path(root,directory/'.autocarp-seal.json'),'pointer':'/files'})
                for key,ref in references.items():
                    if key in global_refs:duplicates.add(key)
                    else:global_refs[key]=ref
        if item['replays']:
            replay=item['replays'][-1];out['replay']=replay['status'];out['numerical_equality']=replay.get('numerical_equality');out['original_preserved']=replay.get('original_preserved')
            replay_dir=_inside(root,replay['path']);result_file=replay_dir/'study-result.json'
            if result_file.is_file():out['replay_output_paths']=_output_paths(root,replay_dir,json.loads(result_file.read_text()),{})
        components.append(out)
    ready=all(c['execution']==c['analysis']==c['replay']=='completed' for c in components)
    if (root/'snapshot.json').is_file():
        _,snapshot_pointer=read_snapshot(root/'snapshot.json')
        snapshots.insert(0,{'root':'original','path':'snapshot.json','pointer':snapshot_pointer})
    from autocarp.workflow_jobs import _read
    job=_read(root);aggregate=_inside(root,job['aggregate_path']) if job and job.get('aggregate_path') else None
    if aggregate and aggregate.is_file():
        for key in ('original_preserved','numerical_replay_equal'):global_refs[key]={'path':_relative_path(root,aggregate),'pointer':'/'+key,'unit':'boolean'}
    report=None
    if data['reports']:
        last=data['reports'][-1];report={key:_relative_path(root,last[source]['path']) for key,source in (('pdf','pdf'),('spec','report'),('html','html'))}
    return {'workspace':str(root),'title':data['title'],'measurement_references':{k:v for k,v in global_refs.items() if k not in duplicates},'ambiguous_measurements':sorted(duplicates),'snapshot_references':snapshots,'report_paths':report,'components':components,'ready_for_report':ready,'scientific_verification':'not_performed',
            'narrative_template':{'summary':'','methods':[],'results':[],'limitations':[],'conclusions':[]},
            'narrative_path':str(root/'report-narrative.json'),
            'next_action':{'action':'report','workspace':str(root),'narrative_path':str(root/'report-narrative.json')} if ready else {'action':'advance','workspace':str(root)},
            'instructions':'Inspect the measured facts and figures. Write your own five narrative fields to narrative_path. Report assembly supplies exact source/claim bindings; do not copy a large artifact registry or invent results.'}
