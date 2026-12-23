#!/usr/bin/env bash
# log-proof.sh under `set -u`, branch by branch.
#
# Run 51229893527 died with "tools/log-proof.sh: line 293: whole_log_unaccounted: unbound variable"
# and printed proof_exit=1. The step then reported a non-zero exit with no proof line, which reads
# like a pending result rather than a failure - a script that dies is a silence. The cause was a
# field assigned only inside the --github-job-log branch and printed on every basis, and the reason
# it reached a run is that no fixture ever executed this script.
#
# So this fixture EXECUTES it, on every branch it has, under the same `set -u` it runs with in the
# workflow, and requires that no branch can die of an unbound name. Loki and the GitHub API are
# shimmed by a `curl` on PATH: the thing under test is the script's own variable handling, not the
# network.
#
# usage: tools/test-log-proof-setu.sh   (exit 0 = no branch dies of an unbound name, and it bites)
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
bad=0
ok()  { echo "  ok   : $1"; }
miss(){ echo "  MISS : $1"; bad=1; }

mkdir -p "$T/bin" "$T/work"
cat > "$T/bin/curl" <<'CURL'
#!/usr/bin/env bash
# canned Loki and GitHub responses; prints the http code the way -w '%{http_code}' would
out=""; url=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) out="$2"; shift 2 ;;
    -w|--data-urlencode|--data-binary|-u|-H|--connect-timeout|--max-time|-X) shift 2 ;;
    -*) shift ;;
    *) url="$1"; shift ;;
  esac
done
case "$url" in
  *query_range*)
    if [ "${CANNED_QUERY_FAIL:-0}" = "1" ]; then printf '500'; exit 0; fi
    [ -n "$out" ] && cat "$CANNED_QUERY" > "$out"
    printf '200' ;;
  *push*) printf '204' ;;
  *) printf '200' ;;
esac
CURL
chmod +x "$T/bin/curl"

cat > "$T/work/query.json" <<'Q'
{"data":{"result":[{"values":[
["1700000000000000000","HEARTBEAT source=github-runner run=test-run age_s=1 seq=1 off=0 mono=1000000 writer=producer"],
["1700000000000000001","LOG source=github-runner run=test-run step=s seq=2 off=0 mono=1000000 writer=producer text=hello"],
["1700000000000000002","LOG source=github-runner run=test-run step=s seq=3 off=0 mono=1000000 writer=producer text=world"]
]}]}}
Q
printf 'hello\nworld\n' > "$T/work/local.txt"
cat > "$T/work/joblog.txt" <<'J'
2026-12-23T02:39:00.0000000Z ##[group]Run the thing
2026-12-23T02:39:00.1000000Z hello
2026-12-23T02:39:00.2000000Z world
2026-12-23T02:39:00.3000000Z ##[endgroup]
J

BRANCH_RC=0
run_branch() { # <script> <args...> ; prints the output, sets BRANCH_RC
  local script="$1"; shift
  local out
  out=$(PATH="$T/bin:$PATH" CANNED_QUERY="$T/work/query.json" \
        LOKI_PUSH_URL="http://shim.invalid/loki/api/v1/push" LOKI_USER_ID=u LOKI_WRITE_TOKEN=w \
        LOKI_READ_TOKEN=r JOB_LABEL=fixture AUDIT_CONTROL=none GITHUB_JOB_LOG="${JOBLOG_FOR_RUN:-}" \
        bash "$script" "$@" 2>&1)
  BRANCH_RC=$?
  # the function runs in a command substitution, so its exit code cannot reach the caller through a
  # variable - it goes through a file, or the usage branch's 2 reads as 0 and the fixture lies
  printf '%s' "$BRANCH_RC" > "$T/rc"
  printf '%s' "$out"
}

no_unbound() { # <label> <output>
  if printf '%s' "$2" | grep -q 'unbound variable'; then
    miss "$1 died of an unbound name: $(printf '%s' "$2" | grep -m1 'unbound variable' | sed 's/^.*line /line /' | cut -c1-90)"
    return 1
  fi
  ok "$1 ran without an unbound name"
  return 0
}

