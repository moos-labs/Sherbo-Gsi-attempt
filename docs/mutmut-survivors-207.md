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

Fresh rerun accounting after this batch is folded into PLAN.md
Tests when it lands; #207/#219 close only on a fresh 4x8
`resume=false` run whose exact merge shows killed + the
equivalents above = total, suspicious/timeout/untested/
conflicts = 0.
