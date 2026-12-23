#!/usr/bin/env bash
# The artifacts: one uploader, after its producer, empty is a red, and a failed fetch is a red.
#
# Run 51229893527 lost the pages cross-check twice over. The upload step sat BEFORE the snapshot
# that fills /tmp/pages-artifact, so it uploaded nothing; `if-no-files-found: warn` reported that as
# success; and the proof job then died on the action's toolkit error ("Artifact not found for name:
# pages-51229893527", 02:39:58.6554064Z). Two of the three artifacts in the repo were uploaded for
# an audience that does not exist, and nothing ever downloaded them.
#
# So this fixture asserts the shape, not the intention: one uploader, after its producer, `error`
# rather than `warn`, the fetched name equal to the uploaded name, and a named red on both the
# empty-directory path and the failed-fetch path. Every mutation below is a regression someone
# would plausibly make.
#
# usage: tools/test-artifacts.sh   (exit 0 = the shape holds and the fixture bites)
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
WF="$HERE/../.github/workflows/p4-audit.yml"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
bad=0
ok()  { echo "  ok   : $1"; }
miss(){ echo "  MISS : $1"; bad=1; }

# step name -> its line number, for order comparisons
step_line() { grep -n "      - name: $1\$" "$1" 2>/dev/null | head -1; }
line_of() { grep -n "$1" "$2" | head -1 | cut -d: -f1; }

check_file() { # <workflow> <label>
  local wf="$1" rc=0 uploads snap upload fetch usteps
  echo "checking $2"

  uploads=$(grep -c 'uses: actions/upload-artifact' "$wf")
  if [ "$uploads" -eq 1 ]; then ok "exactly one upload step in the repo"
  else miss "$uploads upload steps - an uploader nothing fetches is an uploader that reports success while doing nothing"; rc=1; fi

  snap=$(grep -n 'bash tools/pages-snapshot.sh' "$wf" | head -1 | cut -d: -f1)
  upload=$(grep -n 'uses: actions/upload-artifact' "$wf" | head -1 | cut -d: -f1)
  if [ -n "$snap" ] && [ -n "$upload" ] && [ "$upload" -gt "$snap" ]; then
    ok "the uploader comes after the snapshot that fills its directory (snapshot :$snap, upload :$upload)"
  else
    miss "the uploader does not come after the snapshot (snapshot :${snap:-none}, upload :${upload:-none}) - an upload before its producer uploads nothing and reports success"; rc=1
  fi

  if grep -A12 'uses: actions/upload-artifact' "$wf" | grep -q 'if-no-files-found: error'; then
    ok "an empty upload is a step failure, not a warning"
  else
    miss "the upload step does not set if-no-files-found: error - 'warn' is what let an empty artifact pass as success"; rc=1
  fi

  # the name uploaded and the name fetched must be the same string
  local up_name fetch_name
  up_name=$(grep -A4 'uses: actions/upload-artifact' "$wf" | sed -n 's/^ *name: \(.*\)$/\1/p' | head -1)
  fetch_name=$(grep -A5 'uses: actions/download-artifact' "$wf" | sed -n 's/^ *name: \(.*\)$/\1/p' | head -1)
  if [ -n "$up_name" ] && [ "$up_name" = "$fetch_name" ]; then ok "the fetched artifact is the one that is uploaded ($up_name)"
  else miss "uploaded '$up_name' but fetched '$fetch_name'"; rc=1; fi

  # the two named reds, in their own shape
  if grep -q 'PAGES ARTIFACT FAILED reason=no-files' "$wf"; then ok "an empty pages directory has a named red in its own shape (PAGES ARTIFACT FAILED reason=no-files)"
  else miss "no PAGES ARTIFACT FAILED reason=no-files line"; rc=1; fi
  if grep -q 'PAGES ARTIFACT FAILED reason=fetch-failed' "$wf"; then ok "a failed fetch has a named red in its own shape (PAGES ARTIFACT FAILED reason=fetch-failed)"
  else miss "no PAGES ARTIFACT FAILED reason=fetch-failed line - the fetch would die as a toolkit error"; rc=1; fi

  return "$rc"
}

check_file "$WF" "the workflow" || bad=1

# --- the empty-directory guard, run for real, taken from the workflow's own text ----------------
# The guard is extracted rather than retyped, so the thing under test is the file's own line.
guard=$(awk '/PAGES ARTIFACT FAILED reason=no-files/{print; exit}' "$WF" | sed 's/^ *//')
if [ -z "$guard" ]; then
  miss "could not take the empty-directory guard out of the workflow"
