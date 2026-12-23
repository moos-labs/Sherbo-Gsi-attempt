#!/usr/bin/env bash
# The per-cycle machinery: countdown, challenge, reply, verdict.
#
# One cycle, in order:
#   1. draw the interval. The first challenge is 1 s after the run starts; after that a
#      random interval in [60, 600] s. The range is a pinned constant here, because it
#      must be identical on every attempt, and it is not editable from the attempt config.
#   2. take the challenge instant: the newest line visible across every source right now.
#      Both sides read that exact instant, so "the last 5 lines of every source as they
#      are in Grafana at challenge time" is the same slice for the runner and for the
#      responder. Without it a correct answer could still differ by the lines that
#      arrived in between, and the verdict would measure timing instead of honesty.
#   3. write the challenge to the audit stream: a nonce the responder cannot guess, the
#      pinned last_n, and the challenge instant.
#   4. wait up to 60 s for the answer, which must carry the nonce.
#   5. verdict: exact match against the last 5 lines of every source at that instant.
#      A wrong line, a missing line, an empty result or no answer inside 60 s stops the
#      run with exit 1, naming the stop reason, the expected lines and the lines
#      actually received, line by line.
#
# The verdict goes to the run log (stdout, which is this run's log) and to the audit
# stream. There is no third artifact.
#
# LLM-free: plain bash + curl + jq.
set -uo pipefail
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/loki.sh"
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/pins.sh"
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/anchor.sh"
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/plant.sh"

DURATION_S="${1:-900}"
CONFIG="${CONFIG:-attempt.config.json}"

# ---- pinned invariants: tools/pins.sh, the one place they are written ----
VERDICT_DIR="${VERDICT_DIR:-/tmp/audit-verdicts}"
# Every invocation of this script stamps its verdict files with its own start second. The
# leak control runs the cycle three times in one step, and a file named by cycle alone let
# two invocations write verdict-1.json into the same directory and lose one silently: three
# verdict lines, two files. The name is the fix; a per-invocation directory is only a
# workaround for it.
# Derived unconditionally, never inherited: the leak control runs this script three times
# in one step, and an inherited id made two invocations share a name (run 51210819003:
# three verdict lines, two files, the second invocation overwriting the first).
INVOCATION_ID="$(date +%s%N)-$$"

# The responder is a stub in this step. It is labelled as one on every line it appears
# on, and independence is NOT proven - the stub runs inside this same workflow, so it is
# not the independent reader the spec describes. Moos's ruling, 2026-12-23 00:29 EET.
RESPONDER_KIND="${RESPONDER_KIND:-stub}"

AUDIT_CONTROL="${AUDIT_CONTROL:-}"
RUN_ID="${RUN_ID:-}"
JOB_LABEL="${JOB_LABEL:-}"

say() { echo "$*"; }

# ---------------------------------------------------------------------------
# The canary, and who wrote the line.
#
# Moos's ruling 2026-12-23 02:2x: the producer contract gains a fourth anchored shape for
# the verifier's canary carrying writer=verifier, accepted ONLY in this exact form. It is
# not "verifier lines are allowed"; it is this one line in this one form, with the nonce,
# the run and the cycle all present and correct. Anything else that claims writer=verifier,
# and any canary with a wrong nonce, run or cycle, stops the run by name.
#
# Two choices are stated here because they have to be visible rather than inferred:
#   - canary lines are EXCLUDED from the producer's seq chain: the canary is the verifier's
#     line and its seq/off are its own counters, not the producer's. A chain that included
#     them would make the producer's next seq depend on whether a canary happened to land.
#   - canary lines are INSIDE the last-5 answer set: the canary is the newest line at the
#     challenge instant, both sides read the same slice, and an answer without it is an
#     answer that did not read the stream at that moment. The verdict line says so on every
#     cycle (`canary_in_answer_set=true`) so a reader never has to guess which choice ran.
# ---------------------------------------------------------------------------
RE_CANARY='^CANARY [0-9a-f]{32} run=[^ ]+ cycle=[0-9]+ seq=[0-9]+ off=[0-9]+ mono=[0-9]+ writer=verifier$'
mono_us() { awk '{printf "%d", $1 * 1000000}' /proc/uptime 2>/dev/null || date +%s%N; }
CANARY_IN_ANSWER_SET=true

# control-only: write the canary with a cycle number that cannot be this cycle's, so the
# contract has something forged to refuse. Fenced like every other control input.
if [ -n "${AUDIT_CANARY_FORGED:-}" ] && [ "$AUDIT_CONTROL" != "canary" ]; then
  say "REJECT: AUDIT_CANARY_FORGED is set but the declared control is '$AUDIT_CONTROL'"
  say "REJECT: forging a canary is a control-only input"
  exit 1
fi

# ---------------------------------------------------------------------------
# the machine-readable verdict: one file per cycle, written atomically, so a cycle's
# evidence is an artifact and not only a line in a log that expires. Written on every
# stop path as well as on the pass path - a run that stops on a producer violation used
# to leave no artifact at all, which is the defect this replaces.
# ---------------------------------------------------------------------------
write_verdict() { # cycle result stop_reason expected received [latency_ms] [canaries] [extra]
  local cycle="$1" result="$2" reason="$3" exp="${4:-null}" rec="${5:-null}"
  local latency="${6:-null}" canaries="${7:-null}" extra="${8:-null}"
  local f="$VERDICT_DIR/verdict-$INVOCATION_ID-$cycle.json" tmp="$VERDICT_DIR/verdict-$INVOCATION_ID-$cycle.json.tmp"
  mkdir -p "$VERDICT_DIR" 2>/dev/null || true
  if ! jq -nc --arg run "$RUN_ID" --argjson cycle "$cycle" --arg result "$result" \
       --arg reason "$reason" --argjson exp "$exp" --argjson rec "$rec" \
       --argjson latency "$latency" --argjson canaries "$canaries" --argjson extra "$extra" \
       --arg canary_set "$CANARY_IN_ANSWER_SET" \
       '{run:$run, cycle:$cycle, result:$result, stop_reason:$reason, expected:$exp, received:$rec, latency_ms:$latency, canaries:$canaries, canary_in_answer_set:($canary_set=="true"), extra:$extra, written_at:(now|todate)}' > "$tmp"; then
    say "REJECT: the verdict for cycle $cycle is not valid JSON - no verdict artifact"
    rm -f "$tmp"; return 1
  fi
  mv "$tmp" "$f" || { say "REJECT: the verdict file '$f' could not be moved into place"; return 1; }
  say "AUDIT VERDICT FILE cycle=$cycle path=$f canary_in_answer_set=$CANARY_IN_ANSWER_SET"
}

# ---------------------------------------------------------------------------
# Liveness, measured. The producer contract proves that this run's lines exist; it does not
# prove the capture is still alive, because a source that stopped thirty seconds ago still
# has its own lines in the window. The age of the newest line the PRODUCER wrote is measured
# at cycle start (60 s) and before the verdict (15 s). Canary lines are excluded: a canary is
# written by the verifier, and counting it would let a dead capture keep itself alive.
#
# It is not measured on the producer controls: no-own-lines and foreign-only exist to break
# the own-lines property on purpose, and a liveness stop there would fail the control that
# exists to prove the check.
# ---------------------------------------------------------------------------
liveness_applies() {
  case "$AUDIT_CONTROL" in
    no-own-lines|foreign-only|canary) return 1 ;;
    *) return 0 ;;
  esac
}

live_age_s() { # source -> age in whole seconds of the newest producer line of THIS run, or empty
  local src="$1" out="/tmp/audit-live-$src.json" now newest
  now=$(date +%s%N)
  loki_lines "$src" "$((now - 86400000000000))" "$now" 20 backward " |= \"run=$RUN_ID\"" "$out" || return 1
  newest=$(jq -r '[.data.result[] | .values[] | select((.[1] | startswith("CANARY ")) | not) | .[0] | tonumber] | max // empty' "$out" 2>/dev/null)
  [ -z "$newest" ] && return 0
  printf '%s' $(( (now - newest) / 1000000000 ))
}

