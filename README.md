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
| `runner-log-lossy` | the log tee drops every third line | `RUNNER LOG PROOF` with `identical=false`, `proof_exit=1` |
| `runner-log-buffered` | the log tee holds every line and writes them after the run stops | `RUNNER LOG PROOF` with `identical=true` and `interleaved=false`, `proof_exit=1` |
| `none` | nothing - the passing run | 15 minutes of cycles, `result=PASS` each time, each answered by the **owner workflow** the audit wakes (`AUDIT OWNER DISPATCHED`, `AUDIT ANSWER received source=github`, `responder=owner-log-agent`) |

### The interval override
A 60-600 s wait cannot be exercised in a control without spending up to ten minutes, so
the harness may set `AUDIT_INTERVAL_S`. It is honoured **only** when a control is
declared: a normal run that has it set is refused by name instead of silently running at
the override. The `leak` control proves all three states of that fence, including that the
override path actually works - an override that is never exercised is dead code, not a
feature.

## P5: independence, and the failing producer

Two things P4 could not show. Mismatch proved the audit catches a wrong *answer*; it did
not prove it catches a wrong *line from the producer*, because the responder faithfully
reports the corrupted stream and matches it. And the responder was a stub inside the same
workflow, so nothing proved a run could be answered from outside.

### The producer contract
Every line in a source stream must be one of four shapes, each carrying `source=`, `run=`,
`seq=`, `off=`, `mono=` and `writer=producer`:

```
attempt start source=<s> run=<r> seq=<n> off=<b> mono=<us> writer=producer
HEARTBEAT     source=<s> run=<r> age_s=<k> seq=<n> off=<b> mono=<us> writer=producer
attempt end   source=<s> run=<r> seq=<n> off=<b> mono=<us> writer=producer
LOG           source=<s> run=<r> step=<name> seq=<n> off=<b> mono=<us> writer=producer text=<the line the run printed>
```

`seq` increases by exactly 1 within a run. The audit checks that chain at every challenge,
before it takes the challenge instant. A line that does not continue it stops the run with
`stop_reason=producer-contract`, printing the offending line verbatim and the seq it
expected against the seq it saw.

`LOG` is the run's own log, streamed by `tools/log-tee.sh` as it is printed. Before it
existed the stream carried only the producer's synthetic heartbeats, so "the log is in
Grafana" was true of a run whose actual log reached nobody. The free text of a `LOG` line
comes **last**, after every field: a field is parsed from the left, never with a greedy
match, because the text can quote a line that carries `run=` or `seq=` of its own and a
greedy parse would then judge the line by what it quoted.

`seq` is not a new idea: "seq gap" is in the plan's §15.3 falsifier list. This is where the
seq comes from and where the gap is checked.

### One counter, one lock, plain decimal
`seq` and `off` are claimed in `tools/seq-claim.sh` by one function under one lock, held
across the whole claim: the counter is read, the line is formatted, the offset is advanced
by that line's length plus one, and the new state is written, all inside one critical
section. Both writers - the heartbeat writer and the log tee - go through that function;
nothing else writes `seq` or `off`. With two writers and process-local counters both would
claim the same `seq` and both would compute `off` from the same starting point, and the
chain would still look continuous.

The width is **plain decimal, never zero-padded**. Padding was considered, to make the line
length invariant so the offset could be computed without reading the line back, and
withdrawn: bash reads a leading zero as octal, so `000000000008` is either an error or
eight, and a wire format that needs a parsing trick is a defect waiting for a red run. It
is not needed - the offset is computed from the line that was actually formatted, inside
the same critical section. A state file that ever holds a padded number is refused by name
rather than read as base 8.

### The proof that the log is in the stream
`tools/log-proof.sh` compares the run's local capture with the `LOG` lines this run has in
its stream, element for element and in order, and prints one line:

```
RUNNER LOG PROOF basis=local-capture run=<id> source=<s> lines_local=<n> lines_stream=<n> \
  identical=<true|false> interleaved=<true|false> uncovered=<n> extra=<n> malformed=<n> verdict=<PASS|FAIL>
```

