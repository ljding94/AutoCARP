# CA-19 final-candidate continuation

This experiment-specific controller lets the reviewed Spark job continue while
the manager's laptop is offline. It follows trace–reflect–revise–verify iteration
inspired by [GEPA](https://arxiv.org/abs/2507.19457), not the full GEPA optimizer.
Engineering changes and interpretation remain manager-reviewed. The controller
does not generate patches, alter a grader or help an active actor.

`ca19_continuation.py` requires a SHA-bound policy and the exact final candidate
`45d6cdf`, wheel, private model spec, original plan/start records, qualification
scripts and receipts. It imports the frozen evaluator `51bc6b0` rather than a
moving product checkout. The checked-in files reproduce the reviewed script
bytes; their draft header alone grants no execution authorization.

The approved sequence is:

1. Require all eight C2 attempts to close with intact inputs and cleanup. Bind
   every result in a reflection, with explicit scope for which closed traces
   were manually reviewed and which later outcomes were only machine-bound.
2. Verify completed builder/validator jobs and all four source/wheel-bound real
   scientific gates. `verify-existing` mode never reruns those simulations.
3. Register candidate03 once and run the same eight diagnostic attempts through
   the unchanged evaluator, including its required candidate regression suite.
4. Stop if fewer than seven pass, either sentinel fails, or integrity is unclear.
   A passing fixed predicate permits only the separately frozen paired study.

`ca19_paired_confirmation.py` reserves that study under the original loop lock,
blocking both a second winner and the old unstarted revised-only confirmation.
It measures six reserved **known** variants × two models × native/revised arms,
one attempt per combination, alternating arm order by task. This supersedes the
unstarted twelve-attempt revised-only confirmation; it changes no existing
prompt, grader, scientific threshold, case budget or historical result.

Every phase shares the original absolute six-hour deadline. There is no fourth
candidate, case retry, model fallback or clock reset. Explicit STOP files block
new phases. Interrupted phases and unclear cleanup stop for inspection. A full
pair must fit its original case budgets plus overhead before it starts.

Original primary verdicts remain unchanged. Separately labeled orchestration
groups retain partial attempts and missing-verdict failures. Reports include
token/cache completeness, tool calls and elapsed time across failures as well
as successes. Dollar/GPU and unavailable control-plane costs remain unknown.
Known correlated variants and one attempt per combination support descriptive
comparison, not unseen-task generalization or an independent-problem significance
claim. The historical 36/54 versus 17/54 experiment remains separate.

Check the reviewed policy before using the same invocation with `--run`:

```sh
python evaluation/multimodel/ca19_continuation.py \
  --policy /private/approved-policy.json --policy-sha256 EXACT_REVIEWED_SHA --check
```

The no-model controller and paired-wrapper tests use synthetic execution and real
evaluator helpers. On another checkout, set `AUTOCARP_EVALUATOR_SOURCE` and, if
needed, `AUTOCARP_CONTINUATION_SCRIPT` / `AUTOCARP_PAIRED_SCRIPT`. Invoke each test
file directly to avoid module-name conversion through dotted run directories:

```sh
python /absolute/tests/test_ca19_continuation.py -v
python /absolute/tests/test_ca19_paired_confirmation.py -v
```

Keep private specs and raw logs in `runs/`. Public qualification receipts,
source-identical figures/reports and per-attempt costs are linked from the
[control center](../../control_center/stages/ca-19/swarm/index.html).
