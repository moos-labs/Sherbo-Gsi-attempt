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

## P0 pins (2026-12-22)
Values the runner and the log agent must agree on. Every pin is quoted from the written spec, with the source named; a field the spec does not state is marked OPEN with its question and is not filled with a plausible number. An OPEN field blocks the build; a pinned field is not a licence to change the spec.

| # | Field | Pin | Source |
|---|-------|-----|--------|
| 1 | Endpoint | org `sunnybroccoli2973` (org ID `1948785`), stack `1875563`, host `logs-prod-012`, Loki user id `1833339`. The URL and credentials never live in the repo: the push and query URLs come from the environment (`$LOKI_PUSH_URL`, `$LOKI_QUERY_URL`) and the token from the vault, scoped `logs:write`. | Design call, 2026-12-22 23:27 EET (log home stays where the P1 proof already ran), matching the org and stack recorded on the live Grafana pages: org ID 1948785, stack 1875563, host logs-prod-012, user 1833339. Shape from plan §15.1 row 8 ("forwarder POSTs each line to `$LOKI_PUSH_URL` ... scoped logs:write token from vault, never in repo") and RULES B15. AGENTS.md, issue #1 and RULES name no host, so the host and user id are design facts pinned here, not spec text. |
| 2 | Label schema | One stream per source, labelled `run=<run-id>` and `source=<source>`. | plan §15.1 row 8: "with label `run=<run-id>,source=<source>`". Stream per source: AGENTS.md "a new branch/stream inside it for every source" and "a dedicated branch/stream per attempt ... named `log agent audit`". |
| 3 | Heartbeat interval | 10 s per source, written by the forwarder even when the source itself is silent; heartbeat age >15 s = FAIL, attempt halted. | RULES B4: "Heartbeat every 10 s/source; age >15 s = FAIL". plan §15.2: "If a source emits nothing for 10 s the forwarder itself writes a `HEARTBEAT` line ... heartbeat age >15 s = FAIL, attempt halted". |
| 4 | Countdown bounds | First challenge 1 s after the run starts, then a random interval of 60-600 s between challenges. | AGENTS.md: "Countdown: first challenge after 1 second, then random 60–600 seconds". issue #1: "countdown 1s then random 60-600s". RULES B5. |
| 5 | Response window | 180 s from challenge to answer. **Conflict:** RULES B8 and plan §15.3 set "no reply 60 s = FAIL" for the same condition. | issue #1: "runner compares answers within 3 minutes". AGENTS.md: "within a bounded window (e.g. 3 minutes)". The 60 s bound is RULES B8 and plan §15.3 falsifier list. |
| 6 | Verdict rule | Exact match required: the answer must reproduce the last 5 lines of every source as they exist in Grafana at challenge time. Any mismatch, missing line, empty result or timeout stops the runner immediately with exit 1 and an explicit error naming the stop reason, the expected answers and the answers actually received. | AGENTS.md: "The runner stays up only while every answer matches within a bounded window ... On any mismatch the runner stops immediately with an explicit error naming the stop reason, the expected answers, and the wrong answers that caused the immediate stop." issue #1: "mismatch stops runner immediately with explicit expected vs wrong answers". plan §15.3 falsifier list: "prefix mismatch, canary missing, latency >15 s, heartbeat age >15 s, seq gap, or no reply 60 s → verifier exits 1". |

### Findings recorded with the pins (nothing changed in either direction)
1. **Label names: spec and the P1 run disagree.** The plan pins `run` and `source`. The P1 proof (run 51171568473) emitted `source`, `job` and `run_id`, and Loki added `service_name` and `detected_level` on its own. The pin above is the spec's set. The P1 workflow still says `run_id`/`job`; renaming it is a change to PR #2 and is not made here.
2. **Response window has two values in the spec.** issue #1 and AGENTS.md say 3 minutes; RULES B8 and plan §15.3 say 60 s. Pinned at 180 s because that is what this step's own documents state. If RULES B8 is meant to govern this attempt, the pin becomes 60 s and nothing else in this table changes.
3. **Three different heartbeats exist in the plan and only one is this step's.** The forwarder's per-source heartbeat (10 s emit, 15 s fail) is pinned above. The lane `STATE.json`/`EVENTS.jsonl` writer at 30 s with a 90 s dead threshold (plan §15.1 row 7, H-32) and the 60 s cycle-start liveness gate (plan §15.3) are different objects and are not interchangeable with it.

### Open questions carried with the pins
None of the six fields is OPEN. The only values in this table that the written spec does not state are the host and the Loki user id, and both are pinned above from the design call that settled the log home. Everything else is quoted from AGENTS.md, issue #1, RULES.md or the plan, with the section named.
