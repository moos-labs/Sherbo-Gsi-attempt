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
- Next phase after this step's Path 1 acceptance: REQ-063 realtime full runner control while running (#489).


## Requirements traceability — indispensable foundation (Muhammad, 2026-12-24)

From the start, no exception: every plan functionality carries a stable
`REQ-nnn` ID below (`req~req-nnn~1`); every build-time test is tagged
`[utest->req~req-nnn~1]`
with the ID(s) it proves; a deterministic mature traceability tool
(OpenFastTrace, since 2015; immature 0.x tools are trial-only) runs in every build:
the reusable `.github/workflows/traceability.yml` gate fires on every push
and pull request and every build workflow needs it (clean-audit fixtures
also run it, so generated runner workflows inherit it); only the runtime
owner-answer workflow (clean-owner — gating it would delay live
answers) and the review-bot workflow (pr-agent) are exempt, named
here and in the gate test. It computes requirements
coverage, writes the gap list (`-v failures`, gaps named), every
build-time test function is enumerated and an untagged one fails by name,
the tagged set must equal the testable set exactly, and the gate fails on
any uncovered testable requirement (drop = new uncovered, red by name).
No test function name may repeat within or across test files: a second
definition shadows the first and an enumerated name must identify exactly
one test, so the governance docs gate AST-scans every `test_*.py` and
rejects each duplicate by name (`governance-duplicate-test:<file>:<name>`,
unparseable test file `governance-test-parse:<file>`, #330). Models may
only propose functionalities and links — the deterministic tool judges.
Runtime items are `demonstration` and governance items `inspection`:
they stay named in the denominator, never silently excluded, so the
headline percentage is build-covered / all functionalities, computed
by the gate from the parsed REQ sections and printed from its return
value, never a hardcoded workflow string (#289); the pre-gate
baseline below is pinned exact by fixture with its arithmetic, and
models-propose-only is mechanical (the judging workflows invoke no
model and carry no model secret). Baseline
2026-12-24 before this gate: 40/60 = 66.7% build-covered.
Demonstration REQ-056/057/059 are linked to their proving build
tests by a separate demonstration tag class, `[demonstration: req-056]`
(colon form) on the line above the test's utest tag, parsed by the
traceability gate with the exact proving-test registry pinned by
fixture; the utest tagged set stays exactly the testable set, and
the colon form is not an OpenFastTrace coverage tag, so OFT judging
is unchanged (#288).

### REQ-001 PLAN.md single source
`req~req-001~1`
Verification: inspection
PLAN.md single source; updates in place, no amendments, never shortened; fixed gaps folded in same motion. Mechanically pinned (#223): `tools/governance_gate.py docs` rejects by name if this REQ id, the single-plan-source statement, or AGENTS.md pointing here is removed. Behaviour gated (#266): an amendments heading (`governance-plan-amendments-present`), a second plan/amendments file (`governance-plan-source-duplicate:<path>`), or shrinking the plan body below the pinned non-Known-gaps floor (`governance-plan-shortened`; removing a gap line and folding the fix in cannot shrink it) each reject by name in `test_tpkg_tpkg_gov_01_complete`.

### REQ-002 Moos builds alone
`req~req-002~1`
Verification: inspection
Moos builds alone; Ins no role incl. review; free reviewers review, Moos decides findings. Mechanically pinned (#223): the governance docs gate rejects by name if the Ins-no-role statement leaves AGENTS.md. Acting gated live (#266): reviewer configs (CodeRabbit, cubic, Sourcery, DeepSource, PR-Agent) must stay enabled (`governance-reviewer-config:<name>`), and every governance run re-queries live state (`live-governance`): at least two free-reviewer bots acted within 30 days, recent merges are by moos-sherbo and never authored by Ins, open issues carry real labels, recent closes are `completed` with a Moos closing-evidence comment (acceptance verified + PR/run/main reference) — each defect rejects by name; PR-Agent via github-actions never substitutes for two independent free reviewers. Every live GitHub API fetch in the governance workflow goes through one bounded helper (#316): retry on 403/429 and transient 5xx/network honouring Retry-After and x-ratelimit-reset, at most 5 attempts and 120 s total wait, explicit User-Agent, per-process cache and call budget plus same-run fetch reuse and early-exit reviewer scan bounding event fan-out cost, and after the bound a named REJECT governance-live-api-<status>:rate-limited/forbidden/http instead of an unnamed traceback (run 51813398443 died unnamed on a fan-out 403; 264 governance runs in ~72 minutes against the shared per-repo GITHUB_TOKEN budget; merged in PR #317 to main 67281a4, live-settings step passing under rate limiting after bounded retry, Known gaps line removed on completion in the records dedupe motion (PR #328 merged to main 795db74 carrying the eight terminal records, duplicate records dropped from this lane on rebase) with manual completed issue transition following governance green on main). Reviewer acts count only real reviews (#326): quota apologies, automatic-review refusals and summary-only bot comments are notices (`reviewer_act_kind`), so cubic alone reds `governance-live-reviewers-not-acting` instead of false-greening on skipped reviewers. The acting-evidence scan itself is bounded-widened (#316 follow-up, runs 51835359924/51836687739): at most 15 most-recently-updated PRs, early exit at two acting, then bounded backoff re-scans (5 s, 15 s, cache-busted) for reviewer lag before the named reject stands — the old top-5 window churned real sourcery/deepsource reviews out under PR-update volume and red-masked every later governance step; the per-process call budget is 150, sized to that worst case, with early exit keeping the normal cost unchanged. The same motion folds Known gaps to live truth: #336 out (completed, closing evidence on the issue, fold PR #343 superseded by this fold) and #344 in, pinned open-issue lists updated with it; PR #348 then corrects the #344 branch-ratchet total in place and removes its Known gaps line with the pinned lists in the same motion, manual completed transition following merge. The #346 reviewer-scan change landed in PR #347 merged as main 113dbfb5 (governance run 51839638231 success on that main); this fold removes its Known gaps line with both pinned open-issue lists in the same motion, manual completed transition following merge, so the queue no longer overstates open work by one. PR-Agent itself is serialized (`concurrency: pr-agent`, `queue: max`, pending capped at 100 by GitHub) with one bounded retry after a GitHub rate-limit-aware backoff (cap 600 s) and a named `pr-agent-failed` reject: the 2026-12-25 unnamed failures were the shared installation API quota (403 reading PR commits, full job log run 51822096144), not the Cohere model/key, and recovered when the quota reset (success runs 51822558165, 51822672601, 51822787937). PR-Agent provider quota is cross-provider bounded (#457): 2026-12-28 the Cohere Trial key hit its 1000 API calls/month cap after ~5 days (direct probe HTTP 429 on command-a-03-2025/command-r7b-12-2024/command-r-08-2024; last success run 52201158727 01:17:40Z, every head failed from 01:27:10Z, backoff reason=upstream-or-model, not the GitHub quota) and both configured models shared that key, so no fallback could save an attempt; primary is now Groq free tier `openai/openai/gpt-oss-120b` via the OpenAI-compatible route (`OPENAI__API_BASE=https://api.groq.com/openai/v1`, `OPENAI__KEY` from the same secret; `groq/`-prefix attempts failed unnamed while the direct probe read groq=200) on the already-provisioned GROQ_API_KEY repo secret (live probe 2026-12-28 chat 200, 100 requests/day, 8000 tokens/min), fallback `cohere/command-a-03-2025` (monthly reset; `groq/qwen/qwen3.8-27b` rejected as fallback, its 1000 output tokens/min limit is under PR-Agent's 4096 output floor, live probe 2026-12-28), `config.custom_model_max_tokens: 131072` for the model absent from its token-limit table, total budget `config.max_model_tokens: 7000` with `config.max_output_tokens: 0` (variant 1 at 7500/4096 failed locally before any provider call, full log run 52276030970: pinned v0.51.0 caps the fixed prompt at 7500 - 4096 output reserve - 1500 additional reserve = 1904, below the fixed review prompt, so the related-ticket omission marker could not fit; 0 is the documented unset output cap, sending no max_tokens and falling back to the soft 1500 / hard 1000 output reserves, so 7000 gives a 4000 fixed-prompt limit and input <= 6000 with ~2000 of the Groq free 8000 tokens/min window left for actual output, and the uncapped first Groq head's requested 16270, full log run 52274207154, shows omitted max_tokens is not charged at the 65536 model ceiling), ticket analysis off (`pr_reviewer.require_ticket_analysis_review: false`, no related-ticket section or omission marker) and previous findings off (`pr_reviewer.max_previous_findings_chars: 0`), repo context off and description/commit caps 200 each so the fixed prompt fits with margin, both attempts identically, and the named reject no longer misattributes local prompt-budget failures to upstream quota, pinned by test_pr_agent_reviewer_acting_live; the retry backoff probes both providers (HTTP status/error code only, no key material) and names the result in its warning annotation (`pr-agent-provider-probe`), so a dead provider is named in the check surface, not only in attempt logs, except on the github-api-rate-limit path, where both provider probes are skipped and the annotation names `skipped-github-rate-limit` instead of provider evidence. The default retry wait is 65 s (also the floor on the github-api-rate-limit path), so attempt 2 starts outside the Groq 8000 tokens/min window attempt 1 may have consumed: at input <= 6000 per attempt, two attempts cannot share one minute.

### REQ-003 Every item/gap/instruction is a GitHub issue with real label
`req~req-003~1`
Verification: inspection
Every item/gap/instruction is a GitHub issue with real label; close only fully done; partial merges no closing keywords. Enforced (#119): issue/PR templates require a real label, failing test by name + red evidence before code, acceptance and live evidence; the deterministic LLM-free gate (.github/workflows/governance.yml + tools/governance_gate.py) checks label presence and TDD-evidence fields on every issue/PR event, red by name, models propose only; no PR title/body/commit may carry a GitHub closing keyword at all (#200: cubic's appended summary "Fixes #141" auto-closed #141 twice before acceptance despite the body saying it must not — the gate rejects `governance-closing-keyword:#N` on title, body and commit messages, negations and `fix(#N):` prefixes stay green, and `governance` is a required status check on main so a body edit re-runs the gate and blocks merge until cleaned; issues close manually only after acceptance verified); the 20 retro-labelled unlabelled closed issues (#1, #21, #29-#44, #49, #71) carry real labels matching their content. The issue itself carries the test-first fields (#215): `Failing test:` (a `test_*` name), `Red evidence:`, `Acceptance:` and `Live evidence:` are enforced on issue events exactly as on PR events, placeholders reject by name — acceptance prose alone no longer passes. Chronology gated mechanically (#268): literally every issue/pull_request/pull_request_review event type triggers the gate (workflow types equal the gate EVENT_TYPES table exactly, unknown/missing action and not-completed close reject by name), and on every open PR the governance workflow runs every linked issue's named failing test in a base worktree carrying only the PR test files (must go red by name) and on head (must pass), where base is the PR fork point (parent of the oldest non-merge PR commit, selected by chronology_base_sha, #406), never the current main tip that update-branch merges into the head (plain merge-base then returns that tip, where behaviour landed on main already passes on base), with issue-before-PR/commits, real red/live evidence, plan body never shortened versus base and removed gap lines folded in (head plan body grows) checked by `tdd-chronology`. Partial PR for a package issue (issue body lists `Packages: TPKG-...`, #279): the PR's own failing test carrying the issue-number token (`test_..._<issue>_...`) is the chronology test (defined, in diff, red on base, green on head, real evidence — every other check unchanged), because the issue's package-completion test cannot be green until the whole package lands; demanding it deadlocked partial landings (PR #318/#319 governance-tdd-test-not-defined for test_tpkg_tpkg_ctrl_01_complete) while the terminal-records step simultaneously red main for the missing records those PRs carry. A PR test without the issue token and not named in the issue still rejects governance-tdd-test-name-mismatch. Closing-keyword URL form (`.../issues/N`, no `#`) rejects too (#269). External state gated (#269): every governance run re-queries the live repo + ruleset (`repo-settings`: public, PR required, fixtures+governance required checks, deletion/force-push blocked, no bypass actors, merged branches deleted, squash/merge-commit message forms pinned so no closing keyword rides a merge); admin-only fields (secret scanning + push protection, Actions SHA-pinning, delete-branch-on-merge, squash/merge message forms — all omitted from the workflow token repo read, proven live on PR #298) come from committed `docs/github-settings-evidence.json`, live-queried by Moos and freshness-gated at 30 days (`governance-settings-evidence-stale`).

### REQ-004 Public repo moos-labs/Sherbo-Gsi-attempt
`req~req-004~1`
Verification: inspection
Public repo moos-labs/Sherbo-Gsi-attempt; AGENTS.md points to plan, explains log agent in English; README describes clean path. Mechanically pinned (#223): the governance docs gate rejects by name if the repo slug leaves README.md. Content gated (#266): AGENTS.md must explain the log agent (owner, answers-only, audit stream, dedicated tokens, not-from-memory, reads-live) in English, README.md must describe the clean path (clean-audit/clean-owner, only owner path, controls, template), and repo visibility is asserted live public by `repo-settings` (#269).

### REQ-005 Tokens
`req~req-005~1`
Verification: inspection
Tokens: one full bootstrap per service, mint/rotate/revoke only; scoped narrow day-to-day; bootstrap never runner secret; every policy read back by name pre-use (grafana-audit) and effective permission probed live per token (#214: write tokens push and cannot read, read tokens read and cannot push, owner-read LBAC filters a foreign source whose line provably exists; name-only scope proof never passes), registry in docs/grafana-tokens.md, Grafana audit live evidence (#270): docs/grafana-audit-evidence.md records the bootstrap mint-only audit at head (every policy read back by name, retention/permissions exact, effective probe exact), folder SA cannot list service accounts/roles/policies, mint-use-revoke with revoked-use denied, and the dispatched grafana-effective run; inactive policy status rejects by name and the registry is secret-scanned whole. All-services registry (#267): docs/token-services.md cross-checks every token-factory service plus Grafana -- one bootstrap, pinned mint verdict, scoped day-to-day or named none-reason, mint/rotate/revoke-only or named exception with blocker and unlock route, secret-value scan, bootstrap markers absent from every workflow; live scoped-narrow and Resend mint-use-revoke probes 2026-12-25. retention/permissions asserted live. Mechanically pinned (#223): the governance docs gate cross-checks every registry policy (name, id, scope, repo secret) against the controller policy table and rejects by name if the bootstrap token name appears in any workflow file.

### REQ-006 attempt.config.json is THE template
`req~req-006~1`
Verification: test
Needs: utest
attempt.config.json is THE template; copy+fill per runner: attempt name, Grafana home, sources {name,plantable}, inspection gaps. Fidelity (#125): every field takes effect end-to-end or rejects by name — Grafana home is pinned pinkimpatiens2422/logs-prod-039 (push/query/user exact, `config-grafana-home`; only datasource_uid varies, verified live), the validated grafana fields drive Loki push/query/uid (disagreeing LOKI_PUSH_URL/LOKI_USER_ID env rejects `config-grafana-env-mismatch`), unknown/credential-shaped nested keys reject, there is no run_id field (workflow RUN_ID; a run_id key rejects unknown), and the normalized config (grafana included) is exactly what new-runner pins and owner dispatch carries, idempotent on revalidation. No template field is default-filled (#216): an absent top field, grafana/inspection sub-field, or source `plantable` (incl. the string-source shorthand) rejects `config-missing-field` naming every absent field, in both validators; the template run-id explanation names `clean-<github.run_id>-<github.run_attempt>`.

### REQ-007 Nothing else called template
`req~req-007~1`
Verification: test
Needs: utest
Nothing else called template: controller code, audit workflow, generated runner workflow, system named distinctly. Parallel-mutmut template file distinct, named separately. Naming-drift gate over docs/code/workflows (#271, `test_tpkg_tpkg_tpl_02_complete`).

### REQ-008 Self-explaining _comment fields
`req~req-008~1`
Verification: test
Needs: utest
Self-explaining _comment fields: what/how to fill, new-runner/owner-selector/dispatch steps, secret names never values; stripped before validation; non-text comment rejects by name. Comment content pinned phrase-exact in both template files (#271, `test_tpkg_tpkg_tpl_03_complete`).

### REQ-009 Handoff
`req~req-009~1`
Verification: demonstration
Handoff: another agent with only filled template + repo link fills, launches, automatic Grafana linking per source; runtime test, must pass live.

### REQ-010 Embedded runtime_tests field executed every run, announced embedded-in-template
`req~req-010~1`
Verification: test
Needs: utest
Embedded runtime_tests field executed every run, announced embedded-in-template; unknown/duplicate rejects by name. Full set required (#127): a subset rejects `config-runtime-tests-missing`, extra keys in an entry reject `config-runtime-test-shape`; each test is announced `phase=announced` (runtime-tests step) and `phase=executed` (audit), prove requires exactly one of each, exact set — unknown test/phase announcements red the same name (#273, `test_tpkg_tpkg_tpl_08_complete`) (`runtime-test-announcement`) and gates each test on its real evidence — folder readback exact, heartbeat liveness, challenge last-5 exact+answers, stream identity/interleaving/accounting/diag, owner watch report — named `runtime-test-<name>` on the PROOF line (`runtime_tests=<name>:pass|fail`); on controls those failures are named suppressed consequences so the exact control reason set (#129) is preserved. Build tests separate files, never embedded.

### REQ-011 Own folder/group/project per attempt on pinned stack pinkimpatiens2422/logs-prod-039
`req~req-011~1`
Verification: test
Needs: utest
Own folder/group/project per attempt on pinned stack pinkimpatiens2422/logs-prod-039; create-or-reuse exact title; duplicate/wrong-stack/missing-token reject by name.

### REQ-012 Dashboard inside folder, one Loki panel per source + log agent audit
`req~req-012~1`
Verification: test
Needs: utest
Dashboard inside folder, one Loki panel per source + log agent audit; read back exact incl. panel exprs/datasource uid.

### REQ-013 One stream per source + special log agent audit stream.
`req~req-013~1`
Verification: test
Needs: utest
One stream per source + special log agent audit stream.

### REQ-014 Attempt-scoped labels
`req~req-014~1`
Verification: test
Needs: utest
Attempt-scoped labels: every push attempt+job+source; queries/panels select attempt; other attempts cannot enter proof. Run identity carries `github.run_attempt` (`clean-<run_id>-<run_attempt>`, #131) so a re-run's lines never mix into the next attempt's proof/challenges/watch; prove/control-check inherit the audit job's run id as a job output, so re-running only failed jobs keeps the identity the audit streamed under; same-attempt runners are locked by an attempt concurrency group (queued, never cancelled) in clean-audit and generated runners alike; exercised live (#220): run 51747828688 stayed pending from 07:30:46Z until run 51747823462 completed success 07:36:12Z, then ran to success, and 51747823462 re-ran as run_attempt 2 with run identity clean-51747823462-2 (bootstrap pair 51742601572/51742605536 first proved the lock and rerun identity on head 999ece6).

### REQ-015 Datasource uid verified Loki on pinned stack
`req~req-015~1`
Verification: test
Needs: utest
Datasource uid verified Loki on pinned stack; token identity scoped folder SA; wrong uid/identity/duplicate/missing reject, no fallback.

### REQ-016 New runner
`req~req-016~1`
Verification: test
Needs: utest
New runner: generate runner-<slug>.yml from audit workflow; config pinned ATTEMPT_CONFIG_JSON, no dispatch override; unique name, attempt concurrency lock pinned to the runner's attempt (#131), run identity with `run_attempt` inherited; permissions/pins/timeouts/secret names unchanged; dispatch-only; byte-stable; reject slug collision/invalid slug/bad config/drifted anchors (incl. run-id anchors) by name. Permissions and timeouts are pinned exact (#213): the generator rejects `runner-audit-workflow-drift anchor=permissions|timeouts` if clean-audit's permission block or timeout sequence is widened, narrowed, added to or removed from, instead of inheriting the drift into a generated runner.

### REQ-017 Config validation in clean code + validate-config.sh
`req~req-017~1`
Verification: test
Needs: utest
Config validation in clean code + validate-config.sh; bad config reject by name; gaps only narrow 60-600s countdown; only the primary source may be plantable, a plantable secondary rejects `config-source-plantable-secondary` (#128). Parity (#126): both validators give identical verdicts on one shared corpus fixture (template fidelity, wrong home, credential/unknown nested keys, source/inspection/runtime-test/control shapes), with the same reject names; shell pins match PLAN (labels `attempt job source`, reply window 180 s). An unfittable gap/duration combo rejects pre-launch at dispatch validation (`config-inspection-gaps-cannot-fit`, #132; buffered exempt, it defers challenges). Absent template fields reject `config-missing-field` by field name in both validators (#216), never default-filled; the shell reject-site denominator is 66 plus the CONFIG OK path.

### REQ-018 Owner read-selector
`req~req-018~1`
Verification: test
Needs: utest
Owner read-selector: exactly configured sources + audit, escaped/sorted/deduped/no job matcher; computed from template; ensure policy identity, scopes=[logs:read], single stack realm; update only strict subset, exact=no-op; read back exact; reject wrong policy/extra scopes/widened/foreign selector/mismatch/missing bootstrap; no fallback.

### REQ-019 First/only source now
`req~req-019~1`
Verification: test
Needs: utest
First/only source now: GitHub runner itself.

### REQ-020 Fixed heartbeats every source
`req~req-020~1`
Verification: test
Needs: utest
Fixed heartbeats every source; tee forwarder initial + every 10s while streamed step runs; same lossy/buffered path; suppressed plant-off; push failure fails step by name.

### REQ-021 Post-source jobs (prove/control-check) do not heartbeat source
`req~req-021~1`
Verification: test
Needs: utest
Post-source jobs (prove/control-check) do not heartbeat source; results land as result@stream seq=0 no heartbeat, read back exact, result-not-streamed fails; counted, excluded from exact/interleaving/liveness/diag/anomaly. Their GitHub job-list read (`gh_get`) retries bounded on 403/429/5xx honouring Retry-After (delay-seconds and HTTP-date forms) and x-ratelimit-reset, and on transport failures (URLError/timeout/connection) with the same bounded backoff (at most 5 attempts, 120s total wait, mirroring the #316 governance pattern in the shipped single file) and after the bound rejects by name `REJECT reason=github-api-<status>` (transport: `github-api-transport`), never an unnamed traceback (#320: heartbeat-stale run 51814068743 control-check died on a transient 403).

### REQ-022 Liveness measured
`req~req-022~1`
Verification: test
Needs: utest
Liveness measured: heartbeat age >15s FAIL; check before challenge (60s cycle bound), verdicts/end (15s); proof longest gap + tail gap from mono stamps; controls keep own red reason.

### REQ-023 Planted in source itself
`req~req-023~1`
Verification: test
Needs: utest
Planted in source itself; plantable=false direct to stream planted@stream never job log; plantable planted@source printed path; interleaving counts direct heartbeats, ratio by tee work lines. Only the primary source may be plantable: tee streams the primary job log only, so a plantable secondary could never plant in its own source and rejects by name (`config-source-plantable-secondary`, both validators) until per-source planting/streaming exists (#128); secondary sources are `plantable: false` and receive heartbeats/challenges/canary direct, seeded at audit start, last-5 asked of every source.

### REQ-024 Every planted line labelled planted@source vs planted@stream with distinct accounting.
`req~req-024~1`
Verification: test
Needs: utest
Every planted line labelled planted@source vs planted@stream with distinct accounting.

### REQ-025 Actual job log streams realtime line-by-line same stream as heartbeats/challenges/tests/re
`req~req-025~1`
Verification: test
Needs: utest
Actual job log streams realtime line-by-line same stream as heartbeats/challenges/tests/results; synthetic only = deviation.

### REQ-026 Tee realtime shell lines
`req~req-026~1`
Verification: test
Needs: utest
Tee realtime shell lines; diag pages complete delayed final cross-check only, not realtime claim.

### REQ-027 Diag
`req~req-027~1`
Verification: test
Needs: utest
Diag: bounded poll/read; diag-hang, diag-tail-broken, diag-mismatch, diag-absent, diag-pages-lag by name; every streamed seq exact except planted@stream/result@stream, as a multiset (each streamed copy needs its own page copy; losing one duplicate copy is diag-mismatch, #211); tail present; DIAG verdict to audit stream; proof fails unless PASS. Cutoff is the highest seq streamed when diag starts: every seq up to it, including lines after AUDIT done, is cross-checked; seq lines issued after it (the diag step's own tee heartbeats/verdict) are the named `exempted` class, counted on the DIAG verdict and as `diag_exempted=` on the PROOF line; a PASS without the count fails `diag-exemption-unnamed` (#130). Poll bound 720s (measured pages tail lag exceeds 240s, #184); cutoff advances while polling to pre-diag non-heartbeat seqs seen in later queries, bounded by the seq counter at diag start (the pre-diag high-water) so diag-era seq lines issued while polling never raise expected_seq past it; diag-step heartbeats and DIAG-POLL progress lines (printed every 30s so silent controls still move the job log and the pages tail can flush) stay the exempted class; pages still advancing at the deadline verdict diag-pages-lag (pages_state=lagging), a static absent tail diag-tail-broken (pages_state=static), no pages diag-absent (pages_state=absent), PASS pages_state=complete. An early-reject audit never prints AUDIT done (heartbeat-stale 51694688332: missing=0, tail_ok=false for the full 720s); when every seq in (cutoff, bound] is accounted as a heartbeat in the stream or the pages (the bound includes the diag-tee initial heartbeat seq the cutoff excludes — requiring cutoff == bound made early-reject completeness unreachable with heartbeats on, buffered run 51814079663 burning the full 720s at missing=0, #321) and pages carry every pre-diag seq line, the tail is present by construction and diag PASSes fast — a genuinely missing tail line or unaccounted seq stays red by name. Cutoff advance from the pages strips the job-log timestamp before the heartbeat check: the diag-step tee heartbeat reaching the pages while `buffered` holds its push to step EOF must not enter the cutoff, or the stream is never complete (`diag-stream-incomplete`, #141 buffered run 51708693668).

### REQ-028 Named classes for lines not both sides, own count/reason
`req~req-028~1`
Verification: test
Needs: utest
Named classes for lines not both sides, own count/reason; 100% realtime preamble/actions/post-job unavailable stated.

### REQ-029 Exact-line stream vs job log identical=true uncovered=0
`req~req-029~1`
Verification: test
Needs: utest
Exact-line stream vs job log identical=true uncovered=0; extras only counted classes, checked by identity: the remaining stream multiset must equal the planted@stream multiset exactly, never the extra count alone (#210).

### REQ-030 Interleaving true/false/undecidable, only true passes
`req~req-030~1`
Verification: test
Needs: utest
Interleaving true/false/undecidable, only true passes; undecidable fails by name; max_work_run_ms measured; over interval false/work-run-too-long.

### REQ-031 Accounting closes total=compared+named classes+uncovered remainder 0.
`req~req-031~1`
Verification: test
Needs: utest
Accounting closes total=compared+named classes+uncovered remainder 0; the remainder is not the proof: an independent second classifier recounts every class (recount_exact) and the independent remainder (total - multiset intersection - recounted excepted - recounted uncovered) must be 0 in prove (#212).

### REQ-032 Countdown first 1s then random 60-600s
`req~req-032~1`
Verification: test
Needs: utest
Countdown first 1s then random 60-600s; secondary seeded at start; canary after first; uniform feasible narrowed bound; never before scheduled/previous+gap; proof countdown-inexact reject; first actual within 3 s is the pinned tolerance (#132; #209 countdown clock starts at schedule announcement after setup — watch dispatch, canaries, secondary seeds — so setup time is not challenge lateness; the scheduled 1 s offset itself is exact).

### REQ-033 At zero challenge into source stream asking last 5 lines every source, answered via the control channel (REQ-065).
`req~req-033~1`
Verification: test
Needs: utest
At zero challenge into source stream asking last 5 lines every source, answered via the control channel (REQ-065); audit stream is evidence mirror, not transport.

### REQ-034 Log agent belongs to attempt owner only
`req~req-034~1`
Verification: test
Needs: utest
Log agent belongs to attempt owner only; direct guaranteed communication over the REQ-064 control channel (pinggy tunnel primary, signed-comment fallback, readiness proven in setup before the countdown clock, REQ-065).

### REQ-035 Live line-by-line reading
`req~req-035~1`
Verification: test
Needs: utest
Live line-by-line reading; watch mode dispatch at start; poll 2s deduped catch-up; owner tokens; report error/reject/warning/mismatch plus the named unknown-line class (bounded 5-line sample per source, excess suppressed-counted) to audit stream + job log as appear; structural anomalies report live bounded+deduped (#133: malformed-trailer/seq-duplicate at once, seq-gap/heartbeat-gap after persisting 3 polls, heartbeat silence by arrival age >15s, final deduped scan at end); watch query failures report watch-query-failed once per episode after 3 failed polls; WATCH-REPORT accounting every line from AUDIT start onward (pre-start setup/fixtures lines, including made-to-fail fixture REJECT output, are step-gated, not attempt anomalies; the watch waits for the AUDIT start line while it ingests, and if it never reaches the stream the fallback at AUDIT done/deadline reports everything read); control=none without report watch-absent fail and defect kinds in the report fail prove as watch-anomaly; credential lines redacted. Fixtures never touch the runner's real seq state: the test process pins `SEQF` to a fixture path its CLI subprocesses inherit (the real tee/audit processes set no `SEQF` and keep the default), so a fixture `reset-seq` cannot duplicate later seqs.

### REQ-036 Answers only over the authenticated challenge channel, mirrored to log agent audit; challenges never on audit
`req~req-036~1`
Verification: test
Needs: utest
Answers only over the authenticated challenge channel (REQ-065), mirrored to the log agent audit stream by the runner; challenges never on the audit stream; dedicated owner logs:write policy, missing rejects no fallback; owner push refuses other streams; LBAC read-only proven, write restriction separate token + code guard.

### REQ-037 Runner checks answers vs each source, streams results + response time
`req~req-037~1`
Verification: test
Needs: utest
Runner checks answers vs each source, streams results + response time (dispatch to answer observed, 1s poll, whole seconds ceil — never false 0.1s precision, #132); bounded 3min window; mismatch/overtime and dispatch/query/plant/answer-parse/channel failures (`challenge-query-failed`, `challenge-plant-failed`, `challenge-answer-unreadable`, `challenge-channel-not-ready`, `challenge-send-failed`, `challenge-refused`, `challenge-mirror-failed`; route/duplicate/stranger/late/owner-absent named verdicts, REQ-065) all warn + one immediate retry; failing retry stops explicit stop_reason, expected vs received, response time omitted if none; watch dispatch failure likewise warns, retries once, stops `watch-dispatch-failed`; proof exact cycle carries response time; answers belong to challenged nonces, strangers rejected.

### REQ-038 Controls red by name own reason before green
`req~req-038~1`
Verification: test
Needs: utest
Controls red by name own reason before green: plant-off, heartbeat-stale, lossy, buffered, diag-tail-broken, diag-hang, plant-source-direct, plant-source-lost, anomaly/anomaly-not-reported. Exactly that reason set: prove suppresses only each control's named consequences (listed `suppressed=` on the PROOF line) and control-check passes only on the expected reason plus the `control-cannot-be-goal` marker — any extra reason is a second defect and reds control-check by name (`extra=`) (#129). Plant-off plants nothing at all (no heartbeat/canary/challenge/STREAM-ONLY/seed, printed or pushed; audit still completes, AUDIT done, then reds); heartbeat-stale beats once per run (reset step) then silence, never an initial beat per step; buffered holds direct planted@stream pushes (tee secondary beats and audit direct pushes) to the same EOF/audit-end flush as work lines.

### REQ-039 Plant-source multiset job log vs stream generic gate every run.
`req~req-039~1`
Verification: test
Needs: utest
Plant-source multiset job log vs stream generic gate every run.

### REQ-040 Every step timeout-minutes bounded named
`req~req-040~1`
Verification: test
Needs: utest
Every step timeout-minutes bounded named in every workflow; fixture asserts none unbounded.

### REQ-041 Dispatch inputs typed choices, duration number
`req~req-041~1`
Verification: test
Needs: utest
Dispatch inputs typed (choice/number/boolean/string) in every workflow; validation gate + entry reject unknown/out-of-range by name; env only no shell interpolation.

### REQ-042 Actions pinned full 40-char SHA + version comment
`req~req-042~1`
Verification: test
Needs: utest
Actions pinned full 40-char SHA + version comment; fixture no mutable ref.

### REQ-043 Continuous >=900s control=none, only Grafana/heartbeats/random tests, exact/interleaving/a
`req~req-043~1`
Verification: demonstration
Continuous >=900s control=none, only Grafana/heartbeats/random tests, exact/interleaving/accounting green same run, controls red same head before.

### REQ-044 Pinned-head controls + 900s acceptance, mutation non-blocking (Path 1).
`req~req-044~1`
Verification: demonstration
Controls + 900s once at frozen pinned head; mutation non-blocking weekly report, never gates acceptance. Weekly mechanism (Track C, Muhammad approval 2027-01-01): `.github/workflows/mutmut-weekly.yml` schedule Mon 03:17 UTC calls mutmut-parallel (workflow_call) fresh resume=false 4x8 on #207; exact-zero judged from that report plus coverage-mutmut-merge accounting dispatched with the weekly run id as expected_run_id (killed + proven equivalents = total, suspicious/timeout/untested/conflicts = 0), survivors partitioned by name, partial INCOMPLETE, red weekly never blocks merge/acceptance. #207 re-scoped to that weekly exact-zero report; #219 ten-target coverage landed (TPKG-MUT-06 COMPLETE in functionalities), #219 stays open until weekly exact accounting, survivor accounting carried by #207; #431 engine landed, rate/proof criterion carried by the weekly report, issue stays open until rate >= old stack on a weekly run; #351/#377 exact-merge and #286/#287 package completion judged on the weekly run + merge accounting; #363/#398 silence/shard-death verdicts ride the existing mutmut watch layer under REQ-064 two-monitor-max, no third monitor.

### REQ-045 No blind runs
`req~req-045~1`
Verification: inspection
No blind runs; live reading guaranteed before launch, stdout unbuffered tee, verified advancing. Carried in AGENTS.md + README.md and gated by tools/governance_gate.py docs, red by name on removal (#118).

### REQ-046 Moos browser live log every 5 min himself
`req~req-046~1`
Verification: inspection
Moos browser live log every 5 min himself; summaries/truncated comments not reading. Watch mechanism body docs/live-log-watch.md instantiated as a cron/hook watch per launch, fired immediately to verify; instruction without mechanism is absent (#118). Mutmut surface-stream silence over 120s for any group during an in_progress run raises an immediate named watchdog alarm (`WATCHDOG-ALARM mutmut-surface-silence` with run id, group and stream age, `tools/mutmut_grafana.py watchdog` polled at most every 60s by the watch and relayed to the GSI chat at once, repeats bounded to one line per group per 60s with escalating count, recovery announced with the blind interval; under-threshold and terminal runs never alarm; made-to-fail control `test_mutmut_watchdog_silence_alarm`, #362; landed in PR #366 merged to main 9518da1ef2fe0bb07f0e636b0b385d3f292ab66d on exact head 60188ab4a121a2d307d2e109f93860d581c56590 with ci run 51896317027 success, coverage ratchet root cause named from the full fixtures log as mutmut_grafana 477/481 = 99.17% against ratchet 99.31 with uncovered lines 418-420 and 634, the invalid-response reject then covered by name for 480/481 = 99.79% measured locally, and the watch invocation plus GSI-chat relay pinned by the same named test so removing the wiring from docs/live-log-watch.md is red by name, never a silent false-green). Every launched run leaves an auditable record at docs/live-log-records/<run-id>.md (#221), gated by tools/governance_gate.py live-record (fields exact, check gaps at most 5 minutes, rate/ETA/per-core CPU+RAM or explicit no-sampler per check, terminal state named). Launched means a workflow_dispatch experiment workflow (clean-audit, clean-owner, coverage-mutmut, coverage-mutmut-merge, grafana-effective, mutmut-parallel, runner-handoff-120) or a generated runner-<slug> workflow (#282); event-triggered gate workflows are not launched runs. Before dispatch a launch passes tools/governance_gate.py prelaunch: Live-Route guaranteed and verified advancing, Watch cron/hook instantiated and fired immediately, Checkpoint/resume designed when expected runtime may exceed the limit, Full-Log read of a failed previous run before redispatch, each rejecting by name (#282). Records of runs started at or after 2026-12-25T16:00:00Z carry Live-Route/Watch/Full-Log/Checkpoint fields and browser=moos-browser q5m evidence per check (named none-reconstructed absence only on a Reconstructed record); record fields are exact (unknown/duplicate/title/workflow/issue/conclusion shapes reject) and rate/eta/cpu_ram values are validated (#282). A record may carry optional Job-Started (earliest job started_at) naming the concurrency queue wait after Started; when present and within Started..Terminal the checkpoint duration is measured job-start-to-terminal excluding that queue wait, absent or invalid (live-log-record-job-started-invalid) the full Started-to-Terminal span is measured, and a job span over 1800s still rejects Checkpoint not-needed (live-log-record-checkpoint-required) — a queued run whose jobs ran under the limit needs no checkpoint and a workflow with no checkpoint mechanism never claims designed (#279, run 51818602469). The governance workflow enumerates terminal launched runs created since the record rule landed (2026-12-25T08:08:11Z, #221) on every run and rejects live-log-record-missing:<run-id> by name once a run has been terminal 30 minutes (the watcher's grace to commit the record with the work it watched), so a terminal run without its record cannot pass silently (#243). A rerun-attempt record names Started as that attempt run_started_at and names created, prior-attempt and concurrency-queue times in Reconstructed, so the checkpoint shape measures attempt execution, not queue-inflated created-to-terminal wall time (run 51818602469: created 2026-12-25T17:01:16Z, attempt 2 run_started_at 2026-12-25T17:26:06Z, jobs 2026-12-25T17:33:55Z to 2026-12-25T17:43:31Z). A Reconstructed: record must carry its gap shape (reconstructed-at + sources, or watched live + named gap intervals with times; the word gap alone, or an empty marker, names nothing) or it rejects live-log-record-reconstructed-invalid (#234, #259). A Reconstructed record claiming watched-live/every-5-minutes is bound by the same 300s check gap within Started..Terminal: every >300s interval named explicitly (ISO or HH:MM interval) or it rejects live-log-record-check-gap, terminal-read checks after Terminal excluded, and a Surface-Gap-Max-S over 300 rejects live-log-record-surface-gap unless the gap interval is named (#357, #361). Fold completion (#451/#452, smoke 52230224604 survivors): the selective coverage tracer and measured 8 m ratchet bound plus the 52226386689 reconstructed record merged in PR #453 as main 0d5e24bee10799c1aeb7cbb062b3e4c160685ac2 with main ci run 52242685698 success 2026-12-28T07:01:58Z, so the #451/#452 Known gaps lines leave with every pinned open-issue list at the live open set 19 in this motion and manual completed transitions with evidence comments land before merge so governance known-gaps matches live truth at every step; subset smoke 52230224604 on 48aeef1d terminal completed/failure with reconstructed counts tested662 killed660 survived2 (Grafana/API reconstruction, no exact-line identity or interleaving claim against the GitHub job log), survivors mutant2769 clean/log_agent.py:2223 truthiness-equivalent False reset restructured to 0 with recount_exact/step_echo pins and mutant9461 tools/mutmut_runner.py:578 elapsed format pinned integer-exact, record docs/live-log-records/52230224604.md in this motion, subset re-smoke shards 0,1 then fresh proof owed on the merged head, no blind rerun.

### REQ-047 Rate/ETA reported as computed
`req~req-047~1`
Verification: inspection
Rate/ETA reported as computed; per-core CPU+RAM every update or explicit no sampler. Mandated by the docs/live-log-watch.md watch body (#118).

### REQ-048 Failure
`req~req-048~1`
Verification: inspection
Failure: full untruncated log before redispatch; exact step/test/traceback named. Mandated by the docs/live-log-watch.md watch body (#118).

### REQ-049 Checkpoint/resume designed before launch if runtime may exceed limit.
`req~req-049~1`
Verification: inspection
Checkpoint/resume designed before launch if runtime may exceed limit. Mandated by the docs/live-log-watch.md watch body (#118).

### REQ-050 Two types both necessary, neither substitutes
`req~req-050~1`
Verification: inspection
Two types both necessary, neither substitutes; 90% both. Runtime denominator pinned (#222): 20 named live behaviours in clean/coverage_gate.py RUNTIME_ITEMS, numerator from committed run evidence docs/runtime-coverage.json, gate at least 90% (18/20) in every build.

### REQ-051 Build
`req~req-051~1`
Verification: test
Needs: utest
Build: test-first failing by name, made-to-fail fixtures, fake Loki/fixed clock.

### REQ-052 Pinned coverage definition every shipped python file co_lines denominator, settrace numerator, shell reject-site denominator
`req~req-052~1`
Verification: test
Needs: utest
Pinned coverage definition: every shipped python file whole-file co_lines denominator, settrace numerator over every build test file, test_seq_lock named exclusion, shell validate-config.sh reject-site + OK denominator, no exclusions/deletion to buy coverage; gate rejects below 90 and below per-file ratchet; mechanical in fixtures, all build tests every build.

### REQ-053 Unknown/missing CLI reject by name.
`req~req-053~1`
Verification: test
Needs: utest
Unknown/missing CLI reject by name: every shipped CLI subcommand without its required positional args or required env rejects by name with exit 1, never a traceback (#217: log_agent validate/new-runner/owner/watch/folder/prove/control-check, mutmut_grafana ensure/ship/prove env, mutmut_parallel_plan template path, mutmut_merge usage/cache, governance_gate commits file).

### REQ-054 coverage.py --branch cross-check independent.
`req~req-054~1`
Verification: demonstration
coverage.py --branch cross-check independent.

### REQ-055 Runtime
`req~req-055~1`
Verification: demonstration
Runtime: controls, planted, exact/interleaving/accounting, 900s; every behaviour live, unexercised not claimed. Denominator 20 pinned items (#222: 5 embedded runtime tests, 9 controls, 900s proof, grafana-effective-permission, second-attempt-rerun, concurrency-lock, live-log-record, handoff-template), evidence per item in docs/runtime-coverage.json, below 90% rejects runtime-coverage-below-90 by name.

### REQ-056 Covering-test selection, survivors rerun-all
`req~req-056~1`
Verification: demonstration
Covering-test selection (coverage contexts are 1-based, mutation line_number 0-based — lookup +1, #185) by exact nodeid in the covering test file (#219: mutmut mutates every shipped python file, all ten coverage-gate targets, not the controller alone; a bare -k name against the clean file would select no tools test and manufacture kills), survivors rerun-all against every build test file; the runner wrapper (tools/mutmut_runner.py) maps every nonzero pytest exit to 1 because mutmut 2.5.1 counts returncode != 1 as survived (pytest 2 collection / 4 usage / 5 no-tests manufactured survivors, #185); long steps tee live pipefail; no /tmp hidden output. Enhanced Python execution (#431, Muhammad 2026-12-27 08:31 EET verbatim "Merge record, close issue 368, switch to enhanced Python, then proof", no proof 24 on the old stack; measured pytest startup+collect 0.91s/mutant and mutmut reparse 0.32s/mutant): the shard launch is tools/mutmut_runner.py --enhanced, keeping mutmut 2.5.1 enumeration/coverage-selection/cache/verdict formula exact (enumeration identity hash-asserted per shard and over the complete shipped universe in test_enhanced_python_mutant_engine_exact, verdict identity executable in-repo: tools/mutmut_runner.py --verdict-identity-gate runs 129 synthetic mutants through mutmut 2.5.1 run_mutation and the enhanced engine, per-mutant statuses exact (120 killed, 9 survived), hash d6ce11ae460e29aae6c254b5ae50e15f19be9d10b366ceb903a6aab155dd0f21 committed in the runner, planted verdict flip reds REJECT enhanced-verdict-identity) and changing only execution - fork-worker (pytest imported once per shard, exactly one forked child per mutant reaped before the next, child pytest.main in-process against the mutated file on disk, stale .pyc never masks a mutant), cheapest-test-first covering-test order by measured cost (baseline durations plus adaptive child-reported durations, unknown last, fail-fast), held AST (parso parse once per file, sites captured in mutmut traversal order, apply/revert on the held tree). Per-mutant timeout mirrors mutmut (baseline*10 bad_timeout, 300s runner cap killed, suspicious past 2x baseline), worker crash is verdicted killed by the same formula (mutmut identity: the legacy wrapper maps a dead pytest process to exit 1; abort would leave the mutant unrecorded for resume to retry forever), named REJECT enhanced-worker-crash with a bounded 4000-byte redacted child-output tail (credential-shaped env values never reach the log; same tail on baseline failure, baseline crash/timeout rejects the shard), child-output temp removed on timeout/crash/success, SIGTERM/SIGINT to the engine escalate SIGTERM then SIGKILL on the child group with reaping (never SIGTERM-only), sweep shard-owned orphans, restore the mutated file and exit 1; the mutant write sits inside the restoration try/finally so a signal mid-write flushes then restores over it; --baseline-s rejects non-finite/non-positive by name before work; the active child stays published until group kill + sweep complete, group termination is proven gone (SIGKILL stage runs even after the leader is reaped, a still-present group rejects REJECT enhanced-worker-group) before any timeout verdict or next mutant relies on isolation; and after every mutant the child's whole process group is killed/reaped and shard-owned orphans left in the shard cwd are swept by name, ownership being the inherited per-engine ENHANCED_SHARD_MARKER (engine re-execs once with it in the initial environment so fork-only detached descendants carry it kernel-visibly in /proc environ), active-worker session/group, or worker descent, never cwd alone, so an unrelated same-cwd process survives while the shard22 left-behind looping spawner (proofs 52023241288/52057864855, marker inherited through the fork worker) is still swept; per-shard memory-guard bound 32 remains the naming backstop; the unreaped-exited-children bound is named for waitpid semantics (REJECT enhanced-unreaped-children); warm bytecode for test/unmutated modules with only the mutated module .pyc invalidated per mutant (#431 rate fix: whole-tree __pycache__ deletion + dont_write_bytecode recompiled huge test files per mutant, 98% of cycle; same-size same-mtime stale-mask control test_enhanced_warm_bytecode_431_exact, verdict-identity hash unchanged); clean-audit and generated runner-handoff-120 install coverage/pytest/mutmut before the first fixture command because coverage_gate runs the enhanced test importing them.

### REQ-057 Live-progress comment before launch or reject
`req~req-057~1`
Verification: demonstration
Live-progress comment before baselines/launch or reject, carrying per-shard restored-vs-fresh and per-core/RAM util (util failure rejects mutmut-util-unavailable, never a silent unavailable line); PATCH 60s bounded tail 2000B CR split in comment and watch-loop echo; shipping and checkpointing decoupled (#361): an independent shipper process owns Grafana ship + live PATCH on a fixed 60s cadence (SHIP_INTERVAL_S) from live-comment creation through baselines and mutants, checkpoint_all runs async in its own process and never blocks a ship/PATCH cycle (ship-before-checkpoint in one synchronous loop is not a root fix), every blocking call timeout-bounded (ship 45s, PATCH 30s, checkpoint probe/backup/push 30/60/60s, total Grafana push deadline 40s) with failed ship/PATCH/checkpoint-shard queued for retry next cycle, heartbeat progress every cycle even with zero mutant lines so silence is detectable, cadence contract under checkpoint load and slow control (ship and PATCH concurrent within a cycle, cycle bounded by max timeout not their sum, checkpoint deprioritised renice +10, overrun cycle next ship immediate), named heartbeat silence verdict heartbeat-gap past two cadences and HEARTBEAT-VERDICT hb_max_gap_s at prove (clean-audit heartbeat-gap equivalent), and a surface gap over 300s rejects mutmut-grafana-surface-gap / mutmut-grafana-heartbeat-gap by name in-run and live-log-record-surface-gap in the record gate; 5 PATCH failures reject after final checkpoint; checkpoint sqlite snapshot+meta hash over mutated code, tests, template and both mutmut workflows, pushed by elapsed checkpoint_interval_s (default 300, sub-60s intervals honoured, never rounded up to the patch cycle) inside run; restore only exact hash with full meta schema validated (missing/invalid meta rejects checkpoint-resume-meta-invalid, mismatch/missing/corrupt reject fresh); 3 checkpoint failures reject; final checkpoint retried 3x with its own rc honoured (#265: a lost final cache rejects checkpoint-lost final, never sleep's rc); short timeout proof save/restore. Named silence verdict (#363): every ship cycle emits one heartbeat verdict per group even with zero new mutant lines, shipped on the Grafana surface stream, printed to the run record and reflected in the live comment via heartbeat.status; silence past two 60s cadences (bound 120s, measured from the last committed ship, so a blocked watch loop or failed push grows the age) produces verdict=mutmut-heartbeat-stale with group, age_s and the exact blind_from/blind_to interval on the next ship, never smoothed over; healthy cadence verdict=ok, first cycle verdict=mutmut-heartbeat-start; made-to-fail control test_mutmut_named_silence_verdict (stubbed 571s blocked cycle yields the stale verdict by name, healthy yields none, failed push commits no heartbeat state). Diagnostic heartbeat (#409, Muhammad 2026-12-26): every ship cycle also emits one bounded key=value diag line on the surface stream beside the verdict, reflected via heartbeat-diag.status in the live progress comment, watch heartbeat and terminal comment (named unavailable:diag-status-missing before the first ship), carrying per-shard done/total killed survived suspicious timeout skipped untested with last-progress age, rate/min, ETA, worker alive+pid+age and state (stalled past the named bound and dead-worker named in the diag verdict, never masked by verdict=ok; launched marker distinguishes not-started from dead, rc is terminal), cpu0..cpuN percent, RAM used/total percent, swap, load1/5/15, our mutmut parent+shard worker count/CPU-percent sum/RSS sum/R/S/D/Z states, top-3 other processes by CPU excluding ours, shipper backlog bytes/lines, last push ms and consecutive push failure count, checkpoint state with last checkpoint age/duration (checkpoint.timing written by checkpoint_all), disk free, tmp/cache size and job elapsed; sampling is deadline-bounded inside every sampler (MUTMUT_DIAG_BUDGET_MS, default 4000: cache busy-timeout is the remaining budget and the query aborts at the deadline, proc scan checks per entry and aborts whole-sample by name, system reads check between sections, backlog checks per shard, tmp walk checks per directory and per file so empty directories cannot walk unbounded), a launched marker inside the launch grace (MUTMUT_DIAG_LAUNCH_GRACE_S, default 90) is starting rather than a false dead-worker while a malformed marker earns no grace, the worker-liveness probe matches the actual enhanced-engine parent/worker argv (#431: python token, mutmut_runner.py script token, --enhanced next; forked worker inherits it) and never the bash wrapper, runner, pytest children or a foreign old-stack mutmut run without that marker, so a live advancing shard is never named dead-worker and a shard left with only wrapper/runner/pytest/foreign-run still is (smoke 51991224147 false shard-dead-worker:0,1 root cause, control test_diag_worker_liveness_409_exact with live-shaped argv and foreign-run false-alive controls), ETA is untested/rate exact with non-owned pre-marked skipped after enumeration (#477, diag un= owned-unmeasured only, total = enhanced-done owned; smoke 51991224147 scaling shape superseded, pinned exact in test_diag_owned_denominator_477_exact), and a process spawned since the previous sample contributes its total ticks instead of poisoning our_cpu_pct to unavailable:sampling (101/113 smoke lines; pid-reuse and older-than-prev-sample honesty pinned exact in test_heartbeat_diag_409_exact), every sampler failure is a named unavailable field with a sampler-unavailable verdict, and sampling never blocks or fails the ship; deterministic formatting/aggregation pinned exact by test_heartbeat_diag_409_exact with made-to-fail stalled-shard, dead-worker and sampler-failure controls. External silence watchdog jobs fetch (#373): authenticated helper route only (custom.github github_api.py, no unauthenticated api.github.com poll anywhere in the watchdog), jobs cache written only on HTTP 200 with a validated jobs payload atomically (temp file + rename), any non-200 (403/429/5xx/network) leaves cache bytes byte-identical and raises so the verdict is QUERY_FAILED exit 3 and stale in_progress jobs are never verdict input and never fake silence, Loki selector pinned to the surface stream only; shipped in-repo as tools/mutmut_silence_watchdog.py (coverage target 10) in PR #376 merged to main 359676c, Known gaps line removed in this fold with the pinned open-issue lists updated in the same motion, manual completed transition following merge. Shard-variable isolation (#359): helper variables in progress_body/checkpoint_shard/checkpoint_all are local so no caller shard is clobbered, proven by the executable regression test_mutmut_359_progress_shard_isolation (caller for-shard loop, real-cache checkpoint path, any shard assignment in the extracted functions rejects by name; string-presence alone never closes it), and records 51861157148 (four group job logs and exact step-5 windows named) and 51861234251 (narrowed to API-verifiable values, no backfilled times) substantiated; shipped in PR #371 merged to main 6ea48c99, governance green on main after merge, Known gaps line removed in this fold with the pinned open-issue lists updated in the same motion, manual completed transition following merge. Watchdog jobs-cache tmp isolation (#388): the silence-watchdog jobs cache temp path is unique per process (cache_path + .tmp<pid>) so parallel shard baselines on one runner cannot race os.replace on a shared tmp; proven by test_watchdog_cache_tmp_unique_per_process and live in subset smoke 51912082237 (both baselines exit=0, rows=8092 each). Prove heartbeat query bound (#390): heartbeat_max_gap_s queries Loki with limit=5000 (the max_entries_limit_per_query) and an anchored ^heartbeat line filter, so prove cannot http=400 after shards complete and a 400-minute window cannot truncate at the entry cap; proven by test_heartbeat_gap_query_within_loki_limit and live in smoke 51912082237 (GRAFANA-PROVE surface=5 deep=10, HEARTBEAT-VERDICT hb_max_gap_s=61 heartbeats=138 verdict=pass). Known gaps lines for both removed in this fold with pinned open-issue lists updated in the same motion. Baseline fixture isolation and failure ship (#393): the baseline-suite ship fixture is isolated under a temp base (MUTMUT_GRAFANA_TMP=tmp207, region-scoped guard in PR #400) so it cannot overwrite live heartbeat.status/grafana-heartbeat.state, and the baseline-failure path appends REJECT mutmut-parallel-baseline to the shard deep out and ships a final progress_body/ship_patch cycle after shipper_stop before exit 1; shipped in PR #396 merged to main c0a337fafc2dfbc35b02c5c9896ed1b4128d12d2, proven live in subset smoke 51941974098 on main 1d53ee78144817a7bdcd6828e8386cbf1155f83f (both baselines exit=0, rows=8092 each, GRAFANA-PROVE surface=5 deep=10, HEARTBEAT-VERDICT hb_max_gap_s=61/63 verdict=pass, Grafana surface heartbeat lines own-group only foreign=0, exit10 survivors rc only), record docs/live-log-records/51941974098.md; the baseline-failure REJECT ship path itself is static workflow-text coverage only (test_baseline_fixture_isolation_393), not live-proven, because both smoke baselines passed and no fixture-forced baseline failure has shipped its REJECT to Grafana yet; proof 51921921908 that exposed it is recorded in docs/live-log-records/51921921908.md (foreign group=1 heartbeat lines group0=65 group2=7 group3=53, group 2 baseline REJECT absent from Grafana, run cancelled after shard 26 database-is-locked death). Silence-verdict fixture margin (#394): sleep 7 deterministic margin, margin guard derives bound_s=2 window_s=7 interval_s=1 multiplier=2 from fixture+workflow and simulates integer-second verdict checks over loaded cycle durations/phases (sleep 4 fails that simulation); shipped in PR #397 merged to main 1d53ee78144817a7bdcd6828e8386cbf1155f83f, proven live in the same subset smoke 51941974098 (both shard baselines exit=0 including the silence-verdict fixture). Known gaps lines for #393 and #394 removed in this fold with pinned open-issue lists updated in the same motion; merge of this fold is gated on PR #400 landing first, manual completed transitions follow merge, fresh full proof remains owed under #207/#398 sequencing and is not claimed here.

### REQ-058 Parallel
`req~req-058~1`
Verification: test
Needs: utest
Parallel: sequential tool, shard line ownership mod total, partition proven; namespaced checkpoints per total, legacy 16-shard branches readable via explicit fallback only, empty-cache guard (missing/empty/0-row cache never pushes, checkpoint-empty-cache logged and skip recorded), merge exact accounting schema/conflict/incomplete/skipped classes with skipped-in-every-shard an honest red (REJECT merge-skipped-all, never a green merge), meta validation full schema + expected run id with missing fields never defaulting to expected, survivors paginated by bytes under the comment limit, honest red; per-shard guard (#160): each shard process under `ulimit -v 3145728` (3 GiB address space; per-process bound only — 8 concurrent shards can still exhaust runner memory in aggregate, so this does not guarantee the job cannot OOM) and the test runner under a group-kill wrapper (pytest in its own session, whole process group SIGTERM/SIGKILL on a 300 s cap — `timeout` alone left a pipe-holding grandchild and mutmut waiting for EOF, shard11 run 51618541026), stated in the live-progress comment, so one allocating mutant is bounded inside its shard process and a hanging mutant is detected in 300 s. Baseline visibility (#354, decoupled #361): the independent shipper process runs Grafana ship and live-comment PATCH immediately after live-comment creation and every 60 s during the sequential per-shard baselines and the mutant phase, checkpointing async so it cannot block either, baseline output teed into the shipped per-shard out file, so live lines land within 60 s of shard step start and no designed blind window remains (run 51855107476: 15-19 m stale); a ship/PATCH failure during baselines rejects by name and stops the baseline. Coverage prune (#354): after each shard baseline passes, non-existent filepaths (temp-dir copies of shipped modules measured by --cov and deleted with their temp dirs) are pruned from that shard .coverage before mutmut launch, live paths and contexts intact, pruned count logged, prune failure rejects mutmut-coverage-prune; mutmut check_coverage_data_filepaths otherwise rejects every shard.

### REQ-059 Survivors named/classified
`req~req-059~1`
Verification: demonstration
Survivors named/classified; cosmetic documented, real weakness test-improvement queue; equivalent proven documented.

### REQ-060 Reusable parallel template one file
`req~req-060~1`
Verification: test
Needs: utest
Reusable parallel template one file: total_shards, runners, parallel_per_runner, shard_subset, resume, checkpoint interval; dispatch overrides; planner rejects invalid/capacity by name; contiguous blocks 4x8 default, 1x6/subset same file; resume=false fresh proof, restored never masquerades; live comment+util before launch or reject.

### REQ-061 Requirements traceability foundation
`req~req-061~1`
Verification: test
Needs: utest
Requirements traceability foundation: stable REQ IDs in PLAN.md, build tests tagged [utest->req~req-nnn~1], deterministic mature traceability tool (OpenFastTrace) runs every build, writes gaps, gate fails on uncovered/drop, duplicate test function names within or across test files reject by name (governance-duplicate-test, #330); models propose only, deterministic tool judges.

### REQ-062 Parallel mutmut Grafana auto-link deep+surface
`req~req-062~1`
Verification: test
Needs: utest
Parallel mutmut template auto-links Grafana for all deep+surface live logs (#163): folder/dashboard ensured before launch with a marker pushed and read back for every runner surface (not runner-0 only), panel per runner surface+deep, realtime Loki streams labelled job/run/group/shard/source shipped every cycle with a bounded deep delta per shard per ship (MUTMUT_GRAFANA_DEEP_BUDGET_BYTES, default 262144; the shipped prefix commits exactly and the remainder ships next cycle, no loss and no re-send of the committed prefix), packed multi-stream requests bounded at 1000 values and 524288 bytes with the 4000-char line cap retained, surface chunk first and whole, remaining chunks under bounded concurrency (MUTMUT_GRAFANA_PUSH_CONCURRENCY, default 4) inside the same total push deadline and named reject (#374; tail/surface state commits only after the push succeeds, so a failed ship re-sends instead of losing lines, and the rewritten progress file ships by content hash), final prove reads back surface plus every shard's deep stream by name, every ship carries a heartbeat surface line even with zero new mutant lines (#361), total push deadline-bounded with retry queue, surface gap over 300s rejects by name, ship failure checkpoints and kills the shard process groups; network/HTTP/credential failures reject by name, never a traceback, backlog_bytes reported per ship, entry timestamps increasing across streams in ship order so concurrent arrival cannot reorder lines in Loki, one credential guard call over the joined lines (per-line guard rescanned the environment at ~0.5ms/line), and every ship carries the #363 heartbeat verdict line on the surface stream even when deep and progress are unchanged, so a silent surface is a judged gap, not a quiet phase.

### REQ-063 Realtime full runner control while running (next phase)
`req~req-063~1`
Verification: test
Needs: utest
Realtime full runner control while running (Muhammad, 2026-12-29, #489): while a runner is running, Moos can full-control it realtime — send commands chosen after launch (not only predeclared dispatch inputs), inspect processes/files/network, kill/restart processes, interactive shell or equivalent (SSH/tunnel/agent channel or equivalent, free route, no paid dependency). Command output is visible realtime in the same Grafana stream as heartbeats/logs; no blind period between launch and control availability, and control-channel silence or death is named by verdict, never masked. Authenticated: only Moos's credential opens control, unauthenticated attempt rejected by name, secrets never in logs or Grafana. This is the next phase after setup-log-agent Path 1 acceptance (terminal 2026-12-29); it does not reopen step acceptance. The two-monitor-max rule applies: the control channel is not a third monitor layer and the monitor count does not grow. Acceptance is a live demonstration on a real runner: a command chosen after launch executes with output in Grafana realtime, process kill/restart shown, unauthenticated attempt rejected, made-to-fail controls red by name before green. Implemented and live-proven 2026-12-29 (run 52613578028 success, main a93e8efd): TPKG-LIVE-09 COMPLETE, packages 107/116, #489 closed after record merge; fold record verified against live run and Grafana readback, no monitor layer added, control channel remains the controlled process itself under two-monitor-max.

### REQ-064 Template-auto-created realtime runner control (Muhammad, 2026-12-30)
`req~req-064~1`
Verification: test
Needs: utest
Template-auto-created realtime runner control (Muhammad, 2026-12-30, step 1+2 only in this motion: this requirement, functionalities package and TDD issues #495-#501; implementation follows test-first per issue, no implementation code in the docs motion beyond pin tests): the template file `attempt.config.json` declares the control channel — enabled, route, auth (credential reference by name only, never a value), heartbeat bound and latency bound — and the controller auto-creates per attempt the tunnel, the control agent and a fresh per-attempt credential, and tears all three down at attempt end (normal, failure and kill paths, credential revoked), with no manual per-runner setup: a filled template copy plus repo link is sufficient, same handoff rule as the template itself. Primary route is a free pinggy tunnel (pinggy primary via free.pinggy.io, URL shapes *.free.pinggy.net and *.run.pinggy-free.link parsed plus old *.pinggy.link, client sends X-Pinggy-No-Screen past the screening page; localhost.run/serveo/localtunnel next, cloudflared quick-tunnel last named fallback, all-fail rejects with reasons named; loca.lt WebSocket upgrade never reaches the runner, live run 52748285120 8/8 timeouts, #521; VM egress stalls TLS to trycloudflare.com, live runs 52688328222/52691206701, #509; client TLS offers ALPN http/1.1 and the server tolerates idle pre-opened pooled tunnel sockets, live run 52732942975 loca.lt 502 root-caused #519) carrying a WebSocket control channel, sub-second command latency (median and max measured, template bound enforced by verdict); the REQ-063 signed-comment channel is fallback only, engaged automatically and named by verdict when the tunnel route fails, its latency stated honestly (stress run 52651520596 median 7.9s max 22.2s, not sub-second). Heartbeat is independent of command execution (gap <=15s during a 60s command; stress max gap was 24.4s blocked by serial exec, #493/#498). Fallback polling is paginated/since-based past 100 comments and every emitted line carries the run id (#493/#499). Only Moos's per-attempt credential opens control; unauthenticated, wrong-credential and replayed attempts are rejected by name; secrets never in logs or Grafana. Monitors stay two-monitor-max: the control channel is not a third monitor layer; silence, latency, route/fallback and teardown-leak verdicts are named in the same Grafana stream, silence never masked as ok. Tests are build and runtime, made-to-fail controls red by name before green, per component: template config validation (#495), controller auto-create/teardown (#496), tunnel WebSocket transport+auth (#497), heartbeat independence (#498), pagination+run-id fallback fixes (#499), monitors/verdicts (#500), live heavy proof (#501), tunnel client ALPN + idle pooled sockets (#519, test_req064_tunnel_client_alpn_idle_pool), tunnel provider pinggy primary (#521, test_req064_tunnel_provider_pinggy_primary). Component implementation #495 (template control config validation, clean+shell parity), #497 (tunnel transport build-time: pinggy primary (#521), localhost.run/serveo/localtunnel next, cloudflared 2026.12.2 pinned+sha256 last fallback in runner-control.yml, stdlib RFC6455 text frames, HMAC handshake, single connection, ping 20s, tunnel URL published to the Grafana runner-control stream, tunnel-unavailable/tunnel-died fall back to signed-comment by verdict; VM proxy WSS feasibility probe 2026-12-30 CONNECT+TLS+101+echo recorded separately from the mocked loopback protocol tests, live tunnel proof is #501), #498 (heartbeat own thread independent of exec, run id + poll latency on beats, coupled-gap verdict by name) and #499 (fallback pagination past 100 comments, run id on every emitted line, fallback latency stated not-sub-second) landed test-first with made-to-fail fixtures; #496 (controller auto-create/teardown: derived per-attempt credential, agent+tunnel auto-created from declaration, endpoint published before workload, teardown revokes) and #500 (silence/latency/route/teardown verdicts in same Grafana stream, two-monitor-max) implemented test-first; #501 closed completed on run 52759862842 evidence. Acceptance is the live heavy proof: template-only launch on a real runner, auto-created tunnel+agent+credential, commands chosen after launch under heavy load at sub-second latency with command output read back exact from the same Grafana stream (output matching the runner log, no output claimed from the transport alone), unauthenticated and wrong-credential rejected, tunnel death falls back by verdict, teardown verified; TPKG-LIVE-10 COMPLETE on live proof run 52759862842 (runner-handoff-120 duration_s=900 success head acb87208, pinggy primary, latency median 121ms max 238ms, fallback+teardown verified, Grafana 280 lines exec/done 24/24; heartbeat elapsed q10, Loki arrival max gap 53.1s ingestion lag stated honest) and packages read 108/117.

### REQ-065 Log agent answers random challenges via the control channel; audit-branch answer path deprecated
`req~req-065~1`
Verification: test
Needs: utest
The owner's log agent answers every random last-5 challenge directly over the REQ-064 control channel (Muhammad go-ahead 2026-12-30; before measurements: audit challenge median 15s p95/max 33s n=12, pinggy ack 1054.7ms done 3970.7ms with synchronous Loki push dominating, signed-comment 7.92s, Grafana lag median 2.62s): pinggy-primary tunnel WebSocket frames with role-tagged connections (owner answers, controller commands, each role forbidden the other's frames by name), signed-comment fallback engaged automatically and named by verdict when the tunnel route fails (fallback latency stated honestly, not sub-second), chunked answers under the comment limit, cross-route shared seen-set (first valid answer wins; duplicate/stranger/late named, never counted). Signed-comment polling is ETag-conditional on the resume page (#526 flip-gate root fix 2027-01-01: four parallel pinned attempts polling comments every 1 s exhausted the shared per-repo GITHUB_TOKEN primary quota, fallback runs 53076549302/53076563442 answered cycle 1 exact then cycle 2 owner-absent with prove github-api-403; an unchanged resume page now answers 304 at no primary-quota cost and returns the cached batch exact, a changed page refetches and pagination advances exact, pinned by test_req065_challenge_comment_fallback). The challenge frame carries run/nonce/cycle/challenge_ts/sources only, never expected lines or their hash (challenge-expected-leak); the owner verifies the nonce planted in the source stream (bogus-nonce refusal) and answers from its own owner-token Grafana read, exact last 5 per source, signed with the per-attempt challenge credential (CHALLENGE_CHANNEL_SECRET, purpose-separated HMAC, separate from command auth; the owner never holds the command credential). Channel readiness (tunnel auth-ok + challenge-ready, fallback poll alive) is proven in setup before the countdown clock starts, and a signed owner READY posted before the runner channel starts still proves readiness (initial comment snapshot READY frames are processed; snapshot answers/refusals stay historical, #528); REQ-032 schedule, 180s window, warn-retry-stop and whole-second response time (plus response_ms and route= on the verdict) are unchanged. Every challenge/answer/verdict is mirrored to Grafana with run id and route (ANSWER mirror on the audit stream by the runner; prove answers-count/answer-mirror-missing/challenge-route-unrecorded); Grafana emit is async so ack/answer never wait on Loki push. The clean-owner per-challenge dispatch + audit-stream answer transport was deprecated from this requirement's landing and deleted only after proof (#530, flip gate below): complete replacement including forced tunnel-death-mid-challenge fallback exact inside the same window, no-loss mirror accounting, controls exact reason sets, pinned-head live heavy proof. Monitors stay two-monitor-max: challenge verdicts ride the existing watch + runner-control streams, no third layer. Packages TPKG-CHAL-11..16 + TPKG-LIVE-11 (issues #524-#530), denominator 117 -> 124; tests build + runtime, made-to-fail controls red by name before green, per component. Dispatch fixture state is env-isolated: CHALLENGE_FIXTURE reaches only the audit step and the prove job, never the audit job env or the fixtures step (pinned CHALLENGE_FIXTURE=none there, the ATTEMPT_CONFIG_JSON='' default-config precedent; run 52912351062 leaked it into fixtures prove() tests, verdict FAIL reasons=challenge-fixture-route, fixed test-first in test_req065_challenge_runner_integration, #528). Historical foreign READY comments in the channel initial snapshot are skipped silently (only an own signed READY proves readiness; per-line verdicts queued on the tee delayed the planted nonce ~36 s in heavy900 run 52915430641), and do_challenge bounded-waits (min(120, window_s-30) seconds, inside the 180 s answer window) until the exact planted nonce is queryable in the primary source stream before channel.ask, never queryable rejecting `challenge-plant-not-queryable` by name (same run: owner refused bogus-nonce twice into the tee backlog). Wave rerun 2026-12-31 on main 7d859871f65c86dfdebf2057427adfd1d11c224d (PR #539 fixes): anomaly 52967721671 CONTROL-CHECK PASS extra=none; tunnel-unavailable fixture 52967743070 success PROOF PASS 2/2/2 signed-comment exact; heavy900 alone 52969823643 success PROOF PASS 3/3/3 route=tunnel; tunnel-death fixture 52974074907 terminal recorded in its live-log record. Flip gate 2027-01-01: pinned-head >=10 tunnel challenges exact at head 4d90124b8b6c72e5c22d1bc95f5aafdc82b7ff64 (runs 53087526467/53087549387/53087562919/53087576338, 12 tunnel-exact over pinggy after sish Permission denied (publickey), ANSWER mirrors 3 each, teardown answers=3 challenged=3 each, PROOF PASS reasons=none identical=true uncovered=0); tunnel-death exact run 53089948728 and fallback-only exact run 53091470703 at head 37bdb1f827fccef121728001dc2d31451bdfe6bc (2/2 signed-comment exact, mirrors 2, teardown 2/2, PROOF PASS; fallback run 53089962274 cycles exact but PROOF FAIL watch-anomaly heartbeat-gap, rerun exact, recorded not hidden); deliberate unauthenticated/wrong-credential/wrong-run/stranger/replay live set rejected by named verdicts in run 53092938438 (challenge-answer-unauthenticated x2, challenge-wrong-run, challenge-answer-stranger, challenge-answer-duplicate; 3 tunnel-exact, mirrors 3, teardown 3/3, PROOF PASS). Only after that proof the clean-owner answer dispatch is deleted (#530): owner mode=answer rejects unknown-mode allowed=watch, legacy-dispatch route rejects, owner()/challenge_route_verdict/challenge-route-deprecated removed, clean-owner workflow watch-only. Deletion merged PR #544 main 6f68d860742adb73385e30b0e0c8b659b74a8de0; re-proof at deletion head runs 53103922952 (tunnel 600s), 53103936438 (tunnel-death), 53103948384 (fallback-only, cycles exact, PROOF FAIL watch-anomaly heartbeat-gap recorded) + 53105666435 (fallback-only rerun) exact in their live-log records; packages flip 109/125 -> 116/125 = 92.8%, TPKG-CHAL-11..16 + TPKG-LIVE-11 COMPLETE, Known gaps #524-#530 folded out in this motion, manual completed close after merge.

### REQ-066 Fixed own-relay tunnel host *.t.moos.sherbeeny.com (Muhammad, 2026-12-30)
`req~req-066~1`
Verification: test
Needs: utest
Fixed tunnel host (Muhammad go-ahead 2026-12-30, issue #533): the template declares `control.host_pattern="*.t.moos.sherbeeny.com"` pinned exact in attempt.config.json, the handoff config and the clean DEFAULT_CONFIG; any other value rejects by name `config-control-host-pattern` in both validators (clean/log_agent.py and tools/validate-config.sh, identical verdicts), a missing field rejects `config-missing-field control.host_pattern`, and the normalized clean config always carries the pattern. The controller auto-creates per attempt the sish tunnel on Moos's own relay (t.moos.sherbeeny.com, ssh -p 2222 -R <label>:80:localhost:<port>) with a deterministic DNS-safe per-attempt label from attempt+run (unique per run, parallel attempts never collide), publishing https://<label>.t.moos.sherbeeny.com; sish is primary, pinggy is the next provider, and the REQ-063 signed-comment channel is the last fallback engaged automatically and named by verdict when both tunnels fail (all-fail rejects tunnel-unavailable-providers with reasons in chain order, never a fake endpoint, fallback latency stated honestly not sub-second). The owner TUNNEL_URL allowlist admits exactly one DNS label under *.t.moos.sherbeeny.com and rejects the bare relay host, multi-label hosts, suffix spoofs and leading-hyphen labels by the existing challenge-tunnel-url-invalid verdict, existing provider shapes unchanged. This coordinates with REQ-065 Phase C (#524-#530): the challenge channel rides this tunnel, no duplicate package; REQ-064/065 provider-order wording (pinggy primary) is superseded by this requirement from its landing, their live proofs stand as historical evidence on the pinggy route. Package TPKG-CTRL-10 COMPLETE, denominator 124 -> 125, packages 108/125 -> 109/125 on the live proof 2026-12-30/31 on main 86b9e9320b1375bd0218317fd3064d07b46344bf: sish v4.2.1 systemd relay on OCI gdelt-m01 (81.208.161.139, deviation from gdelt-m04 whose shell stayed blocked; deSEC t + *.t A records to gdelt-m01, NSG tcp/2222 scoped, wildcard Let's Encrypt cert SAN *.t.moos.sherbeeny.com + t.moos.sherbeeny.com expires 2027-03-30, key-auth only, unauthenticated ssh Permission denied (publickey)); forced-start fallback run 52863422510 success (sish connection refused named tunnel-sish-unavailable, pinggy tunnel-url, ready route=tunnel-primary, heartbeats every 10s latency_ms 615-701, end commands=0 duration_s=300, Grafana 34 lines); fixed-host run 52865350985 success duration_s=420: template-auto-created tunnel-url https://sherbo-gsi-attempt-control-52865350985-1.t.moos.sherbeeny.com, ready route=tunnel-primary latency=sub-second, 5 post-launch WSS commands rc=0 latency_ms 471.3/458.3/525.2/528.9/422.7, unauthenticated WSS rejected tunnel-unauthenticated, heartbeats elapsed_s 0..420 every 10s, mid-run sish stop 2026-12-30T23:53:35Z named tunnel-died rc=255 fallback=signed-comment, signed-comment command rc=0 after the kill, sish restarted active listening 80/443/2222, label HTTPS 404 after teardown, end commands=11 duration_s=420, Grafana 93 lines exact; build-time made-to-fail tests red by name before code (test_req066_fixed_tunnel_host_pattern, test_req066_sish_auth_identity, test_req066_live_proof_record), partial merges carried no closing keywords, #533 closed completed manually with acceptance evidence after this record merges. Relay renewal owed before 2027-03-30 (repeat CSR + DNS-01 flow, key stays on gdelt-m01); move-back to gdelt-m04 only once its shell route is restored.

### REQ-067 Multi-route emulation layer, NO ROM (Muhammad, 2027-01-01)
`req~req-067~1`
Verification: test
Needs: utest
Multi-route emulation layer, NO ROM this phase (Muhammad go-ahead 2027-01-01 run/test/dispatch repo code; research + panel + repo audit 2027-01-01): the template `attempt.config.json` declares an `emulation` object with route enum exactly `simulator|redroid|android-emulator-kvm|qemu-tcg|blood-spike`, host_arch, guest_arch, probe_required, resources, boot bounds, control, logs, image, snapshot, input and screenshot (per-route variables image/arch/RAM/CPU/snapshot/display/input/screenshot/logs/control, all-routes #555/#556, benchmarks n=3 2027-01-01: blood boot 0.002s/RAM 16MiB, simulator in-test 1.55s, emulator-kvm cold 43.1s warm 16.0s/RAM 3160MiB, redroid boot 17.4s/RAM 788MiB, qemu-tcg arm shell 0.89s snapshot 0.25s/RAM 209MiB); template default `android-emulator-kvm` on x86_64 for full-system speed (x86_64 GitHub runners expose /dev/kvm, arm64 runners do not), `redroid` arm64 probe-gated (binder_linux + binderfs + privileged container probe verdict by name before any claim, probe_required=true pinned only there), `qemu-tcg` arm64 GSI-future fallback only when the target is arm64-specific (same-arch TCG still translates, never claimed native; LineageOS GSI image is a future phase, no ROM in this one), `simulator` app/UI without a phone VM, `blood-spike` x86_64 spike-only (Blood is a language; bloodsim alpha, no arm64 CI, false-pass report: spike/watch only, never default, arm64 rejects `config-emulation-route-arch`, bare `blood`/`bloodsim` reject `config-emulation-route`). Per-route variable combos exact: simulator robolectric-android-all/jar snapshot none input semantic screenshot semantic-tree ram_mb<=2048; android-emulator-kvm google-atd-api35/system-image snapshot quick-boot|none input grpc|adb screenshot grpc|adb-screencap ram_mb<=4096; redroid redroid-android13/container-image snapshot none input adb|scrcpy screenshot adb-screencap|scrcpy ram_mb<=2048; qemu-tcg minimal-linux/raw|qcow2 snapshot savevm|none input serial|adb screenshot none|screendump ram_mb<=4096; blood-spike bloodsim-apk/apk snapshot cow|none input mcp|adb-wire screenshot semantic ram_mb<=512; image version pinned never `latest`, snapshot mode none iff name none, invalid combos reject `config-emulation-image`/`-snapshot`/`-input`/`-screenshot`/`-resources` in both validators. Declaration landing (TPKG-EMU-01, issue #546): emulation object in the template, the handoff config and the clean DEFAULT_CONFIG, `enabled=false` creates nothing, both validators (clean/log_agent.py and tools/validate-config.sh) reject every bad shape by the same `config-emulation-*` name on a shared corpus (shape, unknown-key, enabled, route, route-arch pairing exact per route, probe-required, resources, boot-bounds, control-route, control-auth, logs-source), missing sub-fields join `config-missing-field` (no default-fill), auth is the per-attempt credential name EMULATION_GUEST_SECRET only, mechanically separate from command and challenge credentials, enabled=true only for simulator (#547), qemu-tcg (#550), android-emulator-kvm (#548 ATD headless swiftshader cold boot + quick-boot snapshot warm relaunch, adb input/screenshot) redroid (#549 arm64 binder/binderfs/privileged probe by name, container guest, adb input/screenshot) and blood-spike (#555 pinned bloodsim v0.7.0-beta.2 sha256-verified, x86_64 spike-only never default/arm64, MCP input semantic screenshot, real Gradle XML+Compose APKs unique-string UI tap/type state verified, empty/broken/wrong false-pass set rejects by name, Grafana emulator readback exact) launchers, both with HMAC control channel (unauthenticated/wrong/replay rejected by name, post-boot tap/type/key/screenshot/shell/quit acked), guest logcat/kernel + host logs to Grafana read back exact, admission RAM/PSS-first and teardown leak verdicts by name, packages flipped COMPLETE on live emulation-routes proof run 53175784627 success head 6ccb8d3 (tree identical to merged main f2eda2ca, PR #559) and manual completed close of #548/#549 after acceptance, other routes reject `config-emulation-enabled`, never silently ignored, `emulation_declaration()` normalizes. Route packages TPKG-EMU-02..10 (issues #547-#553, #555 blood-spike, #556 all-routes variables): simulator app/UI, android-emulator-kvm install/boot/snapshot, redroid probe, qemu-tcg fallback, Grafana logs + guest control/screen over the REQ-064/066 channel (adb localhost-only, enabled route auto-adds emulator/guest-kernel/guest-logcat plantable=false so panels/owner selector/challenge last-5 include the guest, guest liveness separate from stream heartbeat, root shell + post-boot input + kill/restart, unauthenticated/wrong-credential/replay rejected by distinct names, screen frame metadata in Grafana and frame bytes over the control channel with latency bound verdict, per-attempt guest credential destroyed at teardown; COMPLETE: live run 53281581031 success both routes on e4129942: kvm EMU-VERDICT verdict=pass control_acks=11 screenshot_bytes=6358, redroid verdict=pass control_acks=11 screenshot_bytes=653772, phase=grafana readback=exact both, LAST5 emulator=5 guest-kernel=1 identity guest-logcat=5 run-identity exact both, SCREEN-FRAME-GRAFANA verdict=pass both, unauthenticated/wrong-credential/replay by name, root-shell/kill-guest/restart-guest acks, guest-liveness alive stream_heartbeat=separate, credential destroyed=true), verdicts/admission/teardown under two-monitor-max (the emulation controller is the controlled process, not a third monitor; guest liveness separate from stream heartbeat; silence/death named never masked), and the live heavy proof (template-only launch, stability = responsive UI no ANR over the declared window, boot alone never claims it, negative set by name, Grafana readback exact, fresh-agent handoff). Packages denominator 125 -> 133 -> 135, 116/135 COMPLETE = 85.9% at all-routes declaration landing; TPKG-EMU-02 simulator COMPLETE live run 53153117411 success (Robolectric SDK35 first-frame ui_nodes=12 acks tree,click,type,tree,verdict Grafana readback exact lines=28) and TPKG-EMU-05 qemu-tcg COMPLETE live run 53153117455 success (arm64 virt MTTCG boot_ready_s=1.55 stability probes=13 anr_count=0 window_s=60 screendump bytes=921615 savevm/loadvm ack Grafana readback exact lines=261), both on head 57d4478, packages 118/135 COMPLETE = 87.4%; TPKG-EMU-03 android-emulator-kvm + TPKG-EMU-04 redroid COMPLETE live emulation-routes run 53175784627 success head 6ccb8d3 (kvm+redroid jobs boot/input/screenshot, Grafana emulator/guest-kernel/guest-logcat readback exact, post-boot HMAC control tap/type/key/screenshot/shell/quit acked, unauthenticated rejected), merged PR #559 main f2eda2ca tree identical to proof head, issues #548/#549 closed completed with acceptance evidence, packages 120/135 COMPLETE = 88.9%, remaining 6 EMU packages INCOMPLETE with their issues until their full proof; partial merges carry no closing keywords, manual completed close after acceptance. TPKG-EMU-01/10 COMPLETE 2027-01-02 (#546/#556): declaration + all-routes variables + both-validators parity already on main, enabled routes launched from the declaration (simulator run 53153117411, qemu-tcg run 53153117455, android-emulator-kvm + redroid run 53175784627, all success, re-verified live), systematic 140-case per-route parity probe zero divergences; EMU 7/10 after TPKG-EMU-09, remaining EMU INCOMPLETE #551, #552, #553 with their issues. No new runtime_tests entries and no new dispatch controls in this requirement (REQ-064/065 precedent): negatives are made-to-fail fixtures plus the live negative set. Live heavy proof machinery (#553 TPKG-EMU-08): `emulation_stability` probes responsive/no-ANR over the declared stability_window_s (boot_completed still 1, UI tap acked, logcat readable ANR-free; guest death/logcat stop/unresponsive/ANR named guest-died/logcat-stopped/stability-unresponsive/stability-anr, boot alone never claims stability), verdict line carries stability_window_s/stability_probes/anr_count into the Grafana exact readback, `emulation-negatives` CLI rejects bad-route/bad-arch/probe-failure/guest-kill/logcat-stop/unauthenticated by name (not-rejected if a case stops rejecting), filled template copy attempt.emu08.config.json (default android-emulator-kvm enabled, stability 900s, emulator/guest-kernel/guest-logcat plantable=false) launched template-only by emulation-proof.yml (dispatch no inputs; live guest-kill/logcat-stop short-window negatives in the same run), fresh-agent handoff docs/emulation-handoff.md (repo link + filled config alone); package stays INCOMPLETE until the live heavy proof run + live-log record land, flip after re-proof on final main.

 TPKG-EMU-07 COMPLETE live emulation-verdicts run 53264723148 success head 0475aa60: two-monitor-max monitors=stream-heartbeat,guest-liveness controlled=emulation-controller, admission ram_mb=2048 pss_mb=1059 normal verdict=pass teardown reason=normal overlay=discarded credential=destroyed tunnel=closed leaks=none, forced guest kill death named emulator-died,guest-died,logcat-died,screen-died teardown reason=failure leaks=none pss_mb=1037, Grafana readback exact verdict+teardown lines both runs, packages 126/136 COMPLETE = 92.6%, issue #552 manual completed close after acceptance.

### REQ-068 Lane-silence watchdog that cannot false-green (Muhammad, 2027-01-02)
`req~req-068~1`
Verification: test
Needs: utest
Lane silence (Muhammad 2027-01-02, issue #565): the 2027-01-01 emulation-routes coordinator was silent 45m (14:56-15:41 EET) despite the lane-silence watchdog, which polled every 60s and stayed silent. Root causes, verified from hook logs: (1) arming was manual opt-in per lane with no pre-spawn expectation, so an unarmed or never-checkpointing lane was invisible and "no armed lanes" read as healthy; (2) activity was shared checkpoint file mtime, so child lanes updating the checkpoint masked a silent coordinator, while narrow armed paths false-positived 35+ times; (3) alert dedup key lane:newest alerted once, then silence was "already alerted" forever with no re-escalation. Fix, canonical tools/lane-silence-watchdog.sh: parent registers expectation BEFORE spawn (expect), lane arms its OWN heartbeat file and touches it at least every 5m, activity is that heartbeat only (shared checkpoint mtime never counts), an expected lane with no heartbeat past 5m alerts UNARMED by name, a stale heartbeat past 5m alerts by name, and alerts re-fire every 5m bucket until fresh or disarmed, never alert-once. Made-to-fail controls test_req068_lane_silence_watchdog_exact: fresh shared checkpoint + aged own heartbeat alerts (masking), next bucket re-alerts, never-armed expected alerts UNARMED, fresh heartbeat silent. Live proof 2027-01-02: hook dry-run wake silent=6m on aged own heartbeat, silent after disarm. Real dispatched-lane proof 2027-01-02: parent expect-before-spawn 2027-01-02T06:50:16Z for 7 lanes (emu01-10, emu06, emu07, emu08, emu09, lane565, mutmut-weekly), each armed its OWN heartbeat 06:50:32-33Z (delay 16-17s), heartbeats fresh and check silent 06:51:08Z; isolated made-to-fail same run: fresh silent, aged own heartbeat 6m alerts by name despite fresh shared checkpoint, same-bucket dedup, next-bucket re-alert silent=11m, heartbeat refresh silent, expected-unarmed aged 6m alerts UNARMED by name, unarmed fresh silent, disarm clean silent past 1h. Package TPKG-LIVE-12 COMPLETE, denominator 135 -> 136, packages 121/136 = 89.0%; manual completed transition for #565 follows merge, never a closing keyword.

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
claimed reusable. Handoff proof landed 2026-12-24 (#120): a fresh
subagent, given only the template file + repo link (Muhammad
explicit approval; Ins no role), filled
`attempt.handoff-120.config.json` (attempt `handoff-120-reproof`,
source `github-runner`), generated `runner-handoff-120.yml` via
`new-runner`, admitted sources via `owner-selector` read back exact,
and dispatched `control=none duration_s=900` run 51609092337 on
main `ea769db`: Grafana folder `cg8910nbgeolcc` created by the run
(`created=true`, permissions exact), dashboard `handoff-120-reproof`
with panels `github-runner` + `log agent audit`, streams read back
live per source, PROVE PASS. The first handoff run 51605371987
failed at folder create and exposed two new-attempt defects —
post-create folder-list lag and creator-admin `canAdmin=true` —
fixed TDD in #158 before the re-proof; the earlier #102 launch
(run 51519586607) was by Moos directly after a subagent refusal and
is not the handoff proof.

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
  a unique workflow name, an attempt concurrency lock pinned to the
  runner's attempt (#131: same-attempt runners queue, never cancel or
  overwrite each other's folder/dashboard/owner), the run identity
  carrying `github.run_attempt` inherited from the audit workflow,
  and the audit workflow's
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
  ensure below. Template fidelity/parity/runtime gating implemented
  (#125/#126/#127): no template field is silently dropped (Grafana
  home pinned and driving push/query/uid, run_id removed, nested
  unknown/credential keys reject), clean and shell validators agree
  on the shared corpus with PLAN pins, and the embedded runtime
  tests are full-set-required and gated by prove on real evidence.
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
  Retiring a source (or ending a multi-source proof, #209) narrows
  back only through the explicit `owner-selector <config> --exact`
  operator mode: plain extra source names are set exact with the
  same verification and read-back, a foreign-shaped (regex/wildcard)
  selector still rejects untouched, and the default mode never
  narrows silently.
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
  this attempt's proof. Run identity (#131) is
  `clean-<github.run_id>-<github.run_attempt>` in the audit job, so a
  re-run (attempt 2, seq reset to 1) can never mix attempt-1 lines
  into attempt-2 proof, challenges or watch; prove/control-check
  inherit that exact run id from the audit job's output, so
  re-running only failed jobs keeps the identity the audit streamed
  under instead of querying an empty new attempt. Same-attempt
  concurrency is locked by group `attempt-<attempt>` (clean-audit
  derives it from the dispatched config, generated runners pin it
  literally), queued with `cancel-in-progress: false`; the folder
  duplicate check and version-checked dashboard save (#134) remain
  the by-name rejects if the lock is ever bypassed; after a folder
  create the folder list is polled bounded (180 s) until the created
  folder lists exact, because the Grafana Cloud folder list lags a
  just-created folder (#120 run 51605371987: create succeeded,
  immediate re-list `count=0` rejected `folder-duplicate`; #279
  2026-12-25 nine parallel distinct-attempt controls: lag exceeded
  the former 30 s bound on 6/9 new folders, runs 51814063619,
  51814068743, 51814073831, 51814079663, 51814084898, 51814109354);
  a second same-title folder rejects at once and a list that never
  shows the created folder rejects `folder-duplicate count=0` at
  the deadline (default bound wait_s=180/poll_s=2 pinned exact,
  both shipped call sites override-free, by
  `test_tpkg_tpkg_graf_14_complete`, #276/#279);
  a folder the folder SA creates itself is creator-admin (#120),
  so the folder step resets its own folder permission to Edit exact
  (SA userId from its `service-account:<id>` uid, Editor=Edit,
  Viewer=View) unconditionally for a created folder — never gated
  on the first `canAdmin` read, which races ACL propagation under
  parallel fresh-folder creation (anomaly run 52912336498: folder
  read exact, dashboard meta `canAdmin=true` seconds later) — and
  bounded-polls folder permission state and dashboard meta
  permissions exact on the same 180 s deadline before proceeding,
  deadline rejecting `folder-permissions-mismatch` /
  `dashboard-permissions-mismatch` with last values; a failed reset
  or unreadable SA uid rejects by name, and a reused folder already
  at `canAdmin=false` is never touched;
  panel exprs and datasource uid are read back
  exact (titles alone would pass a widened panel). The folder step
  verifies the configured datasource uid exists on the pinned stack
  as a Loki datasource and that its token is the scoped
  `gsi-attempt-folder` service account — wrong uid, wrong identity,
  duplicate folder or missing token reject by name, no fallback.
  Implemented (#134): the folder step also asserts live logs retention
  (`retention_period` limit metric on the pinned stack, 14-day floor,
  exact value reported), folder permission state (`hasAcl=false`,
  `canEdit=true`, `canAdmin=false`) and dashboard permission state
  exact, and saves the dashboard version-checked (`overwrite=false`
  against the read-back version, so a concurrent edit rejects instead
  of being clobbered). Token scopes are read back by name before use
  by the bootstrap audit (`python3 clean/log_agent.py grafana-audit
  <config>`, bootstrap + folder tokens env-only, never runner
  secrets): every access policy (`clean-log-write`, `clean-log-read`,
  `clean-owner-read`, `clean-owner-write`) exact by id/scopes/status/
  realm/selector, folder SA identity, datasource, retention,
  folder/dashboard permissions and alert-rule state (exactly none —
  alerting is the owner watch, not a Grafana alert rule; the
  `grafanacloud-logs` datasource is Grafana-managed, verified never
  provisioned). Effective permission is then probed live per token
  (#214, `grafana-effective` in every clean-audit run and as a
  dispatch-only workflow): write tokens push a nonce line and cannot
  read it, read tokens read it and cannot push, owner-read reads the
  configured source + audit stream and is LBAC-filtered from a
  foreign probe source whose line clean-log-read provably finds;
  any widening or denial rejects grafana-effective-* by name.
  Probe lines carry a distinct `<attempt>-effective-probe` attempt
  label so they never enter proof accounting. Name-only scope proof
  never passes; Loki tokens have no identity endpoint, so the probe
  is the effective-permission evidence.
  Registry + rotation procedure: `docs/grafana-tokens.md` (names/ids/
  scopes only, never values).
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
Only the primary may be plantable (#128): tee streams the primary job
log only, so a plantable secondary could never plant in its own
source; config validation in the clean code and `tools/validate-config.sh`
rejects it by name (`config-source-plantable-secondary`) until
per-source planting/streaming is implemented and proven with a
two-source runtime run. Secondary streams therefore carry direct
heartbeats/challenges/canary/seeds by design, and the challenge asks
the last 5 lines of every source. Two-source live proof landed
(#209): run 51790914503 on main `bda80145`, sources `github-runner`
(plantable) + `ext-log` (direct) in one run, PROOF verdict=PASS
identical=true interleaved=true uncovered=0 total=498 sum=498
challenges 2/2 exact answers=2 secondary_heartbeats=ext-log:59
secondary_stale=none watch_lines=143 watch_anomalies=0 diag=pass;
owner-read selector widened for the proof and narrowed back exact
(`{source=~"github-runner|log agent audit"}`) read back after.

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
  as a multiset (#211: each streamed copy consumes its own page
  copy, so a lost duplicate copy is `diag-mismatch`, never a
  set-membership pass) and the tail (`AUDIT done`) is present — a cut tail is
  `diag-tail-broken`, a mid-stream hole `diag-mismatch`, no pages
  `diag-absent` — and pushes the `DIAG` verdict to the audit stream;
  the proof job fails by that name unless the verdict is PASS. The
  cutoff is the highest seq already streamed when diag starts (#130):
  every seq up to it — including the diag step's predecessors after
  `AUDIT done` — is cross-checked exact, and seq lines issued after
  it (the diag step's own tee heartbeats and verdict line) are the
  named `exempted` class, counted on the verdict (`exempted=`) and
  on the proof (`diag_exempted=`); a PASS verdict without that count
  fails the proof by name (`diag-exemption-unnamed`). Pages/stream
  lag polls bounded until PASS or deadline, so a post-`AUDIT done`
  hole reds `diag-mismatch` instead of passing outside the old
  AUDIT-done cutoff. #184: measured pages tail lag exceeds 240 s
  (plant-off run 51648735661 / heartbeat-stale run 51651544053
  verdicted at that bound with the final
  REJECT / 17 tail lines still missing), so the poll bound is 720 s
  under a 15 m diag step timeout, and the cutoff advances while
  polling to pre-diag non-heartbeat seqs that only appear in later
  queries (a cutoff frozen at a lagging first query exempted the
  final REJECT forever); diag-step tee heartbeats never advance it
  and stay the exempted class. Second #184 defect (plant-off run
  51686742594, expected_seq beyond the pre-diag stream): the advance
  had no pre-diag bound, so diag-era seq lines appearing while
  polling raised the cutoff into lines the pages could never carry
  in time. The advance is now bounded by the seq counter read at
  diag start (the pre-diag high-water; a stale/missing counter falls
  back to the unbounded advance, never a guessed bound), diag prints
  DIAG-POLL progress every 30 s through the tee (exempted class) so
  silent controls (plant-off, heartbeat-stale) still move the job
  log and the pages tail can flush, and the verdict distinguishes
  pages lag from absent tail: pages still advancing at the deadline
  are `diag-pages-lag`/`pages_state=lagging`, a static absent tail
  `diag-tail-broken`/`pages_state=static`, no pages
  `diag-absent`/`pages_state=absent`, PASS `pages_state=complete`. Early-reject
  audits never print `AUDIT done` (heartbeat-stale 51694688332:
  REJECT seq=66, missing=0, pages static 348 lines, tail_ok=false
  for the full 720 s, control-check PASS only via diag-*
  suppression): when the bound is reached and pages carry every
  pre-diag seq line, the tail is present by construction and diag
  PASSes; a missing tail line (missing>0) stays red.
- 100% realtime including preamble, actions and post-job is not
  available on a hosted runner; every line that cannot be on both
  sides sits in a named class with its own count and reason
  (claim and classes pinned by `test_tpkg_tpkg_rt_04_complete`, #277).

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
  never extra/uncovered. Extra stream lines are checked by
  identity, not count (#210): the remaining stream multiset must
  equal the `planted@stream` multiset exactly
  (`extra_planted_exact`, `extra_sample` stated), so a foreign
  extra line and a consumed planted line cannot cancel. The
  remainder alone is tautological (#212): a second independent
  classifier recounts every class (`recount_exact`) and prove
  gates on the independent remainder (total - multiset
  intersection - recounted excepted - recounted uncovered = 0).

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
  (`countdown-inexact`); first actual within 3 s is the pinned
  tolerance (#132); the countdown clock starts at schedule
  announcement after setup (watch dispatch, canaries, secondary
  seeds — #209), so setup time is not challenge lateness — the
  scheduled 1 s offset is exact, the actual start is bounded by
  that named tolerance and never silently wider. An unfittable narrowed-gap/duration combo
  (e.g. gaps 600–600 at duration 900) rejects pre-launch at dispatch
  validation (`config-inspection-gaps-cannot-fit`), not at runtime
  after watch/folder/fixtures; buffered is exempt because it defers
  challenges by design.
- When the countdown hits zero, the runner sends a challenge into the
  log source's own stream, asking for the last 5 lines of every
  source to be put in the audit branch by the log agent.
- The log agent belongs to the attempt owner — no other-party agent;
  communication between owner agent and his log subagent is direct.
  Delivery guarantee, mechanically (#278): workflow_dispatch cannot
  guarantee delivery, so every owner dispatch leaves a validated
  204 `AUDIT dispatch-receipt` line in the streamed log (non-204
  rejects `dispatch-receipt` by name) and delivery is proven only by
  the bounded audit-stream acknowledgement — exact `ANSWER` within
  the 180 s challenge window and `WATCH-REPORT` within 150 s of
  `AUDIT done` — with warn-retry-stop on failure. Residual, stated
  plainly: a dispatch that never starts is detected by the missing
  acknowledgement and stops the run by name; it is never silently
  assumed delivered, and no stronger guarantee is claimed.
- The log agent reads the logs live, line by line, moment by moment, and
  reports anything strange, erroneous or unexpected to its owner.
  Implemented (#36, completed #133): the audit dispatches the owner's
  log agent in watch mode at attempt start; it polls every source
  stream (2 s, deduped catch-up so a late start misses nothing) with
  the owner's own tokens and reports to the `log agent audit` stream
  and its own job log — the owner's view; no other direct owner path
  is claimed. Error/reject/warning/challenge-mismatch lines report
  as they appear; a line matching no known healthy shape is the
  named `unknown-line` class, reported as a bounded 5-line sample
  per source with the excess counted `suppressed=` (other kinds cap
  at 20 per source). Structural anomalies report live, bounded and
  deduped (one per kind+source): malformed-trailer and seq-duplicate
  at once (immutable), seq-gap and heartbeat-gap after persisting
  across 3 polls (ingestion-lag grace), heartbeat silence by Loki
  arrival age over the 15 s pin, and a final deduped structural scan
  at watch end. Watch query failures report `watch-query-failed`
  once per episode after 3 consecutive failed polls instead of
  silently retrying to the deadline. A `WATCH-REPORT` accounts for
  every line read from `AUDIT start` onward — setup/fixtures lines
  streamed before it (including made-to-fail fixture `REJECT` output)
  are step-gated, not attempt anomalies; the watch waits for the
  `AUDIT start` line instead of reporting them while it ingests, and
  if that line never reaches the stream the fallback at `AUDIT
  done`/deadline reports everything read. Fixtures likewise never
  touch the runner's real seq state: the test process pins `SEQF` to
  a fixture path its CLI subprocesses inherit, so a fixture
  `reset-seq` cannot duplicate later seqs. A `control=none` run
  without that report fails the proof by name (`watch-absent`), and
  defect kinds in the report
  fail prove as `watch-anomaly` (unknown-line is named accounting,
  not a defect; controls keep exactly their own red reason).
  Credential-like lines are reported redacted.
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
  Implemented (#13, completed #132): every challenge streams its
  measured response time (dispatch to answer observed, 1 s poll,
  reported in whole seconds ceil — poll granularity is never dressed
  as 0.1 s precision) on the verdict line; mismatch, overtime and
  dispatch/query/plant/answer-parse failures
  (`challenge-dispatch-failed`, `challenge-query-failed`,
  `challenge-plant-failed`, `challenge-answer-unreadable`) all print
  a warning and retry one challenge immediately — no exception path
  bypasses warn-retry-stop with a traceback; a failing retry stops
  with `stop_reason`, expected vs received and the response time,
  omitted when no answer was received. The watch dispatch at audit
  start follows the same shape: warn, retry once, stop
  `watch-dispatch-failed` by name. The proof only counts an exact
  cycle that carries its response time, and answers must belong to
  challenged nonces (failed-attempt answers included, strangers rejected).

## Controls — made to fail, red by name

Before any green claim, these controls run on the final head and must
fail by their own name, for their own reason:

- `plant-off` — planting armed off; no planted lines at all (no
  heartbeat, canary, challenge, STREAM-ONLY or seed, printed or
  pushed — #129); the audit still runs its duration and prints
  `AUDIT done`, then reds by name.
- `heartbeat-stale` — one initial beat per run (the seq-reset step),
  then silence; no initial beat per step resetting the age (#129);
  age/gap FAIL by name.
- `lossy` — the tee drops lines; accounting shows them uncovered.
- `buffered` — the tee holds output to EOF, direct `planted@stream`
  pushes included (secondary beats held by tee, audit direct pushes
  held to audit end — #129); arrival span collapses.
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

Exactness (#129): a control passes control-check only when prove's
emitted reason set is exactly its own reason (plus the
`control-cannot-be-goal` marker). Prove suppresses only the named
consequences of each control's one defect — listed as `suppressed=`
on the PROOF line — so a second defect (e.g. `anomaly-not-reported`
beside `control-cannot-be-goal`) appears as an extra reason and reds
control-check by name (`extra=`), never hiding behind the expected
red. Named consequences measured on the #141 control wave
(2026-12-25, main `c5f827ad`, 6/9 PASS): `buffered` also suppresses
`heartbeat-stale` (held pushes drain serially at tee EOF with the
heartbeat thread stopped, mono gap 35.9 s in run 51702667910);
`plant-source-direct` also suppresses `audit-failed` (direct lines
never reach the diag pages, `diag-mismatch` fails the audit job) and
`countdown-inexact` (STREAM-ONLY + canaries push synchronously in
the audit process before the schedule, first challenge at 4.6 s vs
the pinned 3 s tolerance, run 51702736361). Not a consequence:
`runtime-test-announcement` is never suppressed — prove counts
announcements anchored at line start, so a `DIAG-DETAIL`
`missing_sample` quoting RUNTIME-TEST lines (diag-tail-broken run
51702728374) is not a phantom second announcement.
Accounting is not tautological (#212): `compared` is recomputed by
independent multiset intersection (`compared_intersection`), every
class is recounted by a second independent classifier
(`recount_exact`, parity precedent #126), the independent remainder
(total - intersection - recounted excepted - recounted uncovered)
is gated in prove alongside the stated remainder, and extra stream
lines are identity-checked as a multiset against `planted@stream`
(#210), and a streamed-format (trailer-shaped) line missing
from the stream is uncovered wherever it sits — the step-echo
allowance never masks a dropped line. Runner script echo is the
ANSI bold-cyan wrapped shape and is step_echo however long the
script (the fixtures script outgrew the plain-echo cap at
#137/#152, run 51594916709); plain excess echo stays uncovered.

Step and job timeouts are bounded and named in the workflow.
Implemented (#38, completed #135): every step in every workflow
(clean-audit, clean-owner, coverage-mutmut, coverage-mutmut-merge,
mutmut-parallel, ci, pr-agent, governance, grafana-effective,
runner-handoff-120, traceability) carries its own `timeout-minutes`
(checkout/validate/reset 2, folder 5, fixtures 15, diag 15,
prove/control-check 8, audit 40 — above the 900 s goal and the 1200 s
duration cap, under the 65 m job (setup + 40 m audit + 15 m diag) — owner/watch 27 above the 1500 s
watch cap under the 30 m job, PR-Agent attempts 7 + backoff 11 + retry 7 under a 27 m job (#326), mutmut
steps bounded under their 350 m jobs); a fixture asserts no step in
any workflow is unbounded and pins the exact timeout-minutes sequence
(job then steps, file order) of every workflow plus the named bounds
(diag 15, audit 40 under 65, owner/watch 27 under 30, PR-Agent
7+11+7 under 27, mutmut shard step 320 under 350) (#281), and every workflow declares explicit
top-level `permissions` (clean-owner included). The fixtures bound
is 15 m, not 5 m (#336): the step runs every suite plus coverage
(measured 157 s, not the stale ~25 s comment) plus OpenFastTrace
through per-line tee pushes, measured 302 s with every suite PASS
before the 5 m bound killed plant-off run 51828057102 pre-trace;
15 m is >2x headroom, pinned by `test_fixtures_step_timeout_bound`
and the exact sequence pins including the generator drift anchor in
`clean/log_agent.py`. Issue #336 reached completed state after
PR #338 merged as main `8989d66f` with fixtures and governance
green on its head, so the Known-gaps line for #336 is removed in
the fold motion that follows the manual transition, while the
15 m bound, its named test and every exact sequence pin stay in
place permanently as the regression gate for this defect class.

Dispatch inputs are hardened (#42, completed #135): `control` and
owner `mode` are typed choice inputs (control options exactly the
controls in the clean code), durations/issue/shard/run-id inputs are
number inputs, resume flags are boolean inputs, and the remaining
string inputs (config JSON, nonce/run/challenge-ts, shard subset,
code hash) are declared `type: string` and format-validated — an
in-workflow validation gate plus the entry itself reject an unknown
control/mode or an out-of-range value by name before any work in
every dispatch workflow (`tools/validate_dispatch_inputs.py` for the
mutmut workflows; 0 means template value for parallel overrides).
Choice inputs cannot be dispatched invalid via the API, so the code
gate is what an env/code path hits. Inputs reach shell only through
env, never interpolation, asserted for every workflow; exact
type/required/default/options of every dispatch input (control
options exact in runner-handoff-120 too) and gate-before-work order
are pinned by fixture, and the config-JSON string is format-checked
(object or empty, invalid rejects config-unreadable/config-not-object
by name) before the first controller import in the audit validate,
prove, control-check and owner validate steps, so invalid JSON never
tracebacks at import (#280).

Every action reference is pinned to a full 40-character commit SHA with
its version in a comment (#43) — `actions/checkout` v4.4.0 and
`the-pr-agent/pr-agent` v0.51.0, SHAs resolved and verified through the
GitHub API; a fixture asserts no mutable ref survives in any workflow,
and the repo Actions settings require SHA pinning (#135). Main is
protected by a ruleset (#135): pull request required, the `fixtures`
CI check (`.github/workflows/ci.yml`, build-time tests on every PR)
required, force-push and deletion blocked; merged branches are
deleted on merge and secret scanning + push protection are enabled
(#134). The legacy p1–p5 workflows/tools are deleted (#136,
`docs/legacy-p1-p5.md`): no schedule trigger exists in any workflow except the non-blocking mutmut-weekly report (REQ-044)
and `clean-owner` is the only owner path.

## Done means

This step is complete when a runner does all of the above and runs
continuously for at least 15 minutes (900 s, `control=none`), running nothing but Grafana, heartbeats and the random tests — with the exact-line, interleaving and accounting proof green on that same run, and the controls red by name on the same head before it.

Path 1 acceptance (Muhammad, 2026-12-28 22:18 EET): step acceptance is one clean controls + 900s end-to-end sequence at a frozen pinned head — the nine controls red by name, then the 900s `control=none` run, both dispatched at that pinned SHA; a later record/docs commit does not invalidate acceptance evidence bound to the pinned SHA, and no merge lands between freeze and the sequence. Mutation testing is out of step acceptance: it continues as a non-blocking weekly report, its packages and issues stay open and honestly INCOMPLETE until done, and no mutation result gates, delays or reopens this step's acceptance. Next phase design rule: two monitors maximum — one monitor watches the product, the second independently checks the first monitor's verdicts against raw evidence, each watches the other's liveness, disagreement stops the run; no third monitor layer. Open mutation PRs #471/#472 are parked explicitly until this acceptance sequence completes.

Historical proof 2026-12-23: controls red by name (runs
51255141164, 51255997260, 51256725790), 900 s run 51257752843
PASS — 3/3 challenges exact, `identical=true`, `interleaved=true`,
`uncovered=0`; merged to main in PR #22 (`c8435b1c`), issue #1
closed. That head is long superseded; it proves nothing about
current main.

Historical queue proof 2026-12-24 on main `67c6f09d` (that queue
closed, build-time coverage then measured 1346/1358 = 99.12%
gated + ratcheted): the nine controls red by name on that head —
plant-off 51459726561, heartbeat-stale 51459746202, lossy
51459761797, buffered 51459783701, diag-tail-broken 51459801743,
diag-hang 51459819275, plant-source-direct 51459835271,
plant-source-lost 51459851833, anomaly 51459868910 (prove failure
+ control-check success each) — then 900 s `control=none` run
51461589531 on the same head: audit step 919 s continuous, diag
cross-check success, prove success, i.e. `verdict=PASS`,
`identical=true` (exact-line-ordered), `interleaved=true`,
`uncovered=0` by the prove gate. Code and docs changed after that
head (template self-explanation + embedded runtime tests
#104/#105/#106, parallel-mutmut template #107, survivor kills
#99/#100/#101, traceability #115), so that proof covered a
superseded head. The final-head proof — nine controls red by
name, then the 900 s run, on the final head after all merges —
landed under #141 (handoff re-proof #120 landed 2026-12-24, run 51609092337;
full 4x8 fresh mutmut rerun #121 landed 2026-12-24, run
51629316403, merge 51639525067: total 3708 = killed 3217 +
survived 487 + suspicious 4 + timeout 0, survivors named by
class in docs/mutmut-survivors-121.md, follow-ups #166-#171;
#166/#167/#168 closed 2026-12-24, see Tests below).
Final proof landed 2026-12-25 on main `a3080a74`: the nine controls
red by name, CONTROL-CHECK PASS extra=none each — heartbeat-stale
51715097712, plant-off 51717010171, lossy 51718357920, buffered
51720763422, diag-tail-broken 51721838251, diag-hang 51722697904,
plant-source-direct 51723505536, plant-source-lost 51725335799,
anomaly 51725340166 — then 900 s `control=none` run 51727088679 on
the same head, completed success: challenges 3/3 exact, DIAG
verdict=PASS missing=0 tail_ok=true, PROOF identical=true
(exact-line-ordered), interleaved=true, uncovered=0, total=sum=652.
#141 and #184 closed on this evidence; later gaps are listed in Known gaps below.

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
keywords. This rule is carried in AGENTS.md and README.md, the watch
mechanism body is docs/live-log-watch.md (instantiated as a
cron/hook watch every 5 minutes per launch, fired immediately once
to verify — an instruction without a mechanism is treated as
absent), tools/governance_gate.py prelaunch gates every launch
before dispatch (live route verified advancing, watch fired
immediately, checkpoint/resume for long runs, full log before
redispatch), records carry the exact Live-Route/Watch/Full-Log/
Checkpoint fields and browser q5m evidence, an optional
Job-Started names the concurrency queue wait so checkpoint
duration is measured job-start-to-terminal (absent/invalid,
the full Started-to-Terminal span; a job span over 1800s
still rejects Checkpoint not-needed), generated
runner-<slug> runs are enumerated as launched, and
tools/governance_gate.py docs goes red by name if the
rule or mechanism text is removed (#118, #282). TPKG-LIVE-01..08
completed 2026-12-25: prelaunch gate and record exactness landed
(PR #295), live grafana-effective run 51811052622 dispatched after
prelaunch PASS with cron watch live-watch-282 fired immediately and
removed at terminal, record committed with browser absence named;
evidence pointers in docs/plan-functionalities.md. Issue + TDD governance
(#119): templates (.github/ISSUE_TEMPLATE/work-item.md,
.github/pull_request_template.md) require a real label, failing
test by name + red evidence before code, acceptance and live
evidence before close; .github/workflows/governance.yml runs the
deterministic LLM-free gate on every issue/PR event.

## Known gaps — authorised, in execution

Fold record 2026-12-29: #406 (governance TDD chronology base is the PR fork point, test_chronology_base_fork_point_406, chronology_base_sha returning the parent of the oldest non-merge PR commit or the merge first-parent fork, falling back to the base tip) landed in PR #407 merged as main c262ff4b97346bc8f9eddc31a66e3d324e71d0aa; acceptance re-verified on current main fc4f8eb0 (named test PASS, selection reverted to the base tip reds it by name). The Known gaps line leaves in this motion, pinned open-issue lists carry the exact remaining 11-issue set, and manual completed transition for #406 follows merge, never a closing keyword.

Fold record 2026-12-29 sweep: #354, #361, #374, #420, #422, #441, #444 and #481 were verified in completed state in the sweep, and #406 folds in this same motion (its change landed in PR #407, record above); all nine Known gaps lines leave together, pinned open-issue lists carry the exact remaining 11-issue set [207, 219, 286, 287, 351, 363, 377, 398, 409, 431, 477], governance step 5 compares Known gaps to the live open set with #406 exempt only as this PR's in-flight issue, and manual completed transition for #406 follows merge, never a closing keyword The #445 duplicate-close gate fix merged in PR #442 record that rode inside the #444 bullet is preserved in this prose as the #444 line leaves. Records that rode inside the leaving bullets are preserved here: #422 per-shard bound 32 and per-shard containment on proof 52176997157; 444 inherited-env isolation: subset smoke 52219030748 enhanced baseline failed test_mutmut_baseline_slots_444_exact full baseline slot acquired under inherited ENHANCED_BASELINE_ACTIVE, wrapper clears and restores marker and slots exact.

Fold record 2026-12-29: #480 (live-record checkpoint slug workflow/limit match, test_checkpoint_slug_workflow_480, clean-owner records naming clean-owner-30m-job-limit) landed in PR #483 merged as main f557168c1419aa49a22d801ce41ae9e19dd1f4c1 with exact-head fixtures+governance green; #482 (known-gaps duplicate bullet rejected by name, test_known_gaps_duplicate_482) landed in PR #485 merged as main 817962cd60c40476623b74945a80c0146acd1b53. The two Known-gaps lines leave in this motion, pinned open-issue lists carry the exact remaining 24-issue set, and manual completed transition for each of #480 and #482 follows merge, never a closing keyword.

Fold record 2026-12-29: #464 (shard-death SHARD_ROOT isolation) and #465 (default-base ship sentinel) landed in PR #466; #467 (ancestor-proof orphan sweep, signal and last-mutant REJECTs) landed in PR #471 on main debdbf46e7c810b8322f2d2646dd36d6fb273772. Subset smoke 52390084270 shards 0,1 clean (killed 652, survived 0, universe 10444); proof 52402077344 exact accounting 31/32 shards complete (killed 9957, survived 170, suspicious 0, timeout 0) with shard30 contained by the memory guard only (worst_count 52 over shard_bound 32, ram_pct 25), no shard-death and no wrapper kill; the #467 evidence is stated exactly as 31/32 shards complete with shard30 memory-guard containment, not as a fresh complete 4x8 proof claim; live-log records for both runs landed in PR #479; observed survivors 173 partition remains #207 work. The three Known-gaps lines leave in this motion and manual completed transition for each of #464, #465 and #467 follows merge, never a closing keyword.

Final proof landed 2026-12-25 on main `a3080a74` (nine
controls red by name, then 900 s run 51727088679 success, exact/
interleaved/uncovered=0; see Done means). Gaps found after that
proof are listed here as issues with a real label; a PR that
closes one removes its line here and updates the pinned list in
`test_docs_live_state_140` in the same motion; the governance
workflow also compares this list against the live open-issue set
every run (#234; exemption is verified, never self-declared: only
an Issue ref whose Known-gaps line the same PR removes from this
file is exempt, manual close following merge), so an
unlisted open gap or a listed closed gap rejects by name. The same
workflow enumerates terminal launched runs against
docs/live-log-records/ and rejects a missing record by name
(#243), so the recurring missing-record class is mechanical, not
audit-dependent. A run
nobody watched live is recorded only as an explicit
`Reconstructed:` live-log record naming the gap, never with
backfilled check times (#233). Record folds in this motion: the
subset smoke records for #412 (51969568699, terminal
2026-12-26T16:21:44Z) and #417 (51991224147, terminal
2026-12-26T19:41:29Z) are on main and pass the live-record gate
exact, so their Known gaps lines leave here with the pinned
open-issue lists updated in the same motion and manual completed
transitions following merge, while #420 enters for dispatch
52022947066 whose record this same prep PR carries; that PR does
not merge while fresh proof 52023241288 is in progress on main
a51777bb, because merging would move main off the proof head, and
before merge the proof record plus survivors accounting join the
same PR so the terminal fold lands once, complete. Fold in this
motion for #435: ratchet restoration merged in PR #436 (main
ba02906c, mutmut_runner line ratchet 95.40 and branch ratchet
94.43 verified on main contents), subset smoke 52138399275
terminal completed/failure 2026-12-27T18:12:06Z with its record
docs/live-log-records/52138399275.md and survivor partition
19 = 17 killed + 2 equivalent merged in PR #439 (main
a9d23b9a), so the #435 Known gaps line leaves here with the
pinned open-issue lists updated in the same motion and the
manual completed transition following merge; fresh proof
remains owed under #207/#431, no blind rerun of the failed
smoke. Re-smoke 52161891498 on main 4f6e30e6 terminal completed/failure 2026-12-27T19:46:36Z: plan job 161296631502 grafana step ran tools/test_mutmut_grafana.py with no pytest installed, kill test mr.run_tests_forked imports pytest (tools/mutmut_runner.py:443) ModuleNotFoundError, mutmut job skipped zero shards; record docs/live-log-records/52161891498.md, root fix installs pinned pytest==8.3.4 in the plan grafana step before the test and gates every workflow job running a pytest-needing test file on a same-job pinned install (test_plan_pytest_install_207_exact, made-to-fail controls), re-smoke owed after merge sequenced by coordinator. Open queue: Fold in this motion for #464/#465: proof 52321739960 group3 shard-death count 1 != 3 and live diag fixture masking enter Known gaps with the pinned open-issue lists updated in the same motion; both issues stay open for driver verification after merge, fresh proof only after the fix lands.

Fold record 2026-12-29 Path 1 acceptance: controls+900s sequence path1g at frozen pinned head 388357f6f3ee2c692f0d59f180d45a973db7a321 — nine controls CONTROL-CHECK PASS extra=none (plant-off 52463121509 lossy 52463132670 buffered 52463143859 diag-tail-broken 52466522175 diag-hang 52466533262 heartbeat-stale 52466544320 plant-source-direct 52468252052 plant-source-lost 52468263869 anomaly 52468274874), then 900s control=none run 52471656695 success at the same head, no merge between freeze and sequence end; live-log records for the 10 acceptance runs (plus the 3 path1f runs 52459841521/52459851070/52459861125 at f557168c, sequence invalidated by the #486 merge, recorded for the terminal-record gate, plus 23 clean-owner terminal records from the same window) land in this motion. Packages flip 98/115 to 106/115 COMPLETE: TPKG-CTRL-01/06/07, TPKG-DONE-01/02/03, TPKG-TEST-01/06; the 9 Mutmut packages stay INCOMPLETE, non-blocking for step acceptance, mutation a non-blocking weekly report. The #279/#473/#475/#476 Known gaps lines leave in this motion, pinned open-issue lists carry the exact remaining 20-issue set, and manual completed transition for each of #279, #473, #475 and #476 follows merge, never a closing keyword.

- #207 Fresh mutmut proof stale after controller changes; run 51863358813 coverage_gate/log_agent survivor lane: coverage_gate 39 survived + 1 suspicious and log_agent 61 survived + 14 suspicious classified in docs/mutmut-survivors-207.md (exact kills first in file plus individually proven equivalents), fresh exact proof still owed last; cubic448 fixture bounds: timeout-orphan readiness 10.0s below forced timeout_s=12.0 cap_s=15.0 and shard marker env restored in outer finally (PR #449, gate test_cubic448_207_fixture_bounds_exact); smoke 52230224604 survivor partition 2 = 2 killed + 0 equivalent documented in docs/mutmut-survivors-207.md (2769 endgroup reset 0->1 red in test_accounting, 9461 progress elapsed_s sign flip red in test_mutmut_baseline_slots_444_exact value-range assert); #457 PR-Agent Groq primary + #461 live-log records merged PR #459 main 5dabce93, both completed with evidence. Known-gaps lines and pinned lists folded out in this motion. Closure records preserved: #457 PR-Agent failing on every open PR head again after #326 (runs 52249527820, 52251785893, 52260864862): root cause named 2026-12-28, Cohere Trial 1000 calls/month cap exhausted with both models on that one key; cross-provider Groq-primary fix prepared in its PR, merge and live pr-agent success on a current head pending, manual completed transition after acceptance verified. #461 Live-log record missing for terminal dispatch 52258587312 past 30m grace: cancelled subset smoke on ceb23d3f superseded by re-smoke 52266220316 on c6a71f73 (completed/failure, 15 hang-class survivors all tools/mutmut_runner.py); both records docs/live-log-records/52258587312.md and docs/live-log-records/52266220316.md land in the PR #459 merge motion with this Known-gaps line and the pinned open-issue lists, manual completed transition only after the survivor partition fold verifies the records on main; re-smoke 52266220316 survivor partition 15 = 11 killed + 4 equivalent documented in docs/mutmut-survivors-207.md (killed red-alone in test_kill_207_smoke52266220316_runner_exact, equivalents 9698 swallow_output / 10022 Context index / 10095+10096 rc=1 proven). #456 idle-PR watcher merged PR #460, completed with evidence. Known-gaps line and pinned lists folded out in this motion. Closure record preserved: #456 Idle-red PR detection lag: PR #455 sat idle red ~32m before audit caught it, smoke-terminal to report ~1h; mechanical idle-PR watch (120s poll, >15m idle red or green-unmerged, deduped per head+verdict) plus queue-driver idle check owed with made-to-fail verification, audit cadence alone insufficient; watcher logic versioned in tools/idle-pr-watch.sh with made-to-fail controls test_idle_pr_watch_456_exact (PR #460, test-only head red in CI then script commit), hook repoint to the versioned script and manual completed transition owed after merge by driver; proof 52321739960 new survivor partition 66 = 48 killed + 18 equivalent documented in docs/mutmut-survivors-207.md (145 observed = 79 documented equivalent + 66 new, row-block sha256 f6344f1db6fce8fc2098f15b19ce62e3eb46312f164de8dc2f14ba6bfa38adde, killed red-alone in test_kill_207_proof52321739960_runner_exact/test_kill_207_proof52321739960_other_exact, equivalents proven per row and never source-pinned; group0 partial #467 and group3 unmeasured #464, fresh exact proof still owed); #468 live-log record 52321739960 landed in PR #470 merged as main e0bc469376832f2bd41f88926a932d5f97fefc36, governance push run 52367648658 success on that main, issue completed with evidence, its Known-gaps line and the pinned open-issue lists folded out in this motion; re-scoped Track C to weekly non-blocking exact-zero report (mutmut-weekly Mon 03:17 UTC, resume=false, #207), never gates acceptance
- #219 Mutmut covers 1 of 9 shipped files
- #286 TPKG-MUT-01 mutmut live-progress, ship and checkpoint shell gaps
- #287 TPKG-MUT-03 merge guards build-time complete; exact merge accounting on fresh current-head final run owed (after #207/#219 final mutmut proof)
- #351 Merge shell exact test leaks MUTANT_UNDER_TEST into nested merge, empty-shard reject on fresh mutmut proof; reopened 2026-12-26, strict exact-merge-accounting criterion unmet (no successful fresh re-proof with exact merge after PR #352)
- #363 Mutmut runner lacks named silence/heartbeat verdict equivalent to clean-audit log-agent discipline; per-cycle mutmut-heartbeat-stale verdict with blind interval in the #363 fix PR, live smoke/proof owed
- #377 Empty shards 3/16/25/30 on fresh proof 51863358813: empty-cache fixture shared /tmp race fails mutmut-internal baseline; per-process checkpoint root in PR #378 (supersedes PR #379 fixture-only route), 8-parallel made-to-fail control; subset smoke then fresh 4x8 exact merge owed



- #398 Mutmut shard worker death (sqlite database-is-locked) hangs parent group job with no per-shard silence kill: proof 51921921908 group3 shard26 died 2026-12-26T09:41:13Z at 7428/8092, parent hung, heartbeat ok, job in_progress hours; per-shard liveness watchdog in mutmut-parallel (exit with untested/no rows, unreadable cache, process exit without rc with rc rechecked at kill -0, or out-file silence past 900s rejects REJECT mutmut-shard-dead shard=<n> reason=exit-incomplete|cache-unreadable|process-exit|silence, group killed, final checkpoint retried 3x with REJECT checkpoint-lost shard-death on persistent failure, ship after shipper_stop; runner terminates its pytest process group on SIGTERM/SIGINT so start_new_session pytest cannot orphan), checkpoint cache probe/backup read-only with busy_timeout (live cache per-shard /tmp/s<n>, RW backup contended with mutmut writer); subset smoke then fresh proof owed


- #409 Mutmut heartbeat lacks diagnostic detail: shipper heartbeat carries only group/verdict/age_s/bound_s/ts/deep_lines/surface_lines and watch heartbeat only group/cycle/ts/surface_gap_max_s/verdict/checkpoint_state, so per-shard progress/utilisation is absent and a stalled/dead shard is masked behind verdict=ok (smoke 51969568699 thin lines on main 415438a3); one bounded key=value diag line per ship cycle reflected in progress/watch heartbeat (per-shard done/total killed survived suspicious timeout skipped untested, last-progress age, rate/min, ETA, worker alive+pid+age, stalled/dead-worker named in diag verdict; cpu0..cpuN, RAM used/total percent, swap, load1/5/15; our mutmut parent+shard workers count/CPU/RSS/R/S/D/Z states, top-3 other processes; shipper backlog bytes/lines, last push ms/failure count, checkpoint state+last age/duration; disk free, tmp/cache size, job elapsed), sampler failure a named unavailable field, deadline enforced inside every sampler (locked-cache probe bounded by the remaining budget, tmp walk deadline per directory/file with expiry naming tmp_bytes=unavailable:deadline and sampler-unavailable:deadline, the + form reserved for entry-cap truncation, backlog deadline rechecked after the final shard) and launch grace instead of a false dead-worker on the first cycle, sampling never blocks/fails ship, made-to-fail controls test_heartbeat_diag_409_exact (stalled shard, dead worker, sampler failure, exact schema, locked-cache/launch-grace/tmp-walk/backlog deadline controls) plus the exact key-order/length schema assert on the shipped line in tools/test_tools.py; shipped-code timing: must land before fresh proof or proof stale, landing after smoke 51969568699 means subset smoke re-runs new head before proof, merge timing Muhammad decision
- #431 Enhanced Python mutant execution: fork-worker, cheapest-test-first, held AST (Muhammad 2026-12-27 switch decision); proof 52057864855 group2 died REJECT mutmut-memory-guard ram33 our136 count_bound128, enhanced Python engine in tools/mutmut_runner.py --enhanced replacing mutmut run launch, enumeration and verdict identity hash-proven vs mutmut, guards preserved, made-to-fail control test_enhanced_python_mutant_engine_exact (enumeration id-shift, verdict flip, expensive-first ordering and fork-pool accumulation each red by name), subset smoke then fresh proof sequenced by coordinator after merge; ratchet restoration merged 2026-12-27T17:52:42Z as main ba02906c689d8622d88b5f9cbdf1b1dddf0c4dcd (PR #436, mutmut_runner line ratchet 95.40 and branch ratchet 94.43 verified on main contents, governance and traceability push runs success on that head); subset smoke 52138399275 on pre-restoration head 6a4f4677 terminal completed/failure 2026-12-27T18:12:05Z, full job log 161221584624 read: shard 0 341/341 killed 333 survived 8, shard 1 338/338 killed 327 survived 11, aggregate killed 660 of 679 with 19 survivors, suspicious 0, timeout 0, no memory-guard or checkpoint-loss REJECT, heartbeat verdict ok; survivor partition 19 = 17 killed + 2 equivalent with record docs/live-log-records/52138399275.md merged in PR #439 as main a9d23b9a8caa50747cded4dce4dc53fe2b25c9fd, fresh proof dispatch owed on the final head, no blind rerun of the failed smoke; fold-out of the restored ratchet gap and its pinned lists lands in the same motion as this record, manual completed transition following merge; #451/#452 Known gaps lines folded out in this motion (fix merged PR #453 main 0d5e24be, issues closed completed, pinned open-issue lists at live 19); closure record preserved: #451 ratchet step timed out at 5 m bound on main 48aeef1d (push run 52229413561 fixtures job 161513631364 step 4 failure after 304 s, measured successful steps 232-296 s) and #452 live-log record missing for cancelled dispatch 52226386689 past 30 m grace; both fixed by PR #453 selective coverage tracer + record fold merged main 0d5e24be, main ci success, issues closed completed 2026-12-28



- #477 Mutmut diag owned/unmeasured denominator inflated on last-finishing shard per group: false shard-stalled, dead-shard remainder masked (proof 52402077344); fix Track C: runner pre-marks non-owned skipped after enumeration (premark_non_owned), diag un= owned-unmeasured only, total = enhanced-done owned, ETA un/rate exact, test_diag_owned_denominator_477_exact red-first; subset smoke on landed head verifies diag exact before #477/#409 close Terminal smoke 53090049794 on landed head 37bdb1f8 completed/failure: shard 0 diag 430/448 un=18 vs enhanced-done owned 430 (killed 430 skipped 13056), REJECT mutmut-shard-dead exit-incomplete untested=18, shard 1 killed unfinished 340/441; root mutmut 2.5.1 get_cached_mutation_statuses Line cache keyed by line text, owned duplicate of a pre-marked non-owned line reads skipped and is never tested; exact (line_number,index) cached-status reader in tools/mutmut_runner.py for premark+loop, test_diag_owned_duplicate_line_477_exact; subset smoke re-owed on the fix head, #477/#409 stay open until terminal diag=enhanced-done exact, weekly exact-zero on the fresh mutmut-weekly report.
Fold in this motion for #517: reconstructed live-log marker verification lands in tools/governance_gate.py — the live-records gate cross-checks every reconstructed record against the GitHub runs payload fetched that same run (unknown run or workflow/head/conclusion/attempt mismatch rejects by name, made-to-fail cancelled-run case test_reconstructed_readback_517_exact), and reconstructed records terminal at/after 2027-01-01 carry immutable source IDs in the marker (github-run=, github-jobs= validated against the actual jobs payload, loki-source=, loki-sha256= digest of the Loki readback) or reject by name; earlier records are grandfathered from source IDs with the reason named in docs/live-log-watch.md, never rewritten with fabricated digests, while GitHub readback binds every reconstructed record in the fetched payload window (records started before the record epoch are grandfathered from readback, named in docs/live-log-watch.md; backdating Started/Terminal cannot evade either bind). Green fixtures+governance alone is never a clean merge signal while a current-head review P2 or pr-agent failure stands unaddressed (fixed, rebutted, or exception+reason written in the PR before merge). The #517 Known gaps line leaves in this motion, pinned open-issue lists carry the exact remaining set, and manual completed transition for #517 follows merge, never a closing keyword.

## Tests — two types, both necessary, 90% coverage

Test packages (Muhammad, 2026-12-25): every functionality in
`docs/plan-functionalities.md` carries its test-package code
(`TPKG-<section>-<nn>`) beside it; a package is COMPLETE only when
fully covered (build-time and runtime/live where applicable), partial
is INCOMPLETE with a GitHub issue until the package completes.
Measured 2026-12-25 on main `a7787843`, updated per completed
package: 127/136 COMPLETE = 93.4% (TPKG-EMU-08 live heavy proof + handoff COMPLETE live run 53291386752 success on main 83d51791, packages 126/136 -> 127/136, Emulation 10/10; before it TPKG-EMU-07 live run 53264723148; before it 125/136 COMPLETE = 91.9% (TPKG-EMU-06 logs/control/screen COMPLETE live run 53281581031 both routes, packages 124/136 -> 125/136; before it TPKG-EMU-09 blood-spike COMPLETE live run 53264045732, packages 123/136 -> 124/136; before it TPKG-EMU-01/10 COMPLETE enabled-route launch runs 53153117411/53153117455/53175784627, packages 121/136 -> 123/136; before it REQ-068 denominator 135 -> 136, TPKG-LIVE-12 COMPLETE real dispatched-lane proof 2027-01-02, packages 120/136 -> 121/136; before it 120/135 COMPLETE = 88.9% (REQ-067 denominator 125 -> 133 -> 135, TPKG-EMU-02/05 COMPLETE live runs 53153117411/53153117455, TPKG-EMU-03/04 COMPLETE live emulation-routes run 53175784627 PR #559 main f2eda2ca, other EMU INCOMPLETE issues #551-#553, #555; before it 116/125 COMPLETE = 92.8% (REQ-066 denominator 124 -> 125, TPKG-CTRL-10 COMPLETE on fixed-host run 52865350985 + forced-start fallback run 52863422510; REQ-065 denominator 117 -> 124, TPKG-CHAL-11..16 + TPKG-LIVE-11 COMPLETE on flip gate + deletion PR #544 + re-proof 2027-01-01, packages 109/125 -> 116/125)
(build-time/runtime-live type split as last recounted, not
recounted in the #266/#268/#269 motion).

Mutmut survivor partitions are exact records, never summaries:
every subset-smoke/proof survivor is one machine-readable row
(id, file:line, exact diff, killed/equivalent, evidence token)
in `docs/mutmut-survivors-207.md`, row-block sha256 exact-matched
by its partition gate; killed rows are red-alone against their
named kill test (fast unit seams for hang-class survivors, no
full-suite waits), equivalent rows carry per-row proof and are
never source-pinned by the gate. Latest: proof 52321739960
new partition 66 = 48 killed + 18 equivalent (145 observed
= 79 documented equivalent + 66 new, row-block sha256
f6344f1db6fce8fc2098f15b19ce62e3eb46312f164de8dc2f14ba6bfa38adde); previous re-smoke 52266220316 partition 15 = 11
killed + 4 equivalent (row-block sha256
be7dad1828d93092875ff80ac87c8d8155c7c7ef750641371ea6ad7c4519e0ba),
subset smoke then fresh proof on the settled head sequenced by
the coordinator, equivalents-only survivors required.

Where each type lives (Muhammad, 2026-12-24): the template embeds
its OWN runtime/operation tests in its `runtime_tests` field
(folder-readback, heartbeat-liveness, challenge-last5,
stream-identity, owner-watch), executed automatically by every run
and announced as `RUNTIME-TEST ... embedded-in-template` lines in
the source log (`phase=announced` by the runtime-tests step,
`phase=executed` by audit); an unknown, duplicated or missing
runtime test rejects by name, and prove gates each test on its
real evidence, named `runtime-test-<name>` (#127). Build-time tests, on whose basis the template was built, stay
in separate files (`clean/test_log_agent.py`, coverage gate) and
are never embedded in the template.

1. **Build-time tests** (during development): test-first, every issue
   starts with a failing test by name (governance fixtures
   tools/test_governance_gate.py, gate tools/governance_gate.py,
   #118/#119); made-to-fail fixtures; fake
   Loki and fixed clock so audit/owner/prove are testable without
   real Grafana. Line coverage target **90%** on every shipped
   file, ratcheted — never drops. The definition is pinned (#49,
   scope extended #137): every shipped python file is a named
   target — `clean/log_agent.py`, `clean/coverage_gate.py`,
   `mutmut_config.py`, `mutmut_merge.py`,
   `tools/governance_gate.py`, `tools/mutmut_parallel_plan.py`,
   `tools/validate_dispatch_inputs.py`, `tools/mutmut_grafana.py`,
   `tools/mutmut_runner.py`, `tools/mutmut_silence_watchdog.py`
   (targets=10, #373 watchdog shipped in-repo) — whole-file; denominator =
   distinct lines in its code-object line tables (`co_lines`);
   numerator = `settrace` + `threading.settrace` line events while
   running every `test_*` in every build-time test file
   (`clean/test_log_agent.py`, `tools/test_mutmut_parallel_plan.py`,
   `tools/test_governance_gate.py`, `tools/test_tools.py`,
   `tools/test_mutmut_grafana.py`) in file
   order except `test_seq_lock` (multiprocessing), imports included.
   The one shipped shell file, `tools/validate-config.sh`, carries
   its own named denominator: its 66 reject sites plus the CONFIG
   OK path, each exercised by name in
   `test_validate_config_shell_137` (a new site without a case reds
   the pinned count). No line is excluded from any denominator and
   no code is deleted or weakened to buy coverage; tests assert
   behaviour (made-to-fail where a gate), not mere execution.
   `clean/coverage_gate.py` measures exactly this and rejects by
   name below the 90% floor (`REJECT coverage-below-90`) and below
   each file's ratchet (`REJECT coverage-ratchet-drop`) — a drop
   that stays above 90% still goes red. Measured fresh 2026-12-25
   on main `1dbfcdb8` (#283: ratchets raised to measured minus
   epsilon, targets=9 then; targets=10 with the #373 watchdog
   measured 2026-12-26 on this lane): log_agent 2192/2194 = 99.91%
   (ratchet 99.90, AST denominator pin 4728 after REQ-067 verdicts/teardown #552 + EMU-08 stability #553 (4482 after REQ-067 blood-spike #555 + guest control #551 (4276 after REQ-067 kvm/redroid #548/#549 (3995 after REQ-067 qemu-tcg #550 + push-worker sentinel (3674 all-routes+simulator (3501 after REQ-067 all-routes variables (3489 after REQ-067 emulation declaration (3407 after #530 clean-owner answer dispatch deletion (3461 after #526 ETag conditional comment polling (3424 after #528 fixture env isolation + folder permission propagation + snapshot READY + planted nonce wait (3395 after REQ-065 ready-snapshot + tunnel fixture exact #528) (3394 after REQ-065 403 backoff + tunnel fixture #528) (3340 after REQ-066 sish auth identity #533) (3328 after REQ-066 fixed tunnel host #533) (3316 after REQ-065 challenge channel #524-530) (2763 after #519 tunnel client ALPN + idle pooled sockets)))), coverage_gate 291/292 = 99.66% on local 3.12 (ratchet 98.23, AST denominator pin 207; co_lines covered set differs by version),
   mutmut_config 74/74 = 100% (#354 prune helper, AST denominator pin 64), mutmut_merge 164/167 = 98.20%
   (ratchet 98.19, AST denominator pin 147 after the #207
   equivalent final-condition removal), governance_gate 1058/1092 = 96.89% on local
   Python 3.12 (ratchet 96.53, denominator grown by the #282/#266
   governance gates and the #330 duplicate-test gate since the
   1dbfcdb8 measurement; AST denominator pin 1037 (grown by the #517 reconstructed readback gate and the #480 checkpoint slug gate; grown by select_chronology_test, #377 multi-lane chronology, the #361 reconstructed-record bound in PR #364, chronology_base_sha fork-point selection and its malformed-entry validation plus merge-first recovery, #406; merged AST statement-line count recomputed exact)), mutmut_parallel_plan 72/72 = 100%,
   validate_dispatch_inputs 59/59 = 100%,
   mutmut_grafana 1169/1173 = 99.66% (ratchet 99.31, #363 heartbeat verdict + #374 bounded-delta/async shipper + #362 silence watchdog + #393 baseline isolation guard + #409 diagnostic heartbeat sampler/formatter with in-sampler deadline enforcement, launch grace and live-argv worker-liveness probe measured 2026-12-26 on the diag worker-liveness head over main 0a99ebb1 (coverage_gate run tests=287 targets=10, every target above ratchet; runtime-evidence API check requires the CI token), AST denominator pin 840 after #477 ETA exact (841 after #465 default-base ship guard (832 after #444 zero-progress verdict (831 after #431 enhanced-parent probe replacing the mutmut-run argv matcher (850 after #422 per-shard bound in _diag_pressure), coverage.py measured 874/875 = 99.89% 2026-12-27 over test_mutmut_grafana+test_tools, ratchet 99.31 unchanged)),
   mutmut_runner 825/857 = 96.27% local co_lines after gaps + CodeRabbit #433 fixes + env-marker/sweep/drain/unreaped/__main__ test paths (line ratchet 95.40 restored in #435, branch ratchet 94.43, raised from the stale 90.84 reset that predated the gaps measurement, never drops: the fork-worker child body executes in the child process, invisible to parent settrace/coverage, so the pre-#431 49/50 = 98.00% ratchet 97.99 cannot carry over the 10x-grown file; AST denominator pin 769 after #467 ancestor-proof sweep (731 after #431 warm-bytecode invalidation exact cache-tag match (720 after #444 baseline slots/phase lines (674 after the #431 enhanced engine + gaps + CodeRabbit #433 ownership/escalation fixes (verdict-identity gate, crash/signal/tail); 38 after the #398 SIGTERM/SIGINT pytest-group termination handler),
   mutmut_silence_watchdog 185/186 = 99.46% (ratchet 99.45,
   AST denominator pin 146). Each target's
 Each target's
   statement-line denominator is pinned in DENOMINATORS (AST
   statement lines, version-stable where co_lines is not: log_agent
   co_lines 2174 on Python 3.12 vs 2170 on the CI runner):
   deleting code to buy coverage (or growing a file without
   updating the pin and this table in the same motion) rejects
   coverage-denominator-drift by name. Every build test file's script entrypoint calls every
   defined test exactly once, asserted mechanically (the
   test_owner_selector_exact_narrow_209 omission class, #283),
   and the shell reject-site denominator is pinned by exact
   reject-name multiset (66 sites), not a regex count alone.
   It runs in the CI
   coverage step and the clean-audit fixtures step (and the
   generated handoff runner's identical step), where it is the
   sole suite runner (#475 dedup: it runs every `test_*` in every
   build test file except `test_seq_lock`, so the former
   standalone suite runs in that step duplicated 284s of its
   measured 340s local run, fixtures ~645s total, and timed the
   15m step out pre-control in four buffered runs; `test_seq_lock`
   runs there as a one-liner and OpenFastTrace follows, 15m bound
   kept at ~2.5x the deduped step), so the ratchets are
   mechanical, not claims. Earlier figures (42.1% at the first baseline, 88.2% later)
   used different denominators and are superseded by this definition:
   on main `50cadc16` it measured 1062/1349 = 78.72% before #49 and
   1346/1358 = 99.12% after (the denominator grew by the
   unknown-command reject and the runner env-echo accounting class); the uncovered remainder is the live
   command exits (audit/owner/watch/diag/prove/control-check/folder/
   reset-seq success paths) and one heartbeat-error race line, all
   exercised by the runtime tests instead. An unknown or missing CLI
   command rejects by name (`REJECT unknown-command`), never a silent
   exit 0 (#49); every subcommand of every shipped CLI without its
   required args or required env likewise rejects by name with
   exit 1, never a traceback (#217). Independent cross-check (#71, Muhammad's order):
   coverage.py --branch over every shipped python file (#218: all
   ten targets, not the controller alone), fixtures via every
   build test file's script entrypoint with --append (which
   includes test_seq_lock — four explicit processes released by a
   Barrier, each claiming 10 seqs, because Pool.map can hand all
   claims to one worker under parallel load and fail the
   distinct-pids assert though seq() is correct, proven
   2026-12-24; the pinned gate excludes it, the one named delta
   between the two measurements). Fresh measurement after the
   #431 enhanced engine + gaps lane (2026-12-27, local branch run
   over every build test file entrypoint; report/json exit 0
   without --ignore-errors, the deleted fixture-config source
   root-fixed by --config fixture_config.py): 4932 statements,
   63 missed, 2292 branches, 52 partial = 98.27% branch coverage over the ten shipped
   files, consistent with the settrace gate table above; the
   missed/partial lines are chiefly the live command exits named
   above. (Earlier controller-only cross-checks: #137 run
   51590437607 and run 51481187008, superseded by the all-shipped
   scope.) Since #284 the branch gate runs in CI on every pull
   request and push to main (required fixtures job, after the
   settrace ratchet step whose output it compares against):
   per-file and total branch ratchets pinned in
   docs/coverage-branch-ratchets.json (measured minus epsilon,
   total 97.87), each file's branch line-pct within 2.00 of its
   settrace pct (the test_seq_lock exclusion is the one named
   delta, printed on the total line), rejecting by name
   coverage-branch-below-90, coverage-branch-below-ratchet,
   coverage-branch-total-below-ratchet,
   coverage-branch-settrace-delta, coverage-branch-file-missing,
   coverage-branch-unknown-file and
   coverage-branch-input-invalid; report/json failures exit
   nonzero, never swallowed. The branch-ratchet total stated
   here is the pinned total in docs/coverage-branch-ratchets.json
   itself (97.87 restored in the #431 gaps lane against the fresh
   98.27% branch measurement above; the interim 97.83 second drop is reverted, never drops from here), never a second hand-copied
   figure: test_tpkg_tpkg_test_05_complete extracts this total
   from PLAN.md and asserts it equals the json total exactly,
   so the plan text, the pinned ratchets, the functionalities
   inventory and the CI branch gate cannot drift apart again
   (the 98.68 figure that contradicted the pin and sat above
   the measured value is corrected in place, #344). The
   dispatch-only workflow
   (.github/workflows/coverage-mutmut.yml) re-runs the identical
   gate script and posts the report to the issue; its duplicate mutmut job
   retired (#138: the root .coverage copied into shard dirs matched
   no measured path there, so --use-coverage skipped every mutant,
   and resume failures were silent) — the sole mutmut runner is
   .github/workflows/mutmut-parallel.yml (#219: --paths-to-mutate
   names every shipped python file — the ten coverage-gate targets
   — baseline coverage contexts are measured over all of them from
   every build test file, covering-test selection appends exact
   nodeids from the covering file, survivors re-checked with
   --rerun-all against every build test file, and the checkpoint
   code hash covers every mutated and test file in both the
   parallel and merge workflows); every long step streams its output live
   to the Actions log through tee (unbuffered producer, pipefail
   so the step exit stays the producer's), the captured file
   still feeding the existing tail/report posting unchanged —
   output hidden in a /tmp
   redirect until EOF is a defect (#71; run 51481187008 was
   cancelled for exactly that). The parallel shard producers are
   the named exception: each writes its own per-shard file, its
   baseline tees live, and the watch loop echoes every shard's
   live tail to the job log each cycle beside the 60 s
   live-progress comment — no shard output is hidden until EOF. The mutmut step additionally
   PATCHes one live-progress issue comment every 60 s (created
   before the per-shard baselines, carrying per-shard
   restored-vs-fresh; cycle sleep is bounded to the next due
   patch/checkpoint/deadline, and a util sampler failure rejects
   by name) with a
   bounded output tail (last 2000 bytes, carriage returns split —
   mutmut's progress is one growing line, and an unbounded tail
   outgrows the comment and kills the run, as runs 51488269038
   and 51493250580 died near 75 mutants) and refuses to launch
   (`REJECT live-progress-unavailable`) if that comment cannot be
   posted first — no blind runs, live reading guaranteed before
   launch and verified advancing after it. The mutmut step also
   checkpoints `.mutmut-cache` (consistent sqlite snapshot plus a
   meta file carrying the hash of the mutated code, tests, the
   parallel template and both mutmut workflows) to its namespaced
   checkpoint branch every
   `checkpoint_interval_s` by elapsed time (default 300) from
   inside the run —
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
   on it (the `mutmut_timeout_s` dispatch input on
   mutmut-parallel.yml, honoured in the watch loop: final checkpoint,
   then stop; resume hash-mismatch/meta-invalid/missing/corrupt
   rejects by name —
   `REJECT checkpoint-resume-*` — and starts fresh, never silent;
   the final checkpoint is retried 3x and its own rc honoured, a
   lost final cache rejecting `checkpoint-lost final` (#265)).
   mutmut 2.5.1 is sequential (one mutant at a time, each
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
   fetches every shard checkpoint branch (checkpoints are
   namespaced `mutmut-checkpoint-<total>-<shard>` for every total,
   fetched by that name for every count — #139, the merge previously
   fetched the legacy name for every total != 32, so e.g. a 6-shard
   run's checkpoints were never found — so a different shard
   count can never overwrite them — a failed 32 attempt overwrote
   six final 16-shard checkpoints on 2026-12-24 — legacy 16-shard
   branches keep the un-namespaced name as an explicit fallback for
   shards=16 only; survivors post complete in byte-paginated
   comments,
   never truncated; a shard never pushes a
   missing/empty/0-mutant cache over a good checkpoint,
   `checkpoint-empty-cache`
   push skipped and recorded, after a baseline-failed shard did
   exactly that; every checkpoint path — shard cache input,
   staging dir, ckpt.err, checkpoint.skips, checkpoint.status —
   is parameterised by MUTMUT_CKPT_TMP, a test seam unset in
   production (default /tmp, production unchanged; restore and
   the shard lifecycle stay fixed /tmp, so a set root is only
   ever a test's per-process root) so the 8 parallel mutmut
   processes executing this shell and its tests on one runner
   never share fixed checkpoint paths:
   test_tpkg_tpkg_mut_03_complete raced on fixed /tmp/s9871
   (7/8 red in 8-way parallel, 2026-12-26) and now runs against
   a per-process root, pinned executable by
   test_mutmut287_ckpt_tmp_isolation (empty-cache skip and a
   valid cache copied from the root into staging, 8/8 green),
   validates its meta full schema
   (code hash, shard identity, run id/head/saved-at present and
   type-exact — shard an int, never true/3.0, the rest strings,
   `meta-field-type` by name — optional
   expected run id so branches
   overwritten by another sharded run reject instead of mixing;
   missing fields never default to expected;
   missing/meta-mismatch/corrupt shard rejects by name; the merge
   workflow shell itself is executed in
   test_mutmut_287_merge_workflow_shell_exact with stubbed git/gh:
   namespaced fetch, legacy fallback shards=16 only, meta/cache/
   missing guards and skipped/survivor/comment-rc verdicts exact,
   #287) and merges
   with exact accounting (mutmut_merge.py: identical non-status rows
   per mutant id or REJECT merge-schema-mismatch, MiscData
   baseline_time_elapsed and hash_of_tests are volatile per-runner
   progress excluded from identity while every other MiscData row
   must match exact (merge run 51808700259, #287), two real statuses
   REJECT merge-conflict, a real status in any shard wins over a
   lagging shard's untested row and untested with no real status
   anywhere is incomplete exact (shard 18 periodic cache, run
   51802487908: 583 untested rows, 567 with a real owner status
   elsewhere, exact untested=16), skipped in every shard is the
   uncovered-line class and an honest red, REJECT
   merge-skipped-all), posting the
   merged accounting and survivors; honest red on incomplete,
   skipped-all or
   survivors. TPKG-MUT-03 (#287) is build-time complete on those
   guards; its one remaining proof is exact merge accounting on a
   fresh current-head run, sequenced after the final mutmut proof
   (#207/#219 below): dispatch the merge with that final run as
   expected_run_id and every shard meta exact, no schema/missing
   reject — the survivor verdict itself belongs to #207. Mutation
   result (#71, terminal): 16-shard run
   51497339318 plus rerun 51508410397 of the six shards whose
   checkpoints a later 32-shard attempt overwrote (1,3,7,9,11,12),
   merged run 51514897917 with exact accounting — total 2776 =
   killed 1754 + survived 996 + timeout 19 + suspicious 7,
   untested 0, conflicts 0 (kill rate 63.2%). Every non-killed
   mutant is named with its class in docs/mutmut-survivors-71.md.
   That accounting is the #71 snapshot: the real-weakness classes
   were then worked as #99 (arithmetic), #100 (condition/boundary)
   and #101 (other-logic), all closed 2026-12-24 (details below);
   the classes filed cosmetic were re-triaged as #122
   (numeric-constant, closed 2026-12-24: 369 named = 95 already
   killed on re-apply against main 7a4b0e3 + 5 timeout-detected +
   244 killed by test_mutmut122_* exact assertions + 17 proven
   equivalent documented in the tests + 8 superseded by code
   change since #71 with analogous current behaviour pinned;
   method/ids artifact docs/mutmut-retriage-122-124.md),
   #123 (string-literal, closed 2026-12-24: 331 named = 65
   already killed on re-apply + 1 timeout-detected + 236 killed
   by test_mutmut123_* exact assertions (with #122 tests) + 2
   timeout-detected during verification (2144, 2145) + 2 proven equivalent
   (185, 2279) + 25 superseded by code change since #71 with
   analogous current behaviour pinned; artifact
   docs/mutmut-retriage-122-124.md) and #124 (output/exit-text,
   closed 2026-12-24: 73 named = 12 already killed on re-apply +
   13 killed by #122/#123 exact assertions + 46 killed by
   test_mutmut124_* exact output/flush assertions + 2 superseded
   by code change since #71 with current AUDIT-start output
   pinned exact; all 73 are machine-parsed protocol output
   (AUDIT/REJECT/OWNER/WATCH/DIAG/PROOF/CONTROL-CHECK/CLI lines
   and their flush behaviour), none cosmetic display; artifact
   docs/mutmut-retriage-122-124.md), because
   part of each is protocol, not display. Full fresh 4x8 rerun (#121, terminal 2026-12-24): template
   defaults, resume=false, run 51629316403 on main 71f03667,
   merge run 51639525067 exact accounting total 3708 = killed
   3217 + survived 487 + suspicious 4 + timeout 0, untested 0,
   conflicts 0, skipped_all 0 (kill rate 86.8%); every non-killed
   mutant named by class in docs/mutmut-survivors-121.md
   (condition/boundary 101 #166, arithmetic 40 #167, other-logic
   52 #168, numeric-constant 68 #169, string-literal 193 #170,
   output/exit-text 37 #171 — none filed cosmetic, prior
   re-triage proved these classes largely protocol).
   #166/#167/#168 closed 2026-12-24: every named mutant
   regenerated with mutmut 2.5.1 by line/index and re-applied
   against test_mutmut121_* exact assertions (red on mutated
   code, green on original) — #166: 101 = 85 killed + 2
   timeout-detected (1415, 2272) + 14 proven equivalent in test
   comments (503, 639, 663, 874, 1238, 1558, 2123, 2148, 2526,
   2646, 3114, 3292, 3335, 3339); #167: 40 = 38 killed + 2
   equivalent (1355, 3377); #168: 52 = 39 killed + 3
   timeout-detected (1434, 1683, 2273) + 10 equivalent (1566,
   2210, 2308, 2310, 2312, 2314, 2316, 2319, 2339, 2697).
   Regeneration showed a few class labels in the survivors doc
   name a neighbouring token (e.g. retry range(n)->range(n+1)
   filed condition/boundary); disposition is by the actual
   regenerated mutation, recorded in
   docs/mutmut-survivors-121.md follow-up. Terminal fresh 4x8
   rerun after the survivor kills (#188, #208 fold): run
   51681323692 on main `ba0a833d`, exact merge 51685169428:
   total 3723 = killed 3675 + survived 48 + suspicious 0 +
   timeout 0, untested 0, conflicts 0; the 48 survived are
   exactly the proven equivalents named in
   docs/mutmut-survivors-188.md, zero unexplained survivors.
   That accounting supersedes the #121 figures above as the
   current mutmut result; #121 remains the historical record of
   the queue it opened. Guard
   (#160) live-proven in that run: RAM 6-23% across groups,
   shard11 hang cleared by the 300 s group-kill cap, all groups
   all-visited. Tests rerun on that head: clean fixtures ok,
   parallel-plan/governance/tools/mutmut-grafana PASS, coverage
   gate PASS log_agent 1836/1843 = 99.62% (ratchet 99.55%),
   tests=93, eight targets then (targets=9 now, #208). Superseded attempts 51604536279 and
   51618541026 are recorded in the survivors doc, not counted.
   All-shipped fresh 4x8 rerun (#207/#219, 2026-12-25): run
   51786126378, `resume=false`, head `41b4610d`, universe 5602
   over all nine shipped files, terminal failure (survivors),
   live aggregate killed 5397 + survived 180 + suspicious 23 +
   timeout 0; shard 16's final checkpoint was lost (final
   `checkpoint_all` rc unchecked, Grafana prove exit before the
   terminal comment), so that run has no exact merge — both
   root defects fixed (final checkpoint retried 3x with rc
   honoured, terminal comment before Grafana ship/prove;
   `mutmut_merge.py` identity excludes `tested_against_hash`).
   The 196 non-killed cache rows are classified in
   docs/mutmut-survivors-207.md: 128 killed by
   `test_mutmut207_*` exact assertions (each re-applied locally,
   red by name; green on the original), 68 proven equivalent.
   Second fresh 4x8 rerun 51802487908 on main `0daa4340`:
   universe 5743 = killed 5609 + survived 104 + suspicious 14
   + timeout 0 + untested 16 exact from the checkpoint caches
   (merge 51808700259 schema-mismatch on per-runner
   `hash_of_tests` remedied in PR #322 with real-status
   precedence over lagging untested rows; group 2 runner
   shutdown exit 143 left the 16 untested to re-run). Its 118
   non-killed rows partition exact: 43 killed (35 by
   `test_mutmut207b_*`, 8 suspicious by first-batch tests),
   75 proven equivalent (docs/mutmut-survivors-207.md).
   Third fresh 4x8 rerun 51863358813 on main `eaeeefed`:
   universe 7373, terminal failure (survivors), exact merge
   51873195332 rejected merge-missing-shard 3/16/25/30
   (checkpoint shard-variable clobber, PR #360 root fix), so
   that run has no exact merge. Its 28 valid checkpoint
   caches partition visible survivors exact: 334 survived =
   governance_gate 208, log_agent 61, coverage_gate 39,
   mutmut_grafana 11, mutmut_merge 7, mutmut_config 4,
   mutmut_parallel_plan 2, validate_dispatch_inputs 1, plus
   1 truncated. Governance lane: 208 = 147 killed by
   `test_mutmut207c_*` exact assertions (each re-applied
   locally, red by name; green on the original) + 61 proven
   equivalent (docs/mutmut-survivors-207.md third batch);
   other files and missing-shard lines remain for parallel
   lanes and the next fresh run, never triaged away.
   #207/#219 close only on the next fresh 4x8 `resume=false`
   run whose exact merge shows killed + those equivalents =
   total, suspicious/timeout/untested/conflicts = 0.
   Third fresh 4x8 rerun 51863358813 on main `eaeeefed`:
   universe 7373, terminal failure 2026-12-26T00:46:32Z,
   visible survived 334 (governance 208, log_agent 61,
   coverage_gate 39, grafana 11, merge 7, config 4, plan 2,
   validate 1, truncated 1); exact merge 51873195332
   rejected merge-missing-shard 3/16/25/30
   meta-hash-mismatch, so no exact union exists. The 24
   survivors in mutmut_merge/mutmut_grafana/
   mutmut_parallel_plan/mutmut_config are classified in
   docs/mutmut-survivors-207.md third batch: 17 killed by
   test_mutmut207c_* exact tests, 7 equivalent constructs
   removed with no equivalent carried forward; live-log
   records 51863358813/51873195332 landed with that batch.
   Other files' survivors are parallel lanes; closing
   still needs the fresh settled-head proof above.
   Other-logic queue (#101, 69 named incl.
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
   exceeding configs by name (unknown/duplicate template keys,
   checkpoint interval outside 1..3600, total/runners/parallel above
   128/16/16 — #139; an invalid non-empty MUTMUT_SHARD likewise
   rejects `mutmut-shard-invalid` instead of owning every line, and
   each shard's baseline streams live through tee) and assigns
   contiguous shard blocks per
   runner (4x8 default: runner0 0-7 ... runner3 24-31; 1x6 and
   subset repairs are the same file with different numbers).
   Checkpoints stay namespaced `mutmut-checkpoint-<total>-<shard>`
   with the empty-cache guard; resume=false is fresh mutant
   execution and is the proof standard — a restored checkpoint never
   masquerades as fresh execution. Live-progress comment with
   per-core/RAM util is posted before launch or the run rejects.
   Per-shard guard (#160, from #121 run 51604536279: group0 died at
   ram=99% with no final comment, shard17 hung ~33 min on one
   mutant): each shard runs under `ulimit -v 3145728` (3 GiB;
   per-process bound only — 8 concurrent shards can still exhaust
   runner memory in aggregate) and the runner under a group-kill
   wrapper (pytest in its own session, process-group
   SIGTERM/SIGKILL at 300 s; `timeout` alone froze shard11 at
   mutant 2250 in run 51618541026 while a grandchild held the
   pipe); the live-progress comment states the guard.
2. **Runtime tests** (during the run): controls red by name, planted
   challenges/heartbeats in the source itself, exact-line,
   interleaving and accounting proof, the 900 s run. Runtime coverage
   means every behaviour in this plan exercised live; no unexercised
   path is claimed proven. Its denominator is pinned (#222): the 20
   RUNTIME_ITEMS in clean/coverage_gate.py (5 embedded runtime tests,
   9 controls, exact/interleaving/accounting 900 s,
   grafana-effective-permission, second-attempt-rerun,
   concurrency-lock, live-log-record, handoff-template); the numerator
   is items with committed run evidence in docs/runtime-coverage.json
   (run id + head per item, unknown/malformed evidence rejects by
   name); the coverage gate rejects below 90% (18/20) every build,
   so runtime coverage can never silently shrink by redefinition.
   Since #285 the evidence is verified gate-side against the
   GitHub API every build (CI and clean-audit fixtures pass
   GH_TOKEN; no token rejects runtime-evidence-unverified): each
   run must exist (runtime-evidence-run-missing), be completed,
   match the item class workflow path and conclusion in
   RUNTIME_SPEC (controls failure on clean-audit, handoff success
   on runner-handoff-120, the rest success on clean-audit;
   runtime-evidence-workflow-mismatch /
   runtime-evidence-conclusion-mismatch /
   runtime-evidence-not-completed), its head_sha must start with
   the committed head (runtime-evidence-head-mismatch), the head
   must be an ancestor of the current HEAD
   (runtime-evidence-head-not-ancestor: freshness means reachable
   from current main, never a diverged or foreign head), and one
   run cannot evidence two different controls
   (runtime-evidence-run-reused). Evidence refreshed truthfully
   2026-12-25: embedded runtime tests, stream-identity and
   live-log-record from run 51790914503 on head bda80145
   (success, live-log record committed), grafana-effective-
   permission from run 51784779471 on 5e828111; controls, 900 s,
   second-attempt, concurrency and handoff keep their verified
   ancestor heads until their own re-proof lanes land.

Neither type substitutes for the other.

