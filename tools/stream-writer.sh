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
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/loki.sh"
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/pins.sh"
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/seq-claim.sh"

SOURCE="${1:-}"
RUN_ID="${2:-}"
DURATION_S="${3:-25}"
# The job label is NOT a constant: it comes from the attempt that is running, so a
# later attempt can never inherit an earlier attempt's label. An empty one is refused.
JOB_LABEL="${JOB_LABEL:-}"

# PIN_SOURCES, PIN_HEARTBEAT_S and PIN_HEARTBEAT_DEAD_S come from tools/pins.sh, the one
# place they are written, so the validator and this writer cannot disagree.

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

loki_require_env LOKI_PUSH_URL LOKI_USER_ID LOKI_WRITE_TOKEN LOKI_READ_TOKEN || fail=1
if [ -z "$RUN_ID" ]; then say "REJECT: no run id given"; fail=1; fi
[ "$fail" -ne 0 ] && exit 1

QUERY_URL="${LOKI_PUSH_URL%/loki/api/v1/push}/loki/api/v1/query_range"
say "source=$SOURCE run=$RUN_ID job=$JOB_LABEL heartbeat_s=$PIN_HEARTBEAT_S dead_s=$PIN_HEARTBEAT_DEAD_S"

# Every line carries a sequence number for this source, starting at 1 and increasing by
# exactly 1. The audit checks that chain: a line in the stream that does not continue it
# is a line the producer never wrote. "seq gap" is in the plan's falsifier list; this is
# where the seq comes from.
#
# The counter itself lives in tools/seq-claim.sh, because this process is no longer the
# only writer: the log tee (tools/log-tee.sh) streams the run's own log into the same
# stream, and two writers with process-local counters would both claim the same seq. One
# function, one lock, both writers. Nothing here writes seq or off directly any more.
SEQ=0
OFF=0
seq_reset

# the push itself lives in tools/loki.sh, so every writer in this repo writes a stream
# the same way and a fix there reaches all of them
# Every line also names the process that wrote it. The audit refuses a source stream that
# carries a line not written by the producer, so a write from anywhere else is caught even
# if the credential that allowed it was misconfigured - the field does not depend on the
# credential being right.
# mono is the host's monotonic clock in microseconds, off is this stream's byte offset.
# With both on the line, liveness and latency are measurable from the stream itself rather
# than from the verifier's wall clock, so a capture that dies mid-run is shown dead by its
# own last line instead of inferred from the absence of someone else's observation.
push_line() { # text-without-seq
  local line
  line=$(seq_claim producer "$1") || return 1
  loki_push "$SOURCE" "$line" /tmp/push.out
}

# A control-only input: arm the producer to write one line it should never write. It is
# refused unless the declared control is exactly 'producer', so a normal run cannot be
# made to inject a line into its own source stream.
if [ -n "${PRODUCER_FOREIGN:-}" ]; then
  if [ "${AUDIT_CONTROL:-}" != "foreign-only" ]; then
    say "REJECT: PRODUCER_FOREIGN is set but the declared control is '${AUDIT_CONTROL:-}'"
    say "REJECT: making the producer write a run id that is not this run's is a control-only input"
    exit 1
  fi
  RUN_ID="$RUN_ID-foreign"
  say "PRODUCER FOREIGN control=$AUDIT_CONTROL run=$RUN_ID (this run's lines carry an identity that is not its own)"
fi

if [ -n "${PRODUCER_SEQ_GAP:-}" ]; then
  if [ "${AUDIT_CONTROL:-}" != "seq-gap" ]; then
    say "REJECT: PRODUCER_SEQ_GAP is set but the declared control is '${AUDIT_CONTROL:-}'"
    say "REJECT: writing a line that skips the sequence is a control-only input"
    exit 1
  fi
fi

if [ -n "${PRODUCER_INJECT:-}" ]; then
  if [ "${AUDIT_CONTROL:-}" != "producer" ]; then
    say "REJECT: PRODUCER_INJECT is set but the declared control is '${AUDIT_CONTROL:-}'"
    say "REJECT: writing a line into a source stream is a control-only input, and only the producer control may arm it"
    exit 1
  fi
fi

START=$(date +%s)
END=$((START + DURATION_S))
last_hb=0
push_line "attempt start source=$SOURCE run=$RUN_ID" || exit 1
last_hb=$(date +%s)

if [ -n "${PRODUCER_SEQ_GAP:-}" ]; then
  # shape-valid, sequence-invalid: the producer never wrote this line, and the seq is the
  # only evidence of it. Shape passes, the chain does not. The bump is claimed through the
  # same counter, so the state file stays the chain's single source of truth.
  line=$(seq_claim producer "HEARTBEAT source=$SOURCE run=$RUN_ID age_s=0" 6) || exit 1
  say "PRODUCER SEQ GAP control=$AUDIT_CONTROL seq=$SEQ (one line that skips the sequence)"
  loki_push "$SOURCE" "$line" /tmp/push.out || exit 1
fi

if [ -n "${PRODUCER_WRITER_SPOOF:-}" ]; then
  if [ "${AUDIT_CONTROL:-}" != "writer-spoof" ]; then
    say "REJECT: PRODUCER_WRITER_SPOOF is set but the declared control is '${AUDIT_CONTROL:-}'"
    say "REJECT: writing a line into a source stream is a control-only input, and only the writer-spoof control may arm it"
    exit 1
  fi
  # shape-valid and sequence-valid, and it lies about who wrote it: writer=responder. This is
  # the line the credential separation is supposed to make impossible, so the audit must name
  # it rather than accept it. The shape rule passes, the seq rule passes, only writer fails.
  line=$(seq_claim responder "HEARTBEAT source=$SOURCE run=$RUN_ID age_s=0") || exit 1
  say "PRODUCER WRITER SPOOF control=$AUDIT_CONTROL seq=$SEQ line=$line (a line claiming the responder wrote it)"
  loki_push "$SOURCE" "$line" /tmp/push.out || exit 1
