# CA-17 development workflow comparison

This diagnostic compares the frozen CA-16 plugin with the CA-17 workflow layer,
using the same Pi/local Ergo configuration on Spark. It is separate from the
108 frozen CA-16 attempts. Two workflows, one attempt per version, alternating
order: tissue old/new, organ new/old. These protocols were used during development;
this is not a held-out effectiveness estimate. No automatic retries or assistance.

The tissue protocol calibrates a 200 um cable to 0.52 m/s and separately runs a
500 um slab at 15 us for 65 ms. The organ protocol uses DrouhardRoberge cell pacing
at BCL 400 ms for 1600 ms, then a prepared ventricular simulation for 200 ms at
100 us with 5 ms saved fields. Explicit um geometry and 0.2 S/m isotropic
conductivities match the pinned direct reference. Placeholder fibers and partial
activation remain limitations.

Both versions must run and replay both components, preserve a full original-tree
snapshot taken before replay, produce actual figures and an evolving full-frame
GIF, and author a portable evidence-bound PDF. Both receive the same task and
budget; each receives its shipped skill suite and isolated installed runtime.
The model chooses whether to use legacy or managed operations. Project isolation
probes deny the grader, hidden references and the other version's runtime. The
isolation is not a hermetic network or host sandbox.

Configure the pinned simulator/carputils environment, then prepare outside timed
agent sessions (no AutoCARP simulation/analysis imports):

```sh
python -m evaluation.workflows.prepare --output /absolute/fresh/references --mesh /absolute/heart
python -m evaluation.workflows.run --output /absolute/fresh/campaign \
  --old-spec /private/old-spec.json --new-spec /private/new-spec.json \
  --reference /absolute/fresh/references --mesh /absolute/heart
```

Specs follow `evaluation/ca09` host configuration and contain private local model
configuration paths. Do not commit model credentials. The worker saves protocol,
input/wheel hashes, per-case termination and independent verification, and updates
status after each attempt. Use the detached remote-job wrapper for laptop-independent
execution. The outer deadline is three hours; individual bounds are 1200/1500 s,
120 tools and eight stalled repeats. Availability pauses occur only between cases,
with a separate one-hour budget. In-flight failures stay recorded.

`check.py` imports only the independent NumPy oracle/evaluator, Pillow and pypdf.
It checks all raw arrays against direct references, exact numerical replay,
requested protocols, saved-state load evidence, snapshot chronology, report
claims against independently computed measurements, portable asset hashes and
actual movie frames. Numerical reproducibility does not validate physiology or
establish mesh/time convergence. Inspect every failure and the actual artifacts
before drawing performance conclusions; do not pool these results into CA-16.


## Discovery audit of this development run

The initial checker assumed `snapshot.json` and a `/speed_m_per_s` pointer even
though the brief did not mandate those names. Review found a valid original-tree
snapshot under `original-snapshot.json` and a correctly bound achieved-speed
claim under `/cable/achieved_speed_m_per_s`. Treating these as missing evidence
would favor the new managed layout. Do not interpret that frozen pass/fail
contrast as a demonstrated improvement.

`audit.py` checks all four completed submissions using the same full-tree hash,
pre-replay chronology, exact value binding, unit and numeric-tolerance tests. It
accepts the explicitly equivalent quantity aliases and snapshot filename, and
leaves every original verdict intact. The resulting interpretation is **post
hoc**, with the frozen verdicts still visible; there are no agent reruns or
changes to submitted evidence. CA-16 is never touched by this development audit.
Future comparisons must declare artifact paths and quantity mappings in the
brief or use an explicit submitted artifact registry before timing starts.

```sh
python -m evaluation.workflows.audit --campaign /absolute/completed/campaign \
  --output /absolute/fresh/evidence-audit.json
python -m evaluation.workflows.publish --campaign /absolute/completed/campaign \
  --output /absolute/fresh/publication --audit /absolute/evidence-audit.json
```
