#!/usr/bin/env bash
# A whole subnet on this machine: local chain, subnet, a validator that runs by itself, and three miners.
#   scripts/local.sh up      start everything. The first round opens within three minutes
#   scripts/local.sh second  add a second validator, which checks the first one's rounds
#   scripts/local.sh log     what the validator and the miners are doing (Ctrl-C stops looking, not them)
#   scripts/local.sh pause   stop it all but keep the chain's blocks; "up" carries on
#                            (short breaks only: after hours the chain is far behind drand and can't reveal weights. Use down, then up)
#   scripts/local.sh down    stop it all
# The chain's memory grows as it runs: with 3 GB it was killed after 34 minutes. A round takes about 7 hours to close, so this
# shows the rounds being made and sealed, not paid.
# Needs Docker (3 GB of memory) and python3 3.10 to 3.14. Starts recorder/record.py if it isn't running.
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
# only if it is still ours: after a restart the same number can belong to another program
stop_ours() {
  [ -f "$RUN/pids" ] || return 0
  while read -r pid; do
    case "$(ps -o command= -p "$pid" 2>/dev/null)" in *ohmward.*|*recorder/record.py*) kill "$pid" 2>/dev/null || true ;; esac
  done < "$RUN/pids"
  rm -f "$RUN/pids"
}

case "${1:-}" in
up)
  # a paused chain carries on where it was; --no-purge is what makes it keep its blocks
  docker start "$NAME" >/dev/null 2>&1 || {
    rm -f "$RUN/netuid"
    # its nodes normally forget blocks after a minute; testnet keeps them for weeks, and rechecking a round reads them
    docker run -d --name "$NAME" -p 127.0.0.1:9944:9944 -p 127.0.0.1:9945:9945 --entrypoint bash "$IMAGE" -c \
      'sed -i "s/^    --validator$/& --state-pruning=archive/" /scripts/localnet.sh && exec /scripts/localnet.sh True --no-purge' >/dev/null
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
  # the local chain sometimes drops a transaction; running this again carries on from what the chain shows as done
  [ -s "$RUN/netuid" ] || "$PY" -m ohmward.localnet > "$RUN/netuid" || { sleep 5; "$PY" -m ohmward.localnet > "$RUN/netuid"; }
  stop_ours
  netuid=$(cat "$RUN/netuid")
  start() { nohup "$PY" -m "$@" > "$RUN/$NAMED.log" 2>&1 & echo $! >> "$RUN/pids"; }
  if ! pgrep -f recorder/record.py >/dev/null; then
    nohup python3 recorder/record.py > "$RUN/recorder.log" 2>&1 &
    echo $! >> "$RUN/pids"
  fi
  NAMED=validator start ohmward.serve --key "$KEY" --netuid "$netuid" --folder "$RUN/live" --host 127.0.0.1 --address 127.0.0.2 --weights
  NAMED=example start ohmward.mine --key //ohmward-simple --network local --netuid "$netuid"
  NAMED=copy start ohmward.mine --key //ohmward-copier --network local --netuid "$netuid"
  NAMED=company start ohmward.mine --key //ohmward-baseline --network local --netuid "$netuid" --model company
  echo "subnet $netuid is up. See: scripts/local.sh log" ;;
second)
  nohup "$PY" -m ohmward.serve --key //ohmward-second --netuid "$(cat "$RUN/netuid")" --folder "$RUN/second" --host 127.0.0.1 --port 8809 \
    --follow http://127.0.0.1:8808 > "$RUN/second.log" 2>&1 &
  echo $! >> "$RUN/pids"
  echo "started. Its log is $RUN/second.log" ;;
log) tail -n 20 -f "$RUN"/{validator,example,copy,company}.log ;;
pause)
  stop_ours
  docker stop -t 30 "$NAME" >/dev/null ;;
down)
  stop_ours
  docker rm -f "$NAME" >/dev/null 2>&1 || true ;;
*) sed -n '2,12p' "$0"; exit 1 ;;
esac
