#!/usr/bin/env python3
"""Build-time coverage gate (#49, scope extended #137). Definition
pinned in PLAN.md Tests: every shipped python file is a named target;
denominator = distinct lines in its code-object line tables
(co_lines); numerator = settrace + threading.settrace line events
while running every test_* in every build-time test file in file
order except test_seq_lock (multiprocessing), imports included.
No line is excluded from any denominator. Below 90% rejects by
name; each file's ratchet is its measured value on main and never
drops. The one shipped shell file (tools/validate-config.sh) has
its own named denominator — every reject site plus the OK path —
exercised by test_validate_config_shell_137. Run from repo root:

    python3 clean/coverage_gate.py
"""
import ast
import importlib.util
import json
import os
import re
import sys
import subprocess
import time
import threading
import types
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THRESHOLD = 90.0  # plan floor, every target
# ratchet per target: fresh measured minus epsilon, never drops
# (PLAN.md table; #283 raised stale ratchets to the 2026-12-25
# measurement on main 1dbfcdb8, so a real drop reds)
TARGETS = {
    "clean/log_agent.py": 99.90,  # 2192/2194 = 99.91%
    "clean/coverage_gate.py": 98.23,
    "mutmut_config.py": 100.0,
    "mutmut_merge.py": 98.19,  # 164/167 = 98.20%
    "tools/governance_gate.py": 96.53,  # 369/382 = 96.60%
    "tools/mutmut_parallel_plan.py": 100.0,
    "tools/validate_dispatch_inputs.py": 100.0,
    "tools/mutmut_grafana.py": 99.31,
    "tools/mutmut_runner.py": 95.40,  # 825/857 = 96.27% (#431 fork child runs in child process, invisible to parent settrace; ratchet measured-minus-epsilon, never drops from here)
    "tools/mutmut_silence_watchdog.py": 99.45,  # 185/186 = 99.46% (#373)
}
# #283 denominator pin per target: deleting code to buy coverage
# shrinks the denominator and reds coverage-denominator-drift;
# growing it reds too until the pin is consciously updated with
# the PLAN table in the same motion.
# AST statement-line counts, not co_lines: co_lines denominators
# differ by Python version (log_agent 2174 on 3.12 vs 2170 on the
# CI runner), AST statement lines are version-stable, so the pin
# is exact everywhere. Coverage pct keeps the pinned co_lines
# definition; the pin guards statement deletion/growth.
DENOMINATORS = {
    "clean/log_agent.py": 4510,  # 4276 kvm/redroid + blood-spike #555 + EMU-08 stability/negatives #553
    "clean/log_agent.py": 4371,  # REQ-067 all-routes+simulator 3674 + qemu-tcg #550 + push sentinel + EMU-08 stability/negatives #553
    "clean/log_agent.py": 4415,  # REQ-067 blood-spike #555 (4276 kvm/redroid, 4415 blood-spike)
    "clean/log_agent.py": 4482,  # REQ-067 blood-spike #555 + guest control #551
    "clean/coverage_gate.py": 207,
    "mutmut_config.py": 64,
    "mutmut_merge.py": 147,
    "tools/governance_gate.py": 1037,  # #517 reconstructed readback + #480 slug gate
    "tools/mutmut_parallel_plan.py": 59,
    "tools/validate_dispatch_inputs.py": 37,
    "tools/mutmut_grafana.py": 840,  # #477 ETA exact
    "tools/mutmut_runner.py": 826,  # #477 exact reader + terminal reconciliation
    "tools/mutmut_silence_watchdog.py": 146,
}
TEST_FILES = (
    "clean/test_log_agent.py",
    "tools/test_mutmut_parallel_plan.py",
    "tools/test_governance_gate.py",
    "tools/test_tools.py",
    "tools/test_mutmut_grafana.py",
)
EXCLUDED_TESTS = {"test_seq_lock"}  # multiprocessing, pinned exclusion

