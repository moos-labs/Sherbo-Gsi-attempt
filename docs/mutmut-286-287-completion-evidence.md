# #286/#287 mutmut package completion evidence ledger

Status: **NOT COMPLETE** — prepared in parallel while the final
proof chain below is still owed. No package flips to COMPLETE on
build-time tests alone. The gate
`test_mutmut_286_287_completion_evidence_gate` reds by name if a
package below is flipped COMPLETE in
`docs/plan-functionalities.md` while this ledger still carries
TBD evidence.

## Packages

| Package | Issue | Build-time evidence already on main |
|---|---|---|
| TPKG-MUT-01 | #286 | `test_tpkg_tpkg_mut_01_complete` (PR #300, merge 384f0849) |
| TPKG-MUT-02 | #286 | `test_tpkg_tpkg_mut_01_complete` (PR #300); shipper/checkpoint decoupling in PR #364 must be in the proof head |
| TPKG-MUT-03 | #287 | `test_tpkg_tpkg_mut_03_complete`, `test_mutmut287_hash_of_tests_volatile_exact` (PR #322, merge 15ef89b4), `test_mutmut_287_merge_workflow_shell_exact` (PR #337, merge c3f5371c) |
| TPKG-MUT-05 | #286 | `test_tpkg_tpkg_mut_01_complete` (PR #300) |
| TPKG-MUT-09 | #286 | `test_tpkg_tpkg_mut_01_complete` (PR #300) |
| TPKG-MUT-10 | #286 | `test_tpkg_tpkg_mut_01_complete` (PR #300), volatile-identity merge (PR #322) |
| TPKG-MUT-13 | #286 | `test_tpkg_tpkg_mut_01_complete` (PR #300); Grafana ship cadence fix in PR #364 must be in the proof head |

## Exact dependency — final proof (named, in order)

1. PR #360 merges (checkpoint shard isolation, #354, with the
   #359 Known-gaps fold), then PR #364 merges rebased on the new
   main (shipper decoupled from checkpoint, #361/#357). Any
   later change to a shipped file, the mutmut workflows or the
   template — including fixes for #362/#363 if they touch those
   paths — must land **before** the final proof dispatch, or the
   proof is invalidated and re-run fresh on the new head.
2. Subset smoke green on that settled head (PR #360 criteria):
   `runners=1`, `parallel_per_runner=2`, `total_shards=32`,
   `shard_subset=0,1`, `resume=false`; shard 0+1 baselines exit 0
   in order, ship cadence at most 60s, mutmut rows above 0, no
   ValueError, terminal success, watched live via Grafana.
3. **Final proof**: fresh `mutmut-parallel` dispatch on the
   settled main head with `total_shards=32`, `runners=4`,
   `parallel_per_runner=8`, `shard_subset=all`, `resume=false`,
   `checkpoint_interval_s=300`; terminal success; live-log
   record under `docs/live-log-records/` naming the Grafana
   5-minute checks (rate/ETA, per-group surface ages).
   Run 51863358813 is **superseded, not the final proof**: it
   completed failure at 2026-12-26T00:46:32Z on head eaeeefed
   after the #361 checkpoint-blindness window, and shipped
   files move after it via PR #360/#364.
4. **Exact merge**: `coverage-mutmut-merge` dispatched with
   `expected_run_id` set to the final proof run id; all 32
   shard metas exact, no schema/missing reject; accounting
   zero-unexplained — killed + proven equivalents = total, and
   survived/suspicious/timeout/untested/conflicts and
   `skipped_all=0` — or iterate kills/equivalents and re-proof
   fresh (step 3) before any flip.
5. Only then, in one fold motion: the seven packages above flip
   COMPLETE in `docs/plan-functionalities.md` with the run ids
   below as evidence pointers, the recount is recomputed from
   the live file (98/115 + 7 = 105/115 if the baseline is
   unchanged), PLAN.md Known-gaps lines for #286 and #287 are
   removed with both pinned open-issue lists updated in the same
   motion, and #286/#287 are closed manually with this evidence
   (no closing keywords in PRs or commits).

## Evidence to fill at fold time

- Settled proof head (full SHA): TBD
- Subset smoke run id + conclusion: TBD
- Final proof run: TBD
- Final proof live-log record: TBD
- Exact merge run id (`coverage-mutmut-merge`,
  `expected_run_id` = final proof run): TBD
- Merge accounting (total = killed + proven equivalents;
  survived/suspicious/timeout/untested/conflicts/skipped_all
  each named): TBD
- Fixtures + governance + traceability runs on the fold PR head:
  TBD
