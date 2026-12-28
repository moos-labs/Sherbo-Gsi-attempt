#!/usr/bin/env bash
# #456 idle-PR watcher: deterministic, LLM-free. Polls open PRs and
# wakes when a head is idle >15m with required checks red or
# green-unmerged. Versioned here; hook gsi-idle-pr-watch runs this
# script. Made-to-fail controls: test_idle_pr_watch_456_exact in
# tools/test_tools.py.
#
# Idle clock is the head commit time / required-check completion,
# never PR updated_at: a comment or label cannot mask an idle head.
# Red is every non-success terminal conclusion (failure, cancelled,
# timed_out, action_required, startup_failure, stale). Green needs
# BOTH required checks present and successful; a missing or skipped
# required check, or any fetch failure, is a blind wake, never
# silent. Dry runs (HATCH_HOOK_DRY_RUN=1) never write dedupe state.
# A head stuck with required checks running >45m wakes as stuck.
set -uo pipefail
if [ -n "${HATCH_HOOK_RUNTIME:-}" ]; then
  # shellcheck disable=SC1090
  source "$HATCH_HOOK_RUNTIME"
else
  wake() { echo "WAKE $1"; }
  silent() { echo "SILENT $1"; }
  log() { :; }
fi
STATE="${IDLE_WATCH_STATE:-${HATCH_HOOK_STATE_DIR:-/tmp}/alerted.txt}"
mkdir -p "$(dirname "$STATE")"
touch "$STATE"
NOW="${IDLE_WATCH_NOW:-$(date -u +%s)}"
DRY=0
[ "${HATCH_HOOK_DRY_RUN:-0}" = "1" ] && DRY=1
REPO="moos-labs/Sherbo-Gsi-attempt"

fetch() { # $1 api path, $2 fixture filename
  if [ -n "${IDLE_WATCH_FIXTURE_DIR:-}" ]; then
    cat "$IDLE_WATCH_FIXTURE_DIR/$2" 2>/dev/null
  else
    python3 "$HOME/workspace/custom-connectors/custom.github/bin/github_api.py" \
      get "$1" 2>/dev/null
  fi
}
seen() { grep -qx "$1" "$STATE"; }
record() { [ "$DRY" = "1" ] || echo "$1" >> "$STATE"; }

PRS=$(fetch "/repos/$REPO/pulls?state=open&per_page=20" "pulls.json" || echo "")
if [ -z "$PRS" ] || ! echo "$PRS" | jq -e 'type=="array"' >/dev/null 2>&1; then
  key="blind:$((NOW / 1800))"
  if seen "$key"; then
    silent "blind, already alerted this half hour" '{}'
  else
    record "$key"
    wake "GSI idle-PR watch BLIND: GitHub fetch failed, cannot verify idle PRs" '{"blind":true}'
  fi
  exit 0
fi

ALERTS=""
while IFS=$'\t' read -r num head; do
  [ -z "$num" ] && continue
  commit=$(fetch "/repos/$REPO/commits/$head" "commit-$head.json" || echo "")
  commit_date=$(echo "$commit" | jq -r '.commit.committer.date // empty' 2>/dev/null)
  if [ -z "$commit_date" ]; then
    verdict="blind"; idle=0
  else
    commit_epoch=$(date -u -d "$commit_date" +%s)
    checks=$(fetch "/repos/$REPO/commits/$head/check-runs?per_page=50" \
      "checks-$head.json" || echo "")
    if [ -z "$checks" ] || ! echo "$checks" | jq -e '.check_runs|type=="array"' >/dev/null 2>&1; then
      verdict="blind"
      idle=$(( (NOW - commit_epoch) / 60 ))
    else
      read -r verdict latest_done < <(echo "$checks" | jq -r '
        [.check_runs[]? | select(.name=="fixtures" or .name=="governance")] as $req
        | (["fixtures","governance"] | map(. as $n
            | [$req[] | select(.name==$n)]
            | sort_by([(.completed_at // .started_at // ""), (.id // 0)])
            | last)) as $latest
        | (if any($latest[]; . == null) then "blind"
           elif any($latest[]; .status != "completed") then "running"
           elif any($latest[]; .conclusion as $c
                  | ["failure","cancelled","timed_out","action_required",
                     "startup_failure","stale"] | index($c)) then "red"
           elif all($latest[]; .conclusion == "success") then "green"
           else "blind" end)
          + "\t"
          + ([$latest[] | .completed_at // empty] | max // "")')
      if [ "$verdict" = "running" ]; then
        idle=$(( (NOW - commit_epoch) / 60 ))
        if [ "$idle" -gt 45 ]; then verdict="stuck"; else continue; fi
      else
        activity=$commit_epoch
        if [ -n "$latest_done" ]; then
          done_epoch=$(date -u -d "$latest_done" +%s)
          [ "$done_epoch" -gt "$activity" ] && activity=$done_epoch
        fi
        idle=$(( (NOW - activity) / 60 ))
      fi
    fi
  fi
  [ "$idle" -le 15 ] && [ "$verdict" != "blind" ] && continue
  [ "$verdict" = "blind" ] && [ "$idle" -le 15 ] && [ "$idle" -ne 0 ] && continue
  key="$num:$head:$verdict"
  if ! seen "$key"; then
    record "$key"
    ALERTS="$ALERTS PR#$num $verdict idle=${idle}m head=${head:0:8};"
  fi
done < <(echo "$PRS" | jq -r '.[] | [.number, .head.sha] | @tsv')

if [ -n "$ALERTS" ]; then
  wake "GSI idle PR alarm:$ALERTS" "{\"alerts\":\"$ALERTS\"}"
else
  silent "no idle red/green PR over 15m" '{}'
fi
