#!/usr/bin/env bash
# The producer's position and lifetime, and the check that judged its own window.
#
# Three defects, one cause, all measured here:
#   1. the producer started AFTER the first tee, so the first streamed step had no heartbeat
#      (read-control: 165 lines, hb=0/need=1) and the seq counter was reset under a chain that
#      had already claimed 1..165 (`stream-writer.sh:68` seq_reset, `attempt start ... seq=1`).
#   2. the producer's lifetime was its own step, so every later step streamed into a dead source.
#   3. its post-run check asked Loki for limit=200 over 600 s and called its own truncation a
#      dropped line - a run of 262 lines reported a gap that was the query's window.
#
# usage: tools/test-producer-order.sh   (exit 0 = every case behaved)
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
bad=0
ok()  { echo "  ok   : $1"; }
miss(){ echo "  MISS : $1"; bad=1; }
check(){ if [ "$2" = "$3" ]; then ok "$1"; else miss "$1"; echo "         expected: $2"; echo "         actual  : $3"; fi; }
SEP=$(printf '\x01')

# ---- 1. the workflow starts the producer before the first tee ------------------------------
WF="$HERE/../.github/workflows/p4-audit.yml"
start_line=$(grep -n 'bash tools/stream-writer.sh github-runner "$RUN_ID"' "$WF" | head -1 | cut -d: -f1)
tee_line=$(grep -n 'log-tee.sh github-runner' "$WF" | head -1 | cut -d: -f1)
if [ -n "$start_line" ] && [ -n "$tee_line" ] && [ "$start_line" -lt "$tee_line" ]; then
  ok "the producer starts before the first tee (producer :$start_line, first tee :$tee_line)"
else
  miss "the producer does not start before the first tee (producer :${start_line:-none}, first tee :${tee_line:-none})"
fi
n_starts=$(grep -c 'bash tools/stream-writer.sh github-runner' "$WF")
check "exactly one producer start in the whole workflow, so the counter is reset once and first" "1" "$n_starts"
check "the stop step exists and writes the stop file" "1" "$(grep -c 'PRODUCER STOP requested' "$HERE/producer-stop.sh")"
check "the stop step reds by name when the writer exited non-zero" "1" "$(grep -c 'REJECT: the source writer exited \$wrc' "$HERE/producer-stop.sh")"

# ---- 2. a run where the producer is alive from the first line judges every step true -------
# log fields: run SEP step SEP LOG SEP seq SEP mono SEP text ; hb fields: run SEP seq SEP HB SEP mono
mk() { # <file> <run> <step> <seqs...>  ; monos are seq*10000 so the span is real
  local f="$1" run="$2" step="$3"; shift 3
  : > "$f"
  for s in "$@"; do printf '%s\x01%s\x01LOG\x01%s\x01%s\x01text %s\n' "$run" "$step" "$s" "$((s * 10000))" "$s" >> "$f"; done
}
mkhb() { local f="$1" run="$2"; shift 2; : > "$f"; for s in "$@"; do printf '%s\x01%s\x01HB\x01%s\n' "$run" "$s" "$((s * 10000))" >> "$f"; done; }

mk "$T/log_a.txt" r1 read-control 1 2 4 6 8 10
mkhb "$T/hb_a.txt" r1 3 5 7 9 11
out=$(bash -c '. "'"$HERE"'/interleave.sh"; interleave_measure "'"$T"'/log_a.txt" "'"$T"'/hb_a.txt" r1 10000')
check "a step whose lines sit inside the producer's life is interleaved=true" "1" "$(grep -c '^STEP read-control true' <<<"$out")"
check "and its own numbers are on the line" "1" "$(grep -c '^STEP read-control true .*max_mono=' <<<"$out")"
check "the verdict line carries hmax, the timestamp tail is measured against" "1" "$(grep -c '^VERDICT .*hmax=110000' <<<"$out")"

