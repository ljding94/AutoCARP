# Run evaluations independently of your laptop

Pi, the installed AutoCARP MCP/CLI, Python evaluator, simulator and scientific
inputs live on the execution host. Pi contacts the existing local Ergo service
directly. Neither SSH forwarding nor a laptop process is needed while a job runs.
Closing SSH or sleeping the laptop does not stop the detached tmux worker.
A Spark reboot or loss of the Ergo service can interrupt the job; failed attempts
are retained and are never silently retried.

## Tested layout and setup

The Spark deployment uses `~/Work/AutoCARP/` with `repo/`, `runtime/`,
`data/local/`, and `runs/`. All installations are user-local. Existing vLLM is
left running. The initial CPU settings use two OpenMP threads and one BLAS
thread. This establishes offloading and unattended execution; it does not claim
a GPU or CPU speedup over the Mac.

1. Copy a versioned source checkout into `repo/` and record the commit plus
   any working diff used for verification. Install uv, Node 24.24.0 ARM64 and
   `@earendil-works/pi-coding-agent@1.9.0` inside `runtime/`.
2. Run `python3 -m evaluation.remote.oci_runtime runtime/opencarp-image` from
   the checkout, supplying an absolute destination. It verifies an immutable
   ARM64 manifest and each downloaded layer. Only the simulator tree, examples
   and shared-library files are extracted. This uses the official
   [openCARP image registry](https://opencarp.org/download/installation/install-docker)
   without accessing the Docker daemon. Extraction is an executable installation,
   not a container security boundary. The first download is about 1.3 GB and is
   setup work outside timed evaluation.
3. Install Python 3.12 with headers into `runtime/python` using uv's
   `UV_PYTHON_INSTALL_DIR`. Create `runtime/carputils-python` and install
   carputils from commit `49bc2a4eabc5efc019aab174142ddf89fda18812`, NumPy,
   SciPy, matplotlib and PyYAML. Keep its interpreter separate from the plugin.
4. Build the AutoCARP wheel; install it into `runtime/plugin`. Sync the evaluator's
   locked environment in `repo/.venv`. Supply the pinned references under
   `data/local/references`, prepared mesh under `data/local/heart/heart`,
   and original tissue field at `data/local/sheet-vm.igb`. When copying the
   existing Mac references, dereference their two absolute directory links
   (`rsync -aL`) or rebase them to relative links, and verify every raw-file
   hash against the original manifest. Original manifest paths are provenance;
   `inputs.json` records the actual supplied paths for each remote case.
5. Run the command below. It verifies the exact openCARP build and tutorial
   hashes, writes project-local carputils settings, model configuration and an
   environment file. No global host profile or provider setting is changed.

```bash
cd ~/Work/AutoCARP/repo
python3 -m evaluation.remote.configure ~/Work/AutoCARP \
  --endpoint http://YOUR_ERGO_SERVER:PORT/v1
. ../runtime/env.sh
```

The pinned simulator hash is `ffce19513ca90235192fff261160f53167921877`.
The official image manifest is
`sha256:fa0f280d871ab6010b3817a4d42b6f889abc1afc08bad87c9e3256338ffd406f`.
The known Ubuntu runtime needs one project-local `libgfortran.so.5` compatibility
link; system libraries and vLLM are not replaced. Tutorial names preserve their
upstream Linux capitalization, including `03A_study_prep_tuneCV`.

## Start, inspect, stop and retrieve

From SSH on Spark, after loading the environment above:

```bash
.venv/bin/python -m evaluation.remote.job start \
  --root "$PWD/../runs/my-job" --name my-job --timeout 360 \
  -- ../runtime/carputils-python/bin/python -m evaluation.ca09.quick \
  --spec "$PWD/../runtime/spec.json" --output "$PWD/../runs/my-results" \
  --references "$PWD/../data/local/references" \
  --mesh "$PWD/../data/local/heart/heart" \
  --sheet "$PWD/../data/local/sheet-vm.igb"
```

The command returns once tmux launches the worker. Use fresh job and result
directories. The normal check retains its five-minute budget and per-case limits;
this worker adds a six-minute outer deadline including cleanup. `--compare`
is an explicitly unscored Pi development comparison and needs a larger outer
deadline (for example 660 seconds). The current Spark setup installs Pi only.

You can disconnect SSH immediately, then reconnect later:

```bash
cd ~/Work/AutoCARP/repo
.venv/bin/python -m evaluation.remote.job status ../runs/my-job
tail -n 5 ../runs/my-job/stdout.jsonl
# To request a scoped stop, including descendant simulation processes:
.venv/bin/python -m evaluation.remote.job stop ../runs/my-job
```

`status.json` distinguishes queued, running, succeeded, failed, cancelled and
interrupted jobs. Actual exit codes and termination reasons are retained.
A completed check with a failed task is a failed job, even if other cases passed.
Full results remain on Spark until explicitly removed. From your Mac:

```bash
rsync -az Spark:Work/AutoCARP/runs/my-job/ runs/spark/my-job/
rsync -az Spark:Work/AutoCARP/runs/my-results/ runs/spark/my-results/
```

## Isolation and scientific interpretation

Linux uses a fail-closed [Landlock](https://docs.kernel.org/userspace-api/landlock.html)
filesystem adapter (ABI >= 3), with no sudo or user namespace requirement.
Both arms can read their own workspace, supplied inputs and common scientific/
agent runtimes. Inputs outside the case are read-only. The grader, other cases
and installed AutoCARP runtime are unreadable to the native arm; only treatment
gets the plugin runtime. Children inherit these rules. Case writes and temporary
files stay inside the case. This is project-scoped comparison isolation; network
and readable host files outside the project are not hermetically isolated.

Remote checks are separate from the stopped Mac cohort. Changing operating
system, architecture and host adapter requires a new recorded protocol before
scored research comparisons. Cached-input analysis, fresh simulation execution,
artifact acceptance and final agent completion are separate outcomes. One remote
smoke check cannot demonstrate improved efficacy across cardiac scales.

Run the full simulator/MCP test suite on Spark with:

```bash
bash evaluation/remote/check.sh /home/YOUR_USER/Work/AutoCARP
```

The Hermes recorded-transcript regression uses local historical evidence and
may skip on Spark; report that separately from simulator and isolation checks.
