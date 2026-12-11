# AutoCARP in OpenCode

This setup targets OpenCode **1.14.28** on the machine that runs openCARP.
The evaluation uses the installed AutoCARP wheel, the shared researcher
skill, and a local Ergo endpoint that speaks OpenAI Responses.

## Set up a clean workspace

1. Follow sections 1 and 2 of the [wheel installation guide](codex-pi.md).
   Keep the wheel archive, virtual environment, and locked constraints.
2. Copy [the example specification](../../evaluation/ca07/opencode.example.json)
   into `runs/ca-07-opencode-spec.json`. Fill in absolute paths for the wheel,
   installed server, skill source, and pinned simulator. Set `source_commit`
   to the Git revision used to build the wheel. Set `opencode.base_url` to the
   local Ergo endpoint, including its API prefix such as `/v1`.
3. From the checkout, run the native discovery case. The driver generates a
   project-local `opencode.json`, installs the shared skill into
   `.opencode/skills/autocarp-researcher/`, and uses a separate XDG profile for
   each case. Both the main and small model resolve to local Ergo.

```bash
SPEC="$PWD/runs/ca-07-opencode-spec.json"
EVIDENCE="$PWD/runs/ca-07-opencode"
uv run --locked python -m evaluation.ca07.opencode_acceptance run-case \
  --host opencode --case discovery --spec "$SPEC" --evidence-root "$EVIDENCE"
```

The case records the OpenCode MCP connection, the tool count reported by
OpenCode, the tool names returned by the same installed stdio server, and
the agent's successful `list_recipes` call. OpenCode v1 uses the
`provider` and `mcp` settings described in its
[provider](https://opencode.ai/v1/docs/providers/) and
[MCP](https://opencode.ai/v1/docs/mcp-servers/) guides.

## Run and replay the comparison

```bash
uv run --locked python -m evaluation.ca07.opencode_acceptance run-case \
  --host opencode --case positive --run-index 1 \
  --spec "$SPEC" --evidence-root "$EVIDENCE"
uv run --locked python -m evaluation.ca07.opencode_acceptance summarize \
  --evidence-root "$EVIDENCE"
```

Open `$EVIDENCE/index.html` in Safari. Each case has a transcript, and each
successful simulation links its original and replay results. The shared
verifier reads the original and replay IGB and saved-state artifacts and
records the hashes of the original files before and after replay. To run the
agent's replay by hand, use the installed `autocarp` on your PATH and the
command in `replay-command.txt`.

For the complete host matrix, run `positive` again with `--run-index 2`,
then run `missing-prereq`, `incomplete`, and `unsupported`. Pass the
positive run's directory to `--source-run` for the incomplete case. Keep
separate attempt numbers when retrying a case.