# ---- 3. the mutation: the producer starts after the step has already streamed --------------
mk "$T/log_b.txt" r1 read-control 1 2 4 6 8 10
mkhb "$T/hb_b.txt" r1 20 22 24 26
out=$(bash -c '. "'"$HERE"'/interleave.sh"; interleave_measure "'"$T"'/log_b.txt" "'"$T"'/hb_b.txt" r1 10000')
check "a step that streamed before the producer started is NOT interleaved" "1" "$(grep -c '^STEP read-control false' <<<"$out")"
check "and the red names the step and its hb/need numbers (hb then need, bare)" "1" "$(grep -c '^STEP read-control false 0 1 ' <<<"$out")"
check "and the whole verdict is false, not undecidable" "1" "$(grep -c '^VERDICT false' <<<"$out")"

# ---- 4. the post-run check on a run larger than one query page -----------------------------
# The check used to ask for 200 lines and call the rest of the run a gap. seq_gaps_of is the
# shipped function, extracted from the script itself rather than retyped, and it is driven here
# with 1200 lines - six times the old window.
{ sed -n '/^seq_gaps_of()/,/^}/p' "$HERE/stream-writer.sh"
  sed -n '/^seq_chain_verdict()/,/^}/p' "$HERE/stream-writer.sh"
  sed -n '/^query_window_start_ns()/,/^}/p' "$HERE/stream-writer.sh"; } > "$T/seqf.sh"
if [ -s "$T/seqf.sh" ]; then
  . "$T/seqf.sh"
  : > "$T/big.txt"
  i=1; while [ "$i" -le 1200 ]; do printf '1000 LOG source=github-runner seq=%d off=0 mono=0\n' "$i" >> "$T/big.txt"; i=$((i + 1)); done
  check "1200 lines with no gap report no gap, though the old window held 200" "" "$(seq_gaps_of "$T/big.txt")"
  check "and the chain verdict says ok with its first and last" "ok first=1 last=1200" "$(seq_chain_verdict "$T/big.txt")"
  sed -i '/ seq=500 /d' "$T/big.txt"
  check "a real gap is still named" "499->501" "$(seq_gaps_of "$T/big.txt")"
  check "and the chain verdict calls it gaps, not truncation" "gaps 499->501" "$(seq_chain_verdict "$T/big.txt")"

  # A TRUNCATED WINDOW MUST BE NAMED AS TRUNCATION, NEVER AS DROPPED LINES. The set below is
  # contiguous - nothing was lost - and starts at 500 because the query cut the beginning. The
  # old check had no such word: it called this "the last lines did not land", which is a red
  # against the writer for a defect in the query.
  : > "$T/cut.txt"
  i=500; while [ "$i" -le 1200 ]; do printf '1000 LOG source=github-runner seq=%d off=0 mono=0\n' "$i" >> "$T/cut.txt"; i=$((i + 1)); done
  check "a contiguous set that starts above 1 is truncated, by name" "truncated first=500" "$(seq_chain_verdict "$T/cut.txt")"
  check "and it is not reported as a gap" "" "$(seq_gaps_of "$T/cut.txt")"
else
  miss "could not extract seq_gaps_of from stream-writer.sh"
fi

# ---- 5. the fields the proof line promises are the fields it prints ------------------------
# The first version printed `max_mono=gap_max_ms=0`: the row carries `gap_max_ms=` and `max_mono=`
# as its last two fields, and the extraction read the first of them under the second one's name.
# This drives the SHIPPED awk program, extracted from log-proof.sh, over one synthetic row.
prog=$(sed -n "s/.*awk '\(\$1==\"STEP\".*\)' | sed.*/\1/p" "$HERE/log-proof.sh")
if [ -n "$prog" ]; then
  row='STEP read-control true 15 1 0 165 gap_max_ms=0 max_mono=212220000'
  got=$(printf '%s\n' "$row" | awk "$prog")
  check "max_mono on the proof line carries the mono, not the gap bound" "1" "$(grep -c 'max_mono=212220000' <<<"$got")"
  check "and it does not print the gap bound under that name" "0" "$(grep -c 'max_mono=gap_max_ms' <<<"$got")"
  check "and n is the line count" "1" "$(grep -c 'n=165' <<<"$got")"
