#!/usr/bin/env bash
# The two captures must strip the runner's timestamp prefix the SAME way, or the comparison
# between them is between two different normalisations and a difference in the stripper reads as
# a difference in content.
#
# This is a fixture, not an assertion: it takes the strip from the shipping side
# (diag_strip in tools/diag-tail.sh) and the strip from the comparing side (STRIP in
# tools/diag-proof.sh), applies both to the same lines, and requires identical output. It then
# proves it can fail, by running a deliberately different stripper through the same check.
#
# WHAT THE PATTERNS ARE, exactly, and nothing more. Both sides remove:
#   1. a leading runner timestamp of the form YYYY-MM-DDTHH:MM:SS[.fraction]Z and the space
#      after it - `s/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z ?//`
#   2. ANSI SGR colour sequences - `s/\x1b\[[0-9;]*m//g`
# and nothing else. No whitespace collapsing, no case folding, no trimming of the tail.
#
# THE LIMIT, stated because a green here is easy to over-read: symmetry is necessary and not
# sufficient. This proves both sides strip IDENTICALLY. It does not prove the strip is LOSSLESS:
# if the rule eats a byte that matters, both sides eat it together and this fixture stays green.
# So the claim this fixture supports is "both sides strip identically under the named patterns",
# never "the comparison is lossless".
#
# usage: tools/test-strip-symmetry.sh   (exit 0 = both sides strip identically)
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
bad=0
check() { if [ "$2" = "$3" ]; then echo "  ok   : $1"; else echo "  MISS : $1"; echo "         shipping side: $2"; echo "         comparing side: $3"; bad=1; fi; }

# the shipping side
. "$HERE/diag-tail.sh" 2>/dev/null || true
declare -f diag_strip >/dev/null || { echo "  MISS : could not load diag_strip"; exit 1; }

# the comparing side, read out of the file rather than retyped here, so the test cannot drift
# away from what ships
STRIP=$(sed -n "s/^STRIP='\(.*\)'$/\1/p" "$HERE/diag-proof.sh")
if [ -z "$STRIP" ]; then echo "  MISS : could not read STRIP out of diag-proof.sh"; exit 1; fi

strip_comparing() { sed -E "$STRIP"; }

# a line with the runner's timestamp and ANSI colour
printf '2026-12-23T01:36:20.6552403Z \033[36;1mSTEP read-control\033[0m\n' > /tmp/ss-1.txt
check "timestamp and colour strip identically" "$(diag_strip < /tmp/ss-1.txt)" "$(strip_comparing < /tmp/ss-1.txt)"

# the job log's prefix for the same content - differs from the page's in the last digits
printf '2026-12-23T01:36:20.6552447Z STEP read-control\n' > /tmp/ss-2.txt
check "the other capture's timestamp strips to the same line" "$(diag_strip < /tmp/ss-1.txt)" "$(strip_comparing < /tmp/ss-2.txt)"

# a line with no prefix at all must come out unchanged on both sides
printf 'plain line, no prefix\n' > /tmp/ss-3.txt
check "an unprefixed line is untouched on both sides" "$(diag_strip < /tmp/ss-3.txt)" "$(strip_comparing < /tmp/ss-3.txt)"

# an empty line stays empty on both sides
printf '\n' > /tmp/ss-4.txt
check "an empty line stays empty on both sides" "$(diag_strip < /tmp/ss-4.txt)" "$(strip_comparing < /tmp/ss-4.txt)"

# --- and the test can fail: a stripper that leaves the colour in place must be caught
strip_wrong() { sed -E 's/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z ?//'; }
if [ "$(diag_strip < /tmp/ss-1.txt)" = "$(strip_wrong < /tmp/ss-1.txt)" ]; then
  echo "  MISS : the fixture cannot tell a colour-stripping side from one that leaves colour in"
  bad=1
else
  echo "  ok   : a side that leaves colour in is caught"
fi

if [ "$bad" -ne 0 ]; then echo "STRIP SYMMETRY TEST: a case did not behave"; exit 1; fi
echo "STRIP SYMMETRY TEST: both sides strip identically"
