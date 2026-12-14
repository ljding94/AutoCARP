#!/usr/bin/env bash
set -eu

if [ "$#" -ne 1 ]; then
  printf 'Usage: bash examples/cell-to-tissue/run-pi.sh /absolute/path/to/host-spec.json\n' >&2
  exit 2
fi

spec_path="$1"
if [ ! -f "$spec_path" ]; then
  printf 'Host spec not found: %s\n' "$spec_path" >&2
  exit 2
fi
spec_path="$(cd "$(dirname "$spec_path")" && pwd)/$(basename "$spec_path")"
checkout_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$checkout_root"

mkdir -p runs
evidence_root="$(mktemp -d "$checkout_root/runs/example-cell-to-tissue-pi.XXXXXX")"
printf 'Evidence directory: %s\n' "$evidence_root"

case_exit=0
uv run --locked python evaluation/ca06/host_acceptance.py run-case \
  --host pi --case positive --run-index 1 --spec "$spec_path" \
  --evidence-root "$evidence_root" || case_exit=$?

uv run --locked python evaluation/ca06/host_acceptance.py summarize \
  --evidence-root "$evidence_root"
printf 'Review: %s/index.html\n' "$evidence_root"
exit "$case_exit"