`interleaved` is the field that catches a tee which holds its lines back and writes them in
one burst at the end: the right lines, in the right order, in the wrong relationship to the
heartbeats written while they were being held. It is measured **per step**, on that step's own
lines - every `LOG` line carries `step=<name>`, so a line another step streamed live can never
carry the answer for a buffered one. The step measured is the one with the most lines in the
run, and it is named on the line as `interleaved_step`.

Two numbers decide it, and both are on the proof line: `hb_between`, the number of heartbeats
whose `seq` falls between two adjacent `LOG` seqs of that step, and `max_burst_ms`, the longest
heartbeat-free run of that step's lines measured on their own `mono=`. `interleaved` is true
only when `hb_between >= 1` **and** `max_burst_ms < burst_bound_ms` (the heartbeat cadence). A
live tee cannot run longer than one heartbeat interval without a heartbeat landing between its
lines; a tee that holds everything and writes it at the end produces exactly such a run, and
no heartbeat inside it. Too few lines to judge is `undecidable`, which fails the verdict -
never a pass by default.

An earlier version judged on the median `mono=` of every `LOG` line in the run. That was a
shortcut with a hole: the median could be carried by another step's live lines, so the answer
was about the run and not about the step under test. `uncovered` is the count
of lines the run printed that the stream does not carry, and it must be zero. `basis` names
what the local side actually is, inside the line, so a proof made against a weaker local
capture can never pass itself off as the GitHub job log.

`basis=local-capture` is the fast check inside the run, and it is named as the weaker one
on purpose: it compares the stream with the capture the run made of itself, which proves the
capture is self-consistent and not that GitHub received the lines. The proof that matters is
`basis=github-job-log`, produced by a **second job** (`runner-log-proof`) of the same run: a
job cannot read its own log, so that job fetches the log GitHub kept for the audit job, strips
the runner's timestamp prefix, reads the run id out of that log, and compares the stream
against the section of the job log the stream covers. The section is found from the data (its
first and last streamed line), and the boundary is named in the line as
`scope=streamed-section`, so the job log outside it is never quietly counted as checked.

### Every step is streamed, and the proof gates on it
`outside=` alone says how many job-log lines were not compared, not what they were, so a
green could carry hundreds of uncompared lines and still read as complete. So every step of
the job runs with its own tee (`{ ... } 2>&1 | tee -a /tmp/joblog.txt | tools/log-tee.sh`),
and every process the run starts - the source writer, the responder - writes through a fifo
into the same tee, so no producer's output goes to `/tmp` and stays there. Each step's body
begins with `echo "STEP <name>"`, which is what names it in the job log.

The proof reads the job log's groups, and for every shell step of the job it requires that
step's output to be in the stream. `steps_in_job`, `steps_streamed`, `steps_partial`, `steps_no_output`, `steps_excepted`,
`steps_uncovered` and `uncovered_set` are all on the proof line, and **any uncovered or
partly covered step fails the verdict**. The excluded set is enumerated, never subtracted:
`excepted_set` names the classes - the measurement step, `actions/*`, the runner's preamble
and its own groups, the post-job cleanup - and `outside` must equal `excepted + step_echo`
exactly, with `outside_unexplained` on the line and any non-zero value failing the verdict. Exactly one step is excepted, by name: `prove-stream-carries-job-log`,
because it is the measurement and streaming its own output would have it judging a stream it
is still writing to. A step that printed nothing is counted as `no-output`, never as covered.

### The two log-path controls are log-path controls
`runner-log-lossy` and `runner-log-buffered` run the producer and the tee for thirty seconds,
with no challenge and no responder, and then the proof. That shape is deliberate: as full
audit runs their red depended on the 60 s challenge/answer round trip - the most fragile part
of the system, and nothing to do with the log path - and three attempts died there without
ever exercising the tee. What they test is unchanged: the armed drop must produce
`identical=false` with the uncovered count matching what it removed, and the armed buffer must
produce `identical=true interleaved=false`. The proof step is the one that goes red, and the
check step names it as a string - `RUNNER LOG PROOF basis=local-capture scope=whole-capture
control=runner-log-lossy` - rather than recognising a shape by eye. The full round trip is
proven by `control=none`, which carries the same proof on `basis=github-job-log`.

