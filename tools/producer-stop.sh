#!/usr/bin/env bash
# End the producer and read the status it wrote.
#
# The producer is started in the first streamed step and lives for the whole job, so the last
# streamed step has to end it: it writes a stop file, waits for the writer to go, and reads the
# status the writer's own subshell wrote. Three defects have lived in this step already:
#   `wait "$PID"` on a pid that is not this shell's child returns 127 (runs 51234290613 and
#     51234734495, "exited 127" for a producer that had exited 0);
#   the subshell inherited the runner's `bash -e`, so a producer that exited non-zero killed the
#     subshell before it wrote the status (run 51235086354, PRODUCER STOP FAILED reason=no-exit-file);
#   and the producer's own output went to /tmp/stream.log with nothing printing it, so its REJECT
#     line never reached the job log.
#
# usage: tools/producer-stop.sh <pid-file> <exit-file> <stop-file> [alive_s]
# Prints the step's lines and returns 0 when the producer exited 0, 1 otherwise.
# LLM-free: plain bash + coreutils.
set -uo pipefail

PID_FILE="${1:?usage: producer-stop.sh <pid-file> <exit-file> <stop-file> [alive_s]}"
EXIT_FILE="${2:?}"
STOP_FILE="${3:?}"
ALIVE_S="${4:-60}"

PID=$(cat "$PID_FILE" 2>/dev/null || echo 0)
if [ "$PID" = "0" ]; then echo "PRODUCER STOP FAILED reason=no-pid-file"; exit 1; fi
echo "PRODUCER STOP requested pid=$PID"
: > "$STOP_FILE"

i=0
while [ "$i" -lt "$ALIVE_S" ] && kill -0 "$PID" 2>/dev/null; do i=$((i + 1)); sleep 1; done

wrc=0
if kill -0 "$PID" 2>/dev/null; then
  echo "PRODUCER STOP FAILED reason=still-alive-after-${ALIVE_S}s pid=$PID"
  kill "$PID" 2>/dev/null || true
  wrc=1
else
  # NO POLL, AND NO RACE. The status file is written by the producer's subshell before that
  # subshell exits, so if the process is gone the file is there. Run 51235086354 found it absent
  # because the subshell inherited the runner's `bash -e` and died at the failing writer command
  # before its own `echo` - not because the write was slow. The fix is in the subshell (`set +e`
  # and an unconditional write); a poll here would have hidden the real defect behind a wait.
  wrc=$(cat "$EXIT_FILE" 2>/dev/null || echo missing)
  case "$wrc" in ''|*[!0-9]*) echo "PRODUCER STOP FAILED reason=no-exit-file pid=$PID"; wrc=1 ;; esac
fi
echo "PRODUCER STOP exit=$wrc pid=$PID waited_s=$i"
if [ "$wrc" -ne 0 ]; then
  echo "REJECT: the source writer exited $wrc - the source was not alive for the whole run"
  exit 1
fi
exit 0
