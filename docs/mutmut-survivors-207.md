# mutmut survivors #207/#219 — classification

Fresh 4x8 run 51786126378 (2026-12-25, `resume=false`, head
`41b4610d`, universe 5602 mutants over all 9 shipped files,
#219 expansion): terminal failure (survivors), live-comment
aggregate killed 5397 + survived 180 + suspicious 23 + timeout 0
(owned 5600/5602 at last comment; shard 16's final checkpoint
was lost, see root defects, so no exact merge of this run
exists). Checkpoint caches: 196 non-killed rows extracted
(173 `bad_survived` + 23 `ok_suspicious`): log_agent 99,
governance_gate 29, mutmut_grafana 28, validate_dispatch_inputs
12, coverage_gate 10, mutmut_config 7, mutmut_merge 7,
mutmut_parallel_plan 4, mutmut_runner 0. Mutant ids below are
that run's cache rows.

196 = 128 killed by the `test_mutmut207_*` tests + 68 equivalent
proven individually below. Suspicious mutants were detected
only after a hang toward the 300 s runner cap; the new log_agent
tests use fake clocks / bounded threads and sit before the
mutmut188 tests in `clean/test_log_agent.py` so covering-test
selection runs them first and kills hang mutants in seconds.
Local red evidence: each killable mutant re-applied alone from
its cache row (`mutmut apply <id>`) and run against its
`test_mutmut207_*` test fails; the same tests pass unmutated.

## Root defects found by this run (fixed in the same PR)

1. Final checkpoint loss (group 2 / shard 16): the workflow's
   final `checkpoint_all; ckpt_rc=$?` never checked `ckpt_rc`,
   and the Grafana ship/prove `exit 1` ran before the terminal
   `gh issue comment`, so one failed final push (runner RAM at
   88% at checkpoint) lost shard 16's final cache and the group
   terminal comment; exact merge accounting was impossible.
   Fix: final checkpoint retried 3x with rc honoured
   (`REJECT checkpoint-lost final`), terminal comment posted
   before Grafana ship/prove, failures still exit nonzero after.
   Pinned by `test_mutmut207_final_checkpoint_comment_order`.
2. Merge misreported incomplete as schema-mismatch:
   `mutmut_merge.py` identity comparison included
   `tested_against_hash`, which is `''` until a mutant is
   tested, so a shard cache saved mid-run read as a different
   schema. Fix: identity excludes `tested_against_hash`
   (progress, not identity); the shard now merges as incomplete
   with exact untested count. Pinned in
   `test_mutmut207_coverage_config_merge_exact`.

## Killed (128), by test

- `test_mutmut207_config_effective_exact` (log_agent): config
  absent-field exact texts (172, 226), effective-probe retry /
  sleep / attempts=0 exact (536, 551, 552, 553), owner
  selector escaped-dot narrowing (849, 850, 851, 854, 855),
  unknown-policy join (987), accounting classes exact (2587, 2594,
  2619, 2625, 2626, 2633, 2634, 2635, 2698, 2898).
- `test_mutmut207_tee_challenge_watch_diag_exact`: folder-poll
  break (1271), tee heartbeat loop + EOF break (1685, 1704),
  challenge ANSWER filter (1952, 1953, 1955), audit countdown
  due `<=` (2140), owner-watch start/dedup/done/deadline exact
  (2487, 2512, 2515, 2526, 2528, 2536, 2537, 2544, 2545), diag
  complete/reason/poll-break/DIAG-POLL flush (3299, 3318, 3363,
  3364, 3367, 3368, 3371, 3386), accounting-sum reason (3839).
- `test_mutmut207_cli_flush_exact`: `_github_env` flush (3562),
  owner/watch CLI exact + flush (4068, 4078, 4081), validate
  usage flush (4104), grafana-effective config argv / attempt
  name / flush (4149, 4153, 4162), folder-failed text + flush
  (4292, 4293).
- `test_mutmut207_governance_exact`: slug/error exact, `_field`
  backtick strip, placeholder, live-record errors, known-gaps
  boundaries, CLI exact stdout (4772, 4773, 4775, 4839, 4843,
  4920, 4965, 4966, 4970, 5018, 5048, 5050, 5058, 5069,
  5099).
- `test_mutmut207_plan_exact`: colon-in-value, empty value,
  CLI template argv (5122, 5222).
- `test_mutmut207_validate_exact`: issue bounds, label text,
  missing-env defaults, CLI exact stdout + flush (5237, 5255,
  5263, 5264, 5265, 5282, 5319, 5320, 5347, 5352, 5354).
- `test_mutmut207_coverage_config_merge_exact`: coverage-gate
  trace restore / module name / lock order / flush / `__main__`
  guard (4436, 4443, 4445, 4446, 4451, 4466, 4467, 4470, 4471),
  mutmut_config suffix selection (4478, 4486, 4492, 4501),
  mutmut_merge table choice / others / incomplete / schema /
  `__main__` guard (4579, 4594, 4622, 4648, 4725).
- `test_mutmut207_grafana_exact`: sys.path insert position
  (5355), push http reject + query Authorization (5443, 5469),
  SHARDS env texts (5485, 5486), run-id defaults (5493, 5497,
  5498), Grafana URL /
  folder-token env (5505, 5506, 5507), ensure-once (5510),
  grafana-link line (5522), token defaults (5524, 5530, 5556), readback tries + sleep + reject (5525, 5538, 5539),
  ship base/state paths (5546, 5549, 5553), prove either-side
  empty + texts (5577, 5578, 5580).

## Equivalent (68), proven individually

Pattern classes; each id was checked against its diff and the
surrounding code, not just its class.

- `or ""` -> `or "XXXX"` under a regex/lookup that `XXXX`
  cannot satisfy, short-circuit identical: 327, 334, 1292,
  3215 (log_agent), 4745, 4793, 4797, 4813, 4834, 4847, 4878,
  4894, 4912, 4956, 4972, 4983, 5019 (governance_gate, incl.
  split-maxsplit variants whose `[0]` is unchanged), 5229
  (validate), 5490 (grafana cmd default, same unknown-command
  reject).
- Replace count 1 -> 2 where the anchor count is proven 1
  before the replace: 626, 630, 634, 639.
- Range widened by one where the last iteration always
  raises/breaks first (attempt == 4 / attempt < 5 /
  attempt == 12 guards): 737, 914, 3078, 3656.
- 890: preserved-else `True` rejected by the next clause
  (`not isinstance(back, dict)`) either way.
- 1175: strip set `"XX-XX"` on a lowercased slug; only `-` can
  occur, so the effective strip set is unchanged.
- 1625, 1626: `direct_n` +/- read only as `% 3 == 0` after
  increment from a multiple-of-3 start; both forms agree.
- 1830, 1838: schedule target/break; the widened loop exits on
  the same time bound with the same list.
- 1968: ValueError message text; the handler prints only
  `type(e).__name__` and returns the phase name, so the message
  never surfaces.
- 2328: defect split separator; only non-emptiness of the
  resulting list is read.
- 2396: report return `False`; no caller reads the value.
- 2470: cap 2 vs 1; `structural_done` prevents a second entry.
- 2600, 2708, 2710, 2712, 2714, 2715, 2716, 2719, 2739:
  `None`/counter truthiness; the value is reset before any read
  that could distinguish them.
- 3002: ratio else-branch; `mono_span >= 10000` is guaranteed
  by the enclosing condition.
- 3129: `find_diag_pages` bounded for-range `continue`; same
  candidates examined.
- 3319: reason `""` vs `None`; both omit `reason=` from the
  DIAG line.
- 3323: expected_seq key name; fallback prints the cutoff.
- 3838: remainder is identically `total - sum` by construction.
- 3883: `hb_stream >= 0` vs `> 0`; when 0 the heartbeat stats
  are stale, so the conjunction is false either way.
- 4045: `XXnoneXX` key; `EXPECTED_RED.get(None)` is never in
  the reasons set either way.
- 4464: evidence `""` vs `None`; same not-an-object verdict.
- 4500: ctx guard `or` -> `and`; both reject/accept the same
  contexts. 4505: split `|` maxsplit, `[0]` unchanged.
  4540: `n < 0` vs `n <= 0`; the `i < n` clause still rejects
  0/0.
- 4563: `uri=False` on a `file:...?mode=ro` name; SQLite
  itself parses the `file:` URI (verified locally: the mutant
  opens the same cache read-only), so behaviour is identical.
- 4660: split `_` maxsplit; element `[1]` unchanged.
- 5113: split `#` maxsplit; element `[0]` unchanged.
- 550: `break` -> `continue` when nothing is missing; later
  attempts iterate an empty missing list and `continue` skips
  the sleep, so checks/sleeps/result are identical.
- 2444, 2445, 2446: age-silence heartbeat-gap dict `kind`/
  `source` values; the loop reads kind/source from its own
  variables and only `detail` from the dict.
- 5016: known-gaps split maxsplit 1 -> 2; the section is then
  cut at the next `\n## ` either way, same listed set.
- 5138: env-override `v = ""` -> `None`; the next line tests
  `if v`, falsy either way.
- 5504: folder-duplicate retry `range(4)` -> `range(5)`; the
  handler raises at `attempt_no == 3`, so a fifth iteration is
  unreachable.
- 5572: prove deep-query read-token default `""` -> `"XXXX"`;
  the total query with the same env rejects missing-token
  first, and with the env set both defaults are unused.

## Second batch — run 51802487908

Fresh 4x8 `resume=false` on main `0daa4340`: universe 5743,
terminal failure 2026-12-25T15:39:39Z, exact accounting from
the 32 checkpoint caches with the merge-identity remedy of
PR #322 (`hash_of_tests` volatile, real status wins over a
lagging shard's untested rows): killed 5609 + survived 104 +
suspicious 14 + timeout 0 + untested 16, skipped_all 0,
conflicts 0 (merge run 51808700259 had rejected
`merge-schema-mismatch` on `hash_of_tests`; group 2 runner
shutdown exit 143 left the 16 untested, which must re-run on
the closing proof, never triaged away). The 118 non-killed
(104 survived + 14 suspicious) partition exact:

118 = 43 killed + 75 equivalent.

Killed by `test_mutmut207b_*` exact tests (35): log_agent
1256, 1257, 2518, 2519, 2529, 2546, 3220; governance_gate
4919, 4920, 4925, 4926, 4927, 4928, 4929, 4930, 4933, 4934,
4939, 4941, 5066, 5070, 5085, 5086, 5097, 5098, 5099, 5102,
5104, 5154, 5157, 5158, 5160, 5171, 5178, 5234. Each
re-applied locally, red by name; green on the original.
Suspicious rows killed by the first-batch exact tests (8):
2512, 2526, 2536, 2537, 3299, 3367, 3368, 4470 — detected
only after a hang in the run; they must read killed, not
suspicious, on the closing run.

Equivalent (75): the 42 first-batch equivalents still present
at the same ids (327, 334, 550, 626, 630, 634, 639, 737, 890,
914, 1175, 1292, 1625, 1626, 1830, 1838, 1968, 2328, 2396,
2444, 2445, 2446, 2470, 2708, 2710, 2712, 2714, 2715, 2716,
2719, 3129, 3215, 3319, 3656, 3883, 4045, 4464, 4500, 4505,
4540, 4563 — proofs above), 4661 (first-batch 4660 shifted:
split `_` maxsplit, element `[1]` unchanged), 4923 and 4924
(`ah < 24` widened: start at hour 24+ can never be before an
end bounded by `bh < 24`, `bm < 60`, so the conjunction is
unchanged), plus 2578, 2579, 2580, 2600, 2739 (`False` ->
`None` init, truthiness identical, reset before read), 3602
(`audit-result-not-streamed` contains `result-not-streamed`,
first clause already false), and the governance `or ""` ->
`or "XXXX"` / split-maxsplit class (4746, 4794, 4798, 4814,
4835, 4848, 4879, 4895, 4962, 5006, 5022, 5033, 5088, 5092,
5110, 5114, 5120, 5124, 5127, 5254, 5279, 5370, 5631, 5645,
5713 — `XXXX` satisfies none of the regexes/lookups, `[0]`
unchanged). 42 + 1 + 2 + 5 + 1 + 24 = 75.

Batch-2 tests: `test_mutmut207b_log_exact`,
`test_mutmut207b_governance_exact`.

Fresh rerun accounting after this batch is folded into PLAN.md
Tests when it lands; #207/#219 close only on a fresh 4x8
`resume=false` run whose exact merge shows killed + the
equivalents above = total, suspicious/timeout/untested/
conflicts = 0.

## Third batch — run 51863358813, governance_gate lane

Fresh 4x8 `resume=false` on main `eaeeefed`: universe 7373,
terminal failure 2026-12-26T00:46:32Z, exact merge run
51873195332 rejected `merge-missing-shard` for shards
3/16/25/30 (their final checkpoints never landed, PR #360
root fix), so no exact union of that run exists. The 28 valid
checkpoint caches partition the visible survivors exact:
334 survived = governance_gate 208, log_agent 61,
coverage_gate 39, mutmut_grafana 11, mutmut_merge 7,
mutmut_config 4, mutmut_parallel_plan 2,
validate_dispatch_inputs 1, plus 1 in a truncated tally.
This lane triages the 208 visible `tools/governance_gate.py`
survivors (cache ids below); governance mutants on lines
owned by missing shards 3/16/25/30 remain unknown until the
next fresh run, never triaged away.

208 = 147 killed + 61 equivalent.

Killed by `test_mutmut207c_api_exact`,
`test_mutmut207c_docs_exact`, `test_mutmut207c_live_exact`
and `test_mutmut207c_record_exact` (147): 5168, 5170, 5172, 5173, 5183, 5188, 5189, 5190, 5194, 5205, 5207, 5208,
5209, 5211, 5212, 5213, 5214, 5215, 5216, 5217, 5223, 5240, 5241, 5243,
5244, 5246, 5250, 5251, 5252, 5253, 5257, 5259, 5262, 5264, 5274, 5275,
5276, 5277, 5278, 5279, 5280, 5281, 5282, 5286, 5287, 5289, 5294, 5296,
5297, 5304, 5306, 5374, 5375, 5379, 5381, 5383, 5385, 5440, 5441, 5442,
5443, 5447, 5448, 5454, 5463, 5464, 5466, 5471, 5477, 5479, 5493,
5636, 5637, 5639, 5651, 5657, 5668, 5673, 5674, 5677, 5678, 5680, 5682,
5693, 5694, 5695, 5696, 5699, 5761, 5786, 5787, 5790, 5791, 5793, 5803,
5819, 5891, 5912, 5913, 5945, 5946, 5983, 5985, 5988, 5995, 5996, 6000,
6001, 6002, 6005, 6105, 6234, 6235, 6237, 6238, 6253, 6254, 6256, 6257,
6277, 6284, 6290, 6381, 6390, 6393, 6409, 6414, 6492, 6616, 6622, 6636,
6637, 6647, 6650, 6666, 6704, 6705, 6709, 6710, 6725, 6731, 6732, 6748,
6749, 6750, 6757, 6830.
Each re-applied alone from its checkpoint-cache row
(line + index) and run against the `test_mutmut207c_*`
tests fails; the same tests pass unmutated.

Equivalent (61), proven individually against each diff:
5159, 5165, 5197, 5227, 5378, 5393, 5397, 5413, 5435, 5458, 5480, 5484,
5510, 5514, 5550, 5524, 5527, 5529, 5530, 5533, 5537, 5608, 5624, 5628, 5641,
5670, 5770, 5783, 5813, 5832, 5863, 5880, 5884, 5903, 5907, 5924, 5949,
5952, 5961, 5964, 6185, 6186, 6224, 6268, 6279, 6282, 6296, 6317, 6322,
6398, 6400, 6449, 6496, 6549, 6558, 6562, 6586, 6652, 6656, 6662, 6669.

- `or ""` -> `or "XXXX"` / default `""` -> `"XXXX"` where
  `XXXX` satisfies none of the regexes, timestamp parses,
  lookups or substring checks that consume it, and the value
  is never printed: 5159, 5165, 5197, 5393, 5397, 5413,
  5435, 5458, 5484, 5510, 5514, 5524, 5527, 5529, 5530,
  5533, 5537, 5608, 5624, 5628, 5641, 5670, 5770, 5783,
  5813, 5832, 5863, 5880, 5884, 5903, 5907, 5924, 5949,
  5952, 5961, 5964, 6224, 6268, 6279, 6282, 6296, 6317,
  6322, 6400, 6449, 6496, 6549, 6558, 6562, 6586, 6652,
  6656, 6662.
- 5227: `range(1, MAX + 2)`; the loop raises at
  `attempt == LIVE_API_MAX_ATTEMPTS` on every path that
  reaches it, so the extra iteration is unreachable.
- 5378: `rstrip("XX:XX")` strip set {X, :}; no
  WATCH_BODY_PINS entry ends in X, so the slug is unchanged.
- 5480, 6669: split maxsplit 1 -> 2, element `[0]`
  unchanged.
- 6185, 6186: `ah <= 24` / `ah < 25`; a start at hour 24
  can never be before an end bounded by `bh < 24`,
  `bm < 60`, so the conjunction is unchanged.
- 5550: label name default `"XXXX"`; the comprehension
  condition `label.get("name")` (no default) already excludes
  a nameless label before the value expression is read.
- 6398: `job_started = ""` for None; its only read is
  `(job_started or started)`, falsy either way.
## 51863358813 coverage_gate/log_agent survivors + suspicious

Fresh 4x8 run 51863358813 (head `eaeeefed`, universe 7373):
group terminal comments 8080088710, 8080132059, 8080165548,
8080317582. Their union (shards 3/16/25/30 tallies absent, so a
floor) is survived 333 + suspicious 15. This section classifies
only this lane's two files: `clean/coverage_gate.py` 39 survived
+ 1 suspicious and `clean/log_agent.py` 61 survived + 14
suspicious. The triage snapshot 8080653194 undercounted
log_agent as 10 survived + 13 suspicious; the union above is
the corrected count. Mutant ids are that run's ids; each was
decoded from its cache line/index against mutmut 2.5.1 operator
order (post-order children, then the node; augmented assignment
alternatives reversed).

Killed by exact assertions, first in their test files so
covering-test selection runs them before hang-prone tests:

- `test_mutmut207_coverage_gate_survivors_exact`
  (tools/test_tools.py): runtime-verdict verified defects full
  tuple exact (4549, 4554, 4558, 4562, 4563, 4566, 4572, 4577,
  4582, 4583, 4586, 4593, 4594, 4596, 4598), `_api_get`
  headers/timeout/default-attempts/retry-bound/sleep exact
  (4687, 4692, 4693, 4694, 4695, 4696, 4702, 4703, 4704, 4705,
  4706, 4708, 4709, 4710), compare URL exact (4714),
  `_current_head` git fallback with env absent (4720), main
  empty/malformed evidence and token-env exact (4728, 4729,
  4731, 4732, 4734, 4735), `__main__` guard both ways (4761
  suspicious).
- `test_mutmut207_log_agent_survivors_exact`
  (clean/test_log_agent.py): watch-kinds split exact (2352),
  dispatch receipt flush exact (1942), challenge nonce
  randbytes(8)/value exact (1944, 1945 suspicious), gh_get
  500/599/600 bounds, waited start/accumulation, ==120 total
  wait, unparseable/past Retry-After, reset branch, headerless
  waits exact (3093, 3110, 3111, 3112, 3113, 3125, 3131, 3133,
  3134, 3143, 3144, 3148, 3149, 3150, 3162, 3178, 3182, 3183),
  jobs-reject flush exact (3187), find-diag-pages empty-start
  break exact (3245), diag absent line exact (3526).
- `test_mutmut207_log_agent_suspicious_exact`: bounded fakes
  kill the hang mutants in ms — folder re-list break (1280),
  tee heartbeat not-removal and EOF break (1694, 1713),
  owner-watch start/done/break one-poll exact (2539, 2547,
  2550, 2560, 2561, 2569, 2570), diag deadline break one-read
  exact (3494, 3495).

Equivalent, proven individually:

- coverage_gate 4575: `run.get("head_sha", "")` default
  `""` -> `"XXXX"`; a missing head_sha startswith a
  `[0-9a-f]{7,40}` head is false for both defaults.
  4724: `evidence = None` -> `evidence = ""` on unreadable
  evidence; both are not a dict, same runtime-verdict line
  and reject, verified path never entered.
- log_agent 325, 332: `or ""` -> `or "XXXX"` under
  `[0-9a-f]{8,32}` / `\d+` fullmatch; XXXX fails both, a
  present value short-circuits identically. 635, 643, 648:
  replace count 1 -> 2 where each anchor count is validated
  exactly 1 before the replace. 746, 923: `range(5)` ->
  `range(6)` where `attempt == 4` raises on the last failure,
  so a sixth iteration is unreachable. 1184: strip set
  `"-"` -> `"XX-XX"` on a slug already reduced to
  `[a-z0-9-]`; X cannot occur. 1634, 1635: `direct_n -= 1`
  and `direct_n += 2` from 0, read only as `% 3 == 0`; both
  drop every third direct beat exactly. 1839: schedule
  `len(times) < target` -> `<=`; the body breaks when
  `left` reaches 0, so the loop never re-enters at target.
  1847: that break -> continue re-tests the same while
  condition, false at target, same times. 1992: ValueError
  message text; the handler prints only the exception type
  and phase, the message never surfaces. 2468, 2469, 2470:
  constructed heartbeat-gap dict kind/source keys and value;
  structural reads only `a["detail"]`, report kind/source
  come from the found key and source name. 2494: structural
  report cap 1 -> 2; structural_done admits each
  (kind, source) once and no other call site reports a
  structural kind, so the counter is 0 at the only report.
  2624, 2763: `in_echo = in_env = None` for False; both are
  only truth-tested and reassigned before any true read.
  2732, 2734, 2736, 2738: accounting initial
  seen_run/in_echo/in_env/post = None for False, same
  truth-test/reassign argument. 2739, 2740: echo_n starts
  None / 1; echo counting is unreachable before a group Run
  line resets echo_n to 0 and sets in_echo. 2743:
  action_step = None for False, truth-tested and reassigned
  at every group Run line. 3026: interleave ratio else-1
  for else-0; mono_span below 10000 already returned
  undecidable, so the else branch is unreachable. 3121:
  reset default `""` -> `"XXXX"`; only `reset.isdigit()`
  reads it and XXXX is not digits, same fallthrough.
  3138, 3158, 3174: gh_get backoff cap 40 -> 41; at
  attempts 1-4 the uncapped wait is at most 40, and at
  attempt 5 the max-attempts reject fires with the same
  message whatever the capped wait, so 41 is unobservable.
  3194: fetch-job-log `range(6)` -> `range(7)`; attempt 5
  always returns or raises (404 retry guard is attempt < 5),
  a seventh iteration is unreachable. 3331: exempted
  default `""` -> `"XXXX"` under `\d+` fullmatch, both fail.
  3375: diag grew = None for False, truth-tested and set
  True only when pages grow. 3443: diag reason None -> ""
  on the complete/tail-forced PASS; the only later reads
  are `is None` under `not complete` (false here) and a
  truth test for the reason suffix (both omit it).
  3726: audit-result-not-streamed string widened; the first
  clause already rejects any prove log containing it,
  because it contains result-not-streamed as a substring.
  3780: prove `range(13)` -> `range(14)`; attempt == 12
  breaks, a fourteenth iteration is unreachable. 4007:
  heartbeat-liveness `hb_stream > 0` -> `>= 0`; no heartbeat
  line means heartbeat_stats stale is true, so the
  not-stale clause already decides identically.

No closing keywords; #207 closes only on the fresh exact
proof. Shards 3/16/25/30 survivors, if any, surface only in
that proof and are not claimed here.
## Third batch — run 51863358813, four files

Fresh 4x8 `resume=false` on main `eaeeefed`, universe 7373,
terminal failure 2026-12-26T00:46:32Z; exact merge run
51873195332 rejected `merge-missing-shard` 3/16/25/30
meta-hash-mismatch (stale checkpoint meta), so no exact
union accounting exists for this run. Visible survived
334 by file (comment 8080797987, corrected counts):
governance_gate 208, log_agent 61, coverage_gate 39,
mutmut_grafana 11, mutmut_merge 7, mutmut_config 4,
mutmut_parallel_plan 2, validate_dispatch_inputs 1, plus
1 in a truncated tally. This batch covers the 24 in
mutmut_merge.py, tools/mutmut_grafana.py,
tools/mutmut_parallel_plan.py and mutmut_config.py only;
the other files are parallel lanes. Live-log records:
docs/live-log-records/51863358813.md and
docs/live-log-records/51873195332.md.

24 = 17 killed by exact tests + 7 equivalent constructs
removed (no equivalent carried forward from these files).

Killed: mutmut_config 4791 (ctx guard `or` -> `and`:
falsy None/0 contexts pinned skipped by the guard itself),
4841 (prune default path `.coverage` exact in cwd);
mutmut_merge 4899 (default limit 60000 exact), 4903
(cur_bytes starts 0), 4907/4913/4923 (`>` -> `>=` at
line/chunk/cur+line == limit boundaries), 5043 (ok_/bad_
strip keeps whole remainder `a_b`/`c_d_e`);
mutmut_grafana 7154-7156 (surface decode `replace` and
CR/LF exact on invalid utf8), 7162 (surface_commit digest
stored exact, unchanged surface not re-shipped), 7170/
7171 (HTTP/network reject texts exact), 7230 (query
invalid-response exact), 7274 (ensure REJECT passthrough
vs wrap exact), 7342 (prove line `shards=8:1,9:2` exact).

Removed equivalents: mutmut_config 4796
(`split("|", 1)[0]` -> `split("|")[0]`), 4831 (redundant
`n <= 0` clause, range clause rejects the same);
mutmut_merge 4929 (final `if cur or not parts:` — cur is
always non-empty for non-empty text, append unconditional);
mutmut_parallel_plan 6850 (`split("#", 1)[0]` ->
`split("#")[0]`), 6875 (`v = ""` assign-None, get()
restructured); mutmut_grafana 7248 (cmd default `""` ->
None, unknown-command reject unchanged), 7338 (prove
deep-query token default, token read once and pinned
exact on every query). Each removal is pinned absent by
its test, red by name on the base.

Batch tests: `test_mutmut207c_merge_config_exact`,
`test_mutmut207c_plan_exact`,
`test_mutmut207c_grafana_exact`.

## Run 51921921908 watchdog governance log-agent killed (57)

Proof run 51921921908 groups 0+1 killable survivors outside
mutmut_grafana.py, killed by test_mutmut207_other_* exact
tests in clean/test_log_agent.py, tools/test_governance_gate.py
and tools/test_tools.py; each mutant applied alone red against
its test, green unmutated (lane K2, 57/57). Triage corrections
2352/3026/3535 are equivalent, not killed here; mutmut_merge
5115 was outside that lane scope and is not claimed here.
Mutant ids and lines are that run's triage rows.

- 3131 clean/log_agent.py:2095
- 3182 clean/log_agent.py:2121
- 3183 clean/log_agent.py:2121
- 5855 tools/governance_gate.py:807
- 5878 tools/governance_gate.py:833
- 5939 tools/governance_gate.py:865
- 6553 tools/governance_gate.py:1319
- 6554 tools/governance_gate.py:1319
- 6555 tools/governance_gate.py:1319
- 6556 tools/governance_gate.py:1319
- 6559 tools/governance_gate.py:1321
- 6560 tools/governance_gate.py:1321
- 6563 tools/governance_gate.py:1323
- 6564 tools/governance_gate.py:1323
- 6571 tools/governance_gate.py:1327
- 6597 tools/governance_gate.py:1345
- 6687 tools/governance_gate.py:1419
- 7810 tools/mutmut_silence_watchdog.py:44
- 7811 tools/mutmut_silence_watchdog.py:44
- 7812 tools/mutmut_silence_watchdog.py:45
- 7813 tools/mutmut_silence_watchdog.py:45
- 7814 tools/mutmut_silence_watchdog.py:47
- 7824 tools/mutmut_silence_watchdog.py:67
- 7832 tools/mutmut_silence_watchdog.py:76
- 7833 tools/mutmut_silence_watchdog.py:77
- 7834 tools/mutmut_silence_watchdog.py:77
- 7835 tools/mutmut_silence_watchdog.py:77
- 7836 tools/mutmut_silence_watchdog.py:77
- 7838 tools/mutmut_silence_watchdog.py:78
- 7839 tools/mutmut_silence_watchdog.py:78
- 7845 tools/mutmut_silence_watchdog.py:80
- 7846 tools/mutmut_silence_watchdog.py:80
- 7894 tools/mutmut_silence_watchdog.py:132
- 7896 tools/mutmut_silence_watchdog.py:134
- 7897 tools/mutmut_silence_watchdog.py:134
- 7903 tools/mutmut_silence_watchdog.py:142
- 7945 tools/mutmut_silence_watchdog.py:163
- 7991 tools/mutmut_silence_watchdog.py:194
- 7992 tools/mutmut_silence_watchdog.py:194
- 7993 tools/mutmut_silence_watchdog.py:195
- 7997 tools/mutmut_silence_watchdog.py:205
- 7998 tools/mutmut_silence_watchdog.py:206
- 7999 tools/mutmut_silence_watchdog.py:206
- 8000 tools/mutmut_silence_watchdog.py:206
- 8051 tools/mutmut_silence_watchdog.py:235
- 8052 tools/mutmut_silence_watchdog.py:236
- 8053 tools/mutmut_silence_watchdog.py:236
- 8054 tools/mutmut_silence_watchdog.py:236
- 8055 tools/mutmut_silence_watchdog.py:236
- 8062 tools/mutmut_silence_watchdog.py:238
- 8065 tools/mutmut_silence_watchdog.py:240
- 8066 tools/mutmut_silence_watchdog.py:240
- 8085 tools/mutmut_silence_watchdog.py:257
- 8086 tools/mutmut_silence_watchdog.py:258
- 8087 tools/mutmut_silence_watchdog.py:258
- 8088 tools/mutmut_silence_watchdog.py:259
- 8092 tools/mutmut_silence_watchdog.py:266

## Run 51921921908 grafana killed (45)

Proof run 51921921908 groups 0+1, tools/mutmut_grafana.py
killable survivors (group0 25 + group1 20), killed by the
test_kill207_grafana_* exact tests in
tools/test_mutmut_grafana.py; each mutant applied alone red
against its test, green unmutated (lane K1). Mutant ids and
lines are that run's triage rows.

- 7195 tools/mutmut_grafana.py:41
- 7197 tools/mutmut_grafana.py:43
- 7198 tools/mutmut_grafana.py:44
- 7199 tools/mutmut_grafana.py:45
- 7201 tools/mutmut_grafana.py:47
- 7312 tools/mutmut_grafana.py:167
- 7313 tools/mutmut_grafana.py:167
- 7316 tools/mutmut_grafana.py:168
- 7318 tools/mutmut_grafana.py:169
- 7319 tools/mutmut_grafana.py:169
- 7375 tools/mutmut_grafana.py:259
- 7377 tools/mutmut_grafana.py:260
- 7382 tools/mutmut_grafana.py:262
- 7383 tools/mutmut_grafana.py:262
- 7387 tools/mutmut_grafana.py:264
- 7388 tools/mutmut_grafana.py:264
- 7427 tools/mutmut_grafana.py:300
- 7431 tools/mutmut_grafana.py:303
- 7446 tools/mutmut_grafana.py:323
- 7448 tools/mutmut_grafana.py:327
- 7451 tools/mutmut_grafana.py:328
- 7452 tools/mutmut_grafana.py:330
- 7453 tools/mutmut_grafana.py:331
- 7454 tools/mutmut_grafana.py:332
- 7455 tools/mutmut_grafana.py:335
- 7508 tools/mutmut_grafana.py:392
- 7522 tools/mutmut_grafana.py:400
- 7561 tools/mutmut_grafana.py:419
- 7660 tools/mutmut_grafana.py:519
- 7667 tools/mutmut_grafana.py:526
- 7668 tools/mutmut_grafana.py:527
- 7691 tools/mutmut_grafana.py:550
- 7720 tools/mutmut_grafana.py:577
- 7721 tools/mutmut_grafana.py:577
- 7722 tools/mutmut_grafana.py:577
- 7728 tools/mutmut_grafana.py:581
- 7729 tools/mutmut_grafana.py:581
- 7730 tools/mutmut_grafana.py:583
- 7731 tools/mutmut_grafana.py:584
- 7736 tools/mutmut_grafana.py:592
- 7755 tools/mutmut_grafana.py:611
- 7756 tools/mutmut_grafana.py:611
- 7762 tools/mutmut_grafana.py:617
- 7764 tools/mutmut_grafana.py:619
- 7765 tools/mutmut_grafana.py:619
