# CA-19 Scout on dedicated Spark

This is a separate Tier 1 experiment. The original queue stays unchanged. No fallback endpoint, automatic retries, held-out tasks or combined pilot scores.

## Access and capacity

The [NVIDIA checkpoint](https://huggingface.co/nvidia/Llama-4-Scout-17B-16E-Instruct-NVFP4/tree/9417590c9bc99b359f3ac66d1346ecd54249888e) requires account access. The owner must review the NVIDIA Open Model License and the referenced Llama 4 terms. Use a local authorized HF reader. Keep credentials off Spark. The manifest uses published SHA-256 values for LFS and Git object IDs for small files.

Spark has 121.6 GiB of unified memory. The model repository needs about 60.9 GiB. The proposed 75% allocation leaves roughly 30 GiB within the allocation for runtime overhead and KV cache, assuming all system memory were visible to CUDA. Actual CUDA capacity and context fit require startup validation. The switch checks for 100 GiB available after stopping the previous service and at least 8 GiB remaining after load. These are conservative operational checks. Preserve the startup logs and measure peak use during the long requests. The existing pinned ARM64 image previously imported vLLM on GB10. Verify its [Llama 4 parser and template](https://docs.vllm.ai/en/stable/features/tool_calling/) on the target before scoring.

## Build and stage

Run from the repository root. Use a fresh output path. Stage only after the dedicated Nemotron audit succeeds. Staging uses one temporary file at a time and checks the entire remote inventory. Preserve any partial transfer for inspection.

```sh
mkdir -p runs/scout
curl -fsSL https://raw.githubusercontent.com/vllm-project/vllm/cf5cea2da/examples/tool_chat_template_llama4_pythonic.jinja -o runs/scout/template
python3 evaluation/multimodel/scout/prepare.py runs/scout/payload runs/scout/template
python3 evaluation/multimodel/scout/stage.py runs/scout/payload
```

On Spark, review the staged files against the local manifest under runs/ca19-scout-payload.1. Run bash switch.sh from that directory with an administrator present for the single sudo operation. No sudoers changes. Startup failure triggers an attempt to restore the preserved Nemotron container. For a later rollback, use bash switch.sh rollback with administrator access after checking that no campaign is active. Verify the previous loopback service after restoration.

## Run and inspect

Run bash launch.sh pilot on Spark. Inspect receipts/results.json, latency.json, pilot/summary.json, per-case traces, isolation receipts, cleanup, grading checks and simulation outputs. Distinguish an unavailable tool or broken parser from a scientific failure. The four cases can all fail scientific checks and still qualify. Never rerun a case to obtain a better result.

After infrastructure review, bash launch.sh scored freezes the plan and starts a fresh detached job. Inspect runs/ca19-tier1-scout-job.1/status.json and runs/ca19-tier1-scout.1/cohort/run-status.json. Run python3 results.py in the payload directory after exit. It checks the completion hashes, ordered keys and verdicts before producing paired outcomes, usage coverage and an artifact inventory. Keep interruptions and failures for review.
