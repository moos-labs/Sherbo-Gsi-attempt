#!/usr/bin/env bash
# Take the pages out of the runner as an artifact, under a bound.
#
# Why a bound: the diag step in two runs (51223346350, 51223254508) never finished and the job had
# no timeout, so the run sat in_progress until the platform killed it with no verdict at all. A
# proof step that can hang forever is fail-open by delay. The step that calls this wraps it in
# `timeout`, and the job carries timeout-minutes as a backstop; a hang then produces a named red
# inside the bound instead of a silent stall.
#
# usage: pages-snapshot.sh <pages-dir> <artifact-dir> <snapshot-file>
set -uo pipefail

PAGES_HANG="${PAGES_HANG:-}"
AUDIT_CONTROL="${AUDIT_CONTROL:-}"

if [ -n "$PAGES_HANG" ] && [ "$AUDIT_CONTROL" != "diag-hang" ]; then
  echo "REJECT: PAGES_HANG is set but the declared control is '$AUDIT_CONTROL'"
  echo "REJECT: making the pages step hang is a control-only input, and only diag-hang may arm it"
  exit 1
fi

DIR="${1:-}"; ART="${2:-}"; SNAP="${3:-}"
if [ -z "$DIR" ] || [ -z "$ART" ] || [ -z "$SNAP" ]; then
  echo "REJECT: usage: pages-snapshot.sh <pages-dir> <artifact-dir> <snapshot-file>"
  exit 2
fi
if [ ! -d "$DIR" ]; then
  echo "PAGES SNAPSHOT reason=no-pages-dir dir=$DIR"
  exit 1
fi

# the made-to-fail: the step hangs, and the bound around it is what produces the verdict
if [ "$PAGES_HANG" = "1" ]; then
  echo "PAGES SNAPSHOT hanging on purpose control=$AUDIT_CONTROL"
  sleep 600
fi

mkdir -p "$ART"
cp -a "$DIR"/. "$ART"/ 2>/dev/null || true
: > "$SNAP"
for f in "$DIR"/*_1.log; do
  [ -f "$f" ] || continue
  printf '%s bytes=%s lines=%s\n' "$(basename "$f")" "$(wc -c < "$f" | tr -d ' ')" "$(wc -l < "$f" | tr -d ' ')" >> "$SNAP"
done
echo "PAGES SNAPSHOT dir=$DIR pages=$(wc -l < "$SNAP" | tr -d ' ') artifact=$ART"
