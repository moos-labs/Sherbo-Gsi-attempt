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
T_PLANT_TMP=${T_PLANT_TMP:-/tmp/plant-fields}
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
  # ONE line, built once. The two paths differ in WHO writes it, not in what it says:
  #   source  prints the line and pushes nothing: the tee wraps the printed line and pushes it as
  #           text=<line>, so the bytes that reach the stream are the bytes that were printed.
  #   stream  pushes the line itself and prints nothing: nothing may print it, because a printed
  #           copy would also travel through the tee and the comparison would count it twice.
  # The fixture asserts both round-trips byte for byte, so the two can never drift apart.
  local path="$1" run="$2" kind="$3" text="$4" line
  line=$(plant_line "$path" "$run" "$kind" "$text") || return 1
  case "$path" in
    source)
      printf '%s\n' "$line"
      return 0
      ;;
    stream)
      # the cause reaches the job log, not only a file on the runner (tools/log-tee.sh:127 note)
      local push_out
      if ! push_out=$(loki_push "$SOURCE" "$line" /tmp/plant-push.out 2>&1); then
        printf '%s\n' "$push_out" | sed 's/^/LOKI PUSH FAILED /' >>/tmp/plant-push.txt
        printf '%s\n' "$push_out" | sed 's/^/LOKI PUSH FAILED /'
        echo "REJECT: planted@stream could not be written to source '$SOURCE'"
        return 1
      fi
      printf '%s\n' "$push_out" >>/tmp/plant-push.txt
      return 0
      ;;
    *)
      echo "REJECT: plant path '$path' is not source or stream"
      return 2
      ;;
  esac
}

# plant_classify <file> -> "source=<n> stream=<n> malformed=<n> observed=<source|stream|both|none>"
#
# The label is parsed as a SHAPE, not as a word: a line that starts with the token but does not
# carry the required fields is MALFORMED and is counted. A line whose text merely contains the
# token is not planted at all.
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

# plant_branch <run> <text>
#
# The branch path: a planted line pushed STRAIGHT to the stream, never printed. It carries the
# planted@stream label in its text, so it is excluded by name from the identity set and can be
# counted - and it is absent from the job log, which is the whole point: a line that is in the
# stream and not in the job log can only have got there without passing the tee.
#
# Why it is LOG-shaped rather than a raw planted@ line: the producer contract in
# tools/audit-cycle.sh stops the run on any shape it does not know, so a raw new shape in this
# source would kill every cycle before the branch could be observed. The shape is the contract's;
# the label is ours, and it is what the proof reads.
plant_branch() { # <run> <text>
  local run="$1" text="$2" line claimed
  line=$(plant_line stream "$run" heartbeat "$text") || return 1
  if ! claimed=$(seq_claim producer "LOG source=$SOURCE run=$run step=run-audit-cycles" 0 " text=$line"); then
    echo "REJECT: planted@stream could not claim a seq"
    return 1
  fi
  local push_out
  if ! push_out=$(loki_push "$SOURCE" "$claimed" /tmp/plant-push.out 2>&1); then
    printf '%s\n' "$push_out" | sed 's/^/LOKI PUSH FAILED /' >>/tmp/plant-push.txt
    printf '%s\n' "$push_out" | sed 's/^/LOKI PUSH FAILED /'
    echo "REJECT: planted@stream could not be written to source '$SOURCE'"
    return 1
  fi
  printf '%s\n' "$push_out" >>/tmp/plant-push.txt
  # what went to the stream is what is returned: the shape asserted in the fixture must be the
  # shape the stream received, not the label before the writer dressed it
  printf '%s\n' "$claimed"
}

# plant_split <stream-lines-file> <local-lines-file> <prefix>
#
# The named exclusion. Planted lines are removed from both sides of the line-for-line comparison
# and written to their own files, so the identity set stays honest and the exclusion is visible
# as counts on the proof line rather than implicit in the code.
plant_split() {
  local sfile="$1" lfile="$2" prefix="$3"
  grep -E '^planted@' "$sfile" > "$prefix.stream.planted" 2>/dev/null || true
  grep -E '^planted@' "$lfile" > "$prefix.local.planted" 2>/dev/null || true
  grep -vE '^planted@' "$sfile" > "$prefix.s.tmp" 2>/dev/null || true
  mv "$prefix.s.tmp" "$sfile"
  grep -vE '^planted@' "$lfile" > "$prefix.l.tmp" 2>/dev/null || true
  mv "$prefix.l.tmp" "$lfile"
  printf 'removed_stream=%s removed_local=%s\n' \
    "$(wc -l < "$prefix.stream.planted" | tr -d ' ')" \
    "$(wc -l < "$prefix.local.planted" | tr -d ' ')"
}