# #222 runtime coverage denominator, pinned: 20 named live behaviours
# (5 embedded runtime tests + 9 controls + 900s proof + effective
# permission + second-attempt rerun + concurrency lock + live-log
# record + handoff). Numerator = items with committed run evidence
# in docs/runtime-coverage.json; gate >=90% (18/20), same floor as
# build coverage. An item leaves the numerator only by losing its
# evidence, never by shrinking this denominator.
RUNTIME_ITEMS = (
    "folder-readback", "heartbeat-liveness", "challenge-last5",
    "stream-identity", "owner-watch",
    "control-plant-off", "control-heartbeat-stale", "control-lossy",
    "control-buffered", "control-diag-tail-broken", "control-diag-hang",
    "control-plant-source-direct", "control-plant-source-lost",
    "control-anomaly", "exact-interleaving-accounting-900s",
    "grafana-effective-permission", "second-attempt-rerun",
    "concurrency-lock", "live-log-record", "handoff-template",
)
RUNTIME_EVIDENCE = "docs/runtime-coverage.json"
# #285 item class spec: workflow path + expected run conclusion.
# Controls red by name, so their clean-audit run concludes
# failure; every other item's run concludes success.
RUNTIME_SPEC = {
    item: (".github/workflows/runner-handoff-120.yml", "success")
    if item == "handoff-template" else
    (".github/workflows/clean-audit.yml",
     "failure" if item.startswith("control-") else "success")
    for item in RUNTIME_ITEMS
}
REPO = "moos-labs/Sherbo-Gsi-attempt"


def runtime_verdict(evidence, verified=None):
    denom = len(RUNTIME_ITEMS)
    if not isinstance(evidence, dict):
        return (f"RUNTIME-COVERAGE 0/{denom} = 0.00% threshold=90%",
                "REJECT runtime-coverage-evidence-invalid shape=not-object")
    unknown = sorted(set(evidence) - set(RUNTIME_ITEMS))
    if unknown:
        return (f"RUNTIME-COVERAGE {len(evidence)}/{denom} "
                f"threshold=90%",
                "REJECT runtime-coverage-unknown-item "
                f"items={','.join(unknown)}")
    for item, ev in sorted(evidence.items()):
        if not isinstance(ev, dict) or set(ev) != {"run", "head"} \
                or not isinstance(ev.get("run"), int) \
                or isinstance(ev.get("run"), bool) or ev["run"] <= 0 \
                or not isinstance(ev.get("head"), str) \
                or not re.fullmatch(r"[0-9a-f]{7,40}", ev["head"]):
            return (f"RUNTIME-COVERAGE {len(evidence)}/{denom} "
                    f"threshold=90%",
                    "REJECT runtime-coverage-evidence-invalid "
                    f"item={item}")
    if verified is not None:
        runs, ancestors = verified
        seen_controls = {}
        for item, ev in sorted(evidence.items()):
            run = runs.get(ev["run"])
            if run is None:
                return (f"RUNTIME-COVERAGE {len(evidence)}/{denom} "
                        f"threshold=90%",
                        "REJECT runtime-evidence-run-missing "
                        f"item={item} run={ev['run']}")
            path, conclusion = RUNTIME_SPEC[item]
            if run.get("path") != path:
                return (f"RUNTIME-COVERAGE {len(evidence)}/{denom} "
                        f"threshold=90%",
                        "REJECT runtime-evidence-workflow-mismatch "
                        f"item={item} run={ev['run']} "
                        f"path={run.get('path')}")
            if run.get("status") != "completed":
                return (f"RUNTIME-COVERAGE {len(evidence)}/{denom} "
                        f"threshold=90%",
                        "REJECT runtime-evidence-not-completed "
                        f"item={item} run={ev['run']} "
                        f"status={run.get('status')}")
            if run.get("conclusion") != conclusion:
                return (f"RUNTIME-COVERAGE {len(evidence)}/{denom} "
                        f"threshold=90%",
                        "REJECT runtime-evidence-conclusion-mismatch "
                        f"item={item} run={ev['run']} "
                        f"conclusion={run.get('conclusion')} "
                        f"want={conclusion}")
            if not str(run.get("head_sha", "")).startswith(ev["head"]):
                return (f"RUNTIME-COVERAGE {len(evidence)}/{denom} "
                        f"threshold=90%",
                        "REJECT runtime-evidence-head-mismatch "
                        f"item={item} run={ev['run']} head={ev['head']} "
                        f"run_head={run.get('head_sha')}")
            if ev["head"] not in ancestors:
                return (f"RUNTIME-COVERAGE {len(evidence)}/{denom} "
                        f"threshold=90%",
                        "REJECT runtime-evidence-head-not-ancestor "
                        f"item={item} head={ev['head']}")
            if item.startswith("control-"):
                if ev["run"] in seen_controls:
                    return (f"RUNTIME-COVERAGE {len(evidence)}/{denom} "
                            f"threshold=90%",
                            "REJECT runtime-evidence-run-reused "
                            f"items={seen_controls[ev['run']]},{item} "
                            f"run={ev['run']}")
                seen_controls[ev["run"]] = item
    covered = len(evidence)
    pct = 100.0 * covered / denom
    line = (f"RUNTIME-COVERAGE {covered}/{denom} = {pct:.2f}% "
            f"threshold=90%")
    if pct < THRESHOLD:
        missing = ",".join(i for i in RUNTIME_ITEMS if i not in evidence)
        return line, ("REJECT runtime-coverage-below-90 "
                      f"covered={covered} denominator={denom} "
                      f"pct={pct:.2f} missing={missing}")
    return line, None


