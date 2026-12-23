#!/usr/bin/env bash
# Test the missing-lines print in tools/missing-lines.sh without a run, without Loki, and
# without the 30 s control: four shapes, each asserted line for line.
#
# The case that matters most is the first one: a single line dropped in the MIDDLE. The print
# this replaced walked both files by index, so a drop in the middle made every later line read
# as missing - on run 51217462445 it named 57 lines that the job log contained. That case is
# asserted by its absence as much as by its presence: D and E must not be named.
#
# exit 0 = every case behaved; exit 1 = at least one did not.
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
. "$HERE/missing-lines.sh"

bad=0
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT

check() { # check <label> <expected-file> <actual-file>
  local label="$1" exp="$2" act="$3"
  if diff -u "$exp" "$act" > "$T/diff" 2>&1; then
    echo "  ok   : $label"
  else
    echo "  MISS : $label"
    sed 's/^/         /' "$T/diff"
    bad=1
  fi
}

# --- case 1: one line dropped in the middle. It is caught by its own line, and no line after
# it is named - which is exactly what the positional version got wrong.
printf 'A\nB\nC\nD\nE\n' > "$T/c1.compared"
printf 'A\nB\nD\nE\n'     > "$T/c1.stream"
cat > "$T/c1.expected" <<'E'
RUNNER LOG PROOF MISSING count=1 distinct lines, 1 copies short (first 10, in order)
RUNNER LOG PROOF MISSING [in-compared=1 in-stream=0] C
E
missing_lines_report "$T/c1.compared" "$T/c1.stream" 5 1 2 > "$T/c1.actual"
check "mid-file drop names C and nothing after it" "$T/c1.expected" "$T/c1.actual"

# --- case 2: the compared side holds a line twice and the stream once. That is the reprint,
# and it must read as a duplicate rather than as a line the stream lost.
printf 'A\nB\nB\nC\n' > "$T/c2.compared"
printf 'A\nB\nC\n'    > "$T/c2.stream"
cat > "$T/c2.expected" <<'E'
RUNNER LOG PROOF MISSING count=1 distinct lines, 1 copies short (first 10, in order)
RUNNER LOG PROOF MISSING [in-compared=2 in-stream=1] B
E
missing_lines_report "$T/c2.compared" "$T/c2.stream" 4 1 1 > "$T/c2.actual"
check "a doubled line reads as in-compared=2 in-stream=1" "$T/c2.expected" "$T/c2.actual"

# --- case 3: the multiset matches and only the order differs. It must not name a line.
printf 'A\nB\nC\n' > "$T/c3.compared"
printf 'C\nB\nA\n' > "$T/c3.stream"
cat > "$T/c3.expected" <<'E'
RUNNER LOG PROOF MISSING count=0 (the stream carries every line; identical=false is order alone, positions_differ=2)
E
missing_lines_report "$T/c3.compared" "$T/c3.stream" 3 0 2 > "$T/c3.actual"
check "order alone names no line" "$T/c3.expected" "$T/c3.actual"

# --- case 4: an empty stream carries nothing, so every distinct line is named.
printf 'A\nB\n' > "$T/c4.compared"
: > "$T/c4.stream"
cat > "$T/c4.expected" <<'E'
RUNNER LOG PROOF MISSING count=2 distinct lines, 2 copies short (first 10, in order)
RUNNER LOG PROOF MISSING [in-compared=1 in-stream=0] A
RUNNER LOG PROOF MISSING [in-compared=1 in-stream=0] B
E
missing_lines_report "$T/c4.compared" "$T/c4.stream" 2 2 0 > "$T/c4.actual"
check "an empty stream names every line" "$T/c4.expected" "$T/c4.actual"

# --- case 5: no compared capture on disk. It must say it cannot name the lines rather than
# report count=0, which would read as "the stream carries everything".
cat > "$T/c5.expected" <<'E'
RUNNER LOG PROOF MISSING count=n/a (the compared capture /nonexistent/capture.log is not on disk, so the lines cannot be named)
E
missing_lines_report /nonexistent/capture.log "$T/c4.stream" 2 0 0 > "$T/c5.actual"
check "a missing capture is n/a, not zero" "$T/c5.expected" "$T/c5.actual"

# --- case 6: the two measures of one difference disagree. That has to be said out loud,
# because either number on its own would then be read as the fact.
printf 'A\nB\n' > "$T/c6.compared"
: > "$T/c6.stream"
cat > "$T/c6.expected" <<'E'
RUNNER LOG PROOF MISSING count=2 distinct lines, 2 copies short (first 10, in order)
RUNNER LOG PROOF MISSING [in-compared=1 in-stream=0] A
RUNNER LOG PROOF MISSING [in-compared=1 in-stream=0] B
RUNNER LOG PROOF MISSING copies=2 disagrees with uncovered=0 - the two measures of the same difference do not match
E
missing_lines_report "$T/c6.compared" "$T/c6.stream" 2 0 0 > "$T/c6.actual"
check "a disagreement between the two measures is printed" "$T/c6.expected" "$T/c6.actual"

if [ "$bad" -ne 0 ]; then
  echo "MISSING-LINES TEST: a case did not behave"
  exit 1
fi
echo "MISSING-LINES TEST: every case behaved"
