#!/usr/bin/env bash
# Seal a round on testnet every hour, on the hour, until stopped. Starts any miner that has died before each round.
#   scripts/hourly.sh            runs in the foreground; Ctrl-C stops the rounds and leaves the miners running. Log: data/local/testnet/rounds.log
# Needs scripts/testnet.sh make to be done and the recorder running: python3 recorder/record.py
# It keeps a Mac from falling asleep by itself. Closing the lid still stops it, and those rounds are missed.
set -uo pipefail
cd "$(dirname "$0")/.."
RUN=data/local/testnet
LOG=$RUN/rounds.log
mkdir -p "$RUN"
[ -s data/testnet/netuid ] || { echo "no subnet yet: run scripts/testnet.sh make" >&2; exit 1; }
if command -v caffeinate >/dev/null; then caffeinate -i -w $$ & fi

say() { echo "$(date -u +%FT%TZ) $*" | tee -a "$LOG"; }
miners_up() {
  [ -s "$RUN/pids" ] || return 1
  local n=0
  while read -r pid; do kill -0 "$pid" 2>/dev/null || return 1; n=$((n + 1)); done < "$RUN/pids"
  [ "$n" = 3 ]
}

while :; do
  miners_up || { say "starting the miners"; scripts/testnet.sh miners >> "$LOG" 2>&1 || say "the miners didn't all start"; }
  say "round"
  scripts/testnet.sh round >> "$LOG" 2>&1 || say "no round this hour"
  sleep $((3600 - $(date +%s) % 3600))
done
