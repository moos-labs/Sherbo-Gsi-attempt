#!/usr/bin/env bash
# Create this attempt's Grafana folder, and prove it by reading it back.
#
# Invariants live here, in code, because they must be identical on every attempt:
#   - the folder takes the attempt's own name, passed in by the attempt that is
#     running. This script carries no attempt identity: no prefix, no default, no
#     fallback. An empty name is refused with its own line, so a wrong or missing
#     attempt name can never be papered over;
#   - the create call is not the evidence: the folder is read back by uid and the
#     title and uid must match, or this exits 1;
#   - the token is a purpose-only service account token (folders and dashboards
#     inside folders, nothing else). It is read from the environment, never
#     printed, and an empty one is refused by name instead of falling back to
#     another credential;
#   - missing configuration is a REJECT with exit 1, never a warning with exit 0.
# LLM-free: plain bash + curl + jq.
set -uo pipefail

ATTEMPT_NAME="${1:-}"
GRAFANA_URL="${GRAFANA_URL:-}"
TOKEN="${GRAFANA_FOLDER_TOKEN:-}"

fail=0
say() { echo "$*"; }

if [ -z "$ATTEMPT_NAME" ]; then
  say "REJECT: no attempt name given - the folder name is the attempt's own, and this script carries no attempt identity"
  say "usage: folder-writer.sh <attempt-name>   (with GRAFANA_URL and GRAFANA_FOLDER_TOKEN in the environment)"
  exit 2
fi
if [ -z "$GRAFANA_URL" ]; then say "REJECT: GRAFANA_URL is not set"; fail=1; fi
if [ -z "$TOKEN" ]; then say "REJECT: GRAFANA_FOLDER_TOKEN is not set"; fail=1; fi
if [ "$fail" -ne 0 ]; then
  say "REJECT: refusing to run with missing configuration; this attempt has no Grafana folder"
  exit 1
fi

say "attempt folder name=$ATTEMPT_NAME url=$GRAFANA_URL"

# one folder per attempt: if this attempt's folder is already there, do not make a
# second one - go straight to the read-back that proves it exists
code=$(curl -sS -o /tmp/folders.json -w '%{http_code}' "$GRAFANA_URL/api/folders" \
  -H "Authorization: Bearer $TOKEN")
if [ "$code" != "200" ]; then
  say "REJECT: could not list folders http=$code body=$(cat /tmp/folders.json)"
  exit 1
fi
existing=$(jq -r --arg t "$ATTEMPT_NAME" '.[] | select(.title == $t) | .uid' /tmp/folders.json | head -1)
if [ -n "$existing" ]; then
  say "folder already exists uid=$existing name=$ATTEMPT_NAME (this attempt's folder, not a new one)"
  uid="$existing"
else
body=$(jq -nc --arg t "$ATTEMPT_NAME" '{title:$t}')
code=$(curl -sS -o /tmp/folder-create.json -w '%{http_code}' -X POST "$GRAFANA_URL/api/folders" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' --data-binary "$body")
say "folder create http=$code name=$ATTEMPT_NAME"
if [ "$code" != "200" ]; then
  say "REJECT: folder create failed http=$code body=$(cat /tmp/folder-create.json)"
  exit 1
fi
uid=$(jq -r '.uid // empty' /tmp/folder-create.json)
if [ -z "$uid" ]; then
  say "REJECT: create returned no folder uid"
  exit 1
fi
fi

# the evidence is the read-back, not the create response
code2=$(curl -sS -o /tmp/folder-read.json -w '%{http_code}' "$GRAFANA_URL/api/folders/$uid" \
  -H "Authorization: Bearer $TOKEN")
say "folder read-back http=$code2 uid=$uid"
if [ "$code2" != "200" ]; then
  say "REJECT: read-back failed http=$code2 body=$(cat /tmp/folder-read.json)"
  exit 1
fi
got_uid=$(jq -r '.uid // empty' /tmp/folder-read.json)
got_title=$(jq -r '.title // empty' /tmp/folder-read.json)
say "folder read-back uid=$got_uid title=$got_title"
if [ "$got_uid" != "$uid" ]; then
  say "REJECT: read-back uid '$got_uid' does not match the created uid '$uid'"
  exit 1
fi
if [ "$got_title" != "$ATTEMPT_NAME" ]; then
  say "REJECT: read-back title '$got_title' does not match the attempt name '$ATTEMPT_NAME'"
  exit 1
fi
say "OK: folder '$got_title' (uid $got_uid) exists in Grafana and reads back"
