#!/usr/bin/env bash
# Ship a step's own page from the runner's _diag directory to Grafana, as a SECOND capture of
# the same lines the log tee already carries.
#
# Why a second capture: the log tee writes what the step's stdout produced, through the tee's
# own process. A tee that drops or holds lines is invisible to itself. The runner's page file is
# written by the runner, from the same bytes, before the tee sees them - so the two captures can
# be compared, and a broken tee shows up as a difference between them instead of as silence.
#
# What the probe established, and why the code is shaped this way (run 51219935380, job
# 158207181839):
#   - pages are per step: one file per step, named <job-guid>_<step-guid>_1.log;
#   - a page carries the step's script echo AND its output, and no ##[group] markers, no runner
#     preamble and no ##[error] annotation;
#   - every line in a page is prefixed with the runner's timestamp, and that prefix is NOT the
#     same string as the job log's prefix for the same line: 2026-12-23T01:36:20.6552403Z in the
#     page against 2026-12-23T01:36:20.6552447Z in the job log, 44 microseconds apart. An
#     unstripped comparison reads 0 of 20 identical. The strip is therefore in the code, below,
#     not in a note;
#   - the step that READS the pages has a page of its own, and it contains the quoted page lines
#     it printed. Shipping or matching that page would count those lines twice, so that step is
#     excluded by name.
#
# The chain: every shipped line goes through tools/seq-claim.sh, the same function and the same
# lock the heartbeat writer and the log tee use. One claim function, one lock, one chain - or no
# seq at all. A second writer with its own counter is how two writers silently fork a chain.
#
# usage: diag-tail.sh <run-id> <step-name> [pages-dir]
#        prints one line per shipped page line, and a summary line, on stdout.
# exit 0 = shipped or nothing to ship; 1 = a page existed and could not be shipped.

set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
. "$HERE/loki.sh"
. "$HERE/pins.sh"
. "$HERE/seq-claim.sh"

SOURCE=diag-pages
# the step that reads the pages must not ship its own page: it contains the quoted page lines
MEASUREMENT_STEP=prove-diag-pages

# strip the runner's timestamp prefix and any ANSI colour, which is the only difference between
# a page line and the job log line for the same content
diag_strip() { sed -E 's/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z ?//; s/\x1b\[[0-9;]*m//g'; }

diag_pages_dir() {
  local d
  for d in /home/runner/actions-runner/extracted/_diag/pages \
           "${RUNNER_WORKSPACE:-/nonexistent}/../_diag/pages" \
           "${RUNNER_TEMP:-/nonexistent}/_diag/pages" \
           /opt/actions-runner/_diag/pages ; do
    [ -d "$d" ] && { printf '%s\n' "$d"; return 0; }
  done
  return 1
}

