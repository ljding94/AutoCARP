# CA-19 · Longer-time study running on Spark

Updated December 21 at 21:31 UTC. The original comparison completed all 24 attempts. Read the [final report](../../control_center/stages/ca-19/comparison/results/final-report.pdf) and [paired gallery](../../control_center/stages/ca-19/comparison/results/index.html). Independent review verified the primary and orchestration verdicts, time and tool costs, incomplete token usage, charts and source hashes.

| Model | Native Pi | Pi + AutoCARP |
|---|---:|---:|
| Ergo | 3/6 | 5/6 |
| Gemma 4 31B | 0/6 | 4/6 |
| Both | 3/12 | 9/12 |

## Monitor the new condition

This is a new 24-attempt study on the same known variants. Only agent wall time increases by 50% in both arms. See [protocol](../../evaluation/multimodel/TIME_BUDGET.md). The original comparison and product are frozen.

```sh
ssh Spark /home/ldq/Work/AutoCARP/runtime/ca19-plugin-swarm3/bin/python /home/ldq/Work/AutoCARP/runs/ca19-time-budget-payload.1/snapshot.py
```

- Spark root under /home/ldq/Work/AutoCARP/runs is ca19-time-budget.1. Supervisor ca19-time-budget-job.1 runs in tmux autocarp-ca19-time-budget1. Started 21:29:25 UTC. Eight-hour deadline December 22 at 05:29:25 UTC. Cleanup grace adds 120 seconds.
- Verified plan SHA 2706246d121394edf214487167273f02d8840faae0f382b80cce2e1ece1e824b. Never relaunch or assist a running case. Avoid competing helper inference and changes to shared services. Keep raw logs, model credentials and build details private.
- After terminal supervisor success, verify all 12 pairs, retain all failed attempts and compare transitions, resources and usage completeness by arm and model. Adapt the local publisher under runs/ca19-manager/comparison to the new runner identity and time budgets. Preserve the original results. The manager worktree is .worktrees/ca-19-accepted-comparison.
- The completed baseline root is runs/ca19-accepted-comparison.1. The initial export includes 82 exact source files. Two additional original GIFs are separately bound in additional-movies.json.

## User decisions and historical context

The user accepted current development performance at **6/8 (75%)** as good enough
and asked to freeze/move forward. The old rule of 7/8 plus both sentinels FAILED;
its loop `runs/ca19-swarm-loop.1` and controller remain unchanged. This running
comparison is a NEW, explicitly documented post-selection experiment, not a
retroactive gate pass or reset of that old clock.

Historical original Ergo benchmark: AutoCARP 36/54 (66.7%), native 17/54 (31.5%).
Different panels/model mix mean 66.7% and 75% are NOT a direct improvement estimate.

## Publication

Use the manager branch ca-19/accepted-comparison and synchronize main, origin/main and the live .worktrees/ca-07-integration checkout. Review the tracker at http://127.0.0.1:8765/stages/ca-19/comparison/index.html.

The baseline publisher and renderer passed 14 local tests. Use .worktrees/ca-19-swarm-workflow-typed/.venv/bin/python for plotting and PDF creation. Verify the separate sensitivity report against its own source hashes. Preserve original artifact bytes including CSV line endings. Recheck the PDF visually and the gallery in WebKit.
