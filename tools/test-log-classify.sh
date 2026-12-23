#!/usr/bin/env bash
# Drive the job-log classification with synthetic job logs, because the classification is what
# decides which step a line belongs to and whether the stream lost it - and it has been wrong
# in both directions tonight:
#
#   - the step banner was printed before the tee was attached, so a line the step really
#     printed read as a line the stream had lost (three of them, on every run);
#   - the runner writes its own ##[error] annotation into a failed step's group, and no tee of
#     the step's stdout can carry it, so that line read as lost too - four in total, which is
#     what stood between this branch and a green control=none.
#
# usage: tools/test-log-classify.sh   (exit 0 = every case behaved)
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SEP=$(printf '\x01')
bad=0
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT

checkstr() { # checkstr <label> <expected-string> <actual-string>
  if [ "$2" = "$3" ]; then echo "  ok   : $1"; else echo "  MISS : $1"; echo "         expected: $2"; echo "         actual  : $3"; bad=1; fi
}
check() { # check <label> <expected-file> <actual-file>
  if diff -u "$2" "$3" > "$T/diff" 2>&1; then
    echo "  ok   : $1"
  else
    echo "  MISS : $1"
    sed 's/^/         /' "$T/diff"
    bad=1
  fi
}

run_case() { # run_case <stream> <joblog>
  awk -v SEP="$SEP" -v SF="$1" -v MEAS=prove-stream-carries-job-log -f "$HERE/job-log-classify.awk" "$1" "$2" > /tmp/proof-steps.txt
}

# --- case 1: the shape this branch now produces. The banner is streamed like every other
# line, the group header is just `{`, and the step name has to come from the banner.
cat > "$T/j1.log" <<'E'
##[group]Run {
echo "STEP read-control"
##[endgroup]
STEP read-control
a1
a2
##[group]Run {
echo "STEP run-audit-cycles"
##[endgroup]
STEP run-audit-cycles
b1
##[group]Run {
echo "STEP check-control"
##[endgroup]
STEP check-control
c1
c2
E
cat > "$T/s1.log" <<'E'
STEP read-control
a1
a2
STEP run-audit-cycles
b1
STEP check-control
c1
c2
E
cat > "$T/e1.steps" <<'E'
read-control|3|3|streamed
run-audit-cycles|2|2|streamed
check-control|3|3|streamed
E
run_case "$T/s1.log" "$T/j1.log"
cp /tmp/proof-steps.txt "$T/a1.steps"
check "a streamed banner names its step and every step is streamed" "$T/e1.steps" "$T/a1.steps"
echo "0 3 6 0 0" > "$T/e1.count"
check "no annotation, no tee events, nothing lost" "$T/e1.count" /tmp/proof-excepted.count

# --- case 2: the runner's annotation for a failed step. It is in the job log, it can never be
# in the stream, and it must not read as a lost line - but it must be counted and named.
cat > "$T/j2.log" <<'E'
##[group]Run {
echo "STEP read-control"
##[endgroup]
STEP read-control
a1
a2
##[group]Run {
echo "STEP run-audit-cycles"
##[endgroup]
STEP run-audit-cycles
b1
##[error]Process completed with exit code 1.
##[group]Run {
echo "STEP check-control"
##[endgroup]
STEP check-control
c1
c2
E
run_case "$T/s1.log" "$T/j2.log"
cp /tmp/proof-steps.txt "$T/a2.steps"
check "the annotation does not make its step read as uncovered" "$T/e1.steps" "$T/a2.steps"
echo "0 3 6 0 1" > "$T/e2.count"
check "the annotation is counted as its own class" "$T/e2.count" /tmp/proof-excepted.count

# --- case 3: the shape this branch had until now, the banner printed before the tee. The
# banner is in the job log and not in the stream, and the test must say so rather than let it
# pass: that is the defect being fixed, and a test that cannot fail is the same defect.
cat > "$T/s3.log" <<'E'
a1
a2
STEP run-audit-cycles
b1
STEP check-control
c1
c2
E
cat > "$T/e3.steps" <<'E'
read-control|3|2|PARTIAL
run-audit-cycles|2|2|streamed
check-control|3|3|streamed
E
run_case "$T/s3.log" "$T/j1.log"
cp /tmp/proof-steps.txt "$T/a3.steps"
check "a banner printed before the tee reads as PARTIAL" "$T/e3.steps" "$T/a3.steps"

