#!/usr/bin/env bash
# Drive tools/diag-tail.sh with fixture pages: no runner, no Loki, no step.
#
# The cases that matter are the two the probe taught us and the one that would silently double
# count: the timestamp prefix must be stripped (page and job log differ in the last digits, so
# an unstripped comparison reads nothing as identical), the step's page is chosen by its own
# banner and not by mtime, and the measurement step's page is never shipped because it contains
# the page lines it quoted.
#
# usage: tools/test-diag-tail.sh   (exit 0 = every case behaved)
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
bad=0
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT

check() { if [ "$2" = "$3" ]; then echo "  ok   : $1"; else echo "  MISS : $1"; echo "         expected: $2"; echo "         actual  : $3"; bad=1; fi; }

# a page as the runner writes it: the script echo, then the output, every line prefixed with the
# runner's timestamp, and ANSI colour on the echoed script
mkpage() { # <path> <step> <line>...
  local path="$1" step="$2"; shift 2
  {
    printf '2026-12-23T01:36:20.1000001Z \033[36;1mecho "STEP %s"\033[0m\n' "$step"
    printf '2026-12-23T01:36:20.2000002Z shell: /usr/bin/bash -e {0}\n'
    printf '2026-12-23T01:36:20.3000003Z STEP %s\n' "$step"
    local l
    for l in "$@"; do printf '2026-12-23T01:36:21.4000004Z %s\n' "$l"; done
  } > "$path"
}

# load the functions without running the script's main
. "$HERE/diag-tail.sh" 2>/dev/null || true
if ! declare -f diag_strip >/dev/null; then
  echo "  MISS : could not load diag-tail.sh functions"
  exit 1
fi

# --- case 1: the strip. The page's prefix and the job log's prefix differ in the last digits;
# after stripping, the same content. This is the fact the probe measured, as a test.
printf '2026-12-23T01:36:20.6552403Z PROBE LINE 1 of 20\n' > "$T/one.txt"
check "the page prefix is stripped" "PROBE LINE 1 of 20" "$(diag_strip < "$T/one.txt")"
printf '2026-12-23T01:36:20.6552447Z PROBE LINE 1 of 20\n' > "$T/two.txt"
check "and the job log's prefix strips to the same line" "$(diag_strip < "$T/one.txt")" "$(diag_strip < "$T/two.txt")"
printf '2026-12-23T01:36:20.1000001Z \033[36;1mecho "x"\033[0m\n' > "$T/ansi.txt"
check "and ANSI colour is stripped with it" 'echo "x"' "$(diag_strip < "$T/ansi.txt")"

# --- case 2: the page for a step is chosen by its banner, not by mtime. Two pages, the other
# one newer, and the answer must still be the step's own.
mkdir -p "$T/pages"
mkpage "$T/pages/job1_stepA_1.log" read-control a1 a2
sleep 1
mkpage "$T/pages/job1_stepB_1.log" run-audit-cycles b1
check "the page is the one carrying the step's banner" "job1_stepA_1.log" "$(basename "$(diag_page_for_step "$T/pages" read-control)")"
check "a step with no page returns nothing" "1" "$(diag_page_for_step "$T/pages" no-such-step >/dev/null; echo $?)"
out=$(diag_tail_ship run-test no-such-step "$T/pages"); rc=$?
check "and the tail FAILS by name rather than shipping zero quietly" "1" "$rc"
check "with the step named on the failure" "1" "$(grep -c 'DIAG TAIL FAILED no-page-for-step step=no-such-step' <<<"$out")"

# --- case 3: the measurement step is excluded by name, before any page is looked at.
out=$(diag_tail_ship run-test prove-diag-pages "$T/pages")
check "the measurement step's page is not shipped" "1" "$(grep -c 'reason=the-page-of-the-measurement-contains-the-lines-it-quoted' <<<"$out")"