SCRIPT="$HERE/log-proof.sh"

# 1. the usage branch
out=$(run_branch "$SCRIPT"); no_unbound "branch usage-error" "$out" || bad=1
BRANCH_RC=$(cat "$T/rc")
[ "$BRANCH_RC" -eq 2 ] && ok "branch usage-error exits 2 by name" || { miss "branch usage-error exited $BRANCH_RC, expected 2"; bad=1; }

# 2. the local log is missing
out=$(run_branch "$SCRIPT" github-runner test-run "$T/work/nope.txt" local-capture); no_unbound "branch local-missing" "$out" || bad=1

# 3. the query fails
out=$(CANNED_QUERY_FAIL=1 run_branch "$SCRIPT" github-runner test-run "$T/work/local.txt" local-capture); no_unbound "branch query-failed" "$out" || bad=1
if printf '%s' "$out" | grep -q 'reason=query-failed'; then ok "branch query-failed names its reason"; else miss "branch query-failed printed no reason=query-failed line"; bad=1; fi

# 4. the local-capture basis: THE BRANCH THAT DIED. It must print a proof line, and the whole-log
#    fields must read n/a rather than being absent or zero.
out=$(run_branch "$SCRIPT" github-runner test-run "$T/work/local.txt" local-capture); no_unbound "branch local-capture" "$out" || bad=1
if printf '%s' "$out" | grep -q '^RUNNER LOG PROOF '; then ok "branch local-capture prints a proof line"; else miss "branch local-capture printed no proof line: $(printf '%s' "$out" | head -2 | tr '\n' ' ')"; bad=1; fi
if printf '%s' "$out" | grep -q 'whole_log_unaccounted=n/a'; then ok "and says n/a for the field it cannot compute, rather than 0"; else miss "the whole-log field is not n/a on a basis that cannot compute it"; bad=1; fi

# 5. the github-job-log basis
JOBLOG_FOR_RUN="$T/work/joblog.txt" out=$(run_branch "$SCRIPT" github-runner test-run --github-job-log github-job-log); no_unbound "branch github-job-log" "$out" || bad=1
if printf '%s' "$out" | grep -q '^RUNNER LOG PROOF '; then ok "branch github-job-log prints a proof line"; else miss "branch github-job-log printed no proof line"; bad=1; fi

# 6. the github-job-log basis with the job log absent
JOBLOG_FOR_RUN="$T/work/no-joblog.txt" out=$(run_branch "$SCRIPT" github-runner test-run --github-job-log github-job-log); no_unbound "branch job-log-missing" "$out" || bad=1
if printf '%s' "$out" | grep -q 'reason=job-log-missing'; then ok "branch job-log-missing names its reason"; else miss "branch job-log-missing printed no reason=job-log-missing line"; bad=1; fi

# --- the mutation: the fix removed, and the fixture must catch it -------------------------------
mkdir -p "$T/mut"
sed '/^whole_log_unaccounted=n\/a; log_lines_mismatch=n\/a$/d' "$SCRIPT" > "$T/mut/log-proof.sh"
for f in "$HERE"/*.sh; do [ "$(basename "$f")" = "log-proof.sh" ] || cp "$f" "$T/mut/"; done
out=$(run_branch "$T/mut/log-proof.sh" github-runner test-run "$T/work/local.txt" local-capture)
if printf '%s' "$out" | grep -q 'whole_log_unaccounted: unbound variable'; then
  ok "mutation (the initialisation removed) reproduces the original death by name: $(printf '%s' "$out" | grep -m1 'unbound variable' | sed 's/^.*line /line /' | cut -c1-80)"
else
  miss "mutation stayed alive - this fixture would not have caught the defect that reached run 51229893527"
fi

if [ "$bad" -ne 0 ]; then echo "LOG-PROOF SET-U TEST: a branch dies of an unbound name"; exit 1; fi
echo "LOG-PROOF SET-U TEST: every branch runs under set -u without an unbound name, and the mutation reds"
