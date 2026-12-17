"""Pure protocol resolution and artifact write protection, shared across hosts."""
import math
from pathlib import Path
from autocarp.science import ScienceError

SEAL_NAME='.autocarp-seal.json'


def ensure_writable(path):
    candidate=Path(path).expanduser().resolve()
    for parent in (candidate,*candidate.parents):
        if (parent/SEAL_NAME).is_file():
            raise ScienceError('Sealed simulation outputs are immutable. Write analysis/figures/reports outside '+str(parent))
    return candidate


def resolve_parameters(study_id,parameters=None):
    from autocarp.studies import CATALOG
    if study_id not in CATALOG:raise ScienceError(f'Unsupported study {study_id!r}; no substitute was run')
    if parameters is None:parameters={}
    if not isinstance(parameters,dict):raise ScienceError('Study parameters must be an object')
    defaults=dict(CATALOG[study_id]['defaults'])
    if study_id=='organ-pacing':defaults.pop('mesh_prefix',None)
    allowed=set(defaults)|({'mesh_prefix','initial_state'} if study_id=='organ-pacing' else set())
    if set(parameters)-allowed:raise ScienceError('Unknown study parameters: '+str(sorted(set(parameters)-allowed)))
    resolved=defaults|parameters
    for key,value in resolved.items():
        if key=='model':
            models=('DrouhardRoberge',) if study_id=='organ-pacing' else ('tenTusscherPanfilov','DrouhardRoberge')
            if value not in models:raise ScienceError('Unsupported model for requested study; no substitute was run')
        elif key in ('mesh_prefix','initial_state'):
            if not isinstance(value,str) or not value.strip():raise ScienceError(key+' must be a nonempty path')
        elif key=='coordinate_unit':
            if value!='um':raise ScienceError('Prepared CARP coordinates must be explicitly specified in um')
        elif isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0 or (value==0 and key!='converge'):
            raise ScienceError(key+' must be a finite positive number')
    if resolved.get('converge',0) not in (0,1):raise ScienceError('converge must be 0 or 1')
    if any(k in resolved and (int(resolved[k])!=resolved[k] or resolved[k]>10000) for k in ('prebeats','nbeats')):raise ScienceError('Beat counts must be integers no greater than 10000')
    if resolved.get('ci_min_ms',0)>resolved.get('ci_max_ms',float('inf')):raise ScienceError('Minimum coupling interval exceeds maximum')
    if study_id=='organ-pacing' and 'mesh_prefix' not in resolved:raise ScienceError('Prepared organ study requires mesh_prefix')
    return resolved


def parameter_schema(study_id):
    from autocarp.studies import CATALOG
    fields={}
    units={'duration_ms':'ms','bcl_ms':'ms','ci_min_ms':'ms','ci_max_ms':'ms','ci_step_ms':'ms','dt_us':'us','dx_um':'um','resolution_um':'um','velocity_m_per_s':'m/s','field_interval_ms':'ms','conductivity_S_per_m':'S/m','stimulus_depth_mm':'mm'}
    for key,value in CATALOG[study_id]['defaults'].items():
        f={'type':'string' if isinstance(value,str) else 'integer' if key in ('prebeats','nbeats','converge') else 'number','default':value}
        if key in units:f.update(unit=units[key],exclusiveMinimum=0)
        if key=='converge':f.update(enum=[0,1],description='Set 1 when asked to calibrate to a target; 0 measures without conductivity tuning.')
        if key=='velocity_m_per_s':f['description']='Desired velocity for tuning; this value alone does not enable calibration. Set converge=1 for calibration.'
        if key in ('prebeats','nbeats'):f.update(minimum=1,maximum=10000)
        if key=='model':f['enum']=['DrouhardRoberge'] if study_id=='organ-pacing' else ['tenTusscherPanfilov','DrouhardRoberge']
        if key=='coordinate_unit':f['enum']=['um']
        if key=='mesh_prefix':f.pop('default');f['description']='Prepared CARP .pts/.elem/.lon prefix'
        fields[key]=f
    if study_id=='organ-pacing':fields['initial_state']={'type':'string','description':'Optional compatible paced state .sv file'}
    return {'type':'object','additionalProperties':False,'properties':fields,'required':['mesh_prefix'] if study_id=='organ-pacing' else []}
