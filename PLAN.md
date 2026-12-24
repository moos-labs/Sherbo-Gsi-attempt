# PLAN — Sherbo-Gsi-attempt

Restored 2026-12-23 on Muhammad's word. This is the plan he reviewed and
approved (sent 04:14 EET, corrected 04:27, ordered into the repo and
executed 04:30), rebuilt from his original 22:57 instructions plus his
updates folded into the items themselves. No amendments list. Updates
edit the item they belong to, in place. This file is the single plan
source; inspection audits against it; memory alone is not a source.
Every gap that gets fixed is folded into this plan at its proper
place in the same motion, since it is no longer a gap: the item it
belongs to is updated in place and it leaves Known gaps.

## Who builds

Moos builds everything himself. Ins has no role in this project at all,
not even review (Muhammad, 2026-12-23). Free reviewers review PRs;
Moos decides which findings are correct.

## The step

Focus only on live, comprehensive Grafana management, writing and
reading by an LLM-free controller. The goal is one reusable template file (defined below),
built one piece at a time: every new runner starts by copying and
filling that one file.

- Public repo `moos-labs/Sherbo-Gsi-attempt`.
- Tokens: one full-permission bootstrap credential per service, created up front and used only to mint, rotate and revoke; day-to-day work uses scoped narrow tokens minted from it.
- `AGENTS.md` points to this plan and explains the log agent in English.
- First issue: log agents setup.
- Grafana home is Moos's stack `pinkimpatiens2422` (`logs-prod-039`).

## The template file — one file only

The template is ONE file: `attempt.config.json`. It is the single
file copied and filled with a new runner's data whenever a runner
is needed (attempt name, Grafana home, log sources with their
`plantable` flags, inspection gaps). Nothing else is called the
template: `clean/log_agent.py` is the LLM-free controller code,
`.github/workflows/clean-audit.yml` is the audit workflow the
per-runner workflow is generated from, the generated
`runner-<slug>.yml` is that runner's workflow, and the whole
arrangement is the log-agent system. Muhammad's correction
2026-12-24: earlier wording let "template" drift across the
system, the config and the workflow; that drift is removed here
and every other use below carries its real name.

