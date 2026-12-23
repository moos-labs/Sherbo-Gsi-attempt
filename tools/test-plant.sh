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

# --- plant_fields: the four fields, what the run said it emitted, and the verdict -----------
# The cases that matter are the ones where the field would otherwise be decoration: armed off,
# nothing planted, and an emitted path the stream does not carry. Each must be FAIL by name on
# the planted assertion, not merely a number beside verdict=PASS.
mkrep() { printf 'AUDIT PLANTED cycle=1 armed=%s emitted_source=%s emitted_stream=%s source=github-runner\n' "$1" "$2" "$3"; }

printf 'planted@source run=x kind=heartbeat mono=1 text=a\nplanted@stream run=x kind=heartbeat mono=2 text=b\n' > "$T/p-both.txt"
mkrep yes 1 1 > "$T/rep-yes.txt"
check "both paths emitted and both observed is PASS" \
  "planted_source=1 planted_stream=1 planted_malformed=0 planted_observed=both planted_emitted_source=1 planted_emitted_stream=1 planted_verdict=PASS planted_reason=none" \
  "$(plant_fields "$T/p-both.txt" "$T/rep-yes.txt")"

mkrep no 0 0 > "$T/rep-no.txt"
out=$(plant_fields "$T/p-both.txt" "$T/rep-no.txt")
check "planting armed off is RED on the planted assertion, by name" "planted_verdict=FAIL planted_reason=planting-armed-off" "$(sed -n 's/.*\(planted_verdict=FAIL planted_reason=planting-armed-off\)/\1/p' <<<"$out")"

: > "$T/rep-empty.txt"
out=$(plant_fields "$T/p-both.txt" "$T/rep-empty.txt")
check "a run that never says it planted is RED, by name" "planted_verdict=FAIL planted_reason=planting-not-reported" "$(sed -n 's/.*\(planted_verdict=FAIL planted_reason=planting-not-reported\)/\1/p' <<<"$out")"

mkrep yes 0 0 > "$T/rep-zero.txt"
out=$(plant_fields "$T/p-both.txt" "$T/rep-zero.txt")
check "armed but nothing emitted is RED, by name" "planted_verdict=FAIL planted_reason=nothing-was-planted" "$(sed -n 's/.*\(planted_verdict=FAIL planted_reason=nothing-was-planted\)/\1/p' <<<"$out")"

# the case the field exists for: the source path was emitted, and only planted@stream is in the
# stream. A green here would let a green on planted@stream be cited for the source path.
printf 'planted@stream run=x kind=heartbeat mono=2 text=b\n' > "$T/p-stream.txt"
out=$(plant_fields "$T/p-stream.txt" "$T/rep-yes.txt")
check "an emitted source path the stream does not carry is RED, by name" "planted_verdict=FAIL planted_reason=source-path-not-observed" "$(sed -n 's/.*\(planted_verdict=FAIL planted_reason=source-path-not-observed\)/\1/p' <<<"$out")"
check "and the observed path on that line says stream, not both" "planted_observed=stream" "$(sed -n 's/.*\(planted_observed=[a-z]*\).*/\1/p' <<<"$out")"

printf 'planted@source run=x kind=heartbeat mono=1 text=a\nplanted@source run=x kind=heartbeat text=no-mono\n' > "$T/p-bad.txt"
out=$(plant_fields "$T/p-bad.txt" "$T/rep-yes.txt")
check "a malformed planted line is RED, by name" "planted_verdict=FAIL planted_reason=malformed-planted-lines" "$(sed -n 's/.*\(planted_verdict=FAIL planted_reason=malformed-planted-lines\)/\1/p' <<<"$out")"


# --- the proof line itself: the planted fields land on the line that ships --------------------
# proof_line formats the RUNNER LOG PROOF line in one place, so this fixture prints the line the
# run prints. The two cases below are the whole point of the field: armed on is PASS, armed off
# is FAIL on the planted assertion, with every other field held identical.
. "$HERE/proof-line.sh"
line_for() { # <report-file> <planted-file> -> the printed proof line
  PLANT_FIELDS=$(plant_fields "$2" "$1")
  local pv; pv=$(sed -n 's/.* planted_verdict=\([A-Z]*\).*/\1/p' <<<"$PLANT_FIELDS")
  BASIS=github-job-log; SCOPE=streamed-steps; AUDIT_CONTROL=plant-off; RUN_ID=p4-fixture; SOURCE=github-runner
  lines_local=3; lines_stream=3; identical=true; interleaved=true; uncovered=0; extra=0; malformed=0
  verdict=PASS; [ "$pv" = "PASS" ] || verdict=FAIL
  EXTRA_FIELDS=" coverage=measured coverage_meaning=every-coverage-field-on-this-line-was-computed-from-this-basis-not-assumed $PLANT_FIELDS"
  proof_line
}
on=$(line_for "$T/rep-yes.txt" "$T/p-both.txt")
off=$(line_for "$T/rep-no.txt" "$T/p-both.txt")
check "armed on: the line carries planted_verdict=PASS and verdict=PASS" "1" "$(grep -c 'planted_verdict=PASS planted_reason=none' <<<"$on")"
check "armed on: and the line's own verdict is PASS" "1" "$(grep -c 'verdict=PASS ' <<<"$on")"
check "armed off: the line is verdict=FAIL" "1" "$(grep -c 'verdict=FAIL' <<<"$off")"
check "armed off: and every other field on it is identical to the armed-on line" \
  "1" "$(diff <(sed 's/verdict=[A-Z]*//; s/planted_emitted_source=[0-9]*//; s/planted_emitted_stream=[0-9]*//; s/planted_verdict=[A-Z]*//; s/planted_reason=[a-z-]*//' <<<"$on") \
            <(sed 's/verdict=[A-Z]*//; s/planted_emitted_source=[0-9]*//; s/planted_emitted_stream=[0-9]*//; s/planted_verdict=[A-Z]*//; s/planted_reason=[a-z-]*//' <<<"$off") >/dev/null && echo 1 || echo 0)"


if [ "$bad" -ne 0 ]; then echo "PLANT TEST: a case did not behave"; exit 1; fi
echo "PLANT TEST: every case behaved"
