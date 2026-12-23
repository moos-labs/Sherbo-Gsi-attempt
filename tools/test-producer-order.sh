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
check "the stop step exists and writes the stop file" "1" "$(grep -c 'PRODUCER STOP requested' "$WF")"
check "the stop step reds by name when the writer exited non-zero" "1" "$(grep -c 'REJECT: the source writer exited \$wrc' "$WF")"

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
  sed -n '/^seq_chain_verdict()/,/^}/p' "$HERE/stream-writer.sh"; } > "$T/seqf.sh"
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
check "the stop step reads the status the producer's own subshell wrote" "1" "$(grep -c 'cat /tmp/producer.exit' "$WF")"
check "and it does not wait on a pid that is not its child" "0" "$(grep -c 'wait "\$PID"' "$WF")"

if [ "$bad" -ne 0 ]; then echo "PRODUCER ORDER TEST: a case did not behave"; exit 1; fi
echo "PRODUCER ORDER TEST: the producer starts before the first tee, one reset, a late start reds by name with hb/need, and a run larger than a query page has no gap"
