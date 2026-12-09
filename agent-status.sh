#!/bin/sh
# Siebert status agent. Pings the gear and reports to the status site.
# Put it on an always-on box (Synology ALEX is a good home) and run it
# every minute from Task Scheduler / cron.
#
# --- edit these two lines ---
# secret and API url live in a small env file next to this script (srs-status.env).
# fallbacks below are placeholders - the installer writes the real values.
ENV_FILE="$(dirname "$0")/srs-status.env"
[ -f "$ENV_FILE" ] && . "$ENV_FILE"
SECRET="${SRS_AGENT_SECRET:-REPLACE_ME}"
API_URL="${SRS_API_URL:-https://srs-status.pages.dev/api/report}"
#
# --- targets: name|ip, one per line between the quote marks ---
# Lines starting with # are skipped. Edit names/ips to match your network.
# gateway is assumed at 10.10.0.1 - if your router sits elsewhere, edit it.
TARGETS="
internet|1.1.1.1
gateway|10.10.0.1
u6-pro|10.10.12.126
uap-ac-lite|10.10.0.113
us8-60w|10.10.2.67
synology-alex|10.10.2.102
proxmox-pve1|10.10.6.183
truenas|10.10.6.184
freepbx|10.10.8.55
test-1|10.10.9.192
"
# ----------------------------

JSON="{\"hosts\":["
first=1
echo "$TARGETS" | grep -v '^#' | grep -v '^$' | while IFS='|' read -r name ip; do
  [ -n "$name" ] || continue
  name=$(echo "$name" | tr -d ' ')
  ip=$(echo "$ip" | tr -d ' ')
  [ -n "$ip" ] || continue
  if out=$(ping -c 1 -W 2 "$ip" 2>/dev/null); then
    lat=$(echo "$out" | sed -n 's/.*time=\([0-9.]*\) ms.*/\1/p' | head -1)
    if [ -z "$lat" ]; then lat=null; else lat=$(echo "$lat" | cut -d. -f1); fi
    line="{\"name\":\"$name\",\"ok\":true,\"latency_ms\":$lat}"
  else
    line="{\"name\":\"$name\",\"ok\":false,\"latency_ms\":null}"
  fi
  if [ $first -eq 1 ]; then first=0; else printf '%s' "," ; fi
  printf '%s' "$line"
done > /tmp/srs_status_items.$$
ITEMS=$(cat /tmp/srs_status_items.$$); rm -f /tmp/srs_status_items.$$
[ -n "$ITEMS" ] || exit 0
JSON="$JSON$ITEMS]}"
curl -s -m 15 -X POST "$API_URL" \
  -H "x-agent-secret: $SECRET" \
  -H "Content-Type: application/json" \
  -d "$JSON" >/dev/null 2>&1
