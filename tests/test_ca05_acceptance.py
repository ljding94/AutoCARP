"""Independent CA-05 scientific acceptance for the stdio MCP adapter.

The default suite is offline: it self-tests the stdio harness against a tiny
fake MCP server and checks the pinned CA-02 expectations. Real MCP acceptance
is opt-in:

    AUTOCARP_MCP_INTEGRATION=1
    AUTOCARP_MCP_COMMAND='uv run --locked python -m autocarp.mcp_server'
    AUTOCARP_MCP_CWD=/path/to/builder/checkout
    AUTOCARP_OPENCARP_ROOT=/path/to/opencarp
    AUTOCARP_CARPUTILS_PYTHON=/path/to/venv/bin/python
    AUTOCARP_CARPUTILS_SETTINGS=/path/to/settings.yaml
    AUTOCARP_CA05_EVIDENCE_DIR=/path/to/main/repo/runs/ca-05-acceptance

Optional: AUTOCARP_CLI_CWD (CLI used for replay), AUTOCARP_CLI_COMMAND,
AUTOCARP_MCP_TIMEOUT (seconds), AUTOCARP_MCP_RUN_TIMEOUT (seconds).

The test file uses only the standard library so it does not change the
project's dependency or lock files and does not import the adapter or runner.
"""

import hashlib
import json
import os
from pathlib import Path
import queue
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest

TESTS = Path(__file__).resolve().parent
FIXTURES = TESTS / "fixtures" / "cell_to_tissue"
FAKE_SERVER = TESTS / "ca05_fake_mcp_server.py"

TOOL_NAMES = (
    "list_recipes",
    "check_environment",
    "plan_recipe",
    "run_recipe",
    "get_run_status",
    "get_run_result",
)