# --- case 4: an excepted step is named from its header, still, and its lines are not compared.
cat > "$T/j4.log" <<'E'
##[group]Run echo "STEP prove-stream-carries-job-log"
echo "STEP prove-stream-carries-job-log"
##[endgroup]
STEP prove-stream-carries-job-log
RUNNER LOG PROOF basis=github-job-log
##[group]Run {
echo "STEP check-control"
##[endgroup]
STEP check-control
c1
E
cat > "$T/s4.log" <<'E'
STEP check-control
c1
E
cat > "$T/e4.steps" <<'E'
prove-stream-carries-job-log|0|0|measurement
check-control|2|2|streamed
E
run_case "$T/s4.log" "$T/j4.log"
cp /tmp/proof-steps.txt "$T/a4.steps"
check "the measurement step is named from its header and marked measurement" "$T/e4.steps" "$T/a4.steps"

# --- case 5: a line a STEP printed that happens to start with ##[, and that the stream does
# not carry. It must stay compared and read as PARTIAL - the annotation class may not swallow a
# line the runner did not write. This is the fixture Moos asked for: it must go red.
cat > "$T/j5.log" <<'E'
##[group]Run {
echo "STEP read-control"
##[endgroup]
STEP read-control
a1
##[foo a line the step itself printed
##[endgroup]
E
cat > "$T/s5.log" <<'E'
STEP read-control
a1
E
cat > "$T/e5.steps" <<'E'
read-control|4|2|PARTIAL
E
run_case "$T/s5.log" "$T/j5.log"
cp /tmp/proof-steps.txt "$T/a5.steps"
check "a step-printed ##[ line the stream lost stays compared" "$T/e5.steps" "$T/a5.steps"
echo "read-control|0" > "$T/e5.annot"
check "and it is not counted as an annotation" "$T/e5.annot" /tmp/proof-annot-per-step.txt

# --- case 6: two annotations in ONE step. One per step is the bound, so this is the second
# fixture that must go red: the per-step count is 2 and log-proof.sh fails the verdict on it.
cat > "$T/j6.log" <<'E'
##[group]Run {
echo "STEP run-audit-cycles"
##[endgroup]
STEP run-audit-cycles
b1
##[error]Process completed with exit code 1.
##[error]Process completed with exit code 1.
E
cat > "$T/s6.log" <<'E'
STEP run-audit-cycles
b1
E
run_case "$T/s6.log" "$T/j6.log"
echo "run-audit-cycles|2" > "$T/e6.annot"
check "two annotations in one step are counted per step" "$T/e6.annot" /tmp/proof-annot-per-step.txt

# --- case 7: the converse, and the one that matters most. A ##[ line that IS in the stream is
# a streamed line: counted as compared and matched, not swallowed by the class.
cat > "$T/j7.log" <<'E'
##[group]Run {
echo "STEP check-control"
##[endgroup]
STEP check-control
c1
##[error]Process completed with exit code 1.
E
cat > "$T/s7.log" <<'E'
STEP check-control
c1
##[error]Process completed with exit code 1.
E
cat > "$T/e7.steps" <<'E'
check-control|3|3|streamed
E
run_case "$T/s7.log" "$T/j7.log"
cp /tmp/proof-steps.txt "$T/a7.steps"
check "a ##[ line the stream carries is counted as streamed" "$T/e7.steps" "$T/a7.steps"
echo "check-control|0" > "$T/e7.annot"
check "and it is not excepted as an annotation" "$T/e7.annot" /tmp/proof-annot-per-step.txt

# --- case 8: an action step is compared, not excepted, and its output is not mistaken for the
# runner's echo. The shape is the one a real job log has (measured on job 158198898818): the Run
# group holds the action's inputs and closes, then the action's own output follows, much of it
# inside groups the action opens itself. Echo is the Run group's header block and nothing else;
# a nested group is output.
cat > "$T/j8.log" <<'E'
##[group]Run actions/checkout@v4
with:
  repository: moos-labs/x
##[endgroup]
Syncing repository: moos-labs/x
##[group]Getting Git version info
git version 2.56.1
##[endgroup]
HEAD is now at abc1234
E
cat > "$T/s8.log" <<'E'
Syncing repository: moos-labs/x
git version 2.56.1
HEAD is now at abc1234
E
cat > "$T/e8.steps" <<'E'
actions/checkout@v4|5|3|class
E
run_case "$T/s8.log" "$T/j8.log"
cp /tmp/proof-actions.txt "$T/a8.steps"
check "an action step reads as its own class, by name" "$T/e8.steps" "$T/a8.steps"
cp /tmp/proof-actions.txt "$T/a8.actions"
check "and its output inside a nested group is counted as output, not as echo" "$T/e8.steps" "$T/a8.actions"

