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
#   interleaved   measured on the streamed step's own lines, not on the whole run: the number
#                 of heartbeats whose seq falls between two adjacent LOG seqs of that step
#                 (hb_between), and the longest heartbeat-free burst of that step's lines
#                 measured on their mono= (max_burst_ms). interleaved is true only when
#                 hb_between >= 1 and max_burst_ms < the heartbeat cadence: a live tee's lines
#                 can never run longer than one heartbeat interval without a heartbeat landing
#                 between them, and a tee that holds its lines and writes them in one burst
#                 produces exactly such a run. Too few lines to judge is `undecidable`, which
#                 fails the verdict - never a pass by default.
#   uncovered     the multiset difference: for each distinct line, how many copies the local
#                 side holds beyond the copies the stream holds. Any number above zero is a
#                 line the run printed that the stream does not carry. It is NOT a positional
#                 walk - one dropped line would then read as every line after it having
#                 shifted, which is a count of lines that are present. Order is `identical`.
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
. "$HERE/plant.sh"
. "$HERE/proof-line.sh"
. "$HERE/pins.sh"
. "$HERE/interleave.sh"
. "$HERE/missing-lines.sh"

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
lines_joblog=n/a; outside=n/a; excepted=n/a; step_echo=n/a; group_headers=n/a; tee_events=n/a
runner_annotations=n/a; runner_annotations_over=n/a
outside_unexplained=n/a; steps_all=n/a; steps_action=n/a; steps_shell=n/a
steps_streamed=n/a; steps_partial=n/a; steps_no_output=n/a; steps_excepted=n/a
steps_uncovered=n/a; uncovered_set=n/a; excepted_set=n/a
# The whole-log accounting fields belong in THIS block and were missing from it. Assigned only
# inside the --github-job-log branch, they were unbound on every other basis, and `set -u` killed
# the script at the line that prints them: run 51229893527 printed its basis line and then
# "tools/log-proof.sh: line 293: whole_log_unaccounted: unbound variable", proof_exit=1. A script
# that dies is a silence, and a silence reads like a pending result - which is why this defect
# reached a run instead of being caught. `n/a` and not 0: on a basis that never measured the whole
# log, 0 would read as "zero unaccounted lines".
class_sum=n/a; pre_job=n/a; post_job=n/a; measurement_step=n/a; compared_matched=n/a
whole_log_unaccounted=n/a; log_lines_mismatch=n/a
steps_action_streamed=n/a; steps_action_uncovered=n/a; action_output=n/a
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
sed -nE 's/^LOG source=[^ ]+ run=([^ ]+) step=([^ ]+) seq=([0-9]+) off=([0-9]+) mono=([0-9]+) writer=producer text=(.*)$/\1\x01\2\x01LOG\x01\3\x01\4\x01\6/p' \
  /tmp/proof-lines.txt > /tmp/proof-log-fields.txt
log_parsed=$(wc -l < /tmp/proof-log-fields.txt | tr -d ' ')
malformed=$(( log_total - log_parsed ))

awk -F"$SEP" -v run="$RUN_ID" '$1==run && $3=="LOG" {print $6}' /tmp/proof-log-fields.txt > /tmp/proof-stream.txt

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
    echo "RUNNER LOG PROOF basis=$BASIS scope=none control=${AUDIT_CONTROL:-none} run=$RUN_ID source=$SOURCE lines_local=0 lines_stream=$(wc -l < /tmp/proof-stream.txt | tr -d ' ') identical=false interleaved=false uncovered=0 extra=0 malformed=$malformed verdict=FAIL reason=job-log-missing lines_joblog=n/a outside=n/a excepted=n/a step_echo=n/a group_headers=n/a outside_unexplained=n/a steps_all=n/a steps_action=n/a steps_shell=n/a steps_streamed=n/a steps_partial=n/a steps_no_output=n/a steps_excepted=n/a steps_uncovered=n/a uncovered_set=n/a excepted_set=n/a hmax_mono=n/a"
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
  awk -v SEP="$SEP" -v SF=/tmp/proof-stream.txt -v MEAS=prove-stream-carries-job-log -f "$HERE/job-log-classify.awk" /tmp/proof-stream.txt "$JOBLOG" > /tmp/proof-steps.txt

  LOCAL=/tmp/proof-local-from-joblog.txt
  # WHOLE JOB LOG, not the streamed section. Every line of the log is classified by WHEN it is
  # emitted relative to the job's own code, and the counts must close on the whole log:
  #   total = compared + sum(each named class) + uncovered
  SCOPE=whole-job-log
  lines_joblog=$(wc -l < "$JOBLOG" | tr -d ' ')
  read -r lines_joblog_seen pre_job step_echo group_headers runner_annotations < /tmp/proof-wholelog.count 2>/dev/null || true
  read -r post_job measurement_step tee_events compared_lines action_output < <(sed -n '2p' /tmp/proof-wholelog.count 2>/dev/null) || true
  lines_joblog_seen=${lines_joblog_seen:-0}; pre_job=${pre_job:-0}; step_echo=${step_echo:-0}
  group_headers=${group_headers:-0}; runner_annotations=${runner_annotations:-0}
  post_job=${post_job:-0}; measurement_step=${measurement_step:-0}; tee_events=${tee_events:-0}
  compared_lines=${compared_lines:-0}; action_output=${action_output:-0}
  # a job log that changed length between the fetch and the classification is not reconciled by
  # arithmetic, it is a different log
  log_lines_mismatch=$(( lines_joblog - lines_joblog_seen ))
  excepted=$(( pre_job + post_job + measurement_step ))

  # action steps are compared like any other step now, and counted in their own file: they were
  # excepted as a class, which said "unavailable" about something that was only unattributed.
  steps_shell=$(wc -l < /tmp/proof-steps.txt | tr -d ' ')
  steps_action=$(wc -l < /tmp/proof-actions.txt | tr -d ' ')
  steps_all=$(( steps_shell + steps_action ))
  steps_action_streamed=$(grep -c '|streamed$' /tmp/proof-actions.txt || true); steps_action_streamed=${steps_action_streamed:-0}
  # an action step is a named class now, so it cannot also be an uncovered set
