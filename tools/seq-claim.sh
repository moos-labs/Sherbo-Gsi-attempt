#!/usr/bin/env bash
# The one counter for a source stream: seq and off are claimed, the line is formatted and
# the offset advanced inside one critical section, and nothing else writes either field.
#
# Why this file exists. seq and off used to be process-local variables in
# tools/stream-writer.sh, which was right while one process wrote every line. The log tee
# (tools/log-tee.sh) makes two writers, and two writers with process-local counters both
# claim the same seq and both compute off from the same starting point: the chain would
# still look continuous while two lines shared a number, and the byte offset would point at
# the wrong place. Moos's ruling (2026-12-23 02:4x): one lock, held across the whole claim;
# both writers go through that one function and that one lock; nothing else writes seq or
# off.
#
# The seq is plain decimal and never zero-padded. Padding was considered, to make the line
# length invariant, and withdrawn: bash reads a leading zero as octal, so `000000000008` is
# either an error or eight, and a wire format that needs a parsing trick is a defect
# waiting for a red run. Nothing needs it. The line is formatted inside the same critical
# section that reads the counter, so the offset is computed from the line that was actually
# written rather than from an assumed length.
#
# LLM-free: plain bash, flock, awk.

# How long a writer waits for the lock before it fails by name. A writer that cannot take
# the lock must stop the run, never fall back to its own counter.
SEQ_LOCK_TIMEOUT_S="${SEQ_LOCK_TIMEOUT_S:-20}"

# The host's monotonic clock in microseconds. Both the producer and the verifier read
# liveness and latency off this field, so it is defined once, here, for every writer.
mono_us() { awk '{printf "%d", $1 * 1000000}' /proc/uptime 2>/dev/null || date +%s%N; }

# seq_state_path [source] -> where this source's counter lives. One file per source, so two
# sources can never share a chain. The source may contain a space ("log agent audit"), so
# the name is sanitised rather than used raw.
seq_state_path() {
  local s="${1:-${SOURCE:-}}"
  printf '/tmp/seq-%s.state' "$(printf '%s' "$s" | tr -c 'A-Za-z0-9._-' '_')"
}

# seq_reset [source] -> start this source's chain from nothing. Called by the producer
# before its first line, so a reused /tmp cannot hand a run an earlier run's counter.
seq_reset() {
  local st
  st=$(seq_state_path "${1:-}")
  rm -f "$st" "$st.lock"
}

# seq_claim <writer> <body-without-seq> [bump] [suffix]
#   prints the finished line on stdout, and sets SEQ and OFF to what was claimed.
#   bump is a control-only input: it claims a seq that skips ahead, which is how the
#   seq-gap control writes a shape-valid, chain-invalid line.
#   suffix is appended after writer=<writer>, for a shape whose free text must come last.
seq_claim() {
  local writer="$1" body="$2" bump="${3:-0}" suffix="${4:-}"
  local st lock fd seq=0 off=0 line
  st=$(seq_state_path)
  lock="$st.lock"

  # one lock, held from the read to the write. Everything the two writers must not
  # interleave on happens inside this block.
  exec {fd}>"$lock" || { printf 'REJECT: could not open the seq lock %s\n' "$lock" >&2; return 1; }
  if ! flock -x -w "$SEQ_LOCK_TIMEOUT_S" "$fd"; then
    printf 'REJECT: could not take the seq lock %s within %ss - refusing to write an unsequenced line\n' \
      "$lock" "$SEQ_LOCK_TIMEOUT_S" >&2
    exec {fd}>&-
    return 1
  fi

  if [ -s "$st" ]; then
    read -r seq off < "$st" || true
    # a state file that is not two plain decimal numbers is a corrupt chain: stop by name
    # rather than arithmetic on a guess
    case "${seq:-}" in
      ''|*[!0-9]*)
        printf 'REJECT: seq state %s holds seq=%s, which is not a plain decimal number\n' "$st" "${seq:-}" >&2
        flock -u "$fd"; exec {fd}>&-; return 1 ;;
    esac
    case "${off:-}" in
      ''|*[!0-9]*)
        printf 'REJECT: seq state %s holds off=%s, which is not a plain decimal number\n' "$st" "${off:-}" >&2
        flock -u "$fd"; exec {fd}>&-; return 1 ;;
    esac
    # the octal guard, stated as a rule: a leading zero on seq or off is refused by name.
    # It cannot happen from this function, and if it ever does, refusing is cheaper than
    # letting bash read base 8 out of it.
    if [ "${#seq}" -gt 1 ] && [ "${seq#0}" != "$seq" ]; then
      printf 'REJECT: seq state %s holds a zero-padded seq=%s - the chain is plain decimal, never padded\n' "$st" "$seq" >&2
      flock -u "$fd"; exec {fd}>&-; return 1
    fi
    if [ "${#off}" -gt 1 ] && [ "${off#0}" != "$off" ]; then
      printf 'REJECT: seq state %s holds a zero-padded off=%s - the chain is plain decimal, never padded\n' "$st" "$off" >&2
      flock -u "$fd"; exec {fd}>&-; return 1
    fi
  fi

  seq=$(( seq + 1 + bump ))
  line="$body seq=$seq off=$off mono=$(mono_us) writer=$writer$suffix"
  off=$(( off + ${#line} + 1 ))
  if ! printf '%s %s\n' "$seq" "$off" > "$st"; then
    printf 'REJECT: could not write the seq state %s\n' "$st" >&2
    flock -u "$fd"; exec {fd}>&-; return 1
  fi

  flock -u "$fd"
  exec {fd}>&-
  SEQ="$seq"; OFF="$off"
  printf '%s\n' "$line"
}
