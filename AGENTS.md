# Sherbo-Gsi-attempt — AGENTS.md

Full plan: https://github.com/moos-labs/gsi-boot-review/blob/main/09-detailed-extraction.md
Rules: https://github.com/moos-labs/gsi-boot-review/blob/main/RULES.md

## Purpose (Muhammad, 2026-12-22 22:57 EET)
Clean public template repo in moos-labs. Moos and Ins are both collaborators.
Create tokens with every permission needed immediately; no postponement, no shortcuts.

Focus ONLY on live, comprehensive management, writing and reading from Grafana:
an LLM-free controller with full control of Grafana. This is the seed template,
built one step at a time. Every new attempt starts from this template. The
template automatically creates a new Grafana branch/stream for every log source
added to it and runs the log tests.

## First and only source now: the GitHub runner itself
- A new GitHub Action is created whenever a new runner is needed.
- The Action reads a file copied from the template and filled with the new
  runner's required data, including the log sources to stream live and the
  random audit of that streaming.
- The runner executes LLM-free commands from that file: it creates a new
  group/folder/project inside Grafana for this attempt and a new branch/stream
  inside it for every source in the attempt — first, GitHub runner logs.
- Every source carries fixed heartbeats, so silence is distinguishable from failure.
- Countdown: first challenge after 1 second, then random 60–600 seconds.
- A dedicated branch/stream per attempt inside its Grafana group is named
  `log agent audit`: the runner sends there, whenever the countdown reaches
  zero, a request for the last 5 lines of every source.
- The log agent puts its answers in that same `log agent audit` branch/stream.
- The runner checks the agent's answers every time and compares them against
  each source branch/stream of its attempt.
- The runner stays up only while every answer matches within a bounded window
  (e.g. 3 minutes). On any mismatch the runner stops immediately with an
  explicit error naming the stop reason, the expected answers, and the wrong
  answers that caused the immediate stop.

## Log agent ownership
The cross-party log-agent idea is cancelled to reduce complexity now. Every
log agent must come from the attempt owner, so communication between them is
direct and guaranteed.

## Log agent duty (explain to the agent in English, here)
The log agent reads the logs live, line by line, moment by moment, and reports
to its owner anything strange, erroneous, or unexpected. It answers every
last-5-lines challenge from the actual Grafana source branches, never from
memory or summary.

## Completion bar for this step
A runner that achieves all of the above and runs continuously for at least
15 minutes. The runner currently runs nothing else: only Grafana, heartbeats,
and the random tests.

## Roles (Muhammad, 2026-12-22 23:11 EET)
Moos owns intent and design. Ins executes and audits under the written spec and does not redefine the goal. The log agent's reading/reporting purpose stays; proof simplification must not delete it.
