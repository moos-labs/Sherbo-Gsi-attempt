#!/usr/bin/env bash
# Run this attempt's saved panel query through the query-only token, and prove the
# attempt's own lines come back.
#
# The split is the point: the saved query is read out of the dashboard with the folder
# token, and executed with the query-only token, which cannot create or change anything.
# So this proves the panels really query, without giving the querying credential the
# ability to write.
#
# Invariants live here, in code:
#   - the attempt is named, never guessed: an empty name or run id is refused by name;
#   - the query is the one saved in the dashboard, not one written here;
#   - a non-200, an empty result, or a result without this attempt's run id exits 1.
# LLM-free: plain bash + curl + jq.
set -uo pipefail
. "$(dirname "$0")/http.sh"

ATTEMPT_NAME="${1:-}"
RUN_ID="${2:-}"
CONFIG="${CONFIG:-attempt.config.json}"
GRAFANA_URL="${GRAFANA_URL:-}"
FOLDER_TOKEN="${GRAFANA_FOLDER_TOKEN:-}"
QUERY_TOKEN="${GRAFANA_QUERY_TOKEN:-}"

fail=0
say() { echo "$*"; }

if [ -z "$ATTEMPT_NAME" ]; then
  say "REJECT: no attempt name given - the dashboard belongs to an attempt, and this script carries no attempt identity"
  say "usage: query-prover.sh <attempt-name> <run-id>"
  exit 2
fi
if [ -z "$RUN_ID" ]; then say "REJECT: no run id given"; fail=1; fi
if [ -z "$GRAFANA_URL" ]; then say "REJECT: GRAFANA_URL is not set"; fail=1; fi
if [ -z "$FOLDER_TOKEN" ]; then say "REJECT: GRAFANA_FOLDER_TOKEN is not set"; fail=1; fi
if [ -z "$QUERY_TOKEN" ]; then say "REJECT: GRAFANA_QUERY_TOKEN is not set"; fail=1; fi
[ "$fail" -ne 0 ] && { say "REJECT: refusing to run with missing configuration; this attempt's panels are not proven"; exit 1; }

say "attempt query proof name=$ATTEMPT_NAME run=$RUN_ID"

# the saved query, read from the attempt's dashboard with the folder token.
# The dashboard is found the same way the attempt names it: the folder of that name
# first, then the dashboard of that name inside it. A search by name alone also matches
# the folder itself, which is how a 404 on "Dashboard not found" happens.
code=$(http_call GET "$GRAFANA_URL/api/folders" /tmp/qp-folders.json \
  -H "Authorization: Bearer $FOLDER_TOKEN")
if [ "$code" != "200" ]; then
  say "REJECT: could not list folders http=$code body=$(cat /tmp/qp-folders.json)"
  exit 1
fi
FOLDER_UID=$(jq -r --arg t "$ATTEMPT_NAME" '.[] | select(.title == $t) | .uid' /tmp/qp-folders.json | sed -n '1p')
if [ -z "$FOLDER_UID" ]; then
  say "REJECT: no folder titled '$ATTEMPT_NAME' exists - the folder step must run before this one"
  exit 1
fi
code=$(http_call GET "$GRAFANA_URL/api/search" /tmp/qp-search.json \
  --data-urlencode "folderUIDs=$FOLDER_UID" --data-urlencode "type=dash-db" \
  -H "Authorization: Bearer $FOLDER_TOKEN")
if [ "$code" != "200" ]; then
  say "REJECT: could not search the attempt folder http=$code body=$(cat /tmp/qp-search.json)"
  exit 1
fi
DASH_UID=$(jq -r --arg t "$ATTEMPT_NAME" '.[] | select(.type == "dash-db" and .title == $t) | .uid' /tmp/qp-search.json | sed -n '1p')
if [ -z "$DASH_UID" ]; then
  say "REJECT: no dashboard titled '$ATTEMPT_NAME' is in folder $FOLDER_UID - the dashboard step must run before this one"
  say "search returned: $(head -c 400 /tmp/qp-search.json)"
  exit 1
fi
say "query dashboard uid=$DASH_UID title=$ATTEMPT_NAME folder=$FOLDER_UID"
code=$(http_call GET "$GRAFANA_URL/api/dashboards/uid/$DASH_UID" /tmp/qp-dash.json \
  -H "Authorization: Bearer $FOLDER_TOKEN")
if [ "$code" != "200" ]; then
  say "REJECT: could not read the dashboard http=$code body=$(cat /tmp/qp-dash.json)"
  exit 1
fi
EXPR=$(jq -r '.dashboard.panels[0].targets[0].expr // empty' /tmp/qp-dash.json)
DS_UID=$(jq -r '.dashboard.panels[0].datasource.uid // empty' /tmp/qp-dash.json)
if [ -z "$EXPR" ] || [ -z "$DS_UID" ]; then
  say "REJECT: the dashboard carries no saved query or no data source to run it against"
  exit 1
fi
say "query saved query: $EXPR"
say "query data source: $DS_UID"

# run exactly that saved query, with the query-only token
now=$(date +%s)000
from=$(( $(date +%s) - 86400 ))000
body=$(jq -nc --arg ds "$DS_UID" --arg expr "$EXPR" --arg from "$from" --arg to "$now" \
  '{from:$from, to:$to, queries:[{refId:"A", queryType:"range", maxLines:100, datasource:{type:"loki", uid:$ds}, expr:$expr}]}')
code=$(http_call POST "$GRAFANA_URL/api/ds/query" /tmp/qp-result.json \
  -H "Authorization: Bearer $QUERY_TOKEN" -H 'Content-Type: application/json' --data-binary "$body")
say "query http=$code"
if [ "$code" != "200" ]; then
  say "REJECT: the query-only token could not run the saved query http=$code body=$(head -c 300 /tmp/qp-result.json)"
  exit 1
fi
hits=$(jq -r --arg run "$RUN_ID" '[.. | strings | select(contains($run))] | length' /tmp/qp-result.json 2>/dev/null || echo 0)
say "query results carrying this attempt's run id: $hits"
if [ "${hits:-0}" -lt 1 ]; then
  say "REJECT: the query returned no line carrying this attempt's run id '$RUN_ID' - the panel is not proving this attempt"
  exit 1
fi
say "OK: the saved query on '$ATTEMPT_NAME' ran through the query-only token and returned $hits line(s) carrying run $RUN_ID"
