"""Describe the same immutable host paths used by CA-20 actor mounts."""

import hashlib
import json
import os
from pathlib import Path
import stat

HERE = Path(__file__).resolve().parent
BWRAP = Path("/usr/bin/bwrap")
SYSTEM = (
    # Spark ARM64. Bind the required tools and libraries individually.
    *(
        f"/usr/bin/{tool}"
        for tool in (
            "bash sh env python3 python3.12 cat head tail wc ls stat find grep sed awk "
            "sort uniq cut tr xargs printf dirname basename realpath readlink which "
            "mkdir cp mv rm touch chmod ln diff cmp sha256sum du df date sleep "
            "timeout uname id pwd tee tar gzip gunzip mktemp od file ps nproc"
        ).split()
    ),
    "/usr/lib/ld-linux-aarch64.so.1",
    "/usr/lib/aarch64-linux-gnu",
    "/usr/lib/python3.12",
    "/usr/share/fonts",
    "/usr/share/zoneinfo",
    "/usr/share/file",
    "/etc/ld.so.cache",
    "/etc/fonts",
    "/etc/passwd",
    "/etc/group",
    "/etc/localtime",
)
ALIASES = ("bin", "lib", "lib64", "sbin")


def runtime_paths(spec, arm):
    paths = [
        Path(p).resolve(strict=True)
        for p in spec["shared_runtime_paths"]
        if Path(p).name != "openCARP-src"
    ]
    if arm == "autocarp":
        # A venv interpreter can be a symlink to /usr/bin/python3. The
        # installation belongs to the venv, not the interpreter's parent.
        command = Path(spec["mcp_server"]["command"])
        if (
            not command.is_absolute()
            or not command.is_file()
            or command.parent.name != "bin"
        ):
            raise ValueError("Expected an absolute installed MCP executable")
        venv = command.parent.parent.resolve(strict=True)
        if command.parent.resolve(strict=True) != venv / "bin":
            raise ValueError("Unexpected MCP bin directory alias")
        if "isolation_root" in spec:
            runtime = (Path(spec["isolation_root"]) / "runtime").resolve(strict=True)
            if venv.parent != runtime or not (venv / "pyvenv.cfg").is_file():
                raise ValueError("MCP environment outside runtime")
            if command.resolve(strict=True) not in {
                Path(p).resolve(strict=True) for p in SYSTEM if Path(p).is_file()
            } and not command.resolve(strict=True).is_relative_to(venv):
                raise ValueError("Unapproved interpreter target")
        paths.append(venv)
    return paths


def workspace_files(path):
    if path.resolve(strict=True) != path or not path.is_dir():
        raise ValueError("Expected an unaliased workspace")
    files = {}
    tree(path, manifest=files)
    return files


def tree(path, *, manifest=None):
    # lstat every entry. Bind contents, names, link targets and modes. Do not
    # follow interior links out of the mounted trees into the host filesystem.
    entries = 0
    h = hashlib.sha256()

    def visit(p):
        nonlocal entries
        meta = p.lstat()
        if stat.S_ISLNK(meta.st_mode):
            identity = os.readlink(p)
        elif stat.S_ISREG(meta.st_mode):
            with p.open("rb") as stream:
                identity = hashlib.file_digest(stream, "sha256").hexdigest()
        elif stat.S_ISDIR(meta.st_mode):
            identity = None
        else:
            raise ValueError(f"Unsupported mount entry: {p}")
        if (
            p.stat(follow_symlinks=False).st_mtime_ns,
            p.lstat().st_ino,
            p.lstat().st_size,
        ) != (meta.st_mtime_ns, meta.st_ino, meta.st_size):
            raise ValueError(f"Mount changed while reading: {p}")
        if manifest is not None:
            entry = dict(mode=meta.st_mode)
            if stat.S_ISREG(meta.st_mode):
                entry.update(kind="file", size=meta.st_size, sha256=identity)
            elif stat.S_ISLNK(meta.st_mode):
                entry.update(kind="link", target=identity)
            else:
                entry.update(kind="directory")
            manifest[str(p.relative_to(path))] = entry
        h.update(
            json.dumps([str(p.relative_to(path)), meta.st_mode, identity]).encode()
            + b"\n"
        )
        entries += 1
        if identity is None:
            for child in sorted(p.iterdir()):
                visit(child)

    visit(path)
    return dict(entries=entries, sha256=h.hexdigest())


def measure(config):
    refs = Path(config["references"]).resolve(strict=True)
    roots = {Path(p).resolve(strict=True) for p in SYSTEM if Path(p).exists()}
    roots.update((BWRAP, HERE.parent / "ca09/linux_access.py"))
    for spec in config["specs"].values():
        roots.update(runtime_paths(spec, "autocarp"))
        roots.add(Path(spec["pi"]["binary"]).resolve(strict=True))
        roots.update(
            Path(p).resolve(strict=True) for p in spec["protected_copies"].values()
        )
    return dict(
        raw_references=tree(refs),
        mounts={str(p): tree(p) for p in sorted(roots)},
        aliases={
            n: os.readlink("/" + n) for n in ALIASES if Path("/" + n).is_symlink()
        },
        system={n: str(Path(n).resolve()) for n in SYSTEM if Path(n).exists()},
    )
