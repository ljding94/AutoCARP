"""Project-scoped macOS isolation for honest local native-agent comparisons."""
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


def wrap(command,project_root,case_dir,inputs,plugin_runtime=None):
    if sys.platform!='darwin' or not Path('/usr/bin/sandbox-exec').exists():
        raise RuntimeError('Scored local comparison currently requires tested macOS project isolation; add an equivalent platform adapter first')
    policy=profile(project_root,case_dir,inputs,plugin_runtime)
    path=Path(case_dir)/'access.sb';path.write_text(policy)
    # Assert access to the workspace and denial of the real grader and project README.
    for target,expected in ((Path(case_dir)/'workspace/task.md',True),
                            (Path(project_root)/'README.md',False), (Path(__file__).resolve(),False)):
        probe=subprocess.run(['/usr/bin/sandbox-exec','-f',str(path),'/bin/cat',str(target)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        if (probe.returncode==0)!=expected:raise RuntimeError(f'Project isolation self-test failed for {target}')
    return ['/usr/bin/sandbox-exec','-f',str(path),*command]


def uses_plugin(calls):
    for call in calls:
        name=call.get('name','')
        if name.startswith(('mcp__autocarp__','autocarp_')):return True
        if name!='bash':continue
        command=str((call.get('args') or {}).get('command',''))
        if re.search(r'(?:^|[;&|\n])\s*(?:env\s+)?(?:[A-Za-z_][A-Za-z_0-9]*=\S+\s+)*(?:[\w/.-]*/)?autocarp(?:-mcp)?(?=\s|$)',command):return True
        if re.search(r'\b(?:from|import)\s+autocarp\b|-m\s+autocarp\b',command):return True
    return False