# --- case 4: an empty line is shipped and counted by name, never skipped. The skip was the
# disagreement: the job log keeps its empty lines, so a skipped one reads as a line the stream
# lost. The count rides on the summary line so the blank is visible without being hidden.
mkdir -p "$T/pages4"
{ printf '2026-12-23T01:36:20.1000001Z STEP read-control\n'
  printf '2026-12-23T01:36:21.4000004Z first\n'
  printf '2026-12-23T01:36:21.5000005Z \n'
  printf '2026-12-23T01:36:21.6000006Z third\n'
  printf '2026-12-23T01:36:21.7000007Z \n'
} > "$T/pages4/job1_read-control_1.log"
# the seam: this case measures what is SHIPPED, not whether Grafana is reachable, so the claim
# and the push are stubbed and every shipped line is captured instead
: > "$T/pushed.txt"
seq_claim() { printf '%s' "${4:-}"; }
loki_push() { printf '%s\n' "$2" >> "$T/pushed.txt"; return 0; }
# the transport is batched now: the claim is still one per line, the POST is one per chunk, so the
# stub captures every line of every chunk in order and counts the chunks it was given
: > "$T/chunks.txt"
loki_push_batch() { local src="$1" out="$2"; shift 2; printf '%s\n' "$@" >> "$T/pushed.txt"; echo "$#" >> "$T/chunks.txt"; return 0; }
out=$(diag_tail_ship run-test read-control "$T/pages4")
check "every line of the page shipped, none skipped" "5" "$(wc -l < "$T/pushed.txt" | tr -d ' ')"
check "both empty lines are among them, empty text and all" "2" "$(grep -cx ' text=' "$T/pushed.txt")"
check "and the blank rides the summary line by name" "1" "$(grep -c 'DIAG TAIL shipped=5 read=5 empty_line=2 step=read-control' <<<"$out")"


# --- case 5: a page the size that failed in production completes, and says how. Run 51228263286
# timed out at bound_s=180 on a check-control page that carries the echo of a ~1000-line inlined
# script: at one POST per line that is 175-350 s of round trips. The capture must now be O(chunks).
mkdir -p "$T/pages5"
{ printf '2026-12-23T01:36:20.1000001Z STEP read-control\n'
  i=0
  while [ "$i" -lt 700 ]; do printf '2026-12-23T01:36:21.4000004Z line %s of the big page\n' "$i"; i=$((i + 1)); done
} > "$T/pages5/job1_read-control_1.log"
: > "$T/pushed.txt"; : > "$T/chunks.txt"
started=$(date +%s)
out=$(DIAG_TAIL_CHUNK=200 diag_tail_ship run-test read-control "$T/pages5"); rc=$?
elapsed=$(( $(date +%s) - started ))
check "a 701-line page ships in full" "701" "$(wc -l < "$T/pushed.txt" | tr -d ' ')"
check "in 4 chunks of at most 200, not 701 requests" "4" "$(wc -l < "$T/chunks.txt" | tr -d ' ')"
check "and the summary line carries the chunk count" "1" "$(grep -c 'DIAG TAIL shipped=701 read=701 empty_line=0 step=read-control' <<<"$out")"
echo "         measured: 701 lines, $(wc -l < "$T/chunks.txt" | tr -d ' ') chunks, ${elapsed}s with the transport stubbed"
[ "$rc" -eq 0 ] || printf '%s\n' "$out" | head -4 | sed 's/^/         diag-tail said: /'
check "the run returns 0" "0" "$rc"

# --- case 6: a chunk POST that stalls reds BY NAME inside the per-request deadline, rather than
# hanging until the step bound. The stall is a real socket that accepts and never answers, so the
# thing under test is curl's --max-time and not a stub of it.
python3 - "$T" <<'PYS' &
import socket, sys, time
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
open(sys.argv[1] + "/port.txt", "w").write(str(port))
s.listen(1)
c, _ = s.accept()
time.sleep(30)
PYS
stall_pid=$!
i=0; while [ ! -s "$T/port.txt" ] && [ "$i" -lt 50 ]; do sleep 0.1; i=$((i + 1)); done
port=$(cat "$T/port.txt" 2>/dev/null || echo 0)
if [ "$port" = "0" ]; then
  echo "  MISS : could not start the stalling socket, so the per-request deadline is untested"
  bad=1
else
  started=$(date +%s)
  # LOKI_PUSH_ATTEMPTS=1 on purpose: this case measures the PER-REQUEST deadline. The retry
  # budget is measured by tools/test-loki-push.sh, and with the default 3 attempts a 2 s deadline
  # costs 6 s plus two sleeps, which would turn this into a measurement of the retry instead.
  sout=$( ( . "$HERE/loki.sh"; JOB_LABEL=fixture LOKI_PUSH_URL="http://127.0.0.1:$port/loki/api/v1/push" \
      LOKI_USER_ID=user_7d21 LOKI_WRITE_TOKEN=tokw_4f81ba LOKI_PUSH_MAX_TIME_S=2 LOKI_PUSH_ATTEMPTS=1 \
      loki_push_batch diag-pages /tmp/stall.out "a line" ) 2>&1 ); src=$?
  elapsed=$(( $(date +%s) - started ))
  kill "$stall_pid" 2>/dev/null
  check "a stalled chunk fails, it does not hang" "1" "$src"
  check "inside the per-request deadline, not the step bound" "1" "$([ "$elapsed" -le 6 ] && echo 1 || echo 0)"
  check "and names the deadline it died under, with its value" "1" "$(grep -c 'REJECT: batch push failed source=diag-pages lines=1 attempts=1 reason=request-timed-out max_time_s=2' <<<"$sout")"
  echo "         measured: stalled POST returned in ${elapsed}s with LOKI_PUSH_MAX_TIME_S=2"
  echo "         output  : $(printf '%s' "$sout" | tr '\n' '|' | cut -c1-220)"