else
  miss "could not extract the step_interleave awk program from log-proof.sh"
fi

# the producer's exit status cannot be waited for from another step: `wait` on a non-child is 127
check "the stop step reads the status the producer's own subshell wrote" "1" "$(grep -c 'cat "$EXIT_FILE"' "$HERE/producer-stop.sh")"
check "and it does not wait on a pid that is not its child" "0" "$(grep -c 'wait "\$PID"' "$WF")"

# ---- 6. THE QUERY WINDOW IS ANCHORED TO THE RUN, NOT TO A FIXED LOOKBACK -------------------
# The window was end-600 s and the paging only paged inside it, so a 900 s run - the duration the
# goal run is defined by - had its first ~300 s outside the query and would have reded
# window-truncated on a healthy run. This asserts the window the shipped function computes.
if declare -f query_window_start_ns >/dev/null 2>&1; then
  now_ns=$(date +%s%N); now_s=$(( now_ns / 1000000000 ))
  for dur in 90 900 1800; do
    win=$(( (now_ns - $(query_window_start_ns "$(( now_s - dur ))" "$now_ns")) / 1000000000 ))
    if [ "$win" -ge $(( dur + 59 )) ]; then
      ok "a ${dur}s run gets a window of at least ${dur}s + margin (window=${win}s)"
    else
      miss "a ${dur}s run gets only ${win}s of window - the query would truncate a healthy run"
    fi
  done
  check "and no fixed 600 s lookback remains in the shipped script" "0" "$(grep -c 'ENDNS - 600000000000' "$HERE/stream-writer.sh")"
else
  miss "query_window_start_ns is not in stream-writer.sh - the window is not anchored to the run"
  miss "a 900s run window"
  miss "a 1800s run window"
fi
check "a paging loop that gives up names page-cap" "1" "$(grep -c 'reason=page-cap' "$HERE/stream-writer.sh")"
check "and an unusable cursor names page-cursor" "1" "$(grep -c 'reason=page-cursor' "$HERE/stream-writer.sh")"
check "and a page boundary cannot double-count a line" "1" "$(grep -c "awk '!seen\[\$0\]++'" "$HERE/stream-writer.sh")"

# ---- 7. THE PRODUCER'S EXIT STATUS IS ALWAYS WRITTEN, AND ITS OWN WORDS ARE PRINTED --------
# Run 51235086354's stop step found no exit file at all, because the runner runs steps under
# `bash -e` and the subshell inherited it: a producer that exits non-zero killed the subshell at
# that command, before the status was written. Both patterns are driven here for real.
T2=$(mktemp -d)
bash -e -c '( set +e; false; rc=$?; echo "$rc" > "'"$T2"'/with_plus_e"; exit 0 ) & wait' 2>/dev/null
check "with set +e inside the subshell the failing status is written" "1" "$(cat "$T2/with_plus_e" 2>/dev/null || echo missing)"
bash -e -c '( false; echo $? > "'"$T2"'/without_plus_e" ) & wait' 2>/dev/null
check "and without it the write never happens - the defect, reproduced" "missing" "$(cat "$T2/without_plus_e" 2>/dev/null || echo missing)"
rm -rf "$T2"
# the race itself, driven against the shipped tools/producer-stop.sh
PS="$HERE/producer-stop.sh"
D=$(mktemp -d)
# 1. A DELIBERATELY FAILING WRITER STILL LEAVES ITS NUMBER. This is the exact subshell the
#    workflow starts, with a writer that exits 3 instead of stream-writer.sh.
cat > "$D/fail-writer.sh" <<'FW'
#!/usr/bin/env bash
echo "REJECT: seq gap in the stream (3->5) - a deliberate failure for the fixture"
exit 3
FW
chmod +x "$D/fail-writer.sh"
bash -e -c '( set +e; bash "'"$D"'/fail-writer.sh" > "'"$D"'/stream.log" 2>&1; rc=$?; echo "$rc" > "'"$D"'/exit.fail"; exit 0 ) & wait'
check "a writer that fails under bash -e still leaves its number" "3" "$(cat "$D/exit.fail" 2>/dev/null || echo missing)"
sleep 0 & P=$!
echo "$P" > "$D/pid.fail"
out=$(bash "$PS" "$D/pid.fail" "$D/exit.fail" "$D/stop.fail" 5 2>&1); rc=$?
check "and the stop step carries that number through" "1" "$(grep -c 'PRODUCER STOP exit=3' <<<"$out")"

