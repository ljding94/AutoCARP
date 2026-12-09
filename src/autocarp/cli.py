"""Local command-line entry point."""

import argparse
import importlib.util
import json
import shutil
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CONTROL_CENTER = Path(__file__).with_name("control_center")
if not CONTROL_CENTER.is_dir():
    # Editable installs serve the dashboard from the checkout.
    CONTROL_CENTER = Path(__file__).resolve().parents[2] / "control_center"


def doctor() -> dict[str, str | None]:
    carputils = importlib.util.find_spec("carputils")
    return {
        "openCARP": shutil.which("openCARP"),
        "bench": shutil.which("bench"),
        "carputils": (carputils.origin or "importable namespace") if carputils else None,
    }


def serve_dashboard(port: int) -> None:
    handler = partial(SimpleHTTPRequestHandler, directory=str(CONTROL_CENTER))
    with ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        print(f"AutoCARP control center at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autocarp", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    doctor_parser = commands.add_parser("doctor", help="Detect local simulator dependencies")
    doctor_parser.add_argument("--json", action="store_true", help="Print machine-readable results")
    dashboard = commands.add_parser("dashboard", help="Serve the local project control center")
    dashboard.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)

    if args.command == "dashboard":
        if not 0 <= args.port <= 65535:
            dashboard.error("port must be between 0 and 65535")
        try:
            serve_dashboard(args.port)
        except OSError as error:
            dashboard.exit(1, f"Could not start control center: {error}\n")
        return 0

    checks = doctor()
    dependencies_detected = all(checks.values())
    if args.json:
        print(json.dumps({
            "python": sys.executable,
            "dependencies_detected": dependencies_detected,
            "checks": checks,
        }, indent=2))
    else:
        print(f"Python environment: {sys.executable}")
        for name, location in checks.items():
            print(f"{name}: {location or 'missing'}")
        print("Discovery only. Executable identity, versions, and simulation readiness are unverified.")
    return 0 if dependencies_detected else 1
