#!/usr/bin/env bash
# One control list, and every call site reads it.
#
# The defect this fixture exists for: four lists in three files, disagreeing pairwise, with
# plant-off in one of them. The audit then stopped on the responder contract before cycle 1 and
# the planted assertion had nothing to read (run 51228263286). A fifth list would have left the
# same defect with one more member, so the assertion is not "plant-off is in the list" - it is
# "there is exactly one list, every control in it has exactly one answering path, and no other
# file repeats a control literal".
#
# usage: tools/test-controls.sh   (exit 0 = one list, every call site reading it, and it bites)
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT="$HERE/.."
. "$HERE/controls.sh"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
bad=0
ok()  { echo "  ok   : $1"; }
miss(){ echo "  MISS : $1"; bad=1; }

# a control literal is the shape a list takes when it is written by hand: two control names with
# a pipe between them. controls.sh is the only file allowed to contain one.
scan_literals() { # <root> ; prints file:line for every hand-written control literal
  grep -rn --binary-files=without-match -e 'mismatch|timeout' "$1"/tools "$1"/.github 2>/dev/null \
    | grep -v '/tools/controls\.sh:' | grep -v '/tools/test-controls\.sh:'
}

check() { # <root> <label>
  local root="$1" label="$2" rc=0 hits n name path counts
  echo "checking $label"

  hits=$(scan_literals "$root")
  if [ -z "$hits" ]; then ok "no file other than tools/controls.sh carries a hand-written control list"
  else miss "a second control list exists: $(printf '%s' "$hits" | head -3 | tr '\n' ' ')"; rc=1; fi

  for f in tools/audit-cycle.sh tools/audit-responder.sh; do
    if grep -q 'control_answered_in_workflow' "$root/$f"; then ok "$f asks the list who answers (control_answered_in_workflow)"
    else miss "$f does not read the list for its answering path"; rc=1; fi
  done
  if grep -q 'control_may_override_interval' "$root/tools/audit-cycle.sh"; then ok "tools/audit-cycle.sh asks the list for the interval override (control_may_override_interval)"
  else miss "tools/audit-cycle.sh keeps its own interval-override list"; rc=1; fi
  if grep -q 'control-accepted.sh' "$root/.github/workflows/p4-audit.yml"; then ok "the workflow asks the list whether a control is accepted (tools/control-accepted.sh)"
  else miss "the workflow keeps its own accepted-control list"; rc=1; fi

  # the list is read from the tree under test, not from this script's own copy, so a mutation to
  # controls.sh is the thing being judged
  local list_rc=0
  ( . "$root/tools/controls.sh"
    n=0; counts=""
    while IFS= read -r name; do
      n=$((n + 1))
      path=$(control_path "$name")
      case "$path" in
        in-workflow|owner-stream|none) ok "control '$name' has exactly one answering path: $path" ;;
        "") miss "control '$name' has NO answering path"; exit 1 ;;
        *)  miss "control '$name' has an unreadable answering path '$path'"; exit 1 ;;
      esac
      counts="$counts$(control_names | grep -cx "$name") "
    done < <(control_names)
    [ "$n" -gt 0 ] || { miss "the list is empty - this fixture would assert nothing"; exit 1; }
    if printf '%s' "$counts" | tr ' ' '\n' | grep -q '^[02-9]'; then
      miss "a control name appears more than once in the list"; exit 1
    fi
    ok "every control name appears exactly once"
    exit 0
  ) || list_rc=1
  [ "$list_rc" -eq 0 ] || rc=1

  return "$rc"
}

check "$ROOT" "the repository" || bad=1

echo "the list, as it stands:"
while IFS= read -r name; do printf '         %-24s %s\n' "$name" "$(control_path "$name")"; done < <(control_names)

# --- mutations: the fixture must bite ---------------------------------------------------------
mkdir -p "$T/m1/tools" "$T/m1/.github"
cp "$HERE/controls.sh" "$HERE/control-accepted.sh" "$HERE/audit-cycle.sh" "$HERE/audit-responder.sh" "$T/m1/tools/"
cp "$ROOT/.github/workflows/p4-audit.yml" "$T/m1/.github/"
python3 - "$T/m1/tools/audit-cycle.sh" <<'PYM'
import sys
p = sys.argv[1]; s = open(p).read()
s = s.replace('responder_present() { control_answered_in_workflow "${AUDIT_CONTROL:-}"; }',
              'responder_present() {\n  case "$AUDIT_CONTROL" in\n    mismatch|timeout|leak|producer) return 0 ;;\n    *) return 1 ;;\n  esac\n}')
open(p, "w").write(s)
PYM
out=$(check "$T/m1" "mutation 1: a call site regrows its own list" 2>&1)
if printf '%s' "$out" | grep -q 'MISS : a second control list exists'; then
  ok "mutation 1 reds by name: $(printf '%s' "$out" | grep -m1 'MISS : a second control list' | cut -c1-120)"
else miss "mutation 1 stayed green - this fixture does not catch a second list"; fi

mkdir -p "$T/m2/tools" "$T/m2/.github"
cp "$HERE"/*.sh "$T/m2/tools/" 2>/dev/null
cp "$ROOT/.github/workflows/p4-audit.yml" "$T/m2/.github/"
sed -i 's/^plant-off|in-workflow|no$/plant-off||no/' "$T/m2/tools/controls.sh"
out=$(check "$T/m2" "mutation 2: a control with no answering path" 2>&1)
if printf '%s' "$out" | grep -q "MISS : control 'plant-off' has NO answering path"; then
  ok "mutation 2 reds by name: $(printf '%s' "$out" | grep -m1 'has NO answering path' | cut -c1-100)"
else miss "mutation 2 stayed green - a control with no path would pass"; fi

mkdir -p "$T/m3/tools" "$T/m3/.github"
cp "$HERE"/*.sh "$T/m3/tools/" 2>/dev/null
cp "$ROOT/.github/workflows/p4-audit.yml" "$T/m3/.github/"
sed -i 's/control_answered_in_workflow/old_responder_case/g' "$T/m3/tools/audit-responder.sh"
out=$(check "$T/m3" "mutation 3: the responder stops reading the list" 2>&1)
if printf '%s' "$out" | grep -q 'MISS : tools/audit-responder.sh does not read the list'; then
  ok "mutation 3 reds by name: $(printf '%s' "$out" | grep -m1 'does not read the list' | cut -c1-100)"
else miss "mutation 3 stayed green - a call site that ignores the list would pass"; fi

if [ "$bad" -ne 0 ]; then echo "CONTROLS TEST: a list disagrees"; exit 1; fi
echo "CONTROLS TEST: one list, every call site reads it, and the fixture bites"