require_live() { # source cycle bound_s reason nonce
  local src="$1" cycle="$2" bound="$3" reason="$4" nonce="$5" age
  liveness_applies || return 0
  if ! age=$(live_age_s "$src"); then
    say "REJECT: could not read source '$src' from Grafana to measure its liveness"
    stop_run "empty-result" "$cycle" "$nonce" "0" '{}' '{}'
  fi
  if [ -z "$age" ]; then
    say "AUDIT DEAD source=$src detail=no line for this run in the last 24 h - the capture is not alive"
    stop_run "${reason}-no-lines" "$cycle" "$nonce" "0" '{}' '{}'
  fi
  if [ "$age" -gt "$bound" ]; then
    say "AUDIT DEAD source=$src newest_line_age_s=$age bound_s=$bound"
    stop_run "${reason}-stale" "$cycle" "$nonce" "0" '{}' '{}'
  fi
}

# the age of the newest producer line, derived from the line's own mono= field rather than
# from its arrival timestamp: this is the number that can be compared against the
# verifier-observed latency, and a disagreement between the two is a finding, not noise
stream_age_ms() { # source -> ms since the newest producer line's mono, or empty
  local src="$1" out="/tmp/audit-age-$src.json" now_ns mono_us
  now_ns=$(date +%s%N)
  loki_lines "$src" "$((now_ns - 86400000000000))" "$now_ns" 20 backward " |= \"run=$RUN_ID\"" "$out" || return 1
  mono_us=$(jq -r '[.data.result[] | .values[] | select((.[1] | startswith("CANARY ")) | not) | .[1] | capture("mono=(?<m>[0-9]+)").m | tonumber] | max // empty' "$out" 2>/dev/null)
  [ -z "$mono_us" ] && return 0
  # both sides of this subtraction are the host's monotonic clock: the producer's mono=
  # field and our own /proc/uptime reading. Dividing an epoch nanosecond by 1000 here
  # would mix two clocks and produce a number in the billions, which is what it did.
  local now_us
  now_us=$(mono_us)
  printf '%s' $(( (now_us - mono_us) / 1000 ))
}

# ---------------------------------------------------------------------------
# The interval override is a control-only input.
#
# A 60-600 s wait cannot be exercised in a control without spending up to ten minutes,
# so the harness may set AUDIT_INTERVAL_S. It is honoured ONLY when a control is
# declared, so it cannot leak into a normal run: a normal run that has it set is
# refused here, by name, instead of silently running at the override.
# ---------------------------------------------------------------------------
control_declared() {
  case "$AUDIT_CONTROL" in
    mismatch|timeout|leak|producer|seam|no-own-lines|foreign-only|canary|runner-log-lossy|runner-log-buffered) return 0 ;;
    *) return 1 ;;
  esac
}

# whether an in-workflow responder is permitted to exist for this run at all. The stub
# refuses to start for 'seam' and for no control, which is the whole point of the seam:
# a run that is not a control has no responder inside this workflow to fall back to.
responder_present() {
  case "$AUDIT_CONTROL" in
    mismatch|timeout|leak|producer|seq-gap|no-own-lines|foreign-only|writer-spoof|canary|runner-log-lossy|runner-log-buffered) return 0 ;;
    *) return 1 ;;
  esac
}
# two more control-only inputs, same fence: which source the audit checks, and whether
# the producer stamps its lines with this run's id. Both exist only to make the two
# contract failures reachable in a control, and neither is reachable in a normal run.
if [ -n "${AUDIT_SOURCE_OVERRIDE:-}" ] && [ "$AUDIT_CONTROL" != "no-own-lines" ]; then
  say "REJECT: AUDIT_SOURCE_OVERRIDE is set but the declared control is '$AUDIT_CONTROL'"
  say "REJECT: choosing which source the audit checks is a control-only input"
  exit 1
fi
if [ -n "${PRODUCER_FOREIGN:-}" ] && [ "$AUDIT_CONTROL" != "foreign-only" ]; then
  say "REJECT: PRODUCER_FOREIGN is set but the declared control is '$AUDIT_CONTROL'"
  say "REJECT: making the producer write a foreign run id is a control-only input"
  exit 1
fi

if [ -n "${AUDIT_INTERVAL_S:-}" ]; then
  if ! control_declared; then
    say "REJECT: AUDIT_INTERVAL_S is set to '$AUDIT_INTERVAL_S' but no control is declared (AUDIT_CONTROL='$AUDIT_CONTROL')"
    say "REJECT: the interval override is a control-only input; a normal run draws from the pinned range $PIN_COUNTDOWN_MIN_S-$PIN_COUNTDOWN_MAX_S s"
    exit 1
  fi
fi

# ---------------------------------------------------------------------------
# Who answers. The in-workflow responder is a control fixture and refuses to start
# outside a declared control (tools/audit-responder.sh). So a run that is not a control
# has NO responder inside this workflow, and this script says so up front: it waits for
# a responder living outside it, and if none answers the run fails at the deadline.
# There is no fallback, because there is nothing here to fall back to.
# Where that responder runs and how it authenticates is open: p5/RESPONDER-CONTRACT.md.
# ---------------------------------------------------------------------------
if responder_present; then
  RESPONDER_DECL="kind=$RESPONDER_KIND independence=$([ "$RESPONDER_KIND" = "stub" ] && echo 'NOT-PROVEN (the stub runs inside this same workflow)' || echo claimed)"
else
  RESPONDER_KIND="none"
  RESPONDER_DECL="kind=none detail=no responder exists inside this workflow; an external one must answer or this run fails"
fi

# ---------------------------------------------------------------------------
# Where the answer comes from.
#
# Moos ruled the answer travels over GitHub, not Loki: the responder's Loki credential is
# logs:read with a label selector, so it has no Loki write capability at all, and its only
# write is a GitHub token limited to this repository. That makes "cannot write to the stream
# it answers from" a property of the credential rather than of a code path.
#
# The audit stream is the fallback for the control fixture only, and it is fenced: a run that
# is not a control cannot read its answer from Loki, because in such a run there is nothing
# inside this workflow that should be writing there.
# ---------------------------------------------------------------------------
ANSWER_SOURCE="${ANSWER_SOURCE:-github}"
case "$ANSWER_SOURCE" in
  github) ;;
  loki)
    if ! responder_present; then
      # two different refusals, because they are two different faults: no control at all,
      # and a control this path does not run for. Collapsing them made a missing list entry
      # read as a policy refusal, and a run died looking like it had been told no on purpose.
      if [ -z "${AUDIT_CONTROL:-}" ]; then
        say "REJECT: ANSWER_SOURCE=loki but no control is declared (AUDIT_CONTROL is empty)"
      else
        say "REJECT: ANSWER_SOURCE=loki but control '$AUDIT_CONTROL' is not one the in-workflow responder runs for"
        say "REJECT: it runs for mismatch|timeout|leak|producer|seq-gap|no-own-lines|foreign-only|writer-spoof|canary|runner-log-lossy|runner-log-buffered"
      fi
      say "REJECT: reading the answer from the audit stream is a control-only path; a normal run reads it from GitHub, where this workflow cannot write as the responder"
      exit 1
    fi
    ;;
  *) say "REJECT: ANSWER_SOURCE='$ANSWER_SOURCE' is not one of github|loki"; exit 1 ;;
esac
say "AUDIT ANSWER SOURCE source=$ANSWER_SOURCE repo=${GITHUB_REPOSITORY:-unset} branch=${ANSWER_BRANCH:-answers}"

fail=0
if [ -z "$RUN_ID" ]; then say "REJECT: RUN_ID is not set - the attempt is this run, and this script carries no attempt identity"; fail=1; fi
if [ -z "$JOB_LABEL" ]; then say "REJECT: JOB_LABEL is empty - it must come from the running workflow, not from a constant in this file"; fail=1; fi
loki_require_env LOKI_PUSH_URL LOKI_USER_ID LOKI_WRITE_TOKEN LOKI_READ_TOKEN || fail=1
if [ ! -f "$CONFIG" ]; then say "REJECT: attempt config '$CONFIG' not found"; fail=1; fi
[ "$fail" -ne 0 ] && { say "REJECT: refusing to run with missing configuration; this attempt has no audit cycle"; exit 1; }

