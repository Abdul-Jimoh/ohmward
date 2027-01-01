#!/usr/bin/env bash
# Mine on Ohmward, subnet 808 of Bittensor's test network, with one command. No server and no open port needed.
#   scripts/mine.sh                       our example miner, under your name
#   scripts/mine.sh --model my_model.py   your own forecasts: see the top of ohmward/mine.py
# The first time, it installs what it needs into .venv, makes a wallet called ohmward-miner, and asks before spending any
# test TAO (a place costs well under 0.01, and test TAO has no value). Needs Python 3.10 to 3.14.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ ! -x .venv/bin/python ]; then
  for py in python3.13 python3.12 python3.11 python3.10 python3.14 python3; do
    command -v "$py" >/dev/null && "$py" -c 'import sys; sys.exit(not (3, 10) <= sys.version_info < (3, 15))' && break || py=""
  done
  [ -n "$py" ] || { echo "Python 3.10 to 3.14 is needed: https://www.python.org/downloads" >&2; exit 1; }
  "$py" -m venv .venv
fi
.venv/bin/python -c 'import bittensor, httpx, ohmward.mine' 2>/dev/null || {
  echo "installing what it needs, once. A minute or two, more on a slow connection"
  .venv/bin/pip install -q --disable-pip-version-check -e .
}
exec .venv/bin/python -m ohmward.mine "$@"