def denominator(path):
    with open(path) as f:
        code = compile(f.read(), path, "exec")
    lines = set()

    def walk(c):
        for _, _, ln in c.co_lines():
            if ln:
                lines.add(ln)
        for k in c.co_consts:
            if isinstance(k, types.CodeType):
                walk(k)

    walk(code)
    return lines


def verdict(name, covered, denom, ratchet):
    pct = 100.0 * covered / denom if denom else 0.0
    line = (f"COVERAGE {name} {covered}/{denom} = {pct:.2f}% "
            f"threshold={THRESHOLD:g}% ratchet={ratchet:g}%")
    if pct < THRESHOLD:
        return line, (f"REJECT coverage-below-90 target={name} "
                      f"covered={covered} denominator={denom} "
                      f"pct={pct:.2f}")
    if pct < ratchet:
        return line, (f"REJECT coverage-ratchet-drop target={name} "
                      f"covered={covered} denominator={denom} "
                      f"pct={pct:.2f} ratchet={ratchet:g}")
    return line, None


def ast_denominator(path):
    with open(path) as f:
        tree = ast.parse(f.read())
    return len({node.lineno for node in ast.walk(tree)
                if isinstance(node, ast.stmt)})


def denominator_verdict(name, denom, pinned):
    if denom != pinned:
        return (f"REJECT coverage-denominator-drift target={name} "
                f"denominator={denom} pinned={pinned}")
    return None


# #451: selective local tracer -- non-target frames return None at
# the call event, so settrace delivers no line events inside test or
# stdlib code; target frames keep the local tracer and record the
# identical hit set (a target call from any frame still gets its
# call event). Returning the tracer for every frame made the ratchet
# step trace the whole suite line by line (245-304 s, 5 m timeout
# kill on main run 52229413561).
def make_tracer(targets, hits):
    cache = {}

    def tracer(frame, event, arg):
        rel = cache.get(frame.f_code.co_filename, False)
        if rel is False:
            rel = targets.get(os.path.abspath(frame.f_code.co_filename))
            cache[frame.f_code.co_filename] = rel
        if rel is None:
            return None
        if event == "line":
            hits[rel].add(frame.f_lineno)
        return tracer

    return tracer


