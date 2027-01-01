# Live-log watch mechanism (#118)

The rule (PLAN.md, AGENTS.md): no blind runs. This file is the watch
mechanism body — an instruction without a mechanism is treated as
absent, so every launch instantiates this body as its watch
(cron/hook, every 5 minutes, fired immediately once to verify, never
left to its first slot) and the watch is removed only at a terminal
state. `tools/governance_gate.py docs` fails by name if this body or
the rule in AGENTS.md/README.md/PLAN.md is removed.

## Watch body (verbatim, per launched run)

> Watch <run identity: repo, workflow/run id or process, issue>.
> No blind runs: live log reading was guaranteed before launch
> (output streaming to stdout unbuffered through tee, verified
> advancing after launch); if the live route dies, say so at once.
> Every 5 minutes: Moos reads the live log himself in the browser —
> delegated summaries and truncated progress comments are not log
> reading. Each check records phase, newest log lines actually read,
> progress advancing or stalled, rate and ETA computed from real
> numbers, and per-core CPU + RAM utilization in every update, or
> states explicitly that no sampler is reporting yet. On any failure
> or stall: read the FULL untruncated log before any redispatch,
> name the exact failing step/test and traceback from it, fix the
> root cause test-first, and react in the same pass — a check ending
> in "waiting" with nothing advanced has failed. Checkpoint/resume
> is designed in before launch when runtime may exceed the job
> limit, so a timeout never loses progress. Answer "is it running /
> last activity?" only from a check made that minute, never from
> belief. End the watch only at a verified terminal state, with the
> run id and log evidence recorded on its issue.

## Pre-launch gate (#282)

Before any dispatch, the launch passes the deterministic gate
`python3 tools/governance_gate.py prelaunch <prelaunch.md>` on a
file naming `Workflow:`, `Issue:`, `Live-Route:` (route guaranteed
before launch and verified advancing, with its UTC time), `Watch:`
(cron/hook instantiation fired immediately to verify, with its UTC
time), `Checkpoint:` (designed mechanism, or not-needed only when
the expected runtime cannot exceed the limit), `Expected-Minutes:`
and `Full-Log:` (not-applicable, or the previous failed run's full
untruncated log read with the exact step named, before any
redispatch). A blind launch, an uninstantiated watch, a long run
without checkpoint/resume, or a redispatch without the full-log
read rejects by name before the run exists.

## Per-run record (#221)

