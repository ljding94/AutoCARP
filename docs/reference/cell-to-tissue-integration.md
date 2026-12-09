# Integrated cell-to-tissue demo (CA-03 and CA-04)

A clean checkout of `4cd77b805901c2ca9c08cf7e26dc44223ee7e97d` ran and replayed
the pinned comparison on macOS arm64 with openCARP v20.0. The scientific
validator consumed each runner-generated manifest directly. Both runs passed
48 scientific checks. All 46 original files, including the manifest and the
scientific result, retained their SHA-256 hashes after replay.

| Initialization | Frame-zero voltage (mV) | Frame-zero calcium (µM) |
| --- | ---: | ---: |
| Default | −86.926865 | 0.300000 |
| Saved cell state | −85.710297 | 0.172033 |

The tissue values were uniform across 2,601 nodes and were within 0.001 mV
and 0.0001 µM of the reference values. The saved-state run's
`sv_init/tissue/parameters.par` names `INIT.sv` and
`sv_init/stdout.log` confirms that openCARP loaded it. A separate copy
with `INIT.sv` removed returned exit 1 and identified the missing artifact.

## Inspect the recorded run

On the verification machine, open `runs/ca-03-ca-04-integration/index.html`.
The report links the original and replay manifests and results, the failed
handoff, the test log, and `review.json` with exact commands and original
file hashes. The original run ID is `reference-run` and the replay ID is
`reference-replay`. Raw output stays in the local `runs/` directory.

The independent reviewer recorded a PASS on `b5901fe46b5f228914b7333e449eaa3836020d45`
in `runs/ca-03-ca-04-reviewer/review-summary.json`. The independent clean checkout
passed all 70 tests with openCARP enabled. `reviewer-run` and `reviewer-replay`
each passed 48 scientific checks and confirmed the simulator loaded `INIT.sv`.
Removing that file from a separate copy returned exit 1 on `sv_init.state.present`.
The original 46 files retained their hashes through both checks. The reviewer
recorded commands in `runs/ca-03-ca-04-reviewer/commands.txt` and the simulator
versions in `runs/ca-03-ca-04-reviewer/environment.txt`.

## Reproduce on the reference machine

From a clean checkout, source the [pinned environment](cell-to-tissue.md#pinned-environment).
The initial run uses the simulator interpreter and settings explicitly.
Use a new run directory to preserve existing evidence.

```sh
source "$HOME/opencarp-v20.0/env.sh"
mkdir -p runs
review_dir=$(mktemp -d "$PWD/runs/cell-to-tissue-review.XXXXXX")
uv run --locked autocarp run --runs-dir "$review_dir" --run-id reference-run \
  --opencarp-root "$OPENCARP_ROOT" \
  --carputils-python "$HOME/opencarp-v20.0/venv_carputils/bin/python" \
  --carputils-settings "$HOME/.config/carputils/settings.yaml"
uv run --locked autocarp analyze "$review_dir/reference-run"
uv run --locked autocarp replay reference-run --runs-dir "$review_dir" --run-id reference-replay
uv run --locked autocarp analyze "$review_dir/reference-replay"
```

The clean-checkout suite also passed all 70 tests with `AUTOCARP_INTEGRATION=1`
and the reference paths set. This verifies the pinned single-rank
Drouhard–Roberge case. See the [reference environment](cell-to-tissue.md#pinned-environment)
for the simulator, carputils, and tutorial revisions.
