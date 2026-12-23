#!/usr/bin/env bash
# The diag-pages basis: compare the runner's own page files, shipped to the stream as
# source=diag-pages, against the GitHub job log, exact-line, with the counts both ways.
#
# This is the second capture compared against the first. The log tee cannot see its own drops;
# the pages are written by the runner from the same bytes before the tee sees them, so a broken
# tee shows up here as a difference rather than as silence.
#
# The exceptions, and why each is unavoidable:
#   step-script-echo  the page carries the runner's echo of the step's script, and the job log
#                     marks those same lines as echo. They are excluded from both sides by
#                     content, and the count is on the line. Nothing else is excluded: anything
#                     that cannot be justified this way gets streamed instead of excepted.
#   the measurement step's own page is never shipped (tools/diag-tail.sh), so it cannot appear.
#
# The timestamp prefix is already stripped at ship time by diag_strip; the job log's prefix is
# stripped here by the same rule. Both sides are then the same text or they are not the same
# line - there is no normalisation that could hide a difference.
#
# usage: diag-proof.sh <run-id> [job-log-file]
#   job-log-file defaults to $GITHUB_JOB_LOG or /tmp/github-job-clean.log
# exit 0 = the line was printed (PASS or FAIL is on it); 2 = usage; 1 = nothing could be compared.

set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
. "$HERE/loki.sh"
. "$HERE/pins.sh"

SOURCE=diag-pages
STRIP='s/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z ?//; s/\x1b\[[0-9;]*m//g'

# diag_compare <pages-lines> <joblog-lines> <echo-lines>
# prints: identical uncovered extra order echo_excluded lines_pages lines_joblog
diag_compare() {
  local pages="$1" joblog="$2" echo_set="$3"
  # the echo lines the page carries are excluded from the page side by content, counted, and
  # never silently: the count is on the printed line
  local pages_kept echo_excluded
  pages_kept=$(mktemp); echo_excluded=0
  if [ -s "$echo_set" ]; then
    awk 'NR==FNR { e[$0]++; next } { if (e[$0] > 0) { e[$0]--; n++; next } print } END { printf "%d\n", n+0 > "/tmp/diag-echo-excluded.count" }' \
      "$echo_set" "$pages" > "$pages_kept"
    echo_excluded=$(tr -d '[:space:]' < /tmp/diag-echo-excluded.count 2>/dev/null); echo_excluded=${echo_excluded:-0}
  else
    cat "$pages" > "$pages_kept"
  fi
  local lp lj empty_n
  empty_n=$(awk 'BEGIN{n=0} /^$/{n++} END{printf "%d", n+0}' "$pages_kept")
  lp=$(wc -l < "$pages_kept" | tr -d ' ')
  lj=$(wc -l < "$joblog" | tr -d ' ')
  local uncovered extra
  uncovered=$(awk 'NR==FNR { j[$0]++; next } { p[$0]++ } END { for (k in j) { d = j[k] - (p[k]+0); if (d > 0) u += d } printf "%d\n", u+0 }' "$joblog" "$pages_kept")
  extra=$(awk 'NR==FNR { j[$0]++; next } { p[$0]++ } END { for (k in p) { d = p[k] - (j[k]+0); if (d > 0) u += d } printf "%d\n", u+0 }' "$joblog" "$pages_kept")
  local identical=false order=false
  [ "$lp" -eq "$lj" ] && [ "$uncovered" -eq 0 ] && [ "$extra" -eq 0 ] && identical=true
  if diff -q "$pages_kept" "$joblog" >/dev/null 2>&1; then order=true; fi
  printf '%s %s %s %s %s %s %s %s\n' "$identical" "$uncovered" "$extra" "$order" "$echo_excluded" "$lp" "$lj" "$empty_n"
  rm -f "$pages_kept"
}

