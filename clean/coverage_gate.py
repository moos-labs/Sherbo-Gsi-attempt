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
import importlib.util
import json
import os
import re
import sys
import threading
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THRESHOLD = 90.0  # plan floor, every target
# ratchet per target: measured on main, never drops (PLAN.md table)
TARGETS = {
    "clean/log_agent.py": 99.83,  # 1884/1887 = 99.84% fresh 2026-12-25 (#208)
    "clean/coverage_gate.py": 99.05,
    "mutmut_config.py": 100.0,
    "mutmut_merge.py": 93.91,
    "tools/governance_gate.py": 95.55,
    "tools/mutmut_parallel_plan.py": 97.01,
    "tools/validate_dispatch_inputs.py": 100.0,
    "tools/mutmut_grafana.py": 98.54,  # 136/138 after #224 rejects test
    "tools/mutmut_runner.py": 95.83,  # #185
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


def runtime_verdict(evidence):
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


def make_tracer(targets, hits):
    cache = {}

    def tracer(frame, event, arg):
        if event == "line":
            filename = frame.f_code.co_filename
            rel = cache.get(filename, False)
            if rel is False:
                rel = targets.get(os.path.abspath(filename))
                cache[filename] = rel
            if rel is not None:
                hits[rel].add(frame.f_lineno)
        return tracer

    return tracer


def run(targets_map, test_files, root=ROOT):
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
    lines.append(f"COVERAGE tests={tests_run} "
                 f"targets={len(targets_map)}")
    return lines, rejects


def main():
    lines, rejects = run(TARGETS, TEST_FILES)
    try:
        with open(os.path.join(ROOT, RUNTIME_EVIDENCE)) as f:
            evidence = json.load(f)
    except (OSError, ValueError):
        evidence = None
    line, reject = runtime_verdict(evidence)
    lines.append(line)
    if reject:
        rejects.append(reject)
    for line in lines:
        print(line, flush=True)
    for reject in rejects:
        print(reject, flush=True)
    return 1 if rejects else 0


if __name__ == "__main__":
    sys.exit(main())
