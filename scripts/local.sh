#!/usr/bin/env bash
# A whole subnet on this machine: local chain, subnet, three miners, and one sealed round on power cuts that are off now.
#   scripts/local.sh up      start the chain, make the subnet, start the miners
#   scripts/local.sh round   publish the open cuts and collect sealed answers
#   scripts/local.sh score   score every closed round and set weights
#   scripts/local.sh pause   stop the miners and the chain but keep the chain's blocks; "up" carries on
#                            (short breaks only: after hours it is far behind drand and can't reveal weights. Use down, then up)
#   scripts/local.sh down    stop the miners and the chain this script started
# The chain's memory grows as it runs: with 3 GB it was killed after 34 minutes, so pause it between rounds.
# Needs Docker (3 GB of memory) and python3 3.10 to 3.14. "round" also needs the recorder running: python3 recorder/record.py
set -euo pipefail
cd "$(dirname "$0")/.."
IMAGE=ghcr.io/raofoundation/subtensor-localnet:v602
NAME=ohmward-chain
RUN=data/local
PY=.venv/bin/python
KEY=//ohmward-validator
export BT_CHAIN_ENDPOINT="${BT_CHAIN_ENDPOINT:-ws://127.0.0.1:9944}"

[ -x "$PY" ] || { python3 -m venv .venv && .venv/bin/pip install -q -e '.[dev]'; }
mkdir -p "$RUN"
stop_miners() { if [ -f "$RUN/pids" ]; then xargs kill < "$RUN/pids" 2>/dev/null || true; rm -f "$RUN/pids"; fi; }

case "${1:-}" in
up)
  # a paused chain carries on where it was; --no-purge is what makes it keep its blocks
  docker start "$NAME" >/dev/null 2>&1 || {
    rm -f "$RUN/netuid"
    docker run -d --name "$NAME" -p 127.0.0.1:9944:9944 -p 127.0.0.1:9945:9945 "$IMAGE" True --no-purge >/dev/null
  }
  echo "waiting for the chain"
  for _ in $(seq 60); do
    [ "$(docker inspect -f '{{.State.Running}}' "$NAME")" = true ] || {
      docker logs --tail 20 "$NAME"; echo "the chain stopped. It runs four nodes: give Docker at least 3 GB of memory"; exit 1; }
    "$PY" -c 'import asyncio, bittensor as bt
async def go():
    async with bt.Subtensor("local") as c: assert await c.block() > 0
asyncio.run(asyncio.wait_for(go(), 5))' 2>/dev/null && break
    sleep 2
  done
  [ -s "$RUN/netuid" ] || "$PY" -m ohmward.localnet > "$RUN/netuid"
  stop_miners
  netuid=$(cat "$RUN/netuid")
  port=8101
  : > "$RUN/pids"
  for model in baseline simple copier; do
    nohup "$PY" -m ohmward.miner --model $model --key "//ohmward-$model" --netuid "$netuid" --port $port > "$RUN/$model.log" 2>&1 &
    echo $! >> "$RUN/pids"
    port=$((port + 1))
  done
  for model in baseline simple copier; do
    for _ in $(seq 30); do grep -qE "on port|Error" "$RUN/$model.log" && break; sleep 1; done
    grep "on port" "$RUN/$model.log" || { tail -5 "$RUN/$model.log"; exit 1; }
  done
  echo "subnet $netuid is up" ;;
round) "$PY" -m ohmward.validator open --key "$KEY" --netuid "$(cat "$RUN/netuid")" ;;
score) "$PY" -m ohmward.validator score --key "$KEY" --netuid "$(cat "$RUN/netuid")" ;;
pause)
  stop_miners
  docker stop -t 30 "$NAME" >/dev/null ;;
down)
  stop_miners
  docker rm -f "$NAME" >/dev/null 2>&1 || true ;;
*) sed -n '2,10p' "$0"; exit 1 ;;
esac