fi

# --- case 7: THE PAGE LOOKUP, BY SIZE. The capture failed once at 02:44:54Z and then passed four
# times. It is not a flake: `diag_strip < page | grep -qxF "STEP <step>"` runs under
# `set -o pipefail`, grep exits on the first match, the stripper upstream gets SIGPIPE (141), and
# the pipeline reports failure - so a page that carries the banner is reported as no-page-for-step.
# Whether it trips depends on the stripper finishing before grep exits, which is a function of page
# size. The sweep below covers sizes on both sides of the one that failed.
for n in 10 100 1000 10000 50000; do
  mkdir -p "$T/sweep$n"
  { printf '2026-12-23T01:36:20.1000001Z STEP read-control\n'
    i=0
    while [ "$i" -lt "$n" ]; do printf '2026-12-23T01:36:21.4000004Z filler %s\n' "$i"; i=$((i + 1)); done
  } > "$T/sweep$n/job1_read-control_1.log"
  check "a $n-line page is found by its banner" "job1_read-control_1.log" "$(basename "$(diag_page_for_step "$T/sweep$n" read-control 2>/dev/null)")"
done

# the mechanism assertion: the OLD form must still fail on the same page, so this fixture is tied to
# the cause and not to a timing. If someone reverts the fix the sweep reds; if the shell or sed
# changes so the old form stops failing, this reds and says the mechanism moved.
mkdir -p "$T/mech"
{ printf '2026-12-23T01:36:20.1000001Z STEP read-control\n'
  i=0
  while [ "$i" -lt 20000 ]; do printf '2026-12-23T01:36:21.4000004Z filler %s\n' "$i"; i=$((i + 1)); done
} > "$T/mech/job1_read-control_1.log"
check "the old grep -q shape still fails on a 20,001-line page" "1" \
  "$(set -o pipefail; diag_strip < "$T/mech/job1_read-control_1.log" | grep -qxF "STEP read-control" >/dev/null 2>&1 && echo 0 || echo 1)"
check "and the shipped shape finds it" "1" \
  "$(set -o pipefail; diag_strip < "$T/mech/job1_read-control_1.log" | grep -xF "STEP read-control" >/dev/null 2>&1 && echo 1 || echo 0)"
check "the step name is read off the same big page" "read-control" "$(diag_step_name "$T/mech/job1_read-control_1.log")"

# --- case 8: 100 consecutive lookups at the boundary size that failed (701 lines). "Passed four
# times" is what the defect looked like from outside; a hundred is the number that would have caught
# it. Any single failure is a MISS.
mkdir -p "$T/boundary"
{ printf '2026-12-23T01:36:20.1000001Z STEP read-control\n'
  i=0
  while [ "$i" -lt 700 ]; do printf '2026-12-23T01:36:21.4000004Z filler %s\n' "$i"; i=$((i + 1)); done
} > "$T/boundary/job1_read-control_1.log"
hits=0
for i in $(seq 1 100); do
  if diag_page_for_step "$T/boundary" read-control >/dev/null 2>&1; then hits=$((hits + 1)); fi
done
check "100 consecutive lookups on a 701-line page all find it" "100" "$hits"

# --- case 9: a page that reads nothing is a failed capture, not a quiet zero. Called DIRECTLY:
# through diag_tail_ship an empty page never reaches this code, because the lookup needs the banner,
# so an empty page is caught one step earlier as no-page-for-step. Both paths keep their own case.
printf '' > "$T/empty-page.log"
out=$(diag_tail_ship_page run-test read-control "$T/empty-page.log"); rc=$?
check "an empty page reds rather than reporting shipped=0" "1" "$rc"
check "by name" "1" "$(grep -c 'DIAG TAIL FAILED reason=page-was-empty step=read-control' <<<"$out")"
mkdir -p "$T/pages9"
printf '' > "$T/pages9/job1_read-control_1.log"
out=$(diag_tail_ship run-test read-control "$T/pages9"); rc=$?
check "and an empty page reached through the lookup is caught earlier, as no-page-for-step" "1" "$(grep -c 'no-page-for-step' <<<"$out")"

if [ "$bad" -ne 0 ]; then
  echo "DIAG-TAIL TEST: a case did not behave"
  exit 1
fi
echo "DIAG-TAIL TEST: every case behaved"

