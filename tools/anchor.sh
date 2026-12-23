#!/usr/bin/env bash
# The anchor for the exact-match verdict.
#
# The verdict compares the responder's answer with the stream. Both sides have to be the last
# N lines at the SAME instant, or the comparison is between two snapshots taken at different
# times and any line ingested in between shifts the window. On 51219906508 that is exactly what
# happened: the audit's snapshot at the challenge instant did not yet contain the canary line,
# the owner read a second later and did contain it, the windows differed by one line, and the
# run failed with received_lines=0 for a reason that was not the responder's.
#
# This function is the only place the comparison set is produced, it holds no state between
# calls, and it fails closed: a query that does not return means the caller must not verdict.
# It was a global flag once, set on the first cycle and never reset, so cycle 2 of a 900 s run
# silently went back to the challenge-time snapshot. A per-cycle function cannot inherit that.
#
# usage: anchor_expected <cts_ns> <last_n> <source>...   -> JSON on stdout
#        exit 0 and the set, or exit 1 with a line on stderr naming the source that failed.
# requires: loki_last_lines (tools/loki.sh) and jq.

anchor_expected() {
  local cts="${1:-}" n="${2:-}"
  shift 2 || true
  if [ -z "$cts" ] || [ -z "$n" ] || [ "$#" -eq 0 ]; then
    echo "ANCHOR REJECT: usage: anchor_expected <cts_ns> <last_n> <source>..." >&2
    return 2
  fi
  local out='{}' src e
  for src in "$@"; do
    if ! e=$(loki_last_lines "$src" "$((cts + 1))" "$n" "/tmp/audit-exp-anchored-$src.json"); then
      echo "ANCHOR QUERY FAILED source=$src challenge_ts_ns=$cts last_n=$n" >&2
      return 1
    fi
    if ! out=$(jq -c --arg s "$src" --argjson v "$e" '. + {($s): $v}' <<<"$out"); then
      echo "ANCHOR REJECT: could not assemble the set for source=$src" >&2
      return 1
    fi
  done
  printf '%s\n' "$out"
}