Every launched run leaves one auditable record in the repo at
`docs/live-log-records/<run-id>.md`, committed with the work it
watched. Fields, exact: `Run`, `Workflow`, `Issue`, `Head`,
`Started`, `Terminal`, `Conclusion`, `Run-Attempt`, `Concurrency`,
then `Checks:` lines `- <UTC ISO> phase=... lines_read="..." rate=...
eta=... cpu_ram="..."` — first check within 5 minutes of launch,
no gap over 5 minutes, terminal check at the terminal state.
`cpu_ram` carries per-core CPU + RAM utilization or states
explicitly that no sampler is reporting; `rate`/`eta` values are
validated shapes, never free text. The deterministic gate
`python3 tools/governance_gate.py live-record docs/live-log-records/<run-id>.md`
rejects a missing, unknown or duplicate field, a >5m gap or a
missing terminal state by name; a run without its record is not
claimed watched. Records of runs started at or after
2026-12-25T16:00:00Z additionally carry `Live-Route:`, `Watch:`,
`Full-Log:` and `Checkpoint:` exactly as gated pre-launch (or the
named none-reconstructed / not-read-reconstructed absence on a
Reconstructed record, never a claimed watch that did not happen),
and every check carries `browser=moos-browser` q5m evidence (or
`browser=none-reconstructed` on a Reconstructed record). A record may
carry optional `Job-Started:` (earliest job started_at) naming
the concurrency queue wait after `Started:` (run creation);
when present and within Started..Terminal the checkpoint
duration is measured job-start-to-terminal excluding that
queue wait, absent or invalid
(`live-log-record-job-started-invalid`) the full
Started-to-Terminal span is measured, and a job span over
1800s still rejects `Checkpoint: not-needed`
(`live-log-record-checkpoint-required`). The
A mutmut-parallel record may carry optional `Surface-Gap-Max-S:`
(the shipper's measured max surface-stream gap, #361); over 300 it
rejects `live-log-record-surface-gap` unless a Reconstructed record
names the gap interval — a watched-live claim over a blind surface
window is never accepted. The governance workflow additionally enumerates terminal launched runs
(workflow_dispatch experiment workflows and generated
runner-<slug> workflows, since the record rule
landed 2026-12-25T08:08:11Z) against this directory on every run
and rejects live-log-record-missing:<run-id> by name after a
30-minute terminal grace (#243); a Reconstructed: record must
carry its gap shape or reject by name (#234). A marker alone
never proves the run (#517, PR #516 cubic P2): the exemption
rests on actual readback. The governance live-records gate
cross-checks every reconstructed record at/after the record
epoch against the launched-runs payload it fetches from the
GitHub API that same run — a run absent from the payload
rejects `live-log-record-reconstructed-run-unknown:<id>`, and a
workflow/head/conclusion/run-attempt/status/event disagreement
rejects `live-log-record-reconstructed-mismatch:<id>:<field>`,
so a fabricated or mis-copied cancelled run cannot false-green.
A reconstructed record terminal at/after 2027-01-01 additionally
carries immutable source IDs in the marker, recorded from the
readbacks at reconstruction time: `github-run=<run-id>` (must
equal the `Run:` field), `github-jobs=<job-id>[,<job-id>...]`,
`loki-source=<stream-slug>` and
`loki-sha256=<64-hex digest of the Loki readback response>`;
the `github-jobs=` IDs are validated against the actual jobs
payload the governance workflow fetches for that run (a wrong
set rejects `live-log-record-reconstructed-mismatch:<id>:github-jobs`,
no payload rejects `live-log-record-reconstructed-jobs-unverified:<id>`),
never syntax alone; the Loki digest is recorded at reconstruction
time with its source named, as governance holds no Grafana token
to re-query Loki — the digest binds the readback the recorder
actually made to the record, auditable against Grafana by anyone
with read access.
a missing or malformed one rejects
`live-log-record-reconstructed-source-missing:<field>` and a
`github-run=` naming another run rejects
`live-log-record-reconstructed-source-mismatch:github-run`.
Records terminal before 2027-01-01 are grandfathered from
source IDs — their markers predate the shape and rewriting them
would fabricate digests nobody computed — but the GitHub
readback cross-check binds them all the same; records started
before the record epoch are grandfathered from readback too,
outside the fetched payload window — by name, the only such
records are 51742601572, 51742605536, 51747823462 and
51747828688 (all started 2026-12-25 before 08:08:11Z, none of
them reconstructed); every reconstructed record on main
validates against the live payload. Backdating Started or
Terminal cannot evade either bind: a run present in the payload
is verified whatever Started claims, and a Terminal dated
before the source epoch against a post-epoch run rejects
`live-log-record-reconstructed-mismatch:<id>:terminal`. Source
tokens are standalone and exactly one each; an embedded or
duplicated token rejects by name. Merge path (#517): green
`fixtures` + `governance` alone is never a clean merge signal
while a current-head review P2 or a `pr-agent` failure stands
unaddressed; the finding is fixed, rebutted with evidence, or
the exception and its reason are written in the PR before
merge.

## Silence watchdog (#362)

Pull-based watching alone alarms nobody: run 51863358813 sat blind
(surface ages 571.1/487.3/315.2/268.0s) until the 30-minute audit.
Every mutmut-parallel watch therefore also polls the silence
watchdog at most every 60 seconds while the run is in progress:

`WATCHDOG_RUN=<run-id>-<attempt> WATCHDOG_STATUS=<github run status> RUNNERS=<groups> LOKI_READ_TOKEN=<read token> WATCHDOG_STATE=<per-run state file> python3 tools/mutmut_grafana.py watchdog`

Surface-stream silence over 120 seconds for any group during an
`in_progress` run prints a named alarm at once —
`WATCHDOG-ALARM mutmut-surface-silence run=<id> group=<g> stream_age_s=<age> threshold_s=120 status=in_progress alarm=<n>`
— and exits 2. The watch relays every `WATCHDOG-ALARM` and
`WATCHDOG-RECOVERED` line to the GSI chat immediately, without
waiting for the 30-minute audit; that relay is the alarm path, the
verdict line is its named payload. Repeats are bounded: at most one
alarm line per group per 60 seconds (suppressed polls print
`WATCHDOG-ALARM-SUPPRESSED` to stdout only and still exit 2), with
the alarm count escalating on each repeat, until the stream
advances or the run is terminal. Recovery prints
`WATCHDOG-RECOVERED ... reason=stream-advanced|terminal blind_interval_s=<blind interval> alarms=<n>`
and is relayed the same way. Under-threshold silence and
non-`in_progress` runs never alarm (`WATCHDOG-OK`, exit 0). The
made-to-fail control is `test_mutmut_watchdog_silence_alarm`:
injected silence over 120s alarms by name, under threshold and
terminal fixtures do not.
