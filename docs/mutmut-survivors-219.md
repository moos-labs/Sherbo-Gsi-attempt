# mutmut survivors/equivalents evidence #219 — parallel prep

Status: PREP ONLY, not final proof. No survivor below is
claimed killed or equivalent yet; this ledger is the exact
triage input for the kill/equivalent pass, prepared in
parallel while shipped-file PRs settle. #219 stays open.
No closing keywords.

## Source run (head-bound)

- Run 51863358813, fresh `resume=false`, 4x8, 32 shards,
  head `eaeeefed964e73744c7a9065950e244139ff1254`,
  terminal failure 2026-12-26T00:47:24Z, universe 7373
  mutants over all 9 shipped files (#219 expansion live).
- Group terminal comments on #207: 8080088710 (group 2),
  8080132059 (group 0), 8080165548 (group 3),
  8080317582 (group 1). Counts and ids below are parsed
  from those four comments and cross-summed; per-shard
  file-section counts match their headers except shard 9
  (see unlisted survivor).
- Exact merge run 51873195332 REJECTED:
  `merge-missing-shard: 3, 16, 25, 30 meta-hash-mismatch`.
  Checkpoint metas for shards 3/16/25/30 still carry run
  51802487908 / head `0daa4340`; the other 28 carry run
  51863358813 / head `eaeeefed`. So no exact merged
  accounting of this run exists and none is claimed here.
- Correction to the #207 terminal note (8080548495): not
  all 32 shards completed. Shards 3, 16, 25, 30 exited 1
  with a baseline pytest failure (`1 failed, 211 passed`)
  and no mutant counts; shard 24 was killed 225 /
  survived 8, not 219 / 7.

## Exact accounting of the 28 completed shards

```
7373 universe
= 6122 killed + 334 survived + 15 suspicious + 0 timeout
  + 902 owned by failed shards 3/16/25/30 (untested)
```

Owned sum of completed shards: 6471. Per-shard skipped
counts are other shards' mutants and are not added.
Survived ids listed below: 333 of 334. Shard 9 header
says Survived (7) but its file sections list 6 ids
(4549, 4687, 332, 5223, 5281-5282); one survivor id is
unlisted in the terminal comment and must be recovered
from the shard cache / next run, not guessed.
Suspicious ids listed: 15 of 15, no duplicates across
survived+suspicious (348 unique listed ids).

| shipped file | survived | suspicious |
|---|---:|---:|
| `clean/log_agent.py` | 61 | 14 |
| `clean/coverage_gate.py` | 39 | 1 |
| `mutmut_config.py` | 4 | 0 |
| `mutmut_merge.py` | 7 | 0 |
| `tools/governance_gate.py` | 208 | 0 |
| `tools/mutmut_parallel_plan.py` | 2 | 0 |
| `tools/validate_dispatch_inputs.py` | 1 | 0 |
| `tools/mutmut_grafana.py` | 11 | 0 |
| `tools/mutmut_runner.py` | 0 | 0 |
| **listed total** | **333** | **15** |

`tools/mutmut_runner.py` is the only shipped file with
zero listed survivors/suspicious in this run.

## Survivor / suspicious ids by file (run 51863358813)

### `clean/log_agent.py`

- Survived (61): 325, 332, 635, 643, 648, 746, 923, 1184, 1634-1635, 1839, 1847, 1942, 1992, 2352, 2468-2470, 2494, 2624, 2732, 2734, 2736, 2738-2740, 2743, 2763, 3026, 3093, 3110-3113, 3121, 3125, 3131, 3133-3134, 3138, 3143-3144, 3148-3150, 3158, 3162, 3174, 3178, 3182-3183, 3187, 3194, 3245, 3331, 3375, 3443, 3526, 3726, 3780, 4007
- Suspicious (14): 1280, 1694, 1713, 1944-1945, 2539, 2547, 2550, 2560-2561, 2569-2570, 3494-3495

### `clean/coverage_gate.py`

- Survived (39): 4549, 4554, 4558, 4562-4563, 4566, 4572, 4575, 4577, 4582-4583, 4586, 4593-4594, 4596, 4598, 4687, 4692-4696, 4702-4706, 4708-4710, 4714, 4720, 4724, 4728-4729, 4731-4732, 4734-4735
- Suspicious (1): 4761

### `mutmut_config.py`

- Survived (4): 4791, 4796, 4831, 4841
- Suspicious (0): none

### `mutmut_merge.py`

- Survived (7): 4899, 4903, 4907, 4913, 4923, 4929, 5043
- Suspicious (0): none

### `tools/governance_gate.py`

- Survived (208): 5159, 5165, 5168, 5170, 5172-5173, 5183, 5188-5190, 5194, 5197, 5205, 5207-5209, 5211-5217, 5223, 5227, 5240-5241, 5243-5244, 5246, 5250-5253, 5257, 5259, 5262, 5264, 5274-5282, 5286-5287, 5289, 5294, 5296-5297, 5304, 5306, 5374-5375, 5378-5379, 5381, 5383, 5385, 5393, 5397, 5413, 5435, 5440-5443, 5447-5448, 5454, 5458, 5463-5464, 5466, 5471, 5477, 5479-5480, 5484, 5493, 5510, 5514, 5524, 5527, 5529-5530, 5533, 5537, 5550, 5608, 5624, 5628, 5636-5637, 5639, 5641, 5651, 5657, 5668, 5670, 5673-5674, 5677-5678, 5680, 5682, 5693-5696, 5699, 5761, 5770, 5783, 5786-5787, 5790-5791, 5793, 5803, 5813, 5819, 5832, 5863, 5880, 5884, 5891, 5903, 5907, 5912-5913, 5924, 5945-5946, 5949, 5952, 5961, 5964, 5983, 5985, 5988, 5995-5996, 6000-6002, 6005, 6105, 6185-6186, 6224, 6234-6235, 6237-6238, 6253-6254, 6256-6257, 6268, 6277, 6279, 6282, 6284, 6290, 6296, 6317, 6322, 6381, 6390, 6393, 6398, 6400, 6409, 6414, 6449, 6492, 6496, 6549, 6558, 6562, 6586, 6616, 6622, 6636-6637, 6647, 6650, 6652, 6656, 6662, 6666, 6669, 6704-6705, 6709-6710, 6725, 6731-6732, 6748-6750, 6757, 6830
- Suspicious (0): none

### `tools/mutmut_parallel_plan.py`

- Survived (2): 6850, 6875
- Suspicious (0): none

### `tools/validate_dispatch_inputs.py`

- Survived (1): 6966
- Suspicious (0): none

### `tools/mutmut_grafana.py`

- Survived (11): 7154-7156, 7162, 7170-7171, 7230, 7248, 7274, 7338, 7342
- Suspicious (0): none

### `tools/mutmut_runner.py`

- Survived (0): none
- Suspicious (0): none

## Per-shard terminal state

| shard | exit | killed | suspicious | survived |
|---:|---:|---:|---:|---:|
| 0 | 2 | 205 | 0 | 13 |
| 1 | 10 | 206 | 1 | 17 |
| 2 | 2 | 249 | 0 | 16 |
| 3 | 1 | baseline failure, no counts | - | - |
| 4 | 2 | 211 | 0 | 9 |
| 5 | 10 | 241 | 1 | 11 |
| 6 | 2 | 232 | 0 | 10 |
| 7 | 2 | 219 | 0 | 15 |
| 8 | 2 | 230 | 0 | 8 |
| 9 | 10 | 213 | 2 | 7 |
| 10 | 2 | 215 | 0 | 16 |
| 11 | 2 | 182 | 0 | 13 |
| 12 | 2 | 218 | 0 | 15 |
| 13 | 10 | 214 | 1 | 7 |
| 14 | 10 | 204 | 2 | 6 |
| 15 | 2 | 212 | 0 | 8 |
| 16 | 1 | baseline failure, no counts | - | - |
| 17 | 2 | 185 | 0 | 8 |
| 18 | 10 | 220 | 2 | 12 |
| 19 | 2 | 221 | 0 | 15 |
| 20 | 10 | 231 | 2 | 12 |
| 21 | 10 | 202 | 2 | 17 |
| 22 | 2 | 249 | 0 | 14 |
| 23 | 2 | 224 | 0 | 8 |
| 24 | 2 | 225 | 0 | 8 |
| 25 | 1 | baseline failure, no counts | - | - |
| 26 | 10 | 189 | 1 | 17 |
| 27 | 10 | 229 | 1 | 11 |
| 28 | 2 | 262 | 0 | 17 |
| 29 | 2 | 238 | 0 | 11 |
| 30 | 1 | baseline failure, no counts | - | - |
| 31 | 2 | 196 | 0 | 13 |

## Triage order for the kill/equivalent pass

1. Suspicious first (15): `clean/log_agent.py` 14 +
   `clean/coverage_gate.py` 1 (4761). Suspicious means
   detected only toward the hang cap; kills need fake
   clocks / bounded threads placed so covering-test
   selection runs them first (pattern in
   `docs/mutmut-survivors-207.md`).
2. `tools/governance_gate.py` survived 208 of 334 (62%):
   the bulk lane. Exact-assertion kills by name
   (`test_mutmut219_*`), red on the mutant, green
   unmutated; equivalents only with an individual diff
   proof per id, never by class alone.
3. `clean/log_agent.py` survived 61,
   `clean/coverage_gate.py` survived 39.
4. Remainder 25: `tools/mutmut_grafana.py` 11,
   `mutmut_merge.py` 7, `mutmut_config.py` 4,
   `tools/mutmut_parallel_plan.py` 2,
   `tools/validate_dispatch_inputs.py` 1,
   `tools/mutmut_runner.py` 0.
5. Recover the 902 mutants owned by shards 3/16/25/30
   and the 1 unlisted shard-9 survivor in the fresh
   re-proof; they are untested, not equivalents.

Prior equivalents do not carry over: the 68 equivalents
in `docs/mutmut-survivors-207.md` are ids of run
51786126378 (universe 5602, head `41b4610d`). Mutant ids
are head-bound; every id above needs its own kill test
or equivalent proof against its diff on the settled head.

## Head-settling dependencies (live at triage)

Main at triage: `0f90bbb8d5a1bdb8eb86f8d904295c0ec3e42294`
(PR #360 merged after the source run). Open PRs touching
shipped files or the mutmut workflow, so ids will shift
again before final proof: #364 (coverage_gate,
governance_gate, mutmut_grafana, workflow), #365
(workflow), #366 (mutmut_grafana), #369 (workflow),
#370 (mutmut_grafana), #371 (workflow), #375
(coverage_gate, mutmut_grafana, workflow). Final proof
dispatches only after these land or are terminally
closed and no open PR touches a shipped file, the
workflow, or the template (dependency record on #219,
comment 8073860013).

## Final-proof acceptance (unchanged)

- Subset smoke green on the settled head, then fresh
  mutmut-parallel 32 shards / 4 runners / 8 parallel,
  `resume=false`, live-log gate and 5-minute watch.
- Exact merge with `expected_run_id` of that run; all 32
  checkpoint metas matching run/head/code_hash.
- Zero unexplained: killed + proven equivalents = total;
  survived = suspicious = timeout = untested =
  conflicts = skipped_all = 0. Any remainder iterates
  kills/equivalents and re-proofs fresh.
- This ledger updated in place with the final run's ids
  and per-id kill/equivalent verdicts; PLAN.md and
  `docs/plan-functionalities.md` folded in place; #207
  and #219 closed manually only when fully done.
