# Separate user-accepted comparison

The user accepted C3's 6/8 development result as sufficient to freeze the product.
The earlier requirement of 7/8 plus both sentinels remains failed. Its controller,
records, candidate pool, reservation and clock remain unchanged.

`accepted_comparison.py` starts a distinct post-selection comparative pilot:
six previously listed known original variants × Ergo/Gemma × native/revised,
one attempt per combination, 24 total. The final all-model study remains separate.
This pilot scores workflow completion on a configured simulator host, rather than
plugin installation or openCARP setup.

It imports frozen evaluator `51bc6b0` and uses frozen product `45d6cdf`, its exact
wheel/spec, original task prompts, scientific graders and per-case budgets.
Per-model settings match across arms; native skill/MCP exclusion and access probes
remain in the original runner. Arm order alternates by task. No actor receives
manual assistance, a case retry or an updated product.

A manager-reviewed release binds the new root, script, user acceptance, exact
six-of-eight parent outcomes, regression receipt and all four real qualification
gates. Freeze requires the external release SHA. Its adjacent one-root claim
prevents accidental reuse. Internal workers require one-use authorization.

```sh
python /absolute/accepted_comparison.py --freeze --root /new/comparison \
  --loop /completed/development --candidate 03 \
  --release /private/release.json --release-sha256 REVIEWED_SHA
python /absolute/accepted_comparison.py --run --root /new/comparison
```

The manager-selected six-hour cap starts with the first run. Its new clock is
sealed; interrupted progress or missing/tampered clocks never silently restart
it. Full pairs must fit their original case budgets plus overhead. STOP files,
unclosed attempts or unclear cleanup stop progression. Parent evidence is read
without creating a new parent reflection or confirmation reservation.

`aggregate.json` preserves original recorded primary verdicts. Separately labeled
orchestration validity includes incomplete pairs and their partial costs. Saved
summaries are hash bound before reuse. Every final state attempts a summary PDF,
including incomplete runs; rendering failure preserves JSON and the original
execution failure. Reports state observed/planned counts and unattempted slots.

Inspect all failures, per-model full-cohort and success-only time/tools, token and
cache coverage, and exact saved figures/reports. Missing usage and monetary/GPU
costs remain unknown. Actor wall time is not simulator or GPU time. Known tasks
and post-selection admission do not establish unseen generalization or statistical
significance. The historical 36/54 versus 17/54 experiment remains separate;
66.7% and this development panel's 75% are not a direct improvement estimate.

[Current plan, acceptance and status](../../control_center/stages/ca-19/comparison/index.html)
and `tests/test_accepted_comparison.py` provide the inspectable protocol and
no-model acceptance/clock/isolation/cost checks. Keep private profiles, worker
authorizations and raw logs outside Git.
