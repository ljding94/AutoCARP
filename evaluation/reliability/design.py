"""CA-18 prospective tasks. Parameters fixed before any CA-18 agent outcomes."""
from copy import deepcopy
from evaluation.expanded.design import cell, rest, slab, cv, heart


def organ(duration, bcl=525):
    spec=heart(duration,bcl)
    spec['cell']['parameters']['duration_ms']=4*bcl
    return spec


def designs(pilot=False):
    result=[]
    def add(tid,family,kind,components,seconds):
        result.append(dict(id=tid,family=family,kind=kind,components=components,seconds=seconds))
    if pilot:
        add('pilot-cell','cell','cell',{'pacing':cell(485)},360)
        add('pilot-rest','restitution','restitution',{'restitution':rest(585)},360)
        add('pilot-tissue','tissue','cv',{'calibration':cv(.56,225)},600)
        add('pilot-organ','organ','organ',{'heart':organ(125,485)},900)
        add('pilot-window','analysis-replay','trace',{'slab':slab(500,15,75)},300)
        add('pilot-report','workflow','workflow-cell',{'pacing':cell(585),'restitution':rest(685)},1200)
    else:
        for bcl in (475,575,675):add(f'cell-{bcl}','cell','cell',{'pacing':cell(bcl)},360)
        for bcl in (575,675,775):add(f'restitution-{bcl}','restitution','restitution',{'restitution':rest(bcl)},360)
        add('slab-dx450','tissue','slab',{'slab':slab(450,12,90)},600)
        add('slab-dx550','tissue','slab',{'slab':slab(550,18,90)},600)
        add('calibration-057','tissue','cv',{'calibration':cv(.57,225)},600)
        for duration in (175,275,375):add(f'organ-{duration}','organ','organ',{'heart':organ(duration)},900)
        add('replay-cell-725','analysis-replay','replay',{'pacing':cell(725)},600)
        add('trace-real-window','analysis-replay','trace',{'slab':slab(450,12,90)},300)
        add('analyze-organ-375','analysis-replay','activation',{'heart':organ(375)},360)
        add('workflow-cell','workflow','workflow-cell',{'pacing':cell(625),'restitution':rest(725)},1200)
        add('workflow-tissue','workflow','workflow-tissue',{'calibration':cv(.53,225),'slab':slab(450,12,95)},1500)
        add('workflow-organ','workflow','workflow-organ',{'heart':organ(225)},1800)
    return deepcopy(result)
