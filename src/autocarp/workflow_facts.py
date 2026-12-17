"""Compact measured facts for an agent; scientific interpretation stays with it."""
import json
from pathlib import Path
from autocarp.science import ScienceError, fingerprint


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


def brief(root,data):
    root=Path(root);components=[]
    for item in data['components']:
        out={'id':item['id'],'study_id':item['study_id'],'requested_parameters':item['requested_parameters'],'resolved_parameters':item['parameters'],'execution':'not_started','analysis':'not_started','replay':'not_started'}
        if item['attempts']:
            attempt=item['attempts'][-1];out['execution']=attempt['status'];out['resolved_parameters']=attempt.get('resolved_parameters',item['parameters'])
            path=_inside(root,attempt['path'])/'study-result.json'
            if path.is_file() and item['analysis']:
                record=item['analysis'][-1];out['analysis']=record['status'];summary=analysis_summary(root,item,record,json.loads(path.read_text()))
                out.update(measurements=summary['metrics'],units=summary['units'],warnings=summary['warnings'],measurement_file=str(_inside(root,record['path'])/'summary.json'))
        if item['replays']:
            replay=item['replays'][-1];out['replay']=replay['status'];out['numerical_equality']=replay.get('numerical_equality');out['original_preserved']=replay.get('original_preserved')
        components.append(out)
    ready=all(c['execution']==c['analysis']==c['replay']=='completed' for c in components)
    return {'workspace':str(root),'title':data['title'],'components':components,'ready_for_report':ready,'scientific_verification':'not_performed',
            'narrative_template':{'summary':'','methods':[],'results':[],'limitations':[],'conclusions':[]},
            'narrative_path':str(root/'report-narrative.json'),
            'next_action':{'action':'report','workspace':str(root),'narrative_path':str(root/'report-narrative.json')} if ready else {'action':'advance','workspace':str(root)},
            'instructions':'Inspect the measured facts and figures. Write your own five narrative fields to narrative_path. Report assembly supplies exact source/claim bindings; do not copy a large artifact registry or invent results.'}
