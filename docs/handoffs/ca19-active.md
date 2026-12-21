# AutoCARP account-switch handoff

Updated 2026-12-21 20:51 UTC. Read root AGENTS.md and CONTRIBUTING.md first.

## Immediate priorities

The user is switching Codex accounts because of token limits. Use the SAME
`/Users/ldq/Work/AutoCARP` folder. The detached Spark job continues independently
of this chat/account. Local monitoring agents stopped safely; restarting the
experiment is unnecessary and would duplicate work.

1. Check the **new accepted comparison**, not the old stopped development loop.
2. Wait for its terminal state; publish final results, scientific figures,
   source simulation artifacts and a well-organized PDF.
3. The latest user request is a **separate follow-up with 50% longer wall-time
   limits for BOTH native and AutoCARP arms**, same tool limits and scientific
   checks. That follow-up is **not implemented or launched**. Finish/preserve
   the current baseline unchanged, then design the fair time-budget sensitivity
   experiment. Do not silently extend active cases or regrade old timeouts.

## Running experiment

- SSH: `ssh Spark` (existing passwordless access; no new credentials needed).
- Spark base: `/home/ldq/Work/AutoCARP`.
- Root: `runs/ca19-accepted-comparison.1`.
- Supervisor: `runs/ca19-accepted-comparison-job.1`.
- tmux: `autocarp-ca19-accepted-comparison1`.
- New six-hour deadline: **2026-12-22 01:17:20 UTC**. Outer 120 seconds extra
  is cleanup grace only. No retries or automatic next experiment.
- Product frozen: `45d6cdf9928664b4da7f63a12a9ce4c730b68af4`.
- Wheel SHA: `9818782ffaff6799f4e276c255756bdc04ab976e32eb1a999fda50a5cf08ab05`.
- Immutable evaluator: `51bc6b050d473a1d9a78fe4aa55443f4360f8a37`.
- Runner SHA: `0963df52c5d079ebc8c7231e6b22235cec53553dac0880379dd5db8280786ba0`.
- Plan SHA: `b52d8f99b13cfd25d8d7c35e7665d7b33964fdb23f91171149b039564b163585`.

Safe status command (prints only status, closed aggregate metrics and safe clock fields):

```sh
ssh Spark /home/ldq/Work/AutoCARP/runtime/carputils-python/bin/python \
  /home/ldq/Work/AutoCARP/runs/ca19-accepted-comparison-payload.1/snapshot.py
```

Inspect only CLOSED pair results. Never read/assist active actor traces, change
product/evaluator/model services, or run local-model helper inference during
these timed actors. Raw simulator logs/buildinfo can contain credential-bearing
CI URLs: **do not print or publish raw logs/configs**. Do not stop vLLM or shared
services. All heavy testing stays on Spark with local Ergo/Gemma.

## Latest measured results: preliminary

At 20:51 UTC: **18/24 attempts, nine complete pairs**. Gemma organ-250 was active.

| Model | Native | AutoCARP |
| --- | --- | --- |
| Ergo, all six tasks complete | 3/6 | 5/6 |
| Gemma, three tasks complete | 0/3 | 3/3 |
| Recorded matched pairs | 3/9 | 8/9 |

All recorded attempts including failures: native 484 tools / 2777.814 seconds;
AutoCARP 296 tools / 1579.722 seconds. These are actor wall seconds, not simulator
or GPU time. Native token usage is complete for 5/9 attempts, AutoCARP 9/9;
missing final-response usage is unknown, not zero. No exact incomplete-token
reduction or dollar/GPU cost claim.

The AutoCARP failure was Ergo workflow-tissue: numerical/array/answer/CSV checks
passed, but report animation frame-count/clock validation failed. Native failures
include wrong output roots/missing deliverables, answer/raw inconsistency,
duplicate recordings and time/tool limits. Gemma restitution passed all science
and artifact checks but missed its final reply before timeout. Preserve all
primary failures; do not call every failure a numerical/simulator defect.

There is one trial per task/model/arm on six KNOWN variants, not unseen data or
an independent-problem significance test. This is configured-host workflow
completion, not installation/setup evaluation. Final all-model experiments remain
separate. Actual plugin use is distinct from assignment to the plugin arm;
recognized-use flags are not execution attestations.

## User decisions and historical context

The user accepted current development performance at **6/8 (75%)** as good enough
and asked to freeze/move forward. The old rule of 7/8 plus both sentinels FAILED;
its loop `runs/ca19-swarm-loop.1` and controller remain unchanged. This running
comparison is a NEW, explicitly documented post-selection experiment, not a
retroactive gate pass or reset of that old clock.

