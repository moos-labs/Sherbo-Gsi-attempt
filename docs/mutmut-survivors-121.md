# Mutmut survivors — issue #121 fresh 4x8 terminal accounting

Fresh run 51629316403 (2026-12-24, template defaults 4 runners x 8 parallel, 32 shards, resume=false) on main 71f03667fcd4e16bfc85a67bf40ce3bb4c05483b; merge run 51639525067, code_hash 7a4163aa31b5b337d754928d1f995c2c15051b53b8fd7e2379da9e1e21ae0daf.
Exact accounting: total 3708 = killed 3217 + survived 487 + suspicious 4 + timeout 0; untested 0, conflicts 0, skipped_all 0. Kill rate 3217/3708 = 86.8% (86.9% counting suspicious as detected). Independently re-merged locally from all 32 checkpoint branches (every meta run 51629316403, head 71f03667, same code_hash) with mutmut_merge.py: identical accounting.

Guard live proof (#160): per-shard ulimit -v 3145728 + runner group-kill wrapper stated in every live-progress comment; RAM stayed 6-23% across groups (was 99% and group0 death in run 51604536279); shard11 hang cluster cleared by the 300 s group-kill cap (frozen at 2249/3708, then completed; group1 all visited 29664/29664). All four groups completed all visited.

Superseded attempts, not counted: run 51604536279 (head 0a73ef85, group0 OOM death, shard17 33-min hang; code changed by #157/#158/#159), run 51618541026 (head 7aa4c42d, shard11 pipe-holding grandchild freeze; code changed by #162/#164). Only run 51629316403 describes its head.

## Non-killed classes (491 = 487 survived + 4 suspicious)

Classification method: every non-killed mutant enumerated in one pass with mutmut 2.5.1 mutation functions (validated against the merged cache: 3708 mutants, line/index identity), classed by the actual mutation old=>new: number=numeric-constant; string/fstring=string-literal, or output/exit-text when the mutated line is inside a print() call (AST line ranges) or a flush=True keyword; comparison operators and and/or/not/in/is=condition/boundary; arithmetic operators=arithmetic; break/continue, statement-to-None and name-to-None=other-logic. Class counts sum to 491.

- condition/boundary: 101 (100 survived + 1 suspicious) — follow-up #166 (closed 2026-12-24, see follow-up below)
- arithmetic: 40 (39 survived + 1 suspicious) — follow-up #167 (closed 2026-12-24, see follow-up below)
- other-logic: 52 (51 survived + 1 suspicious) — follow-up #168 (closed 2026-12-24, see follow-up below)
- numeric-constant: 68 (68 survived + 0 suspicious) — follow-up #169
- string-literal: 193 (192 survived + 1 suspicious) — follow-up #170
- output/exit-text: 37 (37 survived + 0 suspicious) — follow-up #171

Every class is a labelled test-improvement issue (#166-#171): prior re-triage (#122/#123/#124) proved numeric/string/output survivors are largely protocol, not display, so none is filed cosmetic here; each named mutant must be killed by an exact/behaviour assertion or proven equivalent individually before its issue closes.

## Follow-up accounting — #169/#170/#171 closed 2026-12-24

Method: every named mutant regenerated with mutmut 2.5.1 by
line/index against current main, re-applied individually, and run
against the new test_mutmut121_* exact assertions (green on the
original, red by name on the mutated code). The actual regenerated
diff governed where a class label was offset (e.g. mutant 2202 is
and->or, mutants 100/101 mutate the following string literal).

- #169 numeric-constant — 68 named = 56 killed + 12 equivalent
  (392, 396, 400, 405 replace-count on count-verified anchors;
  1356 direct_n +=2 mod-3 equivalence; 1737 dispatch attempts
  (1,3); 2056 defect element value unread; 2118 report cap
  unreachable; 2197 structural cap once-only; 2315 echo_n init
  reset before use; 2570 interleave ratio zero-span unreachable;
  3378 diag- prefix suppression universe).
- #170 string-literal — 193 named = 178 killed + 15 equivalent
  (281, 288 falsy-default fullmatch; 909 strip charset; 1026 uid
  default fullmatch; 1696 ValueError text never surfaces; 2055
  defect element value unread; 2171, 2172, 2173 constructed
  heartbeat-gap dict kind/source unread; 2779 exempted default
  fullmatch; 2839, 2876 expected_seq key/get default cutoff;
  2998 timestamp-strip replacement; 3059 audit-result substring
  contains result-not-streamed; 3494 EXPECTED_RED none lookup).
- #171 output/exit-text — 37 named = 37 killed + 0 equivalent.

Equivalence proofs are recorded individually in the
test_mutmut121_* comments beside the assertions for their group.
No survivor in these three classes is left filed cosmetic.

## Every non-killed mutant by name (id, line, index, status, class, mutation, source line)

- mutant 1 L12 idx0 bad_survived [string-literal] `"push_url" => "XXpush_urlXX"` `GRAFANA_HOME = {"push_url": "https://logs-prod-039.grafana.net/loki/api/v1/push",`
- mutant 2 L12 idx1 bad_survived [string-literal] `"https://logs-prod-039.grafana.net/loki/api/v1/push" => "XXhttps://logs-prod-039.grafana.net/loki/api/v1/pushXX"` `GRAFANA_HOME = {"push_url": "https://logs-prod-039.grafana.net/loki/api/v1/push",`
- mutant 3 L13 idx0 bad_survived [string-literal] `"query_url" => "XXquery_urlXX"` `"query_url": "https://logs-prod-039.grafana.net/loki/api/v1/query_range",`
- mutant 4 L13 idx1 bad_survived [string-literal] `"https://logs-prod-039.grafana.net/loki/api/v1/query_range" => "XXhttps://logs-prod-039.grafana.net/loki/api/v1/query_rangeXX"` `"query_url": "https://logs-prod-039.grafana.net/loki/api/v1/query_range",`
- mutant 5 L14 idx0 bad_survived [string-literal] `"user_id" => "XXuser_idXX"` `"user_id": "1929518", "datasource_uid": "grafanacloud-logs"}`
- mutant 6 L14 idx1 bad_survived [string-literal] `"1929518" => "XX1929518XX"` `"user_id": "1929518", "datasource_uid": "grafanacloud-logs"}`
- mutant 7 L14 idx2 bad_survived [string-literal] `"datasource_uid" => "XXdatasource_uidXX"` `"user_id": "1929518", "datasource_uid": "grafanacloud-logs"}`
- mutant 9 L14 idx4 bad_survived [other-logic] `# #125: Grafana home is pinned (PLAN: pinkimpatiens2422/logs-prod-039); # the template carries it, validation rejects... => # #125: Grafana home is pinned (PLAN: pinkimpatiens2422/logs-prod-039); # the template carries it, validation rejects...` `"user_id": "1929518", "datasource_uid": "grafanacloud-logs"}`
- mutant 36 L28 idx2 bad_survived [condition/boundary] `path is None and os.environ.get("ATTEMPT_CONFIG_JSON") => path is None or os.environ.get("ATTEMPT_CONFIG_JSON")` `if path is None and os.environ.get("ATTEMPT_CONFIG_JSON"):`
- mutant 42 L36 idx2 bad_survived [condition/boundary] `path or os.environ.get("ATTEMPT_CONFIG", "attempt.config.json") => path and os.environ.get("ATTEMPT_CONFIG", "attempt.config.json")` `path = path or os.environ.get("ATTEMPT_CONFIG", "attempt.config.json")`
- mutant 43 L36 idx3 bad_survived [other-logic] `path = path or os.environ.get("ATTEMPT_CONFIG", "attempt.config.json") => path = None` `path = path or os.environ.get("ATTEMPT_CONFIG", "attempt.config.json")`
- mutant 48 L43 idx0 bad_survived [other-logic] `cfg = json.load(open(path)) => cfg = None` `cfg = json.load(open(path))`
- mutant 50 L48 idx0 bad_survived [string-literal] `"folder-readback" => "XXfolder-readbackXX"` `RUNTIME_TESTS = ("folder-readback", "heartbeat-liveness",`
- mutant 51 L48 idx1 bad_survived [string-literal] `"heartbeat-liveness" => "XXheartbeat-livenessXX"` `RUNTIME_TESTS = ("folder-readback", "heartbeat-liveness",`
- mutant 52 L55 idx0 bad_survived [other-logic] `out = {} => out = None` `out = {}`
- mutant 53 L57 idx0 bad_survived [string-literal] `"_comment" => "XX_commentXX"` `if k.startswith("_comment"):`
- mutant 54 L58 idx0 bad_survived [condition/boundary] `not => ` `if not (isinstance(v, str) or (isinstance(v, list)`
- mutant 56 L59 idx1 bad_survived [condition/boundary] `isinstance(v, list) and all(isinstance(x, str) for x in v) => isinstance(v, list) or all(isinstance(x, str) for x in v)` `and all(isinstance(x, str) for x in v))):`
- mutant 57 L60 idx0 bad_survived [string-literal] `"REJECT config-comment-shape" => "XXREJECT config-comment-shapeXX"` `raise RuntimeError("REJECT config-comment-shape")`
- mutant 58 L61 idx0 bad_survived [other-logic] `continue => break` `continue`
- mutant 59 L62 idx0 bad_survived [other-logic] `out[k] = _strip_comments(v) => out[k] = None` `out[k] = _strip_comments(v)`
- mutant 60 L68 idx0 bad_survived [string-literal] `"announced" => "XXannouncedXX"` `def runtime_test_lines(cfg, phase="announced"):`
- mutant 65 L76 idx1 bad_survived [other-logic] `_CRED_KEY = re.compile( r"^(token|secret|password|passwd|api_?key|private(_key)?|credential|auth)$" r"|_(token|secret... => _CRED_KEY = None` `r"|_(token|secret|password|passwd|api_?key|credential)$", re.I)`
- mutant 66 L77 idx0 bad_survived [string-literal] `"" => "XXXX"` `def _reject_credential_keys(node, prefix=""):`
- mutant 67 L80 idx0 bad_survived [string-literal] `f"{prefix}.{k}" => f"XX{prefix}.{k}XX"` `here = f"{prefix}.{k}" if prefix else k`
- mutant 68 L80 idx1 bad_survived [other-logic] `here = f"{prefix}.{k}" if prefix else k => here = None` `here = f"{prefix}.{k}" if prefix else k`
- mutant 69 L82 idx0 bad_survived [string-literal] `f"REJECT config-credential-key key={here}" => f"XXREJECT config-credential-key key={here}XX"` `raise RuntimeError(f"REJECT config-credential-key key={here}")`
- mutant 70 L86 idx0 bad_survived [string-literal] `f"{prefix}.{i}" => f"XX{prefix}.{i}XX"` `_reject_credential_keys(v, f"{prefix}.{i}")`
- mutant 71 L89 idx0 bad_survived [condition/boundary] `not => ` `if not isinstance(cfg, dict):`
- mutant 73 L91 idx0 bad_survived [other-logic] `cfg = _strip_comments(cfg) => cfg = None` `cfg = _strip_comments(cfg)`
- mutant 75 L96 idx0 bad_survived [arithmetic] `- => +` `unknown = set(cfg) - {"grafana", "sources", "inspection", "attempt", "runtime_tests"}`
- mutant 76 L96 idx1 bad_survived [string-literal] `"grafana" => "XXgrafanaXX"` `unknown = set(cfg) - {"grafana", "sources", "inspection", "attempt", "runtime_tests"}`
- mutant 77 L96 idx2 bad_survived [string-literal] `"sources" => "XXsourcesXX"` `unknown = set(cfg) - {"grafana", "sources", "inspection", "attempt", "runtime_tests"}`
- mutant 78 L96 idx3 bad_survived [string-literal] `"inspection" => "XXinspectionXX"` `unknown = set(cfg) - {"grafana", "sources", "inspection", "attempt", "runtime_tests"}`
- mutant 79 L96 idx4 bad_survived [string-literal] `"attempt" => "XXattemptXX"` `unknown = set(cfg) - {"grafana", "sources", "inspection", "attempt", "runtime_tests"}`
- mutant 80 L96 idx5 bad_survived [string-literal] `"runtime_tests" => "XXruntime_testsXX"` `unknown = set(cfg) - {"grafana", "sources", "inspection", "attempt", "runtime_tests"}`
- mutant 85 L99 idx2 bad_survived [other-logic] `attempt = cfg.get("attempt", "Sherbo-Gsi-attempt") => attempt = None` `attempt = cfg.get("attempt", "Sherbo-Gsi-attempt")`
- mutant 86 L100 idx0 bad_survived [condition/boundary] `not => ` `if not isinstance(attempt, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]*", attempt):`
- mutant 87 L100 idx1 bad_survived [condition/boundary] `not => ` `if not isinstance(attempt, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]*", attempt):`
- mutant 88 L100 idx2 bad_survived [string-literal] `r"[A-Za-z0-9][A-Za-z0-9 _.-]*" => r"XX[A-Za-z0-9][A-Za-z0-9 _.-]*XX"` `if not isinstance(attempt, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]*", attempt):`
- mutant 92 L102 idx1 bad_survived [other-logic] `grafana = cfg.get("grafana", {}) => grafana = None` `grafana = cfg.get("grafana", {})`
- mutant 93 L103 idx0 bad_survived [condition/boundary] `not => ` `if not isinstance(grafana, dict):`
- mutant 94 L104 idx0 bad_survived [string-literal] `"REJECT config-grafana-shape" => "XXREJECT config-grafana-shapeXX"` `raise RuntimeError("REJECT config-grafana-shape")`
- mutant 95 L105 idx0 bad_survived [arithmetic] `- => +` `g_unknown = set(grafana) - set(GRAFANA_HOME)`
- mutant 97 L108 idx0 bad_survived [string-literal] `f"REJECT config-grafana-unknown-key keys={sorted(g_unknown)}" => f"XXREJECT config-grafana-unknown-key keys={sorted(g_unknown)}XX"` `f"REJECT config-grafana-unknown-key keys={sorted(g_unknown)}")`
- mutant 98 L109 idx0 bad_survived [other-logic] `home = dict(GRAFANA_HOME, **grafana) => home = None` `home = dict(GRAFANA_HOME, **grafana)`
- mutant 99 L110 idx0 bad_survived [condition/boundary] `in => not in` `for field in ("push_url", "query_url", "user_id"):`
- mutant 100 L110 idx1 bad_survived [string-literal] `"push_url" => "XXpush_urlXX"` `for field in ("push_url", "query_url", "user_id"):`
- mutant 101 L110 idx2 bad_survived [string-literal] `"query_url" => "XXquery_urlXX"` `for field in ("push_url", "query_url", "user_id"):`
- mutant 102 L111 idx0 bad_survived [condition/boundary] `!= => ==` `if home[field] != GRAFANA_HOME[field]:`
- mutant 103 L113 idx0 bad_survived [string-literal] `f"REJECT config-grafana-home field={field} " => f"XXREJECT config-grafana-home field={field} XX"` `f"REJECT config-grafana-home field={field} "`
- mutant 104 L114 idx0 bad_survived [string-literal] `f"pinned={GRAFANA_HOME[field]}" => f"XXpinned={GRAFANA_HOME[field]}XX"` `f"pinned={GRAFANA_HOME[field]}")`
- mutant 105 L115 idx0 bad_survived [string-literal] `"datasource_uid" => "XXdatasource_uidXX"` `ds_uid = home["datasource_uid"]`
- mutant 106 L115 idx1 bad_survived [other-logic] `ds_uid = home["datasource_uid"] => ds_uid = None` `ds_uid = home["datasource_uid"]`
- mutant 107 L116 idx0 bad_survived [condition/boundary] `not => ` `if not isinstance(ds_uid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", ds_uid):`
- mutant 108 L116 idx1 bad_survived [condition/boundary] `not => ` `if not isinstance(ds_uid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", ds_uid):`
- mutant 109 L116 idx2 bad_survived [string-literal] `r"[A-Za-z0-9][A-Za-z0-9_.-]*" => r"XX[A-Za-z0-9][A-Za-z0-9_.-]*XX"` `if not isinstance(ds_uid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", ds_uid):`
- mutant 112 L118 idx0 bad_survived [string-literal] `"sources" => "XXsourcesXX"` `raw = cfg.get("sources")`
- mutant 113 L118 idx1 bad_survived [other-logic] `raw = cfg.get("sources") => raw = None` `raw = cfg.get("sources")`
- mutant 114 L119 idx0 bad_survived [condition/boundary] `not => ` `if not isinstance(raw, list) or not raw:`
- mutant 115 L119 idx1 bad_survived [condition/boundary] `not => ` `if not isinstance(raw, list) or not raw:`
- mutant 118 L121 idx0 bad_survived [other-logic] `sources, seen = [], set() => sources, seen = None` `sources, seen = [], set()`
- mutant 123 L125 idx0 bad_survived [condition/boundary] `not => ` `if not isinstance(item, dict) or set(item) - {"name", "plantable"}:`
- mutant 124 L125 idx1 bad_survived [arithmetic] `- => +` `if not isinstance(item, dict) or set(item) - {"name", "plantable"}:`
- mutant 125 L125 idx2 bad_survived [string-literal] `"name" => "XXnameXX"` `if not isinstance(item, dict) or set(item) - {"name", "plantable"}:`
- mutant 126 L125 idx3 bad_survived [string-literal] `"plantable" => "XXplantableXX"` `if not isinstance(item, dict) or set(item) - {"name", "plantable"}:`
- mutant 129 L127 idx0 bad_survived [string-literal] `"name" => "XXnameXX"` `name, plantable = item.get("name"), item.get("plantable", True)`
- mutant 132 L127 idx3 bad_survived [other-logic] `name, plantable = item.get("name"), item.get("plantable", True) => name, plantable = None` `name, plantable = item.get("name"), item.get("plantable", True)`
- mutant 133 L128 idx0 bad_survived [condition/boundary] `not => ` `if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]*", name):`
- mutant 134 L128 idx1 bad_survived [condition/boundary] `not => ` `if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]*", name):`
- mutant 135 L128 idx2 bad_survived [string-literal] `r"[A-Za-z0-9][A-Za-z0-9 _.-]*" => r"XX[A-Za-z0-9][A-Za-z0-9 _.-]*XX"` `if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]*", name):`
- mutant 138 L130 idx0 bad_survived [condition/boundary] `== => !=` `if name == AUDIT_SRC:`
- mutant 140 L132 idx0 bad_survived [condition/boundary] `in => not in` `if name in seen:`
- mutant 142 L134 idx0 bad_survived [condition/boundary] `not => ` `if not isinstance(plantable, bool):`
- mutant 144 L136 idx0 bad_survived [condition/boundary] `sources and plantable => sources or plantable` `if sources and plantable:`
- mutant 145 L141 idx0 bad_survived [string-literal] `f"REJECT config-source-plantable-secondary name={name}" => f"XXREJECT config-source-plantable-secondary name={name}XX"` `f"REJECT config-source-plantable-secondary name={name}")`
- mutant 146 L142 idx0 bad_survived [string-literal] `"name" => "XXnameXX"` `seen.add(name); sources.append({"name": name, "plantable": plantable})`
- mutant 149 L143 idx1 bad_survived [other-logic] `insp = cfg.get("inspection", {}) => insp = None` `insp = cfg.get("inspection", {})`
- mutant 150 L144 idx0 bad_survived [condition/boundary] `not => ` `if not isinstance(insp, dict) or set(insp) - {"challenge_gap_min_s", "challenge_gap_max_s"}:`
- mutant 151 L144 idx1 bad_survived [arithmetic] `- => +` `if not isinstance(insp, dict) or set(insp) - {"challenge_gap_min_s", "challenge_gap_max_s"}:`
- mutant 152 L144 idx2 bad_survived [string-literal] `"challenge_gap_min_s" => "XXchallenge_gap_min_sXX"` `if not isinstance(insp, dict) or set(insp) - {"challenge_gap_min_s", "challenge_gap_max_s"}:`
- mutant 153 L144 idx3 bad_survived [string-literal] `"challenge_gap_max_s" => "XXchallenge_gap_max_sXX"` `if not isinstance(insp, dict) or set(insp) - {"challenge_gap_min_s", "challenge_gap_max_s"}:`
- mutant 158 L146 idx2 bad_survived [other-logic] `lo = insp.get("challenge_gap_min_s", 60) => lo = None` `lo = insp.get("challenge_gap_min_s", 60); hi = insp.get("challenge_gap_max_s", 600)`
- mutant 161 L146 idx5 bad_survived [other-logic] `hi = insp.get("challenge_gap_max_s", 600) => hi = None` `lo = insp.get("challenge_gap_min_s", 60); hi = insp.get("challenge_gap_max_s", 600)`
- mutant 162 L148 idx0 bad_survived [condition/boundary] `not => ` `if not (type(lo) in (int, float) and type(hi) in (int, float)`
- mutant 163 L148 idx1 bad_survived [condition/boundary] `in => not in` `if not (type(lo) in (int, float) and type(hi) in (int, float)`
- mutant 164 L148 idx2 bad_survived [condition/boundary] `in => not in` `if not (type(lo) in (int, float) and type(hi) in (int, float)`
- mutant 165 L149 idx0 bad_survived [arithmetic] `% => /` `and lo % 1 == 0 and hi % 1 == 0 and 60 <= lo <= hi <= 600):`
- mutant 166 L149 idx1 bad_survived [numeric-constant] `1 => 2` `and lo % 1 == 0 and hi % 1 == 0 and 60 <= lo <= hi <= 600):`
- mutant 167 L149 idx2 bad_survived [condition/boundary] `== => !=` `and lo % 1 == 0 and hi % 1 == 0 and 60 <= lo <= hi <= 600):`
- mutant 168 L149 idx3 bad_survived [numeric-constant] `0 => 1` `and lo % 1 == 0 and hi % 1 == 0 and 60 <= lo <= hi <= 600):`
- mutant 169 L149 idx4 bad_survived [arithmetic] `% => /` `and lo % 1 == 0 and hi % 1 == 0 and 60 <= lo <= hi <= 600):`
- mutant 170 L149 idx5 bad_survived [numeric-constant] `1 => 2` `and lo % 1 == 0 and hi % 1 == 0 and 60 <= lo <= hi <= 600):`
- mutant 171 L149 idx6 bad_survived [condition/boundary] `== => !=` `and lo % 1 == 0 and hi % 1 == 0 and 60 <= lo <= hi <= 600):`
- mutant 172 L149 idx7 bad_survived [numeric-constant] `0 => 1` `and lo % 1 == 0 and hi % 1 == 0 and 60 <= lo <= hi <= 600):`
- mutant 173 L149 idx8 bad_survived [numeric-constant] `60 => 61` `and lo % 1 == 0 and hi % 1 == 0 and 60 <= lo <= hi <= 600):`
- mutant 174 L149 idx9 bad_survived [condition/boundary] `<= => <` `and lo % 1 == 0 and hi % 1 == 0 and 60 <= lo <= hi <= 600):`
- mutant 176 L149 idx11 bad_survived [condition/boundary] `<= => <` `and lo % 1 == 0 and hi % 1 == 0 and 60 <= lo <= hi <= 600):`
- mutant 180 L151 idx0 bad_survived [other-logic] `lo, hi = int(lo), int(hi) => lo, hi = None` `lo, hi = int(lo), int(hi)`
- mutant 182 L152 idx1 bad_survived [other-logic] `rt = cfg.get("runtime_tests", list(RUNTIME_TESTS)) => rt = None` `rt = cfg.get("runtime_tests", list(RUNTIME_TESTS))`
- mutant 183 L153 idx0 bad_survived [condition/boundary] `not => ` `if not isinstance(rt, list) or not rt:`
- mutant 184 L153 idx1 bad_survived [condition/boundary] `not => ` `if not isinstance(rt, list) or not rt:`
- mutant 185 L153 idx2 bad_survived [condition/boundary] `not isinstance(rt, list) or not rt => not isinstance(rt, list) and not rt` `if not isinstance(rt, list) or not rt:`
- mutant 186 L154 idx0 bad_survived [string-literal] `"REJECT config-runtime-tests-empty" => "XXREJECT config-runtime-tests-emptyXX"` `raise RuntimeError("REJECT config-runtime-tests-empty")`
- mutant 187 L155 idx0 bad_survived [other-logic] `names = [] => names = None` `names = []`
- mutant 188 L157 idx0 bad_survived [condition/boundary] `!= => ==` `if isinstance(item, dict) and set(item) != {"name"}:`
- mutant 189 L157 idx1 bad_survived [string-literal] `"name" => "XXnameXX"` `if isinstance(item, dict) and set(item) != {"name"}:`
- mutant 190 L157 idx2 bad_survived [condition/boundary] `isinstance(item, dict) and set(item) != {"name"} => isinstance(item, dict) or set(item) != {"name"}` `if isinstance(item, dict) and set(item) != {"name"}:`
- mutant 191 L158 idx0 bad_survived [string-literal] `f"REJECT config-runtime-test-shape item={item!r}" => f"XXREJECT config-runtime-test-shape item={item!r}XX"` `raise RuntimeError(f"REJECT config-runtime-test-shape item={item!r}")`
- mutant 192 L159 idx0 bad_survived [string-literal] `"name" => "XXnameXX"` `name = item.get("name") if isinstance(item, dict) else item`
- mutant 193 L159 idx1 bad_survived [other-logic] `name = item.get("name") if isinstance(item, dict) else item => name = None` `name = item.get("name") if isinstance(item, dict) else item`
- mutant 194 L160 idx0 bad_survived [condition/boundary] `not => ` `if name not in RUNTIME_TESTS or name in names:`
- mutant 195 L160 idx1 bad_survived [condition/boundary] `in => not in` `if name not in RUNTIME_TESTS or name in names:`
- mutant 197 L161 idx0 bad_survived [string-literal] `f"REJECT config-runtime-test name={name!r}" => f"XXREJECT config-runtime-test name={name!r}XX"` `raise RuntimeError(f"REJECT config-runtime-test name={name!r}")`
- mutant 198 L163 idx0 bad_survived [condition/boundary] `in => not in` `missing = [n for n in RUNTIME_TESTS if n not in names]`
- mutant 200 L166 idx0 bad_survived [string-literal] `',' => 'XX,XX'` `f"REJECT config-runtime-tests-missing missing={','.join(missing)}")`
- mutant 201 L166 idx1 bad_survived [string-literal] `f"REJECT config-runtime-tests-missing missing={','.join(missing)}" => f"XXREJECT config-runtime-tests-missing missing={','.join(missing)}XX"` `f"REJECT config-runtime-tests-missing missing={','.join(missing)}")`
- mutant 202 L167 idx0 bad_survived [string-literal] `"attempt" => "XXattemptXX"` `return {"attempt": attempt, "grafana": home, "sources": sources,`
- mutant 203 L167 idx1 bad_survived [string-literal] `"grafana" => "XXgrafanaXX"` `return {"attempt": attempt, "grafana": home, "sources": sources,`
- mutant 204 L167 idx2 bad_survived [string-literal] `"sources" => "XXsourcesXX"` `return {"attempt": attempt, "grafana": home, "sources": sources,`
- mutant 238 L196 idx1 bad_survived [condition/boundary] `>= => >` `target = 3 if dur >= 600 else 2 if dur >= 180 else 1`
- mutant 239 L196 idx2 bad_survived [numeric-constant] `600 => 601` `target = 3 if dur >= 600 else 2 if dur >= 180 else 1`
- mutant 240 L196 idx3 bad_survived [numeric-constant] `2 => 3` `target = 3 if dur >= 600 else 2 if dur >= 180 else 1`
- mutant 251 L198 idx3 bad_survived [numeric-constant] `1 => 2` `if v["control"] != "buffered" and 1 + lo * (target - 1) > dur - 30:`
- mutant 256 L198 idx8 bad_survived [condition/boundary] `> => >=` `if v["control"] != "buffered" and 1 + lo * (target - 1) > dur - 30:`
- mutant 258 L198 idx10 bad_survived [numeric-constant] `30 => 31` `if v["control"] != "buffered" and 1 + lo * (target - 1) > dur - 30:`
- mutant 260 L200 idx0 bad_survived [string-literal] `f"REJECT config-inspection-gaps-cannot-fit challenges={target} " => f"XXREJECT config-inspection-gaps-cannot-fit challenges={target} XX"` `f"REJECT config-inspection-gaps-cannot-fit challenges={target} "`
- mutant 261 L201 idx0 bad_survived [string-literal] `f"duration_s={dur} gap_min_s={lo}" => f"XXduration_s={dur} gap_min_s={lo}XX"` `f"duration_s={dur} gap_min_s={lo}")`
- mutant 281 L208 idx3 bad_survived [string-literal] `"" => "XXXX"` `if not re.fullmatch(r"[0-9a-f]{8,32}", v.get("nonce") or ""):`
- mutant 288 L210 idx3 bad_survived [string-literal] `"" => "XXXX"` `if not re.fullmatch(r"\d+", v.get("challenge_ts") or "") or int(v["challenge_ts"]) < 10**15:`
- mutant 304 L216 idx0 bad_survived [other-logic] `# under a control dispatch must not arm control behaviour (#35) CONFIG = load_config() => # under a control dispatch must not arm control behaviour (#35) CONFIG = None` `CONFIG = load_config()`
- mutant 309 L219 idx2 bad_survived [condition/boundary] `os.environ.get(_var) and os.environ[_var] != CONFIG["grafana"][_field] => os.environ.get(_var) or os.environ[_var] != CONFIG["grafana"][_field]` `if os.environ.get(_var) and os.environ[_var] != CONFIG["grafana"][_field]:`
- mutant 311 L222 idx0 bad_survived [string-literal] `"grafana" => "XXgrafanaXX"` `PUSH = CONFIG["grafana"]["push_url"]`
- mutant 312 L222 idx1 bad_survived [string-literal] `"push_url" => "XXpush_urlXX"` `PUSH = CONFIG["grafana"]["push_url"]`
- mutant 314 L223 idx0 bad_survived [string-literal] `"grafana" => "XXgrafanaXX"` `QUERY = CONFIG["grafana"]["query_url"]`
- mutant 315 L223 idx1 bad_survived [string-literal] `"query_url" => "XXquery_urlXX"` `QUERY = CONFIG["grafana"]["query_url"]`
- mutant 317 L224 idx0 bad_survived [string-literal] `"grafana" => "XXgrafanaXX"` `UID = CONFIG["grafana"]["user_id"]`
- mutant 318 L224 idx1 bad_survived [string-literal] `"user_id" => "XXuser_idXX"` `UID = CONFIG["grafana"]["user_id"]`
- mutant 320 L225 idx0 bad_survived [string-literal] `"sources" => "XXsourcesXX"` `SOURCES = CONFIG["sources"]`
- mutant 321 L225 idx1 bad_survived [other-logic] `SOURCES = CONFIG["sources"] => SOURCES = None` `SOURCES = CONFIG["sources"]`
- mutant 322 L226 idx0 bad_survived [numeric-constant] `0 => 1` `SRC = SOURCES[0]["name"]  # primary: tee/prove job-log accounting, as proven`
- mutant 323 L226 idx1 bad_survived [string-literal] `"name" => "XXnameXX"` `SRC = SOURCES[0]["name"]  # primary: tee/prove job-log accounting, as proven`
- mutant 325 L227 idx0 bad_survived [string-literal] `"attempt" => "XXattemptXX"` `ATTEMPT = CONFIG["attempt"]`
- mutant 343 L256 idx1 bad_survived [string-literal] `"1c182715-3980-44e4-88f8-c2005e941557" => "XX1c182715-3980-44e4-88f8-c2005e941557XX"` `"clean-log-write": ("1c182715-3980-44e4-88f8-c2005e941557",`
- mutant 345 L258 idx1 bad_survived [string-literal] `"83d4d805-3856-401b-a8ae-ea9e8a0dc858" => "XX83d4d805-3856-401b-a8ae-ea9e8a0dc858XX"` `"clean-log-read": ("83d4d805-3856-401b-a8ae-ea9e8a0dc858",`
- mutant 349 L261 idx1 bad_survived [string-literal] `"35cea444-0b22-4319-9039-424e00be6668" => "XX35cea444-0b22-4319-9039-424e00be6668XX"` `"clean-owner-write": ("35cea444-0b22-4319-9039-424e00be6668",`
- mutant 350 L264 idx0 bad_survived [numeric-constant] `14 => 15` `RETENTION_FLOOR_DAYS = 14  # Grafana Cloud free-tier floor; live value read back`
- mutant 372 L285 idx0 bad_survived [string-literal] `f"REJECT runner-audit-workflow-drift anchor={a.strip()!r}" => f"XXREJECT runner-audit-workflow-drift anchor={a.strip()!r}XX"` `raise RuntimeError(f"REJECT runner-audit-workflow-drift anchor={a.strip()!r}")`
- mutant 377 L288 idx0 bad_survived [string-literal] `"REJECT runner-audit-workflow-drift anchor=attempt-config-env" => "XXREJECT runner-audit-workflow-drift anchor=attempt-config-envXX"` `raise RuntimeError("REJECT runner-audit-workflow-drift anchor=attempt-config-env")`
- mutant 385 L294 idx0 bad_survived [string-literal] `"REJECT runner-audit-workflow-drift anchor=run-id" => "XXREJECT runner-audit-workflow-drift anchor=run-idXX"` `raise RuntimeError("REJECT runner-audit-workflow-drift anchor=run-id")`
- mutant 392 L296 idx2 bad_survived [numeric-constant] `1 => 2` `out = audit_workflow.replace("name: clean-audit\n", f"name: runner-{slug}\n", 1)`
- mutant 396 L297 idx2 bad_survived [numeric-constant] `1 => 2` `out = out.replace(anchors[1], "", 1)  # dispatch-only, no push trigger`
- mutant 400 L298 idx2 bad_survived [numeric-constant] `1 => 2` `out = out.replace(anchors[2], "", 1)  # config pinned, not an input`
- mutant 405 L300 idx3 bad_survived [numeric-constant] `1 => 2` `out = out.replace(anchors[3], f"group: attempt-{conf['attempt']}", 1)`
- mutant 503 L353 idx0 bad_survived [condition/boundary] `in => not in` `for attempt in range(5):  # bounded retry, idempotent GET only (#134)`
- mutant 513 L361 idx3 bad_survived [numeric-constant] `4 => 5` `if method != "GET" or attempt == 4:`
- mutant 515 L363 idx0 bad_survived [numeric-constant] `0.5 => 1.5` `time.sleep(0.5 * (attempt + 1))`
- mutant 516 L363 idx1 bad_survived [arithmetic] `* => /` `time.sleep(0.5 * (attempt + 1))`
- mutant 518 L363 idx3 bad_survived [numeric-constant] `1 => 2` `time.sleep(0.5 * (attempt + 1))`
- mutant 639 L436 idx0 bad_survived [condition/boundary] `False => True` `if isinstance(back, dict) else False`
- mutant 663 L451 idx0 bad_survived [condition/boundary] `in => not in` `for attempt in range(5):  # bounded retry, GET only (#134)`
- mutant 671 L459 idx3 bad_survived [numeric-constant] `4 => 5` `if method != "GET" or attempt == 4:`
- mutant 673 L461 idx0 bad_survived [numeric-constant] `0.5 => 1.5` `time.sleep(0.5 * (attempt + 1))`
- mutant 674 L461 idx1 bad_survived [arithmetic] `* => /` `time.sleep(0.5 * (attempt + 1))`
- mutant 676 L461 idx3 bad_survived [numeric-constant] `1 => 2` `time.sleep(0.5 * (attempt + 1))`
- mutant 677 L469 idx0 bad_survived [string-literal] `'grafanacloud_logs_instance_limits{limit_name="retention_period",' => 'XXgrafanacloud_logs_instance_limits{limit_name="retention_period",XX'` `'grafanacloud_logs_instance_limits{limit_name="retention_period",'`
- mutant 678 L470 idx0 bad_survived [string-literal] `f'stack_id="{GRAFANA_STACK_ID}"}}' => f'XXstack_id="{GRAFANA_STACK_ID}"}}XX'` `f'stack_id="{GRAFANA_STACK_ID}"}}')`
- mutant 679 L470 idx1 bad_survived [other-logic] `q = urllib.parse.quote( 'grafanacloud_logs_instance_limits{limit_name="retention_period",' f'stack_id="{GRAFANA_STACK... => q = None` `f'stack_id="{GRAFANA_STACK_ID}"}}')`
- mutant 682 L472 idx0 bad_survived [string-literal] `f"/api/v1/query?query={q}" => f"XX/api/v1/query?query={q}XX"` `f"/api/v1/query?query={q}")`
- mutant 689 L474 idx2 bad_survived [condition/boundary] `code == 200 and isinstance(data, dict) => code == 200 or isinstance(data, dict)` `if code == 200 and isinstance(data, dict) else None`
- mutant 694 L475 idx3 bad_survived [condition/boundary] `not result or len(result) != 1 => not result and len(result) != 1` `if not result or len(result) != 1:`
- mutant 695 L476 idx0 bad_survived [string-literal] `f"REJECT retention-unreadable http={code}" => f"XXREJECT retention-unreadable http={code}XX"` `raise RuntimeError(f"REJECT retention-unreadable http={code}")`
- mutant 706 L480 idx0 bad_survived [string-literal] `"REJECT retention-unreadable shape=bad-value" => "XXREJECT retention-unreadable shape=bad-valueXX"` `raise RuntimeError("REJECT retention-unreadable shape=bad-value")`
- mutant 707 L481 idx0 bad_survived [condition/boundary] `< => <=` `if days < RETENTION_FLOOR_DAYS:`
- mutant 708 L482 idx0 bad_survived [string-literal] `f"REJECT retention-below-floor days={days} " => f"XXREJECT retention-below-floor days={days} XX"` `raise RuntimeError(f"REJECT retention-below-floor days={days} "`
- mutant 709 L483 idx0 bad_survived [string-literal] `f"floor={RETENTION_FLOOR_DAYS}" => f"XXfloor={RETENTION_FLOOR_DAYS}XX"` `f"floor={RETENTION_FLOOR_DAYS}")`
- mutant 720 L491 idx0 bad_survived [string-literal] `f"REJECT folder-permissions-mismatch uid={uid} " => f"XXREJECT folder-permissions-mismatch uid={uid} XX"` `raise RuntimeError(f"REJECT folder-permissions-mismatch uid={uid} "`
- mutant 721 L492 idx0 bad_survived [string-literal] `'hasAcl' => 'XXhasAclXX'` `f"hasAcl={back.get('hasAcl')} "`
- mutant 722 L492 idx1 bad_survived [string-literal] `f"hasAcl={back.get('hasAcl')} " => f"XXhasAcl={back.get('hasAcl')} XX"` `f"hasAcl={back.get('hasAcl')} "`
- mutant 723 L493 idx0 bad_survived [string-literal] `'canAdmin' => 'XXcanAdminXX'` `f"canAdmin={back.get('canAdmin')} "`
- mutant 724 L493 idx1 bad_survived [string-literal] `f"canAdmin={back.get('canAdmin')} " => f"XXcanAdmin={back.get('canAdmin')} XX"` `f"canAdmin={back.get('canAdmin')} "`
- mutant 725 L494 idx0 bad_survived [string-literal] `'canEdit' => 'XXcanEditXX'` `f"canEdit={back.get('canEdit')}")`
- mutant 726 L494 idx1 bad_survived [string-literal] `f"canEdit={back.get('canEdit')}" => f"XXcanEdit={back.get('canEdit')}XX"` `f"canEdit={back.get('canEdit')}")`
- mutant 728 L504 idx0 bad_survived [string-literal] `"REJECT grafana-audit-token-missing " => "XXREJECT grafana-audit-token-missing XX"` `raise RuntimeError("REJECT grafana-audit-token-missing "`
- mutant 744 L516 idx0 bad_survived [string-literal] `f"REJECT grafana-policy-http status={status}" => f"XXREJECT grafana-policy-http status={status}XX"` `raise RuntimeError(f"REJECT grafana-policy-http status={status}")`
- mutant 750 L519 idx0 bad_survived [string-literal] `"REJECT grafana-policy-set " => "XXREJECT grafana-policy-set XX"` `raise RuntimeError("REJECT grafana-policy-set "`
- mutant 751 L520 idx0 bad_survived [condition/boundary] `in => not in` `f"got={sorted(str(n) for n in by_name)}")`
- mutant 755 L524 idx0 bad_survived [string-literal] `f"REJECT grafana-policy-id name={name}" => f"XXREJECT grafana-policy-id name={name}XX"` `raise RuntimeError(f"REJECT grafana-policy-id name={name}")`
- mutant 759 L526 idx0 bad_survived [string-literal] `f"REJECT grafana-policy-scopes name={name} " => f"XXREJECT grafana-policy-scopes name={name} XX"` `raise RuntimeError(f"REJECT grafana-policy-scopes name={name} "`
- mutant 760 L527 idx0 bad_survived [string-literal] `'scopes' => 'XXscopesXX'` `f"scopes={p.get('scopes')!r}")`
- mutant 761 L527 idx1 bad_survived [string-literal] `f"scopes={p.get('scopes')!r}" => f"XXscopes={p.get('scopes')!r}XX"` `f"scopes={p.get('scopes')!r}")`
- mutant 777 L531 idx3 bad_survived [condition/boundary] `p.get("status") != "active" or len(realms) != 1 \ or realms[0].get("type") != "stack" \ or str(realms[0].get("identif... => p.get("status") != "active" and len(realms) != 1 \ or realms[0].get("type") != "stack" \ or str(realms[0].get("identi...` `or str(realms[0].get("identifier")) != GRAFANA_STACK_ID:`
- mutant 778 L532 idx0 bad_survived [string-literal] `f"REJECT grafana-policy-realm name={name}" => f"XXREJECT grafana-policy-realm name={name}XX"` `raise RuntimeError(f"REJECT grafana-policy-realm name={name}")`
- mutant 796 L538 idx0 bad_survived [string-literal] `f"REJECT grafana-policy-selector name={name}" => f"XXREJECT grafana-policy-selector name={name}XX"` `raise RuntimeError(f"REJECT grafana-policy-selector name={name}")`
- mutant 799 L540 idx0 bad_survived [string-literal] `"GET" => "XXGETXX"` `code, me = http("GET", "/api/user")`
- mutant 808 L543 idx0 bad_survived [string-literal] `"isGrafanaAdmin" => "XXisGrafanaAdminXX"` `or me.get("isGrafanaAdmin"):`
- mutant 809 L543 idx1 bad_survived [condition/boundary] `code != 200 or not isinstance(me, dict) \ or me.get("name") != "gsi-attempt-folder" \ or me.get("isGrafanaAdmin") => code != 200 and not isinstance(me, dict) \ or me.get("name") != "gsi-attempt-folder" \ or me.get("isGrafanaAdmin")` `or me.get("isGrafanaAdmin"):`
- mutant 810 L544 idx0 bad_survived [string-literal] `f"REJECT folder-token-wrong-identity http={code}" => f"XXREJECT folder-token-wrong-identity http={code}XX"` `raise RuntimeError(f"REJECT folder-token-wrong-identity http={code}")`
- mutant 811 L545 idx0 bad_survived [string-literal] `"GET" => "XXGETXX"` `code, ds = http("GET", f"/api/datasources/uid/{ds_uid}")`
- mutant 822 L547 idx3 bad_survived [condition/boundary] `code != 200 or not isinstance(ds, dict) or ds.get("uid") != ds_uid \ or ds.get("type") != "loki" => code != 200 and not isinstance(ds, dict) or ds.get("uid") != ds_uid \ or ds.get("type") != "loki"` `or ds.get("type") != "loki":`
- mutant 823 L548 idx0 bad_survived [string-literal] `f"REJECT datasource-uid-unverified uid={ds_uid} " => f"XXREJECT datasource-uid-unverified uid={ds_uid} XX"` `raise RuntimeError(f"REJECT datasource-uid-unverified uid={ds_uid} "`
- mutant 824 L549 idx0 bad_survived [string-literal] `f"http={code}" => f"XXhttp={code}XX"` `f"http={code}")`
- mutant 826 L551 idx0 bad_survived [string-literal] `"GET" => "XXGETXX"` `code, folders = http("GET", "/api/folders")`
- mutant 833 L553 idx2 bad_survived [condition/boundary] `code == 200 and isinstance(folders, list) => code == 200 or isinstance(folders, list)` `if code == 200 and isinstance(folders, list) else []`
- mutant 837 L555 idx0 bad_survived [string-literal] `f"REJECT folder-duplicate title={attempt} " => f"XXREJECT folder-duplicate title={attempt} XX"` `raise RuntimeError(f"REJECT folder-duplicate title={attempt} "`
- mutant 838 L556 idx0 bad_survived [string-literal] `f"count={len(mine)}" => f"XXcount={len(mine)}XX"` `f"count={len(mine)}")`
- mutant 842 L558 idx0 bad_survived [string-literal] `"GET" => "XXGETXX"` `code, back = http("GET", f"/api/folders/{uid}")`
- mutant 851 L559 idx6 bad_survived [condition/boundary] `code != 200 or back.get("uid") != uid or back.get("title") != attempt => code != 200 and back.get("uid") != uid or back.get("title") != attempt` `if code != 200 or back.get("uid") != uid or back.get("title") != attempt:`
- mutant 852 L560 idx0 bad_survived [string-literal] `f"REJECT folder-readback-mismatch uid={uid} " => f"XXREJECT folder-readback-mismatch uid={uid} XX"` `raise RuntimeError(f"REJECT folder-readback-mismatch uid={uid} "`
- mutant 853 L561 idx0 bad_survived [string-literal] `f"http={code}" => f"XXhttp={code}XX"` `f"http={code}")`
- mutant 855 L564 idx0 bad_survived [string-literal] `"GET" => "XXGETXX"` `code, back = http("GET", f"/api/dashboards/uid/{dash_uid}")`
- mutant 874 L568 idx4 bad_survived [condition/boundary] `code != 200 or meta.get("folderUid") != uid \ or dash.get("uid") != dash_uid or dash.get("title") != attempt => code != 200 and meta.get("folderUid") != uid \ or dash.get("uid") != dash_uid or dash.get("title") != attempt` `or dash.get("uid") != dash_uid or dash.get("title") != attempt:`
- mutant 875 L569 idx0 bad_survived [string-literal] `f"REJECT dashboard-readback-mismatch " => f"XXREJECT dashboard-readback-mismatch XX"` `raise RuntimeError(f"REJECT dashboard-readback-mismatch "`
- mutant 876 L570 idx0 bad_survived [string-literal] `f"uid={dash_uid} http={code}" => f"XXuid={dash_uid} http={code}XX"` `f"uid={dash_uid} http={code}")`
- mutant 884 L572 idx0 bad_survived [string-literal] `"REJECT dashboard-permissions-mismatch " => "XXREJECT dashboard-permissions-mismatch XX"` `raise RuntimeError("REJECT dashboard-permissions-mismatch "`
- mutant 885 L573 idx0 bad_survived [string-literal] `'canAdmin' => 'XXcanAdminXX'` `f"canAdmin={meta.get('canAdmin')} "`
- mutant 886 L573 idx1 bad_survived [string-literal] `f"canAdmin={meta.get('canAdmin')} " => f"XXcanAdmin={meta.get('canAdmin')} XX"` `f"canAdmin={meta.get('canAdmin')} "`
- mutant 887 L574 idx0 bad_survived [string-literal] `'canEdit' => 'XXcanEditXX'` `f"canEdit={meta.get('canEdit')}")`
- mutant 888 L574 idx1 bad_survived [string-literal] `f"canEdit={meta.get('canEdit')}" => f"XXcanEdit={meta.get('canEdit')}XX"` `f"canEdit={meta.get('canEdit')}")`
- mutant 889 L575 idx0 bad_survived [string-literal] `"GET" => "XXGETXX"` `code, alerts = http("GET", "/api/v1/provisioning/alert-rules")`
- mutant 896 L577 idx0 bad_survived [string-literal] `f"REJECT alert-rules-unexpected http={code} " => f"XXREJECT alert-rules-unexpected http={code} XX"` `raise RuntimeError(f"REJECT alert-rules-unexpected http={code} "`
- mutant 897 L578 idx0 bad_survived [string-literal] `'?' => 'XX?XX'` `f"count={len(alerts) if isinstance(alerts, list) else '?'}")`
- mutant 898 L578 idx1 bad_survived [string-literal] `f"count={len(alerts) if isinstance(alerts, list) else '?'}" => f"XXcount={len(alerts) if isinstance(alerts, list) else '?'}XX"` `f"count={len(alerts) if isinstance(alerts, list) else '?'}")`
- mutant 904 L581 idx1 bad_survived [string-literal] `"dashboard_uid" => "XXdashboard_uidXX"` `"folder_uid": uid, "dashboard_uid": dash_uid,`
- mutant 909 L585 idx2 bad_survived [string-literal] `"-" => "XX-XX"` `slug = re.sub(r"[^a-z0-9-]", "-", attempt.lower()).strip("-")`
- mutant 925 L602 idx0 bad_survived [string-literal] `"/" => "XX/XX"` `if url.rstrip("/") != GRAFANA_STACK_URL:`
- mutant 1006 L647 idx0 bad_survived [condition/boundary] `>= => >` `if mine or time.monotonic() >= deadline:`
- mutant 1007 L647 idx1 bad_survived [condition/boundary] `mine or time.monotonic() >= deadline => mine and time.monotonic() >= deadline` `if mine or time.monotonic() >= deadline:`
- mutant 1026 L661 idx2 bad_survived [string-literal] `"" => "XXXX"` `m = re.fullmatch(r"service-account:(\d+)", str(me.get("uid") or ""))`
- mutant 1059 L674 idx2 bad_survived [condition/boundary] `code != 200 or back.get("uid") != uid \ or back.get("title") != attempt => code != 200 and back.get("uid") != uid \ or back.get("title") != attempt` `or back.get("title") != attempt:`
- mutant 1098 L691 idx1 bad_survived [condition/boundary] `< => <=` `if not isinstance(version, int) or version < 0:`
- mutant 1099 L691 idx2 bad_survived [numeric-constant] `0 => 1` `if not isinstance(version, int) or version < 0:`
- mutant 1101 L692 idx0 bad_survived [string-literal] `"REJECT dashboard-version-unreadable " => "XXREJECT dashboard-version-unreadable XX"` `raise RuntimeError("REJECT dashboard-version-unreadable "`
- mutant 1102 L693 idx0 bad_survived [string-literal] `f"uid={dash_uid}" => f"XXuid={dash_uid}XX"` `f"uid={dash_uid}")`
- mutant 1107 L697 idx0 bad_survived [string-literal] `f"REJECT dashboard-read-failed uid={dash_uid} " => f"XXREJECT dashboard-read-failed uid={dash_uid} XX"` `raise RuntimeError(f"REJECT dashboard-read-failed uid={dash_uid} "`
- mutant 1108 L698 idx0 bad_survived [string-literal] `f"http={code}" => f"XXhttp={code}XX"` `f"http={code}")`
- mutant 1182 L726 idx0 bad_survived [string-literal] `"REJECT dashboard-permissions-mismatch " => "XXREJECT dashboard-permissions-mismatch XX"` `raise RuntimeError("REJECT dashboard-permissions-mismatch "`
- mutant 1183 L727 idx0 bad_survived [string-literal] `'canAdmin' => 'XXcanAdminXX'` `f"canAdmin={meta.get('canAdmin')} "`
- mutant 1184 L727 idx1 bad_survived [string-literal] `f"canAdmin={meta.get('canAdmin')} " => f"XXcanAdmin={meta.get('canAdmin')} XX"` `f"canAdmin={meta.get('canAdmin')} "`
- mutant 1185 L728 idx0 bad_survived [string-literal] `'canEdit' => 'XXcanEditXX'` `f"canEdit={meta.get('canEdit')}")`
- mutant 1186 L728 idx1 bad_survived [string-literal] `f"canEdit={meta.get('canEdit')}" => f"XXcanEdit={meta.get('canEdit')}XX"` `f"canEdit={meta.get('canEdit')}")`
- mutant 1238 L787 idx0 bad_survived [condition/boundary] `in => not in` `for a in range(3):`
- mutant 1349 L885 idx4 bad_survived [numeric-constant] `0 => 1` `n = pushed = 0; buf = []; direct_buf = []; direct_n = 0`
- mutant 1354 L895 idx0 bad_survived [arithmetic] `+= => =` `direct_n += 1`
- mutant 1355 L895 idx1 bad_survived [arithmetic] `+= => -=` `direct_n += 1`
- mutant 1356 L895 idx2 bad_survived [numeric-constant] `1 => 2` `direct_n += 1`
- mutant 1357 L896 idx0 bad_survived [condition/boundary] `== => !=` `if control == "lossy" and direct_n % 3 == 0:`
- mutant 1358 L896 idx1 bad_survived [string-literal] `"lossy" => "XXlossyXX"` `if control == "lossy" and direct_n % 3 == 0:`
- mutant 1359 L896 idx2 bad_survived [arithmetic] `% => /` `if control == "lossy" and direct_n % 3 == 0:`
- mutant 1360 L896 idx3 bad_survived [numeric-constant] `3 => 4` `if control == "lossy" and direct_n % 3 == 0:`
- mutant 1361 L896 idx4 bad_survived [condition/boundary] `== => !=` `if control == "lossy" and direct_n % 3 == 0:`
- mutant 1362 L896 idx5 bad_survived [numeric-constant] `0 => 1` `if control == "lossy" and direct_n % 3 == 0:`
- mutant 1363 L896 idx6 bad_survived [condition/boundary] `control == "lossy" and direct_n % 3 == 0 => control == "lossy" or direct_n % 3 == 0` `if control == "lossy" and direct_n % 3 == 0:`
- mutant 1369 L905 idx0 bad_survived [arithmetic] `* => /` `f"run={RUN} mono={int(time.monotonic() * 1000)}")`
- mutant 1370 L905 idx1 bad_survived [numeric-constant] `1000 => 1001` `f"run={RUN} mono={int(time.monotonic() * 1000)}")`
- mutant 1371 L905 idx2 bad_survived [string-literal] `f"run={RUN} mono={int(time.monotonic() * 1000)}" => f"XXrun={RUN} mono={int(time.monotonic() * 1000)}XX"` `f"run={RUN} mono={int(time.monotonic() * 1000)}")`
- mutant 1415 L940 idx0 bad_survived [condition/boundary] `not => ` `while not stop.wait(max(0, deadline - time.monotonic())):`
- mutant 1420 L943 idx0 bad_survived [condition/boundary] `True => False` `beat_once(periodic=True)`
- mutant 1434 L972 idx0 bad_survived [other-logic] `break => continue` `break`
- mutant 1439 L985 idx0 bad_survived [string-literal] `f"REJECT heartbeat-failed: {e}" => f"XXREJECT heartbeat-failed: {e}XX"` `raise RuntimeError(f"REJECT heartbeat-failed: {e}")`
- mutant 1512 L1058 idx3 bad_survived [condition/boundary] `not => ` `stale = not hb or max_gap > bound_s or (tail is not None and tail > bound_s)`
- mutant 1537 L1073 idx1 bad_survived [condition/boundary] `> => >=` `if age is None or age > bound_s:`
- mutant 1540 L1074 idx1 bad_survived [output/exit-text] `f"REJECT heartbeat-stale source={src['name']} phase={phase} " => f"XXREJECT heartbeat-stale source={src['name']} phase={phase} XX"` `print(f"REJECT heartbeat-stale source={src['name']} phase={phase} "`
- mutant 1541 L1075 idx0 bad_survived [condition/boundary] `is => is not` `f"age_s={age if age is None else round(age, 1)} bound_s={bound_s} "`
- mutant 1542 L1075 idx1 bad_survived [numeric-constant] `1 => 2` `f"age_s={age if age is None else round(age, 1)} bound_s={bound_s} "`
- mutant 1543 L1075 idx2 bad_survived [output/exit-text] `f"age_s={age if age is None else round(age, 1)} bound_s={bound_s} " => f"XXage_s={age if age is None else round(age, 1)} bound_s={bound_s} XX"` `f"age_s={age if age is None else round(age, 1)} bound_s={bound_s} "`
- mutant 1544 L1076 idx0 bad_survived [output/exit-text] `f"control={control}" => f"XXcontrol={control}XX"` `f"control={control}", flush=True)`
- mutant 1545 L1076 idx1 bad_survived [output/exit-text] `True => False` `f"control={control}", flush=True)`
- mutant 1558 L1086 idx0 bad_survived [condition/boundary] `< => <=` `while len(times) < target and t <= dur - 30:`
- mutant 1566 L1089 idx1 bad_survived [other-logic] `break => continue` `if not left: break`
- mutant 1676 L1166 idx0 bad_survived [condition/boundary] `< => <=` `while time.time() < deadline:`
- mutant 1680 L1169 idx0 ok_suspicious [string-literal] `f"ANSWER nonce={nonce}" => f"XXANSWER nonce={nonce}XX"` `if f"ANSWER nonce={nonce}" in v[1]]`
- mutant 1681 L1169 idx1 ok_suspicious [condition/boundary] `in => not in` `if f"ANSWER nonce={nonce}" in v[1]]`
- mutant 1683 L1169 idx3 ok_suspicious [other-logic] `ans = [v[1] for v in query(AUDIT_SRC, rtoken, run=RUN) if f"ANSWER nonce={nonce}" in v[1]] => ans = None` `if f"ANSWER nonce={nonce}" in v[1]]`
- mutant 1696 L1174 idx0 bad_survived [string-literal] `"answer payload is not a list/object" => "XXanswer payload is not a list/objectXX"` `raise ValueError("answer payload is not a list/object")`
- mutant 1697 L1177 idx0 bad_survived [string-literal] `"challenge-query-failed" => "XXchallenge-query-failedXX"` `phase = "challenge-query-failed"`
- mutant 1698 L1177 idx1 bad_survived [other-logic] `# Anchor: recompute expected at verdict time at same ts; # lines pushed with ts<=challenge_ts may ingest late. phase ... => # Anchor: recompute expected at verdict time at same ts; # lines pushed with ts<=challenge_ts may ingest late. phase ...` `phase = "challenge-query-failed"`
- mutant 1716 L1187 idx0 bad_survived [output/exit-text] `f"AUDIT cycle={cycle} nonce={nonce} exact=false reason={phase} " => f"XXAUDIT cycle={cycle} nonce={nonce} exact=false reason={phase} XX"` `print(f"AUDIT cycle={cycle} nonce={nonce} exact=false reason={phase} "`
- mutant 1717 L1188 idx0 bad_survived [output/exit-text] `f"error={type(e).__name__}" => f"XXerror={type(e).__name__}XX"` `f"error={type(e).__name__}", flush=True)`
- mutant 1718 L1188 idx1 bad_survived [output/exit-text] `True => False` `f"error={type(e).__name__}", flush=True)`
- mutant 1737 L1198 idx1 bad_survived [numeric-constant] `1 => 2` `for attempt in (1, 2):`
- mutant 1752 L1209 idx0 bad_survived [output/exit-text] `f"AUDIT WARNING reason=watch-dispatch-failed " => f"XXAUDIT WARNING reason=watch-dispatch-failed XX"` `print(f"AUDIT WARNING reason=watch-dispatch-failed "`
- mutant 1753 L1210 idx0 bad_survived [output/exit-text] `f"error={type(e).__name__} retrying watch dispatch now" => f"XXerror={type(e).__name__} retrying watch dispatch nowXX"` `f"error={type(e).__name__} retrying watch dispatch now",`
- mutant 1754 L1211 idx0 bad_survived [output/exit-text] `True => False` `flush=True)`
- mutant 1755 L1213 idx0 bad_survived [output/exit-text] `f"REJECT watch-dispatch-failed error={type(e).__name__}" => f"XXREJECT watch-dispatch-failed error={type(e).__name__}XX"` `print(f"REJECT watch-dispatch-failed error={type(e).__name__}",`
- mutant 1756 L1214 idx0 bad_survived [output/exit-text] `True => False` `flush=True)`
- mutant 1794 L1237 idx1 bad_survived [output/exit-text] `"REJECT run-id-missing" => "XXREJECT run-id-missingXX"` `if not RUN: print("REJECT run-id-missing", flush=True); return 1`
- mutant 1795 L1237 idx2 bad_survived [output/exit-text] `True => False` `if not RUN: print("REJECT run-id-missing", flush=True); return 1`
- mutant 1796 L1237 idx3 bad_survived [numeric-constant] `1 => 2` `if not RUN: print("REJECT run-id-missing", flush=True); return 1`
- mutant 1805 L1242 idx3 bad_survived [output/exit-text] `"executed" => "XXexecutedXX"` `print(f"AUDIT start control={control} duration_s={dur}\n" + "\n".join(runtime_test_lines(CONFIG, "executed")), flush=True)`
- mutant 1815 L1249 idx0 bad_survived [string-literal] `f"planted@stream STREAM-ONLY run={RUN}" => f"XXplanted@stream STREAM-ONLY run={RUN}XX"` `_direct_push(SRC, trailer(f"planted@stream STREAM-ONLY run={RUN}", int(time.monotonic() * 1000)), wtoken)`
- mutant 1816 L1249 idx1 bad_survived [arithmetic] `* => /` `_direct_push(SRC, trailer(f"planted@stream STREAM-ONLY run={RUN}", int(time.monotonic() * 1000)), wtoken)`
- mutant 1817 L1249 idx2 bad_survived [numeric-constant] `1000 => 1001` `_direct_push(SRC, trailer(f"planted@stream STREAM-ONLY run={RUN}", int(time.monotonic() * 1000)), wtoken)`
- mutant 1820 L1251 idx1 bad_survived [arithmetic] `* => /` `_direct_push(s["name"], f"planted@stream STREAM-ONLY run={RUN} mono={int(time.monotonic() * 1000)}", wtoken)`
- mutant 1821 L1251 idx2 bad_survived [numeric-constant] `1000 => 1001` `_direct_push(s["name"], f"planted@stream STREAM-ONLY run={RUN} mono={int(time.monotonic() * 1000)}", wtoken)`
- mutant 1822 L1251 idx3 bad_survived [string-literal] `f"planted@stream STREAM-ONLY run={RUN} mono={int(time.monotonic() * 1000)}" => f"XXplanted@stream STREAM-ONLY run={RUN} mono={int(time.monotonic() * 1000)}XX"` `_direct_push(s["name"], f"planted@stream STREAM-ONLY run={RUN} mono={int(time.monotonic() * 1000)}", wtoken)`
- mutant 1829 L1256 idx1 bad_survived [arithmetic] `* => /` `_direct_push(s["name"], f"planted@stream SEED {i} run={RUN} mono={int(time.monotonic() * 1000)}", wtoken)`
- mutant 1830 L1256 idx2 bad_survived [numeric-constant] `1000 => 1001` `_direct_push(s["name"], f"planted@stream SEED {i} run={RUN} mono={int(time.monotonic() * 1000)}", wtoken)`
- mutant 1831 L1256 idx3 bad_survived [string-literal] `f"planted@stream SEED {i} run={RUN} mono={int(time.monotonic() * 1000)}" => f"XXplanted@stream SEED {i} run={RUN} mono={int(time.monotonic() * 1000)}XX"` `_direct_push(s["name"], f"planted@stream SEED {i} run={RUN} mono={int(time.monotonic() * 1000)}", wtoken)`
- mutant 1876 L1271 idx3 ok_suspicious [arithmetic] `- => +` `time.sleep(min(5, max(0, due - (time.time() - t0))))`
- mutant 1928 L1296 idx0 bad_survived [other-logic] `wtoken => None` `flush_direct(wtoken)  # buffered direct pushes land at audit end (#129)`
- mutant 2016 L1363 idx0 bad_survived [arithmetic] `* => /` `owner_push(AUDIT_SRC, f"ANSWER nonce={nonce} lines={json.dumps(lines)} seq=0 run={run} mono={int(time.monotonic()*1000)}", wtoken)`
- mutant 2017 L1363 idx1 bad_survived [numeric-constant] `1000 => 1001` `owner_push(AUDIT_SRC, f"ANSWER nonce={nonce} lines={json.dumps(lines)} seq=0 run={run} mono={int(time.monotonic()*1000)}", wtoken)`
- mutant 2018 L1363 idx2 bad_survived [string-literal] `f"ANSWER nonce={nonce} lines={json.dumps(lines)} seq=0 run={run} mono={int(time.monotonic()*1000)}" => f"XXANSWER nonce={nonce} lines={json.dumps(lines)} seq=0 run={run} mono={int(time.monotonic()*1000)}XX"` `owner_push(AUDIT_SRC, f"ANSWER nonce={nonce} lines={json.dumps(lines)} seq=0 run={run} mono={int(time.monotonic()*1000)}", wtoken)`
- mutant 2028 L1367 idx3 bad_survived [numeric-constant] `1 => 2` `got = json.loads(ans[-1].split("lines=", 1)[1].rsplit(" seq=", 1)[0])`
- mutant 2055 L1415 idx0 bad_survived [string-literal] `":" => "XX:XX"` `defect = [k.split(":")[0] for k in kinds.split(",")`
- mutant 2056 L1415 idx1 bad_survived [numeric-constant] `0 => 1` `defect = [k.split(":")[0] for k in kinds.split(",")`
- mutant 2057 L1415 idx2 bad_survived [condition/boundary] `in => not in` `defect = [k.split(":")[0] for k in kinds.split(",")`
- mutant 2070 L1427 idx0 bad_survived [arithmetic] `+ => -` `missing = sorted(set(range(min(seqs), max(seqs) + 1)) - set(seqs))`
- mutant 2118 L1474 idx1 bad_survived [numeric-constant] `20 => 21` `def report(kind, source, detail="", line=None, cap=20):`
- mutant 2123 L1478 idx0 bad_survived [condition/boundary] `False => True` `return False`
- mutant 2132 L1483 idx2 bad_survived [numeric-constant] `200 => 201` `body += f" line={json.dumps(line[:200])}"`
- mutant 2136 L1484 idx2 bad_survived [arithmetic] `* => /` `body += f" seq=0 run={run} mono={int(time.monotonic()*1000)}"`
- mutant 2137 L1484 idx3 bad_survived [numeric-constant] `1000 => 1001` `body += f" seq=0 run={run} mono={int(time.monotonic()*1000)}"`
- mutant 2138 L1484 idx4 bad_survived [string-literal] `f" seq=0 run={run} mono={int(time.monotonic()*1000)}" => f"XX seq=0 run={run} mono={int(time.monotonic()*1000)}XX"` `body += f" seq=0 run={run} mono={int(time.monotonic()*1000)}"`
- mutant 2147 L1493 idx0 bad_survived [output/exit-text] `True => False` `print(body, flush=True)`
- mutant 2148 L1494 idx0 bad_survived [condition/boundary] `True => False` `return True`
- mutant 2154 L1503 idx0 bad_survived [condition/boundary] `> => >=` `if is_heartbeat(l) and int(ts) > 10**17]`
- mutant 2155 L1503 idx1 bad_survived [numeric-constant] `10 => 11` `if is_heartbeat(l) and int(ts) > 10**17]`
- mutant 2156 L1503 idx2 bad_survived [arithmetic] `** => *` `if is_heartbeat(l) and int(ts) > 10**17]`
- mutant 2157 L1503 idx3 bad_survived [numeric-constant] `17 => 18` `if is_heartbeat(l) and int(ts) > 10**17]`
- mutant 2160 L1504 idx0 bad_survived [arithmetic] `- => +` `age_silence = bool(hb_ts) and time.time() - max(hb_ts) / 1e9 > 15`
- mutant 2162 L1504 idx2 bad_survived [numeric-constant] `1e9 => 2000000000.0` `age_silence = bool(hb_ts) and time.time() - max(hb_ts) / 1e9 > 15`
- mutant 2163 L1504 idx3 bad_survived [condition/boundary] `> => >=` `age_silence = bool(hb_ts) and time.time() - max(hb_ts) / 1e9 > 15`
- mutant 2164 L1504 idx4 bad_survived [numeric-constant] `15 => 16` `age_silence = bool(hb_ts) and time.time() - max(hb_ts) / 1e9 > 15`
- mutant 2167 L1505 idx0 bad_survived [string-literal] `"heartbeat-gap" => "XXheartbeat-gapXX"` `if age_silence and "heartbeat-gap" not in found:`
- mutant 2171 L1507 idx0 bad_survived [string-literal] `"kind" => "XXkindXX"` `"kind": "heartbeat-gap", "source": name,`
- mutant 2172 L1507 idx1 bad_survived [string-literal] `"heartbeat-gap" => "XXheartbeat-gapXX"` `"kind": "heartbeat-gap", "source": name,`
- mutant 2173 L1507 idx2 bad_survived [string-literal] `"source" => "XXsourceXX"` `"kind": "heartbeat-gap", "source": name,`
- mutant 2175 L1508 idx1 bad_survived [arithmetic] `- => +` `"detail": f"age_s={round(time.time() - max(hb_ts) / 1e9, 1)} bound_s=15"}`
- mutant 2176 L1508 idx2 bad_survived [arithmetic] `/ => *` `"detail": f"age_s={round(time.time() - max(hb_ts) / 1e9, 1)} bound_s=15"}`
- mutant 2177 L1508 idx3 bad_survived [numeric-constant] `1e9 => 2000000000.0` `"detail": f"age_s={round(time.time() - max(hb_ts) / 1e9, 1)} bound_s=15"}`
- mutant 2178 L1508 idx4 bad_survived [numeric-constant] `1 => 2` `"detail": f"age_s={round(time.time() - max(hb_ts) / 1e9, 1)} bound_s=15"}`
- mutant 2179 L1508 idx5 bad_survived [string-literal] `f"age_s={round(time.time() - max(hb_ts) / 1e9, 1)} bound_s=15" => f"XXage_s={round(time.time() - max(hb_ts) / 1e9, 1)} bound_s=15XX"` `"detail": f"age_s={round(time.time() - max(hb_ts) / 1e9, 1)} bound_s=15"}`
- mutant 2183 L1512 idx0 bad_survived [other-logic] `continue => break` `continue`
- mutant 2184 L1513 idx0 bad_survived [arithmetic] `+= => =` `pending[key] += 1`
- mutant 2185 L1513 idx1 bad_survived [arithmetic] `+= => -=` `pending[key] += 1`
- mutant 2186 L1513 idx2 bad_survived [numeric-constant] `1 => 2` `pending[key] += 1`
- mutant 2188 L1514 idx1 bad_survived [string-literal] `"malformed-trailer" => "XXmalformed-trailerXX"` `if final or kind in ("malformed-trailer", "seq-duplicate") \`
- mutant 2189 L1514 idx2 bad_survived [string-literal] `"seq-duplicate" => "XXseq-duplicateXX"` `if final or kind in ("malformed-trailer", "seq-duplicate") \`
- mutant 2193 L1516 idx0 bad_survived [condition/boundary] `>= => >` `or pending[key] >= 3:`
- mutant 2194 L1516 idx1 bad_survived [numeric-constant] `3 => 4` `or pending[key] >= 3:`
- mutant 2197 L1518 idx1 bad_survived [numeric-constant] `1 => 2` `report(kind, name, detail=a["detail"], cap=1)`
- mutant 2199 L1519 idx1 bad_survived [condition/boundary] `in => not in` `for key in [k for k in pending if k[1] == name and k[0] not in found]:`
- mutant 2200 L1519 idx2 bad_survived [numeric-constant] `1 => 2` `for key in [k for k in pending if k[1] == name and k[0] not in found]:`
- mutant 2201 L1519 idx3 bad_survived [condition/boundary] `== => !=` `for key in [k for k in pending if k[1] == name and k[0] not in found]:`
- mutant 2202 L1519 idx4 bad_survived [numeric-constant] `0 => 1` `for key in [k for k in pending if k[1] == name and k[0] not in found]:`
- mutant 2203 L1520 idx0 bad_survived [numeric-constant] `0 => 1` `pending[key] = 0`
- mutant 2204 L1520 idx1 bad_survived [other-logic] `pending[key] = 0 => pending[key] = None` `pending[key] = 0`
- mutant 2210 L1524 idx1 bad_survived [other-logic] `done = False => done = None` `done = False`
- mutant 2212 L1528 idx0 bad_survived [string-literal] `"name" => "XXnameXX"` `vals = query(src["name"], rtoken, run=run)`
- mutant 2214 L1529 idx0 bad_survived [string-literal] `"name" => "XXnameXX"` `query_streak[src["name"]] = 0`
- mutant 2215 L1529 idx1 bad_survived [numeric-constant] `0 => 1` `query_streak[src["name"]] = 0`
- mutant 2216 L1529 idx2 bad_survived [other-logic] `query_streak[src["name"]] = 0 => query_streak[src["name"]] = None` `query_streak[src["name"]] = 0`
- mutant 2228 L1534 idx1 bad_survived [condition/boundary] `< => <=` `and query_reports[src["name"]] < 5:`
- mutant 2229 L1534 idx2 bad_survived [numeric-constant] `5 => 6` `and query_reports[src["name"]] < 5:`
- mutant 2232 L1535 idx1 bad_survived [arithmetic] `+= => =` `query_reports[src["name"]] += 1`
- mutant 2233 L1535 idx2 bad_survived [arithmetic] `+= => -=` `query_reports[src["name"]] += 1`
- mutant 2234 L1535 idx3 bad_survived [numeric-constant] `1 => 2` `query_reports[src["name"]] += 1`
- mutant 2237 L1537 idx0 bad_survived [string-literal] `f"consecutive=3 error={type(e).__name__}" => f"XXconsecutive=3 error={type(e).__name__}XX"` `detail=f"consecutive=3 error={type(e).__name__}")`
- mutant 2238 L1538 idx0 bad_survived [other-logic] `continue => break` `continue  # deadline bounds it; no report -> watch-absent red`
- mutant 2239 L1540 idx0 bad_survived [condition/boundary] `is => is not` `if start_ts is None:`
- mutant 2242 L1544 idx0 bad_survived [other-logic] `start_ts = min(starts) => start_ts = None` `start_ts = min(starts)`
- mutant 2245 L1546 idx1 bad_survived [condition/boundary] `== => !=` `src["name"] == SRC and line.startswith("AUDIT done ")`
- mutant 2246 L1546 idx2 bad_survived [string-literal] `"AUDIT done " => "XXAUDIT done XX"` `src["name"] == SRC and line.startswith("AUDIT done ")`
- mutant 2248 L1547 idx0 bad_survived [condition/boundary] `in => not in` `for src, vals in polled for _, line in vals):`
- mutant 2249 L1548 idx0 bad_survived [numeric-constant] `0 => 1` `start_ts = 0  # start never streamed: report all read`
- mutant 2250 L1548 idx1 bad_survived [other-logic] `start_ts = 0 => start_ts = None` `start_ts = 0  # start never streamed: report all read`
- mutant 2253 L1553 idx0 bad_survived [other-logic] `continue => break` `continue  # pre-start setup/fixtures, step-gated`
- mutant 2255 L1554 idx1 bad_survived [condition/boundary] `in => not in` `if (src["name"], ts, line) in seen:`
- mutant 2256 L1555 idx0 bad_survived [other-logic] `continue => break` `continue`
- mutant 2260 L1558 idx1 bad_survived [condition/boundary] `== => !=` `if src["name"] == SRC and line.startswith("AUDIT done "):`
- mutant 2261 L1558 idx2 bad_survived [string-literal] `"AUDIT done " => "XXAUDIT done XX"` `if src["name"] == SRC and line.startswith("AUDIT done "):`
- mutant 2263 L1559 idx0 bad_survived [condition/boundary] `True => False` `done = True`
- mutant 2264 L1559 idx1 bad_survived [other-logic] `done = True => done = None` `done = True`
- mutant 2270 L1563 idx3 bad_survived [numeric-constant] `20 => 21` `cap=5 if kind == "unknown-line" else 20)`
- mutant 2271 L1565 idx0 bad_survived [condition/boundary] `>= => >` `if done or time.monotonic() >= deadline:`
- mutant 2272 L1565 idx1 bad_survived [condition/boundary] `done or time.monotonic() >= deadline => done and time.monotonic() >= deadline` `if done or time.monotonic() >= deadline:`
- mutant 2273 L1566 idx0 bad_survived [other-logic] `break => continue` `break`
- mutant 2281 L1571 idx0 bad_survived [string-literal] `f"kinds={kinds} suppressed={suppressed} sources={len(SOURCES)} seq=0 run={run} " => f"XXkinds={kinds} suppressed={suppressed} sources={len(SOURCES)} seq=0 run={run} XX"` `f"kinds={kinds} suppressed={suppressed} sources={len(SOURCES)} seq=0 run={run} "`
- mutant 2282 L1572 idx0 bad_survived [arithmetic] `* => /` `f"mono={int(time.monotonic()*1000)}", wtoken)`
- mutant 2283 L1572 idx1 bad_survived [numeric-constant] `1000 => 1001` `f"mono={int(time.monotonic()*1000)}", wtoken)`
- mutant 2284 L1572 idx2 bad_survived [string-literal] `f"mono={int(time.monotonic()*1000)}" => f"XXmono={int(time.monotonic()*1000)}XX"` `f"mono={int(time.monotonic()*1000)}", wtoken)`
- mutant 2285 L1573 idx0 bad_survived [output/exit-text] `f"WATCH-REPORT lines_read={len(seen)} anomalies={len(anomalies)} kinds={kinds} suppressed={suppressed} run={run}" => f"XXWATCH-REPORT lines_read={len(seen)} anomalies={len(anomalies)} kinds={kinds} suppressed={suppressed} run={run}XX"` `print(f"WATCH-REPORT lines_read={len(seen)} anomalies={len(anomalies)} kinds={kinds} suppressed={suppressed} run={run}", flush=True)`
- mutant 2308 L1594 idx2 bad_survived [other-logic] `seen_run = False => seen_run = None` `c = Counter(); seen_run = False; in_echo = False; in_env = False; post = False; echo_n = 0; uncovered_set = []; action_step = False`
- mutant 2310 L1594 idx4 bad_survived [other-logic] `in_echo = False => in_echo = None` `c = Counter(); seen_run = False; in_echo = False; in_env = False; post = False; echo_n = 0; uncovered_set = []; action_step = False`
- mutant 2312 L1594 idx6 bad_survived [other-logic] `in_env = False => in_env = None` `c = Counter(); seen_run = False; in_echo = False; in_env = False; post = False; echo_n = 0; uncovered_set = []; action_step = False`
- mutant 2314 L1594 idx8 bad_survived [other-logic] `post = False => post = None` `c = Counter(); seen_run = False; in_echo = False; in_env = False; post = False; echo_n = 0; uncovered_set = []; action_step = False`
- mutant 2315 L1594 idx9 bad_survived [numeric-constant] `0 => 1` `c = Counter(); seen_run = False; in_echo = False; in_env = False; post = False; echo_n = 0; uncovered_set = []; action_step = False`
- mutant 2316 L1594 idx10 bad_survived [other-logic] `echo_n = 0 => echo_n = None` `c = Counter(); seen_run = False; in_echo = False; in_env = False; post = False; echo_n = 0; uncovered_set = []; action_step = False`
- mutant 2319 L1594 idx13 bad_survived [other-logic] `action_step = False => action_step = None` `c = Counter(); seen_run = False; in_echo = False; in_env = False; post = False; echo_n = 0; uncovered_set = []; action_step = False`
- mutant 2339 L1602 idx1 bad_survived [other-logic] `in_echo = in_env = False => in_echo = in_env = None` `in_echo = in_env = False; c["group_headers"] += 1; continue`
- mutant 2381 L1617 idx1 bad_survived [arithmetic] `+= => =` `c["uncovered"] += 1; uncovered_set.append(s[:80]); continue`
- mutant 2384 L1617 idx4 bad_survived [numeric-constant] `80 => 81` `c["uncovered"] += 1; uncovered_set.append(s[:80]); continue`
- mutant 2526 L1687 idx7 bad_survived [condition/boundary] `len(pts) < 2 or len(pts) + len(hb_mono) < 3 or mono_span < 10000 => len(pts) < 2 and len(pts) + len(hb_mono) < 3 or mono_span < 10000` `if len(pts) < 2 or len(pts) + len(hb_mono) < 3 or mono_span < 10000:`
- mutant 2570 L1697 idx1 bad_survived [numeric-constant] `0 => 1` `ratio = (arr_span / mono_span) if mono_span else 0`
- mutant 2646 L1740 idx0 bad_survived [condition/boundary] `in => not in` `for attempt in range(6):`
- mutant 2697 L1773 idx0 bad_survived [other-logic] `break => continue` `break`
- mutant 2732 L1798 idx0 bad_survived [condition/boundary] `is => is not` `if threading.current_thread() is threading.main_thread():`
- mutant 2735 L1806 idx0 bad_survived [numeric-constant] `0 => 1` `signal.setitimer(signal.ITIMER_REAL, 0)`
- mutant 2779 L1839 idx2 bad_survived [string-literal] `"" => "XXXX"` `return None if re.fullmatch(r"\d+", f.get("exempted", "")) \`
- mutant 2827 L1874 idx0 bad_survived [other-logic] `break => continue` `break`
- mutant 2830 L1880 idx0 bad_survived [numeric-constant] `1 => 2` `and set(range(1, cutoff + 1)) <= seqs`
- mutant 2831 L1880 idx1 bad_survived [arithmetic] `+ => -` `and set(range(1, cutoff + 1)) <= seqs`
- mutant 2839 L1885 idx0 bad_survived [string-literal] `"expected_seq" => "XXexpected_seqXX"` `result["expected_seq"] = cutoff`
- mutant 2853 L1892 idx1 bad_survived [string-literal] `"diag-tail-broken" => "XXdiag-tail-brokenXX"` `if control in ("diag-tail-broken", "diag-hang") \`
- mutant 2854 L1892 idx2 bad_survived [string-literal] `"diag-hang" => "XXdiag-hangXX"` `if control in ("diag-tail-broken", "diag-hang") \`
- mutant 2858 L1894 idx0 bad_survived [condition/boundary] `>= => >` `or time.monotonic() >= deadline:`
- mutant 2860 L1895 idx0 bad_survived [other-logic] `break => continue` `break`
- mutant 2876 L1904 idx0 bad_survived [string-literal] `'expected_seq' => 'XXexpected_seqXX'` `f"expected_seq={result.get('expected_seq', cutoff)} "`
- mutant 2942 L1952 idx1 bad_survived [condition/boundary] `in => not in` `_RT_EVIDENCE = tuple(f"runtime-test-{n}" for n in RUNTIME_TESTS)`
- mutant 2944 L1954 idx1 bad_survived [arithmetic] `+ => -` `"plant-off": _RT_EVIDENCE + ("audit-failed", "canary-absent", "challenge-count",`
- mutant 2948 L1957 idx0 bad_survived [string-literal] `"lossy" => "XXlossyXX"` `"lossy": _RT_EVIDENCE + ("audit-failed", "seq-gap", "plant-source-lost",`
- mutant 2949 L1957 idx1 bad_survived [arithmetic] `+ => -` `"lossy": _RT_EVIDENCE + ("audit-failed", "seq-gap", "plant-source-lost",`
- mutant 2950 L1957 idx2 bad_survived [string-literal] `"audit-failed" => "XXaudit-failedXX"` `"lossy": _RT_EVIDENCE + ("audit-failed", "seq-gap", "plant-source-lost",`
- mutant 2951 L1957 idx3 bad_survived [string-literal] `"seq-gap" => "XXseq-gapXX"` `"lossy": _RT_EVIDENCE + ("audit-failed", "seq-gap", "plant-source-lost",`
- mutant 2952 L1957 idx4 bad_survived [string-literal] `"plant-source-lost" => "XXplant-source-lostXX"` `"lossy": _RT_EVIDENCE + ("audit-failed", "seq-gap", "plant-source-lost",`
- mutant 2953 L1961 idx0 bad_survived [string-literal] `"buffered" => "XXbufferedXX"` `"buffered": _RT_EVIDENCE + ("challenge-count",),`
- mutant 2954 L1961 idx1 bad_survived [arithmetic] `+ => -` `"buffered": _RT_EVIDENCE + ("challenge-count",),`
- mutant 2955 L1961 idx2 bad_survived [string-literal] `"challenge-count" => "XXchallenge-countXX"` `"buffered": _RT_EVIDENCE + ("challenge-count",),`
- mutant 2956 L1962 idx0 bad_survived [string-literal] `"heartbeat-stale" => "XXheartbeat-staleXX"` `"heartbeat-stale": _RT_EVIDENCE + ("audit-failed", "challenge-count",`
- mutant 2957 L1962 idx1 bad_survived [arithmetic] `+ => -` `"heartbeat-stale": _RT_EVIDENCE + ("audit-failed", "challenge-count",`
- mutant 2958 L1962 idx2 bad_survived [string-literal] `"audit-failed" => "XXaudit-failedXX"` `"heartbeat-stale": _RT_EVIDENCE + ("audit-failed", "challenge-count",`
- mutant 2959 L1962 idx3 bad_survived [string-literal] `"challenge-count" => "XXchallenge-countXX"` `"heartbeat-stale": _RT_EVIDENCE + ("audit-failed", "challenge-count",`
- mutant 2960 L1965 idx0 bad_survived [string-literal] `"diag-tail-broken" => "XXdiag-tail-brokenXX"` `"diag-tail-broken": _RT_EVIDENCE + ("audit-failed",),`
- mutant 2961 L1965 idx1 bad_survived [arithmetic] `+ => -` `"diag-tail-broken": _RT_EVIDENCE + ("audit-failed",),`
- mutant 2962 L1965 idx2 bad_survived [string-literal] `"audit-failed" => "XXaudit-failedXX"` `"diag-tail-broken": _RT_EVIDENCE + ("audit-failed",),`
- mutant 2963 L1966 idx0 bad_survived [string-literal] `"diag-hang" => "XXdiag-hangXX"` `"diag-hang": _RT_EVIDENCE + ("audit-failed",),`
- mutant 2964 L1966 idx1 bad_survived [arithmetic] `+ => -` `"diag-hang": _RT_EVIDENCE + ("audit-failed",),`
- mutant 2965 L1966 idx2 bad_survived [string-literal] `"audit-failed" => "XXaudit-failedXX"` `"diag-hang": _RT_EVIDENCE + ("audit-failed",),`
- mutant 2966 L1967 idx0 bad_survived [string-literal] `"plant-source-direct" => "XXplant-source-directXX"` `"plant-source-direct": _RT_EVIDENCE,`
- mutant 2967 L1968 idx0 bad_survived [string-literal] `"plant-source-lost" => "XXplant-source-lostXX"` `"plant-source-lost": _RT_EVIDENCE + ("audit-failed", "challenge-count",`
- mutant 2968 L1968 idx1 bad_survived [arithmetic] `+ => -` `"plant-source-lost": _RT_EVIDENCE + ("audit-failed", "challenge-count",`
- mutant 2969 L1968 idx2 bad_survived [string-literal] `"audit-failed" => "XXaudit-failedXX"` `"plant-source-lost": _RT_EVIDENCE + ("audit-failed", "challenge-count",`
- mutant 2970 L1968 idx3 bad_survived [string-literal] `"challenge-count" => "XXchallenge-countXX"` `"plant-source-lost": _RT_EVIDENCE + ("audit-failed", "challenge-count",`
- mutant 2991 L1989 idx0 bad_survived [condition/boundary] `in => not in` `for l in audit_log.splitlines()):`
- mutant 2998 L2001 idx2 bad_survived [string-literal] `"" => "XXXX"` `f = dict(re.findall(r"(\w+)=(\S+)", re.sub(r"^\S+Z ", "", raw)))`
- mutant 3025 L2023 idx1 bad_survived [output/exit-text] `"REJECT reason=run-id-missing control=" => "XXREJECT reason=run-id-missing control=XX"` `if not RUN: print("REJECT reason=run-id-missing control=" + control); return 1`
- mutant 3026 L2023 idx2 bad_survived [arithmetic] `+ => -` `if not RUN: print("REJECT reason=run-id-missing control=" + control); return 1`
- mutant 3027 L2023 idx3 bad_survived [numeric-constant] `1 => 2` `if not RUN: print("REJECT reason=run-id-missing control=" + control); return 1`
- mutant 3057 L2043 idx0 bad_survived [string-literal] `"result-not-streamed" => "XXresult-not-streamedXX"` `result_streamed = ("result-not-streamed" not in prove_log`
- mutant 3059 L2044 idx0 bad_survived [string-literal] `"audit-result-not-streamed" => "XXaudit-result-not-streamedXX"` `and "audit-result-not-streamed" not in prove_log)`
- mutant 3061 L2044 idx2 bad_survived [condition/boundary] `in => not in` `and "audit-result-not-streamed" not in prove_log)`
- mutant 3072 L2047 idx0 bad_survived [string-literal] `'none' => 'XXnoneXX'` `f"reason_found={want if named else 'none'} "`
- mutant 3075 L2048 idx1 bad_survived [string-literal] `'none' => 'XXnoneXX'` `f"reasons_found={','.join(sorted(reasons)) or 'none'} "`
- mutant 3078 L2049 idx0 bad_survived [string-literal] `',' => 'XX,XX'` `f"extra={','.join(extra) or 'none'} "`
- mutant 3097 L2060 idx1 bad_survived [output/exit-text] `"REJECT reason=run-id-missing control=" => "XXREJECT reason=run-id-missing control=XX"` `if not RUN: print("REJECT reason=run-id-missing control=" + control); return 1`
- mutant 3098 L2060 idx2 bad_survived [arithmetic] `+ => -` `if not RUN: print("REJECT reason=run-id-missing control=" + control); return 1`
- mutant 3099 L2060 idx3 bad_survived [numeric-constant] `1 => 2` `if not RUN: print("REJECT reason=run-id-missing control=" + control); return 1`
- mutant 3114 L2067 idx0 bad_survived [condition/boundary] `in => not in` `for attempt in range(13):`
- mutant 3226 L2109 idx1 bad_survived [string-literal] `"buffered" => "XXbufferedXX"` `if control != "buffered" and (sched_n < want_ch or exact_n != sched_n):`
- mutant 3267 L2123 idx1 bad_survived [string-literal] `"lossy" => "XXlossyXX"` `if control != "lossy" and (sec_stale or (hb_stats["stale"] and not psm["lost"])):`
- mutant 3292 L2128 idx3 bad_survived [condition/boundary] `acc["total"] != acc["sum"] or acc["remainder"] != 0 \ or acc["compared"] != acc["compared_intersection"] => acc["total"] != acc["sum"] and acc["remainder"] != 0 \ or acc["compared"] != acc["compared_intersection"]` `or acc["compared"] != acc["compared_intersection"]:`
- mutant 3335 L2156 idx1 bad_survived [condition/boundary] `> => >=` `"heartbeat-liveness": hb_stream > 0 and not hb_stats["stale"]`
- mutant 3336 L2156 idx2 bad_survived [numeric-constant] `0 => 1` `"heartbeat-liveness": hb_stream > 0 and not hb_stats["stale"]`
- mutant 3339 L2157 idx0 bad_survived [condition/boundary] `> => >=` `and all(n > 0 for n in sec_hb.values()) and not sec_stale,`
- mutant 3340 L2157 idx1 bad_survived [numeric-constant] `0 => 1` `and all(n > 0 for n in sec_hb.values()) and not sec_stale,`
- mutant 3342 L2157 idx3 bad_survived [condition/boundary] `not => ` `and all(n > 0 for n in sec_hb.values()) and not sec_stale,`
- mutant 3364 L2164 idx2 bad_survived [string-literal] `"anomaly" => "XXanomalyXX"` `"owner-watch": bool(wm) and (control != "anomaly"`
- mutant 3365 L2165 idx0 bad_survived [string-literal] `"error-line:" => "XXerror-line:XX"` `or "error-line:" in wm.group(3)),`
- mutant 3366 L2165 idx1 bad_survived [condition/boundary] `in => not in` `or "error-line:" in wm.group(3)),`
- mutant 3376 L2173 idx0 bad_survived [string-literal] `"*" => "XX*XX"` `e.endswith("*") and r.startswith(e[:-1]) for e in exc)]`
- mutant 3377 L2173 idx1 bad_survived [arithmetic] `- => +` `e.endswith("*") and r.startswith(e[:-1]) for e in exc)]`
- mutant 3378 L2173 idx2 bad_survived [numeric-constant] `1 => 2` `e.endswith("*") and r.startswith(e[:-1]) for e in exc)]`
- mutant 3458 L2193 idx2 bad_survived [string-literal] `' ' => 'XX XX'` `f"diag_exempted={(m.group(1) if (m := re.search(r' exempted=(\d+) ', ' '.join(audit_stream))) else 'none')} "`
- mutant 3459 L2193 idx3 bad_survived [string-literal] `'none' => 'XXnoneXX'` `f"diag_exempted={(m.group(1) if (m := re.search(r' exempted=(\d+) ', ' '.join(audit_stream))) else 'none')} "`
- mutant 3468 L2195 idx0 bad_survived [string-literal] `',' => 'XX,XX'` `f"suppressed={','.join(suppressed) or 'none'} "`
- mutant 3494 L2204 idx1 bad_survived [string-literal] `"none" => "XXnoneXX"` `if control != "none" and EXPECTED_RED.get(control) in reasons:`
- mutant 3505 L2221 idx0 bad_survived [condition/boundary] `== => !=` `if __name__ == "__main__":`
- mutant 3556 L2240 idx1 bad_survived [condition/boundary] `> => >=` `cfg = load_config(sys.argv[2]) if len(sys.argv) > 2 else CONFIG`
- mutant 3557 L2240 idx2 bad_survived [numeric-constant] `2 => 3` `cfg = load_config(sys.argv[2]) if len(sys.argv) > 2 else CONFIG`
- mutant 3560 L2242 idx1 bad_survived [string-literal] `"" => "XXXX"` `os.environ.get("GRAFANA_CLOUD_TOKEN", ""),`
- mutant 3561 L2243 idx0 bad_survived [string-literal] `"GRAFANA_URL" => "XXGRAFANA_URLXX"` `os.environ.get("GRAFANA_URL", GRAFANA_STACK_URL),`
- mutant 3571 L2246 idx2 bad_survived [output/exit-text] `f"GRAFANA-AUDIT policies={','.join(res['policies'])} " => f"XXGRAFANA-AUDIT policies={','.join(res['policies'])} XX"` `print(f"GRAFANA-AUDIT policies={','.join(res['policies'])} "`
- mutant 3573 L2247 idx1 bad_survived [output/exit-text] `f"retention_days={res['retention_days']} " => f"XXretention_days={res['retention_days']} XX"` `f"retention_days={res['retention_days']} "`
- mutant 3575 L2248 idx1 bad_survived [output/exit-text] `f"alert_rules={res['alert_rules']} " => f"XXalert_rules={res['alert_rules']} XX"` `f"alert_rules={res['alert_rules']} "`
- mutant 3577 L2249 idx1 bad_survived [output/exit-text] `f"folder_uid={res['folder_uid']} " => f"XXfolder_uid={res['folder_uid']} XX"` `f"folder_uid={res['folder_uid']} "`
- mutant 3579 L2250 idx1 bad_survived [output/exit-text] `f"dashboard_version={res['dashboard_version']} " => f"XXdashboard_version={res['dashboard_version']} XX"` `f"dashboard_version={res['dashboard_version']} "`
- mutant 3580 L2251 idx0 bad_survived [output/exit-text] `f"permissions=exact readback=exact" => f"XXpermissions=exact readback=exactXX"` `f"permissions=exact readback=exact", flush=True)`
- mutant 3581 L2251 idx1 bad_survived [output/exit-text] `True => False` `f"permissions=exact readback=exact", flush=True)`
- mutant 3627 L2286 idx1 bad_survived [output/exit-text] `f"OWNER-SELECTOR selector={res['selector']} " => f"XXOWNER-SELECTOR selector={res['selector']} XX"` `print(f"OWNER-SELECTOR selector={res['selector']} "`
- mutant 3629 L2287 idx1 bad_survived [output/exit-text] `f"changed={str(res['changed']).lower()} " => f"XXchanged={str(res['changed']).lower()} XX"` `f"changed={str(res['changed']).lower()} "`
- mutant 3630 L2288 idx0 bad_survived [output/exit-text] `f"policy={OWNER_READ_POLICY} readback=exact" => f"XXpolicy={OWNER_READ_POLICY} readback=exactXX"` `f"policy={OWNER_READ_POLICY} readback=exact", flush=True)`
- mutant 3631 L2288 idx1 bad_survived [output/exit-text] `True => False` `f"policy={OWNER_READ_POLICY} readback=exact", flush=True)`
- mutant 3659 L2304 idx0 bad_survived [output/exit-text] `"\n" => "XX\nXX"` `print("\n".join(runtime_test_lines(CONFIG)), flush=True); sys.exit(0)`
- mutant 3660 L2304 idx1 bad_survived [output/exit-text] `True => False` `print("\n".join(runtime_test_lines(CONFIG)), flush=True); sys.exit(0)`
- mutant 3672 L2312 idx1 bad_survived [output/exit-text] `f"FOLDER-STEP attempt={CONFIG['attempt']} " => f"XXFOLDER-STEP attempt={CONFIG['attempt']} XX"` `print(f"FOLDER-STEP attempt={CONFIG['attempt']} "`
- mutant 3675 L2313 idx2 bad_survived [output/exit-text] `f"datasource_uid={CONFIG['grafana']['datasource_uid']} " => f"XXdatasource_uid={CONFIG['grafana']['datasource_uid']} XX"` `f"datasource_uid={CONFIG['grafana']['datasource_uid']} "`
- mutant 3676 L2314 idx0 bad_survived [output/exit-text] `f"readback=exact" => f"XXreadback=exactXX"` `f"readback=exact", flush=True)`
- mutant 3677 L2314 idx1 bad_survived [output/exit-text] `True => False` `f"readback=exact", flush=True)`
- mutant 3682 L2317 idx1 bad_survived [output/exit-text] `True => False` `seq_reset(); print(f"SEQ RESET run={RUN}", flush=True); sys.exit(0)`

## Follow-up — #166/#167/#168 closed 2026-12-24

Method: every named mutant regenerated with mutmut 2.5.1 by
exact source line + index within the line and re-applied
against the new test_mutmut121_* exact/behaviour assertions in
clean/test_log_agent.py; a mutant counts killed only when those
tests fail on the mutated code and pass on the original.
Timeout-detected mutants hang the covering test (the runner cap
detects them). Equivalents are proven individually in the test
comments. Regeneration showed a few class labels above name a
neighbouring token (e.g. retry range(n) -> range(n+1) filed as
condition/boundary in->not in); disposition is by the actual
regenerated mutation.

- #166 condition/boundary — 101 named = 85 killed by
  test_mutmut121_* + 2 timeout-detected (1415, 2272) + 14
  proven equivalent (503, 639, 663, 874, 1238, 1558, 2123,
  2148, 2526, 2646, 3114, 3292, 3335, 3339).
- #167 arithmetic — 40 named = 38 killed by test_mutmut121_* +
  2 proven equivalent (1355, 3377).
- #168 other-logic — 52 named = 39 killed by test_mutmut121_* +
  3 timeout-detected (1434, 1683, 2273) + 10 proven equivalent
  (1566, 2210, 2308, 2310, 2312, 2314, 2316, 2319, 2339, 2697).

Classes #169/#170/#171 closed separately 2026-12-24 (see
follow-up accounting above); final-head re-proof #141 runs
after all merges.
