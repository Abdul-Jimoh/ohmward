#!/usr/bin/env bash
# Our subnet on Bittensor's test network, from this machine. Test TAO has no value.
#   scripts/testnet.sh check     what exists and what the next step costs. Reads only, uses no key
#   scripts/testnet.sh make      make the subnet and register our names. Asks before each step, and for the wallet's password
#   scripts/testnet.sh miners    start the three example miners in the background
#   scripts/testnet.sh round     publish the cuts that are off now and collect sealed answers
#   scripts/testnet.sh score     score the closed rounds, and set weights that pay nobody: see below
#   scripts/testnet.sh stop      stop the miners this script started
# Only "make" uses the coldkey, which holds the TAO. The rest sign with the hotkeys that "make" creates; those hold none.
# Our miners and validator run side by side, so the miners publish 127.0.0.2, an address only this machine can reach.
# To let other people's validators call a miner, run ohmward.miner on a server and give its address with --ip.
# WALLET=name if yours isn't called ohmward. "round" also needs the recorder running: python3 recorder/record.py
set -euo pipefail
cd "$(dirname "$0")/.."
WALLET="${WALLET:-ohmward}"
KEEP=data/testnet          # the netuid and the rounds, kept in the repo
RUN=data/local/testnet     # logs and process ids, not kept
RECORDING=data/raw         # this machine's own recording. Never the unseen one the exam is on (data/local/london)
PY=.venv/bin/python

[ -x "$PY" ] || { python3 -m venv .venv && .venv/bin/pip install -q -e '.[dev]'; }
mkdir -p "$RUN"
netuid() { [ -s "$KEEP/netuid" ] || { echo "no subnet yet: run scripts/testnet.sh make" >&2; exit 1; }; cat "$KEEP/netuid"; }
stop_miners() { if [ -f "$RUN/pids" ]; then xargs kill < "$RUN/pids" 2>/dev/null || true; rm -f "$RUN/pids"; fi; }

case "${1:-}" in
check) "$PY" -m ohmward.subnet check --wallet "$WALLET" ;;
make) "$PY" -m ohmward.subnet make --wallet "$WALLET" ;;
miners)
  id=$(netuid)
  stop_miners
  port=8201
  for model in baseline simple copier; do
    nohup "$PY" -m ohmward.miner --network test --recording "$RECORDING" --model $model --key "$WALLET/$model" --netuid "$id" --port $port > "$RUN/$model.log" 2>&1 &
    echo $! >> "$RUN/pids"
    port=$((port + 1))
  done
  for model in baseline simple copier; do
    for _ in $(seq 90); do grep -qE "on port|Error" "$RUN/$model.log" && break; sleep 1; done
    grep "on port" "$RUN/$model.log" || { tail -5 "$RUN/$model.log"; exit 1; }
  done ;;
round) id=$(netuid); "$PY" -m ohmward.validator open --network test --recording "$RECORDING" --key "$WALLET/validator" --netuid "$id" --rounds "$KEEP/rounds" ;;
score)
  id=$(netuid)
  # Rounds about cuts from 2 January on stay sealed: those cuts are the next test on unseen data.
  # These rounds pay nobody. The first test found their reference weaker than the company's own estimate, which is free.
  "$PY" -m ohmward.validator score --network test --recording "$RECORDING" --key "$WALLET/validator" --netuid "$id" --rounds "$KEEP/rounds" \
    --cuts-before 2027-01-02T00:00:00+00:00 --pay-nobody ;;
stop) stop_miners ;;
*) sed -n '2,13p' "$0"; exit 1 ;;
esac
