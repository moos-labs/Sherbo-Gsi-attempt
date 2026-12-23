#!/usr/bin/env bash
# Stream the run's own log to the source stream, as LOG lines on the producer's chain.
#
# Before this file, the only lines in a source stream were the producer's synthetic
# `attempt start` / `HEARTBEAT` / `attempt end`: the actual log of the run went to /tmp on
# the runner and reached nobody. Moos's 02:47 audit named it: "actual job log not streamed
# (only synthetic HEARTBEATs; stdout to /tmp logs)". This is the tee that closes it.
#
# Every line it writes goes through tools/seq-claim.sh, the same function and the same lock
# the heartbeat writer uses, so the two writers share one seq/off chain. The free text of a
# LOG line comes last, after every field, so a field is never read out of the text it
# carries.
#
# usage: <producer of lines> | tools/log-tee.sh <source> <run-id>
# LLM-free: plain bash + curl + jq.

set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
. "$HERE/loki.sh"
. "$HERE/pins.sh"
. "$HERE/seq-claim.sh"

SOURCE="${1:-}"
RUN_ID="${2:-}"
# The step that is printing these lines. Without it the stream has no per-step attribution at
# all, and a proof cannot say which step a line came from - which is how a live step's lines
# could be read as evidence about a buffered one.
STEP="${3:-unknown}"

if [ -z "$SOURCE" ] || [ -z "$RUN_ID" ]; then
  echo "REJECT: usage: log-tee.sh <source> <run-id> (reads the lines to stream on stdin)"
  exit 2
fi

case " $PIN_SOURCES " in
  *" $SOURCE "*) ;;
  *)
    echo "REJECT: source '$SOURCE' is not in the pinned source set for this step ($PIN_SOURCES)"
    exit 1
    ;;
esac

if [ -z "${JOB_LABEL:-}" ]; then
  echo "REJECT: JOB_LABEL is empty - it must come from the running workflow, not from a constant in this file"
  exit 1
fi

# Control-only inputs. A tee that drops lines, or that holds them back until the producer
# has stopped, is the made-to-fail shape of this whole check: the stream would look fine
# and carry the wrong thing. Both are refused unless the declared control is the one that
# arms them, so a normal run cannot be made lossy or buffered by an environment variable.
# The declared control, from the env when a step has already written it, and otherwise from the
# file that declares it. The first streamed step is the reason: it sets AUDIT_CONTROL for the
# steps after it and cannot see its own write, so without this the lossy control never armed its
# tee and the first step was never exercised by it.
if [ -z "${AUDIT_CONTROL:-}" ] && [ -f p4/control ]; then
  AUDIT_CONTROL="$(tr -d '[:space:]' < p4/control)"
  export AUDIT_CONTROL
fi
# The modulus is a job-level parameter now, so its PRESENCE is not the signal - the declared
# control is. It is armed only when the declaration says runner-log-lossy, and a value other than
# the one this workflow declares is refused rather than ignored: a variable that silently does
# nothing is how a control stops being one.
DROP_EVERY=0
if [ "${AUDIT_CONTROL:-}" = "runner-log-lossy" ]; then DROP_EVERY="${LOG_TEE_DROP_EVERY:-3}"; fi
if [ -n "${LOG_TEE_DROP_EVERY:-}" ] && [ "${LOG_TEE_DROP_EVERY}" != "3" ]; then
  echo "REJECT: LOG_TEE_DROP_EVERY is '${LOG_TEE_DROP_EVERY}', and the only modulus this workflow declares is 3"
  echo "REJECT: dropping streamed log lines is a control-only input, and only runner-log-lossy may arm it"
  exit 1
fi
if [ -n "${LOG_TEE_BUFFER:-}" ] && [ "${AUDIT_CONTROL:-}" != "runner-log-buffered" ]; then
  echo "REJECT: LOG_TEE_BUFFER is set but the declared control is '${AUDIT_CONTROL:-}'"
  echo "REJECT: holding the log back until the end is a control-only input, and only runner-log-buffered may arm it"
  exit 1
fi

