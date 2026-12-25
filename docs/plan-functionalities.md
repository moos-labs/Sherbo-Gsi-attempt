# Detailed functionalities required by PLAN.md (Sherbo-Gsi-attempt)

## Governance
- PLAN.md single source; updates in place, no amendments, never shortened; fixed gaps folded in same motion.
- Moos builds alone; Ins no role incl. review; free reviewers review, Moos decides findings.
- Every item/gap/instruction is a GitHub issue with real label; close only fully done; partial merges no closing keywords.
- Public repo moos-labs/Sherbo-Gsi-attempt; AGENTS.md points to plan, explains log agent in English; README describes clean path.
- Tokens: one full bootstrap per service, mint/rotate/revoke only; scoped narrow day-to-day; bootstrap never runner secret.

- REQ-001..005 mechanical pins (#223): governance docs gate rejects by name if REQ id / single-plan-source statement / AGENTS.md plan pointer / Ins-no-role statement / repo slug in README is removed; registry policies cross-checked against controller policy table; bootstrap token name in any workflow file rejects.
- REQ-003 issue/PR templates require real label, failing test by name + red evidence before code, acceptance and live evidence; deterministic LLM-free governance gate checks label + TDD fields on every issue/PR event, red by name; issue itself carries Failing test:/Red evidence:/Acceptance:/Live evidence: fields, placeholders reject (#215).
- REQ-003 no closing keyword in any PR title/body/commit (#200): gate rejects governance-closing-keyword:#N, negations and fix(#N): prefixes stay green; governance is a required status check on main, body edit re-runs gate and blocks merge until cleaned; issues close manually only after acceptance verified.
- Known gaps list compared against live open-issue set every governance run (#234): exemption verified, never self-declared — only an Issue ref whose Known-gaps line the same PR removes is exempt, manual close after merge; unlisted open gap or listed closed gap rejects by name; pinned list in test_docs_live_state_140 updated same motion.
- REQ-005 every Grafana policy read back by name pre-use (grafana-audit) and effective permission probed live per token (#214); registry docs/grafana-tokens.md names/ids/scopes only, never values; retention/permissions asserted live.
- Main protected by ruleset (#135): PR required, fixtures CI check required, force-push/deletion blocked, merged branches deleted, secret scanning + push protection enabled; repo Actions settings require SHA pinning; legacy p1-p5 workflows/tools deleted, no schedule trigger anywhere, clean-owner only owner path (#136).
- Every workflow declares explicit top-level permissions, clean-owner included (#135).

## Template file (one file only)
- attempt.config.json is THE template; copy+fill per runner: attempt name, Grafana home, sources {name,plantable}, inspection gaps.
- Nothing else called template: controller code, audit workflow, generated runner workflow, system named distinctly. Parallel-mutmut template file distinct, named separately.
- Self-explaining _comment fields: what/how to fill, new-runner/owner-selector/dispatch steps, secret names never values; stripped before validation; non-text comment rejects by name.
- Handoff: another agent with only filled template + repo link fills, launches, automatic Grafana linking per source; runtime test, must pass live.
- Embedded runtime_tests field executed every run, announced embedded-in-template; unknown/duplicate rejects by name. Build tests separate files, never embedded.

- REQ-006 template fidelity (#125): every field takes effect end-to-end or rejects by name; Grafana home pinned pinkimpatiens2422/logs-prod-039 (push/query/user exact, config-grafana-home; only datasource_uid varies, verified live); validated grafana fields drive Loki push/query/uid, disagreeing LOKI_PUSH_URL/LOKI_USER_ID env rejects config-grafana-env-mismatch; unknown/credential-shaped nested keys reject; no run_id field (workflow RUN_ID; run_id key rejects unknown); normalized config exactly what new-runner pins and owner dispatch carries, idempotent on revalidation.
- REQ-006/017 no template field default-filled (#216): absent top field, grafana/inspection sub-field, or source plantable (incl. string-source shorthand) rejects config-missing-field naming every absent field, both validators; template run-id explanation names clean-<github.run_id>-<github.run_attempt>.
- REQ-010 runtime_tests full set required (#127): subset rejects config-runtime-tests-missing, extra entry keys reject config-runtime-test-shape; each announced phase=announced (runtime-tests step) and phase=executed (audit), prove requires exactly one of each (runtime-test-announcement) and gates each on real evidence (folder readback exact, heartbeat liveness, challenge last-5 exact+answers, stream identity/interleaving/accounting/diag, owner watch report), named runtime-test-<name> on PROOF line; on controls failures are named suppressed consequences preserving exact control reason set.
- REQ-009 handoff proof landed (#120): fresh agent given only template + repo link filled config, generated runner, owner-selector read back exact, dispatched 900s, folder/dashboard/streams created and read back live, PROVE PASS; earlier Moos-direct launch is not the handoff proof.

## Per-attempt Grafana behaviour
- Own folder/group/project per attempt on pinned stack pinkimpatiens2422/logs-prod-039; create-or-reuse exact title; duplicate/wrong-stack/missing-token reject by name.
- Dashboard inside folder, one Loki panel per source + log agent audit; read back exact incl. panel exprs/datasource uid.
- One stream per source + special log agent audit stream.
- Attempt-scoped labels: every push attempt+job+source; queries/panels select attempt; other attempts cannot enter proof.
- Datasource uid verified Loki on pinned stack; token identity scoped folder SA; wrong uid/identity/duplicate/missing reject, no fallback.
- New runner: generate runner-<slug>.yml from audit workflow; config pinned ATTEMPT_CONFIG_JSON, no dispatch override; unique name/concurrency; permissions/pins/timeouts/secret names unchanged; dispatch-only; byte-stable; reject slug collision/invalid slug/bad config/drifted anchors by name.
- Config validation in clean code + validate-config.sh; bad config reject by name; gaps only narrow 60-600s countdown.
- Owner read-selector: exactly configured sources + audit, escaped/sorted/deduped/no job matcher; computed from template; ensure policy identity, scopes=[logs:read], single stack realm; update only strict subset, exact=no-op; read back exact; reject wrong policy/extra scopes/widened/foreign selector/mismatch/missing bootstrap; no fallback.
- First/only source now: GitHub runner itself. [Superseded by latest PLAN (#209): secondary direct sources exist and are live-proven (ext-log); only the primary source may be plantable (REQ-023).]

- REQ-014 run identity clean-<github.run_id>-<github.run_attempt> (#131): re-run lines never mix into next attempt proof/challenges/watch; prove/control-check inherit audit job run id as job output so re-running only failed jobs keeps streamed identity; same-attempt runners locked by attempt concurrency group (queued, never cancelled) in clean-audit and generated runners; exercised live (#220) incl. run_attempt 2 identity.
- REQ-016 generator pins attempt concurrency lock + run_attempt identity; permissions/timeouts pinned exact (#213): generator rejects runner-audit-workflow-drift anchor=permissions|timeouts if clean-audit permission block or timeout sequence widened/narrowed/added/removed, never inherits drift.
- REQ-017 only primary source may be plantable, plantable secondary rejects config-source-plantable-secondary (#128); validator parity (#126): clean + shell identical verdicts on shared corpus fixture, same reject names, shell pins match PLAN (labels attempt job source, reply window 180s); unfittable gap/duration combo rejects pre-launch config-inspection-gaps-cannot-fit (#132, buffered exempt); shell reject-site denominator 34 + CONFIG OK path.
- REQ-018 owner-selector retiring a source narrows only via explicit --exact operator mode: plain extra names set exact with same verification/read-back, foreign-shaped regex/wildcard selector rejects untouched, default mode never narrows silently.
- Folder create list lag (#120): after create, folder list polled bounded 30s until created folder lists exact; second same-title folder rejects at once; never-listed rejects folder-duplicate count=0 at deadline.
- Creator-admin reset (#120): folder SA-created folder reads canAdmin=true, step resets own folder permission to Edit exact (SA userId from service-account:<id> uid, Editor=Edit, Viewer=View), reads back canAdmin=false; failed reset/unreadable SA uid rejects by name; reused folder already canAdmin=false never touched.
- REQ-011/015 folder step asserts live logs retention (retention_period metric, 14-day floor, exact value reported), folder permissions exact (hasAcl=false, canEdit=true, canAdmin=false), dashboard permissions exact, dashboard saved version-checked (overwrite=false vs read-back version, concurrent edit rejects not clobbered) (#134).
- Grafana audit (#134): bootstrap grafana-audit reads every access policy (clean-log-write, clean-log-read, clean-owner-read, clean-owner-write) exact by id/scopes/status/realm/selector, folder SA identity, datasource, retention, folder/dashboard permissions, alert-rule state exactly none (alerting is owner watch, not Grafana alert rule; grafanacloud-logs datasource Grafana-managed, verified never provisioned); bootstrap+folder tokens env-only, never runner secrets.
- REQ-005/214 effective-permission probe live per token (grafana-effective in every clean-audit run + dispatch-only workflow): write tokens push nonce and cannot read, read tokens read and cannot push, owner-read reads configured source + audit and is LBAC-filtered from foreign probe source provably present via clean-log-read; widening/denial rejects grafana-effective-* by name; probe lines carry <attempt>-effective-probe label, never enter proof accounting; name-only scope proof never passes.
- Minting/rotating Grafana policies + extending owner LBAC selector stay bootstrap work outside runner; cloud-admin credential never a runner secret; folder SA cannot list SAs/policies.

## Heartbeats, planting, liveness
- Fixed heartbeats every source; tee forwarder initial + every 10s while streamed step runs; same lossy/buffered path; suppressed plant-off; push failure fails step by name.
- Post-source jobs (prove/control-check) do not heartbeat source; results land as result@stream seq=0 no heartbeat, read back exact, result-not-streamed fails; counted, excluded from exact/interleaving/liveness/diag/anomaly.
- Liveness measured: heartbeat age >15s FAIL; check before challenge (60s cycle bound), verdicts/end (15s); proof longest gap + tail gap from mono stamps; controls keep own red reason.
- Planted in source itself; plantable=false direct to stream planted@stream never job log; plantable planted@source printed path; interleaving counts direct heartbeats, ratio by tee work lines.
- Every planted line labelled planted@source vs planted@stream with distinct accounting.

- REQ-023 secondary sources plantable:false receive heartbeats/challenges/canary/seeds direct, seeded at audit start, last-5 asked of every source; two-source live proof landed (#209): github-runner plantable + ext-log direct one run, PROOF PASS identical/interleaved/uncovered=0, challenges exact, secondary heartbeats counted, secondary_stale=none, owner selector widened for proof then narrowed back exact read back.

## Realtime runner log + proof
- Actual job log streams realtime line-by-line same stream as heartbeats/challenges/tests/results; synthetic only = deviation.
- Tee realtime shell lines; diag pages complete delayed final cross-check only, not realtime claim.
- Diag: bounded poll/read; diag-hang, diag-tail-broken, diag-mismatch, diag-absent by name; every streamed seq exact except planted@stream/result@stream; tail present; DIAG verdict to audit stream; proof fails unless PASS.
- Named classes for lines not both sides, own count/reason; 100% realtime preamble/actions/post-job unavailable stated.
- Exact-line stream vs job log identical=true uncovered=0; extras only counted classes.
- Interleaving true/false/undecidable, only true passes; undecidable fails by name; max_work_run_ms measured; over interval false/work-run-too-long.
- Accounting closes total=compared+named classes+uncovered remainder 0.

- REQ-027 diag-pages-lag named class; streamed seqs checked as multiset (#211: each streamed copy needs own page copy, lost duplicate = diag-mismatch); cutoff = highest seq streamed at diag start, every seq up to it incl. after AUDIT done cross-checked, later seq lines named exempted class counted on DIAG verdict + diag_exempted= on PROOF, PASS without count fails diag-exemption-unnamed (#130).
- REQ-027 diag poll bound 720s (pages tail lag exceeds 240s, #184) under 15m step timeout; cutoff advances while polling to pre-diag non-heartbeat seqs in later queries, bounded by seq counter at diag start (pre-diag high-water; stale/missing counter falls back unbounded, never guessed); diag-step heartbeats + DIAG-POLL progress every 30s stay exempted so silent controls move job log and pages tail flushes; verdicts pages_state lagging/static/absent/complete map to diag-pages-lag/diag-tail-broken/diag-absent/PASS.
- REQ-027 early-reject audit never prints AUDIT done: cutoff==bound + pages carry every pre-diag seq line => tail present by construction, diag PASSes; genuinely missing tail stays diag-tail-broken; cutoff advance strips job-log timestamp before heartbeat check so buffered diag heartbeat in pages never enters cutoff (diag-stream-incomplete guard, #141).
- REQ-029 extras identity-checked (#210): remaining stream multiset must equal planted@stream multiset exactly, never extra count alone; foreign extra + consumed planted cannot cancel.
- REQ-031 remainder not tautological (#212): independent second classifier recounts every class (recount_exact), compared recomputed by multiset intersection, independent remainder (total - intersection - recounted excepted - recounted uncovered) must be 0 in prove; streamed-format line missing from stream uncovered wherever it sits, step-echo allowance never masks dropped line; runner script echo = ANSI bold-cyan shape step_echo however long, plain excess echo uncovered.

## Challenges and log agent
- Countdown first 1s then random 60-600s; secondary seeded at start; canary after first; uniform feasible narrowed bound; never before scheduled/previous+gap; proof countdown-inexact reject.
- At zero challenge into source stream asking last 5 lines every source into audit branch.
- Log agent belongs to attempt owner only; direct guaranteed communication.
- Live line-by-line reading; watch mode dispatch at start; poll 2s deduped catch-up; owner tokens; report error/reject/warning/mismatch to audit stream + job log as appear; structural scan seq gap/duplicate, heartbeat gap >15s, malformed trailer; WATCH-REPORT accounting every line; control=none without report watch-absent fail; credential lines redacted.
- Answers only on log agent audit, challenges never; dedicated owner logs:write policy, missing rejects no fallback; owner push refuses other streams; LBAC read-only proven, write restriction separate token + code guard.
- Runner checks answers vs each source, streams results + response time; bounded 3min window; mismatch/overtime warning + one immediate retry; failing retry stops explicit stop_reason, expected vs received, response time omitted if none; proof exact cycle carries response time; answers belong to challenged nonces, strangers rejected.

- REQ-032 first actual challenge within 3s pinned tolerance (#132); countdown clock starts at schedule announcement after setup (watch dispatch, canaries, secondary seeds, #209) so setup is not lateness; scheduled 1s offset exact; unfittable narrowed-gap/duration rejects pre-launch, buffered exempt.
- REQ-035 unknown-line class: line matching no healthy shape reported bounded 5-line sample per source, excess suppressed-counted, other kinds cap 20/source; structural anomalies live bounded+deduped (#133: malformed-trailer/seq-duplicate at once, seq-gap/heartbeat-gap after persisting 3 polls, heartbeat silence by arrival age >15s, final deduped scan at end); watch query failures report watch-query-failed once per episode after 3 failed polls.
- REQ-035 WATCH-REPORT accounts every line from AUDIT start onward; pre-start setup/fixtures lines incl. made-to-fail REJECT are step-gated not anomalies; watch waits for AUDIT start while ingesting, fallback at AUDIT done/deadline reports everything read if never streamed; defect kinds fail prove watch-anomaly, unknown-line is named accounting not defect; fixtures pin SEQF to fixture path inherited by CLI subprocesses, real tee/audit keep default, fixture reset-seq cannot duplicate later seqs.
- REQ-037 response time dispatch-to-answer-observed, 1s poll, whole seconds ceil, never false 0.1s precision (#132); dispatch/query/plant/answer-parse failures (challenge-dispatch-failed, challenge-query-failed, challenge-plant-failed, challenge-answer-unreadable) warn + one immediate retry like mismatch/overtime, no traceback bypass; watch dispatch failure warn/retry/stop watch-dispatch-failed.

## Controls and hardening
- Controls red by name own reason before green: plant-off, heartbeat-stale, lossy, buffered, diag-tail-broken, diag-hang, plant-source-direct, plant-source-lost, anomaly/anomaly-not-reported.
- Plant-source multiset job log vs stream generic gate every run.
- Every step timeout-minutes bounded named; fixture asserts none unbounded.
- Dispatch inputs typed choices, duration number; validation gate + entry reject unknown/out-of-range by name; env only no shell interpolation.
- Actions pinned full 40-char SHA + version comment; fixture no mutable ref.

- REQ-038 exact reason set (#129): prove suppresses only each control's named consequences (suppressed= on PROOF), control-check passes only expected reason + control-cannot-be-goal marker, any extra reason reds by name (extra=); plant-off plants nothing at all (no heartbeat/canary/challenge/STREAM-ONLY/seed printed or pushed, audit completes AUDIT done then reds); heartbeat-stale beats once per run then silence; buffered holds direct planted@stream pushes to same EOF/audit-end flush.
- Named control consequences measured: buffered suppresses heartbeat-stale (held pushes drain serially at EOF, heartbeat thread stopped); plant-source-direct suppresses audit-failed + countdown-inexact; runtime-test-announcement never suppressed, announcements anchored line-start so DIAG-DETAIL quoting RUNTIME-TEST is no phantom.
- REQ-040 timeouts every workflow (clean-audit, clean-owner, coverage-mutmut, coverage-mutmut-merge, mutmut-parallel, ci, pr-agent, governance, grafana-effective, runner-handoff-120, traceability): checkout/validate/reset 2, folder/fixtures 5, diag 15, prove/control-check 8, audit 40 (above 900s goal + 1200s cap, under 65m job), owner/watch 27 (above 1500s cap, under 30m job), PR-Agent 14 under 15m, mutmut bounded under 350m jobs.
- REQ-041 dispatch inputs every workflow: control/mode choice (options exactly clean-code controls), durations/issue/shard/run-id number, resume boolean, string inputs (config JSON, nonce/run/challenge-ts, shard subset, code hash) declared type:string format-validated; tools/validate_dispatch_inputs.py for mutmut workflows, 0 = template value for parallel overrides; code gate is what env/code path hits.

## Done means
- Continuous >=900s control=none, only Grafana/heartbeats/random tests, exact/interleaving/accounting green same run, controls red same head before.
- Final head controls + 900s re-run after queue/coverage.

- Final proof landed 2026-12-25 main a3080a74: 9/9 controls CONTROL-CHECK PASS extra=none, then 900s run success challenges 3/3 exact, DIAG PASS, identical/interleaved/uncovered=0; later gaps in Known gaps (open #207 fresh mutmut stale, #219 mutmut 1/9 files at PLAN head).

## Live log watch
- No blind runs; live reading guaranteed before launch, stdout unbuffered tee, verified advancing.
- Moos browser live log every 5 min himself; summaries/truncated comments not reading.
- Rate/ETA reported as computed; per-core CPU+RAM every update or explicit no sampler.
- Failure: full untruncated log before redispatch; exact step/test/traceback named.
- Checkpoint/resume designed before launch if runtime may exceed limit.

- REQ-045/046 rule carried AGENTS.md + README.md, governance docs gate red by name on removal (#118); watch mechanism body docs/live-log-watch.md instantiated cron/hook per launch, fired immediately to verify, instruction without mechanism absent.
- REQ-046 every launched run leaves auditable record docs/live-log-records/<run-id>.md (#221), gated governance live-record: fields exact, check gaps at most 5 minutes, rate/ETA/per-core CPU+RAM or explicit no-sampler per check, terminal state named; launched = workflow_dispatch experiment workflows (clean-audit, clean-owner, coverage-mutmut, coverage-mutmut-merge, grafana-effective, mutmut-parallel, runner-handoff-120), event-triggered gates not launched.
- REQ-046 governance enumerates terminal launched runs since record rule landed (2026-12-25T08:08:11Z) every run, rejects live-log-record-missing:<run-id> once terminal 30 minutes (watcher grace); unwatched run recorded only explicit Reconstructed: naming gap, never backfilled check times (#233); Reconstructed marker must carry gap shape (reconstructed-at + sources, or watched live + named gap intervals with times; word gap alone or empty marker names nothing) else live-log-record-reconstructed-invalid (#234, #259).

## Tests
- Two types both necessary, neither substitutes; 90% both.
- Build: test-first failing by name, made-to-fail fixtures, fake Loki/fixed clock.
- Pinned coverage definition whole log_agent.py co_lines denominator, settrace numerator, test_seq_lock named exclusion, no exclusions/deletion to buy coverage; gate rejects below 90 and below ratchet; mechanical in fixtures. [Superseded scope (REQ-052): every shipped python file (9 targets) plus shell reject-site denominator; see additions below.]
- Unknown/missing CLI reject by name.
- coverage.py --branch cross-check independent.
- Runtime: controls, planted, exact/interleaving/accounting, 900s; every behaviour live, unexercised not claimed.

- REQ-050/055 runtime denominator pinned (#222): 20 named live behaviours in clean/coverage_gate.py RUNTIME_ITEMS (5 embedded runtime tests, 9 controls, exact/interleaving/accounting 900s, grafana-effective-permission, second-attempt-rerun, concurrency-lock, live-log-record, handoff-template), numerator committed evidence docs/runtime-coverage.json (run id + head per item, unknown/malformed rejects by name), gate at least 90% (18/20) every build, below rejects runtime-coverage-below-90.
- REQ-052 coverage targets=9 shipped python files (clean/log_agent.py, clean/coverage_gate.py, mutmut_config.py, mutmut_merge.py, tools/governance_gate.py, tools/mutmut_parallel_plan.py, tools/validate_dispatch_inputs.py, tools/mutmut_grafana.py, tools/mutmut_runner.py), numerator settrace over every build test file (clean/test_log_agent.py, tools/test_mutmut_parallel_plan.py, tools/test_governance_gate.py, tools/test_tools.py, tools/test_mutmut_grafana.py) file order except test_seq_lock, imports included; shell tools/validate-config.sh denominator 34 reject sites + CONFIG OK each exercised by name, new site without case reds pinned count; rejects coverage-below-90 and coverage-ratchet-drop; runs CI coverage step + clean-audit fixtures, every build test file both fixtures steps every build.
- REQ-053 every shipped CLI subcommand without required positional args or required env rejects by name exit 1, never traceback (#217: log_agent validate/new-runner/owner/watch/folder/prove/control-check, mutmut_grafana ensure/ship/prove env, mutmut_parallel_plan template path, mutmut_merge usage/cache, governance_gate commits file).
- REQ-054 coverage.py --branch over all nine shipped files (#218), fixtures via every build test file script entrypoint --append incl. test_seq_lock (four explicit processes + Barrier, 10 seqs each; Pool.map can hand all claims one worker), pinned gate exclusion is the one named delta; dispatch-only coverage-mutmut.yml re-runs cross-check only, duplicate mutmut job retired (#138), sole mutmut runner mutmut-parallel.yml.

## Mutmut
- Covering-test selection, survivors rerun-all; long steps tee live pipefail; no /tmp hidden output.
- Live-progress comment before launch or reject; PATCH 60s bounded tail 2000B CR split; 5 PATCH failures reject after final checkpoint; checkpoint sqlite snapshot+meta code/test/config hash every 300s inside run; restore only exact hash, mismatch/missing/corrupt reject fresh; 3 checkpoint failures reject; short timeout proof save/restore.
- Parallel: sequential tool, shard line ownership mod total, partition proven; namespaced checkpoints per total, legacy readable, empty-cache guard, merge exact accounting schema/conflict/incomplete/skipped classes, meta validation expected run id, honest red.
- Survivors named/classified; cosmetic documented, real weakness test-improvement queue; equivalent proven documented. [Superseded classification: re-triage proved the classes largely protocol, none filed cosmetic; see additions below.]
- Reusable parallel template one file: total_shards, runners, parallel_per_runner, shard_subset, resume, checkpoint interval; dispatch overrides; planner rejects invalid/capacity by name; contiguous blocks 4x8 default, 1x6/subset same file; resume=false fresh proof, restored never masquerades; live comment+util before launch or reject.
- REQ-056 mutmut mutates every shipped python file, all nine coverage-gate targets (#219): --paths-to-mutate names all nine, baseline coverage contexts measured over all from every build test file, covering-test selection exact nodeid in covering file (bare -k would select no tools test, manufacture kills), survivors --rerun-all every build test file, checkpoint code hash covers every mutated + test file in parallel and merge workflows.
- REQ-056 coverage contexts 1-based vs mutation line_number 0-based, lookup +1 (#185); runner wrapper tools/mutmut_runner.py maps every nonzero pytest exit to 1 (mutmut 2.5.1 counts returncode != 1 survived; pytest 2/4/5 manufactured survivors).
- REQ-058 per-shard guard (#160): each shard ulimit -v 3145728 (3 GiB per-process only, aggregate OOM still possible, stated), test runner group-kill wrapper (pytest own session, process-group SIGTERM/SIGKILL 300s cap; timeout alone left pipe-holding grandchild), stated in live-progress comment.
- REQ-060 planner limits (#139): unknown/duplicate template keys, checkpoint interval outside 1..3600, total/runners/parallel above 128/16/16 reject by name; invalid non-empty MUTMUT_SHARD rejects mutmut-shard-invalid instead of owning every line; each shard baseline streams live tee; parallel shard producers named tee exception (per-shard file, baseline tee live, watch loop echoes every shard live tail each cycle beside 60s comment).
- Merge fetch namespaced mutmut-checkpoint-<total>-<shard> every total (#139), legacy 16-shard un-namespaced explicit fallback shards=16 only; survivors post complete paginated comments never truncated; 0-mutant cache never pushed over good checkpoint (checkpoint-empty-cache skipped); merge identity excludes tested_against_hash, volatile baseline_time, ok_/bad_ normalized, reserved-word sqlite column quoted.
- Checkpoint defects fixed: final checkpoint_all retried 3x rc honoured, terminal comment before Grafana ship/prove (lost shard checkpoint root defects); resume hash-mismatch/missing/corrupt rejects checkpoint-resume-* starts fresh never silent; mutmut_timeout_s honoured watch loop final checkpoint then stop.
- REQ-059 zero unexplained standard: killed + proven equivalents = total, suspicious/timeout/untested/conflicts = 0 on fresh resume=false exact merge closes #207/#219; non-killed named by class in survivors docs, disposition by actual regenerated mutation not neighbouring-token class label.
- REQ-062 parallel mutmut Grafana auto-link deep+surface (#163): folder/dashboard ensured before launch, panel per runner surface+deep, realtime Loki streams labelled job/run/group/shard/source shipped every cycle, API query proof live, failure rejects by name.

## Requirements traceability (REQ-061)
- REQ-061 stable REQ-nnn IDs in PLAN.md (req~req-nnn~1), every build-time test tagged [utest->req~req-nnn~1] with IDs it proves; deterministic mature tool OpenFastTrace (since 2015; immature 0.x trial-only) runs every build.
- Reusable .github/workflows/traceability.yml gate fires every push + PR, every build workflow needs it, clean-audit fixtures also run it so generated runners inherit; only clean-owner (gating delays live answers) and pr-agent exempt, named in plan + gate test.
- Gate computes requirements coverage, writes gap list (-v failures, gaps named), enumerates every build-time test function, untagged fails by name, tagged set must equal testable set exactly, fails any uncovered testable requirement (drop = new uncovered, red by name).
- Models propose functionalities/links only, deterministic tool judges; runtime items demonstration, governance inspection, both stay named in denominator never silently excluded, headline = build-covered / all functionalities; baseline before gate 40/60 = 66.7% build-covered.
