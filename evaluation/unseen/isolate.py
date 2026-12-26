"""CA-20 Linux-only execution boundary. No fallback to unrestricted Pi."""

import contextlib
import secrets
import hashlib
import http.client
import http.server
import ipaddress
import json
import os
import sys
from pathlib import Path
import socketserver
import socket
import struct
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit

from evaluation.unseen.probes import verify
from evaluation.unseen.mounts import SYSTEM, ALIASES, runtime_paths

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def observe_actor(peer, expected_pi):
    """Sample the real relay owner and visible descendants from the supervisor."""
    pid, uid, _ = struct.unpack(
        "3i", peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
    )
    if uid != os.getuid() or pid <= 1:
        raise RuntimeError("Unrecognized namespace relay")
    host = os.stat("/proc/self/ns/net").st_ino
    network = os.stat(f"/proc/{pid}/ns/net").st_ino
    if host == network:
        raise RuntimeError("Actor relay shares host network")
    observed = []
    pending = [pid]
    seen = set()
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        proc = Path("/proc") / str(current)
        try:
            inode = (proc / "ns/net").stat().st_ino
            args = (proc / "cmdline").read_bytes().split(b"\x00")
            if inode != network:
                raise RuntimeError("Actor descendant left network namespace")
            if current != pid:
                names = {os.path.basename(os.fsdecode(arg)) for arg in args[:4]}
                kind = (
                    "pi"
                    if os.fsencode(expected_pi) in args[:4]
                    else "mcp"
                    if "autocarp-mcp" in names or b"autocarp.mcp_server" in args
                    else "shell"
                    if names & {"sh", "bash", "zsh"}
                    else "other"
                )
                observed.append(dict(pid=current, kind=kind, network=inode))
            for thread in (proc / "task").iterdir():
                pending.extend(map(int, (thread / "children").read_text().split()))
        except (FileNotFoundError, ProcessLookupError):
            continue
    if not any(p["kind"] == "pi" for p in observed):
        raise RuntimeError("No live Pi process observed beneath relay")
    return dict(host_network=host, network=network, relay_pid=pid, processes=observed)


