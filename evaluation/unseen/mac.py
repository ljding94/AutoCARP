"""Fail-closed macOS boundary for the CA-20 launcher."""

import contextlib
import ctypes
import http.server
import json
import os
import secrets
import shutil
import subprocess
import threading
from pathlib import Path
from urllib.parse import urlsplit

from evaluation.unseen.probes import verify

SYSTEM = [
    "/bin",
    "/usr/lib",
    "/System/Library",
    "/usr/share/zoneinfo",
    "/private/etc/localtime",
    "/private/etc/hosts",
    "/private/etc/protocols",
    "/dev/null",
    "/dev/random",
    "/dev/urandom",
    "/dev/zero",
]
TOOLS = "env dirname basename awk cat sed grep head tail cut sort uniq wc tr mkdir mv cp ls rm chmod stat pwd tee find xargs printf date sleep touch uname id shasum mktemp readlink realpath file diff cmp which tar gzip od ln".split()


def paths(spec, arm):
    items = [Path(x).resolve(strict=True) for x in spec["shared_runtime_paths"]]
    if arm == "autocarp":
        cmd = Path(spec["mcp_server"]["command"])
        items.extend(
            [
                cmd.parent.parent.resolve(strict=True),
                cmd.resolve(strict=True).parent.parent,
            ]
        )
    return items


def policy(paths, writes, port):
    def rule(path):
        p = Path(path)
        return (
            "("
            + ("subpath" if p.is_dir() else "literal")
            + " "
            + json.dumps(str(p))
            + ")"
        )

    system = [*SYSTEM, *["/usr/bin/" + t for t in TOOLS]]
    read = " ".join(map(rule, [*system, *paths, *writes]))
    write = " ".join(map(rule, writes))
    return f"""(version 1)
 (deny default)
 (allow process-fork sysctl-read)
 (allow process-exec {read})
 (allow file-read-metadata)
 (allow file-read-data (literal "/opt/homebrew/bin/node") (literal "/opt/homebrew/opt/python@3.14"))
 (allow file-read* (literal "/") {read})
 (allow file-write* (literal "/dev/null") {write})
 (allow network-outbound (remote tcp "localhost:{int(port)}"))
 """


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sandbox_receipt(process, targets):
    check = ctypes.CDLL("/usr/lib/libsandbox.dylib").sandbox_check
    check.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
    pid = process.pid
    require(check(pid, None, 0) == 1, "actor not sandboxed")
    decisions = [
        check(pid, b"file-read-data", 1, os.fsencode(p)) for _, p, _ in targets
    ]
    require(
        decisions == [int(not ok) for _, _, ok in targets],
        "live sandbox decision mismatch",
    )
    require(process.is_running(), "process identity changed")
    return dict(pid=pid, birth=process.create_time(), decisions=decisions)


