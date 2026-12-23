#!/usr/bin/env bash
# Validate an attempt config against the P0 invariants in AGENTS.md.
#
# The invariants are pinned here, in code, because they must be identical on every
# attempt: a value that must never change must not be editable per attempt.
# The config carries only what varies: run id, endpoint URLs, Loki user id, sources.
#
# LLM-free: plain bash + jq. Reports every violation, one REJECT line each, then exits 1.
set -uo pipefail

cfg="${1:-}"
if [ -z "$cfg" ]; then
  echo "REJECT: no config path given"
  echo "usage: validate-config.sh <attempt.config.json>"
  exit 2
fi
if [ ! -f "$cfg" ]; then
  echo "REJECT: config file not found: $cfg"
  exit 1
fi
if ! jq -e . "$cfg" >/dev/null 2>&1; then
  echo "REJECT: not valid JSON: $cfg"
  exit 1
fi

# ---- pinned invariants: one place, shared with the writers and the audit cycle ----
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/pins.sh"
PIN_COUNTDOWN_FIRST="$PIN_COUNTDOWN_FIRST_S"
PIN_COUNTDOWN_MIN="$PIN_COUNTDOWN_MIN_S"
PIN_COUNTDOWN_MAX="$PIN_COUNTDOWN_MAX_S"
PIN_REPLY_TIMEOUT_S="$PIN_REPLY_WINDOW_S"

fails=0
reject() { echo "REJECT: $*"; fails=$((fails + 1)); }

# 1. nothing in the config may restate an invariant, and nothing unknown is allowed
while IFS= read -r key; do
  [ -z "$key" ] && continue
  case "$key" in
    run_id|grafana|sources) ;;
    labels)            reject "invariant in config: labels (pinned: $PIN_LABELS, and the run id is never a label)" ;;
    heartbeat_s)       reject "invariant in config: heartbeat_s (pinned: $PIN_HEARTBEAT_S)" ;;
    heartbeat_dead_s)  reject "invariant in config: heartbeat_dead_s (pinned: $PIN_HEARTBEAT_DEAD_S)" ;;
    countdown)         reject "invariant in config: countdown (pinned: first $PIN_COUNTDOWN_FIRST s, then random $PIN_COUNTDOWN_MIN-$PIN_COUNTDOWN_MAX s)" ;;
    audit)             reject "invariant in config: audit (pinned: last_n $PIN_LAST_N, reply window $PIN_REPLY_TIMEOUT_S s, stream 'log agent audit')" ;;
    verdict)           reject "invariant in config: verdict (pinned: $PIN_VERDICT)" ;;
    last_n)            reject "invariant in config: last_n (pinned: $PIN_LAST_N)" ;;
    reply_timeout_s)   reject "invariant in config: reply_timeout_s (pinned: $PIN_REPLY_TIMEOUT_S)" ;;
    *)                 reject "unknown key: $key" ;;
  esac
done < <(jq -r 'keys[]' "$cfg")

# 2. variables the config must carry
need_string() { # json-array-path label
  local p="$1" l="$2" v
  v=$(jq -r "getpath($p) // empty | if type==\"string\" then . else empty end" "$cfg" 2>/dev/null)
  if [ -z "$v" ]; then reject "missing or empty key: $l"; fi
}
need_string '["run_id"]' 'run_id'
need_string '["grafana","push_url"]' 'grafana.push_url'
need_string '["grafana","query_url"]' 'grafana.query_url'
need_string '["grafana","user_id"]' 'grafana.user_id'
need_string '["grafana","datasource_uid"]' 'grafana.datasource_uid'

nsrc=$(jq -r 'if (.sources|type)=="array" then (.sources|length) else 0 end' "$cfg" 2>/dev/null)
if [ "${nsrc:-0}" = "0" ]; then
  reject "missing or empty key: sources (must be a non-empty array)"
else
  bad=$(jq -r '[.sources[] | select((type != "string") or (length == 0))] | length' "$cfg" 2>/dev/null)
  [ "${bad:-0}" != "0" ] && reject "sources contains empty or non-string entries: $bad"
  dup=$(jq -r '[.sources[]] | group_by(.) | map(select(length > 1) | .[0]) | join(",")' "$cfg" 2>/dev/null)
  [ -n "$dup" ] && reject "duplicate source names: $dup"
  # a source the writer will refuse is a config that validates and then dies at runtime
  bad_src=$(jq -r --arg pin " $PIN_SOURCES " '[.sources[] as $s | select($pin | index(" " + $s + " ") == null) | $s] | join(",")' "$cfg" 2>/dev/null)
  [ -n "$bad_src" ] && reject "source not in the pinned source set ($PIN_SOURCES): $bad_src"
fi

# 3. credentials never live in the config: they come from the environment (README).
# A key that looks like one is refused by name, so a token cannot be added quietly.
leaky=$(jq -r '[paths(scalars) as $p | select((($p[-1]|tostring) | test("(?i)token|password|secret|apikey|api_key"))) | ($p|join("."))] | join(",")' "$cfg" 2>/dev/null)
[ -n "$leaky" ] && reject "credential-shaped key in config: $leaky (credentials come from the environment, never the config)"

if [ "$fails" -ne 0 ]; then
  echo "CONFIG REJECTED: $fails problem(s) in $cfg"
  exit 1
fi
echo "CONFIG OK: $cfg (invariants pinned: labels '$PIN_LABELS', heartbeat ${PIN_HEARTBEAT_S}s/${PIN_HEARTBEAT_DEAD_S}s dead, countdown ${PIN_COUNTDOWN_FIRST}s then ${PIN_COUNTDOWN_MIN}-${PIN_COUNTDOWN_MAX}s, last_n $PIN_LAST_N, window ${PIN_REPLY_TIMEOUT_S}s, verdict $PIN_VERDICT)"
