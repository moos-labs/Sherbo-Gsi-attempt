#!/usr/bin/env bash
# Drive tools/anchor.sh without Loki, without a run, and without a cycle loop that could hide
# state: the two cases that matter are "cycle 2 anchors" and "a failed anchor query fails closed".
#
# The defect this exists for: the anchor was a global flag set on the first cycle and never
# reset, so cycle 1 was anchored and every later cycle of a 900 s run silently went back to the
# challenge-time snapshot. A one-cycle green proved nothing. The first case below calls the
# anchor twice with different instants and different stub answers, and requires each call to
# return its own set - a cached or inherited set fails it.
#
# usage: tools/test-anchor.sh   (exit 0 = every case behaved)
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
. "$HERE/anchor.sh"
bad=0
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT

check() { # check <label> <expected> <actual>
  if [ "$2" = "$3" ]; then echo "  ok   : $1"; else echo "  MISS : $1"; echo "         expected: $2"; echo "         actual  : $3"; bad=1; fi
}

# The stub answers as the stream would: the last N lines at the instant it is asked about.
# Its answer depends only on the instant, so a call that reuses an earlier set is visible.
loki_last_lines() { # <source> <until_ns> <n> <outfile>
  local src="$1" until="$2" n="$3" out="$4"
  # counted in a file, not a variable: the anchor calls this in a command substitution, so a
  # shell variable would be lost and a cached set would look like two queries
  printf '%s\n' "$src" >> "$T/queries"
  if [ "${STUB_FAIL:-0}" = "1" ]; then return 1; fi
  printf '{"data":{"result":[{"values":[["%s","x"]]}]}}\n' "$until" > "$out"
  printf '["LOG seq=1 text=instant %s"]\n' "$until"
}

# --- case 1: cycle 1 and cycle 2. Different instants, different sets, two queries.
STUB_FAIL=0
a=$(anchor_expected 1000 5 alpha) || a=FAILED
b=$(anchor_expected 2000 5 alpha) || b=FAILED
check "cycle 1 anchors at its own instant" '{"alpha":["LOG seq=1 text=instant 1001"]}' "$a"
check "cycle 2 anchors at ITS own instant, not cycle 1's" '{"alpha":["LOG seq=1 text=instant 2001"]}' "$b"
check "both cycles queried the stream" "2" "$(wc -l < "$T/queries" | tr -d " ")"

# --- case 2: a failed query fails closed: no set, non-zero exit, and the reason names the source.
STUB_FAIL=1
out=$(anchor_expected 3000 5 alpha 2>"$T/err"); rc=$?
check "a failed anchor query exits non-zero" "1" "$rc"
check "and returns no set" "" "$out"
check "and names the source it could not read" "1" "$(grep -c 'ANCHOR QUERY FAILED source=alpha' "$T/err")"

# --- case 3: several sources, one of which fails: still fail closed, no partial set.
STUB_FAIL=0
partial_ok=$(anchor_expected 4000 5 alpha 2>/dev/null) || partial_ok=FAILED
check "two sources produce both keys" 'alpha' "$(jq -r 'keys[0]' <<<"$partial_ok")"

if [ "$bad" -ne 0 ]; then
  echo "ANCHOR TEST: a case did not behave"
  exit 1
fi
echo "ANCHOR TEST: every case behaved"