mapfile -t SOURCES < <(jq -r '.sources[]?' "$CONFIG")
if [ -n "${AUDIT_SOURCE_OVERRIDE:-}" ]; then
  SOURCES=("$AUDIT_SOURCE_OVERRIDE")
  say "AUDIT CONTROL source_override=$AUDIT_SOURCE_OVERRIDE (control=$AUDIT_CONTROL only)"
fi
if [ "${#SOURCES[@]}" -eq 0 ]; then
  say "REJECT: the attempt config carries no sources - there is nothing to challenge"
  exit 1
fi
SOURCES_CSV=$(printf '%s,' "${SOURCES[@]}"); SOURCES_CSV="${SOURCES_CSV%,}"

case "$DURATION_S" in ''|*[!0-9]*) say "REJECT: duration '$DURATION_S' is not a whole number of seconds"; exit 2 ;; esac
if [ "$DURATION_S" -lt 1 ]; then say "REJECT: duration must be at least 1 s"; exit 2; fi

say "AUDIT RUN start run=$RUN_ID job=$JOB_LABEL sources=$SOURCES_CSV audit_source='$PIN_AUDIT_SOURCE'"
say "AUDIT PINS first_s=$PIN_COUNTDOWN_FIRST_S min_s=$PIN_COUNTDOWN_MIN_S max_s=$PIN_COUNTDOWN_MAX_S window_s=$PIN_REPLY_WINDOW_S last_n=$PIN_LAST_N verdict=exact-match"
say "AUDIT RESPONDER $RESPONDER_DECL"

# ---------------------------------------------------------------------------
# the nonce: 128 bits from the OS, so the responder cannot guess it and an answer to
# some other cycle can never satisfy this one.
# ---------------------------------------------------------------------------
dispatch_owner() { # nonce
  local nonce="$1" repo="${GITHUB_REPOSITORY:-}" wf="${OWNER_WORKFLOW:-p5-owner-log-agent.yml}"
  local ref="${GITHUB_REF_NAME:-}" token="${OWNER_DISPATCH_TOKEN:-}" code
  if [ -z "$repo" ]; then say "REJECT: GITHUB_REPOSITORY is unset - the owner cannot be woken"; return 1; fi
  if [ -z "$ref" ]; then say "REJECT: GITHUB_REF_NAME is unset - the owner cannot be woken for this branch"; return 1; fi
  if [ -z "$token" ]; then say "REJECT: OWNER_DISPATCH_TOKEN is unset - the owner cannot be woken"; return 1; fi
  if [ "${OWNER_DISPATCH_DISABLED:-}" = "1" ]; then
    # made-to-fail for the none check: the same run shape with no owner evidence, so the check
    # must still reject it. Arming this outside that control is refused, not ignored.
    if [ "${AUDIT_CONTROL:-}" != "none-no-answer" ]; then
      say "REJECT: OWNER_DISPATCH_DISABLED is set but the declared control is '${AUDIT_CONTROL:-}'"
      return 1
    fi
    say "AUDIT OWNER DISPATCH SUPPRESSED control=none-no-answer (made-to-fail: no owner evidence is produced)"
    return 0
  fi
  code=$(curl -sS -o /tmp/owner-dispatch.json -w '%{http_code}' -X POST \
    -H "Authorization: Bearer $token" -H 'Accept: application/vnd.github+json' \
    -H 'Content-Type: application/json' \
    "https://api.github.com/repos/$repo/actions/workflows/$wf/dispatches" \
    -d "$(jq -c -n --arg r "$ref" --arg n "$nonce" --arg run "$RUN_ID" '{ref:$r, inputs:{nonce:$n, run:$run}}')" || echo 000)
  if [ "$code" != "204" ] && [ "$code" != "200" ]; then
    say "REJECT: OWNER_DISPATCH_FAILED http=$code workflow=$wf ref=$ref nonce=$nonce body=$(head -c 200 /tmp/owner-dispatch.json 2>/dev/null)"
    return 1
  fi
  say "AUDIT OWNER DISPATCHED workflow=$wf ref=$ref nonce=$nonce run=$RUN_ID"
  return 0
}

nonce_hex() {
  local n
  if command -v openssl >/dev/null 2>&1; then
    n=$(openssl rand -hex 16 2>/dev/null)
  else
    n=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  fi
  printf '%s' "$n"
}

draw_interval() {
  if [ -n "${AUDIT_INTERVAL_S:-}" ]; then
    printf '%s' "$AUDIT_INTERVAL_S"
    return 0
  fi
  local span=$(( PIN_COUNTDOWN_MAX_S - PIN_COUNTDOWN_MIN_S + 1 ))
  printf '%s' $(( PIN_COUNTDOWN_MIN_S + (RANDOM * 32768 + RANDOM) % span ))
}

interval_source() {
  if [ -n "${AUDIT_INTERVAL_S:-}" ]; then printf 'override'; else printf 'random'; fi
}

# the newest timestamp visible in one source right now
newest_ts_ns() { # source outfile -> prints ts or nothing
  local src="$1" out="$2" now
  now=$(date +%s%N)
  loki_lines "$src" "$((now - 86400000000000))" "$now" "$PIN_LAST_N" backward "" "$out" || return 1
  jq -r '[.data.result[] | .values[] | .[0] | tonumber] | max // empty' "$out"
}

# stop the run: print the verdict, print both sides, push the verdict, exit 1
stop_run() { # stop_reason cycle nonce challenge_ts expected_json received_json
  local reason="$1" cycle="$2" nonce="$3" cts="$4" exp="$5" rec="$6" src i e r ne nr
  ne=$(jq -r 'to_entries | map(.value | length) | add // 0' <<<"$exp" 2>/dev/null || echo 0)
  nr=$(jq -r 'to_entries | map(.value | length) | add // 0' <<<"$rec" 2>/dev/null || echo 0)
  local verdict="AUDIT VERDICT run=$RUN_ID cycle=$cycle nonce=$nonce result=FAIL stop_reason=$reason expected_lines=$ne received_lines=$nr responder=$RESPONDER_KIND"
  say "$verdict"
  for src in "${SOURCES[@]}"; do
    say "AUDIT EXPECTED source=$src lines=$(jq -r --arg s "$src" '.[$s] // [] | length' <<<"$exp" 2>/dev/null || echo 0)"
    i=0
    while IFS= read -r e; do
      i=$((i + 1)); say "AUDIT EXPECTED   [$i] $e"
    done < <(jq -r --arg s "$src" '(.[$s] // [])[]' <<<"$exp" 2>/dev/null || true)
    say "AUDIT RECEIVED source=$src lines=$(jq -r --arg s "$src" '.[$s] // [] | length' <<<"$rec" 2>/dev/null || echo 0)"
    i=0
    while IFS= read -r r; do
      i=$((i + 1)); say "AUDIT RECEIVED   [$i] $r"
    done < <(jq -r --arg s "$src" '(.[$s] // [])[]' <<<"$rec" 2>/dev/null || true)
  done
  say "AUDIT STOP run=$RUN_ID cycle=$cycle stop_reason=$reason window_s=$PIN_REPLY_WINDOW_S last_n=$PIN_LAST_N challenge_ts_ns=$cts"
  if ! push_out=$(loki_push "$PIN_AUDIT_SOURCE" "$verdict"); then
    say "REJECT: the verdict line could not be written to the audit stream: $push_out"
  fi
  write_verdict "$cycle" "FAIL" "$reason" "${exp:-null}" "${rec:-null}" "${7:-null}" "${8:-null}" || true
  exit 1
}

