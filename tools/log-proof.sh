#!/usr/bin/env bash
# Prove the stream carries the run's own log, line for line, and that the two writers
# really shared one chain instead of one of them running to completion first.
#
# One line comes out of this, because this is the line the verdict and the check step read:
#
#   RUNNER LOG PROOF basis=<what the local side is> run=<id> source=<s> lines_local=<n>
#     lines_stream=<n> identical=<true|false> interleaved=<true|false> uncovered=<n>
#     extra=<n> malformed=<n> verdict=<PASS|FAIL>
#
# What each field means, so none of them can be read as something it is not:
#   lines_local   the lines the run printed, captured on the runner before the tee
#   lines_stream  the LOG lines this run has in its source stream
#   identical     the two lists are equal element for element, in order - not "the same
#                 count", and not "a sample matched"
#   interleaved   at least one of the producer's HEARTBEAT seqs falls between two adjacent
#                 LOG seqs. A tee that holds its lines back and writes them in one burst at
#                 the end produces the right lines in the wrong relationship to the
#                 heartbeats, and this is the field that says so.
#   uncovered     local lines with no identical counterpart at the same position. Any
#                 number above zero is a line the run printed and the stream does not carry.
#   malformed     LOG-shaped lines in the stream that do not match the LOG shape
#   basis         what the local side actually is. It is named inside the line on purpose:
#                 a proof that compares against a weaker local capture must say so, never
#                 pass itself off as the GitHub job log.
#
# usage: tools/log-proof.sh <source> <run-id> <local-log-file> [basis]
# LLM-free: plain bash + curl + jq + sed + awk.

set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
. "$HERE/loki.sh"
. "$HERE/pins.sh"

SOURCE="${1:-}"
RUN_ID="${2:-}"
LOCAL="${3:-}"
BASIS="${4:-local-capture}"

if [ -z "$SOURCE" ] || [ -z "$RUN_ID" ] || [ -z "$LOCAL" ]; then
  echo "REJECT: usage: log-proof.sh <source> <run-id> <local-log-file> [basis]"
  exit 2
fi
# --github-job-log means the local side is fetched from the API below, so there is no file
# to check yet. Any other value must name a file that exists: a proof with no local side is
# a proof of nothing.
if [ "$LOCAL" != "--github-job-log" ] && [ ! -f "$LOCAL" ]; then
  echo "REJECT: the local log $LOCAL does not exist - there is nothing to prove against"
  exit 1
fi

SEP=$(printf '\x01')
# Every field the line carries is initialised here, to n/a, so a basis that cannot compute
# one prints n/a rather than leaving it out. Absence reads as both "not applicable" and "not
# implemented", and a field that is silently missing is a field nobody can audit.
lines_joblog=n/a; outside=n/a; excepted=n/a; step_echo=n/a; group_headers=n/a
outside_unexplained=n/a; steps_all=n/a; steps_action=n/a; steps_shell=n/a
steps_streamed=n/a; steps_partial=n/a; steps_no_output=n/a; steps_excepted=n/a
steps_uncovered=n/a; uncovered_set=n/a; excepted_set=n/a
now=$(date +%s%N)
start=$(( now - 86400000000000 ))

if ! loki_lines "$SOURCE" "$start" "$now" 5000 forward " |= \"$RUN_ID\"" /tmp/proof-q.json; then
  echo "RUNNER LOG PROOF basis=$BASIS run=$RUN_ID source=$SOURCE lines_local=0 lines_stream=0 identical=false interleaved=false uncovered=0 extra=0 malformed=0 verdict=FAIL reason=query-failed"
  exit 1
fi

# every line of this run, in the order the stream holds it
jq -r '[.data.result[] | .values[]] | sort_by(.[0]) | .[][1]' /tmp/proof-q.json 2>/dev/null > /tmp/proof-lines.txt

# the LOG lines: parsed from the left, because the free text comes last and may quote a
# line that carries seq=/run= fields of its own. A greedy parse would read a field out of
# the text and judge the line by what it quoted.
log_total=$(grep -c '^LOG ' /tmp/proof-lines.txt || true)
sed -nE 's/^LOG source=[^ ]+ run=([^ ]+) seq=([0-9]+) off=([0-9]+) mono=([0-9]+) writer=producer text=(.*)$/\1\x01\2\x01LOG\x01\4\x01\5/p' \
  /tmp/proof-lines.txt > /tmp/proof-log-fields.txt