# the page that belongs to a step, chosen by CONTENT and not by position: the page that carries
# this step's own banner. A page picked by mtime would pick whichever step wrote last.
diag_page_for_step() { # <pages-dir> <step>
  local dir="$1" step="$2" f
  for f in "$dir"/*_1.log; do
    [ -f "$f" ] || continue
    # NOT `grep -q`: under `set -o pipefail` grep exits on the first match, the stripper upstream
    # gets SIGPIPE (141), and the pipeline reports failure - so a page that DOES carry the banner is
    # reported as `no-page-for-step`. It is page-size dependent, because a small page's stripper
    # finishes before grep exits and a large one's does not: measured on a 20,001-line page, the
    # `grep -q` form failed 3 of 3 and this form found the page 3 of 3. That is the capture failure
    # that appeared once at 02:44:54Z and then passed four times, and the losing side is the big
    # page - the page this capture exists for. `>/dev/null` instead of `-q` makes grep read it all.
    if diag_strip < "$f" | grep -xF "STEP $step" >/dev/null; then printf '%s\n' "$f"; return 0; fi
  done
  return 1
}

diag_tail_ship() { # <run-id> <step> [pages-dir]
  local run="$1" step="$2" dir="${3:-}"
  if [ -z "$dir" ]; then
    if ! dir=$(diag_pages_dir); then
      # fail closed: a missing pages directory means this runner does not have the capture, and
      # a capture that cannot be taken must not read as one that was taken and agreed
      echo "DIAG TAIL FAILED no-pages-dir step=$step run=$run"
      return 1
    fi
  fi
  if [ "$step" = "$MEASUREMENT_STEP" ]; then
    echo "DIAG TAIL excluded step=$step reason=the-page-of-the-measurement-contains-the-lines-it-quoted"
    return 0
  fi
  local page
  if ! page=$(diag_page_for_step "$dir" "$step"); then
    # measured on 51222088260: the page for run-audit-cycles was absent when the next step read
    # for it. That is a failure of the capture, not a quiet zero.
    echo "DIAG TAIL FAILED no-page-for-step step=$step run=$run dir=$dir"
    return 1
  fi
  # The made-to-fail shape of this capture. Armed only by the declared control, so a normal run
  # cannot be made to lose its pages by an environment variable, and it ships nothing while
  # saying so - a break that ships a truncated set would be indistinguishable from a page that
  # was still being written.
  if [ "${DIAG_TAIL_BROKEN:-}" = "1" ]; then
    if [ "${AUDIT_CONTROL:-}" != "diag-tail-broken" ]; then
      echo "REJECT: DIAG_TAIL_BROKEN is set but the declared control is '${AUDIT_CONTROL:-}'"
      echo "REJECT: breaking the pages capture is a control-only input, and only diag-tail-broken may arm it"
      return 1
    fi
    echo "DIAG TAIL BROKEN armed=yes control=$AUDIT_CONTROL page=$(basename "$page") shipped=0 reason=the-capture-was-armed-off"
    return 0
  fi
  diag_tail_ship_page "$run" "$step" "$page"
}

# one page, already chosen. Split out so the all-pages path ships a page through exactly the same
# code as the single-step path: a second shipping loop would be a second thing to prove.
diag_tail_ship_page() { # <run> <step> <page>
  local run="$1" step="$2" page="$3"
  local n=0 shipped=0 empty_n=0 chunks=0 line claimed
  # The transport is batched and the seqs are not: one claim per line through the one claim
  # function, then one POST per chunk. The first version POSTed per line, which made the capture
  # linear in page size - a 700-line page cost 175-350 s of round trips and hit the 180 s bound on
  # every run, so the pages cross-check could never pass. Measured on run 51228263286: both
  # diag-tail invocations printed their page line and then timed out at bound_s=180.
  local chunk="${DIAG_TAIL_CHUNK:-200}"
  local -a batch=()
  echo "DIAG TAIL page=$(basename "$page") step=$step run=$run chunk=$chunk"
  flush_batch() {
    [ "${#batch[@]}" -gt 0 ] || return 0
    # The cause goes to the job log. Writing it only to /tmp/diag-tail-push.txt is how the same
    # failure on head b9f1610 (run 51231847740, step 3) reached the log with no diagnosis at all:
    # the http code, the deadline that fired and the attempt count were in a file nobody reads.
    local push_out
    if ! push_out=$(loki_push_batch "$SOURCE" /tmp/diag-tail-push.out "${batch[@]}" 2>&1); then
      printf '%s\n' "$push_out" | sed 's/^/LOKI PUSH FAILED /' >>/tmp/diag-tail-push.txt
      printf '%s\n' "$push_out" | sed 's/^/LOKI PUSH FAILED /'
      echo "REJECT: diag-tail could not write chunk $((chunks + 1)) of step=$step to source '$SOURCE'"
      return 1
    fi
    printf '%s\n' "$push_out" >>/tmp/diag-tail-push.txt
    chunks=$((chunks + 1))
    shipped=$((shipped + ${#batch[@]}))
    batch=()
  }
  while IFS= read -r line || [ -n "$line" ]; do
    n=$((n + 1))
    # An empty line is SHIPPED, not skipped. Skipping it was a silent exception: the job log
    # keeps its empty lines, so a skipped one reads as a line the stream lost, and a reader
    # cannot tell "there was no line" from "the capture dropped one". It is counted by name on
    # the summary line instead, so the count is visible without the line being hidden.
    if [ -z "$line" ]; then empty_n=$((empty_n + 1)); fi
    if ! claimed=$(seq_claim producer "LOG source=$SOURCE run=$run step=$step" 0 " text=$line"); then
      echo "REJECT: diag-tail could not claim a seq for page line $n of step=$step"
      return 1
    fi
    batch+=("$claimed")
    if [ "${#batch[@]}" -ge "$chunk" ]; then
      flush_batch || return 1
    fi
  done < <(diag_strip < "$page")
  flush_batch || return 1
  # A capture that read nothing produced nothing, and printing shipped=0 with a zero exit is the
  # shape this audit exists to catch: a path that does zero work and completes. A real page is never
  # empty - the runner writes the step's own echo into it - so an empty page is a failed capture.
  if [ "$n" -eq 0 ]; then
    echo "DIAG TAIL FAILED reason=page-was-empty step=$step run=$run source=$SOURCE page=$(basename "$page")"
    return 1
  fi
  echo "DIAG TAIL shipped=$shipped read=$n empty_line=$empty_n step=$step run=$run source=$SOURCE chunks=$chunks chunk_size=$chunk"
  return 0
}


# The step a page belongs to, from the page itself: our own banner when the step printed one, and
# the runner's echo of an action's run line when it did not. An action page has no STEP banner -
# actions are not our scripts - so its name comes from the `Run <action>` line the runner writes
# first. That is attribution from the artifact, not from position.
diag_step_name() { # <page>
  local f="$1" n runs
  # `head -1` closes the pipe early, which is the same SIGPIPE-under-pipefail shape as the lookup
  # above. Read the whole page once, then take the first line in the shell.
  n=$(diag_strip < "$f" | sed -n 's/^STEP \(.*\)$/\1/p')
  n=${n%%$'\n'*}
  if [ -n "$n" ]; then printf '%s\n' "$n"; return 0; fi
  runs=$(diag_strip < "$f" | sed -n 's/^Run \(.*\)$/\1/p')
  printf '%s\n' "${runs%%$'\n'*}"
}

# Every page in the directory except the measurement step's. The action steps are the point:
# their output is in the job log like any other line, so it is unattributed until something
# captures it, and the page is the only capture that exists during the run.
diag_tail_ship_all() { # <run> [pages-dir]
  local run="$1" dir="${2:-}" f name pages=0 shipped_pages=0 excluded=0 rc=0
  if [ -z "$dir" ]; then
    if ! dir=$(diag_pages_dir); then
      echo "DIAG TAIL FAILED no-pages-dir step=all run=$run"
      return 1
    fi
  fi
  for f in "$dir"/*_1.log; do
    [ -f "$f" ] || continue
    name=$(diag_step_name "$f")
    if [ -z "$name" ]; then
      echo "DIAG TAIL FAILED no-step-name-for-page page=$(basename "$f") run=$run"
      rc=1
      continue
    fi
    pages=$((pages + 1))
    if [ "$name" = "$MEASUREMENT_STEP" ]; then
      echo "DIAG TAIL excluded step=$name reason=the-page-of-the-measurement-contains-the-lines-it-quoted"
      excluded=$((excluded + 1))
      continue
    fi
    diag_tail_ship_page "$run" "$name" "$f" || rc=1
    shipped_pages=$((shipped_pages + 1))
  done
  echo "DIAG TAIL ALL run=$run pages=$pages shipped_pages=$shipped_pages excluded=$excluded dir=$dir"
  return "$rc"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  RUN_ID="${1:-}"; STEP="${2:-}"; DIR="${3:-}"
  if [ -z "$RUN_ID" ] || [ -z "$STEP" ]; then
    echo "REJECT: usage: diag-tail.sh <run-id> <step-name|--all> [pages-dir]"
    exit 2
  fi
  if [ "$STEP" = "--all" ]; then
    diag_tail_ship_all "$RUN_ID" "$DIR"
    exit $?
  fi
  diag_tail_ship "$RUN_ID" "$STEP" "$DIR"
fi