: > "$T/s8b.log"
run_case "$T/s8b.log" "$T/j8.log"
cp /tmp/proof-actions.txt "$T/a8b.steps"
echo "actions/checkout@v4|5|0|class" > "$T/e8b.steps"
check "an action step the stream does not carry is still its own class, not excepted" "$T/e8b.steps" "$T/a8b.steps"

# --- mutation cases for the counts --------------------------------------------------------------
# cnt (lines the step printed), hit (lines the stream carries) and status. Each mutation breaks one
# thing and requires the count to move: a count that cannot move is not a count.
cat > "$T/mj.log" <<'E'
##[group]Run {
echo "STEP mut"
##[endgroup]
STEP mut
m1
m2
m3
E
cat > "$T/ms.log" <<'E'
STEP mut
m1
m2
m3
E
run_case "$T/ms.log" "$T/mj.log"
cp /tmp/proof-steps.txt "$T/m0.steps"
echo "mut|4|4|streamed" > "$T/me0.steps"
check "mutation baseline: all four lines carried" "$T/me0.steps" "$T/m0.steps"

printf 'STEP mut\nm1\nm2\n' > "$T/ms2.log"
run_case "$T/ms2.log" "$T/mj.log"
cp /tmp/proof-steps.txt "$T/m1.steps"
echo "mut|4|3|PARTIAL" > "$T/me1.steps"
check "mutation: one line lost turns 4/4 streamed into 4/3 PARTIAL" "$T/me1.steps" "$T/m1.steps"

: > "$T/ms3.log"
run_case "$T/ms3.log" "$T/mj.log"
cp /tmp/proof-steps.txt "$T/m2.steps"
echo "mut|4|0|UNCOVERED" > "$T/me2.steps"
check "mutation: the step missing entirely is 4/0 UNCOVERED" "$T/me2.steps" "$T/m2.steps"

printf 'STEP mut\nm1\nm2\nm3\nm4\n' > "$T/ms4.log"
run_case "$T/ms4.log" "$T/mj.log"
cp /tmp/proof-steps.txt "$T/m3.steps"
echo "mut|4|4|streamed" > "$T/me3.steps"
check "mutation: an extra stream line does not inflate the step's own count" "$T/me3.steps" "$T/m3.steps"


# --- whole-log accounting: total = compared + sum(each named class) + uncovered -----------------
# A synthetic log with every class in it: a preamble before any step, a step with an annotation,
# the tee's own events, the measurement step, and a post-job section the runner writes after every
# step has finished.
cat > "$T/w.log" <<'E'
Current runner version: 2.330.0
##[group]Runner Image Provisioner
provisioner line
##[endgroup]
##[group]Run echo "STEP one"
echo "STEP one"
##[endgroup]
STEP one
o1
o2
##[error]Process completed with exit code 1.
LOG TEE DROPPED control=none line_no=3
##[group]Run echo "STEP prove-stream-carries-job-log"
echo "STEP prove-stream-carries-job-log"
##[endgroup]
STEP prove-stream-carries-job-log
m1
Post job cleanup.
Cleaning up orphan processes
E
cat > "$T/ws.log" <<'E'
STEP one
o1
o2
E
run_case "$T/ws.log" "$T/w.log"
read -r wl_total wl_pre wl_echo wl_hdr wl_annot < /tmp/proof-wholelog.count
read -r wl_post wl_meas wl_tee wl_cmp wl_action < <(sed -n '2p' /tmp/proof-wholelog.count)
identity() { # total compared classes planted_uncovered -> prints the unaccounted remainder
  local total="$1" cmp="$2" classes="$3" plant="$4" unc="$5"
  echo $(( total - cmp - classes - plant ))
}
class_sum=$(( wl_pre + wl_post + wl_meas + wl_echo + wl_hdr + wl_tee + wl_annot + wl_action ))
checkstr "the whole log reconciles: every line in exactly one class" "0" "$(identity "$wl_total" "$wl_cmp" "$class_sum" 0 0)"
checkstr "and the classes are the ones the log contains" "pre=4 post=2 meas=2 echo=2 hdr=4 tee=1 annot=1 action=0" "pre=$wl_pre post=$wl_post meas=$wl_meas echo=$wl_echo hdr=$wl_hdr tee=$wl_tee annot=$wl_annot action=$wl_action"

# mutation: one line the classes do not account for must read as unaccounted, not as rounding
checkstr "mutation: one unaccounted line is RED, by name" "1" "$(identity $(( wl_total + 1 )) "$wl_cmp" "$class_sum" 0 0)"


if [ "$bad" -ne 0 ]; then
  echo "LOG-CLASSIFY TEST: a case did not behave"
  exit 1
fi
echo "LOG-CLASSIFY TEST: every case behaved"
