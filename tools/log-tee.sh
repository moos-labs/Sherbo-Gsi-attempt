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
if [ -n "${LOG_TEE_DROP_EVERY:-}" ] && [ "${AUDIT_CONTROL:-}" != "runner-log-lossy" ]; then
  echo "REJECT: LOG_TEE_DROP_EVERY is set but the declared control is '${AUDIT_CONTROL:-}'"
  echo "REJECT: dropping streamed log lines is a control-only input, and only runner-log-lossy may arm it"
  exit 1
fi
if [ -n "${LOG_TEE_BUFFER:-}" ] && [ "${AUDIT_CONTROL:-}" != "runner-log-buffered" ]; then
  echo "REJECT: LOG_TEE_BUFFER is set but the declared control is '${AUDIT_CONTROL:-}'"
  echo "REJECT: holding the log back until the end is a control-only input, and only runner-log-buffered may arm it"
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
declare -a buffered=()

stream_one() { # the local line, verbatim
  local l="$1" line
  lines_in=$((lines_in + 1))
  if [ -n "${LOG_TEE_DROP_EVERY:-}" ] && [ $(( lines_in % LOG_TEE_DROP_EVERY )) -eq 0 ]; then
    # the lossy control: the line is in the local log and never reaches the stream
    dropped=$((dropped + 1))
    event "LOG TEE DROPPED control=$AUDIT_CONTROL line_no=$lines_in"
    return 0
  fi
  line=$(seq_claim producer "LOG source=$SOURCE run=$RUN_ID step=$STEP" 0 " text=$l") || return 1
  if ! loki_push "$SOURCE" "$line" /tmp/log-tee-push.out >>/tmp/log-tee-push.txt 2>&1; then
    echo "REJECT: the log tee could not write line $lines_in to source '$SOURCE'"
    return 1
  fi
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

event "LOG TEE lines_in=$lines_in lines_streamed=$lines_streamed dropped=$dropped buffered=${LOG_TEE_BUFFER:-0} source=$SOURCE run=$RUN_ID"
