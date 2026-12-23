# PLAN

The logging audit: what is being built, why each piece exists, and what number proves it. This is
the only plan. Rulings change the item they belong to, in place; there is no amendments list, and
nothing is removed when it is superseded - a superseded item stays with the ruling that superseded
it, so the record of what was decided against survives.

Every item carries its own verification criterion. Where the criterion is a measurement, the number
it must produce is in the item. An item with no checkable criterion is a finding against this plan,
not a wording problem.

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
**Verification:** the stream holds a `seq=` chain with no gaps for the run; a duplicate writer is
rejected by name. Measured: `seq-gap` control stops the run with `stop_reason=producer-contract`.

### 2. The line-for-line comparison
The stream and the job log are compared element for element in order, and as a multiset, so one
dropped line reads as one uncovered line rather than as every line after it having shifted.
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
control and records its refusal. Open item: an outside responder does not exist yet.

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
