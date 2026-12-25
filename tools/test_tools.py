#!/usr/bin/env python3
"""Build-time tests for shipped tools without their own test file
(#139 mutmut_merge; extended #137). Run: python3 tools/test_tools.py"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _cache(path, rows):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE Mutant (id INTEGER, status TEXT, line INTEGER)")
    con.execute("CREATE TABLE MiscData (key TEXT, value TEXT)")
    con.executemany("INSERT INTO Mutant VALUES (?, ?, ?)", rows)
    con.execute("INSERT INTO MiscData VALUES ('baseline_time_elapsed', '1')")
    con.commit()
    con.close()


class _Result:
    def __init__(self, returncode, stdout):
        self.returncode, self.stdout, self.stderr = returncode, stdout, ""


def _merge(caches):
    # in-process (#137): the coverage gate traces mutmut_merge.py
    import contextlib
    import importlib.util
    import io
    spec = importlib.util.spec_from_file_location(
        "mutmut_merge", os.path.join(ROOT, "mutmut_merge.py"))
    merge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(merge)
    with tempfile.TemporaryDirectory() as td:
        paths = []
        for i, rows in enumerate(caches):
            path = os.path.join(td, f"shard-{i}.cache")
            _cache(path, rows)
            paths.append(path)
        out = os.path.join(td, "merged.cache")
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = merge.main(["mutmut_merge.py", "--out", out] + paths)
        except SystemExit as e:
            rc, buf = 2, io.StringIO(str(e))
        stdout = buf.getvalue()
        accounting = {}
        if stdout.splitlines():
            try:
                accounting = json.loads(stdout.splitlines()[0])
            except ValueError:
                accounting = {}
        return _Result(rc, stdout), accounting


# [utest->req~req-058~1]
def test_mutmut_merge_accounting_139():
    # complete union: owner status wins, skipped everywhere is its class
    r, a = _merge([
        [(1, "ok_killed", 10), (2, "skipped", 11), (3, "skipped", 12)],
        [(1, "skipped", 10), (2, "bad_survived", 11), (3, "skipped", 12)],
    ])
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert a == {"shards": 2, "total": 3, "per_shard_owned": [1, 1],
                 "killed": 1, "survived": 1, "timeout": 0,
                 "suspicious": 0, "skipped_all": 1, "untested": 0,
                 "conflicts": [], "other_statuses": {},
                 "complete": True}, a
    # two real statuses conflict by name, exact accounting
    r, a = _merge([[(1, "ok_killed", 10)], [(1, "bad_survived", 10)]])
    assert r.returncode == 1 and "REJECT merge-conflict" in r.stdout, r.stdout
    assert a["conflicts"] == [{"id": 1,
                                "statuses": ["bad_survived", "ok_killed"]}], a
    assert a["per_shard_owned"] == [1, 1] and a["complete"] is False, a
    # untested in any shard is incomplete, never a partial verdict
    r, a = _merge([[(1, "untested", 10)], [(1, "skipped", 10)]])
    assert r.returncode == 1 and "REJECT merge-incomplete" in r.stdout, r.stdout
    assert a == {"shards": 2, "total": 1, "per_shard_owned": [0, 0],
                 "killed": 0, "survived": 0, "timeout": 0,
                 "suspicious": 0, "skipped_all": 0, "untested": 1,
                 "conflicts": [], "other_statuses": {},
                 "complete": False}, a
    # non-status identity is verified, ids never assumed
    r, _ = _merge([[(1, "ok_killed", 10)], [(1, "skipped", 99)]])
    assert r.returncode != 0 and "merge-schema-mismatch" in (
        r.stdout + r.stderr), (r.stdout, r.stderr)
    # usage + unknown status reject by name
    r, _ = _merge([[(1, "weird_status", 10)], [(1, "skipped", 10)]])
    assert r.returncode == 1 and "merge-unknown-status" in r.stdout, r.stdout


# [utest->req~req-052~1]
def test_coverage_scope_137():
    # #137: every shipped python file is in the gate's named
    # denominator set, and every build test file runs in CI +
    # clean-audit fixtures (not only some of them).
    sys.path.insert(0, os.path.join(ROOT, "clean"))
    import coverage_gate
    # derived, not hard-coded: a future shipped .py or test file
    # without gate wiring reds here by name
    shipped, test_files = set(), set()
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames
                       if d not in (".git", "__pycache__")]
        for fn in filenames:
            if fn.endswith(".py"):
                rel = os.path.relpath(os.path.join(dirpath, fn), ROOT)
                (test_files if fn.startswith("test_")
                 else shipped).add(rel)
    assert set(coverage_gate.TARGETS) == shipped, (
        sorted(shipped - set(coverage_gate.TARGETS)),
        sorted(set(coverage_gate.TARGETS) - shipped))
    assert set(coverage_gate.TEST_FILES) == test_files, (
        sorted(test_files - set(coverage_gate.TEST_FILES)),
        sorted(set(coverage_gate.TEST_FILES) - test_files))
    # exact ratchet map pinned by PLAN.md: lowering one reds here
    assert coverage_gate.TARGETS == {
        "clean/log_agent.py": 99.83,
        "clean/coverage_gate.py": 99.05,
        "mutmut_config.py": 100.0,
        "mutmut_merge.py": 93.91,
        "tools/governance_gate.py": 95.55,
        "tools/mutmut_parallel_plan.py": 97.01,
        "tools/validate_dispatch_inputs.py": 100.0,
        "tools/mutmut_grafana.py": 98.54,
        "tools/mutmut_runner.py": 95.83,
    }, coverage_gate.TARGETS
    for wf in (".github/workflows/ci.yml",
               ".github/workflows/clean-audit.yml"):
        text = open(os.path.join(ROOT, wf)).read()
        for test_file in sorted(test_files):
            assert test_file in text, (wf, test_file)
    # shell denominator is named + pinned in the shell fixture
    clean_tests = open(os.path.join(
        ROOT, "clean/test_log_agent.py")).read()
    assert "test_validate_config_shell_137" in clean_tests


# [utest->req~req-052~1]
def test_coverage_gate_units_137():
    sys.path.insert(0, os.path.join(ROOT, "clean"))
    import coverage_gate as gate
    denom = gate.denominator(os.path.join(ROOT, "mutmut_config.py"))
    assert len(denom) > 10, denom
    line, reject = gate.verdict("x.py", 95, 100, 90.0)
    assert reject is None and "95.00%" in line, line
    _, reject = gate.verdict("x.py", 50, 100, 90.0)
    assert "coverage-below-90" in reject, reject
    _, reject = gate.verdict("x.py", 92, 100, 95.0)
    assert "coverage-ratchet-drop" in reject, reject
    # the mechanism itself: synthetic target + test in a temp root
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "clean"))
        os.makedirs(os.path.join(td, "tools"))
        with open(os.path.join(td, "target.py"), "w") as f:
            f.write("def f(x):\n    if x:\n        return 1\n"
                    "    return 2\n")
        with open(os.path.join(td, "test_target.py"), "w") as f:
            f.write("import target\n\n\ndef test_f():\n"
                    "    assert target.f(1) == 1\n\n\n"
                    "def test_seq_lock():\n"
                    "    raise AssertionError('excluded')\n")
        lines, rejects = gate.run({"target.py": 90.0},
                                  ("test_target.py",), root=td)
        assert any("target.py" in l for l in lines), lines
        assert rejects and "coverage-below-90" in rejects[0], rejects
    # tracer unit: target hit, non-target and non-line ignored, cached
    import types as _types
    hits = {"target.py": set()}
    tracer = gate.make_tracer(
        {os.path.join(ROOT, "target.py"): "target.py"}, hits)
    def frame(filename, lineno):
        return _types.SimpleNamespace(
            f_code=_types.SimpleNamespace(co_filename=filename),
            f_lineno=lineno)
    assert tracer(frame(os.path.join(ROOT, "target.py"), 7),
                  "line", None) is tracer
    tracer(frame(os.path.join(ROOT, "target.py"), 8), "line", None)
    tracer(frame(os.path.join(ROOT, "other.py"), 1), "line", None)
    tracer(frame(os.path.join(ROOT, "target.py"), 9), "call", None)
    assert hits == {"target.py": {7, 8}}, hits
    _, reject = gate.verdict("empty.py", 0, 0, 90.0)
    assert "coverage-below-90" in reject, reject
    # main() wiring: prints lines + rejects, exit code follows rejects
    import contextlib
    import io
    saved_run = gate.run
    saved_evidence = gate.RUNTIME_EVIDENCE
    # #222 main() also gates runtime coverage; unit-isolate it with a
    # full-evidence temp file (committed evidence gated separately)
    import json as _json
    with tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False) as _f:
        _json.dump({item: {"run": 12345678901, "head": "abc1234"}
                    for item in gate.RUNTIME_ITEMS}, _f)
        gate.RUNTIME_EVIDENCE = _f.name
    try:
        gate.run = lambda *a: (["COVERAGE x 1/1"], ["REJECT y"])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert gate.main() == 1
        assert "COVERAGE x" in buf.getvalue()
        assert "REJECT y" in buf.getvalue()
        gate.run = lambda *a: (["COVERAGE x 1/1"], [])
        with contextlib.redirect_stdout(io.StringIO()):
            assert gate.main() == 0
        # missing runtime evidence file rejects, never silently passes
        gate.RUNTIME_EVIDENCE = "/tmp/no-such-runtime-evidence.json"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert gate.main() == 1
        assert "runtime-coverage-evidence-invalid" in buf.getvalue()
    finally:
        gate.run = saved_run
        gate.RUNTIME_EVIDENCE = saved_evidence
        os.unlink(_f.name)


# [utest->req~req-058~1]
def test_mutmut_config_pre_mutation_137():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "mutmut_config", os.path.join(ROOT, "mutmut_config.py"))
    mc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mc)

    class Cfg:
        coverage_data = None
        test_command = "pytest"

    class Ctx:
        def __init__(self, line, filename="clean/log_agent.py"):
            self.current_line_index = line
            self.filename = filename
            self.skip = False
            self.config = Cfg()

    saved = os.environ.pop("MUTMUT_SHARD", None)
    try:
        ctx = Ctx(3)
        mc.pre_mutation(ctx)
        assert ctx.skip is False and ctx.config.test_command == "pytest"
        os.environ["MUTMUT_SHARD"] = "0/32"
        ctx = Ctx(3)
        mc.pre_mutation(ctx)
        assert ctx.skip is True  # line 3 owned by shard 3, not 0
        os.environ["MUTMUT_SHARD"] = "3/32"
        ctx = Ctx(3)
        ctx.config.coverage_data = {
            os.path.abspath("clean/log_agent.py"): {
                4: ["clean/test_log_agent.py::test_alpha|run",
                    "clean/test_log_agent.py::test_beta|run",
                    "clean/test_log_agent.py::test_alpha|run",
                    "", "no-context"]}}
        mc.pre_mutation(ctx)
        assert ctx.skip is False
        assert '-k "test_alpha or test_beta"' in \
            ctx.config.test_command, ctx.config.test_command
        # shard-copy path falls back to the clean/log_agent.py entry
        ctx = Ctx(3, filename="/tmp/s3/clean/log_agent.py")
        ctx.config.coverage_data = {
            "/elsewhere/clean/log_agent.py": {
                4: ["clean/test_log_agent.py::test_gamma|run"]}}
        mc.pre_mutation(ctx)
        assert "test_gamma" in ctx.config.test_command
        # invalid shard env rejects through pre_mutation too
        os.environ["MUTMUT_SHARD"] = "bogus"
        try:
            mc.pre_mutation(Ctx(3))
            raise AssertionError("bogus shard accepted")
        except ValueError as e:
            assert "mutmut-shard-invalid" in str(e), e
    finally:
        os.environ.pop("MUTMUT_SHARD", None)
        if saved is not None:
            os.environ["MUTMUT_SHARD"] = saved


# [utest->req~req-041~1]
def test_dispatch_validator_main_137():
    import contextlib
    import io
    import runpy
    path = os.path.join(ROOT, "tools/validate_dispatch_inputs.py")
    saved_argv, saved_env = sys.argv, dict(os.environ)
    try:
        sys.argv = [path, "coverage-mutmut"]
        os.environ.update(ISSUE="137")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            runpy.run_path(path, run_name="__main__")  # success: no exit
        assert "INPUTS OK kind=coverage-mutmut issue=137" in \
            buf.getvalue(), buf.getvalue()
        os.environ.update(ISSUE="0")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            try:
                runpy.run_path(path, run_name="__main__")
                raise AssertionError("no exit")
            except SystemExit as e:
                assert e.code == 1, e.code
        assert "issue-invalid" in buf.getvalue(), buf.getvalue()
        # planner CLI entry prints the plan JSON
        sys.argv = [os.path.join(ROOT, "tools/mutmut_parallel_plan.py"),
                    os.path.join(ROOT, "mutmut-parallel.template.yml")]
        for k in ("TOTAL_SHARDS", "RUNNERS", "PARALLEL_PER_RUNNER",
                  "SHARD_SUBSET", "RESUME", "CHECKPOINT_INTERVAL_S"):
            os.environ.pop(k, None)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            runpy.run_path(sys.argv[0], run_name="__main__")
        assert json.loads(buf.getvalue())["total_shards"] == 32
    finally:
        sys.argv = saved_argv
        os.environ.clear()
        os.environ.update(saved_env)


# [utest->req~req-058~1]
def test_mutmut_parallel_guard_160():
    # #160: an allocating mutant OOM-killed the whole group0 job in
    # #121 run 51604536279 (ram=99%, no final comment, sibling shards
    # lost) and a hanging mutant held shard17 ~33 min. Issue #160
    # specifies a 3 GiB per-shard address-space limit and a hard
    # test-runner timeout; the live-progress comment states the
    # guard so live evidence shows it armed. The cap is a
    # per-process bound only: 8 concurrent shards can still exhaust
    # runner memory in aggregate, so no text may claim it prevents
    # a job OOM (review findings, PR #161).
    wf = open(os.path.join(
        ROOT, ".github/workflows/mutmut-parallel.yml")).read()
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    lines = wf.splitlines()
    # exact executed launch line: neither the live-progress guard
    # line nor a comment (elsewhere or same-line) may satisfy this
    # gate after the real limit is removed
    launch = [line.strip() for line in lines
              if "exec setsid" in line and "MUTMUT_SHARD=" in line]
    assert launch == [
        '( cd "/tmp/s$shard" && exec setsid env '
        'MUTMUT_SHARD="$shard/$TOTAL_SHARDS" PYTHONUNBUFFERED=1 '
        "bash -c 'ulimit -v 3145728; mutmut run "
        "--paths-to-mutate clean/log_agent.py --tests-dir clean "
        '--runner "python3 /tmp/mutmut_runner.py" '
        "--use-coverage --rerun-all > out 2>&1; echo $? > rc' ) &"
    ], ("per-shard guard launch command missing", launch)
    progress = [line for line in lines
                if line.strip().startswith("progress_body()")]
    assert len(progress) == 1, ("progress_body line", progress)
    # anchored in the executed sequence, before the redirect that
    # ends the function definition: a trailing comment cannot spoof
    assert ('; echo "guard: per-shard ulimit -v 3145728 (3GiB), '
            'runner group-kill timeout 300s (#160)"; '
            'python3 /tmp/util.py 2>/dev/null || '
            'echo "util: unavailable";'
            in progress[0]
            and progress[0].rstrip().endswith(
                "} > /tmp/progress.md; }")), \
        "live-progress guard line missing"
    assert "`ulimit -v 3145728`" in plan, "PLAN guard value drift"
    assert "per-process bound only" in plan, \
        "PLAN aggregate-memory caveat missing"
    assert "1572864" not in wf + plan, "stale 1.5 GiB guard value"
    assert "cannot OOM the job" not in wf + plan, \
        "guard protection overclaimed"
    # shard11 hang (run 51618541026): `timeout` killed pytest but a
    # grandchild held the stdout pipe and mutmut waited for EOF.
    # The runner wrapper starts pytest in its own session and
    # kills the whole process group on timeout.
    runner = open(os.path.join(ROOT, "tools/mutmut_runner.py")).read()
    assert "cp tools/mutmut_runner.py /tmp/mutmut_runner.py" in wf
    assert "start_new_session=True" in runner, "runner session missing"
    assert "os.killpg(p.pid, signal.SIGTERM)" in runner, \
        "runner group TERM missing"
    assert "os.killpg(p.pid, signal.SIGKILL)" in runner, \
        "runner group KILL missing"
    assert "p.wait(timeout=300)" in runner, "runner 300s cap missing"


# [utest->req~req-058~1]
def test_mutmut_runner_exit_map_185():
    # mutmut 2.5.1 tests_pass: returncode != 1 means SURVIVED, so
    # pytest exit 2 (collection), 4 (usage), 5 (no tests) must be
    # mapped to 1 by the runner wrapper or kills do not transfer.
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "mutmut_runner", os.path.join(ROOT, "tools/mutmut_runner.py"))
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)
    assert mr.map_exit(0) == 0
    for rc in list(range(-255, 0)) + list(range(1, 256)):
        assert mr.map_exit(rc) == 1, rc
    # main(): timeout kills group TERM then KILL, exit mapped to 1
    sp = subprocess
    calls = []
    class FakeP:
        pid = 4242
        def __init__(self, *a, **k):
            calls.append(("popen", a, k))
            self.waits = 0
        def wait(self, timeout=None):
            self.waits += 1
            if self.waits < 3:
                raise sp.TimeoutExpired("pytest", timeout)
            return -9
    saved_popen, saved_killpg = mr.subprocess.Popen, mr.os.killpg
    mr.subprocess.Popen = FakeP
    mr.os.killpg = lambda pid, sig: calls.append(("killpg", pid, sig))
    try:
        assert mr.main(["-k", "x"]) == 1
    finally:
        mr.subprocess.Popen, mr.os.killpg = saved_popen, saved_killpg
    assert [c[0] for c in calls] == ["popen", "killpg", "killpg"], calls
    # main() normal run (cubic P2 on #186): pytest exit 2 returned by
    # wait() must come back as 1, exit 0 as 0, argv passed through
    def make_normal_p(rc, seen):
        class NormalP:
            pid = 4243
            def __init__(self, *a, **k):
                seen.append((a, k))
            def wait(self, timeout=None):
                seen.append(("wait", timeout))
                return rc
        return NormalP
    for rc, want in ((2, 1), (4, 1), (5, 1), (0, 0)):
        seen = []
        mr.subprocess.Popen = make_normal_p(rc, seen)
        arg = f"node-{rc}-distinct"
        try:
            assert mr.main(["-k", arg]) == want, (rc, want)
        finally:
            mr.subprocess.Popen = saved_popen
        assert seen[0][0][0] == [mr.sys.executable, "-m", "pytest", "-x",
            "-q", "-p", "no:cacheprovider", "clean/test_log_agent.py",
            "-k", arg], seen
        assert seen[0][1] == {"start_new_session": True}, seen
        assert seen[1] == ("wait", 300), seen
    wf = open(os.path.join(
        ROOT, ".github/workflows/mutmut-parallel.yml")).read()
    assert "tools/mutmut_runner.py" in wf, "workflow runner drift"
    assert "cat > /tmp/mutmut_runner.py" not in wf, "inline runner back"


# [utest->req~req-051~1,req~req-052~1]
def test_runtime_coverage_denominator_222():
    # #222: runtime coverage has a pinned denominator (20 named live
    # behaviours) and a >=90% gate over committed run evidence;
    # unknown/malformed evidence and a drop below 90 reject by name.
    import json as _json
    sys.path.insert(0, os.path.join(ROOT, "clean"))
    import coverage_gate as gate
    assert len(gate.RUNTIME_ITEMS) == 20, gate.RUNTIME_ITEMS
    assert len(set(gate.RUNTIME_ITEMS)) == 20
    for item in ("folder-readback", "heartbeat-liveness",
                 "challenge-last5", "stream-identity", "owner-watch",
                 "control-plant-off", "control-anomaly",
                 "exact-interleaving-accounting-900s",
                 "grafana-effective-permission",
                 "second-attempt-rerun", "concurrency-lock",
                 "live-log-record", "handoff-template"):
        assert item in gate.RUNTIME_ITEMS, item
    full = {item: {"run": 12345678901, "head": "abc1234"}
            for item in gate.RUNTIME_ITEMS}
    line, reject = gate.runtime_verdict(full)
    assert reject is None and "20/20 = 100.00%" in line, (line, reject)
    # 18/20 = 90 exactly passes; 17/20 = 85 rejects by name
    eighteen = dict(list(full.items())[:18])
    line, reject = gate.runtime_verdict(eighteen)
    assert reject is None and "18/20 = 90.00%" in line, (line, reject)
    line, reject = gate.runtime_verdict(dict(list(full.items())[:17]))
    assert "runtime-coverage-below-90" in reject, reject
    for bad, want in (
            ({**full, "invented": {"run": 1, "head": "abc1234"}},
             "runtime-coverage-unknown-item"),
            ({**full, "owner-watch": {"run": "x", "head": "abc1234"}},
             "runtime-coverage-evidence-invalid"),
            ({**full, "owner-watch": {"run": 123, "head": "zz"}},
             "runtime-coverage-evidence-invalid"),
            ("not-a-dict", "runtime-coverage-evidence-invalid")):
        line, reject = gate.runtime_verdict(bad)
        assert want in reject, (want, reject)
    # committed evidence file is the gate input and must pass >=90
    path = os.path.join(ROOT, "docs/runtime-coverage.json")
    evidence = _json.load(open(path))
    line, reject = gate.runtime_verdict(evidence)
    assert reject is None, (line, reject)

# [utest->req~req-053~1]
def test_cli_missing_args_named_reject_217():
    # #217: shipped CLIs without required args reject by name, never a
    # traceback (merge usage/cache, planner template path).
    sys.path.insert(0, ROOT)
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import mutmut_merge
    import mutmut_parallel_plan
    for argv in (["mutmut_merge.py"], ["mutmut_merge.py", "--out"],
                 ["mutmut_merge.py", "--out", "merged.db"]):
        try:
            mutmut_merge.main(argv); raise AssertionError(argv)
        except SystemExit as e:
            assert "REJECT merge-usage" in str(e), e
    with tempfile.TemporaryDirectory() as td:
        try:
            mutmut_merge.main(["mutmut_merge.py", "--out",
                               os.path.join(td, "merged.db"),
                               os.path.join(td, "missing.db")])
            raise AssertionError("missing cache accepted")
        except SystemExit as e:
            assert "REJECT merge-cache-unreadable" in str(e), e
        try:
            mutmut_parallel_plan.parse_template(
                os.path.join(td, "missing.yml"))
            raise AssertionError("missing template accepted")
        except SystemExit as e:
            assert "REJECT mutmut-parallel-plan template-missing" in str(e), e


if __name__ == "__main__":
    test_cli_missing_args_named_reject_217()
    test_mutmut_runner_exit_map_185()
    test_mutmut_parallel_guard_160()
    test_mutmut_merge_accounting_139()
    test_coverage_scope_137()
    test_coverage_gate_units_137()
    test_mutmut_config_pre_mutation_137()
    test_dispatch_validator_main_137()
    test_runtime_coverage_denominator_222()
    print("tools tests PASS")
