#!/usr/bin/env bash
# Run an Ohmward validator on a small Ubuntu server, started again whenever it stops or the machine restarts.
# From a copy of this repo on the server:
#   sudo scripts/server.sh first ADDRESS      the validator that makes the rounds. ADDRESS: the server's own public IP
#   sudo scripts/server.sh second URL         a validator that checks another one's rounds, with its own recording
#   sudo scripts/server.sh record             only the recorder. Needs no key
#   sudo scripts/server.sh miners [NAME=MODEL ...]   example miners beside it, such as simple=example baseline=company
#   sudo scripts/server.sh look               is it all running, how much memory is left, and the last lines of its logs
# Put only hotkeys on a server, never the coldkey, which holds the TAO:
#   /home/ohmward/.bittensor/wallets/ohmward/hotkeys/validator     (and one for each miner)
# A validator needs 1 GB of memory and port 8808 open. KEY, NETUID and NETWORK change the defaults below.
set -euo pipefail
cd "$(dirname "$0")/.."
KEY="${KEY:-ohmward/validator}"
NETUID="${NETUID:-808}"
NETWORK="${NETWORK:-test}"
HOME_=/home/ohmward
APP=/opt/ohmward
DATA=/var/lib/ohmward

install_it() {
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq && apt-get install -y -qq python3-venv rsync iptables >/dev/null
  id ohmward >/dev/null 2>&1 || useradd --create-home --shell /usr/sbin/nologin ohmward
  # room to install and for a bad moment; nothing here should need it while running
  [ -e /swapfile ] || { fallocate -l 1G /swapfile && chmod 600 /swapfile && mkswap -q /swapfile && swapon /swapfile && echo '/swapfile none swap sw 0 0' >> /etc/fstab; }
  mkdir -p "$APP" "$DATA/raw" "$DATA/live"
  rsync -a --delete --exclude .git --exclude .venv --exclude data/raw --exclude data/live --exclude data/local ./ "$APP/"
  [ -x "$APP/.venv/bin/python" ] || python3 -m venv "$APP/.venv"
  "$APP/.venv/bin/pip" install -q -e "$APP"
  mkdir -p "$APP/data" && ln -sfn "$DATA/raw" "$APP/data/raw"
  chown -R ohmward: "$DATA"
}

unit() { # name, what it is, command
  cat > "/etc/systemd/system/$1.service" <<UNIT
[Unit]
Description=$2
After=network-online.target
Wants=network-online.target
[Service]
User=ohmward
WorkingDirectory=$APP
ExecStart=$APP/.venv/bin/python $3
Restart=always
RestartSec=15
Environment=PYTHONUNBUFFERED=1
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=read-only
PrivateTmp=yes
ReadWritePaths=$DATA
[Install]
WantedBy=multi-user.target
UNIT
  systemctl daemon-reload
  systemctl enable -q "$1"
  systemctl restart "$1"
}

need_key() {
  [ -s "$HOME_/.bittensor/wallets/${1%%/*}/hotkeys/${1#*/}" ] || { echo "put the hotkey at $HOME_/.bittensor/wallets/${1%%/*}/hotkeys/${1#*/} first" >&2; exit 1; }
  [ ! -e "$HOME_/.bittensor/wallets/${1%%/*}/coldkey" ] || { echo "there is a coldkey on this server. Take it off: it holds the TAO and nothing here needs it" >&2; exit 1; }
  chown -R ohmward: "$HOME_/.bittensor" && chmod -R go-rwx "$HOME_/.bittensor"
}

validator() {
  # one address may hold 20 connections, so nobody can use them all up by sending half a request on each
  cat > /etc/systemd/system/ohmward-limit.service <<'UNIT'
[Unit]
Description=Limit connections to the Ohmward validator
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c 'iptables -C INPUT -p tcp --syn --dport 8808 -m connlimit --connlimit-above 20 -j REJECT || iptables -I INPUT -p tcp --syn --dport 8808 -m connlimit --connlimit-above 20 -j REJECT'
[Install]
WantedBy=multi-user.target
UNIT
  systemctl daemon-reload
  systemctl enable -q --now ohmward-limit
  unit ohmward-validator "Ohmward validator" "-m ohmward.serve --key $KEY --netuid $NETUID --network $NETWORK --recording $DATA/raw --folder $DATA/live --weights $*"
}

case "${1:-}" in
record) install_it; unit ohmward-recorder "Ohmward recorder" recorder/record.py ;;
first) [ -n "${2:-}" ] || { sed -n '2,13p' "$0"; exit 1; }
  install_it; unit ohmward-recorder "Ohmward recorder" recorder/record.py; need_key "$KEY"; validator --address "$2" ;;
second) [ -n "${2:-}" ] || { sed -n '2,13p' "$0"; exit 1; }
  install_it; unit ohmward-recorder "Ohmward recorder" recorder/record.py; need_key "$KEY"; validator --follow "$2" ;;
miners) shift
  for x in "$@"; do
    need_key "${KEY%%/*}/${x%%=*}"
    unit "ohmward-miner-${x%%=*}" "Ohmward example miner ${x%%=*}" "-m ohmward.mine --key ${KEY%%/*}/${x%%=*} --netuid $NETUID --network $NETWORK --model ${x#*=}"
  done ;;
look)
  systemctl --no-pager --plain --no-legend list-units 'ohmward-*'
  free -m; df -h "$DATA" | tail -1
  for u in $(systemctl --plain --no-legend list-units 'ohmward-*' | awk '{print $1}'); do
    echo "== $u, $(($(systemctl show -p MemoryCurrent --value "$u") / 1048576)) MB"; journalctl -u "$u" -n 4 --no-pager -o cat; done ;;
*) sed -n '2,13p' "$0"; exit 1 ;;
esac
