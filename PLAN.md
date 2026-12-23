# PLAN

The logging audit: what is being built, why each piece exists, and what number proves it. This is
the only plan. Rulings change the item they belong to, in place; there is no amendments list, and
nothing is removed when it is superseded - a superseded item stays with the ruling that superseded
it, so the record of what was decided against survives.

Every item carries its own verification criterion. Where the criterion is a measurement, the number
it must produce is in the item. An item with no checkable criterion is a finding against this plan,
not a wording problem.

Items 1-20 were written from the implementation. **The goal is enumerated at the end of this file**,
one element per line of `AGENTS.md`, and items 21-30 exist because that enumeration found nineteen
goal elements with no item. The enumeration is the check on the plan; the items are derived from it
and not the other way round.

## The claim boundary

Two claims, on two bases, and no green on one is a green on the other.

- **Realtime claim:** the run's own log reaches the stream while the run is going, on the tee basis.
  Proven by the stream's lines matching the job log element for element *and* by interleaving: a
  live tee cannot let a step's lines run longer than one heartbeat interval without a heartbeat
  landing between them.
- **Complete claim:** the whole job log is compared line by line at end of job. Every line is
  either compared and on both sides, or in a named class with its own count and a mechanism saying
  why it cannot be on both sides. `uncovered=0` and the class sum closes.
- **Pages are the independent cross-check and enter neither claim.** They are not streamed, they
  are not a basis for either claim, and a page that is not a contiguous block of the job log is a
  red.

## Items

### 1. The stream carries the run's own log, through one chain
Every line the run prints is streamed by the tee, with a seq claimed from one function and one
lock shared by the heartbeat writer, the tee and any other producer. One chain, or no seq.
Clean implementation: `clean/log_agent.py:seq()` holds an `fcntl.flock` on `/tmp/clean-seq.lock`
across read-increment-write, so concurrent processes (tee steps, audit planted@stream) claim
unique seqs; fixture `test_seq_lock` claims 40 seqs from 4 processes and requires exactly 1..40.
**Verification:** the stream holds a `seq=` chain with no gaps for the run; a duplicate writer is
rejected by name. Measured: `seq-gap` control stops the run with `stop_reason=producer-contract`.

### 2. The line-for-line comparison
The stream and the job log are compared element for element in order, and as a multiset, so one
dropped line reads as one uncovered line rather than as every line after it having shifted.
Clean implementation: the tee prints the full line including its `seq= run= mono=` suffix to the
job log and pushes the identical bytes to Grafana, so compared lines are exact-line identical
with no stripping on either side; the proof line carries `identical=true|false` computed from
`uncovered=0` and `extra_stream` equalling only the planted@stream count.
**Verification:** `identical` is true only when counts match and no element differs; `uncovered` is
the multiset difference and must be 0 for green.

### 3. Whole-job-log scope
The compared section is the whole job log, not the slice the tee happened to run. Every line is
classified by WHEN it is emitted relative to the job's own code, never by what it contains.
**Verification:** `total = compared + sum(each named class) + uncovered`, and the remainder must be
0. Measured on run 51217462445's 757-line log:
`total=757 pre=34 post=16 meas=5 echo=554 hdr=12 tee=5 annot=1 action=70 compared=60 sum=757 diff=0`.
The proof fails on `whole_log_unaccounted!=0` and on `log_lines_mismatch!=0`, and the fixture's
mutation adds one unaccounted line and requires the red.

### 4. The classes, each with its count and its mechanism
- `pre_job` - emitted before the job's first step: the runner's preamble.
- `post_job` - emitted from the runner's own "Post job cleanup." to the end: after every step has
  finished, so no step inside the job can stream it.
- `measurement` - the output of the step that measures: it quotes the lines it measured, and it
  cannot prove its own output.
- `tee_events` - the tee's events about itself: a writer's self-report cannot ride the chain it is
  reporting on.
- `runner_annotations` - the runner's `##[error]Process completed with exit code N.`, written after
  the step process exits, bounded to one per step.
- `echo` and runner-written `group_headers` - written by the runner into its own log and never to a
  step's stdout. Measured on probe 51225158466: `stream_has_script_echo=0`,
  `stream_has_runner_run_header=0`. A group marker a STEP writes does reach the stream
  (`stream_has_own_group=1`) and is compared, not classed.
- `action_output` - present in the job log, never on any stdout a tee can wrap, because an action
  is opaque to the runner's shell: `action_output_mechanism=in-the-job-log-never-on-any-stdout-a-tee-can-wrap-because-an-action-is-opaque-to-the-shell`.

**Verification:** each class's count is on the proof line; the sum closes (item 3); a class whose
count cannot be justified structurally is left uncovered and red instead.

### 5. The echo denominator
`echo` is 554 of 757 lines (73%) and `compared` is 60 (8%), because the audit step inlines a long
bash program and the runner echoes it. The class is a measured mechanism, not an assumption, and it
is still the largest exclusion in the accounting.
**Verification:** the numbers above are re-measured on the final head and printed. Follow-up filed
as issue #21: invoking `tools/audit-cycle.sh` instead of inlining it shrinks the echo class to a
handful of lines without changing what is proven.

### 6. Pages are an independent cross-check, not a claim
Pages are overlapping windows over the job log, replaced during the run; a page is not scoped to
its step and no page is a prefix of another. So nothing attributes a page by filename or banner,
and pages never enter the stream.
**Verification:** `PAGES CHECK basis=pages pages=<n> contiguous=<n> not_in_job_log=<n> empty=<n>
pages_gone_during_run=<n> pages_gone_is_a_count_not_a_verdict=yes verdict=<PASS|FAIL>
check_kind=cross-check-not-a-stream`. Only the FINAL page set is a verdict: a page that is not a
contiguous block of the job log is red `page-not-in-job-log`. A page present at the snapshot and
gone at the end is COUNTED, never verdicted, because the probes measured replacement during the run
to be normal. Mutations: a truncated final page goes red; an intact snapshot stays green.

