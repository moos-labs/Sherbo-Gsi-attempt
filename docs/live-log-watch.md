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

## Per-run record (#221)

Every launched run leaves one auditable record in the repo at
`docs/live-log-records/<run-id>.md`, committed with the work it
watched. Fields, exact: `Run`, `Workflow`, `Issue`, `Head`,
`Started`, `Terminal`, `Conclusion`, `Run-Attempt`, `Concurrency`,
then `Checks:` lines `- <UTC ISO> phase=... lines_read="..." rate=...
eta=... cpu_ram="..."` — first check within 5 minutes of launch,
no gap over 5 minutes, terminal check at the terminal state.
`cpu_ram` carries per-core CPU + RAM utilization or states
explicitly that no sampler is reporting. The deterministic gate
`python3 tools/governance_gate.py live-record docs/live-log-records/<run-id>.md`
rejects a missing field, a >5m gap or a missing terminal state by
name; a run without its record is not claimed watched. The
governance workflow additionally enumerates terminal launched runs
(workflow_dispatch experiment workflows, since the record rule
landed 2026-12-25T08:08:11Z) against this directory on every run
and rejects live-log-record-missing:<run-id> by name after a
30-minute terminal grace (#243); a Reconstructed: record must
carry its gap shape or reject by name (#234).