def observe(server, peer):
    import psutil

    port = peer.getpeername()[1]
    for p in psutil.process_iter(["pid", "name"]):
        if p.info["name"] != "node":
            continue
        try:
            if (
                p.ppid() != os.getpid()
                or Path(p.exe()) != Path("/opt/homebrew/bin/node").resolve()
                or p.cmdline()[0] != "pi"
            ):
                continue
            if Path(p.cwd()) != server.case / "workspace":
                continue
            if not any(
                c.laddr.port == port and c.raddr and c.raddr.port == server.server_port
                for c in p.net_connections(kind="tcp")
            ):
                continue
            return dict(
                kind="pi",
                peer_port=port,
                relay_port=server.server_port,
                policy=server.policy,
                **sandbox_receipt(p, server.targets),
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    raise RuntimeError("Unverified Pi relay peer")


def cleanup(case):
    import psutil

    def scan():
        found = []
        for p in psutil.process_iter(["pid", "uids"]):
            if not p.info["uids"] or p.info["uids"].real != os.getuid():
                continue
            try:
                if (
                    p.pid != os.getpid()
                    and Path(p.cwd()).is_relative_to(case)
                    and p.is_running()
                ):
                    found.append(p)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return found

    owned = scan()
    signals = []
    for p in owned:
        try:
            if p.is_running() and Path(p.cwd()).is_relative_to(case):
                p.terminate()
                signals.append([p.pid, p.create_time()])
        except psutil.NoSuchProcess:
            continue
    if owned:
        psutil.wait_procs(owned, timeout=2)
    remaining = [p.pid for p in scan()]
    return dict(
        passed=not remaining,
        owned_before=[p.pid for p in owned],
        pids_signaled=signals,
        remaining=remaining,
        case_processes_alive_at_agent_exit=bool(owned),
    )


PROBE = """
import os,json,http.client,socket,sys,shutil,hashlib,pathlib
relay,blocked,model=sys.argv[1:]
def connect(host,port):
 with socket.socket() as s:
  s.settimeout(2)
  return s.connect_ex((host,int(port)))
statuses=[]
for route,key in [('/wrong',model),('/v1/chat/completions','wrong'),('/v1/chat/completions',model)]:
 c=http.client.HTTPConnection('127.0.0.1',int(relay),timeout=5)
 c.request('POST',route,json.dumps(dict(model=key)))
 r=c.getresponse();statuses.append(r.status);data=r.read();c.close()
bench=pathlib.Path(shutil.which('bench')).resolve()
settings=pathlib.Path(os.environ['CARPUTILS_SETTINGS'])
assert settings==pathlib.Path(os.environ['AUTOCARP_CARPUTILS_SETTINGS'])
assert str(bench.parent) in settings.read_text()
assert os.environ['OPENCARP_PARAM_COMPARE']=='0'
print(json.dumps(dict(settings=str(settings),settings_sha256=hashlib.sha256(settings.read_bytes()).hexdigest(),listener_errno=connect('127.0.0.1',blocked),external_errno=connect('192.0.2.1',relay),statuses=statuses,receipt=data.decode(),bench=str(bench),bench_sha256=hashlib.sha256(bench.read_bytes()).hexdigest())))
"""


@contextlib.contextmanager
def serving(server):
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@contextlib.contextmanager
def isolated(spec, case, task, arm, plugin, sibling, model, command, env):
    from evaluation.unseen.isolate import Fixture, Transport, protected_paths
    from evaluation.unseen.run import sha

    require(
        command[:2] == ["/usr/bin/sandbox-exec", "-f"]
        and command[3] == spec["pi"]["binary"],
        "Pi command",
    )
    ws = case / "workspace"
    config = case / "config"
    protected = protected_paths(spec, task["references_root"], arm, plugin) + [
        case.parents[3] / "protocol.json",
        sibling,
    ]
    inputs = [Path(p).resolve(strict=True) for _, p in sorted(task["inputs"].items())]
    require(all(p.is_file() for p in inputs), "input type")
    sim = spec["mcp_server"]["env"]
    py = sim["AUTOCARP_CARPUTILS_PYTHON"]
    tmp = case / "tmp"
    cache = case / "cache"
    for p in [tmp, cache]:
        p.mkdir(exist_ok=True)
    minimal = dict(
        sim,
        PATH=env["PATH"],
        HOME=str(tmp),
        TMPDIR=str(tmp),
        TMP=str(tmp),
        TEMP=str(tmp),
        XDG_CACHE_HOME=str(cache),
        PI_OFFLINE="1",
        PI_CODING_AGENT_DIR=str(config),
        PYTHONDONTWRITEBYTECODE="1",
        AUTOCARP_RUNS_DIR=env["AUTOCARP_RUNS_DIR"],
        OPENSSL_CONF="/dev/null",
        LANG="en_US.UTF-8",
        SHELL="/bin/bash",
    )
    targets = [("workspace_task", ws / "task.md", True)] + [
        (f"input_{i}", p, True) for i, p in enumerate(inputs)
    ]
    if arm == "autocarp":
        targets.append(("plugin_runtime", plugin, True))
    targets.extend((f"blocked_{i}_{p.name}", p, False) for i, p in enumerate(protected))
    profile = json.loads((config / "models.json").read_text())
    provider = profile["providers"][model["provider"]]
    u = urlsplit(model["endpoint"])
    require(
        u.scheme == "http"
        and u.path == "/v1"
        and u.port
        and provider["baseUrl"].rstrip("/") == model["endpoint"]
        and len(profile["providers"]) == 1
        and [m["id"] for m in provider["models"]] == [model["id"]],
        "unapproved model",
    )
    token = provider.get("apiKey", "local-only")
    with serving(http.server.ThreadingHTTPServer(("127.0.0.1", 0), Transport)) as relay:
        relay.model = model["id"]
        relay.token = "synthetic"
        provider.update(
            baseUrl=f"http://127.0.0.1:{relay.server_port}/v1", apiKey="local-only"
        )
        (config / "models.json").write_text(json.dumps(profile))
        sb = case / "actor.sb"
        sb.write_text(
            policy(
                [*paths(spec, arm), *inputs],
                [ws, tmp, cache, config],
                relay.server_port,
            )
        )
        prefix = ["/usr/bin/sandbox-exec", "-f", str(sb)]
        probes = verify(prefix, targets, python=py, env=minimal)
        for rec, (_, p, _) in zip(probes, targets, strict=True):
            rec["source_path"] = str(p)
        require(all(r["passed"] for r in probes), "file proof")
        with serving(
            http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
        ) as fixture:
            fixture.receipt = secrets.token_hex(24)
            relay.destination = fixture.server_address
            raw = subprocess.check_output(
                [
                    *prefix,
                    py,
                    "-I",
                    "-S",
                    "-c",
                    PROBE,
                    str(relay.server_port),
                    str(fixture.server_port),
                    relay.model,
                ],
                cwd=ws,
                env=minimal,
                timeout=20,
            )
            proof = json.loads(raw)
            require(
                proof.pop("receipt") == fixture.receipt
                and proof["statuses"] == [403, 403, 200]
                and all(
                    proof[k] in (1, 13) for k in ("listener_errno", "external_errno")
                ),
                "relay proof",
            )
            bench = Path(sim["AUTOCARP_OPENCARP_ROOT"]) / "bin/bench"
            require(
                proof["bench"] == str(bench.resolve())
                and proof["bench_sha256"] == sha(bench),
                "wrong bench",
            )
            require(
                proof["settings"] == sim["CARPUTILS_SETTINGS"]
                and proof["settings_sha256"] == sha(proof["settings"]),
                "settings mismatch",
            )
        relay.case = case
        relay.pi_binary = spec["pi"]["binary"]
        relay.policy = sha(sb)
        relay.targets = targets
        relay.destination = (u.hostname, u.port)
        relay.token = token
        relay.actor_log = case / "actor-network.jsonl"
        relay.observer = observe
        probes.append(
            dict(
                target="mac_sandbox",
                passed=True,
                policy=relay.policy,
                relay_port=relay.server_port,
                **proof,
            )
        )
        yield [*prefix, *command[3:]], minimal, probes


def measure(config):
    import platform
    import sys

    from evaluation.unseen.mounts import tree
    from evaluation.unseen.run import sha

    roots = set()
    scopes = {}
    for model, s in config["specs"].items():
        scopes[model] = {}
        for arm in ("native", "autocarp"):
            runtime = paths(s, arm)
            scopes[model][arm] = list(map(str, runtime))
            roots.update(runtime)
        roots.update(
            Path(p).resolve(strict=True) for p in s["protected_copies"].values()
        )
        roots.add(Path(s["pi"]["binary"]).resolve(strict=True))
        roots.add(Path(s["skill_source"]) / "skills")
        roots.add(Path(s["pi"]["models"]))
        roots.add(Path(s["wheel"]))
    raw = tree(Path(config["references"]))
    require(
        raw
        == dict(
            entries=905,
            sha256="76bc496e3a07acfaccacb03b8d5241f9019cf15717e4d4605c5fd26fb871c60f",
        ),
        "Mac references changed",
    )
    links = ["/opt/homebrew/bin/node", "/opt/homebrew/opt/python@3.14"]
    for link in links:
        require(Path(link).resolve(strict=True) in roots, "unbound runtime link")
    return dict(
        platform="darwin",
        os_build=subprocess.check_output(
            ["/usr/bin/sw_vers", "-buildVersion"], text=True
        ).strip(),
        machine=platform.machine(),
        system=SYSTEM,
        tools=TOOLS,
        sandbox=sha("/usr/bin/sandbox-exec"),
        links={p: os.readlink(p) for p in links},
        raw_references=raw,
        scopes=scopes,
        mounts={str(p): tree(p) for p in sorted(roots)},
        supervisor={str(p): tree(p) for p in {Path(sys.prefix), Path(sys.base_prefix)}},
        policy_source=sha(__file__),
    )


def validate(d, net, actual, files, slot, plan, protocol):
    from evaluation.unseen.run import sha

    specpaths = plan["inventory"]["scopes"][slot["model"]][slot["arm"]]
    inputs = [
        Path(p).resolve(strict=True)
        for _, p in sorted(protocol["tasks"][0]["inputs"].items())
    ]
    port = net["relay_port"]
    require(type(port) == int and 1024 <= port <= 65535, "relay port")
    expected = policy(
        [*specpaths, *inputs],
        [d / k for k in ("workspace", "tmp", "cache", "config")],
        port,
    )
    sb = d / "actor.sb"
    require(
        sb.read_bytes() == expected.encode() and net["policy"] == sha(sb),
        "Mac policy mismatch",
    )
    require(
        net["target"] == "mac_sandbox"
        and net["statuses"] == [403, 403, 200]
        and all(net[k] in (1, 13) for k in ("listener_errno", "external_errno")),
        "failed Mac network check",
    )
    require(
        net["bench_sha256"]
        == "0c1a4097b1698aeb6d535c8be0ad9ab6e6150b99d641459b748f54b155a52a44"
        and net["bench"] == str(Path.cwd() / "runs/mac/runtime/opencarp/bin/bench"),
        "wrong simulator",
    )
    settings = Path.cwd() / "runs/mac/runtime/settings.yaml"
    require(
        net["settings"] == str(settings)
        and str(settings) in specpaths
        and net["settings_sha256"] == sha(settings),
        "wrong settings",
    )
    decisions = [int(not p["expected_readable"]) for p in files]
    require(
        actual
        and len({(a["pid"], a["birth"]) for a in actual}) == 1
        and all(
            a["policy"] == net["policy"]
            and a["kind"] == "pi"
            and a["relay_port"] == port
            and a["pid"] > 1
            and a["birth"] > 0
            and a["decisions"] == decisions
            and 0 < a["peer_port"] <= 65535
            for a in actual
        ),
        "Mac actor receipt mismatch",
    )


def readiness(spec):
    from evaluation.multimodel.models import check_model, selection

    require(
        "AC Power"
        in subprocess.check_output(
            ["/usr/bin/pmset", "-g", "batt"], text=True
        ).splitlines()[0],
        "AC required",
    )
    require(shutil.disk_usage(Path.cwd()).free >= 10 * 1024**3, "less than 10 GiB free")
    model = selection(spec)
    if model["provider"] == "nemotron-local":
        import psutil

        socket_path = Path(spec["wheel"]).parents[1] / "tunnel"
        status = subprocess.run(
            ["/usr/bin/ssh", "-S", str(socket_path), "-O", "check", "Spark"],
            capture_output=True,
            text=True,
            check=True,
        )
        import re

        process = psutil.Process(int(re.search(r"pid=(\d+)", status.stderr)[1]))
        require(
            "127.0.0.1:18031:127.0.0.1:18031" in process.cmdline()
            and any(
                c.status == "LISTEN" and c.laddr == ("127.0.0.1", 18031)
                for c in process.net_connections(kind="tcp")
            ),
            "Nemotron tunnel",
        )
    check_model(model["endpoint"], model["id"])
