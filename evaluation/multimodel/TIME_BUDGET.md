# CA-19 · Sensitivity to the agent time limit

Does a larger time allowance improve native Pi completion, and does the gap with Pi + AutoCARP change? The comparison measures finished workflows on a configured host. Simulator duration, timestep and scientific tolerances stay fixed.

| Known variant | Original seconds | Extended seconds |
|---|---:|---:|
| cell-550 | 300 | 450 |
| restitution-650 | 300 | 450 |
| slab-dx400 | 480 | 720 |
| organ-250 | 900 | 1350 |
| trace-real-window | 240 | 360 |
| workflow-tissue | 1200 | 1800 |

Run all six tasks once per model (Ergo and Gemma 4 31B) and arm (native and AutoCARP), including prior successes. Keep the alternating order, model configuration, plugin wheel, inputs, prompts, original graders, 120 tool calls and eight identical calls without progress. The manager selected the 1.5 multiplier and eight-hour outer budget. The 24 individual allowances sum to 5 h 42 min.

## Evidence and checks

The standalone runner imports the frozen evaluator on Spark. Before freezing a new root, it checks the original supervisor exit, all 12 pair receipts, all 24 primary records, clock, plan, source and aggregate hashes. Any completed baseline score is eligible. Never reuse a timed-out workspace or replace an earlier result.

Run the offline checks with `uv run --locked python -m unittest discover -s tests -p 'test_time_budget_comparison.py' -v`. The reviewed release binds the new script, the [request](../../control_center/stages/ca-19/time-budget/user-request.json), the baseline and the qualified candidate. The runner accepts `--freeze --root NEW --baseline PRIOR --loop PARENT --release FILE --release-sha256 SHA` followed by a single supervised `--run --root NEW`. Keep credentials, worker files and raw traces private.

## Interpretation

For each model and arm, report pass counts at both budgets, fail-to-pass and pass-to-fail counts, wall seconds and tool calls across all attempts and successful attempts, plus input, output and cache counts with coverage. Keep partial attempts and missing usage explicit. Compare the plugin minus native pass-rate gap at each budget. Check whether gains coincide with prior timeouts. With one fresh draw per slot, model randomness, cache state, machine load and condition order can also change outcomes. A new pass cannot establish what the previous agent would have done with extra time.