Historical original Ergo benchmark: AutoCARP 36/54 (66.7%), native 17/54 (31.5%).
Different panels/model mix mean 66.7% and 75% are NOT a direct improvement estimate.

## Local files, branches and tracker

- Main/root/live last synchronized to `f748dac2823dcd220b2203bcc62c7d53f01fe924`
  before this handoff commit; check current Git HEAD after account switch.
- Manager worktree: `.worktrees/ca-19-accepted-comparison`, branch
  `ca-19/accepted-comparison`. Use it for results integration; keep product frozen.
- Live server checkout: `.worktrees/ca-07-integration`, branch `ca-07/integration`.
- Tracker: http://127.0.0.1:8765/stages/ca-19/comparison/index.html
- Latest public interim: `control_center/stages/ca-19/comparison/interim-review.json`.
- Full private notes: `runs/ca19-manager/comparison/HANDOFF.md`.
- Closed-only summaries/audits: `closed-pair-latest.json`, `closed-failure-audit.json`,
  `account-handoff-watcher.json` under that same private directory.

The `runs/` helpers and previews below are intentionally ignored by Git and
remain on THIS Mac across an account switch. Do not git-clean/delete them.

## Final publication helpers: ready or checkpointed

Private directory: `/Users/ldq/Work/AutoCARP/runs/ca19-manager/comparison/`.

- `publish.py`, SHA `45086269e5db7a94897e9d9eabc2ece0f874cfb8f83df85a632ec876910b09d4`.
  Eleven synthetic tests passed; manager independently reran them (2.126 s).
  See `PUBLISHER.md`. Requires terminal controller, closed sealed pair receipts,
  verified source hashes, safe small artifact copies and explicit new destination.
  It never launches actors or commits/pushes.
- Final destination should be `control_center/stages/ca-19/comparison/results/`
  in the manager worktree. Use `--mode full` only if all24/12 pairs complete and
  controller succeeded; explicit `--mode stopped` for a stopped incomplete run.
  Source root/job-status are the paths above. Original runner `report.pdf` stays
  byte-identical. Publisher creates all24 flat cases in `results.json`, exact
  selected source artifacts, provenance and side-by-side HTML.
- `render-report.py`, SHA
  `398237b97802f29a030e84267eb92ae8802832afa76ba61a4f92f6e6f738e888`.
  Produces separate `final-report.pdf`, scientific charts/vector exports,
  report-data and hashes from published results. `test_render_report.py` exists.
  **Not final-validated:** three tests passed before a final excerpt-size fix;
  rerun tests and inspect rendered PNGs before using actual results.
- Synthetic full/stopped eight-page previews are at
  `report-layout-smoke.1/{full,stopped}/`, including page-1.png through page-8.png.
  They are watermarked **SYNTHETIC / NOT BENCHMARK**, private and NOT visually
  reviewed. Never publish these fixtures as results.

Read/apply the PDF and scientific-figure-making skills for final report review.
Poppler `pdftoppm`/`pdfinfo` and an existing Python environment with reportlab,
matplotlib/numpy/pypdf are available at `.worktrees/ca-19-quick-loop/.venv/bin/python`.

## Completion checklist

- Pull fresh terminal status, aggregate.json and report.pdf from NEW root.
- Independently recompute all24 slot counts, per-model primary outcomes,
  orchestration integrity, paired/all-attempt/success-only resource costs and
  token coverage. Keep incomplete and unattempted distinct if it stopped early.
- Publish every safe real saved plot/CSV/PDF/GIF available; absent outputs stay
  explicit. No fabricated scientific replacements or post-hoc regrading.
- Render/inspect final PDF and plots, audit every headline number and source SHA.
  Report paired slowdowns too; not every AutoCARP task was faster.
- Keep CSV CRLF/source bytes intact with .gitattributes for the results subtree;
  verify COMMITTED Git blob hashes against publication provenance.
- Update roadmap + sync_roadmap.py, tracker and root stage links; commit/push
  directly to main, then fast-forward root main/live checkout and verify HTTP.
  No PR needed; preserve unrelated edits. User prefers Safari/WebKit checks.
- Latest core full suite:402 run,399 passed,3 Linux-only skips,30.075 s; product
  and scored runner unchanged since. Run appropriate required checks for new code.
- Then address separate +50% time sensitivity on BOTH arms; do not alter baseline.