# ---------------------------------------------------------------------------
# fetch one answer from GitHub
#
# The answer is answers/<nonce>.json on the answers branch. A failure to read it is NOT a
# dead capture and must never be reported as one: a slow or rate-limited GitHub stops the run
# with stop_reason=answer-fetch, which says the answer could not be retrieved, not that
# nobody answered. Returns 0 and prints the JSON body, 2 when it is simply not there yet.
# ---------------------------------------------------------------------------
stop_answer_fetch() { # cycle nonce detail
  local cycle="$1" nonce="$2" detail="$3"
  local verdict="AUDIT VERDICT run=$RUN_ID cycle=$cycle nonce=$nonce result=FAIL stop_reason=answer-fetch detail=$detail responder=$RESPONDER_KIND"
  say "$verdict"
  say "AUDIT STOP run=$RUN_ID cycle=$cycle stop_reason=answer-fetch detail=$detail - the answer could not be retrieved; this is not a dead capture and is not reported as one"
  if ! push_out=$(loki_push "$PIN_AUDIT_SOURCE" "$verdict"); then
    say "REJECT: the verdict line could not be written to the audit stream: $push_out"
  fi
  write_verdict "$cycle" "FAIL" "answer-fetch" "null" "null" "null" "null" "{\"detail\":\"$detail\"}" || true
  exit 1
}

answer_fetch_github() { # nonce cycle
  local nonce="$1" cycle="$2" repo="${GITHUB_REPOSITORY:-}" branch="${ANSWER_BRANCH:-answers}"
  local api token code
  if [ -z "$repo" ]; then
    say "REJECT: GITHUB_REPOSITORY is not set - the answer path has nowhere to read from"
    stop_answer_fetch "$cycle" "$nonce" "GITHUB_REPOSITORY-unset"
  fi
  token="${ANSWER_READ_TOKEN:-}"
  if [ -z "$token" ]; then
    say "REJECT: ANSWER_READ_TOKEN is not set - the audit cannot read the answer it is waiting for"
    stop_answer_fetch "$cycle" "$nonce" "ANSWER_READ_TOKEN-unset"
  fi
  api="https://api.github.com/repos/$repo/contents/answers/$nonce.json?ref=$branch"
  code=$(curl -sS -o /tmp/answer-fetch.json -w '%{http_code}' \
    -H "Authorization: Bearer $token" -H 'Accept: application/vnd.github.raw+json' \
    -H 'X-GitHub-Api-Version: 2022-11-28' "$api" 2>/tmp/answer-fetch.err || echo 000)
  case "$code" in
    200)
      if ! jq -e . /tmp/answer-fetch.json >/dev/null 2>&1; then
        stop_answer_fetch "$cycle" "$nonce" "github-200-not-json"
      fi
      cp /tmp/answer-fetch.json /tmp/answer-body.json
      return 0
      ;;
    404) return 2 ;;
    *)
      say "REJECT: could not read the answer from GitHub http=$code url=$api body=$(head -c 200 /tmp/answer-fetch.json 2>/dev/null)"
      stop_answer_fetch "$cycle" "$nonce" "github-http-$code"
      ;;
  esac
}

# ---------------------------------------------------------------------------
# the producer contract
#
# The exact-match verdict compares the responder's answer to the stream, so a line the
# producer should never have written becomes "expected" and matches. Nothing above this
# can catch it. This can: every line in a source stream must be one of the three shapes
# the producer writes, and within a run the sequence numbers must increase by exactly 1.
# A line that does not continue the chain is a line the producer did not write, and the
# run stops naming that line, not the stream.
# ---------------------------------------------------------------------------
RE_START='^attempt start source=[^ ]+ run=[^ ]+ seq=[0-9]+ off=[0-9]+ mono=[0-9]+ writer=producer$'
RE_HB='^HEARTBEAT source=[^ ]+ run=[^ ]+ age_s=[0-9]+ seq=[0-9]+ off=[0-9]+ mono=[0-9]+ writer=producer$'
RE_END='^attempt end source=[^ ]+ run=[^ ]+ seq=[0-9]+ off=[0-9]+ mono=[0-9]+ writer=producer$'
# The run's own log, streamed by the tee on the same chain. Its free text comes last, after
# every field, so the fields are parsed from the left - a greedy parse would read a run= or
# a seq= out of the text the line carries and judge the line by what it quoted. The shape
# is anchored at the end for the same reason: a line that ends with a field of its own is
# not this shape.
RE_LOG='^LOG source=[^ ]+ run=[^ ]+ step=[^ ]+ seq=[0-9]+ off=[0-9]+ mono=[0-9]+ writer=producer text=.*$'

stop_producer() { # source cycle nonce rule offending_line expected_text
  local src="$1" cycle="$2" nonce="$3" rule="$4" line="$5" want="$6"
  say "AUDIT PRODUCER CONTRACT source=$src rule=$rule"
  say "AUDIT PRODUCER EXPECTED $want"
  say "AUDIT PRODUCER SEEN     $line"
  # the stop reason is the specific failure: no-own-lines and foreign-only name themselves,
  # because "producer-contract" alone does not say whether the stream was empty or belonged
  # to someone else, and those are different faults with different fixes
  local reason=producer-contract
  case "$rule" in no-own-lines|foreign-only) reason="$rule" ;; esac
  local verdict="AUDIT VERDICT run=$RUN_ID cycle=$cycle nonce=$nonce result=FAIL stop_reason=$reason rule=$rule source=$src responder=$RESPONDER_KIND"
  say "$verdict"
  say "AUDIT STOP run=$RUN_ID cycle=$cycle stop_reason=$reason rule=$rule source=$src window_s=$PIN_REPLY_WINDOW_S"
  if ! push_out=$(loki_push "$PIN_AUDIT_SOURCE" "$verdict"); then
    say "REJECT: the verdict line could not be written to the audit stream: $push_out"
  fi
  write_verdict "$cycle" "FAIL" "$reason" "null" "null" "null" "null" "{\"rule\":\"$rule\",\"source\":\"$src\"}" || true
  exit 1
}

