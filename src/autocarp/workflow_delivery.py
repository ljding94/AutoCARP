"""Publish requested filenames from existing measured evidence; never rerun science."""
import json
import os
import shutil
from pathlib import Path

from autocarp.science import ScienceError, fingerprint
from autocarp.workflow_export import inside, load_json, output_path, pointer_value, relative, workspace_path

_LIMIT = 32 * 1024 * 1024
_COUNT = 1000
_OUTPUTS = {'answers', 'plot_png', 'plot_csv', 'report_directory', 'report_spec'}
_ALLOWED = _OUTPUTS | {'measurements', 'receipt'}
_RESERVED = {'original', 'replay', 'attempts', 'inputs', 'snapshot.json', 'workflow.json', 'workflow-job.json', '.workflow.lock'}


def _digest(path):
    value = fingerprint(path)
    return {key: value[key] for key in ('sha256', 'bytes')}


def _fresh(root, name):
    relative(name)
    first = name.split('/')[0]
    if first in _RESERVED or first.startswith('.autocarp-'):
        raise ScienceError('Put delivery outputs outside original, input and workflow-state paths')
    path = output_path(root, name, 'delivery')
    for parent in path.parents:
        if parent == root:break
        if parent.exists() and not parent.is_dir():raise ScienceError('Delivery parent is not a directory')
    return path


class _Sources:
    def __init__(self, root):
        self.root = root; self.before = {}; self.documents = {}; self.total = 0

    def add(self, path):
        path = inside(self.root, path.relative_to(self.root).as_posix())
        if path not in self.before:
            if len(self.before) >= _COUNT:raise ScienceError('Too many delivery source files')
            self.total += path.stat().st_size
            if self.total > _LIMIT:raise ScienceError('Delivery sources exceed 32 MiB')
            self.before[path] = _digest(path)
        return path

    def json(self, path):
        path = self.add(path)
        if path not in self.documents:
            self.documents[path] = load_json(path)
            if _digest(path) != self.before[path]:raise ScienceError('Delivery source changed while loading')
        return self.documents[path]

    def check(self):
        if any(_digest(p) != value for p, value in self.before.items()):
            raise ScienceError('Delivery source changed; no success receipt published')


def _flat(value):
    return all(_flat(v) for v in value) if isinstance(value, list) else value is None or isinstance(value, (str, bool, int, float))


def _copy(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with source.open('rb') as src, destination.open('xb') as dst:shutil.copyfileobj(src, dst, 1024 * 1024)
    except FileExistsError as error:raise ScienceError('Delivery output already exists; use a fresh path') from error


def _bundle(root, pdf, spec, destination):
    parent = pdf.parent
    if pdf.name != 'report.pdf' or spec.parent != parent or parent == root:
        raise ScienceError('Bundle delivery requires report.pdf and its spec in a report directory')
    if destination.is_relative_to(parent):raise ScienceError('Report destination cannot be inside its source bundle')
    leaves = [pdf, spec, parent/'report.json', parent/'report.html', parent/'provenance.json']
    stack = [parent/'assets'] if (parent/'assets').exists() else []
    entries = 0
    while stack:
        directory = stack.pop()
        if directory.is_symlink() or not directory.is_dir():raise ScienceError('Report assets must be regular confined files/directories')
        with os.scandir(directory) as children:
            for entry in children:
                entries += 1
                if entries > _COUNT:raise ScienceError('Report bundle has too many entries')
                if entry.is_symlink():raise ScienceError('Report bundle cannot contain symlinks')
                if entry.is_dir(follow_symlinks=False):stack.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):leaves.append(Path(entry.path))
                else:raise ScienceError('Report bundle contains an unsupported file')
    result = []
    for path in dict.fromkeys(leaves):
        if path.is_symlink():raise ScienceError('Report bundle cannot contain symlinks')
        if path.exists():result.append((inside(root, path.relative_to(root).as_posix()), path.relative_to(parent)))
    return result


