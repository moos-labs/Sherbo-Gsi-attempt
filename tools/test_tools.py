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


# [utest->req~req-052~1]
def test_mutmut207_coverage_gate_survivors_exact():
    # #207 run 51863358813 coverage_gate survivors/suspicious exact,
    # first in file so covering-test selection kills the __main__
    # guard mutant in ms, not after a full-suite rerun. Equivalents
    # 4575/4724: docs/mutmut-survivors-207.md.
    import contextlib, io, json as _json, types
    import urllib.error, urllib.request
    sys.path.insert(0, os.path.join(ROOT, "clean"))
    import coverage_gate as gate
    doc = open(os.path.join(
        ROOT, "docs/mutmut-survivors-207.md")).read()
    assert "51863358813 coverage_gate/log_agent" in doc, doc[-500:]
    # runtime_verdict verified defects: full tuple exact, never a
    # substring (fstring-wrap and dict-key mutants survive those)
    ev = {"folder-readback": {"run": 42, "head": "abc1234"}}
    good = {"path": ".github/workflows/clean-audit.yml",
            "status": "completed", "conclusion": "success",
            "head_sha": "abc1234" + "0" * 33}
    def verdict(run=None, ancestors=None, evidence=None):
        return gate.runtime_verdict(
            evidence if evidence is not None else ev,
            verified=({42: run if run is not None else good},
                      ancestors if ancestors is not None
                      else {"abc1234"}))
    line1 = "RUNTIME-COVERAGE 1/20 threshold=90%"
    assert verdict({**good, "path": ".github/workflows/ci.yml"}) == (
        line1, "REJECT runtime-evidence-workflow-mismatch "
        "item=folder-readback run=42 "
        "path=.github/workflows/ci.yml")
    assert verdict({**good, "status": "in_progress"}) == (
        line1, "REJECT runtime-evidence-not-completed "
        "item=folder-readback run=42 status=in_progress")
    assert verdict({**good, "conclusion": "failure"}) == (
        line1, "REJECT runtime-evidence-conclusion-mismatch "
        "item=folder-readback run=42 conclusion=failure "
        "want=success")
    assert verdict({**good, "head_sha": "f" * 40}) == (
        line1, "REJECT runtime-evidence-head-mismatch "
        "item=folder-readback run=42 head=abc1234 "
        "run_head=" + "f" * 40)
    assert verdict(ancestors=set()) == (
        line1, "REJECT runtime-evidence-head-not-ancestor "
        "item=folder-readback head=abc1234")
    reused = {"control-plant-off": {"run": 42, "head": "abc1234"},
              "control-lossy": {"run": 42, "head": "abc1234"}}
    assert verdict({**good, "conclusion": "failure"},
                   evidence=reused) == (
        "RUNTIME-COVERAGE 2/20 threshold=90%",
        "REJECT runtime-evidence-run-reused "
        "items=control-lossy,control-plant-off run=42")
    # _api_get: headers/timeout/attempts/sleep exact
    class Resp:
        def __init__(self, payload): self._b = _json.dumps(payload).encode()
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return self._b
    saved = (urllib.request.urlopen, gate.time, gate.subprocess,
             gate.run, gate.ROOT, gate.github_fetchers)
    saved_env = {k: os.environ.pop(k, None) for k in
                 ("GH_TOKEN", "GITHUB_TOKEN", "GITHUB_SHA")}
    try:
        def api(queue, **kw):
            calls, sleeps = [], []
            def opener(req, timeout=None):
                calls.append((req, timeout))
                item = queue.pop(0)
                if isinstance(item, int):
                    raise urllib.error.HTTPError(
                        req.full_url, item, "e", None, None)
                return Resp(item)
            urllib.request.urlopen = opener
            gate.time = types.SimpleNamespace(sleep=sleeps.append)
            try:
                return gate._api_get("/actions/runs/42", "tok207",
                                     **kw), calls, sleeps
            except RuntimeError as e:
                return str(e), calls, sleeps
        out, calls, sleeps = api([{"id": 42}])
        assert out == {"id": 42} and sleeps == [], (out, sleeps)
        req, timeout = calls[0]
        assert req.full_url == (
            "https://api.github.com/repos/moos-labs/"
            "Sherbo-Gsi-attempt/actions/runs/42"), req.full_url
        assert timeout == 30, timeout
        assert req.get_header("Authorization") == "Bearer " + "tok207"
        assert req.get_header("Accept") == \
            "application/vnd.github+json", req.headers
        assert req.headers.get("User-agent") == "coverage-gate", \
            req.headers
        # default attempts=4 exact: 4 calls, sleeps 5/10/15 only
        out, calls, sleeps = api([403] * 9)
        assert out == "api /actions/runs/42 HTTP 403", out
        assert len(calls) == 4 and sleeps == [5, 10, 15], \
            (len(calls), sleeps)
        # attempts=2: one retry only (attempt+1<attempts exact)
        out, calls, sleeps = api([403] * 9, attempts=2)
        assert len(calls) == 2 and sleeps == [5], (len(calls), sleeps)
        # 500 never retries; 429 retries once then succeeds
        out, calls, sleeps = api([500, {"id": 1}])
        assert out == "api /actions/runs/42 HTTP 500", out
        assert len(calls) == 1 and sleeps == [], (len(calls), sleeps)
        out, calls, sleeps = api([429, {"id": 2}])
        assert out == {"id": 2} and sleeps == [5], (out, sleeps)
        # fetch_ancestor: exact compare URL, status mapping exact
        seen = []
        def opener2(req, timeout=None):
            seen.append((req.full_url, timeout))
            return Resp({"status": "identical"})
        urllib.request.urlopen = opener2
        fetch_run, fetch_ancestor = gate.github_fetchers("tok207")
        assert fetch_ancestor("abc1234", "def5678") is True
        assert seen == [(
            "https://api.github.com/repos/moos-labs/"
            "Sherbo-Gsi-attempt/compare/abc1234...def5678", 30)], seen
        # _current_head: env absent falls back to git exact, never a
        # mutated default; env present wins exact
        git_calls = []
        gate.subprocess = types.SimpleNamespace(
            check_output=lambda *a, **k: git_calls.append((a, k))
            or "c" * 40 + "\n")
        assert gate._current_head() == "c" * 40
        assert git_calls == [(
            (["git", "-C", gate.ROOT, "rev-parse", "HEAD"],),
            {"text": True})], git_calls
        os.environ["GITHUB_SHA"] = "d" * 40
        assert gate._current_head() == "d" * 40
        del os.environ["GITHUB_SHA"]
        # main(): empty evidence never enters the verified path;
        # malformed head never fetches; token env exact both names
        gate.run = lambda *a, **k: ([], [])
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "docs"))
            gate.ROOT = td
            def main_with(evidence, **kw):
                with open(os.path.join(
                        td, "docs/runtime-coverage.json"), "w") as f:
                    _json.dump(evidence, f)
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = gate.main(**kw)
                return rc, buf.getvalue()
            rc, out = main_with({})
            assert rc == 1 and out == (
                "RUNTIME-COVERAGE 0/20 = 0.00% threshold=90%\n"
                "REJECT runtime-coverage-below-90 covered=0 "
                "denominator=20 pct=0.00 missing="
                + ",".join(gate.RUNTIME_ITEMS) + "\n"), out
            def no_fetch(run_id):
                raise AssertionError("fetch on malformed evidence")
            rc, out = main_with(
                {"folder-readback": {"run": 42, "head": 123}},
                fetch_run=no_fetch,
                fetch_ancestor=lambda h, c: True,
                current_head="a" * 40)
            assert rc == 1 and out == (
                "RUNTIME-COVERAGE 1/20 threshold=90%\n"
                "REJECT runtime-coverage-evidence-invalid "
                "item=folder-readback\n"), out
            full = {item: {"run": 100 + i, "head": "abc1234"}
                    for i, item in enumerate(gate.RUNTIME_ITEMS)}
            by_run = {100 + i: gate.RUNTIME_SPEC[item]
                      for i, item in enumerate(gate.RUNTIME_ITEMS)}
            def fetch_ok(run_id):
                path, conclusion = by_run[run_id]
                return {"path": path, "status": "completed",
                        "conclusion": conclusion,
                        "head_sha": "abc1234" + "0" * 33}
            for env_name, token in (("GITHUB_TOKEN", "tok-gh"),
                                    ("GH_TOKEN", "tok-gh2")):
                os.environ.pop("GH_TOKEN", None)
                os.environ.pop("GITHUB_TOKEN", None)
                os.environ[env_name] = token
                made = []
                gate.github_fetchers = lambda tok: (
                    made.append(tok),
                    (fetch_ok, lambda h, c: True))[1]
                rc, out = main_with(full, current_head="a" * 40)
                assert made == [token], (env_name, made)
                assert rc == 0 and out == (
                    "RUNTIME-COVERAGE 20/20 = 100.00% threshold=90%\n"
                    "RUNTIME-EVIDENCE verified runs=20 heads=1 "
                    "current=aaaaaaaa\n"), out
    finally:
        (urllib.request.urlopen, gate.time, gate.subprocess,
         gate.run, gate.ROOT, gate.github_fetchers) = saved
        for k, v in saved_env.items():
            if v is not None:
                os.environ[k] = v
    # __main__ guard exact both ways, early (4761 suspicious)
    import builtins, runpy
    src = open(os.path.join(ROOT, "clean/coverage_gate.py")).read()
    src = src.replace("sys.exit(main())", "print('GATE-MAIN207')")
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "mod.py")
        open(path, "w").write(src)
        for run_name, want in (("mod207", []),
                               ("__main__", ["GATE-MAIN207"])):
            got, orig_print = [], builtins.print
            builtins.print = lambda *a, **k: got.append(a[0])
            try:
                runpy.run_path(path, run_name=run_name)
            finally:
                builtins.print = orig_print
            assert got == want, (run_name, got)


# [utest->req~req-058~1]
def test_mutmut_merge_accounting_139():
    # complete union: owner status wins, skipped everywhere is its class
    r, a = _merge([
        [(1, "ok_killed", 10), (2, "skipped", 11), (3, "skipped", 12)],
        [(1, "skipped", 10), (2, "bad_survived", 11), (3, "skipped", 12)],
    ])
    assert r.returncode == 1, (r.stdout, r.stderr)  # #287 skipped_all
    assert a == {"shards": 2, "total": 3, "per_shard_owned": [1, 1],
                 "killed": 1, "survived": 1, "timeout": 0,
                 "suspicious": 0, "skipped_all": 1, "untested": 0,
                 "conflicts": [], "other_statuses": {},
                 "complete": False}, a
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
    # clean-audit fixtures (not only some of them; #475: there
    # via coverage_gate TEST_FILES, paths pinned by the OFT line).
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
        "clean/log_agent.py": 99.90,
        "clean/coverage_gate.py": 98.23,
        "mutmut_config.py": 100.0,
        "mutmut_merge.py": 98.19,
        "tools/governance_gate.py": 96.53,
        "tools/mutmut_parallel_plan.py": 100.0,
        "tools/validate_dispatch_inputs.py": 100.0,
        "tools/mutmut_grafana.py": 99.31,
        "tools/mutmut_runner.py": 95.40,
        "tools/mutmut_silence_watchdog.py": 99.45,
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
        before_path = list(sys.path)
        before_trace = sys.gettrace()
        import threading
        before_threading = threading.gettrace()
        def thread_hook(frame, event, arg):
            return None
        # distinct threading hook only: replacing the main hook here
        # would blind the outer coverage tracer for gate.run itself
        threading.settrace(thread_hook)
        try:
            lines, rejects = gate.run({"target.py": 90.0},
                                      ("test_target.py",), root=td)
            assert sys.gettrace() is before_trace, sys.gettrace()
            assert threading.gettrace() is thread_hook, \
                threading.gettrace()
        finally:
            threading.settrace(before_threading)
        assert sys.path[:3] == [os.path.join(td, ""),
                                os.path.join(td, "tools"),
                                os.path.join(td, "clean")], sys.path[:3]
        sys.path[:] = before_path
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
    saved_verdict = gate.runtime_verdict
    gate.runtime_verdict = lambda ev, verified=None: (
        "RUNTIME-COVERAGE 20/20 = 100.00% threshold=90%", None)
    fake_fetch = dict(
        fetch_run=lambda rid: {"path": "x", "conclusion": "success",
                               "status": "completed",
                               "head_sha": "abc1234" + "0" * 33},
        fetch_ancestor=lambda head, cur: True,
        current_head="a" * 40)
    try:
        gate.run = lambda *a, **k: (["COVERAGE x 1/1"], ["REJECT y"])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert gate.main(**fake_fetch) == 1
        assert "COVERAGE x" in buf.getvalue()
        assert "REJECT y" in buf.getvalue()
        assert "RUNTIME-EVIDENCE verified runs=1 heads=1" in \
            buf.getvalue(), buf.getvalue()
        gate.run = lambda *a, **k: (["COVERAGE x 1/1"], [])
        with contextlib.redirect_stdout(io.StringIO()):
            assert gate.main(**fake_fetch) == 0
        # missing runtime evidence file rejects, never silently passes
        gate.runtime_verdict = saved_verdict
        gate.RUNTIME_EVIDENCE = "/tmp/no-such-runtime-evidence.json"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert gate.main() == 1
        assert "runtime-coverage-evidence-invalid" in buf.getvalue()
    finally:
        gate.run = saved_run
        gate.runtime_verdict = saved_verdict
        gate.RUNTIME_EVIDENCE = saved_evidence
        os.unlink(_f.name)


# [demonstration: req-056]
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
        assert ctx.config.test_command == (
            'pytest "clean/test_log_agent.py::test_alpha" '
            '"clean/test_log_agent.py::test_beta"'), \
            ctx.config.test_command
        # shard-copy path falls back to the clean/log_agent.py entry
        ctx = Ctx(3, filename="/tmp/s3/clean/log_agent.py")
        ctx.config.coverage_data = {
            "/elsewhere/clean/log_agent.py": {
                4: ["clean/test_log_agent.py::test_gamma|run"]}}
        mc.pre_mutation(ctx)
        assert ctx.config.test_command == (
            'pytest "clean/test_log_agent.py::test_gamma"'), \
            ctx.config.test_command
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
        'MUTMUT_SHARD="$shard/$TOTAL_SHARDS" '
        'ENHANCED_SHARD_MARKER="enh-$GITHUB_RUN_ID-$GROUP-$shard" '
        'MUTMUT_BASELINE_SLOTS=2 '
        'PYTHONUNBUFFERED=1 '
        "bash -c 'ulimit -v 3145728; python3 "
        "/tmp/mutmut_runner.py --enhanced "
        "--paths-to-mutate clean/log_agent.py,clean/coverage_gate.py,"
        "mutmut_config.py,mutmut_merge.py,tools/governance_gate.py,"
        "tools/mutmut_parallel_plan.py,"
        "tools/validate_dispatch_inputs.py,tools/mutmut_grafana.py,"
        "tools/mutmut_runner.py,tools/mutmut_silence_watchdog.py --tests-dir clean,tools "
        "--use-coverage --rerun-all > out 2>&1; echo $? > rc' ) &"
    ], ("per-shard guard launch command missing", launch)
    progress = [line for line in lines
                if line.strip().startswith("progress_body()")]
    assert len(progress) == 1, ("progress_body line", progress)
    # anchored in the executed sequence: a trailing comment cannot spoof
    body = wf[wf.index("progress_body() {"):wf.index("checkpoint_shard() {")]
    assert ('echo "guard: per-shard ulimit -v 3145728 (3GiB), '
            'runner group-kill timeout 300s (#160)"' in body
            and "REJECT mutmut-util-unavailable" in body
            and "} > /tmp/progress.md" in body), \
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


# [demonstration: req-056]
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
        assert mr.main(["tools/test_tools.py::test_x"]) == 1
    finally:
        mr.subprocess.Popen, mr.os.killpg = saved_popen, saved_killpg
    assert [c[0] for c in calls] == ["popen", "killpg", "killpg"], calls
    # timeout with clean SIGTERM exit (cubic #399): a pytest
    # handling TERM and exiting 0 must not turn the 300s
    # timeout into a pass
    class CleanTermP:
        pid = 4246
        def __init__(self, *a, **k):
            self.waits = 0
        def wait(self, timeout=None):
            self.waits += 1
            if self.waits == 1:
                raise sp.TimeoutExpired("pytest", timeout)
            return 0
    mr.subprocess.Popen = CleanTermP
    mr.os.killpg = lambda pid, sig: None
    try:
        assert mr.main(["tools/test_tools.py::test_clean_term"]) == 1, \
            "timed-out run passed on clean SIGTERM exit (#398)"
    finally:
        mr.subprocess.Popen, mr.os.killpg = saved_popen, saved_killpg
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
        arg = f"tools/test_tools.py::test_node_{rc}"
        try:
            assert mr.main([arg]) == want, (rc, want)
        finally:
            mr.subprocess.Popen = saved_popen
        assert seen[0][0][0] == [mr.sys.executable, "-m", "pytest", "-x",
            "-q", "-p", "no:cacheprovider", arg], seen
        assert seen[0][1]["start_new_session"] is True, seen
        # child must not inherit the blocked SIGTERM/SIGINT mask
        # held across Popen, or group TERM never lands in pytest
        seen[0][1]["preexec_fn"]()
        assert seen[1] == ("wait", 300), seen
    # termination (CR #399): pytest runs start_new_session=True,
    # so a group SIGTERM killing the runner (shard-death
    # watchdog) leaves pytest orphaned past its 300s timeout
    # owner. The runner must terminate the pytest process
    # group itself on SIGTERM/SIGINT, then exit 1; a group
    # already gone (ProcessLookupError) is not a failure.
    for killpg_raises in (False, True):
        handlers, restored, term_calls = {}, [], []
        def fake_signal(sig, handler):
            if callable(handler):
                handlers[sig] = handler
                return "old-handler"
            restored.append((sig, handler))
            return handler
        masks = []
        class TermP:
            pid = 4244
            def __init__(self, *a, **k):
                # SIGTERM/SIGINT must be blocked across Popen
                # (cubic #399): delivery between pytest creation
                # and p assignment would orphan the session
                masks.append(set(mr.signal.pthread_sigmask(
                    mr.signal.SIG_BLOCK, [])))
            def wait(self, timeout=None):
                if timeout == 300:
                    assert mr.signal.SIGTERM in handlers, \
                        "test_mutmut_runner_exit_map_185: runner " \
                        "installs no SIGTERM handler, pytest " \
                        "session survives group SIGTERM (#398)"
                    handlers[mr.signal.SIGTERM](
                        mr.signal.SIGTERM, None)
                    raise AssertionError("handler returned")
                assert timeout in (10, None), timeout
                return -15
        def fake_killpg(pid, sig):
            term_calls.append((pid, sig))
            if killpg_raises:
                raise ProcessLookupError(pid)
        saved_signal = mr.signal.signal
        mr.subprocess.Popen = TermP
        mr.os.killpg = fake_killpg
        mr.signal.signal = fake_signal
        try:
            try:
                mr.main(["tools/test_tools.py::test_term"])
                raise AssertionError("main returned on SIGTERM")
            except SystemExit as e:
                assert e.code == 1, e.code
        finally:
            mr.subprocess.Popen = saved_popen
            mr.os.killpg = saved_killpg
            mr.signal.signal = saved_signal
        assert term_calls == [(4244, mr.signal.SIGTERM)], term_calls
        assert masks and {mr.signal.SIGTERM, mr.signal.SIGINT} <= \
            masks[0], ("signals not blocked across Popen", masks)
        assert mr.signal.SIGTERM not in set(
            mr.signal.pthread_sigmask(mr.signal.SIG_BLOCK, []))
        assert set(handlers) == {mr.signal.SIGTERM,
                                 mr.signal.SIGINT}, handlers
        # handler restores defaults first (no re-entry), main's
        # finally restores the pre-existing handlers
        assert sorted(restored, key=repr) == sorted(
            [(s, mr.signal.SIG_DFL) for s in handlers] +
            [(s, "old-handler") for s in handlers],
            key=repr), restored
    # SIGTERM before pytest even spawns: handler already
    # installed, exits 1, no process group to terminate
    handlers, restored = {}, []
    def fake_signal2(sig, handler):
        if callable(handler):
            handlers[sig] = handler
            return "old-handler"
        restored.append((sig, handler))
        return handler
    class EarlyTermP:
        pid = 4245
        def __init__(self, *a, **k):
            handlers[mr.signal.SIGTERM](mr.signal.SIGTERM, None)
    mr.subprocess.Popen = EarlyTermP
    mr.signal.signal = fake_signal2
    try:
        try:
            mr.main(["tools/test_tools.py::test_early_term"])
            raise AssertionError("main returned on early SIGTERM")
        except SystemExit as e:
            assert e.code == 1, e.code
    finally:
        mr.subprocess.Popen = saved_popen
        mr.signal.signal = saved_signal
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
def test_mutmut_tools_cli_missing_args_named_reject_217():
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

# [demonstration: req-056]
# [utest->req~req-058~1]
def test_mutmut_all_shipped_219():
    # #219: mutmut mutated clean/log_agent.py only (1 of 10 shipped
    # files). The parallel workflow must mutate every shipped python
    # file (coverage_gate.TARGETS, derived not hard-coded), baseline
    # coverage contexts must cover all of them from every build test
    # file, covering-test selection must name exact nodeids in the
    # right test file (a -k name on the clean file alone selects no
    # tools test: pytest exit 5 mapped to 1 would manufacture kills),
    # the runner default (rerun-all) must run every build test file,
    # and the checkpoint code hash must cover every mutated + test
    # file in both workflows identically.
    import importlib.util
    import re
    sys.path.insert(0, os.path.join(ROOT, "clean"))
    import coverage_gate as gate
    shipped = list(gate.TARGETS)
    test_files = list(gate.TEST_FILES)
    assert len(shipped) == 10, shipped
    wf = open(os.path.join(
        ROOT, ".github/workflows/mutmut-parallel.yml")).read()
    merge_wf = open(os.path.join(
        ROOT, ".github/workflows/coverage-mutmut-merge.yml")).read()
    launch = [line for line in wf.splitlines()
              if "--enhanced --paths-to-mutate" in line]
    assert len(launch) == 1, launch
    m = re.search(r"--paths-to-mutate (\S+)", launch[0])
    assert m and m.group(1).split(",") == shipped, launch
    assert "--tests-dir clean,tools" in launch[0], launch
    cov = ("--cov=clean --cov=tools --cov=mutmut_config "
           "--cov=mutmut_merge --cov-context=test "
           + " ".join(test_files))
    # both baselines are executable pytest lines, not comments/text
    baseline_lines = [line for line in wf.splitlines()
                      if cov in line
                      and not line.lstrip().startswith("#")]
    assert len(baseline_lines) == 2, baseline_lines
    assert all("python3 -u -m pytest" in line
               for line in baseline_lines), baseline_lines
    hash_cat = "cat " + " ".join(shipped + test_files + [
        "mutmut-parallel.template.yml",
        ".github/workflows/mutmut-parallel.yml",
        ".github/workflows/coverage-mutmut-merge.yml"]) + " | sha256sum"
    assert hash_cat in wf, "mutmut-parallel code hash scope"
    assert hash_cat in merge_wf, "merge code hash scope"
    # covering-test selection: exact nodeids, deduped, order kept,
    # foreign/invalid contexts ignored, per-file shard-copy fallback
    spec = importlib.util.spec_from_file_location(
        "mutmut_config", os.path.join(ROOT, "mutmut_config.py"))
    mc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mc)

    class Cfg:
        coverage_data = None
        test_command = "python3 /tmp/mutmut_runner.py"

    class Ctx:
        def __init__(self, line, filename):
            self.current_line_index = line
            self.filename = filename
            self.skip = False
            self.config = Cfg()

    saved = os.environ.pop("MUTMUT_SHARD", None)
    try:
        ctx = Ctx(3, "tools/governance_gate.py")
        ctx.config.coverage_data = {
            os.path.abspath("tools/governance_gate.py"): {
                4: ["tools/test_governance_gate.py::test_alpha|run",
                    "clean/test_log_agent.py::test_beta|run",
                    "tools/test_governance_gate.py::test_alpha|run",
                    "", "no-context",
                    "tools/test_governance_gate.py::not_a_test|run",
                    "evil/test_x.py::test_gamma|run"]}}
        mc.pre_mutation(ctx)
        assert ctx.config.test_command == (
            'python3 /tmp/mutmut_runner.py '
            '"tools/test_governance_gate.py::test_alpha" '
            '"clean/test_log_agent.py::test_beta"'), \
            ctx.config.test_command
        ctx = Ctx(3, "/tmp/s3/tools/mutmut_grafana.py")
        ctx.config.coverage_data = {
            "/elsewhere/tools/mutmut_grafana.py": {
                4: ["tools/test_mutmut_grafana.py::test_delta|run"]}}
        mc.pre_mutation(ctx)
        assert ctx.config.test_command.endswith(
            '"tools/test_mutmut_grafana.py::test_delta"'), \
            ctx.config.test_command
    finally:
        if saved is not None:
            os.environ["MUTMUT_SHARD"] = saved
    # runner: default targets are every build test file exact;
    # argv nodeids replace the default (never added to it)
    spec = importlib.util.spec_from_file_location(
        "mutmut_runner", os.path.join(ROOT, "tools/mutmut_runner.py"))
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)
    assert list(mr.TEST_FILES) == test_files, mr.TEST_FILES
    seen = []

    class FakeP:
        pid = 4244
        def __init__(self, *a, **k):
            seen.append(a[0])
        def wait(self, timeout=None):
            return 0

    saved_popen = mr.subprocess.Popen
    mr.subprocess.Popen = FakeP
    try:
        assert mr.main([]) == 0
        assert mr.main(["tools/test_tools.py::test_alpha"]) == 0
    finally:
        mr.subprocess.Popen = saved_popen
    base = [mr.sys.executable, "-m", "pytest", "-x", "-q",
            "-p", "no:cacheprovider"]
    assert seen == [base + test_files,
                    base + ["tools/test_tools.py::test_alpha"]], seen


# [utest->req~req-058~1]
def test_mutmut219_dispatch_config_exact():
    # #219 exact: dispatch validator boundaries/messages and
    # mutmut_config shard ownership, pinned value by value.
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "vdi219", os.path.join(ROOT, "tools/validate_dispatch_inputs.py"))
    vdi = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vdi)
    def rejects(fn, want):
        try:
            fn()
        except RuntimeError as e:
            assert str(e) == want, (want, e)
            return
        raise AssertionError(f"accepted, expected {want}")
    assert vdi.validate("coverage-mutmut", {"ISSUE": "1"}) == {"issue": 1}
    assert vdi.validate("coverage-mutmut",
                        {"ISSUE": "999999"}) == {"issue": 999999}
    for bad in ("0", "1000000", "-1", "x", "", "1.5", " 1"):
        rejects(lambda b=bad: vdi.validate("coverage-mutmut",
                                           {"ISSUE": b}),
                f"REJECT issue-invalid issue={bad!r} allowed=1..999999")
    rejects(lambda: vdi.validate("coverage-mutmut", {}),
            "REJECT issue-invalid issue='' allowed=1..999999")
    merge_env = {"ISSUE": "207", "SHARDS": "32",
                 "EXPECTED_RUN_ID": "51754837992", "CODE_HASH": "a" * 64}
    assert vdi.validate("coverage-mutmut-merge", merge_env) == {
        "issue": 207, "shards": 32, "expected_run_id": 51754837992,
        "code_hash": "a" * 64}
    assert vdi.validate("coverage-mutmut-merge",
                        {**merge_env, "CODE_HASH": "",
                         "SHARDS": "1", "EXPECTED_RUN_ID": "0"}) == {
        "issue": 207, "shards": 1, "expected_run_id": 0, "code_hash": ""}
    assert vdi.validate("coverage-mutmut-merge",
                        {**merge_env, "SHARDS": "128",
                         "EXPECTED_RUN_ID": str(10 ** 12)})["shards"] == 128
    for env, want in (
            ({**merge_env, "CODE_HASH": "a" * 63},
             f"REJECT code-hash-invalid {'a' * 63!r}"),
            ({**merge_env, "CODE_HASH": "A" * 64},
             f"REJECT code-hash-invalid {'A' * 64!r}"),
            ({**merge_env, "SHARDS": "0"},
             "REJECT shards-invalid shards='0' allowed=1..128"),
            ({**merge_env, "SHARDS": "129"},
             "REJECT shards-invalid shards='129' allowed=1..128"),
            ({**merge_env, "EXPECTED_RUN_ID": str(10 ** 12 + 1)},
             "REJECT expected-run-id-invalid "
             f"expected_run_id='{10 ** 12 + 1}' allowed=0..1000000000000")):
        rejects(lambda e=env: vdi.validate("coverage-mutmut-merge", e),
                want)
    par = {"ISSUE": "219", "TOTAL_SHARDS": "32", "RUNNERS": "4",
           "PARALLEL_PER_RUNNER": "8", "SHARD_SUBSET": "all",
           "RESUME": "false", "CHECKPOINT_INTERVAL_S": "300",
           "MUTMUT_TIMEOUT_S": "0"}
    assert vdi.validate("mutmut-parallel", par) == {
        "issue": 219, "total_shards": 32, "runners": 4,
        "parallel_per_runner": 8, "shard_subset": "all",
        "resume": False, "checkpoint_interval_s": 300,
        "mutmut_timeout_s": 0}
    assert vdi.validate("mutmut-parallel",
                        {**par, "RESUME": "true",
                         "SHARD_SUBSET": "0,31",
                         "MUTMUT_TIMEOUT_S": "18000"})["resume"] is True
    # effective shards from template defaults when overrides are 0
    assert vdi.validate("mutmut-parallel",
                        {**par, "TOTAL_SHARDS": "0", "RUNNERS": "0",
                         "PARALLEL_PER_RUNNER": "0",
                         "SHARD_SUBSET": "31"})["total_shards"] == 0
    for env, want in (
            ({**par, "TOTAL_SHARDS": "129"},
             "REJECT total-shards-invalid total_shards='129' "
             "allowed=0..128"),
            ({**par, "RUNNERS": "17"},
             "REJECT runners-invalid runners='17' allowed=0..16"),
            ({**par, "PARALLEL_PER_RUNNER": "17"},
             "REJECT parallel-per-runner-invalid "
             "parallel_per_runner='17' allowed=0..16"),
            ({**par, "CHECKPOINT_INTERVAL_S": "3601"},
             "REJECT checkpoint-interval-invalid "
             "checkpoint_interval_s='3601' allowed=0..3600"),
            ({**par, "MUTMUT_TIMEOUT_S": "18001"},
             "REJECT mutmut-timeout-invalid mutmut_timeout_s='18001' "
             "allowed=0..18000"),
            ({**par, "RESUME": "maybe"},
             "REJECT resume-invalid resume='maybe'"),
            ({**par, "RESUME": "True"},
             "REJECT resume-invalid resume='True'"),
            ({**par, "SHARD_SUBSET": "32"},
             "REJECT shard-subset-invalid shard_subset='32' "
             "effective_shards=32"),
            ({**par, "SHARD_SUBSET": "1,1"},
             "REJECT shard-subset-invalid shard_subset='1,1' "
             "effective_shards=32"),
            ({**par, "SHARD_SUBSET": "a"},
             "REJECT shard-subset-invalid shard_subset='a' "
             "effective_shards=32"),
            ({**par, "SHARD_SUBSET": ""},
             "REJECT shard-subset-invalid shard_subset='' "
             "effective_shards=32"),
            ({**par, "TOTAL_SHARDS": "0", "RUNNERS": "0",
              "PARALLEL_PER_RUNNER": "0", "SHARD_SUBSET": "32"},
             "REJECT shard-subset-invalid shard_subset='32' "
             "effective_shards=32")):
        rejects(lambda e=env: vdi.validate("mutmut-parallel", e), want)
    rejects(lambda: vdi.validate("bogus", {}),
            "REJECT unknown-kind kind='bogus'")
    rejects(lambda: vdi.validate("", {}),
            "REJECT unknown-kind kind=''")
    # mutmut_config shard ownership exact
    spec = importlib.util.spec_from_file_location(
        "mutmut_config219", os.path.join(ROOT, "mutmut_config.py"))
    mc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mc)
    assert mc.TEST_FILES == (
        "clean/test_log_agent.py",
        "tools/test_mutmut_parallel_plan.py",
        "tools/test_governance_gate.py",
        "tools/test_tools.py",
        "tools/test_mutmut_grafana.py")
    for line in range(64):
        assert mc.shard_owns(line, "") is True
        assert mc.shard_owns(line, None) is True
        assert mc.shard_owns(line, "0/1") is True
        assert mc.shard_owns(line, f"{line % 32}/32") is True
        assert mc.shard_owns(line, f"{(line + 1) % 32}/32") is False
    for bad in ("bogus", "1", "1/2/3", "32/32", "-1/32", "1/0",
                "01/32", "1/032", " 1/32", "1/32 ", "1.0/32"):
        try:
            mc.shard_owns(0, bad)
            raise AssertionError(f"accepted shard env {bad!r}")
        except ValueError as e:
            assert str(e) == ("REJECT mutmut-shard-invalid "
                              f"MUTMUT_SHARD={bad!r}"), e


# [utest->req~req-052~1]
def test_mutmut219_coverage_gate_exact():
    # #219 exact: verdict/runtime boundaries and strings, pinned
    # constants, denominator/run/main behaviour value by value.
    sys.path.insert(0, os.path.join(ROOT, "clean"))
    import coverage_gate as gate
    assert gate.THRESHOLD == 90.0
    assert gate.EXCLUDED_TESTS == {"test_seq_lock"}
    assert gate.RUNTIME_EVIDENCE == "docs/runtime-coverage.json"
    assert gate.ROOT == ROOT
    assert list(gate.TARGETS.items()) == [
        ("clean/log_agent.py", 99.90),
        ("clean/coverage_gate.py", 98.23),
        ("mutmut_config.py", 100.0),
        ("mutmut_merge.py", 98.19),
        ("tools/governance_gate.py", 96.53),
        ("tools/mutmut_parallel_plan.py", 100.0),
        ("tools/validate_dispatch_inputs.py", 100.0),
        ("tools/mutmut_grafana.py", 99.31),
        ("tools/mutmut_runner.py", 95.40),
        ("tools/mutmut_silence_watchdog.py", 99.45)]
    assert gate.TEST_FILES == (
        "clean/test_log_agent.py",
        "tools/test_mutmut_parallel_plan.py",
        "tools/test_governance_gate.py",
        "tools/test_tools.py",
        "tools/test_mutmut_grafana.py")
    assert gate.RUNTIME_ITEMS == (
        "folder-readback", "heartbeat-liveness", "challenge-last5",
        "stream-identity", "owner-watch",
        "control-plant-off", "control-heartbeat-stale", "control-lossy",
        "control-buffered", "control-diag-tail-broken",
        "control-diag-hang", "control-plant-source-direct",
        "control-plant-source-lost", "control-anomaly",
        "exact-interleaving-accounting-900s",
        "grafana-effective-permission", "second-attempt-rerun",
        "concurrency-lock", "live-log-record", "handoff-template")
    # verdict exact at/below/above threshold and ratchet
    assert gate.verdict("x.py", 90, 100, 90.0) == (
        "COVERAGE x.py 90/100 = 90.00% threshold=90% ratchet=90%", None)
    assert gate.verdict("x.py", 89, 100, 90.0) == (
        "COVERAGE x.py 89/100 = 89.00% threshold=90% ratchet=90%",
        "REJECT coverage-below-90 target=x.py covered=89 "
        "denominator=100 pct=89.00")
    assert gate.verdict("x.py", 95, 100, 95.0) == (
        "COVERAGE x.py 95/100 = 95.00% threshold=90% ratchet=95%", None)
    assert gate.verdict("x.py", 949, 1000, 95.0) == (
        "COVERAGE x.py 949/1000 = 94.90% threshold=90% ratchet=95%",
        "REJECT coverage-ratchet-drop target=x.py covered=949 "
        "denominator=1000 pct=94.90 ratchet=95")
    assert gate.verdict("x.py", 0, 0, 90.0) == (
        "COVERAGE x.py 0/0 = 0.00% threshold=90% ratchet=90%",
        "REJECT coverage-below-90 target=x.py covered=0 "
        "denominator=0 pct=0.00")
    assert gate.verdict("x.py", 1, 3, 33.33)[0] == \
        "COVERAGE x.py 1/3 = 33.33% threshold=90% ratchet=33.33%"
    # runtime verdict exact
    full = {item: {"run": 12345678901, "head": "abc1234"}
            for item in gate.RUNTIME_ITEMS}
    assert gate.runtime_verdict(full) == (
        "RUNTIME-COVERAGE 20/20 = 100.00% threshold=90%", None)
    eighteen = dict(list(full.items())[:18])
    assert gate.runtime_verdict(eighteen) == (
        "RUNTIME-COVERAGE 18/20 = 90.00% threshold=90%", None)
    seventeen = dict(list(full.items())[:17])
    line, reject = gate.runtime_verdict(seventeen)
    assert line == "RUNTIME-COVERAGE 17/20 = 85.00% threshold=90%"
    assert reject == ("REJECT runtime-coverage-below-90 covered=17 "
                      "denominator=20 pct=85.00 "
                      "missing=concurrency-lock,live-log-record,"
                      "handoff-template"), reject
    for bad in (None, [], "x", 42):
        assert gate.runtime_verdict(bad) == (
            "RUNTIME-COVERAGE 0/20 = 0.00% threshold=90%",
            "REJECT runtime-coverage-evidence-invalid "
            "shape=not-object"), bad
    assert gate.runtime_verdict({**full, "zeta": {}, "alpha": {}}) == (
        "RUNTIME-COVERAGE 22/20 threshold=90%",
        "REJECT runtime-coverage-unknown-item items=alpha,zeta")
    for ev in ({"run": 1}, {"run": 1, "head": "abc1234", "x": 2},
               {"run": True, "head": "abc1234"},
               {"run": 0, "head": "abc1234"},
               {"run": -1, "head": "abc1234"},
               {"run": "1", "head": "abc1234"},
               {"run": 1, "head": "abc123"},
               {"run": 1, "head": "a" * 41},
               {"run": 1, "head": "ABC1234"},
               {"run": 1, "head": 1234567}, "nope", None):
        bad = {**full, "owner-watch": ev}
        assert gate.runtime_verdict(bad) == (
            "RUNTIME-COVERAGE 20/20 threshold=90%",
            "REJECT runtime-coverage-evidence-invalid "
            "item=owner-watch"), ev
    assert gate.runtime_verdict(
        {**full, "owner-watch": {"run": 1, "head": "a" * 40}})[1] is None
    # denominator exact on a synthetic file (nested code objects)
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "synth.py")
        open(path, "w").write(
            "x = 1\n"
            "def f(a):\n"
            "    if a:\n"
            "        return 1\n"
            "    return 2\n"
            "y = [i for i in range(3)]\n")
        assert gate.denominator(path) == {1, 2, 3, 4, 5, 6}, \
            gate.denominator(path)
        # run() exact lines/rejects, excluded test never runs
        os.makedirs(os.path.join(td, "clean"))
        os.makedirs(os.path.join(td, "tools"))
        open(os.path.join(td, "target.py"), "w").write(
            "def f(x):\n    if x:\n        return 1\n    return 2\n")
        open(os.path.join(td, "test_target.py"), "w").write(
            "import target\n\n\ndef test_f():\n"
            "    assert target.f(1) == 1\n\n\n"
            "def test_seq_lock():\n"
            "    raise AssertionError('excluded')\n")
        before_path = list(sys.path)
        before_trace = sys.gettrace()
        import threading
        before_threading = threading.gettrace()
        def thread_hook(frame, event, arg):
            return None
        # distinct threading hook only: replacing the main hook here
        # would blind the outer coverage tracer for gate.run itself
        threading.settrace(thread_hook)
        try:
            lines, rejects = gate.run({"target.py": 90.0},
                                      ("test_target.py",), root=td)
            assert sys.gettrace() is before_trace, sys.gettrace()
            assert threading.gettrace() is thread_hook, \
                threading.gettrace()
        finally:
            threading.settrace(before_threading)
        assert sys.path[:3] == [os.path.join(td, ""),
                                os.path.join(td, "tools"),
                                os.path.join(td, "clean")], sys.path[:3]
        sys.path[:] = before_path
        assert lines[-1] == "COVERAGE tests=1 targets=1", lines
        assert len(lines) == 2 and lines[0].startswith(
            "COVERAGE target.py "), lines
        assert rejects and all(
            r.startswith("REJECT coverage-") for r in rejects), rejects
    # main() exact output and exit, both verdicts
    import contextlib
    import io
    saved_run, saved_evidence = gate.run, gate.RUNTIME_EVIDENCE
    distinct = {item: {"run": 20000000000 + i, "head": "abc1234"}
                for i, item in enumerate(gate.RUNTIME_ITEMS)}
    by_run = {ev["run"]: item for item, ev in distinct.items()}

    def fetch219(run_id):
        path, conclusion = gate.RUNTIME_SPEC[by_run[run_id]]
        return {"path": path, "conclusion": conclusion,
                "status": "completed", "head_sha": "abc1234" + "0" * 33}

    fetch_kw = dict(fetch_run=fetch219,
                    fetch_ancestor=lambda head, cur: True,
                    current_head="a" * 40)
    try:
        with tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False) as fh:
            json.dump(distinct, fh)
            gate.RUNTIME_EVIDENCE = fh.name
        gate.run = lambda *a, **k: (["COVERAGE a 1/1",
                                     "COVERAGE tests=1 targets=1"], [])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert gate.main(**fetch_kw) == 0
        assert buf.getvalue() == (
            "COVERAGE a 1/1\nCOVERAGE tests=1 targets=1\n"
            "RUNTIME-COVERAGE 20/20 = 100.00% threshold=90%\n"
            "RUNTIME-EVIDENCE verified runs=20 heads=1 "
            "current=aaaaaaaa\n"), buf.getvalue()
        gate.run = lambda *a, **k: (["COVERAGE a 0/1"],
                                    ["REJECT coverage-x"])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert gate.main(**fetch_kw) == 1
        assert buf.getvalue() == (
            "COVERAGE a 0/1\n"
            "RUNTIME-COVERAGE 20/20 = 100.00% threshold=90%\n"
            "RUNTIME-EVIDENCE verified runs=20 heads=1 "
            "current=aaaaaaaa\n"
            "REJECT coverage-x\n"), buf.getvalue()
        gate.RUNTIME_EVIDENCE = "/tmp/no-such-runtime-evidence-219.json"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert gate.main() == 1
        assert "runtime-coverage-evidence-invalid" in buf.getvalue()
    finally:
        gate.run, gate.RUNTIME_EVIDENCE = saved_run, saved_evidence


# [utest->req~req-058~1]
def test_mutmut219_merge_exact():
    # #219 exact: every status class, reject line and merged-cache
    # write pinned; schema identity variants reject by name.
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "mutmut_merge219", os.path.join(ROOT, "mutmut_merge.py"))
    merge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(merge)
    assert merge.SKIPPED == "skipped"
    assert merge.UNTESTED == {"untested", "", None}
    assert merge.q('a"b') == '"a""b"'
    assert merge.q("plain") == '"plain"'
    rows = [(1, "ok_killed", 10), (2, "bad_survived", 11),
            (3, "bad_timeout", 12), (4, "ok_suspicious", 13),
            (5, "skipped", 14), (6, "killed", 15)]
    other = [(i, "skipped", 9 + i) for i in range(1, 7)]
    r, a = _merge([rows, other])
    assert r.returncode == 1, r.stdout  # #287 skipped_all honest red
    assert a == {"shards": 2, "total": 6, "per_shard_owned": [5, 0],
                 "killed": 2, "survived": 1, "timeout": 1,
                 "suspicious": 1, "skipped_all": 1, "untested": 0,
                 "conflicts": [], "other_statuses": {},
                 "complete": False}, a
    # empty-string status is untested progress: a real status in
    # another shard wins (#287 shard 18 periodic cache); untested
    # with no real status anywhere stays incomplete exact
    r, a = _merge([[(1, "", 10)], [(1, "ok_killed", 10)]])
    assert r.returncode == 0, r.stdout
    assert a["killed"] == 1 and a["untested"] == 0 \
        and a["per_shard_owned"] == [0, 1] \
        and a["complete"] is True, a
    r, a = _merge([[(1, "", 10)], [(1, "skipped", 10)]])
    assert r.returncode == 1
    assert r.stdout.splitlines()[1] == "REJECT merge-incomplete untested=1"
    assert a["untested"] == 1 and a["per_shard_owned"] == [0, 0], a
    # conflict exact second line + accounting
    r, a = _merge([[(1, "ok_killed", 10), (2, "bad_timeout", 11)],
                   [(1, "bad_survived", 10), (2, "ok_suspicious", 11)]])
    assert r.returncode == 1
    assert r.stdout.splitlines()[1] == "REJECT merge-conflict 2 mutants"
    assert a["conflicts"] == [
        {"id": 1, "statuses": ["bad_survived", "ok_killed"]},
        {"id": 2, "statuses": ["bad_timeout", "ok_suspicious"]}], a
    assert a["complete"] is False and a["total"] == 2, a
    # unknown status exact accounting + reject
    r, a = _merge([[(1, "weird", 10), (2, "also_weird", 11)],
                   [(1, "skipped", 10), (2, "skipped", 11)]])
    assert r.returncode == 1
    assert r.stdout.splitlines()[1] == \
        "REJECT merge-unknown-status {'also_weird': 1, 'weird': 1}"
    assert a["other_statuses"] == {"also_weird": 1, "weird": 1}, a
    assert a["complete"] is False, a
    # schema identity: different id set, different other-table rows,
    # and a cache with no status table all reject exact by name
    r, _ = _merge([[(1, "ok_killed", 10)], [(2, "skipped", 10)]])
    assert "merge-schema-mismatch" in r.stdout, r.stdout
    with tempfile.TemporaryDirectory() as td:
        a_path = os.path.join(td, "a.cache")
        b_path = os.path.join(td, "b.cache")
        _cache(a_path, [(1, "ok_killed", 10)])
        _cache(b_path, [(1, "skipped", 10)])
        con = sqlite3.connect(b_path)
        con.execute("UPDATE MiscData SET value='2' "
                    "WHERE key='baseline_time_elapsed'")
        con.execute("INSERT INTO MiscData VALUES ('version', '4')")
        con.commit(); con.close()
        # baseline_time_elapsed is volatile-excluded, version is not
        table, cols, rows_a, others_a = merge.load(a_path)
        assert table == "Mutant" and cols == ["id", "status", "line"]
        assert rows_a == {1: {"id": 1, "status": "ok_killed",
                              "line": 10}}, rows_a
        assert others_a == {"MiscData": []}, others_a
        out = os.path.join(td, "merged.cache")
        try:
            merge.main(["mutmut_merge.py", "--out", out, a_path, b_path])
            raise AssertionError("other-table mismatch accepted")
        except SystemExit as e:
            assert "merge-schema-mismatch" in str(e), e
        empty = os.path.join(td, "empty.cache")
        con = sqlite3.connect(empty)
        con.execute("CREATE TABLE MiscData (key TEXT, value TEXT)")
        con.commit(); con.close()
        try:
            merge.load(empty)
            raise AssertionError("statusless cache accepted")
        except SystemExit as e:
            assert str(e) == ("REJECT merge-schema-mismatch no status "
                              f"table in {empty}"), e
        # merged cache carries the owner status, not skipped
        os.unlink(b_path)
        _cache(b_path, [(1, "skipped", 10)])
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert merge.main(["mutmut_merge.py", "--out", out,
                               a_path, b_path]) == 0
        con = sqlite3.connect(out)
        assert con.execute(
            "SELECT status FROM Mutant WHERE id=1").fetchone() == \
            ("ok_killed",)
        con.close()
        # usage rejects exact
        for argv in (["mutmut_merge.py"], ["mutmut_merge.py", "--out"],
                     ["mutmut_merge.py", "--out", out],
                     ["mutmut_merge.py", "x", out, a_path]):
            try:
                merge.main(argv)
                raise AssertionError(argv)
            except SystemExit as e:
                assert str(e) == ("REJECT merge-usage "
                                  "usage=mutmut_merge.py --out "
                                  "MERGED CACHE..."), e

    # full reject messages exact, unreadable cache, conflict row kept
    with tempfile.TemporaryDirectory() as td:
        a_path = os.path.join(td, "a.cache")
        b_path = os.path.join(td, "b.cache")
        out = os.path.join(td, "merged.cache")
        _cache(a_path, [(1, "ok_killed", 10)])
        _cache(b_path, [(1, "skipped", 99)])
        try:
            merge.main(["mutmut_merge.py", "--out", out, a_path, b_path])
            raise AssertionError("non-status mismatch accepted")
        except SystemExit as e:
            assert str(e) == (
                f"REJECT merge-schema-mismatch {b_path} mutant 1 "
                "non-status columns differ"), e
        os.unlink(b_path)
        _cache(b_path, [(2, "skipped", 10)])
        try:
            merge.main(["mutmut_merge.py", "--out", out, a_path, b_path])
            raise AssertionError("id mismatch accepted")
        except SystemExit as e:
            assert str(e) == (
                f"REJECT merge-schema-mismatch {b_path} "
                f"table/ids/other-tables differ from {a_path}"), e
        try:
            merge.load(os.path.join(td, "missing.cache"))
            raise AssertionError("missing cache accepted")
        except SystemExit as e:
            assert str(e).startswith(
                "REJECT merge-cache-unreadable path="
                + os.path.join(td, "missing.cache") + " detail="), e
        # conflict: merged row keeps first cache status, exact JSON line
        os.unlink(b_path)
        _cache(b_path, [(1, "bad_survived", 10)])
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert merge.main(["mutmut_merge.py", "--out", out,
                               a_path, b_path]) == 1
        lines = buf.getvalue().splitlines()
        assert lines[0] == json.dumps(
            {"shards": 2, "total": 1, "per_shard_owned": [1, 1],
             "killed": 0, "survived": 0, "timeout": 0, "suspicious": 0,
             "skipped_all": 0, "untested": 0,
             "conflicts": [{"id": 1, "statuses": ["bad_survived",
                                                  "ok_killed"]}],
             "other_statuses": {}, "complete": False},
            sort_keys=True), lines
        assert lines[1] == "REJECT merge-conflict 1 mutants", lines
        con = sqlite3.connect(out)
        assert con.execute(
            "SELECT status FROM Mutant WHERE id=1").fetchone() == \
            ("ok_killed",)
        con.close()

# [demonstration: req-059]
# [utest->req~req-058~1]
def test_mutmut219_survivors_tools_exact():
    # req-058 req-052
    import subprocess
    # dispatch validator boundaries exact via subprocess (mutated file)
    def cli(kind, env):
        e = dict(os.environ); e.update(env)
        p = subprocess.run([sys.executable,
                            "tools/validate_dispatch_inputs.py", kind],
                           capture_output=True, text=True, env=e)
        return p.returncode, p.stdout
    assert cli("coverage-mutmut", {"ISSUE": "1"}) == (
        0, "INPUTS OK kind=coverage-mutmut issue=1\n")
    assert cli("coverage-mutmut", {"ISSUE": "999999"})[0] == 0
    assert cli("coverage-mutmut", {"ISSUE": "1000000"}) == (
        1, "REJECT issue-invalid issue='1000000' allowed=1..999999\n")
    assert cli("coverage-mutmut", {"ISSUE": "0"}) == (
        1, "REJECT issue-invalid issue='0' allowed=1..999999\n")
    assert cli("", {})[0] == 1
    p = subprocess.run([sys.executable,
                        "tools/validate_dispatch_inputs.py"],
                       capture_output=True, text=True)
    assert p.returncode == 1
    assert p.stdout == "REJECT unknown-kind kind=''\n", p.stdout
    # parallel plan CLI default template exact
    p = subprocess.run([sys.executable, "tools/mutmut_parallel_plan.py"],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stdout
    import json
    plan = json.loads(p.stdout)
    assert plan["total_shards"] == 32 and plan["runners"] == 4
    assert plan["parallel_per_runner"] == 8
    assert plan["shards"] == list(range(32))

# [demonstration: req-059]
# [utest->req~req-052~1]
def test_mutmut219_survivors_coverage_config_runner_exact():
    # req-052 req-058
    import importlib.util, tempfile
    def load(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m
    gate = load("gate219", "clean/coverage_gate.py")
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "clean"))
        os.makedirs(os.path.join(td, "tools"))
        open(os.path.join(td, "target219.py"), "w").write(
            "def f():\n    return 1\n")
        open(os.path.join(td, "test_a.py"), "w").write(
            "import target219\ndef test_a():\n    assert target219.f() == 1\n"
            "def test_seq_lock():\n    raise AssertionError\n")
        open(os.path.join(td, "test_b.py"), "w").write(
            "def test_b():\n    assert True\ndef test_c():\n"
            "    assert True\n")
        lines, rejects = gate.run({"target219.py": 90.0},
                                  ("test_a.py", "test_b.py"), root=td)
        assert lines[-1] == "COVERAGE tests=3 targets=1", lines
        assert rejects == [], rejects
    # mutmut_config suffix matching exact
    mc = load("mc219", "mutmut_config.py")
    class Ctx:
        pass
    for fname, data, want in (
            ("/tmp/s3/tools/x.py", {"/else/tools/x.py": {5: [
                "tools/test_tools.py::test_a|run"]}}, True),
            ("/tmp/s3/tools/x.py", {"/else/other/x.py": {5: [
                "tools/test_tools.py::test_a|run"]}}, True)):
        ctx = Ctx()
        ctx.current_line_index = 4
        ctx.filename = fname
        ctx.skip = False
        ctx.config = type("C", (), {"coverage_data": data,
                                    "test_command": "run"})()
        os.environ.pop("MUTMUT_SHARD", None)
        mc.pre_mutation(ctx)
        assert ctx.config.test_command == \
            'run "tools/test_tools.py::test_a"', ctx.config.test_command
    # runner timeout kill sequence exact
    runner = load("runner219", "tools/mutmut_runner.py")
    calls = []
    class FakeP:
        pid = 4242
        def __init__(self, argv, start_new_session=False,
                     preexec_fn=None):
            calls.append(("popen", argv, start_new_session,
                          callable(preexec_fn)))
            self.n = 0
        def wait(self, timeout=None):
            calls.append(("wait", timeout))
            self.n += 1
            if self.n <= 2:
                raise runner.subprocess.TimeoutExpired("x", timeout)
            return 5
    orig_popen, orig_killpg = runner.subprocess.Popen, runner.os.killpg
    runner.subprocess.Popen = FakeP
    runner.os.killpg = lambda pid, sig: calls.append(("killpg", pid, sig))
    try:
        assert runner.main(["tools/test_tools.py::test_a"]) == 1
    finally:
        runner.subprocess.Popen = orig_popen
        runner.os.killpg = orig_killpg
    assert calls[1:] == [("wait", 300),
                         ("killpg", 4242, runner.signal.SIGTERM),
                         ("wait", 10),
                         ("killpg", 4242, runner.signal.SIGKILL),
                         ("wait", None)], calls
    assert calls[0][1][-1] == "tools/test_tools.py::test_a"
    assert calls[0][2] is True and calls[0][3] is True


# [utest->req~req-058~1]
def test_mutmut207_validate_exact():
    # #207 run 51786126378 validate survivors exact
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "vdi207", os.path.join(ROOT, "tools/validate_dispatch_inputs.py"))
    vdi = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vdi)
    def rejects(fn, want):
        try:
            fn()
        except RuntimeError as e:
            assert str(e) == want, (want, e)
            return
        raise AssertionError(f"accepted, expected {want}")
    merge_env = {"SHARDS": "32", "EXPECTED_RUN_ID": "0"}
    assert vdi.validate("coverage-mutmut-merge",
                        {**merge_env, "ISSUE": "1"}) == {
        "issue": 1, "shards": 32, "expected_run_id": 0, "code_hash": ""}
    assert vdi.validate("coverage-mutmut-merge",
                        {**merge_env, "ISSUE": "999999"})["issue"] == 999999
    rejects(lambda: vdi.validate("coverage-mutmut-merge",
                                 {**merge_env, "ISSUE": "0"}),
            "REJECT issue-invalid issue='0' allowed=1..999999")
    rejects(lambda: vdi.validate("coverage-mutmut-merge",
                                 {**merge_env, "ISSUE": "1000000"}),
            "REJECT issue-invalid issue='1000000' allowed=1..999999")
    par = {"TOTAL_SHARDS": "32", "RUNNERS": "4",
           "PARALLEL_PER_RUNNER": "8", "SHARD_SUBSET": "all",
           "RESUME": "false", "CHECKPOINT_INTERVAL_S": "300",
           "MUTMUT_TIMEOUT_S": "0"}
    assert vdi.validate("mutmut-parallel",
                        {**par, "ISSUE": "1"})["issue"] == 1
    assert vdi.validate("mutmut-parallel",
                        {**par, "ISSUE": "999999"})["issue"] == 999999
    rejects(lambda: vdi.validate("mutmut-parallel",
                                 {**par, "ISSUE": "1000000"}),
            "REJECT issue-invalid issue='1000000' allowed=1..999999")
    # missing env defaults are "" exact, never a placeholder value
    rejects(lambda: vdi.validate("mutmut-parallel",
                                 {**par, "ISSUE": "1", "RESUME": ""}),
            "REJECT resume-invalid resume=''")
    no_resume = {k: v for k, v in par.items() if k != "RESUME"}
    rejects(lambda: vdi.validate("mutmut-parallel",
                                 {**no_resume, "ISSUE": "1"}),
            "REJECT resume-invalid resume=''")
    no_subset = {k: v for k, v in par.items() if k != "SHARD_SUBSET"}
    rejects(lambda: vdi.validate("mutmut-parallel",
                                 {**no_subset, "ISSUE": "1"}),
            "REJECT shard-subset-invalid shard_subset='' "
            "effective_shards=32")
    # CLI exact join + flush kwargs via in-process __main__ capture
    import builtins, runpy
    calls = []
    orig_print, orig_argv = builtins.print, sys.argv
    builtins.print = lambda *a, **k: calls.append((a, k))
    env_backup = dict(os.environ)
    try:
        os.environ.update(ISSUE="207", SHARDS="32",
                          EXPECTED_RUN_ID="0")
        os.environ.pop("CODE_HASH", None)
        sys.argv = ["validate_dispatch_inputs.py",
                    "coverage-mutmut-merge"]
        try:
            runpy.run_path(os.path.join(
                ROOT, "tools/validate_dispatch_inputs.py"),
                run_name="__main__")
        except SystemExit as e:
            assert e.code == 0, e.code
        assert calls == [(("INPUTS OK kind=coverage-mutmut-merge "
                           "issue=207 shards=32 expected_run_id=0 "
                           "code_hash=",), {"flush": True})], calls
        calls.clear()
        os.environ.pop("ISSUE", None)
        try:
            runpy.run_path(os.path.join(
                ROOT, "tools/validate_dispatch_inputs.py"),
                run_name="__main__")
        except SystemExit as e:
            assert e.code == 1, e.code
        assert [(str(a[0]), k) for a, k in calls] == [
            ("REJECT issue-invalid issue='' allowed=1..999999",
             {"flush": True})], calls
    finally:
        builtins.print, sys.argv = orig_print, orig_argv
        os.environ.clear(); os.environ.update(env_backup)


# [utest->req~req-058~1]
def test_mutmut207_coverage_config_merge_exact():
    # #207 run 51786126378 coverage/config/merge survivors exact
    import builtins, importlib.util
    def load(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m
    gate = load("gate207", os.path.join(ROOT, "clean/coverage_gate.py"))
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "clean"))
        os.makedirs(os.path.join(td, "tools"))
        open(os.path.join(td, "tgt207.py"), "w").write(
            "def f():\n    return 1\n")
        marker = os.path.join(td, "marker.txt")
        os.environ["GATE207_MARKER"] = marker
        open(os.path.join(td, "test_a.py"), "w").write(
            "import os, tgt207\n"
            "def test_seq_lock():\n    raise AssertionError\n"
            "def test_a():\n"
            "    open(os.environ['GATE207_MARKER'], 'w').write(__name__)\n"
            "    assert tgt207.f() == 1\n")
        sentinel = lambda *a: sentinel
        orig_trace = sys.gettrace()
        sys.settrace(sentinel)
        try:
            lines, rejects = gate.run({"tgt207.py": 90.0},
                                      ("test_a.py",), root=td)
            assert sys.gettrace() is sentinel
        finally:
            sys.settrace(orig_trace)
            os.environ.pop("GATE207_MARKER", None)
        assert lines[-1] == "COVERAGE tests=1 targets=1", lines
        assert open(marker).read() == "gate_test_a_py"
    # main() flush exact
    calls = []
    orig_print = builtins.print
    orig_run, orig_rv = gate.run, gate.runtime_verdict
    gate.run = lambda *a, **k: (["L1"], ["R1"])
    gate.runtime_verdict = lambda ev, verified=None: ("L2", "R2")
    builtins.print = lambda *a, **k: calls.append((a, k))
    try:
        assert gate.main(
            fetch_run=lambda rid: {"path": "x"},
            fetch_ancestor=lambda head, cur: True,
            current_head="a" * 40) == 1
    finally:
        builtins.print = orig_print
        gate.run, gate.runtime_verdict = orig_run, orig_rv
    assert calls == [(("L1",), {"flush": True}),
                     (("L2",), {"flush": True}),
                     (("R1",), {"flush": True}),
                     (("R2",), {"flush": True})], calls
    # __main__ guard exact both ways on a transformed copy
    import runpy
    for rel, marker in (("clean/coverage_gate.py", "GATE-MAIN"),
                        ("mutmut_merge.py", "MERGE-MAIN")):
        src = open(os.path.join(ROOT, rel)).read()
        src = src.replace("sys.exit(main())", f"print('{marker}')")
        src = src.replace("sys.exit(main(sys.argv))",
                          f"print('{marker}')")
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "mod.py")
            open(path, "w").write(src)
            for run_name, want in (("mod207", []), ("__main__", [marker])):
                got = []
                builtins.print = lambda *a, **k: got.append(a[0])
                try:
                    runpy.run_path(path, run_name=run_name)
                finally:
                    builtins.print = orig_print
                assert got == want, (rel, run_name, got)
    # mutmut_config exact selection
    mc = load("mc207", os.path.join(ROOT, "mutmut_config.py"))
    os.environ.pop("MUTMUT_SHARD", None)
    def pre(filename, data, line_index=4):
        ctx = type("C", (), {})()
        ctx.current_line_index = line_index
        ctx.filename = filename
        ctx.skip = False
        ctx.config = type("Cfg", (), {"coverage_data": data,
                                      "test_command": "run"})()
        mc.pre_mutation(ctx)
        return ctx.config.test_command
    exact = os.path.abspath("tools/x.py")
    assert pre("tools/x.py",
               {exact: {5: ["tools/test_tools.py::test_exact|run"]},
                "/else/tools/x.py": {5: [
                    "tools/test_tools.py::test_else|run"]}}) == \
        'run "tools/test_tools.py::test_exact"'
    assert pre("/tmp/s3/tools/x.py",
               {"/zzz/tools/x.py": {5: [
                    "tools/test_tools.py::test_long|run"]},
                "/aaa/x.py": {5: [
                    "tools/test_tools.py::test_short|run"]}}) == \
        'run "tools/test_tools.py::test_long"'
    assert pre("/tmp/s3/tools/x.py",
               {"/zzz/tools/x.py": {5: [
                    "bad-ctx", "tools/test_tools.py::test_good|run"]}}) == \
        'run "tools/test_tools.py::test_good"'
    # mutmut_merge exact: uri load, table choice, others, identity,
    # incomplete accounting, tested_against_hash is not identity
    mm = load("mm207", os.path.join(ROOT, "mutmut_merge.py"))
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "c.cache")
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE AAA (id INTEGER, status TEXT, "
                    "line INTEGER, tested_against_hash TEXT)")
        con.execute("CREATE TABLE MiscData (key TEXT, value TEXT)")
        con.execute("CREATE TABLE ZZZ (x TEXT)")
        con.execute("CREATE TABLE BBB (status TEXT)")
        con.executemany("INSERT INTO AAA VALUES (?, ?, ?, ?)",
                        [(1, "untested", 10, ""),
                         (2, "ok_killed", 11, "h")])
        con.execute("INSERT INTO MiscData VALUES ('k', 'v')")
        con.execute("INSERT INTO MiscData VALUES "
                    "('hash_of_tests', 'aaa207')")
        con.execute("INSERT INTO ZZZ VALUES ('z')")
        con.commit(); con.close()
        cwd = os.getcwd(); os.chdir(td)
        try:
            table, cols, rows, others = mm.load(path)
        finally:
            os.chdir(cwd)
        assert table == "AAA", table
        assert others == {"MiscData": [("k", "v")], "ZZZ": [("z",)],
                          "BBB": []}, others
        assert not [f for f in os.listdir(td) if f.startswith("file:")]
        # second cache: same rows, hash filled, table renamed
        path2 = os.path.join(td, "c2.cache")
        con = sqlite3.connect(path2)
        con.execute("CREATE TABLE AAA (id INTEGER, status TEXT, "
                    "line INTEGER, tested_against_hash TEXT)")
        con.executemany("INSERT INTO AAA VALUES (?, ?, ?, ?)",
                        [(1, "skipped", 10, "h"),
                         (2, "skipped", 11, "h")])
        con.execute("CREATE TABLE MiscData (key TEXT, value TEXT)")
        con.execute("CREATE TABLE ZZZ (x TEXT)")
        con.execute("CREATE TABLE BBB (status TEXT)")
        con.execute("INSERT INTO MiscData VALUES ('k', 'v')")
        con.execute("INSERT INTO MiscData VALUES "
                    "('hash_of_tests', 'bbb207')")
        con.execute("INSERT INTO ZZZ VALUES ('z')")
        con.commit(); con.close()
        out = os.path.join(td, "merged.cache")
        import contextlib, io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mm.main(["mutmut_merge.py", "--out", out, path, path2])
        assert rc == 1, buf.getvalue()
        assert "REJECT merge-incomplete untested=1" in buf.getvalue(), \
            buf.getvalue()
        acc = json.loads(buf.getvalue().splitlines()[0])
        assert acc["total"] == 2 and acc["killed"] == 1, acc
        # table-name-only difference rejects schema, not silent merge
        path3 = os.path.join(td, "c3.cache")
        con = sqlite3.connect(path3)
        con.execute("CREATE TABLE CCC (id INTEGER, status TEXT, "
                    "line INTEGER, tested_against_hash TEXT)")
        con.executemany("INSERT INTO CCC VALUES (?, ?, ?, ?)",
                        [(1, "skipped", 10, ""), (2, "skipped", 11, "h")])
        con.execute("CREATE TABLE MiscData (key TEXT, value TEXT)")
        con.execute("CREATE TABLE ZZZ (x TEXT)")
        con.execute("CREATE TABLE BBB (status TEXT)")
        con.execute("INSERT INTO MiscData VALUES ('k', 'v')")
        con.execute("INSERT INTO ZZZ VALUES ('z')")
        con.commit(); con.close()
        try:
            mm.main(["mutmut_merge.py", "--out", out, path, path3])
            raise AssertionError("renamed table accepted")
        except SystemExit as e:
            assert "merge-schema-mismatch" in str(e), e


# [demonstration: req-057]
# [utest->req~req-058~1]
def test_mutmut207_merge_live_log_record_51808700259():
    # #207 issue-named failing test: merge identity must not
    # reject on walk-order-dependent hash_of_tests (merge run
    # 51808700259 schema-mismatch shard-24)
    test_mutmut207_coverage_config_merge_exact()


# [demonstration: req-057]
# [utest->req~req-058~1]
def test_mutmut207_final_checkpoint_comment_order():
    # #207 run 51786126378 group 2: final checkpoint_all rc was
    # ignored and a Grafana ship/prove failure exited before the
    # terminal comment, losing shard 16's final cache + comment.
    wf = open(os.path.join(
        ROOT, ".github/workflows/mutmut-parallel.yml")).read()
    tail = wf[wf.index("wait $pids"):]
    assert "ckpt_rc=1; for ckpt_try in 1 2 3; do if checkpoint_all; " \
        "then ckpt_rc=0; break; fi; sleep 10; done" in tail, tail[:400]
    comment = tail.index('gh issue comment "$ISSUE"')
    ship = tail.index("mutmut_grafana.py ship", tail.index("rows=$rows"))
    prove = tail.index("mutmut_grafana.py prove")
    assert comment < ship < prove, (comment, ship, prove)
    assert 'if [ $ckpt_rc -ne 0 ]; then echo "REJECT checkpoint-lost ' \
        'final"; exit 1; fi' in tail



def _merge_mod():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "mutmut_merge_tpkg", os.path.join(ROOT, "mutmut_merge.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _wf(name):
    return open(os.path.join(ROOT, ".github/workflows", name)).read()


def _bash(script):
    return subprocess.run(["bash", "-c", script], capture_output=True,
                          text=True, timeout=60)


# [utest->req~req-058~1]
def test_final_checkpoint_retry_rc_265():
    # #265: three failed checkpoint_all attempts must leave a
    # non-zero ckpt_rc so REJECT checkpoint-lost final fires; the
    # old loop recorded sleep's rc (0). Extracted shell, stubbed.
    wf = _wf("mutmut-parallel.yml")
    # finalizer line only: the shard-death rejection branch
    # (#398) carries its own ckpt_try retry loop earlier
    line = [l.strip() for l in wf.splitlines()
            if l.strip().startswith("ckpt_rc=1; for ckpt_try")][0]
    with tempfile.TemporaryDirectory() as td:
        counter = os.path.join(td, "n")
        for succeed_at, want_rc, want_tries in ((0, "1", "3"),
                                                (2, "0", "2"),
                                                (1, "0", "1")):
            open(counter, "w").write("0")
            script = (
                f"checkpoint_all() {{ n=$(cat {counter}); "
                f"n=$((n+1)); echo $n > {counter}; "
                f"[ {succeed_at} -gt 0 ] && [ $n -ge {succeed_at} ]; }}; "
                f"sleep() {{ :; }}; {line}; "
                f'echo "rc=$ckpt_rc tries=$(cat {counter})"')
            p = _bash(script)
            assert p.stdout.strip() == \
                f"rc={want_rc} tries={want_tries}", (line, p.stdout,
                                                      p.stderr)
    # completion fold: Known gaps no longer lists #265 and
    # TPKG-MUT-11 is COMPLETE with this test as evidence
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert "- #265 " not in gaps, gaps
    funcs = open(os.path.join(
        ROOT, "docs/plan-functionalities.md")).read()
    assert "[TPKG-MUT-11 \u00b7 COMPLETE \u00b7 " \
        "test_final_checkpoint_retry_rc_265" in funcs


# [utest->req~req-058~1]
def test_tpkg_tpkg_mut_03_complete():
    # #287 TPKG-MUT-03: empty-cache guard, merge meta/expected-run-id
    # (missing fields never default), skipped_all>0 never green,
    # survivor pagination by bytes.
    merge = _merge_mod()
    # skipped in every shard = uncovered mutant: honest red
    r, a = _merge([
        [(1, "ok_killed", 10), (2, "skipped", 11)],
        [(1, "skipped", 10), (2, "skipped", 11)],
    ])
    assert r.returncode == 1, r.stdout
    assert a["skipped_all"] == 1 and a["complete"] is False, a
    assert "REJECT merge-skipped-all skipped_all=1" in r.stdout, r.stdout
    # meta validation exact: every field required, no defaults
    good = {"code_hash": "abc", "run_id": "42", "head": "deadbeef",
            "saved_at": "2026-12-25T00:00:00Z", "shard": 3}
    assert merge.meta_reject(good, "abc", 3, "42") == ""
    assert merge.meta_reject(good, "abc", 3, "") == ""
    assert merge.meta_reject(good, "abc", 3, "0") == ""
    for meta, want in (
            (None, "meta-not-object"),
            ([], "meta-not-object"),
            ({k: v for k, v in good.items() if k != "shard"},
             "meta-missing-field shard"),
            ({k: v for k, v in good.items() if k != "run_id"},
             "meta-missing-field run_id"),
            ({k: v for k, v in good.items() if k != "head"},
             "meta-missing-field head"),
            ({k: v for k, v in good.items() if k != "saved_at"},
             "meta-missing-field saved_at"),
            ({k: v for k, v in good.items() if k != "code_hash"},
             "meta-missing-field code_hash"),
            (dict(good, code_hash="xyz"), "meta-hash-mismatch"),
            (dict(good, shard=4), "meta-shard-mismatch"),
            (dict(good, shard="3"), "meta-field-type shard"),
            (dict(good, run_id=""), "meta-missing-field run_id"),
            (dict(good, head=""), "meta-missing-field head")):
        assert merge.meta_reject(meta, "abc", 3, "42") == want, meta
    assert merge.meta_reject(good, "abc", 3, "99") == "meta-run-mismatch"
    # pagination by bytes, content preserved, long lines hard-split
    text = "".join(f"line-{i:04d} " + "x" * 90 + "\n"
                   for i in range(50))
    parts = merge.paginate_survivors(text, 1000)
    assert len(parts) > 1 and "".join(parts) == text, parts
    assert all(len(p.encode()) <= 1000 for p in parts), parts
    long_line = "y" * 2500 + "\n"
    parts = merge.paginate_survivors(long_line, 1000)
    assert "".join(parts) == long_line
    assert all(len(p.encode()) <= 1000 for p in parts), parts
    assert merge.paginate_survivors("", 1000) == [""]
    assert merge.paginate_survivors("a\n", 1000) == ["a\n"]
    # merge workflow wiring: strict meta, skipped honest red, bytes
    mwf = _wf("coverage-mutmut-merge.yml")
    assert "meta_reject" in mwf and "split -l" not in mwf, mwf[-2000:]
    assert "paginate_survivors" in mwf
    assert "m.get('shard'" not in mwf and 'm.get("shard"' not in mwf
    assert "skipped_all" in mwf.split("bad=")[1][:300], mwf
    for needle in ("mutmut-parallel.template.yml",
                   ".github/workflows/mutmut-parallel.yml",
                   ".github/workflows/coverage-mutmut-merge.yml"):
        assert needle in mwf, needle
    # empty-cache guard shell: missing/empty/0-row cache never pushes,
    # logs checkpoint-empty-cache and records the skip
    wf = _wf("mutmut-parallel.yml")
    start = wf.index("checkpoint_shard() {")
    fn = wf[start:wf.index("checkpoint_all() {", start)]
    fn = "\n".join(l[10:] if l.startswith(" " * 10) else l
                   for l in fn.splitlines()).strip()
    # #377: per-process unique fixture paths; shared /tmp/s9871
    # + ckpt.err/checkpoint.skips raced across 8 parallel shards
    # and emptied shards 3/16/25/30 on proof 51863358813
    shard = 9871
    td377 = tempfile.mkdtemp(prefix=f"empty-cache-{os.getpid()}-")
    # root seam: MUTMUT_CKPT_TMP points the checkpoint shell at
    # this process's dir; no string rewrite (a rewrite of /tmp/
    # after substituting a /tmp/... root double-prefixes paths)
    base = os.path.join(td377, f"s{shard}")
    os.makedirs(base)
    try:
        for setup in ("missing", "empty", "zero-row"):
            cache = os.path.join(base, ".mutmut-cache")
            if os.path.exists(cache):
                os.unlink(cache)
            if setup == "empty":
                open(cache, "w").close()
            elif setup == "zero-row":
                con = sqlite3.connect(cache)
                con.execute("CREATE TABLE Mutant (id INTEGER, "
                            "status TEXT)")
                con.commit(); con.close()
            for f in (os.path.join(td377, "ckpt.err"),
                      os.path.join(td377,
                                   "checkpoint.skips")):
                if os.path.exists(f):
                    os.unlink(f)
            p = _bash(
                "git() { echo GIT-CALLED; return 99; }; "
                f"CODE_HASH=h GITHUB_RUN_ID=1 GITHUB_SHA=s "
                f"TOTAL_SHARDS=32 GH_TOKEN=t; MUTMUT_CKPT_TMP={td377}; {fn}; "
                f"checkpoint_shard {shard}; echo rc=$?")
            assert "rc=0" in p.stdout, (setup, p.stdout, p.stderr)
            assert "GIT-CALLED" not in p.stdout, (setup, p.stdout)
            err = open(os.path.join(td377, "ckpt.err")).read()
            assert "checkpoint-empty-cache" in err, (setup, err)
            assert open(os.path.join(
                td377, "checkpoint.skips")
            ).read().strip() == \
                str(shard), setup
    finally:
        subprocess.run(["rm", "-rf", td377])


# [utest->req~req-058~1,req~req-060~1,req~req-062~1]
def test_tpkg_tpkg_mut_01_complete():
    # #286 TPKG-MUT-01/02/05/09/10/13: live tail 2000B, cycle bound,
    # deep ship no cap/no line loss, ensure/prove every runner/shard,
    # ship failure kills groups, traceback-free network errors,
    # checkpoint hash incl template/workflows, restore meta schema,
    # util reject, comment before baselines with restored-vs-fresh.
    wf = _wf("mutmut-parallel.yml")
    assert "tail -c 400" not in wf and "tail -c 1500" not in wf
    assert wf.count("tail -c 2000") >= 3, wf.count("tail -c 2000")
    assert "util: unavailable" not in wf
    assert "REJECT mutmut-util-unavailable" in wf
    assert "restore.status" in wf and "restored" in wf
    assert "fresh" in wf.split("restore.status")[1][:2000]
    # live comment created before per-shard baselines launch
    comment_at = wf.index('issues/$ISSUE/comments" -F body=@/tmp/progress.md')
    assert comment_at < wf.index("tee baseline.out"), \
        "live comment after baselines"
    for needle in ("mutmut-parallel.template.yml",
                   ".github/workflows/mutmut-parallel.yml",
                   ".github/workflows/coverage-mutmut-merge.yml"):
        assert needle in wf, needle
    assert "meta_reject" in wf
    assert "checkpoint-resume-meta-invalid" in wf
    # #361: shipper reject in the watch loop kills shard groups;
    # checkpoint is async, never synchronous in the loop
    loop = wf[wf.index("while :; do"):wf.index("wait $pids")]
    ship_line = [l for l in loop.splitlines()
                 if "shipper.reject" in l][0]
    assert "kill -TERM -$p" in ship_line, ship_line
    assert "checkpoint_async" in loop, loop
    assert "checkpoint_all;" not in loop.split(
        "shipper.reject")[0].split("next_ckpt")[0], loop
    # #361: main loop polls every 5s (checkpoint by elapsed
    # interval, sub-60s honoured within the poll, never rounded
    # to the ship cadence); ship cadence is the shipper's own
    assert "ckpt_every" not in wf and "next_ckpt" in wf
    assert "nap_for" not in wf, "synchronous nap cycle remains"
    assert "sleep 5; cycles=$((cycles+1))" in loop, loop
    # grafana ship/ensure/prove behaviour
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import mutmut_grafana as mg
    import urllib.error
    with tempfile.TemporaryDirectory() as td:
        f = os.path.join(td, "out"); st = os.path.join(td, "state")
        open(f, "w").write("".join(f"line{i}\n" for i in range(250)))
        assert mg.tail_new(f, st) == [f"line{i}" for i in range(250)]
    s = mg.streams_for("7", 2, [3], [], {3: [f"m{i}" for i in range(250)]})
    assert len(s[0]["values"]) == 250, len(s[0]["values"])
    # network errors reject by name, never traceback
    orig_urlopen = mg.urllib.request.urlopen
    saved_env = dict(os.environ)
    try:
        def boom(exc):
            def _open(req, timeout=0):
                raise exc
            return _open
        stream = [{"stream": {}, "values": [["1", "x"]]}]
        for fn, exc, want in (
                (lambda: mg.push_streams(stream, "tok"),
                 urllib.error.URLError("down"),
                 "REJECT mutmut-grafana-network"),
                (lambda: mg.push_streams(stream, "tok"),
                 urllib.error.HTTPError("u", 503, "x", {}, None),
                 "REJECT mutmut-grafana-push http=503"),
                (lambda: mg.query_count("r", 0, "all", "s", "tok"),
                 urllib.error.URLError("down"),
                 "REJECT mutmut-grafana-network"),
                (lambda: mg.query_count("r", 0, "all", "s", "tok"),
                 urllib.error.HTTPError("u", 502, "x", {}, None),
                 "REJECT mutmut-grafana-query http=502")):
            mg.urllib.request.urlopen = boom(exc)
            try:
                fn(); raise AssertionError(want)
            except SystemExit as e:
                assert want in str(e), (want, e)
        class BadJson:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def read(self): return b"not json"
        mg.urllib.request.urlopen = lambda req, timeout=0: BadJson()
        try:
            mg.query_count("r", 0, "all", "s", "tok")
            raise AssertionError("bad json accepted")
        except SystemExit as e:
            assert "mutmut-grafana-query-invalid-response" in str(e), e
        # peek/commit edges: missing files commit nothing
        assert mg.tail_peek("/nonexistent-286/out", "/nonexistent-286/st") == ([], None)
        assert mg.surface_peek("/nonexistent-286/progress.md",
                               "/nonexistent-286/st") == ([], None)
        mg.tail_commit("/nonexistent-286/st", "p", None)
        mg.surface_commit("/nonexistent-286/st", "p", None)
        # credential line: named SystemExit, not RuntimeError traceback
        try:
            mg.push_streams(mg.streams_for("7", 0, [], ["leak tok123"],
                                           {}), "tok123")
            raise AssertionError("credential shipped")
        except SystemExit as e:
            assert "credential-in-line" in str(e), e
        # ship failure advances no tail state: retry ships everything
        class Resp:
            status = 204
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def read(self): return b""
        bodies = []
        mg.urllib.request.urlopen = lambda req, timeout=0: (
            bodies.append(json.loads(req.data)), Resp())[1]
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "s0"))
            open(os.path.join(td, "progress.md"), "w").write(
                "surface-one\n")
            open(os.path.join(td, "s0", "out"), "w").write(
                "".join(f"deep{i}\n" for i in range(250)))
            os.environ.update(GROUP="0", SHARDS="0",
                              MUTMUT_GRAFANA_TMP=td,
                              GITHUB_RUN_ID="42", LOKI_WRITE_TOKEN="")
            try:
                mg.main(["x", "ship"]); raise AssertionError("ship ok")
            except SystemExit as e:
                assert "token-missing" in str(e), e
            os.environ["LOKI_WRITE_TOKEN"] = "wtok"
            assert mg.main(["x", "ship"]) == 0
            shipped = [v[1] for b in bodies for st_ in b["streams"]
                       for v in st_["values"]]
            assert "surface-one" in shipped, shipped[:5]
            assert shipped.count("deep0") == 1, shipped[:5]
            assert "deep249" in shipped, shipped[-5:]
            # rewritten shorter progress.md still ships (hash, not size)
            bodies.clear()
            open(os.path.join(td, "progress.md"), "w").write("s2\n")
            assert mg.main(["x", "ship"]) == 0
            shipped = [v[1] for b in bodies for st_ in b["streams"]
                       for v in st_["values"]]
            # #363: every ship also carries the heartbeat verdict,
            # on the surface stream specifically
            surface = [v[1] for b in bodies for st_ in b["streams"]
                       if st_["stream"]["source"] ==
                       "runner-0-surface" for v in st_["values"]]
            # exact diag schema: key order and length bound,
            # not only the prefix -- a malformed, reordered,
            # extended or unbounded suffix must not ship green
            diag_keys = ["diag", "group", "ts", "elapsed_s",
                         "verdict", "shards", "cpu",
                         "ram_used_bytes", "ram_total_bytes",
                         "ram_pct", "swap_used_bytes",
                         "swap_total_bytes", "load1", "load5",
                         "load15", "our_count", "our_cpu_pct",
                         "our_rss_bytes", "our_states",
                         "top_other", "backlog_bytes",
                         "backlog_lines", "last_push_ms",
                         "push_fails", "checkpoint_state",
                         "checkpoint_age_s",
                         "checkpoint_duration_s",
                         "disk_free_bytes", "tmp_bytes",
                         "cache_bytes", "sampler_ms"]
            def diag_schema_ok(line):
                # every token carries key=value with a non-empty
                # value: a bare key token (no "=") or empty
                # value is a formatter regression, never green
                # (cubic P2; values may contain further "="
                # e.g. the shards token, so at least one)
                tokens = line.split()
                return len(line) <= 3500 and \
                    len(tokens) == len(diag_keys) and all(
                        "=" in t and t.split("=", 1)[0] == key
                        and t.split("=", 1)[1]
                        for t, key in zip(tokens, diag_keys))
            assert shipped[0] == "s2" and len(shipped) == 3 and \
                surface == shipped and shipped[1].startswith(
                    "heartbeat group=0 verdict=ok age_s=") and \
                shipped[2].startswith(
                    "diag=heartbeat group=0 ") and \
                diag_schema_ok(shipped[2]), shipped
            assert not diag_schema_ok(
                shipped[2] + " extra=1"), shipped[2]
            assert not diag_schema_ok(
                shipped[2] + " junk"), shipped[2]
            assert not diag_schema_ok(
                "diag=heartbeat group=0 " + "x" * 4000)
            swapped = shipped[2].split()
            swapped[4], swapped[5] = swapped[5], swapped[4]
            assert not diag_schema_ok(" ".join(swapped)), swapped
            bare = shipped[2].split()
            bare[-2] = "cache_bytes"
            assert not diag_schema_ok(" ".join(bare)), bare
            empty = shipped[2].split()
            empty[-2] = "cache_bytes="
            assert not diag_schema_ok(" ".join(empty)), empty
        # ensure proves every runner surface, not runner-0 only
        pushed, queried = [], []
        orig_push, orig_query = mg.push_streams, mg.query_count
        orig_ensure = mg.log_agent.ensure_attempt_folder
        orig_sleep = mg.time.sleep
        try:
            mg.log_agent.ensure_attempt_folder = lambda *a: "dash"
            mg.push_streams = lambda s, t: (
                pushed.extend(x["stream"]["source"] for x in s),
                len(s))[1]
            mg.query_count = lambda run, g, shard, source, tok: (
                queried.append(source), 1)[1]
            mg.time.sleep = lambda s: None
            os.environ.update(RUNNERS="3", GITHUB_RUN_ID="42",
                              LOKI_WRITE_TOKEN="w", LOKI_READ_TOKEN="r",
                              GRAFANA_FOLDER_TOKEN="f")
            assert mg.main(["x", "ensure"]) == 0
            assert pushed == [f"runner-{g}-surface" for g in range(3)], \
                pushed
            assert queried == pushed, queried
            # ensure folder failure non-duplicate: named, no traceback
            mg.log_agent.ensure_attempt_folder = lambda *a: (_ for _ in ()).throw(
                RuntimeError("folder boom"))
            try:
                mg.main(["x", "ensure"]); raise AssertionError("ensure ok")
            except SystemExit as e:
                assert str(e) == "REJECT mutmut-grafana-ensure folder boom", e
            # prove: one empty shard deep rejects naming the shard
            mg.query_count = lambda run, g, shard, source, tok: \
                1 if source.endswith("surface") or str(shard) == "8" else 0
            os.environ.update(GROUP="1", SHARDS="8 9",
                              LOKI_READ_TOKEN="r")
            try:
                mg.main(["x", "prove"]); raise AssertionError("prove ok")
            except SystemExit as e:
                assert "empty-stream" in str(e) and "shard=9" in str(e), e
        finally:
            mg.push_streams, mg.query_count = orig_push, orig_query
            mg.log_agent.ensure_attempt_folder = orig_ensure
            mg.time.sleep = orig_sleep
    finally:
        mg.urllib.request.urlopen = orig_urlopen
        os.environ.clear(); os.environ.update(saved_env)
# [utest->req~req-052~1]
def test_tpkg_tpkg_test_05_complete():
    # #284 TPKG-TEST-05/10: coverage.py --branch is a real gate every
    # build (ci.yml PR+push), not dispatch-only with swallowed report
    # failures: per-file + total branch ratchets, settrace line-pct
    # comparison with the test_seq_lock exclusion as the one named
    # delta, named rejects. The gate script is executed here on
    # synthetic inputs (made-to-fail), not merely text-asserted; the
    # dispatch workflow carries the identical script.
    import json as _json
    import re as _re
    sys.path.insert(0, os.path.join(ROOT, "clean"))
    import coverage_gate as gate
    ci = open(os.path.join(ROOT, ".github/workflows/ci.yml")).read()
    disp = open(os.path.join(
        ROOT, ".github/workflows/coverage-mutmut.yml")).read()
    for wf in (ci, disp):
        assert "|| true" not in wf, wf
        assert 'coverage==7.6.4' in wf
        assert "coverage run --branch --append" in wf
        assert "--data-file=/tmp/cov-branch.data" in wf
        m = _re.search(r'--include="([^"]+)"', wf)
        assert m and set(m.group(1).split(",")) == set(gate.TARGETS), m
        for rel in gate.TEST_FILES:
            assert rel in wf, rel
        # report/json failures fatal, never swallowed (#431 cubic):
        # no --ignore-errors anywhere, each rc folded into the
        # step rc that exits nonzero at the end
        assert "--ignore-errors" not in wf, wf
        assert "coverage report --data-file=/tmp/cov-branch.data " \
            "-m | tee /tmp/cov.txt; rrc=$?; " \
            "if [ $rrc -ne 0 ]; then rc=$rrc; fi" in wf, wf
        assert "coverage json --data-file=/tmp/cov-branch.data " \
            "-o /tmp/cov.json; jrc=$?; " \
            "if [ $jrc -ne 0 ]; then rc=$jrc; fi" in wf, wf
        assert "docs/coverage-branch-ratchets.json" in wf
    # every build: ci fires on pull_request and push to main, and the
    # branch step sits in the required fixtures job after settrace
    assert "pull_request:" in ci and "branches: [main]" in ci
    assert ci.index("coverage ratchet gate") < ci.index(
        "coverage.py --branch cross-check gate (#284)")
    assert "/tmp/coverage.out" in ci
    # pinned-gate exclusion delta asserted: branch runs the clean
    # entrypoint (which calls test_seq_lock), settrace excludes it
    clean_tests = open(os.path.join(
        ROOT, "clean/test_log_agent.py")).read()
    entry = clean_tests.rsplit('if __name__ == "__main__":', 1)[1]
    assert "test_seq_lock()" in entry
    assert gate.EXCLUDED_TESTS == {"test_seq_lock"}
    # ratchet map exact: keys are the shipped targets, values are the
    # fresh measured branch pct minus epsilon (PLAN.md table)
    ratchets = _json.load(open(os.path.join(
        ROOT, "docs/coverage-branch-ratchets.json")))
    assert ratchets == {
        "files": {
            "clean/coverage_gate.py": 97.35,
            "clean/log_agent.py": 99.43,
            "mutmut_config.py": 97.25,
            "mutmut_merge.py": 97.15,
            "tools/governance_gate.py": 96.02,
            "tools/mutmut_grafana.py": 98.08,
            "tools/mutmut_parallel_plan.py": 100.0,
            "tools/mutmut_runner.py": 94.43,
            "tools/mutmut_silence_watchdog.py": 98.42,
            "tools/validate_dispatch_inputs.py": 100.0,
        },
        "max_settrace_delta": 2.0,
        "total": 97.87,
    }, ratchets
    assert set(ratchets["files"]) == set(gate.TARGETS)
    # extract and EXECUTE the gate script from both workflows
    def extract(wf):
        start = wf.index("python3 - /tmp/cov.json")
        start = wf.index("\n", start) + 1
        end = wf.index("\n          PY\n", start)
        lines = wf[start:end].splitlines()
        return "\n".join(l[10:] if l.startswith("          ") else l
                         for l in lines) + "\n"
    script = extract(ci)
    assert extract(disp) == script, "dispatch gate script drifted"
    assert "coverage-branch-below-ratchet" in script

    def run_gate(cov, settrace_text, ratchet_obj=None):
        with tempfile.TemporaryDirectory() as td:
            cp, sp, rp = (os.path.join(td, n) for n in
                          ("cov.json", "st.out", "ratchets.json"))
            open(cp, "w").write(cov if isinstance(cov, str)
                                else _json.dumps(cov))
            open(sp, "w").write(settrace_text)
            _json.dump(ratchet_obj or ratchets, open(rp, "w"))
            r = subprocess.run([sys.executable, "-", cp, sp, rp],
                               input=script, capture_output=True,
                               text=True, check=False)
            return r.returncode, r.stdout

    def cov_obj(pct=100.0, line_cov=99, total=99.0, drop=None, extra=None):
        files = {name: {"summary": {
            "percent_covered": pct, "covered_lines": line_cov,
            "num_statements": 100}} for name in ratchets["files"]}
        if drop:
            del files[drop]
        if extra:
            files[extra] = {"summary": {
                "percent_covered": 100.0, "covered_lines": 1,
                "num_statements": 1}}
        return {"files": files, "totals": {"percent_covered": total}}

    settrace_text = "".join(
        f"COVERAGE {name} 99/100 = 99.00% threshold=90% ratchet=90%\n"
        for name in ratchets["files"])
    rc, out = run_gate(cov_obj(), settrace_text)
    assert rc == 0, out
    assert "COVERAGE-BRANCH total pct=99.00 ratchet=97.87 " \
        "exclusion=test_seq_lock-settrace-only" in out, out
    assert out.count("COVERAGE-BRANCH ") == 11, out
    # made-to-fail: each defect reds by its own name
    rc, out = run_gate(cov_obj(pct=95.0), settrace_text)
    assert rc == 1 and "coverage-branch-below-ratchet " \
        "target=clean/log_agent.py pct=95.00 ratchet=99.43" in out, out
    rc, out = run_gate(cov_obj(pct=80.0), settrace_text)
    assert rc == 1 and "coverage-branch-below-90" in out, out
    rc, out = run_gate(cov_obj(total=90.0), settrace_text)
    assert rc == 1 and "coverage-branch-total-below-ratchet " \
        "pct=90.00 ratchet=97.87" in out, out
    rc, out = run_gate(cov_obj(line_cov=90), settrace_text)
    assert rc == 1 and "coverage-branch-settrace-delta" in out, out
    rc, out = run_gate(cov_obj(drop="mutmut_merge.py"), settrace_text)
    assert rc == 1 and "coverage-branch-file-missing " \
        "target=mutmut_merge.py" in out, out
    rc, out = run_gate(cov_obj(extra="tools/extra.py"), settrace_text)
    assert rc == 1 and "coverage-branch-unknown-file " \
        "target=tools/extra.py" in out, out
    rc, out = run_gate("{nope", settrace_text)
    assert rc == 1 and "coverage-branch-input-invalid" in out, out
    rc, out = run_gate(cov_obj(), "no settrace lines\n")
    assert rc == 1 and "coverage-branch-settrace-missing" in out, out
    # made-to-fail fatal contract: a coverage data file naming a
    # deleted source makes report AND json exit nonzero (the
    # deleted fixture-config shape --ignore-errors once hid)
    with tempfile.TemporaryDirectory() as td:
        gone = os.path.join(td, "gone_config.py")
        open(gone, "w").write("x = 1\n")
        runner_py = os.path.join(td, "run_gone.py")
        open(runner_py, "w").write(
            "import sys; sys.path.insert(0, %r); "
            "import gone_config\n" % td)
        data = os.path.join(td, "cov.data")
        subprocess.run(
            [sys.executable, "-m", "coverage", "run", "--branch",
             "--data-file=" + data,
             "--include=" + gone, runner_py],
            check=True, capture_output=True)
        os.unlink(gone)
        for argv in (["report", "-m"],
                     ["json", "-o", os.path.join(td, "cov.json")]):
            r = subprocess.run(
                [sys.executable, "-m", "coverage"] + argv +
                ["--data-file=" + data],
                capture_output=True, text=True)
            # the failure must name the deleted source itself,
            # never a no-data false pass (CodeRabbit #433)
            assert r.returncode != 0, (argv, r.stdout, r.stderr)
            assert "gone_config.py" in r.stdout + r.stderr, \
                (argv, r.stdout, r.stderr)
            assert "No data" not in r.stdout + r.stderr, \
                (argv, r.stdout, r.stderr)
    # PLAN folds the fresh branch measurement + every-build gate
    plan = " ".join(open(os.path.join(ROOT, "PLAN.md")).read().split())
    for needle in ("4932 statements", "63 missed", "2292 branches",
                   "52 partial", "98.27%",
                   "branch gate runs in CI on every pull request and "
                   "push to main",
                   "docs/coverage-branch-ratchets.json",
                   "coverage-branch-below-ratchet",
                   "coverage-branch-settrace-delta"):
        assert needle in plan, needle
    # #344: PLAN branch-ratchet total tied mechanically to the
    # pinned json total, so the plan figure cannot drift again
    m = _re.search(r"coverage-branch-ratchets\.json \(measured "
                  r"minus epsilon, total ([0-9.]+)\)", plan)
    assert m, plan[plan.index("coverage-branch-ratchets.json"):]
    assert float(m.group(1)) == ratchets["total"], \
        (m.group(1), ratchets["total"])
    funcs = open(os.path.join(
        ROOT, "docs/plan-functionalities.md")).read()
    fm = _re.search(r"ratchets total ([0-9.]+)", funcs)
    assert fm and float(fm.group(1)) == ratchets["total"], fm



# [utest->req~req-051~1]
def test_mutmut207b_partition_exact():
    # #207 second batch: run 51802487908 non-killed partition is
    # documented exact, every id named, untested re-run owed.
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    doc = open(os.path.join(root, "docs/mutmut-survivors-207.md")).read()
    assert "118 = 43 killed + 75 equivalent" in doc
    assert "killed 5609 + survived 104 +" in doc
    assert "suspicious 14 + timeout 0 + untested 16" in doc
    for mid in ("4923", "4924", "4661", "5713"):
        assert mid in doc, mid


# [utest->req~req-058~1]
def test_mutmut287_hash_of_tests_volatile_exact():
    # #287 / merge run 51808700259: MiscData hash_of_tests differs
    # per runner (shard 0 vs shard 24) although run/head/code_hash
    # and SourceFile/Line identity match. It is volatile per-runner
    # progress like baseline_time_elapsed, never schema identity;
    # every other MiscData row still rejects by name.
    import contextlib
    import importlib.util
    import io
    spec = importlib.util.spec_from_file_location(
        "mutmut_merge287", os.path.join(ROOT, "mutmut_merge.py"))
    merge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(merge)
    with tempfile.TemporaryDirectory() as td:
        def cache(name, rows, misc):
            path = os.path.join(td, name)
            _cache(path, rows)
            con = sqlite3.connect(path)
            con.executemany("INSERT INTO MiscData VALUES (?, ?)", misc)
            con.commit(); con.close()
            return path
        a_path = cache("a.cache", [(1, "ok_killed", 10),
                                   (2, "skipped", 11)],
                       [("hash_of_tests", "2293303b"),
                        ("version", "4")])
        b_path = cache("b.cache", [(1, "skipped", 10),
                                   (2, "ok_killed", 11)],
                       [("hash_of_tests", "c18cb61f"),
                        ("version", "4")])
        # volatile rows excluded from identity, real rows kept exact
        assert merge.load(a_path)[3] == {"MiscData": [("version", "4")]}
        assert merge.load(b_path)[3] == {"MiscData": [("version", "4")]}
        out = os.path.join(td, "merged.cache")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = merge.main(["mutmut_merge.py", "--out", out,
                             a_path, b_path])
        assert rc == 0, buf.getvalue()
        assert json.loads(buf.getvalue()) == {
            "shards": 2, "total": 2, "per_shard_owned": [1, 1],
            "killed": 2, "survived": 0, "timeout": 0,
            "suspicious": 0, "skipped_all": 0, "untested": 0,
            "conflicts": [], "other_statuses": {},
            "complete": True}, buf.getvalue()
        # hash_of_tests absent in one shard is still volatile
        c_path = cache("c.cache", [(1, "skipped", 10),
                                   (2, "ok_killed", 11)],
                       [("version", "4")])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert merge.main(["mutmut_merge.py", "--out", out,
                               a_path, c_path]) == 0, buf.getvalue()
        # a real owner status wins over a lagging shard's untested
        # row (shard 18 periodic cache, run 51802487908: 583
        # untested rows, 567 with a real status elsewhere; exact
        # accounting is untested=16, never 583)
        r, a = _merge([[(1, "untested", 10), (2, "untested", 11)],
                       [(1, "ok_killed", 10), (2, "skipped", 11)]])
        assert r.returncode == 1, r.stdout
        assert r.stdout.splitlines()[1] == \
            "REJECT merge-incomplete untested=1", r.stdout
        assert a == {"shards": 2, "total": 2,
                     "per_shard_owned": [0, 1], "killed": 1,
                     "survived": 0, "timeout": 0, "suspicious": 0,
                     "skipped_all": 0, "untested": 1,
                     "conflicts": [], "other_statuses": {},
                     "complete": False}, a
        # empty-string status is untested progress, same precedence
        r, a = _merge([[(1, "", 10)], [(1, "ok_killed", 10)]])
        assert r.returncode == 0, r.stdout
        assert a["killed"] == 1 and a["untested"] == 0 \
            and a["complete"] is True, a
        # a differing real MiscData field still rejects by name,
        # even when hash_of_tests also differs
        d_path = cache("d.cache", [(1, "skipped", 10),
                                   (2, "ok_killed", 11)],
                       [("hash_of_tests", "c18cb61f"),
                        ("version", "5")])
        try:
            merge.main(["mutmut_merge.py", "--out", out, a_path, d_path])
            raise AssertionError("real MiscData mismatch accepted")
        except SystemExit as e:
            assert str(e) == (
                "REJECT merge-schema-mismatch %s table/ids/other-tables "
                "differ from %s" % (d_path, a_path)), e
# [utest->req~req-052~1]
def test_tpkg_tpkg_test_03_complete():
    # #283 TPKG-TEST-03/08: ratchets at fresh measured-minus-epsilon
    # (a real drop reds, not only a drop below the stale ratchet),
    # denominator pinned per target so deleting code to buy coverage
    # reds by name, every build test file entrypoint calls every
    # defined test (the test_owner_selector_exact_narrow_209 omission
    # class), shell reject sites pinned by exact name multiset, and
    # the PLAN measured table fresh.
    import collections
    import re as _re
    sys.path.insert(0, os.path.join(ROOT, "clean"))
    import coverage_gate as gate
    assert gate.TARGETS == {
        "clean/log_agent.py": 99.90,
        "clean/coverage_gate.py": 98.23,
        "mutmut_config.py": 100.0,
        "mutmut_merge.py": 98.19,
        "tools/governance_gate.py": 96.53,
        "tools/mutmut_parallel_plan.py": 100.0,
        "tools/validate_dispatch_inputs.py": 100.0,
        "tools/mutmut_grafana.py": 99.31,
        "tools/mutmut_runner.py": 95.40,
        "tools/mutmut_silence_watchdog.py": 99.45,
    }, gate.TARGETS
    assert gate.DENOMINATORS == {
        "clean/log_agent.py": 4510,  # 4276 kvm/redroid + blood-spike #555 + EMU-08 stability/negatives #553
        "clean/log_agent.py": 4371,  # REQ-067 all-routes+simulator+qemu #550 + push sentinel + EMU-08 stability/negatives #553
        "clean/log_agent.py": 4415,  # REQ-067 blood-spike #555 (4276 kvm/redroid, 4415 blood-spike)
        "clean/log_agent.py": 4482,  # REQ-067 blood-spike #555 + guest control #551
        "clean/coverage_gate.py": 207,
        "mutmut_config.py": 64,
        "mutmut_merge.py": 147,
        "tools/governance_gate.py": 1037,  # #517 reconstructed readback gate
        "tools/mutmut_parallel_plan.py": 59,
        "tools/validate_dispatch_inputs.py": 37,
        "tools/mutmut_grafana.py": 840,  # #477 ETA exact
        "tools/mutmut_runner.py": 826,
        "tools/mutmut_silence_watchdog.py": 146,
    }, gate.DENOMINATORS
    for rel, pinned in gate.DENOMINATORS.items():
        actual = gate.ast_denominator(os.path.join(ROOT, rel))
        assert actual == pinned, (rel, actual, pinned)
    assert gate.denominator_verdict("x.py", 10, 10) is None
    assert gate.denominator_verdict("x.py", 9, 10) == (
        "REJECT coverage-denominator-drift target=x.py "
        "denominator=9 pinned=10")
    assert gate.denominator_verdict("x.py", 11, 10) == (
        "REJECT coverage-denominator-drift target=x.py "
        "denominator=11 pinned=10")
    # run() honours the pin: a synthetic target whose denominator
    # drifted from its pin reds even at full coverage
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "clean"))
        os.makedirs(os.path.join(td, "tools"))
        open(os.path.join(td, "tgt283.py"), "w").write("x = 1\n")
        open(os.path.join(td, "test_target.py"), "w").write(
            "import tgt283\n\n\ndef test_x():\n"
            "    assert tgt283.x == 1\n")
        before_path = list(sys.path)
        try:
            lines, rejects = gate.run(
                {"tgt283.py": 90.0}, ("test_target.py",), root=td,
                denominators={"tgt283.py": 5})
        finally:
            sys.path[:] = before_path
        assert any("coverage-denominator-drift target=tgt283.py"
                   in r for r in rejects), rejects
    # entrypoint completeness: defined == called, every build file
    for rel in gate.TEST_FILES:
        text = open(os.path.join(ROOT, rel)).read()
        defined = _re.findall(r"^def (test_\w+)", text, _re.M)
        entry = text.rsplit('if __name__ == "__main__":', 1)[1]
        called = _re.findall(r"(test_\w+)\(\)", entry)
        assert sorted(called) == sorted(defined), (
            rel, sorted(set(defined) - set(called)),
            sorted(set(called) - set(defined)))
        assert len(called) == len(set(called)), rel
    clean_entry = open(os.path.join(
        ROOT, "clean/test_log_agent.py")).read().rsplit(
            'if __name__ == "__main__":', 1)[1]
    assert "test_owner_selector_exact_narrow_209()" in clean_entry
    # shell denominator exact by name, not only a regex count: any
    # new/renamed/removed reject site changes the multiset or the
    # total REJECT occurrence count and reds here
    script = open(os.path.join(ROOT, "tools/validate-config.sh")).read()
    code = "\n".join(l for l in script.splitlines()
                     if not l.lstrip().startswith("#"))
    names = [n for n in _re.findall(
        r'(?:reject|echo) "REJECT: ([^ "]+)', code)
        if not n.startswith("$")]  # reject() definition itself
    names += _re.findall(r'(?:^|\s|&&|\|\|)reject "([^ "]+)', code,
                         _re.M)
    want = collections.Counter({
        "no": 1, "config": 1, "not": 1, "config-not-object": 1,
        "config-comment-shape": 1, "config-credential-key": 1,
        "config-unknown-key": 9, "config-attempt-name": 1,
        "config-grafana-shape": 1, "config-grafana-unknown-key": 1,
        "config-grafana-home": 1, "config-datasource-uid": 1,
        "config-sources-empty": 1, "config-source-shape": 1,
        "config-source-name": 1, "config-source-plantable": 1,
        "config-source-duplicate": 1,
        "config-source-is-audit-stream": 1,
        "config-source-plantable-secondary": 1,
        "config-inspection-shape": 1, "config-inspection-gaps": 1,
        "config-runtime-tests-empty": 1,
        "config-runtime-test-shape": 1, "config-runtime-test": 1,
        "config-runtime-tests-missing": 1,
        "config-missing-field": 1,
        "config-control-shape": 1, "config-control-unknown-key": 1,
        "config-control-enabled": 1, "config-control-route": 1,
        "config-control-auth": 1,
        "config-control-heartbeat-bound": 1,
        "config-control-latency-bound": 1,
        "config-control-host-pattern": 1,
        "config-control-challenge-shape": 1,
        "config-control-challenge-unknown-key": 1,
        "config-control-challenge-enabled": 1,
        "config-control-challenge-disabled": 1,
        "config-control-challenge-route": 1,
        "config-control-challenge-auth": 2,
        "config-control-challenge-window": 1,
        "config-control-challenge-mirror": 1,
        "config-emulation-shape": 1,
        "config-emulation-unknown-key": 1,
        "config-emulation-enabled": 1,
        "config-emulation-route": 1,
        "config-emulation-route-arch": 1,
        "config-emulation-probe-required": 1,
        "config-emulation-resources": 1,
        "config-emulation-boot-bounds": 1,
        "config-emulation-control-route": 1,
        "config-emulation-control-auth": 1,
        "config-emulation-logs-source": 2,
        "config-emulation-image": 1,
        "config-emulation-snapshot": 1,
        "config-emulation-input": 1,
        "config-emulation-screenshot": 1})
    assert collections.Counter(names) == want, (
        collections.Counter(names) - want, want - collections.Counter(names))
    assert sum(want.values()) == 67
    # every uppercase REJECT token in code is one of the 3 early
    # echo sites, the reject() definition, or a CONFIG REJECTED
    # summary: no other reject form hides outside the multiset
    assert code.count("REJECT") == 3 + 1 + 2, code.count("REJECT")
    # PLAN measured table fresh (fractions from the gate run)
    plan = " ".join(open(os.path.join(ROOT, "PLAN.md")).read().split())
    for needle in ("2192/2194 = 99.91%", "ratchet 99.90",
                   "164/167 = 98.20%", "ratchet 98.19",
                   "1058/1092 = 96.89%", "ratchet 96.53",
                   "governance_gate 1058/1092 = 96.89% on local "
                   "Python 3.12 (ratchet 96.53, denominator grown by "
                   "the #282/#266 governance gates and the #330 "
                   "duplicate-test gate since the 1dbfcdb8 "
                   "measurement; AST denominator pin 1037 (grown by "
                   "the #517 reconstructed readback gate and the #480 "
                   "checkpoint slug gate",
                   "825/857 = 96.27%", "ratchet 95.40",
                   "coverage-denominator-drift",
                   "test_owner_selector_exact_narrow_209"):
        assert needle in plan, needle


# [utest->req~req-052~1]
def test_tpkg_tpkg_test_07_complete():
    # #285 TPKG-TEST-07: runtime evidence authenticity and freshness
    # verified gate-side against the GitHub API: run exists, is
    # completed, workflow path and conclusion match the item class
    # (controls failure on clean-audit, handoff success on
    # runner-handoff-120, the rest success on clean-audit), the
    # run head_sha starts with the committed head, and the head is
    # an ancestor of the current HEAD. A fabricated, mismatched,
    # reused-control or diverged-head evidence reds by name.
    import json as _json
    sys.path.insert(0, os.path.join(ROOT, "clean"))
    import coverage_gate as gate
    evidence = _json.load(open(os.path.join(
        ROOT, "docs/runtime-coverage.json")))
    # truthfully refreshed heads (real runs, records in
    # docs/live-log-records/): 51790914503 success bda80145 covers
    # the embedded runtime tests + stream identity + live record;
    # 51784779471 success 5e828111 names GRAFANA-EFFECTIVE exact
    for item in ("folder-readback", "heartbeat-liveness",
                 "challenge-last5", "owner-watch", "stream-identity",
                 "live-log-record"):
        assert evidence[item] == {"run": 51790914503,
                                  "head": "bda80145"}, item
    assert evidence["grafana-effective-permission"] == {
        "run": 51784779471, "head": "5e828111"}
    assert gate.RUNTIME_SPEC["control-plant-off"] == (
        ".github/workflows/clean-audit.yml", "failure")
    assert gate.RUNTIME_SPEC["handoff-template"] == (
        ".github/workflows/runner-handoff-120.yml", "success")
    assert gate.RUNTIME_SPEC["owner-watch"] == (
        ".github/workflows/clean-audit.yml", "success")
    assert set(gate.RUNTIME_SPEC) == set(gate.RUNTIME_ITEMS)

    def good_runs(ev):
        runs = {}
        for item, e in ev.items():
            path, conclusion = gate.RUNTIME_SPEC[item]
            runs[e["run"]] = {"path": path, "conclusion": conclusion,
                              "status": "completed",
                              "head_sha": e["head"] + "0" * 32}
        return runs

    def verdict(ev, runs=None, ancestors=None):
        if runs is None:
            runs = good_runs(ev)
        if ancestors is None:
            ancestors = {e["head"] for e in ev.values()}
        return gate.runtime_verdict(ev, verified=(runs, ancestors))

    line, reject = verdict(evidence)
    assert reject is None and "20/20 = 100.00%" in line, (line, reject)
    # each defect reds by its own name
    runs = good_runs(evidence)
    del runs[evidence["owner-watch"]["run"]]
    # owner-watch shares its run with other items; remove only via
    # a unique-run item instead for the missing-run case
    runs = good_runs(evidence)
    del runs[evidence["handoff-template"]["run"]]
    _, reject = verdict(evidence, runs=runs)
    assert reject == ("REJECT runtime-evidence-run-missing "
                      "item=handoff-template run=51609092337"), reject
    for mutate, want in (
            ({"path": ".github/workflows/ci.yml"},
             "runtime-evidence-workflow-mismatch item=handoff-template"),
            ({"conclusion": "failure"},
             "runtime-evidence-conclusion-mismatch item=handoff-template"),
            ({"status": "in_progress"},
             "runtime-evidence-not-completed item=handoff-template"),
            ({"head_sha": "f" * 40},
             "runtime-evidence-head-mismatch item=handoff-template")):
        runs = good_runs(evidence)
        runs[evidence["handoff-template"]["run"]].update(mutate)
        _, reject = verdict(evidence, runs=runs)
        assert want in reject, (mutate, reject)
    ancestors = {e["head"] for e in evidence.values()}
    ancestors.discard(evidence["handoff-template"]["head"])
    _, reject = verdict(evidence, ancestors=ancestors)
    assert reject == ("REJECT runtime-evidence-head-not-ancestor "
                      "item=handoff-template head=ea769db"), reject
    # one run cannot evidence two different controls
    ev2 = dict(evidence)
    ev2["control-lossy"] = dict(evidence["control-plant-off"])
    _, reject = verdict(ev2)
    assert "runtime-evidence-run-reused" in reject, reject
    assert "control-lossy" in reject and "control-plant-off" in reject
    # main() gate-side: injected fetchers verify; no token and no
    # injection rejects by name instead of passing unverified
    import contextlib
    import io
    saved_run = gate.run
    gate.run = lambda *a, **k: (["COVERAGE x 1/1"], [])
    try:
        def fetch_run(run_id):
            for item, e in evidence.items():
                if e["run"] == run_id:
                    path, conclusion = gate.RUNTIME_SPEC[item]
                    return {"path": path, "conclusion": conclusion,
                            "status": "completed",
                            "head_sha": e["head"] + "0" * 32}
            raise AssertionError(run_id)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gate.main(fetch_run=fetch_run,
                           fetch_ancestor=lambda head, cur: True,
                           current_head="a" * 40)
        assert rc == 0, buf.getvalue()
        assert "RUNTIME-EVIDENCE verified" in buf.getvalue(), buf.getvalue()
        saved_env = {k: os.environ.pop(k, None)
                     for k in ("GH_TOKEN", "GITHUB_TOKEN")}
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = gate.main()
            assert rc == 1, buf.getvalue()
            assert ("REJECT runtime-evidence-unverified "
                    "reason=no-token") in buf.getvalue(), buf.getvalue()
        finally:
            for k, v in saved_env.items():
                if v is not None:
                    os.environ[k] = v
    finally:
        gate.run = saved_run
    # every-build wiring: CI and clean-audit fixtures pass a token
    ci = open(os.path.join(ROOT, ".github/workflows/ci.yml")).read()
    assert "actions: read" in ci
    cov_step = ci.split("coverage ratchet gate", 1)[1]
    assert "GH_TOKEN: ${{ github.token }}" in cov_step.split(
        "- name:", 1)[0]
    audit = open(os.path.join(
        ROOT, ".github/workflows/clean-audit.yml")).read()
    fixtures = audit.split("- name: fixtures", 1)[1].split(
        "- name:", 1)[0]
    assert "GH_TOKEN: ${{ github.token }}" in fixtures
    # real fetchers: API paths, auth header, 404 -> None (missing
    # run), ancestor status mapping, current-head resolution
    import urllib.error
    import urllib.request
    calls = []

    class FakeResp:
        def __init__(self, payload):
            self.payload = payload

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return _json.dumps(self.payload).encode()

    def fake_urlopen(req, timeout=None):
        calls.append((req.full_url, req.get_header("Authorization"),
                      timeout))
        if "/actions/runs/404" in req.full_url:
            raise urllib.error.HTTPError(
                req.full_url, 404, "not found", None, None)
        if "/compare/" in req.full_url:
            return FakeResp({"status": "ahead"})
        return FakeResp({"path": "p", "conclusion": "success",
                         "status": "completed", "head_sha": "abc"})

    saved_urlopen = urllib.request.urlopen
    urllib.request.urlopen = fake_urlopen
    try:
        fetch_run, fetch_ancestor = gate.github_fetchers("tok123")
        assert fetch_run(42)["head_sha"] == "abc"
        assert fetch_run(404) is None
        assert fetch_ancestor("abc1234", "def5678") is True
        assert calls[0][0].endswith(
            "/repos/moos-labs/Sherbo-Gsi-attempt/actions/runs/42")
        assert calls[0][1] == "Bearer tok123"
        assert "/compare/abc1234...def5678" in calls[2][0]
        # non-404 API error propagates (main maps it to unverified)
        def boom(req, timeout=None):
            raise urllib.error.HTTPError(
                req.full_url, 500, "boom", None, None)
        urllib.request.urlopen = boom
        try:
            fetch_run(42)
            raise AssertionError("500 swallowed")
        except RuntimeError as e:
            assert "api /actions/runs/42 HTTP 500" in str(e), e
        # transient 403 retries bounded, then succeeds
        calls = {"n": 0}
        def flaky(req, timeout=None):
            calls["n"] += 1
            if calls["n"] < 3:
                raise urllib.error.HTTPError(
                    req.full_url, 403, "rate", None, None)
            return io.BytesIO(b'{"id": 42}')
        urllib.request.urlopen = flaky
        saved_sleep = gate.time.sleep
        gate.time.sleep = lambda s: None
        try:
            assert fetch_run(42) == {"id": 42}
            assert calls["n"] == 3, calls
        finally:
            gate.time.sleep = saved_sleep
        # api-error in main rejects unverified, never passes
        gate.run = lambda *a, **k: (["COVERAGE x 1/1"], [])
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = gate.main(
                    fetch_run=lambda rid: (_ for _ in ()).throw(
                        RuntimeError("api down")),
                    fetch_ancestor=lambda head, cur: True,
                    current_head="a" * 40)
            assert rc == 1, buf.getvalue()
            assert "runtime-evidence-unverified reason=api-error" in \
                buf.getvalue(), buf.getvalue()
        finally:
            gate.run = saved_run
    finally:
        urllib.request.urlopen = saved_urlopen
    saved_sha = os.environ.get("GITHUB_SHA")
    os.environ["GITHUB_SHA"] = "b" * 40
    try:
        assert gate._current_head() == "b" * 40
    finally:
        if saved_sha is None:
            del os.environ["GITHUB_SHA"]
        else:
            os.environ["GITHUB_SHA"] = saved_sha
    assert len(gate._current_head()) == 40  # git rev-parse fallback
    plan = " ".join(open(os.path.join(ROOT, "PLAN.md")).read().split())
    for needle in ("runtime-evidence-run-missing",
                   "runtime-evidence-head-not-ancestor",
                   "ancestor of the current HEAD",
                   "51790914503", "bda80145"):
        assert needle in plan, needle



# [utest->req~req-058~1]
def test_mutmut_287_merge_workflow_shell_exact():
    # #287 TPKG-MUT-03: the merge workflow shell itself executed
    # (stubbed git/gh/mutmut, real meta_reject + mutmut_merge.py),
    # not string-pinned: namespaced fetch, legacy fallback shards=16
    # only, meta missing-field/run-mismatch/unreadable never default,
    # cache missing/corrupt named, skipped_all and survivors honest
    # red, comment failure rc honoured. Meta schema is type-exact:
    # shard true/3.0 and non-string run/head/saved_at reject by name.
    merge = _merge_mod()
    good = {"code_hash": "abc", "run_id": "42", "head": "deadbeef",
            "saved_at": "2026-12-25T00:00:00Z", "shard": 3}
    for meta, want in (
            (dict(good, shard=True), "meta-field-type shard"),
            (dict(good, shard=3.0), "meta-field-type shard"),
            (dict(good, run_id=42), "meta-field-type run_id"),
            (dict(good, head=123), "meta-field-type head"),
            (dict(good, saved_at=123), "meta-field-type saved_at"),
            (dict(good, code_hash=123), "meta-field-type code_hash")):
        assert merge.meta_reject(meta, "abc", 3, "42") == want, meta
    wf = _wf("coverage-mutmut-merge.yml")
    block = wf.split("        run: |\n", 1)[1]
    script = "\n".join(l[10:] if l.startswith(" " * 10) else l
                       for l in block.splitlines())
    assert "REJECT merge-missing-shard" in script, script[:400]

    def run_merge(branches, shards=2, expected="42", gh_rc="0"):
        # branches: {branch: {"meta": dict|None, "rows": [...]|bytes|None}}
        with tempfile.TemporaryDirectory() as td:
            fix = os.path.join(td, "fix"); os.makedirs(fix)
            for branch, spec in branches.items():
                bd = os.path.join(fix, branch); os.makedirs(bd)
                if spec.get("meta") is not None:
                    open(os.path.join(
                        bd, "mutmut-checkpoint-meta.json"), "w").write(
                        json.dumps(spec["meta"]))
                rows = spec.get("rows")
                if isinstance(rows, bytes):
                    open(os.path.join(bd, ".mutmut-cache"), "wb").write(rows)
                elif rows is not None:
                    _cache(os.path.join(bd, ".mutmut-cache"), rows)
            stub = os.path.join(td, "bin"); os.makedirs(stub)
            def stubfile(name, body):
                path = os.path.join(stub, name)
                open(path, "w").write(body); os.chmod(path, 0o755)
            stubfile("git", "#!/bin/sh\n"
                     "if [ \"$1\" = fetch ]; then\n"
                     "  for a in \"$@\"; do branch=$a; done\n"
                     "  echo \"fetch $branch\" >> \"$FIX/git.log\"\n"
                     "  [ -d \"$FIX/$branch\" ] || exit 1\n"
                     "  echo \"$branch\" > \"$FIX/current\"; exit 0; fi\n"
                     "if [ \"$1\" = show ]; then\n"
                     "  f=${2#FETCH_HEAD:}\n"
                     "  cat \"$FIX/$(cat $FIX/current)/$f\"; exit $?; fi\n"
                     "exit 99\n")
            stubfile("gh", "#!/bin/sh\n"
                     "echo \"gh $@\" >> \"$FIX/gh.log\"\n"
                     "for a in \"$@\"; do case $a in *.md) "
                     "cat \"$a\" >> \"$FIX/gh.log\";; esac; done\n"
                     "exit ${GH_RC:-0}\n")
            stubfile("mutmut", "#!/bin/sh\necho 'survivors: none'\n")
            stubfile("python3", "#!/bin/sh\n"
                     "[ \"$1\" = -m ] && [ \"$2\" = pip ] && exit 0\n"
                     f"exec {sys.executable} \"$@\"\n")
            work = os.path.join(td, "work"); os.makedirs(work)
            open(os.path.join(work, "mutmut_merge.py"), "w").write(
                open(os.path.join(ROOT, "mutmut_merge.py")).read())
            env = dict(os.environ, PATH=stub + ":" + os.environ["PATH"],
                       FIX=fix, GH_RC=gh_rc, ISSUE="287",
                       SHARDS=str(shards), CODE_HASH_INPUT="abc",
                       EXPECTED_RUN_ID=expected, GITHUB_RUN_ID="999",
                       GITHUB_SHA="deadbeef", GH_TOKEN="x")
            # #351: the nested merge must run the original
            # mutmut_merge.py, never the mutant under test
            env = merge.clean_merge_env(env)
            p = subprocess.run(["bash", "-c", script], cwd=work, env=env,
                               capture_output=True, text=True, timeout=120)
            logs = ""
            for name in ("git.log", "gh.log"):
                path = os.path.join(fix, name)
                if os.path.exists(path):
                    logs += open(path).read()
            return p.returncode, p.stdout + p.stderr, logs

    def meta(shard, **kw):
        m = {"code_hash": "abc", "run_id": "42", "head": "deadbeef",
             "saved_at": "2026-12-25T00:00:00Z", "shard": shard}
        m.update(kw); return m

    killed = {f"mutmut-checkpoint-2-{i}": {
        "meta": meta(i),
        "rows": [(1, "ok_killed" if i == 0 else "skipped", 10),
                 (2, "skipped" if i == 0 else "ok_killed", 11)]}
        for i in range(2)}
    rc, out, logs = run_merge(killed)
    assert rc == 0, (rc, out, logs)
    assert '"complete": true' in logs and "survivors part 1/1" in logs, logs
    # survivors: merge exit 0, workflow bad>0 honest red
    survived = {b: dict(s, rows=[(1, "bad_survived", 10),
                                  (2, "skipped", 11)])
                if b.endswith("-0") else s
                for b, s in killed.items()}
    rc, out, logs = run_merge(survived)
    assert rc == 1 and "honest red" in out, (rc, out)
    # skipped in every shard never green
    skipped = {b: dict(s, rows=[(1, "skipped", 10), (2, "skipped", 11)])
               for b, s in killed.items()}
    rc, out, logs = run_merge(skipped)
    assert rc == 1 and "REJECT merge-skipped-all" in out, (rc, out)
    # comment failure rc honoured on an otherwise green merge
    rc, out, logs = run_merge(killed, gh_rc="7")
    assert rc == 7, (rc, out, logs)
    # meta guards executed: missing shard field never defaults to i,
    # run mismatch vs expected, absent meta unreadable
    for mutate, want in (
            (lambda m: {k: v for k, v in m.items() if k != "shard"},
             "0(meta:meta-missing-field shard)"),
            (lambda m: dict(m, run_id="99"),
             "0(meta:meta-run-mismatch)"),
            (lambda m: dict(m, shard=True),
             "0(meta:meta-field-type shard)"),
            (lambda m: dict(m, run_id=42),
             "0(meta:meta-field-type run_id)"),
            (lambda m: None, "0(meta:meta-unreadable)")):
        bad = dict(killed)
        bad["mutmut-checkpoint-2-0"] = dict(
            killed["mutmut-checkpoint-2-0"],
            meta=mutate(meta(0)))
        rc, out, logs = run_merge(bad)
        assert rc == 1 and f"REJECT merge-missing-shard: {want}" in out, \
            (want, rc, out)
        assert "REJECT merge-missing-shard" in logs, logs
    # cache guards executed: absent/empty named cache, garbage corrupt
    for rows, want in ((None, "0(cache)"), (b"", "0(cache)"),
                       (b"not sqlite at all", "0(corrupt)")):
        bad = dict(killed)
        bad["mutmut-checkpoint-2-0"] = dict(
            killed["mutmut-checkpoint-2-0"], rows=rows)
        rc, out, logs = run_merge(bad)
        assert rc == 1 and want in out, (want, rc, out)
    # missing branch named; legacy readable only at shards=16
    rc, out, logs = run_merge(
        {"mutmut-checkpoint-0": killed["mutmut-checkpoint-2-0"],
         "mutmut-checkpoint-1": killed["mutmut-checkpoint-2-1"]})
    assert rc == 1 and "REJECT merge-missing-shard: 0 1" in out, (rc, out)
    legacy = {f"mutmut-checkpoint-{i}": {
        "meta": meta(i), "rows": [(1, "ok_killed", 10)]}
        for i in range(16)}
    rc, out, logs = run_merge(legacy, shards=16)
    assert rc == 0 and "legacy branch mutmut-checkpoint-0" in out, \
        (rc, out, logs)
    # namespaced preferred over a stale legacy branch at shards=16
    both = dict(legacy)
    both["mutmut-checkpoint-16-0"] = {
        "meta": meta(0), "rows": [(1, "ok_killed", 10)]}
    both["mutmut-checkpoint-0"] = {
        "meta": meta(0, run_id="99"), "rows": [(1, "ok_killed", 10)]}
    rc, out, logs = run_merge(both, shards=16)
    assert rc == 0, (rc, out, logs)


# [utest->req~req-058~1]
def test_mutmut351_merge_env_isolation():
    # #351: run_merge must not leak MUTANT_UNDER_TEST into the
    # nested merge shell; with it leaked, the nested
    # mutmut_merge.py executes the mutant under test, the exact
    # assertions fail for every mutant, and a fresh proof rejects
    # mutmut-parallel-empty-shard on every shard (run
    # 51847677063, full group-1 job log read).
    merge = _merge_mod()
    env = {"MUTANT_UNDER_TEST": "mutmut_merge.x", "PATH": "/bin",
           "ISSUE": "351"}
    cleaned = merge.clean_merge_env(env)
    assert cleaned == {"PATH": "/bin", "ISSUE": "351"}, cleaned
    assert env == {"MUTANT_UNDER_TEST": "mutmut_merge.x",
                   "PATH": "/bin", "ISSUE": "351"}, env
    assert merge.clean_merge_env({}) == {}
    src = open(os.path.join(ROOT, "tools/test_tools.py")).read()
    body = src.split("def test_mutmut_287_merge_workflow_shell_exact",
                     1)[1].split("\ndef test_mutmut351", 1)[0]
    assert "env = merge.clean_merge_env(env)" in body, \
        "merge-env-leak:MUTANT_UNDER_TEST"


# [utest->req~req-058~1]
def test_mutmut_207_merge_tmp_isolation():
    # #207: 8 parallel mutmut processes on one runner each execute
    # this merge shell (baseline + every mutant); fixed shared
    # /tmp paths race across processes (run 51847677063, 32/32
    # shards exit=1; 8 concurrent exact-test executions red 8/8
    # locally). The shell must work in a per-process mktemp dir
    # and name no fixed /tmp path.
    wf = _wf("coverage-mutmut-merge.yml")
    assert 'merge_tmp=$(mktemp -d)' in wf, "merge-tmp-not-isolated"
    assert 'trap \'rm -rf "$merge_tmp"\' EXIT' in wf, \
        "merge-tmp-not-cleaned"
    fixed = [l.strip() for l in wf.splitlines() if "/tmp/" in l]
    assert fixed == [], f"merge-fixed-tmp-paths:{fixed}"


# [utest->req~req-058~1]
def test_mutmut_207_coverage_env_isolation():
    # #207: the nested merge shell runs a temp copy of
    # mutmut_merge.py; inheriting the coverage process-start env
    # measures that temp copy into .coverage, the temp dir is
    # deleted, and mutmut --use-coverage then rejects every shard
    # (Filepaths in .coverage not recognized, run 51855107476;
    # local baseline .coverage held 14 missing
    # /tmp/tmp*/work/mutmut_merge.py paths). clean_merge_env must
    # strip every COVERAGE_* key beside MUTANT_UNDER_TEST.
    merge = _merge_mod()
    env = {"MUTANT_UNDER_TEST": "mutmut_merge.x",
           "COVERAGE_PROCESS_START": "/x/.coveragerc",
           "COVERAGE_FILE": "/x/.coverage", "COVERAGE": "keep",
           "COV_CORE_SOURCE": "mutmut_merge",
           "COV_CORE_DATAFILE": "/x/.coverage",
           "PATH": "/bin", "ISSUE": "207"}
    cleaned = merge.clean_merge_env(env)
    assert cleaned == {"COVERAGE": "keep", "PATH": "/bin",
                       "ISSUE": "207"}, \
        f"merge-env-leak:COVERAGE {cleaned}"
    assert "COVERAGE_FILE" in env, env
# [utest->req~req-058~1]
def test_mutmut_baseline_live_ship_and_coverage_prune():
    # Run 51855107476: (1) 8 sequential per-shard baselines ran
    # before any Grafana ship / live-comment PATCH, a designed
    # 15-19m blind window; (2) every group then died in mutmut
    # check_coverage_data_filepaths: baseline tests copy
    # mutmut_merge.py into temp dirs, --cov=mutmut_merge measures
    # those copies, the temp dirs are deleted, and mutmut rejects
    # any .coverage filepath that no longer exists. g1/g2 only
    # looked special: g0 failed identically minutes later, g3 was
    # still in baselines. Fix: ship/PATCH immediately and every
    # 60s during baselines (baseline output teed into the shipped
    # per-shard out), and prune non-existent filepaths from each
    # shard .coverage after its baseline, before mutmut launch.
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "mutmut_config_prune", os.path.join(ROOT, "mutmut_config.py"))
    cfg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cfg)
    from coverage import CoverageData
    with tempfile.TemporaryDirectory() as td:
        live = os.path.join(td, "live.py")
        open(live, "w").write("x = 1\n")
        stale = os.path.join(td, "gone", "work", "mutmut_merge.py")
        data = CoverageData(basename=os.path.join(td, ".coverage"))
        data.set_context("clean/test_log_agent.py::test_x|run")
        data.add_lines({live: [1], stale: [1, 2]})
        data.write()
        # made-to-fail control: mutmut 2.5.1
        # check_coverage_data_filepaths exact semantics raise the
        # exact terminal error on this .coverage before the fix;
        # CI never caught it because CI installs coverage only
        # (no mutmut --use-coverage consumer) and the baseline
        # pytest only warns couldnt-parse on the deleted temp
        # copies, so the first existence check was mutmut itself,
        # after all 8 baselines. This test is the gate.
        def mutmut_filepath_check(path):
            d = CoverageData(basename=path); d.read()
            for filepath in d.measured_files():
                if not os.path.exists(filepath):
                    raise ValueError(
                        "Filepaths in .coverage not recognized, "
                        "try recreating the .coverage file manually.")
        try:
            mutmut_filepath_check(os.path.join(td, ".coverage"))
            raise AssertionError("stale coverage path accepted")
        except ValueError as e:
            assert str(e) == (
                "Filepaths in .coverage not recognized, try "
                "recreating the .coverage file manually."), e
        assert cfg.prune_stale_coverage_paths(
            os.path.join(td, ".coverage")) == [stale]
        back = CoverageData(basename=os.path.join(td, ".coverage"))
        back.read()
        assert back.measured_files() == {live}, back.measured_files()
        assert back.lines(live) == [1]
        assert back.contexts_by_lineno(live) == {
            1: ["clean/test_log_agent.py::test_x|run"]}
        mutmut_filepath_check(os.path.join(td, ".coverage"))
        # idempotent: nothing stale, nothing pruned, data intact
        assert cfg.prune_stale_coverage_paths(
            os.path.join(td, ".coverage")) == []
        back = CoverageData(basename=os.path.join(td, ".coverage"))
        back.read()
        assert back.measured_files() == {live}
    wf = _wf("mutmut-parallel.yml")
    # #361: independent shipper starts before the baseline loop
    # and owns ship/PATCH cadence through baselines + mutants;
    # baseline output lands in the shipped out file
    assert "shipper_loop()" in wf, "baseline-live-ship-missing"
    loop = wf.index("for shard in $SHARDS; do\n            echo \"shard $shard baseline starting")
    assert wf.index("shipper_start") < loop, "baseline-first-ship-late"
    baseline = wf[loop:wf.index("cp tools/mutmut_runner.py")]
    assert "tee baseline.out >> out" in baseline, "baseline-out-not-shipped"
    assert "shipper.reject" in baseline, "baseline-ship-not-repeated"
    assert "prune_stale_coverage_paths" in baseline, \
        "coverage-prune-missing"
    assert "REJECT mutmut-coverage-prune" in baseline
    # prune happens after baseline rc check, before mutmut launch
    assert baseline.index("mutmut-parallel-baseline") < \
        baseline.index("prune_stale_coverage_paths")
    # exact cadence + teardown: shipper fixed 60s cadence
    # (SHIP_INTERVAL_S default), baseline in its own session so
    # a shipper reject kills the whole baseline process group
    assert "SHIP_INTERVAL_S=${SHIP_INTERVAL_S:-60}" in wf
    assert "sleep 5" in baseline
    assert 'setsid bash -c \'cd "$SHARD_DIR"' in baseline
    assert "kill -TERM -$bpid" in baseline
    # #393: exactly one ship_patch in baseline block, only in
    # the failure branch final cycle before shipper_stop
    assert baseline.count("ship_patch") == 1, baseline
    assert "for attempt in 1 2 3; do ship_patch && break" in baseline
    ci = _wf("ci.yml")
    assert ci.index('pip install --quiet "coverage==7.6.4"') < \
        ci.index("python3 tools/test_tools.py"), \
        "coverage-control-not-in-ci-fixtures"
    gov_wf = _wf("governance.yml")
    assert gov_wf.index('pip install --quiet "coverage==7.6.4"') < \
        gov_wf.index("tdd-chronology /tmp/tdd-chronology.json"), \
        "coverage-control-not-in-chronology"


# [utest->req~req-058~1]
def test_mutmut_359_progress_shard_isolation():
    # #354: progress_body runs inside the per-shard baseline loop
    # (ship/PATCH every 60s); its own loop over $SHARDS must not
    # clobber the caller's $shard, or the baseline exit check
    # reads the last shard's baseline.rc/out and rejects the
    # first baseline (run 51861157148: shard 0 baseline, then
    # REJECT mutmut-parallel-baseline shard=7, all 4 groups).
    # Same global-variable fragility in checkpoint_shard
    # (shard=$1) and checkpoint_all (for shard in $SHARDS): no
    # caller depends on $shard across them today, but any future
    # in-loop call would silently corrupt the caller's shard.
    # #359 strength: string presence alone false-greens (an added
    # shard=7 passes it), and the first executable version only
    # reached checkpoint_shard's empty-cache early return, so a
    # clobber on the probe/backup/push path still passed. This
    # version (a) rejects any shard assignment in the extracted
    # functions, executed or not, (b) runs progress_body inside
    # a caller for-shard loop, (c) runs checkpoint_shard down
    # the real-cache path (probe, backup, meta, stubbed git
    # push) and checkpoint_all over one cached + one empty
    # shard, and (d) asserts helper variables stay local, so
    # no caller variable of any of these names is clobbered.
    # util_rc stays global by design: the final reject reads it.
    import re as _re
    wf = _wf("mutmut-parallel.yml")
    body = wf[wf.index("progress_body() {"):wf.index("checkpoint_shard() {")]
    assert "for shard in" not in body, \
        "progress-body-clobbers-shard"
    assert "for progress_shard in $SHARDS" in body, body
    assert "/tmp/s$progress_shard/out" in body, body
    ckpt = wf[wf.index("checkpoint_shard() {"):
              wf.index("# per-shard coverage:")]
    assert "ckpt_shard=$1" in ckpt, "checkpoint-body-clobbers-shard"
    fns = body + ckpt
    assert not _re.search(
        r"(?m)(?:^\s*|[;{]\s*|&&\s*|\|\|\s*"
        r"|\bthen\s+|\bdo\s+|\belse\s+)"
        r"(?:local\s+|declare\s+|export\s+|readonly\s+)?"
        r"shard(?:\+)?="
        r"|for\s+shard\s+in|\(\(\s*shard\s*(?:\+\+|--|[-+*/]=)"
        r"|\bread\b[^|;]*\bshard\b", fns), \
        "shard-assignment-in-helper"
    fns = "\n".join(l[10:] if l.startswith(" " * 10) else l
                    for l in fns.splitlines())
    with tempfile.TemporaryDirectory() as td:
        for s in ("0", "1"):
            os.makedirs(os.path.join(td, "s" + s))
            open(os.path.join(td, "s" + s, "out"), "w").write("x\n")
        # shard 1 carries a real cache so checkpoint_shard takes
        # the probe/backup/meta/push path, not the early return;
        # shard 0 stays empty for checkpoint_all's skip branch
        _cache(os.path.join(td, "s1", ".mutmut-cache"),
               [(1, "killed", 1)])
        open(os.path.join(td, "util.py"), "w").write(
            "print('util: cpu0=1% ram=1%')\n")
        # #361 checkpoint push runs under `timeout`, which cannot
        # see a bash git() stub: stub git on PATH instead
        os.makedirs(os.path.join(td, "bin"))
        stub = os.path.join(td, "bin", "git")
        open(stub, "w").write('#!/bin/sh\necho "git-stub:$*"\n')
        os.chmod(stub, 0o755)
        script = (
            "GROUP=0; SHARDS='0 1'; TOTAL_SHARDS=32; RESUME=false; "
            "GITHUB_RUN_ID=1; GITHUB_SHA=s; CODE_HASH=h; "
            "GH_TOKEN=t; GITHUB_REPOSITORY=o/r; "
            + f"MUTMUT_CKPT_TMP={td}; "
            "PATH=" + td + "/bin:$PATH; "
            + fns.replace("/tmp/", td + "/")
            + "\nprogress_shard=keep-p; ckpt_shard=keep-c; "
              "ckpt_all_shard=keep-a; checkpoint_fails=keep-f; "
              "probe_rc=keep-r"
            + "; for shard in 0 1; do progress_body; "
              "echo progress:$shard:$?; done"
            + "; shard=99; checkpoint_shard 1; "
              "echo checkpoint_shard:$shard:$?"
            + "; shard=99; checkpoint_all; "
              "echo checkpoint_all:$shard:$?"
            + "; echo helpers:$progress_shard:$ckpt_shard:"
              "$ckpt_all_shard:$checkpoint_fails:$probe_rc")
        p = _bash(script)
        lines = (p.stdout + p.stderr).splitlines()
        assert p.returncode == 0, (p.returncode, lines)
        markers = [l for l in lines if l.startswith(
            ("progress:", "checkpoint_shard:", "checkpoint_all:",
             "helpers:"))]
        assert markers == [
            "progress:0:0", "progress:1:0",
            "checkpoint_shard:99:0", "checkpoint_all:99:0",
            "helpers:keep-p:keep-c:keep-a:keep-f:keep-r"], markers
        # the deep path really ran: meta names shard 1, the push
        # was attempted through the git stub, and the backed-up
        # checkpoint cache carries the shard-1 row (removing the
        # sqlite backup must turn this red, not stay green on
        # metadata alone)
        meta = json.load(open(os.path.join(
            td, "ckpt", "mutmut-checkpoint-meta.json")))
        assert meta["shard"] == 1, meta
        assert any(l.startswith("git-stub:push")
                   for l in lines), lines
        backed = os.path.join(td, "ckpt", ".mutmut-cache")
        assert os.path.isfile(backed), backed
        con = sqlite3.connect("file:%s?mode=ro" % backed, uri=True)
        rows = con.execute(
            "SELECT id, status, line FROM Mutant").fetchall()
        con.close()
        assert rows == [(1, "killed", 1)], rows
    # fold: Known gaps line for #359 removed in the same motion
    # as the pinned lists (fix PR #371 merged to main 6ea48c99,
    # records substantiated, no smoke gate in acceptance); base
    # PLAN still lists it, so this is the base-red fold gate
    import re
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert not re.search(r"(?m)^-\s+#359(?:\s|$)", gaps), \
        "test_mutmut_359_progress_shard_isolation" \
        " Known gaps still lists #359"

# [utest->req~req-058~1,req~req-062~1]
def test_watchdog_github_403_never_poisons_cache_or_fakes_silence():
    # #373 made-to-fail: unauthenticated jobs polling (60/h quota at
    # 30s cadence = 120/h) guarantees a 403; the old curl -o wrote the
    # 403 body over the last good jobs payload (poisoned cache), and
    # stale in_progress jobs left behind fake surface silence.
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "mutmut_silence_watchdog",
        os.path.join(ROOT, "tools", "mutmut_silence_watchdog.py"))
    wd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wd)
    stale = {"jobs": [{"name": "mutmut (1, x)", "status": "in_progress",
                       "started_at": "2026-12-26T00:00:00Z",
                       "run_attempt": 1}]}
    fresh = {"jobs": [{"name": "mutmut (1, x)", "status": "completed",
                       "started_at": "2026-12-26T00:00:00Z",
                       "run_attempt": 1}]}
    with tempfile.TemporaryDirectory() as td:
        cache = os.path.join(td, "jobs.body")
        with open(cache, "w") as f:
            json.dump(stale, f)
        before = open(cache, "rb").read()
        for status in (403, 429, 500):
            def fetch(run_id, status=status):
                return status, {"message": "API rate limit exceeded"}
            try:
                wd.github_jobs("51863358813", fetch=fetch,
                               cache_path=cache)
            except RuntimeError as e:
                assert f"http={status}" in str(e), e
            else:
                raise AssertionError(
                    f"status {status} must raise, not serve stale jobs")
            assert open(cache, "rb").read() == before, status
        # blind verdict is QUERY_FAILED, never silence from stale jobs
        out, code = wd.check_or_query_failed(
            "51863358813", 120, 1_800_000_000.0,
            fetch=lambda run_id: (403, {"message": "rate limit"}),
            cache_path=cache)
        assert out["verdict"] == "QUERY_FAILED", out
        assert code == 3, code
        assert open(cache, "rb").read() == before
        # 200 + valid jobs replaces cache and returns fresh jobs
        jobs = wd.github_jobs("51863358813",
                              fetch=lambda run_id: (200, fresh),
                              cache_path=cache)
        assert jobs == fresh["jobs"]
        assert json.load(open(cache)) == fresh
        # 200 without valid jobs must not poison cache either:
        # every malformed shape (cubic/sourcery review, PR #376)
        before = open(cache, "rb").read()
        for bad in ({"message": "x"}, {"jobs": "x"}, {"jobs": [{}]},
                    {"jobs": [{"name": 1, "status": "completed"}]},
                    {"jobs": [{"name": "mutmut (1, x)", "status": ""}]},
                    {"jobs": [{"name": "mutmut (1, x)",
                               "status": "in_progress"}]},
                    {"jobs": [{"name": "mutmut (1, x)",
                               "status": "in_progress",
                               "started_at": "not-a-time"}]},
                    ["not", "a", "dict"]):
            try:
                wd.github_jobs("51863358813",
                               fetch=lambda run_id, bad=bad: (200, bad),
                               cache_path=cache)
            except RuntimeError:
                pass
            else:
                raise AssertionError(f"malformed 200 must raise: {bad!r}")
            assert open(cache, "rb").read() == before, bad
        assert wd.valid_jobs(fresh) and not wd.valid_jobs(None)
        # atomic replacement: cache swaps via os.replace(tmp, cache),
        # never a direct write; a failed replace leaves cache intact
        replaces = []
        orig_replace = wd.os.replace
        wd.os.replace = lambda a, b: (replaces.append((a, b)),
                                      orig_replace(a, b))[1]
        try:
            wd.github_jobs("51863358813",
                           fetch=lambda run_id: (200, fresh),
                           cache_path=cache)
        finally:
            wd.os.replace = orig_replace
        assert replaces == [(cache + f".tmp{os.getpid()}", cache)], replaces
        before = open(cache, "rb").read()
        wd.os.replace = lambda a, b: (_ for _ in ()).throw(
            OSError("replace boom"))
        try:
            wd.github_jobs("51863358813",
                           fetch=lambda run_id: (200, stale),
                           cache_path=cache)
        except OSError:
            pass
        else:
            raise AssertionError("failed replace must raise")
        finally:
            wd.os.replace = orig_replace
        assert open(cache, "rb").read() == before
        # fetch=None falls back to the authenticated route (wiring)
        orig_auth = wd.authenticated_jobs_fetch
        wd.authenticated_jobs_fetch = lambda run_id: (200, fresh)
        try:
            assert wd.github_jobs("51863358813", fetch=None,
                                  cache_path=cache) == fresh["jobs"]
        finally:
            wd.authenticated_jobs_fetch = orig_auth
    # authenticated route only, bound to the default wiring (not a
    # substring that the helper-path constant satisfies by itself):
    # github_jobs defaults to authenticated_jobs_fetch, which shells
    # the custom.github helper; no unauthenticated GitHub API URL
    assert wd.github_jobs.__defaults__[0] is wd.authenticated_jobs_fetch
    src = open(os.path.join(ROOT, "tools",
                            "mutmut_silence_watchdog.py")).read()
    assert "api.github.com" not in src
    calls = []
    class _Out:
        def __init__(self, rc, out, err=""):
            self.returncode, self.stdout, self.stderr = rc, out, err
    orig_run = wd.subprocess.run
    try:
        wd.subprocess.run = lambda argv, **kw: (
            calls.append(argv) or _Out(0, json.dumps(fresh)))
        assert wd.authenticated_jobs_fetch("42") == (200, fresh)
        assert calls[0][1:] == [wd.GITHUB_API_HELPER, "get",
                                "/repos/moos-labs/Sherbo-Gsi-attempt"
                                "/actions/runs/42/jobs?per_page=100"], calls
        wd.subprocess.run = lambda argv, **kw: _Out(
            1, "", "HTTP 403 rate limited")
        status, _ = wd.authenticated_jobs_fetch("42")
        assert status == 403, status
        wd.subprocess.run = lambda argv, **kw: _Out(1, "", "boom")
        assert wd.authenticated_jobs_fetch("42")[0] == 0
        # curl_json: success parses, failure/empty raises by name
        wd.subprocess.run = lambda argv, **kw: _Out(0, '{"a": 1}')
        assert wd.curl_json(["-G", "x"]) == {"a": 1}
        for out in (_Out(7, "", "nope"), _Out(0, "  ")):
            wd.subprocess.run = lambda argv, out=out, **kw: out
            try:
                wd.curl_json(["-G", "x"])
            except RuntimeError:
                pass
            else:
                raise AssertionError("curl_json failure must raise")
    finally:
        wd.subprocess.run = orig_run
    # Loki selector pinned to the surface stream only (cubic P1):
    # a still-shipping deep stream must never freshen a stalled
    # surface; exact selector + newest-stamp/empty/failure verdicts
    with tempfile.TemporaryDirectory() as td:
        key = os.path.join(td, "key")
        open(key, "w").write("tok\n")
        orig_key, orig_curl = wd.KEY_FILE, wd.curl_json
        seen = []
        try:
            wd.KEY_FILE = key
            wd.curl_json = lambda args: seen.append(args) or {
                "status": "success", "data": {"result": [
                    {"values": [["1800000000000000000", "a"]]},
                    {"values": [["1800000060000000000", "b"]]}]}}
            assert wd.newest_line_ts("42-1", "3", 1_800_000_120.0) == \
                1_800_000_060.0
            q = [a for a in seen[0] if a.startswith("query=")][0]
            assert q == ('query={job="mutmut-parallel",'
                         'attempt="mutmut-parallel",run="42-1",group="3",'
                         'shard="all",source="runner-3-surface"}'), q
            assert "Authorization: Bearer tok" in seen[0], seen[0]
            wd.curl_json = lambda args: {"status": "success",
                                         "data": {"result": []}}
            assert wd.newest_line_ts("42-1", "3", 1_800_000_120.0) is None
            wd.curl_json = lambda args: {"status": "error"}
            try:
                wd.newest_line_ts("42-1", "3", 1_800_000_120.0)
            except RuntimeError:
                pass
            else:
                raise AssertionError("loki error must raise")
        finally:
            wd.KEY_FILE, wd.curl_json = orig_key, orig_curl
        # run id from state file: digit line only, missing file None
        state = os.path.join(td, "state.md")
        open(state, "w").write("noise\nRun: 51863358813\n")
        assert wd.run_id_from_state(state) == "51863358813"
        open(state, "w").write("Run: not-a-run\n")
        assert wd.run_id_from_state(state) is None
        assert wd.run_id_from_state(os.path.join(td, "gone")) is None
    # check(): group verdicts exact (ok / silence / never / none)
    now = wd.parse_ts("2026-12-26T01:00:00Z")
    assert wd.iso(now) == "2026-12-26T01:00:00Z"
    def jobs_payload(status="in_progress"):
        return {"jobs": [
            {"name": "mutmut (2, x)", "status": status,
             "started_at": "2026-12-26T00:00:00Z", "run_attempt": 1},
            {"name": "other", "status": "in_progress",
             "started_at": "2026-12-26T00:00:00Z", "run_attempt": 1}]}
    orig_newest = wd.newest_line_ts
    try:
        wd.newest_line_ts = lambda label, group, n: n - 10
        out, code = wd.check("42", 120, now,
                             fetch=lambda r: (200, jobs_payload()))
        assert (out["verdict"], code) == ("OK", 0), out
        assert out["groups"][0]["age_secs"] == 10, out
        wd.newest_line_ts = lambda label, group, n: n - 121
        out, code = wd.check("42", 120, now,
                             fetch=lambda r: (200, jobs_payload()))
        assert (out["verdict"], code) == ("MUTMUT_SURFACE_SILENCE", 2), out
        wd.newest_line_ts = lambda label, group, n: None
        out, code = wd.check("42", 120, now,
                             fetch=lambda r: (200, jobs_payload()))
        assert (out["verdict"], code) == ("MUTMUT_SURFACE_NEVER", 2), out
        out, code = wd.check("42", 120, now,
                             fetch=lambda r: (200, jobs_payload("completed")))
        assert (out["verdict"], code) == ("NOT_IN_PROGRESS", 0), out
    finally:
        wd.newest_line_ts = orig_newest
    assert wd.self_test() == 0
    # main(): self-test, no-run, and dispatched-run paths
    import contextlib
    import io
    orig_argv, orig_check = sys.argv, wd.check_or_query_failed
    try:
        sys.argv = ["watchdog", "--self-test"]
        with contextlib.redirect_stdout(io.StringIO()):
            assert wd.main() == 0
        sys.argv = ["watchdog", "--state", "/nonexistent/state.md"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert wd.main() == 0
        assert json.loads(buf.getvalue())["verdict"] == "NOT_IN_PROGRESS"
        wd.check_or_query_failed = lambda run, th, n: (
            {"verdict": "OK", "run": run}, 0)
        sys.argv = ["watchdog", "--run", "42"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert wd.main() == 0
        assert json.loads(buf.getvalue()) == {"verdict": "OK", "run": "42"}
    finally:
        sys.argv, wd.check_or_query_failed = orig_argv, orig_check
    # fold: Known gaps line for #373 removed in the same motion
    # as the pinned lists (PR #376 merged to main 359676c); base
    # PLAN still lists it, so this is the base-red fold gate
    import re
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    req057 = plan.split("### REQ-057", 1)[1].split("\n### ", 1)[0]
    assert "External silence watchdog jobs fetch (#373):" in req057, \
        "test_watchdog_github_403_never_poisons_cache_or_fakes_silence" \
        " terminal record missing from REQ-057"
    assert not re.search(r"(?m)^-\s+#373(?:\s|$)", gaps), \
        "test_watchdog_github_403_never_poisons_cache_or_fakes_silence" \
        " Known gaps still lists #373"
# [utest->req~req-058~1,req~req-062~1]
def test_watchdog_cache_tmp_unique_per_process():
    # #388 made-to-fail: parallel shard processes on one runner
    # share the default jobs cache path; a fixed tmp path races
    # (smoke 51900542526 shard 1 baseline FileNotFoundError on
    # os.replace). Tmp must be unique per process.
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "mutmut_silence_watchdog",
        os.path.join(ROOT, "tools", "mutmut_silence_watchdog.py"))
    wd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wd)
    fresh = {"jobs": [{"name": "mutmut (1, x)", "status": "completed",
                       "started_at": "2026-12-26T00:00:00Z",
                       "run_attempt": 1}]}
    with tempfile.TemporaryDirectory() as td:
        cache = os.path.join(td, "jobs.body")
        replaces = []
        orig_replace = wd.os.replace
        wd.os.replace = lambda a, b: (replaces.append((a, b)),
                                      orig_replace(a, b))[1]
        try:
            wd.github_jobs("42", fetch=lambda run_id: (200, fresh),
                           cache_path=cache)
        finally:
            wd.os.replace = orig_replace
        assert len(replaces) == 1, replaces
        tmp, dst = replaces[0]
        assert dst == cache, replaces
        assert tmp != cache + ".tmp", \
            "test_watchdog_cache_tmp_unique_per_process fixed tmp " \
            "path shared across parallel shard processes"
        assert str(os.getpid()) in tmp, tmp
        assert json.load(open(cache)) == fresh

# [utest->req~req-058~1,req~req-062~1]
def test_mutmut_checkpoint_blocks_ship_cadence():
    # #361 made-to-fail, executable: an injected slow checkpoint
    # (8x the ship cadence) must not block the independent shipper
    # process: Grafana ship + live-comment PATCH keep landing on
    # cadence, heartbeat advances with zero mutant lines, a failed
    # ship is queued and retried, the checkpoint rc is honoured,
    # a hung git push is bounded by timeout and queued, and a
    # surface gap over the bound rejects by name. Cadence/timeouts
    # are env-scaled (SHIP_INTERVAL_S=1) so the fixture runs in
    # seconds; production defaults are 60s cadence / 300s gap.
    # On the synchronous loop this is red by name:
    # shipper-loop-missing / surface-gap-exceeds-bound.
    import time as _time
    wf = _wf("mutmut-parallel.yml")
    assert "shipper_loop()" in wf and "checkpoint_async()" in wf, \
        "shipper-loop-missing: ship/PATCH still synchronous with " \
        "checkpoint_all in one loop (#361)"
    body = wf[wf.index("progress_body() {"):wf.index("checkpoint_shard() {")]
    ckpt = wf[wf.index("checkpoint_shard() {"):
              wf.index("# per-shard coverage:")]
    fns = "\n".join(
        l[10:] if l.startswith(" " * 10) else l
        for l in (body + ckpt).splitlines())

    def fixture(td, ship_body):
        for s in ("0", "1"):
            os.makedirs(os.path.join(td, "s" + s))
            open(os.path.join(td, "s" + s, "out"), "w").close()
        os.makedirs(os.path.join(td, "tools"))
        os.makedirs(os.path.join(td, "bin"))
        open(os.path.join(td, "util.py"), "w").write(
            "print('util: cpu0=1% ram=1% (0.1/15.0GiB)')\n")
        open(os.path.join(td, "checkpoint.status"), "w").write(
            "checkpoint: group 0 fresh\n")
        open(os.path.join(td, "restore.status"), "w").write(
            "shard 0 fresh\nshard 1 fresh\n")
        open(os.path.join(td, "tools", "mutmut_grafana.py"),
             "w").write(ship_body)
        gh = os.path.join(td, "bin", "gh")
        open(gh, "w").write(
            "#!/bin/sh\n"
            "sleep ${PATCH_SLEEP_S:-0}\n"
            f"python3 -c \"import time;open('{td}/patch.ts','a')"
            ".write(str(time.time())+'\\n')\"\n")
        os.chmod(gh, 0o755)
        env = (
            "GROUP=0; SHARDS='0 1'; TOTAL_SHARDS=32; RESUME=false; "
            "GITHUB_RUN_ID=1; GITHUB_SHA=s; CODE_HASH=h; "
            "GH_TOKEN=x; ISSUE=207; GITHUB_REPOSITORY=o/r; cid=123; "
            "SHIP_INTERVAL_S=1; SHIP_TIMEOUT_S=5; "
            "PATCH_TIMEOUT_S=5; CKPT_PUSH_TIMEOUT_S=2; "
            f"MUTMUT_CKPT_TMP={td}; "
            f"export PATH={td}/bin:$PATH; cd {td}; ")
        return env + fns.replace("/tmp/", td + "/")

    ship_ok = (
        "import os,sys,time\n"
        "td=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))\n"
        "open(td+'/ship.attempts','a').write(str(time.time())+'\\n')\n"
        "if os.path.exists(td+'/ship.fail-once'):\n"
        "    os.unlink(td+'/ship.fail-once'); sys.exit(1)\n"
        "open(td+'/ship.ts','a').write(str(time.time())+'\\n')\n"
        "hb=[l for l in open(td+'/progress.md')\n"
        "    if l.startswith('heartbeat:')]\n"
        "open(td+'/ship.progress','a').write(''.join(hb))\n")
    with tempfile.TemporaryDirectory() as td:
        script = fixture(td, ship_ok)
        open(os.path.join(td, "ship.fail-once"), "w").close()
        script += (
            "\nSHARDS='0'"
            "\ncheckpoint_shard() { "
            f"python3 -c \"import time;open('{td}/ckpt.ts','a')"
            ".write(str(time.time())+'\\n')\"; sleep 8; "
            f"python3 -c \"import time;open('{td}/ckpt.ts','a')"
            ".write(str(time.time())+'\\n')\"; return 0; }"
            "\nshipper_start; echo shipper_pid=$shipper_pid"
            "\ncheckpoint_async; echo ckpt_async_rc=$?"
            "\nfor i in $(seq 1 60); do "
            f"[ -f {td}/checkpoint.rc ] && break; sleep 0.5; done"
            f"\necho checkpoint_rc=$(cat {td}/checkpoint.rc 2>/dev/null)"
            "\nshipper_stop; echo shipper_stopped")
        p = subprocess.run(["bash", "-c", script],
                           capture_output=True, text=True, timeout=60)
        out = p.stdout + p.stderr
        assert "shipper_stopped" in out, out
        assert "checkpoint_rc=0" in out, \
            ("checkpoint-rc-not-honoured", out)
        ck = [float(x) for x in
              open(os.path.join(td, "ckpt.ts")).read().split()]
        assert len(ck) == 2 and ck[1] - ck[0] >= 8, ck
        for name in ("ship.ts", "patch.ts"):
            ts = [float(x) for x in
                  open(os.path.join(td, name)).read().split()]
            during = [t for t in ts if ck[0] <= t <= ck[1]]
            assert len(during) >= 4, \
                ("surface-not-advancing-during-checkpoint",
                 name, ts, ck, out)
            gaps = [b - a for a, b in zip(ts, ts[1:])]
            assert gaps and max(gaps) <= 2.5, \
                ("surface-gap-exceeds-bound", name, gaps, out)
        attempts = open(os.path.join(
            td, "ship.attempts")).read().split()
        ships = open(os.path.join(td, "ship.ts")).read().split()
        assert len(attempts) == len(ships) + 1, \
            ("ship-retry-queue-not-retried", attempts, ships)
        queue = os.path.join(td, "shipper.queue")
        assert not os.path.exists(queue) or \
            not open(queue).read().strip(), \
            ("ship-retry-queue-not-drained", open(queue).read())
        hb = open(os.path.join(td, "ship.progress")).read()
        cycles = {l.split("cycle=")[1].split()[0]
                  for l in hb.splitlines() if "cycle=" in l}
        assert len(cycles) >= 4, ("heartbeat-not-advancing", hb)
        assert "surface_gap_max_s=" in hb, hb

    # bounded checkpoint push: hung git push times out by name,
    # shard is queued for retry, checkpoint_all rc honoured
    with tempfile.TemporaryDirectory() as td:
        script = fixture(td, ship_ok)
        git = os.path.join(td, "bin", "git")
        open(git, "w").write(
            "#!/bin/sh\ncase \"$*\" in *push*) sleep 10;; "
            "*) exec /usr/bin/git \"$@\";; esac\n")
        os.chmod(git, 0o755)
        con = sqlite3.connect(os.path.join(td, "s0", ".mutmut-cache"))
        con.execute("CREATE TABLE Mutant (id INTEGER, status TEXT)")
        con.execute("INSERT INTO Mutant VALUES (1, 'ok_killed')")
        con.commit(); con.close()
        script += (
            "\nSHARDS='0'; CKPT_PUSH_TIMEOUT_S=1"
            "\ncheckpoint_all; echo ckpt_all_rc=$?"
            f"\necho queue=$(cat {td}/checkpoint.queue 2>/dev/null)")
        t0 = _time.time()
        p = subprocess.run(["bash", "-c", script],
                           capture_output=True, text=True, timeout=60)
        elapsed = _time.time() - t0
        out = p.stdout + p.stderr
        assert elapsed < 6, ("checkpoint-push-unbounded", elapsed, out)
        assert "ckpt_all_rc=1" in out, out
        assert "queue=0" in out, \
            ("checkpoint-retry-queue-missing", out)

    # surface-gap gate: ship always failing past the bound
    # rejects by name instead of silent blindness
    with tempfile.TemporaryDirectory() as td:
        script = fixture(td, "import sys; sys.exit(1)\n")
        script += (
            "\nSURFACE_GAP_MAX_S=3; SHIP_FAIL_MAX=99; PATCH_FAIL_MAX=99"
            "\nshipper_start"
            "\nfor i in $(seq 1 40); do "
            f"[ -f {td}/shipper.reject ] && break; sleep 0.5; done"
            f"\ncat {td}/shipper.reject 2>/dev/null; shipper_stop")
        p = subprocess.run(["bash", "-c", script],
                           capture_output=True, text=True, timeout=60)
        out = p.stdout + p.stderr
        assert "REJECT mutmut-grafana-surface-gap" in out, \
            ("surface-gap-gate-missing", out)

    # cadence contract under checkpoint load + slow control:
    # ship and PATCH each sleep 1.5s at a 2s cadence while a
    # checkpoint sleeps 6s; concurrent ship/PATCH keeps gaps
    # within cadence+slack (sequential would gap ~3s+), and the
    # heartbeat verdict stays pass
    slow_ship = (
        "import os,time\n"
        "td=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))\n"
        "time.sleep(1.5)\n"
        "open(td+'/ship.ts','a').write(str(time.time())+'\\n')\n"
        "hb=[l for l in open(td+'/progress.md')\n"
        "    if l.startswith('heartbeat:')]\n"
        "open(td+'/ship.progress','a').write(''.join(hb))\n")
    with tempfile.TemporaryDirectory() as td:
        script = fixture(td, slow_ship)
        script += (
            "\nSHARDS='0'; SHIP_INTERVAL_S=2; PATCH_SLEEP_S=1.5"
            "\ncheckpoint_shard() { sleep 6; return 0; }"
            "\nshipper_start; checkpoint_async"
            "\nfor i in $(seq 1 40); do "
            f"[ -f {td}/checkpoint.rc ] && break; sleep 0.5; done"
            "\nshipper_stop; echo slow-control-done")
        p = subprocess.run(["bash", "-c", script],
                           capture_output=True, text=True, timeout=60)
        out = p.stdout + p.stderr
        assert "slow-control-done" in out, out
        for name in ("ship.ts", "patch.ts"):
            ts = [float(x) for x in
                  open(os.path.join(td, name)).read().split()]
            assert len(ts) >= 3, (name, ts, out)
            gaps = [b - a for a, b in zip(ts, ts[1:])]
            assert max(gaps) <= 3.0, \
                ("cadence-contract-slow-control", name, gaps, out)
        hb = open(os.path.join(td, "ship.progress")).read()
        assert "verdict=pass" in hb, ("heartbeat-verdict", hb)


# [utest->req~req-058~1,req~req-062~1]
def test_mutmut_named_silence_verdict_shipper_361():
    # #363 made-to-fail, executable: a blocked/silent shipper
    # yields the named mutmut-heartbeat-stale verdict by name
    # (clean-audit heartbeat-stale equivalent); healthy cadence
    # yields none. Reuses the #361 fixture extraction.
    wf = _wf("mutmut-parallel.yml")
    assert "mutmut-heartbeat-stale" in wf, \
        "named-silence-verdict-missing (#363)"
    body = wf[wf.index("progress_body() {"):
              wf.index("checkpoint_shard() {")]
    ckpt = wf[wf.index("checkpoint_shard() {"):
              wf.index("# per-shard coverage:")]
    fns = "\n".join(
        l[10:] if l.startswith(" " * 10) else l
        for l in (body + ckpt).splitlines())
    for ship_body, want in (
            ("import sys; sys.exit(1)\n", True),
            ("import os,time\n"
             "td=os.path.dirname(os.path.dirname("
             "os.path.abspath(__file__)))\n"
             "open(td+'/ship.ts','a').write('x\\n')\n", False)):
        with tempfile.TemporaryDirectory() as td:
            for shard in ("0", "1"):
                os.makedirs(os.path.join(td, "s" + shard))
                open(os.path.join(td, "s" + shard, "out"),
                     "w").close()
            os.makedirs(os.path.join(td, "tools"))
            os.makedirs(os.path.join(td, "bin"))
            open(os.path.join(td, "util.py"), "w").write(
                "print('util: cpu0=1% ram=1%')\n")
            open(os.path.join(td, "checkpoint.status"),
                 "w").write("checkpoint: fresh\n")
            open(os.path.join(td, "restore.status"),
                 "w").write("shard 0 fresh\n")
            open(os.path.join(td, "tools", "mutmut_grafana.py"),
                 "w").write(ship_body)
            gh = os.path.join(td, "bin", "gh")
            open(gh, "w").write("#!/bin/sh\nexit 0\n")
            os.chmod(gh, 0o755)
            script = (
                "GROUP=0; SHARDS='0 1'; TOTAL_SHARDS=32; "
                "RESUME=false; GITHUB_RUN_ID=1; GITHUB_SHA=s; "
                "CODE_HASH=h; GH_TOKEN=x; ISSUE=207; "
                "GITHUB_REPOSITORY=o/r; cid=123; "
                "SHIP_INTERVAL_S=1; SHIP_TIMEOUT_S=5; "
                "PATCH_TIMEOUT_S=5; SURFACE_GAP_MAX_S=99; "
                "SHIP_FAIL_MAX=99; PATCH_FAIL_MAX=99; "
                f"export PATH={td}/bin:$PATH; cd {td}; "
                + f"MUTMUT_CKPT_TMP={td}; "
                + fns.replace("/tmp/", td + "/")
                + "\nshipper_start; sleep 7; shipper_stop; "
                  "echo verdict-fixture-done")
            p = subprocess.run(["bash", "-c", script],
                               capture_output=True, text=True,
                               timeout=60)
            out = p.stdout + p.stderr
            assert "verdict-fixture-done" in out, out
            assert ("mutmut-heartbeat-stale" in out) == want, \
                ("named-silence-verdict", want, out)
# [utest->req~req-058~1]
def test_mutmut207c_merge_config_exact():
    # #207 run 51863358813 survivors, mutmut_merge.py (4899,
    # 4903, 4907, 4913, 4923, 4929, 5043) + mutmut_config.py
    # (4791, 4796, 4831, 4841): exact boundaries/defaults kill
    # the killable ones; equivalent-by-construction constructs
    # (split maxsplit [0], redundant n<=0, final cur/parts
    # condition) are removed, pinned absent so they cannot
    # regenerate an equivalent mutant.
    merge = _merge_mod()
    # 4899: default limit is 60000 exact, not 60001
    assert [len(p) for p in merge.paginate_survivors("y" * 120001)] == \
        [60000, 60000, 1]
    # 4903/4907: cur_bytes starts 0 and a line of exactly limit
    # bytes is one part, never hard-split or preceded by ""
    line = "a" * 999 + "\n"
    assert merge.paginate_survivors(line, 1000) == [line]
    assert merge.paginate_survivors("a\n", 2) == ["a\n"]
    # 4913: hard-split chunk fills exactly limit bytes
    assert merge.paginate_survivors("y" * 2000, 1000) == \
        ["y" * 1000, "y" * 1000]
    assert merge.paginate_survivors("y" * 2001, 1000) == \
        ["y" * 1000, "y" * 1000, "y"]
    # multibyte hard split stays byte-exact at the boundary
    assert merge.paginate_survivors("é" * 600, 1000) == \
        ["é" * 500, "é" * 100]
    # 4923: cur+line == limit stays in the same part
    text = "a" * 499 + "\n" + "b" * 499 + "\n"
    assert merge.paginate_survivors(text, 1000) == [text]
    assert merge.paginate_survivors(text + "c\n", 1000) == [text, "c\n"]
    # 4929: final part appended exact, empty text is [""]
    assert merge.paginate_survivors("", 1000) == [""]
    assert merge.paginate_survivors("a", 1000) == ["a"]
    # structural, not spelling: paginate_survivors ends with an
    # unconditional parts.append(cur) and no If anywhere tests
    # cur/parts truthiness (any equivalent final condition)
    import ast
    tree = ast.parse(open(os.path.join(
        ROOT, "mutmut_merge.py")).read())
    fn = next(n for n in tree.body
              if isinstance(n, ast.FunctionDef)
              and n.name == "paginate_survivors")
    assert isinstance(fn.body[-2], ast.Expr) and \
        ast.unparse(fn.body[-2]) == "parts.append(cur)", \
        "207c-merge-final-condition-equivalent"
    # no compound cur/parts condition anywhere, and no If at
    # function top level after the loop (the removed final
    # condition in any spelling); the in-loop `if cur:` flush
    # is a different, killable branch
    for node in ast.walk(fn):
        if isinstance(node, ast.If) and isinstance(
                node.test, ast.BoolOp):
            names = {n.id for n in ast.walk(node.test)
                     if isinstance(n, ast.Name)}
            assert not names & {"cur", "parts"}, \
                "207c-merge-final-condition-equivalent"
    loop_at = max(i for i, n in enumerate(fn.body)
                  if isinstance(n, ast.For))
    assert not any(isinstance(n, ast.If)
                   for n in fn.body[loop_at + 1:]), \
        "207c-merge-final-condition-equivalent"
    # 5043: ok_/bad_ prefix strip keeps the whole remainder,
    # underscores included, in other_statuses
    r, a = _merge([
        [(1, "ok_a_b", 10), (2, "bad_c_d_e", 11), (3, "ok_killed", 12)],
        [(1, "skipped", 10), (2, "skipped", 11), (3, "skipped", 12)],
    ])
    assert r.returncode == 1, r.stdout
    assert a["other_statuses"] == {"a_b": 1, "c_d_e": 1}, a
    assert a["killed"] == 1 and a["complete"] is False, a
    assert "REJECT merge-unknown-status" in r.stdout, r.stdout
    # mutmut_config.py exact
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "mutmut_config207c", os.path.join(ROOT, "mutmut_config.py"))
    mc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mc)
    src = open(os.path.join(ROOT, "mutmut_config.py")).read()
    assert 'split("|", 1)' not in src, "207c-config-split-maxsplit"
    assert "n <= 0" not in src, "207c-config-redundant-n-bound"
    # 4791: falsy contexts (None/0/"") are skipped by the guard
    # itself, never reaching the "::" test; valid one selected
    saved = os.environ.pop("MUTMUT_SHARD", None)
    try:
        ctx = type("C", (), {})()
        ctx.current_line_index = 4
        ctx.filename = "tools/x.py"
        ctx.skip = False
        ctx.config = type("Cfg", (), {
            "coverage_data": {os.path.abspath("tools/x.py"): {5: [
                None, 0, "", "no-context",
                "tools/test_tools.py::test_exact|run|extra"]}},
            "test_command": "run"})()
        mc.pre_mutation(ctx)
        assert ctx.config.test_command == \
            'run "tools/test_tools.py::test_exact"', \
            ctx.config.test_command
    finally:
        if saved is not None:
            os.environ["MUTMUT_SHARD"] = saved
    # 4831: shard bounds exact after redundant-clause removal
    assert mc.shard_owns(0, "0/1") is True
    assert mc.shard_owns(2, "2/3") is True
    assert mc.shard_owns(3, "2/3") is False
    for bad in ("0/0", "1/0", "0/-1", "-1/-1", "3/3", "-1/3"):
        try:
            mc.shard_owns(0, bad)
            raise AssertionError(f"accepted shard env {bad!r}")
        except ValueError as e:
            assert str(e) == ("REJECT mutmut-shard-invalid "
                              f"MUTMUT_SHARD={bad!r}"), e
    # 4841: default path is ".coverage" in the cwd exact
    from coverage import CoverageData
    with tempfile.TemporaryDirectory() as td:
        live = os.path.join(td, "live.py")
        open(live, "w").write("x = 1\n")
        stale = os.path.join(td, "gone207c.py")
        data = CoverageData(basename=os.path.join(td, ".coverage"))
        data.add_lines({live: [1], stale: [1]})
        data.write()
        cwd = os.getcwd()
        os.chdir(td)
        try:
            assert mc.prune_stale_coverage_paths() == [stale]
            assert mc.prune_stale_coverage_paths() == []
        finally:
            os.chdir(cwd)
        back = CoverageData(basename=os.path.join(td, ".coverage"))
        back.read()
        assert back.measured_files() == {live}, back.measured_files()


# [utest->req~req-058~1]
def test_mutmut_287_ckpt_tmp_isolation():
    # #287: checkpoint paths parameterised by MUTMUT_CKPT_TMP
    # (default /tmp, production unchanged) so 8 parallel mutmut
    # processes executing the checkpoint shell / its tests on one
    # runner never share fixed /tmp/s<shard>, /tmp/ckpt,
    # /tmp/ckpt.err, /tmp/checkpoint.skips or
    # /tmp/checkpoint.status. Executable: checkpoint_all against
    # a per-process root records skip+status+err only there, and
    # a valid cache under that root is the one copied to staging
    # (an input path regressed to fixed /tmp takes the empty
    # branch instead and stages nothing). Restore and the shard
    # lifecycle stay fixed /tmp: the root is a test seam, unset
    # in production, where it defaults to /tmp.
    wf = _wf("mutmut-parallel.yml")
    start = wf.index("checkpoint_shard() {")
    fns = wf[start:wf.index("# #361 root fix", start)]
    assert "${MUTMUT_CKPT_TMP:-/tmp}" in fns, \
        "ckpt-paths-not-parameterised"
    for fixed in ("/tmp/ckpt", "/tmp/checkpoint", "/tmp/s$shard"):
        assert fixed not in fns, \
            f"ckpt-paths-not-parameterised:{fixed}"
    # status readers/writers outside the fns use the same root
    assert 'cat "${MUTMUT_CKPT_TMP:-/tmp}/checkpoint.status"' in wf, \
        "ckpt-paths-not-parameterised:progress-status"
    assert '> "${MUTMUT_CKPT_TMP:-/tmp}/checkpoint.status"' in wf, \
        "ckpt-paths-not-parameterised:fresh-status"
    fns = "\n".join(l[10:] if l.startswith(" " * 10) else l
                    for l in fns.splitlines()).strip()
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "s9871"))
        p = _bash(
            "git() { echo GIT-CALLED; return 99; }; "
            "CODE_HASH=h GITHUB_RUN_ID=1 GITHUB_SHA=s GROUP=0 "
            "SHARDS=9871 TOTAL_SHARDS=32 GH_TOKEN=t "
            f"MUTMUT_CKPT_TMP={td}; {fns}; "
            "checkpoint_all; echo rc=$?")
        assert "rc=0" in p.stdout, (p.stdout, p.stderr)
        assert "GIT-CALLED" not in p.stdout, p.stdout
        assert open(os.path.join(
            td, "checkpoint.skips")).read().strip() == "9871"
        status = open(os.path.join(td, "checkpoint.status")).read()
        assert "skipped-empty=9871" in status, status
        err = open(os.path.join(td, "ckpt.err")).read()
        assert "checkpoint-empty-cache shard=9871" in err, err
        # valid cache under the root: checkpoint_shard must read
        # THIS cache (probe + backup into td/ckpt staging + meta)
        # and attempt the push, never the empty-cache branch
        _cache(os.path.join(td, "s9871", ".mutmut-cache"),
               [(1, "killed", 1)])
        p = _bash(
            "git() { echo GIT-CALLED; return 99; }; "
            "CODE_HASH=h GITHUB_RUN_ID=1 GITHUB_SHA=s GROUP=0 "
            "SHARDS=9871 TOTAL_SHARDS=32 GH_TOKEN=t "
            f"MUTMUT_CKPT_TMP={td}; {fns}; "
            "checkpoint_shard 9871; echo rc=$?")
        assert "GIT-CALLED" in p.stdout, (p.stdout, p.stderr)
        staged = os.path.join(td, "ckpt", ".mutmut-cache")
        con = sqlite3.connect(staged)
        rows = con.execute(
            "SELECT id, status FROM Mutant").fetchall()
        con.close()
        assert rows == [(1, "killed")], rows
        meta = json.load(open(os.path.join(
            td, "ckpt", "mutmut-checkpoint-meta.json")))
        assert meta["shard"] == 9871 and \
            meta["code_hash"] == "h", meta

# [utest->req~req-058~1]
def test_silence_verdict_fixture_margin_394():
    # #394: sleep 4 raced under load (3 failing cycles, gap
    # never >2 cadences) and killed proof group 2 baseline.
    # Non-self-matching guard (cubic on PR #395): nothing here
    # asserts this test's own constants. The window and cadence
    # are parsed from the fixture, the verdict multiplier from
    # the workflow shipper loop, and the recorded derivation
    # from PLAN.md; all three sources must agree, and a
    # fake-clock simulation of the real verdict check must
    # fire inside the window for every loaded cycle duration
    # and integer-second phase. Reverting the fixture window
    # to sleep 4 fails the simulation by name.
    import math
    import re
    src = open(__file__).read()
    fixture = src[src.index(
        "def test_mutmut_named_silence_verdict_shipper_361"):]
    fixture = fixture[:fixture.index("\ndef test_", 1)]
    interval = int(re.search(
        r"SHIP_INTERVAL_S=(\d+)", fixture).group(1))
    window = int(re.search(
        r"shipper_start; sleep (\d+); shipper_stop",
        fixture).group(1))
    wf = _wf("mutmut-parallel.yml")
    loop = wf[wf.index("shipper_loop() {"):]
    loop = loop[:loop.index("shipper_start() {")]
    multiplier = int(re.search(
        r"gap_s -gt \$\(\((\d+) \* SHIP_INTERVAL_S\)\)",
        loop).group(1))
    # verdict is only evaluated at a cycle end, after
    # ship_patch, and the nap pads short cycles to the cadence
    assert "nap=$((SHIP_INTERVAL_S-elapsed))" in wf, \
        "shipper cadence nap missing (#394)"
    bound = multiplier * interval
    # PLAN.md records the derivation; it must match the values
    # recomputed above from fixture + workflow, so editing any
    # one source alone (window, cadence, multiplier, record)
    # reds this guard instead of silently re-pinning itself
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert not re.search(r"(?m)^-\s+#394(?:\s|$)", gaps), \
        "test_silence_verdict_fixture_margin_394 #394 still listed"
    recorded = re.search(
        r"margin guard derives bound_s=(\d+) window_s=(\d+) "
        r"interval_s=(\d+) multiplier=(\d+)", plan)
    assert recorded, \
        "silence-verdict margin derivation missing (#394)"
    assert tuple(int(g) for g in recorded.groups()) == \
        (bound, window, interval, multiplier), \
        ("silence-verdict margin derivation mismatch (#394)",
         recorded.groups(), (bound, window, interval,
                             multiplier))
    # Fake clock: last_ship is stamped at loop start and never
    # advances while ship fails, gap_s is integer-second
    # truncation of (now - last_ship), and the verdict fires
    # only at a cycle end strictly inside the window (stop
    # kills the loop at window end). Loaded cycle duration
    # ranges from the cadence (nap floor) to 3 cadences (the
    # proof failure ran ~1.33 cadences/cycle; 3x is the load
    # envelope). Every (duration, phase) pair must fire.
    failures = []
    for step in range(0, 401):
        cycle = interval + step * (2 * interval / 400)
        for phase_step in range(200):
            phase = phase_step / 200
            t = cycle
            fired = False
            while t < window:
                if math.floor(phase + t) - \
                        math.floor(phase) > bound:
                    fired = True
                    break
                t += cycle
            if not fired:
                failures.append((round(cycle, 3), phase))
    assert not failures, \
        ("silence-verdict fixture margin simulation (#394): "
         "window_s=%d bound_s=%d interval_s=%d never fires "
         "for (cycle_s, phase) %s"
         % (window, bound, interval, failures[:5]))



# [utest->req~req-058~1]
def test_kill_207_g3_watchdog_survivors_exact():
    # group-3 survivors 7850/7851/7861/7862/7934/7935/7974/7977/
    # 8075 (exact diffs via mutmut show vs checkpoint caches):
    # helper subprocess kwargs, error dict key/truncation, loki
    # error text, results dict keys, --threshold default
    import contextlib
    import importlib.util
    import io
    spec = importlib.util.spec_from_file_location(
        "mutmut_silence_watchdog",
        os.path.join(ROOT, "tools", "mutmut_silence_watchdog.py"))
    wd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wd)
    # 7850/7851 (capture_output/text True->False) + 7861
    # ("message" key XX-wrapped) + 7862 ([:200] -> [:201]):
    # exact argv/kwargs and exact truncated error dict
    seen = []
    class Out:
        returncode = 1
        stdout = ""
        stderr = "  HTTP 403 " + "x" * 250 + "  "
    orig_run = wd.subprocess.run
    wd.subprocess.run = lambda *a, **k: (seen.append((a, k)), Out())[1]
    try:
        status, payload = wd.authenticated_jobs_fetch("123")
    finally:
        wd.subprocess.run = orig_run
    assert seen == [(([sys.executable, wd.GITHUB_API_HELPER, "get",
                       "/repos/moos-labs/Sherbo-Gsi-attempt"
                       "/actions/runs/123/jobs?per_page=100"],),
                     {"capture_output": True, "text": True,
                      "timeout": 60})], seen
    assert (status, payload) == (
        403, {"message": ("HTTP 403 " + "x" * 250)[:200]}), \
        (status, payload)
    # 7934 ([:200] -> [:201]) + 7935 (loki text XX-wrapped):
    # non-success Loki payload raises the exact truncated text
    payload = {"status": "error", "error": "y" * 300}
    orig_curl = wd.curl_json
    orig_key = wd.KEY_FILE
    with tempfile.TemporaryDirectory() as td:
        key = os.path.join(td, "key")
        with open(key, "w") as fh:
            fh.write("k\n")
        wd.KEY_FILE = key
        wd.curl_json = lambda args, timeout=20: payload
        try:
            wd.newest_line_ts("123-1", "1", 1_800_000_000.0)
        except RuntimeError as e:
            assert str(e) == f"loki: {str(payload)[:200]}", e
        else:
            raise AssertionError("loki error payload must raise")
        finally:
            wd.curl_json = orig_curl
            wd.KEY_FILE = orig_key
    # 7974 ("newest_line" key XX-wrapped) + 7977 ("job_started"
    # key XX-wrapped): exact results dict, newest_line None in
    # startup grace
    started = "2026-12-26T00:00:00Z"
    jobs = {"jobs": [{"name": "mutmut (1, x)",
                      "status": "in_progress",
                      "started_at": started, "run_attempt": 1}]}
    orig_newest = wd.newest_line_ts
    wd.newest_line_ts = lambda label, group, now: None
    try:
        with tempfile.TemporaryDirectory() as td:
            now = wd.parse_ts(started) + 60
            out, code = wd.check(
                "123", 120, now,
                fetch=lambda run_id: (200, jobs),
                cache_path=os.path.join(td, "jobs.body"))
    finally:
        wd.newest_line_ts = orig_newest
    assert (out, code) == ({
        "verdict": "OK", "run": "123", "threshold_secs": 120,
        "at": wd.iso(now),
        "groups": [{"group": "1", "verdict": "OK",
                    "newest_line": None, "age_secs": None,
                    "job_started": started}]}, 0), (out, code)
    # 8075: --threshold default is exactly 120
    seen = []
    orig_check = wd.check_or_query_failed
    orig_argv = sys.argv
    wd.check_or_query_failed = lambda run_id, threshold, now: (
        seen.append((run_id, threshold)), ({"verdict": "OK"}, 0))[1]
    sys.argv = ["mutmut_silence_watchdog.py", "--run", "123"]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            assert wd.main() == 0
    finally:
        wd.check_or_query_failed = orig_check
        sys.argv = orig_argv
    assert seen == [("123", 120)], seen


# [utest->req~req-058~1]
def test_mutmut207_other_watchdog_survivors_exact():
    # #207 proof 51921921908 survivors (watchdog): exact dicts/texts
    # for 7824, 7810-7814, 7832-7836, 7838, 7839, 7845, 7846, 7894,
    # 7896, 7897, 7903, 7945, 7991-7993, 7997-8000, 8051-8055, 8062,
    # 8065, 8066, 8085-8088, 8092.
    import contextlib
    import importlib.util
    import io
    import re
    path = os.path.join(ROOT, "tools", "mutmut_silence_watchdog.py")
    spec = importlib.util.spec_from_file_location(
        "mutmut_silence_watchdog_k2", path)
    wd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wd)
    assert wd.STATE_DEFAULT == os.path.expanduser(
        "~/workspace/gsi-mutmut-race-watch-state.md")
    assert wd.KEY_FILE == os.path.expanduser(
        "~/.secrets/grafana-stack-gsi-query.key")
    saved_env = os.environ.get("GITHUB_API_HELPER")
    os.environ["GITHUB_API_HELPER"] = "/tmp/helper-k2.py"
    try:
        spec2 = importlib.util.spec_from_file_location(
            "mutmut_silence_watchdog_k2_env", path)
        wd2 = importlib.util.module_from_spec(spec2)
        spec2.loader.exec_module(wd2)
        assert wd2.GITHUB_API_HELPER == "/tmp/helper-k2.py"
    finally:
        if saved_env is None:
            os.environ.pop("GITHUB_API_HELPER", None)
        else:
            os.environ["GITHUB_API_HELPER"] = saved_env
    # startup-grace boundary is strict > threshold
    assert wd.verdict_for_group(1000.0, 120, 880.0, None) == ("OK", None)
    assert wd.verdict_for_group(1000.0, 120, 879.0, None) == (
        "MUTMUT_SURFACE_NEVER", None)
    with tempfile.TemporaryDirectory() as td:
        state = os.path.join(td, "state.md")
        open(state, "w").write("Run: 123:456\n")
        assert wd.run_id_from_state(state) is None
        open(state, "w").write("Run: 123\n")
        assert wd.run_id_from_state(state) == "123"
        # github_jobs error texts exact
        for fetch, want in (
                (lambda r: (403, {"message": "rate limit"}),
                 "github jobs http=403"),
                (lambda r: (200, {"x": 1}),
                 "github jobs: {'x': 1}")):
            try:
                wd.github_jobs("42", fetch=fetch,
                               cache_path=os.path.join(td, "c.body"))
            except RuntimeError as e:
                assert str(e) == want, (str(e), want)
            else:
                raise AssertionError(f"github_jobs must raise: {want}")
        payload = {"x": "y" * 300}
        try:
            wd.github_jobs("42", fetch=lambda r: (200, payload),
                           cache_path=os.path.join(td, "c.body"))
        except RuntimeError as e:
            assert str(e) == "github jobs: " + str(payload)[:200], e
            assert len(str(e)) == len("github jobs: ") + 200, e
        else:
            raise AssertionError("github_jobs long payload must raise")
        # newest_line_ts default window exact (start = now-7200)
        key = os.path.join(td, "key")
        open(key, "w").write("tok\n")
        orig_key, orig_curl = wd.KEY_FILE, wd.curl_json
        seen = []
        try:
            wd.KEY_FILE = key
            wd.curl_json = lambda args: seen.append(args) or {
                "status": "success", "data": {"result": []}}
            assert wd.newest_line_ts("42-1", "3", 1_800_000_000.0) is None
            assert f"start={(1_800_000_000 - 7200) * 10**9}" in seen[0], seen
            assert f"end={1_800_000_000 * 10**9}" in seen[0], seen
        finally:
            wd.KEY_FILE, wd.curl_json = orig_key, orig_curl
        # check() returned dict exact, keys and values
        now = wd.parse_ts("2026-12-26T01:00:00Z")
        jobs = {"jobs": [{"name": "mutmut (1, x)",
                          "status": "in_progress",
                          "started_at": "2026-12-26T00:00:00Z",
                          "run_attempt": 1}]}
        orig_newest = wd.newest_line_ts
        try:
            wd.newest_line_ts = lambda label, group, n: n - 10
            out, code = wd.check(
                "42", 120, now, fetch=lambda r: (200, jobs),
                cache_path=os.path.join(td, "jobs.body"))
        finally:
            wd.newest_line_ts = orig_newest
        assert code == 0, out
        assert out == {
            "verdict": "OK", "run": "42", "threshold_secs": 120,
            "at": "2026-12-26T01:00:00Z",
            "groups": [{"group": "1", "verdict": "OK",
                        "newest_line": "2026-12-26T00:59:50Z",
                        "age_secs": 10,
                        "job_started": "2026-12-26T00:00:00Z"}]}, out
        # QUERY_FAILED dict exact, incl. 300-char error truncation
        def boom(run_id):
            raise RuntimeError("boom")
        out, code = wd.check_or_query_failed("42", 120, now, fetch=boom)
        assert (out, code) == ({
            "verdict": "QUERY_FAILED", "run": "42", "error": "boom",
            "at": "2026-12-26T01:00:00Z"}, 3), out
        def boom_long(run_id):
            raise RuntimeError("x" * 400)
        out, code = wd.check_or_query_failed(
            "42", 120, now, fetch=boom_long)
        assert (out, code) == ({
            "verdict": "QUERY_FAILED", "run": "42",
            "error": "x" * 300, "at": "2026-12-26T01:00:00Z"}, 3), out
        # main() no-run JSON exact keys/reason
        open(state, "w").write("noise only\n")
        orig_argv = sys.argv
        buf = io.StringIO()
        try:
            sys.argv = ["watchdog", "--state", state]
            with contextlib.redirect_stdout(buf):
                assert wd.main() == 0
        finally:
            sys.argv = orig_argv
        parsed = json.loads(buf.getvalue())
        assert set(parsed) == {"verdict", "run", "reason", "at"}, parsed
        assert parsed["verdict"] == "NOT_IN_PROGRESS", parsed
        assert parsed["run"] is None, parsed
        assert parsed["reason"] == "no dispatched run in state file", parsed
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",
                            parsed["at"]), parsed
    # curl_json argv/kwargs and error text exact
    class _Out:
        def __init__(self, rc, out, err=""):
            self.returncode, self.stdout, self.stderr = rc, out, err
    calls = []
    orig_run = wd.subprocess.run
    try:
        wd.subprocess.run = lambda argv, **kw: (
            calls.append((argv, kw)) or _Out(0, '{"a": 1}'))
        assert wd.curl_json(["-G", "x"]) == {"a": 1}
        assert calls == [(
            ["curl", "--http1.1", "-s", "-m", "20", "-G", "x"],
            {"capture_output": True, "text": True})], calls
        wd.subprocess.run = lambda argv, **kw: _Out(7, "", "y" * 300)
        try:
            wd.curl_json(["-G", "x"])
        except RuntimeError as e:
            assert str(e) == "curl rc=7 " + "y" * 200, e
        else:
            raise AssertionError("curl_json failure must raise")
    finally:
        wd.subprocess.run = orig_run
    # self_test internals: fixture args exact, verdict+code both
    # required, stdout exact
    orig_check = wd.check_or_query_failed
    recorded = []
    try:
        def fake(run_id, th, now, fetch=None, cache_path=None):
            recorded.append((run_id, th, now, fetch, cache_path))
            return {"verdict": "QUERY_FAILED"}, 3
        wd.check_or_query_failed = fake
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert wd.self_test() == 0
        assert buf.getvalue() == (
            '{"verdict": "SELF_TEST_PASS", "cases": 8}\n'), buf.getvalue()
        assert len(recorded) == 1, recorded
        run_id, th, now, fetch, cache_path = recorded[0]
        assert (run_id, th, now) == ("51863358813", 120, 1_800_000_000.0)
        assert fetch is not None
        assert fetch("anything") == (403, {"message": "rate limit"})
        assert cache_path.endswith("jobs.body"), cache_path
        wd.check_or_query_failed = lambda *a, **k: (
            {"verdict": "QUERY_FAILED"}, 0)
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                wd.self_test()
        except AssertionError:
            pass
        else:
            raise AssertionError(
                "self_test must reject QUERY_FAILED with code 0")
    finally:
        wd.check_or_query_failed = orig_check
    # module main guard fires as a script
    proc = subprocess.run([sys.executable, path, "--self-test"],
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc
    assert proc.stdout == '{"verdict": "SELF_TEST_PASS", "cases": 8}\n', proc
    assert proc.stderr == "", proc


# [utest->req~req-058~1]
def test_mutmut_207_other_kill_partition_exact():
    import re
    root = os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))
    text = open(os.path.join(
        root, "docs/mutmut-survivors-207.md")).read()
    marker = "## Run 51921921908 watchdog governance log-agent killed (57)"
    assert marker in text, "other kill section absent (#207)"
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    rows = re.findall(
        r"(?m)^- (\d+) ([^\s:]+:\d+)$", section)
    bullets = re.findall(r"(?m)^- ", section)
    assert len(bullets) == len(rows), \
        f"other kill partition bullets {len(bullets)} (#207)"
    got = [(int(i), loc) for i, loc in rows]
    assert got == [(3131, "clean/log_agent.py:2723"), (3182, "clean/log_agent.py:2749"), (3183, "clean/log_agent.py:2749"), (5855, "tools/governance_gate.py:815"), (5878, "tools/governance_gate.py:841"), (5939, "tools/governance_gate.py:873"), (6553, "tools/governance_gate.py:1327"), (6554, "tools/governance_gate.py:1327"), (6555, "tools/governance_gate.py:1327"), (6556, "tools/governance_gate.py:1327"), (6559, "tools/governance_gate.py:1329"), (6560, "tools/governance_gate.py:1329"), (6563, "tools/governance_gate.py:1331"), (6564, "tools/governance_gate.py:1331"), (6571, "tools/governance_gate.py:1335"), (6597, "tools/governance_gate.py:1353"), (6687, "tools/governance_gate.py:1427"), (7810, "tools/mutmut_silence_watchdog.py:44"), (7811, "tools/mutmut_silence_watchdog.py:44"), (7812, "tools/mutmut_silence_watchdog.py:45"), (7813, "tools/mutmut_silence_watchdog.py:45"), (7814, "tools/mutmut_silence_watchdog.py:47"), (7824, "tools/mutmut_silence_watchdog.py:67"), (7832, "tools/mutmut_silence_watchdog.py:76"), (7833, "tools/mutmut_silence_watchdog.py:77"), (7834, "tools/mutmut_silence_watchdog.py:77"), (7835, "tools/mutmut_silence_watchdog.py:77"), (7836, "tools/mutmut_silence_watchdog.py:77"), (7838, "tools/mutmut_silence_watchdog.py:78"), (7839, "tools/mutmut_silence_watchdog.py:78"), (7845, "tools/mutmut_silence_watchdog.py:80"), (7846, "tools/mutmut_silence_watchdog.py:80"), (7894, "tools/mutmut_silence_watchdog.py:132"), (7896, "tools/mutmut_silence_watchdog.py:134"), (7897, "tools/mutmut_silence_watchdog.py:134"), (7903, "tools/mutmut_silence_watchdog.py:142"), (7945, "tools/mutmut_silence_watchdog.py:163"), (7991, "tools/mutmut_silence_watchdog.py:194"), (7992, "tools/mutmut_silence_watchdog.py:194"), (7993, "tools/mutmut_silence_watchdog.py:195"), (7997, "tools/mutmut_silence_watchdog.py:205"), (7998, "tools/mutmut_silence_watchdog.py:206"), (7999, "tools/mutmut_silence_watchdog.py:206"), (8000, "tools/mutmut_silence_watchdog.py:206"), (8051, "tools/mutmut_silence_watchdog.py:235"), (8052, "tools/mutmut_silence_watchdog.py:236"), (8053, "tools/mutmut_silence_watchdog.py:236"), (8054, "tools/mutmut_silence_watchdog.py:236"), (8055, "tools/mutmut_silence_watchdog.py:236"), (8062, "tools/mutmut_silence_watchdog.py:238"), (8065, "tools/mutmut_silence_watchdog.py:240"), (8066, "tools/mutmut_silence_watchdog.py:240"), (8085, "tools/mutmut_silence_watchdog.py:257"), (8086, "tools/mutmut_silence_watchdog.py:258"), (8087, "tools/mutmut_silence_watchdog.py:258"), (8088, "tools/mutmut_silence_watchdog.py:259"), (8092, "tools/mutmut_silence_watchdog.py:266")], \
        f"other kill partition rows {got} (#207)"

# [utest->req~req-058~1]
def test_mutmut_shard_death_watchdog_exact():
    # #398: proof 51921921908 group3 shard26 worker died
    # 09:41:13Z sqlite database-is-locked at 7428/8092, parent
    # hung, heartbeat ok, job in_progress hours, no named
    # reject. The wait loop only counted wrapper pids, so a
    # hung parent looked alive forever and an exited shard was
    # never checked for terminal rows. Executable guard: the
    # extracted shard_liveness function must reject by name on
    # silence past bound, exit with untested rows, and process
    # exit without rc; terminal survivors rc and fresh output
    # must not reject.
    import time
    wf = _wf("mutmut-parallel.yml")
    assert "shard_liveness() {" in wf, \
        "test_mutmut_shard_death_watchdog_exact: no per-shard " \
        "liveness watchdog in mutmut-parallel.yml (#398)"
    assert "SHARD_SILENCE_MAX_S=${SHARD_SILENCE_MAX_S:-900}" in wf, \
        "shard silence bound 900s missing (#398)"
    assert "REJECT mutmut-shard-dead shard=$1" in wf
    # checkpoint backup must not open the live per-shard cache
    # read-write (sqlite lock contention with the mutmut writer);
    # scoped to checkpoint_shard() itself (probe + backup, both
    # mode=ro with busy_timeout=30000) so unrelated watchdog
    # code cannot satisfy this assertion (cubic P2)
    checkpoint = wf[wf.index("checkpoint_shard() {"):]
    checkpoint = checkpoint[:checkpoint.index("checkpoint_all() {")]
    assert checkpoint.count("mode=ro") >= 2 and \
        checkpoint.count("busy_timeout=30000") >= 2, \
        "checkpoint cache probe/backup not read-only (#398)"
    assert "sqlite3.connect('${MUTMUT_CKPT_TMP:-/tmp}/s$ckpt_shard" not in wf and "sqlite3.connect('/tmp/s$shard" not in wf, \
        "checkpoint backup still opens live cache RW (#398)"
    # caller: dead shard kills group, final ship after
    # shipper_stop (PR #396 pattern), never concurrent.
    # Bound to the rejection branch only (CR #399): a window
    # spanning the terminal branch would still pass if
    # checkpoint_all moved there and rejection lost its
    # final checkpoint.
    dead = wf[wf.index("if [ $lv_rc -eq 1 ]; then"):]
    dead = dead[:dead.index("exit 1; fi") + len("exit 1; fi")]
    order = ("kill -TERM -$p", "checkpoint_wait",
             "checkpoint_all", "shipper_stop", "progress_body",
             "ship_patch", "exit 1")
    for needle in order:
        assert needle in dead, (needle, dead)
    assert [dead.index(n) for n in order] == \
        sorted(dead.index(n) for n in order), dead
    # extract and execute the real function
    lines = wf.splitlines()
    start = next(i for i, l in enumerate(lines)
                 if "shard_liveness() {" in l)
    end = next(i for i in range(start + 1, len(lines))
               if lines[i].strip() == "}")
    func = "\n".join(l[10:] if l.startswith(" " * 10) else l
                     for l in lines[start:end + 1])
    now = int(time.time())
    def run_case(setup, pid_expr, start_ts, prelude=""):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "s26"))
            setup(td)
            script = (
                "SHARD_ROOT=%s SHARD_SILENCE_MAX_S=900\n%s\n%s\n"
                "sleep 30 & alive=$!\n"
                "shard_liveness 26 %s %d %d; echo rc=$?\n"
                "builtin kill $alive 2>/dev/null\n"
                % (td, func, prelude, pid_expr, now, start_ts))
            r = subprocess.run(["bash", "-c", script],
                               capture_output=True, text=True,
                               timeout=60)
            return r.stdout + r.stderr
    def out_at(mtime):
        def setup(td):
            f = os.path.join(td, "s26", "out")
            open(f, "w").write("7428/8092\n")
            os.utime(f, (mtime, mtime))
        return setup
    def cache_case(rc, statuses):
        def setup(td):
            out_at(now)(td)
            open(os.path.join(td, "s26", "rc"), "w").write(str(rc))
            con = sqlite3.connect(
                os.path.join(td, "s26", ".mutmut-cache"))
            con.execute("CREATE TABLE Mutant "
                        "(id INTEGER, status TEXT)")
            con.executemany("INSERT INTO Mutant VALUES (?, ?)",
                            list(enumerate(statuses)))
            con.commit(); con.close()
        return setup
    # hung parent: pid alive, out silent past bound
    got = run_case(out_at(now - 2000), "$alive", now - 3000)
    assert "REJECT mutmut-shard-dead shard=26" in got and \
        "reason=silence" in got and "rc=1" in got, got
    # fresh output, alive: no reject
    got = run_case(out_at(now), "$alive", now - 3000)
    assert "REJECT" not in got and "rc=0" in got, got
    # startup grace: old out but launched inside bound
    got = run_case(out_at(now - 2000), "$alive", now - 60)
    assert "REJECT" not in got and "rc=0" in got, got
    # exited with untested owned rows (shard26: 16 untested)
    got = run_case(cache_case(1, ["killed", "untested"]),
                   "$alive", now - 3000)
    assert "REJECT mutmut-shard-dead shard=26" in got and \
        "reason=exit-incomplete" in got and "rc=1" in got, got
    # exited terminal, survivors rc=2 is completion not death
    got = run_case(cache_case(2, ["killed", "survived",
                                  "skipped"]),
                   "$alive", now - 3000)
    assert "REJECT" not in got and "rc=2" in got, got
    # exited rc=0 but no terminal rows
    got = run_case(cache_case(0, []), "$alive", now - 3000)
    assert "reason=exit-incomplete" in got and "rc=1" in got, got
    # exited but cache missing/corrupt: counts were never
    # established, so reason=cache-unreadable, never the
    # exit-incomplete verdict reserved for read counts (CR #399)
    def unreadable_case(corrupt):
        def setup(td):
            out_at(now)(td)
            open(os.path.join(td, "s26", "rc"), "w").write("0")
            if corrupt:
                open(os.path.join(td, "s26", ".mutmut-cache"),
                     "wb").write(b"not a sqlite cache")
        return setup
    for corrupt in (False, True):
        got = run_case(unreadable_case(corrupt), "$alive",
                       now - 3000)
        assert "REJECT mutmut-shard-dead shard=26" in got and \
            "reason=cache-unreadable" in got and \
            "reason=exit-incomplete" not in got and \
            "rc=1" in got, (corrupt, got)
    # exited rc=0 with blank/NULL statuses: mutmut treats both
    # as unfinished (mutmut_merge UNTESTED={"untested","",None}),
    # so blank rows are exit-incomplete, never terminal (cubic P1)
    for statuses in (["killed", ""], ["killed", None],
                     ["", None]):
        got = run_case(cache_case(0, statuses),
                       "$alive", now - 3000)
        assert "REJECT mutmut-shard-dead shard=26" in got and \
            "reason=exit-incomplete" in got and \
            "rc=1" in got, (statuses, got)
    # process gone without rc
    got = run_case(out_at(now), "999999", now - 3000)
    assert "REJECT mutmut-shard-dead shard=26" in got and \
        "reason=process-exit" in got and "rc=1" in got, got
    # rc race (CR #399): shard writes rc and exits between the
    # rc check and kill -0; kill override lands rc at exactly
    # that instant and reports the pid gone. Terminal cache
    # must win (rc=2, no reject), incomplete cache must read
    # exit-incomplete -- never a false process-exit abort.
    def race_case(statuses):
        def setup(td):
            cache_case(2, statuses)(td)
            os.remove(os.path.join(td, "s26", "rc"))
        return setup
    race = 'kill() { echo 2 > "$SHARD_ROOT/s26/rc"; return 1; }'
    got = run_case(race_case(["killed", "survived"]), "$alive",
                   now - 3000, prelude=race)
    assert "REJECT" not in got and "rc=2" in got, got
    got = run_case(race_case(["killed", "untested"]), "$alive",
                   now - 3000, prelude=race)
    assert "reason=exit-incomplete" in got and \
        "reason=process-exit" not in got and "rc=1" in got, got
    # final checkpoint on shard death (CR #399): bounded
    # retries, loss reported by name, ship sequence preserved.
    # Execute the real rejection branch with stubbed deps;
    # only the out-file path is redirected into the temp dir.
    def dead_case(fail_until, skip_shard=False):
        with tempfile.TemporaryDirectory() as td:
            # #464: isolate via SHARD_ROOT with a controlled
            # rows>0 cache; reading the live /tmp/s26 cache
            # (0 rows at baseline) accepted the skip at
            # attempt 1 on proof 52321739960 (count 1 != 3)
            os.makedirs(os.path.join(td, "s26"))
            con = sqlite3.connect(os.path.join(
                td, "s26", ".mutmut-cache"))
            con.execute("CREATE TABLE Mutant "
                        "(id INTEGER, status TEXT)")
            con.executemany(
                "INSERT INTO Mutant VALUES (?, ?)",
                [(i, "untested") for i in range(3)])
            con.commit(); con.close()
            branch = dead
            script = (
                "shard=26; lv_rc=1; pids=''; "
                "SHARD_ROOT=%s MUTMUT_CKPT_TMP=%s\n"
                "sleep() { :; }\n"
                "checkpoint_wait() { echo checkpoint_wait; }\n"
                "checkpoint_all() { n=$(cat %s/count 2>/dev/null "
                "|| echo 0); n=$((n+1)); echo $n > %s/count; "
                "echo %s > %s/checkpoint.skips; "
                "echo checkpoint_all-$n; [ $n -gt %d ]; }\n"
                "shipper_stop() { echo shipper_stop; }\n"
                "progress_body() { echo progress_body; }\n"
                "ship_patch() { echo ship_patch; }\n"
                "%s\n" % (td, td, td, td, "26" if skip_shard else "7",
                          td, fail_until, branch))
            r = subprocess.run(["bash", "-c", script],
                               capture_output=True, text=True,
                               timeout=60)
            count = open(os.path.join(td, "count")).read().strip()
            return r.returncode, count, r.stdout + r.stderr
    rc, count, got = dead_case(2)
    assert rc == 1 and count == "3" and \
        "checkpoint-lost" not in got and \
        got.index("checkpoint_all-3") < \
        got.index("shipper_stop") < got.index("ship_patch"), got
    rc, count, got = dead_case(99)
    assert rc == 1 and count == "3" and \
        "REJECT checkpoint-lost" in got and \
        "shard=26" in got and \
        got.index("checkpoint-lost") < \
        got.index("shipper_stop") < got.index("ship_patch"), got
    rc, count, got = dead_case(0)
    assert rc == 1 and count == "1" and \
        "checkpoint-lost" not in got, got
    # skipped empty cache for the rejected shard is not a
    # successful final checkpoint (cubic #399): checkpoint_all
    # rc=0 with shard 26 in checkpoint.skips must still retry
    # and report checkpoint-lost, never suppress it
    rc, count, got = dead_case(0, skip_shard=True)
    assert rc == 1 and count == "3" and \
        "REJECT checkpoint-lost shard-death shard=26" in got, got
    # wait-loop order (cubic P1): a shard exiting between polls
    # must still face the final per-shard liveness sweep; the
    # all-wrapper-pids-gone break may only fire after that sweep
    # and only when every shard is marked terminal (shard_done),
    # never as an early break before shard_liveness runs
    wait = wf[wf.index("cycles=0; ckpt_fails=0"):]
    wait = wait[:wait.index("wait $pids")]
    assert wait.index("shard_liveness $shard") < \
        wait.index("[ $alive -eq 0 ]"), \
        "test_mutmut_shard_death_watchdog_exact: wait loop " \
        "breaks on all-pids-gone before final shard_liveness " \
        "sweep, exited-incomplete shards bypass reject (#398)"
    final = wait[wait.index("[ $alive -eq 0 ]"):]
    assert "shard_done" in final[:final.index("break")], \
        "all-pids-gone break not guarded by every shard " \
        "terminal in shard_done (#398)"
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    assert "- #398 " in plan, "398 gap line missing from PLAN"


# [utest->req~req-058~1]
def test_kill_207_preflight_partition_closure_exact():
    # #207 FTLC preflight partition catch: of 247 survivors in
    # proof 51921921908 (88+86+73), 245 were accounted killed/
    # equivalent; 5115 (killable, mutmut_merge REJECT text) and
    # 7314 (needs-decision, grafana tail_peek and->or) were in
    # no merged section. 5115 survived substring asserts
    # (XX-wrapped text still contains the substring): exact
    # whole-line assert kills it. 7314 is killed by
    # test_kill207_grafana_tail_peek_boundaries (max_bytes ==
    # size case); documented here so the partition is exact.
    import re
    r, a = _merge([
        [(1, "ok_killed", 10), (2, "skipped", 11)],
        [(1, "skipped", 10), (2, "skipped", 11)],
    ])
    assert r.returncode == 1, r.stdout
    assert a["skipped_all"] == 1, a
    assert "REJECT merge-skipped-all skipped_all=1" in \
        r.stdout.splitlines(), r.stdout
    text = open(os.path.join(
        ROOT, "docs/mutmut-survivors-207.md")).read()
    marker = "## Run 51921921908 preflight partition closure (2)"
    assert marker in text, "preflight closure section absent (#207)"
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    rows = re.findall(
        r"(?m)^- (\d+) ([^\s:]+:\d+)$", section)
    bullets = re.findall(r"(?m)^- ", section)
    assert len(bullets) == len(rows), \
        f"preflight closure bullets {len(bullets)} (#207)"
    got = [(int(i), loc) for i, loc in rows]
    assert got == [(5115, "mutmut_merge.py:240"),
                   (7314, "tools/mutmut_grafana.py:167")], \
        f"preflight closure rows {got} (#207)"
    # Normalized partition gate: recompute the claimed 247
    # split from every run-51921921908 section's rows, not the
    # two closure rows alone, and check the documented totals
    # and arithmetic against the recomputed counts. Killed
    # rows are the bullet rows of the watchdog/grafana/group3/
    # closure sections; equivalent rows are the 70
    # not-previously-documented rows plus the earlier-
    # documented remainder (34 triage ids already in earlier
    # sections + correction 3026), which the equivalents
    # section prose accounts for and is cross-checked here.
    parts = re.split(r"(?m)^(## .*)$", text)
    secs = {parts[i]: parts[i + 1]
            for i in range(1, len(parts), 2)}

    def rows_of(heading):
        assert heading in secs, \
            f"partition section absent {heading} (#207)"
        return [int(i) for i in
                re.findall(r"(?m)^- (\d+) ", secs[heading])]

    killed_heads = [
        "## Run 51921921908 watchdog governance log-agent "
        "killed (57)",
        "## Run 51921921908 grafana killed (45)",
        "## Run 51921921908 group3 killed (38) + "
        "equivalent (35)",
        marker]
    eq_head = ("## Run 51921921908 equivalents not "
               "previously documented (70)")
    per_head = [rows_of(h) for h in killed_heads]
    assert [len(r) for r in per_head] == [57, 45, 38, 2], \
        f"partition killed rows per section " \
        f"{[len(r) for r in per_head]} (#207)"
    killed = [i for r in per_head for i in r]
    eq_rows = rows_of(eq_head)
    assert len(eq_rows) == 70, \
        f"partition equivalent rows {len(eq_rows)} (#207)"
    assert len(set(killed)) == len(killed), \
        "partition killed ids duplicated (#207)"
    assert len(set(eq_rows)) == len(eq_rows), \
        "partition equivalent ids duplicated (#207)"
    assert not set(killed) & set(eq_rows), \
        "partition killed/equivalent overlap (#207)"
    m = re.search(r"(?m)^Equivalent ids \((\d+)\): (.+)$",
                  secs[killed_heads[2]])
    assert m, "group3 equivalent ids list absent (#207)"
    g3eq = [int(i) for i in re.findall(r"\d+", m.group(2))]
    assert len(g3eq) == int(m.group(1)) == 35, \
        f"group3 equivalent ids {len(g3eq)} (#207)"
    assert len(set(g3eq)) == 35 and \
        not set(g3eq) & set(killed), \
        "group3 equivalent ids duplicated/killed (#207)"
    earlier = text.split("## Run 51921921908", 1)[0]
    g3_earlier = [i for i in g3eq if i not in eq_rows]
    assert len(g3_earlier) == 6 and all(
        re.search(rf"\b{i}\b", earlier) for i in g3_earlier), \
        f"group3 equivalents not documented earlier " \
        f"{g3_earlier} (#207)"
    flat = " ".join(secs[eq_head].split())
    m = re.search(
        r"group0 (\d+) \+ group1 (\d+) \+ group3 (\d+) "
        r"= (\d+)", flat)
    assert m, "equivalents triage arithmetic absent (#207)"
    g0, g1, g3n, triage = (int(x) for x in m.groups())
    assert g0 + g1 + g3n == triage, \
        f"equivalents triage {g0}+{g1}+{g3n}!={triage} (#207)"
    m = re.search(
        r"Of those, (\d+) ids already appear.*?The (\d+) "
        r"remaining", flat)
    assert m, "equivalents dedupe arithmetic absent (#207)"
    already, listed = (int(x) for x in m.groups())
    assert triage - already == listed, \
        f"equivalents {triage}-{already}!={listed} (#207)"
    for i in (2352, 3535, 2415, 4579, 6752, 8029, 8032):
        assert i in eq_rows, \
            f"equivalent row {i} absent (#207)"
    assert re.search(r"\b3026\b", earlier), \
        "correction 3026 not documented earlier (#207)"
    # 70 rows = listed triage + 3 corrections listed here
    # (2352/3535/2415) + 4 needs-decision resolved here.
    assert len(eq_rows) == listed + 3 + 4, \
        f"equivalent rows {len(eq_rows)} != {listed}+3+4 (#207)"
    equivalent = len(eq_rows) + already + 1
    flat_g3 = " ".join(secs[killed_heads[2]].split())
    m = re.search(
        r"survivors: (\d+) = (\d+) killed \+ (\d+) "
        r"equivalent", flat_g3)
    assert m, "group3 arithmetic absent (#207)"
    g3_total, g3_killed, g3_eq = (int(x) for x in m.groups())
    assert g3_killed + g3_eq == g3_total and \
        g3_killed == len(per_head[2]) and \
        g3_eq == len(g3eq), \
        f"group3 {g3_killed}+{g3_eq}!={g3_total} (#207)"
    flat_c = " ".join(section.split())
    m = re.search(
        r"(\d+) survivors \(group0 (\d+) \+ group1 (\d+) "
        r"\+ group3 (\d+)\) = (\d+) documented killed "
        r"\((\d+) \+ (\d+) \+ (\d+)\) \+ (\d+) equivalent "
        r"\((\d+) triage \+ corrections ([\d/]+) \+ "
        r"needs-decision ([\d/]+)\) \+ 2 in no merged "
        r"section", flat_c)
    assert m, "closure partition arithmetic absent (#207)"
    (total, cg0, cg1, cg3, doc_killed, k57, k45, k38,
     doc_eq, doc_triage) = (int(x) for x in m.groups()[:10])
    corrections = [int(i) for i in m.group(11).split("/")]
    needs = [int(i) for i in m.group(12).split("/")]
    assert cg0 + cg1 + cg3 == total, \
        f"closure groups {cg0}+{cg1}+{cg3}!={total} (#207)"
    assert cg3 == g3_total, \
        f"closure group3 {cg3}!={g3_total} (#207)"
    assert [k57, k45, k38] == [len(r) for r in per_head[:3]], \
        "closure killed addends != section rows (#207)"
    assert doc_killed == k57 + k45 + k38 == \
        len(killed) - len(per_head[3]), \
        f"documented killed {doc_killed} (#207)"
    assert doc_triage == triage and \
        corrections == [2352, 3026, 3535, 2415] and \
        needs == [4579, 6752, 8029, 8032], \
        "closure equivalent addends mismatch (#207)"
    assert equivalent == triage + len(corrections) + \
        len(needs) == doc_eq, \
        f"equivalent recomputed {equivalent} != {doc_eq} (#207)"
    assert doc_killed + doc_eq + 2 == total, \
        f"closure {doc_killed}+{doc_eq}+2!={total} (#207)"
    m = re.search(
        r"partition is exact: (\d+) = (\d+) killed \+ "
        r"(\d+) equivalent", flat_c)
    assert m, "closure exact split absent (#207)"
    split = tuple(int(x) for x in m.groups())
    assert split == (total, len(killed), equivalent), \
        f"closure split {split} != recomputed " \
        f"{(total, len(killed), equivalent)} (#207)"
    assert (len(killed), equivalent, total) == (142, 105, 247), \
        f"partition split killed={len(killed)} " \
        f"equivalent={equivalent} total={total} (#207)"

# [utest->req~req-058~1]
def test_memory_guard_422_exact():
    # #422: proof 52023241288 group2 process tree multiplied
    # our_count 32 -> 126 -> 438 and ram_pct 12 -> 30 -> 89 in
    # 120s (diag elapsed4320/4380/4440), then surface+deep
    # silent from 00:30:46Z, job cancelled, log 404, no REJECT.
    # Per-shard ulimit -v is per-process only, so parallel8
    # aggregate RAM/process count needs its own bound, polled
    # every wait-loop cycle (5s), rejecting by name before the
    # runner dies silently. Normal maxima across g0/g1/g3:
    # ram31, our_count55; bounds ram85 / count128.
    wf = _wf("mutmut-parallel.yml")
    assert "memory_guard() {" in wf, \
        "test_memory_guard_422_exact: no aggregate memory " \
        "guard in mutmut-parallel.yml (#422)"
    assert "MEM_GUARD_RAM_PCT_MAX=${MEM_GUARD_RAM_PCT_MAX:-85}" in wf
    assert "MEM_GUARD_OUR_COUNT_MAX=${MEM_GUARD_OUR_COUNT_MAX:-128}" in wf
    assert "REJECT mutmut-memory-guard" in wf
    # caller: every wait-loop cycle, before the liveness sweep;
    # rejection kills shard groups first (free RAM), then final
    # checkpoint retries, ship after shipper_stop, exit 1
    wait = wf[wf.index("cycles=0; ckpt_fails=0"):]
    wait = wait[:wait.index("wait $pids")]
    assert wait.index("memory_guard") < \
        wait.index("shard_liveness $shard"), wait
    branch = wait[wait.index("memory_guard; mg_rc=$?"):]
    branch = branch[:branch.index("exit 1; fi") + len("exit 1; fi")]
    order = ("kill -TERM -$p", "checkpoint_wait",
             "checkpoint_all", "shipper_stop", "progress_body",
             "ship_patch", "exit 1")
    for needle in order:
        assert needle in branch, (needle, branch)
    assert [branch.index(n) for n in order] == \
        sorted(branch.index(n) for n in order), branch
    assert "REJECT checkpoint-lost memory-guard" in branch, branch
    # extract and execute the real function on a fake proc tree
    lines = wf.splitlines()
    start = next(i for i, l in enumerate(lines)
                 if "memory_guard() {" in l)
    end = next(i for i in range(start + 1, len(lines))
               if lines[i].strip() == "}")
    func = "\n".join(l[10:] if l.startswith(" " * 10) else l
                     for l in lines[start:end + 1])
    def run_case(ram_pct, our_count):
        with tempfile.TemporaryDirectory() as td:
            proc = os.path.join(td, "proc")
            os.makedirs(os.path.join(td, "s16"))
            os.makedirs(os.path.join(td, "s21"))
            os.makedirs(proc)
            total_kb = 16759398400 // 1024
            avail_kb = int(total_kb * (100 - ram_pct) / 100)
            open(os.path.join(proc, "meminfo"), "w").write(
                f"MemTotal: {total_kb} kB\n"
                f"MemAvailable: {avail_kb} kB\n")
            for i in range(our_count):
                pdir = os.path.join(proc, str(1000 + i))
                os.makedirs(pdir)
                os.symlink(os.path.join(td, "s16" if i % 2 else "s21"),
                           os.path.join(pdir, "cwd"))
            # foreign process outside shard dirs never counts
            pdir = os.path.join(proc, "9999")
            os.makedirs(pdir)
            os.symlink(td, os.path.join(pdir, "cwd"))
            script = (
                "SHARDS='16 21'; SHARD_ROOT=%s; "
                "MEM_GUARD_PROC_ROOT=%s\n%s\n"
                "memory_guard; echo rc=$?\n" % (td, proc, func))
            r = subprocess.run(["bash", "-c", script],
                               capture_output=True, text=True,
                               timeout=60)
            return r.stdout + r.stderr
    # healthy proof shape (g2 elapsed4320): no reject
    got = run_case(12, 32)
    assert "REJECT" not in got and "rc=0" in got, got
    # boundary: ram at bound and each of the 2 fake shards at
    # the per-shard bound 32, no reject (trip is past bound;
    # aggregate our128 boundary is pinned spread over 8
    # shards in test_memory_guard_shard_bound_422_exact)
    got = run_case(85, 64)
    assert "REJECT" not in got and "rc=0" in got, got
    # ram-only trip (g2 last diag ram89)
    got = run_case(89, 32)
    assert "REJECT mutmut-memory-guard" in got and \
        "ram_pct=89" in got and "rc=1" in got, got
    # count-only trip (g2 elapsed4380 shape ram30, count past
    # bound): catches the explosion a minute before ram89
    got = run_case(30, 140)
    assert "REJECT mutmut-memory-guard" in got and \
        "our_count=140" in got and "rc=1" in got, got
    # fractional ram past bound trips (ceil, never floor to
    # bound while diag names memory-pressure)
    got = run_case(85.5, 32)
    assert "REJECT mutmut-memory-guard" in got and \
        "ram_pct=86" in got and "rc=1" in got, got
    # sampler failure rejects by name, never healthy
    with tempfile.TemporaryDirectory() as td:
        proc = os.path.join(td, "proc")
        os.makedirs(os.path.join(td, "s16"))
        os.makedirs(proc)
        script = (
            "SHARDS='16'; SHARD_ROOT=%s; "
            "MEM_GUARD_PROC_ROOT=%s\n%s\n"
            "memory_guard; echo rc=$?\n" % (td, proc, func))
        r = subprocess.run(["bash", "-c", script],
                           capture_output=True, text=True,
                           timeout=60)
        got = r.stdout + r.stderr
    assert "REJECT mutmut-memory-guard " \
        "reason=sampler-unavailable" in got and \
        "rc=1" in got, got
    # rejection branch executed with stubbed deps: checkpoint
    # retry/lost named, ship sequence preserved
    def branch_case(fail_until):
        with tempfile.TemporaryDirectory() as td:
            script = (
                "pids=''; MUTMUT_CKPT_TMP=%s\n"
                "memory_guard() { echo 'REJECT mutmut-memory-guard "
                "ram_pct=89 ram_bound=85 our_count=438 "
                "count_bound=128'; return 1; }\n"
                "sleep() { :; }\n"
                "checkpoint_wait() { echo checkpoint_wait; }\n"
                "checkpoint_all() { n=$(cat %s/count 2>/dev/null "
                "|| echo 0); n=$((n+1)); echo $n > %s/count; "
                "echo checkpoint_all-$n; [ $n -gt %d ]; }\n"
                "shipper_stop() { echo shipper_stop; }\n"
                "progress_body() { echo progress_body; }\n"
                "ship_patch() { echo ship_patch; }\n"
                "%s\n" % (td, td, td, fail_until, branch))
            r = subprocess.run(["bash", "-c", script],
                               capture_output=True, text=True,
                               timeout=60)
            count = open(os.path.join(td, "count")).read().strip()
            return r.returncode, count, r.stdout + r.stderr
    rc, count, got = branch_case(2)
    assert rc == 1 and count == "3" and \
        "checkpoint-lost" not in got and \
        "REJECT mutmut-memory-guard" in got and \
        got.index("checkpoint_all-3") < \
        got.index("shipper_stop") < got.index("ship_patch"), got
    rc, count, got = branch_case(99)
    assert rc == 1 and count == "3" and \
        "REJECT checkpoint-lost memory-guard" in got and \
        got.index("checkpoint-lost") < \
        got.index("shipper_stop") < got.index("ship_patch"), got
    # diag verdict names memory pressure at the same bounds,
    # never verdict=ok at ram89/our438 (g2 last diag shape)
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import mutmut_grafana as mg
    sample = {
        "group": 2, "ts": 1700000000.0, "elapsed_s": 4440,
        "sampler_ms": 244, "prev_ts": 1700000000.0 - 60,
        "clk_tck": 100, "shards": [],
        "cpu": {"cpu0": [1000, 500]},
        "cpu_prev": {"cpu0": [0, 0]},
        "ram_used_bytes": 14974869504,
        "ram_total_bytes": 16759398400,
        "swap_used_bytes": 0, "swap_total_bytes": 3221221376,
        "load1": 3.81, "load5": 2.8, "load15": 3.56,
        "procs": [{"pid": 1000 + i, "name": "python3",
                   "state": "S", "rss_bytes": 1000000,
                   "ticks": 0, "prev_ticks": 0, "ours": True,
                   "shard": 16}
                  for i in range(438)],
        "backlog_bytes": 51978, "backlog_lines": 1,
        "last_push_ms": 3858, "push_fails": 0,
        "checkpoint_state": "done", "checkpoint_age_s": 216,
        "checkpoint_duration_s": 14,
        "disk_free_bytes": 91947184128, "tmp_bytes": 168628613,
        "cache_bytes": 12103680, "unavailable": {},
        "sampler_failures": []}
    line = mg.heartbeat_diag_line(sample)
    assert "verdict=memory-pressure" in line, line
    assert "ram_pct=89" in line and "our_count=438" in line, line
    healthy = dict(sample, ram_used_bytes=1073741824,
                   procs=sample["procs"][:32])
    line = mg.heartbeat_diag_line(healthy)
    assert "verdict=ok" in line, line
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    assert "- #422 " not in plan, "422 gap line still in PLAN"



# [utest->req~req-058~1]
def test_memory_guard_shard_bound_422_exact():
    # #422 follow-up, proof 52057864855 group2: guard tripped
    # REJECT mutmut-memory-guard ram_pct=33 our_count=136
    # count_bound=128 and killed shards 16,18,19,20,21,22
    # incomplete (17,23 terminal). Diag series proves this was
    # the same explosion, not a legitimate peak: group2
    # our_count 36 -> 96 in 60s (elapsed3241 -> 3301,
    # ram_pct 13 -> 25, our_rss 1.52GB -> 4.28GB, R:1 S:95),
    # then 136/33 at the 5s guard poll. Legitimate maxima:
    # our_count 55 / ram31 across both proofs, all groups
    # (~6-7 processes per shard tree: bash wrapper, mutmut
    # parent/workers, runner, pytest, test children; shipper,
    # checkpoint and diag run outside shard cwds and never
    # count). Aggregate 128 is already 2.3x legitimate peak
    # and ram85 stays; raising count past 136 would only
    # delay the ram85 trip on the way to 438/89. The gap:
    # at elapsed3301 (our96, ram25, one shard tree ~61) the
    # aggregate guard was silent and diag verdict=ok, and
    # the eventual REJECT named no culprit shard. Per-shard
    # bound 32 (~5x legitimate per-shard tree) trips the
    # exploding shard early and names it, same bounds in
    # diag verdict.
    wf = _wf("mutmut-parallel.yml")
    assert "MEM_GUARD_RAM_PCT_MAX=${MEM_GUARD_RAM_PCT_MAX:-85}" in wf
    assert "MEM_GUARD_OUR_COUNT_MAX=${MEM_GUARD_OUR_COUNT_MAX:-128}" in wf
    assert "MEM_GUARD_SHARD_COUNT_MAX=" \
        "${MEM_GUARD_SHARD_COUNT_MAX:-32}" in wf, \
        "test_memory_guard_shard_bound_422_exact: no " \
        "per-shard count bound in mutmut-parallel.yml (#422)"
    lines = wf.splitlines()
    start = next(i for i, l in enumerate(lines)
                 if "memory_guard() {" in l)
    end = next(i for i in range(start + 1, len(lines))
               if lines[i].strip() == "}")
    func = "\n".join(l[10:] if l.startswith(" " * 10) else l
                     for l in lines[start:end + 1])
    shards = list(range(16, 24))
    def run_case(ram_pct, counts):
        with tempfile.TemporaryDirectory() as td:
            proc = os.path.join(td, "proc")
            os.makedirs(proc)
            for s in shards:
                os.makedirs(os.path.join(td, f"s{s}"))
            os.makedirs(os.path.join(td, "ckpt"))
            total_kb = 16759398400 // 1024
            avail_kb = int(total_kb * (100 - ram_pct) / 100)
            open(os.path.join(proc, "meminfo"), "w").write(
                f"MemTotal: {total_kb} kB\n"
                f"MemAvailable: {avail_kb} kB\n")
            pid = 1000
            for s, n in zip(shards, counts):
                for _ in range(n):
                    pdir = os.path.join(proc, str(pid)); pid += 1
                    os.makedirs(pdir)
                    os.symlink(os.path.join(td, f"s{s}"),
                               os.path.join(pdir, "cwd"))
                    # shard tree processes carry the launch
                    # ownership marker (containment rc=2
                    # requires the marker-owned count)
                    open(os.path.join(pdir, "environ"),
                         "wb").write(
                        b"ENHANCED_SHARD_MARKER="
                        b"enh-52057864855-2-" +
                        str(s).encode() + b"\0")
            # auxiliaries outside shard cwds never count:
            # checkpoint git tree, shipper/diag workspace cwd
            for aux in ("ckpt", "."):
                for _ in range(10):
                    pdir = os.path.join(proc, str(pid)); pid += 1
                    os.makedirs(pdir)
                    os.symlink(os.path.join(td, aux),
                               os.path.join(pdir, "cwd"))
                    open(os.path.join(pdir, "environ"),
                         "wb").write(b"PATH=/usr/bin\0")
            script = (
                "SHARDS='%s'; SHARD_ROOT=%s; "
                "MEM_GUARD_PROC_ROOT=%s; "
                "GITHUB_RUN_ID=52057864855; GROUP=2\n%s\n"
                "memory_guard; echo rc=$?\n"
                % (" ".join(map(str, shards)), td, proc, func))
            r = subprocess.run(["bash", "-c", script],
                               capture_output=True, text=True,
                               timeout=60)
            return r.stdout + r.stderr
    # legitimate peak, both proofs: our55 ram31, no reject
    got = run_case(31, [7, 7, 7, 7, 7, 7, 7, 6])
    assert "REJECT" not in got and "rc=0" in got, got
    # per-shard boundary: worst shard at bound, no reject
    got = run_case(25, [32, 6, 6, 6, 6, 6, 6, 6])
    assert "REJECT" not in got and "rc=0" in got, got
    # aggregate boundary: our128 ram85 spread evenly, no
    # reject; our129 spread evenly trips aggregate alone
    got = run_case(85, [16, 16, 16, 16, 16, 16, 16, 16])
    assert "REJECT" not in got and "rc=0" in got, got
    got = run_case(25, [17, 16, 16, 16, 16, 16, 16, 16])
    assert "REJECT mutmut-memory-guard" in got and \
        "our_count=129" in got and "count_bound=128" in got and \
        "worst_count=17" in got and "rc=1" in got, got
    # observed explosion shape elapsed3301: our96 ram25 with
    # one shard tree 61 must reject by name naming the shard,
    # a minute before the aggregate 136/33 trip; aggregate
    # intact, so rc=2 per-shard containment class (#422
    # shard15 follow-up), not kill-all rc=1
    got = run_case(25, [61, 5, 5, 5, 5, 5, 5, 5])
    assert "REJECT mutmut-memory-guard" in got and \
        "ram_pct=25" in got and "our_count=96" in got and \
        "shard=16" in got and "worst_count=61" in got and \
        "shard_bound=32" in got and \
        "counts=16:61,17:5,18:5,19:5,20:5,21:5,22:5,23:5" \
        in got and "rc=2" in got, got
    # observed guard trip 136/33 names the exploding shard
    got = run_case(33, [101, 5, 5, 5, 5, 5, 5, 5])
    assert "REJECT mutmut-memory-guard" in got and \
        "our_count=136" in got and "count_bound=128" in got and \
        "shard=16" in got and "worst_count=101" in got and \
        "rc=1" in got, got
    # true explosion 438/89 (proof 52023241288) still rejects
    got = run_case(89, [403, 5, 5, 5, 5, 5, 5, 5])
    assert "REJECT mutmut-memory-guard" in got and \
        "ram_pct=89" in got and "our_count=438" in got and \
        "shard=16" in got and "rc=1" in got, got
    # diag verdict: same per-shard bound, never verdict=ok at
    # the elapsed3301 shape; legitimate peak stays ok
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import mutmut_grafana as mg
    def diag_line(ram_pct, counts):
        procs = []
        for s, n in zip(shards, counts):
            procs += [{"pid": 2000 + len(procs) + i,
                       "name": "python3", "state": "S",
                       "rss_bytes": 1000000, "ticks": 0,
                       "prev_ticks": 0, "ours": True,
                       "shard": s} for i in range(n)]
        sample = {
            "group": 2, "ts": 1700000000.0, "elapsed_s": 3301,
            "sampler_ms": 244, "prev_ts": 1700000000.0 - 60,
            "clk_tck": 100, "shards": [],
            "cpu": {"cpu0": [1000, 500]},
            "cpu_prev": {"cpu0": [0, 0]},
            "ram_used_bytes": int(16759398400 * ram_pct / 100),
            "ram_total_bytes": 16759398400,
            "swap_used_bytes": 0, "swap_total_bytes": 3221221376,
            "load1": 2.69, "load5": 2.8, "load15": 3.56,
            "procs": procs, "backlog_bytes": 51978,
            "backlog_lines": 1, "last_push_ms": 3858,
            "push_fails": 0, "checkpoint_state": "done",
            "checkpoint_age_s": 283, "checkpoint_duration_s": 14,
            "disk_free_bytes": 91947184128, "tmp_bytes": 168628613,
            "cache_bytes": 12103680, "unavailable": {},
            "sampler_failures": []}
        return mg.heartbeat_diag_line(sample)
    line = diag_line(25, [61, 5, 5, 5, 5, 5, 5, 5])
    assert "verdict=memory-pressure" in line, line
    assert "our_count=96" in line, line
    line = diag_line(31, [7, 7, 7, 7, 7, 7, 7, 6])
    assert "verdict=ok" in line, line
    line = diag_line(25, [32, 6, 6, 6, 6, 6, 6, 6])
    assert "verdict=ok" in line, line
    line = diag_line(25, [33, 6, 6, 6, 6, 6, 6, 6])
    assert "verdict=memory-pressure" in line, line
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    assert "52057864855" in plan and \
        "per-shard bound 32" in plan, \
        "422 shard-bound follow-up missing from PLAN"


# [utest->req~req-058~1]
def test_memory_guard_shard_containment_422_exact():
    # #422 proof 52176997157 group1: REJECT shard=15
    # worst_count=34 shard_bound=32 our=47/128 ram=38/85 at
    # elapsed~6940 killed all 8 shards (9/12 terminal, partial
    # k2293 surv80). Grafana diag for the group: median
    # our_count=20, max=28, max ram=36 -- legitimate enhanced
    # tree is shell+engine+one fork child (~2-3/shard), so 34
    # in one shard is orphan/spawn accumulation, not a
    # legitimate fork-worker count, and bound 32 stays. The
    # flaw is the response: a per-shard-only trip (aggregate
    # ram85/count128 intact) must contain only the culprit
    # shard (group kill + ownership-marker orphan sweep,
    # named REJECT, checkpoint, healthy shards continue to
    # terminal, final rc nonzero), never kill the group.
    # Aggregate trips keep the kill-all path unchanged.
    wf = _wf("mutmut-parallel.yml")
    lines = wf.splitlines()
    def extract(name):
        start = next((i for i, l in enumerate(lines)
                      if name + "() {" in l), None)
        assert start is not None, (
            "test_memory_guard_shard_containment_422_exact: "
            f"no {name} in mutmut-parallel.yml (#422)")
        end = next(i for i in range(start + 1, len(lines))
                   if lines[i].strip() == "}")
        return "\n".join(
            l[10:] if l.startswith(" " * 10) else l
            for l in lines[start:end + 1])
    guard = extract("memory_guard")
    contain = extract("contain_shard")
    # launch publishes the ownership marker the sweep uses
    assert 'ENHANCED_SHARD_MARKER="enh-$GITHUB_RUN_ID-' \
        '$GROUP-$shard"' in wf
    shards = list(range(8, 16))
    def run_case(ram_pct, counts, unrelated=None, moved=None):
        # counts are marker-owned shard processes in the shard
        # cwd; unrelated adds unmarked same-cwd processes and
        # moved adds marker-owned processes whose cwd left the
        # shard dir (cubic: cwd alone must neither falsely
        # name a culprit nor hide a marker-owned orphan)
        with tempfile.TemporaryDirectory() as td:
            proc = os.path.join(td, "proc")
            os.makedirs(proc)
            for s in shards:
                os.makedirs(os.path.join(td, f"s{s}"))
            total_kb = 16759398400 // 1024
            avail_kb = int(total_kb * (100 - ram_pct) / 100)
            open(os.path.join(proc, "meminfo"), "w").write(
                f"MemTotal: {total_kb} kB\n"
                f"MemAvailable: {avail_kb} kB\n")
            pid = 1000
            def add(cwd, marker_shard=None):
                nonlocal pid
                pdir = os.path.join(proc, str(pid)); pid += 1
                os.makedirs(pdir)
                os.symlink(cwd, os.path.join(pdir, "cwd"))
                env = b"PATH=/usr/bin\0"
                if marker_shard is not None:
                    env += (b"ENHANCED_SHARD_MARKER="
                            b"enh-52176997157-1-" +
                            str(marker_shard).encode() + b"\0")
                open(os.path.join(pdir, "environ"), "wb").write(env)
            for s, n in zip(shards, counts):
                for _ in range(n):
                    add(os.path.join(td, f"s{s}"), s)
            for s, n in (unrelated or {}).items():
                for _ in range(n):
                    add(os.path.join(td, f"s{s}"))
            for s, n in (moved or {}).items():
                for _ in range(n):
                    add(td, s)
            script = (
                "SHARDS='%s'; SHARD_ROOT=%s; "
                "MEM_GUARD_PROC_ROOT=%s; "
                "GITHUB_RUN_ID=52176997157; GROUP=1\n%s\n"
                "memory_guard; echo rc=$? culprit=$mg_culprit\n"
                % (" ".join(map(str, shards)), td, proc, guard))
            r = subprocess.run(["bash", "-c", script],
                               capture_output=True, text=True,
                               timeout=60)
            return r.stdout + r.stderr
    # exact proof shape: per-shard only -> rc=2, culprit named
    got = run_case(38, [2, 2, 2, 2, 2, 2, 1, 34])
    assert "REJECT mutmut-memory-guard" in got and \
        "shard=15" in got and "worst_count=34" in got and \
        "our_count=47" in got and "rc=2" in got and \
        "culprit=15" in got, got
    # aggregate count trip stays rc=1 kill-all class
    got = run_case(25, [17, 16, 16, 16, 16, 16, 16, 16])
    assert "our_count=129" in got and "rc=1" in got, got
    # aggregate ram trip stays rc=1 even with a culprit shard
    got = run_case(89, [40, 2, 2, 2, 2, 2, 2, 2])
    assert "ram_pct=89" in got and "rc=1" in got, got
    # legitimate enhanced peak: no reject
    got = run_case(36, [4, 4, 4, 4, 3, 3, 3, 3])
    assert "REJECT" not in got and "rc=0" in got, got
    # cubic: an unmarked same-cwd pile-up past the shard
    # bound must not falsely name that shard for containment;
    # owned count stays legitimate, so the trip stays on the
    # aggregate kill-all class (rc=1), never rc=2
    got = run_case(38, [2, 2, 2, 2, 2, 2, 2, 2],
                   unrelated={15: 34})
    assert "worst_count=36" in got and \
        "owned_worst_count=2" in got and "rc=1" in got, (
        "test_memory_guard_shard_containment_422_exact: "
        f"unrelated same-cwd pile-up not kill-all class: {got}")
    # cubic: marker-owned orphans that changed cwd out of
    # the shard dir still count toward the per-shard bound
    got = run_case(38, [2, 2, 2, 2, 2, 2, 2, 2],
                   moved={15: 34})
    assert "owned_worst_count=36" in got and \
        "rc=2" in got and "culprit=15" in got, (
        "test_memory_guard_shard_containment_422_exact: "
        f"moved marker-owned orphans missed: {got}")
    # wait loop, executable (cubic): drive the exact
    # memory_guard branch extracted from the workflow
    # through two loop iterations with stubbed containment
    # and checkpoint; rc=2 contains only the culprit, marks
    # it done, checkpoints, the healthy shard stays alive
    # and the loop iterates again; the extracted final
    # guard_contained block forces rc nonzero
    branch_start = next(
        i for i, l in enumerate(lines)
        if "memory_guard; mg_rc=$?" in l)
    branch_end = next(
        i for i in range(branch_start, len(lines))
        if lines[i].strip().endswith("exit 1; fi"))
    branch = "\n".join(
        l[12:] if l.startswith(" " * 12) else l
        for l in lines[branch_start:branch_end + 1])
    final_line = next(
        l.strip() for l in lines
        if 'guard_contained" ] && [ $rc -eq 0 ]' in l)
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "s15"))
        culprit = subprocess.Popen(
            [sys.executable, "-c", "import time;time.sleep(30)"],
            start_new_session=True)
        healthy = subprocess.Popen(
            [sys.executable, "-c", "import time;time.sleep(30)"],
            start_new_session=True)
        try:
            harness = (
                f"cd {td}\n"
                "mg_calls=0; ckpt_calls=0; contained=\"\"\n"
                "memory_guard() { mg_calls=$((mg_calls+1)); "
                "if [ $mg_calls -eq 1 ]; then mg_culprit=15; "
                "return 2; fi; mg_culprit=\"\"; return 0; }\n"
                f"contain_shard() {{ contained=\"$1:$2\"; "
                f"kill -KILL -$2 2>/dev/null; return 0; }}\n"
                "checkpoint_async() { "
                "ckpt_calls=$((ckpt_calls+1)); return 0; }\n"
                "checkpoint_wait() { return 0; }\n"
                "checkpoint_all() { return 0; }\n"
                "shipper_stop() { return 0; }\n"
                "progress_body() { return 0; }\n"
                "ship_patch() { return 0; }\n"
                "PATCH_TIMEOUT_S=5; GITHUB_REPOSITORY=x/y; "
                "cid=1; pids=\"\"; shard_done=\"\"; "
                "guard_contained=\"\"\n"
                "declare -A shard_pid=(); "
                f"shard_pid[15]={culprit.pid}; "
                f"shard_pid[14]={healthy.pid}\n"
                "for iter in 1 2; do\n" + branch + "\ndone\n"
                "rc=0\n" + final_line + "\n"
                "echo \"mg_calls=$mg_calls ckpt=$ckpt_calls "
                "contained=$contained done=[$shard_done] "
                "guard=[$guard_contained] final_rc=$rc\"\n")
            # the branch appends to /tmp/s15/out in the real
            # workflow; point that at the fixture dir so the
            # test never touches a live shard out file
            harness = harness.replace(
                '"/tmp/s$mg_culprit/out"',
                f'"{td}/s$mg_culprit/out"')
            r = subprocess.run(["bash", "-c", harness],
                               capture_output=True, text=True,
                               timeout=60)
            got = r.stdout + r.stderr
            assert "mg_calls=2" in got and "ckpt=1" in got and \
                f"contained=15:{culprit.pid}" in got and \
                "done=[ 15]" in got and "guard=[ 15]" in got and \
                "final_rc=1" in got, (
                "test_memory_guard_shard_containment_422_exact: "
                f"wait-loop branch fixture failed: {got}")
            assert culprit.wait(timeout=5) is not None
            assert healthy.poll() is None, \
                "healthy shard killed by wait-loop branch"
        finally:
            for p in (culprit, healthy):
                try:
                    p.kill(); p.wait(timeout=5)
                except Exception:
                    pass
    # executable containment: culprit session + detached
    # marker-owned orphan that changed cwd out of the shard
    # dir die (cubic: sweep by ownership marker alone);
    # unrelated same-cwd and healthy-shard processes survive
    with tempfile.TemporaryDirectory() as td:
        for s in (14, 15):
            os.makedirs(os.path.join(td, f"s{s}"))
        marker = "enh-52176997157-1-15"
        env = dict(os.environ, ENHANCED_SHARD_MARKER=marker)
        culprit = subprocess.Popen(
            [sys.executable, "-c",
             "import subprocess,sys,time;"
             "subprocess.Popen([sys.executable,'-c',"
             "'import os,time;os.chdir(\"..\");"
             "time.sleep(30)'],"
             "start_new_session=True);time.sleep(30)"],
            cwd=os.path.join(td, "s15"), env=env,
            start_new_session=True)
        clean = {k: v for k, v in os.environ.items()
                 if k != "ENHANCED_SHARD_MARKER"}
        unrelated = subprocess.Popen(
            [sys.executable, "-c", "import time;time.sleep(30)"],
            cwd=os.path.join(td, "s15"), env=clean,
            start_new_session=True)
        healthy = subprocess.Popen(
            [sys.executable, "-c", "import time;time.sleep(30)"],
            cwd=os.path.join(td, "s14"), env=dict(
                clean, ENHANCED_SHARD_MARKER="enh-52176997157-1-14"),
            start_new_session=True)
        try:
            import time as _t; _t.sleep(1.0)
            script = (
                f"SHARD_ROOT={td}; GITHUB_RUN_ID=52176997157; "
                f"GROUP=1\n{contain}\n"
                f"contain_shard 15 {culprit.pid}; echo rc=$?\n")
            r = subprocess.run(["bash", "-c", script],
                               capture_output=True, text=True,
                               timeout=60)
            got = r.stdout + r.stderr
            assert "memory-guard-contained shard=15" in got and \
                "rc=0" in got, got
            assert culprit.wait(timeout=5) is not None
            _t.sleep(0.5)
            left = []
            for e in os.listdir("/proc"):
                if not e.isdigit():
                    continue
                try:
                    if b"ENHANCED_SHARD_MARKER=" + \
                            marker.encode() in open(
                                f"/proc/{e}/environ", "rb").read(
                            ).split(b"\0"):
                        left.append(int(e))
                except OSError:
                    pass
            assert left == [], left
            assert unrelated.poll() is None, "unrelated killed"
            assert healthy.poll() is None, "healthy shard killed"
        finally:
            for p in (culprit, unrelated, healthy):
                try:
                    p.kill(); p.wait(timeout=5)
                except Exception:
                    pass
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    assert "52176997157" in plan and \
        "per-shard containment" in plan, \
        "422 shard-containment follow-up missing from PLAN"


# [utest->req~req-058~1]
def test_memory_guard_yaml_dispatch_422_exact():
    # #422 follow-up: the memory-guard embedded python sat at
    # column 0 inside the run: | block scalar, so the workflow
    # YAML was invalid on main, GitHub dropped workflow_dispatch
    # (dispatch 422, workflow name became its path) and static
    # text tests still passed. Every workflow file: non-empty
    # lines are top-level keys/comments or indented; embedded
    # code inside a block scalar must carry the block indent.
    import glob as _glob
    import re as _re
    bad = []
    for path in sorted(_glob.glob(os.path.join(
            ROOT, ".github", "workflows", "*.yml"))):
        for i, line in enumerate(open(path), 1):
            if not line.strip() or line.startswith("#"):
                continue
            if line[0].isspace():
                continue
            if _re.match(r"^[A-Za-z_][\w-]*:", line):
                continue
            bad.append(f"{os.path.basename(path)}:{i}:{line.strip()}")
    assert not bad, \
        "test_memory_guard_yaml_dispatch_422_exact: " \
        f"column-0 non-key lines break workflow YAML: {bad}"
    wf = _wf("mutmut-parallel.yml")
    assert "\n  workflow_dispatch:\n" in wf, \
        "test_memory_guard_yaml_dispatch_422_exact: " \
        "workflow_dispatch trigger missing"
    # embedded sampler lines carry the 10-space block indent so
    # YAML strips it and shell/python see the original program
    for needle in ("          import os\n",
                   "          print(ram, sum(counts.values()), "
                   "worst, counts[worst],\n",
                   "          ' 2>/dev/null) || mg_out=\"\"\n"):
        assert needle in wf, needle
    # required CI gate and mutmut baseline pin PyYAML so the
    # real parse below runs there (cubic P2 on PR #427); other
    # runners without it still get the structural gate above
    for wf_name in ("ci.yml", "mutmut-parallel.yml"):
        assert '"PyYAML==6.0.2"' in _wf(wf_name), wf_name
    try:
        import yaml as _yaml
    except ImportError:
        _yaml = None
    if _yaml is not None:
        for path in sorted(_glob.glob(os.path.join(
                ROOT, ".github", "workflows", "*.yml"))):
            doc = _yaml.safe_load(open(path))
            assert isinstance(doc, dict) and "jobs" in doc, path
        doc = _yaml.safe_load(wf)
        triggers = doc.get(True) or doc.get("on") or {}
        assert "workflow_dispatch" in triggers, triggers

# Proof 52023241288 survivor kills (main a51777bb).
# [utest->req~req-058~1]
def test_kill_207_proof52023241288_other_watchdog_exact():
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import mutmut_silence_watchdog as wd
    assert wd.LOKI == ("https://pinkimpatiens2422.grafana.net/api/"
                       "datasources/proxy/uid/grafanacloud-logs/"
                       "loki/api/v1/query_range")
    seen = {}
    real_curl = wd.curl_json
    real_key = wd.KEY_FILE
    with tempfile.TemporaryDirectory() as td:
        key = os.path.join(td, "key")
        with open(key, "w") as fh:
            fh.write("secret\n")
        wd.KEY_FILE = key
        def fake_curl(args):
            seen["args"] = args
            return {"status": "success",
                    "data": {"result": [{"values": [["1700000000000000000", "x"]]}]}}
        wd.curl_json = fake_curl
        try:
            got = wd.newest_line_ts("42-1", "0", 1700000100.0)
        finally:
            wd.curl_json = real_curl
            wd.KEY_FILE = real_key
    assert got == 1700000000.0, got
    args = seen["args"]
    assert args[0] == "-H" and args[2] == "-G", args
    assert args[3] == wd.LOKI, args
    assert args[4] == "--data-urlencode", args
    assert args[6] == "--data-urlencode", args
    assert args[7] == f"start={int(1700000100.0 - 7200) * 10**9}", args
    assert args[10] == "--data-urlencode", args
    assert args[11] == "limit=1", args
    assert args[12] == "--data-urlencode", args
    assert args[13] == "direction=backward", args
    # NOT_IN_PROGRESS verdict dict exact
    now = 1700000000.0
    out, code = wd.check("42", 120, now,
                         fetch=lambda run: (200, {"jobs": []}),
                         cache_path=os.path.join(
                             tempfile.mkdtemp(), "jobs.body"))
    assert code == 0
    assert out == {"verdict": "NOT_IN_PROGRESS", "run": "42",
                   "at": wd.iso(now)}, out
    # label carries run_attempt exact (default 1)
    labels = []
    real_newest = wd.newest_line_ts
    wd.newest_line_ts = lambda label, group, now: (
        labels.append(label), now)[1]
    try:
        jobs = [{"name": "mutmut (0, x)", "status": "in_progress",
                 "started_at": "2023-11-14T22:00:00Z"}]
        out, code = wd.check(
            "42", 120, now, fetch=lambda run: (200, {"jobs": jobs}),
            cache_path=os.path.join(tempfile.mkdtemp(), "jobs.body"))
        assert labels == ["42-1"], labels
        jobs[0]["run_attempt"] = 3
        labels.clear()
        out, code = wd.check(
            "42", 120, now, fetch=lambda run: (200, {"jobs": jobs}),
            cache_path=os.path.join(tempfile.mkdtemp(), "jobs.body"))
        assert labels == ["42-3"], labels
    finally:
        wd.newest_line_ts = real_newest

# [utest->req~req-058~1]
def test_kill_207_proof52023241288_other_coverage_runner():
    sys.path.insert(0, os.path.join(ROOT, "clean"))
    import coverage_gate as cg
    item = cg.RUNTIME_ITEMS[0]
    line, reject = cg.runtime_verdict({item: {"run": 0, "head": "abc"}})
    assert line == (f"RUNTIME-COVERAGE 1/{len(cg.RUNTIME_ITEMS)} "
                    "threshold=90%"), line
    assert reject == (f"REJECT runtime-coverage-evidence-invalid "
                      f"item={item}"), reject
    line, reject = cg.runtime_verdict(
        {item: {"run": 1, "head": "abcdef1"}}, verified=({}, {}))
    assert line == (f"RUNTIME-COVERAGE 1/{len(cg.RUNTIME_ITEMS)} "
                    "threshold=90%"), line
    assert reject == (f"REJECT runtime-evidence-run-missing "
                      f"item={item} run=1"), reject
    # runner preexec unblocks SIGTERM/SIGINT in the child
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import mutmut_runner as runner
    import signal as _signal
    seen = {}
    class FakePopen:
        pid = 999999
        def wait(self, timeout=None):
            return 0
    real_popen = runner.subprocess.Popen
    def fake_popen(argv, **kw):
        seen.update(kw)
        return FakePopen()
    runner.subprocess.Popen = fake_popen
    try:
        assert runner.main([]) == 0
    finally:
        runner.subprocess.Popen = real_popen
    assert seen["start_new_session"] is True, seen
    old_mask = _signal.pthread_sigmask(
        _signal.SIG_BLOCK, {_signal.SIGTERM, _signal.SIGINT})
    try:
        seen["preexec_fn"]()
        mask = _signal.pthread_sigmask(_signal.SIG_BLOCK, set())
        assert _signal.SIGTERM not in mask, mask
        assert _signal.SIGINT not in mask, mask
    finally:
        _signal.pthread_sigmask(_signal.SIG_SETMASK, old_mask)


# [demonstration: req-056]
# [utest->req~req-058~1]
def test_enhanced_python_mutant_engine_exact():
    # Enhanced Python mutant execution (Muhammad 2026-12-27):
    # fork-worker after pytest import, cheapest-test-first,
    # held AST. Identity gates must red on planted defects.
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "mutmut_runner_enh", os.path.join(ROOT, "tools/mutmut_runner.py"))
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)
    # cheapest-test-first: measured cost, stable ties, unknown last
    costs = {"t::slow": 9.0, "t::fast": 0.1, "t::mid": 1.0}
    assert mr.order_tests(
        ["t::slow", "t::unknown", "t::fast", "t::mid"], costs) == \
        ["t::fast", "t::mid", "t::slow", "t::unknown"]
    mr.check_order(["t::fast", "t::mid", "t::slow"], costs)
    try:
        mr.check_order(["t::slow", "t::fast"], costs)
        raise AssertionError("expensive-first accepted")
    except RuntimeError as e:
        assert str(e).startswith("REJECT enhanced-order"), e
    # verdict identity mapping exact (mutmut 2.5.1 run_mutation)
    assert mr.verdict(True, 999.0, 10.0) == "bad_survived"
    assert mr.verdict(False, 20.0, 10.0) == "ok_killed"
    assert mr.verdict(False, 20.01, 10.0) == "ok_suspicious"
    assert mr.verdict(False, 0.1, 10.0) == "ok_killed"
    # identity gate reds on a planted verdict flip / id shift
    rows = [("f.py", 3, 0, "x = 1", "aa"), ("f.py", 4, 0, "y = 2", "bb")]
    h = mr.enumeration_hash(rows)
    mr.check_identity("verdict", h, h)
    flipped = [("f.py", 3, 0, "x = 1", "aa"),
               ("f.py", 4, 0, "y = 2", "cc")]
    assert mr.enumeration_hash(flipped) != h
    shifted = [("f.py", 3, 1, "x = 1", "aa"), ("f.py", 4, 0, "y = 2", "bb")]
    assert mr.enumeration_hash(shifted) != h
    try:
        mr.check_identity("verdict", h, mr.enumeration_hash(flipped))
        raise AssertionError("verdict flip accepted")
    except RuntimeError as e:
        assert str(e).startswith("REJECT enhanced-verdict-identity"), e
    # unreaped-exited-children bound reds on accumulation
    # (waitpid WNOHANG counts exited, not live, children)
    mr.check_unreaped(1)
    try:
        mr.check_unreaped(2)
        raise AssertionError("unreaped accumulation accepted")
    except RuntimeError as e:
        assert str(e).startswith(
            "REJECT enhanced-unreaped-children"), e
    # held AST: capture identity vs mutmut enumeration + diffs exact
    import mutmut
    src = ("def f(a, b):\n    x = a + b\n    if x > 1 and a:\n"
           "        return 'yes'\n    return None\n")
    ctx = mutmut.Context(mutation_id=mutmut.ALL, filename="f.py",
                         dict_synonyms=[], config=None, source=src,
                         index=0)
    ids = mutmut.list_mutations(ctx)
    tree, sites = mr.capture_sites("f.py", src)
    assert [(s[0], s[1], s[2]) for s in sites] == \
        [(m.line_number, m.index, m.line) for m in ids], (sites, ids)
    for m, site in zip(ids, sites):
        mctx = mutmut.Context(
            mutation_id=mutmut.RelativeMutationID(
                line=m.line, index=m.index, line_number=m.line_number),
            filename="f.py", dict_synonyms=[], config=None,
            source=src, index=0)
        mutated, _n = mutmut.mutate(mctx)
        assert mr.mutated_source(tree, site) == mutated, m
    assert tree.get_code() == src  # every mutation reverted exact
    # fork worker: rc + durations returned, timeout and crash named
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "test_fix.py"), "w").write(
            "import time\n"
            "def test_fast():\n    assert True\n"
            "def test_slow():\n    time.sleep(0.05)\n")
        saved = os.getcwd()
        os.chdir(td)
        try:
            rc, durations, elapsed = mr.run_tests_forked(
                ["test_fix.py::test_slow", "test_fix.py::test_fast"],
                timeout_s=30.0, cap_s=30.0)
        finally:
            os.chdir(saved)
        assert rc == 0 and elapsed > 0, (rc, elapsed)
        assert durations["test_fix.py::test_slow"] >= \
            durations["test_fix.py::test_fast"], durations
        open(os.path.join(td, "test_hang.py"), "w").write(
            "import time\ndef test_hang():\n    time.sleep(30)\n")
        os.chdir(td)
        try:
            try:
                mr.run_tests_forked(["test_hang.py::test_hang"],
                                    timeout_s=0.3, cap_s=30.0)
                raise AssertionError("hang accepted")
            except mr.EnhancedTimeout as e:
                assert "enhanced-timeout" in str(e), e
            open(os.path.join(td, "test_crash.py"), "w").write(
                "import os\ndef test_crash():\n    os.abort()\n")
            try:
                mr.run_tests_forked(["test_crash.py::test_crash"],
                                    timeout_s=30.0, cap_s=30.0)
                raise AssertionError("crash accepted")
            except RuntimeError as e:
                assert str(e).startswith(
                    "REJECT enhanced-worker-crash"), e
        finally:
            os.chdir(saved)
    # end-to-end fixture: cache rows/statuses exact, file restored
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "target.py"), "w").write(
            "def add(a, b):\n    return a + b\n"
            "def equiv():\n    return 1\n")
        open(os.path.join(td, "test_target.py"), "w").write(
            "import target\n"
            "def test_add():\n    assert target.add(2, 3) == 5\n"
            "def test_equiv():\n    target.equiv()\n")
        import contextlib, io
        # an exited-but-unreaped child is counted/reaped by
        # the per-mutant waitpid bound, never mistaken live
        zombie = subprocess.Popen(
            [sys.executable, "-c", "pass"])
        import time as _zt; _zt.sleep(0.5)
        buf = io.StringIO(); saved = os.getcwd(); os.chdir(td)
        try:
            with contextlib.redirect_stdout(buf):
                rc_main = mr.main(
                    ["--enhanced", "--paths-to-mutate", "target.py",
                     "--tests-dir", ".", "--test-files", "test_target.py",
                     "--baseline-s", "10"])
        finally:
            os.chdir(saved)
        assert zombie.poll() is not None
        out_main = buf.getvalue()
        assert "enhanced-enumeration" in out_main, out_main
        con = sqlite3.connect(os.path.join(td, ".mutmut-cache"))
        rows = con.execute(
            "SELECT status, COUNT(*) FROM Mutant GROUP BY status"
        ).fetchall()
        con.close()
        counts = dict(rows)
        assert counts.get("untested", 0) == 0, counts
        assert counts.get("ok_killed", 0) >= 1, counts
        assert counts.get("bad_survived", 0) >= 1, counts
        assert open(os.path.join(td, "target.py")).read().startswith(
            "def add"), "target not restored"
        assert rc_main == 2, (rc_main, out_main)
    # capture branches: decorator/annassign/return-annotation/
    # dunder/import/__import__ identity vs mutmut exact
    src2 = ("import os\n__all__ = ['f']\n"
            "def deco(fn):\n    return fn\n"
            "@deco\ndef f(a: int) -> int:\n"
            "    x: int = a + 1\n    y = __import__('os')\n"
            "    return x\n")
    ctx2 = mutmut.Context(mutation_id=mutmut.ALL, filename="g.py",
                          dict_synonyms=[], config=None, source=src2,
                          index=0)
    ids2 = mutmut.list_mutations(ctx2)
    tree2, sites2 = mr.capture_sites("g.py", src2)
    assert [(s[0], s[1]) for s in sites2] == \
        [(m.line_number, m.index) for m in ids2]
    for m, site in zip(ids2, sites2):
        mctx = mutmut.Context(
            mutation_id=mutmut.RelativeMutationID(
                line=m.line, index=m.index,
                line_number=m.line_number),
            filename="g.py", dict_synonyms=[], config=None,
            source=src2, index=0)
        assert mr.mutated_source(tree2, site) == \
            mutmut.mutate(mctx)[0], m
    # sweep deadline rejects by name on a fake proc root; the
    # fake orphan carries this shard's ownership marker, an
    # unmarked same-cwd process is not shard-owned (below)
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "proc", "999999"))
        os.symlink(td, os.path.join(td, "proc", "999999", "cwd"))
        open(os.path.join(td, "proc", "999999", "environ"),
             "wb").write(b"ENHANCED_SHARD_MARKER=" +
                         mr._ensure_shard_marker().encode() + b"\0")
        try:
            mr.sweep_orphans(td, proc_root=os.path.join(td, "proc"),
                             deadline_s=0.2)
            raise AssertionError("dirty sweep accepted")
        except RuntimeError as e:
            assert str(e).startswith(
                "REJECT enhanced-orphan-sweep"), e
    # unrelated same-cwd process survives the sweep: ownership
    # is the inherited shard marker / worker session, never
    # cwd alone (CodeRabbit #433 architecture)
    with tempfile.TemporaryDirectory() as td:
        clean_env = {k: v for k, v in os.environ.items()
                     if k != "ENHANCED_SHARD_MARKER"}
        unrelated = subprocess.Popen(
            [sys.executable, "-c",
             "import time; print('ready', flush=True);"
             "time.sleep(30)"],
            cwd=td, env=clean_env, stdout=subprocess.PIPE,
            start_new_session=True)
        owned_env = dict(clean_env)
        owned_env["ENHANCED_SHARD_MARKER"] = \
            mr._ensure_shard_marker()
        owned = subprocess.Popen(
            [sys.executable, "-c",
             "import time; print('ready', flush=True);"
             "time.sleep(30)"],
            cwd=td, env=owned_env, stdout=subprocess.PIPE,
            start_new_session=True)
        assert unrelated.stdout.readline().strip() == b"ready"
        assert owned.stdout.readline().strip() == b"ready"
        try:
            killed = mr.sweep_orphans(td)
            assert owned.pid in killed, killed
            assert unrelated.pid not in killed, killed
            assert unrelated.poll() is None, "unrelated killed"
            assert owned.wait(timeout=5) is not None
        finally:
            unrelated.kill(); unrelated.wait()
            owned.kill()
    # runner cap expiry maps to killed (not timeout verdict)
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "test_hang2.py"), "w").write(
            "import time\ndef test_hang2():\n    time.sleep(30)\n")
        saved = os.getcwd(); os.chdir(td)
        try:
            rc, _d, _e = mr.run_tests_forked(
                ["test_hang2.py::test_hang2"], timeout_s=30.0,
                cap_s=0.3)
        finally:
            os.chdir(saved)
        assert rc == 1, rc
    # timeout sweep names orphans left by the hanging mutant
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "spawner.py"), "w").write(
            "import os, time\n"
            "open('spawner.pid', 'w').write(str(os.getpid()))\n"
            "time.sleep(30)\n")
        open(os.path.join(td, "test_hang3.py"), "w").write(
            "import subprocess, sys, time\n"
            "def test_hang3():\n"
            "    subprocess.Popen([sys.executable, 'spawner.py'],"
            " start_new_session=True)\n"
            "    time.sleep(30)\n")
        saved = os.getcwd(); os.chdir(td)
        try:
            import contextlib, io
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    mr.run_tests_forked(
                        ["test_hang3.py::test_hang3"],
                        timeout_s=1.0, cap_s=10.0)
                raise AssertionError("hang accepted")
            except mr.EnhancedTimeout:
                pass
            assert "after=timeout" in buf.getvalue(), \
                buf.getvalue()
            # the orphan itself is gone, not only the log phrase
            spawner_pid = int(open(os.path.join(
                td, "spawner.pid")).read())
            try:
                os.kill(spawner_pid, 0)
                raise AssertionError(
                    f"timeout orphan {spawner_pid} still alive")
            except ProcessLookupError:
                pass
        finally:
            os.chdir(saved)
    # arg rejects named
    assert mr.main(["--enhanced", "--bogus"]) == 1
    assert mr.main(["--enhanced"]) == 1
    assert mr.main(["--enhanced", "--paths-to-mutate"]) == 1
    assert mr.main(["--enhanced", "--baseline-s", "x",
                    "--paths-to-mutate", "t.py"]) == 1
    # non-finite / non-positive baseline rejects by name before
    # any work (nan would reach select with a NaN timeout)
    for bad_baseline in ("nan", "inf", "-inf", "0", "-1"):
        import contextlib, io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_bad = mr.main(
                ["--enhanced", "--baseline-s", bad_baseline,
                 "--paths-to-mutate", "t.py"])
        assert rc_bad == 1, bad_baseline
        assert "REJECT enhanced-arg baseline-s" in \
            buf.getvalue(), (bad_baseline, buf.getvalue())
    # dependency install precedes every fixture command in the
    # audit + generated handoff workflows: coverage_gate runs
    # this test, which imports mutmut/pytest (CodeRabbit #433);
    # #475 dedup: coverage_gate is the sole suite runner there,
    # test_seq_lock the one excluded-test one-liner after it
    for wf_name in ("clean-audit.yml", "runner-handoff-120.yml"):
        wf_text = open(os.path.join(
            ROOT, ".github", "workflows", wf_name)).read()
        assert wf_text.index("pip install") < wf_text.index(
            "clean/coverage_gate.py"), wf_name
        assert wf_text.index("clean/coverage_gate.py") < \
            wf_text.index("test_log_agent.test_seq_lock()"), wf_name
        fixtures = wf_text.split("- name: fixtures\n", 1)[1] \
            .split("\n      - name:", 1)[0]
        for suite in ("clean/test_log_agent.py",
                      "tools/test_mutmut_parallel_plan.py",
                      "tools/test_mutmut_grafana.py",
                      "tools/test_governance_gate.py",
                      "tools/test_tools.py"):
            assert f"python3 {suite} 2>&1" not in fixtures, \
                (wf_name, suite)
    assert mr.main(["--enhanced", "--paths-to-mutate", "t.py",
                    "--config", "no-such-config.py"]) == 1
    assert mr.main(["--verdict-identity-gate", "x"]) == 1
    # coverage selection + shard skip + rerun-all + cached rerun
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "target.py"), "w").write(
            "def add(a, b):\n    return a + b\n"
            "def equiv():\n    return 1\n")
        open(os.path.join(td, "test_target.py"), "w").write(
            "import target\n"
            "def test_add():\n    assert target.add(2, 3) == 5\n"
            "def test_equiv():\n    target.equiv()\n")
        cfg = open(os.path.join(ROOT, "mutmut_config.py")).read()
        cfg = cfg.replace(
            'TEST_FILES = (\n    "clean/test_log_agent.py",',
            'TEST_FILES = (\n    "test_target.py",')
        open(os.path.join(td, "fixture_config.py"), "w").write(cfg)
        import mutmut as _mm
        real_read = _mm.read_coverage_data
        _mm.read_coverage_data = lambda: {
            os.path.join(td, "target.py"): {
                2: ["test_target.py::test_add|run"],
                4: ["test_target.py::test_equiv|run"]}}
        os.makedirs(os.path.join(td, "sub", "sub2"))
        os.makedirs(os.path.join(td, "__pycache__"))
        open(os.path.join(td, "__pycache__", "stale.pyc"),
             "w").write("stale")
        saved = os.getcwd(); saved_shard = os.environ.get(
            "MUTMUT_SHARD")
        os.chdir(td); os.environ["MUTMUT_SHARD"] = "1/2"
        try:
            import contextlib, io
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc1 = mr.main(
                    ["--enhanced", "--paths-to-mutate", "target.py",
                     "--tests-dir", ".", "--test-files",
                     "test_target.py", "--use-coverage",
                     "--rerun-all", "--config", "fixture_config.py"])
            out1 = buf.getvalue()
            open(os.path.join(td, ".enhanced-costs.json"),
                 "w").write("{corrupt")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc2 = mr.main(
                    ["--enhanced", "--paths-to-mutate", "target.py",
                     "--tests-dir", ".", "--test-files",
                     "test_target.py", "--use-coverage",
                     "--rerun-all", "--config", "fixture_config.py"])
            out2 = buf.getvalue()
        finally:
            os.chdir(saved)
            _mm.read_coverage_data = real_read
            if saved_shard is None:
                os.environ.pop("MUTMUT_SHARD", None)
            else:
                os.environ["MUTMUT_SHARD"] = saved_shard
        assert "enhanced-enumeration" in out1, out1
        assert "enhanced-baseline cached" in out2, out2
        assert "costs=0" in out2, out2
        assert rc1 == rc2, (rc1, rc2, out1, out2)
    # baseline failure rejects by name
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "target.py"), "w").write(
            "def add(a, b):\n    return a + b\n")
        open(os.path.join(td, "test_target.py"), "w").write(
            "import os\ndef test_bad():\n"
            "    os.write(2, ('y' * 9000 + "
            "os.environ['FAKE_API_TOKEN']).encode())\n"
            "    assert False\n")
        saved = os.getcwd(); os.chdir(td)
        os.environ["FAKE_API_TOKEN"] = "sekritvalue123"
        try:
            import contextlib, io
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_bad = mr.main(
                    ["--enhanced", "--paths-to-mutate", "target.py",
                     "--tests-dir", ".", "--test-files",
                     "test_target.py"])
        finally:
            os.chdir(saved)
        assert rc_bad == 1, buf.getvalue()
        assert "REJECT enhanced-baseline" in buf.getvalue()
        assert "enhanced child output tail:" in buf.getvalue()
        assert "sekritvalue123" not in buf.getvalue()
        assert "[redacted]" in buf.getvalue()
        assert len(buf.getvalue()) < 6000, len(buf.getvalue())
        del os.environ["FAKE_API_TOKEN"]
    # _kill_group + ancestor walk + remove_newline branches
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        start_new_session=True)
    mr._kill_group(proc.pid)
    assert proc.wait(timeout=5) is not None
    mr._kill_group(proc.pid)  # already gone: named no-op
    assert os.getpid() in mr._ancestor_pids()
    assert mr._ancestor_pids("/nonexistent-proc") == {os.getpid()}
    tree3, sites3 = mr.capture_sites(
        "h.py", "def f():\n    return 1")
    assert mr.mutated_source(tree3, sites3[0], True).endswith("2")
    # timeout + suspicious verdicts end-to-end (exit bits 4|8)
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "target.py"), "w").write(
            "def slow():\n    return 0\n"
            "def slowfail():\n    return 0\n")
        open(os.path.join(td, "test_target.py"), "w").write(
            "import time, target\n"
            "def test_slow():\n"
            "    if target.slow() == 1:\n        time.sleep(5)\n"
            "    assert target.slow() == 0\n"
            "def test_slowfail():\n"
            "    if target.slowfail() == 1:\n"
            "        time.sleep(1.2)\n"
            "    assert target.slowfail() == 0\n")
        saved = os.getcwd(); os.chdir(td)
        try:
            import contextlib, io
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_shapes = mr.main(
                    ["--enhanced", "--paths-to-mutate", "target.py",
                     "--tests-dir", ".", "--test-files",
                     "test_target.py", "--baseline-s", "0.4"])
        finally:
            os.chdir(saved)
        assert rc_shapes == 12, buf.getvalue()
        assert "status=bad_timeout" in buf.getvalue()
        assert "status=ok_suspicious" in buf.getvalue()
    # shard-skip status exact (line-index ownership)
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "target.py"), "w").write(
            "def add(a, b):\n    return a + b\n")
        open(os.path.join(td, "test_target.py"), "w").write(
            "import target\n"
            "def test_add():\n    assert target.add(2, 3) == 5\n")
        cfg = open(os.path.join(ROOT, "mutmut_config.py")).read()
        open(os.path.join(td, "fixture_config.py"), "w").write(cfg)
        saved = os.getcwd(); saved_shard = os.environ.get(
            "MUTMUT_SHARD")
        os.chdir(td); os.environ["MUTMUT_SHARD"] = "0/2"
        try:
            import contextlib, io
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_skip = mr.main(
                    ["--enhanced", "--paths-to-mutate", "target.py",
                     "--tests-dir", ".", "--test-files",
                     "test_target.py", "--baseline-s", "10",
                     "--config", "fixture_config.py"])
        finally:
            os.chdir(saved)
            if saved_shard is None:
                os.environ.pop("MUTMUT_SHARD", None)
            else:
                os.environ["MUTMUT_SHARD"] = saved_shard
        assert rc_skip == 0, buf.getvalue()
        assert "'skipped': 1" in buf.getvalue(), buf.getvalue()
    # capture/ancestor/kill-group branch controls
    _t, _s = mr.capture_sites("a.py", "x: int\ny = 1\n")
    assert _s
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, str(os.getpid())))
        open(os.path.join(td, str(os.getpid()), "stat"),
             "w").write(f"{os.getpid()} (x) S {os.getpid()}")
        assert mr._ancestor_pids(td) == {os.getpid()}
    proc = subprocess.Popen(
        [sys.executable, "-c",
         "import signal,time;signal.signal(signal.SIGTERM,"
         "signal.SIG_IGN);print('ready',flush=True);"
         "time.sleep(30)"],
        stdout=subprocess.PIPE, start_new_session=True)
    assert proc.stdout.readline().strip() == b"ready"
    mr._kill_group(proc.pid)
    assert proc.wait(timeout=5) is not None
    # orphan spawner control (proof 52057864855 shard22 root):
    # left-behind loop spawning Python procs in shard cwd must
    # accumulate unswept, return to baseline after sweep, and a
    # mutant leaving such a spawner is swept by run_tests_forked
    with tempfile.TemporaryDirectory() as td:
        spawner = os.path.join(td, "spawner.py")
        open(spawner, "w").write(
            "import subprocess, sys, time\n"
            "while True:\n"
            "    subprocess.Popen([sys.executable, '-c',"
            " 'import time; time.sleep(30)'], close_fds=False)\n"
            "    time.sleep(0.2)\n")
        def cwd_procs():
            n = 0
            for e in os.listdir("/proc"):
                if not e.isdigit() or int(e) == os.getpid():
                    continue
                try:
                    if os.readlink(f"/proc/{e}/cwd") == td:
                        n += 1
                except OSError:
                    pass
            return n
        assert mr.sweep_orphans(td) == []  # spawner disabled: clean
        proc = subprocess.Popen([sys.executable, spawner], cwd=td,
                                start_new_session=True)
        try:
            import time as _t
            for _ in range(50):
                if cwd_procs() >= 5:
                    break
                _t.sleep(0.2)
            assert cwd_procs() >= 5, cwd_procs()  # old stack: grows
            killed = mr.sweep_orphans(td)
            assert len(killed) >= 5, killed
            assert cwd_procs() == 0, cwd_procs()  # back to baseline
        finally:
            proc.kill()
        open(os.path.join(td, "test_orphan.py"), "w").write(
            "import subprocess, sys\n"
            "def test_leaves_spawner():\n"
            "    subprocess.Popen([sys.executable, 'spawner.py'],"
            " start_new_session=True)\n"
            "    assert True\n")
        saved = os.getcwd(); os.chdir(td)
        try:
            rc, _d, _e = mr.run_tests_forked(
                ["test_orphan.py::test_leaves_spawner"],
                timeout_s=30.0, cap_s=30.0)
        finally:
            os.chdir(saved)
        assert rc == 0
        assert cwd_procs() == 0, cwd_procs()

    # complete-universe enumeration identity vs mutmut 2.5.1 over
    # every shipped target, not only synthetic rows (#432 port)
    sys.path.insert(0, os.path.join(ROOT, "clean"))
    import coverage_gate as _gate
    universe = 0
    for _fn in _gate.TARGETS:
        _src = open(os.path.join(ROOT, _fn)).read()
        _tree, _sites = mr.capture_sites(_fn, _src)
        _ids = mutmut.list_mutations(mutmut.Context(
            mutation_id=mutmut.ALL, filename=_fn, dict_synonyms=[],
            config=None, source=_src, index=0))
        assert [(x[0], x[1], x[2]) for x in _sites] == \
            [(m.line_number, m.index, m.line) for m in _ids], _fn
        universe += len(_sites)
    assert universe > 9000, universe
    # executable verdict-identity gate: 100+ mutants, enhanced vs
    # mutmut 2.5.1 reference, committed hash; planted flip reds
    rows = mr.verdict_identity_gate()
    assert len(rows) >= 100, len(rows)
    assert mr.enumeration_hash(rows) == mr.VERDICT_IDENTITY_HASH
    flipped = rows[:-1] + [rows[-1][:-1] + (
        "ok_killed" if rows[-1][-1] != "ok_killed"
        else "bad_survived",)]
    try:
        mr.check_identity("verdict", mr.VERDICT_IDENTITY_HASH,
                          mr.enumeration_hash(flipped))
        raise AssertionError("planted verdict flip accepted")
    except RuntimeError as e:
        assert str(e).startswith("REJECT enhanced-verdict-identity"), e
    # crash verdict decision: killed (mutmut identity via the
    # runner nonzero mapping), named, tail bounded + redacted,
    # engine continues; baseline crash rejects with the same tail
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "target.py"), "w").write(
            "def f():\n    return 1\n")
        open(os.path.join(td, "test_target.py"), "w").write(
            "import os, target\n"
            "def test_f():\n"
            "    if target.f() != 1:\n"
            "        os.write(2, ('x' * 9000 + "
            "os.environ['FAKE_API_TOKEN']).encode())\n"
            "        os.abort()\n"
            "    assert target.f() == 1\n")
        saved = os.getcwd(); os.chdir(td)
        os.environ["FAKE_API_TOKEN"] = "sekritvalue123"
        try:
            import contextlib, io
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_crash = mr.main(
                    ["--enhanced", "--paths-to-mutate", "target.py",
                     "--tests-dir", ".", "--test-files",
                     "test_target.py", "--baseline-s", "10"])
            out_crash = buf.getvalue()
        finally:
            os.chdir(saved)
            del os.environ["FAKE_API_TOKEN"]
        assert "REJECT enhanced-worker-crash" in out_crash, out_crash
        assert "verdict=ok_killed" in out_crash, out_crash
        assert "enhanced child output tail:" in out_crash, out_crash
        assert "sekritvalue123" not in out_crash, out_crash[-2000:]
        # tail unit exact: bounded, credential env redacted
        tail_path = os.path.join(td, "child.out")
        open(tail_path, "w").write("x" * 9000 + "sekritvalue123")
        os.environ["FAKE_API_TOKEN"] = "sekritvalue123"
        try:
            unit_tail = mr._child_tail(tail_path)
        finally:
            del os.environ["FAKE_API_TOKEN"]
        assert len(unit_tail) <= 4000, len(unit_tail)
        assert "sekritvalue123" not in unit_tail
        assert unit_tail.endswith("[redacted]"), unit_tail[-50:]
        # long secret crossing the tail boundary + credential
        # URL env: redact before truncating, never leak a chunk
        long_secret = "s3cr3t" * 1000
        open(tail_path, "w").write(
            "x" * 9000 + long_secret
            + " https://user:passw0rd@loki.example/push")
        # inherited values restored after the fixture, never
        # deleted (a later log_agent import reads LOKI_PUSH_URL)
        inherited = {k: os.environ.get(k) for k in
                     ("LOKI_PUSH_URL", "FAKE_API_TOKEN")}
        os.environ["LOKI_PUSH_URL"] = \
            "https://inherited.example/push"
        os.environ["FAKE_API_TOKEN"] = "inherited-token"
        saved_env = {k: os.environ[k] for k in inherited}
        os.environ["LOKI_PUSH_URL"] = \
            "https://user:passw0rd@loki.example/push"
        os.environ["FAKE_API_TOKEN"] = long_secret
        try:
            unit_tail = mr._child_tail(tail_path)
        finally:
            os.environ.update(saved_env)
        assert os.environ["LOKI_PUSH_URL"] == \
            "https://inherited.example/push"
        assert os.environ["FAKE_API_TOKEN"] == "inherited-token"
        for _k, _v in inherited.items():
            if _v is None:
                os.environ.pop(_k, None)
            else:
                os.environ[_k] = _v
        assert len(unit_tail) <= 4000, len(unit_tail)
        assert "s3cr3t" not in unit_tail, unit_tail[:200]
        assert "passw0rd" not in unit_tail, unit_tail[-200:]
        assert "[redacted]" in unit_tail
        tail = out_crash.split("enhanced child output tail:", 1)[1]
        assert len(tail) < 4500, len(tail)
        con = sqlite3.connect(os.path.join(td, ".mutmut-cache"))
        crash_rows = con.execute(
            "SELECT status FROM Mutant").fetchall()
        con.close()
        assert crash_rows and all(
            r[0] == "ok_killed" for r in crash_rows), crash_rows
        assert open(os.path.join(td, "target.py")).read() == \
            "def f():\n    return 1\n"
    # temp child-output cleanup on timeout and crash paths
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "test_hang4.py"), "w").write(
            "import time\ndef test_hang4():\n    time.sleep(30)\n")
        open(os.path.join(td, "test_abort.py"), "w").write(
            "import os\ndef test_abort():\n    os.abort()\n")
        saved = os.getcwd(); os.chdir(td)
        saved_tmp = mr.tempfile.tempdir
        mr.tempfile.tempdir = td
        try:
            try:
                mr.run_tests_forked(["test_hang4.py::test_hang4"],
                                    timeout_s=0.3, cap_s=30.0)
                raise AssertionError("hang accepted")
            except mr.EnhancedTimeout:
                pass
            try:
                mr.run_tests_forked(["test_abort.py::test_abort"],
                                    timeout_s=30.0, cap_s=30.0)
                raise AssertionError("abort accepted")
            except RuntimeError as e:
                assert str(e).startswith(
                    "REJECT enhanced-worker-crash"), e
        finally:
            mr.tempfile.tempdir = saved_tmp
            os.chdir(saved)
        leftovers = [n for n in os.listdir(td)
                     if n.startswith("enh-child-")]
        assert leftovers == [], leftovers
    # SIGTERM/SIGINT to the engine: child group killed, mutated
    # file restored, exit 1 (#432 port, #398 shape)
    for sig_name in ("SIGTERM", "SIGINT"):
        with tempfile.TemporaryDirectory() as td:
            open(os.path.join(td, "calc.py"), "w").write(
                "def f():\n    return 1\n")
            open(os.path.join(td, "test_calc.py"), "w").write(
                "import os, time\nfrom calc import f\n"
                "def test_f():\n"
                "    if f() != 1:\n"
                "        open('child.pid', 'w').write("
                "str(os.getpid()))\n"
                "        time.sleep(30)\n"
                "    assert f() == 1\n")
            proc = subprocess.Popen(
                [sys.executable, os.path.join(
                    ROOT, "tools", "mutmut_runner.py"),
                 "--enhanced", "--paths-to-mutate", "calc.py",
                 "--tests-dir", ".", "--test-files", "test_calc.py",
                 "--baseline-s", "10"],
                cwd=td, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True)
            try:
                import time as _time
                deadline = _time.time() + 30
                while _time.time() < deadline:
                    if os.path.exists(os.path.join(td, "child.pid")):
                        break
                    _time.sleep(0.05)
                assert os.path.exists(os.path.join(td, "child.pid")), \
                    "mutant child never started"
                child_pid = int(open(os.path.join(
                    td, "child.pid")).read())
                proc.send_signal(getattr(__import__("signal"),
                                         sig_name))
                sig_out, _ = proc.communicate(timeout=30)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate()
                mr.sweep_orphans(td)
            assert proc.returncode == 1, (sig_name, proc.returncode,
                                          sig_out)
            assert open(os.path.join(td, "calc.py")).read() == \
                "def f():\n    return 1\n", sig_name
            try:
                os.kill(child_pid, 0)
                raise AssertionError(
                    f"{sig_name} child {child_pid} still alive")
            except ProcessLookupError:
                pass
    # tail of a missing file is empty, never a crash
    assert mr._child_tail("/nonexistent/enh-child-out") == ""
    # fork failure: named propagation, temp cleaned, mask restored
    with tempfile.TemporaryDirectory() as td:
        saved_tmp = mr.tempfile.tempdir
        mr.tempfile.tempdir = td
        real_fork = os.fork
        os.fork = lambda: (_ for _ in ()).throw(
            OSError("fork refused"))
        try:
            try:
                mr.run_tests_forked(["test_x.py::test_x"],
                                    timeout_s=1.0, cap_s=1.0)
                raise AssertionError("fork failure accepted")
            except OSError as e:
                assert "fork refused" in str(e), e
        finally:
            os.fork = real_fork
            mr.tempfile.tempdir = saved_tmp
        assert [n for n in os.listdir(td)
                if n.startswith("enh-child-")] == []
    # baseline crash rejects the shard by name with tail
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "target.py"), "w").write(
            "def f():\n    return 1\n")
        open(os.path.join(td, "test_target.py"), "w").write(
            "import os\ndef test_f():\n    os.abort()\n")
        saved = os.getcwd(); os.chdir(td)
        try:
            import contextlib, io
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_base_crash = mr.main(
                    ["--enhanced", "--paths-to-mutate", "target.py",
                     "--tests-dir", ".", "--test-files",
                     "test_target.py"])
        finally:
            os.chdir(saved)
        assert rc_base_crash == 1, buf.getvalue()
        assert "REJECT enhanced-baseline phase=baseline" in \
            buf.getvalue(), buf.getvalue()
    # verdict-gate CLI dispatch exact (gate itself run above)
    real_gate = mr.verdict_identity_gate
    mr.verdict_identity_gate = lambda: []
    try:
        assert mr.main(["--verdict-identity-gate"]) == 0
        def _gate_red():
            raise RuntimeError(
                "REJECT enhanced-verdict-identity planted")
        mr.verdict_identity_gate = _gate_red
        assert mr.main(["--verdict-identity-gate"]) == 1
    finally:
        mr.verdict_identity_gate = real_gate
    # SIGTERM in-process: handler kills child, restores file
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "calc.py"), "w").write(
            "def f():\n    return 1\n")
        open(os.path.join(td, "test_calc.py"), "w").write(
            "import os, time\nfrom calc import f\n"
            "def test_f():\n"
            "    if f() != 1:\n"
            "        open('child.pid', 'w').write("
            "str(os.getpid()))\n"
            "        time.sleep(30)\n"
            "    assert f() == 1\n")
        import threading
        def _term_when_mutant_runs():
            import time as _t
            for _ in range(600):
                if os.path.exists(os.path.join(td, "child.pid")):
                    break
                _t.sleep(0.05)
            _t.sleep(0.1)
            os.kill(os.getpid(), __import__("signal").SIGTERM)
        saved = os.getcwd(); os.chdir(td)
        threading.Thread(target=_term_when_mutant_runs,
                         daemon=True).start()
        try:
            mr.main_enhanced(
                ["--paths-to-mutate", "calc.py", "--tests-dir", ".",
                 "--test-files", "test_calc.py",
                 "--baseline-s", "10"])
            raise AssertionError("SIGTERM accepted")
        except SystemExit as e:
            assert e.code == 1, e.code
        finally:
            os.chdir(saved)
            mr.sweep_orphans(td)
        assert open(os.path.join(td, "calc.py")).read() == \
            "def f():\n    return 1\n"
    # child exits payload-less while a grandchild holds the
    # result pipe: drain path, crash named, grandchild swept
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "test_ghost.py"), "w").write(
            "import os, time\n"
            "def test_ghost():\n"
            "    if os.fork() == 0:\n"
            "        time.sleep(30); os._exit(0)\n"
            "    os._exit(0)\n")
        saved = os.getcwd(); os.chdir(td)
        try:
            try:
                mr.run_tests_forked(["test_ghost.py::test_ghost"],
                                    timeout_s=30.0, cap_s=30.0)
                raise AssertionError("ghost child accepted")
            except RuntimeError as e:
                assert str(e).startswith(
                    "REJECT enhanced-worker-crash"), e
        finally:
            os.chdir(saved)
            mr.sweep_orphans(td)
    # temp unlink failure is a named no-op, run still returns
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "test_ok.py"), "w").write(
            "def test_ok():\n    assert True\n")
        saved = os.getcwd(); os.chdir(td)
        real_unlink = os.unlink
        os.unlink = lambda path: (_ for _ in ()).throw(
            OSError("unlink refused")) \
            if "enh-child-" in str(path) else real_unlink(path)
        try:
            rc_ok, _d, _e = mr.run_tests_forked(
                ["test_ok.py::test_ok"], timeout_s=30.0, cap_s=30.0)
        finally:
            os.unlink = real_unlink
            os.chdir(saved)
        assert rc_ok == 0, rc_ok
    # kill-group on a dead group is a no-op
    mr._kill_group(999999)
    # signal state published before the mutant write (cubic):
    # a SIGTERM in between must still restore the original
    runner_src = open(os.path.join(
        ROOT, "tools", "mutmut_runner.py")).read()
    assert runner_src.index("_active_file[0] = (filename, source)") \
        < runner_src.index("fh.write(mutated)"), "publish order"
    # mutant write inside the restoration try/finally: a signal
    # mid-write closes the writer (flushing the mutant) before
    # the finally restores the original over it (CodeRabbit)
    import ast as _ast
    write_in_try = False
    for _node in _ast.walk(_ast.parse(runner_src)):
        if isinstance(_node, _ast.Try) and _node.finalbody:
            _body = _ast.dump(_ast.Module(
                body=_node.body, type_ignores=[]))
            _fin = _ast.dump(_ast.Module(
                body=_node.finalbody, type_ignores=[]))
            if "attr='write'" in _body and "mutated" in _body \
                    and "attr='write'" in _fin \
                    and "source" in _fin:
                write_in_try = True
    assert write_in_try, "mutant write outside restoration try"
    # timeout-path group kill escalates past a reaped leader:
    # a same-group descendant ignoring SIGTERM and living
    # outside the shard cwd still gets the SIGKILL stage
    with tempfile.TemporaryDirectory() as td:
        pid_file = os.path.join(td, "desc.pid")
        leader = subprocess.Popen(
            [sys.executable, "-c",
             "import os,signal,subprocess,sys,time;"
             "p=subprocess.Popen([sys.executable,'-c',"
             "\"import os,signal,time;"
             "signal.signal(signal.SIGTERM,signal.SIG_IGN);"
             "os.chdir('/');"
             f"open({pid_file!r},'w').write(str(os.getpid()));"
             "time.sleep(30)\"]);"
             "time.sleep(30)"],
            start_new_session=True)
        try:
            import time as _time
            for _ in range(100):
                if os.path.exists(pid_file):
                    break
                _time.sleep(0.05)
            desc_pid = int(open(pid_file).read())
            mr._kill_group(leader.pid)
            assert leader.wait(timeout=5) is not None
            for _ in range(100):
                try:
                    os.kill(desc_pid, 0)
                except ProcessLookupError:
                    break
                # zombie reparented to init may linger briefly;
                # a live descendant keeps its cmdline readable
                try:
                    if not open(f"/proc/{desc_pid}/cmdline",
                                "rb").read():
                        break
                except OSError:
                    break
                _time.sleep(0.05)
            else:
                raise AssertionError(
                    "SIGTERM-ignoring descendant survived group kill")
        finally:
            leader.kill()
            try:
                os.kill(desc_pid, 9)
            except (ProcessLookupError, NameError):
                pass
    # cancellation handler escalates + reaps a SIGTERM-ignoring
    # worker group (not SIGTERM-only), restores, exits 1
    with tempfile.TemporaryDirectory() as td:
        target = os.path.join(td, "calc.py")
        open(target, "w").write("mutated\n")
        clean_env = {k: v for k, v in os.environ.items()
                     if k != "ENHANCED_SHARD_MARKER"}
        worker = subprocess.Popen(
            [sys.executable, "-c",
             "import os,signal,time;"
             "signal.signal(signal.SIGTERM,signal.SIG_IGN);"
             "os.chdir('/');"
             "print('ready',flush=True);time.sleep(30)"],
            stdout=subprocess.PIPE, env=clean_env,
            start_new_session=True)
        try:
            assert worker.stdout.readline().strip() == b"ready"
            mr._active_child[0] = worker.pid
            mr._active_file[0] = (target, "original\n")
            try:
                mr._enhanced_term_handler(15, None)
                raise AssertionError("term handler accepted")
            except SystemExit as e:
                assert e.code == 1, e.code
            finally:
                mr._active_child[0] = None
                mr._active_file[0] = None
            assert worker.wait(timeout=5) is not None
            assert open(target).read() == "original\n"
        finally:
            worker.kill()
    # term handler unit: dead child + failing sweep still
    # restores the mutated file and exits 1
    with tempfile.TemporaryDirectory() as td:
        target = os.path.join(td, "calc.py")
        open(target, "w").write("mutated\n")
        mr._active_child[0] = 999999
        mr._active_file[0] = (target, "original\n")
        real_sweep = mr.sweep_orphans
        mr.sweep_orphans = lambda *a, **k: (_ for _ in ()).throw(
            RuntimeError("REJECT enhanced-orphan-sweep planted"))
        try:
            mr._enhanced_term_handler(15, None)
            raise AssertionError("term handler accepted")
        except SystemExit as e:
            assert e.code == 1, e.code
        finally:
            mr.sweep_orphans = real_sweep
            mr._active_child[0] = None
            mr._active_file[0] = None
        assert open(target).read() == "original\n"
    # verdict rows reject a short/mismatched universe by name
    try:
        mr._verdict_identity_rows([("f", 1, 0, "x", "ok_killed")],
                                  ["ok_killed"])
        raise AssertionError("short verdict universe accepted")
    except RuntimeError as e:
        assert str(e).startswith(
            "REJECT enhanced-verdict-identity"), e
    # kill-group on a non-child group leader reaps by name
    with tempfile.TemporaryDirectory() as td:
        pid_file = os.path.join(td, "sleeper.pid")
        intermediate = os.fork()
        if intermediate == 0:
            sleeper = os.fork()
            if sleeper == 0:
                os.setsid()
                open(pid_file, "w").write(str(os.getpid()))
                import time as _t
                _t.sleep(30)
                os._exit(0)
            os._exit(0)
        os.waitpid(intermediate, 0)
        import time as _time
        for _ in range(100):
            if os.path.exists(pid_file):
                break
            _time.sleep(0.05)
        sleeper_pid = int(open(pid_file).read())
        mr._kill_group(sleeper_pid)
        for _ in range(100):
            try:
                os.kill(sleeper_pid, 0)
            except ProcessLookupError:
                break
            _time.sleep(0.05)
        else:
            raise AssertionError("non-child sleeper still alive")
    # partial result payload: json error waits for the rest
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "test_ok.py"), "w").write(
            "def test_ok():\n    assert True\n")
        saved = os.getcwd(); os.chdir(td)
        real_loads = mr.json.loads
        calls = [0]
        def _flaky_loads(text):
            calls[0] += 1
            if calls[0] == 1:
                raise ValueError("partial payload")
            return real_loads(text)
        mr.json.loads = _flaky_loads
        try:
            rc_ok, _d, _e = mr.run_tests_forked(
                ["test_ok.py::test_ok"], timeout_s=30.0, cap_s=30.0)
        finally:
            mr.json.loads = real_loads
            os.chdir(saved)
        assert rc_ok == 0, rc_ok
    # ownership units on a fake proc root: session, descent,
    # broken ancestry, invalid stat, missing environ
    with tempfile.TemporaryDirectory() as td:
        def fake_proc(pid, ppid, pgrp, session, env=b""):
            os.makedirs(os.path.join(td, str(pid)), exist_ok=True)
            open(os.path.join(td, str(pid), "stat"), "w").write(
                f"{pid} (x) S {ppid} {pgrp} {session}")
            if env is not None:
                open(os.path.join(td, str(pid), "environ"),
                     "wb").write(env)
        fake_proc(101, 1, 100, 100)          # worker session
        fake_proc(102, 103, 102, 102)        # descendant chain
        fake_proc(103, 100, 103, 103)
        fake_proc(104, 105, 104, 104)        # parent stat missing
        fake_proc(106, 1, 106, 106, env=None)
        open(os.path.join(td, "107.tmp"), "w").write("junk")
        os.makedirs(os.path.join(td, "107"))
        open(os.path.join(td, "107", "stat"), "w").write("junk")
        assert mr._proc_stat(td, 101) == (1, 100, 100)
        assert mr._proc_stat(td, 107) is None
        assert mr._shard_owned(td, 101, "nope", 100)
        assert mr._shard_owned(td, 102, "nope", 100)
        assert not mr._shard_owned(td, 104, "nope", 100)
        assert not mr._shard_owned(td, 106, "nope", 100)
        assert not mr._shard_owned(td, 107, None, 100)
        assert not mr._shard_owned(td, 101, None, None)
    # group-gone permission + still-present reject by name
    real_killpg = os.killpg
    os.killpg = lambda pid, sig: (_ for _ in ()).throw(
        PermissionError("denied"))
    try:
        assert mr._group_gone(424242) is False
        try:
            mr._kill_group(424242)
            raise AssertionError("present group accepted")
        except RuntimeError as e:
            assert str(e).startswith(
                "REJECT enhanced-worker-group"), e
    finally:
        os.killpg = real_killpg
    # handler with no child/file and with failing group kill
    mr._active_child[0] = None; mr._active_file[0] = None
    real_sweep = mr.sweep_orphans
    mr.sweep_orphans = lambda *a, **k: []
    try:
        mr._enhanced_term_handler(15, None)
        raise AssertionError("handler accepted")
    except SystemExit as e:
        assert e.code == 1
    finally:
        mr.sweep_orphans = real_sweep
    with tempfile.TemporaryDirectory() as td:
        target = os.path.join(td, "calc.py")
        open(target, "w").write("mutated\n")
        mr._active_child[0] = 424242
        mr._active_file[0] = (target, "original\n")
        real_kill = mr._kill_group
        mr._kill_group = lambda pid: (_ for _ in ()).throw(
            RuntimeError("REJECT enhanced-worker-group planted"))
        mr.sweep_orphans = lambda *a, **k: []
        try:
            mr._enhanced_term_handler(15, None)
            raise AssertionError("handler accepted")
        except SystemExit as e:
            assert e.code == 1
        finally:
            mr._kill_group = real_kill
            mr.sweep_orphans = real_sweep
            mr._active_child[0] = None
            mr._active_file[0] = None
        assert open(target).read() == "original\n"
    # exceptional wait exit kills the worker group + sweeps,
    # even when both cleanups themselves reject
    for cleanup_fails in (False, True):
        with tempfile.TemporaryDirectory() as td:
            open(os.path.join(td, "test_sleep.py"), "w").write(
                "import os, time\ndef test_sleep():\n"
                "    open('child.pid', 'w').write("
                "str(os.getpid()))\n    time.sleep(30)\n")
            saved = os.getcwd(); os.chdir(td)
            real_select = mr.select.select
            def _select_planted(*a, **k):
                import time as _st
                for _ in range(200):
                    if os.path.exists("child.pid"):
                        break
                    _st.sleep(0.05)
                raise RuntimeError("select planted")
            mr.select.select = _select_planted
            real_kill = mr._kill_group
            real_sweep = mr.sweep_orphans
            if cleanup_fails:
                mr._kill_group = lambda pid: (
                    _ for _ in ()).throw(
                        RuntimeError("group planted"))
                mr.sweep_orphans = lambda *a, **k: (
                    _ for _ in ()).throw(
                        RuntimeError("sweep planted"))
            try:
                try:
                    mr.run_tests_forked(
                        ["test_sleep.py::test_sleep"],
                        timeout_s=30.0, cap_s=30.0)
                    raise AssertionError("select failure accepted")
                except RuntimeError as e:
                    assert "select planted" in str(e), e
            finally:
                mr.select.select = real_select
                mr._kill_group = real_kill
                mr.sweep_orphans = real_sweep
                os.chdir(saved)
            child_pid = int(open(os.path.join(
                td, "child.pid")).read())
            if cleanup_fails:
                mr._kill_group(child_pid)
            try:
                os.kill(child_pid, 0)
                raise AssertionError("exceptional worker alive")
            except ProcessLookupError:
                pass
    # CLI re-exec unit: marker absent + cli entry execs once
    # with the marker in the environment
    saved_marker = mr._shard_marker[0]
    saved_env_marker = os.environ.pop(
        "ENHANCED_SHARD_MARKER", None)
    mr._shard_marker[0] = None; mr._cli_entry[0] = True
    real_execv = os.execv
    exec_calls = []
    def _execv_planted(path, argv):
        exec_calls.append((path, argv,
                           os.environ.get("ENHANCED_SHARD_MARKER")))
        raise RuntimeError("execv planted")
    os.execv = _execv_planted
    try:
        try:
            mr.main(["--enhanced", "--paths-to-mutate", "t.py"])
            raise AssertionError("re-exec accepted")
        except RuntimeError as e:
            assert "execv planted" in str(e), e
    finally:
        os.execv = real_execv
        mr._cli_entry[0] = False
        mr._shard_marker[0] = saved_marker
        if saved_env_marker is None:
            os.environ.pop("ENHANCED_SHARD_MARKER", None)
        else:
            os.environ["ENHANCED_SHARD_MARKER"] = saved_env_marker
    assert exec_calls and exec_calls[0][2], exec_calls
    # fork-only detached descendant (no exec, own session,
    # shard cwd) is swept: the engine re-execs once with the
    # ownership marker in its initial environment, so the
    # marker is kernel-visible in every fork descendant's
    # /proc environ, not only exec'd ones (cubic #433 P1)
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "calc.py"), "w").write(
            "def f():\n    return 1\n")
        open(os.path.join(td, "test_calc.py"), "w").write(
            "import os, time\nfrom calc import f\n"
            "def test_f():\n"
            "    if f() != 1:\n"
            "        if os.fork() == 0:\n"
            "            os.setsid()\n"
            "            open('detached.pid', 'w').write("
            "str(os.getpid()))\n"
            "            time.sleep(30); os._exit(0)\n"
            "        for _ in range(200):\n"
            "            if os.path.exists('detached.pid'):\n"
            "                break\n"
            "            time.sleep(0.05)\n"
            "    assert f() == 1\n")
        clean_env = {k: v for k, v in os.environ.items()
                     if k != "ENHANCED_SHARD_MARKER"}
        proc = subprocess.Popen(
            [sys.executable, os.path.join(
                ROOT, "tools", "mutmut_runner.py"),
             "--enhanced", "--paths-to-mutate", "calc.py",
             "--tests-dir", ".", "--test-files", "test_calc.py",
             "--baseline-s", "10"],
            cwd=td, env=clean_env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True)
        try:
            detached_out, _ = proc.communicate(timeout=60)
        finally:
            if proc.poll() is None:
                proc.kill(); proc.communicate()
        assert os.path.exists(os.path.join(td, "detached.pid")), \
            detached_out
        detached_pid = int(open(os.path.join(
            td, "detached.pid")).read())
        try:
            os.kill(detached_pid, 0)
            # zombie reparented to init may linger; live keeps
            # a readable cmdline
            assert not open(
                f"/proc/{detached_pid}/cmdline", "rb").read(), \
                f"fork-detached {detached_pid} still alive"
        except ProcessLookupError:
            pass
        finally:
            try:
                os.kill(detached_pid, 9)
            except ProcessLookupError:
                pass
    # sweep ownership marker falls back to the environment when
    # no marker was ensured in this process yet (#433 ratchet:
    # the env-marker sweep path itself, clean cwd, no kills)
    with tempfile.TemporaryDirectory() as td:
        saved_marker = mr._shard_marker[0]
        saved_env_marker = os.environ.get("ENHANCED_SHARD_MARKER")
        mr._shard_marker[0] = None
        os.environ["ENHANCED_SHARD_MARKER"] = "env-marker-433"
        try:
            assert mr.sweep_orphans(td) == []
        finally:
            mr._shard_marker[0] = saved_marker
            if saved_env_marker is None:
                os.environ.pop("ENHANCED_SHARD_MARKER", None)
            else:
                os.environ["ENHANCED_SHARD_MARKER"] = \
                    saved_env_marker
    # drain-after-exit: child already exited with its result
    # payload buffered in the pipe when the parent polls; the
    # waitpid-done branch must drain the payload and the EOF,
    # never lose the result or misname a crash
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "test_ok.py"), "w").write(
            "def test_ok():\n    assert True\n")
        saved = os.getcwd(); os.chdir(td)
        real_select = mr.select.select
        select_calls = [0]
        def _select_drain(rlist, wlist, xlist, timeout=None):
            select_calls[0] += 1
            if select_calls[0] > 1:
                return real_select(rlist, wlist, xlist, timeout)
            ready, _w, _x = real_select(rlist, wlist, xlist, 30)
            assert ready, "child result never arrived"
            import time as _dt; _dt.sleep(0.5)
            return [], [], []
        mr.select.select = _select_drain
        try:
            rc_drain, _d, _e = mr.run_tests_forked(
                ["test_ok.py::test_ok"], timeout_s=30.0, cap_s=30.0)
        finally:
            mr.select.select = real_select
            os.chdir(saved)
        assert rc_drain == 0, rc_drain
        assert select_calls[0] >= 3, select_calls
    # unreaped loop ends on waitpid returning no exited child
    # while a live child exists (never ChildProcessError-only):
    # a held live sleeper across an enhanced run is not reaped,
    # not counted, and the run still verdicts exact
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "target.py"), "w").write(
            "def add(a, b):\n    return a + b\n")
        open(os.path.join(td, "test_target.py"), "w").write(
            "import target\n"
            "def test_add():\n    assert target.add(2, 3) == 5\n")
        sleeper = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"])
        saved = os.getcwd(); os.chdir(td)
        try:
            import contextlib, io
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_live = mr.main(
                    ["--enhanced", "--paths-to-mutate", "target.py",
                     "--tests-dir", ".", "--test-files",
                     "test_target.py", "--baseline-s", "10"])
            assert sleeper.poll() is None, "live child reaped/killed"
        finally:
            os.chdir(saved)
            sleeper.kill(); sleeper.wait()
        assert rc_live == 0, buf.getvalue()
    # CLI entry point itself: __main__ dispatch rejects a bad
    # verdict-gate arg by name and exits 1, in-process so the
    # entry lines are measured, not only subprocess-invisible
    import runpy
    runner_path = os.path.join(ROOT, "tools", "mutmut_runner.py")
    saved_argv = sys.argv
    sys.argv = [runner_path, "--verdict-identity-gate", "x"]
    try:
        runpy.run_path(runner_path, run_name="__main__")
        raise AssertionError("__main__ bad arg accepted")
    except SystemExit as e:
        assert e.code == 1, e.code
    finally:
        sys.argv = saved_argv


# [utest->req~req-058~1]
def test_enhanced_warm_bytecode_431_exact():
    # #431 rate: deleting __pycache__ + dont_write_bytecode made
    # every fork child recompile/rewrite huge test files per
    # mutant (98% of cycle, 4.51 vs old 6.95/min/shard). Warm
    # bytecode for test/unmutated modules, invalidate ONLY the
    # mutated module: a same-size same-mtime mutant must still
    # be killed, never masked by a stale .pyc.
    import glob
    import importlib.util
    import py_compile
    spec = importlib.util.spec_from_file_location(
        "mutmut_runner_warm", os.path.join(
            ROOT, "tools/mutmut_runner.py"))
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)
    with tempfile.TemporaryDirectory() as td:
        target = os.path.join(td, "target.py")
        open(target, "w").write(
            "def add(a, b):\n    return a + b\n")
        open(os.path.join(td, "test_target.py"), "w").write(
            "import target\n"
            "def test_add():\n    assert target.add(2, 3) == 5\n")
        # warm both .pyc, then same-size mutant, mtime restored
        # to the .pyc header second: stale mask shape exact
        stamp = int(os.stat(target).st_mtime)
        py_compile.compile(target, doraise=True)
        py_compile.compile(os.path.join(td, "test_target.py"),
                           doraise=True)
        open(target, "w").write(
            "def add(a, b):\n    return a - b\n")
        os.utime(target, (stamp, stamp))
        saved = os.getcwd()
        os.chdir(td)
        try:
            mr._invalidate_bytecode("target.py")
            assert not glob.glob(os.path.join(
                td, "__pycache__", "target.*.pyc")), \
                "mutated module .pyc not invalidated"
            assert glob.glob(os.path.join(
                td, "__pycache__", "test_target.*.pyc")), \
                "test module warm .pyc deleted"
            rc, _d, _e = mr.run_tests_forked(
                ["test_target.py::test_add"],
                timeout_s=30.0, cap_s=30.0)
        finally:
            os.chdir(saved)
        assert rc != 0, "same-size same-mtime mutant masked"
    # dotted source name: invalidating package.module.py must
    # not delete package.other warm bytecode (cubic P2)
    with tempfile.TemporaryDirectory() as td:
        for name in ("package.module.py", "package.other.py"):
            open(os.path.join(td, name), "w").write("x = 1\n")
            py_compile.compile(os.path.join(td, name),
                               doraise=True)
        mr._invalidate_bytecode(
            os.path.join(td, "package.module.py"))
        assert not glob.glob(os.path.join(
            td, "__pycache__", "package.module.*.pyc")), \
            "dotted mutated module .pyc not invalidated"
        assert glob.glob(os.path.join(
            td, "__pycache__", "package.other.*.pyc")), \
            "dotted unmutated warm .pyc deleted"
    # cache-tag exact: invalidating package.py must keep
    # package.module warm bytecode; bracket paths literal
    with tempfile.TemporaryDirectory() as td:
        for name in ("package.py", "package.module.py"):
            open(os.path.join(td, name), "w").write("x = 1\n")
            py_compile.compile(os.path.join(td, name),
                               doraise=True)
        mr._invalidate_bytecode(os.path.join(td, "package.py"))
        assert not glob.glob(os.path.join(
            td, "__pycache__", "package.cpython-*.pyc")), \
            "mutated package .pyc not invalidated"
        assert glob.glob(os.path.join(
            td, "__pycache__", "package.module.*.pyc")), \
            "dotted sibling warm .pyc deleted by package.py"
        bracket = os.path.join(td, "work[x]")
        os.mkdir(bracket)
        open(os.path.join(bracket, "target.py"), "w").write(
            "x = 1\n")
        py_compile.compile(
            os.path.join(bracket, "target.py"), doraise=True)
        mr._invalidate_bytecode(
            os.path.join(bracket, "target.py"))
        assert not glob.glob(os.path.join(
            bracket, "__pycache__", "target.*.pyc")), \
            "bracket-path .pyc not invalidated"
    # end-to-end: engine run leaves warm test bytecode behind
    # (baseline pre-warms) and still kills
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "target.py"), "w").write(
            "def add(a, b):\n    return a + b\n")
        open(os.path.join(td, "test_target.py"), "w").write(
            "import target\n"
            "def test_add():\n    assert target.add(2, 3) == 5\n")
        import contextlib, io
        buf = io.StringIO(); saved = os.getcwd(); os.chdir(td)
        try:
            with contextlib.redirect_stdout(buf):
                # no --baseline-s: baseline run pre-warms .pyc
                rc_main = mr.main(
                    ["--enhanced", "--paths-to-mutate", "target.py",
                     "--tests-dir", ".",
                     "--test-files", "test_target.py"])
        finally:
            os.chdir(saved)
        assert rc_main in (0, 2), (rc_main, buf.getvalue())
        con = sqlite3.connect(os.path.join(td, ".mutmut-cache"))
        rows = dict(con.execute(
            "SELECT status, COUNT(*) FROM Mutant "
            "GROUP BY status").fetchall())
        con.close()
        assert rows.get("ok_killed", 0) >= 1, rows
        assert glob.glob(os.path.join(
            td, "__pycache__", "test_target.*.pyc")), \
            "no warm test bytecode after engine run"


# [utest->req~req-058~1]
def test_plan_pytest_install_207_exact():
    # #207 re-smoke 52161891498: plan job grafana step ran
    # tools/test_mutmut_grafana.py with no pytest installed; its
    # kill test calls mr.run_tests_forked, which imports pytest
    # (tools/mutmut_runner.py:443), so plan died
    # ModuleNotFoundError and mutmut was skipped, zero shards.
    # Structural gate, not one step: every workflow job that runs
    # a test file needing pytest (direct import, -m pytest, or
    # run_tests_forked) must install the pinned pytest==8.3.4
    # (the CI/baseline pin) earlier in the same job. A job is a
    # fresh runner: an install in another job proves nothing.
    import glob
    import re

    def needs_pytest(rel):
        text = open(os.path.join(ROOT, rel)).read()
        return bool(re.search(
            r"(?m)^\s*(?:import pytest\b|from pytest\b)"
            r"|run_tests_forked\(|-m pytest\b", text))

    def violations(wf_text):
        bad = []
        job = None
        installed = False
        in_jobs = False
        # join backslash-continued shell lines first: a split
        # install or split test run is one logical command
        logical = []
        for raw in wf_text.splitlines():
            if logical and logical[-1].rstrip().endswith("\\"):
                logical[-1] = logical[-1].rstrip()[:-1] + raw
            else:
                logical.append(raw)
        for line in logical:
            if re.match(r"^jobs:\s*$", line):
                in_jobs = True
                continue
            m = re.match(r"^  ([\w-]+):\s*$", line)
            if in_jobs and m:
                job, installed = m.group(1), False
                continue
            if job is None:
                continue
            if line.strip().startswith("#"):
                continue
            if "pip install" in line and \
                    '"pytest==8.3.4"' in line:
                installed = True
            runs = []
            if re.search(r"python3\s+(?:-u\s+)?-m\s+pytest\b",
                         line):
                runs.append("-m pytest")
            runs += re.findall(
                r"python3\s+(?:-u\s+)?(?:-m\s+coverage\s+run\s+"
                r"[^\"]*\"\$f\"|((?:clean|tools)/test_\w+\.py))",
                line)
            if "for f in" in line:
                runs += re.findall(
                    r"((?:clean|tools)/test_\w+\.py)", line)
            for rel in runs:
                if rel and (rel == "-m pytest"
                            or needs_pytest(rel)) \
                        and not installed:
                    bad.append(f"{job}:{rel}")
        return bad

    # the defect itself, exact: plan job installs pinned pytest
    # before the grafana test it runs
    wf = open(os.path.join(
        ROOT, ".github", "workflows",
        "mutmut-parallel.yml")).read()
    plan = wf.split("\n  plan:\n", 1)[1].split("\n  mutmut:\n", 1)[0]
    assert 'pip install --quiet "pytest==8.3.4"' in plan, \
        "test_plan_pytest_install_207_exact plan install missing"
    assert plan.index('"pytest==8.3.4"') < plan.index(
        "python3 tools/test_mutmut_grafana.py"), \
        "test_plan_pytest_install_207_exact install after test"
    # every workflow, every job
    for path in sorted(glob.glob(os.path.join(
            ROOT, ".github", "workflows", "*.yml"))):
        bad = violations(open(path).read())
        assert bad == [], (
            "test_plan_pytest_install_207_exact "
            f"{os.path.basename(path)} {bad}")
    # made-to-fail controls: install removed, install in a
    # different job, and unpinned pytest each red by name
    stripped = wf.replace(
        'python3 -m pip install --quiet "pytest==8.3.4"'
        " || exit 1\n", "", 1)
    assert stripped != wf
    assert violations(stripped) == [
        "plan:tools/test_mutmut_grafana.py"], violations(stripped)
    other_job = (
        "jobs:\n  a:\n    steps:\n      - run: python3 -m pip "
        "install --quiet \"pytest==8.3.4\"\n  b:\n    steps:\n"
        "      - run: python3 tools/test_mutmut_grafana.py\n")
    assert violations(other_job) == [
        "b:tools/test_mutmut_grafana.py"], violations(other_job)
    unpinned = other_job.replace(
        '"pytest==8.3.4"', "pytest").replace(
        "  b:\n", "  a2:\n").replace(
        "python3 tools/test_mutmut_grafana.py",
        "python3 tools/test_tools.py")
    # unpinned install in job a does not cover job a2 either
    assert violations(unpinned) == [
        "a2:tools/test_tools.py"], violations(unpinned)
    commented = wf.replace(
        'python3 -m pip install --quiet "pytest==8.3.4"',
        '# python3 -m pip install --quiet "pytest==8.3.4"', 1)
    assert commented != wf
    assert violations(commented) == [
        "plan:tools/test_mutmut_grafana.py"], violations(commented)
    split_install = (
        "jobs:\n  a:\n    steps:\n      - run: |\n"
        "          python3 -m pip install --quiet \\\n"
        "            \"pytest==8.3.4\"\n"
        "          python3 tools/test_mutmut_grafana.py\n")
    assert violations(split_install) == [], \
        violations(split_install)
    split_run = (
        "jobs:\n  a:\n    steps:\n      - run: |\n"
        "          python3 \\\n"
        "            tools/test_mutmut_grafana.py\n")
    assert violations(split_run) == [
        "a:tools/test_mutmut_grafana.py"], violations(split_run)
    same_job_unpinned = (
        "jobs:\n  a:\n    steps:\n      - run: python3 -m pip "
        "install --quiet pytest\n      - run: python3 "
        "tools/test_mutmut_grafana.py\n")
    assert violations(same_job_unpinned) == [
        "a:tools/test_mutmut_grafana.py"], \
        violations(same_job_unpinned)

# [utest->req~req-058~1]
def test_mutmut_baseline_slots_444_exact():
    # Smoke 52219030748: inside the enhanced baseline the
    # runner marker ENHANCED_BASELINE_ACTIVE=1 is inherited,
    # so slot controls must run with marker and slots
    # cleared, restored exact in an outer finally.
    saved = {k: os.environ.pop(k, None) for k in
             ("ENHANCED_BASELINE_ACTIVE",
              "MUTMUT_BASELINE_SLOTS")}
    assert "ENHANCED_BASELINE_ACTIVE" not in os.environ
    assert "MUTMUT_BASELINE_SLOTS" not in os.environ
    try:
        _mutmut_baseline_slots_444_exact_body()
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _mutmut_baseline_slots_444_exact_body():
    # #444 proof 52176997157 group0: sequential workflow
    # baselines took ~28min inside step 5, then all 8 shards
    # launched their enhanced full-suite baselines at once on
    # a 4-core runner; shard7 baseline failed 1/275 under
    # contention ~5min after launch, exit-incomplete rc=1
    # with no failure name in the bounded tail, and the
    # zero-row cache skip was misreported checkpoint-lost.
    # Subset smoke at parallel 2 on the same head was clean.
    # Controls: baseline concurrency is slot-bounded (workflow
    # pins 2), waiting/running phases emit progress lines,
    # child-tail surfacing keeps the FAILED summary line, the
    # dead-shard branch prints the shard out tail, and a
    # zero-row checkpoint skip is not checkpoint-lost.
    import fcntl, importlib.util, time
    spec = importlib.util.spec_from_file_location(
        "mutmut_runner_444",
        os.path.join(ROOT, "tools/mutmut_runner.py"))
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)
    wf = _wf("mutmut-parallel.yml")
    assert "MUTMUT_BASELINE_SLOTS=2" in wf, \
        "test_mutmut_baseline_slots_444_exact: workflow does " \
        "not bound enhanced baseline concurrency (#444)"
    with tempfile.TemporaryDirectory() as td:
        # slot held by another process: acquire waits, calls
        # progress, then rejects by name at its bound
        held = open(os.path.join(
            td, "enhanced-baseline-slot-0.lock"), "w")
        fcntl.flock(held, fcntl.LOCK_EX)
        seen = []
        try:
            mr._acquire_baseline_slot(
                1, td, wait_s=0.35,
                progress=lambda waited: seen.append(waited))
            raise AssertionError("full baseline slot acquired")
        except RuntimeError as e:
            assert str(e).startswith(
                "REJECT enhanced-baseline-slot-timeout"), e
        assert seen, "no waiting progress callback"
        # nested baseline inside a baseline child never waits
        os.environ["ENHANCED_BASELINE_ACTIVE"] = "1"
        try:
            assert mr._acquire_baseline_slot(
                1, td, wait_s=0.1) is None
        finally:
            del os.environ["ENHANCED_BASELINE_ACTIVE"]
        fcntl.flock(held, fcntl.LOCK_UN); held.close()
        # slots=0 is the unbounded local default; negative is
        # a config error and rejects by name, never unbounded
        assert mr._acquire_baseline_slot(0, td) is None
        try:
            mr._acquire_baseline_slot(-1, td)
            raise AssertionError("negative baseline slots accepted")
        except RuntimeError as e:
            assert str(e).startswith(
                "REJECT enhanced-baseline-slots"), e
        fd = mr._acquire_baseline_slot(1, td, wait_s=1)
        assert fd is not None
        os.close(fd)
        # child tail keeps the FAILED summary past the window
        tail_path = os.path.join(td, "child.out")
        open(tail_path, "w").write(
            "FAILED tools/test_x.py::test_boom - assert 1 == 2\n"
            + "y" * 9000 + "\n1 failed, 275 passed in 300s\n")
        tail = mr._child_tail(tail_path)
        assert "FAILED tools/test_x.py::test_boom" in tail, tail
        assert "1 failed, 275 passed" in tail, tail
        assert len(tail) <= 4000, len(tail)
    # engine phase lines: baseline start + progress while the
    # forked baseline runs, enumeration named after it
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "target.py"), "w").write(
            "def add(a, b):\n    return a + b\n")
        open(os.path.join(td, "test_target.py"), "w").write(
            "import time, target\n"
            "def test_slow():\n    time.sleep(2.2)\n"
            "    assert target.add(2, 3) == 5\n")
        saved = os.getcwd(); os.chdir(td)
        os.environ["MUTMUT_PHASE_PROGRESS_S"] = "1"
        try:
            import contextlib, io
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mr.main(
                    ["--enhanced", "--paths-to-mutate",
                     "target.py", "--tests-dir", ".",
                     "--test-files", "test_target.py"])
            out = buf.getvalue()
        finally:
            os.chdir(saved)
            del os.environ["MUTMUT_PHASE_PROGRESS_S"]
        assert rc == 0, (rc, out)
        assert "enhanced-phase baseline-start" in out, out
        # #207 smoke 52230224604 survivor 9461 exact diff
        # (checkpoint cache): progress elapsed_s sign flip
        # last_progress-start -> last_progress+start at
        # tools/mutmut_runner.py:604; value must be the small
        # real elapsed seconds, not a monotonic-clock sum
        phase = [ln for ln in out.splitlines() if ln.startswith(
            "enhanced-phase baseline elapsed_s=")]
        assert phase and all(
            ln.split("=", 1)[1].isdigit() and
            0 <= int(ln.split("=", 1)[1]) <= 120
            for ln in phase), out
        assert "enhanced-enumeration" in out, out
    # invalid slot config rejects by name before any baseline;
    # a nested baseline restores the inherited active marker
    # instead of deleting it (cubic P0 on this PR)
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "target.py"), "w").write(
            "def add(a, b):\n    return a + b\n")
        open(os.path.join(td, "test_target.py"), "w").write(
            "import target\n"
            "def test_add():\n"
            "    assert target.add(2, 3) == 5\n")
        saved = os.getcwd(); os.chdir(td)
        os.environ["MUTMUT_BASELINE_SLOTS"] = "not-a-number"
        try:
            import contextlib, io
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mr.main(
                    ["--enhanced", "--paths-to-mutate",
                     "target.py", "--tests-dir", ".",
                     "--test-files", "test_target.py"])
            assert rc == 1, (rc, buf.getvalue())
            assert ("REJECT enhanced-baseline-slots "
                    "value='not-a-number'") in buf.getvalue(), \
                buf.getvalue()
        finally:
            del os.environ["MUTMUT_BASELINE_SLOTS"]
        os.environ["ENHANCED_BASELINE_ACTIVE"] = "outer"
        try:
            import contextlib, io
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mr.main(
                    ["--enhanced", "--paths-to-mutate",
                     "target.py", "--tests-dir", ".",
                     "--test-files", "test_target.py"])
            assert rc == 0, (rc, buf.getvalue())
            assert os.environ.get(
                "ENHANCED_BASELINE_ACTIVE") == "outer", \
                "inherited baseline marker not restored"
        finally:
            os.chdir(saved)
            del os.environ["ENHANCED_BASELINE_ACTIVE"]
    # dead-shard branch: out tail surfaced in the job log and
    # zero-row checkpoint skip accepted, rows>0 skip still lost
    dead = wf[wf.index("if [ $lv_rc -eq 1 ]; then"):]
    dead = dead[:dead.index("exit 1; fi") + len("exit 1; fi")]
    assert "shard $shard out tail" in dead, dead
    def dead_case(rows):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "s26"))
            open(os.path.join(td, "s26", "out"), "w").write(
                "cache-clearing\nFAILED x::test_boom\n")
            if rows is not None:
                con = sqlite3.connect(os.path.join(
                    td, "s26", ".mutmut-cache"))
                con.execute("CREATE TABLE Mutant "
                            "(id INTEGER, status TEXT)")
                con.executemany(
                    "INSERT INTO Mutant VALUES (?, ?)",
                    [(i, "untested") for i in range(rows)])
                con.commit(); con.close()
            branch = dead
            script = (
                "shard=26; lv_rc=1; pids=''; "
                "SHARD_ROOT=%s MUTMUT_CKPT_TMP=%s\n"
                "sleep() { :; }\n"
                "checkpoint_wait() { echo checkpoint_wait; }\n"
                "checkpoint_all() { echo 26 > "
                "%s/checkpoint.skips; echo checkpoint_all; }\n"
                "shipper_stop() { echo shipper_stop; }\n"
                "progress_body() { echo progress_body; }\n"
                "ship_patch() { echo ship_patch; }\n"
                "%s\n" % (td, td, td, branch))
            r = subprocess.run(["bash", "-c", script],
                               capture_output=True, text=True,
                               timeout=60)
            return r.returncode, r.stdout + r.stderr
    rc, got = dead_case(0)
    assert rc == 1 and "FAILED x::test_boom" in got, got
    assert "checkpoint-lost" not in got, got
    rc, got = dead_case(3)
    assert rc == 1 and "FAILED x::test_boom" in got, got
    assert "REJECT checkpoint-lost shard-death shard=26" \
        in got, got


# [utest->req~req-058~1]
def test_207_444_baseline_slots_inherited_env_exact():
    # Subset smoke 52219030748 (head d9c8b629): both shards
    # died in the enhanced baseline, 1 failed/281 passed,
    # test_mutmut_baseline_slots_444_exact AssertionError
    # full baseline slot acquired, diag 0/0 skipped-empty=0,1.
    # The runner sets ENHANCED_BASELINE_ACTIVE=1 before the
    # forked baseline so nested baselines never wait on
    # slots; the #444 test must clear that inherited marker
    # (and MUTMUT_BASELINE_SLOTS=2) for its own controls and
    # restore both exact afterwards, never delete them.
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    phrase = ("444 inherited-env isolation: subset smoke "
              "52219030748 enhanced baseline failed "
              "test_mutmut_baseline_slots_444_exact full "
              "baseline slot acquired under inherited "
              "ENHANCED_BASELINE_ACTIVE, wrapper clears and "
              "restores marker and slots exact")
    assert phrase in plan, \
        "test_207_444_baseline_slots_inherited_env_exact: " \
        "PLAN fold missing (#444/#207)"
    saved = {k: os.environ.get(k) for k in
             ("ENHANCED_BASELINE_ACTIVE",
              "MUTMUT_BASELINE_SLOTS")}
    os.environ["ENHANCED_BASELINE_ACTIVE"] = "outer-444"
    os.environ["MUTMUT_BASELINE_SLOTS"] = "2"
    try:
        test_mutmut_baseline_slots_444_exact()
        assert os.environ.get(
            "ENHANCED_BASELINE_ACTIVE") == "outer-444", \
            "inherited baseline marker not restored exact"
        assert os.environ.get(
            "MUTMUT_BASELINE_SLOTS") == "2", \
            "inherited baseline slots not restored exact"
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _kill_207_proof52176997157_runner_exact_body():
    # Proof 52176997157 killable runner survivors (92, keyed by
    # exact file:line+diff in docs/mutmut-survivors-207.md,
    # re-keyed to main fc9fb499): marker/order/capture exact,
    # fake /proc ownership, fake-clock sweep/kill-group
    # deadlines, redaction boundary, exact print+flush calls,
    # forked-worker chunking/drain/grandchild/timeout/orphan
    # fixtures, _parse_enhanced opts exact, fake-mutmut
    # main_enhanced baseline/enumeration/done/counts/rerun/
    # survived/crash/timeout/unreaped/coverage exact, verdict
    # fixture text and verdict-identity label/hash exact.
    # Each mutant applied alone reds this test; green
    # unmutated.
    import importlib.util, inspect, re, types
    spec = importlib.util.spec_from_file_location(
        "mutmut_runner_52176997157",
        os.path.join(ROOT, "tools/mutmut_runner.py"))
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)
    prints = []
    mr.print = lambda *a, **k: prints.append((a, k))
    # initial child-output state + shard marker exact
    assert mr._last_child_output == [""], mr._last_child_output
    assert mr._dump_child_tail() == "" and prints == [], prints
    assert mr._cli_entry == [False], mr._cli_entry
    saved_marker_env = os.environ.pop(
        "ENHANCED_SHARD_MARKER", None)
    try:
        marker = mr._ensure_shard_marker()
        assert re.fullmatch(
            r"enh-\d+-[0-9a-f]{16}", marker), marker
        assert os.environ["ENHANCED_SHARD_MARKER"] == marker
        assert mr._ensure_shard_marker() == marker
    finally:
        # keep the generated marker exported regardless of
        # any marker an earlier test left in the env: the
        # module cache holds this marker and fork
        # descendants below must inherit the same one
        os.environ["ENHANCED_SHARD_MARKER"] = marker
    # cheapest-first order: equal-cost ties keep input order
    assert mr.order_tests(
        ["b", "a", "c"], {"a": 1.0, "b": 1.0, "c": 0.5}) == \
        ["c", "b", "a"]
    assert mr.order_tests(["y", "x"], {}) == ["y", "x"]
    # return-annotation sites are excluded exact; body kept
    _tree, sites = mr.capture_sites(
        "f.py", "def f() -> 1:\n    return 2\n")
    assert [(s[0], s[1], s[2], s[5], s[6]) for s in sites] == \
        [(1, 0, "    return 2", "2", "3")], sites
    # defaults exact (proc root, sweep deadline, runner cap)
    assert inspect.signature(
        mr._ancestor_pids).parameters["proc_root"].default \
        == "/proc"
    assert inspect.signature(
        mr.sweep_orphans).parameters["deadline_s"].default \
        == 5.0
    assert inspect.signature(
        mr.run_tests_forked).parameters["cap_s"].default \
        == 300.0
    # fake /proc: ancestor chain + ownership boundaries
    with tempfile.TemporaryDirectory() as td:
        def stat(pid, ppid, pgrp=999, session=888):
            os.makedirs(os.path.join(td, str(pid)),
                        exist_ok=True)
            open(os.path.join(td, str(pid), "stat"),
                 "w").write(
                     f"{pid} (x) S {ppid} {pgrp} {session}\n")
        stat(os.getpid(), 500); stat(500, 2)
        stat(2, 1); stat(1, 0)
        assert mr._ancestor_pids(td) == \
            {os.getpid(), 500, 2, 1}
        stat(201, 1, pgrp=100, session=999)
        stat(202, 1, pgrp=999, session=100)
        stat(203, 1, pgrp=999, session=888)
        stat(204, 2, pgrp=999, session=888)
        stat(205, 1, pgrp=999, session=888)
        stat(206, 207, pgrp=999, session=888)
        stat(207, 100, pgrp=999, session=888)
        assert mr._shard_owned(td, 201, None, 100) is True
        assert mr._shard_owned(td, 202, None, 100) is True
        assert mr._shard_owned(td, 203, None, 100) is False
        assert mr._shard_owned(td, 204, None, 2) is True
        assert mr._shard_owned(td, 205, None, 1) is False
        assert mr._shard_owned(td, 206, None, 100) is True
    # sweep deadline: at exactly the deadline it rejects,
    # with no sleep first
    with tempfile.TemporaryDirectory() as td:
        proc = os.path.join(td, "proc")
        os.makedirs(os.path.join(proc, "999999"))
        os.symlink(td, os.path.join(proc, "999999", "cwd"))
        open(os.path.join(proc, "999999", "environ"),
             "wb").write(b"ENHANCED_SHARD_MARKER=" +
                         mr._ensure_shard_marker().encode() +
                         b"\0")
        clock_vals = [100.0, 105.0]
        sleeps = []
        real_time = mr.time
        mr.time = types.SimpleNamespace(
            monotonic=lambda: clock_vals.pop(0)
            if clock_vals else 106.0,
            sleep=lambda s: sleeps.append(s))
        try:
            try:
                mr.sweep_orphans(td, proc_root=proc,
                                 deadline_s=5.0)
                raise AssertionError("dirty sweep accepted")
            except RuntimeError as e:
                assert str(e) == (
                    f"REJECT enhanced-orphan-sweep root={td} "
                    "remaining=[999999] killed=[]"), e
        finally:
            mr.time = real_time
        assert sleeps == [], sleeps
    # kill-group deadlines exact on a fake clock: SIGTERM
    # stage 5s, SIGKILL stage 2s, loop strictly before each
    fake_now = [0.0]
    killpg_calls, waitpid_calls, group_sleeps = [], [], []
    real_time = mr.time
    real_killpg, real_waitpid = os.killpg, os.waitpid
    real_gone = mr._group_gone
    mr.time = types.SimpleNamespace(
        monotonic=lambda: fake_now[0],
        sleep=lambda s: (group_sleeps.append(s),
                         fake_now.__setitem__(
                             0, fake_now[0] + 1.0)))
    os.killpg = lambda pid, sig: killpg_calls.append(
        (pid, sig, fake_now[0]))
    os.waitpid = lambda pid, opts: (
        waitpid_calls.append((pid, opts)), (0, 0))[1]
    mr._group_gone = lambda pid: False
    try:
        try:
            mr._kill_group(4242)
            raise AssertionError("live group accepted")
        except RuntimeError as e:
            assert str(e) == (
                "REJECT enhanced-worker-group pid=4242 "
                "still-present-after-sigkill"), e
    finally:
        mr.time = real_time
        os.killpg, os.waitpid = real_killpg, real_waitpid
        mr._group_gone = real_gone
    import signal as _signal
    assert killpg_calls == [
        (4242, _signal.SIGTERM, 0.0),
        (4242, _signal.SIGKILL, 5.0)], killpg_calls
    assert waitpid_calls == \
        [(4242, os.WNOHANG)] * 7, waitpid_calls
    assert group_sleeps == [0.02] * 7, group_sleeps
    assert fake_now[0] == 7.0, fake_now
    # child tail: utf-8 replace + redaction word/length exact
    tail_env = {"MY_TOKEN": "TOKENVAL123",
                "MY_SECRET": "SECRETVAL123",
                "MY_PASSWORD": "PASSVAL1234",
                "MY_KEY": "KEYVAL12345",
                "EXACT_TOKEN": "12345678",
                "SHORT_TOKEN": "7654321",
                "BENIGN_NAME": "BENIGNVAL123"}
    saved_env = {k: os.environ.get(k) for k in tail_env}
    os.environ.update(tail_env)
    try:
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "out")
            open(path, "wb").write(
                b"head \xff TOKENVAL123 SECRETVAL123 "
                b"PASSVAL1234 KEYVAL12345 12345678 7654321 "
                b"BENIGNVAL123\n")
            assert mr._child_tail(path) == (
                "head � [redacted] [redacted] [redacted] "
                "[redacted] [redacted] 7654321 "
                "BENIGNVAL123\n")
    finally:
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    prints.clear()
    mr._last_child_output[0] = "tail-text"
    assert mr._dump_child_tail() == "tail-text"
    assert prints == [(("enhanced child output tail:\n"
                         "tail-text",), {"flush": True})], prints
    # _parse_enhanced opts dict exact + named rejects exact
    assert mr._parse_enhanced([
        "--use-coverage",
        "--paths-to-mutate", "a.py,b.py",
        "--tests-dir", "clean,tools",
        "--test-files", "t1.py,t2.py",
        "--rerun-all",
        "--baseline-s", "2.5", "--config", "cfg.py"]) == {
        "paths": ["a.py", "b.py"],
        "tests_dirs": ["clean", "tools"],
        "test_files": ["t1.py", "t2.py"],
        "use_coverage": True, "rerun_all": True,
        "baseline_s": 2.5, "config": "cfg.py",
        "config_explicit": True}
    try:
        mr._parse_enhanced(["--paths-to-mutate"])
        raise AssertionError("missing value accepted")
    except RuntimeError as e:
        assert str(e) == (
            "REJECT enhanced-arg missing-value "
            "arg='--paths-to-mutate'"), e
    prints.clear()
    assert mr.main(["--verdict-identity-gate", "x"]) == 1
    assert prints == [(("REJECT enhanced-arg arg='x'",),
                       {"flush": True})], prints
    # forked worker fixtures (real fork, small bounds)
    import time as _time
    saved_cwd = os.getcwd()
    with tempfile.TemporaryDirectory() as td:
        os.chdir(td)
        try:
            open("test_fix.py", "w").write(
                "def test_ok():\n    assert True\n")
            # multi-chunk payload: os.read returns 7-byte
            # pieces; read size + mkstemp prefix exact
            real_read = os.read
            read_sizes, prefixes = [], []
            import tempfile as _tempfile
            real_mkstemp = _tempfile.mkstemp
            os.read = lambda fd, n: (
                read_sizes.append(n),
                real_read(fd, min(n, 7)))[1]
            _tempfile.mkstemp = lambda **kw: (
                prefixes.append(kw.get("prefix")),
                real_mkstemp(**kw))[1]
            prints.clear()
            try:
                rc, durations, elapsed = \
                    mr.run_tests_forked(
                        ["test_fix.py::test_ok"],
                        timeout_s=10.0, cap_s=10.0)
            finally:
                os.read = real_read
                _tempfile.mkstemp = real_mkstemp
            assert rc == 0, rc
            assert set(durations) == {"test_fix.py::test_ok"}
            assert 0 <= elapsed < 5, elapsed
            assert read_sizes and \
                set(read_sizes) == {65536}, read_sizes
            assert prefixes == ["enh-child-"], prefixes
            assert prints == [], prints
            # drain path: first select reports not-ready
            # after the child exits, payload drains in
            # 7-byte pieces, exactly one not-ready drain
            # select ends the drain loop
            open("test_gc.py", "w").write(
                "import os, time\n"
                "def test_gc():\n"
                "    if os.fork() == 0:\n"
                "        time.sleep(3); os._exit(0)\n"
                "    assert True\n")
            import select as _select
            real_select = _select.select
            select_calls = []
            drain_not_ready = [0]
            def fake_select(r, w, x, t):
                select_calls.append(t)
                if t > 0:
                    _time.sleep(0.2)
                    return ([], [], [])
                result = real_select(r, w, x, t)
                if t == 0 and not result[0]:
                    drain_not_ready[0] += 1
                    if drain_not_ready[0] > 1:
                        raise RuntimeError(
                            "drain select repeated")
                return result
            read_sizes.clear()
            os.read = lambda fd, n: (
                read_sizes.append(n),
                real_read(fd, min(n, 7)))[1]
            _select.select = fake_select
            try:
                rc, durations, elapsed = \
                    mr.run_tests_forked(
                        ["test_gc.py::test_gc"],
                        timeout_s=10.0, cap_s=10.0)
            finally:
                os.read = real_read
                _select.select = real_select
            assert rc == 0, rc
            assert set(durations) == {"test_gc.py::test_gc"}
            assert read_sizes and \
                set(read_sizes) == {65536}, read_sizes
            assert drain_not_ready[0] == 1, drain_not_ready
            # grandchild holds the pipe open: a complete
            # payload returns at once, never waits it out
            open("test_gc.py", "w").write(
                "import os, time\n"
                "def test_gc():\n"
                "    if os.fork() == 0:\n"
                "        time.sleep(3); os._exit(0)\n"
                "    assert True\n")
            # select blocks until ready: a complete payload
            # must break at once, never select again on the
            # grandchild-held pipe
            _select.select = lambda r, w, x, t: \
                real_select(r, w, x, 5)
            try:
                rc, _d, elapsed = mr.run_tests_forked(
                    ["test_gc.py::test_gc"],
                    timeout_s=2.0, cap_s=2.0)
            finally:
                _select.select = real_select
            assert rc == 0 and elapsed < 0.9, (rc, elapsed)
            # timeout at exactly the cap is a timeout,
            # message exact
            open("test_hang.py", "w").write(
                "import time\n"
                "def test_hang():\n    time.sleep(30)\n")
            try:
                mr.run_tests_forked(
                    ["test_hang.py::test_hang"],
                    timeout_s=0.3, cap_s=0.3)
                raise AssertionError("hang accepted")
            except mr.EnhancedTimeout as e:
                assert str(e) == (
                    "REJECT enhanced-timeout bound_s=0.3 "
                    "nodeids=1"), e
            # timeout orphan sweep print exact + orphan gone
            open("spawner.py", "w").write(
                "import os, time\n"
                "open('spawner.pid', 'w').write("
                "str(os.getpid()))\n"
                "time.sleep(30)\n")
            open("test_hang3.py", "w").write(
                "import os, subprocess, sys, time\n"
                "def test_hang3():\n"
                "    subprocess.Popen("
                "[sys.executable, 'spawner.py'],"
                " start_new_session=True)\n"
                "    for _ in range(200):\n"
                "        if os.path.exists('spawner.pid'):\n"
                "            break\n"
                "        time.sleep(0.05)\n"
                "    time.sleep(30)\n")
            if os.path.exists("spawner.pid"):
                os.unlink("spawner.pid")
            prints.clear()
            try:
                mr.run_tests_forked(
                    ["test_hang3.py::test_hang3"],
                    timeout_s=12.0, cap_s=15.0)
                raise AssertionError("hang accepted")
            except mr.EnhancedTimeout:
                pass
            spawner_pid = int(open("spawner.pid").read())
            assert prints == [(
                (f"enhanced-orphan-sweep "
                 f"killed=[{spawner_pid}] after=timeout",),
                {"flush": True})], prints
            try:
                os.kill(spawner_pid, 0)
                raise AssertionError("timeout orphan alive")
            except ProcessLookupError:
                pass
            # normal-path orphan sweep print exact
            open("test_orphan.py", "w").write(
                "import os, subprocess, sys, time\n"
                "def test_orphan():\n"
                "    subprocess.Popen("
                "[sys.executable, 'spawner.py'],"
                " start_new_session=True)\n"
                "    for _ in range(100):\n"
                "        if os.path.exists('spawner.pid'):\n"
                "            break\n"
                "        time.sleep(0.05)\n")
            if os.path.exists("spawner.pid"):
                os.unlink("spawner.pid")
            prints.clear()
            rc, _d, _e = mr.run_tests_forked(
                ["test_orphan.py::test_orphan"],
                timeout_s=10.0, cap_s=10.0)
            assert rc == 0, rc
            spawner_pid = int(open("spawner.pid").read())
            assert prints == [(
                (f"enhanced-orphan-sweep "
                 f"killed=[{spawner_pid}]",),
                {"flush": True})], prints
            # crash verdict: a non-exited status with a
            # payload is a crash, never a pass
            real_wifexited = os.WIFEXITED
            real_wexitstatus = os.WEXITSTATUS
            os.WIFEXITED = lambda s: False
            os.WEXITSTATUS = lambda s: 0
            try:
                try:
                    mr.run_tests_forked(
                        ["test_fix.py::test_ok"],
                        timeout_s=10.0, cap_s=10.0)
                    raise AssertionError("crash accepted")
                except mr.EnhancedCrash as e:
                    assert re.fullmatch(
                        r"REJECT enhanced-worker-crash "
                        r"pid=\d+ death=status=0 status=0 payload_bytes=\d+",
                        str(e)), e
            finally:
                os.WIFEXITED = real_wifexited
                os.WEXITSTATUS = real_wexitstatus
        finally:
            os.chdir(saved_cwd)
    # warm bytecode (#431) + config-missing reject exact:
    # pycache tree kept whole, never deleted at engine start
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "a", "b", "__pycache__"))
        os.makedirs(os.path.join(td, "c", "__pycache__"))
        os.makedirs(os.path.join(td, "targetdir"))
        os.symlink(os.path.join(td, "targetdir"),
                   os.path.join(td, "a", "__pycache__"))
        open(os.path.join(td, "c", "__pycache__", "x"),
             "w").write("x")
        open(os.path.join(td, "a", "b", "__pycache__", "y"),
             "w").write("y")
        open(os.path.join(td, "__pycache__"), "w").write("f")
        os.chdir(td)
        try:
            try:
                mr._main_enhanced([
                    "--paths-to-mutate", "target.py",
                    "--config", "no-such-config.py"])
                raise AssertionError("missing config accepted")
            except RuntimeError as e:
                assert str(e) == (
                    "REJECT enhanced-config-missing "
                    "path='no-such-config.py'"), e
        finally:
            os.chdir(saved_cwd)
        assert os.path.exists(
            os.path.join(td, "c", "__pycache__", "x"))
        assert os.path.islink(
            os.path.join(td, "a", "__pycache__"))
        assert os.path.exists(os.path.join(
            td, "a", "b", "__pycache__", "y"))
        assert os.path.isfile(os.path.join(td, "__pycache__"))
    # fake-mutmut main_enhanced harness
    def fake_run(ids, cached, fork_results, argv_extra=(),
                 config_text=None, baseline=True,
                 waitpid_seq=None):
        td = tempfile.mkdtemp()
        open(os.path.join(td, "target.py"), "w").write(
            "x = 1\n")
        open(os.path.join(td, "test_target.py"), "w").write(
            "def test_ok():\n    assert True\n")
        if config_text is not None:
            open(os.path.join(td, "cfg.py"), "w").write(
                config_text)
        fork_calls, updates, config_kwargs = [], [], []
        fake = types.ModuleType("mutmut")
        fake.__path__ = []
        fake_cache = types.ModuleType("mutmut.cache")
        import importlib.machinery as _mach
        fake.__spec__ = _mach.ModuleSpec("mutmut", None)
        fake_cache.__spec__ = _mach.ModuleSpec(
            "mutmut.cache", None)
        class FakeConfig:
            def __init__(self, **kw):
                self.__dict__.update(kw)
                config_kwargs.append(kw)
        class FakeCtx:
            def __init__(self, **kw):
                self.__dict__.update(kw)
                self.skip = False
                self.current_line_index = 0
        fake.Config = FakeConfig
        fake.Context = FakeCtx
        fake.mutations_by_type = {}
        fake.add_mutations_by_file = (
            lambda by_file, filename, synonyms, config:
            by_file.__setitem__(filename, list(ids)))
        fake.read_coverage_data = lambda: {"target.py": {}}
        fake.check_coverage_data_filepaths = \
            lambda data: None
        fake_cache.db = types.SimpleNamespace(provider=None)
        fake_cache.cached_hash_of_tests = lambda: "h"
        fake_cache.cached_test_time = lambda: None
        fake_cache.hash_of_tests = lambda dirs: "h"
        fake_cache.set_cached_test_time = \
            lambda *a: None
        fake_cache.update_line_numbers = lambda f: None
        # #477: exact-reader seam, stateful so terminal
        # reconciliation reads the updates back exact
        state = dict(cached)
        def fake_exact(filename, mids, tests_hash,
                       cache_path=".mutmut-cache"):
            return {m: state.get(m, "untested")
                    for m in mids}
        def fake_update(**kw):
            updates.append(kw)
            state[kw["mutation_id"]] = kw["status"]
        fake_cache.update_mutant_status = fake_update
        fake.cache = fake_cache
        results = list(fork_results)
        def fake_forked(nodeids, timeout_s, cap_s=300.0,
                        progress_label=None):
            fork_calls.append((list(nodeids), timeout_s,
                               cap_s, progress_label))
            result = results.pop(0)
            if isinstance(result, BaseException):
                raise result
            return result
        saved_modules = {k: sys.modules.get(k) for k in
                         ("mutmut", "mutmut.cache")}
        saved_forked = mr.run_tests_forked
        saved_capture = mr.capture_sites
        saved_mutated = mr.mutated_source
        saved_exact = mr.cached_statuses_exact
        saved_waitpid = os.waitpid
        saved_slots = os.environ.get("MUTMUT_BASELINE_SLOTS")
        sys.modules["mutmut"] = fake
        sys.modules["mutmut.cache"] = fake_cache
        mr.run_tests_forked = fake_forked
        mr.cached_statuses_exact = fake_exact
        mr.capture_sites = (
            lambda filename, source, config=None: (None, [
                (m.line_number, m.index, m.line, None,
                 "value", "1", "2") for m in ids]))
        mr.mutated_source = (
            lambda tree, site, remove_newline=False: "x = 1\n")
        if waitpid_seq is not None:
            seq = list(waitpid_seq)
            os.waitpid = lambda pid, opts: seq.pop(0)
        os.environ["MUTMUT_BASELINE_SLOTS"] = "0"
        argv = ["--paths-to-mutate", "target.py",
                "--tests-dir", ".",
                "--test-files", "test_target.py"]
        if baseline:
            argv += ["--baseline-s", "10"]
        argv += list(argv_extra)
        if config_text is not None:
            argv += ["--config", "cfg.py"]
        prints.clear()
        os.chdir(td)
        rc, error = None, None
        try:
            rc = mr._main_enhanced(argv)
        except BaseException as e:  # noqa: BLE001
            error = e
        finally:
            os.chdir(saved_cwd)
            mr.run_tests_forked = saved_forked
            mr.capture_sites = saved_capture
            mr.mutated_source = saved_mutated
            mr.cached_statuses_exact = saved_exact
            os.waitpid = saved_waitpid
            for k, mod in saved_modules.items():
                if mod is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = mod
            if saved_slots is None:
                os.environ.pop("MUTMUT_BASELINE_SLOTS", None)
            else:
                os.environ["MUTMUT_BASELINE_SLOTS"] = \
                    saved_slots
        return {"rc": rc, "error": error,
                "prints": list(prints),
                "fork_calls": fork_calls, "updates": updates,
                "config_kwargs": config_kwargs, "td": td}
    import collections as _collections
    _Mid = _collections.namedtuple(
        "_Mid", "line_number index line")
    def mid(line, index=0):
        return _Mid(line, index, "x = 1")
    def enum_print(ids, baseline_s="10.000"):
        digest = mr.enumeration_hash([
            ("target.py", m.line_number, m.index, m.line)
            for m in ids])
        return ((f"enhanced-enumeration mutants={len(ids)} "
                 f"hash={digest} baseline_s={baseline_s}",),
                {"flush": True}), digest
    # baseline (uncached) + cached-count + done exact
    ids = [mid(0), mid(1)]
    run = fake_run(
        ids, {ids[0]: "legacy_status"},
        [(0, {"t": 0.1}, 1.234), (0, {}, 0.01)],
        baseline=False)
    assert run["error"] is None, run["error"]
    assert run["rc"] == 2, run
    assert run["fork_calls"][0][0] == ["test_target.py"]
    assert run["fork_calls"][0][1] == 600.0, run["fork_calls"]
    assert run["fork_calls"][0][3] == "baseline"
    eprint, digest = enum_print(ids, "1.234")
    assert run["prints"][0] == (
        ("enhanced-phase baseline-start slots=0",),
        {"flush": True}), run["prints"]
    assert run["prints"][1] == (
        ("enhanced-baseline elapsed_s=1.234 costs=1",),
        {"flush": True}), run["prints"]
    assert run["prints"][2] == (
        ("enhanced-phase enumeration-start",),
        {"flush": True}), run["prints"]
    assert run["prints"][3] == eprint, run["prints"]
    assert re.fullmatch(
        r"enhanced-mutant target\.py:2:0 "
        r"status=bad_survived done=2/2 elapsed_s=\d+\.\d{3}",
        run["prints"][4][0][0]), run["prints"]
    assert run["prints"][4][1] == {"flush": True}
    assert run["prints"][5] == ((
        "enhanced-done total=2 counts={'ok_killed': 0, "
        "'bad_survived': 1, 'ok_suspicious': 0, "
        "'bad_timeout': 0, 'skipped': 0, "
        f"'legacy_status': 1}} hash={digest}",),
        {"flush": True}), run["prints"]
    assert len(run["prints"]) == 6, run["prints"]
    # survived verdict exact (rc0 -> bad_survived, code 2)
    ids = [mid(0)]
    run = fake_run(ids, {}, [(0, {}, 0.01)])
    assert run["error"] is None and run["rc"] == 2, run
    assert run["updates"][0]["status"] == "bad_survived"
    # rerun-all: a killed first run never reruns; config
    # module name exact; nodeids from pre_mutation exact
    config_text = (
        "open('cfgname.txt', 'w').write(__name__)\n"
        "def pre_mutation(context):\n"
        "    context.config.test_command += "
        "' \"test_target.py::test_ok\"'\n")
    ids = [mid(0)]
    run = fake_run(ids, {}, [(1, {}, 0.01)],
                   argv_extra=["--rerun-all"],
                   config_text=config_text)
    assert run["error"] is None and run["rc"] == 0, run
    assert len(run["fork_calls"]) == 1, run["fork_calls"]
    assert run["fork_calls"][0][0] == ["test_target.py::test_ok"]
    assert run["updates"][0]["status"] == "ok_killed"
    assert open(os.path.join(
        run["td"], "cfgname.txt")).read() == \
        "mutmut_config_enhanced"
    # rerun-all positive: survived then killed on full suite
    run = fake_run(ids, {}, [(0, {}, 0.01), (1, {}, 0.01)],
                   argv_extra=["--rerun-all"],
                   config_text=config_text)
    assert run["error"] is None and run["rc"] == 0, run
    assert [c[0] for c in run["fork_calls"]] == [
        ["test_target.py::test_ok"], ["test_target.py"]]
    assert run["updates"][0]["status"] == "ok_killed"
    # worker-crash print exact, verdict killed
    ids = [mid(4, 2)]
    run = fake_run(ids, {}, [mr.EnhancedCrash("boom")])
    assert run["error"] is None and run["rc"] == 0, run
    assert (("REJECT enhanced-worker-crash "
             "mutant=target.py:5:2 verdict=ok_killed",),
            {"flush": True}) in run["prints"], run["prints"]
    assert (("enhanced-worker-crash-detail crash=boom",),
            {"flush": True}) in run["prints"], run["prints"]
    assert run["updates"][0]["status"] == "ok_killed"
    # survived + timeout exit code exact (2 | 4 = 6)
    ids = [mid(0), mid(1)]
    run = fake_run(ids, {}, [(0, {}, 0.01),
                             mr.EnhancedTimeout("slow")])
    assert run["error"] is None and run["rc"] == 6, run
    assert [u["status"] for u in run["updates"]] == [
        "bad_survived", "bad_timeout"]
    # unreaped-children loop counts every exited child
    ids = [mid(0)]
    run = fake_run(ids, {}, [(0, {}, 0.01)],
                   waitpid_seq=[(111, 0), (222, 0), (0, 0)])
    assert isinstance(run["error"], RuntimeError), run
    assert str(run["error"]) == (
        "REJECT enhanced-unreaped-children "
        "unreaped=2 bound=1"), run["error"]
    # coverage covered-lines starts as an empty dict exact
    ids = [mid(0)]
    run = fake_run(ids, {}, [(1, {}, 0.01)],
                   argv_extra=["--use-coverage"])
    assert run["error"] is None and run["rc"] == 0, run
    assert run["config_kwargs"][0][
        "covered_lines_by_filename"] == {}
    assert type(run["config_kwargs"][0][
        "covered_lines_by_filename"]) is dict
    # verdict-identity fixture text exact
    with tempfile.TemporaryDirectory() as td:
        mr._verdict_identity_fixture(td)
        expected_tests = "import target\n\n\ndef test_all():\n"
        for i in range(8):
            for a in (i - 1, i, i + 1):
                x = (a + i + 2) * 3 - 1
                expected = x + i + 1 if a > i else x - (i + 3)
                expected_tests += (
                    f"    assert target.f{i}({a}) == "
                    f"{expected}\n")
        assert open(os.path.join(
            td, "test_target.py")).read() == expected_tests
    # verdict-identity gate: hash_of_tests exact, identity
    # label exact on a planted hash mismatch
    gate_config = []
    fake = types.ModuleType("mutmut")
    fake.__path__ = []
    fake_cache = types.ModuleType("mutmut.cache")
    import importlib.machinery as _mach
    fake.__spec__ = _mach.ModuleSpec("mutmut", None)
    fake_cache.__spec__ = _mach.ModuleSpec("mutmut.cache", None)
    fake.mutmut_config = None
    fake.mutations_by_type = {}
    fake.Config = lambda **kw: (
        gate_config.append(kw),
        types.SimpleNamespace(**kw))[1]
    fake.Context = lambda **kw: types.SimpleNamespace(**kw)
    fake.add_mutations_by_file = (
        lambda by_file, filename, synonyms, config:
        by_file.__setitem__(filename, [
            types.SimpleNamespace(
                line_number=i, index=0, line=f"x{i}")
            for i in range(101)]))
    fake.run_mutation = lambda ctx, cb: "ok_killed"
    class _Pool:
        @property
        def filename(self):
            return os.path.abspath(".mutmut-cache")
    fake_cache.db = types.SimpleNamespace(
        provider=types.SimpleNamespace(pool=_Pool()))
    fake_cache.update_line_numbers = lambda f: None
    fake.cache = fake_cache
    saved_modules = {k: sys.modules.get(k) for k in
                     ("mutmut", "mutmut.cache")}
    saved_main = mr.main_enhanced
    def fake_main(argv):
        con = sqlite3.connect(".mutmut-cache")
        con.execute(
            "CREATE TABLE Mutant (id INTEGER, status TEXT)")
        con.executemany(
            "INSERT INTO Mutant VALUES (?, ?)",
            [(0, "bad_survived")] +
            [(i, "ok_killed") for i in range(1, 101)])
        con.commit(); con.close()
        return 0
    sys.modules["mutmut"] = fake
    sys.modules["mutmut.cache"] = fake_cache
    mr.main_enhanced = fake_main
    prints.clear()
    try:
        try:
            mr.verdict_identity_gate(expected_hash="wrong19")
            raise AssertionError("verdict gate accepted hash")
        except RuntimeError as e:
            reference_rows = [
                ("target.py", i, 0, f"x{i}", "ok_killed")
                for i in range(101)]
            actual_rows = [
                ("target.py", 0, 0, "x0", "bad_survived")] + \
                reference_rows[1:]
            assert str(e) == (
                "REJECT enhanced-verdict-identity expected=" +
                mr.enumeration_hash(reference_rows) +
                " actual=" +
                mr.enumeration_hash(actual_rows)), e
    finally:
        mr.main_enhanced = saved_main
        for k, mod in saved_modules.items():
            if mod is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = mod
    assert gate_config[0]["hash_of_tests"] == \
        "verdict-identity", gate_config


# [utest->req~req-062~1]
def test_kill_207_proof52176997157_runner_exact():
    # outer finally: the generated shard marker must not
    # leak into later tests/subprocesses on any path,
    # including an assertion failure inside the body
    saved_marker_env = os.environ.pop(
        "ENHANCED_SHARD_MARKER", None)
    try:
        _kill_207_proof52176997157_runner_exact_body()
    finally:
        if saved_marker_env is None:
            os.environ.pop("ENHANCED_SHARD_MARKER", None)
        else:
            os.environ["ENHANCED_SHARD_MARKER"] = \
                saved_marker_env


# [utest->req~req-062~1]
def test_kill_207_proof52176997157_partition_exact():
    # Machine-readable gate for the 113-row proof 52176997157
    # partition section (92 killed + 21 equivalent): exact
    # id/file:line/diff/result/evidence rows plus row-block
    # sha256, declared-hash equality and exact cited
    # source-line fragments; fabricated, swapped-result,
    # altered-diff, altered-evidence, altered-metadata,
    # altered-declared-hash, duplicate-metadata, prose-only,
    # fabricated-fragment and stale-line controls must
    # reject by name.
    import hashlib, re
    text = open(os.path.join(
        ROOT, "docs/mutmut-survivors-207.md")).read()
    marker = ("## Run 52176997157 partition "
              "(113 = 92 killed + 21 equivalent)")
    assert marker in text, \
        "proof 52176997157 partition section absent (#207)"
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    row_re = re.compile(
        r"(?m)^- (\d+) ([^\s:]+:\d+) diff=`([^`]+)`->`([^`]+)` "
        r"result=(killed|equivalent) evidence=(\S+)"
        r"(?: -- .*)?$")
    expected = [(5336, 'tools/governance_gate.py:399', 'if not (fn.startswith("test_") and fn.endswith(".py")):', 'if not (fn.startswith("test_") or fn.endswith(".py")):', 'killed', 'test_kill_207_proof52176997157_governance_exact:red-alone'), (8249, 'tools/mutmut_grafana.py:730', 'if time.monotonic() >= deadline:', 'if time.monotonic() > deadline:', 'equivalent', 'proof'), (8293, 'tools/mutmut_grafana.py:765', 'scan_left -= len(chunk)', 'scan_left += len(chunk)', 'killed', 'test_kill_207_proof52176997157_grafana_exact:red-alone'), (8366, 'tools/mutmut_grafana.py:826', '"push_fails": state.get("push_fails", 0)})', '"XXpush_failsXX": state.get("push_fails", 0)})', 'killed', 'test_kill_207_proof52176997157_grafana_exact:red-alone'), (8368, 'tools/mutmut_grafana.py:826', '"push_fails": state.get("push_fails", 0)})', '"push_fails": state.get("push_fails", 1)})', 'killed', 'test_kill_207_proof52176997157_grafana_exact:red-alone'), (9003, 'tools/mutmut_grafana.py:1466', 'groups = {k: v for k, v in state.items() if k != "_run"}', 'groups = {k: v for k, v in state.items() if k != "XX_runXX"}', 'killed', 'test_kill_207_proof52176997157_grafana_exact:red-alone'), (9044, 'tools/mutmut_grafana.py:1503', 'or sum(counts.values()) > 128', 'or sum(counts.values()) >= 128', 'killed', 'test_kill_207_proof52176997157_grafana_exact:red-alone'), (9046, 'tools/mutmut_grafana.py:1504', 'or max(counts.values(), default=0) > 32)', 'or max(counts.values(), default=1) > 32)', 'equivalent', 'proof'), (9060, 'tools/mutmut_runner.py:106', '_cli_entry = [False]  # True only via __main__ (re-exec gate)', '_cli_entry = [True]  # True only via __main__ (re-exec gate)', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9066, 'tools/mutmut_runner.py:113', 'f"enh-{os.getpid()}-{os.urandom(8).hex()}")', 'f"enh-{os.getpid()}-{os.urandom(9).hex()}")', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9067, 'tools/mutmut_runner.py:113', 'f"enh-{os.getpid()}-{os.urandom(8).hex()}")', 'f"XXenh-{os.getpid()}-{os.urandom(8).hex()}XX")', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9076, 'tools/mutmut_runner.py:122', 'key=lambda p: (costs.get(p[1], float("inf")), p[0]))]', 'key=lambda p: (costs.get(p[1], float("inf")), p[1]))]', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9107, 'tools/mutmut_runner.py:186', 'if child.type == "operator" and child.value == "->":', 'if child.type == "XXoperatorXX" and child.value == "->":', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9109, 'tools/mutmut_runner.py:186', 'if child.type == "operator" and child.value == "->":', 'if child.type == "operator" and child.value == "XX->XX":', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9111, 'tools/mutmut_runner.py:187', 'return_annotation = True', 'return_annotation = False', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9112, 'tools/mutmut_runner.py:187', 'return_annotation = True', 'return_annotation = None', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9115, 'tools/mutmut_runner.py:189', 'and child.value == ":":', 'and child.value != ":":', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9117, 'tools/mutmut_runner.py:188', 'if return_annotation and child.type == "operator" \\', 'if return_annotation or child.type == "operator" \\', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9119, 'tools/mutmut_runner.py:190', 'return_annotation = False', 'return_annotation = None', 'equivalent', 'proof'), (9168, 'tools/mutmut_runner.py:224', 'continue', 'break', 'equivalent', 'proof'), (9192, 'tools/mutmut_runner.py:255', 'def _ancestor_pids(proc_root="/proc"):', 'def _ancestor_pids(proc_root="XX/procXX"):', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9232, 'tools/mutmut_runner.py:301', 'if pgrp == worker or session == worker:', 'if pgrp == worker and session == worker:', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9235, 'tools/mutmut_runner.py:304', 'while ppid > 1 and ppid not in seen:', 'while ppid >= 1 and ppid not in seen:', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9236, 'tools/mutmut_runner.py:304', 'while ppid > 1 and ppid not in seen:', 'while ppid > 2 and ppid not in seen:', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9238, 'tools/mutmut_runner.py:304', 'while ppid > 1 and ppid not in seen:', 'while ppid > 1 or ppid not in seen:', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9248, 'tools/mutmut_runner.py:315', 'def sweep_orphans(root=None, proc_root="/proc", deadline_s=5.0):', 'def sweep_orphans(root=None, proc_root="/proc", deadline_s=6.0):', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9274, 'tools/mutmut_runner.py:352', 'if time.monotonic() >= deadline:', 'if time.monotonic() > deadline:', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9282, 'tools/mutmut_runner.py:382', 'break', 'continue', 'equivalent', 'proof'), (9284, 'tools/mutmut_runner.py:383', 'deadline = time.monotonic() + (5.0 if sig == signal.SIGTERM', 'deadline = time.monotonic() + (6.0 if sig == signal.SIGTERM', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9285, 'tools/mutmut_runner.py:383', 'deadline = time.monotonic() + (5.0 if sig == signal.SIGTERM', 'deadline = time.monotonic() + (5.0 if sig != signal.SIGTERM', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9286, 'tools/mutmut_runner.py:384', 'else 2.0)', 'else 3.0)', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9288, 'tools/mutmut_runner.py:385', 'while time.monotonic() < deadline:', 'while time.monotonic() <= deadline:', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9299, 'tools/mutmut_runner.py:410', 'tail = fh.read().decode("utf-8", "replace")', 'tail = fh.read().decode("utf-8", "XXreplaceXX")', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9302, 'tools/mutmut_runner.py:414', 'if len(value) >= 8 and any(', 'if len(value) > 8 and any(', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9303, 'tools/mutmut_runner.py:414', 'if len(value) >= 8 and any(', 'if len(value) >= 9 and any(', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9304, 'tools/mutmut_runner.py:415', 'word in key.upper() for word in', 'word not in key.upper() for word in', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9306, 'tools/mutmut_runner.py:416', '("TOKEN", "SECRET", "PASSWORD", "API_KEY", "KEY",', '("TOKEN", "XXSECRETXX", "PASSWORD", "API_KEY", "KEY",', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9307, 'tools/mutmut_runner.py:416', '("TOKEN", "SECRET", "PASSWORD", "API_KEY", "KEY",', '("TOKEN", "SECRET", "XXPASSWORDXX", "API_KEY", "KEY",', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9308, 'tools/mutmut_runner.py:416', '("TOKEN", "SECRET", "PASSWORD", "API_KEY", "KEY",', '("TOKEN", "SECRET", "PASSWORD", "XXAPI_KEYXX", "KEY",', 'equivalent', 'proof'), (9309, 'tools/mutmut_runner.py:416', '("TOKEN", "SECRET", "PASSWORD", "API_KEY", "KEY",', '("TOKEN", "SECRET", "PASSWORD", "API_KEY", "XXKEYXX",', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9318, 'tools/mutmut_runner.py:437', 'print("enhanced child output tail:\\n" + tail, flush=True)', 'print("XXenhanced child output tail:\\nXX" + tail, flush=True)', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9320, 'tools/mutmut_runner.py:437', 'print("enhanced child output tail:\\n" + tail, flush=True)', 'print("enhanced child output tail:\\n" + tail, flush=False)', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9321, 'tools/mutmut_runner.py:505', 'def run_tests_forked(nodeids, timeout_s, cap_s=300.0,', 'def run_tests_forked(nodeids, timeout_s, cap_s=301.0,', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9323, 'tools/mutmut_runner.py:523', 'out_fd, out_path = tempfile.mkstemp(prefix="enh-child-")', 'out_fd, out_path = tempfile.mkstemp(prefix="XXenh-child-XX")', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9336, 'tools/mutmut_runner.py:587', 'timed_out = False', 'timed_out = None', 'equivalent', 'proof'), (9352, 'tools/mutmut_runner.py:616', 'payload += chunk', 'payload = chunk', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9354, 'tools/mutmut_runner.py:619', 'break  # grandchildren may hold the pipe open', 'continue  # grandchildren may hold the pipe open', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9361, 'tools/mutmut_runner.py:630', 'break', 'continue', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9362, 'tools/mutmut_runner.py:631', 'chunk = os.read(read_fd, 65536)', 'chunk = os.read(read_fd, 65537)', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9366, 'tools/mutmut_runner.py:634', 'payload += chunk', 'payload = chunk', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9376, 'tools/mutmut_runner.py:664', 'print(f"enhanced-orphan-sweep killed={swept} "', 'print(f"XXenhanced-orphan-sweep killed={swept} XX"', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9377, 'tools/mutmut_runner.py:665', 'f"after=timeout", flush=True)', 'f"XXafter=timeoutXX", flush=True)', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9378, 'tools/mutmut_runner.py:665', 'f"after=timeout", flush=True)', 'f"after=timeout", flush=False)', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9379, 'tools/mutmut_runner.py:666', 'if timeout_s <= cap_s:', 'if timeout_s < cap_s:', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9380, 'tools/mutmut_runner.py:668', 'f"REJECT enhanced-timeout bound_s={timeout_s} "', 'f"XXREJECT enhanced-timeout bound_s={timeout_s} XX"', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9381, 'tools/mutmut_runner.py:669', 'f"nodeids={len(nodeids)}")', 'f"XXnodeids={len(nodeids)}XX")', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9394, 'tools/mutmut_runner.py:681', 'flush=True)', 'flush=False)', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9395, 'tools/mutmut_runner.py:682', 'elapsed = time.monotonic() - start', 'elapsed = time.monotonic() + start', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9401, 'tools/mutmut_runner.py:683', 'if not os.WIFEXITED(status) or os.WEXITSTATUS(status) != 0 \\', 'if not os.WIFEXITED(status) and os.WEXITSTATUS(status) != 0 \\', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9410, 'tools/mutmut_runner.py:696', '_last_child_output = [""]', '_last_child_output = ["XXXX"]', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9438, 'tools/mutmut_runner.py:711', 'f"REJECT enhanced-arg missing-value arg={arg!r}")', 'f"XXREJECT enhanced-arg missing-value arg={arg!r}XX")', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9441, 'tools/mutmut_runner.py:713', 'i += 1', 'i = 1', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9445, 'tools/mutmut_runner.py:714', 'opts["paths"] = argv[i].split(",")', 'opts["paths"] = argv[i].split("XX,XX")', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9453, 'tools/mutmut_runner.py:717', 'opts["tests_dirs"] = argv[i].split(",")', 'opts["tests_dirs"] = argv[i].split("XX,XX")', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9475, 'tools/mutmut_runner.py:726', 'opts["use_coverage"] = True', 'opts["XXuse_coverageXX"] = True', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9476, 'tools/mutmut_runner.py:726', 'opts["use_coverage"] = True', 'opts["use_coverage"] = False', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9477, 'tools/mutmut_runner.py:726', 'opts["use_coverage"] = True', 'opts["use_coverage"] = None', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9548, 'tools/mutmut_runner.py:815', 'f"REJECT enhanced-config-missing path={opts[\'config\']!r}")', 'f"XXREJECT enhanced-config-missing path={opts[\'config\']!r}XX")', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9550, 'tools/mutmut_runner.py:819', '"mutmut_config_enhanced", opts["config"])', '"XXmutmut_config_enhancedXX", opts["config"])', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9562, 'tools/mutmut_runner.py:831', 'covered = {}', 'covered = None', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9564, 'tools/mutmut_runner.py:834', 'test_command="python3 /tmp/mutmut_runner.py",', 'test_command="XXpython3 /tmp/mutmut_runner.pyXX",', 'equivalent', 'proof'), (9565, 'tools/mutmut_runner.py:836', 'baseline_time_elapsed=0.0,', 'baseline_time_elapsed=1.0,', 'equivalent', 'proof'), (9568, 'tools/mutmut_runner.py:838', 'dict_synonyms=[""], total=0, using_testmon=False,', 'dict_synonyms=["XXXX"], total=0, using_testmon=False,', 'equivalent', 'proof'), (9569, 'tools/mutmut_runner.py:838', 'dict_synonyms=[""], total=0, using_testmon=False,', 'dict_synonyms=[""], total=1, using_testmon=False,', 'equivalent', 'proof'), (9570, 'tools/mutmut_runner.py:838', 'dict_synonyms=[""], total=0, using_testmon=False,', 'dict_synonyms=[""], total=0, using_testmon=True,', 'equivalent', 'proof'), (9592, 'tools/mutmut_runner.py:885', 'opts["test_files"], timeout_s=600.0, cap_s=600.0,', 'opts["test_files"], timeout_s=601.0, cap_s=600.0,', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9593, 'tools/mutmut_runner.py:885', 'opts["test_files"], timeout_s=600.0, cap_s=600.0,', 'opts["test_files"], timeout_s=600.0, cap_s=601.0,', 'equivalent', 'proof'), (9596, 'tools/mutmut_runner.py:906', 'flush=True)', 'flush=False)', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9613, 'tools/mutmut_runner.py:917', 'mutations_by_file, filename, [""], config)', 'mutations_by_file, filename, ["XXXX"], config)', 'equivalent', 'proof'), (9623, 'tools/mutmut_runner.py:929', 'config.total = total', 'config.total = None', 'equivalent', 'proof'), (9626, 'tools/mutmut_runner.py:933', 'print(f"enhanced-enumeration mutants={total} hash={enum_hash} "', 'print(f"XXenhanced-enumeration mutants={total} hash={enum_hash} XX"', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9649, 'tools/mutmut_runner.py:945', 'done += 1', 'done = 1', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9650, 'tools/mutmut_runner.py:945', 'done += 1', 'done -= 1', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9651, 'tools/mutmut_runner.py:945', 'done += 1', 'done += 2', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9655, 'tools/mutmut_runner.py:948', 'counts.get(cached[mutation_id], 0) + 1', 'counts.get(cached[mutation_id], 1) + 1', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9656, 'tools/mutmut_runner.py:948', 'counts.get(cached[mutation_id], 0) + 1', 'counts.get(cached[mutation_id], 0) - 1', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9657, 'tools/mutmut_runner.py:948', 'counts.get(cached[mutation_id], 0) + 1', 'counts.get(cached[mutation_id], 0) + 2', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9694, 'tools/mutmut_runner.py:991', 'if survived and nodeids and opts["rerun_all"]:', 'if survived or nodeids and opts["rerun_all"]:', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9700, 'tools/mutmut_runner.py:990', 'survived = map_exit(rc) == 0', 'survived = map_exit(rc) != 0', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9701, 'tools/mutmut_runner.py:990', 'survived = map_exit(rc) == 0', 'survived = map_exit(rc) == 1', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9702, 'tools/mutmut_runner.py:990', 'survived = map_exit(rc) == 0', 'survived = None', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9712, 'tools/mutmut_runner.py:1008', 'print(f"REJECT enhanced-worker-crash "', 'print(f"XXREJECT enhanced-worker-crash XX"', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9713, 'tools/mutmut_runner.py:1009', 'f"mutant={filename}:"', 'f"XXmutant={filename}:XX"', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9714, 'tools/mutmut_runner.py:1010', 'f"{mutation_id.line_number + 1}:"', 'f"{mutation_id.line_number - 1}:"', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9715, 'tools/mutmut_runner.py:1010', 'f"{mutation_id.line_number + 1}:"', 'f"{mutation_id.line_number + 2}:"', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9716, 'tools/mutmut_runner.py:1010', 'f"{mutation_id.line_number + 1}:"', 'f"XX{mutation_id.line_number + 1}:XX"', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9717, 'tools/mutmut_runner.py:1011', 'f"{mutation_id.index} "', 'f"XX{mutation_id.index} XX"', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9718, 'tools/mutmut_runner.py:1012', 'f"verdict={status}", flush=True)', 'f"XXverdict={status}XX", flush=True)', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9719, 'tools/mutmut_runner.py:1012', 'f"verdict={status}", flush=True)', 'f"verdict={status}", flush=False)', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9728, 'tools/mutmut_runner.py:1026', 'while True:', 'while False:', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9753, 'tools/mutmut_runner.py:1043', 'code |= 2', 'code = 2', 'equivalent', 'proof'), (9757, 'tools/mutmut_runner.py:1045', 'code |= 4', 'code = 4', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9787, 'tools/mutmut_runner.py:1074', 'for a in (i - 1, i, i + 1):', 'for a in (i + 1, i, i + 1):', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9788, 'tools/mutmut_runner.py:1074', 'for a in (i - 1, i, i + 1):', 'for a in (i - 2, i, i + 1):', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9847, 'tools/mutmut_runner.py:1137', 'hash_of_tests="verdict-identity", post_mutation=None,', 'hash_of_tests="XXverdict-identityXX", post_mutation=None,', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9848, 'tools/mutmut_runner.py:1139', 'paths_to_mutate=["target.py"],', 'paths_to_mutate=["XXtarget.pyXX"],', 'equivalent', 'proof'), (9849, 'tools/mutmut_runner.py:1141', 'no_progress=True, ci=False, rerun_all=False)', 'no_progress=False, ci=False, rerun_all=False)', 'equivalent', 'proof'), (9850, 'tools/mutmut_runner.py:1141', 'no_progress=True, ci=False, rerun_all=False)', 'no_progress=True, ci=True, rerun_all=False)', 'equivalent', 'proof'), (9851, 'tools/mutmut_runner.py:1141', 'no_progress=True, ci=False, rerun_all=False)', 'no_progress=True, ci=False, rerun_all=True)', 'equivalent', 'proof'), (9865, 'tools/mutmut_runner.py:1157', 'mutmut.run_mutation(ctx, lambda _line: None)))', 'mutmut.run_mutation(ctx, lambda _line: 0)))', 'equivalent', 'proof'), (9875, 'tools/mutmut_runner.py:1176', 'check_identity("verdict", enumeration_hash(reference),', 'check_identity("XXverdictXX", enumeration_hash(reference),', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9897, 'tools/mutmut_runner.py:1192', 'print(f"REJECT enhanced-arg arg={argv[1]!r}", flush=True)', 'print(f"XXREJECT enhanced-arg arg={argv[1]!r}XX", flush=True)', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone'), (9898, 'tools/mutmut_runner.py:1192', 'print(f"REJECT enhanced-arg arg={argv[1]!r}", flush=True)', 'print(f"REJECT enhanced-arg arg={argv[1]!r}", flush=False)', 'killed', 'test_kill_207_proof52176997157_runner_exact:red-alone')]
    def validate(sec):
        meta = 'Proof run 52176997157 on proof head 33ccec7862728b95c6854448272dc993166dca61: universe 10227, terminal shards 9, 12, 24-31 killed 3059 survived 131, g1 partial real survivors 66, recoverable real survivors 197 = 78 documented-equivalent + 21 undocumented-equivalent + 98 killable; terminal 131 = 45 + 14 + 72, partial 66 = 33 + 7 + 26; shards 0-7 and 16-23 unknown (5151 owned, 0 tested), never triaged away. Rows below are the 113 not previously documented (92 killed + 21 equivalent; 6 killed rows for the deleted pycache-walk removed by the #431 warm-bytecode fix), keyed by exact file:line+diff re-keyed to main fc9fb499a5ac4e4479857b01fa438458a1bc4239 (proof-head ids kept; runner lines shift from the #444 baseline-slot fold, grafana/governance lines unchanged; #447 merged as ef1be0794c39b0b85576e3ca96fbecd8734651ce, source files unchanged, rows unchanged). Killed rows: each mutant applied alone is red against its named kill test, green unmutated (verified 2026-12-28, 92/92 red-alone after warm-bytecode row removal). Equivalent rows: proof sketch per row. Row-block sha256=92a6d3733976a1100d9a59292ddcb7b83b9f0b2ab07808890a063a1d1035a547.'
        if sec.count(meta) != 1:
            return ("proof52176997157 partition run "
                    "metadata mismatch (#207)")
        rows = [(int(i), loc, old, new, result, ev)
                for i, loc, old, new, result, ev
                in row_re.findall(sec)]
        bullets = re.findall(r"(?m)^- ", sec)
        if len(bullets) != 113 or len(rows) != 113:
            return (f"proof52176997157 partition machine "
                    f"rows {len(rows)}/113 bullets "
                    f"{len(bullets)} (#207)")
        if rows != expected:
            for got, want in zip(rows, expected):
                if got != want:
                    return (f"proof52176997157 partition "
                            f"row evidence {got} != "
                            f"{want} (#207)")
            return "proof52176997157 partition row order (#207)"
        ids = [r[0] for r in rows]
        if len(set(ids)) != 113:
            return "proof52176997157 partition overlap (#207)"
        killed = sum(r[4] == "killed" for r in rows)
        equiv = sum(r[4] == "equivalent" for r in rows)
        if (killed, equiv) != (92, 21):
            return (f"proof52176997157 partition "
                    f"arithmetic {killed}+{equiv} != "
                    f"92+21 (#207)")
        block = "\n".join(
            ln for ln in sec.splitlines()
            if ln.startswith("- ")) + "\n"
        digest = hashlib.sha256(block.encode()).hexdigest()
        if digest != "92a6d3733976a1100d9a59292ddcb7b83b9f0b2ab07808890a063a1d1035a547":
            return (f"proof52176997157 partition "
                    f"row-block sha256 {digest} (#207)")
        declared = re.findall(
            r"Row-block sha256=([0-9a-f]{64})", sec)
        if declared != [digest]:
            return (f"proof52176997157 partition declared "
                    f"row-block sha256 {declared} != "
                    f"{digest} (#207)")
        return None
    def source_reject(rows):
        cache = {}
        for i, loc, old_frag, new_frag, result, ev in rows:
            rel, _, lineno = loc.rpartition(":")
            if rel not in cache:
                cache[rel] = open(os.path.join(
                    ROOT, rel)).read().splitlines()
            lines = cache[rel]
            if not 1 <= int(lineno) <= len(lines) \
                    or old_frag not in lines[int(lineno) - 1]:
                return (f"proof52176997157 partition "
                        f"source line mismatch {i} "
                        f"{loc} (#207)")
        return None
    reject = validate(section)
    assert reject is None, reject
    rows = [(int(i), loc, old_f, new_f, result, ev)
            for i, loc, old_f, new_f, result, ev
            in row_re.findall(section)]
    reject = source_reject(rows)
    assert reject is None, reject
    assert source_reject([(
        999999, "tools/mutmut_runner.py:106",
        "no such fragment xyzzy", "y", "killed",
        "test_kill_207_proof52176997157_runner_exact"
        ":red-alone")]) is not None, \
        "proof52176997157 partition control " \
        "fabricated-fragment accepted (#207)"
    assert source_reject([(
        999998, "tools/mutmut_runner.py:107",
        "_cli_entry = [False]", "y", "killed",
        "test_kill_207_proof52176997157_runner_exact"
        ":red-alone")]) is not None, \
        "proof52176997157 partition control " \
        "stale-line accepted (#207)"
    first = row_re.search(section).group(0)
    for label, bad in (
            ("fabricated", section + "\n- 999999 "
             "tools/mutmut_runner.py:106 diff=`x`->`y` "
             "result=killed evidence="
             "test_kill_207_proof52176997157_runner_exact"
             ":red-alone"),
            ("swapped-result", section.replace(
                "result=equivalent", "result=killed", 1)),
            ("altered-diff", section.replace(
                "diff=`scan_left -= len(chunk)`",
                "diff=`scan_left -= len(chunk) + 1`", 1)),
            ("altered-evidence", section.replace(
                "evidence=test_kill_207_proof52176997157_"
                "runner_exact:red-alone",
                "evidence=prose:trust-me", 1)),
            ("altered-metadata", section.replace(
                "universe 10227", "universe 10228", 1)),
            ("altered-main-sha", section.replace(
                "fc9fb499a5ac4e4479857b01fa438458a1bc4239",
                "fc9fb499a5ac4e4479857b01fa438458a1bc4230", 1)),
            ("altered-declared-hash", section.replace(
                "Row-block sha256=92a6d3733976a1100d9a59292ddcb7b83b9f0b2ab07808890a063a1d1035a547",
                "Row-block sha256=" + "0" * 64, 1)),
            ("duplicate-metadata", section + "\n" + 'Proof run 52176997157 on proof head 33ccec7862728b95c6854448272dc993166dca61: universe 10227, terminal shards 9, 12, 24-31 killed 3059 survived 131, g1 partial real survivors 66, recoverable real survivors 197 = 78 documented-equivalent + 21 undocumented-equivalent + 98 killable; terminal 131 = 45 + 14 + 72, partial 66 = 33 + 7 + 26; shards 0-7 and 16-23 unknown (5151 owned, 0 tested), never triaged away. Rows below are the 113 not previously documented (92 killed + 21 equivalent; 6 killed rows for the deleted pycache-walk removed by the #431 warm-bytecode fix), keyed by exact file:line+diff re-keyed to main fc9fb499a5ac4e4479857b01fa438458a1bc4239 (proof-head ids kept; runner lines shift from the #444 baseline-slot fold, grafana/governance lines unchanged; #447 merged as ef1be0794c39b0b85576e3ca96fbecd8734651ce, source files unchanged, rows unchanged). Killed rows: each mutant applied alone is red against its named kill test, green unmutated (verified 2026-12-28, 92/92 red-alone after warm-bytecode row removal). Equivalent rows: proof sketch per row. Row-block sha256=92a6d3733976a1100d9a59292ddcb7b83b9f0b2ab07808890a063a1d1035a547.'),
            ("prose-only", section.replace(
                first, "- 5336 tools/governance_gate.py:399: "
                "trust me, it is killed", 1))):
        assert validate(bad) is not None, \
            f"proof52176997157 partition control {label} " \
            f"accepted (#207)"


# [utest->req~req-062~1]
def test_cubic448_207_fixture_bounds_exact():
    # PR #448 cubic P2s on the proof52176997157 runner kill
    # fixture: the timeout-orphan readiness wait must end
    # before the forced timeout kills the worker (else the
    # post-timeout spawner.pid read can race a slow start),
    # and the generated shard marker must be restored to
    # its pre-fixture env value instead of leaking into
    # later tests/subprocesses in the shared process.
    import re
    src = open(os.path.join(
        ROOT, "tools/test_tools.py")).read()
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    phrase = (
        "cubic448 fixture bounds: timeout-orphan "
        "readiness 10.0s below forced timeout_s=12.0 "
        "cap_s=15.0 and shard marker env restored in "
        "outer finally")
    restore = (
        "        if saved_marker_env is None:\n"
        "            os.environ.pop("
        "\"ENHANCED_SHARD_MARKER\", None)\n"
        "        else:\n"
        "            os.environ[\"ENHANCED_SHARD_MARKER\"]"
        " = \\\n"
        "                saved_marker_env\n")
    def check(text, plan_text):
        hang = text.split(
            'open("test_hang3.py"', 1)[1].split(
                "spawner_pid = int", 1)[0]
        tries = int(re.search(
            r"for _ in range\((\d+)\):", hang).group(1))
        pause = float(re.search(
            r"time\.sleep\(([\d.]+)\)", hang).group(1))
        bound = re.search(
            r"timeout_s=([\d.]+), cap_s=([\d.]+)\)", hang)
        timeout_s, cap_s = float(bound.group(1)), \
            float(bound.group(2))
        assert tries * pause < timeout_s <= cap_s, (
            tries, pause, timeout_s, cap_s)
        assert (tries, pause, timeout_s, cap_s) == \
            (200, 0.05, 12.0, 15.0), \
            (tries, pause, timeout_s, cap_s)
        runner = text.split(
            "def test_kill_207_proof52176997157_"
            "runner_exact():", 1)[1].split(
                "\ndef test_kill_207_proof52176997157_"
                "partition_exact():", 1)[0]
        assert "    finally:\n" + restore in runner, \
            "marker env not restored in finally"
        assert phrase in plan_text, \
            "cubic448 fixture bounds not folded in PLAN"
    check(src, plan)
    for label, bad, bad_plan in (
            ("timeout-bound", src.replace(
                "timeout_s=12.0, cap_s=15.0",
                "timeout_s=6.0, cap_s=10.0", 1), plan),
            ("marker-leak", src.replace(
                restore, "        pass\n", 1), plan),
            ("plan-fold", src, plan.replace(phrase, "", 1))):
        try:
            check(bad, bad_plan)
        except AssertionError:
            continue
        raise AssertionError(
            f"cubic448 control {label} accepted (#207)")


# [utest->req~req-062~1]
def test_kill_207_smoke52230224604_partition_exact():
    # Machine-readable gate for the 2-row smoke 52230224604
    # partition (2 killed + 0 equivalent): exact rows, counts,
    # row-block sha256, declared-hash equality and cited
    # source lines exact, so the 9461 sign-flip kill does not
    # depend on monotonic-clock origin (cubic P2).
    import hashlib
    text = open(os.path.join(
        ROOT, "docs/mutmut-survivors-207.md")).read()
    marker = ("## Run 52230224604 subset smoke survivors "
              "(2 = 2 killed + 0 equivalent)")
    assert text.count(marker) == 1, marker
    section = text.split(marker, 1)[1]
    rows = [ln for ln in section.splitlines()
            if ln.startswith("- 2769 ") or
            ln.startswith("- 9461 ")]
    expected = [
        '- 2769 clean/log_agent.py:2552 diff=`in_echo = '
        'in_env = 0; c["group_headers"] += 1; continue`->'
        '`in_echo = in_env = 1; c["group_headers"] += 1; '
        'continue` result=killed '
        'evidence=test_accounting:red-alone',
        '- 9461 tools/mutmut_runner.py:604 diff=`f"elapsed_s='
        '{last_progress - start:.0f}",`->`f"elapsed_s='
        '{last_progress + start:.0f}",` result=killed '
        'evidence=test_mutmut_baseline_slots_444_exact:'
        'red-alone']
    assert rows == expected, rows
    digest = hashlib.sha256(
        ("\n".join(rows) + "\n").encode()).hexdigest()
    assert digest == "13ebc964cf2720ae6f2dc9e9da285b12a0d5b501d668841baf4c585d51c6102b", digest
    assert f"Row-block sha256={digest}" in section
    runner = open(os.path.join(
        ROOT, "tools/mutmut_runner.py")).read().splitlines()
    assert runner[603].strip() == \
        'f"elapsed_s={last_progress - start:.0f}",', runner[603]
    agent = open(os.path.join(
        ROOT, "clean/log_agent.py")).read().splitlines()
    assert agent[2551].strip() == \
        'in_echo = in_env = 0; c["group_headers"] += 1; ' \
        'continue', agent[2551]


# [utest->req~req-051~1]
def test_idle_pr_watch_456_exact():
    # #456 made-to-fail controls for the versioned idle-PR watcher
    # (tools/idle-pr-watch.sh, the hook script fixed in-repo).
    # Each hole from the live hook is pinned: (1) idle clock is the
    # head commit / required-check completion, never PR updated_at,
    # so a fresh comment cannot mask an idle head; (2) cancelled /
    # timed_out / action_required are red, not silent "other";
    # (3) green requires BOTH required checks present + success;
    # (4) check-runs fetch failure is a blind alert, never silent;
    # (5) dry runs never write dedupe state; (6) this test is the
    # made-to-fail control and the logic is versioned in repo.
    # Acceptance: idle red and idle green-unmerged heads wake named
    # (PR/head/idle minutes); active heads never false-fire; no
    # repeat alert for the same head+verdict.
    import datetime

    script = os.path.join(ROOT, "tools", "idle-pr-watch.sh")
    assert os.path.isfile(script), "idle-pr-watch-missing:" + script
    now = 1798450000  # fixed clock, deterministic fixtures

    def ts(epoch):
        return datetime.datetime.fromtimestamp(
            epoch, datetime.timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ")

    def check(name, conclusion, done_min_ago, status="completed"):
        return {"name": name, "status": status,
                "conclusion": conclusion,
                "started_at": ts(now - (done_min_ago + 5) * 60),
                "completed_at": (ts(now - done_min_ago * 60)
                                 if status == "completed" else None)}

    def run_case(prs, checks_by_head, commit_min_ago=40,
                 dry=False, state_text="", updated_min_ago=1):
        # prs: list of (number, head) or None for fetch failure.
        # checks_by_head: head -> list of check dicts, or None for
        # fetch failure. Returns (stdout, state_text_after).
        with tempfile.TemporaryDirectory() as td:
            fix = os.path.join(td, "fixtures")
            os.makedirs(fix)
            if prs is not None:
                with open(os.path.join(fix, "pulls.json"), "w") as f:
                    json.dump([{
                        "number": num,
                        "head": {"sha": head},
                        "updated_at": ts(now - updated_min_ago * 60),
                    } for num, head in prs], f)
                for num, head in prs:
                    with open(os.path.join(
                            fix, "commit-" + head + ".json"), "w") as f:
                        json.dump({"commit": {"committer": {
                            "date": ts(now - commit_min_ago * 60)}}}, f)
                    runs = checks_by_head.get(head)
                    if runs is not None:
                        with open(os.path.join(
                                fix, "checks-" + head + ".json"),
                                "w") as f:
                            json.dump({"check_runs": runs}, f)
            state = os.path.join(td, "alerted.txt")
            with open(state, "w") as f:
                f.write(state_text)
            env = dict(os.environ)
            env.update({
                "IDLE_WATCH_FIXTURE_DIR": fix,
                "IDLE_WATCH_STATE": state,
                "IDLE_WATCH_NOW": str(now),
                "HATCH_HOOK_DRY_RUN": "1" if dry else "0",
            })
            env.pop("HATCH_HOOK_RUNTIME", None)
            env.pop("HATCH_HOOK_STATE_DIR", None)
            proc = subprocess.run(
                ["bash", script], capture_output=True, text=True,
                env=env, timeout=60)
            assert proc.returncode == 0, (proc.returncode,
                                          proc.stdout, proc.stderr)
            with open(state) as f:
                return proc.stdout, f.read()

    head = "a" * 40
    red = [check("fixtures", "failure", 30),
           check("governance", "success", 30)]
    green = [check("fixtures", "success", 30),
             check("governance", "success", 30)]

    # acceptance red + hole 1: head idle 30m red wakes named even
    # though updated_at is 1m ago (fresh comment masks nothing)
    out, state = run_case([(4561, head)], {head: red})
    assert out.startswith("WAKE "), out
    assert "PR#4561 red idle=30m head=aaaaaaaa" in out, out
    assert state == "4561:" + head + ":red\n", state
    # dedupe: same head+verdict never re-alerts
    out, state2 = run_case([(4561, head)], {head: red},
                           state_text=state)
    assert out.startswith("SILENT "), out
    assert state2 == state, state2

    # acceptance green: idle green-unmerged wakes named
    out, state = run_case([(4562, head)], {head: green})
    assert out.startswith("WAKE "), out
    assert "PR#4562 green idle=30m head=aaaaaaaa" in out, out

    # no false fire: active head (commit 5m ago, checks done 2m
    # ago) red stays silent and writes no dedupe state
    out, state = run_case(
        [(4563, head)],
        {head: [check("fixtures", "failure", 2),
                check("governance", "success", 2)]},
        commit_min_ago=5, updated_min_ago=5)
    assert out.startswith("SILENT "), out
    assert state == "", state
    # boundary: idle exactly 15m is not over threshold; 16m wakes
    out, _ = run_case(
        [(4563, head)],
        {head: [check("fixtures", "failure", 15),
                check("governance", "success", 15)]})
    assert out.startswith("SILENT "), out
    out, _ = run_case(
        [(4563, head)],
        {head: [check("fixtures", "failure", 16),
                check("governance", "success", 16)]})
    assert "PR#4563 red idle=16m" in out, out

    # hole 2: every non-success terminal conclusion is red
    for concl in ("cancelled", "timed_out", "action_required",
                  "startup_failure", "stale"):
        out, _ = run_case(
            [(4564, head)],
            {head: [check("fixtures", concl, 30),
                    check("governance", "success", 30)]})
        assert "PR#4564 red idle=30m" in out, (concl, out)

    # hole 3: one required check missing is blind, never green;
    # a skipped required check is blind too
    out, _ = run_case([(4565, head)],
                      {head: [check("fixtures", "success", 30)]})
    assert "PR#4565 blind idle=30m" in out, out
    assert "green" not in out, out
    out, _ = run_case(
        [(4565, head)],
        {head: [check("fixtures", "success", 30),
                check("governance", "skipped", 30)]})
    assert "PR#4565 blind idle=30m" in out, out
    # latest rerun wins: old failure superseded by newer success
    out, _ = run_case(
        [(4565, head)],
        {head: [check("fixtures", "failure", 40),
                check("fixtures", "success", 30),
                check("governance", "success", 30)]})
    assert "PR#4565 green idle=30m" in out, out

    # hole 4: check-runs fetch failure is a blind wake, not silent
    out, state = run_case([(4566, head)], {head: None})
    assert out.startswith("WAKE "), out
    assert "PR#4566 blind" in out, out
    assert state == "4566:" + head + ":blind\n", state
    # PR-list fetch failure is blind too, deduped per half hour
    out, state = run_case(None, {})
    assert out.startswith("WAKE ") and "BLIND" in out, out
    out, _ = run_case(None, {}, state_text=state)
    assert out.startswith("SILENT "), out

    # hole 5: dry run wakes in output but writes no dedupe state,
    # so the following real run still alerts
    out, state = run_case([(4567, head)], {head: red}, dry=True)
    assert "PR#4567 red idle=30m" in out, out
    assert state == "", state
    out, state = run_case([(4567, head)], {head: red},
                          state_text=state)
    assert "PR#4567 red idle=30m" in out, out
    assert state == "4567:" + head + ":red\n", state

    # running required checks stay silent while fresh; a head
    # stuck running past 45m wakes as stuck, never silent forever
    running = [check("fixtures", None, 0, status="in_progress"),
               check("governance", "success", 30)]
    out, _ = run_case([(4568, head)], {head: running},
                      commit_min_ago=20)
    assert out.startswith("SILENT "), out
    # stuck measures running-check age, not head age: a check
    # started 50m ago wakes stuck; the same old head with a check
    # started 5m ago (running above, commit 50m) stays silent
    out, _ = run_case([(4568, head)], {head: running},
                      commit_min_ago=50)
    assert out.startswith("SILENT "), out
    stuck = [dict(check("fixtures", None, 0, status="in_progress"),
                  started_at=ts(now - 50 * 60)),
             check("governance", "success", 30)]
    out, _ = run_case([(4568, head)], {head: stuck},
                      commit_min_ago=55)
    assert "PR#4568 stuck idle=50m" in out, out
    # fetch-failure blind wakes immediately even on a fresh head;
    # missing-required blind keeps the 15m creation grace
    out, _ = run_case([(4569, head)], {head: None},
                      commit_min_ago=2, updated_min_ago=2)
    assert "PR#4569 blind" in out, out
    out, _ = run_case([(4569, head)],
                      {head: [check("fixtures", "success", 1)]},
                      commit_min_ago=2, updated_min_ago=2)
    assert out.startswith("SILENT "), out

    # no open PRs: silent, no state
    out, state = run_case([], {})
    assert out.startswith("SILENT "), out
    assert state == "", state

# [utest->req~req-062~1]
def test_kill_207_smoke52266220316_runner_exact():
    # Re-smoke 52266220316 survivors (15, all
    # tools/mutmut_runner.py, hang-class elapsed 221-305s):
    # 11 killed here by fast unit seams (no 221-305s waits),
    # 4 equivalent with proof in the partition section
    # (833 swallow_output, 1153 Context index, 1249 rc=1
    # both forms). Each killed mutant applied alone is red
    # against this test, green unmutated (red-alone).
    import collections, importlib.util, types
    spec = importlib.util.spec_from_file_location(
        "mutmut_runner_kill15",
        os.path.join(ROOT, "tools/mutmut_runner.py"))
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)
    # 737/738: baseline-s reject message exact, both halves
    for bad in ("0", "-1", "nan", "inf", "abc"):
        try:
            mr._parse_enhanced(
                ["--paths-to-mutate", "x",
                 "--baseline-s", bad])
            raise AssertionError(
                f"baseline-s {bad} accepted")
        except RuntimeError as e:
            assert str(e) == (
                "REJECT enhanced-arg baseline-s "
                f"value={bad!r}"), (bad, e)
    # 1089 both: exactly 100 reference rows is accepted
    # (<=100 and <101 mutants both reject at the bound)
    rows100 = [("f.py", i, 0, "x = 1", "ok_killed")
               for i in range(100)]
    out100 = mr._verdict_identity_rows(
        rows100, ["bad_survived"] * 100)
    assert len(out100) == 100
    assert out100[0][-1] == "bad_survived"
    assert out100[-1][-1] == "bad_survived"
    for n in (99,):
        try:
            mr._verdict_identity_rows(
                rows100[:n], ["ok_killed"] * n)
            raise AssertionError(f"{n} rows accepted")
        except RuntimeError as e:
            assert str(e).startswith(
                "REJECT enhanced-verdict-identity"), e
    # 673: final reap is a blocking waitpid(pid, 0), never
    # WNOHANG (a WNOHANG reap can return (0, 0) and fake a
    # clean exit / crash-reject a live worker)
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "test_fast15.py"), "w").write(
            "def test_fast15():\n    assert True\n")
        saved_cwd = os.getcwd()
        real_waitpid = os.waitpid
        waitpid_calls = []
        def recording_waitpid(pid, flags):
            waitpid_calls.append((pid, flags))
            return real_waitpid(pid, flags)
        os.chdir(td)
        os.waitpid = recording_waitpid
        try:
            rc, _dur, _el = mr.run_tests_forked(
                ["test_fast15.py::test_fast15"],
                timeout_s=30.0, cap_s=30.0)
        finally:
            os.waitpid = real_waitpid
            os.chdir(saved_cwd)
        assert rc == 0, rc
        worker_calls = [(p, f) for p, f in waitpid_calls
                        if p > 0]
        assert worker_calls, waitpid_calls
        assert worker_calls[-1][1] == 0, (
            "final reap not blocking", worker_calls)
    # fake-mutmut harness for _main_enhanced seams
    # (961 skipped count, 994 rerun-all bound exact)
    def fake_run(ids, fork_results, config_text):
        td = tempfile.mkdtemp()
        open(os.path.join(td, "target.py"), "w").write(
            "x = 1\n")
        open(os.path.join(td, "test_target.py"), "w").write(
            "def test_ok():\n    assert True\n")
        open(os.path.join(td, "cfg.py"), "w").write(
            config_text)
        fork_calls, updates = [], []
        fake = types.ModuleType("mutmut")
        fake.__path__ = []
        fake_cache = types.ModuleType("mutmut.cache")
        import importlib.machinery as _mach
        fake.__spec__ = _mach.ModuleSpec("mutmut", None)
        fake_cache.__spec__ = _mach.ModuleSpec(
            "mutmut.cache", None)
        class FakeConfig:
            def __init__(self, **kw):
                self.__dict__.update(kw)
        class FakeCtx:
            def __init__(self, **kw):
                self.__dict__.update(kw)
                self.skip = False
                self.current_line_index = 0
        fake.Config = FakeConfig
        fake.Context = FakeCtx
        fake.mutations_by_type = {}
        fake.add_mutations_by_file = (
            lambda by_file, filename, synonyms, config:
            by_file.__setitem__(filename, list(ids)))
        fake_cache.db = types.SimpleNamespace(provider=None)
        fake_cache.cached_hash_of_tests = lambda: "h"
        fake_cache.cached_test_time = lambda: None
        fake_cache.hash_of_tests = lambda dirs: "h"
        fake_cache.set_cached_test_time = lambda *a: None
        fake_cache.update_line_numbers = lambda f: None
        state = {}
        def fake_exact(filename, mids, tests_hash,
                       cache_path=".mutmut-cache"):
            return {m: state.get(m, "untested")
                    for m in mids}
        def fake_update(**kw):
            updates.append(kw)
            state[kw["mutation_id"]] = kw["status"]
        fake_cache.update_mutant_status = fake_update
        fake.cache = fake_cache
        results = list(fork_results)
        def fake_forked(nodeids, timeout_s, cap_s=300.0,
                        progress_label=None):
            fork_calls.append(
                (list(nodeids), timeout_s, cap_s))
            return results.pop(0)
        saved_modules = {k: sys.modules.get(k) for k in
                         ("mutmut", "mutmut.cache")}
        saved_forked = mr.run_tests_forked
        saved_capture = mr.capture_sites
        saved_mutated = mr.mutated_source
        saved_exact = mr.cached_statuses_exact
        saved_slots = os.environ.get(
            "MUTMUT_BASELINE_SLOTS")
        sys.modules["mutmut"] = fake
        sys.modules["mutmut.cache"] = fake_cache
        mr.run_tests_forked = fake_forked
        mr.cached_statuses_exact = fake_exact
        mr.capture_sites = (
            lambda filename, source, config=None: (None, [
                (m.line_number, m.index, m.line, None,
                 "value", "1", "2") for m in ids]))
        mr.mutated_source = (
            lambda tree, site, remove_newline=False:
            "x = 1\n")
        os.environ["MUTMUT_BASELINE_SLOTS"] = "0"
        saved = os.getcwd()
        os.chdir(td)
        import contextlib, io
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = mr._main_enhanced([
                    "--paths-to-mutate", "target.py",
                    "--tests-dir", ".",
                    "--test-files", "test_target.py",
                    "--baseline-s", "10",
                    "--rerun-all",
                    "--config", "cfg.py"])
        finally:
            os.chdir(saved)
            mr.run_tests_forked = saved_forked
            mr.capture_sites = saved_capture
            mr.mutated_source = saved_mutated
            mr.cached_statuses_exact = saved_exact
            for k, mod in saved_modules.items():
                if mod is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = mod
            if saved_slots is None:
                os.environ.pop(
                    "MUTMUT_BASELINE_SLOTS", None)
            else:
                os.environ["MUTMUT_BASELINE_SLOTS"] = \
                    saved_slots
        return rc, buf.getvalue(), fork_calls, updates
    _Mid = collections.namedtuple(
        "_Mid", "line_number index line")
    def mid(line, index=0):
        return _Mid(line, index, "x = 1")
    # 961: two skipped mutants count skipped=2, never
    # reset to 1 by the second skip
    rc, out, fork_calls, updates = fake_run(
        [mid(0), mid(1)], [],
        "def pre_mutation(context):\n"
        "    context.skip = True\n")
    assert rc == 0, (rc, out)
    assert "'skipped': 2" in out, out
    assert [u["status"] for u in updates] == \
        ["skipped", "skipped"], updates
    assert fork_calls == [], fork_calls
    # 994 all three: rerun-all second run bound is
    # baseline*10.0 with cap 300.0 exact (baseline=10:
    # /10 gives 1.0, *11 gives 110.0, cap 301 differs)
    rc, out, fork_calls, updates = fake_run(
        [mid(0)], [(0, {}, 0.01), (1, {}, 0.01)],
        "def pre_mutation(context):\n"
        "    context.config.test_command += "
        "' \\\"test_target.py::test_ok\\\"'\n")
    assert rc == 0, (rc, out)
    assert len(fork_calls) == 2, fork_calls
    assert fork_calls[0][1] == 100.0, fork_calls
    assert fork_calls[0][2] == 300.0, fork_calls
    assert fork_calls[1][0] == ["test_target.py"], \
        fork_calls
    assert fork_calls[1][1] == 100.0, fork_calls
    assert fork_calls[1][2] == 300.0, fork_calls
    assert updates[0]["status"] == "ok_killed", updates
    # 1185 both: verdict-identity summary line exact and
    # flushed (XX-wrapped hash text or flush=False red)
    ids100 = [mid(i) for i in range(100)]
    reference = [("target.py", m.line_number, m.index,
                  m.line, "ok_killed") for m in ids100]
    expected_hash = mr.enumeration_hash(reference)
    fake = types.ModuleType("mutmut")
    fake.__path__ = []
    fake_cache = types.ModuleType("mutmut.cache")
    import importlib.machinery as _mach
    fake.__spec__ = _mach.ModuleSpec("mutmut", None)
    fake_cache.__spec__ = _mach.ModuleSpec(
        "mutmut.cache", None)
    fake.mutmut_config = None
    fake.mutations_by_type = {}
    class FakeConfig2:
        def __init__(self, **kw):
            self.__dict__.update(kw)
    class FakeCtx2:
        def __init__(self, **kw):
            self.__dict__.update(kw)
    fake.Config = FakeConfig2
    fake.Context = FakeCtx2
    fake.add_mutations_by_file = (
        lambda by_file, filename, synonyms, config:
        by_file.__setitem__(filename, list(ids100)))
    fake.run_mutation = lambda ctx, cb: "ok_killed"
    class _Pool:
        @property
        def filename(self):
            return os.path.abspath(".mutmut-cache")
    fake_cache.db = types.SimpleNamespace(
        provider=types.SimpleNamespace(pool=_Pool()))
    fake_cache.update_line_numbers = lambda f: None
    fake.cache = fake_cache
    saved_modules = {k: sys.modules.get(k) for k in
                     ("mutmut", "mutmut.cache")}
    saved_main_enhanced = mr.main_enhanced
    saved_stdout = sys.stdout
    saved_dwb = os.environ.get("PYTHONDONTWRITEBYTECODE")
    def fake_main_enhanced(argv):
        import sqlite3
        con = sqlite3.connect(".mutmut-cache")
        con.execute(
            "CREATE TABLE Mutant (id INTEGER, status TEXT)")
        con.executemany(
            "INSERT INTO Mutant VALUES (?, ?)",
            [(i, "ok_killed") for i in range(100)])
        con.commit()
        con.close()
        return 0
    class RecordingStdout:
        def __init__(self):
            self.parts = []
            self.flushes = 0
        def write(self, text):
            self.parts.append(text)
            return len(text)
        def flush(self):
            self.flushes += 1
    recorder = RecordingStdout()
    sys.modules["mutmut"] = fake
    sys.modules["mutmut.cache"] = fake_cache
    mr.main_enhanced = fake_main_enhanced
    sys.stdout = recorder
    try:
        rows = mr.verdict_identity_gate(
            expected_hash=expected_hash)
    finally:
        sys.stdout = saved_stdout
        mr.main_enhanced = saved_main_enhanced
        for k, mod in saved_modules.items():
            if mod is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = mod
        if saved_dwb is None:
            os.environ.pop("PYTHONDONTWRITEBYTECODE", None)
        else:
            os.environ["PYTHONDONTWRITEBYTECODE"] = \
                saved_dwb
    assert len(rows) == 100, len(rows)
    printed = "".join(recorder.parts)
    assert printed == (
        "verdict-identity mutants=100 "
        "counts={'ok_killed': 100} "
        f"hash={expected_hash}\n"), printed
    assert recorder.flushes >= 1, recorder.flushes

# [utest->req~req-062~1]
def test_kill_207_smoke52266220316_partition_exact():
    # Machine-readable gate for the 15-row re-smoke
    # 52266220316 partition (11 killed + 4 equivalent):
    # exact rows, row-block sha256, declared-hash equality
    # and cited source lines exact.
    import hashlib
    text = open(os.path.join(
        ROOT, "docs/mutmut-survivors-207.md")).read()
    marker = ("## Run 52266220316 subset re-smoke survivors "
              "(15 = 11 killed + 4 equivalent)")
    assert text.count(marker) == 1, marker
    section = text.split(marker, 1)[1]
    ids = [9531, 9639, 9640, 9698, 9827, 9855, 9856, 9857,
           9975, 9976, 10022, 10048, 10049, 10095, 10096]
    rows = [ln for ln in section.splitlines()
            if any(ln.startswith(f"- {i} ") for i in ids)]
    expected = [
        '- 9531 tools/mutmut_runner.py:673 diff=`_done, status = os.waitpid(pid, 0)`->`_done, status = os.waitpid(pid, 1)` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone',
        '- 9639 tools/mutmut_runner.py:737 diff=`"REJECT enhanced-arg baseline-s "`->`"XXREJECT enhanced-arg baseline-s XX"` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone',
        '- 9640 tools/mutmut_runner.py:738 diff=`f"value={argv[i]!r}")`->`f"XXvalue={argv[i]!r}XX")` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone',
        '- 9698 tools/mutmut_runner.py:833 diff=`swallow_output=True,`->`swallow_output=False,` result=equivalent evidence=proof -- swallow_output True->False in enhanced Config: read only on mutmut pre/post_mutation callback branches and run_mutation_tests progress, both None/never called by the enhanced engine (own fork worker, add_mutations_by_file only); unread',
        '- 9827 tools/mutmut_runner.py:961 diff=`counts["skipped"] += 1`->`counts["skipped"] = 1` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone',
        '- 9855 tools/mutmut_runner.py:994 diff=`timeout_s=baseline * 10.0, cap_s=300.0)`->`timeout_s=baseline / 10.0, cap_s=300.0)` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone',
        '- 9856 tools/mutmut_runner.py:994 diff=`timeout_s=baseline * 10.0, cap_s=300.0)`->`timeout_s=baseline * 11.0, cap_s=300.0)` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone',
        '- 9857 tools/mutmut_runner.py:994 diff=`timeout_s=baseline * 10.0, cap_s=300.0)`->`timeout_s=baseline * 10.0, cap_s=301.0)` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone',
        '- 9975 tools/mutmut_runner.py:1089 diff=`if len(reference) < 100 or len(statuses) != len(reference):`->`if len(reference) <= 100 or len(statuses) != len(reference):` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone',
        '- 9976 tools/mutmut_runner.py:1089 diff=`if len(reference) < 100 or len(statuses) != len(reference):`->`if len(reference) < 101 or len(statuses) != len(reference):` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone',
        '- 10022 tools/mutmut_runner.py:1153 diff=`source=source, index=0)`->`source=source, index=1)` result=equivalent evidence=proof -- Context index 0->1 in verdict-identity reference: mutmut mutate_node resets index=0 on the first line change and the fixture first mutatable node is not on line 0, so the initial index is overwritten before any mutation candidate; identical',
        '- 10048 tools/mutmut_runner.py:1185 diff=`f"hash={enumeration_hash(rows)}", flush=True)`->`f"XXhash={enumeration_hash(rows)}XX", flush=True)` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone',
        '- 10049 tools/mutmut_runner.py:1185 diff=`f"hash={enumeration_hash(rows)}", flush=True)`->`f"hash={enumeration_hash(rows)}", flush=False)` result=killed evidence=test_kill_207_smoke52266220316_runner_exact:red-alone',
        '- 10095 tools/mutmut_runner.py:1249 diff=`rc = 1`->`rc = 2` result=equivalent evidence=proof -- rc 1->2 on subprocess timeout: rc is consumed only by map_exit(rc) which maps every nonzero to 1; identical',
        '- 10096 tools/mutmut_runner.py:1249 diff=`rc = 1`->`rc = None` result=equivalent evidence=proof -- rc 1->None on subprocess timeout: rc is consumed only by map_exit(rc) which maps None (not == 0) to 1; identical',
    ]
    assert rows == expected, rows
    assert sum("result=killed" in r for r in rows) == 11
    assert sum("result=equivalent" in r for r in rows) == 4
    digest = hashlib.sha256(
        ("\n".join(rows) + "\n").encode()).hexdigest()
    assert digest == 'be7dad1828d93092875ff80ac87c8d8155c7c7ef750641371ea6ad7c4519e0ba', digest
    assert f"Row-block sha256={digest}" in section
    runner = open(os.path.join(
        ROOT, "tools/mutmut_runner.py")).read().splitlines()
    # killed rows only: source-pinning equivalent lines
    # (9698/10022/10095/10096 proven, not meta-killed)
    # would kill them meta-textually in a mutmut run
    for ln_no, fragment in (
            (673, "os.waitpid(pid, 0)"),
            (737, '"REJECT enhanced-arg baseline-s "'),
            (738, 'f"value={argv[i]!r}")'),
            (961, 'counts["skipped"] += 1'),
            (994, "timeout_s=baseline * 10.0, cap_s=300.0)"),
            (1089, "len(reference) < 100"),
            (1185, 'f"hash={enumeration_hash(rows)}", '
                   "flush=True)")):
        assert fragment in runner[ln_no - 1], (
            ln_no, runner[ln_no - 1])
    # made-to-fail: a doctored row must not match
    doctored = list(rows)
    doctored[0] = doctored[0].replace(
        "result=killed", "result=equivalent")
    assert doctored != expected



# [utest->req~req-062~1]
def test_record_207_run52306235164_exact():
    # Live-log record gate for subset re-smoke run
    # 52306235164 terminal accounting: exact counts,
    # survivor rows and rate verdicts pinned.
    path = os.path.join(
        ROOT, "docs/live-log-records/52306235164.md")
    assert os.path.exists(path), path
    text = open(path).read()
    for pin in (
            "# Live-log record run 52306235164",
            "Workflow: mutmut-parallel",
            "Issue: #207",
            "Head: 3953cb3a8b4b68db769da6d7d0fbf69df9a5bcec",
            "Started: 2026-12-28T13:36:05Z",
            "Terminal: 2026-12-28T15:02:05Z",
            "Conclusion: failure",
            "Surface-Gap-Max-S: 61",
            "ok_killed=329 bad_survived=4",
            "ok_killed=325 bad_survived=0",
            "833:0 done9698",
            "1153:0 done10022",
            "1249:0 done10095",
            "1249:1 done10096",
            "owned658 killed654 survived4",
            "shard0 4.12/min shard1 5.80/min",
            "browser=none-reconstructed",
    ):
        assert pin in text, pin
    # made-to-fail: a doctored count must not match
    assert "ok_killed=330" not in text
    assert text.count("phase=terminal") == 1



# [utest->req~req-058~1]
def test_464_shard_death_dead_rows_root_exact():
    # #464 proof 52321739960 group3: shard 26/27 baselines
    # died in test_mutmut_shard_death_watchdog_exact, count
    # 1 != 3, no checkpoint-lost. Root cause: that harness
    # redirected only the out path, so dead_rows read the
    # LIVE /tmp/s26/.mutmut-cache; at baseline it held 0
    # rows, so the skipped-shard leg accepted the skip at
    # attempt 1. The branch must resolve out/cache under
    # ${SHARD_ROOT:-/tmp} like shard_liveness, so an
    # isolated root fully determines the verdict: empty
    # cache skip accepted at exactly 1 attempt, rows>0 or
    # missing cache skip retries exactly 3 and rejects
    # checkpoint-lost by name. No substring weakening.
    wf = _wf("mutmut-parallel.yml")
    dead = wf[wf.index("if [ $lv_rc -eq 1 ]; then"):]
    dead = dead[:dead.index("exit 1; fi") + len("exit 1; fi")]
    assert "${SHARD_ROOT:-/tmp}/s$shard/.mutmut-cache" in dead, \
        "test_464_shard_death_dead_rows_root_exact: dead_rows " \
        "cache path not under SHARD_ROOT (#464)"
    assert "/tmp/s$shard/" not in dead, dead
    def dead_case(rows):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "s26"))
            if rows is not None:
                con = sqlite3.connect(os.path.join(
                    td, "s26", ".mutmut-cache"))
                con.execute("CREATE TABLE Mutant "
                            "(id INTEGER, status TEXT)")
                con.executemany(
                    "INSERT INTO Mutant VALUES (?, ?)",
                    [(i, "untested") for i in range(rows)])
                con.commit(); con.close()
            script = (
                "shard=26; lv_rc=1; pids=''; "
                "SHARD_ROOT=%s MUTMUT_CKPT_TMP=%s\n"
                "sleep() { :; }\n"
                "checkpoint_wait() { echo checkpoint_wait; }\n"
                "checkpoint_all() { n=$(cat %s/count 2>/dev/null "
                "|| echo 0); n=$((n+1)); echo $n > %s/count; "
                "echo 26 > %s/checkpoint.skips; "
                "echo checkpoint_all-$n; }\n"
                "shipper_stop() { echo shipper_stop; }\n"
                "progress_body() { echo progress_body; }\n"
                "ship_patch() { echo ship_patch; }\n"
                "%s\n" % (td, td, td, td, td, dead))
            r = subprocess.run(["bash", "-c", script],
                               capture_output=True, text=True,
                               timeout=60)
            count = open(os.path.join(td, "count")).read().strip()
            out = open(os.path.join(
                td, "s26", "out")).read()
            return r.returncode, count, r.stdout + r.stderr, out
    rc, count, got, out = dead_case(0)
    assert rc == 1 and count == "1" and \
        "checkpoint-lost" not in got, (count, got)
    assert out == "REJECT mutmut-shard-dead shard=26\n", out
    for rows in (3, None):
        rc, count, got, out = dead_case(rows)
        assert rc == 1 and count == "3" and \
            "REJECT checkpoint-lost shard-death shard=26 " \
            "attempts=3" in got, (rows, count, got)
        assert out == (
            "REJECT mutmut-shard-dead shard=26\n"
            "REJECT checkpoint-lost shard-death shard=26 "
            "attempts=3\n"), (rows, out)
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert "\n- #464 " not in "\n" + gaps and \
        "#464 (shard-death SHARD_ROOT isolation)" in gaps, \
        "test_464_shard_death_dead_rows_root_exact " \
        "#464 fold record missing from PLAN"



# [utest->req~req-058~1]
def test_467_ancestor_proof_sweep_exact():
    # #467 proof 52321739960 shard4: wrapper Killed, no
    # traceback/memory-guard. Root: _ancestor_pids ppid parse
    # was the SOLE sweep exclusion; a mutant breaking it
    # (split index 1->2 = pgrp) leaves the marker-owned
    # wrapper (cwd = live shard dir) unexcluded and
    # sweep_orphans SIGKILLs it. Line root-or-cwd mutant
    # (or->and) independently redirects explicit-root sweeps
    # to the live cwd. Fix: protected set is an independent
    # union (getpid/getppid/getsid/getpgid + stat chain +
    # status PPid chain), rechecked at kill time; root
    # resolution has no or/and to mutate; worker-crash
    # REJECT names the signal, shard-dead REJECT names the
    # last mutant. Made-to-fail: broken-exclusion control
    # below kills the wrapper on the base code.
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "mutmut_runner_467",
        os.path.join(ROOT, "tools", "mutmut_runner.py"))
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)
    saved_marker = mr._shard_marker[0]
    src = open(os.path.join(
        ROOT, "tools", "mutmut_runner.py")).read()
    assert "root or os.getcwd()" not in src, \
        "test_467_ancestor_proof_sweep_exact root-or mutant"
    assert "root and os.getcwd()" not in src
    # protected union: fake proc status+stat chains, missing
    # proc root, and getsid/getpgid failure never unprotect
    with tempfile.TemporaryDirectory() as td:
        for pid, ppid in ((os.getpid(), 500), (500, 1), (1, 0)):
            os.makedirs(os.path.join(td, str(pid)))
            open(os.path.join(td, str(pid), "stat"), "w").write(
                f"{pid} (x) S {ppid} 999 888\n")
            open(os.path.join(td, str(pid), "status"),
                 "w").write(f"Name:\tx\nPPid:\t{ppid}\n")
        got = mr._protected_pids(td)
        assert {os.getpid(), os.getppid(), 500, 1} <= got, got
        real_sid, real_pgid = os.getsid, os.getpgid
        os.getsid = lambda pid: (_ for _ in ()).throw(OSError())
        os.getpgid = lambda pid: (_ for _ in ()).throw(OSError())
        try:
            got = mr._protected_pids(td)
        finally:
            os.getsid, os.getpgid = real_sid, real_pgid
        assert {os.getpid(), 500, 1} <= got, got
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, str(os.getpid())))
        open(os.path.join(td, str(os.getpid()), "status"),
             "w").write("Name:\tx\n")
        assert 777 not in mr._protected_pids(td)
        open(os.path.join(td, str(os.getpid()), "status"),
             "w").write("Name:\tx\nPPid:\t777\n")
        assert 777 in mr._protected_pids(td)
    assert os.getpid() in mr._protected_pids("/nonexistent-467")
    assert os.getppid() in mr._protected_pids("/nonexistent-467")
    # death naming exact: signal, exit, other
    assert mr._worker_death(9) == "signal=SIGKILL(9)"
    assert mr._worker_death(35) == "signal=SIG35(35)"
    assert mr._worker_death(3 << 8) == "exit=3"
    assert mr._worker_death(0x7f) == "status=127"
    # broken-exclusion control: wrapper + engine + orphan,
    # all marker-owned in one cwd; engine sweeps with the
    # ancestor parse broken exactly as the mutant breaks it
    with tempfile.TemporaryDirectory() as td:
        wrapper = (
            "import os, subprocess, sys\n"
            f"os.chdir({td!r})\n"
            "env = dict(os.environ, "
            "ENHANCED_SHARD_MARKER='marker467')\n"
            "engine = open('engine.py').read()\n"
            "r = subprocess.run([sys.executable, '-c', engine],"
            " env=env, capture_output=True, text=True)\n"
            "print('engine', r.returncode, r.stdout, r.stderr,"
            " flush=True)\n"
            "print('WRAPPER ALIVE', flush=True)\n")
        engine = (
            "import os, subprocess, sys, time\n"
            f"sys.path.insert(0, {os.path.join(ROOT, 'tools')!r})\n"
            "import mutmut_runner as mr\n"
            "mr._shard_marker[0] = 'marker467'\n"
            "orphan = subprocess.Popen([sys.executable, '-c',"
            " 'import time; time.sleep(30)'],"
            " start_new_session=True)\n"
            "open('orphan.pid', 'w').write(str(orphan.pid))\n"
            "time.sleep(0.3)\n"
            "def broken(proc_root='/proc'):\n"
            "    pids = {os.getpid()}; pid = os.getpid()\n"
            "    while pid > 1:\n"
            "        try:\n"
            "            stat = open(os.path.join(proc_root,"
            " str(pid), 'stat')).read()\n"
            "            pid = int(stat[stat.rindex(')') + 2:]"
            " .split()[2])\n"
            "        except Exception:\n"
            "            break\n"
            "        if pid in pids:\n"
            "            break\n"
            "        pids.add(pid)\n"
            "    return pids\n"
            "mr._ancestor_pids = broken\n"
            "print('killed', mr.sweep_orphans(), flush=True)\n")
        open(os.path.join(td, "engine.py"), "w").write(engine)
        env = dict(os.environ, ENHANCED_SHARD_MARKER="marker467")
        r = subprocess.run([sys.executable, "-c", wrapper],
                           cwd=td, env=env, capture_output=True,
                           text=True, timeout=60)
        orphan_pid = int(open(os.path.join(
            td, "orphan.pid")).read())
        assert r.returncode == 0 and "WRAPPER ALIVE" in r.stdout, \
            (r.returncode, r.stdout, r.stderr)
        assert f"killed [{orphan_pid}]" in r.stdout, r.stdout
    # explicit root exact: sweep of an empty root never
    # touches the live cwd; sweep of the live root kills
    # the owned orphan and names it
    with tempfile.TemporaryDirectory() as live, \
            tempfile.TemporaryDirectory() as empty:
        env = dict(os.environ, ENHANCED_SHARD_MARKER="marker467")
        orphan = subprocess.Popen(
            [sys.executable, "-c",
             "import time; print('ready', flush=True);"
             "time.sleep(30)"],
            cwd=live, env=env, stdout=subprocess.PIPE,
            start_new_session=True)
        assert orphan.stdout.readline().strip() == b"ready"
        mr._shard_marker[0] = "marker467"
        try:
            assert mr.sweep_orphans(root=empty) == []
            assert orphan.poll() is None, "explicit-root sweep "                "redirected to live cwd"
            assert mr.sweep_orphans(root=live) == [orphan.pid]
            assert orphan.wait(timeout=5) == -9
        finally:
            if orphan.poll() is None:
                orphan.kill(); orphan.wait()
    # signal REJECT exact through the forked worker
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "test_selfkill.py"), "w").write(
            "import os, signal\n"
            "def test_selfkill():\n"
            "    os.kill(os.getpid(), signal.SIGKILL)\n")
        saved = os.getcwd(); os.chdir(td)
        try:
            mr.run_tests_forked(
                ["test_selfkill.py::test_selfkill"],
                timeout_s=30.0, cap_s=30.0)
            raise AssertionError("self-kill accepted")
        except mr.EnhancedCrash as e:
            assert "REJECT enhanced-worker-crash" in str(e), e
            assert "signal=SIGKILL(9)" in str(e), e
        finally:
            os.chdir(saved)
    # shard-dead REJECT names the last mutant exact
    wf = _wf("mutmut-parallel.yml")
    assert 'reason=process-exit last_mutant=' in wf, \
        "test_467_ancestor_proof_sweep_exact last_mutant missing"
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert "- #467 " not in gaps and \
        "#467 (ancestor-proof orphan sweep" in gaps and \
        "31/32 shards complete" in gaps and \
        "52402077344" in gaps, gaps[:400]
    mr._shard_marker[0] = saved_marker


# [utest->req~req-062~1]
def test_kill_207_proof52321739960_runner_exact():
    # Proof 52321739960 new killable runner survivors (39 of
    # the 48; governance/grafana/watchdog kills are in
    # test_kill_207_proof52321739960_other_exact): each mutant
    # applied alone is red against this test, green unmutated
    # (red-alone), fast unit seams only. Sweep rows
    # 9339/9315/9332 are killed by test-only proc fixtures,
    # no sweep source edits.
    import collections, contextlib, importlib.util, io
    import select as select_mod, shutil, stat as stat_mod
    import time as time_mod, types
    spec = importlib.util.spec_from_file_location(
        "mutmut_runner_kill48",
        os.path.join(ROOT, "tools/mutmut_runner.py"))
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)
    # 9577/9649: enhanced-arg rejects exact
    for argv, want in (
            (["--paths-to-mutate", "x", "--tests-dir"],
             "REJECT enhanced-arg missing-value "
             "arg='--tests-dir'"),
            ([], "REJECT enhanced-arg paths-to-mutate empty")):
        try:
            mr._parse_enhanced(argv)
            raise AssertionError(f"{argv} accepted")
        except RuntimeError as e:
            assert str(e) == want, (argv, e)
    # 9185/9186/9161/9163/9221/9223/9246: capture identity
    def site_rows(src):
        return [(s[0], s[1], s[2], s[4], s[5], s[6])
                for s in mr.capture_sites("f.py", src)[1]
                if isinstance(s[6], str)]
    assert site_rows(
        "def f(x: Literal[1] = 1):\n    return x\n") == [
        (0, 0, "def f(x: Literal[1] = 1):", "value", "1", "2")]
    assert mr.capture_sites(
        "f.py", "from copy import deepcopy\n")[1] == []
    rows = mr.capture_sites("f.py", "x = 1 + 2\n")[1]
    assert [s[1] for s in rows] == [0, 1, 2, 3], rows
    assert mr.capture_sites("f.py", "x: Literal[1]\n")[1] == []
    rows = mr.capture_sites("f.py", "x: int = 1 + 2\n")[1]
    assert [s[1] for s in rows] == [0, 1, 2, 3], rows
    assert rows[0][5] == "1" and rows[0][6] == "2", rows
    try:
        mr.capture_sites("f.py", "x = (\n")
        raise AssertionError("invalid source accepted")
    except Exception as e:
        assert type(e).__name__ == "ParserSyntaxError", e
    tree, sites = mr.capture_sites(
        "f.py", "x = a and not not b\n")
    assert mr.mutated_source(tree, sites[2]) == "x = a or b\n"
    # 9340: group probe signal exactly 0
    killpg_calls = []
    real_killpg = os.killpg
    os.killpg = lambda pid, sig: killpg_calls.append((pid, sig))
    try:
        assert mr._group_gone(424242) is False
        def gone(pid, sig):
            killpg_calls.append((pid, sig))
            raise ProcessLookupError
        os.killpg = gone
        assert mr._group_gone(424242) is True
    finally:
        os.killpg = real_killpg
    assert killpg_calls == [(424242, 0), (424242, 0)], killpg_calls
    # 9339/9315/9332: sweep test-only proc fixture; marker
    # env name, subdir cwd and 0.05 cadence all exact
    with tempfile.TemporaryDirectory() as td:
        root = os.path.join(td, "root")
        proc = os.path.join(td, "proc")
        os.makedirs(os.path.join(root, "sub"))
        for pid, cwd in ((910001, root),
                         (910002, os.path.join(root, "sub"))):
            pdir = os.path.join(proc, str(pid))
            os.makedirs(pdir)
            os.symlink(cwd, os.path.join(pdir, "cwd"))
            open(os.path.join(pdir, "environ"), "wb").write(
                b"ENHANCED_SHARD_MARKER=kill48marker\0")
        killed_calls, sleeps = [], []
        real_kill, real_sleep = os.kill, time_mod.sleep
        saved_marker = mr._shard_marker[0]
        saved_active = mr._active_child[0]
        saved_env = os.environ.get("ENHANCED_SHARD_MARKER")
        def fake_kill(pid, sig):
            killed_calls.append((pid, sig))
            shutil.rmtree(os.path.join(proc, str(pid)))
        os.kill = fake_kill
        time_mod.sleep = lambda s: sleeps.append(s)
        mr._shard_marker[0] = None
        mr._active_child[0] = None
        os.environ["ENHANCED_SHARD_MARKER"] = "kill48marker"
        try:
            swept = mr.sweep_orphans(root=root, proc_root=proc)
        finally:
            os.kill, time_mod.sleep = real_kill, real_sleep
            mr._shard_marker[0] = saved_marker
            mr._active_child[0] = saved_active
            if saved_env is None:
                os.environ.pop("ENHANCED_SHARD_MARKER", None)
            else:
                os.environ["ENHANCED_SHARD_MARKER"] = saved_env
        assert swept == [910001, 910002], swept
        assert sorted(p for p, _s in killed_calls) == [910001, 910002]
        assert sleeps == [0.05], sleeps
    # 9384/9385/9387/9390/9356: child tail exact
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "out")
        failed = [f"FAILED test_a.py::test_{i}" for i in range(6)]
        open(path, "w").write(
            "\n".join(failed) + "\n" + "x" * 500)
        head = "\n".join(failed[:5]) + "\n"
        got = mr._child_tail(path, limit=200)
        assert got == head + "x" * (200 - len(head)), repr(got)
        assert failed[5] not in got, got
        open(path, "w").write(
            "P" * 10 + "FAILED test_window.py::test_exact\n"
            + "x" * (65536 - 34))
        got = mr._child_tail(path)
        assert got.startswith(
            "FAILED test_window.py::test_exact\n"), repr(got[:80])
        assert len(got) == 4000, len(got)
    # 9411/9412/9419: baseline slot create/mode/timeout exact
    saved_active_env = os.environ.pop(
        "ENHANCED_BASELINE_ACTIVE", None)
    try:
        with tempfile.TemporaryDirectory() as td:
            old_umask = os.umask(0o022)
            try:
                fd = mr._acquire_baseline_slot(1, td)
            finally:
                os.umask(old_umask)
            assert fd is not None
            slot = os.path.join(
                td, "enhanced-baseline-slot-0.lock")
            assert os.path.exists(slot), os.listdir(td)
            assert stat_mod.S_IMODE(
                os.stat(slot).st_mode) == 0o644
            try:
                mr._acquire_baseline_slot(1, td, wait_s=0.05)
                raise AssertionError("held slot acquired")
            except RuntimeError as e:
                assert str(e) == (
                    "REJECT enhanced-baseline-slot-timeout "
                    "slots=1 waited_s=0"), e
            os.close(fd)
    finally:
        if saved_active_env is not None:
            os.environ["ENHANCED_BASELINE_ACTIVE"] = \
                saved_active_env
    # 9490/9472/9474/9552: forked poll bound, progress
    # cadence gates and active-child clearing exact
    def forked(progress_env, record_select=False):
        with tempfile.TemporaryDirectory() as td:
            open(os.path.join(td, "test_fast48.py"), "w").write(
                "def test_fast48():\n    assert True\n")
            timeouts = []
            real_select = select_mod.select
            def recording_select(r, w, x, timeout=None):
                timeouts.append(timeout)
                return real_select(r, w, x, timeout)
            saved_cwd = os.getcwd()
            saved_env = os.environ.get(
                "MUTMUT_PHASE_PROGRESS_S")
            os.environ["MUTMUT_PHASE_PROGRESS_S"] = progress_env
            if record_select:
                select_mod.select = recording_select
            buf = io.StringIO()
            os.chdir(td)
            try:
                with contextlib.redirect_stdout(buf):
                    rc, _dur, _el = mr.run_tests_forked(
                        ["test_fast48.py::test_fast48"],
                        timeout_s=30.0, cap_s=30.0,
                        progress_label="phase48")
            finally:
                os.chdir(saved_cwd)
                select_mod.select = real_select
                if saved_env is None:
                    os.environ.pop(
                        "MUTMUT_PHASE_PROGRESS_S", None)
                else:
                    os.environ["MUTMUT_PHASE_PROGRESS_S"] = \
                        saved_env
            return rc, buf.getvalue(), timeouts, mr._active_child[0]
    rc, out, timeouts, active = forked("0", record_select=True)
    assert rc == 0, (rc, out)
    assert "enhanced-phase" not in out, out
    assert 0.5 in timeouts and max(
        t for t in timeouts if t is not None) == 0.5, timeouts
    assert active is None, active
    rc, out, _t, active = forked(
        repr(time_mod.monotonic() * 1.5))
    assert rc == 0, (rc, out)
    assert "enhanced-phase" not in out, out
    assert active is None, active
    # fake-mutmut harness for _main_enhanced seams
    _Mid = collections.namedtuple(
        "_Mid48", "line_number index line")
    def mid(line, index=0, text="x = 1"):
        return _Mid(line, index, text)
    def main_run(ids, fork_fn, target="x = 1\n",
                 argv_extra=(), env=None, real_capture=False,
                 monotonic_values=None):
        td = tempfile.mkdtemp()
        os.makedirs(os.path.join(td, "slots"))
        open(os.path.join(td, "target.py"), "w").write(target)
        open(os.path.join(td, "test_target.py"), "w").write(
            "def test_ok():\n    assert True\n")
        open(os.path.join(td, "cfg.py"), "w").write("")
        tree = sites = None
        if real_capture:
            tree, sites = mr.capture_sites("target.py", target)
            ids = [mid(s[0], s[1], s[2]) for s in sites]
        fake = types.ModuleType("mutmut")
        fake.__path__ = []
        fake_cache = types.ModuleType("mutmut.cache")
        import importlib.machinery as _mach
        fake.__spec__ = _mach.ModuleSpec("mutmut", None)
        fake_cache.__spec__ = _mach.ModuleSpec(
            "mutmut.cache", None)
        class FakeConfig:
            def __init__(self, **kw):
                self.__dict__.update(kw)
        class FakeCtx:
            def __init__(self, **kw):
                self.__dict__.update(kw)
                self.skip = False
                self.current_line_index = 0
        fake.Config, fake.Context = FakeConfig, FakeCtx
        fake.mutations_by_type = {}
        fake.add_mutations_by_file = (
            lambda by_file, filename, synonyms, config:
            by_file.__setitem__(filename, list(ids)))
        fake_cache.db = types.SimpleNamespace(provider=None)
        fake_cache.cached_hash_of_tests = lambda: "h"
        fake_cache.cached_test_time = lambda: None
        fake_cache.hash_of_tests = lambda dirs: "h"
        fake_cache.set_cached_test_time = lambda *a: None
        fake_cache.update_line_numbers = lambda f: None
        state = {}
        def fake_exact(filename, mids, tests_hash,
                       cache_path=".mutmut-cache"):
            return {m: state.get(m, "untested")
                    for m in mids}
        def fake_update(**kw):
            state[kw["mutation_id"]] = kw["status"]
        fake_cache.update_mutant_status = fake_update
        fake.cache = fake_cache
        fork_calls, fork_env, fork_files = [], [], []
        def fake_forked(nodeids, timeout_s, cap_s=300.0,
                        progress_label=None):
            fork_calls.append(list(nodeids))
            fork_env.append(
                os.environ.get("ENHANCED_BASELINE_ACTIVE"))
            fork_files.append(
                open("target.py").read()
                if os.path.exists("target.py") else None)
            return fork_fn(len(fork_calls) - 1, nodeids)
        saved_modules = {k: sys.modules.get(k) for k in
                         ("mutmut", "mutmut.cache")}
        saved_forked = mr.run_tests_forked
        saved_capture = mr.capture_sites
        saved_mutated = mr.mutated_source
        saved_exact = mr.cached_statuses_exact
        env_keys = ("MUTMUT_BASELINE_SLOTS",
                    "MUTMUT_BASELINE_SLOT_DIR",
                    "ENHANCED_BASELINE_ACTIVE")
        saved_env = {k: os.environ.get(k) for k in env_keys}
        os.environ["MUTMUT_BASELINE_SLOTS"] = "0"
        os.environ.pop("MUTMUT_BASELINE_SLOT_DIR", None)
        os.environ.pop("ENHANCED_BASELINE_ACTIVE", None)
        for k, v in (env or {}).items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v.replace("{td}", td)
        sys.modules["mutmut"] = fake
        sys.modules["mutmut.cache"] = fake_cache
        mr.run_tests_forked = fake_forked
        mr.cached_statuses_exact = fake_exact
        if real_capture:
            mr.capture_sites = (
                lambda filename, source, config=None:
                (tree, sites))
        else:
            mr.capture_sites = (
                lambda filename, source, config=None: (None, [
                    (m.line_number, m.index, m.line, None,
                     "value", "1", "2") for m in ids]))
            mr.mutated_source = (
                lambda tree_, site, remove_newline=False:
                "x = 2\n")
        real_mono = time_mod.monotonic
        if monotonic_values is not None:
            values = iter(monotonic_values)
            last = [monotonic_values[-1]]
            def fake_mono():
                try:
                    last[0] = next(values)
                except StopIteration:
                    pass
                return last[0]
            time_mod.monotonic = fake_mono
        saved_cwd = os.getcwd()
        os.chdir(td)
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = mr._main_enhanced([
                    "--paths-to-mutate", "target.py",
                    "--tests-dir", ".",
                    "--test-files", "test_target.py",
                    "--config", "cfg.py"] + list(argv_extra))
        finally:
            os.chdir(saved_cwd)
            time_mod.monotonic = real_mono
            mr.run_tests_forked = saved_forked
            mr.capture_sites = saved_capture
            mr.mutated_source = saved_mutated
            mr.cached_statuses_exact = saved_exact
            for k, mod in saved_modules.items():
                if mod is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = mod
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        snapshot = {}
        for name in os.listdir(td):
            path = os.path.join(td, name)
            if os.path.isfile(path):
                snapshot[name] = open(path).read()
        slot_dir = os.path.join(td, "slots")
        slot_files = (sorted(os.listdir(slot_dir))
                      if os.path.isdir(slot_dir) else [])
        shutil.rmtree(td, ignore_errors=True)
        return (rc, buf.getvalue(), fork_calls, fork_env,
                fork_files, snapshot, slot_files)
    # 9756: baseline rc reject exact
    rc, out, _c, _e, _f, _s, _sl = main_run(
        [], lambda i, n: (1, {}, 0.1))
    assert rc == 1, (rc, out)
    assert "REJECT enhanced-baseline rc=1" in out.splitlines(), out
    # 9746: baseline crash reject exact
    def crash(i, n):
        raise mr.EnhancedCrash("boom48")
    rc, out, _c, _e, _f, _s, _sl = main_run([], crash)
    assert rc == 1, (rc, out)
    assert ("REJECT enhanced-baseline phase=baseline boom48"
            in out.splitlines()), out
    # 9759/9739/9734: costs filename, baseline env, slot dir
    rc, out, _c, fork_env, _f, snapshot, slot_files = main_run(
        [], lambda i, n: (0, {"test_target.py::test_ok": 0.5},
                          1.25),
        env={"MUTMUT_BASELINE_SLOTS": "1",
             "MUTMUT_BASELINE_SLOT_DIR": "{td}/slots"})
    assert rc == 0, (rc, out)
    assert json.loads(snapshot[".enhanced-costs.json"]) == {
        "test_target.py::test_ok": 0.5}, snapshot
    assert "XX.enhanced-costs.jsonXX" not in snapshot, snapshot
    assert fork_env[0] == "1", fork_env
    assert slot_files == ["enhanced-baseline-slot-0.lock"], \
        slot_files
    # 9802/9805: no trailing newline stays without one
    rc, out, _c, _e, fork_files, snapshot, _sl = main_run(
        [], lambda i, n: (1, {}, 0.01), target="x = 1",
        argv_extra=["--baseline-s", "10"], real_capture=True)
    assert fork_files[0] == "x = 2", fork_files
    assert snapshot["target.py"] == "x = 1", snapshot
    # 9803/9804: trailing newline kept exactly
    rc, out, _c, _e, fork_files, snapshot, _sl = main_run(
        [], lambda i, n: (1, {}, 0.01), target="x = 1\n",
        argv_extra=["--baseline-s", "10"], real_capture=True)
    assert fork_files[0] == "x = 2\n", fork_files
    assert snapshot["target.py"] == "x = 1\n", snapshot
    # 9904: mutant elapsed is monotonic-start exact
    rc, out, _c, _e, _f, _s, _sl = main_run(
        [mid(0)], lambda i, n: (1, {}, 0.01),
        argv_extra=["--baseline-s", "10"],
        monotonic_values=[100.0, 102.0, 103.0])
    assert "elapsed_s=3.000" in out, out
    assert "status=ok_killed" in out, out
    # 10026/10000/10001: verdict gate restores the sentinel
    # config and the suspicious threshold is baseline*mult
    # exact (10*2=20; elapsed 21 suspicious, 11*2 and 10*3
    # would both flip the reference verdict)
    ids100 = [mid(i) for i in range(100)]
    reference = [("target.py", m.line_number, m.index, m.line,
                  "ok_suspicious") for m in ids100]
    expected_hash = mr.enumeration_hash(reference)
    fake = types.ModuleType("mutmut")
    fake.__path__ = []
    fake_cache = types.ModuleType("mutmut.cache")
    import importlib.machinery as _mach
    fake.__spec__ = _mach.ModuleSpec("mutmut", None)
    fake_cache.__spec__ = _mach.ModuleSpec("mutmut.cache", None)
    sentinel = object()
    fake.mutmut_config = sentinel
    fake.mutations_by_type = {}
    class FakeConfig2:
        def __init__(self, **kw):
            self.__dict__.update(kw)
    class FakeCtx2:
        def __init__(self, **kw):
            self.__dict__.update(kw)
    fake.Config, fake.Context = FakeConfig2, FakeCtx2
    fake.add_mutations_by_file = (
        lambda by_file, filename, synonyms, config:
        by_file.__setitem__(filename, list(ids100)))
    def fake_run_mutation(ctx, cb):
        # mutmut 2.5.1 suspicious rule: elapsed over
        # baseline_time_elapsed * test_time_multiplier
        elapsed = 21.0
        return ("ok_suspicious" if elapsed >
                ctx.config.baseline_time_elapsed
                * ctx.config.test_time_multiplier
                else "ok_killed")
    fake.run_mutation = fake_run_mutation
    class _Pool:
        @property
        def filename(self):
            return os.path.abspath(".mutmut-cache")
    fake_cache.db = types.SimpleNamespace(
        provider=types.SimpleNamespace(pool=_Pool()))
    fake_cache.update_line_numbers = lambda f: None
    fake.cache = fake_cache
    saved_modules = {k: sys.modules.get(k) for k in
                     ("mutmut", "mutmut.cache")}
    saved_main_enhanced = mr.main_enhanced
    saved_dwb = os.environ.get("PYTHONDONTWRITEBYTECODE")
    def fake_main_enhanced(argv):
        con = sqlite3.connect(".mutmut-cache")
        con.execute(
            "CREATE TABLE Mutant (id INTEGER, status TEXT)")
        con.executemany(
            "INSERT INTO Mutant VALUES (?, ?)",
            [(i, "ok_suspicious") for i in range(100)])
        con.commit()
        con.close()
        return 0
    sys.modules["mutmut"] = fake
    sys.modules["mutmut.cache"] = fake_cache
    mr.main_enhanced = fake_main_enhanced
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            rows = mr.verdict_identity_gate(
                expected_hash=expected_hash)
    finally:
        mr.main_enhanced = saved_main_enhanced
        for k, mod in saved_modules.items():
            if mod is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = mod
        if saved_dwb is None:
            os.environ.pop("PYTHONDONTWRITEBYTECODE", None)
        else:
            os.environ["PYTHONDONTWRITEBYTECODE"] = saved_dwb
    assert len(rows) == 100, rows
    assert fake.mutmut_config is sentinel, fake.mutmut_config
    # 10061: main error print flushes exactly once
    saved_gate = mr.verdict_identity_gate
    saved_stdout = sys.stdout
    class RecordingStdout:
        def __init__(self):
            self.parts, self.flushes = [], 0
        def write(self, text):
            self.parts.append(text)
            return len(text)
        def flush(self):
            self.flushes += 1
    recorder = RecordingStdout()
    mr.verdict_identity_gate = (
        lambda **kw: (_ for _ in ()).throw(
            RuntimeError("gate-boom48")))
    sys.stdout = recorder
    try:
        rc = mr.main(["--verdict-identity-gate"])
    finally:
        sys.stdout = saved_stdout
        mr.verdict_identity_gate = saved_gate
    assert rc == 1, rc
    assert "".join(recorder.parts) == "gate-boom48\n", recorder.parts
    assert recorder.flushes == 1, recorder.flushes


# [utest->req~req-062~1]
def test_kill_207_proof52321739960_other_exact():
    # Proof 52321739960 new killable non-runner survivors
    # (9 of the 48): governance 5859/5860/5861/5864/5880,
    # grafana 7555/8168, watchdog 10110/10215; each mutant
    # applied alone is red, green unmutated (red-alone).
    import copy, importlib.util
    def load(name, rel):
        spec = importlib.util.spec_from_file_location(
            name, os.path.join(ROOT, rel))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    gov = load("governance_gate_kill48",
               "tools/governance_gate.py")
    now = "2026-12-28T16:00:00Z"
    good = {
        "fetched_at": now,
        "open_issues": [{"number": 266,
                         "labels": [{"name": "audit"}]}],
        "reviewer_acts": [
            {"author": "coderabbitai[bot]",
             "at": "2026-12-28T15:00:00Z", "pr": 290,
             "kind": "review"},
            {"author": "cubic-dev-ai[bot]",
             "at": "2026-12-27T15:00:00Z", "pr": 264,
             "kind": "review"}],
        "merged_prs": [{"number": 290, "author": "moos-sherbo",
                        "merged_by": "moos-sherbo",
                        "merged_at": "2026-12-28T15:20:23Z"}],
        "closed_issues": [
            {"number": 259, "state_reason": "completed",
             "closing_comment": {
                 "author": "moos-sherbo",
                 "body": "Acceptance verified, PR #263 "
                         "merged to main 0daa4340"}},
            {"number": 260, "state_reason": "not_planned",
             "closing_comment": {
                 "author": "moos-sherbo",
                 "body": "Duplicate of #259"}}]}
    # 5859/5860/5861/5864: duplicate target only in
    # closed_issues completed (never open) still admits
    assert gov.check_live_governance(good, now) == []
    # 5880: acceptance pattern without PR/run/main, and
    # vice versa, both red close-evidence-missing
    for body in ("Acceptance verified",
                 "PR #263 merged"):
        bundle = copy.deepcopy(good)
        bundle["closed_issues"][0]["closing_comment"][
            "body"] = body
        errors = gov.check_live_governance(bundle, now)
        assert ("governance-live-close-evidence-missing:#259"
                in errors), (body, errors)
    mg = load("mutmut_grafana_kill48", "tools/mutmut_grafana.py")
    def shard(i):
        return {"shard": i, "state": "stalled", "done": 0,
                "total": 0, "killed": 0, "survived": 0,
                "suspicious": 0, "timeout": 0, "skipped": 0,
                "untested": 0, "launched": True,
                "terminal": False, "progress_age_s": 999,
                "worker": "alive", "prev_done": 0}
    sample = {
        "group": 2, "ts": 1700000000.0, "elapsed_s": 10,
        "sampler_ms": 1, "prev_ts": 1699999940.0,
        "clk_tck": 100, "shards": [shard(3), shard(5)],
        "cpu": {"cpu0": [1000, 500]},
        "cpu_prev": {"cpu0": [0, 0]},
        "ram_used_bytes": 1073741824,
        "ram_total_bytes": 16759398400, "swap_used_bytes": 0,
        "swap_total_bytes": 3221221376, "load1": 0.1,
        "load5": 0.1, "load15": 0.1, "procs": [],
        "backlog_bytes": 0, "backlog_lines": 0,
        "last_push_ms": 1, "push_fails": 0,
        "checkpoint_state": "done", "checkpoint_age_s": 1,
        "checkpoint_duration_s": 1, "disk_free_bytes": 1000,
        "tmp_bytes": 0, "cache_bytes": 0, "unavailable": {},
        "sampler_failures": []}
    # 7555: zero-progress verdict join exact
    line = mg.heartbeat_diag_line(sample)
    assert "verdict=shard-zero-progress:3,5 " in line, line
    # 8168: cache_bytes sums every shard cache exact
    saved_proc = os.environ.get("MUTMUT_DIAG_PROC_ROOT")
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "proc"))
        os.environ["MUTMUT_DIAG_PROC_ROOT"] = os.path.join(
            td, "proc")
        for s, size in ((0, 111), (1, 222)):
            os.makedirs(os.path.join(td, f"s{s}"))
            open(os.path.join(td, f"s{s}", ".mutmut-cache"),
                 "wb").write(b"x" * size)
        try:
            line = mg._diag_for_ship(
                0, [0, 1], td, 1700000000.0,
                {0: ([], None), 1: ([], None)})
        finally:
            if saved_proc is None:
                os.environ.pop("MUTMUT_DIAG_PROC_ROOT", None)
            else:
                os.environ["MUTMUT_DIAG_PROC_ROOT"] = saved_proc
    assert " cache_bytes=333 " in line, line
    # 10110: watchdog helper default path exact, fetch argv
    saved_helper = os.environ.pop("GITHUB_API_HELPER", None)
    try:
        wd = load("mutmut_silence_watchdog_kill48",
                  "tools/mutmut_silence_watchdog.py")
    finally:
        if saved_helper is not None:
            os.environ["GITHUB_API_HELPER"] = saved_helper
    want_helper = os.path.expanduser(
        "~/workspace/custom-connectors/custom.github/bin/"
        "github_api.py")
    assert wd.GITHUB_API_HELPER == want_helper, \
        wd.GITHUB_API_HELPER
    fetch_calls = []
    real_run = wd.subprocess.run
    class _Done:
        returncode, stdout, stderr = 0, '{"jobs": []}', ""
    wd.subprocess.run = (
        lambda argv, **kw: (fetch_calls.append(argv),
                            _Done())[1])
    try:
        status, _payload = wd.authenticated_jobs_fetch(123)
    finally:
        wd.subprocess.run = real_run
    assert status == 200, status
    assert fetch_calls[0][1] == want_helper, fetch_calls
    # 10215: newest_line_ts end arg pair exact
    with tempfile.TemporaryDirectory() as td:
        key = os.path.join(td, "key")
        open(key, "w").write("kill48key\n")
        saved_key = wd.KEY_FILE
        curl_calls = []
        wd.KEY_FILE = key
        wd.curl_json = (
            lambda args, timeout=20: (
                curl_calls.append(args),
                {"status": "success",
                 "data": {"result": []}})[1])
        try:
            got = wd.newest_line_ts("123-1", "0", 1700000000.0)
        finally:
            wd.KEY_FILE = saved_key
    assert got is None, got
    args = curl_calls[0]
    end_arg = f"end={1700000000 * 10**9}"
    assert args[args.index(end_arg) - 1] == \
        "--data-urlencode", args


# [utest->req~req-062~1]
def test_kill_207_proof52321739960_partition_exact():
    # Machine-readable gate for the proof 52321739960 new
    # survivor partition (66 = 48 killed + 18 equivalent;
    # 145 observed = 79 documented equivalent + 66): exact
    # rows, row-block sha256, declared-hash equality and
    # cited killed source lines exact. Equivalent rows
    # (9997, 9707, 9708, 9677, 10003, 10004, 10006, 9468,
    # 10306, 10308, 10310, 10311, 10312, 10313, 9668, 10315,
    # 10316, 10317) carry per-row proof and are never
    # source-pinned by this gate.
    import hashlib, re
    text = open(os.path.join(
        ROOT, "docs/mutmut-survivors-207.md")).read()
    marker = ("## Run 52321739960 proof survivors new "
              "partition (66 = 48 killed + 18 equivalent)")
    assert text.count(marker) == 1, marker
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    # provenance exact, cross-checked against the live-log
    # record on main: a wrong run head, enumeration hash,
    # survivor arithmetic or partial-shard status must red
    for needle in (
            "Proof run 52321739960 head "
            "3953cb3a8b4b68db769da6d7d0fbf69df9a5bcec, universe "
            "10387, enumeration hash "
            "ca7abcdfcc6b2c78bb734637e9277fad9033277ef5ddbdf8d4da4b9c938b4861.",
            "Survivors observed 145 = 79 documented equivalent "
            "above + 66 new partitioned here (48 killed red-alone",
            "+ 18 equivalent with per-row proof); group0 partial "
            "(shard4 dead, #467), group3 unmeasured (#464)"):
        assert needle in section, needle
    record = open(os.path.join(
        ROOT, "docs/live-log-records/52321739960.md")).read()
    for needle in (
            "Run: 52321739960\n",
            "Head: 3953cb3a8b4b68db769da6d7d0fbf69df9a5bcec\n",
            "universe10387",
            "hash ca7abcdfcc6b2c78bb734637e9277fad9033277ef5ddbdf8d4da4b9c938b4861",
            "145 observed = 79 documented equivalent + 66 new",
            "66 = 48 killed + 18 equivalent"):
        assert needle in record, needle
    ids = [5859, 5860, 5861, 5864, 5880, 7555, 8168, 9161, 9163, 9185, 9186, 9221, 9223, 9246, 9315, 9332, 9339, 9340, 9356, 9384, 9385, 9387, 9390, 9411, 9412, 9419, 9468, 9472, 9474, 9490, 9552, 9577, 9649, 9668, 9677, 9707, 9708, 9734, 9739, 9746, 9756, 9759, 9802, 9803, 9804, 9805, 9904, 9997, 10000, 10001, 10003, 10004, 10006, 10026, 10061, 10110, 10215, 10306, 10308, 10310, 10311, 10312, 10313, 10315, 10316, 10317]
    rows = [ln for ln in section.splitlines()
            if any(ln.startswith(f"- {i} ") for i in ids)]
    expected = [
        '- 5859 tools/governance_gate.py:788 diff=`len(re.findall(r"Duplicate of #(\\d+)", body)) == 1 and int(re.findall(r"Duplicate of #(\\d+)", body)[0]) in ({i.get("number") for i in bundle.get("open_issues") or []} | {i.get("number") for i in bundle.get("closed_issues") or [] if i.get("state_reason") == "completed"})):`->`len(re.findall(r"Duplicate of #(\\d+)", body)) == 1 and int(re.findall(r"Duplicate of #(\\d+)", body)[0]) in ({i.get("number") for i in bundle.get("open_issues") or []} | {i.get("XXnumberXX") for i in bundle.get("closed_issues") or [] if i.get("state_reason") == "completed"})):` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone',
        '- 5860 tools/governance_gate.py:788 diff=`len(re.findall(r"Duplicate of #(\\d+)", body)) == 1 and int(re.findall(r"Duplicate of #(\\d+)", body)[0]) in ({i.get("number") for i in bundle.get("open_issues") or []} | {i.get("number") for i in bundle.get("closed_issues") or [] if i.get("state_reason") == "completed"})):`->`len(re.findall(r"Duplicate of #(\\d+)", body)) == 1 and int(re.findall(r"Duplicate of #(\\d+)", body)[0]) in ({i.get("number") for i in bundle.get("open_issues") or []} | {i.get("number") for i in bundle.get("XXclosed_issuesXX") or [] if i.get("state_reason") == "completed"})):` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone',
        '- 5861 tools/governance_gate.py:788 diff=`len(re.findall(r"Duplicate of #(\\d+)", body)) == 1 and int(re.findall(r"Duplicate of #(\\d+)", body)[0]) in ({i.get("number") for i in bundle.get("open_issues") or []} | {i.get("number") for i in bundle.get("closed_issues") or [] if i.get("state_reason") == "completed"})):`->`len(re.findall(r"Duplicate of #(\\d+)", body)) == 1 and int(re.findall(r"Duplicate of #(\\d+)", body)[0]) in ({i.get("number") for i in bundle.get("open_issues") or []} | {i.get("number") for i in bundle.get("closed_issues") and [] if i.get("state_reason") == "completed"})):` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone',
        '- 5864 tools/governance_gate.py:788 diff=`len(re.findall(r"Duplicate of #(\\d+)", body)) == 1 and int(re.findall(r"Duplicate of #(\\d+)", body)[0]) in ({i.get("number") for i in bundle.get("open_issues") or []} | {i.get("number") for i in bundle.get("closed_issues") or [] if i.get("state_reason") == "completed"})):`->`len(re.findall(r"Duplicate of #(\\d+)", body)) == 1 and int(re.findall(r"Duplicate of #(\\d+)", body)[0]) in ({i.get("number") for i in bundle.get("open_issues") or []} | {i.get("number") for i in bundle.get("closed_issues") or [] if i.get("state_reason") == "XXcompletedXX"})):` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone',
        '- 5880 tools/governance_gate.py:792 diff=`(issue.get("state_reason") == "completed" and (not re.search(r"Acceptance verified|COMPLETE|Done\\.", body) or not re.search(r"PR #\\d+|run \\d+|main [0-9a-f]{7}", body))) or \\`->`(issue.get("state_reason") == "completed" and (not re.search(r"Acceptance verified|COMPLETE|Done\\.", body) and not re.search(r"PR #\\d+|run \\d+|main [0-9a-f]{7}", body))) or \\` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone',
        '- 7555 tools/mutmut_grafana.py:208 diff=`+ ([f"shard-zero-progress:{\',\'.join(zero)}"] if zero else [])`->`+ ([f"shard-zero-progress:{\'XX,XX\'.join(zero)}"] if zero else [])` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone',
        '- 8168 tools/mutmut_grafana.py:632 diff=`cache_bytes += os.path.getsize(cache_path)`->`cache_bytes = os.path.getsize(cache_path)` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone',
        '- 9161 tools/mutmut_runner.py:179 diff=`source=source, index=0)`->`source=source, index=1)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9163 tools/mutmut_runner.py:180 diff=`tree = parse(ctx.source, error_recovery=False)`->`tree = parse(ctx.source, error_recovery=True)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9185 tools/mutmut_runner.py:198 diff=`if node.type in ("tfpdef", "import_from", "import_name"):`->`if node.type in ("XXtfpdefXX", "import_from", "import_name"):` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9186 tools/mutmut_runner.py:198 diff=`if node.type in ("tfpdef", "import_from", "import_name"):`->`if node.type in ("tfpdef", "XXimport_fromXX", "import_name"):` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9221 tools/mutmut_runner.py:214 diff=`if node.type == "annassign" and len(node.children) == 2:`->`if node.type == "XXannassignXX" and len(node.children) == 2:` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9223 tools/mutmut_runner.py:214 diff=`if node.type == "annassign" and len(node.children) == 2:`->`if node.type == "annassign" and len(node.children) == 3:` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9246 tools/mutmut_runner.py:247 diff=`out = tree.get_code().replace(" not not ", " ")`->`out = tree.get_code().replace("XX XX", " ")` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9315 tools/mutmut_runner.py:328 diff=`"ENHANCED_SHARD_MARKER")`->`"XXENHANCED_SHARD_MARKERXX")` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9332 tools/mutmut_runner.py:340 diff=`if cwd == root or cwd.startswith(root + "/"):`->`if cwd == root or cwd.startswith(root + "XX/XX"):` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9339 tools/mutmut_runner.py:356 diff=`time.sleep(0.05)`->`time.sleep(1.05)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9340 tools/mutmut_runner.py:361 diff=`os.killpg(pid, 0)`->`os.killpg(pid, 1)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9356 tools/mutmut_runner.py:408 diff=`fh.seek(0, os.SEEK_END)`->`fh.seek(1, os.SEEK_END)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9384 tools/mutmut_runner.py:429 diff=`head = "\\n".join(summary[:5]) + "\\n"`->`head = "XX\\nXX".join(summary[:5]) + "\\n"` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9385 tools/mutmut_runner.py:429 diff=`head = "\\n".join(summary[:5]) + "\\n"`->`head = "\\n".join(summary[:6]) + "\\n"` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9387 tools/mutmut_runner.py:429 diff=`head = "\\n".join(summary[:5]) + "\\n"`->`head = "\\n".join(summary[:5]) + "XX\\nXX"` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9390 tools/mutmut_runner.py:430 diff=`bounded = head + bounded[-(limit - len(head)):]`->`bounded = head + bounded[+(limit - len(head)):]` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9411 tools/mutmut_runner.py:460 diff=`os.O_CREAT | os.O_RDWR, 0o644)`->`os.O_CREAT & os.O_RDWR, 0o644)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9412 tools/mutmut_runner.py:460 diff=`os.O_CREAT | os.O_RDWR, 0o644)`->`os.O_CREAT | os.O_RDWR, 421)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9419 tools/mutmut_runner.py:470 diff=`f"slots={slots} waited_s={waited:.0f}")`->`f"XXslots={slots} waited_s={waited:.0f}XX")` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9468 tools/mutmut_runner.py:593 diff=`"MUTMUT_PHASE_PROGRESS_S", "60"))`->`"MUTMUT_PHASE_PROGRESS_S", "XX60XX"))` result=equivalent evidence=proof -- MUTMUT_PHASE_PROGRESS_S default \'XX60XX\': float() raises ValueError, except sets progress_s=60.0, identical to float(\'60\'); env-set case overrides both',
        '- 9472 tools/mutmut_runner.py:599 diff=`if progress_label and progress_s > 0 and \\`->`if progress_label and progress_s >= 0 and \\` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9474 tools/mutmut_runner.py:600 diff=`time.monotonic() - last_progress \\`->`time.monotonic() + last_progress \\` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9490 tools/mutmut_runner.py:611 diff=`min(remaining, 0.5))`->`min(remaining, 1.5))` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9552 tools/mutmut_runner.py:692 diff=`_active_child[0] = None`->`_active_child[0] = ""` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9577 tools/mutmut_runner.py:707 diff=`if arg in ("--paths-to-mutate", "--tests-dir",`->`if arg in ("--paths-to-mutate", "XX--tests-dirXX",` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9649 tools/mutmut_runner.py:744 diff=`raise RuntimeError("REJECT enhanced-arg paths-to-mutate empty")`->`raise RuntimeError("XXREJECT enhanced-arg paths-to-mutate emptyXX")` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9668 tools/mutmut_runner.py:791 diff=`sys.dont_write_bytecode = False`->`sys.dont_write_bytecode = None` result=equivalent evidence=proof -- sys.dont_write_bytecode None vs False: CPython reads the flag by truthiness only; bytecode writing enabled identically (PYTHONDONTWRITEBYTECODE popped above)',
        '- 9677 tools/mutmut_runner.py:812 diff=`mutmut_config = None`->`mutmut_config = ""` result=equivalent evidence=proof -- mutmut_config \'\' vs None: overwritten when config file exists; otherwise only read is \'is not None and hasattr(pre_mutation)\', \'\' has no pre_mutation, same skip',
        '- 9707 tools/mutmut_runner.py:843 diff=`no_progress=True, ci=False, rerun_all=opts["rerun_all"])`->`no_progress=False, ci=False, rerun_all=opts["rerun_all"])` result=equivalent evidence=proof -- enhanced Config no_progress read only by mutmut run_mutation_tests progress printer, never by enhanced engine/add_mutations_by_file; repo pre_mutation reads only coverage_data/test_command',
        '- 9708 tools/mutmut_runner.py:843 diff=`no_progress=True, ci=False, rerun_all=opts["rerun_all"])`->`no_progress=True, ci=True, rerun_all=opts["rerun_all"])` result=equivalent evidence=proof -- enhanced Config ci read nowhere in mutmut 2.5.1 or enhanced engine; repo pre_mutation reads only coverage_data/test_command',
        '- 9734 tools/mutmut_runner.py:876 diff=`os.environ.get("MUTMUT_BASELINE_SLOT_DIR", "/tmp"),`->`os.environ.get("XXMUTMUT_BASELINE_SLOT_DIRXX", "/tmp"),` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9739 tools/mutmut_runner.py:882 diff=`os.environ["ENHANCED_BASELINE_ACTIVE"] = "1"`->`os.environ["ENHANCED_BASELINE_ACTIVE"] = "XX1XX"` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9746 tools/mutmut_runner.py:888 diff=`print(f"REJECT enhanced-baseline phase=baseline {e}",`->`print(f"XXREJECT enhanced-baseline phase=baseline {e}XX",` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9756 tools/mutmut_runner.py:899 diff=`print(f"REJECT enhanced-baseline rc={rc}", flush=True)`->`print(f"XXREJECT enhanced-baseline rc={rc}XX", flush=True)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9759 tools/mutmut_runner.py:903 diff=`with open(".enhanced-costs.json", "w") as fh:`->`with open("XX.enhanced-costs.jsonXX", "w") as fh:` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9802 tools/mutmut_runner.py:940 diff=`remove_newline = bool(source) and not source.endswith("\\n")`->`remove_newline = bool(source) and  source.endswith("\\n")` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9803 tools/mutmut_runner.py:940 diff=`remove_newline = bool(source) and not source.endswith("\\n")`->`remove_newline = bool(source) and not source.endswith("XX\\nXX")` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9804 tools/mutmut_runner.py:940 diff=`remove_newline = bool(source) and not source.endswith("\\n")`->`remove_newline = bool(source) or not source.endswith("\\n")` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9805 tools/mutmut_runner.py:940 diff=`remove_newline = bool(source) and not source.endswith("\\n")`->`remove_newline = None` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9904 tools/mutmut_runner.py:1037 diff=`f"elapsed_s={time.monotonic() - start:.3f}",`->`f"elapsed_s={time.monotonic() + start:.3f}",` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 9997 tools/mutmut_runner.py:1130 diff=`swallow_output=True,`->`swallow_output=False,` result=equivalent evidence=proof -- verdict-gate Config swallow_output read only in mutmut run_mutation pre/post_mutation branches, both None here; callback is lambda _line: None; unread',
        '- 10000 tools/mutmut_runner.py:1134 diff=`baseline_time_elapsed=10.0, test_time_multiplier=2.0,`->`baseline_time_elapsed=11.0, test_time_multiplier=2.0,` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 10001 tools/mutmut_runner.py:1134 diff=`baseline_time_elapsed=10.0, test_time_multiplier=2.0,`->`baseline_time_elapsed=10.0, test_time_multiplier=3.0,` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 10003 tools/mutmut_runner.py:1135 diff=`test_time_base=0.0, dict_synonyms=[""], total=999,`->`test_time_base=0.0, dict_synonyms=["XXXX"], total=999,` result=equivalent evidence=proof -- verdict-gate dict_synonyms [\'XXXX\'] vs [\'\']: Config appends \'dict\' either way; fixture has no dict()/synonym power node, enumeration identical',
        '- 10004 tools/mutmut_runner.py:1135 diff=`test_time_base=0.0, dict_synonyms=[""], total=999,`->`test_time_base=0.0, dict_synonyms=[""], total=1000,` result=equivalent evidence=proof -- verdict-gate Config total read only as total!=1 cache check in run_mutation; 999 and 1000 both !=1',
        '- 10006 tools/mutmut_runner.py:1136 diff=`using_testmon=False, tests_dirs=["."],`->`using_testmon=False, tests_dirs=["XX.XX"],` result=equivalent evidence=proof -- verdict-gate Config tests_dirs read only by mutmut python_source_files guessing, never in gate path (add_mutations_by_file/run_mutation)',
        '- 10026 tools/mutmut_runner.py:1159 diff=`mutmut.mutmut_config = real_config`->`mutmut.mutmut_config = None` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 10061 tools/mutmut_runner.py:1198 diff=`print(str(e), flush=True)`->`print(str(e), flush=False)` result=killed evidence=test_kill_207_proof52321739960_runner_exact:red-alone',
        '- 10110 tools/mutmut_silence_watchdog.py:49 diff=`"~/workspace/custom-connectors/custom.github/bin/github_api.py"))`->`"XX~/workspace/custom-connectors/custom.github/bin/github_api.pyXX"))` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone',
        '- 10215 tools/mutmut_silence_watchdog.py:150 diff=`"--data-urlencode", f"end={int(now) * 10**9}",`->`"XX--data-urlencodeXX", f"end={int(now) * 10**9}",` result=killed evidence=test_kill_207_proof52321739960_other_exact:red-alone',
        '- 10306 tools/mutmut_silence_watchdog.py:213 diff=`(now - 3600, now - 600, "MUTMUT_SURFACE_SILENCE"),`->`(now - 3601, now - 600, "MUTMUT_SURFACE_SILENCE"),` result=equivalent evidence=proof -- self_test case started now-3601 vs now-3600, newest now-600: age 600>120, MUTMUT_SURFACE_SILENCE either way; started unread when newest present',
        '- 10308 tools/mutmut_silence_watchdog.py:213 diff=`(now - 3600, now - 600, "MUTMUT_SURFACE_SILENCE"),`->`(now - 3600, now - 601, "MUTMUT_SURFACE_SILENCE"),` result=equivalent evidence=proof -- self_test newest now-601 vs now-600: age>120 either way, MUTMUT_SURFACE_SILENCE identical',
        '- 10310 tools/mutmut_silence_watchdog.py:214 diff=`(now - 3600, now - 119, "OK"),`->`(now + 3600, now - 119, "OK"),` result=equivalent evidence=proof -- self_test started now+3600, newest now-119: age 119<=120 OK; started unread when newest present',
        '- 10311 tools/mutmut_silence_watchdog.py:214 diff=`(now - 3600, now - 119, "OK"),`->`(now - 3601, now - 119, "OK"),` result=equivalent evidence=proof -- self_test started now-3601, newest now-119: age 119 OK either way',
        '- 10312 tools/mutmut_silence_watchdog.py:214 diff=`(now - 3600, now - 119, "OK"),`->`(now - 3600, now + 119, "OK"),` result=equivalent evidence=proof -- self_test newest now+119: age -119<=120 OK, same verdict as age 119',
        '- 10313 tools/mutmut_silence_watchdog.py:214 diff=`(now - 3600, now - 119, "OK"),`->`(now - 3600, now - 120, "OK"),` result=equivalent evidence=proof -- self_test newest now-120 vs now-119: age<=120 both, strict > threshold, OK identical',
        '- 10315 tools/mutmut_silence_watchdog.py:215 diff=`(now - 3600, now - 120, "OK"),          # strict > threshold`->`(now + 3600, now - 120, "OK"),          # strict > threshold` result=equivalent evidence=proof -- self_test started now+3600, newest now-120: age 120 OK; started unread when newest present',
        '- 10316 tools/mutmut_silence_watchdog.py:215 diff=`(now - 3600, now - 120, "OK"),          # strict > threshold`->`(now - 3601, now - 120, "OK"),          # strict > threshold` result=equivalent evidence=proof -- self_test started now-3601, newest now-120: age 120 OK either way',
        '- 10317 tools/mutmut_silence_watchdog.py:215 diff=`(now - 3600, now - 120, "OK"),          # strict > threshold`->`(now - 3600, now + 120, "OK"),          # strict > threshold` result=equivalent evidence=proof -- self_test newest now+120: age -120 OK, same as age 120 boundary',
    ]
    assert rows == expected, rows
    assert sum("result=killed" in r for r in rows) == 48
    assert sum("result=equivalent" in r for r in rows) == 18
    digest = hashlib.sha256(
        ("\n".join(rows) + "\n").encode()).hexdigest()
    assert digest == 'cb2dcd3037a8edfded493f8db4ba817bb18c9bdddea518e04451a84bfc949607', digest
    assert f"Row-block sha256={digest}" in section
    # killed rows only: source-pinning equivalent lines
    # would kill them meta-textually in a mutmut run
    for row in rows:
        if "result=killed" not in row:
            continue
        m = re.match(
            r"- \d+ (\S+):(\d+) diff=`(.*)`->`", row)
        assert m, row
        rel, ln_no, fragment = m.group(1), int(m.group(2)), \
            m.group(3)
        source = open(os.path.join(ROOT, rel)).read(
            ).splitlines()
        assert fragment in source[ln_no - 1], (
            rel, ln_no, source[ln_no - 1])
    # made-to-fail: a doctored row must not match
    doctored = list(rows)
    doctored[0] = doctored[0].replace(
        "result=killed", "result=equivalent")
    assert doctored != expected

# [utest->req~req-068~1]
def test_req068_lane_silence_watchdog_exact():
    # #565: masking / unarmed / re-alert / fresh controls exact.
    script = os.path.join(ROOT, "tools", "lane-silence-watchdog.sh")
    assert os.path.isfile(script), "test_req068_lane_silence_watchdog_exact lane-silence-watchdog-missing"
    now = 1798850000
    with tempfile.TemporaryDirectory() as td:
        armed = os.path.join(td, "armed"); exp = os.path.join(td, "expected")
        os.makedirs(armed); os.makedirs(exp)
        state = os.path.join(td, "state")
        def run(at):
            r = subprocess.run(["bash", script, armed, exp, state, str(at)],
                               capture_output=True, text=True, check=False)
            assert r.returncode == 0, r.stderr
            return r.stdout
        with open(os.path.join(armed, "dead.since"), "w") as fh:
            fh.write(str(now - 600))
        hb = os.path.join(armed, "dead.heartbeat"); open(hb, "w").close()
        os.utime(hb, (now - 600, now - 600))
        shared = os.path.join(td, "shared.md"); open(shared, "w").close()
        os.utime(shared, (now, now))  # fresh shared checkpoint must not mask
        assert run(now) == "ALERT lane=dead silent=10m\n"
        assert run(now + 60) == ""  # same bucket deduped
        assert run(now + 300) == "ALERT lane=dead silent=15m\n"  # re-alert
        with open(os.path.join(exp, "never.since"), "w") as fh:
            fh.write(str(now - 600))
        out = run(now + 600)
        assert "ALERT lane=never UNARMED silent=20m\n" in out, out
        os.utime(hb, (now + 600, now + 600))
        os.remove(os.path.join(exp, "never.since"))
        assert run(now + 600) == ""
        # Held lock: bounded wait, named failure -- never silence later polls.
        import fcntl
        with open(state + ".lock", "w") as lock_fh:
            fcntl.flock(lock_fh, fcntl.LOCK_EX)
            r = subprocess.run(["bash", script, armed, exp, state,
                                str(now + 900), "1"],
                               capture_output=True, text=True, check=False,
                               timeout=10)
            assert r.returncode == 1, (r.returncode, r.stdout, r.stderr)
            assert r.stdout == "ALERT lane-watchdog lock-timeout\n", r.stdout
        # Released: the next poll alerts normally (timeout ate no bucket).
        assert run(now + 900) == "ALERT lane=dead silent=5m\n"
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    funcs = open(os.path.join(ROOT, "docs", "plan-functionalities.md")).read()
    for needle in ("### REQ-068", "req~req-068~1", "own heartbeat"):
        assert needle in plan, needle
    for needle in ("[TPKG-LIVE-12 \u00b7 COMPLETE \u00b7 issue #565, test_req068_lane_silence_watchdog_exact]", "| **Total** | **124/136 = 91.2%** |"):
        assert needle in funcs, needle


if __name__ == "__main__":
    test_enhanced_python_mutant_engine_exact()
    test_enhanced_warm_bytecode_431_exact()
    test_mutmut207_other_watchdog_survivors_exact()
    test_mutmut207_coverage_gate_survivors_exact()
    test_mutmut_tools_cli_missing_args_named_reject_217()
    test_mutmut_runner_exit_map_185()
    test_mutmut_parallel_guard_160()
    test_mutmut_merge_accounting_139()
    test_coverage_scope_137()
    test_coverage_gate_units_137()
    test_mutmut_config_pre_mutation_137()
    test_dispatch_validator_main_137()
    test_runtime_coverage_denominator_222()
    test_mutmut_all_shipped_219(); test_mutmut219_dispatch_config_exact(); test_mutmut219_coverage_gate_exact(); test_mutmut219_merge_exact(); test_mutmut219_survivors_tools_exact(); test_mutmut219_survivors_coverage_config_runner_exact(); test_mutmut207_validate_exact(); test_mutmut207_coverage_config_merge_exact(); test_mutmut207_final_checkpoint_comment_order(); test_final_checkpoint_retry_rc_265(); test_tpkg_tpkg_mut_03_complete(); test_tpkg_tpkg_mut_01_complete(); test_mutmut287_hash_of_tests_volatile_exact(); test_mutmut207b_partition_exact(); test_mutmut_287_merge_workflow_shell_exact(); test_mutmut351_merge_env_isolation(); test_mutmut_207_merge_tmp_isolation(); test_mutmut_207_coverage_env_isolation(); test_mutmut_baseline_live_ship_and_coverage_prune(); test_mutmut_359_progress_shard_isolation(); test_mutmut_checkpoint_blocks_ship_cadence(); test_mutmut_named_silence_verdict_shipper_361(); test_mutmut207c_merge_config_exact()
    test_tpkg_tpkg_test_05_complete(); test_tpkg_tpkg_test_03_complete(); test_tpkg_tpkg_test_07_complete(); test_mutmut207_merge_live_log_record_51808700259()
    test_mutmut_287_ckpt_tmp_isolation()
    test_watchdog_github_403_never_poisons_cache_or_fakes_silence(); test_watchdog_cache_tmp_unique_per_process()
    test_silence_verdict_fixture_margin_394()
    test_mutmut_207_other_kill_partition_exact()
    test_mutmut_shard_death_watchdog_exact()
    test_kill_207_g3_watchdog_survivors_exact()
    test_kill_207_preflight_partition_closure_exact()
    test_memory_guard_422_exact()
    test_memory_guard_shard_bound_422_exact()
    test_memory_guard_shard_containment_422_exact()
    test_memory_guard_yaml_dispatch_422_exact()
    test_kill_207_proof52023241288_other_watchdog_exact()
    test_kill_207_proof52023241288_other_coverage_runner()
    test_plan_pytest_install_207_exact()
    test_mutmut_baseline_slots_444_exact()
    test_207_444_baseline_slots_inherited_env_exact()
    test_kill_207_proof52176997157_runner_exact()
    test_kill_207_proof52176997157_partition_exact()
    test_cubic448_207_fixture_bounds_exact()
    test_kill_207_smoke52230224604_partition_exact()
    test_kill_207_smoke52266220316_runner_exact()
    test_kill_207_smoke52266220316_partition_exact()
    test_idle_pr_watch_456_exact()
    test_record_207_run52306235164_exact()
    test_464_shard_death_dead_rows_root_exact()
    test_467_ancestor_proof_sweep_exact()
    test_kill_207_proof52321739960_runner_exact()
    test_kill_207_proof52321739960_other_exact()
    test_kill_207_proof52321739960_partition_exact()
    test_req068_lane_silence_watchdog_exact()
    print("tools tests PASS")

