"""Independent child-process checks inside the same namespace as Pi."""

import errno
import http.client
import json
import os
import socket
import sys


def main(port, model):
    with socket.socket() as sock:
        sock.settimeout(2)
        external = sock.connect_ex(("192.0.2.1", 443))
    with socket.socket() as sock:
        sock.settimeout(2)
        local = sock.connect_ex(("127.0.0.1", port))
    if external not in (
        errno.ENETUNREACH,
        errno.EHOSTUNREACH,
        errno.EACCES,
        errno.EPERM,
    ):
        raise RuntimeError("Unexpected external route")
    if local not in (errno.ECONNREFUSED, errno.EACCES, errno.EPERM):
        raise RuntimeError("Host listener is reachable or unresolved")
    statuses = []
    for path, key, want in [
        ("/forbidden", model, 403),
        ("/v1/chat/completions", "other", 403),
        ("/v1/chat/completions", model, 200),
    ]:
        conn = http.client.HTTPConnection("127.0.0.1", 18080, timeout=5)
        conn.request("POST", path, json.dumps({"model": key}))
        response = conn.getresponse()
        data = response.read()
        if response.status != want:
            raise RuntimeError("Wrong transport status")
        statuses.append(response.status)
        conn.close()
    print(
        json.dumps(
            dict(
                interfaces=[name for _, name in socket.if_nameindex()],
                listener_errno=local,
                external_errno=external,
                statuses=statuses,
                receipt=data.decode(),
                network=os.stat("/proc/self/ns/net").st_ino,
            )
        )
    )


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2])
