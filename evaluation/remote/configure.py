"""Configure a project-local Spark runtime after the pinned dependencies exist."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess


def configure(base, endpoint):
    base = Path(base).resolve()
    runtime = base/'runtime'
    prefix = runtime/'opencarp-image/root/usr/local/lib/opencarp'
    compat = prefix/'lib/compat';compat.mkdir(exist_ok=True)
    libraries = f'{prefix}/lib/petsc/lib:{compat}'
    # Resolve the one system library missing on the tested Spark image.
    source = runtime/'opencarp-image/root/usr/lib/aarch64-linux-gnu/libgfortran.so.5'
    link = compat/source.name
    if not link.exists():link.symlink_to(source.resolve(strict=True))
    env = {**os.environ,'LD_LIBRARY_PATH':libraries}
    raw = subprocess.check_output([prefix/'bin/openCARP','-buildinfo'],env=env,text=True)
    if not re.search(r'GIT hash:\s+ffce19513ca90235192fff261160f53167921877',raw):
        raise ValueError('Simulator build differs from pinned v20.0')
    pins = json.loads((base/'repo/src/autocarp/resources/study-sources.json').read_text())
    for name,sha in pins.items():
        if hashlib.sha256((prefix/'share/examples'/name).read_bytes()).hexdigest()!=sha:
            raise ValueError('Tutorial source mismatch: '+name)
    settings = runtime/'settings.yaml'
    settings.write_text(f'''CARP_EXE_DIR:
    CPU: {prefix}/bin
MESHTOOL_DIR: {prefix}/bin
MESHALYZER_DIR: {prefix}/meshalyzer
LIMPETGUI_DIR: {prefix}/limpetgui
MESH_DIR: {prefix}/meshes
OPENCARP_SRC: {runtime}/openCARP-src
MPIEXEC: {prefix}/lib/petsc/bin/mpiexec
SILENT: No
VISUALIZE: No
FLAVOR: petsc
DIRECT_SOLVER: MUMPS
PURK_SOLVER: GMRES
PLATFORM: desktop
BUILD: CPU
MAX_NP: 2
''')
    node = runtime/'node-v24.24.0-linux-arm64'
    bins = [str(node/'bin'),str(runtime/'pi/node_modules/.bin'),str(prefix/'lib/petsc/bin'),str(runtime/'bootstrap/bin')]
    simulation = {'AUTOCARP_OPENCARP_ROOT':str(prefix),
        'AUTOCARP_CARPUTILS_PYTHON':str(runtime/'carputils-python/bin/python'),
        'AUTOCARP_CARPUTILS_SETTINGS':str(settings),'CARPUTILS_SETTINGS':str(settings),
        'LD_LIBRARY_PATH':libraries,'OMP_NUM_THREADS':'2','OPENBLAS_NUM_THREADS':'1',
        'MKL_NUM_THREADS':'1','NUMEXPR_NUM_THREADS':'1'}
    model = {'providers':{'ergo-local':{'baseUrl':endpoint,'api':'openai-responses','apiKey':'unused',
        'models':[{'id':'ergo','name':'Ergo local','contextWindow':1048576,'maxTokens':8192,'reasoning':True,'input':['text']}]}}}
    (runtime/'models.json').write_text(json.dumps(model,indent=2)+'\n')
    common = [prefix,runtime/'carputils-python',runtime/'python',node,runtime/'pi',runtime/'bootstrap',settings,
              source.resolve(),runtime/'openCARP-src']
    spec = {'pi':{'binary':str(runtime/'pi/node_modules/.bin/pi'),'models':str(runtime/'models.json')},
        'opencode':{'binary':'opencode','base_url':endpoint},'skill_source':str(base/'repo/.agents'),
        'isolation_root':str(base),'shared_runtime_paths':[str(p) for p in common],
        'host_bin_dirs':bins,'mcp_server':{'command':str(runtime/'plugin/bin/autocarp-mcp'),'args':[],'env':simulation}}
    (runtime/'spec.json').write_text(json.dumps(spec,indent=2)+'\n')
    exports={**simulation,'UV_CACHE_DIR':str(runtime/'uv-cache'),'UV_PYTHON_INSTALL_DIR':str(runtime/'python')}
    text='\n'.join('export '+key+'='+shlex.quote(value) for key,value in exports.items())+'\n'
    text+='export PATH='+shlex.quote(':'.join([*bins,str(prefix/'bin'),str(runtime/'carputils-python/bin')]))+':"$PATH"\n'
    (runtime/'env.sh').write_text(text)
    print(runtime/'spec.json')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('base');p.add_argument('--endpoint',required=True)
    a=p.parse_args();configure(a.base,a.endpoint)