steps_action_uncovered=0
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
  excepted_set="prove-stream-carries-job-log(excepted step,counted in excepted),runner-preamble+runner-groups+post-job(counted in excepted=$excepted),runner-written-script-echo+run-group-headers(counted in step_echo=$step_echo,mechanism=written-by-the-runner-into-its-own-log-never-to-a-step-stdout,measured-on-51225158466 stream_has_script_echo=0 stream_has_runner_run_header=0),group-headers(counted in group_headers=$group_headers),tee-events(counted in tee_events=$tee_events),runner-annotations(counted in runner_annotations=$runner_annotations,pattern=runner-error-annotation-exit-code-N,bound=one-per-step,seen-in=51218657922)"
fi

# ---- planted lines -------------------------------------------------------------------
# Two lines per cycle are written by the run itself: planted@source through the writer, and
# planted@stream straight to Grafana. They are counted here from the stream, against what the
# run says it emitted, and they are the only evidence that separates "the source never wrote"
# from "the source wrote and the path lost it".
#
# They are NOT part of the line-for-line comparison and do not need to be: they are pushed to
# Grafana and never printed, so they are not LOG lines and never enter the compared set. What
# they prove is stated on its own terms, in its own fields, so a green on planted@stream can
# never be read as the source path.
# the raw shape first, so a reader can reconcile the line without opening anything: what each
# side held, what the named exclusion removed, and what was actually compared
lines_local_raw=$(wc -l < "$LOCAL" | tr -d ' ')
lines_stream_raw=$(wc -l < /tmp/proof-stream.txt | tr -d ' ')
PLANT_SPLIT=$(plant_split /tmp/proof-stream.txt "$LOCAL" /tmp/proof-plant)
planted_removed_local=$(sed -n 's/.*removed_local=\([0-9]*\).*/\1/p' <<<"$PLANT_SPLIT"); planted_removed_local=${planted_removed_local:-0}
planted_removed_stream=$(sed -n 's/.*removed_stream=\([0-9]*\).*/\1/p' <<<"$PLANT_SPLIT"); planted_removed_stream=${planted_removed_stream:-0}
PLANT_FIELDS=$(plant_fields /tmp/proof-plant.stream.planted /tmp/proof-plant.local.planted "$LOCAL")
planted_verdict=$(sed -n 's/.* planted_verdict=\([A-Z]*\).*/\1/p' <<<"$PLANT_FIELDS"); planted_verdict=${planted_verdict:-FAIL}
planted_in_joblog=$(wc -l < /tmp/proof-plant.local.planted | tr -d ' ')
# The exclusion is a class, so the job log's own accounting stays true after it: planted lines
# are subtracted where outside is reconciled, or they would read as unexplained lines.
if [ "$LOCAL" = "/tmp/proof-local-from-joblog.txt" ]; then
  lines_local_now=$(wc -l < "$LOCAL" | tr -d ' ')
  outside=$(( lines_joblog - lines_local_now - planted_in_joblog ))
  outside_unexplained=$(( outside - excepted - step_echo - group_headers - tee_events - runner_annotations ))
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

