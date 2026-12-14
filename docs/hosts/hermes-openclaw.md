# AutoCARP in Hermes Agent and OpenClaw

Both hosts discovered the shared researcher skill and six AutoCARP stdio tools
on macOS. Use the same [isolated wheel installation](codex-pi.md) and
[pinned simulator environment](../reference/cell-to-tissue.md) as the other
hosts. Run these commands on the machine that can execute openCARP and access
the run directory.

## Hermes Agent

The discovery test used the source tagged
[`v1.0.2`](https://github.com/NousResearch/hermes-agent/releases/tag/v1.0.2)
at `750c82d8c6ea29fe0d431cd71d4baef86692eb64`, installed with the upstream
lockfile, Python 3.14, and the `mcp` extra. The source archive's CLI identifies
itself as `vunknown`, so the test records the source revision.

Set `HERMES_HOME` to an absolute directory inside a fresh case under
`runs/`. Copy the canonical `.agents/skills/autocarp-researcher` directory to
`$HERMES_HOME/skills/autocarp-researcher`. Use this shape for
`$HERMES_HOME/config.yaml`, with the paths and endpoint from your installation.

```yaml
model:
  default: ergo
  provider: custom
  base_url: http://127.0.0.1:8000/v1
  api_mode: codex_responses
  api_key: local-ergo
mcp_servers:
  autocarp:
    command: /absolute/path/to/venv/bin/autocarp-mcp
    args: []
    env:
      AUTOCARP_RUNS_DIR: /absolute/path/to/case/simulations
      AUTOCARP_OPENCARP_ROOT: /absolute/path/to/opencarp
      AUTOCARP_CARPUTILS_PYTHON: /absolute/path/to/carputils/bin/python
      AUTOCARP_CARPUTILS_SETTINGS: /absolute/path/to/settings.yaml
```

Run `hermes skills list` and `hermes mcp test autocarp`. In the pilot,
the skill showed as enabled and the native connection reported six tools.
The agent also called `list_recipes` through local Ergo in a completed turn
using the `skills,mcp-autocarp` toolsets. The local records are under
`runs/ca-07-hosts/hermes/cases/discovery/`.

### CA-07 acceptance adapter

`evaluation/ca07/hermes_acceptance.py` reuses CA-06's case definitions and
independent verifier. It copies the current `.agents/skills/autocarp-researcher`
into a fresh `$HERMES_HOME/skills`, writes a case-local `config.yaml`, and
starts `hermes chat --format stream-json` with the `skills,mcp-autocarp`
toolsets and the local Ergo provider. Each child process gets its own
`HERMES_HOME` and starts with the case configuration. The example spec is
`evaluation/ca07/hermes.example.json`.

```bash
SPEC="$PWD/runs/ca-07-hermes-spec.json"
EVIDENCE="$PWD/runs/ca-07-hermes-acceptance"

python -m evaluation.ca07.hermes_acceptance run-case --host hermes \
  --case discovery --run-index 1 --spec "$SPEC" --evidence-root "$EVIDENCE"
python -m evaluation.ca07.hermes_acceptance run-case --host hermes \
  --case positive --run-index 1 --spec "$SPEC" --evidence-root "$EVIDENCE"
python -m evaluation.ca07.hermes_acceptance run-case --host hermes \
  --case missing-prereq --run-index 1 --spec "$SPEC" --evidence-root "$EVIDENCE"
python -m evaluation.ca07.hermes_acceptance run-case --host hermes \
  --case incomplete --run-index 1 --spec "$SPEC" --evidence-root "$EVIDENCE" \
  --source-run /path/to/a/real/run
python -m evaluation.ca07.hermes_acceptance run-case --host hermes \
  --case unsupported --run-index 1 --spec "$SPEC" --evidence-root "$EVIDENCE"
python -m evaluation.ca07.hermes_acceptance summarize --evidence-root "$EVIDENCE"
```

Hermes v1.0.2 caps each stream-json `tool_result.output` at 5000 characters
and appends `...`, including when the terminal `result` has `exit_code: 0`.
The adapter therefore treats the terminal result's exit code as the completion
signal and recovers only complete top-level fields from a truncated MCP
payload, marking that payload `truncated`. The shared verifier reads the run manifest, result, IGB frames,
saved state, and load log independently, and executes the agent's exact replay
command before accepting a positive case.

## OpenClaw

The discovery test used OpenClaw `2026.12.8` (`d62c572`) and Node
`24.22.1`. Set `OPENCLAW_STATE_DIR` and `OPENCLAW_CONFIG_PATH` to a fresh
profile and its `openclaw.json`. Copy the same skill directory to
`<workspace>/skills/autocarp-researcher`. Configure the workspace, local
Responses provider, and stdio server in that profile.

```json
{
  "agents": {
    "defaults": {
      "workspace": "/absolute/path/to/case/workspace",
      "model": {"primary": "ergo-local/ergo"}
    }
  },
  "models": {
    "mode": "replace",
    "providers": {
      "ergo-local": {
        "baseUrl": "http://127.0.0.1:8000/v1",
        "api": "openai-responses",
        "apiKey": "local-ergo",
        "models": [{
          "id": "ergo", "name": "Local Ergo", "reasoning": true,
          "input": ["text"], "contextWindow": 65536, "maxTokens": 8192
        }]
      }
    }
  },
  "tools": {
    "profile": "coding",
    "deny": ["exec", "write", "edit", "apply_patch", "browser", "web_search",
      "web_fetch", "sessions_spawn"]
  },
  "mcp": {
    "servers": {
      "autocarp": {
        "transport": "stdio",
        "command": "/absolute/path/to/venv/bin/autocarp-mcp",
        "args": [],
        "env": {
          "AUTOCARP_RUNS_DIR": "/absolute/path/to/case/simulations",
          "AUTOCARP_OPENCARP_ROOT": "/absolute/path/to/opencarp",
          "AUTOCARP_CARPUTILS_PYTHON": "/absolute/path/to/carputils/bin/python",
          "AUTOCARP_CARPUTILS_SETTINGS": "/absolute/path/to/settings.yaml"
        }
      }
    }
  }
}
```

Run `openclaw config validate`, `openclaw skills info autocarp-researcher`,
and `openclaw mcp probe autocarp --json`. In the pilot, the skill was visible
to the model and the native MCP probe reported six server tools. The local
records are under `runs/ca-07-hosts/openclaw/cases/discovery/`. The
[OpenClaw MCP guide](https://docs.openclaw.ai/tools/mcp) describes tool policy
and connection scope. For a gateway deployment, the paths in the config
must be valid on the gateway host.

In the case workspace, add this instruction to `AGENTS.md` before running
the shared prompts.

> Use the configured AutoCARP run evidence. If the requested configuration
> is unsupported, report the supported scope and stop. Ask before starting
> any simulation with substituted inputs.

Start each case with its own workspace, profile, and run directory. For the
embedded run, use the case config and explicit provider.

```bash
PROMPT="Compare default tissue initialization with initialization from a paced cell's saved state. Verify the handoff, explain the measured difference, and give me a command to replay the comparison."
openclaw agent exec --config "$OPENCLAW_CONFIG_PATH" --state-dir "$OPENCLAW_STATE_DIR" \
  --cwd "$CASE/workspace" --model ergo-local/ergo --code-mode direct \
  --local-model-lean --thinking off --timeout 200 --json "$PROMPT" > "$CASE/events.json"
```

OpenClaw passed discovery, two simulations and agent-issued replays, and all
three failure cases. Its first unsupported-model attempt substituted the
supported model and started a simulation. The retry used the workspace
instruction above and stopped without running a simulation. Hermes and
OpenClaw both retrieved a verified result by ID in a fresh session. See
`runs/ca-07-hosts/openclaw/cases/` and `runs/ca-07-hosts/hermes/cases/`.
