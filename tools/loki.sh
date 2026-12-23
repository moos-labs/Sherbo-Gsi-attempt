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

# loki_post <source> <outfile> <body> -> sets LOKI_CODE, LOKI_ATTEMPT_REASON, LOKI_ATTEMPTS
#
# One POST, with both deadlines named separately, and a bounded retry. The three numbers are
# chosen, not inherited:
#   LOKI_CONNECT_TIMEOUT_S 20  a cold GitHub runner's TLS handshake to logs-prod-012 can exceed
#                              5 s, and a 5 s connect deadline turned "slow" into "broken" on the
#                              first push of a step (run 51231847740, step 3, REJECT 5.04 s after
#                              the step started, and the control never ran).
#   LOKI_PUSH_MAX_TIME_S   30  the whole request, above the connect deadline so the two cannot be
#                              confused, and still a hard ceiling.
#   LOKI_PUSH_ATTEMPTS      3  a first push that fails and succeeds on retry must not red a step;
#                              a push that exhausts the attempts must red by name. Sleep between
#                              attempts is LOKI_PUSH_RETRY_SLEEP_S (2), fixed.
# A timeout says WHICH deadline fired and with what value: the earlier message printed the
# max-time value when the connect deadline was the one that fired, which sends the next reader to
# the wrong bound.
loki_post() {
  local source="$1" out="$2" body="$3"
  local attempt=1 rc code max_s connect_s reason
  local t_conn t_app t_total tls err_tail
  max_s="${LOKI_PUSH_MAX_TIME_S:-30}"
  connect_s="${LOKI_CONNECT_TIMEOUT_S:-20}"
  LOKI_CODE=""; LOKI_ATTEMPT_REASON=""; LOKI_ATTEMPTS=0
  while [ "$attempt" -le "${LOKI_PUSH_ATTEMPTS:-3}" ]; do
    LOKI_ATTEMPTS=$attempt
    rc=0
    # THE DEADLINE IS NAMED FROM CURL'S OWN TIMING, NOT FROM ELAPSED. The first version compared
    # elapsed against max_s: a stall that began AFTER connect completed and lasted less than
    # max_s was then reported as connect-timed-out, which is the wrong bound and the same defect
    # item 35 was opened to remove. curl reports which phase it reached:
    #   time_connect     > 0 once the TCP connection is up
    #   time_appconnect  > 0 once the TLS handshake is done (0 for a plain-http URL)
    # A timeout with the connect phase incomplete is connect-timed-out and says connect_s; a
    # timeout with connect complete is request-timed-out, says max_time_s, and carries no
    # connect_s= because connect was never the problem.
    # stderr is captured so it can be PRINTED, not so it can be filed. The first version of this
    # sent it to "$out.err" and nothing ever read that file, which put the cause back in a file
    # nobody reads - the exact defect item 35 exists to remove. It is truncated per attempt and
    # its tail is carried into the reason below.
    : > "$out.err"
    curl -sS -o "$out" -w '%{http_code} %{time_connect} %{time_appconnect} %{time_total}' \
      --connect-timeout "$connect_s" --max-time "$max_s" \
      -X POST "$LOKI_PUSH_URL" \
      -u "${LOKI_USER_ID}:${LOKI_WRITE_TOKEN}" -H 'Content-Type: application/json' --data-binary "$body" \
      > "$out.w" 2>"$out.err"
    rc=$?
    err_tail=$(tail -c 300 "$out.err" 2>/dev/null | tr '\n' ' ' | tr -s ' ')
    [ -n "$err_tail" ] || err_tail=none
    read -r code t_conn t_app t_total < "$out.w" 2>/dev/null || true
    LOKI_CODE="$code"
    if [ "$rc" -eq 28 ]; then
      case "$LOKI_PUSH_URL" in https://*) tls=yes ;; *) tls=no ;; esac
      if awk -v c="${t_conn:-0}" -v a="${t_app:-0}" -v tls="$tls" 'BEGIN { exit !((c+0) > 0 && (tls == "no" || (a+0) > 0)) }'; then
        LOKI_ATTEMPT_REASON="request-timed-out max_time_s=$max_s time_connect=$t_conn time_total=$t_total stderr=$err_tail"
      else
        LOKI_ATTEMPT_REASON="connect-timed-out connect_s=$connect_s time_connect=$t_conn time_total=$t_total stderr=$err_tail"
      fi
    elif [ "$rc" -ne 0 ]; then
      LOKI_ATTEMPT_REASON="curl-error rc=$rc stderr=$err_tail"
    elif [ "$code" = "204" ]; then
      return 0
    elif [ "$code" -ge 500 ] 2>/dev/null || [ "$code" = "429" ]; then
      LOKI_ATTEMPT_REASON="http-$code (retryable) stderr=$err_tail"
    else
      LOKI_ATTEMPT_REASON="http-$code (permanent, not retried) stderr=$err_tail"
      return 1
    fi
    attempt=$((attempt + 1))
    [ "$attempt" -le "${LOKI_PUSH_ATTEMPTS:-3}" ] && sleep "${LOKI_PUSH_RETRY_SLEEP_S:-2}"
  done
  return 1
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
  if ! loki_post "$source" "$out" "$body"; then
    echo "REJECT: push failed source=$source attempts=$LOKI_ATTEMPTS reason=$LOKI_ATTEMPT_REASON body=$(head -c 300 "$out" 2>/dev/null)"
    return 1
  fi
  echo "push http=$LOKI_CODE attempts=$LOKI_ATTEMPTS line=$text"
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
  if ! loki_post "$source" "$out" "$body"; then
    echo "REJECT: batch push failed source=$source lines=$# attempts=$LOKI_ATTEMPTS reason=$LOKI_ATTEMPT_REASON body=$(head -c 300 "$out" 2>/dev/null)"
    return 1
  fi
  echo "push batch http=$LOKI_CODE attempts=$LOKI_ATTEMPTS lines=$# source=$source"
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
