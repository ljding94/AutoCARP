"""Project-scoped isolation for native-agent comparisons on macOS and Linux."""
import json
import re
from pathlib import Path
import subprocess
import sys


def profile(project_root,case_dir,inputs,plugin_runtime=None):
    root=Path(project_root).resolve();case=Path(case_dir).resolve()
    read=[case,*[Path(p).resolve() for p in inputs]]
    if plugin_runtime:read.append(Path(plugin_runtime).resolve())
    exclusions=' '.join(f'(require-not (subpath {json.dumps(str(p))}))' for p in read)
    readonly='\n'.join(f'(deny file-write* (subpath {json.dumps(str(Path(p).resolve()))}))' for p in inputs)
    return f'''(version 1)
(allow default)
(deny file-read-data (require-all (subpath {json.dumps(str(root))}) {exclusions}))
(deny file-write* (require-all (subpath {json.dumps(str(root))}) (require-not (subpath {json.dumps(str(case))}))))
{readonly}
'''


def wrap(command,project_root,case_dir,inputs,plugin_runtime=None,shared_runtime_paths=()):
    if sys.platform=='linux':
        return linux_wrap(command,project_root,case_dir,inputs,plugin_runtime,shared_runtime_paths)
    if sys.platform!='darwin' or not Path('/usr/bin/sandbox-exec').exists():
        raise RuntimeError('Comparison requires macOS sandbox-exec or Linux Landlock; unrestricted execution is refused')
    policy=profile(project_root,case_dir,[*inputs,*shared_runtime_paths],plugin_runtime)
    path=Path(case_dir)/'access.sb';path.write_text(policy)
    # Assert access to the workspace and denial of the real grader and project README.
    for target,expected in ((Path(case_dir)/'workspace/task.md',True),
                            (Path(project_root)/'README.md',False), (Path(__file__).resolve(),False)):
        probe=subprocess.run(['/usr/bin/sandbox-exec','-f',str(path),'/bin/cat',str(target)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        if (probe.returncode==0)!=expected:raise RuntimeError(f'Project isolation self-test failed for {target}')
    return ['/usr/bin/sandbox-exec','-f',str(path),*command]


def linux_wrap(command,project_root,case_dir,inputs,plugin_runtime=None,shared_runtime_paths=()):
    root=Path(project_root).resolve();case=Path(case_dir).resolve()
    if not case.is_relative_to(root):raise ValueError('Linux cases must be inside the isolation root')
    read=[case,*[Path(p).resolve() for p in inputs],*[Path(p).resolve() for p in shared_runtime_paths]]
    if plugin_runtime:read.append(Path(plugin_runtime).resolve())
    if any(root==p or p in root.parents for p in read):raise ValueError('A read grant would expose the grader')
    temporary=case/'tmp';temporary.mkdir(exist_ok=True)
    policy={'project':str(root),'read':[str(p) for p in read],'write':[str(case)]}
    path=case/'access.json';path.write_text(json.dumps(policy,indent=2)+'\n')
    launcher=[sys.executable,str(Path(__file__).with_name('linux_access.py')),str(path)]
    probes=[(case/'workspace/task.md',True),(root/'README.md',False),(Path(__file__).resolve(),False)]
    for target,expected in probes:
        probe=subprocess.run([*launcher,'/bin/cat',str(target)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        if (probe.returncode==0)!=expected:raise RuntimeError(f'Linux isolation self-test failed for {target}: {probe.stderr.decode(errors="replace")}')
    return [*launcher,*command]


def uses_plugin(calls):
    for call in calls:
        name=call.get('name','')
        if name.startswith(('mcp__autocarp__','autocarp_')):return True
        if name!='bash':continue
        command=str((call.get('args') or {}).get('command',''))
        if re.search(r'(?:^|[;&|\n])\s*(?:env\s+)?(?:[A-Za-z_][A-Za-z_0-9]*=\S+\s+)*(?:[\w/.-]*/)?autocarp(?:-mcp)?(?=\s|$)',command):return True
        if re.search(r'\b(?:from|import)\s+autocarp\b|-m\s+autocarp\b',command):return True
    return False
