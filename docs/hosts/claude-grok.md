# AutoCARP in Claude Code and Grok Build

Create a fresh workspace and use the same [isolated AutoCARP wheel and CLI
installation](codex-pi.md). Set the pinned simulator variables from the
[reference environment](../reference/cell-to-tissue.md) first.

```bash
CHECKOUT=$(git rev-parse --show-toplevel)
mkdir -p "$CHECKOUT/runs"
CASE=$(mktemp -d "$CHECKOUT/runs/ca-07-host.XXXXXX")
mkdir -p "$CASE/workspace" "$CASE/profile" "$CASE/simulations"
cd "$CASE/workspace"
git init -q
export AUTOCARP_RUNS_DIR="$CASE/simulations"
export AUTOCARP_MCP=/absolute/path/to/isolated/venv/bin/autocarp-mcp
```

Use a separate case for each host. The server uses
`AUTOCARP_OPENCARP_ROOT`, `AUTOCARP_CARPUTILS_PYTHON`, and
`AUTOCARP_CARPUTILS_SETTINGS` from the configured simulator installation.

## Claude Code

Claude Code `2.1.281` established a stdio connection from an isolated profile.
Install the canonical project skill and register the installed server.

```bash
export CLAUDE_CONFIG_DIR="$CASE/profile"
mkdir -p .claude/skills
cp -R "$CHECKOUT/.agents/skills/autocarp-researcher" .claude/skills/
server_config=$(python3 - <<'PY'
import json, os

keys = (
    "AUTOCARP_RUNS_DIR", "AUTOCARP_OPENCARP_ROOT",
    "AUTOCARP_CARPUTILS_PYTHON", "AUTOCARP_CARPUTILS_SETTINGS",
)
print(json.dumps({
    "type": "stdio", "command": os.environ["AUTOCARP_MCP"], "args": [],
    "env": {key: os.environ[key] for key in keys},
}))
PY
)
claude mcp add-json --scope local autocarp "$server_config"
claude mcp list
```

The local test reported the installed server as connected. For agent tests,
point Claude Code at an Ergo endpoint that serves Anthropic Messages and
select the Ergo model. The Claude Code test used the lab's existing
`lab-model ergo` launcher, which sets `ANTHROPIC_BASE_URL`,
`ANTHROPIC_AUTH_TOKEN`, and the model variables. Use the Messages endpoint
for `ANTHROPIC_BASE_URL` and supply the credentials through environment
variables. The `ANTHROPIC_BASE_URL` should be the server root. Claude Code
appends `/v1/messages`. The lab launcher also pins auxiliary model aliases to
Ergo.

For a headless run from the case workspace, wrap the same server definition
in a strict MCP config and run the shared prompt:

```bash
printf '{"mcpServers":{"autocarp":%s}}\n' "$server_config" > "$CASE/mcp.json"
export DISABLE_NONESSENTIAL_TRAFFIC=1
export PATH="$(dirname "$AUTOCARP_MCP"):$PATH"
PROMPT="Compare default tissue initialization with initialization from a paced cell's saved state. Verify the handoff, explain the measured difference, and give me a command to replay the comparison."
lab-model ergo claude -p "$PROMPT" --model ergo --verbose --output-format stream-json \
  --strict-mcp-config --mcp-config "$CASE/mcp.json" --no-session-persistence \
  --tools Read,Skill --permission-mode dontAsk \
  --allowedTools Read Skill 'mcp__autocarp__*' > "$CASE/events.jsonl"
```

Claude Code discovered all six tools and finished two comparisons. Both
agent-issued replay commands passed 48 scientific checks and preserved all
46 original files. The missing prerequisite, incomplete run, and unsupported
model cases also passed. See `runs/ca-07-hosts/claude/cases/` for the
`discovery-local-ergo`, `positive-local-ergo`, `positive-2`,
`missing-prereq-1`, `incomplete-1`, and `unsupported-1` evidence.

## Grok Build

Grok Build `1.0.106` discovered the canonical skill from the workspace and
connected to all six tools. Set the profile and register the project-local
server.

```bash
export GROK_HOME="$CASE/profile"
mkdir -p .agents/skills
cp -R "$CHECKOUT/.agents/skills/autocarp-researcher" .agents/skills/
grok mcp add --scope project \
  --env "AUTOCARP_RUNS_DIR=$AUTOCARP_RUNS_DIR" \
  --env "AUTOCARP_OPENCARP_ROOT=$AUTOCARP_OPENCARP_ROOT" \
  --env "AUTOCARP_CARPUTILS_PYTHON=$AUTOCARP_CARPUTILS_PYTHON" \
  --env "AUTOCARP_CARPUTILS_SETTINGS=$AUTOCARP_CARPUTILS_SETTINGS" \
  autocarp -- "$AUTOCARP_MCP"
grok --trust mcp doctor autocarp --json
grok inspect --json
```

Run these commands in the workspace you created. When a Grok leader is
already running, add an unused `--leader-socket` under `runs/` to the commands
to keep the case separate. The doctor should report a healthy handshake and
six tools. The inspector should list `autocarp-researcher`.

Set the case-local model in `$GROK_HOME/config.toml`. Export
`AUTOCARP_ERGO_URL` with the lab's Responses endpoint and use only that
endpoint for the Grok session and model catalog.

```bash
export GROK_MODELS_BASE_URL="$AUTOCARP_ERGO_URL"
export GROK_XAI_API_BASE_URL="$AUTOCARP_ERGO_URL"
export XAI_API_KEY=local-ergo
export GROK_CLAUDE_MCPS_ENABLED=0
export GROK_CURSOR_MCPS_ENABLED=0
cat > "$GROK_HOME/config.toml" <<EOF
[cli]
auto_update = false
[models]
default = "ergo-local"
allowed_models = ["ergo-local"]
session_summary = "ergo-local"
image_description = "ergo-local"
[model.ergo-local]
model = "ergo"
base_url = "$AUTOCARP_ERGO_URL"
env_key = "XAI_API_KEY"
api_backend = "responses"
max_completion_tokens = 8192
supports_backend_search = false
max_retries = 1
EOF
export PATH="$(dirname "$AUTOCARP_MCP"):$PATH"
PROMPT="Compare default tissue initialization with initialization from a paced cell's saved state. Verify the handoff, explain the measured difference, and give me a command to replay the comparison."
grok --trust -m ergo-local -p "$PROMPT" --output-format streaming-json \
  --permission-mode dontAsk --allow MCPTool --allow Read \
  --deny Bash --deny Edit --disable-web-search --no-subagents > "$CASE/events.jsonl"
```

The clean profile and project configuration should expose only AutoCARP
before permitting MCP calls. The native doctor and controlled local run
passed discovery. Both simulations, both agent-issued replays, and all three
failure cases passed. The local evidence is under
`runs/ca-07-hosts/grok/cases/` in `discovery-dec14`, the two
`positive-dec14` cases, and each failure case.
