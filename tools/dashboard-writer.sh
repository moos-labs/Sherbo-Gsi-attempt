#!/usr/bin/env bash
# Put this attempt's dashboard, with its saved queries, inside the attempt's folder,
# and prove it by reading it back.
#
# Invariants live here, in code, because they must be identical on every attempt:
#   - the dashboard belongs to an attempt: its title is the attempt name, and it goes
#     into the folder of that same name. This script carries no attempt identity of
#     its own, and refuses an empty name, source or run id by name;
#   - the job label and the data source come from the attempt that is running and from
#     the attempt config, never from a constant in this file;
#   - the create call is not the evidence: the dashboard is read back by uid and the
#     title, the folder and the saved query must all match, or this exits 1;
#   - missing configuration is a REJECT with exit 1, never a warning with exit 0.
# LLM-free: plain bash + curl + jq.
set -uo pipefail
. "$(dirname "$0")/http.sh"

ATTEMPT_NAME="${1:-}"
SOURCE="${2:-}"
RUN_ID="${3:-}"
CONFIG="${CONFIG:-attempt.config.json}"
GRAFANA_URL="${GRAFANA_URL:-}"
TOKEN="${GRAFANA_FOLDER_TOKEN:-}"
JOB_LABEL="${JOB_LABEL:-}"

fail=0
say() { echo "$*"; }

if [ -z "$ATTEMPT_NAME" ]; then
  say "REJECT: no attempt name given - the dashboard belongs to an attempt, and this script carries no attempt identity"
  say "usage: dashboard-writer.sh <attempt-name> <source> <run-id>"
  exit 2
fi
if [ -z "$SOURCE" ]; then say "REJECT: no source given"; fail=1; fi
if [ -z "$RUN_ID" ]; then say "REJECT: no run id given"; fail=1; fi
if [ -z "$JOB_LABEL" ]; then say "REJECT: JOB_LABEL is empty - it must come from the running workflow, not from a constant in this file"; fail=1; fi
if [ -z "$GRAFANA_URL" ]; then say "REJECT: GRAFANA_URL is not set"; fail=1; fi
if [ -z "$TOKEN" ]; then say "REJECT: GRAFANA_FOLDER_TOKEN is not set"; fail=1; fi
[ "$fail" -ne 0 ] && { say "REJECT: refusing to run with missing configuration; this attempt has no dashboard"; exit 1; }

if [ ! -f "$CONFIG" ]; then say "REJECT: attempt config '$CONFIG' not found"; exit 1; fi
DS_UID=$(jq -r '.grafana.datasource_uid // empty' "$CONFIG")
if [ -z "$DS_UID" ]; then
  say "REJECT: the attempt config carries no grafana.datasource_uid - the panel queries need a data source, and this script will not guess one"
  exit 1
fi

say "attempt dashboard name=$ATTEMPT_NAME source=$SOURCE run=$RUN_ID job=$JOB_LABEL ds=$DS_UID"

# the folder of this attempt, found by name; the folder step must have made it
code=$(http_call GET "$GRAFANA_URL/api/folders" /tmp/folders.json -H "Authorization: Bearer $TOKEN")
if [ "$code" != "200" ]; then
  say "REJECT: could not list folders http=$code body=$(cat /tmp/folders.json)"
  exit 1
fi
# `| head -1` closes the pipe while jq is still writing; jq dies of SIGPIPE and `pipefail` makes
# the assignment fail. `sed -n 1p` reads the whole stream, so the value is the same and the status
# is honest. Same fix at every site the sweep found (PLAN.md item 33).
FOLDER_UID=$(jq -r --arg t "$ATTEMPT_NAME" '.[] | select(.title == $t) | .uid' /tmp/folders.json | sed -n '1p')
if [ -z "$FOLDER_UID" ]; then
  say "REJECT: no folder titled '$ATTEMPT_NAME' exists - the folder step must run before the dashboard step"
  exit 1
fi
say "dashboard folder uid=$FOLDER_UID title=$ATTEMPT_NAME"

body=$(jq -nc --arg t "$ATTEMPT_NAME" --arg ds "$DS_UID" --arg job "$JOB_LABEL" --arg src "$SOURCE" --arg run "$RUN_ID" --arg f "$FOLDER_UID" '
  {
    dashboard: {
      title: $t,
      tags: ["gsi", "p3"],
      schemaVersion: 39,
      version: 0,
      panels: [
        {
          type: "logs",
          title: ("this attempt: " + $t),
          datasource: {type: "loki", uid: $ds},
          gridPos: {h: 12, w: 24, x: 0, y: 0},
          targets: [{
            refId: "A",
            queryType: "range",
            datasource: {type: "loki", uid: $ds},
            expr: ("{job=\"" + $job + "\", source=\"" + $src + "\"} |= \"" + $run + "\"")
          }]
        },
        {
          type: "logs",
          title: ("heartbeats: " + $t),
          datasource: {type: "loki", uid: $ds},
          gridPos: {h: 12, w: 24, x: 0, y: 12},
          targets: [{
            refId: "A",
            queryType: "range",
            datasource: {type: "loki", uid: $ds},
            expr: ("{job=\"" + $job + "\", source=\"" + $src + "\"} |= \"HEARTBEAT\"")
          }]
        }
      ]
    },
    folderUid: $f,
    overwrite: true
  }')

code=$(http_call POST "$GRAFANA_URL/api/dashboards/db" /tmp/dash-create.json \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' --data-binary "$body")
say "dashboard create http=$code name=$ATTEMPT_NAME folder=$FOLDER_UID"
if [ "$code" != "200" ]; then
  say "REJECT: dashboard create failed http=$code body=$(cat /tmp/dash-create.json)"
  exit 1
fi
DASH_UID=$(jq -r '.uid // empty' /tmp/dash-create.json)
if [ -z "$DASH_UID" ]; then say "REJECT: create returned no dashboard uid"; exit 1; fi

# the evidence is the read-back, not the create response
code=$(http_call GET "$GRAFANA_URL/api/dashboards/uid/$DASH_UID" /tmp/dash-read.json \
  -H "Authorization: Bearer $TOKEN")
say "dashboard read-back http=$code uid=$DASH_UID"
if [ "$code" != "200" ]; then
  say "REJECT: read-back failed http=$code body=$(cat /tmp/dash-read.json)"
  exit 1
fi
got_title=$(jq -r '.dashboard.title // empty' /tmp/dash-read.json)
got_folder=$(jq -r '.meta.folderUid // empty' /tmp/dash-read.json)
got_expr=$(jq -r '.dashboard.panels[0].targets[0].expr // empty' /tmp/dash-read.json)
say "dashboard read-back uid=$DASH_UID title=$got_title folder=$got_folder"
say "dashboard read-back saved query: $got_expr"
if [ "$got_title" != "$ATTEMPT_NAME" ]; then
  say "REJECT: read-back title '$got_title' does not match the attempt name '$ATTEMPT_NAME'"; exit 1
fi
if [ "$got_folder" != "$FOLDER_UID" ]; then
  say "REJECT: read-back folder '$got_folder' is not the attempt folder '$FOLDER_UID'"; exit 1
fi
case "$got_expr" in
  *"$RUN_ID"*) ;;
  *) say "REJECT: the saved query does not carry this attempt's run id '$RUN_ID'"; exit 1 ;;
esac
say "OK: dashboard '$got_title' (uid $DASH_UID) is in folder $FOLDER_UID with its saved query for run $RUN_ID, and reads back"
