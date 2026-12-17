# CA-18 prospective reliability evaluation

This cohort measures the revised AutoCARP plugin against native Pi, both using
the same local Ergo configuration on Spark. The target is **44/54 AutoCARP
complete passes (81.5%)**. It is a target, not a result. Native performance is
observed, never prescribed. CA-16 and CA-17 remain frozen and are not pooled.

Eighteen fresh parameter variants span six related families, with three attempts
per arm: 108 primary attempts. A fixed six-pair pilot is excluded from primary
rates. Its gate checks instrumentation, integrity, timing and isolation, never a
favorable success count. Parameters, grader, artifact contract, candidate wheel,
installed source, model configuration and reference inputs are frozen before
pilot. Repetitions and parameter variants are correlated.

Both arms receive `completion-contract.md`, `required-units.json`, the exact
request, pinned upstream tutorials, prepared inputs and the same scientific / PDF
libraries. `completion.json` explicitly declares file paths, JSON pointers and
units; native generic manifests and arbitrary report renderers are accepted.
Scientific acceptance checks the declared raw arrays and measurements against
direct pinned-upstream references. It checks full-field replay, originals and
snapshot chronology, actual state load, plot clocks/values, and source-bound
report claims. Report figure/movie appearance and physiological interpretation
still require human review. Equal GIF frame count is not a pixel-level movie
source audit; that separate publication check must precede any final claim.

No silent retries, favorable task selection, threshold changes after outcomes,
cloud fallback or manual help inside an attempt. Failure and partial outputs stay
in place. Same per-task budgets and 120-tool/eight-stalled-call limits apply to
both arms. Attempts run sequentially; helper model work must stop before timing.
Linux Landlock denies hidden graders/references/other cases and denies the plugin
runtime to native. Network and filesystem outside the project are not hermetic.

Detached plugin workers survive short-lived clients. At attempt end the evaluator
cleans up only same-user processes whose real cwd is in that fresh workspace,
checking PID birth before every signal; it also records any live case processes
at agent exit. A run still computing after its agent exits is incomplete, even if
it later writes results. The Linux integration regression proves an unrelated
sibling sleeper survives. No broad process-group cleanup is added.

The common installed snapshot-wrapper compatibility gate
`OPENCARP_PARAM_COMPARE=0` is provisioned for **both** arms before timing. It
bypasses a broken parameter-comparison wrapper step, not numerical integration;
full raw outputs still require independent acceptance. Installed sources are not
edited. openCARP, carputils and tutorial revisions remain pinned.

Launch only after the full regression suite, parser/grader negative controls and
a real cell/tissue/organ gate bind the exact candidate and evaluator source:

```sh
python -m evaluation.reliability.campaign \
  --root /fresh/campaign --spec /private/spec.json \
  --mesh /prepared/heart --gate /checked/development-gate.json
```

The remote tmux job has a 33-hour outer deadline and up to six hours of bounded
between-attempt model outage pauses. This module checkpoints every attempt.
A complete machine verdict still awaits a separately published report and
scientific/visual review; no automatic claim of 80% or superiority is made.