The template file explains itself (Muhammad, 2026-12-24): JSON has
no comments, so explanation lives in `_comment` fields inside
`attempt.config.json` (what it is, how to fill it, the exact
new-runner / owner-selector / dispatch steps, secret names never
values), stripped by the controller before validation, text only —
a non-text comment rejects by name. Handoff requirement: another
agent, internal subagent or a different assistant entirely, given
only the filled template file + the repo link and no extra
explanation, must fill it, launch runner(s), and get automatic
Grafana linking per log source defined in the template (folder,
dashboard, one stream per source). That handoff is a runtime test
of the template itself and must pass live before the template is
claimed reusable; Proven 2026-12-24 (#102): launch from the filled template file
succeeded live (run 51519586607, Grafana linking per source,
PROVE PASS); caveat recorded on #102 — a subagent handoff refused
on a safety check, so Moos launched directly with Muhammad's
explicit approval.

## Behaviour per attempt

Each attempt gets its own folder/group/project in Grafana.
Inside it, one stream ("branch") per log source listed in the template file
(`attempt.config.json`),
plus one special stream named `log agent audit`.

- A new GitHub Action is created whenever a new runner is needed.
  Implemented (#30 remainder): `python3 clean/log_agent.py new-runner
  <slug> <config>` generates `.github/workflows/runner-<slug>.yml` from
  `clean-audit.yml` with the filled attempt config pinned into every
  job's `ATTEMPT_CONFIG_JSON` (no dispatch input can override it),
  a unique workflow name and concurrency group, and the audit workflow's
  permissions, pinned actions, step timeouts and secret names unchanged
  — nothing widened. The generated workflow is `workflow_dispatch`-only
  (no push trigger, so a new runner never double-fires beside the
  audit workflow), byte-stable for the same slug+config, and generation
  rejects by name on a slug collision with an existing workflow, an
  invalid slug, a config that fails the config validation, or an
  audit workflow that has drifted from the anchors the generator rewrites.
- The action reads the template file (`attempt.config.json`), copied
  and filled with the new runner's data: which log sources to stream live, and how the
  follow-up is inspected at random. Implemented (#30): `attempt.config.json`
  carries sources as `{name, plantable}` plus inspection gaps that may only
  narrow the pinned 60–600 s countdown; bad config is rejected by name in
  both the clean code and `tools/validate-config.sh`; the challenge asks
  the last 5 lines of every configured source (single-source payload keeps
  its legacy shape), the forwarder heartbeats every source, and the owner
  receives the audit's exact config in the dispatch. A new source also
  needs its name added to the owner read-token selector before its
  challenges can pass — implemented (#30 remainder) as the bootstrap
  ensure below.
- Owner read-selector extension (#30 remainder): the selector admitting
  exactly the configured sources plus `log agent audit` — escaped,
  sorted, deduped, no job matcher, so the job label is never widened —
  is computed from the template file (`attempt.config.json`) and ensured on the
  `clean-owner-read` Grafana Cloud access policy by
  `GRAFANA_CLOUD_TOKEN=<bootstrap> python3 clean/log_agent.py
  owner-selector <config>`. The ensure verifies the policy identity,
  `scopes == [logs:read]` and the single stack realm before touching
  anything, updates via the Grafana Cloud API only when the current
  selector is a strict subset of the computed one (already-exact is a
  no-op), reads the policy back exact, and rejects by name on a wrong
  policy, extra scopes, a widened or foreign-shaped current selector,
  a mismatched read-back, or a missing bootstrap token — no fallback
  token, and the bootstrap credential is never a runner secret.
- The runner executes the LLM-free commands in that file: create the
  attempt's Grafana folder, create one stream per source inside it,
  and run the log tests automatically. Implemented (#29): the clean
  audit first ensures the attempt's own folder on the pinned home stack
  (create-or-reuse by exact title, duplicate/wrong-stack/missing-token
  rejected by name) with a dashboard inside it — one Loki panel per
  source plus `log agent audit` — both read back exact before the run
  proceeds; the attempt name comes from the template file (`attempt.config.json`). Streams
  are attempt-scoped by label (#29 remainder): every push carries
  `attempt=<attempt>` beside `job`/`source`, and every query and
  dashboard panel selects it, so another attempt's lines cannot enter
  this attempt's proof; panel exprs and datasource uid are read back
  exact (titles alone would pass a widened panel). The folder step
  verifies the configured datasource uid exists on the pinned stack
  as a Loki datasource and that its token is the scoped
  `gsi-attempt-folder` service account — wrong uid, wrong identity,
  duplicate folder or missing token reject by name, no fallback.
  Minting/rotating Grafana Cloud access policies and extending the
  owner read LBAC selector per new source stay bootstrap work
  outside the runner (the cloud-admin credential is deliberately
  not a runner secret; the folder service account cannot list
  service accounts or access policies); the selector extension is
  the `owner-selector` ensure above (#30 remainder), and the attempt
  label is admitted by the existing subset selector, proven by the
  owner answering on the attempt-labelled stream.
- First and only log source for now: the GitHub runner itself.

## Heartbeats and planted lines

Every source stream carries fixed heartbeats, so silence is
distinguishable from failure. Implemented (#32): the tee forwarder
itself heartbeats every source — initial beat plus every 10 s — for
as long as any streamed step runs (seq-reset, folder, fixtures,
audit), taking the same lossy/buffered path as work lines and
suppressed under `plant-off` so controls stay red for their reason;
a heartbeat push failure fails the step by name. Jobs that run after
the source ends (prove, control-check) do not heartbeat the source
stream: that would fake liveness of a dead source. Their results
still land in the source stream (#39): prove pushes its `PROOF` /
`REJECT` / `CONTROL-EXPECTED-RED` lines and control-check its
`CONTROL-CHECK` line as the named `result@stream` class (`seq=0`,
no heartbeat), read back exact — a result that does not land fails
by name (`result-not-streamed`). The class is counted in the proof
(`result_stream=`) and excluded from exact-line accounting,
interleaving, heartbeat liveness, diag cross-check and anomaly
scanning, so a result can neither fake liveness nor corrupt its
own proof on a re-run.

Liveness is measured, not assumed (#9): heartbeat age over 15 s is a
FAIL. The audit checks newest-heartbeat age per source before every
challenge (60 s cycle-start bound) and at every verdict and at the
end (15 s bound), and the proof recomputes the longest heartbeat gap
and the tail gap from the stream's own mono stamps — a source that
died early still has last-5 lines, so heartbeat existence alone
proves nothing. `buffered`/`lossy`/`plant-off` keep their own red
reason and are not re-labelled stale.

Challenges and heartbeats are planted in the log source itself, so
silence can be told apart. If a log cannot accept planting in its
source, they are sent to Grafana directly into that source's stream.

Implemented (#33): a source with `plantable: false` in the template file
(`attempt.config.json`) receives its heartbeats, challenges and canary direct into its
stream as `planted@stream` — never printed into the job log — and the
interleaving proof counts those direct heartbeats as heartbeats while
the arrival/mono ratio stays decided by the tee'd work lines. A
plantable primary keeps the proven `planted@source` printed path.

Every planted line starts with a label saying which kind it is:

- `planted@source` — planted in the source log itself; it must appear
  in the source and travel into the stream.
- `planted@stream` — sent directly into the source's Grafana stream;
  absent from the source by design, counted as its own class.

## Runner logs, realtime

The actual GitHub job log streams to Grafana realtime, line by line as
generated, in the same stream as heartbeats, challenges, tests and
results. Synthetic heartbeats alone are a deviation.

How the mix works (measured, not assumed):

- Tee gives realtime shell-step lines into the source stream.
- Runner diag pages give complete coverage, delayed; they are a final
  independent cross-check only — not streamed, not a realtime claim.
  Implemented (#34): the audit job's final step reads the runner's
  `_diag/pages` (bounded poll for the delayed tail, bounded read so a
  hung pages read is `diag-hang` by name), checks every streamed seq
  line except the `planted@stream` and `result@stream` (#39, `seq=0`,
  postdates the audit job) classes appears exact in the pages
  and the tail (`AUDIT done`) is present — a cut tail is
  `diag-tail-broken`, a mid-stream hole `diag-mismatch`, no pages
  `diag-absent` — and pushes the `DIAG` verdict to the audit stream;
  the proof job fails by that name unless the verdict is PASS.
- 100% realtime including preamble, actions and post-job is not
  available on a hosted runner; every line that cannot be on both
  sides sits in a named class with its own count and reason.

Proof, computed from the artefacts, never asserted:

- Exact-line comparison of the Grafana stream against the GitHub job
  log: `identical=true`, `uncovered=0`, extra stream lines only the
  counted `planted@stream` and `result@stream` (#39) classes.
- Interleaving: a live tee cannot let a step's lines run longer than
  one heartbeat interval without a heartbeat landing between them.
  `interleaved` is `true` / `false` / `undecidable`; the goal is
  `true`. Implemented (#37): too few points or a span shorter than
  one heartbeat interval is `undecidable` (proof fails it by name,
  `interleaved-undecidable` — only `true` passes), and the proof
  measures the longest first-to-last work-line run inside any
  heartbeat-free segment (`max_work_run_ms` on the PROOF line);
  over one interval is `false` / `work-run-too-long`, so heartbeat
  density alone cannot carry a bare tail.
- Whole-log accounting closes: total = compared + sum of named
  classes + uncovered, remainder 0. The `result@stream` class
  (#39, prove/control-check results) is counted by name and is
  never extra/uncovered.

## Challenges and the log agent

- Countdown: first after 1 second, then random 60–600 seconds.
  Implemented (#40): the schedule starts at exactly 1 s for every
  source set (secondary streams are seeded at audit start so their
  last-5 exists then; the canary check runs after the first challenge
  instead of delaying it), each gap is drawn uniformly from the
  feasible narrowed bound rather than capped after drawing, a
  challenge never starts before its scheduled offset or before the
  previous actual start plus its gap, and the proof rejects a
  schedule or actual start that is not exact by name
  (`countdown-inexact`).
- When the countdown hits zero, the runner sends a challenge into the
  log source's own stream, asking for the last 5 lines of every
  source to be put in the audit branch by the log agent.
- The log agent belongs to the attempt owner — no other-party agent;
  communication between owner agent and his log subagent is direct and guaranteed.
- The log agent reads the logs live, line by line, moment by moment, and
  reports anything strange, erroneous or unexpected to its owner.
  Implemented (#36): the audit dispatches the owner's log agent in watch
  mode at attempt start; it polls every source stream (2 s, deduped
  catch-up so a late start misses nothing) with the owner's own tokens,
  reports error/reject/warning/challenge-mismatch lines to the
  `log agent audit` stream and its own job log as they appear, then a
  structural scan (seq gap/duplicate, heartbeat gap over the 15 s pin,
  malformed trailer) and a `WATCH-REPORT` accounting for every line
  read. A `control=none` run without that report fails the proof by
  name (`watch-absent`); credential-like lines are reported redacted.
- The log agent puts its answers on the `log agent audit` stream. Only
  the answers go there; challenges never do. Implemented (#41): the
  owner answers with its own dedicated `logs:write` policy
  (`clean-owner-write`), never the shared audit-writer token, and a
  missing owner token rejects by name instead of falling back; the
  owner push path refuses any stream but `log agent audit` by name.
  Grafana LBAC label selectors apply to read scopes only — a write
  policy carrying a selector is rejected by the Cloud API (proven
  2026-12-23) — so write restriction is Grafana's separate-token-per-
  sender model plus that code guard.
- The runner checks every answer against each source stream of its
  attempt and streams the results in the source log (or directly to stream if planting to source is not possible) including response time of the log agent between receiving the challenge and answering it. It keeps running while all answers match exactly within a
  bounded window (3 minutes).
- On mismatch or response time longer than the window, the runner shows the failed result with a warning that it will retry another challenge now. failing a retry makes the runner stops immediately with an explicit error:
  the stop reason (wrong answers or exceeding window), the expected answers, and the received answers, response time (never if no answers were received).
  Implemented (#13): every challenge streams its measured response time
  (dispatch to answer observed) on the verdict line; mismatch or overtime
  prints a warning and retries one challenge immediately; a failing retry
  stops with `stop_reason`, expected vs received and the response time,
  omitted when no answer was received. The proof only counts an exact
  cycle that carries its response time, and answers must belong to
  challenged nonces (failed-attempt answers included, strangers rejected).

## Controls — made to fail, red by name

Before any green claim, these controls run on the final head and must
fail by their own name, for their own reason:

- `plant-off` — planting armed off; no planted lines, red by name.
- `heartbeat-stale` — initial beat then silence; age/gap FAIL by name.
- `lossy` — the tee drops lines; accounting shows them uncovered.
- `buffered` — the tee holds output to EOF; arrival span collapses.
- `diag-tail-broken`, `diag-hang` — the pages cross-check broken or
  hung.
- `plant-source-direct` — source line pushed direct, not printed.
  Implemented (#35): heartbeats/challenges/canaries push direct as
  `planted@source`; prove compares the exact `planted@source` multiset
  in job log vs stream and fails red by this name on any stream-only
  line (generic gate, every run).
- `plant-source-lost` — tee drops `planted@source` lines.
  Implemented (#35): tee prints but does not push them; the same
  multiset comparison fails red by this name on any log-only line.
- `anomaly` — a planted error line must be reported by name
  (`error-line`) by the owner's live watch; unreported is red by name
  (`anomaly-not-reported`).

Step and job timeouts are bounded and named in the workflow.
Implemented (#38): every step in clean-audit, clean-owner and pr-agent
carries its own `timeout-minutes` (checkout/validate/reset 2, folder/
fixtures 5, diag 6, prove/control-check 8, audit 40 — above the 900 s
goal and the 1200 s duration cap, under the 45 m job — owner/watch 27
above the 1500 s watch cap under the 30 m job, PR-Agent 14 under a 15 m
job); a fixture asserts no step in those workflows is unbounded.

Dispatch inputs are hardened (#42): `control` and owner `mode` are typed
choice inputs (control options exactly the controls in the clean code),
`duration_s` is a number input, and an in-workflow validation gate plus
the audit entry itself reject an unknown control/mode or an out-of-range
duration by name before any work — choice inputs cannot be dispatched
invalid via the API, so the code gate is what an env/code path hits.
Inputs reach shell only through env, never interpolation.

Every action reference is pinned to a full 40-character commit SHA with
its version in a comment (#43) — `actions/checkout` v4.4.0 and
`the-pr-agent/pr-agent` v0.51.0, SHAs resolved and verified through the
GitHub API; a fixture asserts no mutable ref survives in any workflow.

## Done means

This step is complete when a runner does all of the above and runs
continuously for at least 15 minutes (900 s, `control=none`), running nothing but Grafana, heartbeats and the random tests — with the exact-line, interleaving and accounting proof green on that same run, and the controls red by name on the same head before it.

Proven 2026-12-23: controls red by name (runs 51255141164,
51255997260, 51256725790), 900 s run 51257752843 PASS — 3/3
challenges exact, `identical=true`, `interleaved=true`,
`uncovered=0`; merged to main in PR #22 (`c8435b1c`), issue #1 closed.

Final queue proof 2026-12-24 on main `67c6f09d` (all queue issues
closed, build-time coverage 1346/1358 = 99.12% gated + ratcheted):
the nine controls red by name on that head — plant-off 51459726561,
heartbeat-stale 51459746202, lossy 51459761797, buffered 51459783701,
diag-tail-broken 51459801743, diag-hang 51459819275,
plant-source-direct 51459835271, plant-source-lost 51459851833,
anomaly 51459868910 (prove failure + control-check success each) —
then 900 s `control=none` run 51461589531 on the same head:
audit step 919 s continuous, diag cross-check success, prove
success, i.e. `verdict=PASS`, `identical=true`
(exact-line-ordered), `interleaved=true`, `uncovered=0` by the
prove gate. This paragraph is the only change after that head
(docs-only); no code changed after the proof.

## Live log watch — every 5 minutes (Muhammad, 2026-12-24)

Anything Moos launches, GitHub or not, is watched live: no blind
runs (live log reading guaranteed before launch, output streaming
to stdout unbuffered, verified advancing after launch); Moos reads
the live log himself in the browser every 5 minutes — delegated
summaries and truncated progress comments are not log reading;
rate and ETA are reported as soon as computed; every update
carries per-core CPU and RAM utilization, or states explicitly
that no sampler is reporting yet; on any failure the FULL
untruncated log is read before any redispatch, and the exact
failing step/test and traceback are named from it. Checkpoint/
resume is designed in before launch when runtime may exceed the
job limit. Every work item, gap and instruction in this plan is
a GitHub issue with a real label, worked through the issue and
closed only when fully done; partial merges carry no closing
keywords.

## Known gaps — authorised, in execution

No unimplemented plan behaviour remains: the last item, new-Action-
per-runner generation and owner read-selector extension per source
(#30), is implemented above, and the 90% build-time coverage target
(#49) is met and gated in Tests below. Muhammad authorised execution
of the whole queue 2026-12-23 16:35 EET, in dependency order, under
leadership + deep inspection; every unimplemented plan item is an
open issue, and none remains open. `AGENTS.md` points to this plan
and `README.md` describes the clean path (#31).

## Tests — two types, both necessary, 90% coverage

Where each type lives (Muhammad, 2026-12-24): the template embeds
its OWN runtime/operation tests in its `runtime_tests` field
(folder-readback, heartbeat-liveness, challenge-last5,
stream-identity, owner-watch), executed automatically by every run
and announced as `RUNTIME-TEST ... embedded-in-template` lines in
the source log; an unknown or duplicated runtime test rejects by
name. Build-time tests, on whose basis the template was built, stay
in separate files (`clean/test_log_agent.py`, coverage gate) and
are never embedded in the template.

1. **Build-time tests** (during development): test-first, every issue
   starts with a failing test by name; made-to-fail fixtures; fake
   Loki and fixed clock so audit/owner/prove are testable without
   real Grafana. Line coverage of the clean code target **90%**,
   ratcheted — never drops. The definition is pinned (#49): whole-file
   `clean/log_agent.py`; denominator = distinct lines in its
   code-object line tables (`co_lines`); numerator = `settrace` +
   `threading.settrace` line events while running every `test_*` in
   `clean/test_log_agent.py` in file order except `test_seq_lock`
   (multiprocessing), import of `log_agent` included. No line is
   excluded from the denominator and no code is deleted or weakened to
   buy coverage; tests assert behaviour (made-to-fail where a gate),
   not mere execution. `clean/coverage_gate.py` measures exactly this
   and rejects by name below the 90% floor (`REJECT
   coverage-below-90`) and below the ratchet value measured on main
   after #49, 99.11% (`REJECT coverage-ratchet-drop`) — a drop that
   stays above 90% still goes red; it runs
   in the clean-audit fixtures step (a ~25 s re-run under trace,
   inside the step timeout), so the ratchet is mechanical, not a
   claim. Earlier figures (42.1% at the first baseline, 88.2% later)
   used different denominators and are superseded by this definition:
   on main `50cadc16` it measured 1062/1349 = 78.72% before #49 and
   1346/1358 = 99.12% after (the denominator grew by the
   unknown-command reject and the runner env-echo accounting class); the uncovered remainder is the live
   command exits (audit/owner/watch/diag/prove/control-check/folder/
   reset-seq success paths) and one heartbeat-error race line, all
   exercised by the runtime tests instead. An unknown or missing CLI
   command rejects by name (`REJECT unknown-command`), never a silent
   exit 0 (#49). Independent cross-check (#71, Muhammad's order):
   coverage.py --branch over the same file, fixtures via the script
   entrypoint (which includes test_seq_lock — four explicit
   processes released by a Barrier, each claiming 10 seqs, because
   Pool.map can hand all claims to one worker under parallel load
   and fail the distinct-pids assert though seq() is correct,
   proven 2026-12-24; the pinned gate excludes
   it, the one named delta between the two measurements) (run
   51481187008, head 81b23d08) measures 1172 statements, 10 missed,
   546 branches, 18 partial = 98% branch coverage, consistent with
   the settrace gate's 1346/1358 = 99.12% line figure on the same
   head; the missed/partial lines are the live command exits named
   above. The dispatch-only workflow
   (.github/workflows/coverage-mutmut.yml) re-runs this cross-check
   and a mutmut mutation run (covering-test selection by coverage
   context, survivors re-checked with --rerun-all) and posts both
   reports to the issue; every long step streams its output live
   to the Actions log through tee (unbuffered producer, pipefail
   so the step exit stays the producer's), the captured file
   still feeding the existing tail/report posting unchanged —
   output hidden in a /tmp
   redirect until EOF is a defect (#71; run 51481187008 was
   cancelled for exactly that). The mutmut step additionally
   PATCHes one live-progress issue comment every 60 s with a
   bounded output tail (last 2000 bytes, carriage returns split —
   mutmut's progress is one growing line, and an unbounded tail
   outgrows the comment and kills the run, as runs 51488269038
   and 51493250580 died near 75 mutants) and refuses to launch
   (`REJECT live-progress-unavailable`) if that comment cannot be
   posted first — no blind runs, live reading guaranteed before
   launch and verified advancing after it. The mutmut step also
   checkpoints `.mutmut-cache` (consistent sqlite snapshot plus a
   meta file carrying the hash of the mutated code, tests and
   mutmut config) to the `mutmut-checkpoint` branch every
   `checkpoint_interval_s` (default 300) from inside the run —
   a post-job cache save does not run on timeout/cancel, so the
   periodic push is the resume guarantee — and a later dispatch
   restores it only when the code hash matches exactly (mismatch,
   missing or corrupt cache rejects by name and starts fresh);
   the live-progress comment carries the checkpoint status and
   per-core/RAM utilization, five consecutive progress-PATCH
   failures reject by name (`REJECT live-progress-lost`) only
   after a final checkpoint push — a kill path never discards
   progress since the last periodic checkpoint — three
   consecutive checkpoint failures reject by name
   (`REJECT checkpoint-lost`), and a short `mutmut_timeout_s`
   dispatch proves the save/restore path before a full run relies
   on it. mutmut 2.5.1 is sequential (one mutant at a time, each
   spawning a fresh pytest whose startup dominates the ~6 s per
   mutant), so a single runner idles at ~7% per core; the job
   therefore shards across 4 matrix runners x 8 parallel processes
   (32 shards, ~87 mutants each, Muhammad's design), each owning lines
   `shard mod 32` via `MUTMUT_SHARD` in mutmut_config.py
   (line-index ownership, identical after resume; partition
   proven by test_mutmut_shard_owns_partition), each shard with
   its own checkpoint branch; each runner aggregates its
   8 shards in one live-progress comment with per-core/RAM util.
   Shard slices alone prove nothing about the union, so the
   dispatch-only merge workflow (.github/workflows/coverage-mutmut-merge.yml)
   fetches every shard checkpoint branch (32-shard checkpoints are
   namespaced `mutmut-checkpoint-32-<shard>` so a different shard
   count can never overwrite them — a failed 32 attempt overwrote
   six final 16-shard checkpoints on 2026-12-24 — legacy 16-shard
   branches keep the un-namespaced name; a shard never pushes a
   0-mutant cache over a good checkpoint, `checkpoint-empty-cache`
   push skipped, after a baseline-failed shard did exactly that),
   validates its meta
   (code hash, shard identity, optional expected run id so branches
   overwritten by another sharded run reject instead of mixing;
   missing/meta-mismatch/corrupt shard rejects by name) and merges
   with exact accounting (mutmut_merge.py: identical non-status rows
   per mutant id or REJECT merge-schema-mismatch, two real statuses
   REJECT merge-conflict, untested in any shard is incomplete,
   skipped in every shard is the uncovered-line class), posting the
   merged accounting and survivors; honest red on incomplete or
   survivors. Mutation result (#71, terminal): 16-shard run
   51497339318 plus rerun 51508410397 of the six shards whose
   checkpoints a later 32-shard attempt overwrote (1,3,7,9,11,12),
   merged run 51514897917 with exact accounting — total 2776 =
   killed 1754 + survived 996 + timeout 19 + suspicious 7,
   untested 0, conflicts 0 (kill rate 63.2%). Every non-killed
   mutant is named with its class in docs/mutmut-survivors-71.md:
   cosmetic/default classes (numeric 361, string 330, output 73)
   documented by name; real-weakness classes (condition/boundary
   95, arithmetic 77, other-logic 60) are the named
   test-improvement queue, densest at run_kind/challenge-count/
   gap-bound lines. Other-logic queue (#101, 69 named incl.
   timeouts): 66 killed by test_mutmut101_* behaviour assertions
   (each mutant re-applied locally, red by name; green on the
   original), 3 proven equivalent and documented in the tests
   (498 preserved else-True, 1569 done=None, 1987 empty-root
   continue) — no test can distinguish those from the original.
   Condition/boundary queue (#100, 102 named incl. timeouts):
   99 killed by test_mutmut100_* boundary assertions (each mutant
   re-applied locally, red by name; green on the original), 3 proven
   equivalent and documented in the tests (1062 schedule
   break->continue at target, 2493 accounting-sum reason unreachable
   because every job-log line increments exactly one class, 2615
   expected-red control clause with no EXPECTED_RED["none"] entry).
   Merge defects found and fixed on the way:
   reserved-word sqlite column quoting, volatile
   baseline_time_elapsed excluded from schema identity, ok_/bad_
   status normalization. Reusable parallel re-run (#107, Muhammad
   2026-12-24, mutmut re-runs after every development cycle): for
   this mutmut purpose only, ONE parallel-mutmut template file
   `mutmut-parallel.template.yml` (distinct from the log-agent
   template file `attempt.config.json` above; neither word use
   refers to any other file) (self-explaining
   comments) sets total_shards, runners, parallel_per_runner,
   shard_subset, resume and checkpoint interval; dispatch inputs to
   `.github/workflows/mutmut-parallel.yml` override any field, the
   planner (tools/mutmut_parallel_plan.py, build-time tests in
   tools/test_mutmut_parallel_plan.py) rejects invalid/capacity-
   exceeding configs by name and assigns contiguous shard blocks per
   runner (4x8 default: runner0 0-7 ... runner3 24-31; 1x6 and
   subset repairs are the same file with different numbers).
   Checkpoints stay namespaced `mutmut-checkpoint-<total>-<shard>`
   with the empty-cache guard; resume=false is fresh mutant
   execution and is the proof standard — a restored checkpoint never
   masquerades as fresh execution. Live-progress comment with
   per-core/RAM util is posted before launch or the run rejects.
2. **Runtime tests** (during the run): controls red by name, planted
   challenges/heartbeats in the source itself, exact-line,
   interleaving and accounting proof, the 900 s run. Runtime coverage
   means every behaviour in this plan exercised live; no unexercised
   path is claimed proven.

Neither type substitutes for the other.
