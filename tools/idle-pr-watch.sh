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
NOW="${IDLE_WATCH_NOW:-$(date -u +%s)}"
DRY=0
[ "${HATCH_HOOK_DRY_RUN:-0}" = "1" ] && DRY=1
if [ "$DRY" != "1" ]; then
  mkdir -p "$(dirname "$STATE")"
  touch "$STATE"
fi
REPO="moos-labs/Sherbo-Gsi-attempt"

fetch() { # $1 api path, $2 fixture filename
  if [ -n "${IDLE_WATCH_FIXTURE_DIR:-}" ]; then
    cat "$IDLE_WATCH_FIXTURE_DIR/$2" 2>/dev/null
  else
    python3 "$HOME/workspace/custom-connectors/custom.github/bin/github_api.py" \
      get "$1" 2>/dev/null
  fi
}
seen() { [ -f "$STATE" ] && grep -qx "$1" "$STATE"; }
record() { [ "$DRY" = "1" ] || echo "$1" >> "$STATE"; }

PRS="[]"; page=1
while :; do
  if [ "$page" -eq 1 ]; then fixture="pulls.json"; else fixture="pulls-$page.json"; fi
  batch=$(fetch "/repos/$REPO/pulls?state=open&per_page=100&page=$page" "$fixture" || echo "")
  if [ -z "$batch" ] || ! echo "$batch" | jq -e 'type=="array"' >/dev/null 2>&1; then
    # fixture mode: absent later page is the end; page 1 absent or
    # any live fetch failure is blind
    if [ -n "${IDLE_WATCH_FIXTURE_DIR:-}" ] && [ "$page" -gt 1 ]; then break; fi
    PRS=""; break
  fi
  PRS=$(printf '%s\n%s\n' "$PRS" "$batch" | jq -s 'add')
  [ "$(echo "$batch" | jq 'length')" -lt 100 ] && break
  page=$((page + 1))
done
if [ -z "$PRS" ]; then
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
    verdict="blind-fetch"; idle=0
  else
    commit_epoch=$(date -u -d "$commit_date" +%s)
    checks=$(fetch "/repos/$REPO/commits/$head/check-runs?per_page=50" \
      "checks-$head.json" || echo "")
    if [ -z "$checks" ] || ! echo "$checks" | jq -e '.check_runs|type=="array"' >/dev/null 2>&1; then
      verdict="blind-fetch"
      idle=$(( (NOW - commit_epoch) / 60 ))
    else
      read -r verdict latest_done running_since < <(echo "$checks" | jq -r '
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
          + "\t"
          + ([$latest[] | .completed_at // empty] | max // "")
          + "\t"
          + ([$latest[] | select(. != null and .status != "completed")
              | .started_at // empty] | min // "")')
      if [ "$verdict" = "running" ]; then
        if [ -n "$running_since" ]; then
          idle=$(( (NOW - $(date -u -d "$running_since" +%s)) / 60 ))
        else
          idle=$(( (NOW - commit_epoch) / 60 ))
        fi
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
  if [ "$verdict" = "blind-fetch" ]; then verdict="blind"
  elif [ "$idle" -le 15 ]; then continue; fi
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
