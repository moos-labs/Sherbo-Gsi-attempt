# mutmut survivors #188 — classification

Baseline pre-#188 4x8 rerun 51664326384 (a further fresh rerun + exact merge after these fixes is still owed before #188/#183 close) on main `6e92d324`, exact merge
51670384428 / 51670726059 (same merge dispatched twice 2m23s
apart, identical accounting both times; no third merge needed,
dispatch reason not recorded in either run): total 3723 =
killed 3638 + survived 54 +
suspicious 31 + timeout 0, untested 0, conflicts [] (#183).
Checkpoint caches re-merged locally from all 32
`mutmut-checkpoint-32-*` branches: identical accounting. Mutant
diffs below are from the merged cache rows (line + index), not from
a local re-enumeration (local coverage registers 3725 mutants, so
local ids shift; cache rows are authoritative).

Fresh rerun after the kill batch: 4x8 run 51676954185 on main
`33480d5b` (PR #189/#190 merged), exact merge 51680292225:
total 3723 = killed 3674 + survived 48 + suspicious 1 +
timeout 0, untested 0, conflicts []. The 48 survived are exactly
the equivalents below. The 1 suspicious is mutant 1008
(folder-poll `break` -> `continue`, clean/log_agent.py:646):
detected only at the 30 s `wait_s` deadline, hence suspicious
not killed. Fast discriminator added to
`test_mutmut188_grafana_folder_prove_exact` (exact listing
breaks the poll in one list; a second poll would see a changed
listing and reject duplicate), plus the wrong-nonce ANSWER
fixture cubic asked for on PR #190. Final fresh rerun after
that test (PR #191, main `ba0a833d`): 4x8 run 51681323692 +
exact merge 51685169428: total 3723 = killed 3675 + survived
48 + suspicious 0 + timeout 0, untested 0, conflicts []. The
48 survived are exactly the equivalents below; #188/#183
close on this accounting.

85 non-killed = 37 killed by the `test_mutmut188_*` tests +
48 equivalent proven individually below. Suspicious mutants were
detected only after a hang to the 300 s runner cap; the new tests
use fake clocks / bounded threads and sit early in the file so
pytest `-x` kills hang mutants in seconds.

## Killed (37)

877 dashboard folderUid gate (`or`->`and`); 1010 folder-list
duplicate rejects at once (`or`->`and`); 1063 exact folder-readback
reject text; 1419 heartbeat loop condition; 1438 tee EOF break;
1686/1687/1689 ANSWER nonce filter; 1882 audit countdown sleep
sign; 2218 owner-watch query
source name; 2220 query-streak reset key; 2245/2248 AUDIT-start
detection; 2251/2252/2254 start-never-streamed fallback;
2255/2256 fallback `start_ts=0`; 2259 pre-start continue;
2261/2262 dedup continue; 2266/2267/2269/2270 AUDIT-done
detection; 2277 deadline `>=`; 2278 done-or-deadline;
2279 watch break; 2532 interleave too-few clause; 2738 diag-hang main-thread alarm;
2793/2797 diag cutoff non-heartbeat high-water; 2837 DiagHang
break; 2868 diag-tail-broken poll end; 2873 diag deadline `>=`;
2875 diag PASS break; 3354 secondary-heartbeat presence in the
heartbeat-liveness runtime gate.

Local red evidence: each mutant re-applied from its cache row and
run against `pytest -k mutmut188` fails (see PR #188 test report);
the same tests pass on unmutated main.

## Equivalent (48), proven individually

- 284, 291, 1029, 2785: `or ""` -> `or "XXXX"` under a regex that
  `XXXX` fails exactly as `""` does (hex nonce, `\d+` challenge_ts
  with short-circuit before `int()`, `service-account:(\d+)`,
  `\d+` exempted count).
- 395, 399, 403, 408: `replace(..., 1)` -> `replace(..., 2)` where
  the anchor count is proven `== 1` before the replace
  (`runner-audit-workflow-drift` gate), so the count cannot bind.
- 506, 666, 1242, 2652, 3129: retry range widened by one
  (`range(5)->6`, `range(3)->4`, `range(6)->7`, `range(13)->14`)
  where the last original iteration always returns, raises or
  breaks (`attempt == 4` / `a == 2` / 404-at-`attempt == 5` raises /
  `attempt == 12` breaks), so the extra iteration is unreachable.
- 642: `preserved ... else False` -> `else True`; the next clause
  `not isinstance(back, dict)` already rejects that case, so the
  preserved value is never the deciding predicate.
- 912: `strip("-")` -> `strip("XX-XX")` on a lowercased
  `[^a-z0-9-]`-substituted slug, which can contain no `X`.
- 1359, 1360: `direct_n += 1` -> `-= 1` / `+= 2`; `direct_n` is
  read only as `direct_n % 3 == 0` (lossy drop), and steps of
  -1/+2 from 0 hit a multiple of 3 on exactly every third call,
  the same calls as +1.
- 1564, 1572: schedule `len(times) < target` -> `<=`, and
  `if not left: break` -> `continue`; reaching the target sets
  `left = 0` and breaks inside the loop, and `continue` there
  re-tests `len(times) < target` false — same offsets either way.
- 1702: ValueError message text; `do_challenge` catches it and
  prints only `error={type(e).__name__}`, the message never
  surfaces in any line, result or exit code.
- 1743: dispatch-watch attempts `(1, 2)` -> `(1, 3)`; only
  `attempt == 1` warns, every later attempt rejects and returns
  False identically.
- 2061, 2062: watch-kinds defect list element mutated
  (`split(":")[0]` -> `split("XX:XX")[0]` / `split(":")[1]`); the
  filter clause uses the unmutated split and only non-emptiness of
  the defect list is read, so the verdict is unchanged.
- 2124: report default `cap=20` -> `21`; the default cap is used
  only by watch-query-failed, bounded to 5 reports per source by
  `query_reports`, so the cap never binds. 2129/2154: report
  return True/False; no caller reads it. 2177/2178/2179:
  heartbeat-gap dict `kind`/`source` keys and value; structural
  reporting reads only the dict key and `detail`. 2203: structural
  `cap=1` -> `2`; `structural_done` already prevents a second
  report of the same kind+source. 2216: `done = False` -> `None`;
  read only for truthiness, assigned `True` on AUDIT done.
- 2314, 2316, 2318, 2320, 2325, 2345: accounting flags
  `seen_run`/`in_echo`/`in_env`/`post`/`action_step` initialised
  `None` instead of `False` (and `in_echo = in_env = None` at
  `##[endgroup]`); each is read only for truthiness and assigned a
  boolean before any other use. 2321, 2322: `echo_n = 1` / `None`;
  `echo_n` is reset to 0 by the `##[group]Run` line that sets
  `in_echo`, the only state in which `echo_n` is read.
- 2576: interleave `ratio ... else 0` -> `else 1`; the
  undecidable return above guarantees `mono_span >= 10000` there,
  so the else branch is unreachable.
- 2703: find-diag-pages `if not d: break` -> `continue`; the
  skipped loop body holds the only side effects and `d` stays
  empty, so the same candidates are collected either way.
- 2854, 2891: `result["expected_seq"]` key renamed / read as
  `XXexpected_seqXX`; the DIAG line reads
  `result.get('expected_seq', cutoff)` and the stored value is
  `cutoff` itself, so the fallback prints the identical number.
- 3013: named-red timestamp strip `""` -> `"XXXX"`; the
  REJECT/CONTROL-EXPECTED-RED guard means the first token is that
  word, `XXXXREJECT` carries no `=`, and every `key=value` field
  is extracted identically.
- 3074: `audit-result-not-streamed` -> `XX...XX` in
  control-check; that string contains `result-not-streamed`, which
  the preceding clause already rejects, so the second clause
  cannot change the verdict.
- 3307: accounting `total != sum or remainder != 0` -> `and`;
  `remainder` is defined as `total - sum`, so the clauses are the
  same predicate.
- 3350: `hb_stream > 0` -> `>= 0` in heartbeat-liveness;
  `hb_stats["stale"]` is true whenever there is no heartbeat in
  the same snapshot, so the conjunction is unchanged.
- 3509: prove `control != "none"` -> `!= "XXnoneXX"` before
  `EXPECTED_RED.get(control) in reasons`; for `control="none"` the
  lookup is `None`, never in reasons, and for every other control
  both comparisons are true.
