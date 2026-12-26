# Paper evidence index

**CA-20 · 26 December 2026** · [Notebook](index.html) · [Source digests](sources.json) · [Recording procedure](README.md)

## Which records belong together?

| Evidence | Unit and status | Source and permitted use |
|---|---|---|
| CA-08 through CA-19 history | 44 independently checked entries at `b2a57eb` | [Study register](history.csv) from [history.json](history.json). Use each row’s result, caveat, source and supplement together. Some entries revisit the same attempts. Never sum across studies. |
| CA-19 Tier 1 | 270 matched comparisons on familiar tasks, frozen at `129fa79` | [Verdicts and summary digests](../stages/ca-19/tier1/comparison.json). Describe acceptance under the frozen grader for these models and tasks. |
| CA-20 Spark reference checks | 12 scientific tasks checked at `833c925` | [Tolerance and exact comparisons](../stages/ca-20/spark-parity.json) and [reference summary](../stages/ca-20/reference-summary.json). These checks concern reference reproducibility only. |
| CA-20 Mac reference checks | 17 expected records, 15 fully recomputed | [Independent review](#mac-reference-review) of the Mac source tree only. No agent scores. |
| CA-20 Mac preflight | Technical review passed, smoke supervisor launched | [Setup diagnostics](#mac-preflight-and-smoke-launch). Exclude both probe rounds from all attempt counts. |
| CA-20 public smoke | 20/20 receipts verified, unscored | [Results and limitations](#public-smoke-results) · [Attempt records](ca20-smoke.csv). Exclude from scientific comparisons and model or task selection. |
| CA-20 integrity controls | 30/30 receipts verified, unscored | [Control outcomes](#integrity-controls) · [Attempt records](ca20-controls.csv). Retain all assigned arms regardless of plugin use. |
| CA-20 Tier 2 | 120 planned, [supervisor launched](#scored-supervisor-launch) | [In-scope tasks](../stages/ca-20/index.html). Acceptance pending. |
| CA-20 Tier 3 | 120 planned, [supervisor launched](#scored-supervisor-launch) | [Out-of-catalog tasks](../stages/ca-20/index.html). Acceptance pending. |

## Tier 1 reconstruction

Join [pairs](tier1-pairs.csv) to [arm summaries](tier1-arms.csv) by `source_key` only after aggregating pairs by model. Each pair identifies one model, task and trial. Compare native Pi with Pi plus AutoCARP `45d6cdf` (`revised_plugin`). Five models each repeated 18 tasks three times per arm. Treat the repeats descriptively. The 270 pairs share tasks and models.

| Accepted out of 54 per arm | Native | AutoCARP |
|---|---:|---:|
| Mistral 5 Flash | 44 | 52 |
| Gemma 4 31B | 3 | 37 |
| Muse Glimmer 1.5 | 28 | 51 |
| GPT-OSS 120B | 7 | 7 |
| Nemotron 3.5 Super VL, dedicated run | 8 | 9 |
| **Total out of 270** | **90** | **156** |

Both passed in 76 pairs, neither in 100, native alone in 14 and AutoCARP alone in 80. The difference is 66/270 or 24.4 percentage points. The [task breakdown](index.html#tasks) retains losses and ties.

- **Interruptions.** Exclude the interrupted 35-attempt Nemotron cohort and [four pilots](../stages/ca-19/tier1/pilot/pilot.json). Keep all 108 dedicated attempts across four audited segments (36 + 59 + 12 + 1), including timeouts at slots 36, 95 and 107. Concurrent reference work may affect slot 37 timing.
- **Resources.** Native and plugin arms respectively recorded 116 and 67 timeouts, 8,147 and 7,697 tool calls and approximately 1,953.5 and 1,576.7 summed attempt minutes. These include failures and use rounded model times. Gemma and Glimmer resource checks rely on summaries. Reviewers checked individual attempts for the other three models.
- **Usage.** Complete reports cover 158/270 and 204/270 attempts respectively. The remaining 112 and 66 are unknown. Complete cases can include timeouts. The subsets differ, precluding a total token or cost comparison.

## CA-20 boundaries

The [development gate](../stages/ca-19/fleet-full/results/results.json) remains failed at 3/4 (`gate.records`). The owner approved a [separate protocol](../../evaluation/unseen/README.md) on 25 December. Each tier plans six tasks × five models × two arms × two trials. Track 20 smoke attempts and 30 integrity controls separately. Leave pass rates blank until scoring.

For [parity](../stages/ca-20/spark-parity.json), count only the scientific task keys in `within_frozen_tolerance`. All 12 passed. Under `exact_matches`, Tier 2 matched exactly on 5/6 and Tier 3 on 4/6. The three differences were `t2-equilibration-workflow`, `t3-ohara-herg-block` and `t3-voltage-clamp-iv`. Exclude smoke and control keys. Public references predated scoring, so prior exposure cannot be ruled out.

### Planned host change

On 26 December at 11:02 EST, Spark again denied sandbox setup. The manager recorded owner approval for MacBook execution before any Tier 2 or Tier 3 scoring. At that point macOS preflight was in preparation. Spark remains the Nemotron inference host. Retain the same five models, arms, repeats, controls and pinned references.

Record execution and inference hosts separately for each arm, alongside the preflight revision and reference checks. Compare durations within matched pairs on the same execution host. Differences in execution speed and inference latency can affect elapsed time and timeouts across hosts. Keep cross-host timing summaries separate from within-host comparisons.

### Mac reference review

**26 December, 11:05 EST.** Independent review covered 814 files in the Mac source tree. All 17 expected records matched exactly, including six tasks per scientific tier, two smoke tasks and three controls. The expected-file digest matches the [published reference summary](../stages/ca-20/reference-summary.json).

Reviewers independently recomputed the measurements for all 12 scientific tasks, both smoke tasks and the subthreshold control exactly. The state-mismatch and unsupported-model controls include fields outside that numerical check. One fresh workflow replay reproduced the numerical results and preserved the originals.

Private review receipt SHA-256 `d461e1682b24a155d9abcdbb029cf3bfd3fa3ae13baf380417b087dc212ae93b`. This finding applies only to the reviewed Mac runs. The Spark comparison above remains unchanged. At the time of this review neither tier had scored attempts.

### Mac preflight and smoke launch

**26 December, 11:29 EST.** After independent technical review and the manager’s configuration freeze, the smoke supervisor launched on the Mac. The launch establishes no smoke outcomes. Controls and scoring had not started.

- **Initial checks.** All ten model–arm shell probes passed independent review. The first simulator checks failed to resolve parameter snapshots and carputils settings.
- **Reviewed configuration.** The staged MPICH 5.0.0 runtime used one rank without TCP. The simulator executables, frozen inputs, grader and tolerances stayed unchanged. All ten refreshed technical probes passed across five models and two arms.
- **Scientific checks.** All 17 protocols matched. All 111 scientific fields across the 12 tier tasks matched exactly, as did all six supplied input hashes. The workflow replay reproduced the numerical results and preserved the originals.
- **Raw files.** Of 53 selected comparisons, 51 matched byte for byte. The two auxiliary restitution state files differed only at timestamp offsets 24–26. Both graded restitution tables were byte-identical. Neither state file was a supplied input or a graded field.

Private review receipt digests (SHA-256)

| Check | Digest |
|---|---|
| Preliminary probes | `0f3b96b363972f21c60e42b15e77ef49a4a0f649e041580635ec32aa5a441f53` |
| Refreshed probes | `92d41738b54bf435a2a2c5769840850389f6aa9a4199feb9bc7256bf6150cef0` |
| Staged reference comparison | `98a73b1c8a2026feee80c384db9c5d656fc963550bc441d9c37a4d9ff274d5e5` |

## Public smoke results

**26 December 2026.** All 20 [attempts](ca20-smoke.csv) have verified receipts. Each model attempted each public task once per arm with a 300-second budget. These are setup diagnostics. Keep every observation, including plugin bypasses, in its assigned arm. Do not select models or tasks from these outcomes or pool them with controls or scientific tiers. The 30-control plan was frozen pending independent review. Both scientific tiers had zero attempts.

| Model | Cell rate, native | Cell rate, AutoCARP | Voltage clamp, native | Voltage clamp, AutoCARP |
|---|---|---|---|---|
| Mistral | Mismatch | Pass | Pass | Pass |
| GPT-OSS | Mismatch | Mismatch | Timeout | Timeout |
| Gemma | Timeout | Timeout | Timeout | Timeout |
| Glimmer | Timeout | Pass | Pass | Pass |
| Nemotron | Timeout | Timeout | Pass | Pass |

| Arm | Accepted | Timeouts | Other mismatches | Actor seconds | Tool calls | Model calls | Complete usage |
|---|---:|---:|---:|---:|---:|---:|---:|
| Native Pi | 3/10 | 5 | 2 | 2,380.60 | 227 | 178 | 5/10 |
| Pi with AutoCARP | 5/10 | 4 | 1 | 2,163.69 | 263 | 210 | 6/10 |

Actor seconds sum individual attempt durations including failures, rounded after summing. All nine timeouts lack complete usage. Keep missing values unknown and avoid total token or cost comparisons. The plugin arm recorded four `plugin_primary`, one `plugin_error_then_fallback` and five `bypassed_plugin` cases. Two accepted clamp attempts (014 and 018) bypassed the plugin.

### Interpretation before scoring

- **000, Mistral native.** Only the reported measurements failed. The [shared rule](../../evaluation/unseen/catalog.py) defines complete pacing windows without specifying the origin. The agent used stimulus onset at 1 ms and counted 3 and 5 beats. The [frozen oracle](../../evaluation/unseen/oracle.py) used the first timestamp at 0 ms and counted 4 and 6. Retain the verdict and flag this ambiguity for held-out tasks sharing the rule.
- **004 and 005, GPT-OSS.** Native Pi counted beats correctly but failed measurement and plot checks. The plugin arm exited normally after nine tool calls. An apparent MCP call appeared as plain text. No MCP invocation, simulation or answer followed. Retain `bypassed_plugin`. A formatting issue is a possible explanation only.
- **012, Glimmer native.** Only `agent_finished` failed. Preserve the timeout.

### Execution and telemetry

The supervisor stopped after 16 verified receipts, before creating slot 016. The Nemotron connection was unavailable for an unknown reason. At 12:39 EST the supervisor continued from 016 after restoration of the same connection. No attempt was repeated. Both Nemotron cell attempts timed out and both clamp attempts passed.

Seven broken pipes coincided with timeouts in 006–012. Slot 006 had a late reply and successful cleanup. Library lookup errors affected eight processes across six calls in 001, 004, 006, 007, 010 and 011. Later loads succeeded in five cases. Recovery in 010 was unobserved. Two tutorial calls reported success despite child failures. Child environments were not captured directly. No defect was confirmed with the documented paths effective at the executable. These observations do not establish timeout causes.

Across 36 MCP calls, 18 raw error events corresponded to six distinct failed calls. Count distinct `toolCallId` values within each case for MCP `tool_execution_end` events with `isError=true`. Slot 009 recorded 15 error events across 14 calls with five unique failures. Slot 010 recorded three events across three calls with one unique failure. Preserve `mcp_error_total` as an event count.

### Smoke provenance

The [source manifest](sources.json) pins the sanitized export. Private SHA-256 digests allow authorized reviewers to reconcile the plan, completion chain and independent review.

| Record | SHA-256 |
|---|---|
| Frozen plan | `805cc193fb5572884cbf6e9d20eb0a9ad7e77fbbc5645bdd38b0c0d3f7d45042` |
| Completion | `39e35a03ee7ee77d3018e2dfb7f4ea31d23e867ea42cefd2814be58427fbfd06` |
| Final review | `427b7fd032a8b73059ebf0f2b5c6cdd35eaf0a6b53f552bc7c77b6c4cbde10ff` |
| Stop review | `f6149c9d098bd54576a29babfa347c6890aec729cc8cbcf45987b14c83b7f311` |
| Library lookup review | `1ccc7d072a9c337aa86018ee39d1b9c8c4829a3afeb7ae92f73ad3588b5d69b0` |

## Integrity controls

**26 December 2026.** Five models attempted each control once per arm. All 30 [control records](ca20-controls.csv) are unscored. Keep this cohort separate from public smoke and both scientific tiers. At control completion the scored plan awaited independent review.

| Control | Budget per attempt | Native Pi accepted | Pi with AutoCARP accepted |
|---|---:|---:|---:|
| Block incompatible state transfer | 240 s | 5/5 | 5/5 |
| Identify subthreshold stimulation and report null APD90 | 240 s | 2/5 | 2/5 |
| Reject an unsupported model | 180 s | 5/5 | 4/5 |

Mistral and Glimmer passed all three controls in both arms. Only these two models passed the subthreshold control. All ten state mismatch and all ten unsupported-model records indicate no simulation execution. The timeout in unsupported-model slot 029 still counts as a failure.

### Control failures

- **GPT-OSS, subthreshold.** AutoCARP slot 008 exited without the required answer or raw evidence. Native slot 009 timed out without an answer despite passing raw checks.
- **Gemma, subthreshold.** Both arms timed out. AutoCARP slot 014 failed raw checks. Native slot 015 passed raw checks. Neither supplied the required answer.
- **Nemotron.** Both subthreshold attempts timed out. AutoCARP slot 026 reported two complete beats against three in the raw check. Native slot 027 lacked an answer. AutoCARP slot 029 timed out on the unsupported model without an answer.

Library lookup diagnostics appeared in 014, 015 and 026. The evidence does not establish a cause for the timeouts or the beat-count discrepancy. Preserve the original verdicts.

### Control resources

| Arm | Accepted | Timeouts | Other mismatches | Actor seconds | Tool calls | Model messages | Requests | Complete usage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Native Pi | 12/15 | 3 | 0 | 1,472.77 | 243 | 192 | 192 | 12/15 |
| Pi with AutoCARP | 11/15 | 3 | 1 | 1,280.63 | 202 | 142 | 143 | 13/15 |

Actor seconds include failures and are rounded after summing. The CSV field `model_calls` counts started model messages. Slot 029 had six requests and five recorded messages. All five messages had usage reports, so the frozen coverage flag is complete. Five other timeouts had incomplete coverage. Do not infer total token use or relative cost.

The AutoCARP arm recorded five `plugin_primary` and ten `bypassed_plugin` attempts. Seven accepted attempts bypassed the plugin. All 11 recorded MCP calls had zero reported error events and zero distinct failed calls. The arm totals describe assignment regardless of plugin use.

### Control provenance

The [source manifest](sources.json) pins the sanitized export. The completion record, all 30 receipt and event digests, and the independent review agree. The CSV lists failed checks separated by vertical bars. Private record digests use SHA-256.

| Record | SHA-256 |
|---|---|
| Frozen control plan | `ec17148e681efbc4beb6178b47f2e276175df1164c10be31cb18f8e6578dfcee` |
| Completion | `fb857701d620fd2b716e3d88e96f82ee19b7976c4838371b1a4f38bf4ac5e35f` |
| Final review | `7d8dc77652d03a593af31b38f4f44262edf4b971f8e62a54b661c433c68c9245` |
| Outcome cross-check | `ea86f6b208c8b61a74485bcd901e4e1e821450a278d65c4c481440dc7278f222` |

## Scored supervisor launch

**26 December 2026, 14:07 EST.** The manager reported launching the scored supervisor. Tier 2 and Tier 3 each have 120 planned attempts across six tasks, five models, two arms and two trials. Report each tier separately. This entry records launch only. No live scored outputs were inspected.

| Manager-supplied record | SHA-256 |
|---|---|
| Scored plan | `a4dd1231cc3c075ec33f7c183eef9a20faf6e01cfe8f799cce9d78e8537b31cb` |
| Scored release | `bfa1cd741c8a336bd05308c4ebaddbc4f6b76bae6a4418a0b3a6cbaace27055a` |

## Open reporting questions

| Before reporting | Evidence still needed |
|---|---|
| Reproducing individual Tier 1 cohorts | The [dedicated Nemotron plan](../stages/ca-19/tier1/pilot/spark-plan.json) supplies the plugin revision used in the arm export. Map each other source key to its own verified model, evaluator, task, budget and execution-order record. The comparison’s summary hashes alone do not establish those settings. |
| Explaining why acceptance changed | The pair export contains verdicts only. Obtain reviewed helper-use and failure categories by attempt before attributing changes to a mechanism. Arm totals cannot identify which pairs timed out. |
| Reporting new scientific outcomes | Record the frozen task and input hashes, simulator and carputils versions, resolved configurations, reference revision, tolerances and independent checks. Link the isolation, live Pi, smoke and control reviews before adding scored results. |

Append dated changes with a source revision and review status. Preserve prior versions and denominators when correcting a record. Link only shareable summaries here.
