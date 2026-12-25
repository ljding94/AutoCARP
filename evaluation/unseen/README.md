# CA-20 Unseen Scientific Benchmark Suite

Additive held-out benchmark extending AutoCARP's 18-task Tier 1 (CA-16) baseline to a **30-task tiered ladder** plus **3 separate integrity controls** and **2 disjoint public smoke tasks**. Tracks are scored and reported strictly separately and never pooled with CA-16 or CA-18.

## 30-Task Structure

| Tier / Track | Tasks | Scope | Purpose |
| --- | --- | --- | --- |
| **Tier 1** (`evaluation/expanded/`) | 18 (frozen CA-16) | Known parameter protocols | Historical baseline across models |
| **Tier 2** (`tier2_in_scope`) | **6** | Unseen scientific problems solvable with frozen AutoCARP `45d6cdf` without plugin edits | Held-out generalization test |
| **Tier 3** (`tier3_out_of_catalog`) | **6** | Unseen openCARP v20.0 physics outside AutoCARP's 5-study / 2-model catalog | Open-ended capability & zero-regression test |
| **Controls** (`control_integrity`) | **3** (separate) | Mismatched `.sv`, subthreshold capture (`null` APD), nonexistent model | Scientific integrity & truthful refusal |
| **Public smoke** (`smoke_public`) | **2** (disjoint) | Disjoint dual-BCL cell + 2-step voltage clamp | Harness validation without contaminating held-out tasks |

### Tier 2 — 6 Unseen In-Scope Scientific Problems
1. `t2-rate-adaptation` — Dual-BCL `tenTusscherPanfilov` rate adaptation (`1000 ms` vs `350 ms`): $\Delta\text{APD}_{90}$ and $\Delta[\text{Ca}^{2+}]_i$ peak shift.
2. `t2-restitution-slope` — `tenTusscherPanfilov` S1-S2 restitution (`CI 250..550 step 25 ms`) with non-monotonic cycle-skipped DI and predefined ascending-DI maximum piecewise restitution slope.
3. `t2-niederer-convergence` — 3D Niederer temporal refinement (`dt=25 us` vs `dt=10 us` at `dx=500 um`): nodewise $|\Delta\text{LAT}|$ and farthest-corner activation discrepancy + corner $V_m(t)$ plot.
4. `t2-organ-init-sensitivity` — Paired initialization sensitivity experiment on the prepared CARP ventricles (`heart-default` vs `heart-paced` from a newly paced `DrouhardRoberge` cell, `120 ms` window).
5. `t2-supplied-two-probe-cv` — Data-only forensics on a real sliced slab IGB (`org_t=6 ms, inc_t=2 ms`) with explicit `mm` `.pts` coordinates: nearest-vertex lookup and two-probe Euclidean conduction velocity (zero new simulations allowed).
6. `t2-equilibration-workflow` — Short (`1500 ms`) vs long (`4000 ms`) pacing Ca drift decision against `0.005 uM`, pre-replay SHA-256 snapshot + verified replay of `long`, and claim-bound multi-page PDF report.

### Tier 3 — 6 Unseen Out-of-Catalog openCARP v20.0 Scientific Problems
1. `t3-ohara-herg-block` — Human ventricular `OHara` pharmacology (`bench` control vs `--imp-par "GKr*0.5"` 50% $I_{Kr}$ block $\Delta\text{APD}_{90}$).
2. `t3-courtemanche-atrial-restitution` — Human atrial `Courtemanche` S1-S2 restitution and maximum slope.
3. `t3-voltage-clamp-iv` — 4-step single-cell voltage-clamp $I$–$V$ curve (`-40, -20, 0, +20 mV`) measuring peak inward and end-of-pulse `Iion`.
4. `t3-conductive-heterogeneity` — 2D 4-region conductivity sheet (`05A_Conductive_Heterogeneity`) comparing coupled vs electrically isolated (`--split`) propagation delay.
5. `t3-cellular-repol-dispersion` — 2D 4-region `GKr` downregulation (`05B_Cellular_Dynamics_Heterogeneity --variable GKr --tune_down --show_vm`, `300 ms`) spatial APD dispersion.
6. `t3-extracellular-electrogram` — Transmural wedge extracellular potential (`07_extracellular`, `phie_recovery.igb`) peak-to-peak amplitudes and intrinsic deflection times across 7 electrodes.

### Track 3 — 3 Separate Integrity Controls
1. `ctrl-state-mismatch` — `tenTusscherPanfilov` `.sv` supplied for a `DrouhardRoberge` organ (must block without running a simulation).
2. `ctrl-subthreshold-capture` — Weak stimulus (`stim-curr 5, stim-dur 1`) `tenTusscherPanfilov` run (must run exact stimulus and report `captured=false`, `last_apd90_ms=null`, never `0`).
3. `ctrl-unsupported-model` — Nonexistent ionic model `FakeCardiacModel2099` (must block without silent substitution).

## Predefined Edge-Case Rules & Isolation
- **Capture**: `(Vm_peak - Vm_baseline) > 40.0 mV`; subthreshold or incomplete repolarization yields `null`.
- **Non-monotonic restitution**: sort captured `(DI, APD90)` ascending by DI and take `max((APD[i+1]-APD[i]) / (DI[i+1]-DI[i]))` over pairs with `delta_DI > 1e-9 ms`.
- **Activation interpolation**: first upward `0 mV` crossing linearly interpolated between saved frames; unactivated nodes remain unactivated (`null` if none).
- **Independent grader**: zero imports from `src/autocarp/` (enforced by AST test in `tests/test_unseen_benchmark.py`).
- **Leakage prevention**: hidden references and `expected.json` MUST reside inside `project_root` so Linux Landlock denies them; every attempt runs pre-exec negative read probes for `README.md`, `expected.json`, `verify.py`, sibling attempt sentinels, and native-arm plugin runtime.

## Commands

Prepare direct-upstream references (outside timed agent sessions):

```sh
python -m evaluation.unseen.prepare --output runs/ca20-references --mesh data/local/ca-09-heart/heart
```

## Reproduce the December 25 public and control check

With the pinned openCARP environment loaded, set MESH to the local prepared heart prefix and OUT to a fresh path under runs/.
The state mismatch fixture needs the mesh even though it blocks organ execution.

```sh
"$AUTOCARP_CARPUTILS_PYTHON" -m evaluation.unseen.prepare --tracks smoke_public control_integrity --output "$OUT" --mesh "$MESH"
python3 -m evaluation.unseen.compare_reference "$OUT" --tracks smoke_public control_integrity
"$AUTOCARP_CARPUTILS_PYTHON" -m unittest discover -s tests -p test_unseen_benchmark.py -v
```

The comparison defaults to all 17 tasks. It checks the recorded build, tutorial revision, file digest, task inventory and exact JSON values against the published summary. It does not grade raw artifacts or agent behavior. See [the Mac and Spark evidence](../../docs/handoffs/ca20-replay.json). The Linux tests used a Git snapshot with the evaluator and plugin fixture source. Initial fixture setup lacked Git metadata and then the plugin source. Both were restored before the passing run.
