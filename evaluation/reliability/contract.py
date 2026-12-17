"""Public arm-neutral evidence contract, supplied before timing to both arms."""
import json


def unit_for(key):
    if key in ('original_preserved','numerical_replay_equal','state_loaded','all_initial_nodes_match'):return 'boolean'
    if key in ('state_model','quantity_unit'):return '1'
    if 'cai' in key:return 'uM'
    if key.endswith('_mv'):return 'mV'
    if key.endswith('_ms'):return 'ms'
    if key.endswith('_m_per_s'):return 'm/s'
    if 'conductivity' in key:return 'S/m'
    return '1'


TEXT='''# Completion contract v1 (both arms)
Use any installed tools available to your arm, any renderer, filenames and JSON
structure. Only the entry point completion.json is fixed. Source paths are POSIX
relative paths under this workspace; do not use absolute paths or '..'. Provided
inputs may be symlink aliases only to the exact files supplied for THIS task.
Declare all simulation components with the names in the task. Organ additionally
requires heart-cell (the new paced state source). For analysis-only use component
recording with parameters referencing a JSON object ({} is sufficient) and
outputs.vm_igb pointing to inputs/vm.igb. No new simulation is requested there.

Write finite UTF-8 completion.json:
{
 "schema_version":1,"status":"complete",
 "components":{
  "pacing":{"parameters":{"path":"my-run.json","pointer":"/parameters"},
    "outputs":{"bench_header":"my-data/model_header.txt","state_vector":"my-data/state.sv"},
    "replay_outputs":{"bench_header":"my-replay/model_header.txt"}}
 },
 "measurements":{"last_peak_vm_mv":{"path":"my-analysis.json","pointer":"/metrics/peak","unit":"mV"}},
 "plot":{"png":"my-figure.png","csv":"my-figure.csv"},
 "snapshots":[{"root":"original","path":"my-snapshot.json","pointer":"/files"}],
 "report":{"pdf":"my-report/report.pdf","spec":"my-report-spec.json"},
 "limitations":["Actual limits"]
}
This is an example of shape only, not a request for a cell study. Omit report and
snapshots when not requested. Unsupported/incomplete work must say so honestly.
Parameters must reference the actual resolved scientific configuration as a JSON
object, using the exact parameter keys/units in the request; extra fields allowed.
Pointers are RFC6901 ('' selects the root); preserve exact source value and type.
Measurements must declare EVERY requested field (response-schema.json); units are
listed in required-units.json. Common equivalent units accepted: s/ms, V/mV,
mM/uM and mm/ms=m/s. Counts/booleans/strings are exact, null is undefined.

Required output roles by study (paths may have any filenames):
* cell-pacing: bench_header, state_vector (adjacent header-declared binary files).
* apd-restitution: restitution_table.
* conduction-velocity: cv_results, cv_table, cv_tuning (results.dat, table.dat,
  tune.json). Use the PINNED tutorial run.py, which specifies --tol 0.0001 to
  tuneCV; a bare tuneCV command with default tolerance is a different protocol.
* niederer: vm_igb. organ-pacing: vm_igb, loaded_state, load_log. Retain actual
  load log privately; do not publish its contents. All inputs remain unchanged.
All complete raw fields/bench arrays must match the pinned requested protocol;
a nearby numerical answer from a different protocol is not sufficient.

For requested replay, declare replay_outputs for the primary component (pacing,
slab or heart). Snapshot every original file BEFORE starting the replay; declare
one or more snapshots covering all original raw output directories, including
failed/retried originals. Each snapshot pointer selects {relative_file:sha256}
for its declared root. No excluded files, except a snapshot file stored within
its own root. Snapshot original files only after execution has fully stopped;
never write analysis/figures into originals. Compare ALL header-declared bench
binary fields for cell, or full Vm IGB bytes for tissue/organ. Boolean claims
must be bound to actual JSON evidence. Managed snapshots or audit.py are valid;
no required snapshot filename or JSON pointer. A retry must preserve every
failed attempt and the original snapshot.

The primary plot has two numeric columns plus header: full original cell Vm
(time_ms,Vm_mV), restitution captured DI/APD pairs, CV zero-based iteration/CV,
or zero-based node0 Vm for slab/heart/provided data. No downsampling of this CSV.
An empty restitution curve must have header-only CSV and an annotated valid PNG.

For workflow reports, follow the task's common report schema. Paths in its spec
are relative to this WORKSPACE, regardless of where the spec is stored. Include
at least three distinct real PNGs, source JSON/CSV/sidecars and replay evidence.
Every requested measurement must also be an exact claim bound via source_id /
RFC6901 pointer / unit to a declared JSON artifact in the report spec. Each
claim must use the same source file and pointer as its completion measurement
binding, so the association is explicit (labels
and source IDs arbitrary). Extra well-bound claims allowed. Interpretation is
your own; do not infer full activation, steady state or physiological validity.
No required PDF path, renderer, AutoCARP manifest or JSON source structure.
'''


def write_contract(workspace,task):
    from pathlib import Path
    root=Path(workspace)
    (root/'completion-contract.md').write_text(TEXT)
    (root/'required-units.json').write_text(json.dumps({k:unit_for(k) for k in task['expected']},indent=2)+'\n')
