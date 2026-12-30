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

- 3131 clean/log_agent.py:2213
- 3182 clean/log_agent.py:2239
- 3183 clean/log_agent.py:2239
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

## Run 51921921908 equivalents not previously documented (70)

Proof run 51921921908 triage equivalents: group0 39 +
group1 28 + group3 30 = 97. Of those, 34 ids already appear
in the earlier sections above and are not repeated here
(dedupe by mutant id against the file on main). The 63
remaining triage equivalents are listed below with exact
file:line and the triage proof sketch, plus 2 corrected
equivalents from lane K2 (2352, 3535; the third correction,
3026, is already documented equivalent above) and 5 group3
equivalents resolved on exact-diff evidence in lane G3-KILL
(2415 corrected from killable; needs-decision 4579, 6752,
8029, 8032). Shard26 untested mutants are not claimed
equivalent here. No closing keywords; the issue stays open
until the fresh exact proof.

- 899 clean/log_agent.py:742: preserved else False to True; next clause not-isinstance(back, dict) rejects either way
- 1517 clean/log_agent.py:1121: range(3) to range(4); a==2 raises on both except paths, extra iteration unreachable
- 2352 clean/log_agent.py:1787: triage sketched killable, corrected equivalent in lane K2: filter split unchanged, defect contents unobserved
- 2415 clean/log_agent.py:1846: triage sketched killable, corrected equivalent on exact-diff evidence in lane G3-KILL: report() default cap=20 to 21 never binds, only default-cap caller watch-query-failed bounded to 5 reports per source by query_reports < 5, other callers pass cap=1/5/20 explicitly
- 2420 clean/log_agent.py:1850: report() return value ignored by every caller (structural/watch paths, log_agent.py:1787,1805,1831); suppressed counter/anomalies/push identical. Dead return — prefer removing return values over documenting.
- 2602 clean/log_agent.py:1967: seen_run/in_echo/in_env/post/action_step False to None; truth-tested only
- 2603 clean/log_agent.py:1968: echo_n 0 to None; echo counting unreachable before a group Run line resets echo_n=0 and sets in_echo
- 2604 clean/log_agent.py:1968: echo_n 0 to 1; echo counting unreachable before a group Run line resets echo_n=0 and sets in_echo
- 3535 clean/log_agent.py:2521: triage sketched killable, corrected equivalent in lane K2: pages_state default unreachable, always set before verdict line
- 4579 clean/coverage_gate.py:158: needs-decision resolved equivalent on exact-diff evidence in lane G3-KILL: head_sha default empty to XXXX, ev head validated [0-9a-f]{7,40}, neither default startswith it
- 4733 clean/coverage_gate.py:352: evidence None to empty string; both not-a-dict, same verdict
- 4914 mutmut_merge.py:91: line_bytes > limit to >=; at equality both paths yield identical parts (cur empty hard-split, cur non-empty append-then-line)
- 5164 tools/governance_gate.py:188: or-empty to or-XXXX under closing-keyword finditer; XXXX satisfies none of the consuming regex and is never printed
- 5232 tools/governance_gate.py:267: Extra iteration unreachable: attempt==LIVE_API_MAX_ATTEMPTS(5) returns on success and raises LiveApiError on HTTP/network failure; attempt6 never executes. Construct-removal: `itertools.count(1)` + internal bound, or document
- 5418 tools/governance_gate.py:481: else ""->"XXXX": entry compared to expected policy UUID; "" and "XXXX" both != UUID -> same governance-token-registry-missing; keys unchanged so unexpected-set identical.
- 5509 tools/governance_gate.py:548: readme or "XXXX": README_PINS needles are phrases/paths, none is substring of "xxxx" after _norm; missing README yields same 6 governance-readme-clean-path-missing errors.
- 5515 tools/governance_gate.py:553: `or ""`→`or "XXXX"` fires only on falsy value; no REVIEWER_PINS needle is a substring of `XXXX` — same `governance-reviewer-config:<slug>` errors
- 5519 tools/governance_gate.py:557: `or ""`→`or "XXXX"` fires only on falsy value; event-types regex `^ <kind>:\n types: [...]` cannot match `XXXX` — same event-types errors
- 5542 tools/governance_gate.py:574: or-XXXX under _field search; XXXX satisfies none of the consuming regex
- 5555 tools/governance_gate.py:583: label.get("name","XXXX") filtered by `if label.get("name")` in same comprehension: default value can never be returned.
- 5613 tools/governance_gate.py:621: `or ""`→`or "XXXX"` fires only on falsy value; `XXXX: no issue-ref match, `_tdd_errors` all-missing, `_closing_keywords` empty — identical error list
- 5629 tools/governance_gate.py:633: or-XXXX; _tdd_errors fields all missing either way
- 5633 tools/governance_gate.py:640: or-XXXX; XXXX satisfies none of the consuming regex/parse/lookup
- 5646 tools/governance_gate.py:654: `or ""`→`or "XXXX"` fires only on falsy value; text=`xxxx: no notice phrase, no `pr reviewer guide`/`summary by sourcery` — same notice/review verdict for every author/is_review
- 5675 tools/governance_gate.py:673: _parse_ts(a.get("at") or "XXXX"): _parse_ts("") and _parse_ts("XXXX") both ValueError->None; same acting-reviewer exclusion.
- 5718 tools/governance_gate.py:708: break->continue in fetch loop: continue rechecks `len(_acting_reviewers)>=2` at loop top before any get() call, so no extra fetch; acts/errors identical, only extra pure rechecks.
- 5775 tools/governance_gate.py:752: `or ""`→`or "XXXX"` fires only on falsy value; `_parse_ts("XXXX")`→None as `""` — `fetched is None`, acting set empty identically
- 5818 tools/governance_gate.py:771: author or-XXXX under ins/instinct author regex; empty and XXXX both no-match
- 5837 tools/governance_gate.py:781: or-empty to or-XXXX; neither acceptance marker nor PR/run/main evidence pattern matches XXXX, same close-evidence error
- 5852 tools/governance_gate.py:806: issue_body or "XXXX" under Failing-test regex: no match in either, issue_tests identical.
- 5883 tools/governance_gate.py:842: `or ""`→`or "XXXX"` fires only on falsy value; `(?im)^Packages?:.*TPKG-` does not match `XXXX` — `package_issue=False` identically
- 5895 tools/governance_gate.py:847: `or ""`→`or "XXXX"` fires only on falsy value; if `failing` is valid `test_\w+` it is not in `XXXX`; if invalid/empty the first clause already appends mismatch / empty-in-string is False both ways — identical
- 5899 tools/governance_gate.py:848: `or ""`→`or "XXXX"` fires only on falsy value; same argument as 5895 for issue body — identical mismatch error
- 5918 tools/governance_gate.py:858: or-XXXX; XXXX satisfies none of the consuming regex/parse/lookup
- 5922 tools/governance_gate.py:859: or-XXXX under _parse_ts; both parse to None
- 5955 tools/governance_gate.py:874: `or ""`→`or "XXXX"` fires only on falsy value; `_parse_ts("XXXX")` ValueError→None, same as `_parse_ts("")` — same commit-before-issue error
- 5967 tools/governance_gate.py:877: red or-XXXX only when field absent; evidence regex never matches XXXX, error appended either way
- 6240 tools/governance_gate.py:1069: `or ""`→`or "XXXX"` fires only on falsy value; `[\w-]+ verified-advancing \S+` fullmatch fails on `XXXX` as `""` — returns False identically
- 6259 tools/governance_gate.py:1085: or-XXXX under watch fullmatch; XXXX cannot satisfy it
- 6298 tools/governance_gate.py:1115: or-XXXX under cpu/ram regexes; XXXX cannot satisfy them
- 6312 tools/governance_gate.py:1136: `or ""`→`or "XXXX"` fires only on falsy value; field regex `^<name>:[ \t]*(.*)$` finds nothing in `XXXX` as `""` — all fields empty identically
- 6338 tools/governance_gate.py:1151: or-XXXX; first line != title either way
- 6416 tools/governance_gate.py:1191: text or "XXXX" under ^Reconstructed: regex: no match either way, recon None identical.
- 6525 tools/governance_gate.py:1279: or-XXXX; phase findall empty either way
- 6581 tools/governance_gate.py:1337: a >= terminal to a > terminal; at a==terminal the next clause continues anyway
- 6583 tools/governance_gate.py:1338: continue to break; checks sorted, once a>=terminal every later pair also continues
- 6585 tools/governance_gate.py:1339: b > terminal to b >= terminal; at b==terminal the gap clause cannot fire either way
- 6590 tools/governance_gate.py:1341: continue to break; after b>terminal every later pair continues at the first clause
- 6638 tools/governance_gate.py:1385: `or ""`→`or "XXXX"` fires only on falsy value; `_RUNNER_RE.fullmatch("XXXX")` is None (needs `runner-` prefix) — run skipped identically
- 6651 tools/governance_gate.py:1389: `or ""`→`or "XXXX"` fires only on falsy value; `_parse_ts("XXXX")`→None as `""` — run skipped identically
- 6675 tools/governance_gate.py:1414: text or "XXXX" under ^Field: regexes in check_prelaunch: no field matches "XXXX", fields all "" identical.
- 6752 tools/governance_gate.py:1469: needs-decision resolved equivalent on exact-diff evidence in lane G3-KILL: plan_text or-empty to or-XXXX, Known gaps section absent from both
- 6759 tools/governance_gate.py:1471: second split maxsplit 0 to 1; element [0] unchanged
- 7052 tools/validate_dispatch_inputs.py:9: `or ""`→`or "XXXX"` fires only on falsy value; `re.fullmatch(r"\d+","XXXX")` fails exactly as `""`, short-circuit `or` never reaches `int(v)` — same REJECT
- 7417 tools/mutmut_grafana.py:284: ValueError message text; caught, SystemExit text fixed, message never surfaces
- 7600 tools/mutmut_grafana.py:454: range(4)->range(5) ensure loop: attempt_no==3 always breaks (success) or raises SystemExit (folder-duplicate guard 463); 5th iteration unreachable.
- 7768 tools/mutmut_grafana.py:621: `_run` leaking into `groups` is inert: `watchdog_verdict` only looks up group keys, and dump is `{"_run":run_id,**groups}` where groups["_run"]==run_id (state reset/match guarantees it) — identical lines/state/exit
- 8028 tools/mutmut_silence_watchdog.py:217: self-test case now-60 to now-61; still inside threshold=120 startup grace, verdict OK either way
- 8029 tools/mutmut_silence_watchdog.py:217: needs-decision resolved equivalent on exact-diff evidence in lane G3-KILL: self-test started now-60 to now-61, still inside 120s startup grace, verdict OK either way
- 8032 tools/mutmut_silence_watchdog.py:218: needs-decision resolved equivalent on exact-diff evidence in lane G3-KILL: self-test started now-121 to now-122, still past threshold, MUTMUT_SURFACE_NEVER either way
- 8036 tools/mutmut_silence_watchdog.py:226: self_test stale-cache fixture: fetch returns 403, github_jobs raises before reading cache; stale content/filename only compared byte-identical before/after at same path. Any stale value (even None, 8047) identical outcome. Equivalent-by-construction — prefer moving fixture/assertions to tools/test_tools.py (already duplicated there) or excluding self_test from mutation scope over carrying 10 equivalents.
- 8038 tools/mutmut_silence_watchdog.py:227: same self_test stale-cache fixture argument as 8036 (fetch 403 raises before cache read; stale value unobserved)
- 8039 tools/mutmut_silence_watchdog.py:227: same self_test stale-cache fixture argument as 8036 (fetch 403 raises before cache read; stale value unobserved)
- 8040 tools/mutmut_silence_watchdog.py:227: same self_test stale-cache fixture argument as 8036 (fetch 403 raises before cache read; stale value unobserved)
- 8041 tools/mutmut_silence_watchdog.py:228: same self_test stale-cache fixture argument as 8036 (fetch 403 raises before cache read; stale value unobserved)
- 8042 tools/mutmut_silence_watchdog.py:228: same self_test stale-cache fixture argument as 8036 (fetch 403 raises before cache read; stale value unobserved)
- 8044 tools/mutmut_silence_watchdog.py:229: same self_test stale-cache fixture argument as 8036 (fetch 403 raises before cache read; stale value unobserved)
- 8045 tools/mutmut_silence_watchdog.py:230: same self_test stale-cache fixture argument as 8036 (fetch 403 raises before cache read; stale value unobserved)
- 8046 tools/mutmut_silence_watchdog.py:230: same self_test stale-cache fixture argument as 8036 (fetch 403 raises before cache read; stale value unobserved)
- 8047 tools/mutmut_silence_watchdog.py:230: same self_test stale-cache fixture argument as 8036 (fetch 403 raises before cache read; stale value unobserved)

## Run 51921921908 group3 killed (38) + equivalent (35)

Proof run 51921921908 group3 (shards 24-31) survivors: 73 =
38 killed + 35 equivalent. The 38 killable survivors below
are killed by the test_kill_207_g3_* exact tests (each mutant
applied alone red against its test, green unmutated, lane
G3-KILL); mutant ids and lines are that run's triage rows.
The 35 equivalents are the 30 triage equivalents plus
needs-decision 4579, 6752, 8029, 8032 resolved equivalent on
exact-diff evidence plus 2415 corrected from killable; their
proof rows are owned by the equivalents section (PR #403,
29 ids) and the earlier sections above (746, 3194, 3375,
5170, 5205, 5440) and are not repeated here. Shard26 untested
mutants are not claimed here.

Equivalent ids (35): 746, 899, 1517, 2415, 2602, 2603, 2604, 3194, 3375, 4579, 4733, 4914, 5164, 5170, 5205, 5440, 5542, 5629, 5633, 5918, 5922, 6259, 6298, 6338, 6525, 6581, 6583, 6585, 6590, 6752, 6759, 7417, 8028, 8029, 8032

- 5327 tools/governance_gate.py:383
- 5754 tools/governance_gate.py:730
- 6587 tools/governance_gate.py:1340
- 6588 tools/governance_gate.py:1340
- 6593 tools/governance_gate.py:1342
- 7368 tools/mutmut_grafana.py:255
- 7369 tools/mutmut_grafana.py:255
- 7413 tools/mutmut_grafana.py:283
- 7414 tools/mutmut_grafana.py:283
- 7418 tools/mutmut_grafana.py:287
- 7465 tools/mutmut_grafana.py:345
- 7466 tools/mutmut_grafana.py:346
- 7467 tools/mutmut_grafana.py:350
- 7504 tools/mutmut_grafana.py:383
- 7537 tools/mutmut_grafana.py:412
- 7538 tools/mutmut_grafana.py:412
- 7539 tools/mutmut_grafana.py:412
- 7540 tools/mutmut_grafana.py:412
- 7541 tools/mutmut_grafana.py:412
- 7542 tools/mutmut_grafana.py:412
- 7543 tools/mutmut_grafana.py:412
- 7544 tools/mutmut_grafana.py:412
- 7548 tools/mutmut_grafana.py:415
- 7549 tools/mutmut_grafana.py:415
- 7552 tools/mutmut_grafana.py:415
- 7553 tools/mutmut_grafana.py:415
- 7682 tools/mutmut_grafana.py:541
- 7683 tools/mutmut_grafana.py:541
- 7754 tools/mutmut_grafana.py:608
- 7850 tools/mutmut_silence_watchdog.py:92
- 7851 tools/mutmut_silence_watchdog.py:92
- 7861 tools/mutmut_silence_watchdog.py:96
- 7862 tools/mutmut_silence_watchdog.py:96
- 7934 tools/mutmut_silence_watchdog.py:154
- 7935 tools/mutmut_silence_watchdog.py:154
- 7974 tools/mutmut_silence_watchdog.py:186
- 7977 tools/mutmut_silence_watchdog.py:188
- 8075 tools/mutmut_silence_watchdog.py:249

## Run 51921921908 preflight partition closure (2)

FTLC-first preflight partition check (2026-12-26) over the
merged kill lanes: 247 survivors (group0 88 + group1 86 +
group3 73) = 140 documented killed (57 + 45 + 38) + 105
equivalent (97 triage + corrections 2352/3026/3535/2415 +
needs-decision 4579/6752/8029/8032) + 2 in no merged
section. Both verified on exact diffs: 5115 killable
survived substring asserts (the XX-wrapped REJECT text
still contains the asserted substring), killed by the
exact whole-line assert in
test_kill_207_preflight_partition_closure_exact; 7314
needs-decision (tail_peek `and` to `or`) is killed by
test_kill207_grafana_tail_peek_boundaries (max_bytes ==
size: the mutant cuts the partial last line at EOF),
documented here so the partition is exact: 247 = 142
killed + 105 equivalent. Shard26 16 owned untested and
group2 (baseline failure, no mutant results) remain owed
to the fresh proof, not claimed here.

- 5115 mutmut_merge.py:240
- 7314 tools/mutmut_grafana.py:167

## Run 51969568699 subset smoke survivors (16)