def run(targets_map, test_files, root=ROOT, denominators=None):
    targets = {os.path.join(root, rel): rel for rel in targets_map}
    hits = {rel: set() for rel in targets_map}
    tracer = make_tracer(targets, hits)

    for rel in ("clean", "tools", ""):
        sys.path.insert(0, os.path.join(root, rel))
    previous = sys.gettrace()
    previous_threading = threading.gettrace()
    sys.settrace(tracer)
    threading.settrace(tracer)
    tests_run = 0
    try:
        for rel in test_files:
            path = os.path.join(root, rel)
            with open(path) as f:
                order = re.findall(r"^def (test_\w+)", f.read(), re.M)
            name = "gate_" + re.sub(r"\W", "_", rel)
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            for test_name in order:
                if test_name in EXCLUDED_TESTS:
                    continue
                getattr(module, test_name)()
                tests_run += 1
    finally:
        sys.settrace(previous)
        threading.settrace(previous_threading)
    lines, rejects = [], []
    for rel, ratchet in targets_map.items():
        denom = denominator(os.path.join(root, rel))
        covered = len(hits[rel] & denom)
        line, reject = verdict(rel, covered, len(denom), ratchet)
        lines.append(line)
        if reject:
            rejects.append(reject)
        if denominators is not None and rel in denominators:
            drift = denominator_verdict(
                rel, ast_denominator(os.path.join(root, rel)),
                denominators[rel])
            if drift:
                rejects.append(drift)
    lines.append(f"COVERAGE tests={tests_run} "
                 f"targets={len(targets_map)}")
    return lines, rejects


def _api_get(path, token, attempts=4):
    # bounded retry on transient 403/429 (secondary rate limit):
    # a single transient refusal must not red the gate unnamed;
    # persistent refusal still rejects runtime-evidence-unverified
    # with the path named.
    for attempt in range(attempts):
        req = urllib.request.Request(
            f"https://api.github.com/repos/{REPO}{path}")
        req.add_header("Authorization", f"Bearer {token}")
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("User-Agent", "coverage-gate")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (403, 429) and attempt + 1 < attempts:
                time.sleep(5 * (attempt + 1))
                continue
            raise RuntimeError(
                f"api {path} HTTP {e.code}") from e


def github_fetchers(token):
    def fetch_run(run_id):
        return _api_get(f"/actions/runs/{run_id}", token)

    def fetch_ancestor(head, current):
        data = _api_get(f"/compare/{head}...{current}", token)
        return bool(data) and data.get("status") in ("ahead",
                                                     "identical")

    return fetch_run, fetch_ancestor


def _current_head():
    head = os.environ.get("GITHUB_SHA", "")
    if head:
        return head
    return subprocess.check_output(
        ["git", "-C", ROOT, "rev-parse", "HEAD"],
        text=True).strip()


def main(fetch_run=None, fetch_ancestor=None, current_head=None):
    lines, rejects = run(TARGETS, TEST_FILES,
                         denominators=DENOMINATORS)
    try:
        with open(os.path.join(ROOT, RUNTIME_EVIDENCE)) as f:
            evidence = json.load(f)
    except (OSError, ValueError):
        evidence = None
    verified = None
    if isinstance(evidence, dict) and evidence and all(
            isinstance(ev, dict) and isinstance(ev.get("run"), int)
            and isinstance(ev.get("head"), str)
            for ev in evidence.values()):
        if fetch_run is None:
            token = (os.environ.get("GH_TOKEN")
                     or os.environ.get("GITHUB_TOKEN", ""))
            if token:
                fetch_run, fetch_ancestor = github_fetchers(token)
        if fetch_run is None:
            rejects.append("REJECT runtime-evidence-unverified "
                           "reason=no-token")
        else:
            try:
                current = current_head or _current_head()
                runs = {}
                for run_id in sorted({ev["run"]
                                      for ev in evidence.values()}):
                    runs[run_id] = fetch_run(run_id)
                ancestors = {
                    head for head in {ev["head"]
                                      for ev in evidence.values()}
                    if fetch_ancestor(head, current)}
                verified = (runs, ancestors)
            except Exception as e:
                rejects.append("REJECT runtime-evidence-unverified "
                               f"reason=api-error detail={e}")
    line, reject = runtime_verdict(evidence, verified=verified)
    lines.append(line)
    if verified is not None and not reject:
        lines.append(
            f"RUNTIME-EVIDENCE verified runs={len(verified[0])} "
            f"heads={len(verified[1])} current={current[:8]}")
    if reject:
        rejects.append(reject)
    for line in lines:
        print(line, flush=True)
    for reject in rejects:
        print(reject, flush=True)
    return 1 if rejects else 0


if __name__ == "__main__":
    sys.exit(main())
