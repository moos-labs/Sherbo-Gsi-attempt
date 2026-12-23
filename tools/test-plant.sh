#!/usr/bin/env bash
# Drive the planted-line shapes without Loki: the label is parsed as a SHAPE, so a line that
# starts with the token and lacks the fields is malformed and gates, and a line that merely
# mentions the token inside its text is not planted at all.
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
bad=0
check() { if [ "$2" = "$3" ]; then echo "  ok   : $1"; else echo "  MISS : $1"; echo "         expected: $2"; echo "         actual  : $3"; bad=1; fi; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
. "$HERE/plant.sh"

l=$(plant_line source run-1 heartbeat "tick")
check "planted@source line starts with its label" "1" "$(grep -c '^planted@source run=run-1 kind=heartbeat mono=[0-9]* text=tick$' <<<"$l")"
l=$(plant_line stream run-1 challenge "nonce")
check "planted@stream line starts with its label" "1" "$(grep -c '^planted@stream run=run-1 kind=challenge mono=[0-9]* text=nonce$' <<<"$l")"

cat > "$T/mixed.txt" <<'E'
planted@source run=x kind=heartbeat mono=1 text=a
planted@stream run=x kind=challenge mono=2 text=b
planted@source run=x kind=heartbeat text=no-mono-field
plain line mentioning planted@source inside its text
E
check "valid lines counted per path, malformed counted, text mention ignored" "source=1 stream=1 malformed=1 observed=both" "$(plant_classify "$T/mixed.txt")"

printf 'plain\nlines\nonly\n' > "$T/silent.txt"
check "a silent source is observed=none, not a pass" "source=0 stream=0 malformed=0 observed=none" "$(plant_classify "$T/silent.txt")"

# --- the two paths, as artifacts --------------------------------------------------------------
# The source path is a line printed by the step: it is in the job log AND in the stream. The
# branch path is a line pushed direct: it is in the stream and NOT in the job log. Both facts are
# read from files here, because reading them from the code that took the branch is exactly the
# mistake the earlier design made.
. "$HERE/proof-line.sh"

# the branch line's shape must be one the producer contract accepts. The regex is READ OUT of
# audit-cycle.sh rather than retyped, so this cannot pass on a shape the contract would stop.
RE_LOG_FROM_CODE=$(sed -n "s/^RE_LOG='\(.*\)'$/\1/p" "$HERE/audit-cycle.sh")
check "the contract's LOG shape was read out of audit-cycle.sh" "1" "$([ -n "$RE_LOG_FROM_CODE" ] && echo 1 || echo 0)"

seq_claim() { printf '%s seq=1 off=0 mono=1 writer=producer%s' "${2}" "${4}"; }
loki_push() { printf '%s\n' "$2" >> "$T/pushed.txt"; return 0; }
: > "$T/pushed.txt"
branch_line=$(plant_branch run-1 "cycle=1 step=run-audit-cycles")
check "the branch line is a LOG shape the producer contract accepts" "1" "$([[ "$branch_line" =~ $RE_LOG_FROM_CODE ]] && echo 1 || echo 0)"
check "and it carries the planted@stream label the proof counts by name" "1" "$(grep -c ' text=planted@stream run=run-1 kind=heartbeat mono=[0-9]* text=cycle=1 step=run-audit-cycles$' <<<"$branch_line")"

# --- plant_split: the named exclusion, and extra keeps meaning what it meant ------------------
printf 'LOG-A\nplanted@source run=1 kind=heartbeat mono=1 text=a\nLOG-B\n' > "$T/local.txt"
printf 'LOG-A\nplanted@source run=1 kind=heartbeat mono=1 text=a\nLOG-B\nplanted@stream run=1 kind=heartbeat mono=2 text=b\n' > "$T/stream.txt"
split=$(plant_split "$T/stream.txt" "$T/local.txt" "$T/split")
check "the exclusion removes both classes and counts them" "removed_stream=2 removed_local=1" "$split"
check "and what is left compares equal, so extra=0 still means no non-planted extras" "1" "$(diff -q "$T/stream.txt" "$T/local.txt" >/dev/null && echo 1 || echo 0)"

# --- plant_fields: the two assertions, each able to fail alone --------------------------------
mkrep() { printf 'AUDIT PLANTED cycle=1 armed=%s emitted_source=%s emitted_stream=%s source=github-runner control=%s\n' "$1" "$2" "$3" "$4"; }
SRC='planted@source run=1 kind=heartbeat mono=1 text=a'
BR='planted@stream run=1 kind=heartbeat mono=2 text=b'
printf '%s\n' "$SRC" > "$T/p-local.txt"
printf '%s\n%s\n' "$SRC" "$BR" > "$T/p-stream.txt"
mkrep yes 1 1 none > "$T/rep-yes.txt"

check "both paths proven reads observed=both, verdict=PASS" \
  "planted_source=1 planted_stream=1 planted_malformed=0 planted_observed=both planted_source_local=1 planted_source_stream=1 planted_stream_local=0 planted_emitted_source=1 planted_emitted_stream=1 planted_verdict=PASS planted_reason=none" \
  "$(plant_fields "$T/p-stream.txt" "$T/p-local.txt" "$T/rep-yes.txt")"

printf '%s\n' "$SRC" > "$T/p-stream-bad.txt"
out=$(plant_fields "$T/p-stream-bad.txt" /dev/null "$T/rep-yes.txt")
check "a source line in the stream but not in the job log is RED as source-not-in-job-log" "1" "$(grep -c 'planted_verdict=FAIL planted_reason=source-not-in-job-log' <<<"$out")"

printf '%s\n' "$BR" > "$T/p-branch-only.txt"
out=$(plant_fields "$T/p-branch-only.txt" /dev/null "$T/rep-yes.txt")
check "an emitted source path with nothing in the job log is RED, by name" "1" "$(grep -c 'planted_verdict=FAIL planted_reason=source-not-in-job-log' <<<"$out")"

printf '%s\n' "$BR" > "$T/p-both-sides.txt"
printf '%s\n' "$SRC" > "$T/p-src-local.txt"
printf '%s\n%s\n' "$SRC" "$BR" > "$T/p-src-stream.txt"
out=$(plant_fields "$T/p-src-stream.txt" "$T/p-both-sides.txt" "$T/rep-yes.txt")
check "a branch line that reached the job log is RED as stream-in-job-log" "1" "$(grep -c 'planted_verdict=FAIL planted_reason=stream-in-job-log' <<<"$out")"

printf '%s\n' "$SRC" > "$T/p-lost.txt"
out=$(plant_fields /dev/null "$T/p-lost.txt" "$T/rep-yes.txt")
check "a source line in the job log that the stream lost is RED as source-not-in-stream" "1" "$(grep -c 'planted_verdict=FAIL planted_reason=source-not-in-stream' <<<"$out")"

mkrep no 0 0 plant-off > "$T/rep-no.txt"
out=$(plant_fields "$T/p-stream.txt" "$T/p-local.txt" "$T/rep-no.txt")
check "planting armed off is RED on the planted assertion, by name" "1" "$(grep -c 'planted_verdict=FAIL planted_reason=planting-armed-off' <<<"$out")"

: > "$T/rep-empty.txt"
out=$(plant_fields "$T/p-stream.txt" "$T/p-local.txt" "$T/rep-empty.txt")
check "a run that never says it planted is RED, by name" "1" "$(grep -c 'planted_verdict=FAIL planted_reason=planting-not-reported' <<<"$out")"

mkrep yes 0 0 none > "$T/rep-zero.txt"
out=$(plant_fields "$T/p-stream.txt" "$T/p-local.txt" "$T/rep-zero.txt")
check "armed but nothing emitted is RED, by name" "1" "$(grep -c 'planted_verdict=FAIL planted_reason=nothing-was-planted' <<<"$out")"

printf '%s\n%s\n' "$SRC" 'planted@source run=1 kind=heartbeat text=no-mono' > "$T/p-bad.txt"
out=$(plant_fields "$T/p-bad.txt" /dev/null "$T/rep-yes.txt")
check "a malformed planted line is RED, by name" "1" "$(grep -c 'planted_verdict=FAIL planted_reason=malformed-planted-lines' <<<"$out")"

# --- the proof line itself -------------------------------------------------------------------
line_for() { # <report> <stream-planted> <local-planted>
  # the fixture builds the two sides and runs the REAL exclusion, then sets every count from the
  # result. It does not type numbers the proof is supposed to compute - that is how a line ends
  # up not adding up.
  { printf 'LOG-A\n'; cat "$2" 2>/dev/null; printf 'LOG-B\n'; } > "$T/lf.stream"
  { printf 'LOG-A\n'; cat "$3" 2>/dev/null; printf 'LOG-B\n'; } > "$T/lf.local"
  lines_local_raw=$(wc -l < "$T/lf.local" | tr -d ' ')
  lines_stream_raw=$(wc -l < "$T/lf.stream" | tr -d ' ')
  local split; split=$(plant_split "$T/lf.stream" "$T/lf.local" "$T/lf.split")
  planted_removed_local=$(sed -n 's/.*removed_local=\([0-9]*\).*/\1/p' <<<"$split")
  planted_removed_stream=$(sed -n 's/.*removed_stream=\([0-9]*\).*/\1/p' <<<"$split")
  lines_local=$(wc -l < "$T/lf.local" | tr -d ' ')
  lines_stream=$(wc -l < "$T/lf.stream" | tr -d ' ')
  identical=true; interleaved=true; uncovered=0; extra=0; malformed=0
  arithmetic=ok
  [ $(( lines_local_raw - planted_removed_local )) -eq "$lines_local" ] || arithmetic=bad
  [ $(( lines_stream_raw - planted_removed_stream )) -eq "$lines_stream" ] || arithmetic=bad

  PLANT_FIELDS=$(plant_fields "$2" "$3" "$1")
  local pv; pv=$(sed -n 's/.* planted_verdict=\([A-Z]*\).*/\1/p' <<<"$PLANT_FIELDS")
  BASIS=github-job-log; SCOPE=streamed-steps; AUDIT_CONTROL=$(sed -n 's/.* control=\([a-z-]*\).*/\1/p' "$1"); RUN_ID=p4-fixture; SOURCE=github-runner
  verdict=PASS
  [ "$pv" = "PASS" ] || verdict=FAIL
  [ "$arithmetic" = "ok" ] || verdict=FAIL
  EXTRA_FIELDS=" coverage=measured coverage_meaning=every-coverage-field-on-this-line-was-computed-from-this-basis-not-assumed $PLANT_FIELDS"
  proof_line
}
on=$(line_for "$T/rep-yes.txt" "$T/p-stream.txt" "$T/p-local.txt")
off=$(line_for "$T/rep-no.txt" "$T/p-stream.txt" "$T/p-local.txt")
check "armed on: planted_verdict=PASS and the line's verdict is PASS" "1" "$(grep -c 'planted_verdict=PASS planted_reason=none' <<<"$on")"
check "armed on: control= names the control that run declared" "1" "$(grep -c ' control=none ' <<<"$on")"
check "armed on: raw counts, removals and compared counts all on the line" "1" "$(grep -c 'lines_local_raw=3 lines_stream_raw=4 planted_removed_local=1 planted_removed_stream=2 lines_local=2 lines_stream=2 arithmetic=ok' <<<"$on")"
check "armed on: and they reconcile - 3-1=2 and 4-2=2" "1" "$(grep -c 'arithmetic=ok' <<<"$on")"
check "armed off: the line's verdict is FAIL" "1" "$(grep -c 'verdict=FAIL' <<<"$off")"
check "armed off: control= names plant-off, the control that run declared" "1" "$(grep -c ' control=plant-off ' <<<"$off")"
check "armed off: and every other field is identical to the armed-on line" \
  "1" "$(diff <(sed 's/verdict=[A-Z]*//; s/planted_emitted_source=[0-9]*//; s/planted_emitted_stream=[0-9]*//; s/planted_verdict=[A-Z]*//; s/planted_reason=[a-z-]*//; s/control=[a-z-]*//' <<<"$on") \
            <(sed 's/verdict=[A-Z]*//; s/planted_emitted_source=[0-9]*//; s/planted_emitted_stream=[0-9]*//; s/planted_verdict=[A-Z]*//; s/planted_reason=[a-z-]*//; s/control=[a-z-]*//' <<<"$off") >/dev/null && echo 1 || echo 0)"

# a line whose numbers do not add up is red, not "close enough"
bad_arith=$(PLANT_FIELDS=$(plant_fields "$T/p-stream.txt" "$T/p-local.txt" "$T/rep-yes.txt"); \
  BASIS=github-job-log; SCOPE=streamed-steps; AUDIT_CONTROL=none; RUN_ID=p4-fixture; SOURCE=github-runner; \
  lines_local_raw=5; lines_stream_raw=5; planted_removed_local=0; planted_removed_stream=0; \
  lines_local=3; lines_stream=3; arithmetic=ok; \
  [ $(( lines_local_raw - planted_removed_local )) -eq "$lines_local" ] || arithmetic=bad; \
  [ $(( lines_stream_raw - planted_removed_stream )) -eq "$lines_stream" ] || arithmetic=bad; \
  verdict=PASS; [ "$arithmetic" = "ok" ] || verdict=FAIL; \
  identical=true; interleaved=true; uncovered=0; extra=0; malformed=0; \
  EXTRA_FIELDS=" $PLANT_FIELDS"; proof_line)
check "counts that do not reconcile are red by name" "1" "$(grep -c 'arithmetic=bad' <<<"$bad_arith")"
check "and that red reaches the verdict" "1" "$(grep -c 'verdict=FAIL' <<<"$bad_arith")"

# --- mutation cases ---------------------------------------------------------------------------
# A fixture that cannot go red when the number is false is a comment with `ok` in front of it.
# Each of these takes the good case, breaks exactly one thing, and requires the specific red.
printf '%s\n' "$SRC" > "$T/m-local.txt"
printf '%s\n' "$SRC" > "$T/m-stream-missing-branch.txt"
out=$(plant_fields "$T/m-stream-missing-branch.txt" "$T/m-local.txt" "$T/rep-yes.txt")
check "mutation: the branch line missing from the stream is RED as stream-path-not-observed" "1" "$(grep -c 'planted_verdict=FAIL planted_reason=stream-path-not-observed' <<<"$out")"

printf '%s\n%s\n' "$SRC" "$SRC" > "$T/m-stream-extra-source.txt"
out=$(plant_fields "$T/m-stream-extra-source.txt" "$T/m-local.txt" "$T/rep-yes.txt")
check "mutation: one source line too many in the stream is RED as source-not-in-job-log" "1" "$(grep -c 'planted_verdict=FAIL planted_reason=source-not-in-job-log' <<<"$out")"

{ printf 'LOG-A\n'; cat "$T/p-stream.txt"; printf 'LOG-B\n'; } > "$T/m-s.txt"
{ printf 'LOG-A\n'; cat "$T/p-local.txt"; printf 'LOG-B\n'; } > "$T/m-l.txt"
grep -vE '^planted@' "$T/m-s.txt" > "$T/m-s.only"
cp "$T/m-l.txt" "$T/m-l.untouched"
check "mutation: removing the class from one side only does not compare equal" "1" "$(diff -q "$T/m-s.only" "$T/m-l.untouched" >/dev/null && echo 0 || echo 1)"


# --- the print/push round-trips, byte for byte -------------------------------------------------
# The two paths differ in WHO writes the line, not in what it says. Each round-trip is asserted
# here so the two cannot drift: a source line printed and pushed through the tee must come back
# out of text= as the same bytes, and a stream line pushed must be the bytes that were built.
pushed=""
loki_push() { pushed="$2"; return 0; }
seq_claim() { printf '%s seq=1 off=0 mono=1 writer=producer%s' "${2}" "${4}"; }

# not in a subshell: a command substitution would hide what the function did to the stubs
pushed=""
plant_emit source run-1 heartbeat "cycle=1 step=run-audit-cycles" > "$T/src.out"
src_line=$(cat "$T/src.out")
check "a source emit prints its line and pushes nothing" "" "$pushed"
teed=$(seq_claim producer "LOG source=github-runner run=run-1 step=run-audit-cycles" 0 " text=$src_line")
# the same anchored extraction the proof uses: the fields before text= are [^ ]+, so text= is
# matched at the first position after mono=, not at the last one on the line
back=$(sed -nE 's/^LOG source=[^ ]+ run=[^ ]+ step=[^ ]+ seq=[0-9]+ off=[0-9]+ mono=[0-9]+ writer=producer text=(.*)$/\1/p' <<<"$teed")
check "the bytes the tee carries are the bytes that were printed" "$src_line" "$back"
check "and the line is a planted@source line, not a label" "1" "$(grep -c '^planted@source run=run-1 kind=heartbeat mono=[0-9]* text=cycle=1 step=run-audit-cycles$' <<<"$src_line")"

pushed=""
plant_emit stream run-1 heartbeat "cycle=1 step=run-audit-cycles" > "$T/stream.out"
stream_out=$(cat "$T/stream.out")
check "a stream emit prints nothing" "" "$stream_out"
check "and the bytes it pushed are the line it built" "1" "$(grep -c '^planted@stream run=run-1 kind=heartbeat mono=[0-9]* text=cycle=1 step=run-audit-cycles$' <<<"$pushed")"
check "the pushed bytes and a freshly built line are identical apart from mono" "1" \
  "$(diff <(sed 's/mono=[0-9]*//' <<<"$pushed") <(sed 's/mono=[0-9]*//' <<<"$(plant_line stream run-1 heartbeat "cycle=1 step=run-audit-cycles")") >/dev/null && echo 1 || echo 0)"


if [ "$bad" -ne 0 ]; then echo "PLANT TEST: a case did not behave"; exit 1; fi
echo "PLANT TEST: every case behaved"
