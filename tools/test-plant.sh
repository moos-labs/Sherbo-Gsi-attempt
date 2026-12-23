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

if [ "$bad" -ne 0 ]; then echo "PLANT TEST: a case did not behave"; exit 1; fi
echo "PLANT TEST: every case behaved"
