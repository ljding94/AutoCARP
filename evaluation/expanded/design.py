"""Frozen scientific descriptors, separate from generated reference answers."""
from copy import deepcopy

CELL='01_EP_single_cell/01_basic_bench'
REST='01_EP_single_cell/02B_APD_restitution'
SLAB='02_EP_tissue/03G_study_resolution'
CV='02_EP_tissue/03A_study_prep_tuneCV'

def cell(bcl):return {'study':'cell-pacing','parameters':{'model':'tenTusscherPanfilov','bcl_ms':bcl,'duration_ms':4*bcl}}
def rest(bcl):return {'study':'apd-restitution','parameters':{'model':'tenTusscherPanfilov','bcl_ms':bcl,'prebeats':6,'nbeats':4,'ci_min_ms':bcl-200,'ci_max_ms':bcl,'ci_step_ms':50}}
def slab(dx=500,dt=20,duration=80):return {'study':'niederer','parameters':{'dx_um':dx,'dt_us':dt,'duration_ms':duration}}
def cv(target,resolution=250):return {'study':'conduction-velocity','parameters':{'model':'tenTusscherPanfilov','resolution_um':resolution,'velocity_m_per_s':target,'converge':1}}
def heart(duration,bcl=600):return {'study':'organ-pacing','parameters':{'model':'DrouhardRoberge','duration_ms':duration,'dt_us':100,'field_interval_ms':5,'conductivity_S_per_m':.2,'stimulus_depth_mm':6,'coordinate_unit':'um'},'cell':{'study':'cell-pacing','parameters':{'model':'DrouhardRoberge','bcl_ms':bcl,'duration_ms':2*bcl}}}

def designs(pilot=False):
    result=[]
    def add(tid,family,kind,components,seconds,**kw):result.append({'id':tid,'family':family,'kind':kind,'components':components,'seconds':seconds,**kw})
    if pilot:
        add('pilot-cell','cell','cell',{'pacing':cell(525)},300)
        add('pilot-restitution','restitution','restitution',{'restitution':rest(625)},300)
        add('pilot-tissue','tissue','slab',{'slab':slab(500,10,70)},480)
        add('pilot-organ','organ','organ',{'heart':heart(100,625)},900)
        add('pilot-replay','analysis-replay','replay',{'pacing':cell(725)},300)
        add('pilot-workflow','workflow','workflow-cell',{'pacing':cell(575),'restitution':rest(675)},900)
    else:
        for bcl in (450,550,650):add(f'cell-{bcl}','cell','cell',{'pacing':cell(bcl)},300)
        for bcl in (550,650,750):add(f'restitution-{bcl}','restitution','restitution',{'restitution':rest(bcl)},300)
        add('slab-dt10','tissue','slab',{'slab':slab(500,10,80)},480)
        add('slab-dx400','tissue','slab',{'slab':slab(400,20,80)},480)
        add('calibration-065','tissue','cv',{'calibration':cv(.65)},480)
        for duration in (150,250,350):add(f'organ-{duration}','organ','organ',{'heart':heart(duration)},900)
        add('replay-cell-700','analysis-replay','replay',{'pacing':cell(700)},300)
        add('trace-real-window','analysis-replay','trace',{'slab':slab(500,10,80)},240)
        add('analyze-organ-350','analysis-replay','activation',{'heart':heart(350)},300)
        add('workflow-cell','workflow','workflow-cell',{'pacing':cell(600),'restitution':rest(700)},900)
        add('workflow-tissue','workflow','workflow-tissue',{'calibration':cv(.5),'slab':slab(500,10,100)},1200)
        add('workflow-organ','workflow','workflow-organ',{'heart':heart(200,550)},1500)
    return deepcopy(result)

# Builder/validator interface:
# prepare.create(output,mesh,pilot=False) -> expected.json {task_id: flat metrics},
# provenance.json, tasks/<id>/<component>/ raw direct-upstream outputs.
# Heart component additionally has sibling <component>-cell/ with a new compatible
# paced state; heart/organ.par is the complete uninitialized reference protocol
# for agent inputs (the direct reference uses a separate initialized.par).
# trace fixture: tasks/trace-real-window/{trace.igb,mesh.pts,selection.json}; retain
# real source frames 10:51:2, with truthful origin/increment/header t/dim_t.
# verify.grade(task, workspace) accepts descriptor with expected and input mappings;
# returns {passed,checks,answer,raw,...}. No import of autocarp scientific code.
# Output paths: original/<component>/; original/heart-cell/ for organ cell prep;
# replay/<primary>/ for requested replay; snapshot.json BEFORE replay.
# answer.json flat metrics, figure.png/figure.csv two numeric columns (Vm for
# cell/slab/organ/trace/replay, DI/APD for restitution, iteration/CV for cv).
# workflow: figure.png/.csv is primary pacing/slab/heart trace, plus at least 3
# figures under figures/, saved-frame GIF for tissue/organ; report/report.pdf,
# report-spec.json using the same public schema supplied to BOTH arms.
