#!/bin/bash
# Required project suite against the configured execution host.
set -euo pipefail
autocarp_base=${1:?Pass the absolute AutoCARP deployment directory}
cd "$autocarp_base/repo"
. "$autocarp_base/runtime/env.sh"
export AUTOCARP_INTEGRATION=1 AUTOCARP_MCP_INTEGRATION=1
export AUTOCARP_MCP_COMMAND="$autocarp_base/repo/.venv/bin/python -m autocarp.mcp_server"
export AUTOCARP_MCP_CWD="$autocarp_base/repo"
export AUTOCARP_CLI_CWD="$autocarp_base/repo"
export AUTOCARP_CA05_EVIDENCE_DIR
AUTOCARP_CA05_EVIDENCE_DIR=$(mktemp -d "$autocarp_base/runs/ca11-mcp-tests.XXXXXX")
"$autocarp_base/runtime/bootstrap/bin/uv" run --locked python -m unittest discover -s tests -v
