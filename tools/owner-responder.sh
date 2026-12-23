#!/usr/bin/env bash
# The owner's log agent: the responder that lives OUTSIDE the audit workflow.
#
# This is the reader the spec describes - a process that is not the one producing the logs,
# answering each challenge from what Grafana actually holds. It runs as its own GitHub
# workflow (p5-owner-log-agent.yml), separate from the audit workflow, and it writes its
# answer to GitHub rather than to Loki.
#
# Its credential is logs:read only, so it has no Loki write capability at all: "cannot write
# to the stream it answers from" is a property of the credential, not of this code path.
# Its only write is a GitHub token limited to this repository.
#
# LLM-free: plain bash + curl + jq.
set -uo pipefail
. "$(dirname "$0")/loki.sh"

# THE SELECTOR. This string must match the label selector on the access policy character for
# character. It is the credential's read scope: the attempt's source streams AND the audit
# stream, because the challenge is read from the audit stream. The credential is logs:read
# only, so it cannot write anything in Loki regardless of this selector.
PIN_OWNER_SELECTOR='{source=~"github-runner|log agent audit"}'

CONFIG="${CONFIG:-attempt.config.json}"
JOB_LABEL="${JOB_LABEL:-}"
ANSWER_BRANCH="${ANSWER_BRANCH:-answers}"
REPO="${GITHUB_REPOSITORY:-}"

say() { echo "$*"; }

# ---------------------------------------------------------------------------
# A missing credential stops here, by name, and says which one and why. It must never
# reach Loki and come back as a generic 401: the first run after the token lands has to
# show that the token was the thing that changed, and nothing else.
# ---------------------------------------------------------------------------
if [ -z "${LOKI_OWNER_READ_TOKEN:-}" ]; then
  say "REJECT: OWNER_CREDENTIAL_MISSING LOKI_OWNER_READ_TOKEN"
  say "REJECT: the owner log agent has no logs:read credential, so it cannot read a challenge"
  say "REJECT: this is the expected state until the access policy is minted; it is not an auth failure and must not be read as one"
  exit 1
fi
fail=0
if [ -z "$JOB_LABEL" ]; then say "REJECT: JOB_LABEL is empty - it must come from the running workflow"; fail=1; fi
if [ -z "$REPO" ]; then say "REJECT: GITHUB_REPOSITORY is unset - there is nowhere to write the answer"; fail=1; fi
if [ -z "${ANSWER_WRITE_TOKEN:-}" ]; then say "REJECT: ANSWER_WRITE_TOKEN is unset - the answer has nowhere to go"; fail=1; fi
loki_require_env LOKI_PUSH_URL LOKI_USER_ID || fail=1
[ "$fail" -ne 0 ] && exit 1

mapfile -t SOURCES < <(jq -r '.sources[]? | if type == "object" then .name else . end' "$CONFIG")
if [ "${#SOURCES[@]}" -eq 0 ]; then say "REJECT: the attempt config carries no sources"; exit 1; fi

say "AUDIT RESPONDER owner=TRUE independence=external workflow=$JOB_LABEL sources=$(printf '%s,' "${SOURCES[@]}" | sed 's/,$//')"
say "AUDIT OWNER SELECTOR $PIN_OWNER_SELECTOR (the access policy label selector must match this character for character)"

owner_query() { # start_ns end_ns limit outfile
  local start="$1" end="$2" limit="$3" out="$4" code
  code=$(curl -sS -G -o "$out" -w '%{http_code}' "$(loki_query_url)" \
    -u "${LOKI_USER_ID}:${LOKI_OWNER_READ_TOKEN}" \
    --data-urlencode "query=$PIN_OWNER_SELECTOR" \
    --data-urlencode "start=$start" --data-urlencode "end=$end" \
    --data-urlencode "limit=$limit" --data-urlencode "direction=backward")
  if [ "$code" != "200" ]; then
    say "REJECT: owner query failed http=$code selector=$PIN_OWNER_SELECTOR body=$(head -c 200 "$out" 2>/dev/null)"
    return 1
  fi
  return 0
}

