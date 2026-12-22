# CA-19 · Full GPT-OSS 120B comparison

On December 22 at 17:40 UTC the detached Spark supervisor launched the 108-attempt campaign. The previous Ergo queue was cancelled before scoring. Keep the plugin frozen. Avoid concurrent model probes and active trace inspection.

Under /home/ldq/Work/AutoCARP/runs on Spark, use ca19-fleet-full.1/cohort/run-status.json and ca19-fleet-full-job.1/status.json for progress. The supervisor has a 24-hour limit. The runner in ca19-fleet-full-payload.1 matches evaluation/multimodel/full_fleet.py at revision 3d2f170. Keep profiles and logs private. Plan SHA a9410d7bde87faf64c80efb0afb46cdd07a983ced4529b5d124d36e8693bc0ac.

After terminal status verify complete.json, source summary and all 108 slots. Publish paired outcomes, resource coverage, failures, real simulation artifacts and report. Preserve incomplete evidence if interrupted. Do not combine results with other models.

## Queued Mistral 5 Flash comparison

The detached Spark queue started December 22 at 20:50 UTC. Under /home/ldq/Work/AutoCARP/runs the handoff supervisor is ca19-mistral-next-job.1 and its phase is in ca19-mistral-next.1/status.json. The private payload is ca19-mistral-next-payload.1. The queue waits for final GPT-OSS integrity before any Pi inference. The separate four CA-18 checks are recorded in diagnostics.json with resource and helper evidence. No new development breadth is authorized. The user requested a same-panel CA-16 repetition independent of development scores. The frozen plan field development_gate_passed reflects the original C3 gate. Consult diagnostics.json for the new gate.

For Mistral use ca19-mistral-full-job.1/status.json and ca19-mistral-full.1/cohort/run-status.json. Never restart these jobs. Check complete.json against plan.json and cohort/summary.json, then verify schedule and outcomes. The only permitted changes from the GPT-OSS plan are model, model_sha256 and runner_sha256. Keep all private logs and profiles out of reports. Report both models separately. Include successful and unsuccessful time, tool calls and token completeness. Use Mistral as the main large model for subsequent development.

The local Orca automation AutoCARP Spark results checks the SSH supervisor states. The original cloud watch could not reach the lab and is paused. Its replacement requires Orca and lab connectivity for delivery. The queue and scoring run independently on Spark.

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