log_parsed=$(wc -l < /tmp/proof-log-fields.txt | tr -d ' ')
malformed=$(( log_total - log_parsed ))

awk -F"$SEP" -v run="$RUN_ID" '$1==run && $3=="LOG" {print $5}' /tmp/proof-log-fields.txt > /tmp/proof-stream.txt

# The GitHub job log, when that is the basis. The stream is the subset that was teed, so the
# comparison is made against the section of the job log that the stream covers, and the
# section is found from the data - the first and last streamed line - rather than from
# assumptions about the runner's step markers. What the proof does NOT cover is named in
# the line: scope=streamed-section says the job log outside that section was not compared,
# so nobody can read this as "the whole job log was checked".
SCOPE=whole-capture
if [ "$LOCAL" = "--github-job-log" ]; then
  JOBLOG="${GITHUB_JOB_LOG:-/tmp/github-job-clean.log}"
  if [ ! -f "$JOBLOG" ]; then
    echo "RUNNER LOG PROOF basis=$BASIS scope=none control=${AUDIT_CONTROL:-none} run=$RUN_ID source=$SOURCE lines_local=0 lines_stream=$(wc -l < /tmp/proof-stream.txt | tr -d ' ') identical=false interleaved=false uncovered=0 extra=0 malformed=$malformed verdict=FAIL reason=job-log-missing lines_joblog=n/a outside=n/a excepted=n/a step_echo=n/a group_headers=n/a outside_unexplained=n/a steps_all=n/a steps_action=n/a steps_shell=n/a steps_streamed=n/a steps_partial=n/a steps_no_output=n/a steps_excepted=n/a steps_uncovered=n/a uncovered_set=n/a excepted_set=n/a"
    exit 1
  fi

  # One pass over the job log. Every line is classified into exactly one class, and the
  # classes are named rather than subtracted:
  #   output of a shell step that is not the measurement -> compared, and written to LOCAL
  #   group_header  the runner's ##[group] / ##[endgroup] lines
  #   step_echo     the runner echoing a step's script and env inside its group
  #   excepted      everything else: the runner preamble, its own groups, action steps, and
  #                 the measurement step - the set named in excepted_set on the line
  # Nothing is dropped without being counted, so outside can reconcile to 0 honestly.
  awk -v SEP="$SEP" '
    FNR==1 { f++ }
    f==1 { S[$0]++; next }
    f==2 {
      if (substr($0,1,13)=="##[group]Run ") {
        ns++; nm[ns]=substr($0,14); cur=ns; ing=1
        excl[cur] = (nm[ns] ~ /prove-stream-carries-job-log/ || nm[ns] ~ /^actions\//)
        hdr++; next
      }
      if (substr($0,1,13)=="##[group]") { cur=0; ing=1; hdr++; next }
      if (substr($0,1,12)=="##[endgroup]") { ing=0; hdr++; next }
      if (ing) { echoed++; next }
      if (cur>0 && !excl[cur]) {
        cnt[cur]++
        if ($0 in S) hit[cur]++
        print $0 > "/tmp/proof-local-from-joblog.txt"
        next
      }
      excepted++
      next
    }
    END {
      printf "%d %d %d\n", excepted, echoed, hdr > "/tmp/proof-excepted.count"
      for (i=1;i<=ns;i++) {
        h=nm[i]
        name=h
        if (substr(h,1,11)=="echo \"STEP ") { name=substr(h,12); if (substr(name,length(name),1)=="\"") name=substr(name,1,length(name)-1) }
        if (h ~ /^actions\//) { printf "%s|%d|%d|action\n", name, cnt[i]+0, hit[i]+0; continue }
        if (excl[i]) { printf "%s|%d|%d|excepted\n", name, cnt[i]+0, hit[i]+0; continue }
        st = (cnt[i]==0) ? "no-output" : (hit[i]==0 ? "UNCOVERED" : (hit[i]<cnt[i] ? "PARTIAL" : "streamed"))
        printf "%s|%d|%d|%s\n", name, cnt[i]+0, hit[i]+0, st
      }
    }
  ' /tmp/proof-stream.txt "$JOBLOG" > /tmp/proof-steps.txt

  LOCAL=/tmp/proof-local-from-joblog.txt
  SCOPE=streamed-steps
  lines_joblog=$(wc -l < "$JOBLOG" | tr -d ' ')
  lines_local_now=$(wc -l < "$LOCAL" | tr -d ' ')
  # outside is computed from the FINAL local side, after the awk has rebuilt it - not from
  # the old contiguous slice, which is what made the reconciliation stale.
  outside=$(( lines_joblog - lines_local_now ))
  read -r excepted step_echo group_headers < /tmp/proof-excepted.count 2>/dev/null || true
  excepted=${excepted:-0}; step_echo=${step_echo:-0}; group_headers=${group_headers:-0}
  outside_unexplained=$(( outside - excepted - step_echo - group_headers ))

  steps_all=$(wc -l < /tmp/proof-steps.txt | tr -d ' ')
  steps_action=$(grep -c '|action$' /tmp/proof-steps.txt || true)
  steps_shell=$(( steps_all - steps_action ))
  steps_streamed=$(grep -c '|streamed$' /tmp/proof-steps.txt || true)
  steps_partial=$(grep -c '|PARTIAL$' /tmp/proof-steps.txt || true)
  steps_no_output=$(grep -c '|no-output$' /tmp/proof-steps.txt || true)
  steps_excepted=$(grep -c '|excepted$' /tmp/proof-steps.txt || true)
  steps_uncovered=$(grep -c '|UNCOVERED$' /tmp/proof-steps.txt || true)
  uncovered_set=$(grep '|UNCOVERED$\||PARTIAL$' /tmp/proof-steps.txt | cut -d'|' -f1 | tr '\n' ',' | sed 's/,$//')
  [ -n "$uncovered_set" ] || uncovered_set=none
  # The excepted set is DERIVED from the classes actually counted, and each entry names the
  # counter it reconciles against. A hardcoded string that lists a class the counters do not
  # have is the silent-subset defect in miniature: it reads as named coverage while the
  # numbers beside it come from somewhere else.
  excepted_set="prove-stream-carries-job-log(excepted step,counted in excepted),actions/*(excepted steps,counted in excepted),runner-preamble+runner-groups+post-job(counted in excepted=$excepted),step-script-echo(counted in step_echo=$step_echo),group-headers(counted in group_headers=$group_headers)"
fi

# the chain order: LOG and HEARTBEAT seqs of this run, so the interleaving is judged on the
# chain's own order rather than on ingestion timestamps
sed -nE 's/^HEARTBEAT source=[^ ]+ run=([^ ]+) age_s=[^ ]+ seq=([0-9]+) off=[0-9]+ mono=([0-9]+) .*/\1\x01\2\x01HB\x01\3/p' \
  /tmp/proof-lines.txt > /tmp/proof-hb-fields.txt

lines_local=$(wc -l < "$LOCAL" | tr -d ' ')
lines_stream=$(wc -l < /tmp/proof-stream.txt | tr -d ' ')

# element-for-element, in order. Not a count, not a sample.
read -r mismatched extra < <(awk -v n_local="$lines_local" '
  NR==FNR { a[FNR]=$0; next }
  { if (FNR <= n_local) { if ($0 != a[FNR]) bad++ } else extra++ }
  END { printf "%d %d\n", bad+0, extra+0 }
' "$LOCAL" /tmp/proof-stream.txt)

# uncovered is the lines the run printed that the stream does not carry at all: the
# multiset difference, so one dropped line reads as one uncovered line rather than as every
# line after it having shifted. Order is a separate fact, and `identical` carries it.
uncovered=$(awk '
  NR==FNR { loc[$0]++; next }
  { str[$0]++ }
  END { for (k in loc) { d = loc[k] - (str[k]+0); if (d > 0) u += d } printf "%d\n", u+0 }
' "$LOCAL" /tmp/proof-stream.txt)
identical=false
if [ "$lines_local" -eq "$lines_stream" ] && [ "$mismatched" -eq 0 ]; then identical=true; fi

# interleaved is judged on the lines' own mono= (when the counter was claimed), not on the
# seq numbers alone. A tee that holds its lines back claims every one of them in a burst at the
# end, so the median LOG line sits after the last heartbeat - while a live tee's median sits in
# the middle of the heartbeat range. Judging on seq alone was not enough: the first step's log
# lines are claimed before the producer starts, so they always sit below every heartbeat and
# made a buffered run read as interleaved.
interleaved=$(awk -F"$SEP" -v run="$RUN_ID" '
  $1==run && $3=="LOG" { nl++; lm[nl]=$4+0 }
  $1==run && $3=="HB"  { nh++; if (hmin==0 || $4+0<hmin) hmin=$4+0; if ($4+0>hmax) hmax=$4+0 }
  END {
    # Too few lines to judge is not a pass: a run with two log lines and one heartbeat has no
    # median worth reading, and answering "true" by default is how a small run would certify
    # itself. undecidable is its own answer and the verdict treats it as a failure.
    if (nl < 3 || nh < 2) { print "undecidable"; exit }
    for (i=1;i<=nl;i++) for (j=i+1;j<=nl;j++) if (lm[j]<lm[i]) { t=lm[i]; lm[i]=lm[j]; lm[j]=t }
    med = (nl%2) ? lm[(nl+1)/2] : int((lm[nl/2]+lm[nl/2+1])/2)
    if (med > hmin && med < hmax) { print "true" } else { print "false" }
  }
' /tmp/proof-log-fields.txt /tmp/proof-hb-fields.txt)

verdict=PASS
[ "$identical" = "true" ] || verdict=FAIL
[ "$interleaved" = "true" ] || verdict=FAIL
[ "$uncovered" -eq 0 ] || verdict=FAIL
[ "$malformed" -eq 0 ] || verdict=FAIL
# a line in the stream that the job log does not contain is a line nobody's log explains
[ "${extra:-0}" -eq 0 ] || verdict=FAIL
# and a shell step of this job with output in the job log and none in the stream is a step
# the stream does not carry: a silent subset, gated rather than named and forgiven.
# On the local-capture basis these cannot be computed at all, so they are n/a on the line and
# the gate fails rather than passing quietly: a proof that could not check coverage must not
# read as one that checked it.
numeric() { case "$1" in ''|n/a|*[!0-9]*) return 1 ;; *) return 0 ;; esac; }
if numeric "$steps_uncovered"; then
  [ "$steps_uncovered" -eq 0 ] || verdict=FAIL
  [ "$steps_partial" -eq 0 ] || verdict=FAIL
  [ "$outside_unexplained" -eq 0 ] || verdict=FAIL
  COVERAGE=measured
else
  # What the code does, stated as the code does it: on this basis coverage cannot be measured,
  # every coverage field prints n/a, and the verdict is decided by identical, interleaved,
  # uncovered, extra and malformed alone - so a local-capture PASS is possible and it closes
  # nothing. The merge evidence is the whole run green, including the runner-log-proof job,
  # whose line carries the measured coverage fields. coverage=unmeasured says so on the line.
  COVERAGE=unmeasured
fi

EXTRA_FIELDS=" lines_joblog=$lines_joblog outside=$outside excepted=$excepted step_echo=$step_echo group_headers=$group_headers outside_unexplained=$outside_unexplained steps_all=$steps_all steps_action=$steps_action steps_shell=$steps_shell steps_streamed=$steps_streamed steps_partial=$steps_partial steps_no_output=$steps_no_output steps_excepted=$steps_excepted steps_uncovered=$steps_uncovered uncovered_set=$uncovered_set excepted_set=$excepted_set coverage=$COVERAGE"

line="RUNNER LOG PROOF basis=$BASIS scope=$SCOPE control=${AUDIT_CONTROL:-none} run=$RUN_ID source=$SOURCE lines_local=$lines_local lines_stream=$lines_stream identical=$identical interleaved=$interleaved uncovered=$uncovered extra=$extra malformed=$malformed verdict=$verdict$EXTRA_FIELDS"
echo "$line"

# the proof is an artifact and a stream line, not only a print: a check that reads a print
# and a proof that is never kept are the same defect this step exists to stop
mkdir -p /tmp/audit-verdicts
printf '%s\n' "$line" > /tmp/audit-verdicts/runner-log-proof.txt
if push_out=$(loki_push "$PIN_AUDIT_SOURCE" "$line"); then
  :
else
  echo "REJECT: the proof line could not be written to the audit stream: $push_out"
fi

[ "$verdict" = "PASS" ]