# Interleaving is measured per step, by tools/interleave.sh, on every step with enough lines to
# judge - not on the largest one, which would let a buffered step hide behind a bigger live one.
# The verdict is the worst step's, and every step's result is on the line.
step_measure=$(interleave_measure /tmp/proof-log-fields.txt /tmp/proof-hb-fields.txt "$RUN_ID" "$(( PIN_HEARTBEAT_S * 1000 ))")
interleaved=$(printf '%s\n' "$step_measure" | awk '$1=="VERDICT" {print $2}')
# the criterion and its numbers, on the line: undecidable is a computed verdict, not a feeling
interleave_criterion=$(printf '%s\n' "$step_measure" | sed -n 's/.*\(criterion=[^ ]*\).*/\1/p')
interleave_need_lines=$(printf '%s\n' "$step_measure" | sed -n 's/.*\(need_lines=[0-9]*\).*/\1/p')
interleave_need_hb=$(printf '%s\n' "$step_measure" | sed -n 's/.*\(need_hb=[0-9]*\).*/\1/p')
interleave_have_lines=$(printf '%s\n' "$step_measure" | sed -n 's/.*\(have_lines=[0-9]*\).*/\1/p')
interleave_have_hb=$(printf '%s\n' "$step_measure" | sed -n 's/.*\(have_hb=[0-9]*\).*/\1/p')
interleave_hmax=$(printf '%s\n' "$step_measure" | sed -n 's/.*hmax=\([0-9]*\).*/\1/p'); interleave_hmax=${interleave_hmax:-n/a}
# each step carries the last mono it claimed as well as tail, because tail is measured against
# hmax: with both on the line, a tail that disagrees with the two timestamps is visible instead
# of being an unexplained zero.
# the row is: STEP <name> <ok> <hb> <need> <tail> <n> gap_max_ms=<n> max_mono=<n>, so the two
# trailing fields are $8 and $9. Reading $8 printed gap_max_ms= where max_mono= was promised -
# a field reporting a different fact than its own name, which is the defect class this workstream
# is about.
step_interleave=$(printf '%s\n' "$step_measure" | awk '$1=="STEP" {printf "%s:%s(hb=%s/need=%s,tail=%s,n=%s,%s,%s),", $2, $3, $4, $5, $6, $7, $8, $9}' | sed 's/,$//')
[ -n "$step_interleave" ] || step_interleave=none
worst=$(printf '%s\n' "$step_measure" | awk '$1=="STEP" && $3=="false" {print; exit}')
interleaved_step=$(printf '%s\n' "$step_measure" | awk '$1=="STEP" && $3=="false" {print $2; exit}')
[ -n "$interleaved_step" ] || interleaved_step=$(printf '%s\n' "$step_measure" | awk '$1=="STEP" {print $2; exit}')
[ -n "$interleaved_step" ] || interleaved_step=none
hb_between=$(printf '%s\n' "$step_measure" | awk '$1=="STEP" {print $4; exit}'); hb_between=${hb_between:-0}
expected_hb=$(printf '%s\n' "$step_measure" | awk '$1=="STEP" {print $5; exit}'); expected_hb=${expected_hb:-0}
tail_after_hb=$(printf '%s\n' "$step_measure" | awk '$1=="STEP" {print $6; exit}'); tail_after_hb=${tail_after_hb:-0}
step_logs=$(printf '%s\n' "$step_measure" | awk '$1=="STEP" {print $7; exit}'); step_logs=${step_logs:-0}
if [ -n "$worst" ]; then
  hb_between=$(printf '%s\n' "$worst" | awk '{print $4}')
  expected_hb=$(printf '%s\n' "$worst" | awk '{print $5}')
  tail_after_hb=$(printf '%s\n' "$worst" | awk '{print $6}')
  step_logs=$(printf '%s\n' "$worst" | awk '{print $7}')
fi

