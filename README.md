# Sherbo-Gsi-attempt
Clean GSI attempt template: live comprehensive logs in Grafana, llm-free control

## What a run of `.github/workflows/p3-streams.yml` does
1. Writes the source named in `p3/target-source` to Loki as its own stream, labelled
   `job` and `source` only, with the run id inside the line, and a heartbeat every
   10 s (15 s without one is a dead capture). The writer reads its own stream back
   and fails unless the lines and a heartbeat came back.
2. Creates this attempt's Grafana folder, named by the attempt, with the purpose-only
   folder token, then reads the folder back by uid.
3. Puts this attempt's dashboard, with its saved queries, inside that folder, then
   reads the dashboard back by uid and checks the title, the folder and the saved query.
4. Runs the saved query through the query-only token and fails unless the attempt's own
   lines come back. The saved query is read out of the dashboard with the folder token;
   the querying credential can only query.
5. A missing credential is a `REJECT` naming the variable and `exit 1`. It is never a
   warning that leaves the run green.

Grafana Cloud answers 502/503/504 when its gateway cannot reach the instance for a
moment; `tools/http.sh` retries those a bounded four times, prints each attempt, and
still fails on the last one, so an outage is never a green run.

## Credentials
Never in this repo, never in a log line. Repository secrets:
`LOKI_PUSH_URL`, `LOKI_USER_ID`, `LOKI_WRITE_TOKEN`, `LOKI_READ_TOKEN`,
`GRAFANA_FOLDER_URL`, `GRAFANA_FOLDER_TOKEN`, `GRAFANA_QUERY_TOKEN`.

- The folder token belongs to service account `p3-attempt-folder`, basic role None, one
  fixed role `fixed:folders:writer`: folders and the dashboards inside them, read and
  write. It cannot read datasources, write alert rules, manage users, read service
  accounts or administer the org.
- The query token belongs to service account `p3-attempt-query`, basic role None, one
  fixed role `fixed:datasources:reader`: `datasources:query` and `datasources:read` on
  data sources, and nothing else. It cannot create or change anything.

## What a run of `.github/workflows/p4-audit.yml` does
The per-cycle machinery: countdown, challenge, reply, verdict.

1. **Countdown.** The first challenge fires 1 s after the run starts. After that the
   interval is a random draw in [60, 600] s. The range is a pinned constant in
   `tools/audit-cycle.sh`, not an attempt setting, and every draw is printed with the
   value it drew and whether it was in range.
2. **Challenge.** `tools/audit-cycle.sh` writes to the audit stream
   (`source="log agent audit"`, the attempt's own `job` label) a challenge carrying a
   128-bit nonce, the pinned `last_n` of 5, and the challenge instant.
3. **Reply.** `tools/audit-responder.sh` answers on the same stream, carrying the nonce
   and the last 5 lines of every source as Grafana holds them at that instant.
4. **Verdict.** Exact match, source by source, line by line, order included. A wrong
   line, a missing line, an empty result or no answer inside 60 s stops the run with
   exit 1, naming the stop reason, the expected lines and the lines actually received.
   The verdict is written to the run log and to the audit stream, and nowhere else.

### The challenge instant
The runner takes the newest line visible across every source, and both sides read the
slice ending at that timestamp. Without it a correct responder could still differ by the
lines that arrived in between, and the verdict would be measuring ingestion timing rather
than whether the responder read Grafana honestly.

### The responder is a stub, and independence is not proven
`tools/audit-responder.sh` runs inside the same workflow as the runner. It proves the
machinery. It is not the independent reader the spec describes, and it says so on every
line it writes (`stub=TRUE`, `independence=NOT-PROVEN`) and in the PR body.
**Open item: independence not proven.** Who answers the challenge in CI is Moos's call.

### Controls
`p4/control` selects the run. Each control is a separate run of the same workflow with
that one file flipped, so the only difference between a failing run and the passing run
is that input.

| `p4/control` | what it flips | what the run must show |
|---|---|---|
| `mismatch` | the responder alters one line per source | `stop_reason=mismatch` with `AUDIT EXPECTED` and `AUDIT RECEIVED` printed line by line |
| `timeout` | the responder never answers | `stop_reason=timeout window_s=60` on the deadline itself |
| `leak` | `AUDIT_INTERVAL_S` unset, then fenced, then honoured under a declared control | `source=random in_range=true` with no override; an override refused by name when no control is declared; `source=override` when one is |
| `none` | nothing - the passing run | 15 minutes of cycles, `result=PASS` each time |

### The interval override
A 60-600 s wait cannot be exercised in a control without spending up to ten minutes, so
the harness may set `AUDIT_INTERVAL_S`. It is honoured **only** when a control is
declared: a normal run that has it set is refused by name instead of silently running at
the override. The `leak` control proves all three states of that fence, including that the
override path actually works - an override that is never exercised is dead code, not a
feature.
