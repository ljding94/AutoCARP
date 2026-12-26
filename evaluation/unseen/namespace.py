"""Inside a private Linux network and mount namespace. No host IP routes."""

import json
import os
import runpy
import socket
import socketserver
import subprocess
import sys
import threading
from pathlib import Path


class Forward(socketserver.BaseRequestHandler):
    def handle(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
            peer.connect("/run/inference.sock")

            def copy(source, dest):
                try:
                    while block := source.recv(65536):
                        dest.sendall(block)
                    dest.shutdown(socket.SHUT_WR)
                except OSError:
                    pass

            sender = threading.Thread(
                target=copy, args=(self.request, peer), daemon=True
            )
            sender.start()
            copy(peer, self.request)


if __name__ == "__main__":
    policy = json.loads(Path("/run/policy.json").read_text())
    if os.stat("/proc/self/ns/net").st_ino == policy["host_network"]:
        raise RuntimeError("Shared host network")
    if {name for _, name in socket.if_nameindex()} != {"lo"}:
        raise RuntimeError("Unexpected network interface")
    # The only mounted host data outside /home are enumerated system files.
    runpy.run_path("/run/linux_access.py")["restrict"](policy)
    with socketserver.ThreadingTCPServer(("127.0.0.1", 18080), Forward) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        sys.exit(subprocess.call(sys.argv[1:]))