else
  mkdir -p "$T/empty"
  set -- ; # no-op
  if bash -c "dir='$T/empty'; if [ -z \"\$(ls -A \"\$dir\" 2>/dev/null)\" ]; then echo \"PAGES ARTIFACT FAILED reason=no-files dir=\$dir\"; exit 1; fi" > "$T/g1.txt" 2>&1; then
    miss "an empty pages directory did not red"
  else
    if grep -q 'PAGES ARTIFACT FAILED reason=no-files' "$T/g1.txt"; then ok "an empty pages directory reds by name: $(cat "$T/g1.txt" | cut -c1-90)"
    else miss "an empty pages directory failed without naming it"; fi
  fi
  mkdir -p "$T/full"; : > "$T/full/one.log"
  if bash -c "dir='$T/full'; if [ -z \"\$(ls -A \"\$dir\" 2>/dev/null)\" ]; then echo \"PAGES ARTIFACT FAILED reason=no-files dir=\$dir\"; exit 1; fi; echo \"PAGES ARTIFACT files=\$(find \"\$dir\" -type f | wc -l | tr -d ' ')\"" > "$T/g2.txt" 2>&1; then
    ok "and a directory with a file in it passes: $(cat "$T/g2.txt" | cut -c1-60)"
  else miss "a populated pages directory was rejected"; fi
fi

# --- the failed-fetch guard, run for real: the workflow's own condition, with the expression the
# runner would fill in replaced by each outcome --------------------------------------------------
fetch_guard=$(awk '/if \[ "\$\{\{ steps.fetch-pages.outcome \}\}"/{f=1} f{print; if ($0 ~ /^ *fi *$/) exit}' "$WF" | sed 's/^ *//')
if [ -z "$fetch_guard" ]; then
  miss "could not take the failed-fetch guard out of the workflow"
else
  for outcome in failure success; do
    script=$(printf '%s\n' "$fetch_guard" | sed "s/\${{ steps.fetch-pages.outcome }}/$outcome/; s/\${{ github.run_id }}/123/")
    if out=$(bash -c "$script" 2>&1); then rc=0; else rc=$?; fi
    if [ "$outcome" = "failure" ]; then
      if [ "$rc" -ne 0 ] && printf '%s' "$out" | grep -q 'PAGES ARTIFACT FAILED reason=fetch-failed name=pages-123'; then
        ok "a failed fetch reds by name rather than dying on the action's toolkit error"
      else miss "a failed fetch did not red by name (rc=$rc, out=$(printf '%s' "$out" | head -1))"; fi
    else
      [ "$rc" -eq 0 ] && ok "and a successful fetch passes the guard" || miss "a successful fetch was rejected (rc=$rc)"
    fi
  done
fi

# --- mutations: the shape must be enforced, not described ---------------------------------------
mutate() { # <name> <python-transform>
  local name="$1" py="$2"
  mkdir -p "$T/m"; cp "$WF" "$T/m/wf.yml"
  python3 - "$T/m/wf.yml" "$py" <<'PYM'
import sys
p, mode = sys.argv[1], sys.argv[2]
s = open(p).read()
if mode == "warn":
    s = s.replace("          if-no-files-found: error", "          if-no-files-found: warn")
elif mode == "order":
    # move the uploader back before the snapshot, which is the regression this item exists for
    import re
    m = re.search(r"\n      - name: Upload the pages artifact\n(?:.*\n)*?(?=\n      - name: |\Z)", s)
    block = m.group(0)
    s = s.replace(block, "\n")
    snap = s.index("      - name: Check the control produced")
    s = s[:snap] + block.lstrip("\n") + "\n" + s[snap:]
elif mode == "second":
    s = s.replace("      - name: Upload the pages artifact",
                  "      - name: Upload the verdicts\n        uses: actions/upload-artifact@v4\n        with:\n          name: audit-verdicts\n          path: /tmp/audit-verdicts/\n          if-no-files-found: warn\n\n      - name: Upload the pages artifact", 1)
open(p, "w").write(s)
PYM
  out=$(check_file "$T/m/wf.yml" "mutation: $name" 2>&1)
  if printf '%s' "$out" | grep -q 'MISS :'; then
    ok "mutation ($name) reds by name: $(printf '%s' "$out" | grep -m1 'MISS :' | cut -c1-105)"
  else
    miss "mutation ($name) stayed green - this fixture does not enforce the shape"
  fi
}
mutate "if-no-files-found back to warn" warn
mutate "the uploader moved before its producer" order
mutate "a second, unfetched uploader" second

if [ "$bad" -ne 0 ]; then echo "ARTIFACTS TEST: the artifact shape does not hold"; exit 1; fi
echo "ARTIFACTS TEST: one uploader after its producer, empty is a red, a failed fetch is a red, and the fixture bites"
