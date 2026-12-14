"""Canonical output plots. Run with the configured simulator Python."""
import argparse
import csv
import json
from pathlib import Path

from autocarp.science import bench_trace, igb_trace, fingerprint


def plot_trace(path, output_prefix, node=0, quantity='Vm'):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    path, prefix = Path(path), Path(output_prefix)
    trace = igb_trace(path,node) if path.suffix=='.igb' else bench_trace(path,quantity)
    for suffix in ('.png','.pdf','.csv','.json'):
        if prefix.with_suffix(suffix).exists():raise ValueError('Plot output already exists; choose a fresh prefix')
    prefix.parent.mkdir(parents=True,exist_ok=True)
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'pdf.fonttype':42})
    fig,ax=plt.subplots(figsize=(7,3.7),layout='constrained')
    ax.plot(trace['time_ms'],trace['values'],color='#267d74',linewidth=1.3)
    ax.set(xlabel='Time (ms)',ylabel=f"{quantity} ({trace['quantity_unit']})",title=f'{quantity} from recorded simulation outputs')
    ax.spines[['top','right']].set_visible(False)
    fig.savefig(prefix.with_suffix('.png'),dpi=180)
    fig.savefig(prefix.with_suffix('.pdf'))
    plt.close(fig)
    with prefix.with_suffix('.csv').open('w') as f:
        writer=csv.writer(f);writer.writerow(['time_ms',f"{quantity}_{trace['quantity_unit']}"]);writer.writerows(zip(trace['time_ms'],trace['values']))
    result={'source':trace['source'],'time_start_ms':trace['time_ms'][0],
            'time_end_ms':trace['time_ms'][-1], 'quantity_unit':trace['quantity_unit'],
            'node':node if path.suffix=='.igb' else None,
            'artifacts':{suffix:fingerprint(prefix.with_suffix('.'+suffix)) for suffix in ('png','pdf','csv')}}
    prefix.with_suffix('.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('path');p.add_argument('output_prefix');p.add_argument('--node',type=int,default=0);p.add_argument('--quantity',default='Vm')
    a=p.parse_args();print(json.dumps(plot_trace(a.path,a.output_prefix,a.node,a.quantity)))
