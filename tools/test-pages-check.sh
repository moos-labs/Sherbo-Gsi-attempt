#!/usr/bin/env bash
# Drive tools/pages-check.sh with fixtures: no runner, no job.
#
# The cases are the three the probes produced: a page that is a contiguous block of the log, a page
# carrying a line the log does not have (the shape the old capture would have hidden), and a page
# that was present during the run and is gone at the end. Each red is asserted by name.
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
bad=0
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
checkstr() { if [ "$2" = "$3" ]; then echo "  ok   : $1"; else echo "  MISS : $1"; echo "         expected: $2"; echo "         actual  : $3"; bad=1; fi; }
check() { if [ "$2" = "$3" ]; then echo "  ok   : $1"; else echo "  MISS : $1"; echo "         expected: $2"; echo "         actual  : $3"; bad=1; fi; }
. "$HERE/pages-check.sh"

cat > "$T/job.log" <<'E'
2026-12-23T01:00:00.0000001Z Current runner version: '2.338.2'
2026-12-23T01:00:01.0000001Z ##[group]Run actions/checkout@v4
2026-12-23T01:00:02.0000001Z with:
2026-12-23T01:00:03.0000001Z ##[endgroup]
2026-12-23T01:00:04.0000001Z Syncing repository: moos-labs/x
2026-12-23T01:00:05.0000001Z STEP one
2026-12-23T01:00:06.0000001Z o1
2026-12-23T01:00:07.0000001Z o2
E
mkdir -p "$T/pages"

# a page that IS a contiguous block
printf '2026-12-23T01:00:05.0000001Z STEP one\n2026-12-23T01:00:06.0000001Z o1\n2026-12-23T01:00:07.0000001Z o2\n' > "$T/pages/aaa_1.log"
out=$(pages_check "$T/pages" "$T/job.log")
checkstr "a contiguous page is counted, not named" "pages=1 contiguous=1 not_in_job_log=0 empty=0 verdict=PASS" \
  "$(sed -n 's/.*pages=\([0-9]*\) contiguous=\([0-9]*\) not_in_job_log=\([0-9]*\) empty=\([0-9]*\) pages_gone_during_run=\([0-9]*\).*verdict=\([A-Z]*\) .*/pages=\1 contiguous=\2 not_in_job_log=\3 empty=\4 verdict=\6/p' <<<"$out")"

# the mutation that matters: a page carrying a line the job log does not have
printf '2026-12-23T01:00:05.0000001Z STEP one\n2026-12-23T01:00:06.0000001Z a-line-the-log-never-had\n' > "$T/pages/bbb_1.log"
out=$(pages_check "$T/pages" "$T/job.log")
check "a page with a line the log lacks is RED by name" "1" "$(grep -c 'PAGES CHECK not-in-job-log page=bbb_1.log' <<<"$out")"
checkstr "and the verdict goes with it" "verdict=FAIL" "$(sed -n 's/^PAGES CHECK basis=pages .* verdict=\([A-Z]*\) .*/verdict=\1/p' <<<"$out" | tail -1)"

# a page whose lines are right but not contiguous in the log
printf '2026-12-23T01:00:05.0000001Z STEP one\n2026-12-23T01:00:07.0000001Z o2\n' > "$T/pages/ccc_1.log"
out=$(pages_check "$T/pages" "$T/job.log")
check "a page whose lines are not contiguous is RED by name" "1" "$(grep -c 'not-in-job-log page=ccc_1.log' <<<"$out")"
rm -f "$T/pages/bbb_1.log" "$T/pages/ccc_1.log"

# the vanish case: a page seen during the run and gone at the end
pages_snapshot "$T/pages" "$T/snap.txt"
printf 'ddd_1.log bytes=10 lines=1\n' >> "$T/snap.txt"
out=$(pages_check "$T/pages" "$T/job.log" "$T/snap.txt")
check "a page that went during the run is COUNTED by name, not verdicted" "1" "$(grep -c 'page-gone-during-run page=ddd_1.log' <<<"$out")"
checkstr "and the count is on the line" "pages_gone_during_run=1" "$(sed -n 's/.*\(pages_gone_during_run=[0-9]*\).*/\1/p' <<<"$out" | tail -1)"
checkstr "and it does NOT fail the verdict" "verdict=PASS" "$(sed -n 's/^PAGES CHECK basis=pages .* verdict=\([A-Z]*\) .*/verdict=\1/p' <<<"$out" | tail -1)"

# mutation on the vanish check itself: a snapshot whose page is still there must not go red
pages_snapshot "$T/pages" "$T/snap2.txt"
out=$(pages_check "$T/pages" "$T/job.log" "$T/snap2.txt")
checkstr "a snapshot whose pages are all still present is green" "verdict=PASS" "$(sed -n 's/^PAGES CHECK basis=pages .* verdict=\([A-Z]*\) .*/verdict=\1/p' <<<"$out" | tail -1)"

# the mutation Moos asked for: one corrupted or truncated final page must go red by name
printf '2026-12-23T01:00:05.0000001Z STEP one\n2026-12-23T01:00:06.0000001Z o1\nTRUNCATED-HALF-LINE' > "$T/pages/eee_1.log"
out=$(pages_check "$T/pages" "$T/job.log")
check "a truncated final page is RED by name" "1" "$(grep -c 'not-in-job-log page=eee_1.log' <<<"$out")"
checkstr "and that red reaches the verdict" "verdict=FAIL" "$(sed -n 's/^PAGES CHECK basis=pages .* verdict=\([A-Z]*\) .*/verdict=\1/p' <<<"$out" | tail -1)"
rm -f "$T/pages/eee_1.log"

if [ "$bad" -ne 0 ]; then echo "PAGES-CHECK TEST: a case did not behave"; exit 1; fi
echo "PAGES-CHECK TEST: every case behaved"
