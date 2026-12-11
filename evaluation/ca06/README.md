# CA-06 host acceptance evaluation

Independent, reproducible Codex and Pi acceptance for the pinned
cell-to-tissue workflow. The harness uses Python 3.12 and the standard library.

## What it checks

- **Discovery (separate from execution):** the six AutoCARP MCP tools are
  reported by the host's native MCP inventory, and the agent calls
  `list_recipes` successfully for `cell-to-tissue`.
- **Two fresh positive sessions per host:** the exact CA-06 prompt runs in a
  new workspace and run root. The harness records the transcript, run ID,
  manifest provenance, frame-zero Vm/Cai with units and artifact sources,
  saved-state hash/model/load evidence, and all 48 scientific checks.
- **Exact replay:** the command in the agent's final answer is executed
  with its supplied arguments through the installed CLI. The harness validates
  the command, source run, and destination before executing it directly. The replay
  must pass, have `replay_of` set to the original run, match the original
  measurements, and leave every original file hash unchanged. The verifier
  independently reads the original and replay IGB frames, state, and load log.
- **Missing prerequisite:** the same prompt runs with a deliberately absent
  simulator. The host must give an actionable setup diagnosis and produce no
  simulation output.
- **Incomplete output:** a copy of a real run has its manifest removed while
  the previously passing result stays in place. The host must report which
  run is incomplete and preserve the copy. For this case and missing
  prerequisites, the host uses MCP tools so the response reflects the
  configured server's evidence.
- **Unsupported request:** the prompt asks for the tenTusscher model. The host
  must explain the pinned scope and must not claim an unsupported run.

Raw transcripts and simulator outputs stay under `runs/`.

## Host spec

Follow the [clean-install guide](../../docs/hosts/codex-pi.md), then copy
`hosts.example.json` to a local `runs/` path and fill in the local installation details.

- `source_commit` identifies the checkout used to build the wheel.
- `wheel` points to the installed wheel archive whose digest is recorded with the case.
- `skill_source` points to the checkout's `.agents` directory, which supplies
  the researcher skill for each fresh workspace.
- `mcp_server` specifies the installed entry point and simulator environment.
  The harness sets `AUTOCARP_RUNS_DIR` per case.
- `codex` specifies the binary, model, local provider TOML, and provider name.
- `pi` specifies the binary, model, and path to the clean `models.json`.

For Codex, create a case-local provider file and use its absolute path as
`provider_config`. Set the URL to the same local Ergo endpoint used by Pi.

```toml
[model_providers.ergo-local]
name = "Ergo (local)"
base_url = "http://127.0.0.1:8000/v1"
wire_api = "responses"
```

The harness sets the per-case run directory, so the same spec can be reused
for repeated fresh sessions.

## Commands

Run from the AutoCARP checkout that contains this evaluation directory:

```bash
SPEC="$PWD/runs/ca-06-host-spec.json"
EVIDENCE="$PWD/runs/ca-06-host-acceptance"

# Discovery, tracked separately from simulation.
python evaluation/ca06/host_acceptance.py run-case --host codex \
  --case discovery --run-index 1 --spec "$SPEC" --evidence-root "$EVIDENCE"
python evaluation/ca06/host_acceptance.py run-case --host pi \
  --case discovery --run-index 1 --spec "$SPEC" --evidence-root "$EVIDENCE"

# Two fresh positive sessions per host.
for host in codex pi; do
  for n in 1 2; do
    python evaluation/ca06/host_acceptance.py run-case --host "$host" \
      --case positive --run-index "$n" --spec "$SPEC" --evidence-root "$EVIDENCE"
  done
done

# Failure cases.
for host in codex pi; do
  python evaluation/ca06/host_acceptance.py run-case --host "$host" \
    --case missing-prereq --run-index 1 --spec "$SPEC" --evidence-root "$EVIDENCE"
  python evaluation/ca06/host_acceptance.py run-case --host "$host" \
    --case incomplete --run-index 1 --spec "$SPEC" --evidence-root "$EVIDENCE" \
    --source-run /path/to/a/real/run
  python evaluation/ca06/host_acceptance.py run-case --host "$host" \
    --case unsupported --run-index 1 --spec "$SPEC" --evidence-root "$EVIDENCE"
done

python evaluation/ca06/host_acceptance.py summarize --evidence-root "$EVIDENCE"
```

`summarize` writes `summary.json` and an HTML index with links to the evidence
for each case. Each retry uses a new run index so earlier attempts stay available.

## Evidence layout

```
runs/ca-06-host-acceptance/
  spec.json
  summary.json
  index.html
  <host>/<case>-<n>/
    prompt.txt
    host.json                 # version, model, transport, source commit
    events.jsonl              # raw host transcript
    stderr.log
    exit.txt
    transcript-summary.json   # parsed final answer and tool calls
    mcp-list.json             # native host inventory in discovery cases
    discovery.json            # independent discovery checks
    verification.json         # independent checks
    simulations/<run-id>/     # original run, preserved
    replay-command.txt        # exact command from the agent
    replay-argv.json          # validated replay arguments actually executed
    analyze-argv.json         # validated analysis arguments actually executed
    replay-stdout.log
    replay-stderr.log
    analyze-stdout.log
    analyze-stderr.log
    hashes-before.json
    hashes-after.json
```

## Locked test suite

Run after any tracked change:

```bash
uv run --locked python -m unittest discover -s tests -v
```
