#!/usr/bin/env bash
# The responder side of the audit cycle. THIS IS A STUB, NOT THE LOG AGENT.
#
# What the spec asks for is a reader that is not the process producing the logs: it
# reads the attempt's sources live and answers each challenge from what Grafana
# actually holds. This script is not that reader. It runs inside the same workflow as
# the runner, so the machinery it proves is real and the independence is not.
#
# It is labelled a stub on every line it writes and in the run output, and
# "independence not proven" is recorded as an open item. It must never be described as
# the log agent. Moos's ruling, 2026-12-23 00:29 EET.
#
# Modes, so one control can flip exactly one input:
#   answer    read the challenge, read the last 5 lines of every source at the
#             challenge instant, answer with the nonce - the honest path
#   mismatch  same, then deliberately alter one line per source, so the verifier must
#             fail and print both sides
#   silent    never answer, so the verifier must fail on the 60 s deadline itself
#
# LLM-free: plain bash + curl + jq.
set -uo pipefail
. "$(dirname "$0")/loki.sh"
. "$(dirname "$0")/controls.sh"

MODE="${1:-answer}"
RUN_ID="${RUN_ID:-}"
CONFIG="${CONFIG:-attempt.config.json}"
POLL_S="${POLL_S:-2}"

PIN_LAST_N=5
PIN_AUDIT_SOURCE="log agent audit"

say() { echo "$*"; }

case "$MODE" in answer|mismatch|silent) ;; *) say "REJECT: unknown responder mode '$MODE' (answer|mismatch|silent)"; exit 2 ;; esac

# ---------------------------------------------------------------------------
# This script is a control fixture. It refuses to start unless the run declares one of
# the controls that exists to exercise the responder, so a run that is not a control has
# no responder inside this workflow at all - not by convention: there is nothing here to
# answer with. 'seam' is deliberately NOT in the list; that control exists to prove this
# refusal.
# ---------------------------------------------------------------------------
if ! control_answered_in_workflow "${AUDIT_CONTROL:-}"; then
  say "REJECT: the in-workflow responder is a control fixture and will not start for AUDIT_CONTROL='${AUDIT_CONTROL:-}'"
  say "REJECT: a run that is not a control must be answered by a responder outside this workflow (p5/RESPONDER-CONTRACT.md); this run has none, and there is no fallback"
  say "REJECT: the controls it answers are $(controls_answered_in_workflow) (from tools/controls.sh)"
  exit 1
fi

fail=0
if [ -z "$RUN_ID" ]; then say "REJECT: RUN_ID is not set - the responder answers this run's challenges only"; fail=1; fi
if [ -z "${JOB_LABEL:-}" ]; then say "REJECT: JOB_LABEL is empty - it must come from the running workflow"; fail=1; fi
loki_require_env LOKI_PUSH_URL LOKI_USER_ID LOKI_WRITE_TOKEN LOKI_READ_TOKEN || fail=1
[ "$fail" -ne 0 ] && exit 1

mapfile -t SOURCES < <(jq -r '.sources[]?' "$CONFIG")
if [ "${#SOURCES[@]}" -eq 0 ]; then say "REJECT: the attempt config carries no sources"; exit 1; fi

say "AUDIT RESPONDER stub=TRUE independence=NOT-PROVEN mode=$MODE run=$RUN_ID job=$JOB_LABEL sources=$(printf '%s,' "${SOURCES[@]}" | sed 's/,$//')"

seen=""
while :; do
  now=$(date +%s%N)
  if ! loki_lines "$PIN_AUDIT_SOURCE" "$((now - 600000000000))" "$now" 50 backward " |= \"$RUN_ID\"" /tmp/responder-challenge.json; then
    say "REJECT: the responder could not read the audit stream; it cannot answer"
    sleep "$POLL_S"
    continue
  fi
  # direction=backward returns newest first, so the newest challenge is the first match -
  # taking the last one would re-read the oldest challenge forever and never answer again
  challenge=$(jq -r '[.data.result[] | .values[] | .[1] | select(startswith("AUDIT CHALLENGE "))] | first // empty' /tmp/responder-challenge.json 2>/dev/null || true)
  if [ -z "$challenge" ]; then sleep "$POLL_S"; continue; fi
  nonce=$(sed -n 's/.* nonce=\([0-9a-f]*\).*/\1/p' <<<"$challenge")
  cts=$(sed -n 's/.* challenge_ts_ns=\([0-9]*\).*/\1/p' <<<"$challenge")
  if [ -z "$nonce" ] || [ -z "$cts" ]; then
    say "REJECT: the newest challenge carries no nonce or no challenge instant: '$challenge'"
    sleep "$POLL_S"; continue
  fi
  case " $seen " in *" $nonce "*) sleep "$POLL_S"; continue ;; esac
  seen="$seen $nonce"

  say "AUDIT RESPONDER challenge seen nonce=$nonce challenge_ts_ns=$cts mode=$MODE"

  if [ "$MODE" = "silent" ]; then
    say "AUDIT RESPONDER stub=TRUE mode=silent nonce=$nonce decision=do-not-answer"
    sleep "$POLL_S"; continue
  fi

  # the last 5 lines of every source as they are in Grafana at the challenge instant
  body='{}'
  ok=1
  for src in "${SOURCES[@]}"; do
    if ! lines=$(loki_last_lines "$src" "$((cts + 1))" "$PIN_LAST_N" "/tmp/responder-$src.json"); then
      say "REJECT: the responder could not read source '$src' at challenge_ts_ns=$cts"; ok=0; break
    fi
    if [ "$(jq 'length' <<<"$lines")" -eq 0 ]; then
      say "REJECT: source '$src' returned no lines at challenge_ts_ns=$cts"; ok=0; break
    fi
    body=$(jq -c --arg s "$src" --argjson v "$lines" '. + {($s): $v}' <<<"$body")
  done
  [ "$ok" -eq 1 ] || { sleep "$POLL_S"; continue; }

  if [ "$MODE" = "mismatch" ]; then
    # deliberately not the last 5: one line per source is altered, so the verifier has
    # to name the exact line rather than notice a wholesale difference
    body=$(jq -c 'to_entries | map({key: .key, value: (.value | to_entries | map(if .key == 0 then (.value + " [stub-mismatch]") else .value end))}) | from_entries' <<<"$body")
    say "AUDIT RESPONDER stub=TRUE mode=mismatch nonce=$nonce decision=answer-with-altered-line"
  fi

  answer="AUDIT ANSWER nonce=$nonce run=$RUN_ID responder=stub mode=$MODE lines_json=$body"
  if ! loki_push "$PIN_AUDIT_SOURCE" "$answer"; then
    say "REJECT: the answer could not be written to the audit stream nonce=$nonce"
  fi
  sleep "$POLL_S"
done