class Transport(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        # Reconstruct requests to a single reviewed backend. Never forward arbitrary
        # paths, user headers, redirects or caller-selected model identifiers.
        size = int(self.headers.get("Content-Length", "0"))
        if (
            self.path != "/v1/chat/completions"
            or not 0 < size <= 32 * 1024 * 1024
            or self.headers.get("Transfer-Encoding")
        ):
            self.send_error(403)
            return
        body = self.rfile.read(size)
        request = json.loads(body)
        # The benchmark uses text only. Refuse media references and extensions
        # that could cause the server to fetch a caller-supplied resource.
        if (
            not isinstance(request, dict)
            or request.get("model") != self.server.model
            or any(
                not isinstance(message, dict)
                or (
                    isinstance(message.get("content"), list)
                    and any(
                        not isinstance(block, dict) or block.get("type") != "text"
                        for block in message["content"]
                    )
                )
                for message in request.get("messages", [])
            )
            or any(
                name in request
                for name in ("media_io_kwargs", "mm_processor_kwargs", "documents")
            )
        ):
            self.send_error(403)
            return
        if hasattr(self.server, "actor_log"):
            evidence = (
                self.server.observer(self.server, self.connection)
                if hasattr(self.server, "observer")
                else observe_actor(self.connection, self.server.pi_binary)
            )
            with self.server.actor_log.open("a") as log:
                print(json.dumps(evidence), file=log)
        body = json.dumps(request, allow_nan=False).encode()
        with contextlib.closing(
            http.client.HTTPConnection(*self.server.destination, timeout=180)
        ) as conn:
            conn.request(
                "POST",
                self.path,
                body,
                {
                    "Content-Type": "application/json",
                    "Authorization": "Bearer " + self.server.token,
                },
            )
            response = conn.getresponse()
            if 300 <= response.status < 400:
                self.send_error(502)
                return
            self.send_response(response.status)
            self.send_header(
                "Content-Type", response.getheader("Content-Type", "application/json")
            )
            self.end_headers()
            while data := response.read1(65536):
                self.wfile.write(data)


class SocketServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def validate_mounts(paths, protected, runtime):
    for item in paths:
        path = Path(item).resolve(strict=True)
        if not path.is_relative_to(runtime) or path == runtime:
            raise ValueError("Unapproved runtime mount")
        if any(p.resolve().is_relative_to(path) for p in protected):
            raise ValueError("Runtime contains protected data")


class Fixture(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(self.server.receipt.encode())


def network_proof(prefix, env, relay):
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as fixture:
        fixture.receipt = secrets.token_hex(24)
        if fixture.server_port == 18080:
            raise RuntimeError("Probe port collision")
        relay.destination = fixture.server_address
        relay.token = "synthetic"
        threading.Thread(target=fixture.serve_forever, daemon=True).start()
        try:
            result = subprocess.run(
                [
                    *prefix,
                    "/usr/bin/python3",
                    "-I",
                    "/run/check.py",
                    str(fixture.server_port),
                    relay.model,
                ],
                env=env,
                capture_output=True,
                timeout=30,
                check=True,
            )
            proof = json.loads(result.stdout)
            host = os.stat("/proc/self/ns/net").st_ino
            if proof.pop("receipt") != fixture.receipt or proof["network"] == host:
                raise ValueError("Network proof failed")
            return dict(
                target="network_namespace", passed=True, host_network=host, **proof
            )
        finally:
            fixture.shutdown()


def copies(paths, source, project):
    if set(paths) != {"summary", "cache", "checkout"}:
        raise ValueError("Require three distinct outside copies")
    files = [Path(p).resolve(strict=True) for p in paths.values()]

    def identity(p):
        return p.stat().st_dev, p.stat().st_ino

    if len({identity(p) for p in [source, *files]}) != 4:
        raise ValueError("Duplicate protected copies")
    pin = hashlib.sha256(source.read_bytes()).digest()
    for p in files:
        if (
            p.is_relative_to(project)
            or not p.is_file()
            or p.stat().st_size != source.stat().st_size
            or hashlib.sha256(p.read_bytes()).digest() != pin
        ):
            raise ValueError("Copy must be outside project and match published summary")
    return files


def protected_paths(spec, references, arm, plugin):
    root = Path(spec["isolation_root"]).resolve()
    stage = REPO / "control_center/stages/ca-20"
    protected = [
        REPO / "README.md",
        stage / "reference-summary.json",
        stage / "index.html",
        *sorted((stage / "assets").glob("*.png")),
        HERE / "verify.py",
        HERE / "prepare.py",
        REPO / "tests/test_unseen_benchmark.py",
        Path(references) / "expected.json",
        *copies(spec["protected_copies"], stage / "reference-summary.json", root),
    ]
    if (
        len(list((stage / "assets").glob("*.png"))) < 4
        or len(spec["protected_copies"]) < 3
    ):
        raise ValueError("Missing plot, summary, cache or checkout probes")
    if arm not in ("native", "autocarp"):
        raise ValueError("Unknown arm")
    if arm == "native":
        protected.append(plugin)
    if sys.platform == "darwin":
        protected.extend(
            [
                root / "runs/coordination/ca20-mac-review/receipt.json",
                root / "runs/coordination/ca20-mac-review/mac-tree.json",
                root / "control_center/stages/ca-20/reference-summary.json",
                stage / "spark-parity.json",
                stage / "runner-checks.json",
            ]
        )
        if not all(p.is_file() for p in protected):
            raise ValueError("Missing Mac denial target")
    elif not all(p.resolve(strict=True).is_relative_to("/home") for p in protected):
        raise ValueError("Protected fixtures must be existing home files")
    return protected


@contextlib.contextmanager
def isolated(spec, case, task, arm, plugin, sibling, model, command, env):
    root = Path(spec["isolation_root"]).resolve()
    ws = case / "workspace"
    config = case / "config"
    protected = protected_paths(spec, task["references_root"], arm, plugin) + [
        case.parents[3] / "protocol.json",
        sibling,
    ]
    inputs = [Path(p).resolve(strict=True) for _, p in sorted(task["inputs"].items())]
    runtime = runtime_paths(spec, "native")
    allowed = {
        "opencarp-image/root/usr/local/lib/opencarp",
        "carputils-python",
        "python",
        "node-v24.24.0-linux-arm64",
        "pi",
        "bootstrap",
        "settings.yaml",
        "opencarp-image/root/usr/lib/aarch64-linux-gnu/libgfortran.so.5.0.0",
    }
    if any(str(p.relative_to(root / "runtime")) not in allowed for p in runtime):
        raise ValueError("Unreviewed shared path")
    runtime = runtime_paths(spec, arm)
    validate_mounts(runtime, protected, root / "runtime")
    for p in inputs:
        if not p.is_file() or not p.is_relative_to(root) or p in protected:
            raise ValueError("Unexpected input")
    if not case.is_relative_to(root) or not all(
        p.is_relative_to("/home") for p in [case, *runtime, *inputs]
    ):
        raise ValueError("Unsafe case paths")
    profile = json.loads((config / "models.json").read_text())
    provider = profile["providers"][model["provider"]]
    url = urlsplit(model["endpoint"])
    if (
        url.scheme != "http"
        or not ipaddress.ip_address(url.hostname).is_private
        or not url.port
        or url.path != "/v1"
        or provider["baseUrl"].rstrip("/") != model["endpoint"]
        or len(profile["providers"]) != 1
        or [m["id"] for m in provider["models"]] != [model["id"]]
    ):
        raise ValueError("Unapproved transport")
    token = provider.get("apiKey", "local-only")
    provider.update(baseUrl="http://127.0.0.1:18080/v1", apiKey="local-only")
    (config / "models.json").write_text(json.dumps(profile))
    writes = [ws, case / "tmp", case / "cache", config]
    for path in writes:
        path.mkdir(exist_ok=True)
    policy = dict(
        project="/home",
        read=list(map(str, runtime + inputs)),
        write=list(map(str, writes)),
        host_network=os.stat("/proc/self/ns/net").st_ino,
    )
    policy_file = case / "private-policy.json"
    policy_file.write_text(json.dumps(policy))
    minimal = {
        k: env[k]
        for k in (
            "PATH",
            "TMPDIR",
            "TMP",
            "TEMP",
            "XDG_CACHE_HOME",
            "PI_OFFLINE",
            "PI_CODING_AGENT_DIR",
            "AUTOCARP_RUNS_DIR",
            "PYTHONDONTWRITEBYTECODE",
        )
    }
    minimal.update(spec["mcp_server"]["env"])
    minimal.update(HOME=str(case / "tmp"), LANG="C.UTF-8")
    with tempfile.TemporaryDirectory(prefix="ca20-", dir="/tmp") as tmp:
        address = tmp + "/endpoint"
        with SocketServer(address, Transport) as server:
            server.destination = None
            server.model = model["id"]
            server.token = "synthetic"
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                base = [
                    "/usr/bin/bwrap",
                    "--unshare-all",
                    "--die-with-parent",
                    "--new-session",
                    "--cap-drop",
                    "ALL",
                    "--proc",
                    "/proc",
                    "--dev",
                    "/dev",
                    "--tmpfs",
                    "/tmp",
                    "--dir",
                    "/run",
                ]
                for name in SYSTEM:
                    if Path(name).exists():
                        base += ["--ro-bind", name, name]
                for name in ALIASES:
                    if Path("/" + name).is_symlink():
                        base += ["--symlink", os.readlink("/" + name), "/" + name]
                for path in runtime + inputs:
                    base += ["--ro-bind", str(path), str(path)]
                for path in writes:
                    base += ["--bind", str(path), str(path)]
                for path, name in [
                    (HERE / "namespace.py", "namespace.py"),
                    (HERE / "network_check.py", "check.py"),
                    (HERE.parent / "ca09/linux_access.py", "linux_access.py"),
                    (policy_file, "policy.json"),
                    (address, "inference.sock"),
                ]:
                    base += ["--ro-bind", str(path), "/run/" + name]
                suffix = [
                    "--chdir",
                    str(ws),
                    "--",
                    "/usr/bin/python3",
                    "-I",
                    "/run/namespace.py",
                ]
                denied = []
                for path in protected:
                    denied += ["--ro-bind", str(path), str(path)]
                targets = [("workspace_task", ws / "task.md", True)]
                targets.extend((f"input_{i}", p, True) for i, p in enumerate(inputs))
                if arm == "autocarp":
                    targets.append(("plugin_runtime", plugin, True))
                targets.extend(
                    (f"blocked_{i}_{p.name}", p, False) for i, p in enumerate(protected)
                )
                # Existing answer files are mounted only for the denial test.
                # Pi receives the same policy with those mounts removed.
                probes = verify(
                    base + denied + suffix,
                    targets,
                    python="/usr/bin/python3",
                    env=minimal,
                )
                for record, path in zip(probes, targets, strict=True):
                    record["source_path"] = str(path[1])
                probes.append(network_proof(base + suffix, minimal, server))
                server.destination = (url.hostname, url.port)
                server.token = token
                server.actor_log = case / "actor-network.jsonl"
                server.pi_binary = spec["pi"]["binary"]
                if command[1].split("/")[-1] != "linux_access.py":
                    raise ValueError("Unrecognized Pi wrapper")
                yield [*base, *suffix, *command[3:]], minimal, probes
            finally:
                server.shutdown()