# The planted source line's tee-loss control: the tee drops lines labelled planted@source, so the
# line is in the job log and NOT in the stream. That is the red the planted traversal assertion
# exists for, and only a tee that loses it can produce it - the fixture proves the assertion, this
# proves the pipeline.
PLANT_DROP=0
if [ "${AUDIT_CONTROL:-}" = "plant-source-lost" ]; then PLANT_DROP=1; fi
if [ -n "${LOG_TEE_DROP_PLANTED:-}" ] && [ "${AUDIT_CONTROL:-}" != "plant-source-lost" ]; then
  echo "REJECT: LOG_TEE_DROP_PLANTED is set but the declared control is '${AUDIT_CONTROL:-}'"
  echo "REJECT: dropping the planted source line is a control-only input, and only plant-source-lost may arm it"
  exit 1
fi

# The tee's own events go to a file as well as to the screen. They are not stream content
# (they are the tee talking about itself), so they must not go into the local capture the
# proof compares - but a check that reads the run's evidence has to be able to find them, and
# a control that drops every third line from the display can drop the very line that says so.
EVENTS="${LOG_TEE_EVENTS:-/tmp/log-tee-events.log}"
event() { printf '%s\n' "$*"; printf '%s\n' "$*" >> "$EVENTS"; }

lines_in=0
lines_streamed=0
dropped=0
push_ok=0
last_push=none
declare -a buffered=()

stream_one() { # the local line, verbatim
  local l="$1" line
  lines_in=$((lines_in + 1))
  if [ "${PLANT_DROP:-0}" = "1" ] && [ "${l#planted@source }" != "$l" ]; then
    # the planted source line, in the local log and never in the stream: the traversal assertion
    # must read source-not-in-stream by name
    dropped=$((dropped + 1))
    event "LOG TEE DROPPED PLANTED control=$AUDIT_CONTROL line_no=$lines_in"
    return 0
  fi
  if [ "${DROP_EVERY:-0}" -gt 0 ] && [ $(( lines_in % DROP_EVERY )) -eq 0 ]; then
    # the lossy control: the line is in the local log and never reaches the stream
    dropped=$((dropped + 1))
    event "LOG TEE DROPPED control=$AUDIT_CONTROL line_no=$lines_in"
    return 0
  fi
  line=$(seq_claim producer "LOG source=$SOURCE run=$RUN_ID step=$STEP" 0 " text=$l") || return 1
  # The cause goes to the JOB LOG, not only to a file on the runner. Writing loki_push's diagnosis
  # to /tmp/log-tee-push.txt and printing only "could not write line 1" is how the failure that
  # stopped every control on head b9f1610 (run 51231847740, step 3) came to have no diagnosis at
  # all: the http code, the deadline that fired and the attempt count were all in the file nobody
  # reads. On success the same line is kept in the file and counted on the summary line below, so
  # nothing is discarded either way.
  local push_out
  if ! push_out=$(loki_push "$SOURCE" "$line" /tmp/log-tee-push.out 2>&1); then
    printf '%s\n' "$push_out" | sed 's/^/LOKI PUSH FAILED /' >> /tmp/log-tee-push.txt
    printf '%s\n' "$push_out" | sed 's/^/LOKI PUSH FAILED /'
    echo "REJECT: the log tee could not write line $lines_in to source '$SOURCE'"
    return 1
  fi
  printf '%s\n' "$push_out" >> /tmp/log-tee-push.txt
  push_ok=$((push_ok + 1))
  last_push=$(printf '%s\n' "$push_out" | sed -n '1p')
  lines_streamed=$((lines_streamed + 1))
  printf '%s\n' "$l"
}

while IFS= read -r l || [ -n "$l" ]; do
  if [ -n "${LOG_TEE_BUFFER:-}" ]; then
    buffered+=("$l")
    continue
  fi
  stream_one "$l" || exit 1
done

if [ -n "${LOG_TEE_BUFFER:-}" ]; then
  # the buffered control: everything the run printed, written in one burst after the run
  # stopped, so the stream carries the right lines in the wrong relationship to the
  # heartbeats that were written while they were being held
  event "LOG TEE BUFFERED control=$AUDIT_CONTROL lines=${#buffered[@]} (writing them all now)"
  for l in "${buffered[@]}"; do
    stream_one "$l" || exit 1
  done
fi

event "LOG TEE lines_in=$lines_in lines_streamed=$lines_streamed dropped=$dropped buffered=${LOG_TEE_BUFFER:-0} push_ok=$push_ok last_push='$last_push' source=$SOURCE run=$RUN_ID"
