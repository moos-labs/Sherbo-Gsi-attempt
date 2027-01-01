# Sherbo-Gsi-attempt — AGENTS.md

**Single plan source: [`PLAN.md`](PLAN.md) in this repo.** Read it first;
audit code and workflows against it line by line. Memory, summaries and
older extractions are not sources. Every fixed gap is folded into
`PLAN.md` in place in the same motion — no amendments list, never
shorten the plan.

## Who builds

Moos builds everything himself. Ins has no role in this project at all,
not even review (Muhammad, 2026-12-23). Free reviewers review PRs
(PR-Agent, CodeRabbit, Sourcery, cubic, DeepSource — whichever are
configured and acting on the PR); Moos reads their findings, decides
which are correct, and merges. A green reviewer check is not
verification: read the review comments and the actual diff.

## Purpose

Live, comprehensive Grafana management, writing and reading by an
LLM-free controller. The template is ONE file, `attempt.config.json`, copied and filled
whenever a runner is needed; nothing else is called the template. Grafana home is Moos's stack `pinkimpatiens2422`
(`logs-prod-039`). Credentials: one full-permission bootstrap per
service, used only to mint, rotate and revoke; day-to-day work uses
scoped narrow tokens minted from it. Secrets live in repo secrets /
the vault, never in this repo or a log line. Token registry +
pre-use read-back audit: `docs/grafana-tokens.md` /
`clean/log_agent.py grafana-audit` (#134), effective permission
probed live per token (#214, `grafana-effective` step in every
clean-audit run). Legacy p1–p5 deleted
(#136); clean-owner is the only owner, no schedule triggers except the non-blocking mutmut-weekly report (REQ-044, #207).

## How it works (summary — PLAN.md governs)

- Each attempt gets its own Grafana folder, one stream per log source
  inside it, plus one special stream named `log agent audit`.
  `attempt.config.json` is the template file: sources as
  `{name, plantable}`, inspection gaps that may only narrow the pinned
  60–600 s countdown. Bad config is rejected by name in both the
  clean code and `tools/validate-config.sh`, identical verdicts on
  one shared corpus (#126). No field is silently dropped (#125):
  Grafana home pinned pinkimpatiens2422/logs-prod-039 and driving
  Loki push/query/uid, wrong home/unknown/credential nested keys
  reject, no run_id field (workflow RUN_ID).
- A new runner is a generated Action (#30):
  `python3 clean/log_agent.py new-runner <slug> <config>` derives
  `runner-<slug>.yml` from `clean-audit.yml` with the config pinned
  in, dispatch-only, nothing widened, collisions rejected by name.
  A new source is admitted to the owner read token by the bootstrap
  ensure `GRAFANA_CLOUD_TOKEN=<bootstrap> python3 clean/log_agent.py
  owner-selector <config>`: exact selector (sources + audit stream,
  no job matcher), policy/scopes/realm verified, update only when
  narrower, read back exact, widened/wrong policy rejected by name.
- First and only log source for now: the GitHub runner itself. Its
  actual job log streams to Grafana realtime, line by line, in the
  same stream as heartbeats, challenges, tests and results.
- Every source carries fixed heartbeats (initial beat, then every
  10 s from the tee forwarder). Heartbeat age over 15 s is a FAIL,
  measured at cycle start, verdict and end, and recomputed by the
  proof from the stream's own stamps.
- Planted lines are labelled by kind: `planted@source` (printed in
  the source log, must travel into the stream) or `planted@stream`
  (sent direct into the stream when a source cannot accept planting,
  `plantable: false`; absent from the source by design). Only the
  primary source may be plantable; a plantable secondary rejects by
  name (`config-source-plantable-secondary`, #128).
- Countdown: first challenge after 1 s, then random 60–600 s gaps,
  drawn uniformly from the feasible bound; a challenge never starts
  early; first actual within 3 s is the pinned tolerance (#132) and
  an unfittable gap/duration combo rejects pre-launch by name.
  Run identity carries `github.run_attempt` and same-attempt runners
  queue on an attempt concurrency lock (#131). The challenge goes into the log source's own stream, asking
  for the last 5 lines of every source; the owner answers over the
  REQ-064 control channel (REQ-065 answers; REQ-066 sish tunnel primary on fixed *.t.moos.sherbeeny.com, pinggy next, signed-comment
  fallback named by verdict, readiness proven in setup before the
  countdown clock), never via a per-challenge owner dispatch
  (deprecated, deleted only after live proof).
- The log agent belongs to the attempt owner — no other-party agent.
  It reads the logs live, line by line, moment by moment, reports
  anything strange, erroneous or unexpected to its owner (named
  kinds incl. bounded `unknown-line`, structural anomalies live
  bounded+deduped, `watch-query-failed` per episode — #133; accounting
  from `AUDIT start` onward, pre-start fixtures output step-gated),
  and puts
  its answers — only answers, never challenges — over the
  authenticated challenge channel (separate CHALLENGE_CHANNEL_SECRET,
  domain-separated HMAC; owner never holds the command credential),
  mirrored by the runner to the `log agent audit` stream, using
  its own dedicated tokens. It
  answers from the actual Grafana source streams, never from memory
  or summary.
- The runner checks every answer exactly against each source stream
  and streams the verdict, including the log agent's response time.
  Bounded window: 3 minutes. On mismatch, overtime or a
  dispatch/query/plant/answer-parse failure it warns and
  retries one challenge immediately (#132); a failing retry stops the runner
  at once with the stop reason, expected vs received answers, and
  response time (omitted when no answer was received).
- Proof is computed from the artefacts, never asserted: exact-line
  comparison against the GitHub job log (`identical=true`,
  `uncovered=0`), interleaving `true`/`false`/`undecidable`, and
  whole-log accounting closing with remainder 0, extra stream lines
  identity-checked as a multiset against `planted@stream` (#210),
  every class independently recounted (`recount_exact` +
  independent remainder, #212), diag pages cross-checked as a
  multiset (#211), and every shipped CLI subcommand without its
  required args/env rejecting by name, never a traceback (#217).
  Runner diag pages are a delayed final cross-check only — not
  streamed, not a realtime claim.

## Live log watch — every 5 minutes (#118)

No blind runs: live log reading is guaranteed before launch (output
streaming to stdout unbuffered through tee, verified advancing after
launch). Moos reads the live log himself in the browser every
5 minutes — delegated summaries and truncated progress comments are
not log reading. Rate and ETA are reported as soon as computed;
every update carries per-core CPU and RAM utilization, or states
explicitly that no sampler is reporting yet. On any failure the
FULL untruncated log is read before any redispatch, and the exact
failing step/test and traceback are named from it. Checkpoint/resume
is designed in before launch when runtime may exceed the job limit.
The watch mechanism body is [`docs/live-log-watch.md`](docs/live-log-watch.md):
every launch instantiates it as its watch (cron/hook every
5 minutes, fired immediately once to verify); an instruction
without a mechanism is treated as absent. The deterministic gate
`python3 tools/governance_gate.py docs .` goes red by name if this
rule or the mechanism body is removed.

## Issue + TDD governance (#119)

Every work item, gap and instruction is a GitHub issue with a real
label matching its content (not a title prefix, not a review-effort
label), worked through the issue, closed only when fully done;
partial merges carry no closing keywords. Every issue starts with a
failing test by name (TDD): the PR records `Issue:`, `Failing test:`,
`Red evidence:`, `Acceptance:` and `Live evidence:` (templates in
`.github/ISSUE_TEMPLATE/work-item.md` and
`.github/pull_request_template.md`). The deterministic, LLM-free
gate `.github/workflows/governance.yml` +
`tools/governance_gate.py` checks label presence and TDD-evidence
fields on literally every issue/PR/review event type and goes red
by name; models may only propose, the tool judges. It also proves
TDD chronology per open PR (named test red on base+test-files,
green on head, #268), re-queries live repo/ruleset settings and
reviewer/merge/label state every run (#266, #269; admin-only
settings from `docs/github-settings-evidence.json`, 30-day
freshness), and rejects plan amendments/shortening, disabled
reviewer configs, and closing keywords in any form incl. URL.

## Controls and tests

Before any green claim, the nine made-to-fail controls in PLAN.md
run on the final head and fail red by their own name, for their
own reason: `plant-off`, `heartbeat-stale`, `lossy`, `buffered`,
`diag-tail-broken`, `diag-hang`, `plant-source-direct`,
`plant-source-lost`, `anomaly`. All nine are implemented and
dispatchable today; control-check passes only on the exact
reason set (#129). A check that cannot go red on its own
defect proves nothing.

Two test types, both necessary, neither substitutes for the other:
build-time tests first (failing test by name before code, made-to-fail
fixtures, fake Loki / fixed clock; clean-code line coverage target
90% on the definition pinned in PLAN.md, measured by
`clean/coverage_gate.py` in the fixtures step, ratcheted, never
drops; requirements traceability gate — REQ IDs in PLAN.md,
tagged tests, OpenFastTrace in fixtures, #115) and runtime tests
(the template's embedded `runtime_tests`, full set required,
announced `phase=announced`/`phase=executed` every run and gated
by prove on real evidence per test, #127 — plus controls red by
name, planted
challenges/heartbeats, exact-line/interleaving/accounting proof,
the 900 s run). No unexercised path is claimed proven.

## Done means

A runner does all of the above continuously for at least 15 minutes
(900 s, `control=none`), running nothing but Grafana, heartbeats and
the random tests, with exact-line, interleaving and accounting proof
green on that same run and the controls red by name on the same head
before it. Historical proofs (2026-12-23 run 51257752843, PR #22;
2026-12-24 queue proof on `67c6f09d`) cover superseded heads only:
Final proof landed 2026-12-25 on main `a3080a74`: nine controls red
by name, then 900 s run 51727088679 success (exact/interleaved/
uncovered=0).

PLAN.md Known gaps is the single source for the open queue; this
file does not duplicate that list, so read PLAN.md for the current
gaps (the governance gate rejects an issue ref in this paragraph).

Historical queue proofs: handoff
re-proof #120 landed 2026-12-24, run 51609092337; fresh 4x8
mutmut #121 landed 2026-12-24, run 51629316403, merge
51639525067, total 3708 = killed 3217 + survived 487 +
suspicious 4; survivors docs/mutmut-survivors-121.md; terminal
fresh 4x8 #188 run 51681323692, merge 51685169428, total 3723 =
killed 3675 + survived 48 proven equivalents + suspicious 0,
docs/mutmut-survivors-188.md; coverage gate targets=9,
log_agent 1884/1887 = 99.84%, #208).
