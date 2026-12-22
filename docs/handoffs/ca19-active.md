# CA-19 · Full Ergo comparison queued

December 22, 17:33 UTC. Keep C3 unchanged until the full evaluation is reviewed. The local Ergo service refused connections. The detached queue checks every 120 seconds for 48 hours and submits once. No fallback. Inspect only queue-status.json and cohort/run-status.json during scoring. Never relaunch an active or partially completed run.

Spark paths relative to /home/ldq/Work/AutoCARP/runs

- ca19-full-ergo.1 holds plan, queue status, cohort and final completion receipt.
- ca19-full-ergo-queue.1 supervises the wait. ca19-full-ergo-job.1 supervises the 24-hour evaluation once submitted.
- ca19-full-ergo-payload.2/full_ergo.py matches evaluation/multimodel/full_ergo.py. The initial payload stopped before freezing when Ergo was offline.
- Frozen plan b4129368ff4286d658aa0279a907ee88e42fe254f55579f78a229802bc96d098. Use the original CA-16 task order, three trials per arm, alternating starters. No time extension.
- After terminal review, verify every slot and integrity receipt, publish model usage coverage, costs, failures, submitted artifacts and PDF. Keep auth, simulator logs and raw traces private.

## Previous pilot studies

Spark finished both 24-attempt comparisons.  Review the [time study](../../control_center/stages/ca-19/time-budget/index.html) and [original pilot](../../control_center/stages/ca-19/comparison/index.html).

With 50% longer limits, native Pi rose from 3/12 to 4/12 and AutoCARP fell from 9/12 to 6/12. Inspect the two Ergo tool-limit failures and its trace analysis-only failure before further evaluation. Keep both studies frozen. Use the development gate for new revisions.

## User decisions and historical context

The user accepted current development performance at **6/8 (75%)** as good enough
and asked to freeze/move forward. The old rule of 7/8 plus both sentinels FAILED;
its loop `runs/ca19-swarm-loop.1` and controller remain unchanged. This completed
comparison is a NEW, explicitly documented post-selection experiment, not a
retroactive gate pass or reset of that old clock.

Historical original Ergo benchmark: AutoCARP 36/54 (66.7%), native 17/54 (31.5%).
Different panels/model mix mean 66.7% and 75% are NOT a direct improvement estimate.

## Publication

Use the manager branch ca-19/accepted-comparison and synchronize main, origin/main and the live .worktrees/ca-07-integration checkout. Review the tracker at http://127.0.0.1:8765/stages/ca-19/comparison/index.html.

The baseline publisher and renderer passed 14 local tests. Use .worktrees/ca-19-swarm-workflow-typed/.venv/bin/python for plotting and PDF creation. Verify the separate sensitivity report against its own source hashes. Preserve original artifact bytes including CSV line endings. Recheck the PDF visually and the gallery in WebKit.
