# CA-19 Nemotron continuation audit

The dedicated Spark run stopped after trial 1 during process cleanup. The continuation preserves those 36 attempts and runs only the remaining 72. The pilot and shared lab run are excluded. Brief CA-20 reference preparation and fixture tests on Spark overlapped slot 37 (trial 2, cell-450, revised_plugin). Interpret its timing with caution and retain the attempt.

From this checkout, query the existing job without starting a simulation or model session.

```sh
ssh Spark 'cd ~/Work/AutoCARP/runs && python3 -' < evaluation/multimodel/audit_spark_continuation.py
```

The two plan file hashes are pinned to the published spark-plan.json and continuation.json in control_center/stages/ca-19/tier1/pilot/. During execution the command checks the process birth time, continuation script, start receipt and first summary hash. After exit it requires a successful job, the completion receipt, both summary hashes, 36 and 72 stored verdicts, event hashes, cleanup checks and the exact ordered schedule digest for 108 distinct keys. Treat any failure as a hold. Preserve files and review job status, stderr and the last case cleanup before coordinating any recovery.

The verified JSON includes 54 paired outcomes by category, per-arm pass counts, detected helper use, time limits, tool counts, median duration, token coverage and an inventory of simulation artifacts relative to the Spark runs directory. Observed token totals exclude missing usage. Inspect the corresponding workspace and verification.json for each case before publication. Human scientific and visual review remains separate.