**The transport, ruled and fixed 2026-12-23 (Moos, on the plant-off evidence from run 51228263286).**
The capture was one POST per line, so its cost was linear in page size: a check-control page carries
the echo of a ~1000-line inlined script, and at a quarter to half a second per line a 700-line page
cost 175-350 s, which is why both `diag-tail.sh` invocations in 51228263286 printed their page line
and then died at `bound_s=180` (steps 4 and 8, verbatim in that run's log). The capture is batched
now: `seq_claim` still claims one seq per line through the one claim function, and `loki_push_batch`
POSTs the claimed lines in chunks of `DIAG_TAIL_CHUNK` (200), so the transport is O(chunks). Each
request carries a hard deadline, and a timeout reds by name, distinct from the step bound. The
deadlines and the retry budget were re-set at this head (item 35): `LOKI_CONNECT_TIMEOUT_S` 20,
`LOKI_PUSH_MAX_TIME_S` 30, `LOKI_PUSH_ATTEMPTS` 3, `LOKI_PUSH_RETRY_SLEEP_S` 2, in
`tools/loki.sh:36-45` (the numbers) and `tools/loki.sh:49-101` (`loki_post`). The 5 s connect deadline
this paragraph used to state is the bound that killed step 3 on head b9f1610 (run 51231847740,
`REJECT: the log tee could not write line 1 to source 'github-runner'` 5.04 s after the step started)
- it turned a slow cold handshake into a dead run. Measured by `tools/test-diag-tail.sh`:
`a 701-line page ships in full` (701 lines), `in 4 chunks of at most 200, not 701 requests`, and a
real stalling socket returning `stalled POST returned in 2s with LOKI_PUSH_MAX_TIME_S=2` with the
named red `REJECT: batch push failed source=diag-pages lines=1 attempts=1 reason=request-timed-out
max_time_s=2 time_connect=0.000000 time_total=2.000000 stderr=none`. Worst case before a red is one chunk, because the capture aborts on the
first failed chunk: 3 attempts x 30 s + 2 sleeps = 94 s, inside the 180 s step bound (item 16).

### 7. Superseded: the tailer ships action pages into the stream
This was ordered: the tailer streams action pages into `github-runner` with `writer=producer`, so
action output is carried rather than classed. It is **superseded by measurement** on probes
51224665108 and 51225158466: pages are replaced during the run, a page is not scoped to its step
(the checkout page begins with the job's first line), and a page present during the run can be gone
at the end. Shipping them would put end-of-job content into a stream whose point is that it is
realtime, duplicate lines the tee already carries, and attribute by a filename that does not hold.
It is replaced by item 6. The item stays here because the record of what was decided against is
part of the plan.
**Verification (of the replacement):** item 6's line and its mutations.

### 8. Planted lines, two observable paths
`planted@source` is printed by the cycle: it lands in the job log and travels the tee to the
stream. `planted@stream` is pushed straight to the stream as a contract-valid LOG line and never
printed: it exists in the stream and not in the job log. Both are excluded from the identity set by
name, with their counts on the line, and the job log's accounting subtracts them.
**Verification:** two assertions read off the artifacts, each able to fail alone - traversal (every
source line in the job log AND in the stream) and branch (every branch line in the stream and absent
from the job log). Three named reds, each with a fixture and a live control: `source-not-in-job-log`
(`plant-source-direct`), `source-not-in-stream` (`plant-source-lost`), `planting-armed-off`
(`plant-off`). `planted_observed` is derived from the artifacts and can read source, stream, both or
none.

### 9. The proof line's own arithmetic
The line carries the raw counts, the removals and what was compared, and fails on itself when they
do not reconcile: `lines_local_raw - planted_removed_local = lines_local` and the same for the
stream, with `arithmetic=bad` and `verdict=FAIL` otherwise.
**Verification:** fixture and mutation - counts that do not reconcile go red by name.

### 10. Every count is computed, and every count can be mutated
Every fixture that prints a count computes it by running the code path, and each has a paired
mutation that breaks one number and requires the specific red.
**Verification:** the mutations exist and print: 4/4 streamed -> 4/3 PARTIAL on one lost line; 4/0
UNCOVERED when a step is missing; an extra stream line does not inflate a step's count; removing a
class from one side only is not an equal set; a non-reconciling line goes red; an unaccounted whole
log line goes red.

### 11. The two captures strip identically
The pages capture and the job log are compared after the same strip. Both sides remove exactly a
leading runner timestamp `YYYY-MM-DDTHH:MM:SS[.fraction]Z` and the space after it, and ANSI SGR
sequences, and nothing else.
**Verification:** the symmetry fixture applies both rules to the same lines and requires identical
output, including a negative case where a side that leaves colour in must be caught. Symmetry is
necessary and not sufficient: if the rule eats a byte that matters, both sides eat it together and
the fixture stays green. The claim is "both sides strip identically under the named patterns",
never "the comparison is lossless".

### 12. Empty lines are a class, not a skip
An empty line is shipped and compared like any other line, and counted as `empty_line=<n>`.
**Verification:** the skip is gone; fixtures assert an empty line lost from the pages reads
uncovered rather than skipped, and that the blank rides the summary line by name.

### 13. The verdict anchor
The comparison set is re-read at the verdict instant, per cycle, by a function that holds no state,
so a later cycle cannot inherit an earlier cycle's snapshot. It fails closed: no anchored read, no
verdict.
**Verification:** a per-cycle `AUDIT ANCHOR recomputed_at_verdict=yes` line; the fixture proves a
stateless call cannot inherit, and a failed read stops the run by name.

### 14. The canary and the producer contract
The verifier's canary is a named shape, accepted only in that exact form with the run, cycle and
nonce correct; anything else that claims `writer=verifier`, or carries a wrong run, cycle or nonce,
stops the run by name. The contract's other shapes are judged the same way.
**Verification:** `canary` control stops the run with `rule=canary-cycle`; `writer-spoof` stops it
with the writer rule; the shapes are matched as patterns, not substrings.

### 15. Interleaving: the realtime claim
Interleaving is measured per step, on the chain's own seq order: heartbeats landing between a
step's adjacent lines, and the lines of a step claimed after the run's last heartbeat.

**Three verdicts, ruled:** `true` is the realtime claim proven - the step's lines arrive on the
chain interleaved with heartbeats in the order the mono spans allow. `false` is a batch upload, a
two-burst shape, or a delayed mid-run: a real failure, not a shape complaint. `undecidable` is
reported as **not-proven** with the numbers that made it unjudgeable - fewer than three streamed
lines, or fewer than two heartbeats - and the remedy is a run whose steps are judgeable, never a
relaxed criterion. It is never reported as a pass and never counted as a failure of the thing being
tested. The goal requires `true`.

**The test, carried in the item rather than referenced.** The criterion and its numbers are on every
verdict line:

    VERDICT <true|false|undecidable> criterion=lines>=3_and_heartbeats>=2_and_hb_between>=expected
      need_lines=3 need_hb=2 have_lines=<n> have_hb=<n>

A step is `true` when `hb_between >= expected` and `tail_after_hb == 0`, where `expected` is that
step's own mono span divided by the heartbeat cadence, with one heartbeat of slack. `gap_max_ms` is
reported per step so a reader can see how much room the live tee had between flushes; it is not
gated on, because a quiet step legitimately has long gaps and gating on them would false-red a
correct run. The seven fixture results that define the test:

    live                  -> true         [hb=9 need=9 tail=0 n=10]
    long-live             -> true         [hb=39 need=39 tail=0 n=40]
    buffered              -> false        [hb=0 need=1 tail=10]
    two-burst             -> false        [hb=4 need=19 tail=5]
    two-burst-early-flush -> false        [hb=4 need=5 tail=0]
    delayed-mid-run       -> false        [hb=0 need=1 tail=0]
    single-line           -> undecidable  [n=1]

**PR body sentence:** the realtime claim is proven on runs whose steps are judgeable, and reported
undecidable otherwise.

### 16. No proof step may hang
A proof step that can hang is fail-open by delay: two runs sat `in_progress` with the diag step
never finishing until the platform killed them with no verdict.
**Verification:** the pages snapshot runs under `timeout 300` in a script that refuses to hang
except under its own control; the audit job carries `timeout-minutes: 45` and the proof job
`timeout-minutes: 20`; the `diag-hang` control makes the step hang and must produce
`PAGES SNAPSHOT FAILED reason=timed-out bound_s=20` inside the bound.

**Ruled 2026-12-23 (Moos, on the audit of 69a6dd3): a bound is asserted by capability, never by
step name.** The first version of `tools/test-workflow-bounds.sh` asserted one step by name - the
pages-artifact step - which is the step that does not hang; the step that hung, "Ship the last
streamed step's page", called `diag-tail.sh` with no `timeout(1)` and carried no `timeout-minutes`,
so three runs sat `in_progress` until the platform killed them while the fixture reported every
bound in the file. The fixture now reads the workflow and requires, for every step whose script
calls `diag-tail.sh`, `pages-check.sh` or `pages-snapshot.sh`, its own `timeout-minutes` and, for
every `diag-tail.sh` invocation, a `timeout(1)` wrapper - whatever the step is called. It found a
fifth unbounded step on its first run: "Check the control produced the failure it was meant to
produce", which calls `pages-snapshot.sh`. The bounds at the head that carries this paragraph: the
audit job 45, the proof job 20, and steps at 15 (Prove the stream carries the job's own log), 40
(Run the audit cycles, above the 900 s of item 29), 12 (Check the control produced the failure it
was meant to produce), 6 (Keep the pages as an artifact) and 6 (Ship the last streamed step's page),
with both `diag-tail.sh` invocations under `timeout 180`. It bites: the made-to-fail runs the ship
step's own wrapper lines, taken out of the workflow file, against a stand-in that sleeps 60 with the
bound at 2, and requires `DIAG TAIL FAILED reason=timed-out bound_s=2 step=check-control` inside the
bound; and three mutations must each go red by name - the ship step's `timeout-minutes` removed, the
audit-cycles step's removed, and the `timeout(1)` wrapper removed - while the unmutated file carries
no MISS.

### 17. Made-to-fail controls
Every claim has a control that makes it fail on purpose, and the red must be the one its name
claims. A red that arrives from an unrelated earlier stop is a contract stop, reported as one, not
the control passing.
**Verification:** the control order is `plant-off`, `runner-log-lossy`, `runner-log-buffered`,
`diag-tail-broken`, `diag-hang`, `plant-source-direct`, `plant-source-lost`, then `control=none`.
Each control is one commit on `p5-logging-audit` differing from the audited build only in
`p4/control`; the final commit sets `none` and must be the only run on that head. Each report prints
the shipped proof line and the check step's own assertion line side by side.

### 18. Run discipline
A head is quoted only if it resolves on origin. A run is quoted only if it is on the head being
claimed. A head under test gets one run; a second run on the same head is an ambiguity in the
evidence, not a spare. Push-triggered runs count: every push to `p5-logging-audit` starts one, so
the run inventory is read from the API, never from memory.
**Verification:** the final head is reported with its branch, with a statement read from the API at
that moment that no other run exists on it, and with the earlier run on a different head named.

### 19. The responder is a stub and independence is not proven
The in-workflow responder proves the machinery, not the independence the spec asks for. It says so
on every line it appears on.
**Verification:** `AUDIT RESPONDER kind=none` under `seam`; the stub refuses to start outside a
control and records its refusal.
**State: open, and narrower than it read.** The outside responder EXISTS and ANSWERS. Run 51223893586
(job 158220366554) printed `AUDIT RESPONDER owner=TRUE independence=external workflow=p4-audit
sources=github-runner`, `OWNER: answering nonce=53e1df078c82629f7d7601fd5d3f9b95
run=p4-51223254508`, `owner answer write http=201 nonce=53e1df078c82629f7d7601fd5d3f9b95
branch=answers` and `OWNER: answered nonce=53e1df078c82629f7d7601fd5d3f9b95`; run 51231467996 on
head a800c12 completed/success as the `answer` job, so it answered again during the piece-2 head's
audit run. What is unproven is independence on the FINAL head with the answers landing on the
`log agent audit` stream - item 27's ruling, recorded there and not yet implemented. That sentence,
not "does not exist", is what keeps this item open.

### 20. Retention
Log retention is not proven by any check in this repository, and no check here can prove it: it is
a property of the backend, not of the run.
**Verification:** none available in-repo. This item is OPEN and is a finding against the plan rather
than a criterion that has been met. It is named here rather than dropped, and it is not fixed by
rewording it into something checkable.
**What would have to exist outside this repository for it to become checkable:** a query against
the log backend's own retention policy for this stream's sources, run from outside the job, with
its answer recorded as an artifact of the audit - i.e. an authenticated read that returns the
configured retention period and the oldest timestamp actually still present, per source, plus a
written statement of who owns that policy. Until something outside the job can ask that question
and be believed, retention stays unprovable from inside the run, and no check added here would
change that.

## The goal, enumerated

PLAN.md was built from the implementation, and that is how it came to describe a logging audit
with no goal in it: a plan written from what was built cannot show what was never built. The goal
is not recalled here; it is enumerated from the instruction set it was given in, one element per
line of `AGENTS.md` (Muhammad, 2026-12-22 22:57 EET, plus the roles line of 23:11 and the P0 pins),
and then diffed against the items above. An omission is invisible in a list of what was added, so
the enumeration comes first and the diff second.

### The enumeration (21 elements, quoted from their source lines)

| # | Goal element | Source | Item | State |
|---|---|---|---|---|
| G1 | Clean public template repo in `moos-labs`, Moos and Ins both collaborators, tokens created with every permission needed immediately - no postponement, no shortcuts. Superseded in part by Muhammad, 2026-12-23: Ins has no role at all in this project, not even review; Moos alone builds, owns intent and design, and decides which free-reviewer findings are correct (item 30) | AGENTS.md 6-8, Muhammad 2026-12-23 | 21 | open |
| G2 | Focus only on live, comprehensive management, writing and reading from Grafana; an LLM-free controller with full control of Grafana | AGENTS.md 10-11 | 22 | open |
| G3 | The seed template, built one step at a time; every new attempt starts from this template | AGENTS.md 11-13 | 23 | open |
| G4 | The template automatically creates a new Grafana branch/stream for every log source added to it and runs the log tests | AGENTS.md 13-14 | 23 | open |
| G5 | First and only source now: the GitHub runner itself | AGENTS.md 16 | 24 | open |
| G6 | A new GitHub Action is created whenever a new runner is needed | AGENTS.md 17 | 23 | open |
| G7 | The Action reads a file copied from the template and filled with the new runner's required data, including the log sources to stream live and the random audit of that streaming | AGENTS.md 18-20 | 23 | open |
| G8 | The runner executes LLM-free commands from that file | AGENTS.md 21 | 22 | open |
| G9 | It creates a new group/folder/project inside Grafana for this attempt and a new branch/stream inside it for every source - first, GitHub runner logs | AGENTS.md 21-23 | 24 | open |
| G10 | Every source carries fixed heartbeats, so silence is distinguishable from failure | AGENTS.md 24 | 25 | open |
| G11 | Countdown: first challenge after 1 second, then random 60-600 seconds | AGENTS.md 25 | 26 | open |
| G12 | A dedicated branch/stream per attempt named `log agent audit`: the runner sends there, whenever the countdown reaches zero, a request for the last 5 lines of every source | AGENTS.md 26-28 | 26 | open |
| G13 | The log agent puts its answers in that same `log agent audit` branch/stream | AGENTS.md 29 | 27 | open |
| G14 | The runner checks the agent's answers every time and compares them against each source branch/stream of its attempt | AGENTS.md 30-31 | 28 | open |
| G15 | The runner stays up only while every answer matches within a bounded window; on any mismatch it stops immediately with an explicit error naming the stop reason, the expected answers and the wrong answers | AGENTS.md 32-35 | 28 | open |
| G16 | Every log agent must come from the attempt owner, so communication between them is direct and guaranteed | AGENTS.md 37-40 | 27 | open |
| G17 | The log agent reads the logs live, line by line, moment by moment, and reports to its owner anything strange, erroneous or unexpected | AGENTS.md 42-44 | 27 | open |
| G18 | It answers every last-5-lines challenge from the actual Grafana source branches, never from memory or summary | AGENTS.md 44-46 | 27 | open |
| G19 | Completion bar: a runner that achieves all of the above and runs continuously for at least 15 minutes | AGENTS.md 48-51 | 29 | open |
| G20 | The runner currently runs nothing else: only Grafana, heartbeats, and the random tests | AGENTS.md 50-51 | 29 | open |
| G21 | Roles: Moos owns intent and design, Ins executes and audits under the written spec and does not redefine the goal; the log agent's reading/reporting purpose stays, and proof simplification must not delete it. Superseded by Muhammad, 2026-12-23: Ins has no role at all, not even review; Moos builds everything himself, free reviewers on the repo (PR-Agent workflow on a Groq free model, plus CodeRabbit config) review, and Moos decides which findings are correct; the log agent's reading/reporting purpose still stays and proof simplification must not delete it | AGENTS.md 53-54, Muhammad 2026-12-23 | 30 | open |

The six P0 pins (endpoint, label schema, heartbeat interval, countdown bounds, response window
60 s, verdict rule) are the agreed values for elements G10-G15 and are carried in the items that
own those elements rather than as items of their own. A pin is not a goal element; it is the value
the runner and the log agent must agree on, and every pin in `AGENTS.md` already names the element
it belongs to.

### The diff: what the 20 items above covered, and what they did not

Covered by items 1-20, with the goal element each serves: G2's writing half (items 1-5), G10's
heartbeat as a measurement input (item 15), G12's challenge as a contract shape (item 14), G15's
stop-on-mismatch (items 14, 17), G19's proof basis (items 2, 3), and the cross-checks around them.

Not covered by any item, and this is the defect: **G1, G3, G4, G6, G7, G8, G9, G11, G12 as a
requirement rather than a mechanism, G13, G14, G16, G17, G18, G19 as a run of a stated length, G20
and G21.** In the words of the audit that found it: no 900 s / 15-minute continuous run, no owner
log agent, no random last-5 challenges, no Grafana by name, no dashboard or folder item. Nineteen
of the twenty-one elements had no item, which is what a plan written from the implementation looks
like: every item true, the goal absent.

Items 19 and 20 stay open and, with every item in this table, block any claim that the goal is met.
The rule the audit set: an open item blocks a goal-proven claim, and an item whose state is open
says what would close it - it does not describe the work already done toward it.

## Items (continued)

### 21. A clean public template repo, with both collaborators and its tokens minted up front
**Goal:** G1. The repository is a public template in `moos-labs`; Moos and Ins are both
collaborators; the tokens the attempt needs are created with the permissions they need at the time
they are needed, not deferred. Muhammad ruled on 2026-12-23 that Ins has no role at all in this
project, not even review, so the collaborator half of this goal is superseded: Moos alone builds
and decides, with the free reviewers named in item 30; the token half stands unchanged.
**Verification:** a read of the repository's own settings at the head being claimed - visibility,
the collaborator list, and one entry per credential the run consumes with its scope - recorded on
the proof line. No token is listed as "to be added later".
**State: open.** Nothing in the repository checks any of it; this item is the finding.

### 22. Grafana, by name, as the thing being controlled, and LLM-free
**Goal:** G2, G8. Every claim in this plan is about Grafana: the runner writes to Grafana and reads
back from Grafana, and the controller is LLM-free - deterministic commands, no model in the loop
that produces, ships, verifies or answers a line.
**Verification:** the proof line names the Grafana endpoint and the org/stack the write and read
went to, and a `grep`-able statement that the path from producer to verdict contains no model call:
the audit, the tee, the responder and the verdict are bash and jq, and the workflow that runs them
names no model action. An item that says "the log backend" where the goal says Grafana fails this.
**Log home (Muhammad, 2026-12-23):** Moos's Grafana stack `pinkimpatiens2422`, host
`logs-prod-039`, Loki user `1929518` - not any other stack. Scoped write/read/owner-read policies
were minted via the Grafana Cloud API, the repo secrets updated, and the switch probe-verified
(scoped push 204, reads 200).
**State: open.** The write path (`tools/loki.sh`) and the read path are Grafana and are exercised,
but no line names the endpoint the way this item requires, and nothing asserts the LLM-free
property. This item exists because the plan managed to discuss "the log backend" for twenty items
without naming Grafana once.

### 23. The template and the per-attempt flow
**Goal:** G3, G4, G6, G7. This repository is the seed: every new attempt starts from it, one step at
a time. A new runner is a new GitHub Action, created from the template, which reads a data file
copied from the template and filled with that runner's required data - the log sources to stream
live and the random audit of that streaming. Adding a source to that file creates a new
branch/stream for it and runs the log tests.
**Verification:** from a copy of the template and one edited data file, a run that creates the new
source's stream and runs the log tests against it, with the file's contents on the proof line; and
the existing attempt's data file shown to be that same file.
**State: open.** `attempt.config.json` exists and `p3-streams.yml` creates streams for a source, but
nothing checks that a second source added to the file produces a second stream, and nothing checks
that a new attempt can start from this template at all.

### 24. The folder, the dashboard, and the stream per source - the first source being the runner
**Goal:** G5, G9. The attempt creates its own group/folder in Grafana, puts its dashboard in it, and
creates a branch/stream inside it for every source; the first and only source now is the GitHub
runner itself.
**Verification:** a line that names the folder by uid, the dashboard by uid, the stream by its
`job`/`source` labels, and the read-back of each; plus a statement that the only source in the
attempt's data file is the GitHub runner.
**State: open.** `tools/folder-writer.sh` and `tools/dashboard-writer.sh` exist and `p3-streams.yml`
calls them, but no check on the audited head does, and no line names the folder and dashboard uids
from this attempt. The stream itself is exercised: the audit run's own `LOG source=github-runner`
lines are the first source, and that half is measured by items 1-5.

### 25. Fixed heartbeats, so silence is distinguishable from failure
**Goal:** G10. Every source carries fixed heartbeats written by the forwarder even when the source
is silent, so an absent line is a fact about the source and not about the capture. The pinned
interval is 10 s with a 15 s fail.
**Verification:** on the claimed run, per source: heartbeat count, the maximum gap between adjacent
heartbeats, and the age of the last one at the verdict, with `max_gap_s<=10` and `age_s<=15`. The
line fails by name when a gap exceeds the interval.
**State: open.** The heartbeat writer exists and the interleaving test consumes heartbeats (item
15), but no line asserts the interval or the maximum gap on a live run.

### 26. The random countdown and the last-5 challenge on the `log agent audit` stream
**Goal:** G11, G12. The first challenge goes out 1 s after the run starts; after that the interval
is random in [60, 600] s. Each challenge is a request, on the attempt's dedicated `log agent audit`
branch/stream, for the last 5 lines of every source.
**Verification:** the run prints the first challenge's time offset and, for every subsequent
challenge, the interval it waited, with the intervals shown to fall in [60, 600] and not to be a
constant; and each challenge is on `source="log agent audit"` naming every source in the attempt's
data file.
**State: open, and narrower than it read.** Random intervals HAVE been shown. Run 51189008857 (head
4eb8979, `p4/control` = `none`, 22:41:10Z to 22:56:44Z, completed/success) printed six verdicts, all
`result=PASS stop_reason=none expected_lines=5 received_lines=5 responder=stub`, and its pins line
`AUDIT PINS first_s=1 min_s=60 max_s=600 window_s=60 last_n=5 verdict=exact-match` is log line 226.
Its verdict timestamps are 22:41:28.2568635, 22:42:47.2222096, 22:44:22.0098929, 22:46:31.1013579,
22:51:34.9803831 and 22:54:45.9623998, so consecutive cycles are 78.97, 94.79, 129.09, 303.88 and
190.98 s apart; each cycle also waits up to 60 s for its answer, so the countdown itself is at most
those numbers and all of them are inside the pinned [60, 600]. What remains open is that the interval
is not a printed field on the FINAL head's proof line, and that per-source challenge coverage is not
asserted on a line.

### 27. The owner log agent: who it is, what it reads, where it answers

**Ruled 2026-12-23 (Moos, on the builder's escalation that this is a design change and not a fix):
the answer lands on the `log agent audit` stream, through a second owner credential scoped to write
that stream only and no source stream.** The property the ruling preserves is not that the owner is
read-only - it is that **the owner cannot write the evidence it reads**. A credential that may write
`log agent audit` and no source stream keeps that property exactly and puts the answer where
`AGENTS.md:29` says it goes, closing the divergence instead of relaxing the goal to fit the
implementation. The rejected alternatives, with why: ruling that the `answers/<nonce>.json` branch
satisfies G13 would relax the goal to fit the implementation; a separate publisher republishing the
branch answer to the stream moves the answer's integrity into the audit's own path, so the answer
would be vouched for by the machinery it is supposed to check. The conditions of the ruling are part
of this item: (i) the owner prints its own policy scope and selector at startup, as it already
prints the selector, so a check can assert the write scope is exactly `log agent audit` and that no
source stream appears in it; (ii) a made-to-fail that widens the write scope to a source stream reds
by name - that mutation is the thing the check exists to catch; (iii) the read scope prints beside
it, so the narrowing is visible rather than claimed; (iv) this item records the ruling, the property
and the mutation. If Muhammad prefers the branch answer, that is his ruling to make and this item
records it as his. **Status of the ruling: recorded, not implemented.** The write credential, the
scope print, the check and the mutation do not exist yet.
**Goal:** G13, G16, G17, G18. The log agent belongs to the attempt owner, so the path between it
and the runner is direct. It reads the logs live, line by line, moment by moment, and reports to its
owner anything strange, erroneous or unexpected. It answers every last-5 challenge from the actual
Grafana sources, never from memory or summary, and it puts its answers in the `log agent audit`
branch/stream.
**Verification:** the answer artifact carries `responder=owner-log-agent` and the nonce; the answer
is shown to equal the last 5 lines read from Grafana at the challenge instant, by a read the
answering process makes itself with its own credential; a challenge the agent cannot find in the
stream is refused by name rather than answered; and the answer is on the `log agent audit` stream.
**State: open. The credential exists and the agent answers; the answer destination and the
reporting duty do not.** This paragraph was first written from the workflow's own comment that "the
credential does not exist yet", and that comment is stale - which is the same defect this audit
exists to catch, a state asserted from a file instead of read from the live source. Read from the
live source on 2026-12-23: the repository secret `LOKI_OWNER_READ_TOKEN` is set (updated
2026-12-22T23:32:28Z, one of 8 repo secrets), the vault holds the matching entry `Grafana Cloud
access policy token (gsi-attempt-owner-read, logs:read only, no expiry, 2026-12-23)`, and the owner
workflow has 46 runs, all `completed/success`. Run 51223893586 (job 158220366554, head 816cae2)
printed, in its own words: `owner credential: present`; `AUDIT RESPONDER owner=TRUE
independence=external workflow=p4-audit sources=github-runner`; `OWNER: answering
nonce=53e1df078c82629f7d7601fd5d3f9b95 run=p4-51223254508 challenge_ts_ns=1797991261006585158
reply_by_epoch_s=1797991321`; `owner answer write http=201 nonce=53e1df078c82629f7d7601fd5d3f9b95
branch=answers`; `OWNER: answered nonce=53e1df078c82629f7d7601fd5d3f9b95`. So G16's independence is
in place as a separate workflow with its own read-only credential, and it answers. What is open is
(b) and (c): (b) the answer is written to `answers/<nonce>.json` on the `answers` branch
(`branch=answers` on the line above), not to the `log agent audit` stream that AGENTS.md:29 names -
a divergence from G13, recorded as one rather than relabelled, and closing it would remove the
read-only property that makes independence a credential property, so it is a design decision and not
a fix; (c) the duty to report anything strange, erroneous or unexpected to the owner (G17) has no
implementation - the workflow either answers a challenge or prints `OWNER: idle - no open challenge`,
and reports nothing to anyone.

### 28. The runner checks every answer, and stops immediately on a mismatch
**Goal:** G14, G15. Every answer is compared against each source's stream as Grafana holds it at the
challenge instant, and any mismatch - a wrong line, a missing line, an empty result, a timeout -
stops the run immediately with an explicit error naming the stop reason, the expected answers and
the wrong answers received.
**Verification:** a mismatch control stops the run with `stop_reason=` naming the class, and the
error carries both the expected and the received lines; the same for an empty result and for the
60 s window expiring. The verdict is per cycle, on a fresh read (item 13), never inherited.
**State: open.** The comparison and the stop exist and the contract stops red by name (item 14). The
`mismatch` and `timeout` controls have arms at `.github/workflows/p4-audit.yml:207` and `:208` with
check arms at `:545` and `:553`, so a named stop for them is reachable. What remains open is a last-5
mismatch on the FINAL head whose error carries both the expected lines and the received lines, with
that run's id. No earlier-phase run id producing that expected-versus-received error has been
verified, and none is cited here unread.

### 29. The completion run: 900 s, and nothing else running
**Goal:** G19, G20. The bar is a runner that achieves every element above and runs continuously for
at least 15 minutes - 900 s - and that run does nothing else: only Grafana, heartbeats and the
random tests.
**Verification:** one run on the final head with `control=none`, whose duration is at least 900 s
of cycles, carrying the whole-run proof on the job-log basis:
`basis=github-job-log identical=true interleaved=true uncovered=0`, with the uncovered set outside
the named unavoidable classes (items 3 and 4) empty; and the same run's step inventory showing no
work other than the Grafana writes, the heartbeats and the challenge cycles.
**State: open, in two halves.** A 900 s `control=none` run EXISTS and completed: run 51189008857
(head 4eb8979, `p4/control` = `none`, 22:41:10Z to 22:56:44Z = 934 s, completed/success, six verdicts
all `result=PASS ... responder=stub`) and run 51198711099 (head 1bc3b2c, `p4/control` = `none`,
23:33:13Z to 23:51:28Z = 1095 s, completed/success). Both heads were confirmed by reading `p4/control`
at the head, not from memory. What has NEVER existed is that run on the FINAL head carrying
`basis=github-job-log identical=true interleaved=true uncovered=0` with the uncovered set outside the
named classes (items 3 and 4), with the OWNER answering from Grafana rather than the in-workflow stub
- `responder=stub` on every verdict line above is exactly why those two runs are not the goal run.
Two further conditions on the run that closes this item: it must be the ONLY run on its head (item
18), and the ship step's capture must COMPLETE rather than red at its bound, because a run whose
pages capture timed out is not a run whose evidence is complete. This item is the one the plan was
missing most plainly: the completion bar is a duration, and a plan with no duration in it could
report every item green while never having run for the length the goal asks for.

**First green audit cycle on this chain (evidence for the completion run).** Run 51235086354 on
`c67f403`, 2026-12-23 03:13:46.0376825Z:
`AUDIT VERDICT run=p4-51235086354 cycle=1 nonce=f136fe83295bddd6d684965aacfa3135 result=PASS
stop_reason=none expected_lines=5 received_lines=5 responder=stub` - the audit cycles step returned
success for the first time, with `AUDIT PRODUCER OK source=github-runner last_n=5
seq_chain=continuous`, no seq gap, and no canary red. It was also the only audit run live, which is
why the concurrency head makes this reproducible rather than lucky. It is not the completion run:
the prove step still reds on `coverage=unmeasured` (the local-capture basis), and step 8 failed.

### 30. The roles, and the purpose that no simplification may delete
**Goal:** G21. Moos owns intent and design; Ins executes and audits under the written spec and does
not redefine the goal. Muhammad approved a clean restart on 2026-12-23 ("لو عايز تبدأ من الاول على
نضيف لتجنب كثرة اخطاء إنس.. انا موافق") and directed that Moos builds everything himself with Ins
reviewing only and Moos deciding which of Ins's notes are correct. Muhammad then superseded that
the same day, 2026-12-23: Ins has no role at all in this project, not even review. Moos builds
everything himself; the free reviewers on the repo - the PR-Agent workflow (Groq free model) plus
the CodeRabbit config - review, and Moos decides which findings are correct. The clean implementation lives
on branch `clean-log-agent` (PR #22) under this same plan, items edited in place, none shortened; the log agent's reading and reporting purpose stays, and a proof
simplification must not delete it.
**Verification:** this is satisfied by structure, not by a measurement: every goal element above has
an item (the enumeration is the check), items are never removed (the header rule), and item 27
carries the reading/reporting purpose with a criterion of its own. A change that deleted the purpose
would have to delete item 27, which the no-removal rule forbids, and a change that redefined the
goal would have to change the enumeration, which is quoted from `AGENTS.md` with its line numbers.
**State: open until the enumeration is complete and stable**, which it now is: 21 elements, each
with an item, none dropped. It stays open because an item cannot be "proven" by the plan asserting
it about itself; what closes it is the goal-proven claim at item 29, which cannot be made while any
item in the table is open.

### 31. One control list, one file, one answering path per control
**Goal:** G11, G12, G15 and item 17. A control is a claim's made-to-fail shape, so a control that
cannot run is a gate that reports success while doing nothing. Before this item there were four
control lists in three files, disagreeing pairwise: the workflow's accepted list at
`.github/workflows/p4-audit.yml:236`, `control_declared()` and `responder_present()` in
`tools/audit-cycle.sh:181` and `:191`, and the responder's own gate at `tools/audit-responder.sh:44`.
plant-off was in the first and in none of the others, so run 51228263286 stopped on the responder
contract before cycle 1 and its planted assertion had nothing to read.
**Verification:** `tools/controls.sh` is the only file that carries a control list; every control
carries exactly one answering path - `in-workflow` (the fixture responder), `owner-stream` (the owner
log agent), or `none` (the control exists to prove no responder exists); the four call sites read it
and none repeats a literal; `tools/test-controls.sh` parses the tree for a hand-written list and
requires none outside `tools/controls.sh`, prints the list with each control's path, and carries
three mutations that each red by name - a call site regrowing its own list, a control with no
answering path, and a call site that stops reading the list. It gates in the read-control step.
**State: implemented at this head.** Eleven controls were dead before it: `no-own-lines`,
`foreign-only`, `canary`, `runner-log-lossy` and `runner-log-buffered` were permitted by
`responder_present()` and refused by the responder's gate, and `diag-tail-broken`,
`tee-broken-pages-intact`, `plant-off`, `plant-source-direct`, `plant-source-lost` and `diag-hang`
were in no responder list at all. That is read from the code, not from a run: the only run evidence
is plant-off's, 51228263286, which is the shape all eleven would have taken.

### 32. A script that dies is a silence, so no branch may die of an unbound name
**Goal:** item 3's whole-log accounting, and the shape this audit keeps finding - a path that
produces no work and still completes. Run 51229893527 printed
`RUNNER LOG PROOF basis=local-capture wait_s=10`, then
`tools/log-proof.sh: line 293: whole_log_unaccounted: unbound variable`, then `proof_exit=1`: a
basis line and no proof line, which reads like a pending result rather than a failure.
**Cause:** `whole_log_unaccounted`, `class_sum`, `pre_job`, `post_job`, `measurement_step`,
`compared_matched`, `log_lines_mismatch`, `steps_action_streamed`, `steps_action_uncovered` and
`action_output` were assigned only inside the `--github-job-log` branch, and the line that prints
them runs on every basis. The file already had an initialisation block; these names were missing
from it.
**Fix:** they are added to that one block, with `n/a` rather than `0` - on a basis that never
measured the whole log, `0` would read as "zero unaccounted lines". `tools/log-proof.sh:78-88`.
**Verification:** `tools/test-log-proof-setu.sh` executes the script under `set -u` on every branch
it has, with Loki and the GitHub API shimmed by a `curl` on PATH, and requires that no branch dies
of an unbound name; it gates in the read-control step. The branches and the variables each one
touches:

| branch | sets | prints |
|---|---|---|
| usage-error (no arguments) | nothing | `REJECT: usage: ...`, exit 2 |
| local-missing (`$LOCAL` not a file) | nothing | `REJECT: the local log ... does not exist`, exit 1 |
| query-failed (Loki query non-200) | `lines_local`, `lines_stream`, `identical`, `interleaved`, `uncovered`, `extra`, `malformed` | the FAIL line with `reason=query-failed` |
| local-capture | `lines_local`, `lines_stream`, `mismatched`, `extra`, `uncovered`, `identical`, `interleaved`, `interleave_*`, `step_interleave`, `hb_between`, `expected_hb`, `tail_after_hb`, `step_logs`, `verdict`, `arithmetic` | the proof line, with every whole-log field `n/a` from the initialisation block |
| github-job-log | all of the above plus `lines_joblog`, `class_sum`, `pre_job`, `post_job`, `measurement_step`, `compared_matched`, `whole_log_unaccounted`, `log_lines_mismatch`, `outside_unexplained`, `steps_*`, `uncovered_set`, `excepted_set`, `action_output` | the proof line with the whole-log accounting filled |
| job-log-missing (`--github-job-log`, no job log) | nothing beyond the initialisation | the FAIL line with `reason=job-log-missing` and every field `n/a` inline |

**It bites:** the mutation removes the initialisation line and the fixture requires the original
death to come back by name - `line 302: whole_log_unaccounted: unbound variable` - so a fixture that
only ever prints ok cannot pass. **State: implemented at this head.**
**And the silence behind it, which matters more than the fix:** the proof step now converts a
non-zero exit with no proof line into a named line in the proof's own shape, in
`.github/workflows/p4-audit.yml` right after the `job-log-proof.sh` call:
`RUNNER LOG PROOF basis=none run=<id> source=github-runner lines_local=0 lines_stream=0
identical=false interleaved=undecidable uncovered=n/a extra=n/a malformed=n/a verdict=FAIL
reason=proof-died-without-a-line proof_exit=<n>`. A step that dies now says so on the line the
verdict reads, instead of leaving an exit code to be inferred from.

### 33. Early-close consumers under `pipefail`: the pages lookup, and every other site
**Goal:** item 6's pages cross-check, and the class this audit keeps finding. `diag_page_for_step`
chose a step's page with `diag_strip < "$f" | grep -qxF "STEP $step"` under `set -uo pipefail`.
`grep -q` exits on the first match, the stripper upstream gets SIGPIPE (141), and `pipefail` makes
the pipeline fail - so a page that DOES carry the banner is reported as `no-page-for-step`, and
`diag_tail_ship` returns 1 before shipping a line. That is the capture failure at 02:44:54Z in
`tools/test-diag-tail.sh` case 5: rc=1, 0 chunks, 0 lines pushed.
**Why it looked like a flake:** it is decided by whether the stripper finishes before `grep` exits,
which is a function of page size. Measured on a 20,001-line page the `grep -q` form failed 3 of 3
and the shipped form found the page 3 of 3. Small pages always pass; the page this capture exists
for does not. In a run, the check-control page carries the echo of a ~1000-line inlined script, so
the failure is MORE likely the more there is to capture, and it is indistinguishable in the log from
a page that is genuinely missing.
**Verification:** `tools/test-diag-tail.sh` sweeps pages of 10, 100, 1,000, 10,000 and 50,000 lines
and requires each to be found; asserts that the OLD `grep -q` form still fails on a 20,001-line page,
so the fixture is tied to the cause and reds if the mechanism moves; runs 100 consecutive lookups on
a 701-line page and requires all 100; and reads the step name off the same big page. Printed:
`a 10-line page is found by its banner` through `a 50000-line page is found by its banner`,
`the old grep -q shape still fails on a 20,001-line page`, `100 consecutive lookups on a 701-line
page all find it`.

**The sweep, because two patched sites and a clean conscience is how a fourth arrives.** Every
consumer that exits on first output, in every script and workflow:

| site | shape | disposition |
|---|---|---|
| `tools/diag-tail.sh` `diag_page_for_step` | `diag_strip \| grep -qxF` | FIXED - `grep -xF ... >/dev/null` reads to the end |
| `tools/diag-tail.sh` `diag_step_name` (2 sites) | `sed \| head -1` | FIXED - read the page once, take the first line with the shell |
| `tools/job-log-proof.sh:62` | `grep -oE \| head -1 \| cut` | FIXED - `sed -n 1p`; this one could empty `RUN_ID` on a big job log |
| `tools/owner-responder.sh:94` | `grep -F \| head -1` with `\|\| true` | FIXED - `sed -n 1p`; the `\|\| true` hid the failure and left `challenge` empty |
| `tools/owner-responder.sh:100` | `printf \| head -1` with `\|\| true` | FIXED - `sed -n 1p` |
| `tools/dashboard-writer.sh:56` | `jq \| head -1` | FIXED - `sed -n 1p` |
| `tools/folder-writer.sh:49` | `jq \| head -1` | FIXED - `sed -n 1p` |
| `tools/query-prover.sh:51` | `jq \| head -1` | FIXED - `sed -n 1p` |
| `tools/query-prover.sh:63` | `jq \| head -1` | FIXED - `sed -n 1p` |
| `tools/stream-writer.sh:199` | `printf \| head -1` inside a `say` string | FIXED anyway - the substitution's status does not reach `say`, so it was safe, and a rule with one exception is how the fourth arrives |
| `.github/workflows/p5-owner-log-agent.yml:86,89,92` | `printf \| grep -qx` / `grep -q` | FIXED - `>/dev/null`; these decide which outcome the owner reports, so a false negative there reads as "not answered" |
| non-pipe `grep -q <file>`, `tail -1`, `awk ... exit` as the last stage | - | NOT A HAZARD - no upstream producer to signal, or the consumer reads to the end |

**And the zero-work path, by the same rule:** `diag_tail_ship_page` printed `shipped=0 read=0` and
returned 0 for a page that read nothing - a capture that did nothing and completed. It now reds
`DIAG TAIL FAILED reason=page-was-empty step=... run=... source=... page=...`. The test calls
`diag_tail_ship_page` DIRECTLY with an empty file, because through `diag_tail_ship` an empty page
never reaches that code: the lookup needs the banner, so an empty page is caught one step earlier as
`no-page-for-step`. Both paths keep their own case, and the fixture asserts both.

### 34. The artifacts: one uploader, after its producer, and no empty success
**Goal:** G9 and item 6. Three upload steps existed, all `if-no-files-found: warn`, all in
`p4-audit.yml`; only one of the three artifacts was ever fetched. The pages uploader sat at
`p4-audit.yml:464` and the snapshot that fills `/tmp/pages-artifact` runs at `:524` - so it uploaded
nothing, warned, and reported success, and the proof job then failed with
`##[error]Unable to download artifact(s): Artifact not found for name: pages-51229893527`
(run 51229893527, 02:39:58.6554064Z). `PAGES CHECK` appears zero times in that run's logs and in
51228263286's: the pages cross-check has never produced a verdict on this head chain.
**Ruling applied (Moos, 2026-12-23): stop uploading unless fetched.** The `runner-log-proof-<run_id>`
upload and the `audit-verdicts-<run_id>` upload are DELETED, not wired to a new consumer. One upload
step remains, `p4-audit.yml:837`, after the snapshot.
**Verification:** `tools/test-artifacts.sh` asserts exactly one upload step; that it comes after
`tools/pages-snapshot.sh` (snapshot :524, upload :837); that it sets `if-no-files-found: error`; that
the fetched name equals the uploaded name; and that both named reds exist and fire -
`PAGES ARTIFACT FAILED reason=no-files` (run for real against an empty directory and against a
populated one) and `PAGES ARTIFACT FAILED reason=fetch-failed` (the workflow's own guard, run with
the outcome expression replaced by `failure` and by `success`). Three mutations must red by name:
`if-no-files-found` back to `warn`, the uploader moved before its producer, and a second unfetched
uploader.
**State: implemented at this head.** The named reds are distinct from any pages verdict on purpose: a
cross-check that lost its input must not read as a cross-check that disagreed.

### 35. The push path: the deadline that fires is named, a saved retry does not red a step, and the cause reaches the job log
**Goal:** the push is the only way a line reaches the stream, so a push that fails silently about its
own cause takes the whole check with it. Run 51231847740 (head b9f1610) died at step 3 with one line,
`REJECT: the log tee could not write line 1 to source 'github-runner'`, 5.04 s after the step started,
and every control after it was skipped. Three defects sat behind that one line: the cause was
discarded to `/tmp/log-tee-push.txt` and never printed (`tools/log-tee.sh:118-121` before this head);
a connect-deadline timeout printed the *max-time* value (`tools/loki.sh`, rc 28 ->
`push timed out after 10s ... reason=request-timed-out`), sending the next reader to the wrong bound;
and a 5 s connect deadline on a cold runner made a slow first handshake fatal with no retry.
**Ruling applied (parent, 2026-12-23 04:53): name the deadline, make the cause visible, and survive a
cold start.** The choice of mechanism is a bounded retry with a named reason on final failure, not a
longer deadline alone.
**Implemented:** `tools/loki.sh:49-96` `loki_post` is the one POST for both push functions; the two
deadlines are separate and each timeout names itself with its own value. The deadline is named from
**curl's own phase timing, not from elapsed**: the write-out carries
`http_code time_connect time_appconnect time_total`, and a timeout is `connect-timed-out
connect_s=<n> time_connect=<s> time_total=<s>` only when the connect phase is incomplete -
`time_connect` 0, or an `https://` URL whose TLS handshake never completed (`time_appconnect` 0).
A timeout with connect complete is `request-timed-out max_time_s=<n> time_connect=<s>
time_total=<s>` and carries **no** `connect_s=`, because connect was never the problem.
That mechanism replaced an elapsed heuristic (elapsed >= max_s means request, else connect) which
called a stall that began after connect completed a connect timeout whenever it lasted less than
`max_s` - the wrong bound, which is the defect this item exists to remove. Red before the fix, from
`tools/test-loki-push.sh` run against `loki.sh` at `ec88f44`:
`MISS : a stall after connect is request-timed-out, not connect-timed-out / expected: 1 / actual: 0`,
`MISS : and it carries no connect_s= ... expected: 0 / actual: 1`, `MISS : and the same run does not
call it a connect timeout anywhere`. Green after, 17 checks. The stub reports the phase it reached
only when the caller's write-out asks for it, so the same fixture drives both versions and the red is
about the naming, not the format. Retries are bounded at
`LOKI_PUSH_ATTEMPTS` 3 with `LOKI_PUSH_RETRY_SLEEP_S` 2, retryable = timeout / 5xx / 429, permanent =
any other http (not retried); final failure prints
`REJECT: push failed source=<s> attempts=<n> reason=<reason> body=<300 bytes>` and a saved retry is
visible as `push http=204 attempts=2`. The cause reaches the job log at every site that used to
discard it: `tools/log-tee.sh:127-136`, `tools/diag-tail.sh:129-137`, `tools/diag-follow.sh:47-55`,
`tools/plant.sh:52-60` and `:105-112`. `log-tee.sh` also counts the saved pushes on its summary line
(`push_ok=<n> last_push='<line>'`), so a success is not discarded either.
**Verification:** `tools/test-loki-push.sh` (19 checks at this head) drives a scripted curl:
`a first attempt that times out and a second that succeeds returns 0` and
`push http=204 attempts=2`; a connect timeout prints `connect-timed-out connect_s=7` and does *not*
print `max_time_s=`; a max-time timeout prints `request-timed-out max_time_s=1`; three timeouts print
`REJECT: push failed source=github-runner attempts=3 reason=connect-timed-out`; a 401 prints
`reason=http-401 (permanent, not retried)` and is not retried; a 503 is retried and succeeds; and the
tee itself prints `LOKI PUSH FAILED REJECT: push failed source=github-runner attempts=1
reason=connect-timed-out ...` on its own stdout. Mutation: with `LOKI_PUSH_ATTEMPTS=1` the fixture
reds four checks including `a first attempt that times out and a second that succeeds returns 0`.
`tools/test-diag-tail.sh` was corrected to `LOKI_PUSH_ATTEMPTS=1` for its per-request-deadline case
(otherwise it measures the retry) and to the new message.
**Second correction, same item (Moos, 2026-12-23 05:07): the fix reintroduced the defect it was
fixing.** The phase-timing version sent curl's stderr to `"$out.err"` and nothing ever read it, so a
transport failure printed a reason with no cause in it - the cause was back in a file nobody reads.
Now the stderr tail (300 bytes, per attempt) is carried in the reason itself as `stderr=<text>`, on
every failure path, and the phase fields `t_conn`, `t_app`, `t_total`, `tls` and `err_tail` are
declared `local` with the dead `started`/`elapsed` removed. Red before the fix, `tools/test-loki-push.sh`
run against `loki.sh` at `1411fe6`: `MISS : curl's stderr text is in the reason, not in a file /
expected: 1 / actual: 0`. Green after, 19 checks.

**State: implemented at this head.** The numbers are chosen, not inherited: 20 s connect covers a cold
handshake that a 5 s deadline called a failure; 30 s max-time sits above it so the two deadlines
cannot be confused; 3 attempts at 2 s sleep cost at most 94 s for one chunk, under the 180 s step
bound.

### 36. The producer's position, lifetime and self-check: one defect seen from four sides
**Goal:** item 25's property - a source whose silence is distinguishable from its failure - holds for
the whole run, not for one step of it. Run 51232130270 and 51233047016 both showed the same four
symptoms, and they are one cause: the producer (the only writer of `attempt start` and `HEARTBEAT`)
started two steps after the first tee.
1. `step_interleave=read-control:false(hb=0/need=1,tail=0,n=165)`: the first streamed step claimed
   and pushed 165 lines with no producer alive, so it could not carry a heartbeat and a tee that
   died there would look like a quiet step.
2. The seq gap `REJECT: seq gap in the stream (3->5 / 17->19)` in step 4: `tools/stream-writer.sh:68`
   calls `seq_reset` when the producer starts, and it started at 03:01:00 - after the read-control tee
   had already claimed `seq=165` at 03:00:48 - so `attempt start ... seq=1` began a second chain on a
   source that already held 1..165.
3. `REJECT: the source writer exited 1`: the producer's own post-run check
   (`tools/stream-writer.sh`, `seq_gaps_of`) queried `limit=200` over 600 s and called its own
   truncation a dropped line - the window held 262 lines.
4. Every step after the audit step streamed into a source whose producer had already exited.
**Implemented:** the producer starts in the first streamed step, before the tee
(`.github/workflows/p4-audit.yml`, `PRODUCER start pid=...` at the top of "Read the control"), exactly
once in the whole workflow; its lifetime is the job, ended by a stop file
(`/tmp/producer.stop`) that the new "Stop the producer, and read its exit status" step writes after
the last streamed step, with `PRODUCER_BACKSTOP_S` 2400 as the hard ceiling; the audit step and the
LOG_PATH_ONLY branch reuse it by pid instead of starting a second one, which is what keeps `seq_reset`
ahead of every claim; the tee still writes only LOG lines, never the heartbeat
(`tools/seq-claim.sh` one claim function); the post-run check pages backwards from the end until a
page comes back short (`tools/stream-writer.sh`, `query lines=<n> ... pages=<n>`, `limit=1000`).
**This paragraph first claimed that paging meant the check "judges the run and not a window". That
was false and is corrected here, not softened:** the paging paged *inside* a fixed 600 s lookback
(`STARTNS = ENDNS - 600 s`), so on a 900 s run - the duration the goal run is defined by - the first
~300 s of the run sat outside the query and a healthy run would have reded `window-truncated`. The
window is now anchored to the producer's own start plus a 60 s margin
(`tools/stream-writer.sh`, `query_window_start_ns`), so a 900 s run gets 960 s of coverage and a 90 s
control gets 150 s; the paging cursor is exclusive and page boundaries are deduped
(`awk '!seen[$0]++'`), and a loop that gives up reds by name - `reason=page-cap` when it hits its
round cap and `reason=page-cursor` when it cannot move its cursor - instead of breaking into a gaps
or truncated verdict. Red before the fix, `tools/test-producer-order.sh` against `stream-writer.sh`
at `c67f403`: `MISS : query_window_start_ns is not in stream-writer.sh - the window is not anchored
to the run`, with the replaced line quoted: `209:ENDNS=$(date +%s%N); STARTNS=$((ENDNS - 600000000000))`.
Green after: `a 90s run gets a window of at least 90s + margin (window=150s)`,
`a 900s run gets a window of at least 900s + margin (window=960s)`,
`a 1800s run gets a window of at least 1800s + margin (window=1860s)`,
`and no fixed 600 s lookback remains in the shipped script`; and the interleave measurement now prints what it judged against -
`hmax=<mono>` on the verdict line and `max_mono=<mono>` per step - because `tail=0` on a step that
streamed 25 s after the producer's `attempt end` was a number nobody could account for.
**Verification:** `tools/test-producer-order.sh`, 45 checks at this head: the producer starts before the first tee
(`producer :177, first tee :328`); exactly one producer start; the stop step exists and reds by name
when the writer exited non-zero; a step inside the producer's life is `interleaved=true` with
`max_mono=` on its row and `hmax=110000` on the verdict; the mutation - the same step's lines before
the producer starts - prints `STEP read-control false 0 1` (hb then need) and `VERDICT false`; and
`seq_gaps_of`, extracted from the script itself, reports no gap over 1200 lines (six times the old
window) while still naming `499->501` when one is removed.
**What still reds step 5, and what it is not.** On the local-capture basis the proof line's only red
is `coverage=unmeasured` (`coverage_meaning=this-basis-cannot-compute-step-coverage-so-the-gate-fails-instead-of-passing`):
a job cannot fetch its own complete log while it runs, so that basis cannot compute step coverage.
That is the streaming piece's business, not the producer's: when the 900 s run's step 5 reds on this
field, it is not a producer regression and must not be read as one.

**Second correction, same item (Moos, 2026-12-23 05:07): the check still could not tell truncation
from loss, and its last-seq test assumed a private chain.** Two changes: `seq_chain_verdict` now
returns one of `empty`, `truncated first=<n>`, `gaps <a->b ...>`, `ok first=<n> last=<n>`, and the
producer reds BY NAME with `REJECT: the query window is truncated (truncated first=<n>)
reason=window-truncated pages=<n> limit=1000` - a truncated window is a defect in the query and is
never reported as dropped lines; and the last-seq test compares the stream's last seq against the
producer's own last claim with `<` instead of `!=`, because the chain is shared and the last seq
belongs to whichever writer wrote last, not necessarily to the producer (this is the one that would
have bitten the 900 s run). Red before the fix, `tools/test-producer-order.sh` run against
`stream-writer.sh` at `1411fe6`: `MISS : a contiguous set that starts above 1 is truncated, by name /
expected: truncated first=500`, `MISS : and the chain verdict says ok with its first and last`,
`MISS : and the chain verdict calls it gaps, not truncation`; the rule it replaced was
`REJECT: the stream ends at seq=$seq_last but this writer wrote seq=$SEQ - the last lines did not
land`. Green after: `ok first=1 last=1200`, `gaps 499->501`, `truncated first=500`.

**The `tail=0` question is CLOSED, and it was a reporting defect, not a measurement one.** For two
runs the proof line printed `tail=0` on a step that had streamed after the producer's `attempt end`,
and it could not be reconciled with the arithmetic. Run 51235086354's line shows why:
`step_interleave=read-control:true(hb=13/need=1,tail=0,n=165,gap_max_ms=0,max_mono=31493)` against
`hmax_mono=284040000` - read-control's last line was claimed at mono 31.5 s and the last heartbeat
sits at 284 s, so `tail=0` was correct every time. The field that could not be accounted for was
`max_mono` printing `gap_max_ms` where `max_mono` belonged (fixed in the same head). There was never
an anomaly in the check; there was a field named one thing carrying another.

**Third correction, same item (found by this head's own run, 51234290613, 2026-12-23 03:09):** the
run proved the property - `interleaved=true`, `read-control:true(hb=15/need=1,tail=0,n=165)`,
`hmax_mono=212220000`, no seq gap - and then failed on two defects of the head itself.
1. The stop step exited 127: `wait "$PID"` on a producer that is not that step's child returns 127,
   so a producer that exited 0 was reported as `exited 127`. The producer was given its own status
   write and the stop step was pointed at that file. **That first form was wrong and is corrected in
   the fourth correction below:** as written it wrote the status from a subshell that inherits the
   runner's `bash -e`, so a non-zero exit could never produce the file at all, and `no-exit-file`
   was not the "missing" case it reads as here but the only case a failed producer could produce.
2. The proof line printed `max_mono=gap_max_ms=0`: the row carries `gap_max_ms=` and `max_mono=` as
   its last two fields and the extraction read the first under the second's name. It now reads both
   by position (`$8`, `$9`), so a field named max_mono carries a mono.
Fixture cases for both: `max_mono on the proof line carries the mono, not the gap bound`,
`and it does not print the gap bound under that name`, `the stop step reads the status the
producer's own subshell wrote`, `and it does not wait on a pid that is not its child`.

**Fourth correction, same item (run 51235086354, 2026-12-23 03:15): the stop step could not see a
failed producer, and did not print what it said.** `PRODUCER STOP requested pid=2303` at
03:15:34.0119562Z, `PRODUCER STOP FAILED reason=no-exit-file pid=2303` at 03:15:39.0330317Z,
`PRODUCER STOP exit=1 ... waited_s=5`. The cause is not a slow write and not a race: the runner runs
steps under `bash -e`, the producer's subshell inherited it, and a writer that exits non-zero kills
the subshell at that command, before `echo $? > /tmp/producer.exit` ever runs. A zero exit writes the
file; a non-zero exit cannot. Two fixes, both in this head: the subshell runs `set +e` and writes its
status unconditionally (`.github/workflows/p4-audit.yml:195`), and when the status is non-zero the
step prints the tail of `/tmp/stream.log` prefixed `PRODUCER LOG ` so the writer's own REJECT line
reaches the job log - the same invisibility the tee sites had. The waiting and the read live in
`tools/producer-stop.sh` so a fixture can drive them.
Verification, `tools/test-producer-order.sh`: `with set +e inside the subshell the failing status is
written` (contains 1) and `and without it the write never happens - the defect, reproduced`
(contains missing); `a writer that fails under bash -e still leaves its number` (3);
`and the stop step carries that number through` (`PRODUCER STOP exit=3`);
`and the writer's own REJECT line appears in the step log`
(`PRODUCER LOG REJECT: seq gap in the stream`); `a status file that never appears reds` with
`reason=no-exit-file`; `a producer that is still alive reds` with `still-alive-after-1s`. Red before
the fix: at `1f16cd4` the workflow has no `PRODUCER LOG TAIL` (count 0) and its subshell is
`( bash tools/stream-writer.sh ...; echo $? > /tmp/producer.exit ) &` with no `set +e`, which the
fixture reproduces as a missing file.

**State at `2825980`: implemented, and NOT yet proven by a run.** The producer's status write and the
tail print are in the tree at `.github/workflows/p4-audit.yml:195` and `tools/producer-stop.sh`, and
the fixture is green at that head (45 checks). The mechanism was not proven by any run when this was
written: the last run on the head before it, 51235086354, failed at step 8 with
`PRODUCER STOP FAILED reason=no-exit-file pid=2303` (2026-12-23 03:15:39.0330317Z), and the run that
proves it has not happened yet. No sentence in this item claims a run proved it.
`interleave.sh`'s `need>=1` clamp is unchanged: it is strict by design and it is what surfaced the
ordering defect.

