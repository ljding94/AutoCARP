"""An inspectable reference-demonstration PDF, separate from agent efficacy."""
import argparse
import json
from pathlib import Path


def build(stage):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Image,PageBreak
    stage=Path(stage)
    rows=json.loads((stage/'reference-reproduction.json').read_text())
    if not all(r['matches'] for r in rows):raise ValueError('Reference reproduction did not match')
    values={r['task']:r['reference'] for r in rows}
    provenance=json.loads((stage/'scientific-provenance.json').read_text())
    styles=getSampleStyleSheet();styles['BodyText'].fontSize=10;styles['BodyText'].leading=14
    story=[]
    def text(value,style='BodyText'):
        story.append(Paragraph(value,styles[style]));story.append(Spacer(1,3*mm))
    text('AutoCARP scientific coverage','Title')
    text('Reference demonstrations and evaluation status','Heading2')
    text('These figures show real cell, tissue and prepared ventricular simulations. They are independently generated reference demonstrations, not evidence of an agent performance improvement.')
    text('What has been reproduced','Heading2')
    cell=values['cell-measure'];calcium=values['cell-calcium'];cv=values['tissue-tune'];organ=values['organ-activation']
    text(f"Cell pacing: tenTusscherPanfilov, BCL 500 ms, 2000 ms recording. Last complete-beat APD90 {cell['last_apd90_ms']:.3f} ms; peak Vm {cell['last_peak_vm_mv']:.3f} mV; peak Cai {calcium['last_peak_cai_um']:.6f} µM.")
    text(f"Restitution: {values['cell-restitution']['captured_s2_beats']} captured premature responses, plotted against preceding DI(n−1). Cable calibration: achieved CV {cv['speed_m_per_s']:.4f} m/s for a 0.55 m/s target, gi {cv['intracellular_conductivity_S_per_m']:.5f} and ge {cv['extracellular_conductivity_S_per_m']:.5f} S/m.")
    text(f"3D tissue: Niederer slab, dx 500 µm, dt 20 µs, 60 ms. Prepared ventricles: {values['organ-geometry']['nodes']:,} nodes, DrouhardRoberge, isotropic conductivities and a 30 ms window. First-threshold interpolation identifies {organ['activated_nodes']:,} activated and {organ['unactivated_nodes']:,} unactivated nodes.")
    text('Direct upstream preparation reproduced all 13 task reference measurements exactly on the recorded environment. See reference-reproduction.json, reference-software.json and scientific-provenance.json. Numerical definitions and sampled clocks matter; reference reproduction does not establish biological or clinical accuracy.')
    text('Agent comparison pending','Heading2')
    text('The first planned 156-attempt native-agent comparison was interrupted after 19 attempt records by local Ergo connectivity failures and long execution gaps. The archive retains every record. No comparative efficacy estimate is reported. A fresh complete cohort and review are required; new scope/error controls have not run.')
    captions={
      'cell':('Cell voltage and calcium','Four recorded pacing cycles. APD90 uses the maximum-dV/dt midpoint and a linearly interpolated 90% repolarization crossing with the beat-start baseline. Peak differences do not establish convergence of the full ionic state.'),
      'restitution':('Captured restitution responses','BCL 600 ms, five prebeats, three conditioning beats, coupling intervals 600–400 ms in 50 ms steps. Only captured P rows enter the curve. APD(n) is paired with preceding DI(n−1), not the following interval. This short pre-pacing is not a steady-state claim.'),
      'cable':('Cable propagation','Activation is estimated from first upward 0 mV crossings in recorded Vm. Coordinates are converted from µm to mm. Point-to-point speed depends on direction, geometry and temporal sampling; it is not a universal tissue material constant.'),
      'slab':('3D Niederer slab','A pinned upstream numerical example at one discretization. The figure uses simulator activation-time output; the agent task separately specifies interpolation from recorded Vm frames. This is not a spatial or temporal convergence study.'),
      'organ':('Partial activation in prepared ventricles','Coarse biventricular anatomy, placeholder fiber vectors, isotropic conductivities, DrouhardRoberge and a 30 ms window. Gray anatomy includes tissue not activated during the window. This demonstrates execution on prepared anatomy, not physiological validation.'),
    }
    for name,(title,caption) in captions.items():
        story.append(PageBreak());text(title,'Title')
        story.append(Image(str(stage/(name+'.png')),width=174*mm,height=106.33*mm))
        text(caption)
        text('Evaluator-generated from actual reference outputs. Source hashes, units, protocols and compact plotted samples accompany this report.')
        if name=='organ':text(provenance['organ']['anatomy_attribution'])
    def footer(canvas,doc):
        canvas.setFont('Helvetica',8);canvas.drawString(18*mm,10*mm,'Reference demonstrations · agent efficacy pending')
        canvas.drawRightString(192*mm,10*mm,str(doc.page))
    SimpleDocTemplate(str(stage/'reference-report.pdf'),pagesize=A4,leftMargin=18*mm,rightMargin=18*mm,
        topMargin=16*mm,bottomMargin=16*mm,title='AutoCARP reference demonstrations; agent efficacy pending').build(story,onFirstPage=footer,onLaterPages=footer)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('stage');a=p.parse_args();build(a.stage)
