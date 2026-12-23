#!/usr/bin/env bash
# Planted lines: a line written by the run itself, so that "the source never emitted" and "the
# source emitted and the pipeline lost it" stop looking the same at the audit.
#
# Two paths, and the label says which one wrote the line:
#   planted@source  written by the source writer inside this workflow, through seq_claim, on the
#                   same chain and the same lock as the heartbeats and the log tee;
#   planted@stream  written straight to Grafana, not through that writer.
# The label is at LINE START and is parsed as a SHAPE, not as a word: a line that starts with the
# token but does not carry the required fields is MALFORMED, and malformed is counted and gating.
# A line whose text merely contains the token is not planted at all. The shape is the anchor.
#
# Required fields after the label: run=<id> kind=<heartbeat|challenge|result> mono=<digits>
# then " text=" and the free text last.
#
# usage: plant.sh <source|stream> <run-id> <kind> <text>

set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
. "$HERE/loki.sh"
. "$HERE/pins.sh"
. "$HERE/seq-claim.sh"

SOURCE=github-runner
PLANT_LABEL_RE='^planted@(source|stream) run=[^ ]+ kind=(heartbeat|challenge|result) mono=[0-9]+ text='

plant_line() { # <source|stream> <run> <kind> <text>
  local path="$1" run="$2" kind="$3" text="$4" mono
  mono=$(date +%s%N)
  case "$path" in
    source|stream) printf 'planted@%s run=%s kind=%s mono=%s text=%s\n' "$path" "$run" "$kind" "$mono" "$text" ;;
    *) echo "REJECT: plant path '$path' is not source or stream" >&2; return 2 ;;
  esac
}

plant_emit() { # <source|stream> <run> <kind> <text>
  local path="$1" run="$2" kind="$3" text="$4" line claimed
  line=$(plant_line "$path" "$run" "$kind" "$text") || return 1
  case "$path" in
    source)
      # the same claim function and lock as every other writer: one chain, not a second counter
      if ! claimed=$(seq_claim producer "$line" 0 ""); then
        echo "REJECT: planted@source could not claim a seq"
        return 1
      fi
      if ! loki_push "$SOURCE" "$claimed" /tmp/plant-push.out >>/tmp/plant-push.txt 2>&1; then
        echo "REJECT: planted@source could not be written to source '$SOURCE'"
        return 1
      fi
      ;;
    stream)
      # straight to Grafana, no seq: this path deliberately does not go through the writer
      if ! loki_push "$SOURCE" "$line" /tmp/plant-push.out >>/tmp/plant-push.txt 2>&1; then
        echo "REJECT: planted@stream could not be written to Grafana"
        return 1
      fi
      ;;
  esac
  printf '%s\n' "$line"
}

# plant_classify <file> -> "source=<n> stream=<n> malformed=<n> observed=<source|stream|both|none>"
plant_classify() {
  local f="$1"
  awk -v re="$PLANT_LABEL_RE" '
    $0 ~ re { if ($0 ~ /^planted@source /) s++; else t++; next }
    /^planted@/ { bad++; next }
    END { printf "source=%d stream=%d malformed=%d\n", s+0, t+0, bad+0 }
  ' "$f" | {
    read -r s t b
    obs=none
    [ "${s#source=}" -gt 0 ] 2>/dev/null && obs=source
    [ "${t#stream=}" -gt 0 ] 2>/dev/null && { [ "$obs" = source ] && obs=both || obs=stream; }
    printf '%s %s %s observed=%s\n' "$s" "$t" "$b" "$obs"
  }
}
