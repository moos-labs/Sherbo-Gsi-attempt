#!/usr/bin/env bash
# The pinned invariants, in one place.
#
# Every script that obeys a pin and every script that checks one sources this file.
# Before it existed the same numbers were written three times - validate-config.sh,
# stream-writer.sh and audit-cycle.sh - and the source set was written twice with
# different values: the validator accepted any non-empty `sources` array while the
# writer refused anything but github-runner. A pin that lives in two files is a pin
# that can disagree with itself, and the disagreement is invisible until a run dies.
#
# Values are quoted from AGENTS.md "P0 pins" (main 182ff696) and RULES B3/B4/B5/B8/B13;
# the source of each is named where it is used.
#
# LLM-free: plain constants, sourced by bash.

# AGENTS.md pin 2: one stream per source, labels job and source only.
PIN_LABELS="job source"

# AGENTS.md pin 3 / RULES B4: heartbeat every 10 s per source, age >15 s = FAIL,
# cycle-start age >60 s = FAIL before the challenge (plan 15.3.1).
PIN_HEARTBEAT_S=10
PIN_HEARTBEAT_DEAD_S=15
PIN_HEARTBEAT_CYCLE_START_S=60

# AGENTS.md pin 4 / RULES B5: first challenge 1 s after start, then random 60-600 s.
PIN_COUNTDOWN_FIRST_S=1
PIN_COUNTDOWN_MIN_S=60
PIN_COUNTDOWN_MAX_S=600

# AGENTS.md pin 5 / RULES B8: 60 s from challenge to answer.
PIN_REPLY_WINDOW_S=60

# AGENTS.md pin 6 / plan 15.3: the last 5 lines of every source, exact match.
PIN_LAST_N=5
PIN_VERDICT="exact-match"

# RULES B8 / plan 15.3: canary -> report hard FAIL above 15 s, p50/p95 recorded.
PIN_LATENCY_HARD_MS=15000

# AGENTS.md: the attempt's own audit stream.
PIN_AUDIT_SOURCE="log agent audit"

# plan 15.3.1 / P5: on cycle one the challenge waits for this run's own first line to be
# visible, bounded, and says so on its own line rather than bending the pin silently.
PIN_FIRST_CHALLENGE_BOUND_S=60

# The source set for this step. AGENTS.md: "First and only source now: the GitHub
# runner itself." One value, read by the validator, the writer and the audit cycle,
# so a config can no longer pass validation with a source the writer will refuse.
# diag-pages is the second capture of the same lines: the runner's own page files for each
# step, shipped through the same claim function and the same lock. It is a separate source
# because a proof must be able to compare one capture against the other - two captures in one
# source cannot be told apart, and a broken tee could be covered by an intact page.
PIN_SOURCES="github-runner diag-pages"
