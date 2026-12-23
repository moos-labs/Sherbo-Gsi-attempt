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
  awk -v SEP="$SEP" -f "$HERE/job-log-classify.awk" "$1" "$2" > /tmp/proof-steps.txt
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
prove-stream-carries-job-log|0|0|excepted
check-control|2|2|streamed
E
run_case "$T/s4.log" "$T/j4.log"
cp /tmp/proof-steps.txt "$T/a4.steps"
check "the measurement step stays excepted and named from its header" "$T/e4.steps" "$T/a4.steps"

if [ "$bad" -ne 0 ]; then
  echo "LOG-CLASSIFY TEST: a case did not behave"
  exit 1
fi
echo "LOG-CLASSIFY TEST: every case behaved"
