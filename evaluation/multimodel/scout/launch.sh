#!/usr/bin/env bash
set -euo pipefail
umask 077
base=/home/ldq/Work/AutoCARP
payload=$base/runs/ca19-scout-payload.1
py=$base/runtime/ca19-plugin-swarm3/bin/python
cd "$base/campaigns/ca19-swarm-evaluator1"
[[ ! -f "$payload/STOP" ]]
case "${1:-}" in
  pilot)
    cd "$payload"
    "$py" -c 'import json; exit(json.load(open("nemotron-audit.json"))["state"] != "verified")'
    "$py" receipt.py
    "$py" latency.py
    "$py" pilot.py ;;
  scored)
    [[ ! -e "$base/runs/ca19-tier1-scout.1" && ! -e "$base/runs/ca19-tier1-scout-job.1" ]]
    digest=$("$py" "$payload/tier1.py" --key scout --freeze)
    [[ "$digest" =~ ^[0-9a-f]{64}$ ]]
    "$py" -m evaluation.remote.job start --root "$base/runs/ca19-tier1-scout-job.1" \
      --name ca19-scout-1 --timeout 86400 --cwd "$PWD" -- "$py" "$payload/tier1.py" --key scout --run "$digest" ;;
  *) exit 2 ;;
esac
