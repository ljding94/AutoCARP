# Cell-to-tissue with an agent

This runnable example uses the verified AutoCARP recipe. An agent compares
default tissue initialization with a paced cell's saved state and explains
the measured Vm/Cai differences. The pinned upstream tutorial, simulator
revisions, units, and numerical tolerances are recorded in the
[reference](../../docs/reference/cell-to-tissue.md).

## Use your agent interactively

Follow the [host setup guides](../../README.md#use-with-an-agent) to install
the researcher skill and MCP server. Configure the supported openCARP and
carputils environment. Start a fresh agent session and paste
[prompt.md](prompt.md).

Inspect the returned run ID, execution and scientific verification statuses,
measurement sources, and saved-state evidence. Ask the agent to execute the replay
with a fresh run ID and analyze it using the same AutoCARP installation.

## Reproduce with Pi and local Ergo

The [Pi setup guide](../../docs/hosts/codex-pi.md#4-pi-clean-profile-and-native-stdio-mcp)
documents the tested host configuration. Prepare a local host spec using the
[evaluation instructions](../../evaluation/ca06/README.md#host-spec) and
[example spec](../../evaluation/ca06/hosts.example.json). Set the installed
wheel and commit, skill source, simulator environment, and Pi models.json
path. The Pi model should be `ergo-local/ergo` with the local Ergo endpoint.
Keep this machine-specific spec under `runs/`.

From the repository root, run:

```bash
bash examples/cell-to-tissue/run-pi.sh /absolute/path/to/host-spec.json
```

The wrapper uses the existing acceptance harness and its standard positive
prompt, reproduced in prompt.md. It starts a fresh Pi session with the
researcher skill and AutoCARP MCP tools. The harness independently checks
the output files and executes the replay supplied by the agent.

Each invocation creates a fresh `runs/example-cell-to-tissue-pi.XXXXXX/`
directory. The spec selects the installed AutoCARP build being evaluated.
The harness records its commit and wheel hash, plus host/model versions.
A nonzero wrapper exit indicates an unsuccessful run or verification.

## Review the artifacts

Open `index.html` in the printed evidence directory.

| Artifact | Contents |
| --- | --- |
| `summary.json`, `index.html` | Evaluation outcome and links to evidence |
| `pi/positive-1/prompt.txt` | Exact request sent to the agent |
| `pi/positive-1/host.json` | Installed build, host/model, and execution configuration |
| `pi/positive-1/events.jsonl` | Recorded agent conversation and tool calls |
| `pi/positive-1/transcript-summary.json` | Parsed agent answer and tool trace |
| `pi/positive-1/verification.json` | Independent scientific and replay checks |
| `pi/positive-1/simulations/<run-id>/` | Original and replay manifests, results, state, logs, and Vm/Cai outputs |
| `pi/positive-1/hashes-before.json`, `hashes-after.json` | Original file preservation evidence |

A passing example requires the original and replay to pass all 48 scientific
checks, the state file to be loaded correctly, and the original files to
retain their hashes. Missing prerequisites or agent failures remain visible
in the evidence directory.

Figure generation and a final PDF report are planned additions to this
walkthrough. The current outputs support inspection of the verified
initialization comparison.