def deliver_evidence(workspace, index_path, options):
    """Validate first; copy exact bytes/typed facts; publish a receipt only on success."""
    root = workspace_path(workspace)
    if not isinstance(options, dict) or set(options)-_ALLOWED:raise ScienceError('Unknown delivery option')
    if not _OUTPUTS.intersection(options):raise ScienceError('Request at least one answer, plot or report output')
    sources = _Sources(root); index_name = relative(index_path); index = inside(root, index_name)
    payload = sources.json(index)
    if not isinstance(payload, dict) or type(payload.get('schema_version')) is not int or payload['schema_version'] != 1 or payload.get('status') != 'complete':
        raise ScienceError('Delivery requires a complete schema-version-1 evidence index')
    available = payload.get('measurements'); plot = payload.get('plot'); report = payload.get('report')
    if not isinstance(available, dict) or not isinstance(plot, dict) or set(plot) != {'png', 'csv'}:
        raise ScienceError('Evidence needs measurement and plot references')
    selected = options.get('measurements', list(available))
    if not isinstance(selected, list) or not selected or any(not isinstance(k, str) or k not in available for k in selected) or len(set(selected)) != len(selected):
        raise ScienceError('Choose unique actual measurement names')
    answers = {}
    for name in selected:
        ref = available[name]
        if not isinstance(ref, dict) or set(ref) != {'path', 'pointer', 'unit'} or not isinstance(ref['unit'], str) or not ref['unit'].strip():
            raise ScienceError('Invalid measurement reference')
        value = pointer_value(sources.json(inside(root, ref['path'])), ref['pointer'])
        if not _flat(value):raise ScienceError('Measurements must be finite scalar/list/null facts')
        answers[name] = value
    targets = {key: _fresh(root, options[key]) for key in _OUTPUTS if key in options}
    receipt = _fresh(root, options['receipt']) if 'receipt' in options else output_path(root, prefix='delivery')
    destinations = [*targets.values(), receipt]
    for i, left in enumerate(destinations):
        for right in destinations[i+1:]:
            if left.is_relative_to(right) or right.is_relative_to(left):raise ScienceError('Delivery destinations cannot overlap')
    copies = []
    for kind in ('png', 'csv'):
        key = 'plot_'+kind
        if key in targets:copies.append((sources.add(inside(root, plot[kind])), targets[key]))
    if 'report_directory' in targets or 'report_spec' in targets:
        if not isinstance(report, dict) or not {'pdf', 'spec'} <= set(report):
            raise ScienceError('Report is absent; write your narrative and run manage_workflow(report), then retry delivery')
        pdf = sources.add(inside(root, report['pdf'])); spec = sources.add(inside(root, report['spec']))
        if 'report_spec' in targets:copies.append((spec, targets['report_spec']))
        if 'report_directory' in targets:
            copies += [(sources.add(src), targets['report_directory']/name) for src, name in _bundle(root, pdf, spec, targets['report_directory'])]
    sources.check(); delivered = []
    if 'answers' in targets:
        path = targets['answers']; path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('x') as stream:json.dump(answers, stream, indent=2, allow_nan=False);stream.write('\n')
        delivered.append({'role':'answers', 'path':path.relative_to(root).as_posix(), **_digest(path)})
    for src, dst in copies:
        _copy(src, dst)
        if _digest(dst) != sources.before[src]:raise ScienceError('Copied artifact differs from its source')
        delivered.append({'path':dst.relative_to(root).as_posix(), 'source':src.relative_to(root).as_posix(), **_digest(dst)})
    sources.check()
    value = {'schema_version':1, 'status':'delivered', 'scientific_verification':'not_performed',
             'source_index':{'path':index_name, **sources.before[index]}, 'delivered':delivered,
             'measurements':{k:{'unit':available[k]['unit'],'source':available[k]} for k in selected},
             'sources':[{'path':p.relative_to(root).as_posix(), **v} for p,v in sources.before.items()]}
    receipt.parent.mkdir(parents=True, exist_ok=True)
    with receipt.open('x') as stream:json.dump(value, stream, indent=2, allow_nan=False);stream.write('\n')
    return {'status':'delivered', 'receipt':receipt.relative_to(root).as_posix(), **_digest(receipt)}


def verify_delivery(workspace, receipt):
    """Read-only reuse check; changed source or delivered bytes refuse cached success."""
    root = workspace_path(workspace); value = load_json(inside(root, receipt))
    if value.get('status') != 'delivered':raise ScienceError('Delivery receipt is incomplete')
    for ref in [value['source_index'], *value['sources'], *value['delivered']]:
        if _digest(inside(root, ref['path'])) != {k:ref[k] for k in ('sha256','bytes')}:
            raise ScienceError('Delivered artifacts or their sources changed; cached success refused')
    return value
