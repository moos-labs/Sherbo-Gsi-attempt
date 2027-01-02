#!/usr/bin/env bash
# check.sh [armed_dir] [expected_dir] [state_file] [now_epoch] [lock_wait_s]
# Prints ALERT lines; exit 0 (1 on lock-timeout). Lane activity = its OWN heartbeat file only;
# shared checkpoint mtimes never mask a silent coordinator.
set -uo pipefail
ARMED="${1:-$HOME/workspace/tools/lane-watchdog/armed}"
EXPECTED="${2:-$HOME/workspace/tools/lane-watchdog/expected}"
STATE="${3:-/tmp/lane-watchdog-alerted.txt}"
NOW="${4:-$(date +%s)}"
LOCK_WAIT="${5:-5}"
mkdir -p "$(dirname "$STATE")"; touch "$STATE"
exec 9>"$STATE.lock"
flock -w "$LOCK_WAIT" 9 || { echo "ALERT lane-watchdog lock-timeout"; exit 1; }
alert() { # key message -- re-alert every 5m bucket, never alert-once-forever
  local key="$1:$((NOW/300))"
  grep -qx "$key" "$STATE" || { echo "$key" >> "$STATE"; echo "ALERT $2"; }
}
for since_file in "$ARMED"/*.since; do
  [ -e "$since_file" ] || continue
  name=$(basename "$since_file" .since)
  since=$(cat "$since_file" 2>/dev/null || echo "$NOW")
  hb="$ARMED/$name.heartbeat"
  if [ -e "$hb" ]; then newest=$(stat -c %Y "$hb"); else newest=$since; fi
  idle=$(( (NOW-newest)/60 ))
  [ "$idle" -ge 5 ] && alert "$name" "lane=$name silent=${idle}m"
done
for exp_file in "$EXPECTED"/*.since; do
  [ -e "$exp_file" ] || continue
  name=$(basename "$exp_file" .since)
  [ -e "$ARMED/$name.heartbeat" ] && continue
  since=$(cat "$exp_file" 2>/dev/null || echo "$NOW")
  idle=$(( (NOW-since)/60 ))
  [ "$idle" -ge 5 ] && alert "unarmed:$name" "lane=$name UNARMED silent=${idle}m"
done