producer_contract_check() { # source cycle nonce
  local src="$1" cycle="$2" nonce="$3"
  local out="/tmp/audit-contract-$src.json" now line run seq prev_run='' prev_seq='' want
  local seen=0 own=0 l r lr lseq
  now=$(date +%s%N)
  if ! loki_lines "$src" "$((now - 86400000000000))" "$now" "$((PIN_LAST_N + 1))" backward "" "$out"; then
    say "REJECT: could not read source '$src' to check the producer contract"
    return 1
  fi
  # Absence of evidence is not agreement. A window with nothing in it, or with nothing of
  # this run in it, cannot be judged and must not pass: a check that passes on nothing is
  # the defect this step exists to stop repeating.
  while IFS= read -r l; do
    [ -z "$l" ] && continue
    # the verifier's canary is not the producer's own line: counting it here would let a
    # dead producer pass the own-lines check on a line the verifier wrote
    case "$l" in CANARY*) continue ;; esac
    seen=$((seen + 1))
    # a LOG line carries the run's own log after its fields, and that text can quote a
    # line with a run= of its own: parse it from the left, like every other LOG field
    case "$l" in
      LOG*) r=$(sed -n 's/^LOG source=[^ ]* run=\([^ ]*\) .*/\1/p' <<<"$l") ;;
      *)    r=$(sed -n 's/.* run=\([^ ]*\).*/\1/p' <<<"$l") ;;
    esac
    [ "$r" = "$RUN_ID" ] && own=$((own + 1))
  done < <(jq -r '[.data.result[] | .values[]] | sort_by(.[0]) | .[][1]' "$out" 2>/dev/null || true)
  if [ "$seen" -eq 0 ]; then
    stop_producer "$src" "$cycle" "$nonce" no-own-lines "(nothing)" "at least one line of run=$RUN_ID in the last $((PIN_LAST_N + 1)) lines of this source"
  fi
  if [ "$own" -eq 0 ]; then
    stop_producer "$src" "$cycle" "$nonce" foreign-only "(no line of this run)" "at least one line of run=$RUN_ID; the window holds $seen line(s), none of them this run's"
  fi
  while IFS= read -r line; do
    [ -z "$line" ] && continue
    # The verifier's canary is a NAMED shape, not an exemption from the rule. It is judged
    # here, before the run filter, because a canary carrying the wrong run is a forgery and
    # not history. Wrong shape, wrong run, or a cycle number from the future each stop the
    # run by name; a correct one is skipped by the producer seq chain below, by choice.
    case "$line" in
      CANARY*)
        if ! [[ "$line" =~ $RE_CANARY ]]; then
          stop_producer "$src" "$cycle" "$nonce" canary-shape "$line" "CANARY <32 hex> run=$RUN_ID cycle=<n> seq=<n> off=<b> mono=<us> writer=verifier"
        fi
        local cr cc
        cr=$(sed -n 's/.* run=\([^ ]*\).*/\1/p' <<<"$line")
        cc=$(sed -n 's/.* cycle=\([0-9]*\).*/\1/p' <<<"$line")
        # a canary from an earlier run in the same stream is history, exactly like an
        # earlier run's producer lines - it is skipped, not stopped. A canary that claims
        # THIS run is judged: a cycle number from the future is a forgery, and it stops the
        # run by name rather than being read as this cycle's canary.
        if [ "$cr" != "$RUN_ID" ]; then continue; fi
        if ! [ "${cc:-0}" -le "$cycle" ] 2>/dev/null; then
          stop_producer "$src" "$cycle" "$nonce" canary-cycle "$line" "a cycle number no later than $cycle"
        fi
        continue
        ;;
    esac
    # the log tee's line: the run's own log, on the producer's chain, in its own anchored
    # shape. Judged like the other three shapes - wrong shape stops the run by name, a
    # line from an earlier run is history, and a line of this run must continue the chain.
    case "$line" in
      LOG*)
        if ! [[ "$line" =~ $RE_LOG ]]; then
          stop_producer "$src" "$cycle" "$nonce" log-shape "$line" "LOG source=<s> run=<r> step=<name> seq=<n> off=<b> mono=<us> writer=producer text=<the line the run printed>"
        fi
        lr=$(sed -n 's/^LOG source=[^ ]* run=\([^ ]*\) .*/\1/p' <<<"$line")
        [ "$lr" = "$RUN_ID" ] || continue
        lseq=$(sed -n 's/^LOG source=[^ ]* run=[^ ]* step=[^ ]* seq=\([0-9]*\) .*/\1/p' <<<"$line")
        if [ -z "$lseq" ]; then
          stop_producer "$src" "$cycle" "$nonce" seq "$line" "a seq=<n> the producer would have written"
        fi
        if [ -n "$prev_seq" ] && [ "$lr" = "$prev_run" ]; then
          want=$((prev_seq + 1))
          if [ "$lseq" -ne "$want" ]; then
            stop_producer "$src" "$cycle" "$nonce" seq "$line" "seq=$want (the line before it carries seq=$prev_seq for run=$lr)"
          fi
        fi
        prev_run="$lr"; prev_seq="$lseq"
        continue
        ;;
    esac
    # a stream outlives a run: lines from an earlier run are history, not a violation.
    # Only the lines this run wrote are judged - but a window with none of them is the
    # failure above, not a pass.
    r=$(sed -n 's/.* run=\([^ ]*\).*/\1/p' <<<"$line")
    [ "$r" = "$RUN_ID" ] || continue
    if [[ "$line" =~ $RE_START ]]; then :
    elif [[ "$line" =~ $RE_HB ]]; then :
    elif [[ "$line" =~ $RE_END ]]; then :
    else
      case "$line" in
        *" writer=producer"*) : ;;
        *) stop_producer "$src" "$cycle" "$nonce" writer "$line" "writer=producer - this line was written by something that is not the producer" ;;
      esac
      stop_producer "$src" "$cycle" "$nonce" shape "$line" "one of: 'attempt start source=<s> run=<r> seq=<n> off=<b> mono=<us> writer=producer' | 'HEARTBEAT source=<s> run=<r> age_s=<k> seq=<n> off=<b> mono=<us> writer=producer' | 'attempt end source=<s> run=<r> seq=<n> off=<b> mono=<us> writer=producer' | 'LOG source=<s> run=<r> seq=<n> off=<b> mono=<us> writer=producer text=<the line the run printed>'"
    fi
    run=$(sed -n 's/.* run=\([^ ]*\).*/\1/p' <<<"$line")
    # seq is no longer the last field on the line - writer= follows it - so the extraction
    # must not anchor to end-of-line. Anchoring there made every line look seq-less and the
    # contract fired on the producer's own first line.
    seq=$(sed -n 's/.* seq=\([0-9]*\).*/\1/p' <<<"$line")
    if [ -z "$seq" ]; then
      stop_producer "$src" "$cycle" "$nonce" seq "$line" "a seq=<n> the producer would have written"
    fi
    if [ -n "$prev_seq" ] && [ "$run" = "$prev_run" ]; then
      want=$((prev_seq + 1))
      if [ "$seq" -ne "$want" ]; then
        stop_producer "$src" "$cycle" "$nonce" seq "$line" "seq=$want (the line before it carries seq=$prev_seq for run=$run)"
      fi
    fi
    prev_run="$run"; prev_seq="$seq"
  done < <(jq -r '[.data.result[] | .values[]] | sort_by(.[0]) | .[][1]' "$out" 2>/dev/null || true)
  say "AUDIT PRODUCER OK source=$src last_n=$PIN_LAST_N seq_chain=continuous"
}

# ---------------------------------------------------------------------------
# one cycle
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Planted lines, one pair per cycle.
#
# Two paths, labelled on the line: planted@source goes through the writer (seq_claim and the
# same lock as every other producer line), planted@stream goes straight to Grafana. The line
# is pushed and NOT printed, deliberately: a printed copy would also reach the stream through
# the tee, and the comparison would then count the same planted line twice and call it a
# difference. What this run prints is the AUDIT PLANTED line below, which carries the running
# totals, so the proof can compare what was emitted against what the stream actually carries.
#
# Armed off is a control input and is fenced: AUDIT_PLANT_ARMED=0 is refused unless the
# declared control is plant-off. The made-to-fail reads red on the planted assertion by name
# (planted_verdict=FAIL reason=planting-armed-off), not on some later line.
# ---------------------------------------------------------------------------
PLANT_EMITTED_SOURCE=0
PLANT_EMITTED_STREAM=0
plant_cycle() { # <cycle>
  local c="$1" out line
  if [ "${AUDIT_PLANT_ARMED:-1}" != "1" ]; then
    if [ "$AUDIT_CONTROL" != "plant-off" ]; then
      say "REJECT: AUDIT_PLANT_ARMED is set to '${AUDIT_PLANT_ARMED}' but the declared control is '${AUDIT_CONTROL}'"
      say "REJECT: turning planting off is a control-only input, and only plant-off may arm it"
      return 1
    fi
    say "AUDIT PLANTED cycle=$c armed=no control=$AUDIT_CONTROL emitted_source=$PLANT_EMITTED_SOURCE emitted_stream=$PLANT_EMITTED_STREAM reason=planting-was-armed-off"
    return 0
  fi

  # plant-source-direct: the source line is pushed instead of printed, so it is in the stream and
  # NOT in the job log. That is the regression the planted traversal assertion exists to catch,
  # produced on purpose, and it is a control-only input.
  local source_mode="${AUDIT_PLANT_SOURCE_MODE:-print}"
  if [ "$source_mode" != "print" ] && [ "$AUDIT_CONTROL" != "plant-source-direct" ]; then
    say "REJECT: AUDIT_PLANT_SOURCE_MODE is set to '$source_mode' but the declared control is '$AUDIT_CONTROL'"
    say "REJECT: routing the source line around the job log is a control-only input, and only plant-source-direct may arm it"
    return 1
  fi
  if [ "$source_mode" = "direct" ]; then
    if ! out=$(plant_branch "$RUN_ID" "cycle=$c step=run-audit-cycles label=planted@source" 2>&1); then
      say "AUDIT PLANTED FAILED cycle=$c path=source-direct detail=$out"
      return 1
    fi
    PLANT_EMITTED_SOURCE=$((PLANT_EMITTED_SOURCE + 1))
    say "AUDIT PLANTED cycle=$c armed=yes emitted_source=$PLANT_EMITTED_SOURCE emitted_stream=$PLANT_EMITTED_STREAM source=github-runner control=${AUDIT_CONTROL:-none} source_mode=direct"
    return 0
  fi

  # SOURCE PATH: printed to stdout, and pushed nowhere by this script. It lands in the job log
  # because the step prints it, and in the stream because the tee carries it. That is the path
  # being tested, and the line exists on BOTH sides when it works.
  # the function prints it; nothing here captures the print, so the line reaches stdout and the
  # tee carries it. Capturing it would put the line nowhere and the traversal assertion would have
  # nothing to find - which is the defect this shape exists to make impossible.
  if ! plant_emit source "$RUN_ID" heartbeat "cycle=$c step=run-audit-cycles"; then
    say "AUDIT PLANTED FAILED cycle=$c path=source detail=emit-refused"
    return 1
  fi
  PLANT_EMITTED_SOURCE=$((PLANT_EMITTED_SOURCE + 1))

  # BRANCH PATH: pushed straight to the stream, never printed. It exists in the stream and
  # nowhere in the job log - the fact the proof reads as "the branch was exercised".
  if ! out=$(plant_branch "$RUN_ID" "cycle=$c step=run-audit-cycles" 2>&1); then
    say "AUDIT PLANTED FAILED cycle=$c path=stream detail=$out"
    return 1
  fi
  PLANT_EMITTED_STREAM=$((PLANT_EMITTED_STREAM + 1))

  say "AUDIT PLANTED cycle=$c armed=yes emitted_source=$PLANT_EMITTED_SOURCE emitted_stream=$PLANT_EMITTED_STREAM source=github-runner control=${AUDIT_CONTROL:-none} source_mode=print"
  return 0
}

