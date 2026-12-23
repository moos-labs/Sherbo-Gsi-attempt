#!/usr/bin/env bash
# Drive diag_compare from tools/diag-proof.sh with fixtures: no Loki, no run.
# The two directions matter equally - a page line the job log does not have, and a job log line
# the pages do not have - because the pages are a second capture and either side can lose one.
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
bad=0
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
check() { if [ "$2" = "$3" ]; then echo "  ok   : $1"; else echo "  MISS : $1"; echo "         expected: $2"; echo "         actual  : $3"; bad=1; fi; }

. "$HERE/diag-proof.sh" 2>/dev/null || true
declare -f diag_compare >/dev/null || { echo "  MISS : could not load diag_compare"; exit 1; }

printf 'a\nb\nc\n' > "$T/pages"
printf 'a\nb\nc\n' > "$T/joblog"
: > "$T/echo"
check "identical captures" "true 0 0 true 0 3 3" "$(diag_compare "$T/pages" "$T/joblog" "$T/echo")"

printf 'a\nb\n' > "$T/pages"
check "a line the pages lost is uncovered, not extra" "false 1 0 false 0 2 3" "$(diag_compare "$T/pages" "$T/joblog" "$T/echo")"

printf 'a\nb\nc\nd\n' > "$T/pages"
check "a line the pages invented is extra, not uncovered" "false 0 1 false 0 4 3" "$(diag_compare "$T/pages" "$T/joblog" "$T/echo")"

printf 'echo-one\na\nb\nc\n' > "$T/pages"
printf 'echo-one\n' > "$T/echo"
check "the echoed script is excluded by content and counted" "true 0 0 true 1 3 3" "$(diag_compare "$T/pages" "$T/joblog" "$T/echo")"

printf 'b\na\nc\n' > "$T/pages"
check "same multiset in the wrong order is not identical" "true 0 0 false 0 3 3" "$(diag_compare "$T/pages" "$T/joblog" "$T/echo")"

if [ "$bad" -ne 0 ]; then echo "DIAG-PROOF TEST: a case did not behave"; exit 1; fi
echo "DIAG-PROOF TEST: every case behaved"
