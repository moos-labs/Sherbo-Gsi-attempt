# Sherbo-Gsi-attempt

Public repo `moos-labs/Sherbo-Gsi-attempt`. Clean GSI attempt log-agent system (the one template file is `attempt.config.json`, copied and filled per runner): live comprehensive logs in Grafana,
LLM-free control. **The plan is [`PLAN.md`](PLAN.md)** — the single
plan source. [`AGENTS.md`](AGENTS.md) is the short operating summary.

## The clean path

Two workflows, one Python module (`clean/log_agent.py`, tests in
`clean/test_log_agent.py`):

- `.github/workflows/clean-audit.yml` — the runner/audit side.
  Inputs: `control` (default `none`) and `duration_s` (default `90`;
  the goal run is `control=none`, `duration_s=900`).
- `.github/workflows/clean-owner.yml` — the attempt owner's log
  agent: live watch plus challenge answers, with its own dedicated
  read/write tokens.

The legacy step-by-step workflows/tools that led here are deleted
(#136, archive pointer in `docs/legacy-p1-p5.md`); `clean-owner` is
the only owner path and no workflow carries a schedule trigger except the non-blocking mutmut-weekly report (REQ-044).
Build-time fixtures run on every PR (`.github/workflows/ci.yml`, the
required `fixtures` check on protected main).

### New runner, new source (#30)

A new runner gets its own generated Action; a new source gets added
to the owner read-token selector. Both are bootstrap steps,
run where the repo is edited — never inside a runner:

```sh
# generate .github/workflows/runner-<slug>.yml from clean-audit.yml
# with the filled attempt config pinned in (dispatch-only, no push
# trigger, same permissions/pinned actions/timeouts/secret names;
# slug collision or bad config rejects by name)
python3 clean/log_agent.py new-runner <slug> <config.json>

# extend the clean-owner-read LBAC selector to exactly the config's
# sources + `log agent audit` (no-op when already exact, read back
# exact, widened/wrong policy rejects by name; bootstrap token from
# the environment only, never a runner secret)
GRAFANA_CLOUD_TOKEN=<bootstrap> python3 clean/log_agent.py owner-selector <config.json>
```

### What a `clean-audit` run does

1. **Template file.** `attempt.config.json` names the attempt, the
   Grafana home (`pinkimpatiens2422`, `logs-prod-039`), the log
   sources (`{name, plantable}`) and inspection gaps that may only
   narrow the pinned 60–600 s countdown. Bad config is rejected by
   name in the clean code and `tools/validate-config.sh` (identical
   verdicts on one shared corpus, #126). No field is silently
   dropped (#125): the Grafana home is pinned and drives Loki
   push/query/uid, a wrong home or unknown/credential nested key
   rejects, and there is no `run_id` field (workflow `RUN_ID`).
2. **Attempt folder.** Ensures the attempt's own Grafana folder
   (create-or-reuse by exact title; duplicate, wrong stack or missing
   token rejected by name) with a dashboard inside it — one Loki
   panel per source plus `log agent audit` — both read back exact,
   with live retention, folder/dashboard permission state and a
   version-checked dashboard save asserted (#134).
3. **Fixtures.** Build-time tests run in the workflow before the
   audit step.
4. **Audit.** The actual job log streams realtime, line by line,
   through the tee forwarder into each source stream, mixed with
   heartbeats (initial beat, then every 10 s), planted challenges
   and verdicts. Heartbeat age over 15 s fails by name. Countdown:
   first challenge at 1 s, then random 60–600 s gaps; each challenge
   (in the source's own stream) asks for the last 5 lines of every
   source. The owner's log agent answers on the `log agent audit`
   stream only. Answers are checked exactly; the verdict streams the
   response time (whole seconds, 1 s poll). Mismatch, overtime
   (3-minute window) or a dispatch/query/plant/answer-parse failure
   warns and retries one challenge immediately (#132); a failing retry stops the run
   with stop reason, expected vs received, and response time.
   Run identity carries `github.run_attempt` and same-attempt
   runners queue on an attempt concurrency lock (#131).
5. **Prove.** A separate job recomputes the proof from the artefacts:
   exact-line identity against the GitHub job log (`identical=true`,
   `uncovered=0`), interleaving, whole-log accounting, heartbeat
   gaps, countdown exactness, challenge/response-time accounting,
   the owner's watch report and each embedded runtime test gated on
   its real evidence (`runtime_tests=<name>:pass|fail`, #127). Any
   failure is named on the `PROOF` line.
6. **Control-check** (control runs only). Asserts the run went red
   for its own named reason — a control that fails for the wrong
   reason, or passes, fails this job.

### The owner's log agent (`clean-owner`)

Dispatched by the audit at attempt start (watch mode) and woken per
challenge. It polls every source stream live (2 s, deduped catch-up
from `AUDIT start` onward; pre-start fixtures output is step-gated,
not an attempt anomaly),
reports error/reject/warning/mismatch lines, the bounded named
`unknown-line` class, and structural faults live bounded+deduped
(seq gap/duplicate, heartbeat gap/silence, malformed trailer,
`watch-query-failed` per episode — #133) to the
`log agent audit` stream and its own job log as they appear, and
answers each last-5 challenge from the actual Grafana streams with
its own tokens — read selector-scoped, write dedicated to owner
answers and code-guarded to the audit stream. Credential-like lines
are reported redacted. A `control=none` run without its
`WATCH-REPORT` fails the proof by name (`watch-absent`), and defect
kinds in the report fail prove as `watch-anomaly`.

### Controls — made to fail, red by name

`control` input selects the defect; everything else is identical.

| control | defect | must go red as |
|---|---|---|
| `none` | — (the passing run) | audit + prove green |
| `plant-off` | planting armed off | `plant-off` |
| `heartbeat-stale` | initial beat, then silence | `heartbeat-stale` |
| `lossy` | tee drops lines | `uncovered-lines` |
| `buffered` | tee holds output to EOF | `not-interleaved` |
| `anomaly` | planted error line in the source | reported `error-line`; prove red only as a control (`control-cannot-be-goal`) |
| `diag-tail-broken` | diag pages tail cut | `diag-tail-broken` |
| `diag-hang` | diag pages read hung | `diag-hang` |
| `plant-source-direct` | `planted@source` line pushed direct, not printed | `plant-source-direct` |
| `plant-source-lost` | tee drops `planted@source` lines | `plant-source-lost` |

All nine controls are implemented and dispatchable;
control-check passes only on the exact reason set (#129).
Final proof landed 2026-12-25 on main `a3080a74`: nine controls
red by name, then 900 s run 51727088679 success.

## Credentials

Never in this repo, never in a log line. Repository secrets used by
the clean path: `LOKI_PUSH_URL`, `LOKI_USER_ID`, `LOKI_WRITE_TOKEN`,
`LOKI_READ_TOKEN`, `LOKI_OWNER_READ_TOKEN`, `LOKI_OWNER_WRITE_TOKEN`,
`GRAFANA_FOLDER_URL`, `GRAFANA_FOLDER_TOKEN`. A missing credential is
a `REJECT` naming the variable — never a warning that leaves the run
green. Bootstrap credentials mint/rotate/revoke only; day-to-day work
uses the scoped tokens above. Registry (names/ids/scopes, rotation):
`docs/grafana-tokens.md`; verify before dispatch with
`python3 clean/log_agent.py grafana-audit attempt.config.json`
(bootstrap + folder tokens from the environment only).

## Live log watch + governance (#118, #119)

No blind runs: live log reading is guaranteed before launch (output
streaming to stdout unbuffered through tee, verified advancing);
Moos reads the live log himself in the browser every 5 minutes —
delegated summaries and truncated comments are not log reading.
Rate and ETA are reported as computed; every update carries
per-core CPU and RAM utilization, or states explicitly that no
sampler is reporting yet. On failure the FULL untruncated log is
read before any redispatch, naming the exact failing step/test and
traceback. Checkpoint/resume is designed in before launch when
runtime may exceed the job limit. The watch mechanism body is
[`docs/live-log-watch.md`](docs/live-log-watch.md), instantiated as
a cron/hook watch for every launch. Every work item is a GitHub
issue with a real label, starting with a failing test by name
(TDD); `.github/workflows/governance.yml` +
`tools/governance_gate.py` (deterministic, LLM-free) gate label
presence and TDD evidence on issue/PR events, red by name.

## Tests

Two types, both necessary (PLAN.md): build-time tests first —
failing test by name before code, made-to-fail fixtures, fake Loki /
fixed clock, clean-code coverage target 90% ratcheted
(`python3 clean/coverage_gate.py` from the repo root measures the
pinned definition in PLAN.md and rejects by name below 90%; it also
runs in the workflow fixtures step, beside the requirements
traceability gate, #115) — and runtime tests: the template's
embedded `runtime_tests` (full set required, announced
`phase=announced`/`phase=executed`, gated by prove on real
evidence, #127), controls red by name, planted
challenges/heartbeats,
exact-line/interleaving/accounting proof, the 900 s run
(15 minutes continuous, `control=none`). The 2026-12-23 run
51257752843 (PR #22) and the 2026-12-24 queue proof are
historical, superseded heads; final proof landed 2026-12-25 on
main `a3080a74` (nine controls red by name, then 900 s run
51727088679 success, exact/interleaved/uncovered=0; #121
survivor follow-ups #166-#171, all closed 2026-12-24 by
test_mutmut121_* exact assertions, equivalents proven in test
comments); handoff re-proof #120 landed
2026-12-24, run 51609092337; fresh 4x8 mutmut #121 landed
2026-12-24, run 51629316403, merge 51639525067, total 3708 =
killed 3217 + survived 487 + suspicious 4 + timeout 0;
terminal fresh 4x8 #188 run 51681323692, merge 51685169428,
total 3723 = killed 3675 + survived 48 proven equivalents +
suspicious 0, docs/mutmut-survivors-188.md; coverage gate
targets=9, log_agent 1884/1887 = 99.84%, #208).