verdict=PASS
[ "$identical" = "true" ] || verdict=FAIL
[ "$interleaved" = "true" ] || verdict=FAIL
# interleaved is measured per step and bounded by the heartbeat cadence; both numbers are on
# the line, so the gate can be read rather than trusted
[ "${hb_between:-0}" -ge 1 ] 2>/dev/null || verdict=FAIL
[ "$uncovered" -eq 0 ] || verdict=FAIL
[ "$malformed" -eq 0 ] || verdict=FAIL
# and the planted paths must have reached the stream this line reads: armed off, not reported,
# nothing planted, malformed planted lines, or an emitted path that was not observed are each
# red here by name, on the planted assertion rather than on a neighbour's
[ "$planted_verdict" = "PASS" ] || verdict=FAIL
# and the line's own numbers must add up: raw minus the named exclusion is what was compared.
# A proof line whose counts do not reconcile is the positional-versus-multiset defect again, so
# it fails here rather than being read as a small discrepancy.
arithmetic=ok
[ $(( lines_local_raw - planted_removed_local )) -eq "$lines_local" ] || arithmetic=bad
[ $(( lines_stream_raw - planted_removed_stream )) -eq "$lines_stream" ] || arithmetic=bad
[ "$arithmetic" = "ok" ] || verdict=FAIL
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
  # the annotation class is bounded PER STEP, not over the job: one annotation per step is the
  # most the runner writes, and two in one step is not the runner talking. An aggregate bound
  # would let every annotation sit in a single step and still pass, which is the silent-subset
  # defect reintroduced in a new class.
  runner_annotations_over=$(awk -F'|' '($2+0)>1 {printf "%s:%s ", $1, $2}' /tmp/proof-annot-per-step.txt 2>/dev/null)
  [ -n "$runner_annotations_over" ] || runner_annotations_over=none
  [ "$runner_annotations_over" = "none" ] || verdict=FAIL
  # THE WHOLE-LOG ARITHMETIC. total = compared + sum(each named class) + uncovered, and the
  # remainder must be zero: a class is admissible only if its count sits in this sum, and a line
  # nobody accounted for is a red with a name rather than a rounding.
  class_sum=$(( pre_job + post_job + measurement_step + step_echo + group_headers + tee_events + runner_annotations + action_output + planted_removed_local ))
  compared_matched=$(( compared_lines - uncovered ))
  [ "$compared_matched" -ge 0 ] || compared_matched=0
  whole_log_unaccounted=$(( lines_joblog - compared_lines - class_sum - log_lines_mismatch ))
  [ "$whole_log_unaccounted" -eq 0 ] || verdict=FAIL
  [ "$log_lines_mismatch" -eq 0 ] || verdict=FAIL
  COVERAGE=measured
  COVERAGE_MEANING=every-coverage-field-on-this-line-was-computed-from-this-basis-not-assumed
else
  COVERAGE=unmeasured
  COVERAGE_MEANING=this-basis-cannot-compute-step-coverage-so-the-gate-fails-instead-of-passing
fi

EXTRA_FIELDS=" tee_events=$tee_events runner_annotations=$runner_annotations runner_annotations_over=$runner_annotations_over interleaved_step=$interleaved_step interleave_judgeable=$([ "$interleaved" = "undecidable" ] && echo no || echo yes) interleave_criterion=${interleave_criterion:-none} ${interleave_need_lines:-need_lines=n/a} ${interleave_need_hb:-need_hb=n/a} ${interleave_have_lines:-have_lines=n/a} ${interleave_have_hb:-have_hb=n/a} step_interleave=$step_interleave hb_between=$hb_between expected_hb=$expected_hb tail_after_hb=$tail_after_hb hmax_mono=$interleave_hmax step_logs=$step_logs burst_bound_ms=$(( PIN_HEARTBEAT_S * 1000 )) burst_bound_from=pins.sh:PIN_HEARTBEAT_S=$PIN_HEARTBEAT_S lines_joblog=$lines_joblog excepted=$excepted step_echo=$step_echo group_headers=$group_headers outside_unexplained=$whole_log_unaccounted whole_log_unaccounted=$whole_log_unaccounted log_lines_mismatch=$log_lines_mismatch compared=$compared_matched class_sum=$class_sum pre_job=$pre_job post_job=$post_job measurement_step=$measurement_step steps_all=$steps_all steps_action=$steps_action steps_action_streamed=$steps_action_streamed steps_action_uncovered=$steps_action_uncovered action_output=$action_output action_output_mechanism=in-the-job-log-never-on-any-stdout-a-tee-can-wrap-because-an-action-is-opaque-to-the-shell action_output_captured_in=pages scope_of_this_stream=step-scoped-streaming steps_shell=$steps_shell steps_streamed=$steps_streamed steps_partial=$steps_partial steps_no_output=$steps_no_output steps_excepted=$steps_excepted steps_uncovered=$steps_uncovered uncovered_set=$uncovered_set excepted_set=$excepted_set coverage=$COVERAGE coverage_meaning=$COVERAGE_MEANING $PLANT_FIELDS planted_excluded_from_identity=$PLANT_SPLIT"

# On a mismatch the lines are printed, not only counted: a reader who is given a count has to
# take the author's word for what the lines are, and that word has been wrong before. The
# print lives in tools/missing-lines.sh so it can be tested without a run, and it is the same
# multiset difference `uncovered` counts rather than a positional walk - the first version of
# this print was positional and named 57 lines the job log contained (run 51217462445).
if [ "$identical" != "true" ]; then
  missing_lines_report "$LOCAL" /tmp/proof-stream.txt "${lines_local:-0}" "${uncovered:-0}" "${mismatched:-0}"
fi

line=$(proof_line)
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
