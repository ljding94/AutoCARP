# CA-19 · December 24 · Spark hosting pilot

The original queue stopped during Nemotron at 35/108. Preserve its evidence. Both leftover processes were removed. Gemma and Glimmer finished. The [Tier 1 table](../../control_center/stages/ca-19/tier1/index.html) reports four complete models, plus a separate interrupted comparison.

Spark runs/ca19-spark-local contains the detached model fetch, switch.sh and verified ARM64 image reference. Interactive sudo is required to schedule the change. Check systemctl status autocarp-nemotron-switch and verify the local model before reporting readiness. Restore Lightning after a successful switch if needed with `sudo docker stop -t 90 autocarp-nemotron-super && sudo docker start 480a9cc1893c` on Spark.

Spark runs/ca19-spark-checks contains private endpoint checks, lab baseline, and a one-use four-attempt pilot using the pinned evaluator and plugin. Detached checks wait up to 24 hours from staging for port 18031. The pilot requires three successful Pi reads and three completed synthetic prompts. Check checks.log, pilot/run-status.json and pilot-receipt.json. Keep results separate from the original run. Review before further testing.

## CA-19 · Tier 1 continuation on Spark

December 23, 16:33 UTC. [Launch checkpoint and plans](../../control_center/stages/ca-19/tier1/index.html). The user requested replication on the existing 18 tasks only. No changes to the plugin, evaluator or separate 3/4 development gate. CA-20 owns the 12 unseen tasks.

Under Spark runs/, check ca19-tier1-queue-job.1/status.json and ca19-tier1-{gemma,glimmer,nemotron}.1/cohort/run-status.json. The detached queue uses ca19-tier1-payload.1/tier1.py and private profiles. Do not relaunch. A STOP file in ca19-tier1-queue.1 prevents dispatch of the next model. Verify each complete.json against its plan and summary, then the queue receipt. Audit all 108 slots per model, resource coverage, helper adoption and scientific evidence before publishing paired results.

## First two comparisons

Read the [gallery](../../control_center/stages/ca-19/fleet-full/results/index.html) and [report](../../control_center/stages/ca-19/fleet-full/results/report.pdf). Raw sources stay on Spark under runs/ca19-fleet-full.1 and runs/ca19-mistral-full.1. The two complete.json receipts bind 108 attempts each. Keep the original runs pinned.

Mistral gained eight passes overall. Investigate organ-150 and workflow-tissue trial 3. GPT-OSS tied at seven passes per arm and had low recognized plugin adoption. The separate development gate failed on Gemma trace evidence. The historical queue dispatched the same-panel replication despite that failure. Do not reuse this one-use launcher for further expansion. Recheck the gate before a new breadth study.

The local completion watcher skipped every check and was disabled after both terminal statuses were verified manually. No further notifications are scheduled.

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

## Dedicated Spark comparison launched December 24, 22:53 EST

The pilot finished and is archived at control_center/stages/ca-19/tier1/pilot/. One accepted slab submission had no detected plugin use. The full 108 new attempts exclude all four pilot and 35 interrupted shared-host attempts. On Spark check runs/ca19-tier1-spark-job.1/status.json and runs/ca19-tier1-spark-nemotron.1/cohort/run-status.json. The frozen launcher in runs/ca19-tier1-spark-payload.1 changes only the run directory prefix from tier1.py. Compare complete.json with the published spark-plan.json and cohort/summary.json before scoring. Do not relaunch or mix hosts.

## CA-19 December 25 continuation

Spark .1 stopped after the final trial 1 case. Two remaining native processes were terminated and none remained. All 36 stored verdicts and event hashes, inputs, runtime and schedule were verified before launching .2. Check runs/ca19-tier1-spark-job.2 and ca19-tier1-spark-nemotron.2. The one-use continuation at runs/ca19-tier1-spark-payload.1/continue_spark.py selects only slots 37–108 of the original schedule in memory. Preserve both segments and report the interruption. Verify the two summary hashes against .2/complete.json and check all keys against the original schedule before reporting totals. The first segment is immutable and no attempts were retried.
