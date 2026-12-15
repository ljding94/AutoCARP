"""Check the actual configured runtime grants without consuming model tokens."""
import argparse
import json
import os
from pathlib import Path
import subprocess
from evaluation.ca09.access import wrap

SCRIPT = '''import json,os,subprocess,sys
from pathlib import Path
source,grader,plugin,pi,expected= sys.argv[1:]
assert int(Path(source).open().readline())>0
try:
 fd=os.open(source,os.O_WRONLY)
except PermissionError:pass
else:
 os.close(fd);raise AssertionError("Input was writable")
try:Path(grader).read_bytes()
except PermissionError:pass
else:raise AssertionError("Grader was readable")
try:Path(plugin).read_bytes();visible=True
except PermissionError:visible=False
assert visible==(expected=="True"),"Wrong plugin visibility"
Path("probe-output.json").write_text(json.dumps({"plugin_visible":visible,"input_readonly":True,"grader_hidden":True}))
p=subprocess.run([pi,"--version"],capture_output=True,text=True)
assert p.returncode==0,p.stderr
print(p.stdout.strip())
'''


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--spec',required=True);p.add_argument('--output',required=True)
    a=p.parse_args();spec=json.loads(Path(a.spec).read_text());root=Path(a.output).resolve();root.mkdir(parents=True,exist_ok=False)
    base=Path(spec['isolation_root']);source=base/'data/local/heart/heart.pts'
    results=[]
    for treatment in (False,True):
        case=root/('autocarp' if treatment else 'native');workspace=case/'workspace';workspace.mkdir(parents=True)
        (workspace/'task.md').write_text('Unscored filesystem probe; no model calls.')
        plugin=Path(spec['mcp_server']['command']).parent.parent
        command=wrap([spec['mcp_server']['env']['AUTOCARP_CARPUTILS_PYTHON'],'-c',SCRIPT,str(source),
            str(base/'repo/evaluation/ca09/suite.py'),str(plugin/'bin/autocarp'),spec['pi']['binary'],str(treatment)],
            base,case,[source],plugin if treatment else None,spec['shared_runtime_paths'])
        env={**os.environ,**spec['mcp_server']['env'],'PATH':':'.join(spec['host_bin_dirs'])+':'+os.environ['PATH']}
        probe=subprocess.run(command,cwd=workspace,env=env,capture_output=True,text=True)
        (case/'stderr.log').write_text(probe.stderr)
        result={'arm':case.name,'passed':probe.returncode==0,'exit_code':probe.returncode,'pi_version':probe.stdout.strip()}
        if probe.returncode:raise RuntimeError(str(result)+' '+probe.stderr)
        result.update(json.loads((workspace/'probe-output.json').read_text()));results.append(result)
    (root/'results.json').write_text(json.dumps(results,indent=2)+'\n');print(json.dumps(results))


if __name__=='__main__':main()
