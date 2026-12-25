#!/usr/bin/env bash
# Reviewed administrator operation. No persistent privilege changes.
set -euo pipefail
base=/home/ldq/Work/AutoCARP/runs/ca19-scout-payload.1
cd "$base"
[[ $(id -u) != 0 ]]
if [[ ${1:-} == rollback ]]; then
  sudo /usr/bin/docker stop -t 120 autocarp-scout
  sudo /usr/bin/docker start 056b0922b900871a7ba83ef1e9988de33ee4726e2f8b35d69dc461768dbc5ef1
  exit
fi
[[ ! -e STOP && ! -e switch.log ]]
(cd .. && python3 "$base/audit_spark_continuation.py") > nemotron-audit.json
python3 -c 'import json; exit(json.load(open("nemotron-audit.json"))["state"]!="verified")'
python3 prepare.py --verify
echo '3fe950790d033a6ee07a563fb6ad7c34e40f860b8ff99333b0b0aed6204ba258  tool.jinja' | sha256sum -c -
sudo /bin/bash -seu <<'ADMIN' 2>&1 | tee switch.log
set -o pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
cd /
old=056b0922b900871a7ba83ef1e9988de33ee4726e2f8b35d69dc461768dbc5ef1
image=vllm/vllm-openai@sha256:a6535c1e44c6e042b7bca8ff04c4a51d1bd4b0170cc4685a2057103cfb5da79b
base=/home/ldq/Work/AutoCARP/runs/ca19-scout-payload.1
[[ $(docker inspect -f '{{.State.Running}} {{.HostConfig.AutoRemove}}' "$old") == 'true false' ]]
[[ $(docker image inspect -f '{{.Architecture}}' "$image") == arm64 ]]
[[ ! -e "$base/STOP" ]]
docker run --rm --network none --entrypoint python3 "$image" -c 'from vllm.tool_parsers import ToolParserManager; print(ToolParserManager.get_tool_parser("llama4_pythonic"))'
new=$(docker create --name autocarp-scout --gpus all --shm-size=4g --security-opt=no-new-privileges --cap-drop ALL --cap-add DAC_OVERRIDE \
  -p 127.0.0.1:18032:8000 --mount "type=bind,src=$base/model,dst=/weights/model,readonly" \
  --mount "type=bind,src=$base/tool.jinja,dst=/weights/tool.jinja,readonly" \
  -e HF_HUB_OFFLINE=1 -e VLLM_NO_USAGE_STATS=1 -e DO_NOT_TRACK=1 \
  "$image" /weights/model --host 0.0.0.0 --port 8000 --served-model-name llama-4-scout-17b-16e-instruct-nvfp4 \
  --max-num-seqs 1 --max-model-len 114688 --gpu-memory-utilization 0.75 --max-num-batched-tokens 8192 \
  --language-model-only --enable-auto-tool-choice --tool-call-parser llama4_pythonic --chat-template /weights/tool.jinja)
[[ "$new" =~ ^[0-9a-f]{64}$ ]]
echo "$new"
rollback() {
  trap - EXIT INT TERM
  docker logs --tail 60 "$new" || true
  docker stop -t 120 "$new" || true
  docker start "$old" || echo "URGENT restore $old manually"
  exit 1
}
trap rollback EXIT INT TERM
docker stop -t 120 "$old"
grep -E 'MemTotal|MemAvailable' /proc/meminfo
awk '/MemAvailable/ {exit ($2 < 100*1024*1024)}' /proc/meminfo
docker start "$new"
for i in {1..180}; do
  [[ ! -e "$base/STOP" && $(docker inspect -f '{{.State.Running}}' "$new") == true ]]
  if curl --noproxy '*' -fsS --max-time 5 http://127.0.0.1:18032/v1/models 2>/dev/null | python3 -I -c 'import json,sys; exit([m["id"] for m in json.load(sys.stdin)["data"]]!=["llama-4-scout-17b-16e-instruct-nvfp4"])' 2>/dev/null; then
    docker port "$new" 8000/tcp | grep -Fx '127.0.0.1:18032'
    grep MemAvailable /proc/meminfo
    awk '/MemAvailable/ {exit ($2 < 8*1024*1024)}' /proc/meminfo
    trap - EXIT INT TERM
    exit 0
  fi
  sleep 10
done
exit 1
ADMIN