Subset smoke run 51969568699 on main `415438a3`, shards 0+1
of 32, `resume=false`, universe 8176 (prior proof universe
8092; code added since shifted mutant ids, so ids below are
this run's, mapped by exact diff enumeration against the
terminal comment 8097652692 on #207 and the Grafana record):
shard 0 killed 242 survived 12, shard 1 killed 245 survived
4, guards PASS (heartbeat verdict pass, surface gap max 64s,
checkpoint fails 0). The 16 survivors partition exact:

16 = 3 killed + 13 equivalent

Every row is machine-readable: id, file:line, exact diff,
individual result and evidence token, exact-matched by
`test_kill_207_smoke_51969568699_partition_exact` (prose
after `--` is explanation only, never the proof; a
prose-only, altered-diff, altered-evidence or
swapped-result row rejects by name).

### Killed (3)

Killed by `test_kill_207_smoke_51969568699_grafana_survivors_exact`
(each mutant applied alone red against that test, green
unmutated; the partition test was red by name on the base
doc):

- 8411 tools/mutmut_grafana.py:865 diff=`continue`->`break` result=killed evidence=test_kill_207_smoke_51969568699_grafana_survivors_exact:red-alone -- watchdog repeat-suppression skipped later groups' first alarm
- 8617 tools/mutmut_grafana.py:1088 diff=`>= deadline_s`->`> deadline_s` result=killed evidence=test_kill_207_smoke_51969568699_grafana_survivors_exact:red-alone -- push-deadline re-raised the original reject at exactly the deadline
- 8641 tools/mutmut_grafana.py:1121 diff=`remaining = deadline_s - (`->`remaining = deadline_s + (` result=killed evidence=test_kill_207_smoke_51969568699_grafana_survivors_exact:red-alone -- pending-futures wait stretched past the deadline

### Equivalent (13)

Proven individually against each exact diff; governance
rows additionally differential-probed original vs mutant
applied alone (identical output, incl. a no-owner-id fixture
for 5418), 3121 differential-probed through `gh_get`.

- 2468 clean/log_agent.py:1879 diff=`"kind"`->`"XXkindXX"` result=equivalent evidence=proof:unread-dict-key -- structural reads only `a["detail"]`, report kind comes from the found key
- 2469 clean/log_agent.py:1879 diff=`"heartbeat-gap"`->`"XXheartbeat-gapXX"` result=equivalent evidence=proof:unread-dict-value -- the value is never read, kind comes from the found key
- 2470 clean/log_agent.py:1879 diff=`"source"`->`"XXsourceXX"` result=equivalent evidence=proof:unread-dict-key -- the value is never read, source comes from the source name
- 3121 clean/log_agent.py:2200 diff=`"x-ratelimit-reset", ""`->`"x-ratelimit-reset", "XXXX"` result=equivalent evidence=differential-probe:identical -- only `reset.isdigit()` reads it and XXXX is not digits, same 60s fallthrough
- 3780 clean/log_agent.py:2711 diff=`range(13)`->`range(14)` result=equivalent evidence=proof:unreachable-iteration -- `attempt == 12` breaks unconditionally, a fourteenth iteration is unreachable
- 4007 clean/log_agent.py:2808 diff=`hb_stream > 0`->`hb_stream >= 0` result=equivalent evidence=proof:clause-already-decides -- hb_stream 0 means no heartbeat line, so heartbeat_stats stale is true and the not-stale clause already decides identically
- 5418 tools/governance_gate.py:481 diff=`else ""`->`else "XXXX"` result=equivalent evidence=differential-probe:identical -- entry compared to the expected policy UUID, both differ, same governance-token-registry-missing, keys unchanged
- 5675 tools/governance_gate.py:673 diff=`a.get("at") or ""`->`a.get("at") or "XXXX"` result=equivalent evidence=differential-probe:identical -- both defaults parse to None, same acting-reviewer exclusion
- 6022 tools/governance_gate.py:961 diff=`pr.get("body") or ""`->`pr.get("body") or "XXXX"` result=equivalent evidence=differential-probe:identical -- no field line matches XXXX, `_field` returns None either way
- 6025 tools/governance_gate.py:961 diff=`"Red evidence") or ""`->`"Red evidence") or "XXXX"` result=equivalent evidence=differential-probe:identical -- the red-evidence regex alternatives none match XXXX, so governance-tdd-red-evidence-unreal fires either way
- 6298 tools/governance_gate.py:1153 diff=`value or ""`->`value or "XXXX"` result=equivalent evidence=differential-probe:identical -- XXXX cannot satisfy the verified-advancing fullmatch, returns False identically
- 6342 tools/governance_gate.py:1185 diff=`value or ""`->`value or "XXXX"` result=equivalent evidence=differential-probe:identical -- XXXX cannot satisfy the read-full fullmatch, returns False identically
- 6710 tools/governance_gate.py:1473 diff=`run.get("updated_at") or ""`->`run.get("updated_at") or "XXXX"` result=equivalent evidence=differential-probe:identical -- both defaults parse to None, run skipped identically

Re-enumerated after merging main `a2f9f157` (stronger diag
PR #414): rows above carry the new-head ids. Local
coverage enumeration (mutmut 2.5.1, runner-identical
baseline, 287 passed) totals 9302; calibrated against the
smoke run (local 8181 vs runner 8176, the same 5 local-only
mutants in unchanged files, offset +4 preserved for every
row), the fresh-proof universe is 9297 (9201 + 96 new
covered grafana mutants from the stronger diag; every other
file's mutant count identical, so the 13 equivalent ids
are unchanged). Killed ids move 8315 -> 8411,
8521 -> 8617, 8545 -> 8641, lines 758 -> 865,
981 -> 1088, 1014 -> 1121, exact diffs re-verified against
mutmut's own mutation and each mutant applied alone red
against the kill test on the merged head.

No closing keywords; #207 closes only on the fresh exact
proof. Shards 2-31 survivors, if any, surface only in that
proof and are not claimed here.

## Run 51991224147 subset smoke survivors (37)

Subset smoke run 51991224147 on main `0a99ebb1`, shards 0+1
of 32, `resume=false`, universe 9296 exact from the run
checkpoint caches (`mutmut-checkpoint-32-0/1`, meta run
51991224147 head `0a99ebb1`): shard 0 killed 275 survived
21, shard 1 killed 287 survived 16, suspicious/timeout 0,
baselines exit 0 (287 passed each), GRAFANA-PROVE
surface=5 deep=10, HEARTBEAT-VERDICT hb_max_gap_s=61/63
verdict=pass, exit 2 survivors only, terminal comment
8101639154 on #207. Exact diffs below are enumerated from
those caches (id, file, line, index) through mutmut 2.5.1
mutation, not from local enumeration: local coverage
enumeration totals 9302, six local-only mutants (log_agent
338 x2, 813 x2; grafana 79, 1137) shift local ids, so the
earlier universe-9297 calibration is superseded by the
runner-exact 9296. The 13 equivalents from run 51969568699
recur exact; the 24 new survivors are all in
tools/mutmut_grafana.py diag code. The 37 partition exact:

37 = 22 killed + 15 equivalent

Every row is machine-readable: id, file:line, exact diff,
individual result and evidence token, exact-matched by
`test_kill_207_smoke_51991224147_partition_exact` (prose
after `--` is explanation only, never the proof; a
prose-only, altered-diff, altered-evidence or
swapped-result row rejects by name). The partition gate
itself is a static exact-match fixture over these rows; run
provenance is the terminal comment and checkpoint-cache
enumeration above, and the killed/equivalent evidence is the
red-alone and differential-probe execution recorded here,
not a re-run of the smoke inside the gate. PR #415 (diag
worker-liveness) merged first (main 24cf0a1f); this branch
rebased onto that head and rows below carry re-enumerated
new-head ids/lines (local coverage enumeration 9360 on the
merged head, baseline 290 passed, calibrated by the same
six local-only mutants as the smoke run, predicted runner
universe 9354; exact diffs re-verified against mutmut
mutation on the merged head, each killed mutant applied
alone red again). Smoke ids move 7447->7470, 7448->7471,
7496->7519, 7542->7565, 7543->7566, 7622->7645,
7623->7646, 7800->7862, 7847->7903, 7848->7904,
7849->7905, 7850->7906, 7907->7963, 7908->7964,
7909->7965, 8016->8072, 8019->8075, 8098->8154,
8178->8236, 8264->8322, 8299->8357; 7261, 7263, 7304 and
the 13 recurring equivalents are unchanged.

### Killed (22)

Killed by `test_kill_207_smoke_51991224147_grafana_survivors_exact`
(each mutant applied alone red against that test, green
unmutated; the partition test was red by name on the base
doc):

- 7261 tools/mutmut_grafana.py:65 diff=`DIAG_BUDGET_MS = 4000`->`DIAG_BUDGET_MS = 4001` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- named diag budget default exact
- 7263 tools/mutmut_grafana.py:66 diff=`DIAG_STALL_S = 180`->`DIAG_STALL_S = 181` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- named diag stall bound exact
- 7304 tools/mutmut_grafana.py:97 diff=`shard.get('state', 'ok')`->`shard.get('state', 'XXokXX')` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- stateless shard token defaults state=ok
- 7470 tools/mutmut_grafana.py:185 diff=`cleaned[:24]`->`cleaned[:25]` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- safe name truncates at exactly 24
- 7471 tools/mutmut_grafana.py:185 diff=`or "unknown"`->`or "XXunknownXX"` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- empty safe name is unknown exact
- 7565 tools/mutmut_grafana.py:249 diff=`else -1`->`else +1` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- unknown-CPU other ranks after known-CPU other
- 7645 tools/mutmut_grafana.py:280 diff=`reason_key='checkpoint'`->`reason_key='XXcheckpointXX'` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- missing duration names the checkpoint reason
- 7646 tools/mutmut_grafana.py:280 diff=`default='no-checkpoint-yet'`->`default='XXno-checkpoint-yetXX'` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- missing duration with no reason names no-checkpoint-yet
- 7862 tools/mutmut_grafana.py:451 diff=`"mutmut" in cmdline`->`"XXmutmutXX" in cmdline` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- mutmut cmdline outside a shard dir is ours
- 7903 tools/mutmut_grafana.py:481 diff=`values[3] + values[4]`->`values[4] + values[4]` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- cpu idle+iowait exact
- 7904 tools/mutmut_grafana.py:481 diff=`values[3] + values[4]`->`values[3] - values[4]` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- cpu idle+iowait exact
- 7905 tools/mutmut_grafana.py:481 diff=`values[3] + values[4]`->`values[3] + values[5]` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- cpu idle+iowait exact
- 7906 tools/mutmut_grafana.py:481 diff=`cpu[parts[0]] = [sum(values),`->`cpu[parts[0]] = None` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- cpu sample is the total/idle pair, never None
- 7963 tools/mutmut_grafana.py:514 diff=`sample["load5"] = float(load[1])`->`sample["XXload5XX"] = float(load[1])` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- load5 sampled under its exact key
- 7964 tools/mutmut_grafana.py:514 diff=`sample["load5"] = float(load[1])`->`sample["load5"] = float(load[2])` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- load5 is the second loadavg value, not load15
- 7965 tools/mutmut_grafana.py:514 diff=`sample["load5"] = float(load[1])`->`sample["load5"] = None` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- load5 sampled numeric, never None
- 8072 tools/mutmut_grafana.py:609 diff=`budget_ms / 1000.0`->`budget_ms / 1001.0` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- diag deadline is budget_ms/1000 exact at the boundary
- 8075 tools/mutmut_grafana.py:610 diff=`os.environ.get("MUTMUT_DIAG_PROC_ROOT", "/proc")`->`os.environ.get("MUTMUT_DIAG_PROC_ROOT", "XX/procXX")` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- default proc root is /proc exact
- 8154 tools/mutmut_grafana.py:673 diff=`(launched or terminal)`->`(launched and terminal)` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- launched non-terminal missing cache names sampler-unavailable counts
- 8236 tools/mutmut_grafana.py:739 diff=`age > stall_s`->`age >= stall_s` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- progress age exactly stall_s is not stalled
- 8322 tools/mutmut_grafana.py:803 diff=`f"{backlog_lines}+"`->`f"XX{backlog_lines}+XX"` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- truncated backlog token is digits-plus exact
- 8357 tools/mutmut_grafana.py:835 diff=`f"{tmp_bytes}+"`->`f"XX{tmp_bytes}+XX"` result=killed evidence=test_kill_207_smoke_51991224147_grafana_survivors_exact:red-alone -- truncated tmp token is digits-plus exact

### Equivalent (15)

The first 13 recur exact from run 51969568699 with their
proofs unchanged. 7519 and 7566 are proven individually
against each exact diff and differential-probed original
vs mutant applied alone (identical diag output over
ram-missing and known/unknown-CPU ranking fixtures):
7519 only ram_text[0..2] are ever read, so a fourth copy
is unobservable; 7566 known CPU is never negative
(_diag_proc_cpu returns >= 0 or None), so unknown rank key
1 vs 2 both sort after every known key <= 0 and tie-break
identically among unknowns.

- 2468 clean/log_agent.py:1879 diff=`"kind"`->`"XXkindXX"` result=equivalent evidence=proof:unread-dict-key -- structural reads only `a["detail"]`, report kind comes from the found key
- 2469 clean/log_agent.py:1879 diff=`"heartbeat-gap"`->`"XXheartbeat-gapXX"` result=equivalent evidence=proof:unread-dict-value -- the value is never read, kind comes from the found key
- 2470 clean/log_agent.py:1879 diff=`"source"`->`"XXsourceXX"` result=equivalent evidence=proof:unread-dict-key -- the value is never read, source comes from the source name
- 3121 clean/log_agent.py:2200 diff=`"x-ratelimit-reset", ""`->`"x-ratelimit-reset", "XXXX"` result=equivalent evidence=differential-probe:identical -- only `reset.isdigit()` reads it and XXXX is not digits, same 60s fallthrough
- 3780 clean/log_agent.py:2711 diff=`range(13)`->`range(14)` result=equivalent evidence=proof:unreachable-iteration -- `attempt == 12` breaks unconditionally, a fourteenth iteration is unreachable
- 4007 clean/log_agent.py:2808 diff=`hb_stream > 0`->`hb_stream >= 0` result=equivalent evidence=proof:clause-already-decides -- hb_stream 0 means no heartbeat line, so heartbeat_stats stale is true and the not-stale clause already decides identically
- 5418 tools/governance_gate.py:481 diff=`else ""`->`else "XXXX"` result=equivalent evidence=differential-probe:identical -- entry compared to the expected policy UUID, both differ, same governance-token-registry-missing, keys unchanged
- 5675 tools/governance_gate.py:673 diff=`a.get("at") or ""`->`a.get("at") or "XXXX"` result=equivalent evidence=differential-probe:identical -- both defaults parse to None, same acting-reviewer exclusion
- 6022 tools/governance_gate.py:961 diff=`pr.get("body") or ""`->`pr.get("body") or "XXXX"` result=equivalent evidence=differential-probe:identical -- no field line matches XXXX, `_field` returns None either way
- 6025 tools/governance_gate.py:961 diff=`"Red evidence") or ""`->`"Red evidence") or "XXXX"` result=equivalent evidence=differential-probe:identical -- the red-evidence regex alternatives none match XXXX, so governance-tdd-red-evidence-unreal fires either way
- 6298 tools/governance_gate.py:1153 diff=`value or ""`->`value or "XXXX"` result=equivalent evidence=differential-probe:identical -- XXXX cannot satisfy the verified-advancing fullmatch, returns False identically
- 6342 tools/governance_gate.py:1185 diff=`value or ""`->`value or "XXXX"` result=equivalent evidence=differential-probe:identical -- XXXX cannot satisfy the read-full fullmatch, returns False identically
- 6710 tools/governance_gate.py:1473 diff=`run.get("updated_at") or ""`->`run.get("updated_at") or "XXXX"` result=equivalent evidence=differential-probe:identical -- both defaults parse to None, run skipped identically
- 7519 tools/mutmut_grafana.py:217 diff=`[_diag_unavail(sample, "ram")] * 3`->`[_diag_unavail(sample, "ram")] * 4` result=equivalent evidence=differential-probe:identical -- only ram_text[0], [1], [2] are read, the fourth copy is unobservable
- 7566 tools/mutmut_grafana.py:249 diff=`else -1`->`else -2` result=equivalent evidence=differential-probe:identical -- known CPU >= 0 gives rank key <= 0, unknown key 1 or 2 both sort after, unknown tie-break unchanged

No closing keywords; #207 closes only on the fresh exact
proof. Shards 2-31 survivors, if any, surface only in that
proof and are not claimed here.

## Run 52009530632 subset smoke survivors (22)

Subset smoke run 52009530632 on main `b7064bd0`, shards 0+1
of 32, `resume=false`, universe 9354 exact both shards:
shard 0 killed 297 survived 17 skipped 9040, shard 1
killed 281 survived 5 skipped 9068, suspicious/timeout 0,
baselines exit 0 (290 passed each), GRAFANA-PROVE
surface=5 deep=10, HEARTBEAT-VERDICT hb_max_gap_s=61/64
verdict=pass, exit 2 survivors only, terminal comment
8104518537 on #207, full mutmut job log 160808678882 read
(1006 lines). Exact diffs below are enumerated through
mutmut 2.5.1 mutation on main `b7064bd0`: local coverage
enumeration totals 9360 (baseline 290 passed), calibrated
by the same six local-only mutants as run 51991224147
(log_agent 338 x2, 813 x2; grafana 79, 1137) to the
runner-exact universe 9354, grafana ids offset +5 past
line 79 and log_agent/governance ids offset +4, with
shard ownership (mutant line_index mod 32) confirming
every survivor id against its shard. The 13 equivalents
from run 51969568699 recur exact; equivalents 7519/7566
from run 51991224147 did not survive. The 9 new survivors
are all in tools/mutmut_grafana.py diag code (shard 0:
7431, 7432, 7669, 8232, 8319, 8320; shard 1: 7535, 7686,
7687). The 22 partition exact:

22 = 8 killed + 14 equivalent

Every row is machine-readable: id, file:line, exact diff,
individual result and evidence token, exact-matched by
`test_kill_207_smoke_52009530632_partition_exact` (prose
after `--` is explanation only, never the proof; a
prose-only, altered-diff, altered-evidence or
swapped-result row rejects by name). The gate also binds
the rows outside this doc: each old-side diff fragment
must sit on its exact cited source line (a stale row
rejects when source moves), the shard counts must sum to
the 9354 universe and 22 survivors, and the live-log
record docs/live-log-records/52009530632.md must carry
the same survivor id set with liveness claimed only for
diag-bearing checks. Run provenance is the terminal
comment and full job log above, and the
killed/equivalent evidence is the red-alone and
differential-probe execution recorded here; the gate
does not re-run the smoke, and exact
identity/interleaving/accounting/challenge proof remains
owed with the fresh exact proof.

### Killed (8)

Killed by `test_kill_207_smoke_52009530632_grafana_survivors_exact`
(each mutant applied alone red against that test, green
unmutated; the partition test was red by name on the base
doc):

- 7431 tools/mutmut_grafana.py:161 diff=`sample.get("clk_tck", 100)`->`sample.get("XXclk_tckXX", 100)` result=killed evidence=test_kill_207_smoke_52009530632_grafana_survivors_exact:red-alone -- sampled clk_tck 50 gives proc CPU 20.0 exact, never the 100 default
- 7432 tools/mutmut_grafana.py:161 diff=`sample.get("clk_tck", 100)`->`sample.get("clk_tck", 101)` result=killed evidence=test_kill_207_smoke_52009530632_grafana_survivors_exact:red-alone -- missing clk_tck defaults to 100 exact, proc CPU 10.0
- 7669 tools/mutmut_grafana.py:289 diff=`+ " backlog_bytes=" + rest`->`+ "XX backlog_bytes=XX" + rest` result=killed evidence=test_kill_207_smoke_52009530632_grafana_survivors_exact:red-alone -- line-bound rebuild keeps backlog_bytes token exact
- 7686 tools/mutmut_grafana.py:322 diff=`busy_ms = max(0, min(250, int(`->`busy_ms = max(1, min(250, int(` result=killed evidence=test_kill_207_smoke_52009530632_grafana_survivors_exact:red-alone -- past-deadline busy_timeout is 0 exact at the issued PRAGMA
- 7687 tools/mutmut_grafana.py:322 diff=`busy_ms = max(0, min(250, int(`->`busy_ms = max(0, min(251, int(` result=killed evidence=test_kill_207_smoke_52009530632_grafana_survivors_exact:red-alone -- busy_timeout cap is 250 exact at the issued PRAGMA
- 8232 tools/mutmut_grafana.py:708 diff=`row["worker_age_s"] = (`->`row["worker_age_s"] = None` result=killed evidence=test_kill_207_smoke_52009530632_grafana_survivors_exact:red-alone -- worker age sampled exact seconds (assignment spans 708-712, mutant line 712), token alive:111:600
- 8319 tools/mutmut_grafana.py:776 diff=`sample["backlog_bytes"] = backlog_bytes`->`sample["XXbacklog_bytesXX"] = backlog_bytes` result=killed evidence=test_kill_207_smoke_52009530632_grafana_survivors_exact:red-alone -- backlog_bytes sampled under its exact key
- 8320 tools/mutmut_grafana.py:776 diff=`sample["backlog_bytes"] = backlog_bytes`->`sample["backlog_bytes"] = None` result=killed evidence=test_kill_207_smoke_52009530632_grafana_survivors_exact:red-alone -- backlog_bytes sampled numeric exact, never None

### Equivalent (14)

The first 13 recur exact from run 51969568699 with their
proofs unchanged. 7535 is proven individually against its
exact diff and differential-probed original vs mutant
applied alone (identical diag output over procs-missing,
procs-empty and procs-present fixtures): only our[0..3]
are ever read, so a fifth copy is unobservable.

- 2468 clean/log_agent.py:1879 diff=`"kind"`->`"XXkindXX"` result=equivalent evidence=proof:unread-dict-key -- structural reads only `a["detail"]`, report kind comes from the found key
- 2469 clean/log_agent.py:1879 diff=`"heartbeat-gap"`->`"XXheartbeat-gapXX"` result=equivalent evidence=proof:unread-dict-value -- the value is never read, kind comes from the found key
- 2470 clean/log_agent.py:1879 diff=`"source"`->`"XXsourceXX"` result=equivalent evidence=proof:unread-dict-key -- the value is never read, source comes from the source name
- 3121 clean/log_agent.py:2200 diff=`"x-ratelimit-reset", ""`->`"x-ratelimit-reset", "XXXX"` result=equivalent evidence=differential-probe:identical -- only `reset.isdigit()` reads it and XXXX is not digits, same 60s fallthrough
- 3780 clean/log_agent.py:2711 diff=`range(13)`->`range(14)` result=equivalent evidence=proof:unreachable-iteration -- `attempt == 12` breaks unconditionally, a fourteenth iteration is unreachable
- 4007 clean/log_agent.py:2808 diff=`hb_stream > 0`->`hb_stream >= 0` result=equivalent evidence=proof:clause-already-decides -- hb_stream 0 means no heartbeat line, so heartbeat_stats stale is true and the not-stale clause already decides identically
- 5418 tools/governance_gate.py:481 diff=`else ""`->`else "XXXX"` result=equivalent evidence=differential-probe:identical -- entry compared to the expected policy UUID, both differ, same governance-token-registry-missing, keys unchanged
- 5675 tools/governance_gate.py:673 diff=`a.get("at") or ""`->`a.get("at") or "XXXX"` result=equivalent evidence=differential-probe:identical -- both defaults parse to None, same acting-reviewer exclusion
- 6022 tools/governance_gate.py:961 diff=`pr.get("body") or ""`->`pr.get("body") or "XXXX"` result=equivalent evidence=differential-probe:identical -- no field line matches XXXX, `_field` returns None either way
- 6025 tools/governance_gate.py:961 diff=`"Red evidence") or ""`->`"Red evidence") or "XXXX"` result=equivalent evidence=differential-probe:identical -- the red-evidence regex alternatives none match XXXX, so governance-tdd-red-evidence-unreal fires either way
- 6298 tools/governance_gate.py:1153 diff=`value or ""`->`value or "XXXX"` result=equivalent evidence=differential-probe:identical -- XXXX cannot satisfy the verified-advancing fullmatch, returns False identically
- 6342 tools/governance_gate.py:1185 diff=`value or ""`->`value or "XXXX"` result=equivalent evidence=differential-probe:identical -- XXXX cannot satisfy the read-full fullmatch, returns False identically
- 6710 tools/governance_gate.py:1473 diff=`run.get("updated_at") or ""`->`run.get("updated_at") or "XXXX"` result=equivalent evidence=differential-probe:identical -- both defaults parse to None, run skipped identically
- 7535 tools/mutmut_grafana.py:226 diff=`our = [_diag_unavail(sample, "procs")] * 4`->`our = [_diag_unavail(sample, "procs")] * 5` result=equivalent evidence=differential-probe:identical -- only our[0], [1], [2], [3] are read, the fifth copy is unobservable

No closing keywords; #207 closes only on the fresh exact
proof. Shards 2-31 survivors, if any, surface only in that
proof and are not claimed here.

## Run 52023241288 lane graf-a (133 = 103 killed + 30 equivalent)

Exact diffs reconstructed from checkpoint caches (mutmut==2.5.1 get_unified_diff), main a51777bb. Killed rows: each mutant applied alone is red against the lane tests (test_kill_207_proof52023241288_graf_a_*), green unmutated. Equivalent rows: proof sketch per row. g2 post-checkpoint 9 survivor ids are unrecoverable and not claimed in any lane.

- 7267 tools/mutmut_grafana.py:68 diff=`DIAG_TMP_ENTRY_CAP = 20000`->`DIAG_TMP_ENTRY_CAP = 20001` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7269 tools/mutmut_grafana.py:69 diff=`DIAG_BACKLOG_SCAN_BYTES = 262144`->`DIAG_BACKLOG_SCAN_BYTES = 262145` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7273 tools/mutmut_grafana.py:72 diff=`def _diag_reason(sample, key, default="missing"):`->`def _diag_reason(sample, key, default="XXmissingXX"):` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7287 tools/mutmut_grafana.py:89 diff=`_diag_unavail(sample, f"shard{sid}-age",`->`_diag_unavail(sample, f"XXshard{sid}-ageXX",` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7288 tools/mutmut_grafana.py:90 diff=`"out-missing"))`->`"XXout-missingXX"))` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7291 tools/mutmut_grafana.py:91 diff=`worker = shard.get("worker", "unavailable:worker-missing")`->`worker = shard.get("worker", "XXunavailable:worker-missingXX")` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7324 tools/mutmut_grafana.py:107 diff=`or sample["ts"] - prev_ts <= 0:`->`or sample["ts"] - prev_ts <= 1:` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7325 tools/mutmut_grafana.py:107 diff=`if prev_done is None or prev_ts is None \`->`if prev_done is None and prev_ts is None \` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7389 tools/mutmut_grafana.py:145 diff=`for name in sorted(cpu, key=lambda n: int(n[3:]))[:32]:`->`for name in sorted(cpu, key=lambda n: int(n[3:]))[:33]:` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7416 tools/mutmut_grafana.py:153 diff=`1 - (cur[1] - old[1]) / (cur[0] - old[0]))))`->`1 - (cur[1] - old[1]) / (cur[0] + old[0]))))` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7421 tools/mutmut_grafana.py:155 diff=`return ",".join(parts) or "unavailable:cpu-empty"`->`return ",".join(parts) or "XXunavailable:cpu-emptyXX"` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7429 tools/mutmut_grafana.py:159 diff=`if prev_ts is None or sample["ts"] - prev_ts <= 0:`->`if prev_ts is None or sample["ts"] - prev_ts <= 1:` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7444 tools/mutmut_grafana.py:167 diff=`if started is not None and started >= prev_ts:`->`if started is not None and started > prev_ts:` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7455 tools/mutmut_grafana.py:179 diff=`delta = proc["ticks"] - proc["prev_ticks"]`->`delta = proc["ticks"] + proc["prev_ticks"]` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7466 tools/mutmut_grafana.py:183 diff=`cleaned = "".join(c if c.isalnum() or c in "_.-" else "_"`->`cleaned = "".join(c if c.isalnum() or c in "XX_.-XX" else "_"` result=equivalent evidence=proof -- X is alphanumeric, char-set addition changes no cleaned output
- 7497 tools/mutmut_grafana.py:208 diff=`+ ([f"shard-stalled:{','.join(stalled)}"]`->`+ ([f"shard-stalled:{'XX,XX'.join(stalled)}"]` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7519 tools/mutmut_grafana.py:217 diff=`ram_text = [_diag_unavail(sample, "ram")] * 3`->`ram_text = [_diag_unavail(sample, "ram")] * 4` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 7525 tools/mutmut_grafana.py:223 diff=`f"{100.0 * ram_used / ram_total:.0f}"]`->`f"{101.0 * ram_used / ram_total:.0f}"]` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7556 tools/mutmut_grafana.py:240 diff=`for s in "RSDZ"}`->`for s in "XXRSDZXX"}` result=equivalent evidence=proof -- proc state counts read only RSDZ keys; X count is never read
- 7566 tools/mutmut_grafana.py:249 diff=`else -1),`->`else -2),` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 7571 tools/mutmut_grafana.py:251 diff=`_diag_safe_name(p["name"])))[:3]`->`_diag_safe_name(p["name"])))[:4]` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7600 tools/mutmut_grafana.py:266 diff=`f"swap_used_bytes={_diag_field(sample, 'swap_used_bytes', reason_key='swap')} "`->`f"swap_used_bytes={_diag_field(sample, 'swap_used_bytes', reason_key='XXswapXX')} "` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7603 tools/mutmut_grafana.py:267 diff=`f"swap_total_bytes={_diag_field(sample, 'swap_total_bytes', reason_key='swap')} "`->`f"swap_total_bytes={_diag_field(sample, 'swap_total_bytes', reason_key='XXswapXX')} "` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7611 tools/mutmut_grafana.py:269 diff=`f"load5={_diag_field(sample, 'load5', '{:.2f}', 'load')} "`->`f"load5={_diag_field(sample, 'load5', '{:.2f}', 'XXloadXX')} "` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7615 tools/mutmut_grafana.py:270 diff=`f"load15={_diag_field(sample, 'load15', '{:.2f}', 'load')} "`->`f"load15={_diag_field(sample, 'load15', '{:.2f}', 'XXloadXX')} "` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7629 tools/mutmut_grafana.py:275 diff=`f"backlog_lines={_diag_field(sample, 'backlog_lines', '{}', 'backlog')} "`->`f"backlog_lines={_diag_field(sample, 'backlog_lines', '{}', 'XXbacklogXX')} "` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7635 tools/mutmut_grafana.py:277 diff=`f"push_fails={sample.get('push_fails', 0)} "`->`f"push_fails={sample.get('push_fails', 1)} "` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7638 tools/mutmut_grafana.py:278 diff=`f"checkpoint_state={sample.get('checkpoint_state', 'idle')} "`->`f"checkpoint_state={sample.get('checkpoint_state', 'XXidleXX')} "` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7642 tools/mutmut_grafana.py:279 diff=`f"checkpoint_age_s={_diag_field(sample, 'checkpoint_age_s', reason_key='checkpoint', default='no-checkpoint-yet')} "`->`f"checkpoint_age_s={_diag_field(sample, 'checkpoint_age_s', reason_key='checkpoint', default='XXno-checkpoint-yetXX')} "` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7656 tools/mutmut_grafana.py:283 diff=`f"cache_bytes={_diag_field(sample, 'cache_bytes', reason_key='cache')} "`->`f"cache_bytes={_diag_field(sample, 'cache_bytes', reason_key='XXcacheXX')} "` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7661 tools/mutmut_grafana.py:285 diff=`if len(line) > DIAG_LINE_MAX:`->`if len(line) >= DIAG_LINE_MAX:` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7675 tools/mutmut_grafana.py:311 diff=`if deadline is not None and time.monotonic() >= deadline:`->`if deadline is not None and time.monotonic() > deadline:` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7681 tools/mutmut_grafana.py:316 diff=`con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)`->`con = sqlite3.connect(f"file:{path}?mode=ro", uri=False)` result=equivalent evidence=proof -- sqlite3 file:...?mode=ro URI opens read-only with uri=False too, verified
- 7683 tools/mutmut_grafana.py:318 diff=`busy_ms = 250`->`busy_ms = 251` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7684 tools/mutmut_grafana.py:318 diff=`busy_ms = 250`->`busy_ms = None` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7690 tools/mutmut_grafana.py:323 diff=`(deadline - time.monotonic()) * 1000) + 1))`->`(deadline - time.monotonic()) * 1001) + 1))` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7735 tools/mutmut_grafana.py:348 diff=`name = status or "untested"`->`name = status or "XXuntestedXX"` result=equivalent evidence=proof -- XXuntestedXX falls into the same untested bucket as untested
- 7741 tools/mutmut_grafana.py:350 diff=`name = name.split("_", 1)[1]`->`name = name.split("_", 2)[1]` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7746 tools/mutmut_grafana.py:351 diff=`counts[name if name in counts else "untested"] += n`->`counts[name if name in counts else "untested"] = n` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7763 tools/mutmut_grafana.py:378 diff=`for i, token in enumerate(tokens[:-1]):`->`for i, token in enumerate(tokens[:-2]):` result=equivalent evidence=proof -- last token is the trailer; tokens[:-2] drops only an unread token
- 7772 tools/mutmut_grafana.py:382 diff=`for j in range(i + 2, len(tokens)):`->`for j in range(i - 2, len(tokens)):` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7789 tools/mutmut_grafana.py:393 diff=`for value in tokens[j + 1:]:`->`for value in tokens[j + 2:]:` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7803 tools/mutmut_grafana.py:414 diff=`stat_lines = ""`->`stat_lines = "XXXX"` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 7809 tools/mutmut_grafana.py:420 diff=`and time.monotonic() >= deadline:`->`and time.monotonic() > deadline:` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7815 tools/mutmut_grafana.py:423 diff=`continue`->`break` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7828 tools/mutmut_grafana.py:430 diff=`state = parts[0]`->`state = parts[1]` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7829 tools/mutmut_grafana.py:430 diff=`state = parts[0]`->`state = None` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7830 tools/mutmut_grafana.py:431 diff=`ticks = int(parts[11]) + int(parts[12])`->`ticks = int(parts[12]) + int(parts[12])` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7831 tools/mutmut_grafana.py:431 diff=`ticks = int(parts[11]) + int(parts[12])`->`ticks = int(parts[11]) - int(parts[12])` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7832 tools/mutmut_grafana.py:431 diff=`ticks = int(parts[11]) + int(parts[12])`->`ticks = int(parts[11]) + int(parts[13])` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7836 tools/mutmut_grafana.py:433 diff=`rss_bytes = 0`->`rss_bytes = 1` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7837 tools/mutmut_grafana.py:433 diff=`rss_bytes = 0`->`rss_bytes = None` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7839 tools/mutmut_grafana.py:435 diff=`if row.startswith("VmRSS:"):`->`if row.startswith("XXVmRSS:XX"):` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7841 tools/mutmut_grafana.py:436 diff=`rss_bytes = int(row.split()[1]) * 1024`->`rss_bytes = int(row.split()[1]) / 1024` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7842 tools/mutmut_grafana.py:436 diff=`rss_bytes = int(row.split()[1]) * 1024`->`rss_bytes = int(row.split()[1]) * 1025` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7847 tools/mutmut_grafana.py:439 diff=`"utf-8", "replace").replace(`->`"utf-8", "XXreplaceXX").replace(` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7853 tools/mutmut_grafana.py:444 diff=`cwd = ""`->`cwd = "XXXX"` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 7854 tools/mutmut_grafana.py:444 diff=`cwd = ""`->`cwd = None` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7855 tools/mutmut_grafana.py:446 diff=`continue`->`break` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7858 tools/mutmut_grafana.py:448 diff=`if cwd == d or cwd.startswith(d + "/")),`->`if cwd == d or cwd.startswith(d + "XX/XX")),` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7864 tools/mutmut_grafana.py:452 diff=`and "mutmut_grafana" not in cmdline)`->`and "XXmutmut_grafanaXX" not in cmdline)` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7871 tools/mutmut_grafana.py:453 diff=`proc = {"pid": int(entry), "name": name, "state": state,`->`proc = {"pid": int(entry), "name": name, "XXstateXX": state,` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7886 tools/mutmut_grafana.py:471 diff=`sample, deadline, ["cpu", "ram", "swap", "load"]):`->`sample, deadline, ["XXcpuXX", "ram", "swap", "load"]):` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7887 tools/mutmut_grafana.py:471 diff=`sample, deadline, ["cpu", "ram", "swap", "load"]):`->`sample, deadline, ["cpu", "XXramXX", "swap", "load"]):` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7888 tools/mutmut_grafana.py:471 diff=`sample, deadline, ["cpu", "ram", "swap", "load"]):`->`sample, deadline, ["cpu", "ram", "XXswapXX", "load"]):` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7908 tools/mutmut_grafana.py:483 diff=`raise ValueError("no cpu lines")`->`raise ValueError("XXno cpu linesXX")` result=equivalent evidence=proof -- error message is caught; only the exception type is observed
- 7915 tools/mutmut_grafana.py:487 diff=`failures.append("cpu")`->`failures.append("XXcpuXX")` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7917 tools/mutmut_grafana.py:489 diff=`sample, deadline, ["ram", "swap", "load"]):`->`sample, deadline, ["XXramXX", "swap", "load"]):` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7918 tools/mutmut_grafana.py:489 diff=`sample, deadline, ["ram", "swap", "load"]):`->`sample, deadline, ["ram", "XXswapXX", "load"]):` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7931 tools/mutmut_grafana.py:497 diff=`sample["ram_total_bytes"] = mem["MemTotal"]`->`sample["ram_total_bytes"] = None` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7937 tools/mutmut_grafana.py:500 diff=`sample["swap_total_bytes"] = mem["SwapTotal"]`->`sample["XXswap_total_bytesXX"] = mem["SwapTotal"]` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7939 tools/mutmut_grafana.py:500 diff=`sample["swap_total_bytes"] = mem["SwapTotal"]`->`sample["swap_total_bytes"] = None` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7940 tools/mutmut_grafana.py:501 diff=`sample["swap_used_bytes"] = (mem["SwapTotal"]`->`sample["XXswap_used_bytesXX"] = (mem["SwapTotal"]` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7942 tools/mutmut_grafana.py:502 diff=`- mem["SwapFree"])`->`+ mem["SwapFree"])` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7950 tools/mutmut_grafana.py:505 diff=`sample["unavailable"]["swap"] = "meminfo-incomplete"`->`sample["unavailable"]["XXswapXX"] = "meminfo-incomplete"` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7951 tools/mutmut_grafana.py:505 diff=`sample["unavailable"]["swap"] = "meminfo-incomplete"`->`sample["unavailable"]["swap"] = "XXmeminfo-incompleteXX"` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7953 tools/mutmut_grafana.py:506 diff=`failures.extend(["ram", "swap"])`->`failures.extend(["XXramXX", "swap"])` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7954 tools/mutmut_grafana.py:506 diff=`failures.extend(["ram", "swap"])`->`failures.extend(["ram", "XXswapXX"])` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7970 tools/mutmut_grafana.py:517 diff=`sample["unavailable"]["load"] = "loadavg-missing"`->`sample["unavailable"]["XXloadXX"] = "loadavg-missing"` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7971 tools/mutmut_grafana.py:517 diff=`sample["unavailable"]["load"] = "loadavg-missing"`->`sample["unavailable"]["load"] = "XXloadavg-missingXX"` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7973 tools/mutmut_grafana.py:518 diff=`failures.append("load")`->`failures.append("XXloadXX")` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7979 tools/mutmut_grafana.py:529 diff=`if time.monotonic() < deadline:`->`if time.monotonic() <= deadline:` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7984 tools/mutmut_grafana.py:542 diff=`tmp_bytes, entries, truncated, reason = 0, 0, False, None`->`tmp_bytes, entries, truncated, reason = 0, 1, False, None` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7987 tools/mutmut_grafana.py:544 diff=`if time.monotonic() >= deadline:`->`if time.monotonic() > deadline:` result=equivalent evidence=proof -- next monotonic deadline check catches the same expiry
- 7994 tools/mutmut_grafana.py:548 diff=`entries += 1`->`entries += 2` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7995 tools/mutmut_grafana.py:549 diff=`if time.monotonic() >= deadline:`->`if time.monotonic() > deadline:` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 7999 tools/mutmut_grafana.py:551 diff=`break`->`continue` result=equivalent evidence=proof -- continue re-checks the deadline and exits identically
- 8000 tools/mutmut_grafana.py:552 diff=`if entries > DIAG_TMP_ENTRY_CAP:`->`if entries >= DIAG_TMP_ENTRY_CAP:` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8002 tools/mutmut_grafana.py:553 diff=`truncated, reason = True, "cap"`->`truncated, reason = True, "XXcapXX"` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8004 tools/mutmut_grafana.py:554 diff=`break`->`continue` result=equivalent evidence=proof -- continue re-checks the deadline and exits identically
- 8007 tools/mutmut_grafana.py:561 diff=`break`->`continue` result=equivalent evidence=proof -- continue re-checks the deadline and exits identically
- 8009 tools/mutmut_grafana.py:562 diff=`if reason is None and time.monotonic() >= deadline:`->`if reason is None and time.monotonic() > deadline:` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8035 tools/mutmut_grafana.py:582 diff=`"push_fails": state.get("push_fails", 0),`->`"push_fails": state.get("push_fails", 1),` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8036 tools/mutmut_grafana.py:583 diff=`"checkpoint_state": "idle",`->`"XXcheckpoint_stateXX": "idle",` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8043 tools/mutmut_grafana.py:588 diff=`).split() or ["idle"])[0][:32]`->`).split() or ["XXidleXX"])[0][:32]` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8046 tools/mutmut_grafana.py:588 diff=`).split() or ["idle"])[0][:32]`->`).split() or ["idle"])[0][:33]` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8050 tools/mutmut_grafana.py:595 diff=`"MUTMUT_DIAG_STALL_S", str(DIAG_STALL_S)))`->`"XXMUTMUT_DIAG_STALL_SXX", str(DIAG_STALL_S)))` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8056 tools/mutmut_grafana.py:599 diff=`if budget_ms < 0 or stall_s < 0 or grace_s < 0:`->`if budget_ms < 0 or stall_s <= 0 or grace_s < 0:` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8057 tools/mutmut_grafana.py:599 diff=`if budget_ms < 0 or stall_s < 0 or grace_s < 0:`->`if budget_ms < 0 or stall_s < 1 or grace_s < 0:` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8061 tools/mutmut_grafana.py:600 diff=`raise ValueError("negative diag bound")`->`raise ValueError("XXnegative diag boundXX")` result=equivalent evidence=proof -- error message is caught; only the exception type is observed
- 8062 tools/mutmut_grafana.py:602 diff=`sample["shards"] = None`->`sample["XXshardsXX"] = None` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8063 tools/mutmut_grafana.py:602 diff=`sample["shards"] = None`->`sample["shards"] = ""` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8065 tools/mutmut_grafana.py:606 diff=`sample["sampler_ms"] = int(`->`sample["XXsampler_msXX"] = int(` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8066 tools/mutmut_grafana.py:607 diff=`(time.monotonic() - started) * 1000)`->`(time.monotonic() + started) * 1000)` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8067 tools/mutmut_grafana.py:607 diff=`(time.monotonic() - started) * 1000)`->`(time.monotonic() - started) / 1000)` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8068 tools/mutmut_grafana.py:607 diff=`(time.monotonic() - started) * 1000)`->`(time.monotonic() - started) * 1001)` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8079 tools/mutmut_grafana.py:612 diff=`shard_rows, parents, cache_bytes = [], {}, 0`->`shard_rows, parents, cache_bytes = [], {}, 1` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8081 tools/mutmut_grafana.py:613 diff=`if time.monotonic() >= deadline:`->`if time.monotonic() > deadline:` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8082 tools/mutmut_grafana.py:614 diff=`sample["shards"] = None`->`sample["XXshardsXX"] = None` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8085 tools/mutmut_grafana.py:620 diff=`if time.monotonic() >= deadline:`->`if time.monotonic() > deadline:` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8087 tools/mutmut_grafana.py:625 diff=`"shard": rest, "launched": True,`->`"shard": rest, "XXlaunchedXX": True,` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8088 tools/mutmut_grafana.py:625 diff=`"shard": rest, "launched": True,`->`"shard": rest, "launched": False,` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 8089 tools/mutmut_grafana.py:626 diff=`"terminal": False, "launching": False,`->`"XXterminalXX": False, "launching": False,` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8090 tools/mutmut_grafana.py:626 diff=`"terminal": False, "launching": False,`->`"terminal": True, "launching": False,` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 8091 tools/mutmut_grafana.py:626 diff=`"terminal": False, "launching": False,`->`"terminal": False, "XXlaunchingXX": False,` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8092 tools/mutmut_grafana.py:626 diff=`"terminal": False, "launching": False,`->`"terminal": False, "launching": True,` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 8093 tools/mutmut_grafana.py:627 diff=`"prev_done": prev_shards.get(`->`"XXprev_doneXX": prev_shards.get(` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8094 tools/mutmut_grafana.py:629 diff=`"done": None, "progress_age_s": None,`->`"XXdoneXX": None, "progress_age_s": None,` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8095 tools/mutmut_grafana.py:629 diff=`"done": None, "progress_age_s": None,`->`"done": None, "XXprogress_age_sXX": None,` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8096 tools/mutmut_grafana.py:630 diff=`"worker": "unavailable:deadline",`->`"XXworkerXX": "unavailable:deadline",` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8097 tools/mutmut_grafana.py:630 diff=`"worker": "unavailable:deadline",`->`"worker": "XXunavailable:deadlineXX",` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8098 tools/mutmut_grafana.py:631 diff=`"state": "unavailable:deadline"})`->`"XXstateXX": "unavailable:deadline"})` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8099 tools/mutmut_grafana.py:631 diff=`"state": "unavailable:deadline"})`->`"state": "XXunavailable:deadlineXX"})` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8101 tools/mutmut_grafana.py:633 diff=`f"shard{rest}-counts"] = "deadline"`->`f"XXshard{rest}-countsXX"] = "deadline"` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8102 tools/mutmut_grafana.py:633 diff=`f"shard{rest}-counts"] = "deadline"`->`f"shard{rest}-counts"] = "XXdeadlineXX"` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8103 tools/mutmut_grafana.py:633 diff=`f"shard{rest}-counts"] = "deadline"`->`f"shard{rest}-counts"] = None` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8105 tools/mutmut_grafana.py:635 diff=`f"shard{rest}-age"] = "deadline"`->`f"XXshard{rest}-ageXX"] = "deadline"` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8106 tools/mutmut_grafana.py:635 diff=`f"shard{rest}-age"] = "deadline"`->`f"shard{rest}-age"] = "XXdeadlineXX"` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8108 tools/mutmut_grafana.py:636 diff=`break`->`continue` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8116 tools/mutmut_grafana.py:645 diff=`launching = False`->`launching = True` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8117 tools/mutmut_grafana.py:645 diff=`launching = False`->`launching = None` result=equivalent evidence=proof -- only truthiness is read; None and False decide identically
- 8119 tools/mutmut_grafana.py:646 diff=`if launched and not terminal:`->`if launched or not terminal:` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone
- 8120 tools/mutmut_grafana.py:648 diff=`launched_age = max(0, int(now - float(`->`launched_age = max(1, int(now - float(` result=killed evidence=test_kill_207_proof52023241288_graf_a_*:red-alone

## Run 52023241288 lane graf-b (86 = 65 killed + 21 equivalent)

Exact diffs reconstructed from checkpoint caches (mutmut==2.5.1 get_unified_diff), main a51777bb. Killed rows: each mutant applied alone is red against the lane tests (test_kill_207_proof52023241288_graf_b_*), green unmutated. Equivalent rows: proof sketch per row. g2 post-checkpoint 9 survivor ids are unrecoverable and not claimed in any lane.

- 8127 tools/mutmut_grafana.py:652 diff=`launching = False`->`launching = None` result=equivalent evidence=proof -- only truthiness is read; None and False decide identically
- 8140 tools/mutmut_grafana.py:665 diff=`row["done"] = None`->`row["XXdoneXX"] = None` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8144 tools/mutmut_grafana.py:667 diff=`and reason != "deadline"`->`and reason != "XXdeadlineXX"` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8147 tools/mutmut_grafana.py:669 diff=`else "not-started")`->`else "XXnot-startedXX")` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8163 tools/mutmut_grafana.py:683 diff=`0, int(now - mtime))`->`1, int(now - mtime))` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8166 tools/mutmut_grafana.py:685 diff=`row["progress_age_s"] = None`->`row["XXprogress_age_sXX"] = None` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8169 tools/mutmut_grafana.py:687 diff=`f"shard{shard}-age"] = "out-missing"`->`f"XXshard{shard}-ageXX"] = "out-missing"` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8172 tools/mutmut_grafana.py:688 diff=`if launched and not terminal \`->`if launched and  terminal \` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8176 tools/mutmut_grafana.py:691 diff=`f"shard{shard}-age")`->`f"XXshard{shard}-ageXX")` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8179 tools/mutmut_grafana.py:694 diff=`if time.monotonic() >= deadline:`->`if time.monotonic() > deadline:` result=equivalent evidence=proof -- downstream deadline check catches the same expiry
- 8181 tools/mutmut_grafana.py:700 diff=`row.setdefault("worker",`->`row.setdefault("XXworkerXX",` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8182 tools/mutmut_grafana.py:701 diff=`"unavailable:deadline")`->`"XXunavailable:deadlineXX")` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8183 tools/mutmut_grafana.py:702 diff=`row.setdefault("state",`->`row.setdefault("XXstateXX",` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8184 tools/mutmut_grafana.py:703 diff=`"unavailable:deadline")`->`"XXunavailable:deadlineXX")` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8213 tools/mutmut_grafana.py:728 diff=`row["state"] = f"unavailable:{proc_reason}"`->`row["XXstateXX"] = f"unavailable:{proc_reason}"` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8214 tools/mutmut_grafana.py:728 diff=`row["state"] = f"unavailable:{proc_reason}"`->`row["state"] = f"XXunavailable:{proc_reason}XX"` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8215 tools/mutmut_grafana.py:728 diff=`row["state"] = f"unavailable:{proc_reason}"`->`row["state"] = None` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8225 tools/mutmut_grafana.py:734 diff=`max(0, int(now - (btime`->`max(1, int(now - (btime` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8237 tools/mutmut_grafana.py:740 diff=`row.get("done") is None`->`row.get("XXdoneXX") is None` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8238 tools/mutmut_grafana.py:740 diff=`row.get("done") is None`->`row.get("done") is not None` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8240 tools/mutmut_grafana.py:741 diff=`or row["done"] < row["total"]):`->`or row["done"] <= row["total"]):` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8255 tools/mutmut_grafana.py:748 diff=`row["state"] = "ok"`->`row["XXstateXX"] = "ok"` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8276 tools/mutmut_grafana.py:762 diff=`truncated = False`->`truncated = True` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8277 tools/mutmut_grafana.py:762 diff=`truncated = False`->`truncated = None` result=equivalent evidence=proof -- only truthiness is read; None and False decide identically
- 8279 tools/mutmut_grafana.py:763 diff=`backlog_expired = False`->`backlog_expired = None` result=equivalent evidence=proof -- only truthiness is read; None and False decide identically
- 8280 tools/mutmut_grafana.py:765 diff=`if time.monotonic() >= deadline:`->`if time.monotonic() > deadline:` result=equivalent evidence=proof -- downstream deadline recheck catches the same expiry
- 8281 tools/mutmut_grafana.py:766 diff=`backlog_expired = True`->`backlog_expired = False` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 8282 tools/mutmut_grafana.py:766 diff=`backlog_expired = True`->`backlog_expired = None` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 8283 tools/mutmut_grafana.py:767 diff=`break`->`continue` result=equivalent evidence=proof -- continue re-checks the deadline and exits identically
- 8289 tools/mutmut_grafana.py:772 diff=`continue`->`break` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8290 tools/mutmut_grafana.py:775 diff=`0, os.path.getsize(path) - offset)`->`1, os.path.getsize(path) - offset)` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8291 tools/mutmut_grafana.py:775 diff=`0, os.path.getsize(path) - offset)`->`0, os.path.getsize(path) + offset)` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8295 tools/mutmut_grafana.py:778 diff=`backlog_bytes += remaining`->`backlog_bytes = remaining` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8298 tools/mutmut_grafana.py:780 diff=`if take < remaining:`->`if take <= remaining:` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8303 tools/mutmut_grafana.py:786 diff=`backlog_lines += chunk.count(b"\n") + (`->`backlog_lines = chunk.count(b"\n") + (` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8306 tools/mutmut_grafana.py:786 diff=`backlog_lines += chunk.count(b"\n") + (`->`backlog_lines += chunk.count(b"\n") - (` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8315 tools/mutmut_grafana.py:794 diff=`time.monotonic() >= deadline`->`time.monotonic() > deadline` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8336 tools/mutmut_grafana.py:815 diff=`sample["unavailable"]["checkpoint"] = \`->`sample["unavailable"]["XXcheckpointXX"] = \` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8344 tools/mutmut_grafana.py:821 diff=`"checkpoint")`->`"XXcheckpointXX")` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8352 tools/mutmut_grafana.py:827 diff=`sample["sampler_failures"].append("disk")`->`sample["sampler_failures"].append("XXdiskXX")` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8355 tools/mutmut_grafana.py:830 diff=`if tmp_reason == "deadline":`->`if tmp_reason == "XXdeadlineXX":` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8359 tools/mutmut_grafana.py:837 diff=`sample["cache_bytes"] = cache_bytes`->`sample["XXcache_bytesXX"] = cache_bytes` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8360 tools/mutmut_grafana.py:837 diff=`sample["cache_bytes"] = cache_bytes`->`sample["cache_bytes"] = None` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8361 tools/mutmut_grafana.py:838 diff=`sample["sampler_ms"] = int(`->`sample["XXsampler_msXX"] = int(` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8362 tools/mutmut_grafana.py:839 diff=`(time.monotonic() - started) * 1000)`->`(time.monotonic() + started) * 1000)` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8363 tools/mutmut_grafana.py:839 diff=`(time.monotonic() - started) * 1000)`->`(time.monotonic() - started) / 1000)` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8364 tools/mutmut_grafana.py:839 diff=`(time.monotonic() - started) * 1000)`->`(time.monotonic() - started) * 1001)` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8365 tools/mutmut_grafana.py:839 diff=`sample["sampler_ms"] = int( / (time.monotonic() - started) * 1000)`->`sample["sampler_ms"] = None` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8378 tools/mutmut_grafana.py:847 diff=`else state.get("procs", {})),`->`else state.get("XXprocsXX", {})),` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8383 tools/mutmut_grafana.py:850 diff=`"push_ms": state.get("push_ms"),`->`"XXpush_msXX": state.get("push_ms"),` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8384 tools/mutmut_grafana.py:850 diff=`"push_ms": state.get("push_ms"),`->`"push_ms": state.get("XXpush_msXX"),` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8395 tools/mutmut_grafana.py:859 diff=`state.get("push_fails", 0) + 1`->`state.get("XXpush_failsXX", 0) + 1` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8396 tools/mutmut_grafana.py:859 diff=`state.get("push_fails", 0) + 1`->`state.get("push_fails", 1) + 1` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8404 tools/mutmut_grafana.py:868 diff=`"group": group, "ts": now, "shards": None,`->`"group": group, "ts": now, "XXshardsXX": None,` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8405 tools/mutmut_grafana.py:869 diff=`"unavailable": {"shards": reason, "cpu": reason,`->`"XXunavailableXX": {"shards": reason, "cpu": reason,` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8406 tools/mutmut_grafana.py:869 diff=`"unavailable": {"shards": reason, "cpu": reason,`->`"unavailable": {"XXshardsXX": reason, "cpu": reason,` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8407 tools/mutmut_grafana.py:869 diff=`"unavailable": {"shards": reason, "cpu": reason,`->`"unavailable": {"shards": reason, "XXcpuXX": reason,` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8408 tools/mutmut_grafana.py:870 diff=`"ram": reason, "swap": reason,`->`"XXramXX": reason, "swap": reason,` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8409 tools/mutmut_grafana.py:870 diff=`"ram": reason, "swap": reason,`->`"ram": reason, "XXswapXX": reason,` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8410 tools/mutmut_grafana.py:871 diff=`"load": reason, "procs": reason,`->`"XXloadXX": reason, "procs": reason,` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8411 tools/mutmut_grafana.py:871 diff=`"load": reason, "procs": reason,`->`"load": reason, "XXprocsXX": reason,` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8412 tools/mutmut_grafana.py:872 diff=`"backlog": reason,`->`"XXbacklogXX": reason,` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8413 tools/mutmut_grafana.py:873 diff=`"checkpoint": reason,`->`"XXcheckpointXX": reason,` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8414 tools/mutmut_grafana.py:874 diff=`"disk": reason, "tmp": reason,`->`"XXdiskXX": reason, "tmp": reason,` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8415 tools/mutmut_grafana.py:874 diff=`"disk": reason, "tmp": reason,`->`"disk": reason, "XXtmpXX": reason,` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8416 tools/mutmut_grafana.py:875 diff=`"cache": reason,`->`"XXcacheXX": reason,` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8417 tools/mutmut_grafana.py:876 diff=`"elapsed_s": reason,`->`"XXelapsed_sXX": reason,` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8418 tools/mutmut_grafana.py:877 diff=`"sampler_ms": reason},`->`"XXsampler_msXX": reason},` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8420 tools/mutmut_grafana.py:879 diff=`"checkpoint_state": "idle", "push_fails": 0})`->`"XXcheckpoint_stateXX": "idle", "push_fails": 0})` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8421 tools/mutmut_grafana.py:879 diff=`"checkpoint_state": "idle", "push_fails": 0})`->`"checkpoint_state": "XXidleXX", "push_fails": 0})` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8422 tools/mutmut_grafana.py:879 diff=`"checkpoint_state": "idle", "push_fails": 0})`->`"checkpoint_state": "idle", "XXpush_failsXX": 0})` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8423 tools/mutmut_grafana.py:879 diff=`"checkpoint_state": "idle", "push_fails": 0})`->`"checkpoint_state": "idle", "push_fails": 1})` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8428 tools/mutmut_grafana.py:891 diff=`fixture = src[start:] if start >= 0 else ""`->`fixture = src[start:] if start >= 0 else "XXXX"` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 8431 tools/mutmut_grafana.py:892 diff=`end = fixture.find("\ndef test_", 1)`->`end = fixture.find("\ndef test_", 2)` result=equivalent evidence=proof -- find start 1->2 skips only the leading newline, same fixture end
- 8433 tools/mutmut_grafana.py:893 diff=`fixture = fixture[:end] if end >= 0 else fixture`->`fixture = fixture[:end] if end > 0 else fixture` result=equivalent evidence=proof -- end==0 is impossible, find from 1 returns -1 or >0
- 8434 tools/mutmut_grafana.py:893 diff=`fixture = fixture[:end] if end >= 0 else fixture`->`fixture = fixture[:end] if end >= 1 else fixture` result=equivalent evidence=proof -- end==0 is impossible, find from 1 returns -1 or >0
- 8604 tools/mutmut_grafana.py:1093 diff=`log_agent.guard("\n".join(line for s in streams`->`log_agent.guard("XX\nXX".join(line for s in streams` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8656 tools/mutmut_grafana.py:1132 diff=`raise ValueError("non-finite deadline")`->`raise ValueError("XXnon-finite deadlineXX")` result=equivalent evidence=proof -- error message is caught; only the exception type is observed
- 8798 tools/mutmut_grafana.py:1266 diff=`headers={"Authorization": _auth(token)})`->`headers={"XXAuthorizationXX": _auth(token)})` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8883 tools/mutmut_grafana.py:1343 diff=`base = os.environ.get("MUTMUT_GRAFANA_TMP", "/tmp")`->`base = os.environ.get("MUTMUT_GRAFANA_TMP", "XX/tmpXX")` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8893 tools/mutmut_grafana.py:1352 diff=`"REJECT mutmut-grafana-env-invalid "`->`"XXREJECT mutmut-grafana-env-invalid XX"` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8916 tools/mutmut_grafana.py:1389 diff=`base, (time.monotonic() - push_started) * 1000,`->`base, (time.monotonic() + push_started) * 1000,` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8917 tools/mutmut_grafana.py:1389 diff=`base, (time.monotonic() - push_started) * 1000,`->`base, (time.monotonic() - push_started) / 1000,` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8918 tools/mutmut_grafana.py:1389 diff=`base, (time.monotonic() - push_started) * 1000,`->`base, (time.monotonic() - push_started) * 1001,` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8995 tools/mutmut_grafana.py:1466 diff=`if status not in ("queued", "in_progress", "completed",`->`if status not in ("XXqueuedXX", "in_progress", "completed",` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone
- 8998 tools/mutmut_grafana.py:1470 diff=`raise SystemExit("REJECT mutmut-grafana-env-invalid "`->`raise SystemExit("XXREJECT mutmut-grafana-env-invalid XX"` result=killed evidence=test_kill_207_proof52023241288_graf_b_*:red-alone

## Run 52023241288 lane other (160 = 25 killed + 135 equivalent)

Exact diffs reconstructed from checkpoint caches (mutmut==2.5.1 get_unified_diff), main a51777bb. Killed rows: each mutant applied alone is red against the lane tests (test_kill_207_proof52023241288_other_*), green unmutated. Equivalent rows: proof sketch per row. g2 post-checkpoint 9 survivor ids are unrecoverable and not claimed in any lane.

- 4546 clean/coverage_gate.py:134 diff=`return (f"RUNTIME-COVERAGE {len(evidence)}/{denom} "`->`return (f"XXRUNTIME-COVERAGE {len(evidence)}/{denom} XX"` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 4579 clean/coverage_gate.py:158 diff=`if not str(run.get("head_sha", "")).startswith(ev["head"]):`->`if not str(run.get("head_sha", "XXXX")).startswith(ev["head"]):` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 4733 clean/coverage_gate.py:352 diff=`evidence = None`->`evidence = ""` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 94 clean/log_agent.py:146 diff=`attempt = cfg.get("attempt", "Sherbo-Gsi-attempt")`->`attempt = cfg.get("attempt", "XXSherbo-Gsi-attemptXX")` result=equivalent evidence=proof -- absent attempt rejects as missing-field either way; default never returned
- 325 clean/log_agent.py:280 diff=`if not re.fullmatch(r"[0-9a-f]{8,32}", v.get("nonce") or ""):`->`if not re.fullmatch(r"[0-9a-f]{8,32}", v.get("nonce") or "XXXX"):` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 332 clean/log_agent.py:282 diff=`if not re.fullmatch(r"\d+", v.get("challenge_ts") or "") or int(v["challenge_ts"]) < 10**15:`->`if not re.fullmatch(r"\d+", v.get("challenge_ts") or "XXXX") or int(v["challenge_ts"]) < 10**15:` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 548 clean/log_agent.py:449 diff=`break`->`continue` result=equivalent evidence=proof -- missing is empty, continue only re-loops over an empty list, no sleep or query
- 635 clean/log_agent.py:531 diff=`out = audit_workflow.replace("name: clean-audit\n", f"name: runner-{slug}\n", 1)`->`out = audit_workflow.replace("name: clean-audit\n", f"name: runner-{slug}\n", 2)` result=equivalent evidence=proof -- anchor count==1 enforced before replace, count 2 replaces the same single occurrence
- 639 clean/log_agent.py:532 diff=`out = out.replace(anchors[1], "", 1)  # dispatch-only, no push trigger`->`out = out.replace(anchors[1], "", 2)  # dispatch-only, no push trigger` result=equivalent evidence=proof -- anchor count==1 enforced before replace, count 2 replaces the same single occurrence
- 643 clean/log_agent.py:533 diff=`out = out.replace(anchors[2], "", 1)  # config pinned, not an input`->`out = out.replace(anchors[2], "", 2)  # config pinned, not an input` result=equivalent evidence=proof -- anchor count==1 enforced before replace, count 2 replaces the same single occurrence
- 648 clean/log_agent.py:535 diff=`out = out.replace(anchors[3], f"group: attempt-{conf['attempt']}", 1)`->`out = out.replace(anchors[3], f"group: attempt-{conf['attempt']}", 2)` result=equivalent evidence=proof -- anchor count==1 enforced before replace, count 2 replaces the same single occurrence
- 746 clean/log_agent.py:643 diff=`for attempt in range(5):  # bounded retry, idempotent GET only (#134)`->`for attempt in range(6):  # bounded retry, idempotent GET only (#134)` result=equivalent evidence=proof -- extra iteration is unreachable or repeats an idempotent bounded retry to the same terminal outcome
- 899 clean/log_agent.py:742 diff=`if isinstance(back, dict) else False`->`if isinstance(back, dict) else True` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 923 clean/log_agent.py:757 diff=`for attempt in range(5):  # bounded retry, GET only (#134)`->`for attempt in range(6):  # bounded retry, GET only (#134)` result=equivalent evidence=proof -- extra iteration is unreachable or repeats an idempotent bounded retry to the same terminal outcome
- 1184 clean/log_agent.py:908 diff=`slug = re.sub(r"[^a-z0-9-]", "-", attempt.lower()).strip("-")`->`slug = re.sub(r"[^a-z0-9-]", "-", attempt.lower()).strip("XX-XX")` result=equivalent evidence=proof -- slug is lowercased [a-z0-9-], strip set adds only absent uppercase X
- 1301 clean/log_agent.py:984 diff=`m = re.fullmatch(r"service-account:(\d+)", str(me.get("uid") or ""))`->`m = re.fullmatch(r"service-account:(\d+)", str(me.get("uid") or "XXXX"))` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 1493 clean/log_agent.py:1084 diff=`with open(SEQF + ".lock", "a+") as lk:`->`with open(SEQF + "XX.lockXX", "a+") as lk:` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 1634 clean/log_agent.py:1229 diff=`direct_n += 1`->`direct_n -= 1` result=equivalent evidence=proof -- lossy drops direct_n multiples of 3; -1 steps hit the same drop positions
- 1635 clean/log_agent.py:1229 diff=`direct_n += 1`->`direct_n += 2` result=equivalent evidence=proof -- lossy drops direct_n multiples of 3; +2 steps hit the same drop positions
- 1839 clean/log_agent.py:1435 diff=`while len(times) < target and t <= dur - 30:`->`while len(times) <= target and t <= dur - 30:` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 1847 clean/log_agent.py:1438 diff=`if not left: break`->`if not left: continue` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 1992 clean/log_agent.py:1542 diff=`raise ValueError("answer payload is not a list/object")`->`raise ValueError("XXanswer payload is not a list/objectXX")` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 2033 clean/log_agent.py:1566 diff=`for attempt in (1, 2):`->`for attempt in (1, 3):` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 2352 clean/log_agent.py:1787 diff=`defect = [k.split(":")[0] for k in kinds.split(",")`->`defect = [k.split("XX:XX")[0] for k in kinds.split(",")` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 2353 clean/log_agent.py:1787 diff=`defect = [k.split(":")[0] for k in kinds.split(",")`->`defect = [k.split(":")[1] for k in kinds.split(",")` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 2415 clean/log_agent.py:1846 diff=`def report(kind, source, detail="", line=None, cap=20):`->`def report(kind, source, detail="", line=None, cap=21):` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 2420 clean/log_agent.py:1850 diff=`return False`->`return True` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 2494 clean/log_agent.py:1890 diff=`report(kind, name, detail=a["detail"], cap=1)`->`report(kind, name, detail=a["detail"], cap=2)` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 2602 clean/log_agent.py:1967 diff=`seen_run = in_echo = in_env = post = action_step = False`->`seen_run = in_echo = in_env = post = action_step = None` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 2603 clean/log_agent.py:1968 diff=`echo_n = 0`->`echo_n = 1` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 2624 clean/log_agent.py:1977 diff=`in_echo = in_env = False; counts["group_headers"] += 1; continue`->`in_echo = in_env = None; counts["group_headers"] += 1; continue` result=equivalent evidence=proof -- only truthiness is read; None and False decide identically
- 2732 clean/log_agent.py:2017 diff=`c = Counter(); seen_run = False; in_echo = False; in_env = False; post = False; echo_n = 0; uncovered_set = []; action_step = False`->`c = Counter(); seen_run = None; in_echo = False; in_env = False; post = False; echo_n = 0; uncovered_set = []; action_step = False` result=equivalent evidence=proof -- only truthiness is read; None and False decide identically
- 2734 clean/log_agent.py:2017 diff=`c = Counter(); seen_run = False; in_echo = False; in_env = False; post = False; echo_n = 0; uncovered_set = []; action_step = False`->`c = Counter(); seen_run = False; in_echo = None; in_env = False; post = False; echo_n = 0; uncovered_set = []; action_step = False` result=equivalent evidence=proof -- only truthiness is read; None and False decide identically
- 2736 clean/log_agent.py:2017 diff=`c = Counter(); seen_run = False; in_echo = False; in_env = False; post = False; echo_n = 0; uncovered_set = []; action_step = False`->`c = Counter(); seen_run = False; in_echo = False; in_env = None; post = False; echo_n = 0; uncovered_set = []; action_step = False` result=equivalent evidence=proof -- only truthiness is read; None and False decide identically
- 2738 clean/log_agent.py:2017 diff=`c = Counter(); seen_run = False; in_echo = False; in_env = False; post = False; echo_n = 0; uncovered_set = []; action_step = False`->`c = Counter(); seen_run = False; in_echo = False; in_env = False; post = None; echo_n = 0; uncovered_set = []; action_step = False` result=equivalent evidence=proof -- only truthiness is read; None and False decide identically
- 2739 clean/log_agent.py:2017 diff=`c = Counter(); seen_run = False; in_echo = False; in_env = False; post = False; echo_n = 0; uncovered_set = []; action_step = False`->`c = Counter(); seen_run = False; in_echo = False; in_env = False; post = False; echo_n = 1; uncovered_set = []; action_step = False` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 2740 clean/log_agent.py:2017 diff=`c = Counter(); seen_run = False; in_echo = False; in_env = False; post = False; echo_n = 0; uncovered_set = []; action_step = False`->`c = Counter(); seen_run = False; in_echo = False; in_env = False; post = False; echo_n = None; uncovered_set = []; action_step = False` result=equivalent evidence=proof -- only truthiness is read; None and False decide identically
- 2743 clean/log_agent.py:2017 diff=`c = Counter(); seen_run = False; in_echo = False; in_env = False; post = False; echo_n = 0; uncovered_set = []; action_step = False`->`c = Counter(); seen_run = False; in_echo = False; in_env = False; post = False; echo_n = 0; uncovered_set = []; action_step = None` result=equivalent evidence=proof -- only truthiness is read; None and False decide identically
- 2763 clean/log_agent.py:2025 diff=`in_echo = in_env = False; c["group_headers"] += 1; continue`->`in_echo = in_env = None; c["group_headers"] += 1; continue` result=equivalent evidence=proof -- only truthiness is read; None and False decide identically
- 3026 clean/log_agent.py:2142 diff=`ratio = (arr_span / mono_span) if mono_span else 0`->`ratio = (arr_span / mono_span) if mono_span else 1` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 3138 clean/log_agent.py:2214 diff=`min(5 * 2 ** (attempt - 1), 40)`->`min(5 * 2 ** (attempt - 1), 41)` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 3158 clean/log_agent.py:2221 diff=`wait = min(5 * 2 ** (attempt - 1), 40)`->`wait = min(5 * 2 ** (attempt - 1), 41)` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 3174 clean/log_agent.py:2233 diff=`wait = min(5 * 2 ** (attempt - 1), 40)`->`wait = min(5 * 2 ** (attempt - 1), 41)` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 3245 clean/log_agent.py:2291 diff=`break`->`continue` result=equivalent evidence=proof -- continue reaches the same loop exit on the next check
- 3331 clean/log_agent.py:2364 diff=`return None if re.fullmatch(r"\d+", f.get("exempted", "")) \`->`return None if re.fullmatch(r"\d+", f.get("exempted", "XXXX")) \` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 3443 clean/log_agent.py:2478 diff=`result["reason"] = None`->`result["reason"] = ""` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 3526 clean/log_agent.py:2518 diff=`f"expected_seq={result.get('expected_seq', cutoff)} "`->`f"expected_seq={result.get('XXexpected_seqXX', cutoff)} "` result=equivalent evidence=proof -- result expected_seq always equals cutoff, the get default supplies the same value
- 3654 clean/log_agent.py:2627 diff=`f = dict(re.findall(r"(\w+)=(\S+)", re.sub(r"^\S+Z ", "", raw)))`->`f = dict(re.findall(r"(\w+)=(\S+)", re.sub(r"^\S+Z ", "XXXX", raw)))` result=equivalent evidence=proof -- XXXX prefix attaches to the REJECT token; reason/control fields parse identically
- 3726 clean/log_agent.py:2685 diff=`and "audit-result-not-streamed" not in prove_log)`->`and "XXaudit-result-not-streamedXX" not in prove_log)` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 4169 clean/log_agent.py:2856 diff=`if control != "none" and EXPECTED_RED.get(control) in reasons:`->`if control != "XXnoneXX" and EXPECTED_RED.get(control) in reasons:` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 4914 mutmut_merge.py:91 diff=`if line_bytes > limit:`->`if line_bytes >= limit:` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 4947 mutmut_merge.py:121 diff=`con = sqlite3.connect("file:%s?mode=ro" % path, uri=True)`->`con = sqlite3.connect("file:%s?mode=ro" % path, uri=False)` result=equivalent evidence=proof -- sqlite3 file:...?mode=ro URI opens read-only with uri=False too, verified
- 5164 tools/governance_gate.py:188 diff=`for m in _CLOSING_RE.finditer(text or "")]`->`for m in _CLOSING_RE.finditer(text or "XXXX")]` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 5170 tools/governance_gate.py:190 diff=`for m in _CLOSING_URL_RE.finditer(text or "")]`->`for m in _CLOSING_URL_RE.finditer(text or "XXXX")]` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 5202 tools/governance_gate.py:247 diff=`retry_after = headers.get("retry-after", "")`->`retry_after = headers.get("retry-after", "XXXX")` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 5205 tools/governance_gate.py:250 diff=`reset = headers.get("x-ratelimit-reset", "")`->`reset = headers.get("x-ratelimit-reset", "XXXX")` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 5232 tools/governance_gate.py:267 diff=`for attempt in range(1, LIVE_API_MAX_ATTEMPTS + 1):`->`for attempt in range(1, LIVE_API_MAX_ATTEMPTS + 2):` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 5238 tools/governance_gate.py:273 diff=`"governance-live-api-call-budget", f"url={url}")`->`"governance-live-api-call-budget", f"XXurl={url}XX")` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 5383 tools/governance_gate.py:460 diff=`slug = pin.rstrip(":").lower().replace("=", "-") \`->`slug = pin.rstrip("XX:XX").lower().replace("=", "-") \` result=equivalent evidence=proof -- pin endings strip only the colon; added X chars are absent from every pin ending
- 5398 tools/governance_gate.py:469 diff=`registry = _read(root, "docs/grafana-tokens.md") or ""`->`registry = _read(root, "docs/grafana-tokens.md") or "XXXX"` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 5402 tools/governance_gate.py:470 diff=`controller = _read(root, "clean/log_agent.py") or ""`->`controller = _read(root, "clean/log_agent.py") or "XXXX"` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 5440 tools/governance_gate.py:505 diff=`plan = _read(root, "PLAN.md") or ""`->`plan = _read(root, "PLAN.md") or "XXXX"` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 5463 tools/governance_gate.py:521 diff=`agents = _read(root, "AGENTS.md") or ""`->`agents = _read(root, "AGENTS.md") or "XXXX"` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 5485 tools/governance_gate.py:534 diff=`gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0] \`->`gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 2)[0] \` result=equivalent evidence=proof -- split maxsplit 1->2, element [0] is the same first piece
- 5489 tools/governance_gate.py:535 diff=`if "## Known gaps" in plan else ""`->`if "## Known gaps" in plan else "XXXX"` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 5509 tools/governance_gate.py:548 diff=`readme = _read(root, "README.md") or ""`->`readme = _read(root, "README.md") or "XXXX"` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 5515 tools/governance_gate.py:553 diff=`if needle not in (_read(root, rel) or ""):`->`if needle not in (_read(root, rel) or "XXXX"):` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 5519 tools/governance_gate.py:557 diff=`wf or "")`->`wf or "XXXX")` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 5529 tools/governance_gate.py:564 diff=`fetched = json.loads(evidence or "{}").get("fetched_at", "")`->`fetched = json.loads(evidence or "XX{}XX").get("fetched_at", "")` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 5532 tools/governance_gate.py:564 diff=`fetched = json.loads(evidence or "{}").get("fetched_at", "")`->`fetched = json.loads(evidence or "{}").get("fetched_at", "XXXX")` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 5534 tools/governance_gate.py:566 diff=`fetched = ""`->`fetched = "XXXX"` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 5535 tools/governance_gate.py:566 diff=`fetched = ""`->`fetched = None` result=equivalent evidence=proof -- XXXX/empty both fail the same downstream check, same branch
- 5538 tools/governance_gate.py:568 diff=`fetched or ""):`->`fetched or "XXXX"):` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 5542 tools/governance_gate.py:574 diff=`m = re.search(rf"(?im)^{re.escape(name)}:\s*(.+)$", body or "")`->`m = re.search(rf"(?im)^{re.escape(name)}:\s*(.+)$", body or "XXXX")` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 5555 tools/governance_gate.py:583 diff=`return [label.get("name", "") for label in item.get("labels") or []`->`return [label.get("name", "XXXX") for label in item.get("labels") or []` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 5613 tools/governance_gate.py:621 diff=`body = pr.get("body") or ""`->`body = pr.get("body") or "XXXX"` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 5629 tools/governance_gate.py:633 diff=`errors.extend(_tdd_errors(issue.get("body") or ""))`->`errors.extend(_tdd_errors(issue.get("body") or "XXXX"))` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 5633 tools/governance_gate.py:640 diff=`fetched = _parse_ts(bundle.get("fetched_at") or "")`->`fetched = _parse_ts(bundle.get("fetched_at") or "XXXX")` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 5646 tools/governance_gate.py:654 diff=`text = (body or "").lower()`->`text = (body or "XXXX").lower()` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 5718 tools/governance_gate.py:708 diff=`break`->`continue` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 5775 tools/governance_gate.py:752 diff=`fetched = _parse_ts(bundle.get("fetched_at") or "")`->`fetched = _parse_ts(bundle.get("fetched_at") or "XXXX")` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 5788 tools/governance_gate.py:757 diff=`and _parse_ts(act.get("at") or "") is not None`->`and _parse_ts(act.get("at") or "XXXX") is not None` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 5818 tools/governance_gate.py:771 diff=`pr.get("author") or ""):`->`pr.get("author") or "XXXX"):` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 5837 tools/governance_gate.py:781 diff=`body = comment.get("body") or ""`->`body = comment.get("body") or "XXXX"` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 5847 tools/governance_gate.py:785 diff=`if comment.get("author") != "moos-sherbo" or not re.search(`->`if comment.get("author") != "moos-sherbo" and not re.search(` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 5852 tools/governance_gate.py:806 diff=`r"(?im)^Failing test:\s*'?(test_\w+)", issue_body or "")`->`r"(?im)^Failing test:\s*'?(test_\w+)", issue_body or "XXXX")` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 5892 tools/governance_gate.py:876 diff=`if len(ps) > 1 and ps[0] not in parents_of]`->`if len(ps) >= 1 and ps[0] not in parents_of]` result=equivalent evidence=proof -- candidates empty already excludes single-parent unlisted roots; root_merges unchanged
- 5941 tools/governance_gate.py:926 diff=`r"(?im)^Packages?:.*TPKG-", issue.get("body") or ""))`->`r"(?im)^Packages?:.*TPKG-", issue.get("body") or "XXXX"))` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 5953 tools/governance_gate.py:931 diff=`failing not in (pr.get("body") or "") or \`->`failing not in (pr.get("body") or "XXXX") or \` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 5957 tools/governance_gate.py:932 diff=`(failing not in (issue.get("body") or "")`->`(failing not in (issue.get("body") or "XXXX")` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 5976 tools/governance_gate.py:942 diff=`issue_at = _parse_ts(issue.get("created_at") or "")`->`issue_at = _parse_ts(issue.get("created_at") or "XXXX")` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 5980 tools/governance_gate.py:943 diff=`pr_at = _parse_ts(pr.get("created_at") or "")`->`pr_at = _parse_ts(pr.get("created_at") or "XXXX")` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6013 tools/governance_gate.py:958 diff=`at = _parse_ts(commit.get("author_date") or "")`->`at = _parse_ts(commit.get("author_date") or "XXXX")` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6034 tools/governance_gate.py:965 diff=`live = _field(pr.get("body") or "", "Live evidence") or ""`->`live = _field(pr.get("body") or "XXXX", "Live evidence") or ""` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6037 tools/governance_gate.py:965 diff=`live = _field(pr.get("body") or "", "Live evidence") or ""`->`live = _field(pr.get("body") or "", "Live evidence") or "XXXX"` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6050 tools/governance_gate.py:972 diff=`if plan.get("head", 0) < plan.get("base", 0):`->`if plan.get("head", 1) < plan.get("base", 0):` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 6053 tools/governance_gate.py:972 diff=`if plan.get("head", 0) < plan.get("base", 0):`->`if plan.get("head", 0) < plan.get("base", 1):` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 6259 tools/governance_gate.py:1128 diff=`if ah < 24 and bh < 24 and am < 60 and bm < 60 \`->`if ah <= 24 and bh < 24 and am < 60 and bm < 60 \` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 6260 tools/governance_gate.py:1128 diff=`if ah < 24 and bh < 24 and am < 60 and bm < 60 \`->`if ah < 25 and bh < 24 and am < 60 and bm < 60 \` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 6317 tools/governance_gate.py:1169 diff=`value or "")`->`value or "XXXX")` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6349 tools/governance_gate.py:1191 diff=`if re.fullmatch(r"designed [\w-]+", value or ""):`->`if re.fullmatch(r"designed [\w-]+", value or "XXXX"):` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6353 tools/governance_gate.py:1193 diff=`if re.fullmatch(r"not-needed [\w-]+", value or ""):`->`if re.fullmatch(r"not-needed [\w-]+", value or "XXXX"):` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6356 tools/governance_gate.py:1199 diff=`text = (value or "").strip('"')`->`text = (value or "XXXX").strip('"')` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6370 tools/governance_gate.py:1220 diff=`text or "")`->`text or "XXXX")` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6391 tools/governance_gate.py:1231 diff=`for name in re.findall(r"(?m)^([A-Z][A-Za-z-]*):", text or ""):`->`for name in re.findall(r"(?m)^([A-Z][A-Za-z-]*):", text or "XXXX"):` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6396 tools/governance_gate.py:1235 diff=`first = (text or "").splitlines()[:1]`->`first = (text or "XXXX").splitlines()[:1]` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6472 tools/governance_gate.py:1274 diff=`job_started = None`->`job_started = ""` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 6474 tools/governance_gate.py:1275 diff=`recon = re.search(r"(?m)^Reconstructed:[ \t]*(.*)$", text or "")`->`recon = re.search(r"(?m)^Reconstructed:[ \t]*(.*)$", text or "XXXX")` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6528 tools/governance_gate.py:1319 diff=`elif int(fields["Surface-Gap-Max-S"]) > 300 and not (`->`elif int(fields["Surface-Gap-Max-S"]) > 301 and not (` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 6535 tools/governance_gate.py:1323 diff=`for line in (text or "").splitlines():`->`for line in (text or "XXXX").splitlines():` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6583 tools/governance_gate.py:1363 diff=`phases = re.findall(r"(?m)^- \S+ phase=(\S+)", text or "")`->`phases = re.findall(r"(?m)^- \S+ phase=(\S+)", text or "XXXX")` result=equivalent evidence=proof -- recurs exact from the documented equivalent partition; proof unchanged
- 6599 tools/governance_gate.py:1382 diff=`r"every 5 min\b|q5m watch", marker):`->`r"XXevery 5 min\b|q5m watchXX", marker):` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 6630 tools/governance_gate.py:1412 diff=`continue`->`break` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 6633 tools/governance_gate.py:1414 diff=`if overlap >= span / 2:`->`if overlap > span / 2:` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 6635 tools/governance_gate.py:1414 diff=`if overlap >= span / 2:`->`if overlap >= span / 3:` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 6639 tools/governance_gate.py:1421 diff=`if terminal is not None and a >= terminal:`->`if terminal is  None and a >= terminal:` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 6640 tools/governance_gate.py:1421 diff=`if terminal is not None and a >= terminal:`->`if terminal is not None and a > terminal:` result=equivalent evidence=proof -- a>=terminal is covered by the next b>terminal and terminal-a<=300 continue
- 6642 tools/governance_gate.py:1422 diff=`continue`->`break` result=equivalent evidence=proof -- later check pairs reach the same gap outcome
- 6644 tools/governance_gate.py:1423 diff=`if terminal is not None and b > terminal and \`->`if terminal is not None and b >= terminal and \` result=equivalent evidence=proof -- b==terminal cannot exceed the 300s gap bound past terminal
- 6649 tools/governance_gate.py:1425 diff=`continue`->`break` result=equivalent evidence=proof -- later check pairs reach the same gap outcome
- 6697 tools/governance_gate.py:1469 diff=`run.get("name") or "")) or \`->`run.get("name") or "XXXX")) or \` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6706 tools/governance_gate.py:1472 diff=`created = _parse_ts(run.get("created_at") or "")`->`created = _parse_ts(run.get("created_at") or "XXXX")` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6734 tools/governance_gate.py:1498 diff=`text or "")`->`text or "XXXX")` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6801 tools/governance_gate.py:1543 diff=`re.findall(r"(?m)^Issue: #(\d+)", body or "")]`->`re.findall(r"(?m)^Issue: #(\d+)", body or "XXXX")]` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6805 tools/governance_gate.py:1545 diff=`re.findall(r"(?m)^-- #(\d+) ", plan_patch or "")}`->`re.findall(r"(?m)^-- #(\d+) ", plan_patch or "XXXX")}` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6811 tools/governance_gate.py:1553 diff=`if "## Known gaps" not in (plan_text or ""):`->`if "## Known gaps" not in (plan_text or "XXXX"):` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch
- 6818 tools/governance_gate.py:1555 diff=`gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]`->`gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 2)[0]` result=equivalent evidence=proof -- split maxsplit 1->2, element [0] is the same first piece
- 9061 tools/mutmut_runner.py:74 diff=`preexec_fn=lambda: signal.pthread_sigmask( / signal.SIG_UNBLOCK, / {signal.SIGTERM, signal.SIGINT}))`->`preexec_fn=lambda: None)` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 9066 tools/mutmut_runner.py:81 diff=`rc = 1`->`rc = 2` result=equivalent evidence=proof -- rc is overwritten by the wait result before any read
- 9067 tools/mutmut_runner.py:81 diff=`rc = 1`->`rc = None` result=equivalent evidence=proof -- rc is overwritten by the wait result before any read
- 9079 tools/mutmut_silence_watchdog.py:50 diff=`LOKI = ("https://pinkimpatiens2422.grafana.net/api/datasources/proxy/uid/"`->`LOKI = ("XXhttps://pinkimpatiens2422.grafana.net/api/datasources/proxy/uid/XX"` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 9173 tools/mutmut_silence_watchdog.py:148 diff=`"--data-urlencode", f"query={q}",`->`"XX--data-urlencodeXX", f"query={q}",` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 9175 tools/mutmut_silence_watchdog.py:149 diff=`"--data-urlencode", f"start={int(now - window) * 10**9}",`->`"XX--data-urlencodeXX", f"start={int(now - window) * 10**9}",` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 9190 tools/mutmut_silence_watchdog.py:152 diff=`"--data-urlencode", "direction=backward"])`->`"XX--data-urlencodeXX", "direction=backward"])` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 9191 tools/mutmut_silence_watchdog.py:152 diff=`"--data-urlencode", "direction=backward"])`->`"--data-urlencode", "XXdirection=backwardXX"])` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 9222 tools/mutmut_silence_watchdog.py:178 diff=`return {"verdict": "NOT_IN_PROGRESS", "run": run_id, "at": iso(now)}, 0`->`return {"verdict": "NOT_IN_PROGRESS", "XXrunXX": run_id, "at": iso(now)}, 0` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 9223 tools/mutmut_silence_watchdog.py:178 diff=`return {"verdict": "NOT_IN_PROGRESS", "run": run_id, "at": iso(now)}, 0`->`return {"verdict": "NOT_IN_PROGRESS", "run": run_id, "XXatXX": iso(now)}, 0` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 9227 tools/mutmut_silence_watchdog.py:181 diff=`label = f"{run_id}-{job.get('run_attempt', 1)}"`->`label = f"{run_id}-{job.get('XXrun_attemptXX', 1)}"` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 9228 tools/mutmut_silence_watchdog.py:181 diff=`label = f"{run_id}-{job.get('run_attempt', 1)}"`->`label = f"{run_id}-{job.get('run_attempt', 2)}"` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 9229 tools/mutmut_silence_watchdog.py:181 diff=`label = f"{run_id}-{job.get('run_attempt', 1)}"`->`label = f"XX{run_id}-{job.get('run_attempt', 1)}XX"` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 9230 tools/mutmut_silence_watchdog.py:181 diff=`label = f"{run_id}-{job.get('run_attempt', 1)}"`->`label = None` result=killed evidence=test_kill_207_proof52023241288_other_*:red-alone
- 9267 tools/mutmut_silence_watchdog.py:212 diff=`(now - 3600, now - 121, "MUTMUT_SURFACE_SILENCE"),`->`(now + 3600, now - 121, "MUTMUT_SURFACE_SILENCE"),` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 9268 tools/mutmut_silence_watchdog.py:212 diff=`(now - 3600, now - 121, "MUTMUT_SURFACE_SILENCE"),`->`(now - 3601, now - 121, "MUTMUT_SURFACE_SILENCE"),` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 9270 tools/mutmut_silence_watchdog.py:212 diff=`(now - 3600, now - 121, "MUTMUT_SURFACE_SILENCE"),`->`(now - 3600, now - 122, "MUTMUT_SURFACE_SILENCE"),` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 9272 tools/mutmut_silence_watchdog.py:213 diff=`(now - 3600, now - 600, "MUTMUT_SURFACE_SILENCE"),`->`(now + 3600, now - 600, "MUTMUT_SURFACE_SILENCE"),` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 9288 tools/mutmut_silence_watchdog.py:216 diff=`(now - 3600, None, "MUTMUT_SURFACE_NEVER"),`->`(now - 3601, None, "MUTMUT_SURFACE_NEVER"),` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 9290 tools/mutmut_silence_watchdog.py:217 diff=`(now - 60, None, "OK"),                 # startup grace`->`(now + 60, None, "OK"),                 # startup grace` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 9291 tools/mutmut_silence_watchdog.py:217 diff=`(now - 60, None, "OK"),                 # startup grace`->`(now - 61, None, "OK"),                 # startup grace` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 9294 tools/mutmut_silence_watchdog.py:218 diff=`(now - 121, None, "MUTMUT_SURFACE_NEVER"),`->`(now - 122, None, "MUTMUT_SURFACE_NEVER"),` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 9300 tools/mutmut_silence_watchdog.py:227 diff=`stale = {"jobs": [{"name": "mutmut (1, x)",`->`stale = {"XXjobsXX": [{"name": "mutmut (1, x)",` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 9301 tools/mutmut_silence_watchdog.py:227 diff=`stale = {"jobs": [{"name": "mutmut (1, x)",`->`stale = {"jobs": [{"XXnameXX": "mutmut (1, x)",` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 9302 tools/mutmut_silence_watchdog.py:227 diff=`stale = {"jobs": [{"name": "mutmut (1, x)",`->`stale = {"jobs": [{"name": "XXmutmut (1, x)XX",` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 9303 tools/mutmut_silence_watchdog.py:228 diff=`"status": "in_progress",`->`"XXstatusXX": "in_progress",` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 9304 tools/mutmut_silence_watchdog.py:228 diff=`"status": "in_progress",`->`"status": "XXin_progressXX",` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 9305 tools/mutmut_silence_watchdog.py:229 diff=`"started_at": "2026-12-26T00:00:00Z",`->`"XXstarted_atXX": "2026-12-26T00:00:00Z",` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 9306 tools/mutmut_silence_watchdog.py:229 diff=`"started_at": "2026-12-26T00:00:00Z",`->`"started_at": "XX2026-12-26T00:00:00ZXX",` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 9307 tools/mutmut_silence_watchdog.py:230 diff=`"run_attempt": 1}]}`->`"XXrun_attemptXX": 1}]}` result=equivalent evidence=proof -- renamed/unread key or value; downstream default supplies the same value
- 9308 tools/mutmut_silence_watchdog.py:230 diff=`"run_attempt": 1}]}`->`"run_attempt": 2}]}` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 9309 tools/mutmut_silence_watchdog.py:230 diff=`stale = {"jobs": [{"name": "mutmut (1, x)", / "status": "in_progress", / "started_at": "2026-12-26T00:00:00Z", / "run_attempt": 1}]}`->`stale = None` result=equivalent evidence=proof -- differential class: mutated value is unread or decided identically downstream
- 7111 tools/validate_dispatch_inputs.py:9 diff=`if not re.fullmatch(r"\d+", v or "") or not lo <= int(v) <= hi:`->`if not re.fullmatch(r"\d+", v or "XXXX") or not lo <= int(v) <= hi:` result=equivalent evidence=proof -- XXXX fails the same parse/match/fullmatch as the empty default, same branch

