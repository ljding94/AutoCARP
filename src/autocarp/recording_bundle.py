"""One source-bound analysis bundle for an existing Vm recording; no simulation."""
import json
import os
from pathlib import Path
from autocarp.science import ScienceError,field_summary,fingerprint
from autocarp.study_contract import ensure_writable
from autocarp.workflow_export import inside,output_path,relative,workspace_path,write_index

QUANTITIES=('nodes','frames','time_start_ms','time_end_ms','time_step_ms','quantity_unit','activated_nodes','unactivated_nodes','first_activation_ms','last_activation_ms')


def recording_bundle(path,options):
    if not isinstance(options,dict) or set(options)-{'workspace','output_dir','output','node'}:raise ScienceError('Recording bundle options need workspace and optional output/output_dir/node')
    root=workspace_path(options.get('workspace',''));node=options.get('node',0)
    if isinstance(node,bool) or not isinstance(node,int) or node<0:raise ScienceError('Trace node must be a nonnegative integer')
    lexical=Path(os.path.abspath(path))
    try:source_alias=lexical.relative_to(root).as_posix()
    except ValueError as error:raise ScienceError('Provide the recording through a workspace input path or symlink alias') from error
    relative(source_alias)
    if not lexical.is_file():raise ScienceError('Provided recording does not exist')
    # This explicit recording alias may target an external provided input; no
    # other external evidence path is accepted and no access grant is changed.
    before=fingerprint(lexical);index=output_path(root,options.get('output'))
    name=options.get('output_dir')
    if name is None:
        for i in range(1,10000):
            candidate=f'analysis/recording/v{i:03d}'
            if not (root/candidate).exists() and not (root/candidate).is_symlink():name=candidate;break
        if name is None:raise ScienceError('No fresh recording bundle directory available')
    directory=output_path(root,relative(name))
    if index.is_relative_to(directory):raise ScienceError('Put the artifact index outside its source bundle directory')
    directory.mkdir(parents=True,exist_ok=False)
    def write(name,value):
        p=directory/name;ensure_writable(p)
        with p.open('x') as f:json.dump(value,f,indent=2,allow_nan=False);f.write('\n')
        return p.relative_to(root).as_posix()
    try:
        result=field_summary(lexical)
        if any(k not in result for k in QUANTITIES):raise ScienceError('Recording summary is missing required measured facts')
        if result['quantity_unit']!='mV':raise ScienceError('Recording bundle requires a Vm recording in mV')
        if node>=result['nodes']:raise ScienceError('Trace node is outside the actual recording')
        metrics={k:result[k] for k in QUANTITIES};units={k:'ms' if k.endswith('_ms') else '1' for k in QUANTITIES}
        measurement=write('measurements.json',{'metrics':metrics,'units':units,'source':before,'definition':result.get('definition'),'scientific_verification':'not_performed'})
        protocol=write('protocol.json',{'parameters':{'node':node,'threshold_mv':0},'source':before,'execution_kind':'provided_recording_analysis'})
        from autocarp.science_api import analyze_output
        analyze_output('plot',lexical,{'output_prefix':str(directory/'node-zero'),'node':node})
        plot={k:(directory/('node-zero.'+k)).relative_to(root).as_posix() for k in ('png','csv')}
        for p in plot.values():inside(root,p)
        if fingerprint(lexical)!=before:raise ScienceError('Provided recording changed during analysis; no complete index was published')
        payload={'schema_version':1,'status':'complete','components':{'recording':{'parameters':{'path':protocol,'pointer':'/parameters'},'outputs':{'vm_igb':source_alias}}},
                 'measurements':{k:{'path':measurement,'pointer':'/metrics/'+k,'unit':units[k]} for k in metrics},'plot':plot}
        receipt=write_index(index,payload)
        return {'index':receipt,'metrics':metrics,'units':units,'directory':str(directory),'execution_kind':'provided_recording_analysis','scientific_verification':'not_performed','source':before}
    except Exception as error:
        # Keep partial plots/measurements for diagnosis, never claim a complete
        # index or rerun a simulator to replace the requested provided data.
        write('failure.json',{'status':'incomplete','error_type':type(error).__name__,'message':str(error),'scientific_verification':'not_performed'})
        if isinstance(error,ScienceError):raise
        raise ScienceError('Provided recording analysis failed; partial bundle preserved') from error
