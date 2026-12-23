#!/usr/bin/env bash
# Unit test for the interleaving gate. Runs on synthetic streams, no Loki, no run.
#
# It exists because the gate has now been rewritten twice on the strength of a control run that
# had to survive a 60-second round trip, and both rewrites were wrong in ways a five-line
# fixture would have caught: the first passed a buffered tee because an early step's lines sat
# below every heartbeat, the second would have passed a two-burst tee because heartbeats landed
# between the bursts. Each case below is a shape the gate must get right.
#
# usage: tools/test-interleave.sh   (exit 0 = every case behaved)

set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
. "$HERE/interleave.sh"

SEP=$(printf '\x01')
CADENCE=10000
fail=0
TMP=$(mktemp -d)

build() { # mode
  local mode="$1"
  : > "$TMP/log"; : > "$TMP/hb"
  local seq=0 mono=1000 hbseq=0
  local start_hb=2000
  emit_hb() { hbseq=$((hbseq+1)); seq=$((seq+1)); printf 'R1%s%s%sHB%s%s\n' "$SEP" "$seq" "$SEP" "$SEP" "$1" >> "$TMP/hb"; }
  emit_log() { seq=$((seq+1)); printf 'R1%sstepA%sLOG%s%s%s%s%s%s\n' "$SEP" "$SEP" "$SEP" "$seq" "$SEP" "$1" "$SEP" "$2" >> "$TMP/log"; }

  case "$mode" in
    live)
      # heartbeats every 10 s, lines claimed between them: hb_between ~= span/cadence, no tail
      local t=2000 i
      for i in $(seq 1 10); do
        emit_hb $t; t=$((t+CADENCE))
        emit_log $((t-5000)) "line $i"
      done
      # the producer outlives the step, so there is a heartbeat after the last line
      emit_hb $t
      ;;
    buffered)
      # every line claimed in one burst after the last heartbeat
      local i
      for i in $(seq 1 10); do emit_hb $((2000+i*CADENCE)); done
      for i in $(seq 1 10); do emit_log 200000 "line $i"; done
      ;;
    two-burst)
      # half live, half held to the end - the case a hb_between-only test passes
      local i
      for i in $(seq 1 5); do
        emit_hb $((2000+i*CADENCE))
        emit_log $((2000+i*CADENCE-5000)) "line $i"
      done
      for i in $(seq 6 10); do emit_log 200000 "line $i"; done
      ;;
    single-line)
      emit_hb 2000; emit_hb 12000; emit_log 5000 "only one"
      ;;
  esac
}

expect() { # mode wanted
  local mode="$1" want="$2" out got
  build "$mode"
  out=$(interleave_measure "$TMP/log" "$TMP/hb" R1 "$CADENCE")
  got=$(printf '%s\n' "$out" | sed -n 's/^VERDICT //p')
  if [ "$got" = "$want" ]; then
    echo "  ok   : $mode -> $got"
  else
    echo "  FAIL : $mode -> $got, wanted $want"
    printf '%s\n' "$out" | sed 's/^/         /'
    fail=1
  fi
}

echo "interleaving gate, synthetic streams, cadence=${CADENCE}ms"
expect live true
expect buffered false
expect two-burst false
expect single-line undecidable

rm -rf "$TMP"
if [ "$fail" -ne 0 ]; then echo "INTERLEAVE GATE: FAILED"; exit 1; fi
echo "INTERLEAVE GATE: every case behaved"