# 1b. THE PRODUCER'S OWN WORDS REACH THE STEP LOG. The workflow prints the tail of the writer's
#     log when the stop step reds; this drives that branch with the fixture writer's log in place.
out=$(PRODUCER_LOG="$D/stream.log" bash -c '
  if ! bash "'"$PS"'" "'"$D"'/pid.fail" "'"$D"'/exit.fail" "'"$D"'/stop.fail" 5; then
    echo "PRODUCER LOG TAIL (last 20 lines, the writer own words):"
    tail -n 20 "$PRODUCER_LOG" 2>/dev/null | sed "s/^/PRODUCER LOG /" || true
    exit 1
  fi' 2>&1); rc=$?
check "a failing producer reds the step" "1" "$rc"
check "and the writer's own REJECT line appears in the step log" "1" "$(grep -c 'PRODUCER LOG REJECT: seq gap in the stream' <<<"$out")"
# 2. the file never appears: must red by name
sleep 0 & P=$!
echo "$P" > "$D/pid.none"
out=$(bash "$PS" "$D/pid.none" "$D/exit.none" "$D/stop.none" 5 2 2>&1); rc=$?
check "a status file that never appears reds" "1" "$rc"
check "by name, with no-exit-file" "1" "$(grep -c 'PRODUCER STOP FAILED reason=no-exit-file' <<<"$out")"
# 3. a producer that will not stop: named, and killed
sleep 30 & P=$!
echo "$P" > "$D/pid.alive"
out=$(bash "$PS" "$D/pid.alive" "$D/exit.alive" "$D/stop.alive" 1 1 2>&1); rc=$?
check "a producer that is still alive reds" "1" "$rc"
check "by name, with still-alive" "1" "$(grep -c 'PRODUCER STOP FAILED reason=still-alive-after-1s' <<<"$out")"
kill "$P" 2>/dev/null || true
# 4. a non-zero status is carried through, not flattened
sleep 0 & P=$!
echo 3 > "$D/exit.nonzero"; echo "$P" > "$D/pid.nonzero"
out=$(bash "$PS" "$D/pid.nonzero" "$D/exit.nonzero" "$D/stop.nonzero" 5 5 2>&1); rc=$?
check "a non-zero status reds" "1" "$rc"
check "and names the value the producer wrote" "1" "$(grep -c 'PRODUCER STOP exit=3' <<<"$out")"
check "and says what it means" "1" "$(grep -c 'REJECT: the source writer exited 3' <<<"$out")"
rm -rf "$D"
check "the stop step calls the shipped script" "1" "$(grep -c 'bash tools/producer-stop.sh' "$WF")"
check "and prints the producer's own tail when it reds" "1" "$(grep -c 'PRODUCER LOG TAIL' "$WF")"

check "the workflow's producer subshell sets +e before it runs" "1" "$(grep -c '( set +e; bash tools/stream-writer.sh' "$WF")"
check "the stop step prints the producer's own tail when it exits non-zero" "1" "$(grep -c 'PRODUCER LOG TAIL' "$WF")"

if [ "$bad" -ne 0 ]; then echo "PRODUCER ORDER TEST: a case did not behave"; exit 1; fi
echo "PRODUCER ORDER TEST: the producer starts before the first tee, one reset, a late start reds by name with hb/need, and a run larger than a query page has no gap"