Two controls exist to keep this check honest, both of which must go red:
`runner-log-lossy` (the tee drops every third line -> `identical=false`) and
`runner-log-buffered` (the tee writes everything at the end -> `interleaved=false` with
`identical=true`, so a check that only compared text would pass it).

### The seam
`tools/audit-responder.sh` is a control fixture and refuses to start outside a declared
control. A run that is not a control therefore has no responder inside the workflow, and
if nothing outside answers it fails at the deadline naming `responder=none`. There is no
fallback because there is nothing to fall back to. `p5/RESPONDER-CONTRACT.md` is the whole
plug-in contract: what to read, what to write, what is checked, and what is deliberately
left open.

Where the owner's log agent runs and how it authenticates is Moos's to decide, and is not
decided here.

### Controls

| `p4/control` | what it flips | what the run must show |
|---|---|---|
| `producer` | the producer writes one extra line, shape-valid and seq-invalid | `stop_reason=producer-contract rule=seq` naming that line, not the stream |
| `seam` | nothing - no responder exists for this control | the fixture refuses by name, then `stop_reason=timeout` with `responder=none` and no `AUDIT ANSWER` |
| `writer-spoof` | the producer writes a shape-valid, seq-valid line carrying `writer=responder` | `stop_reason=producer-contract rule=writer` naming that line. Shape and sequence both pass, so only the writer rule can catch it - which is why it has its own control |

`none` is green only when the owner workflow answers every cycle. A green there without
`AUDIT ANSWER received source=github responder=owner-log-agent` would mean the workflow
answered for itself, which is the thing the seam prevents, so the control requires the
answer as evidence instead of merely tolerating it.

### The answer path, and the owner log agent

The answer does not travel over Loki. The responder runs as a **second workflow**,
`.github/workflows/p5-owner-log-agent.yml`, separate from the audit workflow, because the
reader that answers the challenge must not be the process producing the logs. It reads the
newest still-open challenge from the audit stream, reads the last 5 lines of every source at
the challenge instant, and commits `answers/<nonce>.json` to the `answers` branch. The audit
reads that file with the workflow's own `contents:read` token.

The responder's Loki credential is `logs:read` only, so it has no Loki write capability at
all: "cannot write to the stream it answers from" is a property of the credential, not of a
code path. Its only write is a GitHub token limited to this repository. Its label selector is
`{source=~"github-runner|log agent audit"}`, which must include the audit stream - that is where the challenge is read
from - and it is the read-only scope, not the selector, that prevents a write.

A failed answer read is `stop_reason=answer-fetch`, never `timeout`, so a slow or rate-limited
GitHub can never read as a dead capture. The `answer-fetch` control proves it.

**The credential exists** - access policy `gsi-attempt-owner-read`, `logs:read` only, label
selector `{source=~"github-runner|log agent audit"}`, no expiry. It is 188 characters and a
vault login's password field caps at 128, so the vault entry keeps it in the **username**
field: `tools vault fill --key username`. Without the secret the owner workflow still stops
with `OWNER_CREDENTIAL_MISSING` naming `LOKI_OWNER_READ_TOKEN`, a distinct line from an auth
error, so the first run after the token lands shows that the token is what changed.

A 5-minute schedule cannot meet a 60-second window, so the audit **wakes** the owner at each
challenge, carrying the nonce and the audit run id and nothing else. The owner still reads the
challenge from the stream with its own credential, verifies the nonce against the stream and
computes last-5 itself; a nonce that is not in the stream is refused by name. The trigger is
the audit's, the answer is the owner's.

The owner answers with exactly one of `OWNER: idle - no open challenge` (exit 0),
`OWNER_MISSED_WINDOW nonce=<n> expired_s=<n>` (exit 1) or `OWNER: answered nonce=<n>` (exit 0),
and the step echoes which one it was, so a green can never mean both "answered" and "had
nothing to do".
