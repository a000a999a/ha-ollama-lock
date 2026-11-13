#!/usr/bin/env bash
# Installs the network lock for ollama.service and the local API that toggles it.
# Networks that stay reachable can be overridden:
#   sudo ALLOW_NETS="127.0.0.0/8 ::1/128 192.168.1.0/24" bash install.sh
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run with sudo"; exit 1; }
systemctl cat ollama.service > /dev/null 2>&1 || { echo "ollama.service not found"; exit 1; }

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DROPIN_DIR=/etc/systemd/system/ollama.service.d
LOCK_CONF="$DROPIN_DIR/network-lock.conf"
TOKEN_DIR=/etc/ollama-lock-api
ALLOW_NETS="${ALLOW_NETS:-127.0.0.0/8 ::1/128 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10}"

mkdir -p "$DROPIN_DIR"
if [ -e "$LOCK_CONF" ] || [ -e "$LOCK_CONF.disabled" ]; then
  echo "Keeping existing lock file in $DROPIN_DIR"
else
  {
    echo "[Service]"
    echo "IPAddressDeny=any"
    for net in $ALLOW_NETS; do echo "IPAddressAllow=$net"; done
  } > "$LOCK_CONF"
  echo "Wrote $LOCK_CONF"
fi

install -m 755 "$HERE/ollama-lock-api" /usr/local/bin/ollama-lock-api
install -m 644 "$HERE/ollama-lock-api.service" /etc/systemd/system/ollama-lock-api.service

install -d -m 700 "$TOKEN_DIR"
if [ ! -s "$TOKEN_DIR/token" ]; then
  (umask 077; python3 -c "import secrets; print(secrets.token_urlsafe(32))" > "$TOKEN_DIR/token")
fi

systemctl daemon-reload
systemctl enable ollama-lock-api > /dev/null
systemctl restart ollama-lock-api
[ -e "$LOCK_CONF" ] && systemctl restart ollama.service
sleep 2

echo
echo "== Lock as systemd reports it for ollama.service =="
systemctl show ollama.service --property=IPAddressDeny --property=IPAddressAllow

echo
echo "== Test: a process under the same rules tries to reach the internet =="
allow_props=()
for net in $ALLOW_NETS; do allow_props+=(-p "IPAddressAllow=$net"); done
if systemd-run --wait --quiet --collect -p IPAddressDeny=any "${allow_props[@]}" \
     curl -s --max-time 5 -o /dev/null https://1.1.1.1; then
  echo "FAIL: the internet was reachable, this kernel does not enforce the rules"
  exit 1
else
  echo "PASS: the internet was not reachable"
fi

echo
echo "== API =="
curl -s -H "Authorization: Bearer $(cat "$TOKEN_DIR/token")" http://127.0.0.1:19877/status
echo
echo
echo "Token for the Home Assistant integration:"
cat "$TOKEN_DIR/token"
