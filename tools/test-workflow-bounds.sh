#!/usr/bin/env bash
# The workflow's own bounds, asserted rather than described.
#
# A claim that a timeout exists is worth nothing without the key in the file: the audit job was
# reported as carrying timeout-minutes: 45 when it carried none, and the hanging step was inside
# that job. This fixture reads the workflow and requires the keys, so the claim is checkable.
#
# usage: tools/test-workflow-bounds.sh   (exit 0 = the bounds are in the file)
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
WF="$HERE/../.github/workflows/p4-audit.yml"
bad=0
checkstr() { if [ "$2" = "$3" ]; then echo "  ok   : $1"; else echo "  MISS : $1"; echo "         expected: $2"; echo "         actual  : $3"; bad=1; fi; }

[ -f "$WF" ] || { echo "  MISS : the workflow file is missing at $WF"; exit 1; }

# the audit job, whose step hung
# the job's own key is the first one at that indent; a step-level key inside it is a different
# claim and is asserted separately below
audit_bounds=$(awk '/^  audit-cycles:/{f=1;next} f && /^  [a-z-]+:$/{f=0} f && /^    timeout-minutes:/{print $2; exit}' "$WF")
checkstr "the audit job carries a timeout" "45" "$audit_bounds"

# the proof job
proof_bounds=$(awk '/^  runner-log-proof:/{f=1;next} f && /^  [a-z-]+:$/{f=0} f && /timeout-minutes:/{print $2}' "$WF")
checkstr "the proof job carries a timeout" "20" "$proof_bounds"

# the step that can hang carries its own
step_bounds=$(awk '/- name: Keep the pages as an artifact/{f=1;next} f && /- name:/{f=0} f && /timeout-minutes:/{print $2}' "$WF")
checkstr "the pages step carries its own timeout" "6" "$step_bounds"

# and the snapshot itself is bounded by timeout(1) as well as by the workflow
checkstr "the snapshot runs under timeout(1)" "1" "$(grep -c 'timeout "\$BOUND" bash tools/pages-snapshot.sh' "$WF")"

if [ "$bad" -ne 0 ]; then echo "WORKFLOW-BOUNDS TEST: a bound is missing"; exit 1; fi
echo "WORKFLOW-BOUNDS TEST: every bound is in the file"
