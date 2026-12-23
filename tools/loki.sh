#!/usr/bin/env bash
# The one place that talks to Loki. Push a line, query lines back.
#
# Every script that writes or reads a stream goes through these two functions, so the
# credential handling, the http status handling and the response parsing exist once.
# stream-writer.sh uses the same functions, so a fix here reaches every writer.
#
# Credentials come from the environment and are never printed:
#   LOKI_PUSH_URL, LOKI_USER_ID, LOKI_WRITE_TOKEN, LOKI_READ_TOKEN
#
# Every line is checked against tools/secret-guard.sh before it is pushed: a line that
# carries a credential is refused here, so it never reaches the stream or the run log.
#
# LLM-free: plain bash + curl + jq.
set -uo pipefail
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/secret-guard.sh"

# loki_require_env -> REJECT each missing variable by name, return 1 if any is missing.
loki_require_env() {
  local fail=0 v
  for v in "$@"; do
    if [ -z "${!v:-}" ]; then echo "REJECT: $v is not set"; fail=1; fi
  done
  return "$fail"
}

# loki_query_url -> the query_range URL derived from the push URL, so the two can never
# point at different Loki instances.
loki_query_url() {
  printf '%s' "${LOKI_PUSH_URL%/loki/api/v1/push}/loki/api/v1/query_range"
}

# loki_push <source> <line> [outfile]
# Prints the http status and the line pushed; returns 1 on anything but 204, so a caller
# can never mistake a rejected push for a written line.
loki_push() {
  local source="$1" text="$2" out="${3:-/tmp/loki-push.out}"
  local ts body code leak
  # the guard runs before the line exists anywhere else: a leaked credential is a
  # failure of the run, not a line with a note next to it
  if leak=$(secret_leak "$text"); then
    echo "REJECT: refusing to write a line that carries a credential ($leak) source=$source"
    return 1
  fi
  ts="$(date +%s%N)"
  body=$(jq -nc --arg ts "$ts" --arg line "$text" --arg job "$JOB_LABEL" --arg src "$source" \
    '{streams:[{stream:{job:$job,source:$src},values:[[$ts,$line]]}]}')
  # A request with no deadline hangs for as long as the far end holds the socket open, and one
  # stalled request is enough to hold a whole step: the capture was bounded at the step and the
  # single POST inside it was not. LOKI_PUSH_MAX_TIME_S is the hard per-request deadline, and a
  # timeout reds BY NAME with the deadline in it, distinct from a slow capture overall.
  local rc=0
  code=$(curl -sS -o "$out" -w '%{http_code}' --connect-timeout "${LOKI_CONNECT_TIMEOUT_S:-5}" \
    --max-time "${LOKI_PUSH_MAX_TIME_S:-10}" \
    -X POST "$LOKI_PUSH_URL" \
    -u "${LOKI_USER_ID}:${LOKI_WRITE_TOKEN}" -H 'Content-Type: application/json' --data-binary "$body") || rc=$?
  if [ "$rc" -eq 28 ]; then
    echo "REJECT: push timed out after ${LOKI_PUSH_MAX_TIME_S:-10}s source=$source reason=request-timed-out"
    return 1
  fi
  echo "push http=$code line=$text"
  if [ "$code" != "204" ]; then
    echo "REJECT: push failed http=$code source=$source body=$(head -c 300 "$out" 2>/dev/null)"
    return 1
  fi
  return 0
}

# loki_push_batch <source> <outfile> <line>...
# One POST for many lines of one source, same stream, same deadline. Loki takes an array of
# values in one stream entry, so a page of N lines costs one round trip per chunk instead of N:
# the capture was linear in page size, which is why a 700-line page took 175-350 s and hit the
# 180 s bound on every run. The seqs are still claimed one per line by the caller - the batch is
# only the transport, so the one-claim-function rule is untouched.
loki_push_batch() {
  local source="$1" out="$2"; shift 2
  local ts body code rc=0 leak l values="[]"
  [ "$#" -gt 0 ] || return 0
  for l in "$@"; do
    if leak=$(secret_leak "$l"); then
      echo "REJECT: refusing to write a line that carries a credential ($leak) source=$source"
      return 1
    fi
    values=$(jq -c --arg ts "$(date +%s%N)" --arg line "$l" '. + [[$ts,$line]]' <<<"$values")
  done
  ts="$(date +%s%N)"
  body=$(jq -nc --arg job "$JOB_LABEL" --arg src "$source" --argjson v "$values" \
    '{streams:[{stream:{job:$job,source:$src},values:$v}]}')
  code=$(curl -sS -o "$out" -w '%{http_code}' --connect-timeout "${LOKI_CONNECT_TIMEOUT_S:-5}" \
    --max-time "${LOKI_PUSH_MAX_TIME_S:-10}" \
    -X POST "$LOKI_PUSH_URL" \
    -u "${LOKI_USER_ID}:${LOKI_WRITE_TOKEN}" -H 'Content-Type: application/json' --data-binary "$body") || rc=$?
  if [ "$rc" -eq 28 ]; then
    echo "REJECT: batch push timed out after ${LOKI_PUSH_MAX_TIME_S:-10}s source=$source lines=$# reason=request-timed-out"
    return 1
  fi
  if [ "$code" != "204" ]; then
    echo "REJECT: batch push failed http=$code source=$source lines=$# body=$(head -c 300 "$out" 2>/dev/null)"
    return 1
  fi
  echo "push batch http=$code lines=$# source=$source"
  return 0
}

# loki_lines <source> <start_ns> <end_ns> <limit> <direction> <selector-extra> <outfile>
# Writes the raw query_range response to <outfile> and prints nothing on success.
# Returns 1 on a non-200 or an unparseable body. The caller decides what an empty result
# means - it is never silently treated as "no problem".
loki_lines() {
  local source="$1" start="$2" end="$3" limit="$4" dir="$5" extra="$6" out="$7"
  local query code
  query="{job=\"$JOB_LABEL\", source=\"$source\"}$extra"
  code=$(curl -sS -G -o "$out" -w '%{http_code}' "$(loki_query_url)" \
    -u "${LOKI_USER_ID}:${LOKI_READ_TOKEN}" \
    --data-urlencode "query=$query" \
    --data-urlencode "start=$start" \
    --data-urlencode "end=$end" \
    --data-urlencode "limit=$limit" \
    --data-urlencode "direction=$dir")
  if [ "$code" != "200" ]; then
    echo "REJECT: loki query failed http=$code source=$source query=$query body=$(head -c 300 "$out" 2>/dev/null)"
    return 1
  fi
  if ! jq -e '.data.result' "$out" >/dev/null 2>&1; then
    echo "REJECT: loki query returned no .data.result source=$source body=$(head -c 300 "$out" 2>/dev/null)"
    return 1
  fi
  return 0
}

# loki_last_lines <source> <end_ns> <n> <outfile>
# The last <n> lines of <source> as they are in Grafana at <end_ns>, oldest first, one
# line per array element in a JSON array. Empty array means the source had no lines in
# the lookback window - the caller must treat that as a failure, not as agreement.
loki_last_lines() {
  local source="$1" end="$2" n="$3" out="$4"
  local start=$(( end - 86400000000000 ))  # 24 h lookback
  if ! loki_lines "$source" "$start" "$end" "$n" backward "" "$out"; then
    return 1
  fi
  # direction=backward returns newest first per stream; flatten every stream of this
  # source, order by timestamp ascending, then take the last n.
  jq -c '[.data.result[] | .values[]] | sort_by(.[0]) | .[-'"$n"':] | map(.[1])' "$out"
}
