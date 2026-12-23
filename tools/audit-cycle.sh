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
. "$(dirname "$0")/loki.sh"

DURATION_S="${1:-900}"
CONFIG="${CONFIG:-attempt.config.json}"

# ---- pinned invariants (AGENTS.md P0 pins 4, 5, 6) ----
PIN_COUNTDOWN_FIRST_S=1
PIN_COUNTDOWN_MIN_S=60
PIN_COUNTDOWN_MAX_S=600
PIN_REPLY_WINDOW_S=60
PIN_LAST_N=5
PIN_AUDIT_SOURCE="log agent audit"
PIN_FIRST_CHALLENGE_BOUND_S=60

# The responder is a stub in this step. It is labelled as one on every line it appears
# on, and independence is NOT proven - the stub runs inside this same workflow, so it is
# not the independent reader the spec describes. Moos's ruling, 2026-12-23 00:29 EET.
RESPONDER_KIND="${RESPONDER_KIND:-stub}"

AUDIT_CONTROL="${AUDIT_CONTROL:-}"
RUN_ID="${RUN_ID:-}"
JOB_LABEL="${JOB_LABEL:-}"

say() { echo "$*"; }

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
    mismatch|timeout|leak|producer|seam|no-own-lines|foreign-only) return 0 ;;
    *) return 1 ;;
  esac
}

# whether an in-workflow responder is permitted to exist for this run at all. The stub
# refuses to start for 'seam' and for no control, which is the whole point of the seam:
# a run that is not a control has no responder inside this workflow to fall back to.
responder_present() {
  case "$AUDIT_CONTROL" in
    mismatch|timeout|leak|producer|seq-gap|no-own-lines|foreign-only|writer-spoof) return 0 ;;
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
      say "REJECT: ANSWER_SOURCE=loki but no control is declared (AUDIT_CONTROL='$AUDIT_CONTROL')"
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

mapfile -t SOURCES < <(jq -r '.sources[]? | if type == "object" then .name else . end' "$CONFIG")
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
  exit 1
}

producer_contract_check() { # source cycle nonce
  local src="$1" cycle="$2" nonce="$3"
  local out="/tmp/audit-contract-$src.json" now line run seq prev_run='' prev_seq='' want
  local seen=0 own=0 l r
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
    seen=$((seen + 1))
    r=$(sed -n 's/.* run=\([^ ]*\).*/\1/p' <<<"$l")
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
      stop_producer "$src" "$cycle" "$nonce" shape "$line" "one of: 'attempt start source=<s> run=<r> seq=<n> off=<b> mono=<us> writer=producer' | 'HEARTBEAT source=<s> run=<r> age_s=<k> seq=<n> off=<b> mono=<us> writer=producer' | 'attempt end source=<s> run=<r> seq=<n> off=<b> mono=<us> writer=producer'"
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
run_cycle() {
  local cycle="$1" nonce cts now deadline src ts e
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

  # exact match, source by source, line by line, order included
  local reason='' esrc rsrc
  for src in "${SOURCES[@]}"; do
    esrc=$(jq -c --arg s "$src" '.[$s] // null' <<<"$exp")
    rsrc=$(jq -c --arg s "$src" '.[$s] // null' <<<"$answer")
    if [ "$rsrc" = "null" ]; then reason="${reason:-missing-line}"; continue; fi
    if [ "$(jq 'length' <<<"$rsrc")" -lt "$(jq 'length' <<<"$esrc")" ]; then reason="${reason:-missing-line}"; fi
    if [ "$(jq 'length' <<<"$rsrc")" -gt "$(jq 'length' <<<"$esrc")" ]; then reason="${reason:-extra-line}"; fi
    if ! jq -e -n --argjson a "$esrc" --argjson b "$rsrc" '$a == $b' >/dev/null; then reason="${reason:-mismatch}"; fi
  done
  if [ -n "$reason" ]; then
    stop_run "$reason" "$cycle" "$nonce" "$cts" "$exp" "$answer"
  fi

  local verdict="AUDIT VERDICT run=$RUN_ID cycle=$cycle nonce=$nonce result=PASS stop_reason=none expected_lines=$(jq '[.[]] | map(length) | add' <<<"$exp") received_lines=$(jq '[.[]] | map(length) | add' <<<"$answer") responder=$RESPONDER_KIND"
  say "$verdict"
  if ! push_out=$(loki_push "$PIN_AUDIT_SOURCE" "$verdict"); then
    say "REJECT: the verdict could not be written to the audit stream - a pass that is not on the stream is not a pass: $push_out"
    exit 1
  fi
  say "AUDIT MATCH source=all lines_per_source=$PIN_LAST_N challenge_ts_ns=$cts"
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
