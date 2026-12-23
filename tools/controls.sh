#!/usr/bin/env bash
# The control list. One list, one file, and every other file reads it.
#
# Before this file there were four lists in three files, disagreeing pairwise:
#   .github/workflows/p4-audit.yml  the accepted controls, in the workflow's own case
#   tools/audit-cycle.sh            control_declared(), for the interval override
#   tools/audit-cycle.sh            responder_present(), for whether a responder may exist
#   tools/audit-responder.sh        the responder's own gate, which is what actually refuses
# plant-off was in the workflow's list and in none of the others, so the audit stopped on the
# responder contract before cycle 1 and the planted assertion had nothing to read (run
# 51228263286). Adding plant-off to "the responder's list" would have been a fifth edit to a
# fifth list: audit-cycle.sh's two lists already disagreed with the responder's on five other
# controls. So membership is answered once, here, and the answering path is a FIELD rather than
# membership of a second list.
#
# Each control carries exactly one answering path:
#   in-workflow     the control fixture responder in this workflow answers it
#                   (tools/audit-responder.sh). The stub prints independence=NOT-PROVEN on every
#                   line: it proves the machinery, never independence.
#   owner-stream    the owner log agent answers it, from outside this workflow, reading the
#                   challenge from the stream with its own credential (p5-owner-log-agent.yml).
#   none            no answer is expected by design: the control exists to prove that a run with
#                   no responder inside this workflow has none and says so.
#
# A control with no path, or with two, is a finding against this file, not a wording problem.
# tools/test-controls.sh asserts that, and asserts that no other file repeats a control list.

# name|answering path|may override the countdown interval
CONTROL_TABLE='
mismatch|in-workflow|yes
timeout|in-workflow|yes
leak|in-workflow|yes
producer|in-workflow|yes
seam|none|yes
no-own-lines|in-workflow|yes
foreign-only|in-workflow|yes
answer-fetch|owner-stream|no
seq-gap|in-workflow|no
writer-spoof|in-workflow|no
canary|in-workflow|yes
runner-log-lossy|in-workflow|yes
runner-log-buffered|in-workflow|yes
diag-tail-broken|in-workflow|no
tee-broken-pages-intact|in-workflow|no
plant-off|in-workflow|no
plant-source-direct|in-workflow|no
plant-source-lost|in-workflow|no
diag-hang|in-workflow|no
none|owner-stream|no
none-no-answer|none|no
'

control_names() { printf '%s\n' "$CONTROL_TABLE" | sed '/^$/d' | cut -d'|' -f1; }

control_row() { # <name> -> the row, or nothing
  printf '%s\n' "$CONTROL_TABLE" | awk -F'|' -v n="$1" '$1 == n { print; found = 1 } END { exit !found }'
}

control_path() { # <name> -> the answering path, or nothing
  local row
  row=$(control_row "$1") || return 1
  printf '%s' "$row" | cut -d'|' -f2
}

control_accepted() { # <name> -> 0 if the control exists at all
  control_row "${1:-}" >/dev/null
}

control_answered_in_workflow() { # <name> -> 0 if the fixture responder answers this control
  [ "$(control_path "${1:-}")" = "in-workflow" ]
}

control_answered_by_owner() { # <name> -> 0 if the owner log agent answers this control
  [ "$(control_path "${1:-}")" = "owner-stream" ]
}

control_may_override_interval() { # <name> -> 0 if AUDIT_INTERVAL_S is honoured for this control
  local row
  row=$(control_row "${1:-}") || return 1
  [ "$(printf '%s' "$row" | cut -d'|' -f3)" = "yes" ]
}

controls_answered_in_workflow() { # the names, for a message that must not repeat the list
  printf '%s\n' "$CONTROL_TABLE" | awk -F'|' '$2 == "in-workflow" { printf "%s%s", sep, $1; sep = "|" } END { print "" }'
}

controls_accepted_list() {
  printf '%s\n' "$CONTROL_TABLE" | awk -F'|' 'NF { printf "%s%s", sep, $1; sep = "|" } END { print "" }'
}