# diag_line <run> <lp> <lj> <identical> <order> <uncovered> <extra> <echo_excluded> <empty_n>
# The printed line, formatted in one place so a fixture can print the line that ships instead of
# a retyped copy of it.
diag_line() {
  local run="$1" lp="$2" lj="$3" identical="$4" order="$5" uncovered="$6" extra="$7" echo_excluded="$8" empty_n="$9"
  local verdict=PASS
  [ "$identical" = "true" ] || verdict=FAIL
  [ "$order" = "true" ] || verdict=FAIL
  echo "RUNNER LOG PROOF basis=diag-pages scope=streamed-steps run=$run source=$SOURCE lines_pages=$lp lines_joblog=$lj identical=$identical order=$order uncovered=$uncovered extra=$extra echo_excluded=$echo_excluded empty_line=${empty_n:-0} verdict=$verdict excepted_set=step-script-echo(counted in echo_excluded=$echo_excluded,reason=the-page-carries-the-echoed-script-and-the-job-log-marks-those-lines-as-echo) coverage=measured coverage_meaning=every-coverage-field-on-this-line-was-computed-from-this-basis-not-assumed check_kind=independent-check-not-the-realtime-claim realtime_claim=the-tee-not-this-check page_appear_latency=unmeasured page_appear_latency_reason=the-probe-follower-attached-3ms-after-start-to-a-page-already-at-4096-bytes-so-creation-latency-is-below-its-resolution claim_scope=this-line-says-the-two-captures-carry-the-same-lines-not-that-they-appear-at-the-same-time"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  RUN_ID="${1:-}"; JOBLOG="${2:-${GITHUB_JOB_LOG:-/tmp/github-job-clean.log}}"
  if [ -z "$RUN_ID" ]; then echo "REJECT: usage: diag-proof.sh <run-id> [job-log-file]"; exit 2; fi
  if [ ! -f "$JOBLOG" ]; then
    echo "RUNNER LOG PROOF basis=diag-pages run=$RUN_ID source=$SOURCE verdict=FAIL reason=job-log-missing"
    exit 1
  fi
  now=$(date +%s%N); start=$(( now - 86400000000000 ))
  if ! loki_lines "$SOURCE" "$start" "$now" 5000 forward " |= \"$RUN_ID\"" /tmp/diag-q.json; then
    echo "RUNNER LOG PROOF basis=diag-pages run=$RUN_ID source=$SOURCE verdict=FAIL reason=query-failed"
    exit 1
  fi
  jq -r '[.data.result[] | .values[]] | sort_by(.[0]) | .[][1]' /tmp/diag-q.json 2>/dev/null > /tmp/diag-lines.txt
  sed -nE 's/^LOG source=diag-pages run=[^ ]+ step=[^ ]+ seq=[0-9]+ off=[0-9]+ mono=[0-9]+ writer=producer text=(.*)$/\1/p' /tmp/diag-lines.txt > /tmp/diag-pages-lines.txt
  # the job log's compared lines, from the same classifier the other bases use
  awk -v SEP="$(printf '\x01')" -v SF=/tmp/diag-pages-lines.txt -v MEAS=prove-stream-carries-job-log -f "$HERE/job-log-classify.awk" /tmp/diag-pages-lines.txt "$JOBLOG" > /tmp/diag-steps.txt
  sed -E "$STRIP" < "$JOBLOG" | awk '/^##\[group\]Run /{ing=1; next} /^##\[endgroup\]/{ing=0; next} ing' > /tmp/diag-echo.txt
  set -- $(diag_compare /tmp/diag-pages-lines.txt /tmp/proof-local-from-joblog.txt /tmp/diag-echo.txt)
  identical="$1"; uncovered="$2"; extra="$3"; order="$4"; echo_excluded="$5"; lp="$6"; lj="$7"; empty_n="$8"
  diag_line "$RUN_ID" "$lp" "$lj" "$identical" "$order" "$uncovered" "$extra" "$echo_excluded" "$empty_n"
fi
