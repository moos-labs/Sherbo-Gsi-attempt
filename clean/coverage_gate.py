#!/usr/bin/env python3
"""Build-time coverage gate (#49). Definition pinned in PLAN.md Tests:
whole-file clean/log_agent.py; denominator = distinct lines in its
code-object line tables (co_lines); numerator = settrace +
threading.settrace line events while running every test_* in
clean/test_log_agent.py in file order except test_seq_lock
(multiprocessing), import of log_agent included. No line is excluded
from the denominator. Below 90% rejects by name; the ratchet is that
coverage on this definition never drops (PLAN.md records the measured
value on main). Run from the repo root:

    python3 clean/coverage_gate.py
"""
import os, re, sys, threading, types

TARGET = os.path.abspath(os.path.join(os.path.dirname(__file__), "log_agent.py"))
TESTS = os.path.join(os.path.dirname(__file__), "test_log_agent.py")
THRESHOLD = 90.0  # plan floor
RATCHET = 99.52  # measured 1694/1702 after #125/#126/#127; never drops (PLAN.md)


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


def main():
    denom = denominator(TARGET)
    hit = set()
    def tracer(frame, event, arg):
        if frame.f_code.co_filename == TARGET and event == "line":
            hit.add(frame.f_lineno)
        return tracer
    sys.path.insert(0, os.path.dirname(TARGET))
    with open(TESTS) as f:
        order = re.findall(r"^def (test_\w+)", f.read(), re.M)
    sys.settrace(tracer)
    threading.settrace(tracer)
    try:
        import test_log_agent
        for name in order:
            if name == "test_seq_lock":  # multiprocessing, pinned exclusion
                continue
            getattr(test_log_agent, name)()
    finally:
        sys.settrace(None)
        threading.settrace(None)
    covered = len(hit & denom)
    pct = 100.0 * covered / len(denom)
    print(f"COVERAGE clean/log_agent.py {covered}/{len(denom)} = {pct:.2f}% "
          f"threshold={THRESHOLD:g}% ratchet={RATCHET:g}% "
          f"tests={len(order) - 1}", flush=True)
    if pct < THRESHOLD:
        print(f"REJECT coverage-below-90 covered={covered} "
              f"denominator={len(denom)} pct={pct:.2f}", flush=True)
        return 1
    if pct < RATCHET:
        print(f"REJECT coverage-ratchet-drop covered={covered} "
              f"denominator={len(denom)} pct={pct:.2f} ratchet={RATCHET:g}",
              flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
