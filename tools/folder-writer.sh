#!/usr/bin/env bash
# Create this attempt's Grafana folder, and prove it by reading it back.
#
# Invariants live here, in code, because they must be identical on every attempt:
#   - one folder per attempt, titled p3-<run id>, so the folder is named from the
#     run and can never be a hand-picked name;
#   - the create call is not the evidence: the folder is read back by uid and the
#     title and uid must match, or this exits 1;
#   - the token is a purpose-only service account token (folders and dashboards
#     inside folders, nothing else); it is read from the environment and never
#     printed, and an empty one is refused instead of falling back to another.
# LLM-free: plain bash + curl + jq.
set -uo pipefail

RUN_ID="${1:-}"
GRAFANA_URL="${GRAFANA_URL:-}"
TOKEN="${GRAFANA_FOLDER_TOKEN:-}"
FOLDER_TITLE="p3-${RUN_ID}"

fail=0
say() { echo "$*"; }

if [ -z "$RUN_ID" ]; then
  say "REJECT: no run id given"
  say "usage: folder-writer.sh <run-id>   (with GRAFANA_URL and GRAFANA_FOLDER_TOKEN in the environment)"
  exit 2
fi
if [ -z "$GRAFANA_URL" ]; then say "REJECT: GRAFANA_URL is not set"; fail=1; fi
if [ -z "$TOKEN" ]; then say "REJECT: GRAFANA_FOLDER_TOKEN is not set"; fail=1; fi
[ "$fail" -ne 0 ] && exit 1

say "folder attempt title=$FOLDER_TITLE url=$GRAFANA_URL"

body=$(jq -nc --arg t "$FOLDER_TITLE" '{title:$t}')
code=$(curl -sS -o /tmp/folder-create.json -w '%{http_code}' -X POST "$GRAFANA_URL/api/folders" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' --data-binary "$body")
say "folder create http=$code title=$FOLDER_TITLE"
if [ "$code" != "200" ]; then
  say "REJECT: folder create failed http=$code body=$(cat /tmp/folder-create.json)"
  exit 1
fi
uid=$(jq -r '.uid // empty' /tmp/folder-create.json)
if [ -z "$uid" ]; then
  say "REJECT: create returned no folder uid"
  exit 1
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
if [ "$got_title" != "$FOLDER_TITLE" ]; then
  say "REJECT: read-back title '$got_title' does not match the attempt title '$FOLDER_TITLE'"
  exit 1
fi
say "OK: folder '$got_title' (uid $got_uid) exists in Grafana and reads back"