owner_last_lines() { # source end_ns n
  local src="$1" end="$2" n="$3" start
  start=$(( end - 86400000000000 ))
  # Loki's limit is the number of entries the query returns across every stream it matches,
  # and PIN_OWNER_SELECTOR matches the audit stream as well as the source streams. Asking for
  # n therefore spends slots on AUDIT CHALLENGE and AUDIT VERDICT lines, and the filter below
  # then yields fewer than n source lines. Run 51204251427 failed exactly this way on cycle 1,
  # where the challenge was the newest entry in the window: the owner answered 4 lines where
  # the audit expected 5, stop_reason=missing-line. Ask for a window wide enough that n source
  # lines survive the filter, then filter and take the last n as before.
  owner_query "$start" "$end" "$(( n * 8 + 40 ))" /tmp/owner-src.json || return 1
  jq -c --arg s "$src" '[.data.result[] | select(.stream.source == $s) | .values[]] | sort_by(.[0]) | .[-'"$n"':] | map(.[1])' /tmp/owner-src.json
}

# the newest challenge that is still inside its reply window and not yet answered
now=$(date +%s%N)
if ! owner_query "$((now - 900000000000))" "$now" 50 /tmp/owner-challenge.json; then
  say "REJECT: could not read the audit stream"
  exit 1
fi
# Every challenge in the window, newest first. If the audit woke us it passes the nonce it
# wrote, so we answer that one; without it we take the newest. Either way the answer is
# computed here from the stream, not taken from the caller.
challenges=$(jq -r '[.data.result[] | select(.stream.source == "log agent audit") | .values[] | .[1] | select(startswith("AUDIT CHALLENGE "))] | .[]' /tmp/owner-challenge.json 2>/dev/null || true)
challenge=''
if [ -n "${CHALLENGE_NONCE:-}" ]; then
  challenge=$(printf '%s\n' "$challenges" | grep -F " nonce=$CHALLENGE_NONCE " | head -1 || true)
  if [ -z "$challenge" ]; then
    say "REJECT: CHALLENGE_NONCE=$CHALLENGE_NONCE was not found in the audit stream - refusing to answer a different question"
    exit 1
  fi
else
  challenge=$(printf '%s\n' "$challenges" | head -1 || true)
fi
if [ -z "$challenge" ]; then
  # A scheduled owner with nothing to answer is a legitimate state, and it must not read as
  # a pass of anything: it says idle, and the step output says idle too.
  say "OWNER: idle - no open challenge"
  exit 0
fi

nonce=$(sed -n 's/.* nonce=\([0-9a-f]*\).*/\1/p' <<<"$challenge")
cts=$(sed -n 's/.* challenge_ts_ns=\([0-9]*\).*/\1/p' <<<"$challenge")
reply_by=$(sed -n 's/.* reply_by_epoch_s=\([0-9]*\).*/\1/p' <<<"$challenge")
run=$(sed -n 's/.* run=\([^ ]*\).*/\1/p' <<<"$challenge")
if [ -z "$nonce" ] || [ -z "$cts" ] || [ -z "$reply_by" ]; then
  say "REJECT: the newest challenge carries no nonce, instant or deadline: '$challenge'"
  exit 1
fi
if [ "$(date +%s)" -ge "$reply_by" ]; then
  # Not idle. A challenge existed and we were too slow, and the whole point of naming it
  # apart from idle is that a green must never hide this.
  say "OWNER_MISSED_WINDOW nonce=$nonce expired_s=$(( $(date +%s) - reply_by ))"
  say "OWNER_MISSED_WINDOW: a challenge was open and its 60 s window closed before this run read it"
  exit 1
fi
say "OWNER: answering nonce=$nonce run=$run challenge_ts_ns=$cts reply_by_epoch_s=$reply_by"

# the last 5 lines of every source as Grafana holds them at the challenge instant
body='{}'
for src in "${SOURCES[@]}"; do
  if ! lines=$(owner_last_lines "$src" "$((cts + 1))" 5); then
    say "REJECT: could not read source '$src' at challenge_ts_ns=$cts"
    exit 1
  fi
  if [ "$(jq 'length' <<<"$lines")" -eq 0 ]; then
    say "REJECT: source '$src' returned no lines at challenge_ts_ns=$cts - an empty answer is not an answer"
    exit 1
  fi
  body=$(jq -c --arg s "$src" --argjson v "$lines" '. + {($s): $v}' <<<"$body")
done

