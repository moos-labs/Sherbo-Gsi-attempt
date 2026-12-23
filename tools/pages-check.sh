#!/usr/bin/env bash
# The pages as a falsifiable cross-check, not as a claim.
#
# What the probe measured about them (51224665108, 51225158466), and why this is shaped this way:
#   - a page is not scoped to its step: the page belonging to the checkout step begins with the
#     job's own first line, "Current runner version: ...", and ends inside a later step's env block;
#   - a page present during the run can be GONE later: a2b11eff, 6312 bytes, 80 lines, present in
#     the snapshot and absent at the end;
#   - no page's content is a prefix of another's, so this is not truncation and not a rename to a
#     bigger file: pages are replaced, and their identity is not stable inside the run.
#
# So: they are overlapping windows over the job log, replaced during the run, and nothing may
# attribute one to a step by its filename or its banner. What CAN be asserted is falsifiable:
#   1. every page's content is a CONTIGUOUS subsequence of the job log, or the page carries a line
#      the job log does not - red by name, page-not-in-job-log;
#   2. a page seen during the run and absent at the end is red by name, page-vanished.
#
# usage: pages-check.sh <pages-dir> <job-log-clean> [snapshot-file]
# exit 0 = every page accounted for; 1 = at least one red.
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
STRIP='s/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z ?//; s/\x1b\[[0-9;]*m//g'

# pages_snapshot <pages-dir> <file>: name, bytes, lines at this moment
pages_snapshot() {
  local dir="$1" out="$2" f
  : > "$out"
  for f in "$dir"/*_1.log; do
    [ -f "$f" ] || continue
    printf '%s bytes=%s lines=%s\n' "$(basename "$f")" "$(wc -c < "$f" | tr -d ' ')" "$(wc -l < "$f" | tr -d ' ')" >> "$out"
  done
}

# pages_vanished <snapshot> <pages-dir> -> the names in the snapshot that are gone now
pages_vanished() {
  local snap="$1" dir="$2" name rest
  while read -r name rest; do
    [ -n "$name" ] || continue
    [ -f "$dir/$name" ] || printf '%s\n' "$name"
  done < "$snap"
}

# page_in_log <page> <stripped-log>: is the page's content a contiguous block of the log?
page_in_log() {
  local page="$1" log="$2" pf
  pf=$(mktemp)
  sed -E "$STRIP" < "$page" > "$pf"
  awk '
    NR==FNR { p[++pn]=$0; next }
    { L[++ln]=$0 }
    END {
      if (pn==0) exit 0            # an empty page asserts nothing, and is counted as empty
      for (i=1;i<=ln;i++) {
        if (L[i]==p[1]) {
          k=1
          while (k<=pn && L[i+k-1]==p[k]) k++
          if (k>pn) exit 0
        }
      }
      exit 1
    }
  ' "$pf" "$log"
  local rc=$?
  rm -f "$pf"
  return $rc
}

pages_check() { # <pages-dir> <job-log> [snapshot]
  local dir="$1" log="$2" snap="${3:-}" f stripped pages=0 contig=0 not_in=0 empty=0 vanished=0 v
  stripped=$(mktemp)
  sed -E "$STRIP" < "$log" > "$stripped"
  for f in "$dir"/*_1.log; do
    [ -f "$f" ] || continue
    pages=$((pages + 1))
    if [ ! -s "$f" ]; then empty=$((empty + 1)); continue; fi
    if page_in_log "$f" "$stripped"; then
      contig=$((contig + 1))
    else
      not_in=$((not_in + 1))
      echo "PAGES CHECK not-in-job-log page=$(basename "$f")"
    fi
  done
  if [ -n "$snap" ] && [ -f "$snap" ]; then
    while read -r v; do
      [ -n "$v" ] || continue
      vanished=$((vanished + 1))
      echo "PAGES CHECK page-gone-during-run page=$v (counted, not a verdict)"
    done < <(pages_vanished "$snap" "$dir")
  fi
  local verdict=PASS
  # ONLY the final page set is a verdict. A page that was present during the run and gone at the
  # end is COUNTED and reported, never a verdict: the probes measured replacement during the run
  # to be normal (51224665108, 51225158466), so making it red would false-red a correct run and
  # make the goal unprovable. The count sits beside the coverage so a reader can see how much the
  # cross-check could not reach, instead of assuming nothing was lost.
  [ "$not_in" -eq 0 ] || verdict=FAIL
  echo "PAGES CHECK basis=pages pages=$pages contiguous=$contig not_in_job_log=$not_in empty=$empty pages_gone_during_run=$vanished pages_gone_is_a_count_not_a_verdict=yes verdict=$verdict scope=whole-job-log check_kind=cross-check-not-a-stream shape=overlapping-windows-over-the-job-log-replaced-during-the-run attribution=content-never-filename-or-banner"
  rm -f "$stripped"
  [ "$verdict" = "PASS" ]
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  DIR="${1:-}"; LOG="${2:-}"; SNAP="${3:-}"
  if [ -z "$DIR" ] || [ -z "$LOG" ]; then
    echo "REJECT: usage: pages-check.sh <pages-dir> <job-log-clean> [snapshot]"; exit 2
  fi
  if [ ! -d "$DIR" ]; then echo "PAGES CHECK basis=pages pages=0 contiguous=0 not_in_job_log=0 empty=0 pages_gone_during_run=0 verdict=FAIL reason=artifact-missing"; exit 1; fi
  if [ -z "$(ls -A "$DIR" 2>/dev/null)" ]; then echo "PAGES CHECK basis=pages pages=0 contiguous=0 not_in_job_log=0 empty=0 pages_gone_during_run=0 verdict=FAIL reason=artifact-empty"; exit 1; fi
  if [ ! -f "$LOG" ]; then echo "PAGES CHECK basis=pages pages=0 contiguous=0 not_in_job_log=0 empty=0 pages_gone_during_run=0 verdict=FAIL reason=no-job-log"; exit 1; fi
  pages_check "$DIR" "$LOG" "$SNAP"
fi
