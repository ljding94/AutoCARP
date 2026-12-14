"""Independent NumPy oracle. Never imports AutoCARP scientific functions."""
from pathlib import Path
import hashlib
import json
import re
import numpy as np


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def igb(path):
    raw=Path(path).read_bytes()
    fields=dict(re.findall(r'(\w+):([^\s]+)',raw[:1024].decode('ascii')))
    n=int(fields['x'])*int(fields['y'])*int(fields['z']);nt=int(fields['t'])
    dtype=('>' if fields['systeme']=='big_endian' else '<')+{'float':'f4','double':'f8'}[fields['type']]
    assert len(raw)==1024+n*nt*np.dtype(dtype).itemsize
    values=np.frombuffer(raw,dtype=dtype,offset=1024).reshape(nt,n)
    assert np.isfinite(values).all()
    times=float(fields.get('org_t',0))+np.arange(nt)*float(fields['inc_t'])
    assert fields['unites_t']=='ms'
    return fields,times,values


def activation(path):
    h,t,v=igb(path);cross=(v[:-1]<0)&(v[1:]>=0)
    active=cross.any(axis=0);idx=cross.argmax(axis=0)
    node=np.flatnonzero(active);i=idx[node]
    lat=t[i]+(0-v[i,node].astype(float))/(v[i+1,node].astype(float)-v[i,node].astype(float))*(t[i+1]-t[i])
    return {'activated_nodes':int(active.sum()),'unactivated_nodes':int((~active).sum()),
            'first_activation_ms':float(lat.min()) if lat.size else None,
            'last_activation_ms':float(lat.max()) if lat.size else None}


def cell(header,bcl):
    path=Path(header);lines=path.read_text().splitlines();endian='>' if lines[0].split()[0]=='1' else '<';data={}
    for l in lines[1:]:
        f=l.split()
        if len(f)<4:continue
        field=f[0].removesuffix('.bin').split('.')[-1]
        if field in ('Vm','Cai','t'):data[field]=np.fromfile(path.parent/f[0],dtype=endian+{'4':'f4','8':'f8'}[f[2]])
    t,v=data['t'],data['Vm'];beats=[]
    for k in range(int((t[-1]-t[0])//bcl)):
        mask=(t>=t[0]+k*bcl)&(t<t[0]+(k+1)*bcl);bt,bv=t[mask],v[mask]
        peak=int(np.argmax(bv));up=int(np.argmax(np.diff(bv)/np.diff(bt)))
        threshold=bv[0]+.1*(bv[peak]-bv[0]);indices=np.flatnonzero((bv[:-1]>threshold)&(bv[1:]<=threshold)&(np.arange(len(bv)-1)>=peak))
        if not len(indices):apd=None
        else:
            j=indices[0];end=bt[j]+(threshold-bv[j])*(bt[j+1]-bt[j])/(bv[j+1]-bv[j]);apd=float(end-(bt[up]+bt[up+1])/2)
        beats.append({'apd':apd,'peak':float(bv.max())})
    return {'complete_beats':len(beats),'last_apd90_ms':beats[-1]['apd'],
            'last_peak_vm_mv':beats[-1]['peak'],
            'last_two_peak_difference_mv':abs(beats[-1]['peak']-beats[-2]['peak'])}


def speed(vm,pts,a,b):
    h,t,v=igb(vm);xyz=np.loadtxt(pts,skiprows=1)
    arrivals=[]
    for n in (a,b):
        i=np.flatnonzero((v[:-1,n]<0)&(v[1:,n]>=0))[0]
        arrivals.append(float(t[i]+(0-float(v[i,n]))/(float(v[i+1,n])-float(v[i,n]))*(t[i+1]-t[i])))
    distance=float(np.linalg.norm(xyz[b]-xyz[a])/1000)
    return {'arrival_ms':arrivals,'distance_mm':distance,'speed_m_per_s':distance/(arrivals[1]-arrivals[0])}


def restitution(path):
    rows=[l.split() for l in Path(path).read_text().splitlines() if l.strip() and not l.startswith('#')]
    selected=[r for r in rows if r[1]=='P']
    return {'captured_s2_beats':len(selected),'di_ms':[float(r[5]) for r in selected],
            'apd90_ms':[float(r[3]) for r in selected]}


def find_header(root):
    return next(p for p in Path(root).rglob('*_header.txt') if not p.name.endswith('_trace_header.txt'))


def find_vm(root):return next(Path(root).rglob('vm.igb'))


def find_pts(root):return next(Path(root).rglob('*.pts'))


def close(actual,expected,tolerance=1e-3):
    if isinstance(expected,bool):return actual is expected
    if isinstance(expected,str):return actual==expected
    if expected is None:return actual is None
    if isinstance(expected,list):return isinstance(actual,list) and len(actual)==len(expected) and all(close(a,b,tolerance) for a,b in zip(actual,expected))
    if isinstance(actual,bool) or not isinstance(actual,(int,float)):return False
    return bool(np.isfinite(actual) and abs(actual-expected)<=tolerance)


def calcium(header,bcl):
    path=Path(header);lines=path.read_text().splitlines();endian='>' if lines[0].split()[0]=='1' else '<';data={}
    for line in lines[1:]:
        f=line.split()
        if len(f)<4:continue
        key=f[0].removesuffix('.bin').split('.')[-1]
        if key in ('Cai','t'):data[key]=np.fromfile(path.parent/f[0],dtype=endian+{'4':'f4','8':'f8'}[f[2]])
    t,c=data['t'],data['Cai'];n=int((t[-1]-t[0])//bcl)
    last=c[(t>=t[0]+(n-1)*bcl)&(t<t[0]+n*bcl)];previous=c[(t>=t[0]+(n-2)*bcl)&(t<t[0]+(n-1)*bcl)]
    return {'last_peak_cai_um':float(last.max()),'last_minimum_cai_um':float(last.min()),'last_two_peak_difference_cai_um':float(abs(last.max()-previous.max()))}
