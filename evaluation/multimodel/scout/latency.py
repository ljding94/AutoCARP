"""Unscored synthetic long-prompt comparison. No tools, no benchmark prompts."""

import json, urllib.request, time, os
from pathlib import Path

os.umask(0o077)
d = Path(__file__).resolve().parent
from prepare import MODEL as model, URL as endpoint

host = "spark"
out = d / "latency.json"
if out.exists():
    raise FileExistsError(out)
rows = []
for i in range(3):
    prompt = f"Batch {i}. Copy the last 64 rows of this synthetic table verbatim, without extra commentary.\n"
    prompt += "".join(
        f"{n}, {n * 13 % 7919}, {n * 91 % 4231}, {n * 73 % 5711}\n" for n in range(1100)
    )
    data = dict(
        model=model,
        messages=[dict(role="user", content=prompt)],
        temperature=0,
        max_tokens=256,
        stream=True,
        stream_options=dict(include_usage=True),
    )
    req = urllib.request.Request(
        endpoint + "/chat/completions",
        data=json.dumps(data).encode(),
        headers={"Content-Type": "application/json"},
    )
    start = time.monotonic()
    first = None
    usage = {}
    with urllib.request.urlopen(req, timeout=180) as resp:
        for line in resp:
            if not line.startswith(b"data:") or b"[DONE]" in line:
                continue
            event = json.loads(line[5:])
            if event.get("usage"):
                usage = event["usage"]
            for choice in event.get("choices", []):
                delta = choice.get("delta", {})
                if first is None and any(
                    delta.get(k) for k in ("content", "reasoning", "reasoning_content")
                ):
                    first = time.monotonic()
    end = time.monotonic()
    if not first or usage.get("completion_tokens", 0) <= 1:
        raise RuntimeError("Incomplete stream")
    rows.append(
        dict(
            input_tokens=usage["prompt_tokens"],
            output_tokens=usage["completion_tokens"],
            first_s=round(first - start, 3),
            total_s=round(end - start, 3),
            decode_tps=round((usage["completion_tokens"] - 1) / (end - first), 2),
        )
    )
    print(rows[-1], flush=True)
    out.write_text(json.dumps(dict(model=model, host=host, attempts=rows), indent=2))
