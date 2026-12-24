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
