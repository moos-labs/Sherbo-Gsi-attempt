#!/usr/bin/env bash
# Name the lines the stream does not carry, instead of only counting them.
#
# This exists because the first version of this print walked both files index by index and
# printed the compared side's line wherever the two disagreed AT THAT INDEX. One shift then
# makes every following line read as missing, so on run 51217462445 it reported 57 missing
# lines in a job log that contained all 57 of them. A print that names the wrong lines is the
# same defect as a check that reports success without doing the thing: it is read as evidence.
#
# The comparison here is the multiset difference - for each distinct line, the copies the
# compared side holds beyond the copies the stream holds - which is the same fact `uncovered`
# counts in tools/log-proof.sh. Each printed line carries both counts, so a line the stream
# never carried (in-stream=0) reads differently from a line the compared side printed twice
# (in-compared=2 in-stream=1). Order is a separate fact and stays with `identical`.
#
# usage: missing_lines_report <compared-file> <stream-file> <lines-compared> <uncovered> <mismatched>
# exit: always 0 - this reports, it does not decide. The verdict is log-proof.sh's.

missing_lines_report() {
  local compared="${1:-}" stream="${2:-}" n_compared="${3:-0}" uncovered="${4:-0}" mismatched="${5:-0}"
  if [ -z "$compared" ] || [ ! -f "$compared" ]; then
    echo "RUNNER LOG PROOF MISSING count=n/a (the compared capture ${compared:-<none>} is not on disk, so the lines cannot be named)"
    return 0
  fi
  if [ "${n_compared:-0}" -eq 0 ] 2>/dev/null; then
    echo "RUNNER LOG PROOF MISSING count=n/a (the compared capture is empty, so there is no line to name)"
    return 0
  fi
  local out copies miss_n
  out=$(mktemp)
  copies=$(mktemp)
  # the compared side is the first file, so an empty stream cannot be mistaken for it:
  # NR==FNR makes the first file the reference, and every line of the second one is a count.
  awk -v copies_out="$copies" '
    NR==FNR { loc[$0]++; if (!($0 in order)) { order[$0]=++n; ord[n]=$0 }; next }
    { str[$0]++ }
    END {
      for (i=1;i<=n;i++) {
        k=ord[i]
        if (loc[k] > (str[k]+0)) { printf "[in-compared=%d in-stream=%d] %s\n", loc[k], str[k]+0, k; c += loc[k] - (str[k]+0) }
      }
      printf "%d\n", c+0 > copies_out
    }
  ' "$compared" "$stream" > "$out" 2>/dev/null
  miss_n=$(wc -l < "$out" | tr -d ' ')
  local miss_copies
  miss_copies=$(tr -d '[:space:]' < "$copies" 2>/dev/null); miss_copies=${miss_copies:-0}
  if [ "${miss_n:-0}" -gt 0 ]; then
    echo "RUNNER LOG PROOF MISSING count=$miss_n distinct lines, $miss_copies copies short (first 10, in order)"
    # a printed line that carries ##[ anywhere in it is read by the runner as a workflow
    # command, not as text: the proof line that named the annotation pattern in full was
    # swallowed on 51219368141 and reached the job log as an annotation tail. Printing a
    # missing line must not hand the runner a command, so the sequence is broken when printed.
    head -10 "$out" | sed -e 's/^/RUNNER LOG PROOF MISSING /' -e 's/##\[/## [/g'
    # two measures of one fact: if they disagree, neither number can be read as the fact
    [ "$miss_copies" = "$uncovered" ] || echo "RUNNER LOG PROOF MISSING copies=$miss_copies disagrees with uncovered=$uncovered - the two measures of the same difference do not match"
  else
    echo "RUNNER LOG PROOF MISSING count=0 (the stream carries every line; identical=false is order alone, positions_differ=$mismatched)"
  fi
  rm -f "$out" "$copies"
  return 0
}