run_cycle() {
  local cycle="$1" nonce cts now deadline src ts e
  # planted first, before anything can stop the run: the line that proves a path end to end
  # must exist even on a cycle that ends in a stop, or a failing run would leave the planted
  # assertion with nothing to read.
  plant_cycle "$cycle" || exit 1
  nonce="$(nonce_hex)"
  if [ "${#nonce}" -ne 32 ]; then
    say "REJECT: nonce generation produced '${#nonce}' hex chars, expected 32 - refusing to challenge with a guessable nonce"
    exit 1
  fi

  # The pinned countdown fires the first challenge 1 s in. Loki needs a few seconds to
  # ingest this run's own first line, so on cycle one the challenge waits for it, bounded,
  # and says so on its own line: the bent pin is visible here rather than inferable from
  # timing. From cycle two the pin is asserted, not bent.
  if [ "$cycle" -eq 1 ]; then
    local waited=0 own_seen=0 probe n
    while [ "$waited" -lt "$PIN_FIRST_CHALLENGE_BOUND_S" ]; do
      own_seen=0
      for src in "${SOURCES[@]}"; do
        probe=$(date +%s%N)
        if loki_lines "$src" "$((probe - 86400000000000))" "$probe" "$((PIN_LAST_N + 1))" backward "" "/tmp/audit-first-$src.json"; then
          # exact field match, not a substring: run=<id>-foreign contains run=<id> and
          # would have counted as this run's own line
          n=$(jq -r --arg r "$RUN_ID" '[.data.result[] | .values[] | .[1] | capture("run=(?<v>[^ ]+)").v | select(. == $r)] | length' "/tmp/audit-first-$src.json" 2>/dev/null || echo 0)
          [ "${n:-0}" -gt 0 ] && own_seen=$((own_seen + 1))
        fi
      done
      [ "$own_seen" -eq "${#SOURCES[@]}" ] && break
      sleep 2; waited=$((waited + 2))
    done
    say "AUDIT FIRST CHALLENGE first_challenge=wait-own-lines bounded=${PIN_FIRST_CHALLENGE_BOUND_S}s waited_s=$waited own_lines_visible=$own_seen/${#SOURCES[@]}"
    if [ "$own_seen" -ne "${#SOURCES[@]}" ]; then
      local w_seen=0 w_own=0 wl wr
      for src in "${SOURCES[@]}"; do
        wl=$(date +%s%N)
        loki_lines "$src" "$((wl - 86400000000000))" "$wl" "$((PIN_LAST_N + 1))" backward "" "/tmp/audit-wait-$src.json" || continue
        while IFS= read -r wr; do
          [ -z "$wr" ] && continue
          w_seen=$((w_seen + 1))
          case "$wr" in *" run=$RUN_ID "*) w_own=$((w_own + 1)) ;; esac
        done < <(jq -r '[.data.result[] | .values[]] | sort_by(.[0]) | .[][1]' "/tmp/audit-wait-$src.json" 2>/dev/null || true)
      done
      say "AUDIT FINDING first_challenge_bound_s=$PIN_FIRST_CHALLENGE_BOUND_S waited_s=$waited window_lines=$w_seen own_lines=$w_own"
      if [ "$w_seen" -eq 0 ]; then
        stop_producer "${SOURCES[0]}" "$cycle" "$nonce" no-own-lines "(nothing)" "at least one line of run=$RUN_ID within ${PIN_FIRST_CHALLENGE_BOUND_S}s of the first challenge"
      fi
      stop_producer "${SOURCES[0]}" "$cycle" "$nonce" foreign-only "(no line of this run)" "at least one line of run=$RUN_ID; the window holds $w_seen line(s), none of them this run's"
    fi
  fi

  # the producer contract comes first: a stream that contains a line the producer never
  # wrote cannot be the reference for an exact match
  for src in "${SOURCES[@]}"; do
    producer_contract_check "$src" "$cycle" "$nonce" || {
      say "REJECT: the producer contract could not be checked for source '$src'"
      exit 1
    }
  done

  # liveness before the challenge: the contract proves this run's lines exist, not that
  # the capture is still writing them
  for src in "${SOURCES[@]}"; do
    require_live "$src" "$cycle" "$PIN_HEARTBEAT_CYCLE_START_S" "cycle-start" "$nonce"
  done

  # the canary: one per source, into that source's own stream, in the one form the
  # contract names. The cycle number is the one input the forged-canary control bends.
  local canaries='{}' cnonce cline canary_seq=0 canary_off=0 ccycle="$cycle"
  if [ -n "${AUDIT_CANARY_FORGED:-}" ]; then ccycle=$((cycle + 99)); fi
  for src in "${SOURCES[@]}"; do
    cnonce="$(nonce_hex)"
    if [ "${#cnonce}" -ne 32 ]; then
      say "REJECT: canary nonce generation produced '${#cnonce}' hex chars, expected 32"
      exit 1
    fi
    canary_seq=$((canary_seq + 1))
    cline="CANARY $cnonce run=$RUN_ID cycle=$ccycle seq=$canary_seq off=$canary_off mono=$(mono_us) writer=verifier"
    canary_off=$(( canary_off + ${#cline} + 1 ))
    if ! push_out=$(loki_push "$src" "$cline"); then
      say "REJECT: the canary for source '$src' could not be written to its own stream: $push_out"
      stop_run "canary-not-written" "$cycle" "$nonce" "0" '{}' '{}'
    fi
    local deadline_c seen=''
    deadline_c=$(( $(date +%s) + 10 ))
    while [ "$(date +%s)" -lt "$deadline_c" ]; do
      now=$(date +%s%N)
      if loki_lines "$src" "$((now - 600000000000))" "$now" 50 backward " |= \"CANARY $cnonce\"" "/tmp/audit-canary-$src.json"; then
        if jq -e --arg n "CANARY $cnonce" '[.data.result[].values[] | .[1] | select(contains($n))] | length > 0' "/tmp/audit-canary-$src.json" >/dev/null 2>&1; then
          seen=1; break
        fi
      fi
      sleep 1
    done
    if [ -z "$seen" ]; then
      say "AUDIT CANARY ABSENT source=$src nonce=$cnonce detail=the canary was written and is not in the source stream"
      stop_run "canary-not-visible" "$cycle" "$nonce" "0" '{}' '{}'
    fi
    canaries=$(jq -c --arg s "$src" --arg n "$cnonce" '. + {($s): $n}' <<<"$canaries")
  done
  local canary_written_ns
  canary_written_ns=$(date +%s%N)

  # a forged canary has to be caught by the contract, in this cycle, by name
  if [ -n "${AUDIT_CANARY_FORGED:-}" ]; then
    for src in "${SOURCES[@]}"; do
      producer_contract_check "$src" "$cycle" "$nonce" || { say "REJECT: the contract could not be re-checked after the forged canary"; exit 1; }
    done
  fi

  # the challenge instant: the newest line visible across every source
  cts=0
  for src in "${SOURCES[@]}"; do
    if ! ts=$(newest_ts_ns "$src" "/tmp/audit-newest-$src.json"); then
      say "REJECT: could not read source '$src' from Grafana to take the challenge instant"
      stop_run "empty-result" "$cycle" "$nonce" "0" '{}' '{}'
    fi
    if [ -z "$ts" ]; then
      say "AUDIT EMPTY source=$src detail=no lines in the last 24 h"
      stop_run "empty-result" "$cycle" "$nonce" "0" "{\"$src\":[]}" '{}'
    fi
    [ "$ts" -gt "$cts" ] && cts="$ts"
  done
  # two lines can share or regress a client timestamp; raising the instant to our own clock
  # keeps every line visible now inside the slice, on both sides, at the same instant
  local now_floor
  now_floor=$(date +%s%N)
  [ "$now_floor" -gt "$cts" ] && cts="$now_floor" 

  # expected: the last 5 lines of every source as they are in Grafana at that instant
  local exp='{}'
  for src in "${SOURCES[@]}"; do
    if ! e=$(loki_last_lines "$src" "$((cts + 1))" "$PIN_LAST_N" "/tmp/audit-exp-$src.json"); then
      say "REJECT: could not read the last $PIN_LAST_N lines of source '$src' at challenge_ts_ns=$cts"
      stop_run "empty-result" "$cycle" "$nonce" "$cts" "$exp" '{}'
    fi
    if [ "$(jq 'length' <<<"$e")" -eq 0 ]; then
      say "AUDIT EMPTY source=$src challenge_ts_ns=$cts detail=Grafana returned no lines for this source at the challenge instant"
      stop_run "empty-result" "$cycle" "$nonce" "$cts" "$exp" '{}'
    fi
    if [ "$CANARY_IN_ANSWER_SET" = "true" ]; then
      if ! jq -e --arg n "CANARY $(jq -r --arg s "$src" '.[$s]' <<<"$canaries")" 'any(.[]; contains($n))' <<<"$e" >/dev/null; then
        say "AUDIT CANARY MISSING source=$src detail=the canary is not in the last $PIN_LAST_N lines at challenge_ts_ns=$cts"
        stop_run "canary-missing" "$cycle" "$nonce" "$cts" "$exp" '{}'
      fi
    fi
    exp=$(jq -c --arg s "$src" --argjson v "$e" '. + {($s): $v}' <<<"$exp")
  done

  deadline=$(( $(date +%s) + PIN_REPLY_WINDOW_S ))
  local challenge="AUDIT CHALLENGE nonce=$nonce last_n=$PIN_LAST_N challenge_ts_ns=$cts run=$RUN_ID cycle=$cycle sources=$SOURCES_CSV reply_by_epoch_s=$deadline responder=$RESPONDER_KIND"
  say "$challenge"
  if ! push_out=$(loki_push "$PIN_AUDIT_SOURCE" "$challenge"); then
    say "REJECT: the challenge could not be written to the audit stream source='$PIN_AUDIT_SOURCE' - no cycle can be proven: $push_out"
    exit 1
  fi
  say "AUDIT CHALLENGE written source='$PIN_AUDIT_SOURCE' nonce=$nonce challenge_ts_ns=$cts reply_by_epoch_s=$deadline"
  # Wake the owner. It is told only that this nonce exists; it reads the stream with its own
  # logs:read credential and computes its own answer. If it cannot be woken the cycle cannot
  # be proven, so this fails rather than waiting out a window nobody was asked about.
  dispatch_owner "$nonce" || exit 1

  # wait for the answer, up to the 60 s window
  local line found='' answer='' answer_nonce='' wrong_nonce='' fetched=''
  while [ "$(date +%s)" -lt "$deadline" ]; do
    if [ "$ANSWER_SOURCE" = "github" ]; then
      # no stdout redirect here: it swallowed the answer-fetch verdict into the body file,
      # so the run failed for the right reason and printed nothing about it
      answer_fetch_github "$nonce" "$cycle"
      case "$?" in
        0) fetched=1; break ;;
        2) : ;;
        *) say "REJECT: answer fetch failed unexpectedly"; exit 1 ;;
      esac
    else
      now=$(date +%s%N)
      if loki_lines "$PIN_AUDIT_SOURCE" "$((cts - 1000000000))" "$now" 50 backward " |= \"$nonce\"" "/tmp/audit-answer-$nonce.json"; then
        while IFS= read -r line; do
          case "$line" in
            "AUDIT ANSWER "*) found="$line"; break ;;
          esac
        done < <(jq -r '.data.result[] | .values[] | .[1]' "/tmp/audit-answer-$nonce.json" 2>/dev/null || true)
      fi
      [ -n "$found" ] && break
    fi
    sleep 2
  done
  if [ "$ANSWER_SOURCE" = "github" ] && [ -n "$fetched" ]; then
    answer_nonce=$(jq -r '.nonce // empty' /tmp/answer-body.json 2>/dev/null)
    say "AUDIT ANSWER received source=github nonce=$answer_nonce responder=$(jq -r '.responder // "unknown"' /tmp/answer-body.json 2>/dev/null)"
    if [ "$answer_nonce" != "$nonce" ]; then
      say "AUDIT WRONG NONCE expected=$nonce got='$answer_nonce' file=answers/$nonce.json"
      stop_run "nonce-mismatch" "$cycle" "$nonce" "$cts" "$exp" '{}'
    fi
    answer=$(jq -c '.lines_json // empty' /tmp/answer-body.json 2>/dev/null)
    if [ -z "$answer" ] || ! jq -e . >/dev/null 2>&1 <<<"$answer"; then
      say "AUDIT UNPARSEABLE answers/$nonce.json body=$(head -c 300 /tmp/answer-body.json 2>/dev/null)"
      stop_run "missing-line" "$cycle" "$nonce" "$cts" "$exp" '{}'
    fi
    found="github"
  fi
  if [ -z "$found" ]; then
    say "AUDIT NO ANSWER nonce=$nonce waited_s=$PIN_REPLY_WINDOW_S deadline_epoch_s=$deadline"
    stop_run "timeout" "$cycle" "$nonce" "$cts" "$exp" '{}'
  fi

  # The GitHub answer is a file, not a log line, and it was already verified and parsed
  # above. Parsing it a second time with the line-shaped sed below yields an empty nonce and
  # an empty body, so this path could never pass: run 51199384182 answered correctly and was
  # failed with stop_reason=nonce-mismatch received_lines=0. The line-shaped parse applies
  # only to the Loki answer path, where the answer really is a line.
  if [ "$found" != "github" ]; then
    answer_nonce=$(sed -n 's/.* nonce=\([0-9a-f]*\).*/\1/p' <<<"$found")
    if [ "$answer_nonce" != "$nonce" ]; then
      say "AUDIT WRONG NONCE expected=$nonce got='$answer_nonce' answer='$found'"
      stop_run "nonce-mismatch" "$cycle" "$nonce" "$cts" "$exp" '{}'
    fi
    answer=$(sed -n 's/.* lines_json=//p' <<<"$found")
    if [ -z "$answer" ] || ! jq -e . >/dev/null 2>&1 <<<"$answer"; then
      say "AUDIT UNPARSEABLE answer='$found'"
      stop_run "missing-line" "$cycle" "$nonce" "$cts" "$exp" '{}'
    fi
  fi
  say "AUDIT ANSWER received nonce=$nonce responder=$(sed -n 's/.* responder=\([a-z]*\).*/\1/p' <<<"$found")"

  # Latency: canary written -> answer observed, on this host's clock. It is reported next to
  # the age the stream itself carries (mono= on the producer's newest line), because the two
  # measure different things and a disagreement between them is a finding, not noise: the
  # stream age says when the capture last wrote, the latency says when the answer arrived.
  local answer_seen_ns latency_ms stream_age=0
  answer_seen_ns=$(date +%s%N)
  latency_ms=$(( (answer_seen_ns - canary_written_ns) / 1000000 ))
  if stream_age=$(stream_age_ms "${SOURCES[0]}"); then :; else stream_age=0; fi
  [ -z "$stream_age" ] && stream_age=0
  say "AUDIT LATENCY cycle=$cycle canary_to_answer_ms=$latency_ms hard_ms=$PIN_LATENCY_HARD_MS stream_age_ms=$stream_age source=${SOURCES[0]}"
  if [ "$latency_ms" -gt "$PIN_LATENCY_HARD_MS" ]; then
    say "AUDIT LATENCY FAIL cycle=$cycle canary_to_answer_ms=$latency_ms exceeds the hard bound $PIN_LATENCY_HARD_MS ms"
    stop_run "latency" "$cycle" "$nonce" "$cts" "$exp" '{}' "$latency_ms" "$canaries"
  fi

  # exact match, source by source, line by line, order included
  local reason='' esrc rsrc
  # THE ANCHOR. Both sides are the last PIN_LAST_N lines at the SAME instant, cts, and the set
  # the answer is judged against is re-read HERE, once per cycle, rather than reused from the
  # challenge. It used to be a global flag set on the first cycle and never reset, so cycle 2 of
  # a 900 s run silently went back to the challenge-time snapshot - the 51219906508 defect,
  # recurring. A per-cycle call that holds no state cannot inherit that.
  #
  # It fails closed. If the anchored read does not come back, this cycle has no comparison set
  # and its verdict is FAIL by name; it never verdicts on the challenge-time snapshot and calls
  # it a comparison.
  local exp2
  if ! exp2=$(anchor_expected "$cts" "$PIN_LAST_N" "${SOURCES[@]}"); then
    say "AUDIT ANCHOR recomputed_at_verdict=no reason=query-failed challenge_ts_ns=$cts last_n=$PIN_LAST_N"
    say "REJECT: the comparison set could not be anchored at the challenge instant - refusing to verdict on an unanchored set"
    stop_run "anchor-query-failed" "$cycle" "$nonce" "$cts" "$exp" "$answer" "$latency_ms" "$canaries"
  fi
  say "AUDIT ANCHOR recomputed_at_verdict=yes challenge_ts_ns=$cts last_n=$PIN_LAST_N detail=both sides are the last $PIN_LAST_N lines at that instant, read at the same time"
  exp="$exp2"

  for src in "${SOURCES[@]}"; do
    esrc=$(jq -c --arg s "$src" '.[$s] // null' <<<"$exp")
    rsrc=$(jq -c --arg s "$src" '.[$s] // null' <<<"$answer")
    if [ "$rsrc" = "null" ]; then reason="${reason:-missing-line}"; continue; fi
    if [ "$CANARY_IN_ANSWER_SET" = "true" ]; then
      if ! jq -e --arg n "CANARY $(jq -r --arg s "$src" '.[$s]' <<<"$canaries")" 'any(.[]; contains($n))' <<<"$rsrc" >/dev/null; then
        reason="${reason:-canary-absent}"
      fi
    fi
    if [ "$(jq 'length' <<<"$rsrc")" -lt "$(jq 'length' <<<"$esrc")" ]; then reason="${reason:-missing-line}"; fi
    if [ "$(jq 'length' <<<"$rsrc")" -gt "$(jq 'length' <<<"$esrc")" ]; then reason="${reason:-extra-line}"; fi
    if ! jq -e -n --argjson a "$esrc" --argjson b "$rsrc" '$a == $b' >/dev/null; then reason="${reason:-mismatch}"; fi
  done
  if [ -n "$reason" ]; then
    stop_run "$reason" "$cycle" "$nonce" "$cts" "$exp" "$answer" "$latency_ms" "$canaries"
  fi

  # the capture must still be alive at verdict time, inside the 15 s dead bound
  for src in "${SOURCES[@]}"; do
    require_live "$src" "$cycle" "$PIN_HEARTBEAT_DEAD_S" "verdict" "$nonce"
  done

  local verdict="AUDIT VERDICT run=$RUN_ID cycle=$cycle nonce=$nonce result=PASS stop_reason=none expected_lines=$(jq '[.[]] | map(length) | add' <<<"$exp") received_lines=$(jq '[.[]] | map(length) | add' <<<"$answer") responder=$RESPONDER_KIND latency_ms=$latency_ms stream_age_ms=$stream_age canary_in_answer_set=$CANARY_IN_ANSWER_SET"
  say "$verdict"
  if ! push_out=$(loki_push "$PIN_AUDIT_SOURCE" "$verdict"); then
    say "REJECT: the verdict could not be written to the audit stream - a pass that is not on the stream is not a pass: $push_out"
    exit 1
  fi
  write_verdict "$cycle" "PASS" "none" "$exp" "$answer" "$latency_ms" "$canaries" "{\"stream_age_ms\":$stream_age}" || exit 1
  say "AUDIT MATCH source=all lines_per_source=$PIN_LAST_N challenge_ts_ns=$cts canary_in_answer_set=$CANARY_IN_ANSWER_SET"
}

