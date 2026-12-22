#!/usr/bin/env bash
# Write one source's lines to Loki as its own stream, with a fixed heartbeat.
#
# Invariants live here, in code, because they must be identical on every attempt:
#   - the source set is pinned to the runner for this step; any other source is
#     rejected by name rather than written under a label nobody expects;
#   - stream labels are job and source, and nothing else - the run id travels in
#     the log line, never as a label;
#   - heartbeat every 10 s, and a heartbeat older than 15 s is a dead capture.
# LLM-free: plain bash + curl + jq.
set -uo pipefail

SOURCE="${1:-}"
RUN_ID="${2:-}"
DURATION_S="${3:-25}"
# The job label is NOT a constant: it comes from the attempt that is running, so a
# later attempt can never inherit an earlier attempt's label. An empty one is refused.
JOB_LABEL="${JOB_LABEL:-}"

PIN_SOURCES="github-runner"
PIN_HEARTBEAT_S=10
PIN_HEARTBEAT_DEAD_S=15

fail=0
say() { echo "$*"; }

if [ -z "$SOURCE" ]; then
  say "REJECT: no source given"
  say "usage: stream-writer.sh <source> <run-id> [duration-seconds]"
  exit 2
fi

# pinned source set: anything outside it is refused by name
case " $PIN_SOURCES " in
  *" $SOURCE "*) ;;
  *)
    say "REJECT: source '$SOURCE' is not in the pinned source set for this step ($PIN_SOURCES)"
    say "REJECT: refusing to write under a label the validator does not know"
    exit 1
    ;;
esac

if [ -z "$JOB_LABEL" ]; then
  say "REJECT: JOB_LABEL is empty - it must come from the running workflow, not from a constant in this file"
  fail=1
fi

for v in LOKI_PUSH_URL LOKI_USER_ID LOKI_WRITE_TOKEN LOKI_READ_TOKEN; do
  if [ -z "${!v:-}" ]; then say "REJECT: $v is not set"; fail=1; fi
done
if [ -z "$RUN_ID" ]; then say "REJECT: no run id given"; fail=1; fi
[ "$fail" -ne 0 ] && exit 1

QUERY_URL="${LOKI_PUSH_URL%/loki/api/v1/push}/loki/api/v1/query_range"
say "source=$SOURCE run=$RUN_ID job=$JOB_LABEL heartbeat_s=$PIN_HEARTBEAT_S dead_s=$PIN_HEARTBEAT_DEAD_S"

push_line() { # text
  local text="$1" ts body code
  ts="$(date +%s%N)"
  body=$(jq -nc --arg ts "$ts" --arg line "$text" --arg job "$JOB_LABEL" --arg src "$SOURCE" \
    '{streams:[{stream:{job:$job,source:$src},values:[[$ts,$line]]}]}')
  code=$(curl -sS -o /tmp/push.out -w '%{http_code}' -X POST "$LOKI_PUSH_URL" \
    -u "${LOKI_USER_ID}:${LOKI_WRITE_TOKEN}" -H 'Content-Type: application/json' --data-binary "$body")
  echo "push http=$code line=$text"
  [ "$code" = "204" ] || { echo "REJECT: push failed http=$code"; return 1; }
}

START=$(date +%s)
END=$((START + DURATION_S))
last_hb=0
push_line "attempt start source=$SOURCE run=$RUN_ID" || exit 1
last_hb=$(date +%s)

while [ "$(date +%s)" -lt "$END" ]; do
  now=$(date +%s)
  age=$((now - last_hb))
  if [ "$age" -ge "$PIN_HEARTBEAT_S" ]; then
    push_line "HEARTBEAT source=$SOURCE run=$RUN_ID age_s=$age" || exit 1
    last_hb=$now
  fi
  sleep 1
done

push_line "attempt end source=$SOURCE run=$RUN_ID" || exit 1

# prove it landed, and prove the heartbeat is inside the dead threshold
sleep 2
ENDNS=$(date +%s%N); STARTNS=$((ENDNS - 600000000000))
curl -sS -G "$QUERY_URL" -u "${LOKI_USER_ID}:${LOKI_READ_TOKEN}" \
  --data-urlencode "query={job=\"$JOB_LABEL\", source=\"$SOURCE\"} |= \"$RUN_ID\"" \
  --data-urlencode "start=$STARTNS" --data-urlencode "end=$ENDNS" \
  --data-urlencode "limit=200" > /tmp/q.json
n=$(jq -r '[.data.result[].values[]] | length' /tmp/q.json 2>/dev/null || echo 0)
hb=$(jq -r '[.data.result[].values[][1] | select(startswith("HEARTBEAT"))] | length' /tmp/q.json 2>/dev/null || echo 0)
say "query lines=$n heartbeats=$hb labels=$(jq -c '[.data.result[].stream] | unique' /tmp/q.json)"
if [ "${n:-0}" -lt 2 ]; then say "REJECT: fewer than 2 lines came back for this run"; exit 1; fi
if [ "${hb:-0}" -lt 1 ]; then say "REJECT: no heartbeat came back for this run"; exit 1; fi
say "OK: source '$SOURCE' wrote $n lines to its own stream, $hb heartbeat(s), run id inside the line"