## Run 52057864855 partition (20 = 12 killed + 8 equivalent)

Proof run 52057864855 on proof head 3e36952132eeee2c364452ea9c108d53d7b921f5: universe 9380 = 8948 killed + 185 survived + 247 untested-owned; survivors 185 = 165 documented-equivalent (exact file:line+diff rows already in this doc) + 8 undocumented-equivalent + 12 killable. Rows below are the 20 not previously documented, keyed by exact file:line+diff. Re-enumerated 2026-12-27 after rebase onto main 1fe928d2969bcc9b8c85d435a85f18c28263f092 (enhanced Python PR #433 merged): local coverage enumeration (mutmut==2.5.1, baseline 335 passed) universe 10219 on the merged tree, calibrated against the proof head (local 9386 vs runner 9380, six local-only mutants, id offsets +4 in clean/log_agent.py, +5 by tools/mutmut_grafana.py disk row, +6 by _diag_pressure); ids below are runner-calibrated, lines/diffs are current main. Equivalent rows keep proof ids/lines (clean/log_agent.py and tools/governance_gate.py unchanged proof-to-main, per-file mutant counts identical); killed grafana rows shift -24 ids (the _diag_is_mutmut_parent rewrite) and the proof-head sum(1 for p in procs) 1->2 row is re-keyed to its current analogue counts.get(p["shard"], 0) + 1 -> + 2 at :1500. In row 5852 the diff backtick is written as the six characters \u0060 so the machine row format stays parseable. Killed rows: each mutant applied alone is red against test_kill_207_proof52057864855_diag_pressure_disk_exact, green unmutated (verified 2026-12-27 on proof-head source and re-verified 12/12 exact current mutants after rebase). Equivalent rows: proof sketch per row, source unchanged since proof. Row-block sha256=f5c2f6ed0e78bbdd82dec1f0c6617194b4543ff06888dc229d0c5c23d884e302.

- 1517 clean/log_agent.py:1121 diff=`for a in range(3):`->`for a in range(4):` result=equivalent evidence=proof -- range(3)->range(4) in push(): a==2 raises in both except branches (HTTPError retryable or not, generic Exception) and success returns, so a 4th iteration is unreachable; checks/sleeps/result identical
- 2445 clean/log_agent.py:1866 diff=`return True`->`return False` result=equivalent evidence=proof -- report() return True->False: all three call sites (structural cap=1, watch-query-failed, anomaly_kind) discard the return value; the cap-exceeded return False is likewise unread, so no caller can distinguish
- 2507 clean/log_agent.py:1896 diff=`done = False`->`done = None` result=equivalent evidence=proof -- done=False->None: done is only read in 'if done or time.monotonic() >= deadline' (truthiness) and set True on AUDIT done; None and False decide identically
- 2604 clean/log_agent.py:1968 diff=`echo_n = 0`->`echo_n = None` result=equivalent evidence=proof -- echo_n=0->None in _accounting_recount: echo_n is read only as 'in_echo and echo_n < 15'; in_echo starts False and is set True only in the ##[group]Run branch, which resets echo_n=0 in the same statement, so None is never compared or incremented before reset (short-circuit)
- 3097 clean/log_agent.py:2183 diff=`for attempt in range(1, GH_GET_MAX_ATTEMPTS + 1):`->`for attempt in range(1, GH_GET_MAX_ATTEMPTS + 2):` result=equivalent evidence=proof -- gh_get range(1,GH_GET_MAX_ATTEMPTS+1)->+2: attempt==GH_GET_MAX_ATTEMPTS raises in both except branches, non-retryable HTTP raises, success returns; the extra iteration is unreachable
- 3194 clean/log_agent.py:2258 diff=`for attempt in range(6):`->`for attempt in range(7):` result=equivalent evidence=proof -- fetch_job_log range(6)->range(7): 404 retries only while attempt<5 (sleep+continue), at attempt==5 a 404 raises, other HTTP errors raise, success/redirect returns; a 7th iteration is unreachable
- 3447 clean/log_agent.py:2480 diff=`result["expected_seq"] = cutoff`->`result["XXexpected_seqXX"] = cutoff` result=equivalent evidence=proof -- result['expected_seq'] key renamed: the only reader is result.get('expected_seq', cutoff) with default cutoff, the identical value assigned; DIAG-POLL prints cutoff directly, so the renamed key is unread and the default supplies the same value
- 5852 tools/governance_gate.py:806 diff=`r"(?im)^Failing test:\s*\u0060?(test_\w+)", issue_body or "")`->`r"(?im)^Failing test:\s*\u0060?(test_\w+)", issue_body or "XXXX")` result=equivalent evidence=proof -- issue_body or '' -> or 'XXXX': re.findall pattern requires a literal 'Failing test:' line, 'XXXX' cannot match, so issue_tests is [] either way and the same branch returns
- 8324 tools/mutmut_grafana.py:798 diff=`sample["disk_free_bytes"] = \`->`sample["XXdisk_free_bytesXX"] = \` result=killed evidence=test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone
- 9021 tools/mutmut_grafana.py:1494 diff=`total = sample.get("ram_total_bytes")`->`total = sample.get("XXram_total_bytesXX")` result=killed evidence=test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone
- 9022 tools/mutmut_grafana.py:1494 diff=`total = sample.get("ram_total_bytes")`->`total = None` result=killed evidence=test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone
- 9023 tools/mutmut_grafana.py:1495 diff=`used = sample.get("ram_used_bytes")`->`used = sample.get("XXram_used_bytesXX")` result=killed evidence=test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone
- 9024 tools/mutmut_grafana.py:1495 diff=`used = sample.get("ram_used_bytes")`->`used = None` result=killed evidence=test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone
- 9025 tools/mutmut_grafana.py:1496 diff=`procs = sample.get("procs")`->`procs = sample.get("XXprocsXX")` result=killed evidence=test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone
- 9026 tools/mutmut_grafana.py:1496 diff=`procs = sample.get("procs")`->`procs = None` result=killed evidence=test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone
- 9035 tools/mutmut_grafana.py:1500 diff=`counts[p["shard"]] = counts.get(p["shard"], 0) + 1`->`counts[p["shard"]] = counts.get(p["shard"], 0) + 2` result=killed evidence=test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone
- 9038 tools/mutmut_grafana.py:1502 diff=`and 100.0 * used / total > 85)`->`and 101.0 * used / total > 85)` result=killed evidence=test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone
- 9039 tools/mutmut_grafana.py:1502 diff=`and 100.0 * used / total > 85)`->`and 100.0 / used / total > 85)` result=killed evidence=test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone
- 9041 tools/mutmut_grafana.py:1502 diff=`and 100.0 * used / total > 85)`->`and 100.0 * used / total >= 85)` result=killed evidence=test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone
- 9042 tools/mutmut_grafana.py:1502 diff=`and 100.0 * used / total > 85)`->`and 100.0 * used / total > 86)` result=killed evidence=test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone

## Run 52138399275 smoke partition (19 = 17 killed + 2 equivalent)

Enhanced smoke run 52138399275 on main 6a4f46774e142fd11a7000c15fdc9e3c51af39c6, shards 0-1 survivors-only: universe 10213, killed 660 in shards 0-1, survived 19, guards pass. Survivors shard0: 8040, 8256, 9195, 9196, 9374, 9411, 9576, 9651; shard1: 8258, 8409, 9273, 9309, 9310, 9338, 9414, 9525, 9547, 9713, 9866. Rows below are exact file:line+diff on main 6a4f4677. Killed rows: each mutant applied alone is red against test_kill_207_smoke_52138399275_survivors_exact, green unmutated (verified 2026-12-27, 17/17 red-alone). Equivalent rows: proof sketch per row plus differential probe in the same test, green under the mutant (2/2). Row-block sha256=305f7136fc70060029210f67abcc8fa22205615ada4face741f139c18102d4ba.

- 8040 tools/mutmut_grafana.py:577 diff=`sample["shards"] = None`->`sample["XXshardsXX"] = None` result=equivalent evidence=proof -- sample shards key renamed in diag-env except: sample has no shards key before, heartbeat_diag_line reads sample.get('shards') which is None either way and unavailable['shards']='diag-env' is set by _diag_mark_unavailable, so the returned line is identical; differential probe in kill test asserts shards=unavailable:diag-env exact and stays green under the mutant
- 8256 tools/mutmut_grafana.py:737 diff=`truncated = False`->`truncated = True` result=killed evidence=test_kill_207_smoke_52138399275_survivors_exact:red-alone
- 8258 tools/mutmut_grafana.py:738 diff=`backlog_expired = False`->`backlog_expired = True` result=killed evidence=test_kill_207_smoke_52138399275_survivors_exact:red-alone
- 8409 tools/mutmut_grafana.py:866 diff=`fixture = src[start:] if start >= 0 else ""`->`fixture = src[start:] if start > 0 else ""` result=killed evidence=test_kill_207_smoke_52138399275_survivors_exact:red-alone
- 9195 tools/mutmut_runner.py:258 diff=`while pid > 1:`->`while pid >= 1:` result=killed evidence=test_kill_207_smoke_52138399275_survivors_exact:red-alone
- 9196 tools/mutmut_runner.py:258 diff=`while pid > 1:`->`while pid > 2:` result=killed evidence=test_kill_207_smoke_52138399275_survivors_exact:red-alone
- 9273 tools/mutmut_runner.py:355 diff=`f"remaining={found} killed={sorted(killed)}")`->`f"XXremaining={found} killed={sorted(killed)}XX")` result=killed evidence=test_kill_207_smoke_52138399275_survivors_exact:red-alone
- 9309 tools/mutmut_runner.py:419 diff=`tail = re.sub(r"://[^/@\s]+@", "://[redacted]@", tail)`->`tail = re.sub(r"XX://[^/@\s]+@XX", "://[redacted]@", tail)` result=killed evidence=test_kill_207_smoke_52138399275_survivors_exact:red-alone
- 9310 tools/mutmut_runner.py:419 diff=`tail = re.sub(r"://[^/@\s]+@", "://[redacted]@", tail)`->`tail = re.sub(r"://[^/@\s]+@", "XX://[redacted]@XX", tail)` result=killed evidence=test_kill_207_smoke_52138399275_survivors_exact:red-alone
- 9338 tools/mutmut_runner.py:607 diff=`if remaining <= 0:`->`if remaining < 0:` result=killed evidence=test_kill_207_smoke_52138399275_survivors_exact:red-alone
- 9374 tools/mutmut_runner.py:670 diff=`return 1, {}, time.monotonic() - start`->`return 2, {}, time.monotonic() - start` result=killed evidence=test_kill_207_smoke_52138399275_survivors_exact:red-alone
- 9411 tools/mutmut_runner.py:702 diff=`"rerun_all": False, "baseline_s": None,`->`"XXrerun_allXX": False, "baseline_s": None,` result=killed evidence=test_kill_207_smoke_52138399275_survivors_exact:red-alone
- 9414 tools/mutmut_runner.py:703 diff=`"config": "mutmut_config.py", "config_explicit": False}`->`"XXconfigXX": "mutmut_config.py", "config_explicit": False}` result=killed evidence=test_kill_207_smoke_52138399275_survivors_exact:red-alone
- 9525 tools/mutmut_runner.py:792 diff=`if os.getcwd() not in sys.path:`->`if os.getcwd()  in sys.path:` result=killed evidence=test_kill_207_smoke_52138399275_survivors_exact:red-alone
- 9547 tools/mutmut_runner.py:824 diff=`tests_dirs.extend(glob.glob(path, recursive=True))`->`tests_dirs.extend(glob.glob(path, recursive=False))` result=killed evidence=test_kill_207_smoke_52138399275_survivors_exact:red-alone
- 9576 tools/mutmut_runner.py:855 diff=`open(".enhanced-costs.json")).items()}`->`open("XX.enhanced-costs.jsonXX")).items()}` result=killed evidence=test_kill_207_smoke_52138399275_survivors_exact:red-alone
- 9651 tools/mutmut_runner.py:950 diff=`nodeids = None`->`nodeids = ""` result=equivalent evidence=proof -- nodeids initial None->empty string: nodeids is read only in truthiness positions ('check_order(...) if nodeids else test_files' and 'if survived and nodeids and rerun_all'), and is only ever reassigned to a non-empty argv list or left initial, so None and '' decide identically; differential probe stubbed enhanced run with rerun-all survives identically and stays green under the mutant
- 9713 tools/mutmut_runner.py:1018 diff=`_active_file[0] = None`->`_active_file[1] = None` result=killed evidence=test_kill_207_smoke_52138399275_survivors_exact:red-alone
- 9866 tools/mutmut_runner.py:1178 diff=`check_identity("verdict",`->`check_identity("XXverdictXX",` result=killed evidence=test_kill_207_smoke_52138399275_survivors_exact:red-alone

## Run 52176997157 partition (113 = 92 killed + 21 equivalent)

Proof run 52176997157 on proof head 33ccec7862728b95c6854448272dc993166dca61: universe 10227, terminal shards 9, 12, 24-31 killed 3059 survived 131, g1 partial real survivors 66, recoverable real survivors 197 = 78 documented-equivalent + 21 undocumented-equivalent + 98 killable; terminal 131 = 45 + 14 + 72, partial 66 = 33 + 7 + 26; shards 0-7 and 16-23 unknown (5151 owned, 0 tested), never triaged away. Rows below are the 113 not previously documented (92 killed + 21 equivalent; 6 killed rows for the deleted pycache-walk removed by the #431 warm-bytecode fix), keyed by exact file:line+diff re-keyed to main fc9fb499a5ac4e4479857b01fa438458a1bc4239 (proof-head ids kept; runner lines shift from the #444 baseline-slot fold, grafana/governance lines unchanged; #447 merged as ef1be0794c39b0b85576e3ca96fbecd8734651ce, source files unchanged, rows unchanged). Killed rows: each mutant applied alone is red against its named kill test, green unmutated (verified 2026-12-28, 92/92 red-alone after warm-bytecode row removal). Equivalent rows: proof sketch per row. Row-block sha256=92a6d3733976a1100d9a59292ddcb7b83b9f0b2ab07808890a063a1d1035a547.

- 5336 tools/governance_gate.py:399 diff=`if not (fn.startswith("test_") and fn.endswith(".py")):`->`if not (fn.startswith("test_") or fn.endswith(".py")):` result=killed evidence=test_kill_207_proof52176997157_governance_exact:red-alone
- 8249 tools/mutmut_grafana.py:730 diff=`if time.monotonic() >= deadline:`->`if time.monotonic() > deadline:` result=equivalent evidence=proof -- deadline >= -> > at exactly deadline: else-branch backlog loop first shard check (grafana:740 >=) or post-loop recheck (:768) marks same unavailable:deadline set; empty shards caught by recheck
- 8293 tools/mutmut_grafana.py:765 diff=`scan_left -= len(chunk)`->`scan_left += len(chunk)` result=killed evidence=test_kill_207_proof52176997157_grafana_exact:red-alone
- 8366 tools/mutmut_grafana.py:826 diff=`"push_fails": state.get("push_fails", 0)})`->`"XXpush_failsXX": state.get("push_fails", 0)})` result=killed evidence=test_kill_207_proof52176997157_grafana_exact:red-alone
- 8368 tools/mutmut_grafana.py:826 diff=`"push_fails": state.get("push_fails", 0)})`->`"push_fails": state.get("push_fails", 1)})` result=killed evidence=test_kill_207_proof52176997157_grafana_exact:red-alone
- 9003 tools/mutmut_grafana.py:1466 diff=`groups = {k: v for k, v in state.items() if k != "_run"}`->`groups = {k: v for k, v in state.items() if k != "XX_runXX"}` result=killed evidence=test_kill_207_proof52176997157_grafana_exact:red-alone
- 9044 tools/mutmut_grafana.py:1503 diff=`or sum(counts.values()) > 128`->`or sum(counts.values()) >= 128` result=killed evidence=test_kill_207_proof52176997157_grafana_exact:red-alone
- 9046 tools/mutmut_grafana.py:1504 diff=`or max(counts.values(), default=0) > 32)`->`or max(counts.values(), default=1) > 32)` result=equivalent evidence=proof -- max(counts,default=0->1)>32: empty counts 1>32 false same as 0; non-empty default unused
- 9060 tools/mutmut_runner.py:106 diff=`_cli_entry = [False]  # True only via __main__ (re-exec gate)`->`_cli_entry = [True]  # True only via __main__ (re-exec gate)` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9066 tools/mutmut_runner.py:113 diff=`f"enh-{os.getpid()}-{os.urandom(8).hex()}")`->`f"enh-{os.getpid()}-{os.urandom(9).hex()}")` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9067 tools/mutmut_runner.py:113 diff=`f"enh-{os.getpid()}-{os.urandom(8).hex()}")`->`f"XXenh-{os.getpid()}-{os.urandom(8).hex()}XX")` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9076 tools/mutmut_runner.py:122 diff=`key=lambda p: (costs.get(p[1], float("inf")), p[0]))]`->`key=lambda p: (costs.get(p[1], float("inf")), p[1]))]` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9107 tools/mutmut_runner.py:186 diff=`if child.type == "operator" and child.value == "->":`->`if child.type == "XXoperatorXX" and child.value == "->":` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9109 tools/mutmut_runner.py:186 diff=`if child.type == "operator" and child.value == "->":`->`if child.type == "operator" and child.value == "XX->XX":` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9111 tools/mutmut_runner.py:187 diff=`return_annotation = True`->`return_annotation = False` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9112 tools/mutmut_runner.py:187 diff=`return_annotation = True`->`return_annotation = None` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9115 tools/mutmut_runner.py:189 diff=`and child.value == ":":`->`and child.value != ":":` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9117 tools/mutmut_runner.py:188 diff=`if return_annotation and child.type == "operator" \`->`if return_annotation or child.type == "operator" \` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9119 tools/mutmut_runner.py:190 diff=`return_annotation = False`->`return_annotation = None` result=equivalent evidence=proof -- return_annotation False->None initial: only truth-tested, set True/False on ->/: operators before any distinguishing read
- 9168 tools/mutmut_runner.py:224 diff=`continue`->`break` result=equivalent evidence=proof -- exclude_line continue->break in candidate loop: exclude_line is per-line, every remaining candidate on the node is excluded too; same sites
- 9192 tools/mutmut_runner.py:255 diff=`def _ancestor_pids(proc_root="/proc"):`->`def _ancestor_pids(proc_root="XX/procXX"):` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9232 tools/mutmut_runner.py:301 diff=`if pgrp == worker or session == worker:`->`if pgrp == worker and session == worker:` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9235 tools/mutmut_runner.py:304 diff=`while ppid > 1 and ppid not in seen:`->`while ppid >= 1 and ppid not in seen:` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9236 tools/mutmut_runner.py:304 diff=`while ppid > 1 and ppid not in seen:`->`while ppid > 2 and ppid not in seen:` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9238 tools/mutmut_runner.py:304 diff=`while ppid > 1 and ppid not in seen:`->`while ppid > 1 or ppid not in seen:` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9248 tools/mutmut_runner.py:315 diff=`def sweep_orphans(root=None, proc_root="/proc", deadline_s=5.0):`->`def sweep_orphans(root=None, proc_root="/proc", deadline_s=6.0):` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9274 tools/mutmut_runner.py:352 diff=`if time.monotonic() >= deadline:`->`if time.monotonic() > deadline:` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9282 tools/mutmut_runner.py:382 diff=`break`->`continue` result=equivalent evidence=proof -- killpg ProcessLookupError break->continue: group already gone, SIGKILL stage raises ProcessLookupError identically, _group_gone verdict same
- 9284 tools/mutmut_runner.py:383 diff=`deadline = time.monotonic() + (5.0 if sig == signal.SIGTERM`->`deadline = time.monotonic() + (6.0 if sig == signal.SIGTERM` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9285 tools/mutmut_runner.py:383 diff=`deadline = time.monotonic() + (5.0 if sig == signal.SIGTERM`->`deadline = time.monotonic() + (5.0 if sig != signal.SIGTERM` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9286 tools/mutmut_runner.py:384 diff=`else 2.0)`->`else 3.0)` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9288 tools/mutmut_runner.py:385 diff=`while time.monotonic() < deadline:`->`while time.monotonic() <= deadline:` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9299 tools/mutmut_runner.py:410 diff=`tail = fh.read().decode("utf-8", "replace")`->`tail = fh.read().decode("utf-8", "XXreplaceXX")` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9302 tools/mutmut_runner.py:414 diff=`if len(value) >= 8 and any(`->`if len(value) > 8 and any(` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9303 tools/mutmut_runner.py:414 diff=`if len(value) >= 8 and any(`->`if len(value) >= 9 and any(` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9304 tools/mutmut_runner.py:415 diff=`word in key.upper() for word in`->`word not in key.upper() for word in` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9306 tools/mutmut_runner.py:416 diff=`("TOKEN", "SECRET", "PASSWORD", "API_KEY", "KEY",`->`("TOKEN", "XXSECRETXX", "PASSWORD", "API_KEY", "KEY",` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9307 tools/mutmut_runner.py:416 diff=`("TOKEN", "SECRET", "PASSWORD", "API_KEY", "KEY",`->`("TOKEN", "SECRET", "XXPASSWORDXX", "API_KEY", "KEY",` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9308 tools/mutmut_runner.py:416 diff=`("TOKEN", "SECRET", "PASSWORD", "API_KEY", "KEY",`->`("TOKEN", "SECRET", "PASSWORD", "XXAPI_KEYXX", "KEY",` result=equivalent evidence=proof -- API_KEY word ->XXAPI_KEYXX: any key containing API_KEY also contains KEY, still in redaction word tuple; same redaction set
- 9309 tools/mutmut_runner.py:416 diff=`("TOKEN", "SECRET", "PASSWORD", "API_KEY", "KEY",`->`("TOKEN", "SECRET", "PASSWORD", "API_KEY", "XXKEYXX",` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9318 tools/mutmut_runner.py:437 diff=`print("enhanced child output tail:\n" + tail, flush=True)`->`print("XXenhanced child output tail:\nXX" + tail, flush=True)` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9320 tools/mutmut_runner.py:437 diff=`print("enhanced child output tail:\n" + tail, flush=True)`->`print("enhanced child output tail:\n" + tail, flush=False)` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9321 tools/mutmut_runner.py:505 diff=`def run_tests_forked(nodeids, timeout_s, cap_s=300.0,`->`def run_tests_forked(nodeids, timeout_s, cap_s=301.0,` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9323 tools/mutmut_runner.py:523 diff=`out_fd, out_path = tempfile.mkstemp(prefix="enh-child-")`->`out_fd, out_path = tempfile.mkstemp(prefix="XXenh-child-XX")` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9336 tools/mutmut_runner.py:587 diff=`timed_out = False`->`timed_out = None` result=equivalent evidence=proof -- timed_out False->None: only truth-tested (if timed_out), set True on deadline; None/False decide identically
- 9352 tools/mutmut_runner.py:616 diff=`payload += chunk`->`payload = chunk` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9354 tools/mutmut_runner.py:619 diff=`break  # grandchildren may hold the pipe open`->`continue  # grandchildren may hold the pipe open` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9361 tools/mutmut_runner.py:630 diff=`break`->`continue` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9362 tools/mutmut_runner.py:631 diff=`chunk = os.read(read_fd, 65536)`->`chunk = os.read(read_fd, 65537)` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9366 tools/mutmut_runner.py:634 diff=`payload += chunk`->`payload = chunk` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9376 tools/mutmut_runner.py:664 diff=`print(f"enhanced-orphan-sweep killed={swept} "`->`print(f"XXenhanced-orphan-sweep killed={swept} XX"` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9377 tools/mutmut_runner.py:665 diff=`f"after=timeout", flush=True)`->`f"XXafter=timeoutXX", flush=True)` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9378 tools/mutmut_runner.py:665 diff=`f"after=timeout", flush=True)`->`f"after=timeout", flush=False)` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9379 tools/mutmut_runner.py:666 diff=`if timeout_s <= cap_s:`->`if timeout_s < cap_s:` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9380 tools/mutmut_runner.py:668 diff=`f"REJECT enhanced-timeout bound_s={timeout_s} "`->`f"XXREJECT enhanced-timeout bound_s={timeout_s} XX"` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9381 tools/mutmut_runner.py:669 diff=`f"nodeids={len(nodeids)}")`->`f"XXnodeids={len(nodeids)}XX")` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9394 tools/mutmut_runner.py:681 diff=`flush=True)`->`flush=False)` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9395 tools/mutmut_runner.py:682 diff=`elapsed = time.monotonic() - start`->`elapsed = time.monotonic() + start` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9401 tools/mutmut_runner.py:683 diff=`if not os.WIFEXITED(status) or os.WEXITSTATUS(status) != 0 \`->`if not os.WIFEXITED(status) and os.WEXITSTATUS(status) != 0 \` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9410 tools/mutmut_runner.py:696 diff=`_last_child_output = [""]`->`_last_child_output = ["XXXX"]` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9438 tools/mutmut_runner.py:711 diff=`f"REJECT enhanced-arg missing-value arg={arg!r}")`->`f"XXREJECT enhanced-arg missing-value arg={arg!r}XX")` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9441 tools/mutmut_runner.py:713 diff=`i += 1`->`i = 1` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9445 tools/mutmut_runner.py:714 diff=`opts["paths"] = argv[i].split(",")`->`opts["paths"] = argv[i].split("XX,XX")` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9453 tools/mutmut_runner.py:717 diff=`opts["tests_dirs"] = argv[i].split(",")`->`opts["tests_dirs"] = argv[i].split("XX,XX")` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9475 tools/mutmut_runner.py:726 diff=`opts["use_coverage"] = True`->`opts["XXuse_coverageXX"] = True` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9476 tools/mutmut_runner.py:726 diff=`opts["use_coverage"] = True`->`opts["use_coverage"] = False` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9477 tools/mutmut_runner.py:726 diff=`opts["use_coverage"] = True`->`opts["use_coverage"] = None` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9548 tools/mutmut_runner.py:815 diff=`f"REJECT enhanced-config-missing path={opts['config']!r}")`->`f"XXREJECT enhanced-config-missing path={opts['config']!r}XX")` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9550 tools/mutmut_runner.py:819 diff=`"mutmut_config_enhanced", opts["config"])`->`"XXmutmut_config_enhancedXX", opts["config"])` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9562 tools/mutmut_runner.py:831 diff=`covered = {}`->`covered = None` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9564 tools/mutmut_runner.py:834 diff=`test_command="python3 /tmp/mutmut_runner.py",`->`test_command="XXpython3 /tmp/mutmut_runner.pyXX",` result=equivalent evidence=proof -- test_command XX-wrapped: enhanced path reads only argv[2:] nodeids appended by pre_mutation; first two tokens never executed/compared
- 9565 tools/mutmut_runner.py:836 diff=`baseline_time_elapsed=0.0,`->`baseline_time_elapsed=1.0,` result=equivalent evidence=proof -- baseline_time_elapsed 0.0->1.0 in Config: overwritten config.baseline_time_elapsed=baseline before enumeration/any read
- 9568 tools/mutmut_runner.py:838 diff=`dict_synonyms=[""], total=0, using_testmon=False,`->`dict_synonyms=["XXXX"], total=0, using_testmon=False,` result=equivalent evidence=proof -- config dict_synonyms ['']->['XXXX']: enumeration passes [''] explicitly to add_mutations_by_file and [] to capture_sites; config field unread in enhanced path
- 9569 tools/mutmut_runner.py:838 diff=`dict_synonyms=[""], total=0, using_testmon=False,`->`dict_synonyms=[""], total=1, using_testmon=False,` result=equivalent evidence=proof -- config total 0->1: overwritten config.total=total after enumeration before any read
- 9570 tools/mutmut_runner.py:838 diff=`dict_synonyms=[""], total=0, using_testmon=False,`->`dict_synonyms=[""], total=0, using_testmon=True,` result=equivalent evidence=proof -- using_testmon False->True: read only in mutmut tests_pass, never called by enhanced engine
- 9592 tools/mutmut_runner.py:885 diff=`opts["test_files"], timeout_s=600.0, cap_s=600.0,`->`opts["test_files"], timeout_s=601.0, cap_s=600.0,` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9593 tools/mutmut_runner.py:885 diff=`opts["test_files"], timeout_s=600.0, cap_s=600.0,`->`opts["test_files"], timeout_s=600.0, cap_s=601.0,` result=equivalent evidence=proof -- baseline cap_s 600->601 with timeout_s=600: deadline=min=600 and timeout<=cap true both ways; identical
- 9596 tools/mutmut_runner.py:906 diff=`flush=True)`->`flush=False)` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9613 tools/mutmut_runner.py:917 diff=`mutations_by_file, filename, [""], config)`->`mutations_by_file, filename, ["XXXX"], config)` result=equivalent evidence=proof -- add_mutations dict_synonyms ['']->['XXXX']: neither '' nor XXXX is a name node value; 'dict' synonym added both ways; same enumeration
- 9623 tools/mutmut_runner.py:929 diff=`config.total = total`->`config.total = None` result=equivalent evidence=proof -- config.total=total->None: local total used for print/done; config.total unread after assignment in enhanced path (pre_mutation does not read it)
- 9626 tools/mutmut_runner.py:933 diff=`print(f"enhanced-enumeration mutants={total} hash={enum_hash} "`->`print(f"XXenhanced-enumeration mutants={total} hash={enum_hash} XX"` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9649 tools/mutmut_runner.py:945 diff=`done += 1`->`done = 1` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9650 tools/mutmut_runner.py:945 diff=`done += 1`->`done -= 1` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9651 tools/mutmut_runner.py:945 diff=`done += 1`->`done += 2` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9655 tools/mutmut_runner.py:948 diff=`counts.get(cached[mutation_id], 0) + 1`->`counts.get(cached[mutation_id], 1) + 1` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9656 tools/mutmut_runner.py:948 diff=`counts.get(cached[mutation_id], 0) + 1`->`counts.get(cached[mutation_id], 0) - 1` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9657 tools/mutmut_runner.py:948 diff=`counts.get(cached[mutation_id], 0) + 1`->`counts.get(cached[mutation_id], 0) + 2` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9694 tools/mutmut_runner.py:991 diff=`if survived and nodeids and opts["rerun_all"]:`->`if survived or nodeids and opts["rerun_all"]:` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9700 tools/mutmut_runner.py:990 diff=`survived = map_exit(rc) == 0`->`survived = map_exit(rc) != 0` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9701 tools/mutmut_runner.py:990 diff=`survived = map_exit(rc) == 0`->`survived = map_exit(rc) == 1` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9702 tools/mutmut_runner.py:990 diff=`survived = map_exit(rc) == 0`->`survived = None` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9712 tools/mutmut_runner.py:1008 diff=`print(f"REJECT enhanced-worker-crash "`->`print(f"XXREJECT enhanced-worker-crash XX"` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9713 tools/mutmut_runner.py:1009 diff=`f"mutant={filename}:"`->`f"XXmutant={filename}:XX"` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9714 tools/mutmut_runner.py:1010 diff=`f"{mutation_id.line_number + 1}:"`->`f"{mutation_id.line_number - 1}:"` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9715 tools/mutmut_runner.py:1010 diff=`f"{mutation_id.line_number + 1}:"`->`f"{mutation_id.line_number + 2}:"` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9716 tools/mutmut_runner.py:1010 diff=`f"{mutation_id.line_number + 1}:"`->`f"XX{mutation_id.line_number + 1}:XX"` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9717 tools/mutmut_runner.py:1011 diff=`f"{mutation_id.index} "`->`f"XX{mutation_id.index} XX"` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9718 tools/mutmut_runner.py:1012 diff=`f"verdict={status}", flush=True)`->`f"XXverdict={status}XX", flush=True)` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9719 tools/mutmut_runner.py:1012 diff=`f"verdict={status}", flush=True)`->`f"verdict={status}", flush=False)` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9728 tools/mutmut_runner.py:1026 diff=`while True:`->`while False:` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9753 tools/mutmut_runner.py:1043 diff=`code |= 2`->`code = 2` result=equivalent evidence=proof -- code|=2 -> code=2: code starts 0 and this is the first bit set; later |=4/|=8 give identical exit code
- 9757 tools/mutmut_runner.py:1045 diff=`code |= 4`->`code = 4` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9787 tools/mutmut_runner.py:1074 diff=`for a in (i - 1, i, i + 1):`->`for a in (i + 1, i, i + 1):` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9788 tools/mutmut_runner.py:1074 diff=`for a in (i - 1, i, i + 1):`->`for a in (i - 2, i, i + 1):` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9847 tools/mutmut_runner.py:1137 diff=`hash_of_tests="verdict-identity", post_mutation=None,`->`hash_of_tests="XXverdict-identityXX", post_mutation=None,` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9848 tools/mutmut_runner.py:1139 diff=`paths_to_mutate=["target.py"],`->`paths_to_mutate=["XXtarget.pyXX"],` result=equivalent evidence=proof -- paths_to_mutate ['target.py']->['XXtarget.pyXX'] in verdict gate: field read only by mutmut run() force-unload, gate calls run_mutation directly; unread
- 9849 tools/mutmut_runner.py:1141 diff=`no_progress=True, ci=False, rerun_all=False)`->`no_progress=False, ci=False, rerun_all=False)` result=equivalent evidence=proof -- no_progress True->False in verdict gate: Progress only constructed by mutmut run(), gate calls run_mutation; unread
- 9850 tools/mutmut_runner.py:1141 diff=`no_progress=True, ci=False, rerun_all=False)`->`no_progress=True, ci=True, rerun_all=False)` result=equivalent evidence=proof -- ci False->True in verdict gate: config.ci has no reader in mutmut 2.5.1; unread
- 9851 tools/mutmut_runner.py:1141 diff=`no_progress=True, ci=False, rerun_all=False)`->`no_progress=True, ci=False, rerun_all=True)` result=equivalent evidence=proof -- rerun_all False->True in verdict gate: rerun only if test_command != default; gate never alters test_command (pre_mutation None)
- 9865 tools/mutmut_runner.py:1157 diff=`mutmut.run_mutation(ctx, lambda _line: None)))`->`mutmut.run_mutation(ctx, lambda _line: 0)))` result=equivalent evidence=proof -- run_mutation callback lambda _line: None->0: callback return value ignored by run_mutation/tests_pass
- 9875 tools/mutmut_runner.py:1176 diff=`check_identity("verdict", enumeration_hash(reference),`->`check_identity("XXverdictXX", enumeration_hash(reference),` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9897 tools/mutmut_runner.py:1192 diff=`print(f"REJECT enhanced-arg arg={argv[1]!r}", flush=True)`->`print(f"XXREJECT enhanced-arg arg={argv[1]!r}XX", flush=True)` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone
- 9898 tools/mutmut_runner.py:1192 diff=`print(f"REJECT enhanced-arg arg={argv[1]!r}", flush=True)`->`print(f"REJECT enhanced-arg arg={argv[1]!r}", flush=False)` result=killed evidence=test_kill_207_proof52176997157_runner_exact:red-alone

## Run 52230224604 subset smoke survivors (2 = 2 killed + 0 equivalent)

Subset smoke run 52230224604 on main 48aeef1de0b0488f41c2d884db01530178f48ab2, shards 0-1 resume=false: universe 10376, owned 662 = 660 killed + 2 survived (shard1: 2769, 9461), baselines 351 passed both shards, guards/diag pass. Exact diffs from the shard1 checkpoint cache (mutmut-checkpoint-32-1): 2769 was False->None on the endgroup reset (truthiness-equivalent as written, restructured False->0 in PR #455 so the surviving form is 0->1 truthy), 9461 was the progress elapsed_s sign flip last_progress-start -> last_progress+start (not a precision mutant; the isdigit-only assert merged in PR #455 did not kill it, value-range assert added in this motion). Rows below are exact file:line+diff on main ceb23d3f13e179d015713ac0b6c7d90873905d64. Killed rows: each mutant applied alone is red against its named test, green unmutated (verified 2026-12-28, 2/2 red-alone). Row-block sha256=d7c1947df3f1c443b47407af5c58e39770e21c58ffe827fc5752961864018394.

- 2769 clean/log_agent.py:2025 diff=`in_echo = in_env = 0; c["group_headers"] += 1; continue`->`in_echo = in_env = 1; c["group_headers"] += 1; continue` result=killed evidence=test_accounting:red-alone
- 9461 tools/mutmut_runner.py:604 diff=`f"elapsed_s={last_progress - start:.0f}",`->`f"elapsed_s={last_progress + start:.0f}",` result=killed evidence=test_mutmut_baseline_slots_444_exact:red-alone

## Run 52266220316 subset re-smoke survivors (15 = 11 killed + 4 equivalent)

Subset re-smoke run 52266220316 on main c6a71f73ee0583f9389b66aff0bbc08b6d66cb2d, shards 0-1 resume=false: universe 10387, owned 658 = 643 killed + 15 survived, all tools/mutmut_runner.py undocumented, hang-class elapsed 221-305s, guards/diag pass, record docs/live-log-records/52266220316.md. Rows below are exact file:line+diff on that head (mutmut_runner.py unchanged by PR #459/#460, lines re-verified on settled main). Killed rows: each mutant applied alone is red against test_kill_207_smoke52266220316_runner_exact, green unmutated (verified 2026-12-28, 11/11 red-alone, fast unit seams, no 221-305s waits). Equivalent rows carry their proof after `--`. Row-block sha256=be7dad1828d93092875ff80ac87c8d8155c7c7ef750641371ea6ad7c4519e0ba.

- 9531 tools/mutmut_runner.py:673 diff=`_done, status = os.waitpid(pid, 0)`->`_done, status = os.waitpid(pid, 1)` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone
- 9639 tools/mutmut_runner.py:737 diff=`"REJECT enhanced-arg baseline-s "`->`"XXREJECT enhanced-arg baseline-s XX"` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone
- 9640 tools/mutmut_runner.py:738 diff=`f"value={argv[i]!r}")`->`f"XXvalue={argv[i]!r}XX")` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone
- 9698 tools/mutmut_runner.py:833 diff=`swallow_output=True,`->`swallow_output=False,` result=equivalent evidence=proof -- swallow_output True->False in enhanced Config: read only on mutmut pre/post_mutation callback branches and run_mutation_tests progress, both None/never called by the enhanced engine (own fork worker, add_mutations_by_file only); unread
- 9827 tools/mutmut_runner.py:961 diff=`counts["skipped"] += 1`->`counts["skipped"] = 1` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone
- 9855 tools/mutmut_runner.py:994 diff=`timeout_s=baseline * 10.0, cap_s=300.0)`->`timeout_s=baseline / 10.0, cap_s=300.0)` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone
- 9856 tools/mutmut_runner.py:994 diff=`timeout_s=baseline * 10.0, cap_s=300.0)`->`timeout_s=baseline * 11.0, cap_s=300.0)` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone
- 9857 tools/mutmut_runner.py:994 diff=`timeout_s=baseline * 10.0, cap_s=300.0)`->`timeout_s=baseline * 10.0, cap_s=301.0)` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone
- 9975 tools/mutmut_runner.py:1089 diff=`if len(reference) < 100 or len(statuses) != len(reference):`->`if len(reference) <= 100 or len(statuses) != len(reference):` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone
- 9976 tools/mutmut_runner.py:1089 diff=`if len(reference) < 100 or len(statuses) != len(reference):`->`if len(reference) < 101 or len(statuses) != len(reference):` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone
- 10022 tools/mutmut_runner.py:1153 diff=`source=source, index=0)`->`source=source, index=1)` result=equivalent evidence=proof -- Context index 0->1 in verdict-identity reference: mutmut mutate_node resets index=0 on the first line change and the fixture first mutatable node is not on line 0, so the initial index is overwritten before any mutation candidate; identical
- 10048 tools/mutmut_runner.py:1185 diff=`f"hash={enumeration_hash(rows)}", flush=True)`->`f"XXhash={enumeration_hash(rows)}XX", flush=True)` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone
- 10049 tools/mutmut_runner.py:1185 diff=`f"hash={enumeration_hash(rows)}", flush=True)`->`f"hash={enumeration_hash(rows)}", flush=False)` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone
- 10095 tools/mutmut_runner.py:1249 diff=`rc = 1`->`rc = 2` result=equivalent evidence=proof -- rc 1->2 on subprocess timeout: rc is consumed only by map_exit(rc) which maps every nonzero to 1; identical
- 10096 tools/mutmut_runner.py:1249 diff=`rc = 1`->`rc = None` result=equivalent evidence=proof -- rc 1->None on subprocess timeout: rc is consumed only by map_exit(rc) which maps None (not == 0) to 1; identical

## Run 52321739960 proof survivors new partition (66 = 48 killed + 18 equivalent)

Proof run 52321739960 head 3953cb3a8b4b68db769da6d7d0fbf69df9a5bcec, universe 10387, enumeration hash ca7abcdfcc6b2c78bb734637e9277fad9033277ef5ddbdf8d4da4b9c938b4861. Survivors observed 145 = 79 documented equivalent above + 66 new partitioned here (48 killed red-alone in test_kill_207_proof52321739960_runner_exact / test_kill_207_proof52321739960_other_exact + 18 equivalent with per-row proof); group0 partial (shard4 dead, #467), group3 unmeasured (#464), so this partition covers observed survivors only and a fresh exact proof remains owed under #207. Row-block sha256=f6344f1db6fce8fc2098f15b19ce62e3eb46312f164de8dc2f14ba6bfa38adde

- 5859 tools/governance_gate.py:780 diff=`len(re.findall(r"Duplicate of #(\d+)", body)) == 1 and int(re.findall(r"Duplicate of #(\d+)", body)[0]) in ({i.get("number") for i in bundle.get("open_issues") or []} | {i.get("number") for i in bundle.get("closed_issues") or [] if i.get("state_reason") == "completed"})):`->`len(re.findall(r"Duplicate of #(\d+)", body)) == 1 and int(re.findall(r"Duplicate of #(\d+)", body)[0]) in ({i.get("number") for i in bundle.get("open_issues") or []} | {i.get("XXnumberXX") for i in bundle.get("closed_issues") or [] if i.get("state_reason") == "completed"})):` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone
- 5860 tools/governance_gate.py:780 diff=`len(re.findall(r"Duplicate of #(\d+)", body)) == 1 and int(re.findall(r"Duplicate of #(\d+)", body)[0]) in ({i.get("number") for i in bundle.get("open_issues") or []} | {i.get("number") for i in bundle.get("closed_issues") or [] if i.get("state_reason") == "completed"})):`->`len(re.findall(r"Duplicate of #(\d+)", body)) == 1 and int(re.findall(r"Duplicate of #(\d+)", body)[0]) in ({i.get("number") for i in bundle.get("open_issues") or []} | {i.get("number") for i in bundle.get("XXclosed_issuesXX") or [] if i.get("state_reason") == "completed"})):` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone
- 5861 tools/governance_gate.py:780 diff=`len(re.findall(r"Duplicate of #(\d+)", body)) == 1 and int(re.findall(r"Duplicate of #(\d+)", body)[0]) in ({i.get("number") for i in bundle.get("open_issues") or []} | {i.get("number") for i in bundle.get("closed_issues") or [] if i.get("state_reason") == "completed"})):`->`len(re.findall(r"Duplicate of #(\d+)", body)) == 1 and int(re.findall(r"Duplicate of #(\d+)", body)[0]) in ({i.get("number") for i in bundle.get("open_issues") or []} | {i.get("number") for i in bundle.get("closed_issues") and [] if i.get("state_reason") == "completed"})):` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone
- 5864 tools/governance_gate.py:780 diff=`len(re.findall(r"Duplicate of #(\d+)", body)) == 1 and int(re.findall(r"Duplicate of #(\d+)", body)[0]) in ({i.get("number") for i in bundle.get("open_issues") or []} | {i.get("number") for i in bundle.get("closed_issues") or [] if i.get("state_reason") == "completed"})):`->`len(re.findall(r"Duplicate of #(\d+)", body)) == 1 and int(re.findall(r"Duplicate of #(\d+)", body)[0]) in ({i.get("number") for i in bundle.get("open_issues") or []} | {i.get("number") for i in bundle.get("closed_issues") or [] if i.get("state_reason") == "XXcompletedXX"})):` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone
- 5880 tools/governance_gate.py:784 diff=`(issue.get("state_reason") == "completed" and (not re.search(r"Acceptance verified|COMPLETE|Done\.", body) or not re.search(r"PR #\d+|run \d+|main [0-9a-f]{7}", body))) or \`->`(issue.get("state_reason") == "completed" and (not re.search(r"Acceptance verified|COMPLETE|Done\.", body) and not re.search(r"PR #\d+|run \d+|main [0-9a-f]{7}", body))) or \` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone
- 7555 tools/mutmut_grafana.py:208 diff=`+ ([f"shard-zero-progress:{','.join(zero)}"] if zero else [])`->`+ ([f"shard-zero-progress:{'XX,XX'.join(zero)}"] if zero else [])` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone
- 8168 tools/mutmut_grafana.py:632 diff=`cache_bytes += os.path.getsize(cache_path)`->`cache_bytes = os.path.getsize(cache_path)` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone
- 9161 tools/mutmut_runner.py:179 diff=`source=source, index=0)`->`source=source, index=1)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9163 tools/mutmut_runner.py:180 diff=`tree = parse(ctx.source, error_recovery=False)`->`tree = parse(ctx.source, error_recovery=True)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9185 tools/mutmut_runner.py:198 diff=`if node.type in ("tfpdef", "import_from", "import_name"):`->`if node.type in ("XXtfpdefXX", "import_from", "import_name"):` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9186 tools/mutmut_runner.py:198 diff=`if node.type in ("tfpdef", "import_from", "import_name"):`->`if node.type in ("tfpdef", "XXimport_fromXX", "import_name"):` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9221 tools/mutmut_runner.py:214 diff=`if node.type == "annassign" and len(node.children) == 2:`->`if node.type == "XXannassignXX" and len(node.children) == 2:` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9223 tools/mutmut_runner.py:214 diff=`if node.type == "annassign" and len(node.children) == 2:`->`if node.type == "annassign" and len(node.children) == 3:` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9246 tools/mutmut_runner.py:247 diff=`out = tree.get_code().replace(" not not ", " ")`->`out = tree.get_code().replace("XX XX", " ")` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9315 tools/mutmut_runner.py:328 diff=`"ENHANCED_SHARD_MARKER")`->`"XXENHANCED_SHARD_MARKERXX")` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9332 tools/mutmut_runner.py:340 diff=`if cwd == root or cwd.startswith(root + "/"):`->`if cwd == root or cwd.startswith(root + "XX/XX"):` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9339 tools/mutmut_runner.py:356 diff=`time.sleep(0.05)`->`time.sleep(1.05)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9340 tools/mutmut_runner.py:361 diff=`os.killpg(pid, 0)`->`os.killpg(pid, 1)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9356 tools/mutmut_runner.py:408 diff=`fh.seek(0, os.SEEK_END)`->`fh.seek(1, os.SEEK_END)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9384 tools/mutmut_runner.py:429 diff=`head = "\n".join(summary[:5]) + "\n"`->`head = "XX\nXX".join(summary[:5]) + "\n"` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9385 tools/mutmut_runner.py:429 diff=`head = "\n".join(summary[:5]) + "\n"`->`head = "\n".join(summary[:6]) + "\n"` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9387 tools/mutmut_runner.py:429 diff=`head = "\n".join(summary[:5]) + "\n"`->`head = "\n".join(summary[:5]) + "XX\nXX"` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9390 tools/mutmut_runner.py:430 diff=`bounded = head + bounded[-(limit - len(head)):]`->`bounded = head + bounded[+(limit - len(head)):]` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9411 tools/mutmut_runner.py:460 diff=`os.O_CREAT | os.O_RDWR, 0o644)`->`os.O_CREAT & os.O_RDWR, 0o644)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9412 tools/mutmut_runner.py:460 diff=`os.O_CREAT | os.O_RDWR, 0o644)`->`os.O_CREAT | os.O_RDWR, 421)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9419 tools/mutmut_runner.py:470 diff=`f"slots={slots} waited_s={waited:.0f}")`->`f"XXslots={slots} waited_s={waited:.0f}XX")` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9468 tools/mutmut_runner.py:593 diff=`"MUTMUT_PHASE_PROGRESS_S", "60"))`->`"MUTMUT_PHASE_PROGRESS_S", "XX60XX"))` result=equivalent evidence=proof -- MUTMUT_PHASE_PROGRESS_S default 'XX60XX': float() raises ValueError, except sets progress_s=60.0, identical to float('60'); env-set case overrides both
- 9472 tools/mutmut_runner.py:599 diff=`if progress_label and progress_s > 0 and \`->`if progress_label and progress_s >= 0 and \` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9474 tools/mutmut_runner.py:600 diff=`time.monotonic() - last_progress \`->`time.monotonic() + last_progress \` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9490 tools/mutmut_runner.py:611 diff=`min(remaining, 0.5))`->`min(remaining, 1.5))` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9552 tools/mutmut_runner.py:692 diff=`_active_child[0] = None`->`_active_child[0] = ""` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9577 tools/mutmut_runner.py:707 diff=`if arg in ("--paths-to-mutate", "--tests-dir",`->`if arg in ("--paths-to-mutate", "XX--tests-dirXX",` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9649 tools/mutmut_runner.py:744 diff=`raise RuntimeError("REJECT enhanced-arg paths-to-mutate empty")`->`raise RuntimeError("XXREJECT enhanced-arg paths-to-mutate emptyXX")` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9668 tools/mutmut_runner.py:791 diff=`sys.dont_write_bytecode = False`->`sys.dont_write_bytecode = None` result=equivalent evidence=proof -- sys.dont_write_bytecode None vs False: CPython reads the flag by truthiness only; bytecode writing enabled identically (PYTHONDONTWRITEBYTECODE popped above)
- 9677 tools/mutmut_runner.py:812 diff=`mutmut_config = None`->`mutmut_config = ""` result=equivalent evidence=proof -- mutmut_config '' vs None: overwritten when config file exists; otherwise only read is 'is not None and hasattr(pre_mutation)', '' has no pre_mutation, same skip
- 9707 tools/mutmut_runner.py:843 diff=`no_progress=True, ci=False, rerun_all=opts["rerun_all"])`->`no_progress=False, ci=False, rerun_all=opts["rerun_all"])` result=equivalent evidence=proof -- enhanced Config no_progress read only by mutmut run_mutation_tests progress printer, never by enhanced engine/add_mutations_by_file; repo pre_mutation reads only coverage_data/test_command
- 9708 tools/mutmut_runner.py:843 diff=`no_progress=True, ci=False, rerun_all=opts["rerun_all"])`->`no_progress=True, ci=True, rerun_all=opts["rerun_all"])` result=equivalent evidence=proof -- enhanced Config ci read nowhere in mutmut 2.5.1 or enhanced engine; repo pre_mutation reads only coverage_data/test_command
- 9734 tools/mutmut_runner.py:876 diff=`os.environ.get("MUTMUT_BASELINE_SLOT_DIR", "/tmp"),`->`os.environ.get("XXMUTMUT_BASELINE_SLOT_DIRXX", "/tmp"),` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9739 tools/mutmut_runner.py:882 diff=`os.environ["ENHANCED_BASELINE_ACTIVE"] = "1"`->`os.environ["ENHANCED_BASELINE_ACTIVE"] = "XX1XX"` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9746 tools/mutmut_runner.py:888 diff=`print(f"REJECT enhanced-baseline phase=baseline {e}",`->`print(f"XXREJECT enhanced-baseline phase=baseline {e}XX",` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9756 tools/mutmut_runner.py:899 diff=`print(f"REJECT enhanced-baseline rc={rc}", flush=True)`->`print(f"XXREJECT enhanced-baseline rc={rc}XX", flush=True)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9759 tools/mutmut_runner.py:903 diff=`with open(".enhanced-costs.json", "w") as fh:`->`with open("XX.enhanced-costs.jsonXX", "w") as fh:` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9802 tools/mutmut_runner.py:940 diff=`remove_newline = bool(source) and not source.endswith("\n")`->`remove_newline = bool(source) and  source.endswith("\n")` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9803 tools/mutmut_runner.py:940 diff=`remove_newline = bool(source) and not source.endswith("\n")`->`remove_newline = bool(source) and not source.endswith("XX\nXX")` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9804 tools/mutmut_runner.py:940 diff=`remove_newline = bool(source) and not source.endswith("\n")`->`remove_newline = bool(source) or not source.endswith("\n")` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9805 tools/mutmut_runner.py:940 diff=`remove_newline = bool(source) and not source.endswith("\n")`->`remove_newline = None` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9904 tools/mutmut_runner.py:1037 diff=`f"elapsed_s={time.monotonic() - start:.3f}",`->`f"elapsed_s={time.monotonic() + start:.3f}",` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 9997 tools/mutmut_runner.py:1130 diff=`swallow_output=True,`->`swallow_output=False,` result=equivalent evidence=proof -- verdict-gate Config swallow_output read only in mutmut run_mutation pre/post_mutation branches, both None here; callback is lambda _line: None; unread
- 10000 tools/mutmut_runner.py:1134 diff=`baseline_time_elapsed=10.0, test_time_multiplier=2.0,`->`baseline_time_elapsed=11.0, test_time_multiplier=2.0,` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 10001 tools/mutmut_runner.py:1134 diff=`baseline_time_elapsed=10.0, test_time_multiplier=2.0,`->`baseline_time_elapsed=10.0, test_time_multiplier=3.0,` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 10003 tools/mutmut_runner.py:1135 diff=`test_time_base=0.0, dict_synonyms=[""], total=999,`->`test_time_base=0.0, dict_synonyms=["XXXX"], total=999,` result=equivalent evidence=proof -- verdict-gate dict_synonyms ['XXXX'] vs ['']: Config appends 'dict' either way; fixture has no dict()/synonym power node, enumeration identical
- 10004 tools/mutmut_runner.py:1135 diff=`test_time_base=0.0, dict_synonyms=[""], total=999,`->`test_time_base=0.0, dict_synonyms=[""], total=1000,` result=equivalent evidence=proof -- verdict-gate Config total read only as total!=1 cache check in run_mutation; 999 and 1000 both !=1
- 10006 tools/mutmut_runner.py:1136 diff=`using_testmon=False, tests_dirs=["."],`->`using_testmon=False, tests_dirs=["XX.XX"],` result=equivalent evidence=proof -- verdict-gate Config tests_dirs read only by mutmut python_source_files guessing, never in gate path (add_mutations_by_file/run_mutation)
- 10026 tools/mutmut_runner.py:1159 diff=`mutmut.mutmut_config = real_config`->`mutmut.mutmut_config = None` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 10061 tools/mutmut_runner.py:1198 diff=`print(str(e), flush=True)`->`print(str(e), flush=False)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone
- 10110 tools/mutmut_silence_watchdog.py:49 diff=`"~/workspace/custom-connectors/custom.github/bin/github_api.py"))`->`"XX~/workspace/custom-connectors/custom.github/bin/github_api.pyXX"))` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone
- 10215 tools/mutmut_silence_watchdog.py:150 diff=`"--data-urlencode", f"end={int(now) * 10**9}",`->`"XX--data-urlencodeXX", f"end={int(now) * 10**9}",` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone
- 10306 tools/mutmut_silence_watchdog.py:213 diff=`(now - 3600, now - 600, "MUTMUT_SURFACE_SILENCE"),`->`(now - 3601, now - 600, "MUTMUT_SURFACE_SILENCE"),` result=equivalent evidence=proof -- self_test case started now-3601 vs now-3600, newest now-600: age 600>120, MUTMUT_SURFACE_SILENCE either way; started unread when newest present
- 10308 tools/mutmut_silence_watchdog.py:213 diff=`(now - 3600, now - 600, "MUTMUT_SURFACE_SILENCE"),`->`(now - 3600, now - 601, "MUTMUT_SURFACE_SILENCE"),` result=equivalent evidence=proof -- self_test newest now-601 vs now-600: age>120 either way, MUTMUT_SURFACE_SILENCE identical
- 10310 tools/mutmut_silence_watchdog.py:214 diff=`(now - 3600, now - 119, "OK"),`->`(now + 3600, now - 119, "OK"),` result=equivalent evidence=proof -- self_test started now+3600, newest now-119: age 119<=120 OK; started unread when newest present
- 10311 tools/mutmut_silence_watchdog.py:214 diff=`(now - 3600, now - 119, "OK"),`->`(now - 3601, now - 119, "OK"),` result=equivalent evidence=proof -- self_test started now-3601, newest now-119: age 119 OK either way
- 10312 tools/mutmut_silence_watchdog.py:214 diff=`(now - 3600, now - 119, "OK"),`->`(now - 3600, now + 119, "OK"),` result=equivalent evidence=proof -- self_test newest now+119: age -119<=120 OK, same verdict as age 119
- 10313 tools/mutmut_silence_watchdog.py:214 diff=`(now - 3600, now - 119, "OK"),`->`(now - 3600, now - 120, "OK"),` result=equivalent evidence=proof -- self_test newest now-120 vs now-119: age<=120 both, strict > threshold, OK identical
- 10315 tools/mutmut_silence_watchdog.py:215 diff=`(now - 3600, now - 120, "OK"),          # strict > threshold`->`(now + 3600, now - 120, "OK"),          # strict > threshold` result=equivalent evidence=proof -- self_test started now+3600, newest now-120: age 120 OK; started unread when newest present
- 10316 tools/mutmut_silence_watchdog.py:215 diff=`(now - 3600, now - 120, "OK"),          # strict > threshold`->`(now - 3601, now - 120, "OK"),          # strict > threshold` result=equivalent evidence=proof -- self_test started now-3601, newest now-120: age 120 OK either way
- 10317 tools/mutmut_silence_watchdog.py:215 diff=`(now - 3600, now - 120, "OK"),          # strict > threshold`->`(now - 3600, now + 120, "OK"),          # strict > threshold` result=equivalent evidence=proof -- self_test newest now+120: age -120 OK, same as age 120 boundary
