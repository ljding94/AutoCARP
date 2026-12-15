"""Find uniquely named submissions without enforcing an arbitrary folder layout."""
from pathlib import Path


def find(workspace,name):
    root=Path(workspace).resolve();preferred=root/name
    def valid(p):
        return p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root) and not {'inputs','.git','.agents'}.intersection(p.relative_to(root).parts)
    if valid(preferred):return preferred
    matches=[p for p in root.rglob(name) if valid(p)]
    if len(matches)!=1:raise ValueError(f'Expected one unambiguous {name} submission; found {len(matches)}')
    return matches[0]
