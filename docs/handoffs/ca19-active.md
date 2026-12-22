# CA-19 · Both studies complete

Spark finished both 24-attempt comparisons. No successor is scheduled. Review the [time study](../../control_center/stages/ca-19/time-budget/index.html) and [original pilot](../../control_center/stages/ca-19/comparison/index.html).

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