# plant_fields <planted-in-stream> <planted-in-job-log> <local-side-file>
#
# Two assertions, each able to fail alone, both read off the ARTIFACTS rather than off what the
# code believes it did:
#   traversal  every planted@source line is in the job log AND in the stream
#   branch     every planted@stream line is in the stream AND absent from the job log
# planted_observed is derived from those facts, so it can read source, stream, both or none.
#
# The two classes are compared SEPARATELY. Comparing all planted lines against each other would
# make the branch line look like a source line the job log lost, which is the wrong red.
#
# The negative that matters: a planted@source line present in the stream but ABSENT from the job
# log is red as source-not-in-job-log - the source path went around the tee. The earlier design
# printed PASS on exactly that.
plant_fields() {
  local sfile="$1" lfile="$2" local_side="$3"
  local s_src s_str s_bad l_src l_str l_bad
  local rep armed es et v=PASS r=none observed=none s_only l_only
  local t="$T_PLANT_TMP"
  mkdir -p "$t"

  grep '^planted@source ' "$sfile" > "$t/s.src" 2>/dev/null || true
  grep '^planted@stream ' "$sfile" > "$t/s.str" 2>/dev/null || true
  grep '^planted@source ' "$lfile" > "$t/l.src" 2>/dev/null || true
  grep '^planted@stream ' "$lfile" > "$t/l.str" 2>/dev/null || true
  s_src=$(wc -l < "$t/s.src" | tr -d ' '); s_str=$(wc -l < "$t/s.str" | tr -d ' ')
  l_src=$(wc -l < "$t/l.src" | tr -d ' '); l_str=$(wc -l < "$t/l.str" | tr -d ' ')
  s_bad=$(plant_classify "$sfile" 2>/dev/null | sed -n 's/.*malformed=\([0-9]*\).*/\1/p'); s_bad=${s_bad:-0}
  l_bad=$(plant_classify "$lfile" 2>/dev/null | sed -n 's/.*malformed=\([0-9]*\).*/\1/p'); l_bad=${l_bad:-0}

  s_only=$(awk 'NR==FNR { l[$0]++; next } { if (l[$0] > 0) { l[$0]--; next } n++ } END { printf "%d", n+0 }' "$t/l.src" "$t/s.src")
  l_only=$(awk 'NR==FNR { s[$0]++; next } { if (s[$0] > 0) { s[$0]--; next } n++ } END { printf "%d", n+0 }' "$t/s.src" "$t/l.src")

  rep=$(grep '^AUDIT PLANTED ' "$local_side" 2>/dev/null | tail -1)
  armed=unknown; es=unknown; et=unknown
  if [ -n "$rep" ]; then
    armed=$(sed -n 's/.* armed=\([a-z]*\).*/\1/p' <<<"$rep"); armed=${armed:-unknown}
    es=$(sed -n 's/.* emitted_source=\([0-9]*\).*/\1/p' <<<"$rep"); es=${es:-unknown}
    et=$(sed -n 's/.* emitted_stream=\([0-9]*\).*/\1/p' <<<"$rep"); et=${et:-unknown}
  fi

  if [ -z "$rep" ]; then
    v=FAIL; r=planting-not-reported
  elif [ "$armed" != "yes" ]; then
    v=FAIL; r=planting-armed-off
  elif [ "$s_bad" -gt 0 ] || [ "$l_bad" -gt 0 ]; then
    v=FAIL; r=malformed-planted-lines
  elif [ "$es" = "0" ] && [ "$et" = "0" ]; then
    v=FAIL; r=nothing-was-planted
  elif [ "$l_str" -gt 0 ]; then
    v=FAIL; r=stream-in-job-log
  elif [ "$s_only" -gt 0 ]; then
    v=FAIL; r=source-not-in-job-log
  elif [ "$l_only" -gt 0 ]; then
    v=FAIL; r=source-not-in-stream
  elif [ "$es" != "0" ] && [ "$l_src" -eq 0 ]; then
    v=FAIL; r=source-not-in-job-log
  elif [ "$es" != "0" ] && [ "$s_src" -eq 0 ]; then
    v=FAIL; r=source-not-in-stream
  elif [ "$et" != "0" ] && [ "$s_str" -eq 0 ]; then
    v=FAIL; r=stream-path-not-observed
  fi

  if [ "$s_src" -gt 0 ] && [ "$l_src" -gt 0 ] && [ "$s_only" -eq 0 ] && [ "$l_only" -eq 0 ]; then
    observed=source
  fi
  if [ "$s_str" -gt 0 ] && [ "$l_str" -eq 0 ]; then
    [ "$observed" = source ] && observed=both || observed=stream
  fi

  printf 'planted_source=%s planted_stream=%s planted_malformed=%s planted_observed=%s planted_source_local=%s planted_source_stream=%s planted_stream_local=%s planted_emitted_source=%s planted_emitted_stream=%s planted_verdict=%s planted_reason=%s\n' \
    "$s_src" "$s_str" "$(( s_bad + l_bad ))" "$observed" "$l_src" "$s_src" "$l_str" "$es" "$et" "$v" "$r"
}