PINNED = {
    "recipe_id": "cell-to-tissue",
    "model": "DrouhardRoberge",
    "example_revision": "885ef12eda22afe5545d4181e3b189923b54b76f",
    "opencarp_git_hash": "ffce19513ca90235192fff261160f53167921877",
    "carputils_commit": "49bc2a4eabc5efc019aab174142ddf89fda18812",
    "state_sha256": "e9f60d433013580378edf5945cb0b918d8db894dca762f42d72c38c03a82850e",
    "load_line": "read_sv(): Initialization using file: INIT.sv",
    "variants": {
        "default": {
            "vm": -86.92686462402344,
            "cai": 0.30000001192092896,
            "tutorial_vm": -86.9269,
            "tutorial_cai": 0.3,
            "vm_path": "default/tissue/vm.igb",
            "cai_path": "default/tissue/Cai.igb",
        },
        "sv_init": {
            "vm": -85.71029663085938,
            "cai": 0.17203299701213837,
            "tutorial_vm": -85.7103,
            "tutorial_cai": 0.172033,
            "vm_path": "sv_init/tissue/vm.igb",
            "cai_path": "sv_init/tissue/Cai.igb",
        },
    },
    "vm_tolerance": 0.001,
    "cai_tolerance": 0.0001,
}


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tree_hashes(root):
    root = Path(root)
    return {
        str(path.relative_to(root)): sha256_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def read_igb_frame_zero(path):
    """Independent stdlib IGB reader: 1024-byte header, little-endian float32."""
    data = Path(path).read_bytes()
    if len(data) < 1024:
        raise AssertionError(f"{path}: truncated IGB header")
    header = data[:1024].decode("ascii", errors="replace")
    fields = dict(re.findall(r"([A-Za-z_][\w]*):([^\s]+)", header))
    nodes = int(fields["x"]) * int(fields["y"]) * int(fields["z"])
    frames = int(fields["t"])
    if fields.get("type") != "float":
        raise AssertionError(f"{path}: unexpected IGB type {fields.get('type')}")
    expected = 1024 + nodes * frames * 4
    if len(data) < expected:
        raise AssertionError(f"{path}: truncated IGB data ({len(data)} < {expected})")
    values = struct.unpack_from(f"<{nodes}f", data, 1024)
    return fields, list(values)


def parse_state(path):
    entries = {}
    models = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if "#" in line:
            value, name = line.split("#", 1)
            entries[name.strip()] = value.strip()
        elif line.strip():
            models.append(line.strip())
    return (models[0] if models else None), entries


def parse_parameters(path):
    parameters = {}
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        parameters[key.strip()] = value.strip()
    return parameters


def find_key(value, key):
    """Find the first value for key in a nested JSON structure."""
    if isinstance(value, dict):
        if key in value:
            return value[key]
        for child in value.values():
            found = find_key(child, key)
            if found is not None:
                return found
    elif isinstance(value, list):
        for child in value:
            found = find_key(child, key)
            if found is not None:
                return found
    return None


def contains_recipe(value, recipe_id):
    if isinstance(value, dict):
        if value.get("recipe_id") == recipe_id or value.get("id") == recipe_id:
            return True
        return any(contains_recipe(child, recipe_id) for child in value.values())
    if isinstance(value, list):
        return any(contains_recipe(child, recipe_id) for child in value)
    return False


def tool_text(result):
    if not isinstance(result, dict):
        return ""
    parts = []
    for item in result.get("content") or []:
        if isinstance(item, dict) and item.get("type") == "text":
            parts.append(str(item.get("text", "")))
    return "\n".join(parts)


def tool_data(result):
    """Return structured tool data, parsing JSON text when necessary."""
    if not isinstance(result, dict):
        return None
    structured = result.get("structuredContent")
    if isinstance(structured, dict):
        return structured
    text = tool_text(result)
    if text:
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def tool_error_blob(result):
    data = tool_data(result)
    return tool_text(result) + " " + (json.dumps(data) if data is not None else "")


def is_tool_error(result):
    if not isinstance(result, dict):
        return True
    if result.get("isError") or result.get("jsonrpc_error"):
        return True
    data = tool_data(result)
    if not isinstance(data, dict):
        return False
    return data.get("ok") is False or bool(data.get("error"))


class ToolContract:
    """Call tools using their advertised input schema (flat or params-wrapped)."""

    def __init__(self, tools):
        self.schemas = {
            tool["name"]: tool.get("inputSchema") or {}
            for tool in tools
            if isinstance(tool, dict) and tool.get("name")
        }

    def call(self, client, name, arguments=None, *, timeout=None):
        arguments = arguments or {}
        schema = self.schemas.get(name, {})
        properties = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if "params" in properties:
            arguments = {"params": arguments}
        return client.call_tool(name, arguments, timeout=timeout)


class MCPStdioClient:
    """Minimal newline-delimited JSON-RPC 2.0 client for MCP stdio servers."""

    def __init__(self, command, *, cwd=None, env=None, timeout=60.0, transcript_path=None):
        self.command = list(command)
        self.timeout = timeout
        self.transcript_path = Path(transcript_path) if transcript_path else None
        self.transcript = []
        self.protocol_errors = []
        self.notifications = []
        self._stderr_lines = []
        self._queue = queue.Queue()
        self._next_id = 0
        self.process = subprocess.Popen(
            self.command,
            cwd=cwd,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self._stdout_thread = threading.Thread(target=self._read_stdout, daemon=True)
        self._stderr_thread = threading.Thread(target=self._read_stderr, daemon=True)
        self._stdout_thread.start()
        self._stderr_thread.start()

    def _read_stdout(self):
        for raw in self.process.stdout:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                self.protocol_errors.append(line)
                continue
            self.transcript.append(message)
            self._queue.put(message)

    def _read_stderr(self):
        for raw in self.process.stderr:
            self._stderr_lines.append(raw.decode("utf-8", errors="replace").rstrip("\n"))

    @property
    def stderr_text(self):
        return "\n".join(self._stderr_lines)

    def _send(self, message):
        self.transcript.append(message)
        payload = json.dumps(message) + "\n"
        self.process.stdin.write(payload.encode("utf-8"))
        self.process.stdin.flush()

    def notify(self, method, params=None):
        message = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        self._send(message)

    def request(self, method, params=None, *, timeout=None):
        self._next_id += 1
        request_id = self._next_id
        message = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            message["params"] = params
        self._send(message)
        deadline_timeout = self.timeout if timeout is None else timeout
        while True:
            try:
                incoming = self._queue.get(timeout=deadline_timeout)
            except queue.Empty as error:
                raise TimeoutError(
                    f"Timed out waiting for {method} response. stderr:\n{self.stderr_text[-4000:]}"
                ) from error
            if incoming.get("id") == request_id and ("result" in incoming or "error" in incoming):
                return incoming
            if incoming.get("method") == "ping" and incoming.get("id") is not None:
                self._send({"jsonrpc": "2.0", "id": incoming["id"], "result": {}})
            else:
                self.notifications.append(incoming)

    def initialize(self):
        response = self.request("initialize", {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "ca05-acceptance", "version": "1.0"},
        })
        if "error" in response:
            raise AssertionError(f"initialize failed: {response['error']}")
        self.notify("notifications/initialized")
        return response["result"]

    def list_tools(self):
        response = self.request("tools/list", {})
        if "error" in response:
            raise AssertionError(f"tools/list failed: {response['error']}")
        return response["result"]["tools"]

    def call_tool(self, name, arguments=None, *, timeout=None):
        response = self.request(
            "tools/call",
            {"name": name, "arguments": arguments or {}},
            timeout=timeout,
        )
        if "error" in response:
            return {
                "isError": True,
                "jsonrpc_error": response["error"],
                "content": [{"type": "text", "text": response["error"].get("message", "")}],
            }
        return response["result"]

    def close(self):
        if self.transcript_path:
            self.transcript_path.parent.mkdir(parents=True, exist_ok=True)
            with self.transcript_path.open("w", encoding="utf-8") as stream:
                for message in self.transcript:
                    stream.write(json.dumps(message) + "\n")
        try:
            if self.process.stdin and not self.process.stdin.closed:
                self.process.stdin.close()
        except OSError:
            pass
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        self._stdout_thread.join(timeout=2)
        self._stderr_thread.join(timeout=2)
        for stream in (self.process.stdout, self.process.stderr):
            try:
                if stream and not stream.closed:
                    stream.close()
            except OSError:
                pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class HarnessTests(unittest.TestCase):
    """Offline self-tests for the independent stdio client and error helpers."""

    def setUp(self):
        self.client = MCPStdioClient([sys.executable, str(FAKE_SERVER)], timeout=10)
        self.client.initialize()
        self.contract = ToolContract(self.client.list_tools())

    def tearDown(self):
        self.client.close()

    def test_discovers_shared_tool_names(self):
        tools = self.client.list_tools()
        names = {tool["name"] for tool in tools}
        self.assertTrue(set(TOOL_NAMES).issubset(names), names)
        for tool in tools:
            self.assertIn("inputSchema", tool)

    def test_recipe_plan_run_status_and_result_calls(self):
        recipes = tool_data(self.contract.call(self.client, "list_recipes"))
        self.assertTrue(contains_recipe(recipes, "cell-to-tissue"))

        environment = tool_data(self.contract.call(self.client, "check_environment"))
        self.assertTrue(environment["dependencies_detected"])

        plan = tool_data(self.contract.call(
            self.client, "plan_recipe", {"recipe_id": "cell-to-tissue", "run_id": "fake-plan"}
        ))
        self.assertEqual(plan["run_id"], "fake-plan")
        self.assertEqual(plan["recipe_id"], "cell-to-tissue")

        run = tool_data(self.contract.call(
            self.client, "run_recipe", {"recipe_id": "cell-to-tissue", "run_id": "fake-run"}
        ))
        self.assertEqual(run["run_id"], "fake-run")
        self.assertEqual(run["execution_status"], "succeeded")
        self.assertTrue(run["manifest_path"].endswith("manifest.json"))
        self.assertTrue(run["result_path"].endswith("result.json"))

        status = tool_data(self.contract.call(self.client, "get_run_status", {"run_id": "fake-run"}))
        self.assertEqual(status["execution_status"], "succeeded")

        result = tool_data(self.contract.call(self.client, "get_run_result", {"run_id": "fake-run"}))
        self.assertEqual(result["verification_status"], "passed")
        self.assertEqual(result["variants"]["sv_init"]["measurements"]["Cai"]["unit"], "uM")

    def test_tool_errors_are_actionable(self):
        unsupported = self.contract.call(self.client, "plan_recipe", {"recipe_id": "not-a-recipe"})
        self.assertTrue(is_tool_error(unsupported))
        self.assertIn("Unsupported recipe_id", tool_error_blob(unsupported))

        missing = self.contract.call(self.client, "get_run_status", {"run_id": "missing"})
        self.assertTrue(is_tool_error(missing))
        self.assertIn("No manifest", tool_error_blob(missing))

        unknown = self.contract.call(self.client, "not_a_tool", {})
        self.assertTrue(is_tool_error(unknown))
        self.assertIn("Unknown tool", tool_error_blob(unknown))

    def test_stdout_is_protocol_only(self):
        self.assertEqual(self.client.protocol_errors, [])
        self.assertNotIn("Traceback", self.client.stderr_text)


class PinnedFixtureTests(unittest.TestCase):
    """Anchor the scientific expectations independently of the adapter."""

    def test_frame_zero_values_units_and_shape(self):
        paths = {
            "default": (FIXTURES / "default" / "vm.igb", FIXTURES / "cai" / "default" / "Cai.igb"),
            "sv_init": (FIXTURES / "sv_init" / "vm.igb", FIXTURES / "cai" / "sv_init" / "Cai.igb"),
        }
        for name, (vm_path, cai_path) in paths.items():
            with self.subTest(variant=name):
                vm_header, vm = read_igb_frame_zero(vm_path)
                cai_header, cai = read_igb_frame_zero(cai_path)
                self.assertEqual(vm_header["unites"], "mV")
                self.assertEqual(cai_header["unites"], "uM")
                self.assertEqual(len(vm), 2601)
                self.assertEqual(len(cai), 2601)
                self.assertTrue(all(value == vm[0] for value in vm))
                self.assertTrue(all(value == cai[0] for value in cai))
                self.assertEqual(vm[0], PINNED["variants"][name]["vm"])
                self.assertEqual(cai[0], PINNED["variants"][name]["cai"])
                self.assertLessEqual(
                    abs(vm[0] - PINNED["variants"][name]["tutorial_vm"]),
                    PINNED["vm_tolerance"],
                )
                self.assertLessEqual(
                    abs(cai[0] - PINNED["variants"][name]["tutorial_cai"]),
                    PINNED["cai_tolerance"],
                )

    def test_state_hash_model_and_annotations(self):
        state_path = FIXTURES / "sv_init" / "INIT.sv"
        self.assertEqual(sha256_file(state_path), PINNED["state_sha256"])
        model, entries = parse_state(state_path)
        self.assertEqual(model, PINNED["model"])
        self.assertEqual(float(entries["Vm"]), -85.7103)
        self.assertEqual(float(entries["Cai"]), 0.172033)


NON_PASSING_STATUSES = {"failed", "incomplete", "unverified", "error"}


def unwrap_result(payload):
    """Accept either a bare analysis result or a wrapper containing it."""
    if isinstance(payload, dict):
        nested = payload.get("result")
        if isinstance(nested, dict) and "verification_status" in nested:
            return nested
    return payload


@unittest.skipUnless(
    os.environ.get("AUTOCARP_MCP_INTEGRATION") == "1",
    "set AUTOCARP_MCP_INTEGRATION=1 and the MCP/simulator environment for real acceptance",
)
class RealMCPAcceptanceTests(unittest.TestCase):
    """Opt-in acceptance against the builder's real stdio MCP adapter."""

    @classmethod
    def setUpClass(cls):
        required = [
            "AUTOCARP_MCP_COMMAND",
            "AUTOCARP_OPENCARP_ROOT",
            "AUTOCARP_CARPUTILS_PYTHON",
        ]
        missing = [name for name in required if not os.environ.get(name)]
        if not (os.environ.get("AUTOCARP_CARPUTILS_SETTINGS") or os.environ.get("CARPUTILS_SETTINGS")):
            missing.append("AUTOCARP_CARPUTILS_SETTINGS")
        if missing:
            raise unittest.SkipTest("missing real-acceptance environment: " + ", ".join(missing))

        cls.repo_root = TESTS.parent
        cls.server_cwd = os.environ.get("AUTOCARP_MCP_CWD", str(cls.repo_root))
        cls.cli_cwd = os.environ.get("AUTOCARP_CLI_CWD", str(cls.repo_root))
        cls.command = shlex.split(os.environ["AUTOCARP_MCP_COMMAND"])
        cls.cli_command = shlex.split(
            os.environ.get("AUTOCARP_CLI_COMMAND", "uv run --locked autocarp")
        )
        cls.run_timeout = float(os.environ.get("AUTOCARP_MCP_RUN_TIMEOUT", "600"))
        cls.request_timeout = float(os.environ.get("AUTOCARP_MCP_TIMEOUT", "120"))
        cls.evidence_dir = (
            Path(os.environ["AUTOCARP_CA05_EVIDENCE_DIR"])
            if os.environ.get("AUTOCARP_CA05_EVIDENCE_DIR")
            else None
        )
        if cls.evidence_dir:
            cls.evidence_dir.mkdir(parents=True, exist_ok=True)
        cls.temp = tempfile.TemporaryDirectory(prefix="autocarp-ca05-")
        cls.root = Path(cls.temp.name)
        cls.runs_dir = cls.root / "runs"
        cls.runs_dir.mkdir(parents=True)
        cls.run_id = "ca05-mcp-run"
        cls.client = None
        cls.run_payload = None
        cls.manifest = None
        cls.result = None
        cls.run_dir = None
        cls.observed = {}

        try:
            cls.client = cls.launch(cls.runs_dir, transcript_name="mcp-transcript.jsonl")
            cls.tools = cls.client.list_tools()
            cls.contract = ToolContract(cls.tools)
            cls.environment = tool_data(cls.contract.call(cls.client, "check_environment"))
            cls.plan_payload = tool_data(cls.contract.call(
                cls.client, "plan_recipe", {"recipe_id": "cell-to-tissue", "run_id": "ca05-plan"}
            ))
            cls.save_json("tool-discovery.json", {"tools": cls.tools})
            cls.save_json("environment.json", cls.environment)
            cls.save_json("plan.json", cls.plan_payload)
            cls.run_payload = tool_data(cls.contract.call(
                cls.client,
                "run_recipe",
                {"recipe_id": "cell-to-tissue", "run_id": cls.run_id},
                timeout=cls.run_timeout,
            ))
            cls.save_json("run-tool.json", cls.run_payload)
            reported_run_id = find_key(cls.run_payload, "run_id")
            if isinstance(reported_run_id, str) and reported_run_id:
                cls.run_id = reported_run_id
            cls.run_dir = cls.runs_dir / cls.run_id
            manifest_path = cls.resolve_reported_path(
                cls.run_payload.get("manifest_path") if isinstance(cls.run_payload, dict) else None,
                "manifest.json",
            )
            if manifest_path.is_file():
                cls.manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            result_path = cls.resolve_reported_path(
                cls.run_payload.get("result_path") if isinstance(cls.run_payload, dict) else None,
                "result.json",
            )
            if result_path.is_file():
                cls.result = json.loads(result_path.read_text(encoding="utf-8"))
            if cls.result is None:
                fallback = unwrap_result(tool_data(cls.contract.call(
                    cls.client, "get_run_result", {"run_id": cls.run_id}
                )))
                if isinstance(fallback, dict) and "verification_status" in fallback:
                    cls.result = fallback
            cls.save_json("run-identity.json", {
                "run_id": cls.run_id,
                "run_dir": str(cls.run_dir),
                "manifest_loaded": cls.manifest is not None,
                "result_loaded": cls.result is not None,
            })
        except Exception as error:
            cls.save_json("setup-error.json", {
                "error": str(error),
                "stderr": cls.client.stderr_text if cls.client else "",
            })
            if cls.client:
                cls.client.close()
            cls.temp.cleanup()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.save_json("observed.json", cls.observed)
        if cls.client:
            cls.client.close()
            if cls.evidence_dir:
                (cls.evidence_dir / "mcp-stderr.log").write_text(
                    cls.client.stderr_text, encoding="utf-8"
                )
        cls.temp.cleanup()

    @classmethod
    def launch(cls, runs_dir, *, extra_env=None, transcript_name=None):
        env = os.environ.copy()
        env["AUTOCARP_RUNS_DIR"] = str(runs_dir)
        if extra_env:
            env.update(extra_env)
        transcript = (
            cls.evidence_dir / transcript_name
            if cls.evidence_dir and transcript_name
            else None
        )
        client = MCPStdioClient(
            cls.command,
            cwd=cls.server_cwd,
            env=env,
            timeout=cls.request_timeout,
            transcript_path=transcript,
        )
        client.initialize()
        client.contract = ToolContract(client.list_tools())
        return client

    @classmethod
    def save_json(cls, name, payload):
        if not cls.evidence_dir:
            return
        path = cls.evidence_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    @classmethod
    def copy_evidence(cls, source, name):
        if cls.evidence_dir and Path(source).is_file():
            shutil.copy(source, cls.evidence_dir / name)

    @classmethod
    def resolve_reported_path(cls, value, fallback_name):
        if isinstance(value, str) and value:
            candidate = Path(value)
            if candidate.is_absolute():
                return candidate
            for base in (cls.runs_dir, Path(cls.server_cwd)):
                resolved = base / candidate
                if resolved.exists():
                    return resolved
        return cls.run_dir / fallback_name

    @classmethod
    def require_run(cls):
        if cls.run_payload is None or cls.manifest is None or cls.result is None:
            raise unittest.SkipTest("run_recipe did not produce a manifest and result")

    def test_00_tool_discovery_and_recipe(self):
        names = {tool["name"] for tool in self.tools}
        self.assertTrue(set(TOOL_NAMES).issubset(names), names)
        recipes = tool_data(self.contract.call(self.client, "list_recipes"))
        self.assertTrue(contains_recipe(recipes, "cell-to-tissue"), recipes)
        self.observed["tool_names"] = sorted(names)

    def test_01_environment_and_side_effect_free_plan(self):
        detected = find_key(self.environment, "dependencies_detected")
        ready = find_key(self.environment, "ready")
        checks = find_key(self.environment, "checks")
        self.assertTrue(
            ready is True
            or detected is True
            or (isinstance(checks, dict) and bool(checks) and all(checks.values())),
            json.dumps(self.environment),
        )
        plan = self.plan_payload
        self.assertIsInstance(plan, dict, plan)
        self.assertEqual(find_key(plan, "recipe_id"), "cell-to-tissue")
        self.assertEqual(find_key(plan, "run_id"), "ca05-plan")
        self.assertFalse(
            (self.runs_dir / "ca05-plan").exists(),
            "plan_recipe must not create a run directory",
        )
        self.observed["plan_run_id"] = find_key(plan, "run_id")

    def test_02_run_recipe_measurements_units_and_sources(self):
        self.require_run()
        payload = self.run_payload
        self.assertEqual(payload.get("run_id"), self.run_id)
        self.assertEqual(payload.get("execution_status"), "succeeded")
        self.assertTrue(payload.get("manifest_path"), payload)
        self.assertTrue(payload.get("result_path"), payload)
        self.assertEqual(self.manifest["run_id"], self.run_id)
        self.assertEqual(self.result["run_id"], self.run_id)
        self.assertEqual(self.result["verification_status"], "passed")
        self.assertEqual(self.result["verification"]["counts"]["failed"], 0)

        measurements = {}
        for name, expected in PINNED["variants"].items():
            variant_result = self.result["variants"][name]
            self.assertEqual(variant_result["status"], "verified")
            artifacts = self.manifest["variants"][name]["artifacts"]
            for quantity, unit, path_key, value_key, tolerance_key in (
                ("Vm", "mV", "vm", "vm", "vm_tolerance"),
                ("Cai", "uM", "cai", "cai", "cai_tolerance"),
            ):
                measured = variant_result["measurements"][quantity]
                header, frame = read_igb_frame_zero(self.run_dir / artifacts[path_key])
                self.assertEqual(measured["value"], frame[0])
                self.assertEqual(measured["value"], expected[value_key])
                self.assertEqual(measured["unit"], unit)
                self.assertEqual(header["unites"], unit)
                self.assertIn("IGB", measured["unit_source"])
                self.assertEqual(measured["source"], artifacts[path_key])
                self.assertEqual(measured["frame"], 0)
                self.assertEqual(measured["time"], 0.0)
                self.assertEqual(measured["time_unit"], "ms")
                self.assertEqual(measured["nodes"], 2601)
                self.assertTrue(measured["uniform"])
                self.assertTrue(all(value == frame[0] for value in frame))
                self.assertLessEqual(
                    abs(measured["value"] - expected[f"tutorial_{value_key}"]),
                    PINNED[tolerance_key],
                )
                self.assertTrue(measured["reference"]["within_tolerance"])
                measurements[f"{name}.{quantity}"] = {
                    "value": measured["value"],
                    "unit": measured["unit"],
                    "source": measured["source"],
                    "frame": measured["frame"],
                    "nodes": measured["nodes"],
                    "uniform": measured["uniform"],
                    "reference_delta": measured["reference"]["delta"],
                    "tolerance": measured["reference"]["tolerance"],
                }
        self.observed["measurements"] = measurements
        self.save_json("measurements.json", measurements)

    def test_03_saved_state_load_and_default_isolation(self):
        self.require_run()
        sv_manifest = self.manifest["variants"]["sv_init"]
        handoff = sv_manifest["handoff"]
        self.assertEqual(sv_manifest["state_sha256"], PINNED["state_sha256"])
        self.assertEqual(handoff["status"], "verified")
        self.assertEqual(handoff["config_parameter"], "imp_region[0].im_sv_init")
        self.assertEqual(handoff["config_value"], "INIT.sv")
        self.assertTrue(handoff["config_matches"])
        self.assertTrue(handoff["load_confirmed"])
        self.assertIn(PINNED["load_line"], handoff["load_log_line"])

        state_path = self.run_dir / sv_manifest["artifacts"]["state"]
        self.assertEqual(sha256_file(state_path), PINNED["state_sha256"])
        model, entries = parse_state(state_path)
        self.assertEqual(model, PINNED["model"])
        self.assertEqual(float(entries["Vm"]), -85.7103)
        self.assertEqual(float(entries["Cai"]), 0.172033)

        parameters = parse_parameters(self.run_dir / sv_manifest["artifacts"]["parameters"])
        self.assertEqual(parameters.get("imp_region[0].im_sv_init"), "INIT.sv")
        sv_stdout = (self.run_dir / sv_manifest["artifacts"]["stdout"]).read_text(
            encoding="utf-8", errors="replace"
        )
        self.assertIn(PINNED["load_line"], sv_stdout)

        result_state = self.result["variants"]["sv_init"]["state"]
        self.assertEqual(result_state["path"], "sv_init/INIT.sv")
        self.assertEqual(result_state["model"], PINNED["model"])
        self.assertTrue(result_state["hash_matches"])
        self.assertIn(PINNED["load_line"], result_state["load_evidence"]["line"])
        self.assertEqual(result_state["load_evidence"]["file"], "INIT.sv")

        default_manifest = self.manifest["variants"]["default"]
        default_parameters = parse_parameters(
            self.run_dir / default_manifest["artifacts"]["parameters"]
        )
        self.assertNotIn("imp_region[0].im_sv_init", default_parameters)
        default_stdout = (self.run_dir / default_manifest["artifacts"]["stdout"]).read_text(
            encoding="utf-8", errors="replace"
        )
        self.assertNotIn("read_sv(): Initialization using file:", default_stdout)
        self.assertIsNone(self.result["variants"]["default"]["state"])
        self.observed["state"] = {
            "sha256": sv_manifest["state_sha256"],
            "model": model,
            "load_line": handoff["load_log_line"],
            "config_value": handoff["config_value"],
            "state_Vm": result_state["Vm"],
            "state_Cai": result_state["Cai"],
        }
        self.save_json("state-evidence.json", self.observed["state"])
        self.copy_evidence(state_path, "INIT.sv")
        self.copy_evidence(self.run_dir / sv_manifest["artifacts"]["stdout"], "sv_init-stdout.log")
        self.copy_evidence(
            self.run_dir / sv_manifest["artifacts"]["parameters"], "sv_init-parameters.par"
        )

    def test_04_manifest_result_provenance_and_tool_consistency(self):
        self.require_run()
        manifest_path = self.run_dir / "manifest.json"
        result_path = self.run_dir / "result.json"
        manifest_hash = sha256_file(manifest_path)
        result_hash = sha256_file(result_path)

        self.assertEqual(self.result["manifest"]["path"], "manifest.json")
        self.assertEqual(self.result["manifest"]["sha256"], manifest_hash)
        self.assertEqual(self.result["recipe_id"], self.manifest["recipe_id"])
        self.assertEqual(self.result["recipe_id"], "cell-to-tissue")
        self.assertEqual(self.manifest["recipe"]["revision"], PINNED["example_revision"])
        self.assertEqual(
            self.manifest["software"]["openCARP"]["git_hash"],
            PINNED["opencarp_git_hash"],
        )
        self.assertEqual(
            self.manifest["software"]["carputils"]["commit"],
            PINNED["carputils_commit"],
        )
        for variant in self.manifest["variants"].values():
            for relative in variant["artifacts"].values():
                self.assertTrue((self.run_dir / relative).is_file(), relative)
        if isinstance(self.result.get("replay"), dict) and isinstance(self.manifest.get("replay"), dict):
            self.assertEqual(
                self.result["replay"].get("command"),
                self.manifest["replay"].get("command"),
            )

        status = tool_data(self.contract.call(self.client, "get_run_status", {"run_id": self.run_id}))
        self.assertEqual(find_key(status, "run_id"), self.run_id)
        self.assertEqual(find_key(status, "execution_status"), "succeeded")
        stages = find_key(status, "stages") or []
        self.assertTrue(stages)
        for stage in stages:
            if isinstance(stage, dict) and "status" in stage:
                self.assertEqual(stage["status"], "succeeded")
        artifacts = find_key(status, "artifacts") or {}
        for record in artifacts.values() if isinstance(artifacts, dict) else []:
            if isinstance(record, dict) and "exists" in record:
                self.assertTrue(record["exists"], record)

        tool_result_payload = unwrap_result(
            tool_data(self.contract.call(self.client, "get_run_result", {"run_id": self.run_id}))
        )
        self.assertIsInstance(tool_result_payload, dict, tool_result_payload)
        self.assertEqual(tool_result_payload.get("run_id"), self.run_id)
        self.assertEqual(tool_result_payload.get("verification_status"), "passed")
        self.assertEqual(
            Path(tool_result_payload["manifest_path"]).resolve(), manifest_path.resolve()
        )
        self.assertEqual(
            Path(tool_result_payload["result_path"]).resolve(), result_path.resolve()
        )
        self.assertFalse(tool_result_payload.get("generated_result"))
        self.assertTrue(tool_result_payload.get("refreshed_result"))
        self.assertEqual(
            tool_result_payload["variants"]["sv_init"]["measurements"]["Vm"]["value"],
            PINNED["variants"]["sv_init"]["vm"],
        )
        self.assertEqual(sha256_file(manifest_path), manifest_hash)
        self.assertTrue(result_path.is_file())
        refreshed = json.loads(result_path.read_text(encoding="utf-8"))
        self.assertEqual(refreshed["manifest"]["sha256"], manifest_hash)
        self.assertEqual(refreshed["verification_status"], "passed")
        self.observed["provenance"] = {
            "manifest_sha256": manifest_hash,
            "result_sha256": result_hash,
            "run_id": self.run_id,
            "recipe_id": self.result["recipe_id"],
            "replay_command": self.manifest["replay"]["command"],
        }
        self.save_json("status-tool.json", status)
        self.save_json("result-tool.json", tool_result_payload)
        self.copy_evidence(manifest_path, "manifest.json")
        self.copy_evidence(result_path, "result.json")

    def test_05_cli_replay_in_new_run_directory(self):
        self.require_run()
        original_hashes = tree_hashes(self.run_dir)
        replay_root = self.root / "replay-runs"
        replay_root.mkdir(parents=True, exist_ok=True)
        shutil.copytree(self.run_dir, replay_root / self.run_id)
        replay_id = "ca05-replay"
        replay_command = self.manifest["replay"]["command"]
        replay_argv = shlex.split(replay_command)
        if "--runs-dir" in replay_argv:
            replay_argv[replay_argv.index("--runs-dir") + 1] = str(replay_root)
        else:
            replay_argv[1:1] = ["--runs-dir", str(replay_root)]
        insert_at = replay_argv.index("--") if "--" in replay_argv else len(replay_argv)
        replay_argv[insert_at:insert_at] = ["--run-id", replay_id, "--json"]
        command = self.cli_command + replay_argv[1:]
        completed = subprocess.run(
            command,
            cwd=self.cli_cwd,
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            timeout=self.run_timeout,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr or completed.stdout)
        replay_summary = json.loads(completed.stdout)
        self.assertEqual(replay_summary["run_id"], replay_id)
        self.assertEqual(replay_summary["execution_status"], "succeeded")
        self.assertEqual(replay_summary["replay_of"], self.run_id)
        replay_dir = replay_root / replay_id
        self.assertNotEqual(replay_dir, self.run_dir)
        self.assertTrue(replay_dir.is_dir())
        replay_manifest = json.loads((replay_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(replay_manifest["replay_of"], self.run_id)
        self.assertEqual(replay_manifest["run_id"], replay_id)

        analyzed = subprocess.run(
            self.cli_command + ["analyze", str(replay_dir), "--json"],
            cwd=self.cli_cwd,
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            timeout=self.run_timeout,
        )
        self.assertEqual(analyzed.returncode, 0, analyzed.stderr or analyzed.stdout)
        replay_result = json.loads(analyzed.stdout)
        self.assertEqual(replay_result["verification_status"], "passed")
        self.assertEqual(
            replay_result["manifest"]["sha256"], sha256_file(replay_dir / "manifest.json")
        )
        for name in PINNED["variants"]:
            for quantity in ("Vm", "Cai"):
                self.assertEqual(
                    replay_result["variants"][name]["measurements"][quantity]["value"],
                    self.result["variants"][name]["measurements"][quantity]["value"],
                )
        self.assertEqual(tree_hashes(self.run_dir), original_hashes)
        # A CLI-started run with no result.json: get_run_result must generate it.
        (replay_dir / "result.json").unlink()
        with self.launch(replay_root) as client:
            generated = tool_data(client.contract.call(client, "get_run_result", {"run_id": replay_id}))
        self.assertIsInstance(generated, dict, generated)
        self.assertTrue(generated.get("generated_result"), generated)
        self.assertEqual(generated.get("verification_status"), "passed")
        self.assertTrue((replay_dir / "result.json").is_file())
        self.observed["replay"] = {
            "original_run_id": self.run_id,
            "replay_run_id": replay_id,
            "replay_dir": str(replay_dir),
            "replay_of": replay_manifest["replay_of"],
            "original_unchanged": True,
            "verification_status": replay_result["verification_status"],
            "replay_manifest_sha256": replay_result["manifest"]["sha256"],
            "cli_run_result_generated": generated.get("generated_result"),
        }
        self.save_json("replay-generated-result.json", generated)
        self.save_json("replay-cli.json", replay_summary)
        self.save_json("replay-result.json", replay_result)
        self.save_json("replay-original-hashes.json", original_hashes)
        self.save_json("replay-tree-hashes.json", tree_hashes(replay_dir))
        self.copy_evidence(replay_dir / "manifest.json", "replay-manifest.json")

    def test_06_partial_and_incomplete_results_are_truthful(self):
        self.require_run()
        partial_root = self.root / "partial-runs"
        shutil.copytree(self.run_dir, partial_root / self.run_id)
        partial_dir = partial_root / self.run_id
        (partial_dir / "sv_init" / "INIT.sv").unlink()
        (partial_dir / "result.json").unlink()

        with self.launch(partial_root) as client:
            no_result_raw = client.contract.call(client, "get_run_result", {"run_id": self.run_id})
            no_result = unwrap_result(tool_data(no_result_raw))
            no_result_blob = tool_error_blob(no_result_raw)
            if isinstance(no_result, dict) and "verification_status" in no_result:
                self.assertNotEqual(no_result.get("verification_status"), "passed")
                self.assertIn("INIT.sv", json.dumps(no_result))
            else:
                self.assertTrue(is_tool_error(no_result_raw), no_result_blob)
                self.assertTrue(
                    "result" in no_result_blob.lower()
                    or "manifest" in no_result_blob.lower()
                    or "INIT.sv" in no_result_blob,
                    no_result_blob,
                )

        analyzed = subprocess.run(
            self.cli_command + ["analyze", str(partial_dir), "--json"],
            cwd=self.cli_cwd,
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            timeout=self.run_timeout,
        )
        self.assertEqual(analyzed.returncode, 1, analyzed.stderr or analyzed.stdout)
        partial_result = json.loads(analyzed.stdout)
        self.assertEqual(partial_result["verification_status"], "failed")
        self.assertIn("INIT.sv", partial_result["verification"]["summary"])
        with self.launch(partial_root) as client:
            reported = unwrap_result(
                tool_data(client.contract.call(client, "get_run_result", {"run_id": self.run_id}))
            )
            self.assertEqual(reported.get("verification_status"), "failed")
            self.assertIn("INIT.sv", json.dumps(reported))

        incomplete_root = self.root / "incomplete-runs"
        shutil.copytree(self.run_dir, incomplete_root / self.run_id)
        incomplete_dir = incomplete_root / self.run_id
        incomplete_manifest = json.loads((incomplete_dir / "manifest.json").read_text(encoding="utf-8"))
        incomplete_manifest["execution_status"] = "failed"
        incomplete_manifest["failure"] = {"reason": "nonzero_exit", "stage": "tissue"}
        (incomplete_dir / "manifest.json").write_text(
            json.dumps(incomplete_manifest, indent=2) + "\n", encoding="utf-8"
        )
        incomplete = subprocess.run(
            self.cli_command + ["analyze", str(incomplete_dir), "--json"],
            cwd=self.cli_cwd,
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            timeout=self.run_timeout,
        )
        self.assertEqual(incomplete.returncode, 1, incomplete.stderr or incomplete.stdout)
        incomplete_result = json.loads(incomplete.stdout)
        self.assertEqual(incomplete_result["verification_status"], "incomplete")
        self.assertIn("execution is failed", incomplete_result["verification"]["summary"])
        with self.launch(incomplete_root) as client:
            reported = unwrap_result(
                tool_data(client.contract.call(client, "get_run_result", {"run_id": self.run_id}))
            )
            self.assertEqual(reported.get("verification_status"), "incomplete")
            self.assertIn("execution is failed", json.dumps(reported))
        self.observed["partial_evidence"] = {
            "missing_state_status": partial_result["verification_status"],
            "missing_state_summary": partial_result["verification"]["summary"],
            "incomplete_status": incomplete_result["verification_status"],
            "incomplete_summary": incomplete_result["verification"]["summary"],
        }
        self.save_json("partial-result.json", partial_result)
        self.save_json("incomplete-result.json", incomplete_result)

    def test_07_unsupported_inputs_are_actionable(self):
        cases = {}
        unsupported = self.contract.call(
            self.client, "plan_recipe", {"recipe_id": "not-a-recipe", "run_id": "ca05-bad"}
        )
        self.assertTrue(is_tool_error(unsupported), tool_error_blob(unsupported))
        self.assertIn("recipe", tool_error_blob(unsupported).lower())
        self.assertNotIn("Traceback", tool_error_blob(unsupported))
        cases["unsupported_recipe"] = tool_error_blob(unsupported)

        bad_run_id = self.contract.call(
            self.client, "run_recipe", {"recipe_id": "cell-to-tissue", "run_id": "../escape"}
        )
        self.assertTrue(is_tool_error(bad_run_id), tool_error_blob(bad_run_id))
        self.assertFalse((self.root / "escape").exists())
        cases["unsafe_run_id"] = tool_error_blob(bad_run_id)

        invalid_bcl = self.contract.call(
            self.client,
            "plan_recipe",
            {"recipe_id": "cell-to-tissue", "run_id": "ca05-bad-bcl", "bcl_ms": 0},
        )
        self.assertTrue(is_tool_error(invalid_bcl), tool_error_blob(invalid_bcl))
        self.assertIn("bcl", tool_error_blob(invalid_bcl).lower())
        self.assertFalse((self.runs_dir / "ca05-bad-bcl").exists())
        cases["invalid_bcl"] = tool_error_blob(invalid_bcl)

        for tool in ("get_run_status", "get_run_result"):
            missing = self.contract.call(self.client, tool, {"run_id": "does-not-exist"})
            self.assertTrue(is_tool_error(missing), tool_error_blob(missing))
            blob = tool_error_blob(missing)
            self.assertTrue(
                "manifest" in blob.lower() or "not found" in blob.lower() or "does-not-exist" in blob,
                blob,
            )
            self.assertNotIn("Traceback", blob)
            cases[f"{tool}_missing"] = blob
        self.observed["unsupported_inputs"] = cases
        self.save_json("unsupported-inputs.json", cases)

    def test_08_missing_prerequisites_are_actionable(self):
        missing_env = {
            "AUTOCARP_OPENCARP_ROOT": "/nonexistent/autocarp/opencarp",
            "AUTOCARP_CARPUTILS_PYTHON": "/nonexistent/autocarp/python",
            "AUTOCARP_CARPUTILS_SETTINGS": "/nonexistent/autocarp/settings.yaml",
        }
        missing_runs = self.root / "missing-runs"
        missing_runs.mkdir(parents=True, exist_ok=True)
        with self.launch(missing_runs, extra_env=missing_env) as client:
            environment = client.contract.call(client, "check_environment")
            environment_blob = tool_error_blob(environment)
            environment_data = tool_data(environment)
            detected = find_key(environment_data, "dependencies_detected")
            ready = find_key(environment_data, "ready")
            self.assertTrue(
                detected is False
                or ready is False
                or is_tool_error(environment)
                or "missing" in environment_blob.lower()
                or "not found" in environment_blob.lower(),
                environment_blob,
            )
            self.assertTrue(
                any(word in environment_blob.lower() for word in ("opencarp", "missing", "not found", "autocarp")),
                environment_blob,
            )
            plan = client.contract.call(
                client, "plan_recipe", {"recipe_id": "cell-to-tissue", "run_id": "ca05-missing"}
            )
            self.assertTrue(is_tool_error(plan), tool_error_blob(plan))
            plan_blob = tool_error_blob(plan)
            self.assertTrue(
                "opencarp" in plan_blob.lower() or "not found" in plan_blob.lower(),
                plan_blob,
            )
            self.assertNotIn("Traceback", plan_blob)
            recipes = tool_data(client.contract.call(client, "list_recipes"))
            self.assertTrue(contains_recipe(recipes, "cell-to-tissue"))
            evidence = {
                "environment": environment_blob,
                "plan": plan_blob,
                "server_alive_after_errors": True,
            }
        self.assertFalse((missing_runs / "ca05-missing").exists())
        self.observed["missing_prerequisites"] = evidence
        self.save_json("missing-prerequisites.json", evidence)

    def assert_result_only_response(
        self,
        raw,
        requested_id,
        run_dir,
        forbidden_run_id=None,
        *,
        manifest_should_exist=False,
    ):
        """A result-only directory must not yield a passing or misattributed result."""
        data = tool_data(raw)
        blob = tool_error_blob(raw)
        self.assertTrue(
            is_tool_error(raw) or (isinstance(data, dict) and data.get("ok") is False),
            blob,
        )
        payload = unwrap_result(data)
        self.assertIsInstance(payload, dict, blob)
        status = payload.get("verification_status")
        if status is not None:
            self.assertNotEqual(status, "passed", blob)
            self.assertIn(status, NON_PASSING_STATUSES, blob)
        self.assertEqual(payload.get("run_id"), requested_id, blob)
        self.assertIn(requested_id, blob)
        self.assertTrue(
            any(word in blob.lower() for word in ("manifest", "missing", "incomplete", "unverified")),
            blob,
        )
        manifest_path = payload.get("manifest_path")
        if manifest_path:
            self.assertEqual(Path(manifest_path).parent.name, requested_id, blob)
            self.assertEqual(Path(manifest_path).exists(), manifest_should_exist, manifest_path)
        result_path = payload.get("result_path")
        if result_path:
            self.assertEqual(Path(result_path).parent.name, requested_id, blob)
        if forbidden_run_id:
            forbidden_manifest = run_dir.parent / forbidden_run_id / "manifest.json"
            self.assertNotIn(str(forbidden_manifest), blob)
            for match in re.findall(r"[^\s\"']*manifest\.json", blob):
                self.assertNotIn(forbidden_run_id, match, blob)
        return payload

    def test_10_result_only_same_id_is_non_passing_and_preserves_artifacts(self):
        self.require_run()
        root = self.root / "result-only-same-id-runs"
        run_dir = root / self.run_id
        run_dir.mkdir(parents=True)
        shutil.copy(self.run_dir / "result.json", run_dir / "result.json")
        cached = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(cached["run_id"], self.run_id)
        self.assertEqual(cached["verification_status"], "passed")
        self.assertFalse((run_dir / "manifest.json").exists())
        before = tree_hashes(root)
        cached_bytes = (run_dir / "result.json").read_bytes()

        with self.launch(root) as client:
            raw = client.contract.call(client, "get_run_result", {"run_id": self.run_id})
            status_raw = client.contract.call(client, "get_run_status", {"run_id": self.run_id})
        payload = self.assert_result_only_response(raw, self.run_id, run_dir)
        self.assertTrue(is_tool_error(status_raw), tool_error_blob(status_raw))
        self.assertIn(self.run_id, tool_error_blob(status_raw))
        self.assertEqual(tree_hashes(root), before)
        self.assertEqual((run_dir / "result.json").read_bytes(), cached_bytes)
        evidence = {
            "requested_run_id": self.run_id,
            "cached_run_id": cached["run_id"],
            "response": payload,
            "status_response": tool_data(status_raw),
            "artifacts_unchanged": True,
        }
        self.observed["result_only_same_id"] = evidence
        self.save_json("result-only-same-id.json", evidence)

    def test_11_result_only_different_id_is_non_passing_and_preserves_artifacts(self):
        self.require_run()
        requested_id = "result-only-stale"
        root = self.root / "result-only-different-id-runs"
        run_dir = root / requested_id
        run_dir.mkdir(parents=True)
        shutil.copy(self.run_dir / "result.json", run_dir / "result.json")
        cached = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
        self.assertNotEqual(cached["run_id"], requested_id)
        self.assertEqual(cached["verification_status"], "passed")
        self.assertFalse((run_dir / "manifest.json").exists())
        before = tree_hashes(root)
        cached_bytes = (run_dir / "result.json").read_bytes()

        with self.launch(root) as client:
            raw = client.contract.call(client, "get_run_result", {"run_id": requested_id})
            status_raw = client.contract.call(client, "get_run_status", {"run_id": requested_id})
        payload = self.assert_result_only_response(
            raw, requested_id, run_dir, forbidden_run_id=cached["run_id"]
        )
        self.assertNotEqual(payload.get("run_id"), cached["run_id"])
        self.assertTrue(is_tool_error(status_raw), tool_error_blob(status_raw))
        self.assertIn(requested_id, tool_error_blob(status_raw))
        self.assertEqual(tree_hashes(root), before)
        self.assertEqual((run_dir / "result.json").read_bytes(), cached_bytes)
        evidence = {
            "requested_run_id": requested_id,
            "cached_run_id": cached["run_id"],
            "response": payload,
            "status_response": tool_data(status_raw),
            "artifacts_unchanged": True,
        }
        self.observed["result_only_different_id"] = evidence
        self.save_json("result-only-different-id.json", evidence)

    def test_12_malformed_manifest_is_actionable_and_preserves_cached_result(self):
        self.require_run()
        cases = {
            "malformed-json": b"{not json",
            "non-object-json": b"[]",
            "non-utf8": b"\xff\xfe\x00",
        }
        evidence = {}
        for label, manifest_bytes in cases.items():
            with self.subTest(case=label):
                root = self.root / f"malformed-manifest-{label}"
                run_dir = root / self.run_id
                run_dir.mkdir(parents=True)
                shutil.copy(self.run_dir / "result.json", run_dir / "result.json")
                (run_dir / "manifest.json").write_bytes(manifest_bytes)
                cached = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
                before = tree_hashes(root)
                cached_bytes = (run_dir / "result.json").read_bytes()
                with self.launch(root) as client:
                    raw = client.contract.call(
                        client, "get_run_result", {"run_id": self.run_id}
                    )
                payload = self.assert_result_only_response(
                    raw,
                    self.run_id,
                    run_dir,
                    forbidden_run_id=None,
                    manifest_should_exist=True,
                )
                self.assertIn("manifest", tool_error_blob(raw).lower())
                self.assertEqual(tree_hashes(root), before)
                self.assertEqual((run_dir / "result.json").read_bytes(), cached_bytes)
                evidence[label] = {
                    "cached_run_id": cached["run_id"],
                    "response": payload,
                    "artifacts_unchanged": True,
                }
        self.observed["malformed_manifest"] = evidence
        self.save_json("malformed-manifest.json", evidence)

    def test_09_stdout_is_protocol_only(self):
        self.assertEqual(self.client.protocol_errors, [])
        self.observed["stderr_tail"] = self.client.stderr_text[-2000:]