payload=$(jq -c -n --arg n "$nonce" --arg r "$run" --argjson l "$body" \
  '{nonce:$n, run:$r, responder:"owner-log-agent", lines_json:$l}')

# write answers/<nonce>.json to the answers branch, through the GitHub contents API
# The answers branch may not exist yet, and an answer with nowhere to go is not an answer.
# Create it from the default branch head, by name, rather than failing with a bare 404.
ensure_answer_branch() {
  local code base sha
  code=$(curl -sS -o /tmp/owner-ref.json -w '%{http_code}' \
    -H "Authorization: Bearer $ANSWER_WRITE_TOKEN" -H 'Accept: application/vnd.github+json' \
    "https://api.github.com/repos/$REPO/git/ref/heads/$ANSWER_BRANCH" || echo 000)
  [ "$code" = "200" ] && return 0
  if [ "$code" != "404" ]; then
    say "REJECT: ANSWER_BRANCH_LOOKUP_FAILED http=$code branch=$ANSWER_BRANCH"
    return 1
  fi
  base=$(curl -sS -H "Authorization: Bearer $ANSWER_WRITE_TOKEN" -H 'Accept: application/vnd.github+json' \
    "https://api.github.com/repos/$REPO" | jq -r '.default_branch // empty')
  if [ -z "$base" ]; then say "REJECT: ANSWER_BRANCH_CREATE_FAILED could not read the default branch of $REPO"; return 1; fi
  sha=$(curl -sS -H "Authorization: Bearer $ANSWER_WRITE_TOKEN" -H 'Accept: application/vnd.github+json' \
    "https://api.github.com/repos/$REPO/git/ref/heads/$base" | jq -r '.object.sha // empty')
  if [ -z "$sha" ]; then say "REJECT: ANSWER_BRANCH_CREATE_FAILED no head for base=$base"; return 1; fi
  code=$(curl -sS -o /tmp/owner-refcreate.json -w '%{http_code}' -X POST \
    -H "Authorization: Bearer $ANSWER_WRITE_TOKEN" -H 'Accept: application/vnd.github+json' \
    -H 'Content-Type: application/json' "https://api.github.com/repos/$REPO/git/refs" \
    -d "$(jq -c -n --arg r "refs/heads/$ANSWER_BRANCH" --arg s "$sha" '{ref:$r, sha:$s}')" || echo 000)
  if [ "$code" != "201" ]; then
    say "REJECT: ANSWER_BRANCH_CREATE_FAILED http=$code branch=$ANSWER_BRANCH body=$(head -c 200 /tmp/owner-refcreate.json)"
    return 1
  fi
  say "OWNER: created the answers branch from $base at $sha"
  return 0
}

api="https://api.github.com/repos/$REPO/contents/answers/$nonce.json"
ensure_answer_branch || exit 1

existing=$(curl -sS -o /tmp/owner-existing.json -w '%{http_code}' \
  -H "Authorization: Bearer $ANSWER_WRITE_TOKEN" -H 'Accept: application/vnd.github+json' \
  "$api?ref=$ANSWER_BRANCH" || echo 000)
sha=''
[ "$existing" = "200" ] && sha=$(jq -r '.sha // empty' /tmp/owner-existing.json)

req=$(jq -c -n --arg m "answer $nonce" --arg c "$(printf '%s' "$payload" | base64 -w0)" --arg b "$ANSWER_BRANCH" --arg s "$sha" \
  '{message:$m, content:$c, branch:$b} + (if $s == "" then {} else {sha:$s} end)')
code=$(curl -sS -o /tmp/owner-put.json -w '%{http_code}' -X PUT "$api" \
  -H "Authorization: Bearer $ANSWER_WRITE_TOKEN" -H 'Accept: application/vnd.github+json' \
  -H 'Content-Type: application/json' --data-binary "$req" || echo 000)
say "owner answer write http=$code nonce=$nonce branch=$ANSWER_BRANCH"
if [ "$code" != "201" ] && [ "$code" != "200" ]; then
  say "REJECT: the answer could not be written to GitHub http=$code body=$(head -c 300 /tmp/owner-put.json)"
  exit 1
fi
say "OK: answered nonce=$nonce run=$run as the owner log agent, from outside the audit workflow"
say "OWNER: answered nonce=$nonce"