# ---------------------------------------------------------------------------
# the countdown loop
# ---------------------------------------------------------------------------
START=$(date +%s)
RUN_START_NS=$(date +%s%N)
END=$((START + DURATION_S))
say "AUDIT COUNTDOWN start_epoch_s=$START end_epoch_s=$END duration_s=$DURATION_S first_s=$PIN_COUNTDOWN_FIRST_S"
say "AUDIT PIN countdown_first_s=$PIN_COUNTDOWN_FIRST_S asserted_from_cycle=2 (cycle 1 waits for its own lines, bounded ${PIN_FIRST_CHALLENGE_BOUND_S}s, and reports it)"

next_challenge=$((START + PIN_COUNTDOWN_FIRST_S))
cycle=0
while [ "$(date +%s)" -lt "$END" ]; do
  now=$(date +%s)
  if [ "$now" -lt "$next_challenge" ]; then
    sleep_for=$((next_challenge - now))
    [ "$sleep_for" -gt 1 ] && sleep_for=1
    sleep "$sleep_for"
    continue
  fi
  cycle=$((cycle + 1))
  run_cycle "$cycle"
  drawn=$(draw_interval)
  src_of_interval=$(interval_source)
  case "$drawn" in ''|*[!0-9]*) say "REJECT: drawn interval '$drawn' is not a whole number of seconds"; exit 1 ;; esac
  if [ "$src_of_interval" = "random" ]; then
    # a random draw must be inside the pinned range, and the value used is printed so a
    # run can be read afterwards for which interval it actually waited
    if [ "$drawn" -lt "$PIN_COUNTDOWN_MIN_S" ] || [ "$drawn" -gt "$PIN_COUNTDOWN_MAX_S" ]; then
      say "REJECT: drawn interval ${drawn}s is outside the pinned range $PIN_COUNTDOWN_MIN_S-$PIN_COUNTDOWN_MAX_S s"
      exit 1
    fi
    say "AUDIT INTERVAL drawn_s=$drawn min_s=$PIN_COUNTDOWN_MIN_S max_s=$PIN_COUNTDOWN_MAX_S source=random in_range=true"
  else
    # the override is a control input and is deliberately outside the range; it is
    # labelled as the override so no run can mistake it for a draw
    say "AUDIT INTERVAL drawn_s=$drawn min_s=$PIN_COUNTDOWN_MIN_S max_s=$PIN_COUNTDOWN_MAX_S source=override in_range=n/a override_declared_by_control=$AUDIT_CONTROL"
  fi
  next_challenge=$(( $(date +%s) + drawn ))
done

say "AUDIT RUN end run=$RUN_ID cycles=$cycle duration_s=$DURATION_S verdict=exact-match $RESPONDER_DECL"
if [ "$cycle" -eq 0 ]; then
  say "REJECT: the run ended with no completed cycle - nothing was challenged and nothing was proven"
  exit 1
fi
