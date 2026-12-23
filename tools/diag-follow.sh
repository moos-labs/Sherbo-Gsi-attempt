#!/usr/bin/env bash
# Follow the runner's open page file and ship each line as it appears, into the SAME source as
# the heartbeats and challenges, with `capture=page` on the line so the two captures stay
# separable by a FIELD rather than by a second source.
#
# Why a follow and not a read at the end: the page is appended while the step prints - 4096 bytes
# mid-step, 10254 after it closed, on the probe run. Reading it after the step ships a batch, and
# a batch cannot be compared to the heartbeats by interleaving, which is the only measurement
# that tells a live capture from a held one.
#
# The open question this file does NOT answer, and must be measured on a real run rather than
# assumed: whether the runner's page file is itself buffered, in which case a follow sees nothing
# until the runner flushes and the page path cannot be realtime at all. If that is what the run
# shows, the tee remains the realtime claim and the pages are a cross-check - and that is the
# finding to report, not a follow loop that ships an empty stream and calls it realtime.
#
# usage: diag-follow.sh <run-id> <step-name> <page-file> <seconds>
#   ships each new line to source github-runner as a LOG line with capture=page, and prints a
#   summary. The chain is tools/seq-claim.sh, the same claim function and lock as the writers.

set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
. "$HERE/loki.sh"
. "$HERE/pins.sh"
. "$HERE/seq-claim.sh"

SOURCE=github-runner

diag_strip() { sed -E 's/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z ?//; s/\x1b\[[0-9;]*m//g'; }

# diag_follow <run> <step> <page> <seconds>
# prints one line per shipped line: DIAG FOLLOW shipped=<n> <content>
diag_follow() {
  local run="$1" step="$2" page="$3" secs="$4"
  local deadline=$(( $(date +%s) + secs )) shipped=0 seen=0 line claimed
  # -F follows by name across a replace; -n +0 starts from the beginning of the file, so the
  # lines written before the follower attached are shipped too, and the ones written after are
  # shipped as they arrive
  while IFS= read -r line; do
    seen=$((seen + 1))
    line=$(printf '%s' "$line" | diag_strip)
    [ -n "$line" ] || continue
    if ! claimed=$(seq_claim producer "LOG source=$SOURCE run=$run step=$step" 0 " capture=page text=$line"); then
      echo "REJECT: diag-follow could not claim a seq for line $seen of step=$step"
      return 1
    fi
    # the cause reaches the job log, not only a file on the runner (tools/log-tee.sh:127 note)
    local push_out
    if ! push_out=$(loki_push "$SOURCE" "$claimed" /tmp/diag-follow-push.out 2>&1); then
      printf '%s\n' "$push_out" | sed 's/^/LOKI PUSH FAILED /' >>/tmp/diag-follow-push.txt
      printf '%s\n' "$push_out" | sed 's/^/LOKI PUSH FAILED /'
      echo "REJECT: diag-follow could not write line $seen of step=$step to source '$SOURCE'"
      return 1
    fi
    printf '%s\n' "$push_out" >>/tmp/diag-follow-push.txt
    shipped=$((shipped + 1))
    echo "DIAG FOLLOW shipped=$shipped step=$step content=$line"
    [ "$(date +%s)" -lt "$deadline" ] || break
  done < <(timeout "$secs" tail -n +1 -F "$page" 2>/dev/null)
  echo "DIAG FOLLOW summary step=$step run=$run seen=$seen shipped=$shipped source=$SOURCE capture=page"
  return 0
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  diag_follow "${1:-}" "${2:-}" "${3:-}" "${4:-30}"
fi