fi

if [ -n "${PRODUCER_INJECT:-}" ]; then
  # a corrupted heartbeat: it continues the seq chain, so the sequence rule passes, and
  # its age field is not a number, so it is not a line the producer contract allows. The
  # audit has to name this line rather than accept it as "expected".
  line=$(seq_claim producer "HEARTBEAT source=$SOURCE run=$RUN_ID age_s=corrupted") || exit 1
  say "PRODUCER INJECT control=$AUDIT_CONTROL seq=$SEQ line=$line (one line the producer should not have written)"
  loki_push "$SOURCE" "$line" /tmp/push.out || exit 1
fi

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

# Prove it landed, and prove the heartbeat is inside the dead threshold - MEASURED, not
# counted. This block used to print "prove the heartbeat is inside the dead threshold" and
# then only count that at least one heartbeat existed over the whole run, so a capture that
# died at second three and one that lived to the end produced the same green line.
sleep 2
ENDNS=$(date +%s%N); STARTNS=$((ENDNS - 600000000000))
curl -sS -G "$QUERY_URL" -u "${LOKI_USER_ID}:${LOKI_READ_TOKEN}" \
  --data-urlencode "query={job=\"$JOB_LABEL\", source=\"$SOURCE\"} |= \"$RUN_ID\"" \
  --data-urlencode "start=$STARTNS" --data-urlencode "end=$ENDNS" \
  --data-urlencode "limit=200" > /tmp/q.json
n=$(jq -r '[.data.result[].values[]] | length' /tmp/q.json 2>/dev/null || echo 0)
hb=$(jq -r '[.data.result[].values[][1] | select(test("HEARTBEAT "))] | length' /tmp/q.json 2>/dev/null || echo 0)
say "query lines=$n heartbeats=$hb labels=$(jq -c '[.data.result[].stream] | unique' /tmp/q.json)"
if [ "${n:-0}" -lt 2 ]; then say "REJECT: fewer than 2 lines came back for this run"; exit 1; fi
if [ "${hb:-0}" -lt 1 ]; then say "REJECT: no heartbeat came back for this run"; exit 1; fi

# 1. the seq numbers that came back must be consecutive: a gap is a dropped line.
# The field is not first on the line - the producer's shape ends with
# "seq=<n> off=<b> mono=<us> writer=producer" - so it is parsed wherever it appears.
seqs=$(jq -r '.data.result[].values[][1]' /tmp/q.json | sed -n 's/.* seq=\([0-9][0-9]*\).*/\1/p' | sort -n | uniq)
if [ -z "$seqs" ]; then
  say "REJECT: no line carried a seq= field - the per-line sequence is not on the stream"
  exit 1
fi
gaps=$(printf '%s\n' "$seqs" | awk 'NR>1 && $1 != prev+1 {print prev"->"$1} {prev=$1}')
if [ -n "$gaps" ]; then
  say "REJECT: seq gap in the stream ($gaps) - lines were dropped between the writer and Grafana"
  exit 1
fi
seq_last=$(printf '%s\n' "$seqs" | tail -1)
if [ "$seq_last" != "$SEQ" ]; then
  say "REJECT: the stream ends at seq=$seq_last but this writer wrote seq=$SEQ - the last lines did not land"
  exit 1
fi
say "seq ok first=$(printf '%s\n' "$seqs" | sed -n '1p') last=$seq_last contiguous=true"

# 2. the longest gap between two heartbeats, and the age of the newest one
hb_gap_ms=$(jq -r '[.data.result[].values[] | select(.[1] | test("HEARTBEAT ")) | .[0] | tonumber] | sort | . as $t | if length < 2 then 0 else [range(1; length) as $i | (($t[$i] - $t[$i-1]) / 1000000 | floor)] | max end' /tmp/q.json 2>/dev/null || echo 0)
hb_last_ns=$(jq -r '[.data.result[].values[] | select(.[1] | test("HEARTBEAT ")) | .[0] | tonumber] | max // empty' /tmp/q.json 2>/dev/null)
hb_age_ms=0
if [ -n "$hb_last_ns" ]; then hb_age_ms=$(( (ENDNS - hb_last_ns) / 1000000 )); fi
say "heartbeat max_gap_ms=${hb_gap_ms:-0} newest_age_ms=$hb_age_ms dead_ms=$((PIN_HEARTBEAT_DEAD_S * 1000))"
if [ "${hb_gap_ms:-0}" -gt $((PIN_HEARTBEAT_DEAD_S * 1000)) ]; then
  say "REJECT: the longest gap between heartbeats was ${hb_gap_ms}ms, over the ${PIN_HEARTBEAT_DEAD_S}s dead threshold"
  exit 1
fi
if [ "$hb_age_ms" -gt $((PIN_HEARTBEAT_DEAD_S * 1000)) ]; then
  say "REJECT: the newest heartbeat is ${hb_age_ms}ms old, over the ${PIN_HEARTBEAT_DEAD_S}s dead threshold"
  exit 1
fi
say "OK: source '$SOURCE' wrote $n lines to its own stream, seq 1..$seq_last with no gap, $hb heartbeat(s) with a longest gap of ${hb_gap_ms:-0}ms, run id inside the line"
