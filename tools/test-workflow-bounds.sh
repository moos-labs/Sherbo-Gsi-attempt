#!/usr/bin/env bash
# The workflow's own bounds, asserted rather than described.
#
# A claim that a timeout exists is worth nothing without the key in the file: the audit job was
# reported as carrying timeout-minutes: 45 when it carried none, and the hanging step was inside
# that job.
#
# This fixture used to assert ONE step by name - "Keep the pages as an artifact" - and that was the
# step that does not hang. The step that hung is "Ship the last streamed step's page", which called
# diag-tail.sh with no timeout(1) and carried no timeout-minutes, so three runs sat in_progress
# until the platform killed them while this fixture reported every bound in the file. A fixture that
# asserts the step someone happened to know about is the audit's own defect inside the fix for it.
# It therefore asserts by CAPABILITY now: every step whose script calls diag-tail.sh or the pages
# code must carry its own bound, found by reading the file, not by name.
#
# usage: tools/test-workflow-bounds.sh   (exit 0 = the bounds are in the file and the fixture bites)
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
WF="$HERE/../.github/workflows/p4-audit.yml"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
bad=0
ok()  { echo "  ok   : $1"; }
miss(){ echo "  MISS : $1"; bad=1; }

[ -f "$WF" ] || { echo "  MISS : the workflow file is missing at $WF"; exit 1; }

# --- the steps, as the file holds them -------------------------------------------------------
# one record per step: name \t its own timeout-minutes \t its body. Tab-separated, so a body that
# spans lines survives the read; a body with a tab in it would break this, and none has one.
steps() { # <workflow-file>  ; NUL-separated records, because a step body spans lines
  awk '
    /^      - name: /{
      if (n != "") printf "%s\0", n "\t" t "\t" b
      n = $0; sub(/^      - name: /, "", n); t = ""; b = ""; next
    }
    { if (n != "") { if ($0 ~ /^        timeout-minutes: /) { t = $2 } b = b "\n" $0 } }
    END { if (n != "") printf "%s\0", n "\t" t "\t" b }
  ' "$1"
}

CAPTURE_CODE='tools/diag-tail\.sh|tools/pages-check\.sh|tools/pages-snapshot\.sh'

check_file() { # <workflow-file> <label> ; prints ok/MISS lines, returns 1 if anything is missing
  local f="$1" label="$2" rc=0 name tmo body
  echo "checking $label"
  # the job-level bounds, by the key that is at job indent inside each job
  local jb pb
  jb=$(awk '/^  audit-cycles:/{f=1;next} f && /^  [a-z-]+:$/{f=0} f && /^    timeout-minutes:/{print $2; exit}' "$f")
  [ "$jb" = "45" ] && ok "the audit job carries a timeout (45)" || { miss "the audit job carries a timeout: expected 45, actual '$jb'"; rc=1; }
  pb=$(awk '/^  runner-log-proof:/{f=1;next} f && /^  [a-z-]+:$/{f=0} f && /timeout-minutes:/{print $2; exit}' "$f")
  [ "$pb" = "20" ] && ok "the proof job carries a timeout (20)" || { miss "the proof job carries a timeout: expected 20, actual '$pb'"; rc=1; }

  # every step that calls the capture code, whatever it is called
  local found=0 rec
  while IFS= read -r -d '' rec; do
    name="${rec%%$'\t'*}"; rec="${rec#*$'\t'}"
    tmo="${rec%%$'\t'*}";  body="${rec#*$'\t'}"
    printf '%s' "$body" | grep -Eq "$CAPTURE_CODE" || continue
    found=$((found + 1))
    if [ -n "$tmo" ]; then ok "step '$name' calls the capture code and carries timeout-minutes: $tmo"
    else miss "step '$name' calls the capture code and carries NO timeout-minutes - a step that can hang with no bound of its own"; rc=1; fi
  done < <(steps "$f")
  [ "$found" -gt 0 ] || { miss "no step in $label calls the capture code - this fixture would assert nothing"; rc=1; }

  # every diag-tail invocation is wrapped in timeout(1): the step bound is the backstop, not the fix
  local n=0 line
  while IFS= read -r line; do
    case "$line" in
      *'#'*) case "${line#"${line%%[![:space:]]*}"}" in '#'*) continue ;; esac ;;
    esac
    printf '%s' "$line" | grep -q 'tools/diag-tail\.sh' || continue
    n=$((n + 1))
    if printf '%s' "$line" | grep -Eq 'timeout ("\$[A-Za-z_]+"|[0-9]+) bash tools/diag-tail\.sh'; then
      ok "diag-tail invocation $n is bounded by timeout(1): $(printf '%s' "$line" | sed 's/^ *//' | cut -c1-72)"
    else
      miss "diag-tail invocation $n carries no timeout(1): $(printf '%s' "$line" | sed 's/^ *//')"
      rc=1
    fi
  done < "$f"
  [ "$n" -gt 0 ] || { miss "no diag-tail invocation found in $label - this fixture would assert nothing"; rc=1; }

  return "$rc"
}

# --- the file as it is ----------------------------------------------------------------------
check_file "$WF" "the workflow" || bad=1

