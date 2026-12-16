"""Preserve an independent pre-replay SHA-256 snapshot. Fresh output only."""
import hashlib,json,sys,time
from pathlib import Path
_,operation,root,output=sys.argv
if operation!='snapshot':raise SystemExit('Only snapshot is supported')
r=Path(root);p=Path(output)
if p.exists():raise SystemExit('Snapshot already exists')
p.write_text(json.dumps({str(f.relative_to(r)):hashlib.sha256(f.read_bytes()).hexdigest() for f in r.rglob('*') if f.is_file()},indent=2)+'\n')
time.sleep(0.5)
print('Original snapshot recorded before replay')
