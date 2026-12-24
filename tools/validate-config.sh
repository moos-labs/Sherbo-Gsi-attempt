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

# ---- pinned invariants (AGENTS.md "P0 pins", main 182ff696) ----
PIN_LABELS="job source"
PIN_HEARTBEAT_S="10"
PIN_HEARTBEAT_DEAD_S="15"
PIN_COUNTDOWN_FIRST="1"
PIN_COUNTDOWN_MIN="60"
PIN_COUNTDOWN_MAX="600"
PIN_LAST_N="5"
PIN_REPLY_TIMEOUT_S="60"
PIN_VERDICT="exact-match"

fails=0
reject() { echo "REJECT: $*"; fails=$((fails + 1)); }

# 1. nothing in the config may restate an invariant, and nothing unknown is allowed
while IFS= read -r key; do
  [ -z "$key" ] && continue
  case "$key" in
    run_id|grafana|sources|inspection|attempt|runtime_tests|_comment*) ;;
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
attempt=$(jq -r '.attempt // "Sherbo-Gsi-attempt"' "$cfg")
case "$attempt" in
  *[!A-Za-z0-9\ _.-]*|"") reject "config-attempt-name attempt=$attempt" ;;
esac

# 1b. no credential-shaped key at any depth (#15) — refused by path name,
# value never echoed. Credentials are vault-only, never in a config.
while IFS= read -r key; do
  [ -z "$key" ] && continue
  reject "credential key in config: $key (credentials are vault-only)"
done < <(jq -r 'paths | map(tostring) as $p | select(any($p[]; test("^(token|secret|password|passwd|api_?key|private(_key)?|credential|auth)$|_(token|secret|password|passwd|api_?key|credential)$"; "i"))) | $p | join(".")' "$cfg")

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
  # source: "name" or {"name": ..., "plantable": bool} (#30 template shape)
  bad=$(jq -r '[.sources[] | select(
      if type == "string" then length == 0
      elif type == "object" then
        (([keys[] | select(startswith("_comment") | not)] - ["name", "plantable"]) | length > 0)
        or (.name | type != "string" or length == 0)
        or (has("plantable") and (.plantable | type != "boolean"))
      else true end)] | length' "$cfg" 2>/dev/null)
  [ "${bad:-0}" != "0" ] && reject "sources contains malformed entries: $bad"
  names=$(jq -r '[.sources[] | if type == "object" then .name else . end]' "$cfg" 2>/dev/null)
  dup=$(jq -r 'group_by(.) | map(select(length > 1) | .[0]) | join(",")' <<<"$names" 2>/dev/null)
  [ -n "$dup" ] && reject "duplicate source names: $dup"
  audit_src=$(jq -r 'map(select(. == "log agent audit")) | length' <<<"$names" 2>/dev/null)
  [ "${audit_src:-0}" != "0" ] && reject "source is the audit stream: log agent audit"
  # #128: only the primary source may be plantable (tee streams the
  # primary job log only); a plantable secondary rejects by name
  plantable_secondary=$(jq -r '[.sources[1:][] | select(
      if type == "string" then true
      elif type == "object" then (.plantable // true) == true
      else false end)
      | if type == "object" then .name else . end] | join(",")' "$cfg" 2>/dev/null)
  [ -n "$plantable_secondary" ] && reject "config-source-plantable-secondary name=$plantable_secondary"
fi

# inspection gaps may only narrow the pinned 60-600s countdown (#30)
if jq -e 'has("inspection")' "$cfg" >/dev/null 2>&1; then
  gaps_ok=$(jq -r 'if (.inspection | type) != "object" then "no"
    elif (([.inspection | keys[] | select(startswith("_comment") | not)] - ["challenge_gap_min_s", "challenge_gap_max_s"]) | length) > 0 then "no"
    else (.inspection.challenge_gap_min_s // 60) as $lo
       | (.inspection.challenge_gap_max_s // 600) as $hi
       | if ($lo | type) == "number" and ($hi | type) == "number"
            and $lo == ($lo | floor) and $hi == ($hi | floor)
            and 60 <= $lo and $lo <= $hi and $hi <= 600
         then "yes" else "no" end end' "$cfg" 2>/dev/null)
  [ "$gaps_ok" != "yes" ] && reject "inspection gaps outside pinned $PIN_COUNTDOWN_MIN-$PIN_COUNTDOWN_MAX s"
fi

if [ "$fails" -ne 0 ]; then
  echo "CONFIG REJECTED: $fails problem(s) in $cfg"
  exit 1
fi
echo "CONFIG OK: $cfg (invariants pinned: labels '$PIN_LABELS', heartbeat ${PIN_HEARTBEAT_S}s/${PIN_HEARTBEAT_DEAD_S}s dead, countdown ${PIN_COUNTDOWN_FIRST}s then ${PIN_COUNTDOWN_MIN}-${PIN_COUNTDOWN_MAX}s, last_n $PIN_LAST_N, window ${PIN_REPLY_TIMEOUT_S}s, verdict $PIN_VERDICT)"