# --- the bound actually kills a hang --------------------------------------------------------
# A timeout key that is present but not reached is a claim, not a bound. This runs the workflow's
# OWN wrapper lines, taken from the ship step, with the tool replaced by a stand-in that hangs, and
# requires the red to arrive inside the bound and to name the step.
mkdir -p "$TMP/hang"
cat > "$TMP/hang/hang.sh" <<'HANG'
#!/usr/bin/env bash
sleep 60
HANG
chmod +x "$TMP/hang/hang.sh"
wrap_at=$(grep -n 'DIAG_BOUND_S=180' "$WF" | tail -1 | cut -d: -f1)
sed -n "${wrap_at},$((wrap_at + 3))p" "$WF" > "$TMP/hang/wrapper.sh"
if [ ! -s "$TMP/hang/wrapper.sh" ]; then
  miss "could not take the ship step's wrapper lines out of the workflow"
else
  sed -i 's|tools/diag-tail.sh|'"$TMP"'/hang/hang.sh|; s|DIAG_BOUND_S=180|DIAG_BOUND_S=2|; s|/tmp/diag-tail-status|'"$TMP"'/hang/status|' "$TMP/hang/wrapper.sh"
  # the wrapper is run as a file, never interpolated into a command string: $(cat ...) would expand
  # its "$rc" and "$DIAG_BOUND_S" in the calling shell and the test would pass a bound of "".
  # RUN_ID is what the workflow has in scope there and this fixture does not; under set -u an
  # unset one aborts the wrapper before the bound is ever reached.
  { printf 'set +e\nset -uo pipefail\nRUN_ID=fixture\n'; cat "$TMP/hang/wrapper.sh"; printf 'exit 0\n'; } > "$TMP/hang/run.sh"
  started=$(date +%s)
  bash "$TMP/hang/run.sh" >/dev/null 2>&1
  elapsed=$(( $(date +%s) - started ))
  line="$(cat "$TMP/hang/status" 2>/dev/null || true)"
  if [ "$elapsed" -le 10 ]; then ok "the ship step's own wrapper killed a hanging diag-tail in ${elapsed}s"
  else miss "the ship step's wrapper let a hanging diag-tail run ${elapsed}s with a 2 s bound"; fi
  case "$line" in
    *"reason=timed-out bound_s=2 step=check-control"*) ok "the hang reds BY NAME inside the bound: $line" ;;
    *) miss "the hang did not red by name inside the bound: '${line:-<no status line>}'" ;;
  esac
fi

# --- the fixture bites: mutations that must go red, naming the step -------------------------
# Without these, a check that can only ever print ok is indistinguishable from a check that reads
# the file. Each mutation removes one real bound and requires the specific MISS.
drop_step_timeout() { # <in> <out> <step-name>
  awk -v N="$3" '
    /^      - name: /{ inb = (index($0, "name: " N) > 0) }
    inb && /^        timeout-minutes: /{ next }
    { print }
  ' "$1" > "$2"
}
unwrap_diag() { # <in> <out> <step-name>
  awk -v N="$3" '
    /^      - name: /{ inb = (index($0, "name: " N) > 0) }
    inb { sub(/timeout "\$DIAG_BOUND_S" bash tools\/diag-tail\.sh/, "bash tools/diag-tail.sh") }
    { print }
  ' "$1" > "$2"
}
must_red() { # <mutated-file> <step-name-fragment> <what was removed>
  local out
  out="$(check_file "$1" "mutation: $3 removed" 2>&1)"
  if printf '%s' "$out" | grep -q "MISS : step '.*$2.*' calls the capture code and carries NO timeout-minutes"; then
    ok "mutation ($3 removed) goes red by name: $(printf '%s' "$out" | grep -m1 "MISS : step '.*$2" | sed 's/^ *//' | cut -c1-100)"
  elif printf '%s' "$out" | grep -q 'MISS : diag-tail invocation .* carries no timeout(1)'; then
    ok "mutation ($3 removed) goes red by name: $(printf '%s' "$out" | grep 'MISS : diag-tail invocation' | head -1 | sed 's/^ *//' | cut -c1-90)"
  else
    miss "mutation ($3 removed) stayed green - this fixture does not bite"
  fi
}

drop_step_timeout "$WF" "$TMP/m1.yml" "Ship the last streamed step's page, and prove the pages capture against the job log"
must_red "$TMP/m1.yml" "Ship the last streamed step" "the ship step's timeout-minutes"

drop_step_timeout "$WF" "$TMP/m2.yml" "Run the audit cycles"
must_red "$TMP/m2.yml" "Run the audit cycles" "the audit-cycles step's timeout-minutes"

unwrap_diag "$WF" "$TMP/m3.yml" "Ship the last streamed step's page, and prove the pages capture against the job log"
must_red "$TMP/m3.yml" "Ship the last streamed step" "the ship step's timeout(1) wrapper"

# the unmutated file must not carry any of those MISS lines
if check_file "$WF" "the workflow, for the absence of the mutation reds" 2>&1 | grep -q 'MISS'; then
  miss "the real workflow produces a MISS - the mutation reds above are not attributable to the mutations"
else ok "the real workflow produces no MISS, so each red above comes from its mutation"; fi

if [ "$bad" -ne 0 ]; then echo "WORKFLOW-BOUNDS TEST: a bound is missing"; exit 1; fi
echo "WORKFLOW-BOUNDS TEST: every step that calls the capture code is bounded, and the fixture bites"
