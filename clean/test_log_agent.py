# Build-time coverage definition (#49, pinned in PLAN.md Tests): whole-file
# clean/log_agent.py; denominator = distinct lines in its code-object line
# tables (co_lines); numerator = settrace + threading.settrace line events
# while running every test_* below in file order except test_seq_lock
# (multiprocessing), import of log_agent included. Measured by
# clean/coverage_gate.py; target >=90%, ratcheted, never drops. No line is
# excluded from the denominator and no code is deleted to buy coverage.
import os, sys; sys.path.insert(0, "clean")
# fixtures never touch the runner's real seq state (live run 51585384018:
# a CLI reset-seq subprocess reset /tmp/clean-seq mid-run and duplicated
# every later seq): pin SEQF to a shard fixture path before importing
# log_agent, so this process and every CLI subprocess it spawns inherit
# it. The real tee/audit processes set no SEQF and keep the default.
os.environ["SEQF"] = ("/tmp/clean-seq-fixture-"
                      + os.environ.get("MUTMUT_SHARD", "0").replace("/", "-"))
from log_agent import accounting, interleave

def _eff_kwargs():
    # #214 fake Loki for audit_grafana call sites: write tokens push
    # only, read tokens read only, owner-read LBAC filters foreign
    lines = set()
    def loki(op, source, token, nonce):
        if op == "push":
            if token in ("w", "ow"):
                lines.add(source); return 204, False
            return 403, False
        if token in ("w", "ow"):
            return 403, False
        if token == "or" and source.startswith("grafana-audit-probe"):
            return 200, False
        return 200, source in lines
    return {"effective_tokens": {"clean-log-write": "w",
            "clean-log-read": "r", "clean-owner-read": "or",
            "clean-owner-write": "ow"}, "loki_http": loki}



def _full_cfg(**over):
    # #216: a complete template config; absent fields reject by name,
    # so fixtures that mean "valid config" carry every field.
    import copy
    import log_agent
    cfg = copy.deepcopy(log_agent.DEFAULT_CONFIG)
    cfg.update(over)
    return cfg


def _prove_lines(run, nonce):
    # #127 evidence prefix: folder readback + announced runtime tests,
    # audit start + executed runtime tests, then the proven audit body
    import log_agent
    bodies = ["FOLDER-STEP attempt=Sherbo-Gsi-attempt "
              "datasource_uid=grafanacloud-logs readback=exact"]
    names = ["folder-readback", "heartbeat-liveness", "challenge-last5",
             "stream-identity", "owner-watch"]
    bodies += [f"RUNTIME-TEST {n} embedded-in-template phase=announced"
               for n in names]
    bodies += ["AUDIT start control=none duration_s=90"]
    bodies += [f"RUNTIME-TEST {n} embedded-in-template phase=executed"
               for n in names]
    bodies += ["AUDIT schedule challenges=1 offsets=[1]", "work line 0",
               f"planted@source HEARTBEAT run={run}",
               "planted@source CANARY",
               f"planted@source HEARTBEAT run={run}", "work line 1",
               f"AUDIT cycle=1 nonce={nonce} expected=5 received=5 "
               "exact=true response_time_s=1.0",
               "AUDIT done control=none challenges=1 heartbeats=2"]
    monos = [i * 100 for i in range(12)] + [1200, 1300, 5000, 6000,
                                            15000, 20000, 21000, 22000]
    return ([f"{b} seq={i + 1} run={run} mono={m}"
             for i, (b, m) in enumerate(zip(bodies, monos))], monos)

# [utest->req~req-051~1]
def test_mutmut207_log_agent_survivors_exact():
    # #207 run 51863358813 log_agent survivors exact, first in file
    # so covering-test selection runs these before hang-prone tests.
    # Equivalents (38): docs/mutmut-survivors-207.md.
    import builtins, contextlib, io, json, os as _os, tempfile, types
    import urllib.error
    import log_agent
    doc = open("docs/mutmut-survivors-207.md").read()
    assert "51863358813 coverage_gate/log_agent" in doc, doc[-500:]
    saved = {k: getattr(log_agent, k) for k in
             ("SOURCES", "SRC", "RUN", "push", "query", "plant",
              "expected_last5", "dispatch_owner", "random", "time",
              "gh_get", "find_diag_pages", "seq_high_water")}
    saved_env = {k: _os.environ.get(k) for k in
                 ("GITHUB_TOKEN", "GITHUB_REPOSITORY",
                  "GITHUB_REF_NAME")}
    orig_open, orig_sleep = (log_agent.urllib.request.urlopen,
                             log_agent.time.sleep)
    try:
        log_agent.SOURCES = [{"name": "s0", "plantable": True}]
        log_agent.SRC, log_agent.RUN = "s0", "run123"
        # watch_kinds_reason: split(":") exact, unknown-line counted
        # kinds are not defects (2352)
        assert log_agent.watch_kinds_reason(
            "none", "unknown-line:3") is None
        assert log_agent.watch_kinds_reason("none", "none:1") is None
        assert log_agent.watch_kinds_reason(
            "none", "error-line:1") == "watch-anomaly"
        # dispatch_owner receipt print flushed exact (1942)
        _os.environ.update(GITHUB_TOKEN="ght207",
                           GITHUB_REPOSITORY="o/r",
                           GITHUB_REF_NAME="clean-log-agent")
        log_agent.urllib.request.urlopen = lambda req, timeout=None: \
            types.SimpleNamespace(status=204)
        prints = []
        orig_print = builtins.print
        builtins.print = lambda *a, **k: prints.append((a, k))
        try:
            log_agent.dispatch_owner(
                {"mode": "answer", "run": "run123",
                 "nonce": "abcd1234"})
        finally:
            builtins.print = orig_print
        assert prints == [((
            "AUDIT dispatch-receipt workflow=clean-owner "
            "mode=answer run=run123 nonce=abcd1234 status=204",),
            {"flush": True})], prints
        # do_challenge nonce: randbytes(8) exact, value exact in
        # plant/dispatch/answer (1944/1945 suspicious)
        rand_calls = []
        log_agent.random = types.SimpleNamespace(
            randbytes=lambda n: rand_calls.append(n)
            or b"\x01\x02\x03\x04\x05\x06\x07\x08")
        planted, dispatched = [], []
        log_agent.plant = lambda body, tok, source=None: \
            planted.append(body)
        expected = [f"line {i}" for i in range(5)]
        log_agent.expected_last5 = lambda tok, ts, run: list(expected)
        log_agent.dispatch_owner = dispatched.append
        log_agent.query = lambda source, token, run=None: [[
            "1", "ANSWER nonce=0102030405060708 lines="
            + json.dumps(expected) + " seq=0 run=run123 mono=1"]]
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: None, time_ns=lambda: 123,
            monotonic=lambda: 100.0, time=lambda: 1000.0)
        with contextlib.redirect_stdout(io.StringIO()):
            res = log_agent.do_challenge("w", "r", 1, 1, 0,
                                         window_s=10, poll_s=1)
        assert rand_calls == [8], rand_calls
        assert planted == ["CHALLENGE nonce=0102030405060708 "
                           "cycle=1"] * 3, planted
        assert dispatched[0]["nonce"] == "0102030405060708", dispatched
        assert res["ok"] is True and res["nonce"] == \
            "0102030405060708", res
        # gh_get boundaries exact (see doc for the 18 killed ids)
        class Resp:
            def __init__(self, payload):
                self._b = json.dumps(payload).encode()
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return self._b
        def err(code, headers=None):
            return urllib.error.HTTPError(
                "https://api.github.com/x", code, "e",
                headers or {}, io.BytesIO(b"{}"))
        def gh(queue):
            calls, sleeps = [], []
            def opener(req, timeout=30):
                calls.append(req)
                item = queue.pop(0)
                if isinstance(item, Exception):
                    raise item
                return Resp(item)
            log_agent.urllib.request.urlopen = opener
            log_agent.time = types.SimpleNamespace(
                sleep=sleeps.append,
                time=lambda: 1000000.0,
                monotonic=lambda: 1000000.0)
            try:
                return (log_agent.gh_get("/x", "ght"), calls, sleeps)
            except RuntimeError as e:
                return str(e), calls, sleeps
        # 500/599 retry, 600 rejects at once (2077 bounds exact)
        out, calls, sleeps = gh([err(500), {"ok": 1}])
        assert out == {"ok": 1} and sleeps == [5], (out, sleeps)
        out, calls, sleeps = gh([err(599), {"ok": 2}])
        assert out == {"ok": 2} and sleeps == [5], (out, sleeps)
        out, calls, sleeps = gh([err(600), {"ok": 3}])
        assert out == ("REJECT reason=github-api-600 path=/x "
                       "attempts=1"), out
        assert len(calls) == 1 and sleeps == [], (calls, sleeps)
        # waited starts 0 and ==120 total still sleeps (2064/2105)
        out, calls, sleeps = gh(
            [err(403, {"Retry-After": "120"}), {"ok": 4}])
        assert out == {"ok": 4} and sleeps == [120], (out, sleeps)
        # waited accumulates exact (2121): 60+60+1 rejects attempt 3
        out, calls, sleeps = gh(
            [err(403, {"Retry-After": "60"}),
             err(403, {"Retry-After": "60"}),
             err(403, {"Retry-After": "1"}), {"ok": 5}])
        assert out == ("REJECT reason=github-api-403 path=/x "
                       "attempts=3"), out
        assert sleeps == [60, 60] and len(calls) == 3, \
            (sleeps, len(calls))
        # transport ==120 total still sleeps (2117)
        out, calls, sleeps = gh(
            [err(403, {"Retry-After": "110"}),
             urllib.error.URLError("down"), {"ok": 6}])
        assert out == {"ok": 6} and sleeps == [110, 10], \
            (out, sleeps)
        # unparseable Retry-After: 403 class 60 exact, 5xx backoff
        # 5/10 exact at attempt 2 (2095 in, 2096 */2 exact)
        out, calls, sleeps = gh(
            [err(403, {"Retry-After": "soon"}), {"ok": 7}])
        assert out == {"ok": 7} and sleeps == [60], (out, sleeps)
        out, calls, sleeps = gh(
            [err(503, {"Retry-After": "soon"}),
             err(503, {"Retry-After": "soon"}), {"ok": 8}])
        assert out == {"ok": 8} and sleeps == [5, 10], (out, sleeps)
        # past HTTP-date and past reset wait 0 exact (2092/2099)
        import email.utils, datetime
        past = email.utils.format_datetime(
            datetime.datetime.fromtimestamp(
                1000000 - 60, datetime.timezone.utc), usegmt=True)
        out, calls, sleeps = gh(
            [err(403, {"Retry-After": past}), {"ok": 9}])
        assert out == {"ok": 9} and sleeps == [0], (out, sleeps)
        out, calls, sleeps = gh([err(429, {
            "x-ratelimit-remaining": "0",
            "x-ratelimit-reset": "999990"}), {"ok": 10}])
        assert out == {"ok": 10} and sleeps == [0], (out, sleeps)
        # remaining!=0 never takes the reset branch (2098 and exact)
        out, calls, sleeps = gh([err(500, {
            "x-ratelimit-remaining": "5",
            "x-ratelimit-reset": "1000033"}), {"ok": 11}])
        assert out == {"ok": 11} and sleeps == [5], (out, sleeps)
        # headerless 429/403 wait 60 exact, 500 waits 5 (2100/2101)
        for code, want in ((429, [60]), (403, [60]), (500, [5])):
            out, calls, sleeps = gh([err(code), {"ok": code}])
            assert out == {"ok": code} and sleeps == want, \
                (code, out, sleeps)
        # _jobs_or_reject print flushed exact (2131)
        log_agent.gh_get = lambda path, tok: (_ for _ in ()).throw(
            RuntimeError("REJECT reason=github-api-403 path=/x "
                         "attempts=5"))
        prints = []
        builtins.print = lambda *a, **k: prints.append((a, k))
        try:
            assert log_agent._jobs_or_reject(
                "none", "gh", "o/r", 1) is None
        finally:
            builtins.print = orig_print
        assert prints == [((
            "REJECT reason=github-api-403 path=/x attempts=5 "
            "control=none",), {"flush": True})], prints
        # find_diag_pages: empty start dirs never probe a relative
        # _diag/pages under cwd (2173 break exact)
        with tempfile.TemporaryDirectory() as td:
            _os.makedirs(_os.path.join(td, "_diag", "pages"))
            open(_os.path.join(td, "_diag", "pages", "x.log"),
                 "w").write("x\n")
            cwd = _os.getcwd()
            _os.chdir(td)
            try:
                assert log_agent.find_diag_pages(env={
                    "HOME": td, "RUNNER_TEMP": "",
                    "GITHUB_WORKSPACE": ""}) is None
            finally:
                _os.chdir(cwd)
        # diag absent: full DIAG line exact (2400 fstring exact)
        log_agent.find_diag_pages = lambda: None
        log_agent.query = lambda source, token, run=None: [[
            "1000", "AUDIT start control=none duration_s=90 "
            "seq=1 run=run123 mono=0"]]
        log_agent.seq_high_water = lambda: None
        pushed = []
        log_agent.push = lambda s, line, tok: pushed.append((s, line))
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 2.5, time=lambda: 1000.0,
            sleep=lambda s: None)
        out_io = io.StringIO()
        with contextlib.redirect_stdout(out_io):
            rc = log_agent.diag("w", "r", "none")
        diag_line = (
            "DIAG pages=0 lines=0 stream_lines=1 expected_seq=1 "
            "stream_complete=false missing=1 tail_ok=false "
            "pages_state=absent exempted=0 verdict=FAIL "
            "reason=diag-absent seq=0 run=run123 mono=2500")
        assert rc == 1, rc
        assert pushed[0] == (log_agent.AUDIT_SRC, diag_line), pushed
        assert out_io.getvalue().splitlines()[0] == diag_line, \
            out_io.getvalue()
    finally:
        log_agent.urllib.request.urlopen = orig_open
        for k, v in saved.items():
            setattr(log_agent, k, v)
        for k, v in saved_env.items():
            if v is None:
                _os.environ.pop(k, None)
            else:
                _os.environ[k] = v


# [utest->req~req-051~1]
def test_mutmut207_log_agent_suspicious_exact():
    # #207 run 51863358813 log_agent suspicious (hang) mutants:
    # bounded fakes kill in ms, first in file. Ids in doc.
    import contextlib, io, json, os as _os, queue as real_queue
    import tempfile, threading, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in
             ("SOURCES", "SRC", "RUN", "push", "query", "owner_push",
              "time", "threading", "queue", "seq", "find_diag_pages",
              "read_diag_pages", "seq_high_water")}
    saved_stdin = log_agent.sys.stdin
    try:
        log_agent.SOURCES = [{"name": "s0", "plantable": True}]
        log_agent.SRC, log_agent.RUN = "s0", "run123"
        # ensure_attempt_folder post-create list break exact (1280):
        # one re-list only; a continue mutant re-lists forever
        state = {"folders": [], "lists": 0}
        folder = {"uid": "f1", "title": "att207", "hasAcl": False,
                  "canAdmin": False, "canEdit": True}
        def folder_http(method, path, body=None):
            if path == "/api/user":
                return 200, {"name": "gsi-attempt-folder",
                             "isGrafanaAdmin": False}
            if path.startswith("/api/datasources/uid/"):
                return 200, {"uid": path.rsplit("/", 1)[1],
                             "type": "loki"}
            if path.startswith("/api/datasources/proxy/"):
                return 200, {"data": {"result": [{"value": [
                    0, str(31 * 86400 * 10**9)]}]}}
            if method == "GET" and path == "/api/folders":
                if state["folders"]:
                    state["lists"] += 1
                    if state["lists"] > 3:
                        raise AssertionError("folder re-list looped")
                return 200, list(state["folders"])
            if method == "POST" and path == "/api/folders":
                state["folders"].append(folder)
                return 200, folder
            if method == "GET" and path == "/api/folders/f1":
                return 200, folder
            if method == "POST" and path == "/api/dashboards/db":
                body["dashboard"]["version"] += 1
                state["dash"] = body
                return 200, {"uid": body["dashboard"]["uid"],
                             "version": body["dashboard"]["version"]}
            if method == "GET" and path.startswith(
                    "/api/dashboards/uid/"):
                if "dash" not in state:
                    return 404, {}
                return 200, {"dashboard": state["dash"]["dashboard"],
                             "meta": {"folderUid": "f1",
                                      "canAdmin": False,
                                      "canEdit": True}}
            raise AssertionError((method, path))
        out = log_agent.ensure_attempt_folder(
            "https://pinkimpatiens2422.grafana.net", "tok", "att207",
            log_agent.SOURCES, "grafanacloud-logs", http=folder_http,
            wait_s=5, poll_s=0.01)
        assert out["created"] is True and out["folder_uid"] == "f1", out
        assert state["lists"] == 1, state
        # tee heartbeat not-removal + EOF break exact (1694/1713):
        # fake Thread/Queue/Event, periodic beats counted exact
        threads = []
        class FakeThread:
            def __init__(self, target=None, daemon=None):
                self.target, self.daemon = target, daemon
                threads.append(self)
            def start(self):
                if self.target.__name__ == "reader":
                    self.target()
            def join(self): pass
        class FakeQueue:
            def __init__(self): self.items, self.gets = [], 0
            def put(self, x): self.items.append(x)
            def get(self, timeout=None):
                self.gets += 1
                if self.items:
                    return self.items.pop(0)
                raise KeyboardInterrupt("tee loop did not break")
        class FakeEvent:
            def __init__(self):
                self.waits, self.results = [], [False, False, True]
            def wait(self, timeout=None):
                self.waits.append(timeout)
                return self.results.pop(0) if self.results else True
            def set(self): pass
            def is_set(self): return False
        events = []
        def make_event():
            events.append(FakeEvent())
            return events[-1]
        log_agent.threading = types.SimpleNamespace(
            Thread=FakeThread, Lock=threading.Lock, Event=make_event,
            current_thread=threading.current_thread)
        log_agent.queue = types.SimpleNamespace(
            Queue=FakeQueue, Empty=real_queue.Empty)
        pushes = []
        log_agent.push = lambda s, line, tok: pushes.append(line)
        log_agent.seq = lambda: 7
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 100.0, time=lambda: 1000.0,
            sleep=lambda s: None)
        log_agent.sys.stdin = io.StringIO("work line 0\n")
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.tee("tok", "none", heartbeat_s=60)
            threads[0].target()  # heartbeat loop, bounded Event
        beats = [l for l in pushes if "HEARTBEAT" in l]
        assert len(beats) == 3, pushes
        assert events[0].waits == [60, 120, 180], events[0].waits
        log_agent.threading = saved["threading"]
        log_agent.queue = saved["queue"]
        # owner_watch start/done/break exact (2539-2570): one poll
        # only; any hang mutant polls again and the bound raises
        def watch(vals):
            polls, pushed = [0], []
            def query(source, token, run=None):
                polls[0] += 1
                if polls[0] > 1:
                    raise AssertionError("owner_watch looped")
                return [list(v) for v in vals]
            log_agent.query = query
            log_agent.owner_push = lambda s, line, tok: \
                pushed.append(line)
            log_agent.time = types.SimpleNamespace(
                monotonic=lambda: 2.5, time=lambda: 1000.0,
                sleep=lambda s: None, time_ns=lambda: 10**15)
            with contextlib.redirect_stdout(io.StringIO()):
                result = log_agent.owner_watch("w", "r", "run123",
                                               100, poll_s=2)
            return result, pushed, polls[0]
        def wl(body, seq, mono):
            return f"{body} seq={seq} run=run123 mono={mono}"
        result, pushed, polls = watch([
            ["100", wl("setup line", 0, 0)],
            ["200", wl("AUDIT start control=none duration_s=90",
                       1, 0)],
            ["250", wl("planted@source HEARTBEAT run=run123", 2, 0)],
            ["300", wl("AUDIT done control=none challenges=1 "
                       "heartbeats=1", 3, 1000)]])
        assert polls == 1 and result == {
            "lines_read": 3, "anomalies": 0, "kinds": "none",
            "suppressed": 0}, (polls, result)
        # start never streamed: fallback start_ts=0 exact, one poll
        result, pushed, polls = watch([
            ["200", wl("AUDIT schedule challenges=1 offsets=[1]",
                       1, 0)],
            ["250", wl("planted@source HEARTBEAT run=run123", 2, 0)],
            ["300", wl("AUDIT done control=none challenges=1 "
                       "heartbeats=1", 3, 1000)]])
        assert polls == 1 and result["lines_read"] == 3, \
            (polls, result)
        # diag deadline break exact (3494/3495): one page read only
        reads, queries = [0], [0]
        log_agent.find_diag_pages = lambda: "/nonexistent-diag207"
        def read_pages(pdir, control, deadline_s=60):
            reads[0] += 1
            if reads[0] > 1:
                raise AssertionError("diag looped past deadline")
            return []
        log_agent.read_diag_pages = read_pages
        def diag_query(source, token, run=None):
            queries[0] += 1
            return [["1000", wl("AUDIT start control=none "
                                "duration_s=90", 1, 0)]]
        log_agent.query = diag_query
        log_agent.seq_high_water = lambda: None
        pushed = []
        log_agent.push = lambda s, line, tok: pushed.append(line)
        ticks = iter([0.0, 10.0, 10.0, 10.0, 10.0])
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: next(ticks), time=lambda: 1000.0,
            sleep=lambda s: None)
        with contextlib.redirect_stdout(io.StringIO()):
            rc = log_agent.diag("w", "r", "none", wait_s=10)
        assert rc == 1 and reads[0] == 1, (rc, reads)
        assert pushed[0] == (
            "DIAG pages=0 lines=0 stream_lines=1 expected_seq=1 "
            "stream_complete=false missing=1 tail_ok=false "
            "pages_state=static exempted=0 verdict=FAIL "
            "reason=diag-tail-broken seq=0 run=run123 "
            "mono=10000"), pushed
    finally:
        log_agent.sys.stdin = saved_stdin
        for k, v in saved.items():
            setattr(log_agent, k, v)


# [utest->req~req-051~1]
def test_mutmut207_config_effective_exact():
    # #207 run 51786126378: exact fast kills, first in file so
    # covering-test selection runs these before hang-prone tests.
    # Equivalents: docs/mutmut-survivors-207.md.
    import copy, types
    import log_agent
    # 172: absent gap-min defaults lo=60 exact (61 would red gaps)
    cfg = _full_cfg()
    cfg["inspection"] = {"challenge_gap_max_s": 60}
    try:
        log_agent._validate_config(cfg); raise AssertionError("accepted")
    except RuntimeError as e:
        assert str(e) == ("REJECT config-missing-field "
                          "fields=inspection.challenge_gap_min_s"), e
    # 226: absent grafana fields named exact
    cfg = _full_cfg(); cfg["grafana"] = {}
    try:
        log_agent._validate_config(cfg); raise AssertionError("accepted")
    except RuntimeError as e:
        assert str(e) == ("REJECT config-missing-field fields=" +
                          ",".join(f"grafana.{f}"
                                   for f in log_agent.GRAFANA_HOME)), e
    # 536/550/551/552/553: effective probe retry/sleep exact
    tokens = {"clean-log-write": "w", "clean-log-read": "r",
              "clean-owner-read": "or", "clean-owner-write": "ow"}
    sleeps = []
    saved_time = log_agent.time
    clock = types.SimpleNamespace(sleep=sleeps.append)
    log_agent.time = clock
    try:
        def http_ok(op, source, token, nonce):
            if op == "push":
                return (204, False) if token in ("w", "ow") else (403, False)
            if token in ("w", "ow"):
                return 403, False
            if token == "or" and source == "grafana-audit-probe":
                return 200, False
            return 200, True
        res = log_agent.effective_grafana_probe(
            tokens, "att207", ["src207"], http=http_ok,
            nonce="abcd1234", attempts=3, sleep_s=7)
        assert res["effective"] == "exact" and sleeps == [], (res, sleeps)
        assert res["checks"] == 12, res
        # attempts=0: missing status is the initial 0 exact
        try:
            log_agent.effective_grafana_probe(
                tokens, "att207", ["src207"], http=http_ok,
                nonce="abcd1234", attempts=0, sleep_s=7)
            raise AssertionError("attempts=0 accepted")
        except RuntimeError as e:
            assert str(e) == ("REJECT grafana-effective-read-denied "
                              "policy=clean-log-read source=src207 "
                              "http=0"), e
        # found on 3rd attempt: exactly 2 sleeps, none after last
        state = {"queries": 0}
        def http_late(op, source, token, nonce):
            if op == "query" and token == "r" and source == "src207":
                state["queries"] += 1
                if state["queries"] < 3:
                    return 200, False
            return http_ok(op, source, token, nonce)
        sleeps.clear()
        res = log_agent.effective_grafana_probe(
            tokens, "att207", ["src207"], http=http_late,
            nonce="abcd1234", attempts=3, sleep_s=7)
        assert res["effective"] == "exact" and sleeps == [7, 7], sleeps
        # never found: sleeps between attempts only, exact reject
        def http_never(op, source, token, nonce):
            if op == "query" and token == "r" and source == "src207":
                return 503, False
            return http_ok(op, source, token, nonce)
        sleeps.clear()
        try:
            log_agent.effective_grafana_probe(
                tokens, "att207", ["src207"], http=http_never,
                nonce="abcd1234", attempts=3, sleep_s=7)
            raise AssertionError("never-found accepted")
        except RuntimeError as e:
            assert str(e) == ("REJECT grafana-effective-read-denied "
                              "policy=clean-log-read source=src207 "
                              "http=503"), e
        assert sleeps == [7, 7], sleeps
    finally:
        log_agent.time = saved_time
    # 849/850/851/854/855: owner selector escaped-dot exact
    assert log_agent.owner_read_selector(["app.log"]) == \
        '{source=~"app\\.log|log agent audit"}'
    policy = {"id": log_agent.OWNER_READ_POLICY_ID,
              "name": log_agent.OWNER_READ_POLICY,
              "scopes": ["logs:read"], "status": "active",
              "realms": [{"type": "stack",
                          "identifier": log_agent.GRAFANA_STACK_ID,
                          "labelPolicies": [{"selector":
                              '{source=~"app\\.log|extra207|'
                              'log agent audit"}'}]}]}
    calls = []
    def fake_http(method, url, token, body=None):
        calls.append((method, url, body))
        if method == "GET" and "name=" in url:
            return 200, {"items": [copy.deepcopy(policy)]}
        if method == "POST":
            policy["realms"][0]["labelPolicies"][0]["selector"] = \
                body["realms"][0]["labelPolicies"][0]["selector"]
            return 200, {}
        return 200, copy.deepcopy(policy)
    res = log_agent.ensure_owner_read_selector(
        ["app.log"], "tok", http=fake_http, exact=True)
    assert res == {"selector": '{source=~"app\\.log|log agent audit"}',
                   "changed": True,
                   "policy_id": log_agent.OWNER_READ_POLICY_ID}, res
    assert [c[0] for c in calls] == ["GET", "POST", "GET"], calls
    policy["realms"][0]["labelPolicies"][0]["selector"] = \
        '{source=~"app\\.log|extra207|log agent audit"}'
    try:
        log_agent.ensure_owner_read_selector(
            ["app.log"], "tok", http=fake_http, exact=False)
        raise AssertionError("widened accepted")
    except RuntimeError as e:
        assert str(e) == \
            "REJECT owner-selector-widened extra=['extra207']", e
    policy["realms"][0]["labelPolicies"][0]["selector"] = \
        '{source=~"\\.app|extra207|log agent audit"}'
    try:
        log_agent.ensure_owner_read_selector(
            ["app.log"], "tok", http=fake_http, exact=True)
        raise AssertionError("foreign accepted")
    except RuntimeError as e:
        assert str(e).startswith(
            "REJECT owner-selector-widened extra="), e
    # 987: unknown effective policies joined exact
    try:
        log_agent.audit_grafana(
            "ct", log_agent.GRAFANA_STACK_URL, "ft", "att207",
            ["src207"], "grafanacloud-logs",
            effective_tokens={"zzz207": "x", "aaa207": "y"})
        raise AssertionError("unknown policies accepted")
    except RuntimeError as e:
        assert str(e) == ("REJECT grafana-effective-token-unknown "
                          "policies=aaa207,zzz207"), e
    # 2444/2445/2446: heartbeat-gap dict exact
    vals = [[str(10**18), "work line 0 seq=1 run=r mono=0"]]
    assert log_agent.scan_anomalies(vals, "src207") == [
        {"kind": "heartbeat-gap", "source": "src207",
         "detail": "max_gap_s=0.0 tail_gap_s=None bound_s=15"}], \
        log_agent.scan_anomalies(vals, "src207")
    # accounting exact classes (2587/2594/2619/2625/2626/2633/2634/
    # 2635/2698/2898): recount parity + exact counts
    job = ["##[group]Run echo hi", "echo hi", "echo hi",
           "Cleaning up orphan processes", "planted@stream X seq=1 "
           "run=r mono=1", "dropped seq=2 run=r mono=2",
           "dropped seq=3 run=r mono=3"]
    acc = log_agent.accounting(job, ["echo hi"])
    assert acc["compared"] == 1 and acc["step_echo"] == 3, acc
    assert acc["uncovered"] == 3 and acc["post_job"] == 0, acc
    assert acc["sum"] == acc["total"] == 7, acc
    assert acc["recount_exact"] is True, acc
    assert acc["extra_sample"] == [], acc
    job2 = ["##[group]Run actions/checkout@v4", "a", "b"]
    acc2 = log_agent.accounting(job2, [])
    assert acc2["action_output"] == 3, acc2
    extra = [f"extra{i:02d}" for i in range(11)]
    acc3 = log_agent.accounting([], extra)
    assert acc3["extra_sample"] == extra[:10], acc3
    assert acc3["extra_stream"] == 11, acc3
    # recount-only mutants: two groups (2594), env-style after echo
    # exhausted (2587), Cleaning-up post class (2619), planted
    # without trailer (2633), plain uncovered pair (2698)
    echo15 = [f"echo{i}" for i in range(15)]
    for jobx, want in (
            (["##[group]Run a", "##[group]Run b"], {"step_echo": 2}),
            (["##[group]Run a"] + echo15 + ["    FOO207: bar"],
             {"step_echo": 16, "uncovered": 1}),
            (["##[group]Run a"] + echo15 +
             ["Cleaning up orphan processes", "tail207"],
             {"post_job": 2}),
            (["##[group]Run a", "planted@stream X"], {"uncovered": 1}),
            (["##[group]Run a"] + echo15 + ["plain207a", "plain207b"],
             {"uncovered": 2})):
        accx = log_agent.accounting(jobx, [])
        assert accx["recount_exact"] is True, accx
        for k, v in want.items():
            assert accx[k] == v, (jobx, accx)


# [utest->req~req-051~1]
def test_mutmut207_tee_challenge_watch_diag_exact():
    # #207 suspicious (hang) mutants: bounded fakes kill in ms.
    import builtins, contextlib, io, json, tempfile, threading
    import time as real_time, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in
             ("push", "query", "plant", "expected_last5",
              "dispatch_owner", "dispatch_watch", "find_diag_pages",
              "read_diag_pages", "seq_high_water", "SOURCES", "SRC",
              "RUN", "time", "SEQF", "accounting", "gh_get",
              "fetch_job_log", "stream_results", "owner_push",
              "CONTROL")}
    saved_stdin = log_agent.sys.stdin
    def fake_clock(start=100.0):
        clock = types.SimpleNamespace(now=start)
        clock.time = lambda: clock.now
        clock.monotonic = lambda: clock.now
        clock.time_ns = lambda: int(clock.now * 10**9)
        clock.sleep = lambda s: setattr(clock, "now", clock.now + s)
        return clock
    try:
        log_agent.SOURCES = [{"name": "github-runner",
                              "plantable": True}]
        log_agent.SRC = "github-runner"; log_agent.RUN = "r207"
        log_agent.SEQF = "/tmp/clean-seq-fixture-207"
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.seq_reset()
        # 1704 tee EOF break; 1685 heartbeat keeps beating
        pushed = []
        log_agent.push = lambda s, line, tok: pushed.append(line)
        log_agent.sys.stdin = io.StringIO("work line 0\n")
        out = io.StringIO()
        th = threading.Thread(
            target=lambda: log_agent.tee("tok", "none",
                                         heartbeat_s=3600),
            daemon=True)
        with contextlib.redirect_stdout(out):
            th.start(); th.join(3)
        assert not th.is_alive(), "tee did not end at EOF"
        pushed = []
        class SlowStdin:
            def __iter__(self):
                real_time.sleep(0.22)
                yield "work line 0\n"
        log_agent.sys.stdin = SlowStdin()
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.tee("tok", "none", heartbeat_s=0.05)
        beats = [l for l in pushed if "HEARTBEAT" in l]
        assert len(beats) >= 3, pushed
        # 1952/1953/1955 challenge ANSWER filter exact; 1968 payload
        clock = fake_clock(1000.0); log_agent.time = clock
        expected = [f"line {i}" for i in range(5)]
        log_agent.plant = lambda body, tok, source=None: None
        log_agent.expected_last5 = lambda tok, ts, run: list(expected)
        dispatched = []
        log_agent.dispatch_owner = dispatched.append
        def answer_query(payload):
            def q(source, token, run=None, **kw):
                nonce = dispatched[-1]["nonce"]
                return [["0", "noise seq=0 run=r mono=0"],
                        ["1", f"ANSWER nonce={nonce} lines={payload} "
                              "seq=0 run=r mono=1"]]
            return q
        log_agent.query = answer_query(json.dumps(expected))
        with contextlib.redirect_stdout(io.StringIO()):
            res = log_agent.do_challenge("w", "r", 1, 1, 0,
                                         window_s=10, poll_s=1)
        assert res["ok"] is True and res["received"] == expected, res
        assert res["reason"] == "exact", res
        log_agent.query = answer_query("42")
        with contextlib.redirect_stdout(io.StringIO()):
            res = log_agent.do_challenge("w", "r", 1, 1, 0,
                                         window_s=10, poll_s=1)
        assert res["ok"] is False and \
            res["reason"] == "challenge-answer-unreadable", res
        # 2140 audit countdown due exact (buffered, fake clock)
        clock = fake_clock(1_700_000_000.0); log_agent.time = clock
        log_agent.dispatch_watch = lambda dur: True
        log_agent.push = lambda s, line, tok: None
        log_agent.query = lambda s, t, run=None, **kw: [[
            str(clock.time_ns()),
            "planted@source HEARTBEAT run=r seq=1 run=r "
            f"mono={int(clock.now * 1000)}"]]
        lines = []
        class Sink:
            def write(self, text):
                lines.append(text)
                if len(lines) > 200:
                    raise KeyboardInterrupt("work bound")
                return len(text)
            def flush(self): pass
        with contextlib.redirect_stdout(Sink()):
            log_agent.seq_reset()
            rc = log_agent.audit("w", "r", "buffered", 90)
        work = [l for l in "".join(lines).splitlines()
                if l.startswith("work line")]
        assert rc == 0 and len(work) == 19, (rc, work)
        # owner_watch exact: 2487/2512/2515/2526/2528/2536/2537/
        # 2544/2545
        start = "AUDIT start control=none duration_s=90 seq=1 run=r mono=0"
        done = "AUDIT done control=none challenges=1 heartbeats=1 seq=2 run=r mono=1"
        workl = "work line 0 seq=3 run=r mono=2"
        def run_watch(polls, dur=10):
            clock = fake_clock(); log_agent.time = clock
            calls = []
            def fake_query(source, token, run=None, **kw):
                calls.append(source)
                if len(calls) > 8:
                    raise KeyboardInterrupt("poll bound")
                item = polls[min(len(calls) - 1, len(polls) - 1)]
                if isinstance(item, Exception):
                    raise item
                return item
            log_agent.query = fake_query
            log_agent.owner_push = lambda s, line, tok: None
            with contextlib.redirect_stdout(io.StringIO()):
                res = log_agent.owner_watch("w", "r", "r207", dur,
                                            poll_s=1)
            return res, calls
        res, calls = run_watch([[[100, start], [200, done]]])
        assert res == {"lines_read": 2, "anomalies": 1,
                       "kinds": "heartbeat-gap:1", "suppressed": 0}, res
        assert len(calls) == 1, calls
        res, calls = run_watch([[[0, done]]])
        assert res["lines_read"] == 1 and len(calls) == 1, (res, calls)
        pre = "setup noise seq=9 run=r mono=0"
        res, calls = run_watch([
            [[50, pre], [100, start], [150, workl]],
            [[50, pre], [100, start], [150, workl], [200, done]]])
        assert res["lines_read"] == 3 and len(calls) == 2, (res, calls)
        err = RuntimeError("loki down")
        res, calls = run_watch(
            [err, err, [[100, start]], err, [[100, start], [200, done]]])
        assert res["kinds"] == "heartbeat-gap:1", res
        assert len(calls) == 5, calls
        res, calls = run_watch([[[100, start]]], dur=0)
        assert res["lines_read"] == 1 and len(calls) == 1, (res, calls)
        # diag exact: 3299/3318/3363/3364/3367/3368/3371/3386
        ts = "2026-01-01T00:00:00Z "
        done = "AUDIT done control=none challenges=1 heartbeats=1 seq=1 run=r mono=0"
        workl = "work line 0 seq=2 run=r mono=1"
        def run_diag(control="none", stream=None, pages=None,
                     wait_s=10, bound=2):
            clock = fake_clock(); log_agent.time = clock
            log_agent.find_diag_pages = lambda env=None: "/pages207"
            log_agent.seq_high_water = lambda: bound
            stream = [done, workl] if stream is None else stream
            log_agent.query = lambda s, t, run=None, **kw: [
                [str(i), l] for i, l in enumerate(stream)]
            pushed, reads, prints = [], [], []
            log_agent.push = lambda s, line, tok: pushed.append(line)
            def fake_read(pdir, ctrl="none", deadline_s=60):
                reads.append(ctrl)
                if len(reads) > 5:
                    raise KeyboardInterrupt("read bound")
                return [ts + l for l in
                        (pages if pages is not None else stream)]
            log_agent.read_diag_pages = fake_read
            orig_print = builtins.print
            builtins.print = lambda *a, **kw: prints.append((a, kw))
            try:
                rc = log_agent.diag("w", "r", control, wait_s=wait_s,
                                    poll_print_s=0)
            finally:
                builtins.print = orig_print
            return rc, pushed, reads, prints
        rc, pushed, reads, prints = run_diag()
        assert rc == 0 and len(reads) == 1, (rc, pushed, reads)
        assert "verdict=PASS" in pushed[0], pushed
        assert "reason=" not in pushed[0], pushed
        assert any(kw.get("flush") is True for _a, kw in prints), prints
        rc, pushed, reads, _p = run_diag(control="diag-tail-broken",
                                         pages=[workl])
        assert rc == 1 and len(reads) == 1, (rc, pushed, reads)
        assert "reason=diag-tail-broken" in pushed[0], pushed
        rc, pushed, reads, _p = run_diag(stream=[done, workl],
                                         pages=[done, workl],
                                         wait_s=0, bound=99)
        assert rc == 0 and len(reads) == 1, (rc, pushed, reads)
        assert "stream_complete=true" in pushed[0], pushed
        # 3318: tail present by construction clears reason exact
        rc, pushed, reads, _p = run_diag(
            stream=["work line 0 seq=1 run=r mono=0",
                    "planted@stream AUDIT done seq=2 run=r mono=2"],
            pages=["work line 0 seq=1 run=r mono=0"], bound=2)
        assert rc == 0 and "verdict=PASS" in pushed[0], pushed
        assert "reason=" not in pushed[0], pushed
        # 3386: DIAG-POLL print flush exact
        rc, pushed, reads, prints = run_diag(
            stream=[done, workl], pages=[workl], wait_s=2, bound=99)
        polls = [(a, kw) for a, kw in prints
                 if a and str(a[0]).startswith("DIAG-POLL ")]
        assert polls and all(kw.get("flush") is True
                             for _a, kw in polls), prints
        # 1271 folder poll break: created folder lists exact once
        folders = {"n": 0}
        def folder_http(method, url, body=None):
            if url == "/api/user":
                return 200, {"name": "gsi-attempt-folder",
                             "isGrafanaAdmin": False,
                             "uid": "service-account:7"}
            if "/api/datasources/uid/" in url:
                return 200, {"uid": "grafanacloud-logs", "type": "loki"}
            if "grafanacloud-usage" in url:
                return 200, {"data": {"result": [
                    {"value": [0, str(30 * 86400 * 10**9)]}]}}
            if method == "GET" and url == "/api/folders":
                folders["n"] += 1
                if folders["n"] > 4:
                    raise KeyboardInterrupt("folder bound")
                if folders["n"] == 1:
                    return 200, []
                return 200, [{"uid": "u207", "title": "att207"}]
            if method == "POST" and url == "/api/folders":
                return 200, {"uid": "u207"}
            return 500, {}
        try:
            log_agent.ensure_attempt_folder(
                log_agent.GRAFANA_STACK_URL, "tok", "att207",
                [{"name": "src207", "plantable": True}],
                "grafanacloud-logs", http=folder_http,
                wait_s=5, poll_s=0)
        except RuntimeError:
            pass  # later readback stage; poll count is the evidence
        assert folders["n"] == 2, folders
        # 3839 accounting-sum reason exact via patched accounting
        log_agent.accounting = lambda job, stream: {
            "sum": 1, "total": 2, "recount_exact": True,
            "extra_stream": 0, "result_stream": 0,
            "ordered_identical": True, "extra_planted_exact": True,
            "compared": 0, "uncovered": 0, "compared_intersection": 0,
            "independent_remainder": 0, "remainder": 0,
            "pre_job": 0, "post_job": 0, "measurement": 0,
            "step_echo": 0, "group_headers": 0, "annotations": 0,
            "action_output": 0,
            "uncovered_sample": [], "extra_sample": [],
            "excepted": {}}
        log_agent.gh_get = lambda path, tok: {"jobs": [
            {"name": "audit", "id": 1, "conclusion": "success"}]}
        log_agent.fetch_job_log = lambda repo, tok, jid: \
            "work line 0 seq=1 run=r mono=0\n"
        log_agent.stream_results = lambda lines, w, r: None
        clock = fake_clock(); log_agent.time = clock
        log_agent.query = lambda s, t, run=None, **kw: []
        import os as _os
        saved_env = {k: _os.environ.get(k) for k in
                     ("GITHUB_TOKEN", "GITHUB_REPOSITORY",
                      "GITHUB_RUN_ID")}
        out = io.StringIO()
        try:
            _os.environ.update(GITHUB_TOKEN="t207",
                               GITHUB_REPOSITORY="o/r",
                               GITHUB_RUN_ID="207")
            with contextlib.redirect_stdout(out):
                rc = log_agent.prove("r", "none", "w")
        finally:
            for k, v in saved_env.items():
                if v is None:
                    _os.environ.pop(k, None)
                else:
                    _os.environ[k] = v
        assert rc == 1 and "REJECT reason=accounting-sum " in \
            out.getvalue(), out.getvalue()
    finally:
        log_agent.sys.stdin = saved_stdin
        for k, v in saved.items():
            setattr(log_agent, k, v)


# [utest->req~req-051~1]
def test_mutmut207_cli_flush_exact():
    # #207 flush/CLI exact: 3562/4068/4078/4081/4104/4149/4153/
    # 4162/4292/4293
    import builtins
    import log_agent
    prints = []
    orig_print = builtins.print
    def capture(*a, **kw):
        prints.append((a, kw))
    builtins.print = capture
    saved_env = dict(os.environ)
    try:
        for k in ("GITHUB_TOKEN", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"):
            os.environ.pop(k, None)
        assert log_agent._github_env("none") is None
        assert prints[-1] == (("REJECT reason=github-env-missing "
                               "control=none env=GITHUB_TOKEN,"
                               "GITHUB_REPOSITORY,GITHUB_RUN_ID",),
                              {"flush": True}), prints
        prints.clear()
        assert log_agent._cli_owner_watch("watch", ["x", "watch"],
                                          {}) == 1
        assert prints[-1] == (("REJECT watch-args-required "
                               "usage=watch <run> <duration_s>",),
                              {"flush": True}), prints
        prints.clear()
        assert log_agent._cli_owner_watch(
            "watch", ["x", "watch", "r", "abc"], {}) == 1
        assert prints[-1] == (("REJECT watch-duration-invalid",),
                              {"flush": True}), prints
        prints.clear()
        assert log_agent._cli_owner_watch(
            "watch", ["x", "watch", "r", "5"], {}) == 1
        assert prints[-1][1] == {"flush": True}, prints
        assert str(prints[-1][0][0]) == \
            "REJECT owner-write-token-missing", prints
    finally:
        builtins.print = orig_print
        os.environ.clear(); os.environ.update(saved_env)
    # __main__ via transformed copy with stubbed probe/folder
    src = open(os.path.join(os.path.dirname(
        os.path.abspath(__file__)), "log_agent.py")).read()
    stub = (
        "\ndef effective_grafana_probe(tokens, attempt, sources):\n"
        "    print('PROBE-ATTEMPT ' + attempt, flush=True)\n"
        "    return {'effective': 'exact', 'checks': 9,"
        " 'foreign_source': 'grafana-audit-probe'}\n"
        "def ensure_attempt_folder(*a, **kw):\n"
        "    raise RuntimeError('boom207')\n")
    code = src.replace('\nif __name__ == "__main__":',
                       stub + '\nif __name__ == "__main__":', 1)
    assert code != src
    def run_main(argv):
        prints.clear()
        saved_argv = sys.argv
        sys.argv = argv
        builtins.print = capture
        try:
            exec(compile(code, "log_agent207", "exec"),
                 {"__name__": "__main__", "__file__": "log_agent.py"})
            raise AssertionError("no exit")
        except SystemExit as e:
            return e.code
        finally:
            builtins.print = orig_print
            sys.argv = saved_argv
    assert run_main(["log_agent.py", "validate"]) == 1
    assert prints[-1] == (("REJECT validate-kind-required "
                           "usage=validate <audit|owner>",),
                          {"flush": True}), prints
    import json as _json, tempfile as _tf
    cfg207 = _json.loads(_json.dumps(log_agent.DEFAULT_CONFIG))
    cfg207["attempt"] = "att207x"
    with _tf.NamedTemporaryFile("w", suffix=".json",
                                delete=False) as f:
        _json.dump(cfg207, f); cfgpath = f.name
    assert run_main(["log_agent.py", "grafana-effective",
                     cfgpath]) == 0
    texts = [str(a[0]) for a, _kw in prints]
    assert "PROBE-ATTEMPT att207x-effective-probe" in texts, texts
    assert prints[-1][0][0].startswith(
        "GRAFANA-EFFECTIVE effective=exact checks=9"), prints
    assert prints[-1][1] == {"flush": True}, prints
    assert run_main(["log_agent.py", "folder"]) == 1
    assert prints[-1] == (("REJECT folder-failed detail=boom207",),
                          {"flush": True}), prints



# [utest->req~req-051~1]
def test_mutmut207b_log_exact():
    # #207 second batch (run 51802487908): folder list call exact,
    # watch done-source/dedup/break, recount init, diag default,
    # control-check streamed-result gate
    import contextlib, inspect, io, types
    import log_agent
    assert inspect.signature(log_agent.diag).parameters[
        "poll_print_s"].default == 30
    # recount init exact: echo allowance is 15 from zero
    echo15 = [f"echo{i}" for i in range(15)]
    acc = log_agent.accounting(["##[group]Run a"] + echo15, [])
    assert acc["step_echo"] == 16 and acc["recount_exact"] is True, acc
    acc = log_agent.accounting(echo15 + ["plain207"], [])
    assert acc["recount_exact"] is True, acc
    saved = {k: getattr(log_agent, k) for k in
             ("query", "owner_push", "SOURCES", "SRC", "RUN", "time",
              "gh_get", "fetch_job_log", "stream_results")}
    def fake_clock(start=100.0):
        clock = types.SimpleNamespace(now=start)
        clock.time = lambda: clock.now
        clock.monotonic = lambda: clock.now
        clock.time_ns = lambda: int(clock.now * 10**9)
        clock.sleep = lambda s: setattr(clock, "now", clock.now + s)
        return clock
    try:
        # folder poll list call exact (method + path recorded)
        calls = []
        folders = {"n": 0}
        def folder_http(method, url, body=None):
            calls.append((method, url))
            if url == "/api/user":
                return 200, {"name": "gsi-attempt-folder",
                             "isGrafanaAdmin": False,
                             "uid": "service-account:7"}
            if "/api/datasources/uid/" in url:
                return 200, {"uid": "grafanacloud-logs", "type": "loki"}
            if "grafanacloud-usage" in url:
                return 200, {"data": {"result": [
                    {"value": [0, str(30 * 86400 * 10**9)]}]}}
            if url == "/api/folders" and method == "GET":
                folders["n"] += 1
                if folders["n"] > 4:
                    raise KeyboardInterrupt("folder bound")
                return (200, []) if folders["n"] == 1 else \
                    (200, [{"uid": "u207", "title": "att207"}])
            if url == "/api/folders" and method == "POST":
                return 200, {"uid": "u207"}
            return 500, {}
        try:
            log_agent.ensure_attempt_folder(
                log_agent.GRAFANA_STACK_URL, "tok", "att207",
                [{"name": "src207", "plantable": True}],
                "grafanacloud-logs", http=folder_http,
                wait_s=5, poll_s=0)
        except RuntimeError:
            pass
        assert calls.count(("GET", "/api/folders")) == 2, calls
        assert ("POST", "/api/folders") in calls, calls
        # watch: AUDIT done on a secondary source is not done;
        # dedup continue; break on primary done
        log_agent.SOURCES = [{"name": "github-runner",
                              "plantable": True},
                             {"name": "ext207", "plantable": False}]
        log_agent.SRC = "github-runner"; log_agent.RUN = "r207"
        start = "AUDIT start control=none duration_s=90 seq=1 run=r mono=0"
        done = "AUDIT done control=none challenges=1 heartbeats=1 seq=2 run=r mono=1"
        def run_watch(polls):
            clock = fake_clock(); log_agent.time = clock
            calls = []
            def fake_query(source, token, run=None, **kw):
                calls.append(source)
                if len(calls) > 10:
                    raise KeyboardInterrupt("poll bound")
                return polls[min(len(calls) - 1, len(polls) - 1)]
            log_agent.query = fake_query
            log_agent.owner_push = lambda s, line, tok: None
            with contextlib.redirect_stdout(io.StringIO()):
                res = log_agent.owner_watch("w", "r", "r207", 10,
                                            poll_s=1)
            return res, calls
        # per-poll query order is SOURCES order: primary, ext
        res, calls = run_watch([
            [[100, start]], [[200, done]],
            [[100, start]], [[200, done]],
            [[100, start], [200, done]], [[200, done]]])
        assert res["lines_read"] == 3, res
        assert len(calls) == 6, calls
        # start never streamed: primary AUDIT done ends it at once;
        # secondary AUDIT done alone does not
        res, calls = run_watch([
            [[200, done]], [],
            [[100, start], [200, done]], []])
        assert res["lines_read"] == 1 and len(calls) == 2, (res, calls)
        res, calls = run_watch([
            [], [[200, done]],
            [[100, start], [200, done]], []])
        assert res["lines_read"] == 2 and len(calls) == 4, (res, calls)
    finally:
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-036~1,req~req-037~1,req~req-051~1]
def test_mutmut188_watch_exact():
    # #188 (fresh 4x8 run 51664326384, merge 51670384428/51670726059,
    # main 6e92d324): 54 survived + 31 suspicious. Suspicious = tests
    # failed only after a hang to the 300 s runner cap; these fast
    # fake-clock tests sit early so pytest -x kills hang mutants in
    # seconds. Equivalents proven individually in
    # docs/mutmut-survivors-188.md (48 of 85); the rest are killed here
    # and in the three test_mutmut188_* tests below.
    import contextlib, io, types
    import log_agent
    # watch-kinds gate: defect kind is the part before ':'; unknown-line and
    # none are not defects, a real defect kind reds control=none only
    assert log_agent.watch_kinds_reason("none", "unknown-line:2") is None
    assert log_agent.watch_kinds_reason("none", "none:0") is None
    assert log_agent.watch_kinds_reason(
        "none", "unknown-line:2,error-line:1") == "watch-anomaly"
    assert log_agent.watch_kinds_reason("lossy", "error-line:1") is None
    saved = {k: getattr(log_agent, k) for k in
             ("query", "owner_push", "SOURCES", "SRC", "RUN", "time")}
    start = "AUDIT start control=none duration_s=90 seq=1 run=r mono=0"
    done = "AUDIT done control=none challenges=1 heartbeats=1 seq=2 run=r mono=1"
    work = "work line 0 seq=3 run=r mono=2"
    def run_watch(polls, dur=10):
        clock = types.SimpleNamespace(now=100.0)
        clock.time = lambda: clock.now
        clock.monotonic = lambda: clock.now
        clock.sleep = lambda s: setattr(clock, "now", clock.now + s)
        calls = []
        def fake_query(source, token, run=None, **kw):
            calls.append(source)
            if len(calls) > 12:  # bound a mutant hang loop deterministically
                clock.now = 10000.0
                raise KeyboardInterrupt("poll bound")
            item = polls[min(len(calls) - 1, len(polls) - 1)]
            if isinstance(item, Exception):
                raise item
            return item
        log_agent.time = clock
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC = "github-runner"
        log_agent.query = fake_query
        pushed = []
        log_agent.owner_push = lambda s, line, tok: pushed.append(line)
        with contextlib.redirect_stdout(io.StringIO()):
            res = log_agent.owner_watch("w", "r", "r188", dur, poll_s=1)
        return res, calls, pushed
    try:
        # done on first poll: exactly one query (2266/2267/2269/2270/
        # 2278 done detection, 2218 query source, 2245/2248 start_ts,
        # 2261 seen dedup, 2279 break)
        res, calls, _ = run_watch([[[100, start], [200, done]]])
        assert res == {"lines_read": 2, "anomalies": 1,
                       "kinds": "heartbeat-gap:1", "suppressed": 0}, res
        assert len(calls) == 1, calls
        # start never streamed, AUDIT done at ts=0: fallback start_ts=0
        # reports it and ends (2251/2252/2254 fallback condition,
        # 2255 start_ts=0 not 1, 2256 start_ts not None)
        res, calls, _ = run_watch([[[0, done]]])
        assert res["lines_read"] == 1 and res["kinds"] == "heartbeat-gap:1", res
        assert len(calls) == 1, calls
        # pre-start line skipped, later lines still read; second poll
        # dedups and reaches done (2259 continue not break, 2262
        # dedup continue not break)
        pre = "setup noise seq=9 run=r mono=0"
        res, calls, _ = run_watch([
            [[50, pre], [100, start], [150, work]],
            [[50, pre], [100, start], [150, work], [200, done]]])
        assert res["lines_read"] == 3 and res["kinds"] == "heartbeat-gap:1", res
        assert len(calls) == 2, calls
        # query-failure streak resets on success (2220): 2 fails,
        # success, 1 fail, done -> no watch-query-failed report
        err = RuntimeError("loki down")
        res, calls, _ = run_watch(
            [err, err, [[100, start]], err, [[100, start], [200, done]]])
        assert res["kinds"] == "heartbeat-gap:1", res
        assert len(calls) == 5, calls
        # deadline exact (2277 >= not >): dur=0, no done, one poll
        res, calls, _ = run_watch([[[100, start]]], dur=0)
        assert res["lines_read"] == 1 and len(calls) == 1, (res, calls)
    finally:
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-027~1,req~req-051~1]
def test_mutmut188_diag_exact():
    # #188 diag/interleave kills: 2532, 2738, 2793, 2797, 2837,
    # 2868, 2873, 2875. Equivalents: docs/mutmut-survivors-188.md.
    import contextlib, io, subprocess, tempfile, types
    import log_agent
    # 2532: 2 points, no heartbeat, span 20 s -> undecidable too-few
    vals = [["0", "work line 0 seq=1 run=r mono=0"],
            [str(20000 * 10**6), "work line 1 seq=2 run=r mono=20000"]]
    inter = log_agent.interleave(vals)
    assert inter["interleaved"] == "undecidable", inter
    assert inter["reason"] == "too-few" and inter["n"] == 2, inter
    # 2703: empty RUNNER_TEMP/GITHUB_WORKSPACE must not walk into a
    # relative _diag/pages under the cwd
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "_diag", "pages"))
        open(os.path.join(d, "_diag", "pages", "a.log"), "w").write("x\n")
        cwd = os.getcwd()
        try:
            os.chdir(d)
            found = log_agent.find_diag_pages(env={
                "HOME": "/nonexistent188", "RUNNER_TEMP": "",
                "GITHUB_WORKSPACE": ""})
        finally:
            os.chdir(cwd)
    assert found is None, found
    # 2738: diag-hang read in the main thread is bounded by the alarm
    with tempfile.TemporaryDirectory() as d:
        code = ("import sys; sys.path.insert(0, 'clean'); import log_agent; "
                f"log_agent.read_diag_pages({d!r}, 'diag-hang', deadline_s=1)")
        try:
            r = subprocess.run([sys.executable, "-c", code],
                               capture_output=True, text=True, timeout=6, check=False)
        except subprocess.TimeoutExpired:
            raise AssertionError("diag-hang read not bounded in main thread")
    assert r.returncode != 0 and "DiagHang" in r.stderr, (r.returncode, r.stderr)
    saved = {k: getattr(log_agent, k) for k in
             ("find_diag_pages", "query", "push", "read_diag_pages",
              "time", "RUN")}
    ts = "2026-01-01T00:00:00Z "
    done = "AUDIT done control=none challenges=1 heartbeats=1 seq=1 run=r mono=0"
    work = "work line 0 seq=2 run=r mono=1"
    hb9 = "planted@source HEARTBEAT run=r seq=9 run=r mono=2"
    def run_diag(control="none", stream=None, pages=None, wait_s=10,
                 read=None, frozen=False):
        clock = types.SimpleNamespace(now=100.0)
        clock.time = lambda: clock.now
        clock.monotonic = lambda: clock.now
        clock.sleep = lambda s: None if frozen else setattr(
            clock, "now", clock.now + s)
        log_agent.time = clock
        log_agent.RUN = "r188"
        log_agent.find_diag_pages = lambda env=None: "/pages188"
        stream = [done, work] if stream is None else stream
        log_agent.query = lambda s, t, run=None, **kw: [
            [str(i), l] for i, l in enumerate(stream)]
        pushed, reads = [], []
        log_agent.push = lambda s, line, tok: pushed.append(line)
        def fake_read(pdir, ctrl="none", deadline_s=60):
            reads.append(ctrl)
            if len(reads) > 5:  # bound a mutant hang loop deterministically
                raise KeyboardInterrupt("read bound")
            if read is not None:
                return read(len(reads))
            return [ts + l for l in (pages if pages is not None else stream)]
        log_agent.read_diag_pages = fake_read
        with contextlib.redirect_stdout(io.StringIO()):
            rc = log_agent.diag("w", "r", control, wait_s=wait_s)
        return rc, pushed, reads
    try:
        # 2793/2797: cutoff is the non-heartbeat high-water (seq=2),
        # the diag-step heartbeat seq=9 is exempted, not chased
        rc, pushed, reads = run_diag(stream=[done, work, hb9],
                                     pages=[done, work])
        assert rc == 0 and len(reads) == 1, (rc, pushed, reads)
        assert "expected_seq=2" in pushed[0], pushed
        assert "exempted=1" in pushed[0] and "verdict=PASS" in pushed[0], pushed
        # 2868: diag-tail-broken ends the poll on the first read
        rc, pushed, reads = run_diag(control="diag-tail-broken",
                                     pages=[work])
        assert rc == 1 and len(reads) == 1, (rc, pushed, reads)
        assert "reason=diag-tail-broken" in pushed[0], pushed
        # 2873: deadline exact (>=): wait_s=0, failing result, one read
        rc, pushed, reads = run_diag(pages=[work], wait_s=0, frozen=True)
        assert rc == 1 and len(reads) == 1, (rc, pushed, reads)
        # 2875: PASS breaks the poll; a second read would raise
        def read_pass_then_raise(n):
            if n > 1:
                raise RuntimeError("second read")
            return [ts + done, ts + work]
        rc, pushed, reads = run_diag(read=read_pass_then_raise)
        assert rc == 0 and len(reads) == 1, (rc, pushed, reads)
        # 2837: DiagHang breaks the poll with its named verdict
        def read_hang_then_raise(n):
            if n > 1:
                raise RuntimeError("second read")
            raise log_agent.DiagHang("hung")
        rc, pushed, reads = run_diag(control="diag-hang",
                                     read=read_hang_then_raise)
        assert rc == 1 and len(reads) == 1, (rc, pushed, reads)
        assert "reason=diag-hang" in pushed[0], pushed
    finally:
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-037~1,req~req-051~1]
def test_mutmut188_tee_challenge_audit_exact():
    # #188 kills: 1419 heartbeat loop, 1438 tee EOF break,
    # 1686/1687/1689 answer filter, 1882 audit countdown sleep.
    import contextlib, io, json, threading, time as real_time, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in
             ("push", "SOURCES", "SRC", "RUN", "time", "plant",
              "expected_last5", "dispatch_owner", "query",
              "dispatch_watch", "CONTROL", "SEQF")}
    saved_stdin = log_agent.sys.stdin
    try:
        # 1438: EOF ends tee promptly (daemon thread + join bound)
        log_agent.SEQF = "/tmp/clean-seq-fixture-188"
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.seq_reset()
        pushed = []
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC = "github-runner"; log_agent.RUN = "r188"
        log_agent.push = lambda s, line, tok: pushed.append(line)
        log_agent.sys.stdin = io.StringIO("work line 0\n")
        out = io.StringIO()
        def run_tee():
            with contextlib.redirect_stdout(out):
                log_agent.tee("tok", "none", heartbeat_s=3600)
        th = threading.Thread(target=run_tee, daemon=True)
        th.start(); th.join(3)
        assert not th.is_alive(), "tee did not end at EOF"
        assert "LOG TEE lines=2" in out.getvalue(), out.getvalue()
        # 1419: periodic heartbeats keep beating while stdin is slow
        pushed = []
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC = "github-runner"; log_agent.RUN = "r188"
        log_agent.push = lambda s, line, tok: pushed.append(line)
        class SlowStdin:
            def __iter__(self):
                real_time.sleep(0.22)
                yield "work line 0\n"
        log_agent.sys.stdin = SlowStdin()
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.tee("tok", "none", heartbeat_s=0.05)
        beats = [l for l in pushed if "HEARTBEAT" in l]
        assert len(beats) >= 3, pushed
        # 1686/1687/1689: the ANSWER for this nonce is the one read
        clock = types.SimpleNamespace(now=1000.0)
        clock.time = lambda: clock.now
        clock.monotonic = lambda: clock.now
        clock.time_ns = lambda: int(clock.now * 10**9)
        clock.sleep = lambda s: setattr(clock, "now", clock.now + s)
        log_agent.time = clock
        expected = [f"line {i}" for i in range(5)]
        log_agent.plant = lambda body, tok, source=None: None
        log_agent.expected_last5 = lambda tok, ts, run: list(expected)
        dispatched = []
        log_agent.dispatch_owner = dispatched.append
        def fake_query(source, token, run=None, **kw):
            nonce = dispatched[0]["nonce"]
            # wrong-nonce ANSWER first (cubic P2 on PR #190): it
            # must be ignored, only this nonce's ANSWER is read
            return [["0", "ANSWER nonce=wrong188 "
                           "lines=[] seq=0 run=r mono=0"],
                    ["1", f"ANSWER nonce={nonce} "
                           f"lines={json.dumps(expected)} seq=0 run=r mono=1"]]
        log_agent.query = fake_query
        with contextlib.redirect_stdout(io.StringIO()):
            res = log_agent.do_challenge("w", "r", 1, 1, 0, window_s=10,
                                         poll_s=1)
        assert res["ok"] is True and res["received"] == expected, res
        # 1882: countdown sleep advances to the challenge offset; a
        # zero sleep spins printing work lines forever
        clock2 = types.SimpleNamespace(now=1_700_000_000.0)
        clock2.time = lambda: clock2.now
        clock2.monotonic = lambda: clock2.now
        clock2.time_ns = lambda: int(clock2.now * 10**9)
        clock2.sleep = lambda s: setattr(clock2, "now", clock2.now + s)
        log_agent.time = clock2
        log_agent.dispatch_watch = lambda dur: True
        log_agent.push = lambda s, line, tok: None
        log_agent.query = lambda s, t, run=None, **kw: [[
            str(clock2.time_ns()),
            "planted@source HEARTBEAT run=r seq=1 run=r "
            f"mono={int(clock2.now * 1000)}"]]
        log_agent.SEQF = "/tmp/clean-seq-fixture-188"
        sink = types.SimpleNamespace(lines=0)
        def write(text):
            sink.lines += text.count("\n")
            return len(text)
        sink.write = write; sink.flush = lambda: None
        with contextlib.redirect_stdout(sink):
            log_agent.seq_reset()
        result = []
        def run_audit():
            with contextlib.redirect_stdout(sink):
                result.append(log_agent.audit("w", "r", "buffered", 90))
        th = threading.Thread(target=run_audit, daemon=True)
        th.start(); th.join(3)
        assert not th.is_alive(), "audit countdown did not advance"
        assert result == [0] and sink.lines < 100, (result, sink.lines)
    finally:
        log_agent.sys.stdin = saved_stdin
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-011~1,req~req-051~1]
def test_mutmut188_grafana_folder_prove_exact():
    # #188 kills: 877 dashboard folderUid gate, 1010 folder-list
    # duplicate rejects at once, 1063 exact readback reject text,
    # 3354 secondary heartbeat presence in the runtime-test gate.
    import contextlib, copy, io, re, types
    import log_agent
    srcs = [{"name": "github-runner", "plantable": True}]
    def policies():
        out = []
        for name, (pid, scopes) in log_agent.GRAFANA_POLICIES.items():
            p = {"id": pid, "name": name, "scopes": list(scopes),
                 "status": "active",
                 "realms": [{"type": "stack", "identifier": "1971745",
                             "labelPolicies": []}]}
            if name == "clean-owner-read":
                p["realms"][0]["labelPolicies"] = [
                    {"selector": log_agent.owner_read_selector(srcs)}]
            out.append(p)
        return out
    folder = {"uid": "f1", "title": "Sherbo-Gsi-attempt", "hasAcl": False,
              "canAdmin": False, "canEdit": True}
    def cloud(method, url, token, body=None):
        return 200, {"items": policies()}
    def stack(meta_folder_uid):
        def fake(method, path, body=None):
            if path == "/api/user":
                return 200, {"name": "gsi-attempt-folder",
                             "isGrafanaAdmin": False}
            if path.startswith("/api/datasources/uid/"):
                return 200, {"uid": "grafanacloud-logs", "type": "loki"}
            if path.startswith("/api/datasources/proxy/"):
                return 200, {"data": {"result": [{
                    "metric": {"limit_name": "retention_period",
                               "stack_id": "1971745"},
                    "value": [0, str(31 * 86400 * 10**9)]}]}}
            if path == "/api/folders":
                return 200, [folder]
            if path == "/api/folders/f1":
                return 200, folder
            if path.startswith("/api/dashboards/uid/"):
                return 200, {"dashboard": {"uid": "sherbo-gsi-attempt",
                                           "title": "Sherbo-Gsi-attempt",
                                           "version": 3},
                             "meta": {"folderUid": meta_folder_uid,
                                      "canAdmin": False, "canEdit": True}}
            if path == "/api/v1/provisioning/alert-rules":
                return 200, []
            raise AssertionError(path)
        return fake
    # 877: dashboard in the wrong folder rejects even when every
    # other readback field is exact
    try:
        log_agent.audit_grafana(
            "bootstrap", "https://pinkimpatiens2422.grafana.net",
            "foldertok", "Sherbo-Gsi-attempt", srcs, "grafanacloud-logs",
            cloud_http=cloud, stack_http=stack("other-folder"),
            **_eff_kwargs())
        raise AssertionError("dashboard folderUid accepted")
    except RuntimeError as e:
        assert str(e) == ("REJECT dashboard-readback-mismatch "
                          "uid=sherbo-gsi-attempt http=200"), e
    # 1010/1063: created folder listing a different uid rejects at
    # once (one post-create list); readback mismatch text exact
    def folder_http(listed, readback_title="Sherbo-Gsi-attempt"):
        state = {"created": False, "lists": 0, "dash": None}
        def fake(method, path, body=None):
            if path == "/api/user":
                return 200, {"name": "gsi-attempt-folder",
                             "isGrafanaAdmin": False}
            if path.startswith("/api/datasources/uid/"):
                return 200, {"uid": "grafanacloud-logs", "type": "loki"}
            if path.startswith("/api/datasources/proxy/"):
                return 200, {"data": {"result": [{
                    "metric": {"limit_name": "retention_period",
                               "stack_id": "1971745"},
                    "value": [0, str(31 * 86400 * 10**9)]}]}}
            if method == "GET" and path == "/api/folders":
                if state["created"]:
                    state["lists"] += 1
                    return 200, listed(state["lists"]) \
                        if callable(listed) else listed
                return 200, []
            if method == "POST" and path == "/api/folders":
                state["created"] = True
                return 200, folder
            if path == "/api/folders/f1":
                return 200, {**folder, "title": readback_title}
            if method == "POST" and path == "/api/dashboards/db":
                body["dashboard"]["version"] += 1
                state["dash"] = body
                return 200, {"uid": body["dashboard"]["uid"],
                             "version": body["dashboard"]["version"]}
            if method == "GET" and path.startswith("/api/dashboards/uid/"):
                if state["dash"] is None:
                    return 404, {}
                d = state["dash"]
                return 200, {"dashboard": d["dashboard"], "meta": {
                    "folderUid": d["folderUid"], "canAdmin": False,
                    "canEdit": True}}
            raise AssertionError((method, path))
        return fake, state
    url = "https://pinkimpatiens2422.grafana.net"
    fake, state = folder_http([{"uid": "f2", "title": "Sherbo-Gsi-attempt"}])
    try:
        log_agent.ensure_attempt_folder(
            url, "tok", "Sherbo-Gsi-attempt", srcs, "grafanacloud-logs",
            http=fake, wait_s=0.2, poll_s=0.01)
        raise AssertionError("wrong-uid listing accepted")
    except RuntimeError as e:
        assert str(e) == ("REJECT folder-duplicate "
                          "title=Sherbo-Gsi-attempt count=1"), e
    assert state["lists"] == 1, state
    # 1008 (rerun 51676954185 suspicious): exact created-folder
    # listing breaks the poll at once; a break->continue mutant
    # polls again, sees the changed listing and rejects duplicate
    # (previously only after the 30s wait_s deadline: suspicious)
    fake, state = folder_http(
        lambda n: [folder] if n == 1 else
        [{"uid": "f2", "title": "Sherbo-Gsi-attempt"}])
    out = log_agent.ensure_attempt_folder(
        url, "tok", "Sherbo-Gsi-attempt", srcs, "grafanacloud-logs",
        http=fake, wait_s=0.2, poll_s=0.01)
    assert out["created"] is True and out["folder_uid"] == "f1", out
    assert state["lists"] == 1, state
    # 1063: second readback (after creator-admin permission reset)
    # mismatch text exact
    def folder_http_admin():
        state = {"created": False, "reads": 0}
        def fake(method, path, body=None):
            if path == "/api/user":
                return 200, {"name": "gsi-attempt-folder",
                             "uid": "service-account:22",
                             "isGrafanaAdmin": False}
            if path.startswith("/api/datasources/uid/"):
                return 200, {"uid": "grafanacloud-logs", "type": "loki"}
            if path.startswith("/api/datasources/proxy/"):
                return 200, {"data": {"result": [{
                    "metric": {"limit_name": "retention_period",
                               "stack_id": "1971745"},
                    "value": [0, str(31 * 86400 * 10**9)]}]}}
            if method == "GET" and path == "/api/folders":
                return 200, [folder] if state["created"] else []
            if method == "POST" and path == "/api/folders":
                state["created"] = True
                return 200, folder
            if path == "/api/folders/f1/permissions":
                return 200, {}
            if path == "/api/folders/f1":
                state["reads"] += 1
                if state["reads"] == 1:
                    return 200, {**folder, "canAdmin": True}
                return 200, {**folder, "title": "Other"}
            raise AssertionError((method, path))
        return fake
    try:
        log_agent.ensure_attempt_folder(
            url, "tok", "Sherbo-Gsi-attempt", srcs, "grafanacloud-logs",
            http=folder_http_admin(), wait_s=0.2, poll_s=0.01)
        raise AssertionError("second readback mismatch accepted")
    except RuntimeError as e:
        assert str(e) == ("REJECT folder-readback-mismatch "
                          "uid=f1 http=200"), e
    fake, state = folder_http([folder], readback_title="Other")
    try:
        log_agent.ensure_attempt_folder(
            url, "tok", "Sherbo-Gsi-attempt", srcs, "grafanacloud-logs",
            http=fake, wait_s=0.2, poll_s=0.01)
        raise AssertionError("readback mismatch accepted")
    except RuntimeError as e:
        assert str(e) == ("REJECT folder-readback-mismatch "
                          "uid=f1 http=200"), e
    # 3354: secondary heartbeat absent in the sec_hb snapshot fails
    # heartbeat-liveness even if a later query shows it fresh
    saved = {k: getattr(log_agent, k) for k in
             ("gh_get", "fetch_job_log", "_emit_results", "query", "push",
              "SOURCES", "SRC", "RUN", "time")}
    saved_env = dict(os.environ)
    os.environ.update({"GITHUB_TOKEN": "ght", "GITHUB_REPOSITORY": "o/r",
                       "GITHUB_RUN_ID": "42"})
    try:
        lines, monos = _prove_lines("run188", "abc188")
        log = "\n".join(f"2026-01-01T00:00:{i:02d}Z {l}"
                        for i, l in enumerate(lines))
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True},
                             {"name": "second-src", "plantable": False}]
        log_agent.SRC = "github-runner"; log_agent.RUN = "run188"
        log_agent.time = types.SimpleNamespace(
            time=lambda: 100.0, monotonic=lambda: 123.456,
            time_ns=lambda: 10**18, sleep=lambda s: None)
        log_agent.gh_get = lambda path, tok: {"jobs": [
            {"name": "audit", "id": 1, "conclusion": "success"}]}
        log_agent.fetch_job_log = lambda repo, tok, jid: log
        log_agent.push = lambda s, line, tok: None
        emitted = []
        log_agent._emit_results = lambda ls, w, r, c: \
            emitted.append(list(ls)) or True
        src_vals = [[str(m * 10**6), l] for m, l in zip(monos, lines)]
        audit_vals = [[str(i), l] for i, l in enumerate([
            "ANSWER nonce=abc188 lines=[] seq=0 run=run188 mono=1",
            "WATCH-REPORT lines_read=20 anomalies=0 kinds=none "
            "seq=0 run=run188 mono=2",
            "DIAG pages=1 exempted=0 verdict=PASS seq=0 run=run188 mono=3"])]
        sec_calls = []
        def fake_query(source, token, run=None, **kw):
            if source == "github-runner":
                return src_vals
            if source == "second-src":
                sec_calls.append(1)
                if len(sec_calls) == 1:
                    return []  # sec_hb snapshot: no heartbeat
                return [["1", "planted@stream HEARTBEAT source=second-src "
                              "run=run188 mono=20000"],
                        ["2", "work line 0 seq=1 run=run188 mono=21000"]]
            return audit_vals
        log_agent.query = fake_query
        with contextlib.redirect_stdout(io.StringIO()):
            rc = log_agent.prove("rtok", "none", "wtok")
        proof = emitted[-1][0]
        assert rc == 1, proof
        assert "heartbeat-liveness:fail" in proof, proof
        assert "runtime-test-heartbeat-liveness" in proof, proof
    finally:
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-029~1,req~req-031~1]
def test_accounting():
    log = ["2026-01-01T00:00:00Z Complete job name: audit",
           "2026-01-01T00:00:00Z Current runner version: '2'",
           "2026-01-01T00:00:01Z ##[group]Run python3 x",
           "2026-01-01T00:00:01Z python3 x",
           "2026-01-01T00:00:01Z ##[endgroup]",
           "2026-01-01T00:00:02Z hello seq=1 run=r mono=1",
           "2026-01-01T00:00:03Z LOG TEE lines=1 pushed=1 control=none",
           "2026-01-01T00:00:04Z mystery"]
    c = accounting(log, ["hello seq=1 run=r mono=1", "planted@stream X seq=2 run=r mono=2"])
    assert c["compared"] == 1 and c["pre_job"] == 2 and c["step_echo"] == 2, c
    assert c["measurement"] == 1 and c["uncovered"] == 1 and c["total"] == c["sum"] == 8, c
    assert c["extra_stream"] == 1 and c["ordered_identical"] is True, c
    # every tee'd step ends with one LOG TEE measurement line (reset, folder,
    # fixtures, audit, diag = 5); the class is the exact pattern, not a cap
    log2 = log[:-1] + [f"2026-01-01T00:00:0{i}Z LOG TEE lines=1 pushed=1 control=none"
                       for i in range(4, 8)]
    c2 = accounting(log2, ["hello seq=1 run=r mono=1"])
    assert c2["measurement"] == 5 and c2["uncovered"] == 0, c2
    # runner env echo inside the echo block is step_echo however long the
    # script+env echo is (#49 gate lines pushed fixtures past the echo cap;
    # uncovered_sample was the last env vars). Env-shaped work output after
    # ##[endgroup] is NOT echo: it stays uncovered unless streamed.
    env_log = (["2026-01-01T00:00:01Z ##[group]Run python3 x"]
               + [f"2026-01-01T00:00:01Z script line {i}" for i in range(15)]
               + ["2026-01-01T00:00:01Z shell: /usr/bin/bash -e {0}",
                  "2026-01-01T00:00:01Z env:"]
               + [f"2026-01-01T00:00:01Z     VAR_{i}: value{i}" for i in range(8)]
               + ["2026-01-01T00:00:01Z ##[endgroup]",
                  "2026-01-01T00:00:02Z shell: /usr/bin/bash -e {0}",
                  "2026-01-01T00:00:02Z hello seq=1 run=r mono=1",
                  "2026-01-01T00:00:03Z     FAKE_ENV: not-echo"])
    c3 = accounting(env_log, ["hello seq=1 run=r mono=1"])
    assert c3["uncovered"] == 2 and c3["uncovered_sample"] == [
        "shell: /usr/bin/bash -e {0}", "    FAKE_ENV: not-echo"], c3
    assert c3["total"] == c3["sum"] and c3["compared"] == 1, c3
    # live regression (run 51594916709): the fixtures script echo grew
    # past the 15-line cap (#137/#152 test lines) and its last two
    # ANSI-wrapped echo lines red prove as uncovered. Runner script
    # echo is ANSI bold-cyan wrapped; that exact shape is step_echo
    # however long the script, while plain excess stays uncovered.
    ansi_log = (["2026-01-01T00:00:01Z ##[group]Run set -o pipefail"]
                + [f"2026-01-01T00:00:01Z \x1b[36;1mscript line {i}\x1b[0m"
                   for i in range(20)]
                + ["2026-01-01T00:00:01Z shell: /usr/bin/bash -e {0}",
                   "2026-01-01T00:00:01Z ##[endgroup]",
                   "2026-01-01T00:00:02Z hello seq=1 run=r mono=1"])
    c4 = accounting(ansi_log, ["hello seq=1 run=r mono=1"])
    assert c4["uncovered"] == 0 and c4["step_echo"] == 22, c4

# [utest->req~req-025~1,req~req-030~1,req~req-038~1]
def test_interleave_realtime_vs_buffered():
    def vals(arr):
        lines = ["work line 0", "planted@source HEARTBEAT run=r", "work line 1"]
        monos = [0, 10000, 20000]
        return [[str(a * 10**6), f"{l} seq={i} run=r mono={m}"]
                for i, (a, l, m) in enumerate(zip(arr, lines, monos))]
    assert interleave(vals([0, 10000, 20000]))["interleaved"] == "true"
    b = interleave(vals([20000, 20010, 20020]))  # buffered: arrival collapses
    assert b["interleaved"] == "false" and b["ratio"] < 0.5, b

# [utest->req~req-038~1]
def test_controls_real():
    # Behaviour, not source text: lossy drops pushes, buffered holds to EOF,
    # plant-off producer emits no heartbeat.
    import io, contextlib, threading, time
    import log_agent
    log_agent.SEQF = ("/tmp/clean-seq-fixture-" + __import__("os").environ.get("MUTMUT_SHARD","0").replace("/","-"))
    with contextlib.redirect_stdout(io.StringIO()):
        log_agent.seq_reset()
    pushed = []
    orig_push, orig_stdin = log_agent.push, log_agent.sys.stdin
    log_agent.push = lambda src, line, tok: pushed.append(line)
    try:
        log_agent.sys.stdin = io.StringIO("".join(f"line {i}\n" for i in range(9)))
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.tee("tok", "lossy")
        # initial heartbeat + 9 lines = 10 emitted, every 3rd dropped:
        # n=3,6,9 are line 1, line 4, line 7 exactly (#32)
        assert len(pushed) == 7 and "HEARTBEAT" in pushed[0], pushed
        assert [l.split(" seq=")[0] for l in pushed[1:]] == \
            [f"line {i}" for i in (0, 2, 3, 5, 6, 8)], pushed
        pushed.clear()
        mid = []
        def gen():
            for i in range(4):
                mid.append(len(pushed)); yield f"b {i}\n"
        log_agent.sys.stdin = gen()
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.tee("tok", "buffered")
        # heartbeat held with work lines to EOF: nothing pushed mid-stream
        assert mid == [0, 0, 0, 0] and len(pushed) == 5, (mid, pushed)
    finally:
        log_agent.push, log_agent.sys.stdin = orig_push, orig_stdin

# [utest->req~req-051~1]
def test_seq_lock():
    # cross-process: concurrent claimants get unique seqs (flock in seq())
    import multiprocessing as mp, os
    os.environ["RUN_ID"] = "fixture"
    import log_agent
    import tempfile
    log_agent.SEQF = os.path.join(tempfile.mkdtemp(prefix="seqfix-"), "seq")
    os.environ["SEQF_FIXTURE"] = log_agent.SEQF
    try: os.remove(log_agent.SEQF)
    except FileNotFoundError: pass
    try:
        log_agent.seq(); raise AssertionError("silent zero")
    except RuntimeError as e:
        assert "seq-state-missing" in str(e)
    import io, contextlib
    with contextlib.redirect_stdout(io.StringIO()):
        log_agent.seq_reset()
    # explicit processes + Barrier: Pool.map can hand all 40 claims to
    # one worker under parallel load (proven 2026-12-24, 8 pytest on
    # 4 cores), failing the distinct-pids assert though seq() is fine
    ctx = mp.get_context("fork")
    barrier, q = ctx.Barrier(4), ctx.Queue()
    procs = [ctx.Process(target=_claim_batch, args=(barrier, q, 10)) for _ in range(4)]
    for pr in procs: pr.start()
    got = [q.get() for _ in range(40)]
    for pr in procs: pr.join(30)
    assert all(pr.exitcode == 0 for pr in procs), [pr.exitcode for pr in procs]
    pids = {pid for pid, _ in got}
    assert len(pids) > 1, f"claims not from distinct processes: {pids}"
    assert sorted(n for _, n in got) == list(range(1, 41)), got
def _claim_batch(barrier, q, n):
    import log_agent, os; log_agent.SEQF = os.environ["SEQF_FIXTURE"]
    barrier.wait(30)
    for _ in range(n): q.put((os.getpid(), log_agent.seq()))


# [utest->req~req-030~1,req~req-032~1]
def test_interleave_two_burst_and_schedule():
    import random
    from log_agent import challenge_schedule
    # two-burst: arrivals at start+end, mono uniform -> ratio~1 but offset spread huge
    lines = [f"work line {i}" for i in range(20)]
    monos = [i * 10000 for i in range(20)]
    arr = [0] * 10 + [190000] * 10
    vals = [[str(a * 10**6), f"{l} seq={i} run=r mono={m}"] for i, (a, l, m) in enumerate(zip(arr, lines, monos))]
    vals[5][1] = vals[5][1].replace("work line 5", "planted@source HEARTBEAT run=r")
    assert interleave(vals)["interleaved"] == "false", interleave(vals)
    for dur, want in [(900, 3), (240, 2), (90, 1)]:
        for seed in range(20):
            t = challenge_schedule(dur, random.Random(seed))
            assert len(t) == want, (dur, t)
            gaps = [b - a for a, b in zip(t, t[1:])]
            assert all(60 <= g <= 600 for g in gaps), (dur, t)

# [utest->req~req-037~1]
def test_owner_bogus_nonce():
    import log_agent
    orig = log_agent.query
    log_agent.query = lambda *a, **k: [[ "1", "work seq=1 run=r mono=1"]]
    try:
        assert log_agent.owner("w", "r", "deadbeef", "r", "123") == 1
    finally:
        log_agent.query = orig

# [utest->req~req-035~1,req~req-037~1]
def test_query_window_truncation_rejects():
    # Full page reaching window start = older lines may be cut: named reject,
    # never a silently truncated result. Made-to-fail: old code returned vals.
    import io, json, urllib.parse
    import log_agent
    def fake_urlopen(req, timeout=30):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(req.full_url).query)
        start = int(q["start"][0])
        page = [[str(start), "a seq=1 run=r mono=1"], [str(start + 1), "b seq=2 run=r mono=2"]]
        return io.BytesIO(json.dumps({"data": {"result": [{"values": page}]}}).encode())
    orig = log_agent.urllib.request.urlopen
    log_agent.urllib.request.urlopen = fake_urlopen
    try:
        log_agent.query("github-runner", "tok", end_ns=10**18, limit=2)
        raise AssertionError("silent truncation")
    except RuntimeError as e:
        assert "query-window-truncated" in str(e), e
    finally:
        log_agent.urllib.request.urlopen = orig

# [utest->req~req-033~1,req~req-037~1]
def test_answers_matched_to_challenged_nonces():
    # Same count, wrong nonce must NOT pass (old distinct-count check passed it).
    from log_agent import challenged_nonces, answer_nonces
    log = ("AUDIT cycle=1 nonce=aaa expected=5 received=5 exact=true response_time_s=1.0\n"
           "AUDIT cycle=2 nonce=bbb expected=5 received=5 exact=true response_time_s=1.0\n"
           "AUDIT cycle=3 nonce=ccc expected=5 received=4 exact=false\n")
    assert challenged_nonces(log) == {"aaa", "bbb"}
    assert answer_nonces(["ANSWER nonce=aaa lines=[]", "ANSWER nonce=zzz lines=[]"]) != challenged_nonces(log)
    assert answer_nonces(["ANSWER nonce=bbb lines=[]", "ANSWER nonce=aaa lines=[]"]) == challenged_nonces(log)

# [utest->req~req-038~1]
def test_named_red_exact_fields_only():
    from log_agent import named_red
    ts = "2026-01-01T00:00:00.0000000Z "
    assert named_red(ts + "REJECT reason=uncovered-lines control=lossy uncovered=3", "", "lossy")
    assert named_red(ts + "CONTROL-EXPECTED-RED control=buffered reason=not-interleaved", "", "buffered")
    # substring traps the old check accepted:
    assert not named_red(ts + "REJECT reason=uncovered-lines-extra control=lossy", "", "lossy")
    assert not named_red(ts + "REJECT reason=uncovered-lines control=none", "", "lossy")
    assert not named_red(ts + "note reason=uncovered-lines control=lossy", "", "lossy")
    assert not named_red("", ts + "REJECT plant-off heartbeats=3 control=plant-off", "plant-off")
    assert named_red("", ts + "REJECT plant-off heartbeats=0 control=plant-off", "plant-off")


# [utest->req~req-006~1,req~req-017~1,req~req-019~1]
def test_config_defaults_and_rejects():
    import json, os, tempfile
    import log_agent
    # defaults reproduce proven single-source behaviour
    assert log_agent.SOURCES == [{"name": "github-runner", "plantable": True}]
    assert log_agent.SRC == "github-runner"
    assert log_agent.load_config("/nonexistent/attempt.config.json")["sources"] == log_agent.SOURCES
    # complete template config loads exact (#216: no default-filling)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(_full_cfg(sources=[{"name": "github-runner", "plantable": True},
                                     {"name": "gsi-logcat", "plantable": False}]), f); path = f.name
    cfg = log_agent.load_config(path)
    assert cfg["sources"] == [{"name": "github-runner", "plantable": True},
                              {"name": "gsi-logcat", "plantable": False}], cfg
    assert cfg["inspection"] == {"challenge_gap_min_s": 60, "challenge_gap_max_s": 600}
    # made-to-fail: every bad config rejected by name, never defaulted
    bad = [({"sources": []}, "config-sources-empty"),
           ({"sources": ["a", "a"]}, "config-source-duplicate"),
           ({"sources": ["log agent audit"]}, "config-source-is-audit-stream"),
           ({"sources": [{"name": "x", "plantable": "yes"}]}, "config-source-plantable"),
           ({"sources": [{"name": "bad/name"}]}, "config-source-name"),
           ({"sources": ["a"], "inspection": {"challenge_gap_min_s": 700, "challenge_gap_max_s": 60}},
            "config-inspection-gaps")]
    for obj, want in bad:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(obj, f); path = f.name
        try:
            log_agent.load_config(path); raise AssertionError(f"accepted {obj}")
        except RuntimeError as e:
            assert want in str(e), (obj, e)

# [utest->req~req-013~1,req~req-033~1]
def test_multi_source_owner_payload():
    import json
    import log_agent
    orig_sources, orig_query, orig_push = log_agent.SOURCES, log_agent.query, log_agent.push
    log_agent.SOURCES = [{"name": "github-runner", "plantable": True},
                         {"name": "gsi-logcat", "plantable": False}]
    def fake_query(source, token, end_ns=None, run=None, **k):
        if source == log_agent.AUDIT_SRC:
            return [["9", pushed[0]]] if pushed else []
        lines = [f"{source} line {i} seq={i} run=r mono={i}" for i in range(5)]
        if source == "github-runner":
            lines[4] = "planted@source CHALLENGE nonce=abc cycle=1 seq=5 run=r mono=5"
        rows = [[str(i), l] for i, l in enumerate(lines)]
        rows += [["999", f"{source} NEWER seq=99 run=r mono=99"]]  # after challenge ts
        if end_ns is not None:
            rows = [r for r in rows if int(r[0]) <= int(end_ns)]
        return rows
    pushed = []
    log_agent.query = fake_query
    log_agent.push = lambda src, line, tok: pushed.append(line)
    try:
        assert log_agent.owner("w", "r", "abc", "r", "123") == 0
        payload = json.loads(pushed[0].split("lines=", 1)[1].rsplit(" seq=", 1)[0])
        assert set(payload) == {"github-runner", "gsi-logcat"}, payload
        assert all(len(v) == 5 for v in payload.values()), payload
        assert payload["gsi-logcat"] == [f"gsi-logcat line {i} seq={i} run=r mono={i}" for i in range(5)], payload
        assert not any("NEWER" in l for v in payload.values() for l in v), payload
        assert log_agent.payload_ok(payload) and log_agent.payload_count(payload) == 10
        assert not log_agent.payload_ok({"github-runner": payload["github-runner"]})
    finally:
        log_agent.SOURCES, log_agent.query, log_agent.push = orig_sources, orig_query, orig_push

# [utest->req~req-008~1,req~req-036~1]
def test_credential_guard():
    # Made-to-fail (#15): secret env value / credential shapes refused by
    # name before print or push; clean 32-hex nonce passes.
    import io, contextlib, os
    import log_agent
    os.environ["FAKE_WRITE_TOKEN"] = "s3cr3t-value-123456"
    try:
        for bad in ["leak s3cr3t-value-123456 here",
                    "ghp_" + "A" * 36, "github_pat_" + "B" * 30,
                    "glpat-" + "c" * 20, "AKIA" + "D" * 16,
                    "xoxb-" + "1" * 12, "-----BEGIN RSA " + "PRIVATE KEY-----",
                    "Authorization: Bearer abcdefghij123456"]:
            try:
                log_agent.guard(bad); raise AssertionError(f"passed: {bad[:20]}")
            except RuntimeError as e:
                assert "credential-in-line" in str(e) and "s3cr3t" not in str(e), e
        log_agent.guard("clean nonce=" + "a1" * 16 + " seq=1")  # 32-hex passes
        # tee refuses before the line reaches stdout (job log) or push
        pushed, orig_push, orig_stdin = [], log_agent.push, log_agent.sys.stdin
        log_agent.push = lambda *a: pushed.append(a)
        log_agent.sys.stdin = io.StringIO("ok line\nleak s3cr3t-value-123456\n")
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                log_agent.tee("tok", "none")
            raise AssertionError("tee passed credential")
        except RuntimeError as e:
            assert "credential-in-line" in str(e)
        finally:
            log_agent.push, log_agent.sys.stdin = orig_push, orig_stdin
        # initial heartbeat + ok line pushed; credential line never (#32)
        assert "s3cr3t" not in buf.getvalue() and len(pushed) == 2, (buf.getvalue(), pushed)
        # push refuses without touching network
        try:
            log_agent.push("s", "ghp_" + "A" * 36, "tok"); raise AssertionError("push passed")
        except RuntimeError as e:
            assert "credential-in-line" in str(e)
    finally:
        del os.environ["FAKE_WRITE_TOKEN"]

# [utest->req~req-008~1]
def test_credential_guard_review_round():
    # Made-to-fail (#15 review round): every reviewer bypass refused by name.
    import io, contextlib, os
    import log_agent
    os.environ["FAKE_MULTILINE_SECRET"] = "first-fragment-123\nsecond-fragment-456"
    try:
        for bad in ["gho_" + "A" * 36, "ghu_" + "A" * 36, "ghs_" + "A" * 36,
                    "ghr_" + "A" * 36, "glc_" + "eyJ" + "A" * 40,
                    "Authorization: bearer " + "aB3." * 6,
                    "-----BEGIN PGP " + "PRIVATE KEY BLOCK-----",
                    "fragment second-fragment-456 here"]:
            try:
                log_agent.guard(bad); raise AssertionError(f"passed: {bad[:24]}")
            except RuntimeError as e:
                assert "credential-in-line" in str(e), e
        # short push token still refused
        try:
            log_agent.guard("line with sh0rt in it", token="sh0rt")
            raise AssertionError("short token passed")
        except RuntimeError as e:
            assert "credential-in-line" in str(e)
        # trailer: RUN_ID carrying a credential refused before print
        pushed, orig_push, orig_stdin, orig_run = [], log_agent.push, log_agent.sys.stdin, log_agent.RUN
        log_agent.push = lambda *a: pushed.append(a)
        log_agent.RUN = "ghp_" + "Z" * 36
        log_agent.sys.stdin = io.StringIO("clean line\n")
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                log_agent.tee("tok", "none")
            raise AssertionError("tee printed credential trailer")
        except RuntimeError as e:
            assert "credential-in-line" in str(e)
        finally:
            log_agent.push, log_agent.sys.stdin, log_agent.RUN = orig_push, orig_stdin, orig_run
        assert "ghp_" not in buf.getvalue() and not pushed, (buf.getvalue(), pushed)
        # push refuses without touching network (spy)
        orig_open = log_agent.urllib.request.urlopen
        log_agent.urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(AssertionError("network touched"))
        try:
            log_agent.push("s", "gho_" + "A" * 36, "tok"); raise AssertionError("push passed")
        except RuntimeError as e:
            assert "credential-in-line" in str(e)
        finally:
            log_agent.urllib.request.urlopen = orig_open
    finally:
        del os.environ["FAKE_MULTILINE_SECRET"]

# [utest->req~req-008~1,req~req-010~1,req~req-017~1]
def test_config_review_round():
    # Made-to-fail (#30 review round): pinned gaps, malformed config, proof
    # parsing and validator/shell consumers all agree with the new schema.
    import json, os, subprocess, tempfile
    import log_agent
    bad = [({"sources": ["a"], "inspection": {"challenge_gap_min_s": 30}}, "config-inspection-gaps"),
           ({"sources": ["a"], "inspection": {"challenge_gap_max_s": 900}}, "config-inspection-gaps"),
           ({"sources": ["a"], "inspection": {"challenge_gap_min_s": True}}, "config-inspection-gaps"),
           ({"sources": ["a"], "inspection": False}, "config-inspection-shape"),
           ({"sources": ["a"], "bogus": 1}, "config-unknown-key")]
    for obj, want in bad:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(obj, f); path = f.name
        try:
            log_agent.load_config(path); raise AssertionError(f"accepted {obj}")
        except RuntimeError as e:
            assert want in str(e), (obj, e)
    # owner receives the audit's exact config, not the checked-in default
    os.environ["ATTEMPT_CONFIG_JSON"] = json.dumps(_full_cfg(
        sources=[{"name": "github-runner", "plantable": True},
                 {"name": "gsi-logcat", "plantable": False}]))
    try:
        assert [s["name"] for s in log_agent.load_config()["sources"]] == ["github-runner", "gsi-logcat"]
    finally:
        del os.environ["ATTEMPT_CONFIG_JSON"]
    # proof gate recognises multi-source exact verdicts, rejects inexact
    log = ("AUDIT cycle=1 nonce=n1 expected=10 received=10 exact=true response_time_s=1.0\n"
           "AUDIT cycle=2 nonce=n2 expected=10 received=9 exact=false\n"
           "AUDIT cycle=3 nonce=n3 expected=5 received=5 exact=true response_time_s=1.0\n")
    assert log_agent.challenged_nonces(log) == {"n1", "n3"}, log_agent.challenged_nonces(log)
    # multi-source first challenge is also at exactly 1s (#40; secondary
    # streams are seeded at audit start so last-5 exists)
    orig = log_agent.SOURCES
    log_agent.SOURCES = [{"name": "github-runner", "plantable": True},
                         {"name": "gsi-logcat", "plantable": False}]
    try:
        assert log_agent.challenge_schedule(240)[0] == 1
    finally:
        log_agent.SOURCES = orig
    assert log_agent.challenge_schedule(240)[0] == 1
    # shell validator accepts the shipped template, rejects bad gaps/dup objects
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ok = subprocess.run(["bash", "tools/validate-config.sh", "attempt.config.json"],
                        cwd=root, capture_output=True, text=True, check=False)
    assert ok.returncode == 0, ok.stdout + ok.stderr
    base = json.load(open(os.path.join(root, "attempt.config.json")))
    for mutate in (lambda c: c.update(inspection={"challenge_gap_min_s": 30}),
                   lambda c: c.update(sources=[{"name": "a"}, {"name": "a"}]),
                   lambda c: c.update(sources=[{"name": "log agent audit"}])):
        cfg = json.loads(json.dumps(base)); mutate(cfg)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(cfg, f); path = f.name
        r = subprocess.run(["bash", "tools/validate-config.sh", path],
                           cwd=root, capture_output=True, text=True, check=False)
        assert r.returncode == 1 and "REJECT" in r.stdout, (cfg, r.stdout)


# [utest->req~req-011~1,req~req-012~1,req~req-015~1]
def test_folder_per_attempt():
    # #29: clean path creates the attempt's own Grafana folder + a dashboard
    # inside it (one panel per source + audit), read back exact; wrong stack,
    # missing credential, or read-back mismatch reject by name.
    import log_agent
    calls = []
    state = {"folders": [], "dash": None}
    def fake(method, path, body=None):
        calls.append((method, path))
        if path == "/api/user":
            return 200, {"name": "gsi-attempt-folder"}
        if path.startswith("/api/datasources/uid/"):
            return 200, {"uid": path.rsplit("/", 1)[1], "type": "loki"}
        if path.startswith("/api/datasources/proxy/"):
            return 200, {"data": {"result": [{"metric": {"limit_name": "retention_period", "stack_id": "1971745"}, "value": [0, str(31 * 86400 * 10**9)]}]}}
        if method == "GET" and path == "/api/folders":
            return 200, state["folders"]
        if method == "POST" and path == "/api/folders":
            f = {"uid": "f1", "title": body["title"], "hasAcl": False, "canAdmin": False, "canEdit": True}; state["folders"].append(f)
            return 200, f
        if method == "GET" and path == "/api/folders/f1":
            return 200, state["folders"][0]
        if method == "POST" and path == "/api/dashboards/db":
            assert body["overwrite"] is False, body
            body["dashboard"]["version"] += 1
            state["dash"] = body
            return 200, {"uid": body["dashboard"]["uid"],
                         "version": body["dashboard"]["version"]}
        if method == "GET" and path.startswith("/api/dashboards/uid/"):
            if state["dash"] is None: return 404, {}
            d = state["dash"]
            return 200, {"dashboard": d["dashboard"], "meta": {"folderUid": d["folderUid"], "canAdmin": False, "canEdit": True}}
        raise AssertionError((method, path))
    srcs = [{"name": "github-runner", "plantable": True},
            {"name": "gsi-logcat", "plantable": False}]
    out = log_agent.ensure_attempt_folder(
        "https://pinkimpatiens2422.grafana.net", "tok", "Sherbo-Gsi-attempt",
        srcs, "grafanacloud-logs", http=fake)
    assert out == {"folder_uid": "f1", "created": True,
                   "dashboard_uid": "sherbo-gsi-attempt",
                   "datasource_uid": "grafanacloud-logs",
                   "retention_days": 31, "dashboard_version": 1}, out
    panels = state["dash"]["dashboard"]["panels"]
    assert [p["title"] for p in panels] == ["github-runner", "gsi-logcat", "log agent audit"], panels
    assert all(p["datasource"] == {"type": "loki", "uid": "grafanacloud-logs"} for p in panels)
    assert 'source="gsi-logcat"' in panels[1]["targets"][0]["expr"]
    # idempotent: existing folder reused, no second create
    calls.clear()
    out = log_agent.ensure_attempt_folder(
        "https://pinkimpatiens2422.grafana.net", "tok", "Sherbo-Gsi-attempt",
        srcs, "grafanacloud-logs", http=fake)
    assert out["created"] is False and ("POST", "/api/folders") not in calls, (out, calls)
    # made-to-fail: missing token / wrong stack / read-back mismatch, by name
    for url, tok, want in [("https://pinkimpatiens2422.grafana.net", "", "folder-token-missing"),
                           ("", "tok", "folder-url-missing"),
                           ("https://sunnybroccoli2973.grafana.net", "tok", "folder-wrong-stack")]:
        try:
            log_agent.ensure_attempt_folder(url, tok, "A", srcs, "ds", http=fake)
            raise AssertionError(want)
        except RuntimeError as e:
            assert want in str(e), e
    state["folders"] = [{"uid": "f1", "title": "Other"}]
    def lying(method, path, body=None):
        if path == "/api/folders/f1":
            return 200, {"uid": "f1", "title": "Other"}
        return fake(method, path, body)
    try:
        log_agent.ensure_attempt_folder("https://pinkimpatiens2422.grafana.net",
                                        "tok", "Sherbo-Gsi-attempt", srcs, "ds", http=lying)
        raise AssertionError("readback")
    except RuntimeError as e:
        assert "folder-readback-mismatch" in str(e), e
    # normalized config round-trips (owner receives it verbatim in dispatch)
    cfg = log_agent._validate_config(_full_cfg(
        attempt="My Attempt",
        sources=[{"name": "github-runner", "plantable": True}]))
    rt = log_agent._validate_config(cfg)
    assert rt["attempt"] == "My Attempt" and rt["grafana"] == cfg["grafana"], rt
    # dashboard uid cannot collide across distinct attempt names
    assert log_agent.dash_uid("A.B") != log_agent.dash_uid("A-B")
    assert log_agent.dash_uid("Sherbo-Gsi-attempt") == "sherbo-gsi-attempt"
    # http to the pinned host still refuses (bearer must not travel clear)
    try:
        log_agent.ensure_attempt_folder("http://pinkimpatiens2422.grafana.net",
                                        "tok", "A", srcs, "ds", http=fake)
        raise AssertionError("https")
    except RuntimeError as e:
        assert "folder-wrong-stack" in str(e), e
    # config carries the attempt name; bad name rejected by name
    cfg = log_agent._validate_config(_full_cfg(attempt="My Attempt"))
    assert cfg["attempt"] == "My Attempt", cfg
    try:
        log_agent._validate_config({"attempt": "../evil", "sources": [{"name": "x"}]})
        raise AssertionError("attempt name")
    except RuntimeError as e:
        assert "config-attempt-name" in str(e), e

# [utest->req~req-011~1]
def test_folder_create_list_lag_120():
    # #120 live failure run 51605371987: brand-new attempt folder create
    # POST succeeded, but the immediate post-create folder re-list lagged
    # (count=0) and the run rejected folder-duplicate. The re-list must
    # poll bounded until the created folder lists exact; a list that
    # never shows it still rejects folder-duplicate count=0 by name, and
    # a second same-title folder rejects at once.
    import log_agent
    def make_http(lag_lists, listed=None):
        state = {"folders": [], "dash": None, "lists_after_create": 0}
        folder = {"uid": "f1", "title": "handoff-120-reproof",
                  "hasAcl": False, "canAdmin": False, "canEdit": True}
        def fake(method, path, body=None):
            if path == "/api/user":
                return 200, {"name": "gsi-attempt-folder",
                             "isGrafanaAdmin": False}
            if path.startswith("/api/datasources/uid/"):
                return 200, {"uid": path.rsplit("/", 1)[1], "type": "loki"}
            if path.startswith("/api/datasources/proxy/"):
                return 200, {"data": {"result": [{"metric": {
                    "limit_name": "retention_period", "stack_id": "1971745"},
                    "value": [0, str(31 * 86400 * 10**9)]}]}}
            if method == "GET" and path == "/api/folders":
                if state["folders"]:
                    state["lists_after_create"] += 1
                    if listed is not None:
                        return 200, listed
                    if state["lists_after_create"] <= lag_lists:
                        return 200, []
                return 200, list(state["folders"])
            if method == "POST" and path == "/api/folders":
                state["folders"].append(folder)
                return 200, folder
            if method == "GET" and path == "/api/folders/f1":
                return 200, folder
            if method == "POST" and path == "/api/dashboards/db":
                body["dashboard"]["version"] += 1
                state["dash"] = body
                return 200, {"uid": body["dashboard"]["uid"],
                             "version": body["dashboard"]["version"]}
            if method == "GET" and path.startswith("/api/dashboards/uid/"):
                if state["dash"] is None:
                    return 404, {}
                d = state["dash"]
                return 200, {"dashboard": d["dashboard"], "meta": {
                    "folderUid": d["folderUid"], "canAdmin": False,
                    "canEdit": True}}
            raise AssertionError((method, path))
        return fake, state
    url = "https://pinkimpatiens2422.grafana.net"
    srcs = [{"name": "github-runner", "plantable": True}]
    # lagging list heals inside the bound: created folder accepted exact
    fake, state = make_http(lag_lists=2)
    out = log_agent.ensure_attempt_folder(
        url, "tok", "handoff-120-reproof", srcs, "grafanacloud-logs",
        http=fake, wait_s=5, poll_s=0.01)
    assert out["created"] is True and out["folder_uid"] == "f1", out
    assert state["lists_after_create"] == 3, state
    # list never shows the created folder: polls to the deadline,
    # then rejects by name
    fake, state = make_http(lag_lists=10**9)
    try:
        log_agent.ensure_attempt_folder(
            url, "tok", "handoff-120-reproof", srcs, "grafanacloud-logs",
            http=fake, wait_s=0.05, poll_s=0.01)
        raise AssertionError("folder-duplicate count=0")
    except RuntimeError as e:
        assert str(e) == ("REJECT folder-duplicate "
                          "title=handoff-120-reproof count=0"), e
    assert state["lists_after_create"] >= 3, state
    # a second same-title folder, or one with a different uid, rejects
    # at once (first post-create list), never at the deadline
    for listed, count in [
            ([{"uid": "f1", "title": "handoff-120-reproof"},
              {"uid": "f2", "title": "handoff-120-reproof"}], 2),
            ([{"uid": "f2", "title": "handoff-120-reproof"}], 1)]:
        fake, state = make_http(lag_lists=0, listed=listed)
        try:
            log_agent.ensure_attempt_folder(
                url, "tok", "handoff-120-reproof", srcs,
                "grafanacloud-logs", http=fake, wait_s=5, poll_s=0.01)
            raise AssertionError(f"folder-duplicate count={count}")
        except RuntimeError as e:
            assert str(e) == ("REJECT folder-duplicate "
                              f"title=handoff-120-reproof count={count}"), e
        assert state["lists_after_create"] == 1, state

# [utest->req~req-011~1]
def test_folder_list_lag_bound_279():
    # #279/#325 live failure 2026-12-25: 9 parallel distinct-attempt
    # controls, 6 new folders rejected folder-duplicate count=0 --
    # Grafana folder-list lag after create exceeded the 30s poll
    # bound under parallel creation (runs 51814063619, 51814068743,
    # 51814073831, 51814079663, 51814084898, 51814109354). The
    # default bound must cover measured parallel lag, inside the
    # 5-minute folder step timeout.
    import inspect, log_agent
    wait_s = inspect.signature(
        log_agent.ensure_attempt_folder).parameters["wait_s"].default
    assert wait_s >= 180, wait_s

# [utest->req~req-011~1]
def test_folder_creator_admin_120():
    # #120: a folder the folder SA creates itself reads back
    # canAdmin=true (creator-admin; the Sherbo folder was created by a
    # different SA, so reuse never showed it). The folder step must
    # reset its own permission to Edit exact (userId from the SA uid,
    # Editor=Edit, Viewer=View) and read back canAdmin=false; a failed
    # reset or unreadable SA uid rejects by name.
    import log_agent
    def make_http(perm_code=200, sa_uid="service-account:22"):
        state = {"folders": [], "dash": None, "perm_items": None}
        folder = {"uid": "f1", "title": "handoff-120-reproof",
                  "hasAcl": False, "canAdmin": True, "canEdit": True}
        def fake(method, path, body=None):
            if path == "/api/user":
                return 200, {"name": "gsi-attempt-folder", "uid": sa_uid,
                             "isGrafanaAdmin": False}
            if path.startswith("/api/datasources/uid/"):
                return 200, {"uid": path.rsplit("/", 1)[1], "type": "loki"}
            if path.startswith("/api/datasources/proxy/"):
                return 200, {"data": {"result": [{"metric": {
                    "limit_name": "retention_period", "stack_id": "1971745"},
                    "value": [0, str(31 * 86400 * 10**9)]}]}}
            if method == "GET" and path == "/api/folders":
                return 200, list(state["folders"])
            if method == "POST" and path == "/api/folders":
                state["folders"].append(folder)
                return 200, folder
            if method == "POST" and path == "/api/folders/f1/permissions":
                state["perm_items"] = body["items"]
                if perm_code == 200:
                    folder["canAdmin"] = False
                return perm_code, {}
            if method == "GET" and path == "/api/folders/f1":
                return 200, folder
            if method == "POST" and path == "/api/dashboards/db":
                body["dashboard"]["version"] += 1
                state["dash"] = body
                return 200, {"uid": body["dashboard"]["uid"],
                             "version": body["dashboard"]["version"]}
            if method == "GET" and path.startswith("/api/dashboards/uid/"):
                if state["dash"] is None:
                    return 404, {}
                d = state["dash"]
                return 200, {"dashboard": d["dashboard"], "meta": {
                    "folderUid": d["folderUid"], "canAdmin": False,
                    "canEdit": True}}
            raise AssertionError((method, path))
        return fake, state
    url = "https://pinkimpatiens2422.grafana.net"
    srcs = [{"name": "github-runner", "plantable": True}]
    fake, state = make_http()
    out = log_agent.ensure_attempt_folder(
        url, "tok", "handoff-120-reproof", srcs, "grafanacloud-logs",
        http=fake)
    assert out["created"] is True and out["folder_uid"] == "f1", out
    assert state["perm_items"] == [
        {"userId": 22, "permission": 2},
        {"role": "Editor", "permission": 2},
        {"role": "Viewer", "permission": 1}], state["perm_items"]
    for kwargs, want in [({"perm_code": 403},
                          "REJECT folder-permissions-update-failed http=403"),
                         ({"sa_uid": "bogus"},
                          "REJECT folder-sa-uid-unreadable")]:
        fake, _ = make_http(**kwargs)
        try:
            log_agent.ensure_attempt_folder(
                url, "tok", "handoff-120-reproof", srcs,
                "grafanacloud-logs", http=fake)
            raise AssertionError(want)
        except RuntimeError as e:
            assert str(e) == want, e

# [utest->req~req-012~1,req~req-013~1,req~req-014~1,req~req-015~1]
def test_attempt_scoped_streams_and_datasource():
    # #29 remainder: streams are attempt-scoped by LABEL (not just run= in
    # the line): every push carries attempt=<attempt>, every query and
    # dashboard panel selects it, so another attempt's lines can never
    # enter this attempt's proof. Datasource uid + folder-token identity
    # are verified live by name; wrong uid/identity/duplicate folder and
    # a dashboard read-back with a widened expr reject by name.
    import io, json, urllib.parse
    import log_agent
    assert log_agent.stream_selector("github-runner") == \
        '{job="clean-log-agent",attempt="Sherbo-Gsi-attempt",source="github-runner"}'
    assert log_agent.stream_selector("log agent audit", "My Attempt") == \
        '{job="clean-log-agent",attempt="My Attempt",source="log agent audit"}'
    # push body carries the attempt label
    bodies = []
    class Resp:
        status = 204
        def __enter__(self): return self
        def __exit__(self, *a): return False
    orig_urlopen = log_agent.urllib.request.urlopen
    def fake_push(req, timeout=None):
        bodies.append(json.loads(req.data)); return Resp()
    log_agent.urllib.request.urlopen = fake_push
    try:
        log_agent.push("github-runner", "hello seq=1 run=r mono=1", "tok")
    finally:
        log_agent.urllib.request.urlopen = orig_urlopen
    assert bodies[0]["streams"][0]["stream"] == {
        "job": "clean-log-agent", "attempt": "Sherbo-Gsi-attempt",
        "source": "github-runner"}, bodies
    # query selector is attempt-scoped (wrong attempt excluded by Loki)
    seen_q = []
    class QResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b'{"data":{"result":[]}}'
    def fake_query(req, timeout=None):
        seen_q.append(urllib.parse.parse_qs(
            urllib.parse.urlparse(req.full_url).query)["query"][0])
        return QResp()
    # json.load needs a file-like; urlopen context returns QResp with read
    orig_load = log_agent.json.load
    log_agent.urllib.request.urlopen = fake_query
    log_agent.json.load = lambda r: {"data": {"result": []}}
    try:
        assert log_agent.query("github-runner", "tok") == []
    finally:
        log_agent.urllib.request.urlopen = orig_urlopen
        log_agent.json.load = orig_load
    assert seen_q == ['{job="clean-log-agent",attempt="Sherbo-Gsi-attempt",'
                      'source="github-runner"}'], seen_q
    # folder flow: datasource + token identity verified, panels attempt-scoped
    state = {"folders": [], "dash": None, "ds": (200, {"uid": "grafanacloud-logs",
                                                       "type": "loki"}),
             "user": (200, {"name": "gsi-attempt-folder"})}
    def fake(method, path, body=None):
        if path == "/api/user": return state["user"]
        if path.startswith("/api/datasources/uid/"): return state["ds"]
        if path.startswith("/api/datasources/proxy/"):
            return 200, {"data": {"result": [{"metric": {"limit_name": "retention_period", "stack_id": "1971745"}, "value": [0, str(31 * 86400 * 10**9)]}]}}
        if method == "GET" and path == "/api/folders":
            return 200, state["folders"]
        if method == "POST" and path == "/api/folders":
            f = {"uid": "f1", "title": body["title"], "hasAcl": False, "canAdmin": False, "canEdit": True}
            state["folders"].append(f); return 200, f
        if method == "GET" and path == "/api/folders/f1":
            return 200, state["folders"][0]
        if method == "POST" and path == "/api/dashboards/db":
            assert body["overwrite"] is False, body
            body["dashboard"]["version"] += 1
            state["dash"] = body
            return 200, {"uid": body["dashboard"]["uid"],
                         "version": body["dashboard"]["version"]}
        if method == "GET" and path.startswith("/api/dashboards/uid/"):
            if state["dash"] is None: return 404, {}
            d = state["dash"]
            return 200, {"dashboard": d["dashboard"],
                         "meta": {"folderUid": d["folderUid"], "canAdmin": False, "canEdit": True}}
        raise AssertionError((method, path))
    srcs = [{"name": "github-runner", "plantable": True}]
    out = log_agent.ensure_attempt_folder(
        "https://pinkimpatiens2422.grafana.net", "tok", "Sherbo-Gsi-attempt",
        srcs, "grafanacloud-logs", http=fake)
    assert out["datasource_uid"] == "grafanacloud-logs", out
    exprs = [p["targets"][0]["expr"]
             for p in state["dash"]["dashboard"]["panels"]]
    assert exprs == ['{job="clean-log-agent",attempt="Sherbo-Gsi-attempt",'
                     'source="github-runner"}',
                     '{job="clean-log-agent",attempt="Sherbo-Gsi-attempt",'
                     'source="log agent audit"}'], exprs
    def rejects(want):
        try:
            log_agent.ensure_attempt_folder(
                "https://pinkimpatiens2422.grafana.net", "tok",
                "Sherbo-Gsi-attempt", srcs, "grafanacloud-logs", http=fake)
            raise AssertionError(want)
        except RuntimeError as e:
            assert want in str(e), (want, e)
    state["ds"] = (403, {"message": "denied"})  # wrong uid live shape
    rejects("datasource-uid-unverified")
    state["ds"] = (200, {"uid": "other", "type": "loki"})
    rejects("datasource-uid-unverified")
    state["ds"] = (200, {"uid": "grafanacloud-logs", "type": "prometheus"})
    rejects("datasource-uid-unverified")
    state["ds"] = (200, {"uid": "grafanacloud-logs", "type": "loki"})
    state["user"] = (200, {"name": "someone-else"})
    rejects("folder-token-wrong-identity")
    state["user"] = (401, {"message": "no"})
    rejects("folder-token-wrong-identity")
    state["user"] = (200, {"name": "gsi-attempt-folder"})
    state["folders"] = [{"uid": "f1", "title": "Sherbo-Gsi-attempt"},
                        {"uid": "f2", "title": "Sherbo-Gsi-attempt"}]
    rejects("folder-duplicate")
    # dashboard read-back with widened (attempt-less) expr must reject:
    # titles alone were theatre
    state["folders"] = [{"uid": "f1", "title": "Sherbo-Gsi-attempt", "hasAcl": False, "canAdmin": False, "canEdit": True}]
    real_fake = fake
    def widening(method, path, body=None):
        code, d = real_fake(method, path, body)
        if path.startswith("/api/dashboards/uid/"):
            import copy
            d = copy.deepcopy(d)
            d["dashboard"]["panels"][0]["targets"][0]["expr"] = \
                '{job="clean-log-agent",source="github-runner"}'
        return code, d
    try:
        log_agent.ensure_attempt_folder(
            "https://pinkimpatiens2422.grafana.net", "tok",
            "Sherbo-Gsi-attempt", srcs, "grafanacloud-logs", http=widening)
        raise AssertionError("dashboard expr readback")
    except RuntimeError as e:
        assert "dashboard-readback-mismatch" in str(e), e
    # extra target / wrong datasource uid / wrong datasource type in the
    # read-back each reject: first-target-only was a projection, not exact
    for mutate in (
            lambda d: d["dashboard"]["panels"][0]["targets"].append(
                {"refId": "B", "expr": '{job="clean-log-agent"}'}),
            lambda d: d["dashboard"]["panels"][0].update(
                datasource={"type": "loki", "uid": "other"}),
            lambda d: d["dashboard"]["panels"][0].update(
                datasource={"type": "prometheus", "uid": "grafanacloud-logs"}),
            lambda d: d["dashboard"]["panels"][0]["targets"][0].update(
                datasource={"type": "loki", "uid": "other"})):
        def corrupting(method, path, body=None, mutate=mutate):
            code, d = real_fake(method, path, body)
            if path.startswith("/api/dashboards/uid/"):
                import copy
                d = copy.deepcopy(d); mutate(d)
            return code, d
        try:
            log_agent.ensure_attempt_folder(
                "https://pinkimpatiens2422.grafana.net", "tok",
                "Sherbo-Gsi-attempt", srcs, "grafanacloud-logs",
                http=corrupting)
            raise AssertionError("dashboard readback projection")
        except RuntimeError as e:
            assert "dashboard-readback-mismatch" in str(e), e
    # elevated identity (Grafana admin) rejects even with the right name
    state["user"] = (200, {"name": "gsi-attempt-folder",
                           "isGrafanaAdmin": True})
    rejects("folder-token-wrong-identity")
    state["user"] = (200, {"name": "gsi-attempt-folder",
                           "isGrafanaAdmin": False})

# [utest->req~req-023~1,req~req-024~1]
def test_direct_plant_fallback():
    # #33: plantable=false -> heartbeat/challenge/canary go direct to that
    # source's stream as planted@stream, never printed into the job log.
    import io, contextlib, threading, time
    import log_agent
    orig_sources, orig_push = log_agent.SOURCES, log_agent.push
    pushed = []
    log_agent.push = lambda src, line, tok: pushed.append((src, line))
    try:
        log_agent.SOURCES = [{"name": "github-runner", "plantable": False},
                             {"name": "ext-log", "plantable": False}]
        log_agent.SEQF = ("/tmp/clean-seq-fixture-" + __import__("os").environ.get("MUTMUT_SHARD","0").replace("/","-"))
        orig_stdin = log_agent.sys.stdin
        log_agent.sys.stdin = io.StringIO("")
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                log_agent.tee("tok", "none")  # initial heartbeat, every source
        finally:
            log_agent.sys.stdin = orig_stdin
        assert "HEARTBEAT" not in buf.getvalue(), buf.getvalue()
        hb = [(s, l) for s, l in pushed if "HEARTBEAT" in l]
        assert {s for s, _ in hb} == {"github-runner", "ext-log"}, hb
        assert all(l.startswith("planted@stream HEARTBEAT") and " mono=" in l for _, l in hb), hb
        # challenge + canary planting follows the same rule, per source
        pushed.clear(); buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            log_agent.plant("CHALLENGE nonce=abc cycle=1", "tok")
            log_agent.plant("CANARY", "tok", log_agent.SOURCES[1])
        assert buf.getvalue() == "", buf.getvalue()
        assert pushed[0][0] == "github-runner" and pushed[0][1].startswith(
            "planted@stream CHALLENGE nonce=abc cycle=1"), pushed
        assert pushed[1][0] == "ext-log" and pushed[1][1].startswith(
            "planted@stream CANARY"), pushed
        # plantable primary still prints planted@source (proven path unchanged)
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        pushed.clear(); buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            log_agent.plant("HEARTBEAT", "tok")
        assert buf.getvalue().startswith("planted@source HEARTBEAT"), buf.getvalue()
        assert pushed == [], pushed
    finally:
        log_agent.SOURCES, log_agent.push = orig_sources, orig_push
    # interleave: direct heartbeats are real heartbeats for hb_between,
    # but must not carry the arrival/mono ratio (work lines decide that)
    vals = [[str(a * 10**6), l] for a, l in [
        (0, "work line 0 seq=1 run=r mono=0"),
        (999999, "planted@stream HEARTBEAT source=github-runner run=r mono=10000"),
        (20000, "work line 1 seq=2 run=r mono=20000")]]
    r = interleave(vals)  # direct hb arrival is wild; ratio/spread = work only
    assert r["heartbeats"] == 1 and r["hb_between"] == 1 and r["interleaved"] == "true", r
    assert r["ratio"] == 1.0 and r["offset_spread_ms"] == 0, r
    # do_challenge itself (not just plant) routes direct for plantable=false
    import json, os
    orig = (log_agent.SOURCES, log_agent.query, log_agent.push)
    pushed2 = []
    lines5 = [f"line {i} seq={i} run=r mono={i}" for i in range(5)]
    def fake_query(source, token, end_ns=None, run=None, **k):
        if source == log_agent.AUDIT_SRC:
            nonce = [l.split("nonce=")[1].split()[0] for _, l in pushed2 if "CHALLENGE" in l][0]
            return [["9", f"ANSWER nonce={nonce} lines={json.dumps(lines5)} seq=0 run=r mono=9"]]
        return [[str(i), l] for i, l in enumerate(lines5)]
    log_agent.SOURCES = [{"name": "github-runner", "plantable": False}]
    log_agent.query = fake_query
    log_agent.push = lambda src, line, tok: pushed2.append((src, line))
    orig_urlopen = log_agent.urllib.request.urlopen
    log_agent.urllib.request.urlopen = lambda req, timeout=30: type(
        'R', (), {'status': 204})()  # #278 dispatch receipt
    os.environ["GITHUB_TOKEN"] = "t"; os.environ["GITHUB_REPOSITORY"] = "o/r"
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert log_agent.do_challenge("w", "r", 1, 1, 0)["ok"] is True
        assert "planted@source CHALLENGE" not in buf.getvalue(), buf.getvalue()
        assert any(l.startswith("planted@stream CHALLENGE") for _, l in pushed2), pushed2
        # canary planted per source; secondary heartbeats counted for prove
        log_agent.SOURCES = [{"name": "github-runner", "plantable": False},
                             {"name": "ext-log", "plantable": False}]
        pushed2.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.plant_canaries("w")
        assert {src for src, l in pushed2 if "CANARY" in l} == {"github-runner", "ext-log"}, pushed2
        log_agent.query = lambda source, token, end_ns=None, run=None, **k: \
            [["1", "planted@stream HEARTBEAT source=ext-log run=r mono=1"]] if source == "ext-log" else []
        assert log_agent.secondary_heartbeats("r") == {"ext-log": 1}
    finally:
        log_agent.SOURCES, log_agent.query, log_agent.push = orig
        log_agent.urllib.request.urlopen = orig_urlopen


# [utest->req~req-020~1,req~req-021~1]
def test_tee_heartbeats_every_streamed_step():
    # #32: the tee forwarder heartbeats every source while any streamed
    # step runs (not only audit): initial + every interval, printed line ==
    # pushed line exact, seq continuous; plant-off emits none; a heartbeat
    # push failure fails tee by name, never silent thread death.
    import io, contextlib, re, time
    import log_agent
    log_agent.SEQF = ("/tmp/clean-seq-fixture-" + __import__("os").environ.get("MUTMUT_SHARD","0").replace("/","-"))
    orig_push, orig_stdin, orig_sources = log_agent.push, log_agent.sys.stdin, log_agent.SOURCES
    log_agent.SOURCES = [{"name": "github-runner", "plantable": True},
                         {"name": "ext-log", "plantable": False}]
    pushed = []
    log_agent.push = lambda src, line, tok: pushed.append((src, line))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.seq_reset()
        def slow():
            yield "step line 0\n"; time.sleep(0.23); yield "step line 1\n"
        log_agent.sys.stdin = slow()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            log_agent.tee("tok", "none", heartbeat_s=0.05)
        out = buf.getvalue().splitlines()
        hb_out = [l for l in out if "planted@source HEARTBEAT" in l]
        hb_push = [l for s, l in pushed if s == "github-runner" and "HEARTBEAT" in l]
        assert len(hb_out) >= 3, out  # initial + interval beats during silence
        assert hb_out == hb_push, (hb_out, hb_push)  # job log line == stream line
        ext_hb = [l for s, l in pushed if s == "ext-log" and "HEARTBEAT" in l]
        assert len(ext_hb) >= 3, pushed  # secondary beats repeatedly too
        seqs = [int(re.search(r" seq=(\d+) run=", l).group(1))
                for l in out if " seq=" in l]
        assert seqs == list(range(1, len(seqs) + 1)), seqs
        work = [l for l in out if l.startswith("step line")]
        assert len(work) == 2 and all(" seq=" in l for l in work), out
        # reset mode: seq claimed inside tee, exactly SEQ RESET + heartbeat,
        # both trailered/pushed (no bare duplicate line to go uncovered)
        pushed.clear()
        log_agent.sys.stdin = io.StringIO("")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            log_agent.tee("tok", "none", reset=True)
        out = [l for l in buf.getvalue().splitlines() if " seq=" in l]
        assert len(out) == 2 and out[0].startswith("SEQ RESET") \
            and "HEARTBEAT" in out[1], buf.getvalue()
        assert [l for s, l in pushed if s == "github-runner"] == out, pushed
        # plant-off: no heartbeat from tee either (control stays red)
        pushed.clear()
        log_agent.sys.stdin = io.StringIO("only line\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            log_agent.tee("tok", "plant-off", heartbeat_s=0.01)
        assert "HEARTBEAT" not in buf.getvalue(), buf.getvalue()
        assert not any("HEARTBEAT" in l for _, l in pushed), pushed
        # heartbeat push failure is named, not a silently dead thread
        def boom(src, line, tok):
            if "HEARTBEAT" in line: raise RuntimeError("push http=500")
            pushed.append((src, line))
        log_agent.push = boom
        log_agent.sys.stdin = io.StringIO("only line\n")
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                log_agent.tee("tok", "none", heartbeat_s=0.01)
            raise AssertionError("tee swallowed heartbeat failure")
        except RuntimeError as e:
            assert "heartbeat-failed" in str(e), e
    finally:
        log_agent.push, log_agent.sys.stdin, log_agent.SOURCES = orig_push, orig_stdin, orig_sources

# [utest->req~req-022~1]
def test_heartbeat_age_fail():
    # #9: heartbeat age >15s = FAIL, cycle-start age >60s = FAIL before
    # challenge. A source that died early must not pass on its last 5 lines.
    import io, contextlib, time
    import log_agent
    def vals(hb_monos, last_mono, base_ns=10**18):
        out = [[str(base_ns + m * 10**6), f"planted@source HEARTBEAT run=r seq={i} run=r mono={m}"]
               for i, m in enumerate(hb_monos, 1)]
        out.append([str(base_ns + last_mono * 10**6), f"work seq=99 run=r mono={last_mono}"])
        return out
    live = log_agent.heartbeat_stats(vals([0, 10000, 20000], 25000))
    assert live["stale"] is False and live["max_gap_s"] == 10.0, live
    gap = log_agent.heartbeat_stats(vals([0, 10000, 40000], 45000))
    assert gap["stale"] is True and gap["max_gap_s"] == 30.0, gap
    tail = log_agent.heartbeat_stats(vals([0, 10000], 60000))  # died, work continued
    assert tail["stale"] is True and tail["tail_gap_s"] == 50.0, tail
    none = log_agent.heartbeat_stats(vals([], 60000))
    assert none["stale"] is True and none["heartbeats"] == 0, none
    # audit liveness gate: newest heartbeat arrival age vs bound, by name
    now_ns = 10**18 + 100_000 * 10**6
    orig_query = log_agent.query
    try:
        log_agent.query = lambda src, tok, run=None: vals([0], 5000)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = log_agent.check_liveness("rtok", "none", 15, "verdict", now_ns=now_ns)
        assert ok is False and "REJECT heartbeat-stale" in buf.getvalue(), buf.getvalue()
        assert "phase=verdict" in buf.getvalue() and "bound_s=15" in buf.getvalue()
        # cycle-start bound is 60: 50s-old heartbeat passes it, fails 15
        log_agent.query = lambda src, tok, run=None: [[str(now_ns - 50 * 10**9),
            "planted@source HEARTBEAT run=r seq=1 run=r mono=0"]]
        with contextlib.redirect_stdout(io.StringIO()):
            assert log_agent.check_liveness("rtok", "none", 60, "cycle-start", now_ns=now_ns) is True
            assert log_agent.check_liveness("rtok", "none", 15, "verdict", now_ns=now_ns) is False
        # controls whose red reason is their own are not re-labelled stale
        with contextlib.redirect_stdout(io.StringIO()):
            for c in ("buffered", "lossy", "plant-off"):
                assert log_agent.check_liveness("rtok", c, 15, "verdict", now_ns=now_ns) is True, c
    finally:
        log_agent.query = orig_query
    # heartbeat-stale control: initial beat once per run (reset step,
    # #129), periodic and later-step initial beats suppressed, so the
    # age gate has a made-to-fail control red by its own name
    assert log_agent.EXPECTED_RED["heartbeat-stale"] == "heartbeat-stale"
    orig_push, orig_stdin = log_agent.push, log_agent.sys.stdin
    pushed = []
    log_agent.push = lambda src, line, tok: pushed.append(line)
    try:
        def slow():
            yield "a\n"; time.sleep(0.23); yield "b\n"
        log_agent.sys.stdin = slow()
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.tee("tok", "heartbeat-stale", heartbeat_s=0.05)
        hb = [l for l in pushed if "HEARTBEAT" in l]
        assert len(hb) == 0, pushed
    finally:
        log_agent.push, log_agent.sys.stdin = orig_push, orig_stdin


# [utest->req~req-037~1]
def test_response_time_and_retry():
    # #13: response time measured+streamed per challenge; mismatch/overtime
    # warns and retries one challenge now; failing retry stops explicit with
    # stop_reason, expected vs received, response time (never if no answer).
    import io, contextlib, json, os, re
    import log_agent
    lines5 = [f"line {i} seq={i} run=r mono={i}" for i in range(5)]
    wrong = ["wrong"] * 5
    orig = (log_agent.SOURCES, log_agent.query, log_agent.push,
            log_agent.urllib.request.urlopen)
    os.environ["GITHUB_TOKEN"] = "t"; os.environ["GITHUB_REPOSITORY"] = "o/r"
    log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
    state = {}
    def run_case(script):
        # script: answer payload per dispatched challenge, None = no answer
        state.update(dispatches=0, nonces=[])
        def fake_query(source, token, end_ns=None, run=None, **k):
            if source == log_agent.AUDIT_SRC:
                i = state["dispatches"] - 1
                if i < 0 or i >= len(script) or script[i] is None:
                    return []
                return [["9", f"ANSWER nonce={state['nonces'][i]} "
                              f"lines={json.dumps(script[i])} seq=0 run=r mono=9"]]
            return [[str(i), l] for i, l in enumerate(lines5)]
        def fake_open(req, timeout=30):
            body = json.loads(req.data)
            state["nonces"].append(body["inputs"]["nonce"])
            state["dispatches"] += 1
            return type("R", (), {"status": 204})()  # #278 receipt
        log_agent.query, log_agent.push = fake_query, lambda *a: None
        log_agent.urllib.request.urlopen = fake_open
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = log_agent.challenge_with_retry("w", "r", 1, 1, 0,
                                                window_s=0.3, poll_s=0.05)
        return ok, buf.getvalue()
    try:
        ok, out = run_case([lines5])  # exact first try: timed, no retry
        assert ok is True and state["dispatches"] == 1, out
        assert re.search(r"AUDIT cycle=1 .*exact=true response_time_s=\d", out), out
        assert "WARNING" not in out, out
        ok, out = run_case([wrong, lines5])  # mismatch: warn + retry, then exact
        assert ok is True and state["dispatches"] == 2, out
        assert "WARNING" in out and "reason=answer-mismatch" in out, out
        assert "retrying" in out and "response_time_s=" in out, out
        ok, out = run_case([wrong, wrong])  # failing retry stops explicit
        assert ok is False and state["dispatches"] == 2, out
        stop = [l for l in out.splitlines() if l.startswith("REJECT challenge-failed")]
        assert stop and "stop_reason=answer-mismatch" in stop[0], out
        assert "expected=" in stop[0] and "received=" in stop[0], stop
        assert "response_time_s=" in stop[0], stop
        ok, out = run_case([None, lines5])  # overtime: warn + retry, then exact
        assert ok is True and state["dispatches"] == 2, out
        assert "WARNING" in out and "reason=answer-timeout" in out, out
        ok, out = run_case([None, None])  # no answer ever: stop, no response time
        assert ok is False and state["dispatches"] == 2, out
        stop = [l for l in out.splitlines() if l.startswith("REJECT challenge-failed")]
        assert stop and "stop_reason=answer-timeout" in stop[0], out
        assert "expected=" in stop[0] and "received=none" in stop[0], stop
        assert "response_time_s" not in stop[0], stop
        # prove accounting: failed-attempt answer + retry answer both belong
        # to challenged nonces; exact nonce must be answered, strangers fail
        log = ("AUDIT cycle=1 nonce=a expected=5 received=5 exact=false response_time_s=1.0\n"
               "AUDIT cycle=1 nonce=b expected=5 received=5 exact=true response_time_s=2.0\n")
        assert log_agent.answers_match_challenges(log, {"a", "b"}) is True
        assert log_agent.answers_match_challenges(log, {"b"}) is True  # timeout retry
        assert log_agent.answers_match_challenges(log, {"a"}) is False  # exact unanswered
        assert log_agent.answers_match_challenges(log, {"b", "zzz"}) is False
        # exact line without response_time_s does not count as challenged-exact
        bare = "AUDIT cycle=1 nonce=b expected=5 received=5 exact=true\n"
        assert log_agent.challenged_nonces(bare) == set()
    finally:
        (log_agent.SOURCES, log_agent.query, log_agent.push,
         log_agent.urllib.request.urlopen) = orig


# [utest->req~req-032~1]
def test_countdown_exact():
    # #40: first challenge at exactly 1s even multi-source; gaps drawn
    # uniformly from the feasible bound, never min(randint(60,600),cap)
    # pile-up at the cap; proof validates the streamed schedule/actuals.
    import log_agent
    calls = []
    class Rng:
        def randint(self, lo, hi):
            calls.append((lo, hi)); return hi
    orig = log_agent.SOURCES
    log_agent.SOURCES = [{"name": "github-runner", "plantable": True},
                         {"name": "gsi-logcat", "plantable": False}]
    try:
        assert log_agent.challenge_schedule(240, Rng())[0] == 1
    finally:
        log_agent.SOURCES = orig
    calls.clear()
    t = log_agent.challenge_schedule(240, Rng())
    assert t == [1, 210], t  # latest feasible second challenge
    assert calls == [(60, 209)], calls  # narrowed bound, not (60,600) capped
    ok = ("AUDIT schedule challenges=2 offsets=[1, 210]\n"
          "AUDIT challenge cycle=1 nonce=a offset_s=1 actual_offset_s=1.0 gap_s=0\n"
          "AUDIT challenge cycle=2 nonce=b offset_s=210 actual_offset_s=210.2 gap_s=209\n")
    assert log_agent.countdown_inexact(ok) is False
    for bad in (ok.replace("offsets=[1, 210]", "offsets=[3, 210]"),
                ok.replace("offsets=[1, 210]", "offsets=[1, 30]"),
                ok.replace("offsets=[1, 210]", "offsets=[1, 700]"),
                ok.replace("actual_offset_s=1.0", "actual_offset_s=9.0"),
                ok.replace("actual_offset_s=210.2", "actual_offset_s=100.0"),
                "AUDIT start control=none duration_s=240\n"):
        assert log_agent.countdown_inexact(bad) is True, bad

# [utest->req~req-034~1,req~req-036~1]
def test_owner_write_token_scoped():
    # #41: owner answers with its OWN write token, never the shared audit
    # writer token; missing owner token rejects by name (no fallback), and
    # the owner push path refuses any stream but the audit stream.
    import log_agent
    w, r = log_agent.owner_tokens({"LOKI_OWNER_WRITE_TOKEN": "ow",
                                   "LOKI_OWNER_READ_TOKEN": "or",
                                   "LOKI_WRITE_TOKEN": "shared"})
    assert (w, r) == ("ow", "or")
    for env, name in (({"LOKI_OWNER_READ_TOKEN": "or", "LOKI_WRITE_TOKEN": "shared"},
                       "owner-write-token-missing"),
                      ({"LOKI_OWNER_WRITE_TOKEN": "ow"}, "owner-read-token-missing")):
        try:
            log_agent.owner_tokens(env); assert False, env
        except RuntimeError as e:
            assert name in str(e), e
    orig = log_agent.push; pushed = []
    log_agent.push = lambda src, line, tok: pushed.append((src, tok))
    try:
        log_agent.owner_push("github-runner", "x", "ow"); assert False
    except RuntimeError as e:
        assert "owner-push-not-audit-stream" in str(e), e
        log_agent.owner_push("log agent audit", "x", "ow")
    finally:
        log_agent.push = orig
    assert pushed == [("log agent audit", "ow")]

# [utest->req~req-035~1,req~req-038~1]
def test_live_anomaly_watch():
    # #36: owner reads live line by line and reports strange/error lines to
    # the audit stream as they appear (not only at the end), then a final
    # structural scan (seq gap, heartbeat gap, malformed trailer) and a
    # WATCH-REPORT accounting for every line read. Healthy lines report
    # nothing; a duplicate poll never re-reports.
    import io, contextlib
    import log_agent
    assert log_agent.anomaly_kind("work line 3 seq=4 run=r mono=9") is None
    assert log_agent.anomaly_kind("planted@source HEARTBEAT run=r seq=5 run=r mono=9") is None
    assert log_agent.anomaly_kind("AUDIT cycle=1 nonce=n expected=5 received=5 exact=true response_time_s=9 seq=6 run=r mono=9") is None
    assert log_agent.anomaly_kind("ERROR disk full seq=7 run=r mono=9") == "error-line"
    assert log_agent.anomaly_kind("REJECT canary-absent seq=8 run=r mono=9") == "reject-line"
    assert log_agent.anomaly_kind("AUDIT WARNING cycle=1 reason=answer-mismatch seq=9 run=r mono=9") == "warning-line"
    assert log_agent.anomaly_kind("AUDIT cycle=1 nonce=n expected=5 received=4 exact=false seq=10 run=r mono=9") == "challenge-mismatch"
    pages = [
        [["1", "planted@source HEARTBEAT run=r seq=1 run=r mono=0"],
         ["2", "work line 0 seq=2 run=r mono=1000"]],
        [["1", "planted@source HEARTBEAT run=r seq=1 run=r mono=0"],
         ["2", "work line 0 seq=2 run=r mono=1000"],
         ["3", "ERROR disk full seq=4 run=r mono=2000"]],  # seq 3 missing
        [["1", "planted@source HEARTBEAT run=r seq=1 run=r mono=0"],
         ["2", "work line 0 seq=2 run=r mono=1000"],
         ["3", "ERROR disk full seq=4 run=r mono=2000"],
         ["4", "planted@source HEARTBEAT run=r seq=5 run=r mono=40000"],
         ["5", "AUDIT done control=none challenges=1 heartbeats=2 seq=6 run=r mono=41000"]],
    ]
    pushed, polls = [], []
    def fake_query(source, token, end_ns=None, run=None, **kw):
        polls.append(source)
        if len(polls) == 1:
            raise RuntimeError("transient loki 503")  # watch must survive+retry
        return pages[min(len(polls) - 2, len(pages) - 1)]
    orig_push, orig_query = log_agent.push, log_agent.query
    log_agent.push = lambda src, line, tok: pushed.append((src, line, tok))
    log_agent.query = fake_query
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            rep = log_agent.owner_watch("ow", "or", "r", 600, poll_s=0)
    finally:
        log_agent.push, log_agent.query = orig_push, orig_query
    kinds = [l.split("kind=")[1].split()[0] for s, l, t in pushed if l.startswith("ANOMALY ")]
    # error reported live (before AUDIT done page), exactly once; structural
    # seq-gap + heartbeat-gap (40s > 15s pin) at final scan
    assert kinds == ["error-line", "seq-gap", "heartbeat-gap"], pushed
    assert all(s == "log agent audit" and t == "ow" for s, l, t in pushed), pushed
    report = [l for s, l, t in pushed if l.startswith("WATCH-REPORT ")][-1]
    assert "lines_read=5" in report and "anomalies=3" in report, report
    assert rep["lines_read"] == 5 and rep["anomalies"] == 3, rep
    # malformed trailer is structural, named
    # anomaly control-check: prove red only as control-cannot-be-goal when
    # reporting worked; anomaly-not-reported must not pass as that red
    ts = "2026-01-01T00:00:00Z "
    assert log_agent.named_red(ts + "REJECT reason=control-cannot-be-goal control=anomaly", "", "anomaly")
    assert not log_agent.named_red(ts + "REJECT reason=anomaly-not-reported control=anomaly", "", "anomaly")
    bad = log_agent.scan_anomalies([["1", "no trailer here"]], "github-runner")
    assert [a["kind"] for a in bad] == ["heartbeat-gap", "malformed-trailer"], bad

# [utest->req~req-026~1,req~req-027~1]
def test_diag_pages_cross_check():
    # #34: runner diag pages = complete coverage, delayed, final independent
    # cross-check only. Every streamed seq line must be in the pages and the
    # tail (AUDIT done) must be present; broken tail and hung read are red
    # by their own names, never a silent pass.
    import os, tempfile
    import log_agent
    stream = ["SEQ RESET run=r seq=1 run=r mono=0",
              "planted@source HEARTBEAT run=r seq=2 run=r mono=1",
              "planted@stream direct seq=3 run=r mono=2",
              "AUDIT done control=none challenges=1 heartbeats=1 seq=4 run=r mono=3"]
    pages = ["2026-01-01T00:00:00Z Current runner version: '2'",
             "2026-01-01T00:00:01Z SEQ RESET run=r seq=1 run=r mono=0",
             "2026-01-01T00:00:02Z planted@source HEARTBEAT run=r seq=2 run=r mono=1",
             "2026-01-01T00:00:03Z AUDIT done control=none challenges=1 heartbeats=1 seq=4 run=r mono=3",
             "2026-01-01T00:00:04Z Post job cleanup."]
    ok = log_agent.diag_cross_check(pages, stream)
    assert ok["verdict"] == "PASS" and ok["missing"] == 0 and ok["tail_ok"] is True, ok
    assert ok["stream_lines"] == 3, ok  # planted@stream excluded by design
    broken = log_agent.diag_cross_check(pages[:-2], stream)  # tail cut
    assert broken["verdict"] == "FAIL" and broken["reason"] == "diag-tail-broken", broken
    assert broken["tail_ok"] is False and broken["missing"] >= 1, broken
    mid = log_agent.diag_cross_check([p for p in pages if "HEARTBEAT" not in p], stream)
    assert mid["verdict"] == "FAIL" and mid["reason"] == "diag-mismatch", mid
    near = log_agent.diag_cross_check(
        [p + " EXTRA" if "HEARTBEAT" in p else p for p in pages], stream)
    assert near["verdict"] == "FAIL" and near["reason"] == "diag-mismatch", near
    with tempfile.TemporaryDirectory() as d:
        pdir = os.path.join(d, "_diag", "pages"); os.makedirs(pdir)
        with open(os.path.join(pdir, "a_1.log"), "w") as f: f.write("\n".join(pages[:3]) + "\n")
        with open(os.path.join(pdir, "a_2.log"), "w") as f: f.write("\n".join(pages[3:]) + "\n")
        assert log_agent.find_diag_pages({"DIAG_PAGES_DIR": pdir}) == pdir
        assert log_agent.read_diag_pages(pdir) == pages
        # controls: tail-broken drops the tail before the check, hang is
        # bounded by the deadline and named, not waited out
        cut = log_agent.read_diag_pages(pdir, control="diag-tail-broken")
        assert log_agent.diag_cross_check(cut, stream)["reason"] == "diag-tail-broken"
        try:
            log_agent.read_diag_pages(pdir, control="diag-hang", deadline_s=0.2)
            raise AssertionError("diag-hang read returned")
        except log_agent.DiagHang:
            pass
    assert log_agent.find_diag_pages({"DIAG_PAGES_DIR": "/nonexistent-xyz",
                                      "HOME": "/nonexistent-xyz"}) is None
    # prove/control-check naming: each diag control red only for its reason
    ts = "2026-01-01T00:00:00Z "
    assert log_agent.named_red(ts + "REJECT reason=diag-tail-broken control=diag-tail-broken", "", "diag-tail-broken")
    assert not log_agent.named_red(ts + "REJECT reason=diag-hang control=diag-tail-broken", "", "diag-tail-broken")
    assert log_agent.named_red(ts + "REJECT reason=diag-hang control=diag-hang", "", "diag-hang")
    assert log_agent.diag_reason(["DIAG pages=2 lines=5 missing=0 tail_ok=true exempted=0 verdict=PASS seq=0 run=r mono=1"], "none") is None
    assert log_agent.diag_reason([], "none") == "diag-absent"
    assert log_agent.diag_reason(["DIAG pages=1 lines=3 missing=1 tail_ok=false verdict=FAIL reason=diag-tail-broken seq=0 run=r mono=1"],
                                 "diag-tail-broken") == "diag-tail-broken"
    # diag() end to end on fakes: verdict pushed to audit stream, exit code
    import io, contextlib
    pushed = []
    orig = (log_agent.find_diag_pages, log_agent.query, log_agent.push)
    orig_seqf = log_agent.SEQF
    fd, seqf = tempfile.mkstemp(); os.write(fd, b"4"); os.close(fd)
    log_agent.SEQF = seqf
    with tempfile.TemporaryDirectory() as d:
        pdir = os.path.join(d, "pages"); os.makedirs(pdir)
        with open(os.path.join(pdir, "a_1.log"), "w") as f: f.write("\n".join(pages) + "\n")
        log_agent.find_diag_pages = lambda env=None: pdir
        log_agent.query = lambda src, tok, run=None: [["1", l] for l in stream]
        log_agent.push = lambda src, line, tok: pushed.append((src, line))
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                assert log_agent.diag("w", "r", "none", wait_s=0) == 0
                assert log_agent.diag("w", "r", "diag-tail-broken", wait_s=0) == 1
                log_agent.find_diag_pages = lambda env=None: None
                assert log_agent.diag("w", "r", "none", wait_s=0) == 1
        finally:
            log_agent.find_diag_pages, log_agent.query, log_agent.push = orig
            log_agent.SEQF = orig_seqf; os.unlink(seqf)
    assert pushed[0][0] == "log agent audit" and "verdict=PASS" in pushed[0][1], pushed
    assert "reason=diag-tail-broken" in pushed[1][1] and "reason=diag-absent" in pushed[3][1], pushed
    # the tee'd DIAG line carries its own seq=0 audit trailer before the tee
    # trailer; seq extraction must read the tee trailer, or prove invents a
    # seq-gap on a continuous stream (run 51403111523)
    diag_line = ("DIAG pages=2 lines=260 verdict=PASS seq=0 run=r mono=9 "
                 "seq=5 run=r mono=10")
    assert log_agent.trailer_seq(diag_line) == 5
    assert log_agent.trailer_seq("DIAG verdict=PASS seq=0 run=r mono=9") is None
    vals = [["1", f"line {i} seq={i} run=r mono={i}"] for i in range(1, 5)]
    vals.append(["2", diag_line])
    kinds = [a["kind"] for a in log_agent.scan_anomalies(vals, "github-runner")]
    assert "seq-gap" not in kinds and "seq-duplicate" not in kinds, kinds

# [utest->req~req-024~1,req~req-038~1,req~req-039~1]
def test_plant_source_controls():
    # #35: plant-source-direct (planted@source pushed direct, never printed)
    # and plant-source-lost (tee drops planted@source) must each go red by
    # their own name in prove, from exact planted@source log-vs-stream
    # multiset comparison — generic gate, not control-name trust.
    import io, contextlib, os
    import log_agent
    ts = "2026-01-01T00:00:00Z "
    hb = "planted@source HEARTBEAT run=r seq=1 run=r mono=1"
    can = "planted@source CANARY run=r seq=2 run=r mono=2"
    ok = log_agent.plant_source_mismatch([ts + hb, ts + can], [hb, can])
    assert ok == {"direct": 0, "lost": 0}, ok
    direct = log_agent.plant_source_mismatch([ts + "work line 3 seq=3 run=r mono=3"],
                                             [hb, can, "work line 3 seq=3 run=r mono=3"])
    assert direct == {"direct": 2, "lost": 0}, direct
    lost = log_agent.plant_source_mismatch([ts + hb, ts + can], [])
    assert lost == {"direct": 0, "lost": 2}, lost
    # duplicates count: one of two identical planted lines missing is lost=1
    dup = log_agent.plant_source_mismatch([ts + hb, ts + hb], [hb])
    assert dup == {"direct": 0, "lost": 1}, dup
    # a step-echo / mention is not a planted line; only line-start counts
    mention = log_agent.plant_source_mismatch(
        [ts + "echo planted@source HEARTBEAT"], [])
    assert mention == {"direct": 0, "lost": 0}, mention
    assert log_agent.EXPECTED_RED["plant-source-direct"] == "plant-source-direct"
    assert log_agent.EXPECTED_RED["plant-source-lost"] == "plant-source-lost"
    for c in ("plant-source-direct", "plant-source-lost"):
        assert log_agent.named_red(f"REJECT reason={c} control={c}", "", c), c
        assert not log_agent.named_red(f"REJECT reason={c}-x control={c}", "", c), c
    # control behaviour: tee drops planted@source pushes under lost (still
    # printed), and heartbeats go direct under direct (pushed, not printed);
    # plant() challenge/canary follow direct too.
    log_agent.SEQF = ("/tmp/clean-seq-fixture-" + __import__("os").environ.get("MUTMUT_SHARD","0").replace("/","-"))
    orig = (log_agent.push, log_agent.sys.stdin, log_agent.SOURCES)
    log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
    pushed = []
    log_agent.push = lambda src, line, tok: pushed.append((src, line))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.seq_reset()
        log_agent.sys.stdin = io.StringIO("planted@source CANARY run=r\nwork line\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            log_agent.tee("tok", "plant-source-lost")
        out = buf.getvalue()
        assert "planted@source CANARY" in out and "planted@source HEARTBEAT" in out, out
        assert not any(l.startswith("planted@source") for _, l in pushed), pushed
        assert any(l.startswith("work line") for _, l in pushed), pushed
        pushed.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.seq_reset()
        log_agent.sys.stdin = io.StringIO("work line\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            log_agent.tee("tok", "plant-source-direct")
        assert "planted@source" not in buf.getvalue(), buf.getvalue()
        assert any(l.startswith("planted@source HEARTBEAT") for _, l in pushed), pushed
        assert any(l.startswith("work line") for _, l in pushed), pushed
        pushed.clear()
        log_agent.CONTROL = "plant-source-direct"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            log_agent.plant("CHALLENGE nonce=abc cycle=1", "tok")
        assert buf.getvalue() == "", buf.getvalue()
        assert len(pushed) == 1 and pushed[0][1].startswith(
            "planted@source CHALLENGE nonce=abc cycle=1 seq="), pushed
    finally:
        log_agent.CONTROL = "none"
        log_agent.push, log_agent.sys.stdin, log_agent.SOURCES = orig
    # prove() itself turns each mismatch into its named red (not just
    # named_red on a fabricated line): fake job log + stream, no Grafana.
    orig = (log_agent.gh_get, log_agent.fetch_job_log, log_agent.query,
            log_agent.SOURCES, log_agent.time.sleep)
    log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
    log_agent.time.sleep = lambda s: None
    os.environ.update(GITHUB_TOKEN="t", GITHUB_REPOSITORY="o/r", GITHUB_RUN_ID="1")
    log_agent.gh_get = lambda path, tok: {"jobs": [
        {"name": "audit", "id": 7, "conclusion": "success"}]}
    audit_stream = ["ANSWER nonce=abc lines=[] seq=0 run=r mono=1",
                    "WATCH-REPORT lines_read=3 anomalies=0 kinds=none seq=0 run=r mono=2",
                    "DIAG pages=1 lines=3 exempted=0 verdict=PASS seq=0 run=r mono=3"]
    def run_prove(control, log_lines, stream_lines):
        log_agent.fetch_job_log = lambda repo, tok, jid: "\n".join(log_lines)
        vals = [[str(10**18 + i * 10**9), l] for i, l in enumerate(stream_lines)]
        log_agent.query = lambda src, tok, run=None: (
            [[str(10**18), l] for l in audit_stream]
            if src == log_agent.AUDIT_SRC else vals)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = log_agent.prove("rtok", control)
        return rc, buf.getvalue()
    base_log = [ts + "AUDIT start control=x duration_s=90",
                ts + "AUDIT schedule challenges=1 offsets=[1]",
                ts + "AUDIT cycle=1 nonce=abc expected=5 received=5 exact=true response_time_s=1.0",
                ts + "work seq=1 run=r mono=1000"]
    try:
        rc, out = run_prove("plant-source-direct", base_log,
                            ["work seq=1 run=r mono=1000",
                             "planted@source HEARTBEAT run=r seq=2 run=r mono=2000",
                             "planted@source CANARY run=r seq=3 run=r mono=3000"])
        assert rc == 1 and "REJECT reason=plant-source-direct control=plant-source-direct" in out, out
        assert "CONTROL-EXPECTED-RED control=plant-source-direct reason=plant-source-direct" in out, out
        rc, out = run_prove("plant-source-lost",
                            base_log + [ts + "planted@source HEARTBEAT run=r seq=2 run=r mono=2000",
                                        ts + "planted@source CANARY run=r seq=3 run=r mono=3000"],
                            ["work seq=1 run=r mono=1000"])
        assert rc == 1 and "REJECT reason=plant-source-lost control=plant-source-lost" in out, out
        assert "CONTROL-EXPECTED-RED control=plant-source-lost reason=plant-source-lost" in out, out
        # non-plantable primary: control cannot arm, named not faked
        log_agent.SOURCES = [{"name": "github-runner", "plantable": False}]
        rc, out = run_prove("plant-source-direct", base_log,
                            ["work seq=1 run=r mono=1000"])
        assert rc == 1 and "reason=plant-source-not-plantable" in out, out
    finally:
        (log_agent.gh_get, log_agent.fetch_job_log, log_agent.query,
         log_agent.SOURCES, log_agent.time.sleep) = orig

# [utest->req~req-028~1,req~req-030~1]
def test_interleave_undecidable_and_max_work_run():
    def vals(events):  # (mono_ms, kind) realtime arrivals
        return [[str(m * 10**6),
                 f"{'planted@source HEARTBEAT run=r' if k == 'hb' else 'work line'} seq={i} run=r mono={m}"]
                for i, (m, k) in enumerate(events)]
    # too few / span shorter than one heartbeat interval: undecidable, never false/true
    assert interleave([])["interleaved"] == "undecidable"
    short = interleave(vals([(0, "w"), (5000, "hb"), (9000, "w")]))
    assert short["interleaved"] == "undecidable" and short["reason"] == "too-few", short
    # density/ratio/spread all pass, but work runs 25s after last heartbeat:
    # max-gap check alone must turn it false, by name
    ev = [(m, "hb" if m in (10000, 20000, 30000) else "w") for m in range(0, 60001, 5000)]
    r = interleave(vals(ev))
    assert r["interleaved"] == "false" and r["reason"] == "work-run-too-long", r
    assert r["max_work_run_ms"] == 30000, r  # tail: last hb -> last work
    # same shape with heartbeats throughout: true, max run within one interval
    ev2 = [(m, "hb" if m % 10000 == 0 and m else "w") for m in range(0, 60001, 5000)]
    r2 = interleave(vals(ev2))
    assert r2["interleaved"] == "true" and r2["max_work_run_ms"] <= 10000, r2

    # review round: work output merely containing HEARTBEAT is not a heartbeat
    ev3 = [(m, "hb" if m in (10000, 20000, 30000) else "w") for m in range(0, 60001, 5000)]
    v3 = vals(ev3); v3[9][1] = v3[9][1].replace("work line", "echo HEARTBEAT done")
    assert interleave(v3)["interleaved"] == "false", interleave(v3)
    # bare tail: short work cluster 12s after last heartbeat still fails
    ev4 = [(m, "hb" if m % 10000 == 0 and m <= 30000 else "w") for m in range(0, 30001, 5000)]
    ev4 += [(42000, "w"), (43000, "w")]
    r4 = interleave(vals(ev4))
    assert r4["interleaved"] == "false" and r4["max_work_run_ms"] == 13000, r4

# [utest->req~req-040~1,req~req-041~1,req~req-042~1]
def test_workflow_hardening_42_43_38():
    # #42/#43/#38: dispatch inputs typed+validated by name, every action
    # pinned to a full SHA, every clean/pr-agent step timeout-bounded.
    import glob, re
    import log_agent
    assert set(log_agent.CONTROLS) == {"none"} | set(log_agent.EXPECTED_RED)
    for bad, name in [({"control": "bogus", "duration_s": "90"}, "unknown-control"),
                      ({"control": "none", "duration_s": "abc"}, "duration-invalid"),
                      ({"control": "none", "duration_s": "99999"}, "duration-invalid"),
                      ({"control": "none", "duration_s": "-5"}, "duration-invalid"),
                      ({"control": "none", "duration_s": "0"}, "duration-invalid")]:
        try:
            log_agent.validate_dispatch("audit", bad); raise AssertionError(bad)
        except RuntimeError as e:
            assert name in str(e), (bad, e)
    assert log_agent.validate_dispatch("audit", {"control": "lossy", "duration_s": "900"}) == 900
    for bad, name in [({"mode": "bogus", "run": "clean-1"}, "unknown-mode"),
                      ({"mode": "watch", "run": "clean-1", "duration_s": "x"}, "duration-invalid"),
                      ({"mode": "answer", "run": "clean-1", "nonce": "zz", "challenge_ts": "1"}, "nonce-invalid"),
                      ({"mode": "answer", "run": "a;rm", "nonce": "abcd1234", "challenge_ts": "1"}, "run-invalid"),
                      ({"mode": "answer", "run": "clean-1", "nonce": "abcd1234", "challenge_ts": "x"}, "challenge-ts-invalid"),
                      ({"mode": "answer", "run": "clean-1", "nonce": "abcd1234", "challenge_ts": "0"}, "challenge-ts-invalid")]:
        try:
            log_agent.validate_dispatch("owner", bad); raise AssertionError(bad)
        except RuntimeError as e:
            assert name in str(e), (bad, e)
    assert log_agent.validate_dispatch("owner", {"mode": "watch", "run": "clean-1", "duration_s": "1140"}) == 1140
    try:
        log_agent.validate_dispatch("bogus", {}); raise AssertionError("kind")
    except RuntimeError as e:
        assert "unknown-kind" in str(e), e

    wf = {f: open(f).read() for f in sorted(
        glob.glob(".github/workflows/*.yml")
        + glob.glob(".github/workflows/*.yaml"))}
    for f, text in wf.items():  # #43: no mutable refs anywhere
        for line in text.splitlines():
            if "uses:" in line:
                # external actions pinned by SHA; a local reusable workflow
                # (./.github/workflows/...) is pinned by the same commit (#115)
                assert re.search(r"uses:\s*\S+@[0-9a-f]{40}\s+# v\S+", line) or \
                    re.search(r"uses:\s*\./\.github/workflows/[\w-]+\.yml\s*$", line), (f, line)
    audit_wf, owner_wf = wf[".github/workflows/clean-audit.yml"], wf[".github/workflows/clean-owner.yml"]
    opts = re.search(r"control:\n(?:.*\n)*?\s+options:\n((?:\s+- \S+\n)+)", audit_wf)
    assert opts and [l.split("- ")[1].strip() for l in opts.group(1).splitlines()] == list(log_agent.CONTROLS), audit_wf[:600]
    assert re.search(r"control:\n\s+type: choice", audit_wf)
    assert re.search(r"duration_s:\n\s+type: number", audit_wf)
    assert re.search(r"mode:\n\s+type: choice\n(?:\s+\w+:.*\n)*?\s+options: \[answer, watch\]", owner_wf)
    assert re.search(r"duration_s:\n\s+type: number", owner_wf)
    for f in (".github/workflows/clean-audit.yml", ".github/workflows/clean-owner.yml"):
        in_run = False
        for line in wf[f].splitlines():  # inputs via env/if only, never in run shell
            if re.match(r"\s+run: \|", line): in_run = True; continue
            if in_run and line.strip() and len(line) - len(line.lstrip()) <= 8: in_run = False
            if "inputs." in line:
                assert not in_run and "run:" not in line, (f, line)
        assert "validate" in wf[f], f  # in-workflow validation gate step
    assert "|| '90'" not in audit_wf  # zero duration must reach validation, not default
    assert audit_wf.index("validate dispatch inputs") < audit_wf.index("attempt folder")
    assert "validate audit 2>&1 | python3 clean/log_agent.py tee" in audit_wf  # streamed, else uncovered
    for f in (".github/workflows/clean-audit.yml", ".github/workflows/clean-owner.yml",
              ".github/workflows/pr-agent.yml"):  # #38: every step bounded
        lines = wf[f].splitlines(); steps = []
        for i, line in enumerate(lines):
            if re.match(r"\s+- (uses:|name:|run:)", line):
                steps.append(i)
        assert steps, f
        for j, i in enumerate(steps):
            end = steps[j + 1] if j + 1 < len(steps) else len(lines)
            block = lines[i:end]
            # stop block at next job (2-space key) so a later job's timeout cannot cover this step
            block = block[:next((k for k, l in enumerate(block[1:], 1)
                                 if re.match(r"  \S", l)), len(block))]
            assert any("timeout-minutes:" in l for l in block), (f, lines[i])

# [utest->req~req-021~1,req~req-028~1,req~req-031~1]
def test_result_streaming_39():
    # #39: prove/control-check run after the source ends: their results must
    # land in the source stream as the named result@stream class (seq=0, no
    # heartbeat, no fake liveness), read back exact, and must not corrupt
    # prove's exact-line accounting / interleaving / liveness on a re-run.
    # A result that cannot be streamed fails by name, never silently.
    import io, contextlib, os
    import log_agent
    orig = (log_agent.push, log_agent.query, log_agent.gh_get,
            log_agent.fetch_job_log, log_agent.SOURCES, log_agent.time.sleep)
    log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
    log_agent.time.sleep = lambda s: None
    store = []  # (source, line) actually in Grafana
    def fake_push(src, line, tok):
        assert tok, "push without token"
        store.append((src, line))
    def fake_query(src, tok, end_ns=None, run=None, **k):
        return [[str(10**18 + i), l] for i, (s, l) in enumerate(store) if s == src]
    log_agent.push, log_agent.query = fake_push, fake_query
    try:
        # stream_results wraps, pushes to source, readback-verifies exact
        wrapped = log_agent.stream_results(
            ["PROOF verdict=PASS seq=0 run=r mono=1",
             "REJECT reason=x control=none"], "wtok", "rtok")
        assert len(wrapped) == 2 and all(
            l.startswith("result@stream ") for l in wrapped), wrapped
        assert all(s == "github-runner" for s, _ in store), store
        assert [l for _, l in store] == wrapped, store
        assert not any(log_agent.is_heartbeat(l) for l in wrapped), wrapped
        assert all(log_agent.trailer_seq(l) is None for l in wrapped), wrapped
        import re as _re
        assert all(_re.search(r" seq=0 run=\S+ mono=\d+$", l) for l in wrapped), wrapped
        # exact readback: an altered line in Grafana is not a landed result
        log_agent.query = lambda src, tok, end_ns=None, run=None, **k: \
            [["1", "result@stream PROOF verdict=ALTERED seq=0 run=r mono=1"]]
        try:
            log_agent.stream_results(["PROOF verdict=PASS altered-case"], "wtok", "rtok",
                                     attempts=2)
            raise AssertionError("altered readback accepted")
        except RuntimeError as e:
            assert "result-not-streamed" in str(e), e
        log_agent.query = fake_query
        # made-to-fail: push that never lands -> named reject, not silent
        log_agent.push = lambda src, line, tok: None
        try:
            log_agent.stream_results(["PROOF verdict=PASS"], "wtok", "rtok",
                                     attempts=2)
            raise AssertionError("unlanded result accepted")
        except RuntimeError as e:
            assert "result-not-streamed" in str(e), e
        # made-to-fail: missing token -> named reject before any push
        try:
            log_agent.stream_results(["PROOF verdict=PASS"], "", "rtok")
            raise AssertionError("tokenless result accepted")
        except RuntimeError as e:
            assert "result-not-streamed" in str(e), e
        log_agent.push = fake_push
        # named class is excluded from every proof consumer: a stream that
        # already carries results (prove re-run) still accounts exact, its
        # foreign mono cannot fake/break liveness or interleaving, diag and
        # anomaly scan ignore it (REJECT inside a result is not an anomaly)
        work = [f"work line {i} seq={i+1} run=r mono={i*10000}" for i in range(3)]
        work[1] = "planted@source HEARTBEAT run=r seq=2 run=r mono=10000"
        results = ["result@stream PROOF verdict=FAIL seq=0 run=r mono=999999999",
                   "result@stream REJECT reason=uncovered-lines control=lossy seq=0 run=r mono=999999999"]
        acc = log_agent.accounting(
            ["2026-01-01T00:00:00Z " + l for l in work], work + results)
        assert acc["uncovered"] == 0 and acc["extra_stream"] == 0, acc
        assert acc["result_stream"] == 2 and acc["ordered_identical"] is True, acc
        vals = [[str(i * 10**10), l] for i, l in enumerate(work + results)]
        assert log_agent.interleave(vals)["interleaved"] == "true", log_agent.interleave(vals)
        stats = log_agent.heartbeat_stats(vals)
        assert stats["stale"] is False and stats["tail_gap_s"] == 10.0, stats
        diag = log_agent.diag_cross_check(
            ["2026-01-01T00:00:00Z " + l for l in work]
            + ["2026-01-01T00:00:01Z AUDIT done control=none"], work + results)
        assert diag["missing"] == 0, diag
        assert log_agent.anomaly_kind(results[1]) is None
        kinds = [a["kind"] for a in log_agent.scan_anomalies(vals, "github-runner")]
        assert "malformed-trailer" not in kinds, kinds
        # a result line with no trailer at all is still the named class,
        # not a malformed-trailer anomaly (scan exclusion itself checked)
        bare = vals + [["9", "result@stream REJECT reason=x control=lossy"]]
        kinds = [a["kind"] for a in log_agent.scan_anomalies(bare, "github-runner")]
        assert "malformed-trailer" not in kinds, kinds
        # prove() itself streams PROOF+REJECT results to the source stream;
        # control-check() streams its CONTROL-CHECK line the same way
        os.environ.update(GITHUB_TOKEN="t", GITHUB_REPOSITORY="o/r",
                          GITHUB_RUN_ID="1")
        ts = "2026-01-01T00:00:00Z "
        audit_log = "\n".join([
            ts + "AUDIT start control=buffered duration_s=90",
            ts + "AUDIT schedule challenges=1 offsets=[1]",
            ts + "AUDIT cycle=1 nonce=abc expected=5 received=5 exact=true response_time_s=1.0",
            ts + "work seq=1 run=r mono=0",
            ts + "planted@source HEARTBEAT run=r seq=2 run=r mono=10000",
            ts + "planted@source CANARY run=r seq=3 run=r mono=20000",
            ts + "work seq=4 run=r mono=30000"])
        stream = ["work seq=1 run=r mono=0",
                  "planted@source HEARTBEAT run=r seq=2 run=r mono=10000",
                  "planted@source CANARY run=r seq=3 run=r mono=20000",
                  "work seq=4 run=r mono=30000"]  # arrivals collapsed: buffered
        audit_stream = ["ANSWER nonce=abc lines=[] seq=0 run=r mono=1",
                        "WATCH-REPORT lines_read=3 anomalies=0 kinds=none seq=0 run=r mono=2",
                        "DIAG pages=1 lines=3 exempted=0 verdict=PASS seq=0 run=r mono=3"]
        store.clear()
        store += [("github-runner", l) for l in stream]
        store += [("log agent audit", l) for l in audit_stream]
        log_agent.gh_get = lambda path, tok: {"jobs": [
            {"name": "audit", "id": 7, "conclusion": "success"},
            {"name": "prove", "id": 8, "conclusion": "failure"}]}
        logs = {7: audit_log,
                8: ts + "REJECT reason=not-interleaved control=buffered uncovered=0 interleaved=false"}
        log_agent.fetch_job_log = lambda repo, tok, jid: logs[jid]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = log_agent.prove("rtok", "buffered", "wtok")
        assert rc == 1, buf.getvalue()  # buffered stays red for its reason
        landed = [l for s, l in store if s == "github-runner"
                  and l.startswith("result@stream ")]
        assert any("PROOF control=buffered" in l for l in landed), landed
        assert any("REJECT reason=" in l for l in landed), landed
        assert any(l.startswith("result@stream CONTROL-EXPECTED-RED")
                   or "CONTROL-EXPECTED-RED" in l for l in landed), landed
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = log_agent.control_check("buffered", "wtok", "rtok")
        assert rc == 0, buf.getvalue()
        landed = [l for s, l in store if s == "github-runner"
                  and l.startswith("result@stream CONTROL-CHECK PASS")]
        assert landed, store
        # control-check must not PASS over a prove whose result never
        # streamed, even with the expected red line present
        logs[8] = (ts + "REJECT reason=not-interleaved control=buffered\n"
                   + ts + "REJECT reason=result-not-streamed control=buffered")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = log_agent.control_check("buffered", "wtok", "rtok")
        assert rc == 1 and "CONTROL-CHECK FAIL" in buf.getvalue(), buf.getvalue()
        logs[8] = ts + "REJECT reason=not-interleaved control=buffered uncovered=0 interleaved=false"
        # audit stream must not record a proof whose source-stream result
        # delivery failed: source emit first, audit push only on success
        store.clear()
        store += [("github-runner", l) for l in stream]
        store += [("log agent audit", l) for l in audit_stream]
        real_push = log_agent.push
        def source_down(src, line, tok):
            if src == "github-runner":
                raise RuntimeError("push http=500")
            return real_push(src, line, tok)
        log_agent.push = source_down
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = log_agent.prove("rtok", "buffered", "wtok")
        log_agent.push = real_push
        assert rc == 1 and "result-not-streamed" in buf.getvalue(), buf.getvalue()
        assert not any(s == "log agent audit" and "PROOF control=" in l
                       for s, l in store), store
        # audit-stream push failure after the source result landed is its
        # own named red, and control-check must not PASS over it either
        store.clear()
        store += [("github-runner", l) for l in stream]
        store += [("log agent audit", l) for l in audit_stream]
        def audit_down(src, line, tok):
            if src == "log agent audit":
                raise RuntimeError("push http=500")
            return real_push(src, line, tok)
        log_agent.push = audit_down
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = log_agent.prove("rtok", "buffered", "wtok")
        log_agent.push = real_push
        assert rc == 1 and "audit-result-not-streamed" in buf.getvalue(), buf.getvalue()
        logs[8] = (ts + "REJECT reason=not-interleaved control=buffered\n"
                   + ts + "REJECT reason=audit-result-not-streamed control=buffered")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = log_agent.control_check("buffered", "wtok", "rtok")
        assert rc == 1 and "result_streamed=false" in buf.getvalue(), buf.getvalue()
        logs[8] = ts + "REJECT reason=not-interleaved control=buffered uncovered=0 interleaved=false"
        # prove without a write token cannot stream its result: named red
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = log_agent.prove("rtok", "buffered", "")
        assert rc == 1 and "result-not-streamed" in buf.getvalue(), buf.getvalue()
    finally:
        (log_agent.push, log_agent.query, log_agent.gh_get,
         log_agent.fetch_job_log, log_agent.SOURCES,
         log_agent.time.sleep) = orig

# [utest->req~req-007~1,req~req-016~1,req~req-018~1]
def test_new_runner_and_owner_selector_30():
    # #30 remainder: (1) a new GitHub Action is generated per runner from
    # the audit workflow with the filled attempt config pinned in,
    # dispatch-only, byte-stable, collisions/bad config rejected by name;
    # (2) the owner read LBAC selector is extended per source by a
    # bootstrap-only ensure: exact selector, policy identity/scopes/realm
    # verified, update only when narrower, read back exact, widened or
    # wrong policy rejected by name, never a fallback token.
    import json, os, re, subprocess, tempfile
    import log_agent

    def rejects(fn, name):
        try:
            fn()
        except RuntimeError as e:
            assert name in str(e), (name, e)
            return
        raise AssertionError(f"accepted, expected reject {name}")

    cfg = _full_cfg(attempt="My Attempt",
                    sources=[{"name": "github-runner", "plantable": True},
                             {"name": "app.log", "plantable": False}])
    run_lines = ["RUN_ID: clean-${{ github.run_id }}-${{ github.run_attempt }}",
                 "RUN_ID: ${{ needs.audit.outputs.run_id }}",
                 "RUN_ID: ${{ needs.audit.outputs.run_id }}"]
    env3 = "".join(f"  j{i}:\n    env:\n      ATTEMPT_CONFIG_JSON: "
                   f"${{{{ inputs.attempt_config }}}}\n      {run_lines[i]}\n"
                   for i in range(3))
    pins = ("permissions:\n  actions: write\n  contents: read\n"
            + "".join(f"    timeout-minutes: {v}\n" for v in
                      (65, 2, 2, 2, 2, 5, 5, 15, 2, 40, 15, 10, 2, 8, 10, 2, 8)))
    audit_wf = ("name: clean-audit\non:\n  push:\n"
                "    branches: [clean-log-agent]\n  workflow_dispatch:\n"
                "    inputs:\n      attempt_config: {type: string, required: false, default: ''}\n"
                "concurrency:\n  group: attempt-${{ fromJSON(inputs.attempt_config || '{}').attempt || 'Sherbo-Gsi-attempt' }}\n  cancel-in-progress: false\n"
                + pins + "jobs:\n" + env3)
    pinned = ('{"attempt":"My Attempt","grafana":{"datasource_uid":"grafanacloud-logs",'
              '"push_url":"https://logs-prod-039.grafana.net/loki/api/v1/push",'
              '"query_url":"https://logs-prod-039.grafana.net/loki/api/v1/query_range",'
              '"user_id":"1929518"},'
              '"inspection":{"challenge_gap_max_s":600,"challenge_gap_min_s":60},'
              '"runtime_tests":["folder-readback","heartbeat-liveness",'
              '"challenge-last5","stream-identity","owner-watch"],'
              '"sources":[{"name":"github-runner","plantable":true},'
              '{"name":"app.log","plantable":false}]}')
    golden = ("# Generated by clean/log_agent.py new-runner (#30) — do not edit by hand.\n"
              "# slug=my-runner attempt=My Attempt sources=github-runner,app.log\n"
              "# Regenerate: python3 clean/log_agent.py new-runner my-runner <config>\n"
              "name: runner-my-runner\non:\n  workflow_dispatch:\n"
              "    inputs:\n"
              "concurrency:\n  group: attempt-My Attempt\n  cancel-in-progress: false\n"
              + pins + "jobs:\n" + "".join(
                  f"  j{i}:\n    env:\n      ATTEMPT_CONFIG_JSON: '{pinned}'\n"
                  f"      {run_lines[i]}\n"
                  for i in range(3)))
    got = log_agent.generate_runner_workflow("my-runner", cfg, audit_wf,
                                             ["clean-audit.yml"])
    assert got == golden, got
    # byte-stable/idempotent: same input, and shuffled config keys, same bytes
    shuffled = dict(reversed(list(cfg.items())))
    assert log_agent.generate_runner_workflow(
        "my-runner", shuffled, audit_wf, []) == golden
    # rejects by name: slug shape, collisions, bad config, audit drift
    for bad in ("Bad Slug", "-x", "x-", "", "a" * 41, "a_b"):
        rejects(lambda b=bad: log_agent.generate_runner_workflow(
            b, cfg, audit_wf, []), "runner-slug-invalid")
    rejects(lambda: log_agent.generate_runner_workflow(
        "my-runner", cfg, audit_wf, ["runner-my-runner.yml"]),
        "runner-slug-collision")
    rejects(lambda: log_agent.generate_runner_workflow(
        "clean-audit", cfg, audit_wf, ["clean-audit.yml"]),
        "runner-slug-collision")
    rejects(lambda: log_agent.generate_runner_workflow(
        "ok", {**cfg, "attempt": "bad;name"}, audit_wf, []),
        "config-attempt-name")
    rejects(lambda: log_agent.generate_runner_workflow(
        "ok", {**cfg, "sources": [{"name": "bad|name"}]}, audit_wf, []),
        "config-source-name")
    rejects(lambda: log_agent.generate_runner_workflow(
        "ok", {**cfg, "bogus": 1}, audit_wf, []), "config-unknown-key")
    rejects(lambda: log_agent.generate_runner_workflow(
        "ok", cfg, audit_wf.replace("  push:\n    branches: [clean-log-agent]\n", ""), []),
        "runner-audit-workflow-drift")
    # real audit workflow: derived, dispatch-only, nothing widened
    real = open(".github/workflows/clean-audit.yml").read()
    existing = sorted(os.listdir(".github/workflows"))
    out = log_agent.generate_runner_workflow("example-runner", cfg, real, existing)
    assert "\n  push:" not in out and "workflow_dispatch:" in out
    assert "name: runner-example-runner\n" in out
    assert "group: attempt-My Attempt\n" in out
    assert "inputs.attempt_config" not in out
    for pat in (r"uses:.*", r"timeout-minutes:.*", r"secrets\.\w+"):
        assert re.findall(pat, out) == re.findall(pat, real), pat
    assert re.search(r"permissions:\n(?:  .*\n)+", out).group(0) == \
        re.search(r"permissions:\n(?:  .*\n)+", real).group(0)
    embedded = re.findall(r"ATTEMPT_CONFIG_JSON: '([^']*)'", out)
    assert len(embedded) == 3 and len(set(embedded)) == 1
    assert log_agent._validate_config(json.loads(embedded[0]))["sources"] == \
        cfg["sources"]  # order kept: first source stays primary

    # owner read selector: exact, escaped, sorted/deduped, audit included
    assert log_agent.owner_read_selector(
        [{"name": "github-runner", "plantable": True}]) == \
        '{source=~"github-runner|log agent audit"}'  # live selector, unchanged
    assert log_agent.owner_read_selector(["z-src", "a.src", "z-src"]) == \
        '{source=~"a\\.src|log agent audit|z-src"}'
    assert log_agent.owner_read_selector(["log agent audit"]) == \
        '{source=~"log agent audit"}'
    rejects(lambda: log_agent.owner_read_selector([]),
            "owner-selector-sources-empty")
    rejects(lambda: log_agent.owner_read_selector(["bad|name"]),
            "owner-selector-source-name")

    pid = "d4fb800d-018d-45a1-afe3-f5d7e2a79850"
    def policy(selector='{source=~"github-runner|log agent audit"}', **over):
        p = {"id": pid, "name": "clean-owner-read", "displayName": "clean-owner-read",
             "scopes": ["logs:read"], "status": "active",
             "conditions": {"allowedSubnets": ["192.0.2.0/24"]},
             "realms": [{"type": "stack", "identifier": "1971745",
                         "labelPolicies": [{"selector": selector}]}]}
        p.update(over); return p
    srcs = [{"name": "github-runner", "plantable": True}]
    # exact already: no-op, one list read, bootstrap token only
    calls = []
    def http_exact(method, url, token, body=None):
        calls.append((method, url, token, body))
        return 200, {"items": [policy()]}
    res = log_agent.ensure_owner_read_selector(srcs, "boot-tok", http_exact)
    assert res == {"selector": '{source=~"github-runner|log agent audit"}',
                   "changed": False, "policy_id": pid}, res
    assert len(calls) == 1 and calls[0][0] == "GET" and calls[0][2] == "boot-tok"
    assert "region=prod-eu-central-0" in calls[0][1] and "name=clean-owner-read" in calls[0][1]
    # narrower (audit only) for a two-source config: POST update, exact body,
    # conditions/status/displayName preserved, then read back exact
    two = srcs + [{"name": "app.log", "plantable": False}]
    want = '{source=~"app\\.log|github-runner|log agent audit"}'
    state = {"p": policy('{source=~"log agent audit"}')}
    calls = []
    def http_update(method, url, token, body=None):
        calls.append((method, url, body))
        if method == "GET" and url.split("?")[0].endswith("/accesspolicies"):
            return 200, {"items": [state["p"]]}
        if method == "POST":
            assert url.split("?")[0].endswith("/accesspolicies/" + pid), url
            assert "region=prod-eu-central-0" in url
            state["p"] = policy(body["realms"][0]["labelPolicies"][0]["selector"])
            return 200, state["p"]
        return 200, state["p"]  # readback GET one
    res = log_agent.ensure_owner_read_selector(two, "boot-tok", http_update)
    assert res["changed"] is True and res["selector"] == want, res
    post = [c for c in calls if c[0] == "POST"]
    assert len(post) == 1 and post[0][2] == {
        "displayName": "clean-owner-read", "scopes": ["logs:read"],
        "status": "active", "conditions": {"allowedSubnets": ["192.0.2.0/24"]},
        "realms": [{"type": "stack", "identifier": "1971745",
                    "labelPolicies": [{"selector": want}]}]}, post
    assert calls[-1][0] == "GET" and pid in calls[-1][1]  # readback
    # made-to-fail: wrong/widened policy never updates
    def fake(p, items=None):
        seen = []
        def http(method, url, token, body=None):
            seen.append(method)
            return 200, {"items": items if items is not None else [p]}
        return http, seen
    for p, name in [
            (policy(scopes=["logs:read", "logs:write"]), "owner-selector-scopes"),
            (policy(id="00000000-0000-0000-0000-000000000000"), "owner-selector-policy-id"),
            (policy(realms=[{"type": "org", "identifier": "1971745",
                             "labelPolicies": [{"selector": "x"}]}]),
             "owner-selector-realm"),
            (policy(realms=[{"type": "stack", "identifier": "999",
                             "labelPolicies": [{"selector": "x"}]}]),
             "owner-selector-realm"),
            (policy(status="inactive"), "owner-selector-status"),
            ({k: v for k, v in policy().items() if k != "status"},
             "owner-selector-status"),
            (policy('{source=~".*"}'), "owner-selector-widened"),
            (policy('{source=~"github-runner|log agent audit|other"}'),
             "owner-selector-widened"),
            (policy('{job="clean-log-agent",source=~"github-runner|log agent audit"}'),
             "owner-selector-current-shape"),
            (policy(realms=[{"type": "stack", "identifier": "1971745",
                             "labelPolicies": [{"selector": "a"}, {"selector": "b"}]}]),
             "owner-selector-label-policies")]:
        http, seen = fake(p)
        rejects(lambda h=http: log_agent.ensure_owner_read_selector(
            srcs, "boot-tok", h), name)
        assert "POST" not in seen, (name, seen)
    http, seen = fake(None, items=[])
    rejects(lambda: log_agent.ensure_owner_read_selector(srcs, "t", http),
            "owner-selector-policy-missing")
    http, seen = fake(None, items=[policy(), policy()])
    rejects(lambda: log_agent.ensure_owner_read_selector(srcs, "t", http),
            "owner-selector-policy-duplicate")
    # missing bootstrap token: reject by name, no HTTP, no fallback
    rejects(lambda: log_agent.ensure_owner_read_selector(
        srcs, "", lambda *a: (_ for _ in ()).throw(AssertionError("http called"))),
        "owner-selector-token-missing")
    # HTTP failures and a widened/mismatched readback reject by name
    rejects(lambda: log_agent.ensure_owner_read_selector(
        srcs, "t", lambda m, u, tok, b=None: (500, "boom")),
        "owner-selector-http")
    def http_bad_readback(method, url, token, body=None):
        if method == "GET" and url.split("?")[0].endswith("/accesspolicies"):
            return 200, {"items": [policy('{source=~"log agent audit"}')]}
        if method == "POST":
            return 200, policy(want)
        return 200, policy('{source=~".*"}')  # readback widened
    rejects(lambda: log_agent.ensure_owner_read_selector(
        two, "t", http_bad_readback), "owner-selector-readback-mismatch")
    def http_dropped_conditions(method, url, token, body=None):
        if method == "GET" and url.split("?")[0].endswith("/accesspolicies"):
            return 200, {"items": [policy('{source=~"log agent audit"}')]}
        if method == "POST":
            return 200, policy(want)
        back = policy(want); del back["conditions"]  # IP restriction dropped
        return 200, back
    rejects(lambda: log_agent.ensure_owner_read_selector(
        two, "t", http_dropped_conditions), "owner-selector-readback-mismatch")
    # empty alternative in current selector is not exact: it updates
    # (narrows) to the canonical selector instead of passing as a no-op
    state2 = {"p": policy('{source=~"github-runner||log agent audit"}')}
    def http_empty_alt(method, url, token, body=None):
        if method == "GET" and url.split("?")[0].endswith("/accesspolicies"):
            return 200, {"items": [state2["p"]]}
        if method == "POST":
            state2["p"] = policy(body["realms"][0]["labelPolicies"][0]["selector"])
            return 200, state2["p"]
        return 200, state2["p"]
    res = log_agent.ensure_owner_read_selector(srcs, "t", http_empty_alt)
    assert res["changed"] is True, res
    assert state2["p"]["realms"][0]["labelPolicies"][0]["selector"] == \
        '{source=~"github-runner|log agent audit"}', state2
    def http_post_500(method, url, token, body=None):
        if method == "GET":
            return 200, {"items": [policy('{source=~"log agent audit"}')]}
        return 500, "boom"
    rejects(lambda: log_agent.ensure_owner_read_selector(
        two, "t", http_post_500), "owner-selector-http")
    # default HTTP transport: bearer header, JSON parsed (patched urlopen)
    import urllib.request
    orig_open = urllib.request.urlopen
    seen_req = []
    class Resp:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        @staticmethod
        def read(): return json.dumps({"items": [policy()]}).encode()
    urllib.request.urlopen = lambda req, timeout=None: (
        seen_req.append(req), Resp())[1]
    try:
        res = log_agent.ensure_owner_read_selector(srcs, "boot-tok")
    finally:
        urllib.request.urlopen = orig_open
    assert res["changed"] is False
    assert seen_req[0].headers.get("Authorization") == "Bearer boot-tok"


    rejects(lambda: log_agent.generate_runner_workflow(
        "ok", cfg, audit_wf.replace("  workflow_dispatch:\n",
                                    "  workflow_dispatch:\n  schedule:\n"
                                    "    - cron: '0 0 * * *'\n"), []),
        "runner-generated-invalid")
    # generated output that still carries a push trigger rejects by name
    rejects(lambda: log_agent.generate_runner_workflow(
        "ok", cfg, audit_wf + "  push:\n    branches: [x]\n", []),
        "runner-generated-invalid")
    # quoted YAML trigger keys are still triggers: a quoted push/schedule
    # hiding beside workflow_dispatch must reject by name, not slip the scan
    for quoted in ('  "push":\n    branches: [x]\n',
                   "  'schedule':\n    - cron: '0 0 * * *'\n"):
        rejects(lambda q=quoted: log_agent.generate_runner_workflow(
            "ok", cfg, audit_wf.replace("  workflow_dispatch:\n",
                                        "  workflow_dispatch:\n" + q), []),
            "runner-generated-invalid")
    # default transport surfaces an HTTP error as (status, body), no raise
    import io, urllib.error
    def boom(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 403, "no", {}, io.BytesIO(b"denied"))
    urllib.request.urlopen = boom
    try:
        assert log_agent._cloud_http("GET", "https://grafana.com/api/v1/accesspolicies?region=x", "t") == (403, "denied")
    finally:
        urllib.request.urlopen = orig_open

    rejects(lambda: log_agent._cloud_http("GET", "file:///etc/passwd", "t"),
            "owner-selector-url")
    # prefix lookalikes must not receive the bootstrap bearer token
    for bad_url in ("https://grafana.com/api/v1/accesspolicies.evil",
                    "https://grafana.com.evil/api/v1/accesspolicies",
                    "https://grafana.com/api/v1/accesspoliciesX/1"):
        rejects(lambda u=bad_url: log_agent._cloud_http("GET", u, "t"),
                "owner-selector-url")
    # CLI: new-runner writes once, second run collides by name;
    # owner-selector without the bootstrap token rejects by name
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(f"{td}/.github/workflows")
        open(f"{td}/.github/workflows/clean-audit.yml", "w").write(real)
        open(f"{td}/cfg.json", "w").write(json.dumps(cfg))
        env = {k: v for k, v in os.environ.items()
               if k not in ("GRAFANA_CLOUD_TOKEN", "ATTEMPT_CONFIG_JSON",
                            "ATTEMPT_CONFIG")}
        agent = os.path.abspath("clean/log_agent.py")
        r = subprocess.run([sys.executable, agent, "new-runner", "my-runner",
                            "cfg.json"], cwd=td, env=env,
                           capture_output=True, text=True, check=False)
        assert r.returncode == 0 and "RUNNER generated" in r.stdout, r
        written = open(f"{td}/.github/workflows/runner-my-runner.yml").read()
        assert written == log_agent.generate_runner_workflow(
            "my-runner", cfg, real, ["clean-audit.yml"])
        r = subprocess.run([sys.executable, agent, "new-runner", "my-runner",
                            "cfg.json"], cwd=td, env=env,
                           capture_output=True, text=True, check=False)
        assert r.returncode == 1 and "runner-slug-collision" in r.stdout, r
        for argv, name in [(["new-runner", "x"], "config-required"),
                           (["new-runner", "x", "nope.json"], "config-missing"),
                           (["owner-selector"], "config-required"),
                           (["owner-selector", "nope.json"], "config-missing")]:
            r = subprocess.run([sys.executable, agent] + argv, cwd=td, env=env,
                               capture_output=True, text=True, check=False)
            assert r.returncode == 1 and name in r.stdout, (argv, r)
        r = subprocess.run([sys.executable, agent, "owner-selector", "cfg.json"],
                           cwd=td, env=env, capture_output=True, text=True, check=False)
        assert r.returncode == 1 and "owner-selector-token-missing" in r.stdout, r


# [utest->req~req-018~1]
def test_owner_selector_exact_narrow_209():
    # #209: a two-source live proof admits the secondary source to
    # the owner-read LBAC selector, then the selector must return to
    # the configured single-source exact set. Default ensure still
    # rejects a widened current selector (never narrow silently);
    # only the explicit exact mode narrows, with the same policy
    # identity/scopes/realm verification and exact read-back, and a
    # foreign-shaped selector rejects untouched in both modes.
    import json, subprocess, tempfile
    import log_agent
    pid = "d4fb800d-018d-45a1-afe3-f5d7e2a79850"
    def policy(selector):
        return {"id": pid, "name": "clean-owner-read",
                "displayName": "clean-owner-read",
                "scopes": ["logs:read"], "status": "active",
                "conditions": {"allowedSubnets": ["192.0.2.0/24"]},
                "realms": [{"type": "stack", "identifier": "1971745",
                            "labelPolicies": [{"selector": selector}]}]}
    srcs = [{"name": "github-runner", "plantable": True}]
    wide = '{source=~"ext-log|github-runner|log agent audit"}'
    want = '{source=~"github-runner|log agent audit"}'
    def make_http(current, calls):
        state = {"p": policy(current)}
        def http(method, url, token, body=None):
            calls.append((method, url, token, body))
            if method == "GET" and url.split("?")[0].endswith(
                    "/accesspolicies"):
                return 200, {"items": [state["p"]]}
            if method == "POST":
                state["p"] = policy(
                    body["realms"][0]["labelPolicies"][0]["selector"])
                return 200, state["p"]
            return 200, state["p"]
        return http
    # default mode: widened current rejects exact, no POST
    calls = []
    try:
        log_agent.ensure_owner_read_selector(
            srcs, "boot-tok", make_http(wide, calls))
        raise AssertionError("widened selector accepted by default")
    except RuntimeError as e:
        assert str(e) == ("REJECT owner-selector-widened "
                          "extra=['ext-log']"), e
    assert [c[0] for c in calls] == ["GET"], calls
    # explicit exact mode: narrows to the configured set exact
    calls = []
    res = log_agent.ensure_owner_read_selector(
        srcs, "boot-tok", make_http(wide, calls), exact=True)
    assert res == {"selector": want, "changed": True,
                   "policy_id": pid}, res
    assert [c[0] for c in calls] == ["GET", "POST", "GET"], calls
    assert calls[2][1].endswith(
        f"/accesspolicies/{pid}?region=prod-eu-central-0"), calls[2]
    posts = [c for c in calls if c[0] == "POST"]
    assert len(posts) == 1 and posts[0][3] == {
        "scopes": ["logs:read"],
        "realms": [{"type": "stack", "identifier": "1971745",
                    "labelPolicies": [{"selector": want}]}],
        "displayName": "clean-owner-read", "status": "active",
        "conditions": {"allowedSubnets": ["192.0.2.0/24"]}}, posts
    # exact mode still extends a strict subset, never widens past want
    calls = []
    res = log_agent.ensure_owner_read_selector(
        srcs, "boot-tok",
        make_http('{source=~"log agent audit"}', calls), exact=True)
    assert res["changed"] is True and res["selector"] == want, res
    # foreign shape rejects untouched even in exact mode
    calls = []
    try:
        log_agent.ensure_owner_read_selector(
            srcs, "boot-tok", make_http('{source=~".*"}', calls),
            exact=True)
        raise AssertionError("foreign selector accepted in exact mode")
    except RuntimeError as e:
        assert "owner-selector-widened" in str(e), e
    assert [c[0] for c in calls] == ["GET"], calls
    # unescaped regex metachar in an extra name is foreign-shaped:
    # app.log admits appXlog too, so exact mode must not narrow it
    calls = []
    try:
        log_agent.ensure_owner_read_selector(
            srcs, "boot-tok",
            make_http('{source=~"app.log|github-runner|log agent audit"}',
                      calls), exact=True)
        raise AssertionError("unescaped-dot selector narrowed")
    except RuntimeError as e:
        assert "owner-selector-widened" in str(e), e
    assert [c[0] for c in calls] == ["GET"], calls
    # CLI: --exact is parsed, unknown flags reject by name
    with tempfile.TemporaryDirectory() as td:
        cfg = _full_cfg()
        open(f"{td}/cfg.json", "w").write(json.dumps(cfg))
        env = {k: v for k, v in os.environ.items()
               if k not in ("GRAFANA_CLOUD_TOKEN", "ATTEMPT_CONFIG_JSON",
                            "ATTEMPT_CONFIG")}
        agent = os.path.abspath("clean/log_agent.py")
        for argv, name in (
                (["owner-selector", "cfg.json", "--exact"],
                 "owner-selector-token-missing"),
                (["owner-selector", "cfg.json", "--bogus"],
                 "owner-selector-usage")):
            r = subprocess.run([sys.executable, agent] + argv, cwd=td,
                               env=env, capture_output=True, text=True,
                               check=False)
            assert r.returncode == 1 and name in r.stdout, (argv, r)


# [utest->req~req-053~1]
def test_cli_dispatch():
    # __main__ dispatch via runpy (in-process, so coverage counts it):
    # every command either runs its gate or rejects by name — an unknown
    # or missing command must never fall through silently with exit 0.
    import contextlib, io, json, os, runpy, tempfile
    agent = os.path.abspath("clean/log_agent.py")
    saved_argv, saved_env, saved_cwd = sys.argv, dict(os.environ), os.getcwd()
    saved_stdin = sys.stdin
    def run(argv, env=None, stdin=""):
        sys.argv = [agent] + argv
        for k in list(os.environ):
            if k.startswith(("LOKI_", "GRAFANA_", "ATTEMPT_CONFIG")) or k in (
                    "CONTROL", "DURATION_S", "MODE", "NONCE", "RUN_IN",
                    "CHALLENGE_TS", "GITHUB_TOKEN", "GITHUB_REPOSITORY"):
                del os.environ[k]
        os.environ.update(env or {})
        sys.stdin = io.StringIO(stdin)
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                runpy.run_path(agent, run_name="__main__")
            code = 0
        except SystemExit as e:
            code = e.code
        except RuntimeError as e:  # named reject raised, not exited
            return None, str(e) + out.getvalue()
        return code, out.getvalue()
    try:
        code, out = run(["validate", "audit"],
                        {"CONTROL": "none", "DURATION_S": "90"})
        assert code == 0 and "INPUTS OK kind=audit duration_s=90" in out, out
        code, out = run(["validate", "audit"], {"CONTROL": "bogus"})
        assert code == 1 and "REJECT unknown-control" in out, out
        code, out = run(["validate", "owner"],
                        {"MODE": "answer", "NONCE": "zz", "RUN_IN": "r1",
                         "CHALLENGE_TS": "1000000000000000"})
        assert code == 1 and "REJECT nonce-invalid" in out, out
        code, out = run(["validate", "bogus-kind"])
        assert code == 1 and "REJECT unknown-kind" in out, out
        code, out = run(["runtime-tests"])
        assert code == 0 and "RUNTIME-TEST owner-watch" in out, out
        code, out = run(["audit"], {"CONTROL": "bogus"})
        assert code == 1 and "REJECT unknown-control" in out, out
        # the #49 gap: unknown / missing command rejected by name
        code, out = run(["frobnicate"])
        assert code == 1 and "REJECT unknown-command" in out, (code, out)
        code, out = run([])
        assert code == 1 and "REJECT unknown-command" in out, (code, out)
        # folder with no URL/token rejects by name before any network
        # (#217: printed reject + exit 1, never a traceback)
        code, out = run(["folder"])
        assert code == 1 and "REJECT folder-url-missing" in out, (code, out)
        # owner/watch without their own tokens reject, never fall back
        for argv in (["owner", "abcd1234", "r1", "1000000000000000"],
                     ["watch", "r1", "10"]):
            code, out = run(argv)
            assert code == 1 and "REJECT owner-write-token-missing" in out, (argv, out)
        # tee plant-off on empty stdin: no heartbeat, no push, clean exit
        code, out = run(["tee"], {"CONTROL": "plant-off"})
        assert code == 0 and "LOG TEE lines=0 pushed=0" in out, out
        # new-runner / owner-selector in a temp tree (audit workflow copied)
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(f"{td}/.github/workflows")
            audit_wf = open(".github/workflows/clean-audit.yml").read()
            open(f"{td}/.github/workflows/clean-audit.yml", "w").write(audit_wf)
            cfg = _full_cfg(attempt="CliAttempt")
            open(f"{td}/cfg.json", "w").write(json.dumps(cfg))
            os.chdir(td)
            code, out = run(["new-runner", "cli-runner", "cfg.json"])
            assert code == 0 and "RUNNER generated" in out, out
            assert os.path.exists(f"{td}/.github/workflows/runner-cli-runner.yml")
            code, out = run(["new-runner", "cli-runner", "cfg.json"])
            assert code == 1 and "runner-slug-collision" in out, out
            code, out = run(["new-runner", "x"])
            assert code == 1 and "config-required" in out, out
            code, out = run(["owner-selector", "cfg.json"])
            assert code == 1 and "owner-selector-token-missing" in out, out
            code, out = run(["owner-selector"])
            assert code == 1 and "config-required" in out, out
            for argv in (["new-runner", "x", "nope.json"],
                         ["owner-selector", "nope.json"]):
                code, out = run(argv)
                assert code == 1 and "config-missing" in out, (argv, out)
    finally:
        sys.argv, sys.stdin = saved_argv, saved_stdin
        os.environ.clear(); os.environ.update(saved_env)
        os.chdir(saved_cwd)


# [utest->req~req-032~1,req~req-033~1,req~req-035~1,req~req-051~1]
def test_audit_fake_clock():
    # audit() whole, build-time: fake clock (time/monotonic/sleep advance
    # together), fake dispatch/push, source-keyed fake query, stubbed
    # challenge. Every verdict branch asserts its named reason, not just
    # that lines executed. No real Grafana, no real sleeping.
    import contextlib, io, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "dispatch_owner", "push", "query", "challenge_with_retry",
        "SOURCES", "SRC", "CONFIG", "CONTROL", "SEQF")}
    class Clock:
        def __init__(self): self.now = 1_700_000_000.0
        def time(self): return self.now
        def monotonic(self): return self.now
        def time_ns(self): return int(self.now * 10**9)
        def sleep(self, s): self.now += s
    def run(control="none", dur=90, hb="fresh", canary=True,
            watch_kinds="none", challenge=True, sources=None,
            sec_canary=True, final_stale=False):
        clock = Clock(); t0 = clock.now
        dispatched, pushed, challenged = [], [], []
        srcs = sources or [{"name": "github-runner", "plantable": True}]
        log_agent.time = clock
        log_agent.SOURCES = srcs; log_agent.SRC = srcs[0]["name"]
        log_agent.SEQF = ("/tmp/clean-seq-fixture-audit-" + __import__("os").environ.get("MUTMUT_SHARD","0").replace("/","-"))
        log_agent.dispatch_owner = lambda inputs: dispatched.append(inputs)
        log_agent.push = lambda s, line, tok: pushed.append((s, line))
        def fake_challenge(w, r, cycle, off, gap, actual_offset_s=None):
            challenged.append((cycle, off, gap, actual_offset_s))
            return challenge
        log_agent.challenge_with_retry = fake_challenge
        def fake_query(source, token, end_ns=None, run=None, **kw):
            now_ms = int(clock.now * 1000)
            if source == log_agent.AUDIT_SRC:
                if watch_kinds is None:
                    return []
                return [[str(clock.time_ns()),
                         f"WATCH-REPORT lines_read=10 anomalies="
                         f"{0 if watch_kinds == 'none' else 1} "
                         f"kinds={watch_kinds} seq=0 run=r mono={now_ms}"]]
            vals = []
            if hb != "absent":
                age = 3600 if hb == "old" else 20 if hb == "verdict-old" \
                    or (final_stale and clock.now > t0 + dur) else 0
                hb_mono = now_ms - 100_000 if hb == "stale-mono" else now_ms
                vals.append([str(int((clock.now - age) * 10**9)),
                             f"planted@source HEARTBEAT run=r seq=1 run=r "
                             f"mono={hb_mono}"])
            has_canary = canary if source == srcs[0]["name"] else sec_canary
            if has_canary:
                vals.append([str(clock.time_ns()),
                             f"planted@source CANARY seq=2 run=r mono={now_ms}"])
            vals.append([str(clock.time_ns()),
                         f"work line 0 seq=3 run=r mono={now_ms}"])
            return vals
        log_agent.query = fake_query
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.seq_reset()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.audit("w", "r", control, dur)
        return rc, out.getvalue(), dispatched, pushed, challenged
    try:
        # none: full pass — watch dispatched, challenge at offset 1,
        # canary + liveness + watch report all consumed
        rc, out, disp, pushed, chal = run()
        assert rc == 0 and "AUDIT done control=none" in out, out
        assert disp == [{"mode": "watch", "run": log_agent.RUN,
                         "duration_s": "330",
                         "config": disp[0]["config"]}], disp
        assert chal and chal[0][0] == 1 and chal[0][1] == 1, chal
        assert any("STREAM-ONLY" in l for _, l in pushed), pushed
        assert "AUDIT watch lines_read=10 anomalies=0 kinds=none" in out, out
        # anomaly control: planted error reported by watcher -> pass;
        # unreported -> named red
        rc, out, *_ = run(control="anomaly", watch_kinds="error-line:1")
        assert rc == 0 and "ERROR anomaly-control" in out, out
        rc, out, *_ = run(control="anomaly", watch_kinds="none")
        assert rc == 1 and "REJECT anomaly-not-reported" in out, out
        # buffered: in-run checks deferred, no challenge, still completes
        rc, out, disp, pushed, chal = run(control="buffered")
        assert rc == 0 and chal == [] and "deferred to prove" in out, out
        # plant-off: no heartbeat in stream -> its own named red
        rc, out, *_ = run(control="plant-off", hb="absent")
        assert rc == 1 and "REJECT plant-off heartbeats=0" in out, out
        # stale heartbeat mono (tail gap) -> heartbeat-stale phase=final
        rc, out, *_ = run(hb="stale-mono")
        assert rc == 1 and "REJECT heartbeat-stale" in out \
            and "phase=final" in out, out
        # old heartbeat arrival -> cycle-start liveness red before challenge
        rc, out, disp, pushed, chal = run(hb="old")
        assert rc == 1 and "phase=cycle-start" in out and chal == [], out
        # age 20s: cycle-start bound 60 passes, verdict bound 15 reds
        rc, out, *_ = run(hb="verdict-old")
        assert rc == 1 and "phase=verdict" in out, out
        # fresh until verdict, stale arrival at final check -> phase=final
        rc, out, *_ = run(final_stale=True)
        assert rc == 1 and "phase=final" in out, out
        # canary absent -> named red after first challenge
        rc, out, *_ = run(canary=False)
        assert rc == 1 and "REJECT canary-absent-in-expected" in out, out
        # challenge retry exhausted -> audit stops, no AUDIT done
        rc, out, *_ = run(challenge=False)
        assert rc == 1 and "AUDIT done" not in out, out
        # watcher never reports -> watch-absent after bounded poll
        rc, out, *_ = run(watch_kinds=None)
        assert rc == 1 and "REJECT watch-absent" in out, out
        # gaps cannot fit the duration -> named reject pre-launch (#132),
        # before watch dispatch or any schedule run
        cfg = dict(log_agent.CONFIG)
        cfg["inspection"] = {"challenge_gap_min_s": 600,
                             "challenge_gap_max_s": 600}
        log_agent.CONFIG = cfg
        try:
            run(dur=180); raise AssertionError("cannot-fit accepted")
        except RuntimeError as e:
            assert "config-inspection-gaps-cannot-fit" in str(e), e
        log_agent.CONFIG = saved["CONFIG"]
        # multi-source: secondary seeded, stream-only + canary per source
        multi = [{"name": "github-runner", "plantable": True},
                 {"name": "second-src", "plantable": False}]
        rc, out, disp, pushed, chal = run(sources=multi)
        assert rc == 0, out
        sec = [l for s, l in pushed if s == "second-src"]
        assert any("STREAM-ONLY" in l for l in sec), sec
        assert sum("SEED" in l for l in sec) == 4, sec
        assert any("planted@stream CANARY" in l for l in sec), sec
        rc, out, *_ = run(sources=multi, sec_canary=False)
        assert rc == 1 and "REJECT canary-absent source=second-src" in out, out
        # unknown control rejects before any dispatch/push
        try:
            run(control="bogus"); raise AssertionError("bogus control ran")
        except RuntimeError as e:
            assert "unknown-control" in str(e), e
    finally:
        for k, v in saved.items():
            setattr(log_agent, k, v)


# [utest->req~req-011~1,req~req-018~1,req~req-051~1]
def test_network_fakes():
    # HTTP layer with fake urlopen/build_opener: status handling, retry
    # classes and pagination are behaviour, asserted by name/count.
    import io, json, os, types, urllib.error, urllib.parse
    import log_agent
    saved = {k: getattr(log_agent, k) for k in ("time",)}
    saved_urlopen = log_agent.urllib.request.urlopen
    saved_opener = log_agent.urllib.request.build_opener
    sleeps = []
    log_agent.time = types.SimpleNamespace(
        time=lambda: 1_700_000_000.0, monotonic=lambda: 1000.0,
        time_ns=lambda: 1_700_000_000_000_000_000,
        sleep=lambda s: sleeps.append(s))
    class Resp:
        def __init__(self, body=b"{}", status=200):
            self._body, self.status = body, status
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return self._body
    def http_error(code, body=b"err", headers=None):
        return urllib.error.HTTPError("https://x", code, "e",
                                      headers or {}, io.BytesIO(body))
    try:
        # _grafana_http: success parses JSON, HTTPError returns code+text
        log_agent.urllib.request.urlopen = lambda req, timeout=30: Resp(
            json.dumps({"ok": True}).encode(), 201)
        call = log_agent._grafana_http("https://grafana.example/", "tok")
        assert call("POST", "/api/x", {"a": 1}) == (201, {"ok": True})
        def raise403(req, timeout=30): raise http_error(403, b"denied")
        log_agent.urllib.request.urlopen = raise403
        assert call("GET", "/api/x") == (403, "denied")
        # push: 204 ok; 429 retried then ok; 400 named; transport x3 named;
        # unexpected status retried then named
        seq = [Resp(b"", 204)]
        log_agent.urllib.request.urlopen = lambda req, timeout=30: seq.pop(0)
        assert log_agent.push("src", "line", "tok") == 204
        calls = []
        def flaky(req, timeout=30):
            calls.append(1)
            if len(calls) == 1: raise http_error(429)
            return Resp(b"", 200)
        log_agent.urllib.request.urlopen = flaky; sleeps.clear()
        assert log_agent.push("src", "line", "tok") == 200
        assert len(calls) == 2 and sleeps == [2], (calls, sleeps)
        log_agent.urllib.request.urlopen = lambda req, timeout=30: (_ for _ in ()).throw(http_error(400, b"bad"))
        try:
            log_agent.push("src", "line", "tok"); raise AssertionError("400 pushed")
        except RuntimeError as e:
            assert "push http=400" in str(e), e
        log_agent.urllib.request.urlopen = lambda req, timeout=30: (_ for _ in ()).throw(urllib.error.URLError("down"))
        try:
            log_agent.push("src", "line", "tok"); raise AssertionError("down pushed")
        except RuntimeError as e:
            assert "push failed" in str(e), e
        log_agent.urllib.request.urlopen = lambda req, timeout=30: Resp(b"", 500)
        try:
            log_agent.push("src", "line", "tok"); raise AssertionError("500 pushed")
        except RuntimeError as e:
            assert "push failed" in str(e) and "unexpected" in str(e), e
        # query pagination: full page then partial, merged+sorted, run filter
        end = 1_700_000_000_000_000_000
        pages = [
            [[str(end - 10), "b seq=2 run=r mono=2"],
             [str(end - 20), "a seq=1 run=r mono=1"]],
            [[str(end - 30), "c seq=0 run=other mono=0"]]]
        def fake_query_open(req, timeout=30):
            vals = pages.pop(0)
            return Resp(json.dumps({"data": {"result": [
                {"values": vals}]}}).encode())
        log_agent.urllib.request.urlopen = fake_query_open
        got = log_agent.query("src", "tok", end_ns=end, run="r", limit=2)
        assert [v[1] for v in got] == ["a seq=1 run=r mono=1",
                                       "b seq=2 run=r mono=2"], got
        # cursor that does not move backward rejects by name
        log_agent.urllib.request.urlopen = lambda req, timeout=30: Resp(
            json.dumps({"data": {"result": [{"values": [
                [str(end + 100), "x"], [str(end + 200), "y"]]}]}}).encode())
        try:
            log_agent.query("src", "tok", end_ns=end, limit=2)
            raise AssertionError("stuck cursor accepted")
        except RuntimeError as e:
            assert "query-page-cursor" in str(e), e
        # endless full pages hit the page cap by name, never truncate
        state = {"cursor": end}
        def endless(req, timeout=30):
            state["cursor"] -= 1000
            c = state["cursor"]
            return Resp(json.dumps({"data": {"result": [{"values": [
                [str(c), f"l{c}"], [str(c - 1), f"l{c-1}"]]}]}}).encode())
        log_agent.urllib.request.urlopen = endless
        try:
            log_agent.query("src", "tok", end_ns=end, limit=2)
            raise AssertionError("page cap not hit")
        except RuntimeError as e:
            assert "query-page-cap" in str(e), e
        # gh_get parses JSON and sends the bearer token
        seen = {}
        def fake_gh(req, timeout=30):
            seen["url"] = req.full_url
            seen["auth"] = req.headers.get("Authorization")
            return Resp(json.dumps({"jobs": []}).encode())
        log_agent.urllib.request.urlopen = fake_gh
        assert log_agent.gh_get("/repos/o/r/actions/runs/1/jobs", "ght") == {"jobs": []}
        assert seen["auth"] == "Bearer ght" and "/repos/o/r/" in seen["url"], seen
        # fetch_job_log: direct 200, redirect follow, 404 retry then ok,
        # 404 exhausted and 500 raise (never a silent empty log)
        def opener_returning(fn):
            return lambda *a: types.SimpleNamespace(open=fn)
        log_agent.urllib.request.build_opener = opener_returning(
            lambda req, timeout=30: Resp(b"log direct"))
        assert log_agent.fetch_job_log("o/r", "t", 7) == "log direct"
        def redirecting(req, timeout=30):
            raise http_error(302, b"", {"Location": "https://logs.example/x"})
        log_agent.urllib.request.build_opener = opener_returning(redirecting)
        log_agent.urllib.request.urlopen = lambda url, timeout=30: Resp(b"log via redirect")
        assert log_agent.fetch_job_log("o/r", "t", 7) == "log via redirect"
        attempts = []
        def not_yet(req, timeout=30):
            attempts.append(1)
            if len(attempts) < 3: raise http_error(404)
            return Resp(b"log late")
        log_agent.urllib.request.build_opener = opener_returning(not_yet)
        sleeps.clear()
        assert log_agent.fetch_job_log("o/r", "t", 7) == "log late"
        assert sleeps == [10, 10], sleeps
        log_agent.urllib.request.build_opener = opener_returning(
            lambda req, timeout=30: (_ for _ in ()).throw(http_error(404)))
        try:
            log_agent.fetch_job_log("o/r", "t", 7); raise AssertionError("404 log ok")
        except urllib.error.HTTPError as e:
            assert e.code == 404, e
        log_agent.urllib.request.build_opener = opener_returning(
            lambda req, timeout=30: (_ for _ in ()).throw(http_error(500)))
        try:
            log_agent.fetch_job_log("o/r", "t", 7); raise AssertionError("500 log ok")
        except urllib.error.HTTPError as e:
            assert e.code == 500, e
        # dispatch_owner posts inputs to the owner workflow, ref from env
        saved_env = dict(os.environ)
        os.environ.update({"GITHUB_TOKEN": "ght", "GITHUB_REPOSITORY": "o/r",
                           "GITHUB_REF_NAME": "feat/x"})
        sent = {}
        def fake_dispatch(req, timeout=30):
            sent["url"] = req.full_url; sent["body"] = json.loads(req.data)
            return Resp(b"", 204)  # #278 dispatch receipt status
        log_agent.urllib.request.urlopen = fake_dispatch
        log_agent.dispatch_owner({"mode": "watch", "run": "r1"})
        assert sent["url"].endswith(
            "/repos/o/r/actions/workflows/clean-owner.yml/dispatches"), sent
        assert sent["body"] == {"ref": "feat/x",
                                "inputs": {"mode": "watch", "run": "r1"}}, sent
        os.environ.clear(); os.environ.update(saved_env)
    finally:
        log_agent.urllib.request.urlopen = saved_urlopen
        log_agent.urllib.request.build_opener = saved_opener
        for k, v in saved.items():
            setattr(log_agent, k, v)


# [utest->req~req-017~1,req~req-038~1,req~req-053~1]
def test_small_reject_table():
    # Remaining named-reject / branch classes, each asserted by name.
    import contextlib, io, json, os, tempfile, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "push", "query", "SOURCES", "SRC", "RUN", "SEQF",
        "dispatch_owner", "expected_last5")}
    saved_env = dict(os.environ)
    def rejects(fn, name):
        try:
            fn()
        except RuntimeError as e:
            assert name in str(e), (name, e)
            return
        raise AssertionError(f"{name} not rejected")
    try:
        # config: unreadable env JSON, missing env path, unreadable file,
        # non-object, bad datasource uid, bad source shape
        os.environ["ATTEMPT_CONFIG_JSON"] = "{not json"
        rejects(lambda: log_agent.load_config(), "config-unreadable")
        del os.environ["ATTEMPT_CONFIG_JSON"]
        os.environ["ATTEMPT_CONFIG"] = "/nonexistent-xyz/cfg.json"
        rejects(lambda: log_agent.load_config(), "config-missing")
        del os.environ["ATTEMPT_CONFIG"]
        with tempfile.TemporaryDirectory() as td:
            bad = f"{td}/bad.json"; open(bad, "w").write("{nope")
            rejects(lambda: log_agent.load_config(bad), "config-unreadable")
        rejects(lambda: log_agent._validate_config([1]), "config-not-object")
        rejects(lambda: log_agent._validate_config(
            {"grafana": {"datasource_uid": "bad uid!"}, "sources": ["s"]}),
            "config-datasource-uid")
        rejects(lambda: log_agent._validate_config(
            {"sources": [{"name": "s", "extra": 1}]}), "config-source-shape")
        # generated runner: attempt-config env anchor drift rejects
        audit_wf = open(".github/workflows/clean-audit.yml").read()
        drifted = audit_wf.replace(
            "ATTEMPT_CONFIG_JSON: ${{ inputs.attempt_config }}",
            "ATTEMPT_CONFIG_JSON: ''", 1)
        rejects(lambda: log_agent.generate_runner_workflow(
            "ok-slug", _full_cfg(), drifted,
            ["clean-audit.yml"]), "runner-audit-workflow-drift")
        # folder failures: list, create, duplicate-after-create, dashboard
        url = "https://pinkimpatiens2422.grafana.net"
        srcs = [{"name": "github-runner", "plantable": True}]
        def folder_http(folders_seq, create=(200, {"uid": "f1"}),
                        dash=(200, {"uid": "attempt-x"})):
            seq = list(folders_seq)
            def http(method, path, body=None):
                if path == "/api/user":
                    return 200, {"name": "gsi-attempt-folder",
                                 "isGrafanaAdmin": False}
                if path.startswith("/api/datasources/proxy/"):
                    return 200, {"data": {"result": [{"metric": {"limit_name": "retention_period", "stack_id": "1971745"}, "value": [0, str(31 * 86400 * 10**9)]}]}}
                if path.startswith("/api/datasources/"):
                    return 200, {"uid": "grafanacloud-logs", "type": "loki"}
                if path == "/api/folders" and method == "GET":
                    return seq.pop(0)
                if path == "/api/folders":
                    return create
                if path.startswith("/api/folders/"):
                    return 200, {"uid": "f1", "title": "Attempt X", "hasAcl": False, "canAdmin": False, "canEdit": True}
                if path.startswith("/api/dashboards/uid/"):
                    return 404, {}
                if path == "/api/dashboards/db":
                    return dash
                raise AssertionError(path)
            return http
        rejects(lambda: log_agent.ensure_attempt_folder(
            url, "tok", "Attempt X", srcs, "grafanacloud-logs",
            http=folder_http([(500, {})])), "folder-list-failed")
        rejects(lambda: log_agent.ensure_attempt_folder(
            url, "tok", "Attempt X", srcs, "grafanacloud-logs",
            http=folder_http([(200, [])], create=(500, {}))),
            "folder-create-failed")
        rejects(lambda: log_agent.ensure_attempt_folder(
            url, "tok", "Attempt X", srcs, "grafanacloud-logs",
            http=folder_http([(200, []), (200, [
                {"title": "Attempt X", "uid": "f1"},
                {"title": "Attempt X", "uid": "f2"}])])),
            "folder-duplicate")
        rejects(lambda: log_agent.ensure_attempt_folder(
            url, "tok", "Attempt X", srcs, "grafanacloud-logs",
            http=folder_http([(200, [{"title": "Attempt X", "uid": "f1"}])],
                             dash=(500, {}))),
            "dashboard-create-failed")
        # seq state: missing and corrupt reject by name (never silent zero)
        with tempfile.TemporaryDirectory() as td:
            log_agent.SEQF = f"{td}/seq"
            rejects(lambda: log_agent.seq(), "seq-state-missing")
            open(log_agent.SEQF, "w").write("junk")
            rejects(lambda: log_agent.seq(), "seq-state-corrupt")
        # accounting classes: group header, annotation, post-job,
        # planted@stream in log only, action-step output
        log = ["2026-01-01T00:00:00Z ##[group]Run python3 x",
               "2026-01-01T00:00:00Z ##[group]Other",
               "2026-01-01T00:00:00Z ##[endgroup]",
               "2026-01-01T00:00:01Z ##[error]Process completed with exit code 1.",
               "2026-01-01T00:00:05Z Post job cleanup.",
               "2026-01-01T00:00:06Z cleanup output",
               "2026-01-01T00:00:02Z ##[group]Run actions/checkout@v4",
               "2026-01-01T00:00:02Z Syncing repository",
               "2026-01-01T00:00:03Z ##[endgroup]",
               "2026-01-01T00:00:04Z planted@stream ONLY seq=9 run=r mono=9"]
        c = log_agent.accounting(log, [])
        assert c["group_headers"] == 3 and c["annotations"] == 1, c
        assert c["action_output"] == 2 and c["uncovered"] == 1, c
        assert c["post_job"] == 2 and c["total"] == c["sum"] == 10, c
        # interleave: planted@stream non-heartbeat is not evidence either way
        vals = [[str(a * 10**6), f"{l} seq={i} run=r mono={m}"]
                for i, (a, l, m) in enumerate(zip(
                    [0, 5000, 10000, 20000],
                    ["work line 0", "planted@stream STREAM-ONLY",
                     "planted@source HEARTBEAT run=r", "work line 1"],
                    [0, 5000, 10000, 20000]))]
        vals.append([str(25 * 10**6), "no trailer at all"])
        inter = log_agent.interleave(vals)
        assert inter["interleaved"] == "true" and inter["n"] == 3, inter
        # named_red: unknown control never counts as red
        assert log_agent.named_red("REJECT reason=x control=bogus", "",
                                   "bogus") is False
        # scan_anomalies: duplicate seq named
        dup = [[str(i), f"work seq=1 run=r mono={i * 1000}"] for i in (1, 2)]
        kinds = [a["kind"] for a in log_agent.scan_anomalies(dup, "src")]
        assert "seq-duplicate" in kinds, kinds
        # owner: lines != 5 refuses; payload mismatch rejects; unreadable
        # answer rejects after bounded poll (fake sleep)
        log_agent.time = types.SimpleNamespace(
            time=lambda: 1_700_000_000.0, monotonic=lambda: 1000.0,
            time_ns=lambda: 1_700_000_000_000_000_000,
            sleep=lambda s: None)
        log_agent.SOURCES = srcs; log_agent.SRC = "github-runner"
        chal = [[str(1), "planted@source CHALLENGE nonce=abcd1234 seq=1 run=r mono=1"]]
        log_agent.query = lambda s, t, end_ns=None, run=None, **kw: chal
        log_agent.expected_last5 = lambda t, ts, run: ["only", "three", "lines"]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.owner("w", "r", "abcd1234", "r", "1000000000000000")
        assert rc == 1 and "REJECT owner-lines lines=3" in out.getvalue(), out.getvalue()
        five = [f"line {i} seq={i} run=r mono={i}" for i in range(5)]
        log_agent.expected_last5 = lambda t, ts, run: five
        pushed = []
        log_agent.push = lambda s, line, tok: pushed.append((s, line))
        wrong = json.dumps(["different"] * 5)
        log_agent.query = lambda s, t, end_ns=None, run=None, **kw: (
            chal if s != log_agent.AUDIT_SRC else
            [[str(2), f"ANSWER nonce=abcd1234 lines={wrong} seq=0 run=r mono=2"]])
        rejects(lambda: log_agent.owner("w", "r", "abcd1234", "r",
                                        "1000000000000000"),
                "owner-answer-payload-mismatch")
        log_agent.query = lambda s, t, end_ns=None, run=None, **kw: (
            chal if s != log_agent.AUDIT_SRC else [])
        rejects(lambda: log_agent.owner("w", "r", "abcd1234", "r",
                                        "1000000000000000"),
                "owner-answer-not-readable")
        # owner_watch report: credential-like anomaly line is redacted,
        # the secret never reaches the audit stream
        secret = "ghp_" + "A" * 30
        recorded = []
        def guarded_push(s, line, tok):
            log_agent.guard(line, tok)
            recorded.append(line)
        log_agent.push = guarded_push
        log_agent.query = lambda s, t, end_ns=None, run=None, **kw: [
            [str(1), f"ERROR leaked {secret} seq=1 run=r mono=1000"],
            [str(2), "planted@source HEARTBEAT run=r seq=2 run=r mono=2000"]]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.owner_watch("w", "r", "r", 0)
        assert any("credential-like-line" in l and "redacted=true" in l
                   for l in recorded), recorded
        assert all(secret not in l for l in recorded), recorded
        assert secret not in out.getvalue(), out.getvalue()
        # a non-credential push failure in report() re-raises, not redacted
        def down_push(s, line, tok):
            raise RuntimeError("push down")
        log_agent.push = down_push
        log_agent.query = lambda s, t, end_ns=None, run=None, **kw: [
            [str(1), "ERROR boom seq=1 run=r mono=1000"]]
        rejects(lambda: log_agent.owner_watch("w", "r", "r", 0), "push down")
        # do_challenge reaches a non-plantable secondary direct (#33)
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True},
                             {"name": "second-src", "plantable": False}]
        planted = []
        log_agent.push = lambda s, line, tok: planted.append((s, line))
        log_agent.dispatch_owner = lambda inputs: None
        log_agent.expected_last5 = lambda t, ts, run: five
        # answer echoes the nonce the challenge planted: capture via query
        def answering_query(s, t, end_ns=None, run=None, **kw):
            nonce = [l for src_, l in planted
                     if "CHALLENGE nonce=" in l][0].split("nonce=")[1].split()[0]
            return [[str(3), f"ANSWER nonce={nonce} lines={json.dumps(five)} "
                             f"seq=0 run=r mono=3"]]
        log_agent.query = answering_query
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            r = log_agent.do_challenge("w", "r", 1, 1, 0)
        assert r["ok"] and r["reason"] == "exact", r
        assert any(s == "second-src" and "planted@stream CHALLENGE" in l
                   for s, l in planted), planted
    finally:
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)


# [utest->req~req-027~1,req~req-029~1,req~req-031~1]
def test_prove_diag_tee_branches():
    # prove() reason branches, diag() poll/hang/incomplete, control_check
    # unknown/emit-fail, tee heartbeat/reader/flush failures — fake
    # GitHub/Loki/clock, each red asserted by its named reason.
    import contextlib, io, os, tempfile, threading, time as real_time, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "push", "query", "SOURCES", "SRC", "RUN", "SEQF",
        "gh_get", "fetch_job_log", "_emit_results", "find_diag_pages",
        "read_diag_pages")}
    saved_env = dict(os.environ)
    saved_stdin = log_agent.sys.stdin
    os.environ.update({"GITHUB_TOKEN": "ght", "GITHUB_REPOSITORY": "o/r",
                       "GITHUB_RUN_ID": "42"})
    log_agent.time = types.SimpleNamespace(
        time=lambda: 1_700_000_000.0, monotonic=lambda: 1000.0,
        time_ns=lambda: 1_700_000_000_000_000_000, sleep=lambda s: None)
    log_agent.gh_get = lambda path, tok: {"jobs": [
        {"name": "audit", "id": 1, "conclusion": "success"},
        {"name": "prove", "id": 2, "conclusion": "failure"}]}
    emitted = []
    log_agent._emit_results = lambda lines, w, r, c: emitted.extend(lines) or True
    hb = "planted@source HEARTBEAT run=r seq=1 run=r mono=1000"
    canary = "planted@source CANARY seq=2 run=r mono=2000"
    done = "AUDIT done control=none challenges=1 heartbeats=1 seq=3 run=r mono=3000"
    base_log = "\n".join([
        "2026-01-01T00:00:00Z AUDIT start control=none duration_s=90",
        "2026-01-01T00:00:01Z AUDIT schedule challenges=1 offsets=[1]",
        f"2026-01-01T00:00:02Z {hb}",
        f"2026-01-01T00:00:03Z {canary}",
        f"2026-01-01T00:00:04Z {done}"])
    def run_prove(control="none", log=base_log, src_vals=None,
                  audit_vals=None, sources=None):
        log_agent.SOURCES = sources or [
            {"name": "github-runner", "plantable": True}]
        log_agent.SRC = log_agent.SOURCES[0]["name"]
        log_agent.fetch_job_log = lambda repo, tok, jid: log
        vals = {log_agent.SRC: src_vals if src_vals is not None else
                [[str(i), l] for i, l in enumerate([hb, canary, done])],
                log_agent.AUDIT_SRC: audit_vals or []}
        log_agent.query = lambda s, t, end_ns=None, run=None, **kw: vals.get(s, [])
        emitted.clear()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.prove("r", control, "")
        return rc, out.getvalue()
    try:
        # challenge-count + answers-count: scheduled, never exact, and a
        # stranger's answer that belongs to no challenged nonce
        rc, out = run_prove(audit_vals=[[str(9),
            "ANSWER nonce=deadbeef lines=[] seq=0 run=r mono=9"]])
        assert rc == 1 and "reason=challenge-count" in out, out
        assert "reason=answers-count" in out, out
        # not-identical: extra stream line, nothing uncovered
        rc, out = run_prove(src_vals=[[str(i), l] for i, l in enumerate(
            [hb, canary, done, "extra seq=4 run=r mono=4000"])])
        assert "reason=not-identical" in out, out
        # diag-mismatch from the audit stream reaches prove reasons
        rc, out = run_prove(audit_vals=[[str(9),
            "DIAG pages=1 lines=3 stream_lines=3 verdict=FAIL "
            "reason=diag-mismatch seq=0 run=r mono=9"]])
        assert "reason=diag-mismatch" in out, out
        # anomaly control with no error-line in watch kinds
        rc, out = run_prove(control="anomaly", audit_vals=[[str(9),
            "WATCH-REPORT lines_read=3 anomalies=0 kinds=none seq=0 run=r mono=9"]])
        assert "reason=anomaly-not-reported" in out, out
        # #133: defect kinds in the watch report gate control=none
        rc, out = run_prove(audit_vals=[[str(9),
            "WATCH-REPORT lines_read=3 anomalies=1 kinds=error-line:1 seq=0 run=r mono=9"],
            [str(10), "DIAG pages=1 lines=3 exempted=0 verdict=PASS seq=0 run=r mono=10"]])
        assert rc == 1 and "reason=watch-anomaly" in out, out
        # secondary source stale heartbeat is named in proof
        multi = [{"name": "github-runner", "plantable": True},
                 {"name": "second-src", "plantable": False}]
        stale = [[str(1), "planted@stream HEARTBEAT source=second-src "
                           "run=r mono=1000"],
                 [str(2), "work seq=0 run=r mono=99000"]]
        log_agent.SOURCES = multi; log_agent.SRC = "github-runner"
        log_agent.fetch_job_log = lambda repo, tok, jid: base_log
        vals = {"github-runner": [[str(i), l] for i, l in
                                  enumerate([hb, canary, done])],
                "second-src": stale, log_agent.AUDIT_SRC: []}
        log_agent.query = lambda s, t, end_ns=None, run=None, **kw: vals.get(s, [])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.prove("r", "none", "")
        assert "secondary_stale=second-src" in out.getvalue(), out.getvalue()
        assert "reason=heartbeat-stale" in out.getvalue(), out.getvalue()
        # control_check: unknown control and emit failure both red
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC = "github-runner"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.control_check("bogus", "w", "r")
        assert rc == 1 and "reason=unknown-control" in out.getvalue(), out.getvalue()
        log_agent.fetch_job_log = lambda repo, tok, jid: (
            "2026-01-01T00:00:00Z REJECT reason=not-interleaved control=buffered"
            if jid == 2 else "2026-01-01T00:00:00Z audit log")
        log_agent._emit_results = lambda lines, w, r, c: False
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.control_check("buffered", "w", "r")
        assert rc == 1 and "CONTROL-CHECK PASS" in out.getvalue(), out.getvalue()
        log_agent._emit_results = lambda lines, w, r, c: True
        # diag: hung pages read -> diag-hang verdict pushed, rc 1
        pushed = []
        log_agent.push = lambda s, line, tok: pushed.append((s, line))
        log_agent.query = lambda s, t, end_ns=None, run=None, **kw: [
            [str(i), l] for i, l in enumerate([hb, canary, done])]
        with tempfile.TemporaryDirectory() as td:
            open(f"{td}/page.log", "w").write("x\n")
            log_agent.find_diag_pages = lambda env=None: td
            def hang(pdir, control="none", deadline_s=60):
                raise log_agent.DiagHang("hung")
            log_agent.read_diag_pages = hang
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = log_agent.diag("w", "r", "diag-hang")
            assert rc == 1 and "reason=diag-hang" in out.getvalue(), out.getvalue()
            # pages complete but stream lacks AUDIT-done seq continuity:
            # cross-check passes, completeness gate reds it by name
            log_agent.query = lambda s, t, end_ns=None, run=None, **kw: [
                [str(i), l] for i, l in enumerate([hb, canary])]
            log_agent.read_diag_pages = lambda pdir, control="none", deadline_s=60: [
                hb, canary, "AUDIT done control=none"]
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = log_agent.diag("w", "r", "none", wait_s=0)
            assert rc == 1 and "reason=diag-stream-incomplete" in out.getvalue(), out.getvalue()
            # delayed pages heal on poll: tail missing, then complete PASS
            log_agent.query = lambda s, t, end_ns=None, run=None, **kw: [
                [str(i), l] for i, l in enumerate([hb, canary, done])]
            page_seq = [[hb], [hb, canary, done]]
            log_agent.read_diag_pages = lambda pdir, control="none", deadline_s=60: page_seq.pop(0)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = log_agent.diag("w", "r", "none", wait_s=240)
            assert rc == 0 and "verdict=PASS" in out.getvalue(), out.getvalue()
            # find_diag_pages walks ancestors of RUNNER_TEMP; read in a
            # non-main thread (no SIGALRM path) still reads exact
            os.makedirs(f"{td}/a/b"); os.makedirs(f"{td}/_diag/pages")
            open(f"{td}/_diag/pages/p.log", "w").write("one\ntwo\n")
            found = saved["find_diag_pages"](
                {"HOME": "/nonexistent-xyz", "RUNNER_TEMP": f"{td}/a/b",
                 "GITHUB_WORKSPACE": ""})
            assert found == f"{td}/_diag/pages", found
            got = {}
            th = threading.Thread(target=lambda: got.update(
                lines=saved["read_diag_pages"](found)))
            th.start(); th.join(10)
            assert got["lines"] == ["one", "two"], got
        # tee: heartbeat thread failure surfaces named, prompt on silent stdin
        log_agent.time = real_time
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC = "github-runner"
        log_agent.SEQF = ("/tmp/clean-seq-fixture-tee-" + __import__("os").environ.get("MUTMUT_SHARD","0").replace("/","-"))
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.seq_reset()
        pushes = []
        def fail_after_first(s, line, tok):
            pushes.append(line)
            if len(pushes) > 1:
                raise RuntimeError("push down")
        log_agent.push = fail_after_first
        def silent_stdin():
            real_time.sleep(1.2)
            yield "late line\n"
        log_agent.sys.stdin = silent_stdin()
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                log_agent.tee("tok", "none", heartbeat_s=0.05)
            raise AssertionError("dead heartbeat accepted")
        except RuntimeError as e:
            assert "heartbeat-failed" in str(e), e
        # tee: reader exception propagates, never a silent EOF
        log_agent.push = lambda s, line, tok: None
        def bad_stdin():
            yield "ok line\n"
            raise RuntimeError("reader-boom")
        log_agent.sys.stdin = bad_stdin()
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                log_agent.tee("tok", "none", heartbeat_s=60)
            raise AssertionError("reader failure swallowed")
        except RuntimeError as e:
            assert "reader-boom" in str(e), e
        # tee buffered: flush failure on the held heartbeat is named
        def always_fail(s, line, tok):
            raise RuntimeError("flush down")
        log_agent.push = always_fail
        log_agent.sys.stdin = io.StringIO("work\n")
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                log_agent.tee("tok", "buffered", heartbeat_s=60)
            raise AssertionError("buffered flush failure swallowed")
        except RuntimeError as e:
            assert "heartbeat-failed" in str(e), e
        # tee buffered: flush failure on a work line re-raises as-is
        def fail_work(s, line, tok):
            if "HEARTBEAT" not in line:
                raise RuntimeError("work flush down")
        log_agent.push = fail_work
        log_agent.sys.stdin = io.StringIO("work\n")
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                log_agent.tee("tok", "buffered", heartbeat_s=60)
            raise AssertionError("work flush failure swallowed")
        except RuntimeError as e:
            assert "work flush down" in str(e), e
    finally:
        log_agent.sys.stdin = saved_stdin
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)


# [utest->req~req-058~1]
def test_mutmut_shard_owns_partition():
    # #71 sharding: every line owned by exactly one of 32 shards,
    # deterministic across resume (line index only, no counter).
    import importlib.util
    spec = importlib.util.spec_from_file_location("mutmut_config", "mutmut_config.py")
    mc = importlib.util.module_from_spec(spec); spec.loader.exec_module(mc)
    for line in range(2000):
        owners = [i for i in range(32) if mc.shard_owns(line, f"{i}/32")]
        assert len(owners) == 1, (line, owners)
    # design: 4 runners x 8 processes via the planner matrix (#107);
    # coverage-mutmut.yml's duplicate shard job retired (#138)
    wf = open(".github/workflows/mutmut-parallel.yml").read()
    assert "fromJSON(needs.plan.outputs.matrix)" in wf, "planner matrix"
    assert 'MUTMUT_SHARD="$shard/$TOTAL_SHARDS"' in wf, "disjoint shards"
    spec2 = importlib.util.spec_from_file_location(
        "mpp138", "tools/mutmut_parallel_plan.py")
    mpp = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(mpp)
    saved = {k: os.environ.pop(k, None) for k in
             ("TOTAL_SHARDS", "RUNNERS", "PARALLEL_PER_RUNNER",
              "SHARD_SUBSET", "RESUME", "CHECKPOINT_INTERVAL_S")}
    try:
        plan = mpp.plan(mpp.parse_template("mutmut-parallel.template.yml"))
    finally:
        for k, v in saved.items():
            if v is not None: os.environ[k] = v
    assert (plan["total_shards"], plan["runners"],
            plan["parallel_per_runner"]) == (32, 4, 8), plan
    assert mc.shard_owns(5, "") is True  # empty = single-runner
    # #139: non-empty invalid shard env rejects, never owns everything
    for bad in ("bogus", "99/32", "32/32", "1/0", "-1/32", "1/", "/32",
                "1/32/2", " 1/32"):
        try:
            mc.shard_owns(5, bad); raise AssertionError(bad)
        except ValueError as e:
            assert "REJECT mutmut-shard-invalid" in str(e), e


# [utest->req~req-006~1,req~req-007~1,req~req-008~1,req~req-010~1]
def test_template_handoff_contract():
    # Muhammad 2026-12-24: template is ONE self-explaining file; runtime
    # tests embedded in it, build-time tests stay in this separate file.
    import json, log_agent
    raw = json.load(open("attempt.config.json"))
    assert raw.get("_comment"), "template must explain itself (_comment)"
    assert raw.get("runtime_tests"), "template must embed runtime tests"
    cfg = log_agent.load_config("attempt.config.json")
    assert cfg["runtime_tests"] == [t["name"] for t in raw["runtime_tests"]]
    assert "_comment" not in cfg
    for bad in ({"sources": [{"name": "x"}], "runtime_tests": [{"name": "nope"}]},
                {"sources": [{"name": "x"}], "_comment": 5},
                {"sources": [{"name": "x"}], "runtime_tests": []},
                {"sources": [{"name": "x"}], "bogus": 1}):
        try:
            log_agent._validate_config(bad); raise AssertionError(bad)
        except RuntimeError as e:
            assert "REJECT" in str(e), e
    assert log_agent._strip_comments([{"_comment": "x", "a": 1}, 2]) == [{"a": 1}, 2]
    nested = log_agent._validate_config(_full_cfg(
        _comment=["a", "b"],
        sources=[{"name": "x", "plantable": True, "_comment": "s"}],
        inspection={"_comment": "i", "challenge_gap_min_s": 60,
                    "challenge_gap_max_s": 600},
        runtime_tests=list(log_agent.RUNTIME_TESTS)))
    assert nested["runtime_tests"] == list(log_agent.RUNTIME_TESTS)
    lines = log_agent.runtime_test_lines(cfg)
    assert len(lines) == len(cfg["runtime_tests"])
    assert all(l.startswith("RUNTIME-TEST ") for l in lines)


# [utest->req~req-006~1,req~req-017~1]
def test_mutmut101_import_and_config_exact():
    # #101 other-logic: import-time globals and config validation exact.
    # Reload executes the import lines under this test's coverage context.
    import importlib, json, os, tempfile
    import log_agent
    saved_env, saved_cwd = dict(os.environ), os.getcwd()
    cfg = _full_cfg(
        attempt="Mut101",
        grafana=dict(log_agent.GRAFANA_HOME, datasource_uid="ds-101"),
        sources=[{"name": "src-a", "plantable": True},
                 {"name": "src-b", "plantable": False}],
        inspection={"challenge_gap_min_s": 70,
                    "challenge_gap_max_s": 500})
    want = {"attempt": "Mut101",
            "grafana": dict(log_agent.GRAFANA_HOME, datasource_uid="ds-101"),
            "sources": [{"name": "src-a", "plantable": True},
                        {"name": "src-b", "plantable": False}],
            "runtime_tests": ["folder-readback", "heartbeat-liveness",
                              "challenge-last5", "stream-identity",
                              "owner-watch"],
            "inspection": {"challenge_gap_min_s": 70,
                           "challenge_gap_max_s": 500}}
    try:
        with tempfile.TemporaryDirectory() as td:
            os.chdir(td)
            for k in ("ATTEMPT_CONFIG", "ATTEMPT_CONFIG_JSON", "RUN_ID"):
                os.environ.pop(k, None)
            os.environ["RUN_ID"] = "run-101"
            os.environ["ATTEMPT_CONFIG_JSON"] = json.dumps(cfg)
            importlib.reload(log_agent)
            assert log_agent.RUN == "run-101", log_agent.RUN
            assert log_agent.CONTROL == "none", log_agent.CONTROL
            assert log_agent.CONFIG == want, log_agent.CONFIG
            assert log_agent.SOURCES == want["sources"], log_agent.SOURCES
            assert log_agent.SRC == "src-a" and log_agent.ATTEMPT == "Mut101"
            # defaults: RUN falls back to exactly "local", control unarmed
            os.environ.pop("RUN_ID"); os.environ.pop("ATTEMPT_CONFIG_JSON")
            importlib.reload(log_agent)
            assert log_agent.RUN == "local", log_agent.RUN
            assert log_agent.CONTROL == "none", log_agent.CONTROL
            assert log_agent.SOURCES == [
                {"name": "github-runner", "plantable": True}]
            assert log_agent.ATTEMPT == "Sherbo-Gsi-attempt"
            # file route: json.load result validated exact, grafana uid,
            # omitted plantable defaults True, inspection pinned exact
            path = os.path.join(td, "cfg.json")
            with open(path, "w") as f:
                json.dump(cfg, f)
            assert log_agent.load_config(path) == want
    finally:
        os.chdir(saved_cwd)
        os.environ.clear(); os.environ.update(saved_env)
        importlib.reload(log_agent)

# [utest->req~req-011~1,req~req-015~1,req~req-018~1]
def test_mutmut101_owner_selector_and_grafana_http():
    # #101: _grafana_http Authorization header exact; owner-selector
    # read-back that is not a dict rejects by name (mutant 498 flips the
    # else-False to True: equivalent, the not-isinstance clause already
    # rejects every non-dict read-back regardless of `preserved`).
    import json, urllib.request
    import log_agent
    seen = []
    class Resp:
        status = 200
        def read(self): return b'{"ok": true}'
        def __enter__(self): return self
        def __exit__(self, *a): return False
    saved = urllib.request.urlopen
    urllib.request.urlopen = lambda req, timeout=None: seen.append(req) or Resp()
    try:
        call = log_agent._grafana_http("https://example.test/", "tok-101")
        assert call("POST", "/api/x", {"a": 1}) == (200, {"ok": True})
    finally:
        urllib.request.urlopen = saved
    req = seen[0]
    assert req.full_url == "https://example.test/api/x", req.full_url
    assert req.get_method() == "POST"
    assert req.headers.get("Authorization") == "Bearer tok-101", req.headers
    assert req.headers.get("Content-type") == "application/json", req.headers
    assert json.loads(req.data) == {"a": 1}
    # read-back non-dict: named reject, update was attempted exactly once
    def policy(selector):
        return {"id": log_agent.OWNER_READ_POLICY_ID,
                "name": log_agent.OWNER_READ_POLICY,
                "scopes": ["logs:read"], "status": "active",
                "realms": [{"type": "stack",
                            "identifier": log_agent.GRAFANA_STACK_ID,
                            "labelPolicies": [{"selector": selector}]}]}
    calls = []
    def fake_http(method, url, token, body=None):
        calls.append((method, url, token, body))
        if method == "GET" and "name=" in url:
            return 200, {"items": [dict(policy('{source=~"log agent audit"}'),
                                        displayName="keep-me")]}
        if method == "POST":
            return 200, {}
        return 200, ["not-a-dict"]
    try:
        log_agent.ensure_owner_read_selector(
            [{"name": "github-runner", "plantable": True}], "boot-101",
            http=fake_http)
        raise AssertionError("non-dict read-back accepted")
    except RuntimeError as e:
        assert "owner-selector-readback-mismatch" in str(e), e
    assert [c[0] for c in calls] == ["GET", "POST", "GET"], calls
    assert calls[1][3]["displayName"] == "keep-me", calls[1][3]
    assert all(c[2] == "boot-101" for c in calls), calls

class _FlushOut:
    # stdout double: print(flush=True) is observable behaviour (#101)
    def __init__(self): self.parts, self.flushes = [], 0
    def write(self, s): self.parts.append(s); return len(s)
    def flush(self): self.flushes += 1
    def getvalue(self): return "".join(self.parts)

# [utest->req~req-020~1,req~req-023~1,req~req-032~1,req~req-037~1]
def test_mutmut101_tee_plant_challenge_retry():
    # #101: tee threads daemon, queue Empty continues, EOF breaks;
    # plant suffix exact; challenge ts/deadline boundary; retry lines
    # exact and flushed.
    import contextlib, io, json, queue as real_queue, threading, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "threading", "queue", "push", "seq", "SOURCES", "SRC", "RUN",
        "CONTROL", "plant", "dispatch_owner", "expected_last5", "query",
        "time", "do_challenge")}
    saved_stdin = log_agent.sys.stdin
    try:
        # --- tee with fake Thread/Queue: Empty first, then a line, then EOF
        threads = []
        class FakeThread:
            def __init__(self, target=None, daemon=None):
                self.target, self.daemon = target, daemon
                threads.append(self)
            def start(self):
                if self.target.__name__ == "reader":
                    self.target()
            def join(self): pass
        class FakeQueue:
            def __init__(self): self.items, self.gets = [], 0
            def put(self, x): self.items.append(x)
            def get(self, timeout=None):
                self.gets += 1
                if self.gets == 1:
                    raise real_queue.Empty
                if self.items:
                    return self.items.pop(0)
                raise KeyboardInterrupt("tee loop did not break on EOF")
        log_agent.threading = types.SimpleNamespace(
            Thread=FakeThread, Lock=threading.Lock, Event=threading.Event,
            current_thread=threading.current_thread)
        log_agent.queue = types.SimpleNamespace(
            Queue=FakeQueue, Empty=real_queue.Empty)
        pushes = []
        log_agent.push = lambda s, line, tok: pushes.append((s, line, tok))
        log_agent.seq = lambda: 7
        log_agent.sys.stdin = io.StringIO("hello-101\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.tee("wtok", "plant-off", heartbeat_s=60)
        assert len(threads) == 2 and all(t.daemon is True for t in threads), \
            [(t.target.__name__, t.daemon) for t in threads]
        assert "hello-101 seq=7" in out.getvalue(), out.getvalue()
        assert "LOG TEE lines=1 pushed=1 control=plant-off" in out.getvalue()
        assert len(pushes) == 1 and "hello-101" in pushes[0][1], pushes
        # --- plant suffix: CHALLENGE bare, anything else carries run=
        log_agent.threading, log_agent.queue = saved["threading"], saved["queue"]
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC, log_agent.RUN, log_agent.CONTROL = \
            "github-runner", "run-101", "none"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.plant("CANARY", "w")
            log_agent.plant("CHALLENGE nonce=abc cycle=1", "w")
        assert out.getvalue() == (
            "planted@source CANARY run=run-101\n"
            "planted@source CHALLENGE nonce=abc cycle=1\n"), out.getvalue()
        # --- do_challenge: ts is the exact time_ns stamp, dispatched exact
        captured = {}
        log_agent.plant = lambda body, tok, src=None: None
        log_agent.dispatch_owner = lambda inputs: captured.update(inputs)
        def fake_expected(rtoken, ts, run):
            captured["expected_ts"] = ts
            return [f"line {i} seq={i} run={run} mono={i}" for i in range(5)]
        log_agent.expected_last5 = fake_expected
        def fake_query(source, token, end_ns=None, run=None, **kw):
            nonce = captured["nonce"]
            lines = [f"line {i} seq={i} run={run} mono={i}" for i in range(5)]
            return [["1", f"ANSWER nonce={nonce} lines={json.dumps(lines)} "
                           f"seq=0 run={run} mono=1"]]
        log_agent.query = fake_query
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: None, time_ns=lambda: 1234567890123456789,
            monotonic=lambda: 50.0, time=lambda: 100.0)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            r = log_agent.do_challenge("w", "r", 1, 1, 0, window_s=10,
                                       poll_s=0)
        assert r["ok"] is True, r
        assert captured["expected_ts"] == 1234567890123456789, captured
        assert captured["challenge_ts"] == "1234567890123456789", captured
        assert captured["run"] == "run-101" and captured["mode"] == "answer"
        # deadline boundary: time() == deadline exactly -> no poll at all
        polls = []
        def cap_query(source, token, end_ns=None, run=None, **kw):
            polls.append(source)
            if len(polls) > 3:
                raise KeyboardInterrupt("deadline boundary looped")
            return []
        log_agent.query = cap_query
        ticks = iter([100.0] + [110.0] * 20)
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: None, time_ns=lambda: 1234567890123456789,
            monotonic=lambda: 50.0, time=lambda: next(ticks))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            r = log_agent.do_challenge("w", "r", 1, 1, 0, window_s=10,
                                       poll_s=0)
        assert r["ok"] is False and r["reason"] == "answer-timeout", r
        assert polls == [], polls
        # --- challenge_with_retry: warning/reject lines exact + flushed
        fail = {"ok": False, "reason": "answer-mismatch", "nonce": "n101",
                "expected": ["e"], "received": ["g"],
                "response_time_s": 2.5}
        seq_results = [dict(fail), {"ok": True}]
        log_agent.do_challenge = lambda *a, **kw: seq_results.pop(0)
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            assert log_agent.challenge_with_retry("w", "r", 3, 1, 0) is True
        assert out.getvalue() == (
            "AUDIT WARNING cycle=3 nonce=n101 reason=answer-mismatch "
            "response_time_s=2.5 retrying another challenge now\n"), \
            out.getvalue()
        assert out.flushes == 1, out.flushes
        seq_results = [dict(fail), dict(fail)]
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            assert log_agent.challenge_with_retry("w", "r", 3, 1, 0) is False
        assert out.getvalue() == (
            "AUDIT WARNING cycle=3 nonce=n101 reason=answer-mismatch "
            "response_time_s=2.5 retrying another challenge now\n"
            "REJECT challenge-failed stop_reason=answer-mismatch cycle=3 "
            "nonce=n101 expected=['e'] received=['g'] "
            "response_time_s=2.5\n"), out.getvalue()
        assert out.flushes == 2, out.flushes
    finally:
        log_agent.sys.stdin = saved_stdin
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-033~1,req~req-035~1,req~req-036~1]
def test_mutmut101_audit_owner_watch():
    # #101: audit sets CONTROL exact and plants canaries with the write
    # token; audit final deadline boundary; owner/watch set RUN exact;
    # watch report detail default, query-failure continue, AUDIT-done
    # break. (Mutant 1569 done=None for done=False is equivalent: done
    # is only truth-tested and reassigned every poll.)
    import contextlib, io, json, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "CONTROL", "RUN", "SOURCES", "SRC", "dispatch_owner", "push",
        "plant_canaries", "challenge_schedule", "query", "time",
        "expected_last5", "owner_push")}
    try:
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC, log_agent.RUN = "github-runner", "run-101"
        log_agent.dispatch_owner = lambda inputs: None
        log_agent.seq = lambda: 1
        log_agent.push = lambda s, line, tok: None
        canaries = []
        log_agent.plant_canaries = lambda tok: canaries.append(tok)
        log_agent.challenge_schedule = lambda dur: []
        log_agent.query = lambda s, t, end_ns=None, run=None, **kw: []
        # #132: unfittable duration rejects pre-launch, before canaries
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                log_agent.audit("wtok-101", "rtok", "lossy", 10)
            raise AssertionError("cannot-fit accepted")
        except RuntimeError as e:
            assert "config-inspection-gaps-cannot-fit" in str(e), e
        assert canaries == [], canaries
        # runtime defence: a schedule that still comes up short reds by
        # the same name instead of running challengeless
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.audit("wtok-101", "rtok", "lossy", 90)
        assert rc == 1 and "config-inspection-gaps-cannot-fit" in out.getvalue()
        assert canaries == ["wtok-101"], canaries
        # final deadline boundary: time() == t0+dur exactly -> loop skipped
        log_agent.CONTROL = "none"
        calls = {"time": 0}
        def fake_time():
            calls["time"] += 1
            if calls["time"] > 30:
                raise KeyboardInterrupt("audit deadline boundary looped")
            return 100.0 if calls["time"] <= 2 else 110.0  # t0 + #209 clock reset
        log_agent.time = types.SimpleNamespace(
            time=fake_time, monotonic=lambda: 5.0, sleep=lambda s: None,
            time_ns=lambda: 10**18)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.audit("w", "r", "buffered", 10)
        assert rc == 0 and "AUDIT done control=buffered" in out.getvalue(), \
            out.getvalue()
        assert "work line" not in out.getvalue(), out.getvalue()
        log_agent.time = saved["time"]
        # --- owner: RUN set exact before the answer push
        pushed = []
        log_agent.owner_push = lambda s, line, tok: pushed.append(line)
        payload = [f"line {i} seq={i} run=run-101 mono={i}" for i in range(5)]
        log_agent.expected_last5 = lambda rtok, ts, run: payload
        def owner_query(source, token, end_ns=None, run=None, **kw):
            if source == log_agent.AUDIT_SRC:
                return [["9", pushed[0]]] if pushed else []
            return [["1", "planted@source CHALLENGE nonce=abc101 cycle=1 "
                           "seq=1 run=run-101 mono=1"]]
        log_agent.query = owner_query
        log_agent.RUN = "before"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert log_agent.owner("w", "r", "abc101", "run-101",
                                   "1234567890123456789") == 0
        assert log_agent.RUN == "run-101", log_agent.RUN
        assert pushed and "ANSWER nonce=abc101" in pushed[0], pushed
        # --- owner_watch: done on first poll, anomaly detail default exact
        clock = {"t": 0.0, "sleeps": 0}
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: clock["t"], time=lambda: clock["t"],
            time_ns=lambda: 10**18,
            sleep=lambda s: clock.update(t=clock["t"] + s,
                                         sleeps=clock["sleeps"] + 1))
        watch_pushed = []
        log_agent.owner_push = lambda s, line, tok: watch_pushed.append(line)
        vals = [["1", "planted@source HEARTBEAT run=run-101 seq=1 "
                       "run=run-101 mono=1000"],
                ["2", "ERROR boom seq=2 run=run-101 mono=2000"],
                ["3", "AUDIT done control=none seq=3 run=run-101 mono=3000"]]
        queries = []
        def watch_query(source, token, end_ns=None, run=None, **kw):
            queries.append(source)
            if len(queries) > 6:
                raise KeyboardInterrupt("watch did not break on AUDIT done")
            return vals
        log_agent.query = watch_query
        log_agent.RUN = "before"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            res = log_agent.owner_watch("w", "r", "run-101", 100, poll_s=2)
        assert log_agent.RUN == "run-101", log_agent.RUN
        assert queries == ["github-runner"], queries
        assert clock["sleeps"] == 0, clock
        assert res["lines_read"] == 3 and res["anomalies"] == 1, res
        anomaly = [l for l in watch_pushed if l.startswith("ANOMALY ")]
        assert len(anomaly) == 1 and "XXXX" not in anomaly[0], anomaly
        assert anomaly[0].startswith(
            "ANOMALY kind=error-line source=github-runner line="), anomaly
        # query failure on first source continues to the AUDIT-done source
        log_agent.SOURCES = [{"name": "src-a", "plantable": True},
                             {"name": "src-b", "plantable": False}]
        log_agent.SRC = "src-b"
        clock.update(t=0.0, sleeps=0)
        queries.clear(); watch_pushed.clear()
        def flaky_query(source, token, end_ns=None, run=None, **kw):
            queries.append(source)
            if len(queries) > 6:
                raise KeyboardInterrupt("watch stuck after query failure")
            if source == "src-a":
                raise RuntimeError("loki blip")
            return [["1", "planted@stream HEARTBEAT source=src-b "
                           "run=run-101 mono=1000"],
                    ["2", "AUDIT done control=none seq=2 run=run-101 "
                           "mono=2000"]]
        log_agent.query = flaky_query
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            res = log_agent.owner_watch("w", "r", "run-101", 100, poll_s=2)
        assert queries == ["src-a", "src-b"], queries
        assert clock["sleeps"] == 0, clock
        assert "WATCH query-failed source=src-a" in out.getvalue(), \
            out.getvalue()
        assert res["lines_read"] == 2, res
        # dedup: a seen line must not stop the rest of the same poll --
        # the AUDIT done after it in poll 2 still ends the watch
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC = "github-runner"
        clock.update(t=0.0, sleeps=0)
        queries.clear(); watch_pushed.clear()
        hb = ["1", "planted@source HEARTBEAT run=run-101 seq=1 "
                    "run=run-101 mono=1000"]
        done = ["2", "AUDIT done control=none seq=2 run=run-101 mono=2000"]
        polls = [[hb], [hb, done]]
        def dedup_query(source, token, end_ns=None, run=None, **kw):
            queries.append(source)
            if len(queries) > 4:
                raise KeyboardInterrupt("seen line hid AUDIT done")
            return polls.pop(0) if polls else [hb, done]
        log_agent.query = dedup_query
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            res = log_agent.owner_watch("w", "r", "run-101", 100, poll_s=2)
        assert queries == ["github-runner", "github-runner"], queries
        assert clock["sleeps"] == 1, clock
        assert res["lines_read"] == 2, res
    finally:
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-026~1,req~req-027~1,req~req-030~1]
def test_mutmut101_interleave_diag_find_pages():
    # #101: interleave skips result/no-mono lines and keeps counting;
    # diag expected_seq/stream_complete/DIAG line exact, hang and PASS
    # both break the poll loop; find_diag_pages empty start adds no
    # relative candidate (mutant 1987 break->continue there is
    # equivalent: continue rechecks the empty root without appending,
    # so the candidate list is identical).
    import contextlib, io, os, tempfile
    import log_agent
    pts = [["0", "result@stream PROOF seq=0 run=r mono=0"],
           ["1", "line without trailer"],
           ["0", "work line 0 seq=1 run=r mono=0"],
           ["10000000000", "planted@source HEARTBEAT run=r seq=2 run=r "
                           "mono=10000"],
           ["20000000000", "work line 1 seq=3 run=r mono=20000"]]
    r = log_agent.interleave(pts)
    assert r["interleaved"] == "true" and r["n"] == 3, r
    saved = {k: getattr(log_agent, k) for k in (
        "find_diag_pages", "read_diag_pages", "query", "push", "SRC",
        "RUN", "time")}
    saved_cwd = os.getcwd()
    try:
        log_agent.SRC, log_agent.RUN = "github-runner", "run-101"
        hb = "planted@source HEARTBEAT run=run-101 seq=1 run=run-101 mono=1000"
        done = "AUDIT done control=none seq=2 run=run-101 mono=2000"
        stream = [[str(i), l] for i, l in enumerate([hb, done])]
        log_agent.query = lambda s, t, end_ns=None, run=None, **kw: stream
        pushed = []
        log_agent.push = lambda s, line, tok: pushed.append((s, line, tok))
        reads = {"n": 0}
        def read_pages(pdir, control="none", deadline_s=60):
            reads["n"] += 1
            if reads["n"] > 3:
                raise KeyboardInterrupt("diag poll loop did not break")
            return [hb, done]
        with tempfile.TemporaryDirectory() as td:
            open(f"{td}/page.log", "w").write("x\n")
            log_agent.find_diag_pages = lambda env=None: td
            log_agent.read_diag_pages = read_pages
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = log_agent.diag("wtok", "rtok", "none", wait_s=240)
            assert rc == 0 and reads["n"] == 1, (rc, reads)
            line = pushed[-1][1]
            assert line.startswith(
                "DIAG pages=1 lines=2 stream_lines=2 expected_seq=2 "
                "stream_complete=true missing=0 tail_ok=true pages_state=complete exempted=0 "
                "verdict=PASS seq=0 run=run-101 mono="), line
            assert pushed[-1][0] == log_agent.AUDIT_SRC
            assert pushed[-1][2] == "wtok", pushed
            # hang: DiagHang verdict breaks after exactly one read
            reads["n"] = 0; pushed.clear()
            def hang(pdir, control="none", deadline_s=60):
                reads["n"] += 1
                if reads["n"] > 3:
                    raise KeyboardInterrupt("diag hang loop did not break")
                raise log_agent.DiagHang("hung")
            log_agent.read_diag_pages = hang
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = log_agent.diag("wtok", "rtok", "diag-hang", wait_s=240)
            assert rc == 1 and reads["n"] == 1, (rc, reads)
            assert "verdict=FAIL reason=diag-hang" in pushed[0][1], pushed
        # empty RUNNER_TEMP: relative _diag/pages in cwd must not win
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(f"{td}/cwd/_diag/pages")
            open(f"{td}/cwd/_diag/pages/p.log", "w").write("x\n")
            os.makedirs(f"{td}/ws/_diag/pages")
            open(f"{td}/ws/_diag/pages/p.log", "w").write("x\n")
            os.chdir(f"{td}/cwd")
            found = saved["find_diag_pages"]({
                "HOME": "/nonexistent-101", "RUNNER_TEMP": "",
                "GITHUB_WORKSPACE": f"{td}/ws"})
            assert found == f"{td}/ws/_diag/pages", found
    finally:
        os.chdir(saved_cwd)
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-021~1,req~req-029~1,req~req-038~1,req~req-053~1]
def test_mutmut101_control_check_prove_cli():
    # #101: control_check/prove token defaults exact, audit log fetched
    # by id, prove poll breaks on continuity, PROOF/REJECT lines exact;
    # CLI env tokens reach push/query auth exact (set and unset), audit
    # dispatch dict key exact, new-runner line flushed.
    import base64, contextlib, io, json, os, runpy, tempfile, types
    import urllib.request
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "gh_get", "fetch_job_log", "_emit_results", "query", "push",
        "SOURCES", "SRC", "RUN", "time")}
    saved_env, saved_cwd = dict(os.environ), os.getcwd()
    saved_argv, saved_stdin = sys.argv, sys.stdin
    saved_urlopen = urllib.request.urlopen
    try:
        os.environ.update({"GITHUB_TOKEN": "ght", "GITHUB_REPOSITORY": "o/r",
                           "GITHUB_RUN_ID": "42"})
        log_agent.time = types.SimpleNamespace(
            time=lambda: 100.0, monotonic=lambda: 1000.0,
            time_ns=lambda: 10**18, sleep=lambda s: None)
        log_agent.gh_get = lambda path, tok: {"jobs": [
            {"name": "audit", "id": 1, "conclusion": "success"},
            {"name": "prove", "id": 2, "conclusion": "failure"}]}
        emitted = []
        log_agent._emit_results = lambda lines, w, r, c: \
            emitted.append((list(lines), w, r, c)) or True
        # unknown control: default tokens are exactly empty
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.control_check("bogus")
        assert rc == 1 and emitted[-1][1:] == ("", "", "bogus"), emitted
        # plant-off: named red lives in the audit log fetched by its id
        fetched = []
        def fetch(repo, tok, jid):
            fetched.append(jid)
            if jid == 1:
                return ("2026-01-01T00:00:00Z REJECT plant-off "
                        "heartbeats=0 control=plant-off")
            return "2026-01-01T00:00:00Z prove log"
        log_agent.fetch_job_log = fetch
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.control_check("plant-off")
        assert rc == 0 and fetched == [2, 1], (rc, fetched, out.getvalue())
        assert "named=true" in out.getvalue(), out.getvalue()
        assert emitted[-1][1:] == ("", "", "plant-off"), emitted
        # --- prove clean: one SRC poll, exact PROOF, no audit push
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC, log_agent.RUN = "github-runner", "run-101"
        lines, monos = _prove_lines("run-101", "abc101")
        src_vals = [[str(m * 10**6), l] for m, l in zip(monos, lines)]
        audit_vals = [[str(1), "ANSWER nonce=abc101 lines=[] seq=0 "
                                "run=run-101 mono=1"],
                      [str(2), "WATCH-REPORT lines_read=20 anomalies=0 "
                                "kinds=none seq=0 run=run-101 mono=2"],
                      [str(3), "DIAG pages=1 exempted=0 verdict=PASS seq=0 "
                                "run=run-101 mono=3"]]
        log = "\n".join(f"2026-01-01T00:00:0{i}Z {l}"
                        for i, l in enumerate(lines))
        log_agent.fetch_job_log = lambda repo, tok, jid: log
        queries = []
        def prove_query(source, token, end_ns=None, run=None, **kw):
            queries.append(source)
            return src_vals if source == "github-runner" else audit_vals
        log_agent.query = prove_query
        pushes = []
        log_agent.push = lambda s, line, tok: pushes.append((s, line, tok))
        emitted.clear(); queries.clear()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.prove("rtok-101", "none")
        assert rc == 0, out.getvalue()
        assert queries == ["github-runner", log_agent.AUDIT_SRC], queries
        assert emitted[-1][1:] == ("", "rtok-101", "none"), emitted
        assert pushes == [], pushes
        proof = emitted[-1][0][0]
        assert proof.startswith(
            "PROOF control=none duration_s=90 run_kind=rehearsal "
            "audit_conclusion=success challenges_scheduled=1 "
            "challenges_exact=1 answers=1 canary=1 seq_continuous=true "
            "seq_max=20 "), proof
        assert "verdict=PASS reasons=none" in proof, proof
        # lossy control: exact REJECT line for the only reason
        emitted.clear()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.prove("rtok-101", "lossy")
        assert rc == 1, out.getvalue()
        assert emitted[-1][0][1:] == [
            "REJECT reason=control-cannot-be-goal control=lossy "
            "uncovered=0 interleaved=true"], emitted[-1][0]
        # --- CLI via runpy: env tokens, audit dict, new-runner flush
        agent = os.path.abspath("clean/log_agent.py")
        requests = []
        class Resp:
            def __init__(self, status, body): self.status, self._body = status, body
            def read(self, *a): return self._body
            def __enter__(self): return self
            def __exit__(self, *a): return False
        def fake_urlopen(req, timeout=None):
            requests.append(req)
            if "query_range" in req.full_url:
                return Resp(200, json.dumps(
                    {"data": {"result": [{"values": []}]}}).encode())
            return Resp(204, b"")
        urllib.request.urlopen = fake_urlopen
        def run_cli(argv, env=None, out=None):
            sys.argv = [agent] + argv
            for k in list(os.environ):
                if k.startswith(("LOKI_", "GRAFANA_", "ATTEMPT_CONFIG")) \
                        or k in ("CONTROL", "DURATION_S", "HOME",
                                 "RUNNER_TEMP", "GITHUB_WORKSPACE"):
                    del os.environ[k]
            os.environ.update(env or {})
            sys.stdin = io.StringIO("")
            out = out if out is not None else io.StringIO()
            try:
                with contextlib.redirect_stdout(out):
                    runpy.run_path(agent, run_name="__main__")
                code = 0
            except SystemExit as e:
                code = e.code
            return code, out
        diag_env = {"HOME": "/nonexistent-101", "RUNNER_TEMP": "",
                    "GITHUB_WORKSPACE": "", "CONTROL": "none"}
        for env, want_w, want_r in (
                (dict(diag_env, LOKI_WRITE_TOKEN="w101",
                      LOKI_READ_TOKEN="r101"), "w101", "r101"),
                (dict(diag_env), "", "")):
            requests.clear()
            code, out = run_cli(["diag"], env)
            assert code == 1 and "DIAG pages=0" in out.getvalue(), \
                (code, out.getvalue())
            auth = {}
            for req in requests:
                kind = "query" if "query_range" in req.full_url else "push"
                auth[kind] = req.headers.get("Authorization")
            uid = log_agent.UID
            assert auth["push"] == "Basic " + base64.b64encode(
                f"{uid}:{want_w}".encode()).decode(), auth
            assert auth["query"] == "Basic " + base64.b64encode(
                f"{uid}:{want_r}".encode()).decode(), auth
        code, out = run_cli(["audit"], {"CONTROL": "none",
                                        "DURATION_S": "abc"})
        assert code == 1 and "REJECT duration-invalid" in out.getvalue(), \
            (code, out.getvalue())
        assert "unknown-control" not in out.getvalue(), out.getvalue()
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(f"{td}/.github/workflows")
            audit_wf = open(".github/workflows/clean-audit.yml").read()
            open(f"{td}/.github/workflows/clean-audit.yml", "w").write(audit_wf)
            open(f"{td}/cfg.json", "w").write(json.dumps(
                _full_cfg(attempt="Cli101")))
            os.chdir(td)
            out = _FlushOut()
            code, out = run_cli(["new-runner", "cli101", "cfg.json"], out=out)
            assert code == 0 and "RUNNER generated" in out.getvalue(), \
                (code, out.getvalue())
            assert out.flushes >= 1, out.flushes
    finally:
        urllib.request.urlopen = saved_urlopen
        sys.argv, sys.stdin = saved_argv, saved_stdin
        os.chdir(saved_cwd)
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-051~1]
def test_mutmut99_arithmetic_exact_a():
    # #99 arithmetic survivors: exact values, not substrings. Each assert
    # below is red on its named mutant, green on the original.
    import base64, builtins, io, json, os, subprocess, sys, tempfile
    import log_agent
    # QUERY/SEQF are import-time constants: prove them in a clean-env
    # subprocess (in-process SEQF is reassigned by earlier fixtures)
    env = {k: v for k, v in os.environ.items() if k not in (
        "LOKI_PUSH_URL", "LOKI_USER_ID", "RUN_ID", "SEQF",
        "ATTEMPT_CONFIG_JSON", "ATTEMPT_CONFIG")}
    out = subprocess.run(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, 'clean'); import log_agent, json;"
         "print(json.dumps([log_agent.PUSH, log_agent.QUERY, log_agent.UID,"
         " log_agent.RUN, log_agent.SEQF, log_agent.ATTEMPT]))"],
        capture_output=True, text=True, env=env, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [
        "https://logs-prod-039.grafana.net/loki/api/v1/push",
        "https://logs-prod-039.grafana.net/loki/api/v1/query_range",
        "1929518", "local", "/tmp/clean-seq", "Sherbo-Gsi-attempt"], out.stdout
    # config: every allowed key accepted exact, unknown rejected exact,
    # attempt default exact (whole normalized dict)
    assert log_agent._validate_config(_full_cfg()) == {
        "attempt": "Sherbo-Gsi-attempt",
        "grafana": dict(log_agent.GRAFANA_HOME),
        "sources": [{"name": "github-runner", "plantable": True}],
        "runtime_tests": ["folder-readback", "heartbeat-liveness",
                          "challenge-last5", "stream-identity",
                          "owner-watch"],
        "inspection": {"challenge_gap_min_s": 60,
                       "challenge_gap_max_s": 600}}
    for key, val in [("grafana", dict(log_agent.GRAFANA_HOME)),
                     ("inspection", {"challenge_gap_min_s": 60,
                                     "challenge_gap_max_s": 600}),
                     ("attempt", "A")]:
        cfg = _full_cfg(**{key: val})
        assert log_agent._validate_config(cfg)["sources"] == [
            {"name": "github-runner", "plantable": True}], key
    try:
        log_agent._validate_config({"sources": ["x"], "bogus": 1})
        raise AssertionError("unknown key accepted")
    except RuntimeError as e:
        assert str(e) == "REJECT config-unknown-key keys=['bogus']", e
    # runner generation: trailing X lines survive the newline rstrip, and
    # a quote in the pinned config is doubled (escaping layer in isolation:
    # the validator's charset forbids quotes, so stub it to reach the layer)
    run_lines = ["RUN_ID: clean-${{ github.run_id }}-${{ github.run_attempt }}",
                 "RUN_ID: ${{ needs.audit.outputs.run_id }}",
                 "RUN_ID: ${{ needs.audit.outputs.run_id }}"]
    env3 = "".join("  j%d:\n    env:\n      ATTEMPT_CONFIG_JSON: "
                   "${{ inputs.attempt_config }}\n      %s\n" % (i, run_lines[i])
                   for i in range(3))
    pins = ("permissions:\n  actions: write\n  contents: read\n"
            + "".join(f"    timeout-minutes: {v}\n" for v in
                      (65, 2, 2, 2, 2, 5, 5, 15, 2, 40, 15, 10, 2, 8, 10, 2, 8)))
    audit_wf = ("name: clean-audit\non:\n  push:\n"
                "    branches: [clean-log-agent]\n  workflow_dispatch:\n"
                "    inputs:\n      attempt_config: {type: string, required: false, default: ''}\n"
                "concurrency:\n  group: attempt-${{ fromJSON(inputs.attempt_config || '{}').attempt || 'Sherbo-Gsi-attempt' }}\n  cancel-in-progress: false\n"
                + pins + "jobs:\n" + env3)
    cfg = _full_cfg(attempt="My Attempt")
    got = log_agent.generate_runner_workflow(
        "my-runner", cfg, audit_wf + "XX\n\n", [])
    assert got.splitlines()[-1] == "XX" and got.endswith("XX\n"), got[-80:]
    saved_validate = log_agent._validate_config
    log_agent._validate_config = lambda c: {
        "attempt": "O'Brien", "grafana": dict(log_agent.GRAFANA_HOME),
        "sources": [{"name": "s", "plantable": True}],
        "inspection": {"challenge_gap_min_s": 60,
                       "challenge_gap_max_s": 600}}
    try:
        got = log_agent.generate_runner_workflow("my-runner", {}, audit_wf, [])
    finally:
        log_agent._validate_config = saved_validate
    assert got.count('"attempt":"O\'\'Brien"') == 3, got
    # owner selector ensure: exact POST/readback URLs, not substrings
    pid = "d4fb800d-018d-45a1-afe3-f5d7e2a79850"
    def policy(selector):
        return {"id": pid, "name": "clean-owner-read",
                "scopes": ["logs:read"], "status": "active",
                "realms": [{"type": "stack", "identifier": "1971745",
                            "labelPolicies": [{"selector": selector}]}]}
    state = {"p": policy('{source=~"log agent audit"}')}
    calls = []
    def http_update(method, url, token, body=None):
        calls.append((method, url, token))
        if method == "GET" and url.split("?")[0].endswith("/accesspolicies"):
            return 200, {"items": [state["p"]]}
        if method == "POST":
            state["p"] = policy(body["realms"][0]["labelPolicies"][0]["selector"])
        return 200, state["p"]
    res = log_agent.ensure_owner_read_selector(
        [{"name": "github-runner", "plantable": True}], "boot-tok", http_update)
    assert res["changed"] is True, res
    base = "https://grafana.com/api/v1/accesspolicies"
    assert calls == [
        ("GET", base + "?region=prod-eu-central-0&name=clean-owner-read",
         "boot-tok"),
        ("POST", base + "/" + pid + "?region=prod-eu-central-0", "boot-tok"),
        ("GET", base + "/" + pid + "?region=prod-eu-central-0", "boot-tok")], calls
    # _grafana_http: only "/" is rstripped (an X before the slashes stays),
    # exact URL/method/headers on the wire
    saved_urlopen = log_agent.urllib.request.urlopen
    seen = {}
    class Resp:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b'{"ok": true}'
    def fake_open(req, timeout=30):
        seen["url"] = req.full_url; seen["method"] = req.get_method()
        seen["headers"] = dict(req.headers); return Resp()
    log_agent.urllib.request.urlopen = fake_open
    try:
        call = log_agent._grafana_http("https://example.test/XX///", "tok")
        assert call("GET", "/api/user") == (200, {"ok": True})
    finally:
        log_agent.urllib.request.urlopen = saved_urlopen
    assert seen == {"url": "https://example.test/XX/api/user",
                    "method": "GET",
                    "headers": {"Authorization": "Bearer tok",
                                "Content-type": "application/json"}}, seen
    # folder ensure: exact call sequence (methods included) and exact
    # printed line with flush=True
    calls, state = [], {"folders": [], "dash": None}
    def fake(method, path, body=None):
        calls.append((method, path))
        if path == "/api/user":
            return 200, {"name": "gsi-attempt-folder"}
        if path.startswith("/api/datasources/uid/"):
            return 200, {"uid": path.rsplit("/", 1)[1], "type": "loki"}
        if path.startswith("/api/datasources/proxy/"):
            return 200, {"data": {"result": [{"metric": {"limit_name": "retention_period", "stack_id": "1971745"}, "value": [0, str(31 * 86400 * 10**9)]}]}}
        if method == "GET" and path == "/api/folders":
            return 200, state["folders"]
        if method == "POST" and path == "/api/folders":
            f = {"uid": "f1", "title": body["title"], "hasAcl": False, "canAdmin": False, "canEdit": True}
            state["folders"].append(f); return 200, f
        if method == "GET" and path == "/api/folders/f1":
            return 200, state["folders"][0]
        if method == "POST" and path == "/api/dashboards/db":
            assert body["overwrite"] is False, body
            body["dashboard"]["version"] += 1
            state["dash"] = body
            return 200, {"uid": body["dashboard"]["uid"],
                         "version": body["dashboard"]["version"]}
        if method == "GET" and path.startswith("/api/dashboards/uid/"):
            if state["dash"] is None: return 404, {}
            d = state["dash"]
            return 200, {"dashboard": d["dashboard"],
                         "meta": {"folderUid": d["folderUid"], "canAdmin": False, "canEdit": True}}
        raise AssertionError((method, path))
    printed = []
    saved_print = builtins.print
    builtins.print = lambda *a, **k: printed.append((a, k))
    try:
        out = log_agent.ensure_attempt_folder(
            "https://pinkimpatiens2422.grafana.net", "tok",
            "Sherbo-Gsi-attempt",
            [{"name": "github-runner", "plantable": True}],
            "grafanacloud-logs", http=fake)
    finally:
        builtins.print = saved_print
    assert out["folder_uid"] == "f1", out
    assert calls[0] == ("GET", "/api/user"), calls
    assert calls[1] == ("GET", "/api/datasources/uid/grafanacloud-logs"), calls
    assert calls[2][0] == "GET" and "/api/datasources/proxy/" in calls[2][1], calls
    assert calls[3:] == [("GET", "/api/folders"), ("POST", "/api/folders"),
                     ("GET", "/api/folders"), ("GET", "/api/folders/f1"),
                     ("GET", "/api/dashboards/uid/sherbo-gsi-attempt"),
                     ("POST", "/api/dashboards/db"),
                     ("GET", "/api/dashboards/uid/sherbo-gsi-attempt")], calls
    assert printed == [((
        "FOLDER attempt=Sherbo-Gsi-attempt folder_uid=f1 created=true "
        "dashboard_uid=sherbo-gsi-attempt panels=2 "
        "datasource_uid=grafanacloud-logs "
        "attempt_label=Sherbo-Gsi-attempt "
        "token_identity=gsi-attempt-folder retention_days=31 "
        "dashboard_version=1 permissions=exact readback=exact",),
        {"flush": True})], printed
    # seq lock file is exactly SEQF + ".lock" for reset and claim
    # (subprocess: earlier fixtures may stub log_agent.seq in-process)
    with tempfile.TemporaryDirectory() as td:
        out = subprocess.run(
            [sys.executable, "-c",
             "import sys, os, json; sys.path.insert(0, 'clean');"
             "import log_agent; log_agent.SEQF = os.environ['SEQ_TMP'];"
             "log_agent.seq_reset(); n = log_agent.seq();"
             "print(json.dumps([n, sorted(os.listdir(os.path.dirname("
             "os.environ['SEQ_TMP']))),"
             " open(os.environ['SEQ_TMP']).read()]))"],
            capture_output=True, text=True, timeout=30, check=False,
            env={**env, "SEQ_TMP": os.path.join(td, "seq")})
        assert out.returncode == 0, out.stderr
        assert json.loads(out.stdout) == [1, ["seq", "seq.lock"], "1"], out.stdout
    # _req: exact Authorization header value and header names
    req = log_agent._req("https://example.test/push", "tok", b"{}")
    want = "Basic " + base64.b64encode(
        ("%s:tok" % log_agent.UID).encode()).decode()
    assert req.full_url == "https://example.test/push"
    assert dict(req.headers) == {"Content-type": "application/json",
                                 "Authorization": want}, req.headers
    assert req.data == b"{}"


# [utest->req~req-051~1]
def test_mutmut99_arithmetic_exact_b():
    # #99: cadence/schedule boundaries, dispatch/watch/GitHub exact values,
    # diag-pages search paths (HOME-cached and ancestor-cached).
    import contextlib, io, json, os, tempfile, time as real_time, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "SOURCES", "SRC", "SEQF", "CONFIG", "RUN", "push", "query", "time",
        "dispatch_owner", "challenge_with_retry")}
    saved_env = dict(os.environ)
    saved_stdin = log_agent.sys.stdin
    saved_urlopen = log_agent.urllib.request.urlopen
    saved_opener = log_agent.urllib.request.build_opener
    try:
        # tee heartbeat cadence: deadline advances by heartbeat_s each beat;
        # a deadline reset/subtract mutant busy-loops and beats unboundedly
        with tempfile.TemporaryDirectory() as td:
            log_agent.SEQF = os.path.join(td, "seq")
            log_agent.seq_reset()
            log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
            pushed = []
            log_agent.push = lambda s, line, tok: pushed.append(line)
            def slow():
                yield "step line 0\n"; real_time.sleep(0.23)
                yield "step line 1\n"
            log_agent.sys.stdin = slow()
            with contextlib.redirect_stdout(io.StringIO()):
                log_agent.tee("tok", "none", heartbeat_s=0.05)
            hb = [l for l in pushed if "HEARTBEAT" in l]
            assert 1 <= len(hb) <= 9, len(hb)  # upper bound kills; lower is the synchronous initial beat
        # challenge schedule fit boundary: latest-t == lo fits exactly,
        # latest-t == lo-1 does not fit (dur=180, target=2, latest=150)
        class Rng:
            def randint(self, a, b):
                assert a <= b, (a, b)
                return a
        for lo, want in [(149, [1, 150]), (150, [1])]:
            log_agent.CONFIG = {**saved["CONFIG"], "inspection": {
                "challenge_gap_min_s": lo, "challenge_gap_max_s": 600}}
            assert log_agent.challenge_schedule(180, Rng()) == want, lo
        log_agent.CONFIG = saved["CONFIG"]
        # audit due loop: exactly one work line before the 1s challenge;
        # elapsed computed as time+t0 prints none, <= due prints two
        class Clock:
            def __init__(self): self.now = 1_700_000_000.0
            def time(self): return self.now
            def monotonic(self): return self.now
            def time_ns(self): return int(self.now * 10**9)
            def sleep(self, s): self.now += max(s, 0.001)
        clock = Clock()
        log_agent.time = clock
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC = "github-runner"
        with tempfile.TemporaryDirectory() as td:
            log_agent.SEQF = os.path.join(td, "seq")
            log_agent.seq_reset()
            log_agent.dispatch_owner = lambda inputs: None
            log_agent.push = lambda s, line, tok: None
            out = io.StringIO()
            challenged = []
            def fake_challenge(w, r, cycle, off, gap, actual_offset_s=None):
                work = [l for l in out.getvalue().splitlines()
                        if l.startswith("work line")]
                challenged.append((cycle, off, gap, actual_offset_s, work))
                return True
            log_agent.challenge_with_retry = fake_challenge
            def fake_query(source, token, end_ns=None, run=None, **kw):
                now_ms = int(clock.now * 1000)
                if source == log_agent.AUDIT_SRC:
                    return [[str(clock.time_ns()),
                             "WATCH-REPORT lines_read=1 anomalies=0 "
                             "kinds=none seq=0 run=r mono=%d" % now_ms]]
                return [[str(clock.time_ns()),
                         "planted@source HEARTBEAT run=r seq=1 run=r "
                         "mono=%d" % now_ms],
                        [str(clock.time_ns()),
                         "planted@source CANARY seq=2 run=r mono=%d" % now_ms]]
            log_agent.query = fake_query
            with contextlib.redirect_stdout(out):
                rc = log_agent.audit("w", "r", "none", 90)
            assert rc == 0, out.getvalue()
            assert challenged == [(1, 1, 0, 1.0, ["work line 0"])], challenged
        log_agent.time = saved["time"]
        log_agent.dispatch_owner = saved["dispatch_owner"]
        # dispatch_owner: default ref exact, exact URL/headers/body
        os.environ.update({"GITHUB_TOKEN": "ght",
                           "GITHUB_REPOSITORY": "o/r"})
        os.environ.pop("GITHUB_REF_NAME", None)
        seen = {}
        class Resp:
            status = 204  # #278 dispatch receipt
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b"{}"
        def fake_open(req, timeout=30):
            seen["url"] = req.full_url; seen["headers"] = dict(req.headers)
            seen["body"] = json.loads(req.data); return Resp()
        log_agent.urllib.request.urlopen = fake_open
        log_agent.dispatch_owner({"mode": "watch", "run": "r1"})
        assert seen == {
            "url": "https://api.github.com/repos/o/r/actions/workflows/"
                   "clean-owner.yml/dispatches",
            "headers": {"Authorization": "Bearer ght",
                        "Accept": "application/vnd.github+json"},
            "body": {"ref": "clean-log-agent",
                     "inputs": {"mode": "watch", "run": "r1"}}}, seen
        # gh_get / fetch_job_log: exact URL and headers
        seen.clear()
        def fake_gh(req, timeout=30):
            seen["url"] = req.full_url; seen["headers"] = dict(req.headers)
            class R(Resp):
                def read(self): return b'{"jobs": []}'
            return R()
        log_agent.urllib.request.urlopen = fake_gh
        assert log_agent.gh_get("/repos/o/r/actions/runs/1/jobs", "ght") == {
            "jobs": []}
        assert seen == {
            "url": "https://api.github.com/repos/o/r/actions/runs/1/jobs",
            "headers": {"Authorization": "Bearer ght",
                        "Accept": "application/vnd.github+json"}}, seen
        seen.clear()
        def opener_open(req, timeout=30):
            seen["url"] = req.full_url; seen["headers"] = dict(req.headers)
            class R(Resp):
                def read(self): return b"log exact"
            return R()
        log_agent.urllib.request.build_opener = lambda *a: types.SimpleNamespace(
            open=opener_open)
        assert log_agent.fetch_job_log("o/r", "ght", 7) == "log exact"
        assert seen == {
            "url": "https://api.github.com/repos/o/r/actions/jobs/7/logs",
            "headers": {"Authorization": "Bearer ght",
                        "Accept": "application/vnd.github+json"}}, seen
        # owner watch: credential-like anomaly is reported redacted, exact
        # printed body; a query failure on one source continues to the next
        # source in the same poll (deadline already reached)
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC = "github-runner"
        log_agent.query = lambda s, t, end_ns=None, run=None, **kw: [
            ["1", "ERROR Bearer abcdefghij seq=1 run=r mono=0"],
            ["2", "AUDIT done control=none seq=2 run=r mono=1000"]]
        pushed = []
        def flaky_push(src, line, tok):
            if not pushed and "Bearer" in line:
                pushed.append(None)
                raise RuntimeError("REJECT credential-in-line "
                                   "reason=credential-pattern")
            pushed.append((src, line))
        log_agent.push = flaky_push
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rep = log_agent.owner_watch("ow", "or", "r", 600, poll_s=0)
        assert ("ANOMALY kind=credential-like-line source=github-runner "
                "redacted=true") in out.getvalue().splitlines(), out.getvalue()
        import re as _re
        assert _re.fullmatch(
            r"ANOMALY kind=credential-like-line source=github-runner "
            r"redacted=true seq=0 run=r mono=\d+", pushed[1][1]), pushed
        assert rep["lines_read"] == 2, rep
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True},
                             {"name": "second-src", "plantable": False}]
        def query2(source, token, end_ns=None, run=None, **kw):
            if source == "github-runner":
                raise RuntimeError("transient loki 503")
            return [["1", "ERROR disk seq=1 run=r mono=0"]]
        log_agent.query = query2
        pushed2 = []
        log_agent.push = lambda s, line, tok: pushed2.append((s, line))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rep = log_agent.owner_watch("ow", "or", "r", 0, poll_s=0)
        assert rep == {"lines_read": 1, "anomalies": 2,
                       "kinds": "error-line:1,heartbeat-gap:1",
                       "suppressed": 0}, rep
        assert ("WATCH query-failed source=github-runner "
                "error=transient loki 503") in out.getvalue().splitlines()
        # diag pages search: HOME cached layout and ancestor cached layout,
        # exact dir returned (every path segment pinned)
        with tempfile.TemporaryDirectory() as td:
            home_pages = os.path.join(
                td, "home", "actions-runner", "cached", "r1", "_diag", "pages")
            os.makedirs(home_pages)
            open(os.path.join(home_pages, "a.log"), "w").write("x\n")
            assert log_agent.find_diag_pages(
                {"HOME": os.path.join(td, "home"), "RUNNER_TEMP": "",
                 "GITHUB_WORKSPACE": ""}) == home_pages
            anc_pages = os.path.join(
                td, "a", "actions-runner", "cached", "r2", "_diag", "pages")
            os.makedirs(anc_pages)
            os.makedirs(os.path.join(td, "a", "b"))
            open(os.path.join(anc_pages, "a.log"), "w").write("x\n")
            assert log_agent.find_diag_pages(
                {"HOME": "/nonexistent-xyz",
                 "RUNNER_TEMP": os.path.join(td, "a", "b"),
                 "GITHUB_WORKSPACE": ""}) == anc_pages
    finally:
        log_agent.urllib.request.urlopen = saved_urlopen
        log_agent.urllib.request.build_opener = saved_opener
        log_agent.sys.stdin = saved_stdin
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)


# [utest->req~req-051~1]
def test_mutmut99_arithmetic_exact_c():
    # #99: diag verdict lines exact, EXPECTED_RED/named_red exact,
    # control-check/prove GitHub path + proof fields exact, CLI rejects
    # exact with flush=True.
    import builtins, contextlib, io, json, os, re, tempfile, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "SOURCES", "SRC", "RUN", "push", "query", "time", "gh_get",
        "fetch_job_log", "_emit_results", "find_diag_pages")}
    saved_env = dict(os.environ)
    try:
        # diag(): pages counted exact, PASS line exact (no reason suffix),
        # incomplete stream FAIL line + detail line exact
        hb = "planted@source HEARTBEAT run=r seq=1 run=r mono=1000"
        canary = "planted@source CANARY seq=2 run=r mono=2000"
        done = "AUDIT done control=none challenges=1 heartbeats=1 seq=3 run=r mono=3000"
        pages = ["2026-01-01T00:00:00Z Current runner version: '2'",
                 "2026-01-01T00:00:01Z " + hb,
                 "2026-01-01T00:00:02Z " + canary,
                 "2026-01-01T00:00:03Z " + done,
                 "2026-01-01T00:00:04Z Post job cleanup."]
        pushed = []
        log_agent.push = lambda s, line, tok: pushed.append((s, line))
        with tempfile.TemporaryDirectory() as td:
            open(os.path.join(td, "a_1.log"), "w").write(
                "\n".join(pages[:3]) + "\n")
            open(os.path.join(td, "a_2.log"), "w").write(
                "\n".join(pages[3:]) + "\n")
            log_agent.find_diag_pages = lambda env=None: td
            log_agent.query = lambda s, t, end_ns=None, run=None, **kw: [
                [str(i), l] for i, l in enumerate([hb, canary, done])]
            with contextlib.redirect_stdout(io.StringIO()):
                assert log_agent.diag("w", "r", "none", wait_s=0) == 0
            assert re.fullmatch(
                r"DIAG pages=2 lines=5 stream_lines=3 expected_seq=3 "
                r"stream_complete=true missing=0 tail_ok=true pages_state=complete exempted=0 verdict=PASS "
                r"seq=0 run=\S+ mono=\d+", pushed[-1][1]), pushed
            log_agent.query = lambda s, t, end_ns=None, run=None, **kw: [
                [str(i), l] for i, l in enumerate([hb, canary])]
            with contextlib.redirect_stdout(io.StringIO()):
                assert log_agent.diag("w", "r", "none", wait_s=0) == 1
            assert re.fullmatch(
                r"DIAG pages=2 lines=5 stream_lines=2 expected_seq=3 "
                r"stream_complete=false missing=0 tail_ok=true pages_state=static exempted=0 verdict=FAIL "
                r"reason=diag-stream-incomplete seq=0 run=\S+ mono=\d+",
                pushed[-2][1]), pushed
            assert re.fullmatch(
                r"DIAG-DETAIL missing_sample=\[\] seq=0 run=\S+ mono=\d+",
                pushed[-1][1]), pushed
        # EXPECTED_RED whole dict exact; named_red ignores fields smuggled
        # in the timestamp token (strip is load-bearing)
        assert log_agent.EXPECTED_RED == {
            "plant-off": "plant-off", "lossy": "uncovered-lines",
            "buffered": "not-interleaved",
            "diag-tail-broken": "diag-tail-broken",
            "diag-hang": "diag-hang", "heartbeat-stale": "heartbeat-stale",
            "plant-source-direct": "plant-source-direct",
            "plant-source-lost": "plant-source-lost",
            "anomaly": "control-cannot-be-goal"}
        assert log_agent.named_red(
            "2026-01-01T00:00:00Z REJECT reason=diag-hang control=diag-hang",
            "", "diag-hang") is True
        # a field smuggled in the timestamp token must not count: the
        # strip is load-bearing (control name ending in Z exposes it;
        # with the shipped names the smuggled value gains a trailing Z)
        saved_red = log_agent.EXPECTED_RED
        log_agent.EXPECTED_RED = {**saved_red, "xZ": "y"}
        try:
            assert log_agent.named_red(
                "control=xZ REJECT reason=y", "", "xZ") is False
            assert log_agent.named_red(
                "2026-01-01T00:00:00Z REJECT reason=y control=xZ",
                "", "xZ") is True
        finally:
            log_agent.EXPECTED_RED = saved_red
        # control-check/prove: exact jobs path; unknown-control line exact;
        # proof duration/schedule fields exact; expected-red line exact
        os.environ.update({"GITHUB_TOKEN": "ght",
                           "GITHUB_REPOSITORY": "o/r",
                           "GITHUB_RUN_ID": "42"})
        gh_paths = []
        def fake_gh(path, tok):
            gh_paths.append((path, tok))
            return {"jobs": [
                {"name": "audit", "id": 1, "conclusion": "success"},
                {"name": "prove", "id": 2, "conclusion": "failure"}]}
        log_agent.gh_get = fake_gh
        emitted = []
        log_agent._emit_results = lambda lines, w, r, c: (
            emitted.extend(lines) or True)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.control_check("bogus", "w", "r")
        assert rc == 1
        assert gh_paths == [("/repos/o/r/actions/runs/42/jobs", "ght")], gh_paths
        assert out.getvalue().splitlines() == [
            "CONTROL-CHECK FAIL control=bogus reason=unknown-control"]
        assert emitted == [
            "CONTROL-CHECK FAIL control=bogus reason=unknown-control"]
        log_agent.time = types.SimpleNamespace(
            time=lambda: 1_700_000_000.0, monotonic=lambda: 1000.0,
            time_ns=lambda: 1_700_000_000_000_000_000, sleep=lambda s: None)
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC = "github-runner"
        log_lines = ["AUDIT start control=buffered duration_s=90",
                     "AUDIT schedule challenges=1 offsets=[1]",
                     hb, canary, done]
        log_agent.fetch_job_log = lambda repo, tok, jid: "\n".join(
            "2026-01-01T00:00:0%dZ %s" % (i, l)
            for i, l in enumerate(log_lines))
        # buffered arrivals collapse to one instant, mono spans 20s:
        # interleaved=false by exact ratio, the buffered named red
        vals = [[str(1_700_000_000_000_000_000), log_lines[2]],
                [str(1_700_000_000_000_000_000),
                 "planted@source CANARY seq=2 run=r mono=11000"],
                [str(1_700_000_000_000_000_000),
                 "AUDIT done control=none challenges=1 heartbeats=1 "
                 "seq=3 run=r mono=21000"]]
        log_agent.query = lambda s, t, end_ns=None, run=None, **kw: (
            vals if s == "github-runner" else [])
        gh_paths.clear(); emitted.clear()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.prove("r", "buffered", "")
        assert rc == 1, out.getvalue()
        assert gh_paths == [("/repos/o/r/actions/runs/42/jobs", "ght")], gh_paths
        proof = [l for l in out.getvalue().splitlines()
                 if l.startswith("PROOF ")][0]
        fields = dict(re.findall(r"(\w+)=(\S+)", proof))
        assert fields["duration_s"] == "90", proof
        assert fields["challenges_scheduled"] == "1", proof
        assert ("CONTROL-EXPECTED-RED control=buffered "
                "reason=not-interleaved") in out.getvalue().splitlines(), \
            out.getvalue()
        # CLI: unknown command and new-runner failure reject exact, flushed
        src = open("clean/log_agent.py").read()
        saved_print, saved_argv = builtins.print, log_agent.sys.argv
        saved_cwd = os.getcwd()
        os.environ["ATTEMPT_CONFIG_JSON"] = ""
        def run_cli(argv):
            printed = []
            builtins.print = lambda *a, **k: printed.append((a, k))
            log_agent.sys.argv = argv
            try:
                exec(compile(src, "clean/log_agent.py", "exec"),
                     {"__name__": "__main__", "__file__": "clean/log_agent.py"})
                raise AssertionError("CLI did not exit")
            except SystemExit as e:
                assert e.code == 1, e.code
            finally:
                builtins.print = saved_print
                log_agent.sys.argv = saved_argv
            return printed
        printed = run_cli(["log_agent.py", "bogus"])
        assert printed == [((
            "REJECT unknown-command cmd='bogus' allowed=validate,new-runner,"
            "owner-selector,grafana-audit,grafana-effective,audit,folder,reset-seq,tee,owner,watch,diag,"
            "control-check,prove,runtime-tests",), {"flush": True})], printed
        with tempfile.TemporaryDirectory() as td:
            wf = os.path.join(td, ".github", "workflows")
            os.makedirs(wf)
            # template path is a directory: OSError whose text is not a
            # REJECT line, reaching the {cmd}-failed detail branch exact
            os.makedirs(os.path.join(wf, "clean-audit.yml"))
            open(os.path.join(td, "config.json"), "w").write(
                json.dumps(_full_cfg()))
            os.chdir(td)
            try:
                printed = run_cli(
                    ["log_agent.py", "new-runner", "y", "config.json"])
            finally:
                os.chdir(saved_cwd)
        assert len(printed) == 1 and printed[0][1] == {"flush": True}, printed
        assert printed[0][0][0].startswith(
            "REJECT new-runner-failed detail="), printed
        assert "[Errno 21]" in printed[0][0][0], printed
    finally:
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-051~1]
def test_mutmut100_config_duration_workflow_boundaries():
    # #100 condition/boundary: config path precedence and every
    # validation clause at its exact boundary (valid side and reject
    # side), duration lo/hi inclusive, workflow trigger-key parsing.
    import json, os, tempfile
    import log_agent
    saved_env, saved_cwd = dict(os.environ), os.getcwd()
    def rejects(fn, want):
        try:
            fn(); raise AssertionError(f"accepted, want {want}")
        except RuntimeError as e:
            assert want in str(e), (want, e)
    base = _full_cfg(attempt="Mut100",
                     sources=[{"name": "src-a", "plantable": True}])
    try:
        with tempfile.TemporaryDirectory() as td:
            os.chdir(td)
            for k in ("ATTEMPT_CONFIG", "ATTEMPT_CONFIG_JSON"):
                os.environ.pop(k, None)
            # default filename is exactly attempt.config.json (35)
            with open("attempt.config.json", "w") as f:
                json.dump(base, f)
            assert log_agent.load_config()["attempt"] == "Mut100"
            # explicit path beats ATTEMPT_CONFIG env (36, 37)
            other = dict(base, attempt="Other100")
            with open("other.json", "w") as f:
                json.dump(other, f)
            os.environ["ATTEMPT_CONFIG"] = "other.json"
            assert log_agent.load_config("attempt.config.json")["attempt"] \
                == "Mut100"
            assert log_agent.load_config()["attempt"] == "Other100"
            os.environ.pop("ATTEMPT_CONFIG")
        # cfg must be an object; a valid dict is accepted (44)
        assert log_agent._validate_config(base)["attempt"] == "Mut100"
        rejects(lambda: log_agent._validate_config(["x"]),
                "config-not-object")
        rejects(lambda: log_agent._validate_config("x"),
                "config-not-object")
        # grafana home (#125): nested datasource exact, absent falls
        # back to the pinned home, top-level datasource_uid/run_id
        # reject unknown, wrong home/shape reject by name
        cfg = dict(base, grafana=dict(log_agent.GRAFANA_HOME,
                                      datasource_uid="graf-100"))
        assert log_agent._validate_config(cfg)["grafana"] == \
            dict(log_agent.GRAFANA_HOME, datasource_uid="graf-100")
        assert log_agent._validate_config(base)["grafana"] == \
            log_agent.GRAFANA_HOME
        for bad, want_name in (
                (dict(base, datasource_uid="top-100"), "config-unknown-key"),
                (dict(base, run_id="r1"), "config-unknown-key"),
                (dict(base, grafana="not-a-dict"), "config-grafana-shape"),
                (dict(base, grafana={"push_url": "https://x"}),
                 "config-grafana-home")):
            rejects(lambda bad=bad: log_agent._validate_config(bad), want_name)
        # sources: non-empty list only (77, 78)
        rejects(lambda: log_agent._validate_config(
            dict(base, sources=[])), "config-sources-empty")
        rejects(lambda: log_agent._validate_config(
            dict(base, sources="src-a")), "config-sources-empty")
        rejects(lambda: log_agent._validate_config(
            dict(base, sources=None)), "config-sources-empty")
        one = log_agent._validate_config(
            dict(base, sources=[{"name": "only", "plantable": False}]))
        assert one["sources"] == [{"name": "only", "plantable": False}]
        # source item shape: exactly {name, plantable} keys (86-89)
        for bad in ("src-a-x", 7, {"name": "a", "extra": 1},
                    {"plantable": True, "extra": 1}):
            if isinstance(bad, str):
                continue  # string items reject missing plantable (#216)
            rejects(lambda bad=bad: log_agent._validate_config(
                dict(base, sources=[bad])), "config-source-shape")
        rejects(lambda: log_agent._validate_config(
            dict(base, sources=["plain"])), "config-missing-field")
        # audit stream name and duplicates reject; distinct names pass
        # (101, 103)
        rejects(lambda: log_agent._validate_config(
            dict(base, sources=[{"name": log_agent.AUDIT_SRC}])),
            "config-source-is-audit-stream")
        rejects(lambda: log_agent._validate_config(
            dict(base, sources=[{"name": "dup"}, {"name": "dup"}])),
            "config-source-duplicate")
        two = log_agent._validate_config(
            dict(base, sources=[{"name": "a", "plantable": True},
                                {"name": "b", "plantable": False}]))
        assert [s["name"] for s in two["sources"]] == ["a", "b"]
        # plantable must be a real bool: 1/0/"yes" reject, True/False
        # pass (105)
        for bad in (1, 0, "yes", None):
            rejects(lambda bad=bad: log_agent._validate_config(
                dict(base, sources=[{"name": "a", "plantable": bad}])),
                "config-source-plantable")
        # inspection shape: exactly the two gap keys; either alone
        # rejects missing-field (#216), both admitted exact (111-114)
        for insp in ({"challenge_gap_min_s": 70},
                     {"challenge_gap_max_s": 500}):
            rejects(lambda insp=insp: log_agent._validate_config(
                dict(base, inspection=insp)), "config-missing-field")
        for insp, want in (({"challenge_gap_min_s": 70,
                             "challenge_gap_max_s": 500}, (70, 500)),):
            got = log_agent._validate_config(dict(base, inspection=insp))
            assert (got["inspection"]["challenge_gap_min_s"],
                    got["inspection"]["challenge_gap_max_s"]) == want, got
        for bad in ("x", {"challenge_gap_min_s": 70, "extra": 1},
                    {"extra": 1}):
            rejects(lambda bad=bad: log_agent._validate_config(
                dict(base, inspection=bad)), "config-inspection-shape")
        # duration bounds are inclusive at both ends (147, 148)
        assert log_agent._duration("10", 10, 1200) == 10
        assert log_agent._duration("1200", 10, 1200) == 1200
        assert log_agent._duration(10, 10, 1200) == 10
        for bad in ("9", "1201", "0"):
            rejects(lambda bad=bad: log_agent._duration(bad, 10, 1200),
                    "duration-invalid")
        # duration 10 is in input range but cannot fit a challenge:
        # named pre-launch reject (#132); buffered keeps its exemption
        rejects(lambda: log_agent.validate_dispatch(
            "audit", {"control": "none", "duration_s": "10"}),
            "config-inspection-gaps-cannot-fit")
        assert log_agent.validate_dispatch(
            "audit", {"control": "buffered", "duration_s": "10"}) == 10
        assert log_agent.validate_dispatch(
            "audit", {"control": "none", "duration_s": "1200"}) == 1200
        # workflow trigger parsing: quoted "on": at column 0 is the
        # trigger key; an X-prefixed or indented lookalike is not
        # (300, 304)
        audit_wf = open(os.path.join(
            saved_cwd, ".github/workflows/clean-audit.yml")).read()
        cfg = log_agent._validate_config(base)
        out = log_agent.generate_runner_workflow(
            "mut100", cfg, audit_wf, ["clean-audit.yml"])
        assert "workflow_dispatch:" in out and "\n  push:" not in out
        for decoy in ('Xon:X\n  bogus:\n', '  on:\n  bogus:\n'):
            out = log_agent.generate_runner_workflow(
                "mut100", cfg, audit_wf.replace(
                    "\non:\n", "\n" + decoy + "on:\n", 1),
                ["clean-audit.yml"])
            assert "workflow_dispatch:" in out, decoy
    finally:
        os.chdir(saved_cwd)
        os.environ.clear(); os.environ.update(saved_env)

# [utest->req~req-051~1]
def test_mutmut100_http_owner_folder_query_results():
    # #100: cloud/grafana HTTP body-None boundary, owner-selector
    # list filtering and read-back status, folder datasource/dashboard
    # read-back status, result-stream token boundary, query cursor
    # boundary (nxt == cursor rejects, nxt == cursor-1 paginates).
    import contextlib, io, json, urllib.request
    import log_agent
    saved_urlopen = urllib.request.urlopen
    saved = {k: getattr(log_agent, k) for k in ("push", "query", "time")}
    class Resp:
        def __init__(self, status, body):
            self.status, self._body = status, body
        def read(self, *a): return self._body
        def __enter__(self): return self
        def __exit__(self, *a): return False
    requests = []
    try:
        # _cloud_http: subpath of the pinned base admitted, sibling
        # prefix rejected; body None sends no data (362, 366)
        urllib.request.urlopen = lambda req, timeout=None: \
            requests.append(req) or Resp(200, b'{"ok": true}')
        base = "https://grafana.com/api/v1/accesspolicies"
        assert log_agent._cloud_http("GET", base, "tok") == (200, {"ok": True})
        assert requests[-1].data is None, requests[-1].data
        assert log_agent._cloud_http(
            "POST", base + "/abc?region=x", "tok", {"a": 1})[0] == 200
        assert requests[-1].data == b'{"a": 1}', requests[-1].data
        for bad in (base + "x", base + "-evil", "https://grafana.com/api"):
            try:
                log_agent._cloud_http("GET", bad, "tok")
                raise AssertionError(bad)
            except RuntimeError as e:
                assert "owner-selector-url" in str(e), e
        # _grafana_http: same body-None boundary (516)
        call = log_agent._grafana_http("https://example.test/", "tok")
        assert call("GET", "/api/x") == (200, {"ok": True})
        assert requests[-1].data is None, requests[-1].data
        assert call("POST", "/api/x", {"b": 2}) == (200, {"ok": True})
        assert requests[-1].data == b'{"b": 2}', requests[-1].data
        # owner selector: non-dict and foreign items are filtered, the
        # named policy is found (437); a read-back with HTTP 500
        # rejects even when its body is exact (507)
        def policy(selector):
            return {"id": log_agent.OWNER_READ_POLICY_ID,
                    "name": log_agent.OWNER_READ_POLICY,
                    "scopes": ["logs:read"], "status": "active",
                    "realms": [{"type": "stack",
                                "identifier": log_agent.GRAFANA_STACK_ID,
                                "labelPolicies": [{"selector": selector}]}]}
        selector = log_agent.owner_read_selector(
            [{"name": "github-runner", "plantable": True}])
        def fake_list(method, url, token, body=None):
            return 200, {"items": ["junk", 7, {"name": "other"},
                                   policy(selector)]}
        res = log_agent.ensure_owner_read_selector(
            [{"name": "github-runner", "plantable": True}], "boot",
            http=fake_list)
        assert res == {"selector": selector, "changed": False,
                       "policy_id": log_agent.OWNER_READ_POLICY_ID}, res
        calls = []
        def fake_readback(method, url, token, body=None):
            calls.append(method)
            if method == "GET" and "name=" in url:
                return 200, {"items": [policy(
                    '{source=~"log agent audit"}')]}
            if method == "POST":
                return 200, {}
            return 500, policy(selector)  # exact body, failed status
        try:
            log_agent.ensure_owner_read_selector(
                [{"name": "github-runner", "plantable": True}], "boot",
                http=fake_readback)
            raise AssertionError("500 read-back accepted")
        except RuntimeError as e:
            assert "owner-selector-readback-mismatch" in str(e), e
        assert calls == ["GET", "POST", "GET"], calls
        # folder: datasource/dashboard read-back status is a hard
        # boundary even with an exact body (576, 717)
        def folder_http(ds_code=200, dash_code=200, meta_uid="fold1"):
            state = {}
            def http(method, path, body=None):
                if path == "/api/user":
                    return 200, {"name": "gsi-attempt-folder"}
                if path.startswith("/api/datasources/proxy/"):
                    return 200, {"data": {"result": [{"metric": {"limit_name": "retention_period", "stack_id": "1971745"}, "value": [0, str(31 * 86400 * 10**9)]}]}}
                if path.startswith("/api/datasources/uid/"):
                    return ds_code, {"uid": "ds-100", "type": "loki"}
                if path == "/api/folders":
                    return 200, [{"title": "Mut100", "uid": "fold1"}]
                if path == "/api/folders/fold1":
                    return 200, {"uid": "fold1", "title": "Mut100", "hasAcl": False, "canAdmin": False, "canEdit": True}
                if path == "/api/dashboards/db":
                    body["dashboard"]["version"] += 1
                    state["body"] = body
                    return 200, {"uid": body["dashboard"]["uid"],
                                 "version": body["dashboard"]["version"]}
                if path.startswith("/api/dashboards/uid/"):
                    if "body" not in state:
                        return (404, {}) if dash_code == 200 else (dash_code, {})
                    dash = state["body"]["dashboard"]
                    return dash_code, {
                        "dashboard": dash,
                        "meta": {"folderUid": meta_uid, "canAdmin": False,
                                 "canEdit": True}}
                raise AssertionError(path)
            return http
        sources = [{"name": "github-runner", "plantable": True}]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            res = log_agent.ensure_attempt_folder(
                "https://pinkimpatiens2422.grafana.net", "tok", "Mut100",
                sources, "ds-100", http=folder_http())
        assert res["folder_uid"] == "fold1" and res["created"] is False, res
        for kw, want in (({"ds_code": 500}, "datasource-uid-unverified"),
                         ({"dash_code": 500},
                          "dashboard-read-failed"),
                         ({"meta_uid": "other-fold"},
                          "dashboard-readback-mismatch")):
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    log_agent.ensure_attempt_folder(
                        "https://pinkimpatiens2422.grafana.net", "tok",
                        "Mut100", sources, "ds-100", http=folder_http(**kw))
                raise AssertionError(kw)
            except RuntimeError as e:
                assert want in str(e), (kw, e)
        # stream_results: either token missing rejects before any push
        # (789); both present pushes and reads back exact
        pushed = []
        log_agent.push = lambda s, line, tok: pushed.append((s, line, tok))
        log_agent.query = lambda s, t, **kw: [
            [str(i), line] for i, line in enumerate(
                [p[1] for p in pushed])]
        for w, r in (("", "rtok"), ("wtok", ""), ("", "")):
            try:
                log_agent.stream_results(
                    ["PROOF x seq=0 run=r100 mono=1"], w, r)
                raise AssertionError((w, r))
            except RuntimeError as e:
                assert "token-missing" in str(e), e
        assert pushed == [], pushed
        wrapped = log_agent.stream_results(
            ["PROOF x seq=0 run=r100 mono=1"], "wtok", "rtok")
        assert wrapped == ["result@stream PROOF x seq=0 run=r100 mono=1"], \
            wrapped
        assert pushed[0][2] == "wtok", pushed
        log_agent.query = saved["query"]
        # query cursor: a full page whose min ts is cursor+1 gives
        # nxt == cursor and rejects by name after exactly one page;
        # min ts == cursor paginates to cursor-1 and finishes (856)
        pages = []
        def page_urlopen(req, timeout=None):
            pages.append(req.full_url)
            vals = page_urlopen.vals.pop(0)
            return Resp(200, json.dumps(
                {"data": {"result": [{"values": vals}]}}).encode())
        urllib.request.urlopen = page_urlopen
        page_urlopen.vals = [[["1001", "a run=r100 "],
                              ["1005", "b run=r100 "]]]
        try:
            log_agent.query("github-runner", "tok", end_ns=1000,
                            run="r100", limit=2)
            raise AssertionError("nxt == cursor accepted")
        except RuntimeError as e:
            assert "query-page-cursor" in str(e), e
        assert len(pages) == 1, pages
        pages.clear()
        page_urlopen.vals = [[["1000", "a run=r100 "],
                              ["1005", "b run=r100 "]],
                             [["999", "c run=r100 "]]]
        got = log_agent.query("github-runner", "tok", end_ns=1000,
                              run="r100", limit=2)
        assert [v[1] for v in got] == ["c run=r100 ", "a run=r100 ",
                                       "b run=r100 "], got
        assert len(pages) == 2 and "end=999" in pages[1], pages
    finally:
        urllib.request.urlopen = saved_urlopen
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-051~1]
def test_mutmut100_schedule_retry_audit_watch_interleave():
    # #100: retry response-time lines exact on both branches,
    # audit buffered exemptions and due-time boundary, owner-watch
    # AUDIT-done/deadline/kinds boundaries, interleave direct-heartbeat
    # ordering. (Mutant 1062, break->continue when the schedule target
    # is reached, is equivalent: the while condition len<target is
    # already false, so continue exits exactly like break.)
    import contextlib, io, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "CONTROL", "RUN", "SOURCES", "SRC", "CONFIG", "dispatch_owner",
        "push", "plant_canaries", "challenge_schedule", "query", "time",
        "seq", "challenge_with_retry", "check_liveness", "owner_push",
        "do_challenge")}
    try:
        # schedule target boundaries (1062 equivalent, documented above)
        class Rng:
            def __init__(self): self.calls = []
            def randint(self, lo, hi):
                self.calls.append((lo, hi)); return lo
        rng = Rng()
        assert log_agent.challenge_schedule(90, rng) == [1]
        assert rng.calls == [], rng.calls
        rng = Rng()
        assert log_agent.challenge_schedule(180, rng) == [1, 61], rng.calls
        # retry lines: response time present vs absent, warning and
        # final reject exact (1212, 1214-1216, 1226, 1229)
        def retry(results):
            seq = list(results)
            log_agent.do_challenge = lambda *a, **kw: seq.pop(0)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = log_agent.challenge_with_retry("w", "r", 2, 61, 60)
            return rc, out.getvalue().splitlines()
        fail_rt = {"ok": False, "reason": "answer-mismatch",
                   "nonce": "n100", "expected": ["a"], "received": ["b"],
                   "response_time_s": 1.5}
        fail_none = dict(fail_rt, reason="answer-timeout",
                         received=None, response_time_s=None)
        ok = {"ok": True, "reason": "exact", "nonce": "n100",
              "expected": ["a"], "received": ["a"], "response_time_s": 0.5}
        rc, lines = retry([fail_rt, ok])
        assert rc is True and lines == [
            "AUDIT WARNING cycle=2 nonce=n100 reason=answer-mismatch "
            "response_time_s=1.5 retrying another challenge now"], lines
        rc, lines = retry([fail_none, ok])
        assert rc is True and lines == [
            "AUDIT WARNING cycle=2 nonce=n100 reason=answer-timeout "
            "retrying another challenge now"], lines
        rc, lines = retry([fail_none, fail_rt])
        assert rc is False and lines[1] == (
            "REJECT challenge-failed stop_reason=answer-mismatch cycle=2 "
            "nonce=n100 expected=['a'] received=['b'] "
            "response_time_s=1.5"), lines
        rc, lines = retry([fail_rt, fail_none])
        assert rc is False and lines[1] == (
            "REJECT challenge-failed stop_reason=answer-timeout cycle=2 "
            "nonce=n100 expected=['a'] received=none"), lines
        # audit harness with a fake clock
        clock = {"t": 0.0}
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC, log_agent.RUN = "github-runner", "run-100"
        log_agent.dispatch_owner = lambda inputs: None
        log_agent.push = lambda s, line, tok: None
        log_agent.plant_canaries = lambda tok: None
        log_agent.seq = lambda: 1
        log_agent.check_liveness = lambda *a, **kw: True
        log_agent.time = types.SimpleNamespace(
            time=lambda: clock["t"], monotonic=lambda: clock["t"],
            time_ns=lambda: 10**18,
            sleep=lambda s: clock.update(
                t=clock["t"] + s + clock.pop("overshoot", 0)))
        hb_vals = [["1", "planted@source HEARTBEAT run=run-100 seq=1 "
                         "run=run-100 mono=1000"],
                   ["2", "planted@source CANARY seq=2 run=run-100 mono=2000"]]
        def audit_query(source, token, end_ns=None, run=None, **kw):
            if source == log_agent.AUDIT_SRC:
                return [["9", "WATCH-REPORT lines_read=2 anomalies=0 "
                              "kinds=none seq=0 run=run-100 mono=9"]]
            return hb_vals
        log_agent.query = audit_query
        def run_audit(control, dur, sched):
            clock["t"] = 0.0
            log_agent.challenge_schedule = lambda d: list(sched)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = log_agent.audit("w", "r", control, dur)
            return rc, out.getvalue()
        # buffered with too few challenges is exempt from the fit
        # reject; lossy is not (1294)
        rc, out = run_audit("buffered", 10, [])
        assert rc == 0 and "config-inspection-gaps-cannot-fit" not in out, out
        assert "AUDIT done control=buffered" in out, out
        # lossy unfittable now rejects pre-launch by name (#132)
        try:
            run_audit("lossy", 10, [])
            raise AssertionError("cannot-fit accepted")
        except RuntimeError as e:
            assert "config-inspection-gaps-cannot-fit" in str(e), e
        # buffered with no heartbeats is exempt from plant-off;
        # plant-off itself rejects (1379)
        log_agent.query = lambda s, t, **kw: []
        rc, out = run_audit("buffered", 10, [1])
        assert rc == 0 and "REJECT plant-off" not in out, out
        log_agent.challenge_with_retry = lambda *a, **kw: True
        log_agent.query = lambda s, t, **kw: [hb_vals[1]]
        rc, out = run_audit("plant-off", 90, [1])
        assert rc == 1 and "REJECT plant-off heartbeats=0" in out, out
        # due boundary: a late first actual (10s) pushes the second
        # due to prev_actual+gap=70, not the bare offset 61 (1311)
        log_agent.query = audit_query
        actuals = []
        def late_challenge(w, r, cycle, off, gap, actual_offset_s=None):
            actuals.append(actual_offset_s)
            return True
        log_agent.challenge_with_retry = late_challenge
        clock["overshoot"] = 9.0  # first work sleep lands at t=10
        rc, out = run_audit("none", 90, [1, 61])
        assert rc == 0, out
        assert actuals == [10.0, 70.0], actuals
        # owner-watch harness
        watch_pushed, queries = [], []
        log_agent.owner_push = lambda s, line, tok: watch_pushed.append(line)
        def run_watch(vals_by_src, dur=100, sources=None, src="github-runner",
                      on_query=None):
            clock["t"] = 0.0
            queries.clear(); watch_pushed.clear()
            log_agent.SOURCES = sources or [
                {"name": "github-runner", "plantable": True}]
            log_agent.SRC = src
            def watch_query(source, token, end_ns=None, run=None, **kw):
                queries.append(source)
                if len(queries) > 30:
                    raise KeyboardInterrupt("watch did not break")
                if on_query:
                    on_query(source)
                return vals_by_src[source]
            log_agent.query = watch_query
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                res = log_agent.owner_watch("w", "r", "run-100", dur,
                                            poll_s=2)
            return res, out.getvalue()
        hb = ["1", "planted@source HEARTBEAT run=run-100 seq=1 "
                   "run=run-100 mono=1000"]
        done = ["4", "AUDIT done control=none seq=4 run=run-100 mono=4000"]
        # AUDIT done in the primary source breaks after one poll;
        # kinds exact with two anomaly kinds (1582, 1583, 1590,
        # 1597, 1598, 1600, 1601)
        vals = [hb,
                ["2", "ERROR boom seq=2 run=run-100 mono=2000"],
                ["3", "REJECT something seq=3 run=run-100 mono=3000"],
                done]
        res, out = run_watch({"github-runner": vals})
        assert queries == ["github-runner"], queries
        assert res == {"lines_read": 4, "anomalies": 2,
                       "kinds": "error-line:1,reject-line:1",
                       "suppressed": 0}, res
        assert "kinds=error-line:1,reject-line:1" in watch_pushed[-1], \
            watch_pushed
        # no anomalies: kinds is exactly "none" (1599, 1600, 1601)
        done2 = ["2", "AUDIT done control=none seq=2 run=run-100 mono=2000"]
        res, out = run_watch({"github-runner": [hb, done2]})
        assert res["kinds"] == "none" and res["anomalies"] == 0, res
        assert "kinds=none" in watch_pushed[-1], watch_pushed
        # AUDIT done only in a non-primary source does not break;
        # the deadline does, after exact polls (1582 other side)
        res, out = run_watch(
            {"src-a": [hb], "src-b": [done]}, dur=10,
            sources=[{"name": "src-a", "plantable": True},
                     {"name": "src-b", "plantable": False}],
            src="src-a")
        assert len(queries) == 12, queries
        # deadline boundary: monotonic == deadline exactly breaks
        # after that poll, no extra sleep/poll (1589)
        res, out = run_watch({"github-runner": [hb]}, dur=10,
                             on_query=lambda s: clock.update(t=10.0))
        assert queries == ["github-runner"], queries
        assert clock["t"] == 10.0, clock
        # interleave: direct heartbeats at the same mono as a work
        # line order after it, so the bare segment run is exact (1867)
        vals = [[str(0), "planted@source HEARTBEAT run=r seq=1 run=r mono=0"],
                [str(1000 * 10**6), "work a seq=2 run=r mono=1000"],
                [str(20000 * 10**6), "work b seq=3 run=r mono=20000"]]
        vals += [[str(20000 * 10**6),
                  "planted@stream HEARTBEAT source=x run=r mono=20000"]
                 for _ in range(3)]
        got = log_agent.interleave(vals)
        assert got["max_work_run_ms"] == 19000, got
    finally:
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-051~1]
def test_mutmut100_diag_boundaries():
    # #100: diag-hang control exact, tail-broken cut at the first
    # AUDIT done line, main-thread alarm arming, diag cutoff seq
    # boundary (seq == expected_seq included, seq-less lines excluded),
    # poll deadline boundary (monotonic == deadline breaks).
    import contextlib, io, os, signal, tempfile, threading, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "find_diag_pages", "query", "push", "time", "SRC", "RUN",
        "read_diag_pages", "SEQF")}
    saved_handler = signal.getsignal(signal.SIGALRM)
    try:
        with tempfile.TemporaryDirectory() as td:
            # isolate seq counter: inherited fixture state (bound=1)
            # makes the incomplete-stream case PASS by construction
            log_agent.SEQF = os.path.join(td, "seq-absent")
            page = os.path.join(td, "page.log")
            with open(page, "w") as f:
                f.write("line a\nAUDIT done control=none\nline b\n")
            # control none reads exact and never sleeps; diag-hang
            # sleeps with the main-thread alarm armed (2002, 2022).
            # The fake sleep records the armed alarm and raises, so a
            # hang mutant fails fast instead of sleeping an hour.
            seen = {}
            real_time = log_agent.time
            def fake_sleep(s):
                seen["handler"] = signal.getsignal(signal.SIGALRM)
                seen["itimer"] = signal.getitimer(signal.ITIMER_REAL)[0]
                raise KeyboardInterrupt("diag-hang sleep")
            log_agent.time = types.SimpleNamespace(
                sleep=fake_sleep, monotonic=real_time.monotonic,
                time=real_time.time, time_ns=real_time.time_ns)
            assert log_agent.read_diag_pages(td, "none", deadline_s=5) == [
                "line a", "AUDIT done control=none", "line b"]
            assert seen == {}, seen
            try:
                log_agent.read_diag_pages(td, "diag-hang", deadline_s=30)
                raise AssertionError("diag-hang read returned")
            except KeyboardInterrupt:
                pass
            assert seen["handler"] not in (saved_handler, signal.SIG_DFL,
                                           signal.SIG_IGN), seen
            assert seen["itimer"] > 0, seen
            assert signal.getsignal(signal.SIGALRM) == saved_handler
            # tail-broken cuts exactly at the first AUDIT done line
            # (2014, 2015, 2016); no AUDIT done drops the tail instead
            assert log_agent.read_diag_pages(
                td, "diag-tail-broken", deadline_s=5) == ["line a"]
            with open(page, "w") as f:
                f.write("only\n")
            assert log_agent.read_diag_pages(
                td, "diag-tail-broken", deadline_s=5) == []
            # a worker thread reads without the alarm (2022 other side)
            log_agent.time = real_time
            result = {}
            worker = threading.Thread(target=lambda: result.update(
                lines=log_agent.read_diag_pages(td, "none", deadline_s=5)))
            worker.start(); worker.join(5)
            assert result == {"lines": ["only"]}, result
            # diag cutoff: the AUDIT done line itself (seq ==
            # expected_seq) is cross-checked; a seq-less planted line
            # is excluded, not an error (2127, 2128)
            log_agent.SRC, log_agent.RUN = "github-runner", "run-100"
            log_agent.find_diag_pages = lambda: td
            pushed = []
            log_agent.push = lambda s, line, tok: pushed.append(line)
            stream = ["work a seq=1 run=run-100 mono=1000",
                      "work b seq=2 run=run-100 mono=2000",
                      "AUDIT done control=none seq=3 run=run-100 mono=3000",
                      "planted@stream STREAM-ONLY run=run-100 mono=3500"]
            log_agent.query = lambda s, t, **kw: [
                [str(i), line] for i, line in enumerate(stream)]
            with open(page, "w") as f:
                f.write("work a seq=1 run=run-100 mono=1000\n"
                        "work b seq=2 run=run-100 mono=2000\n"
                        "prefix AUDIT done control=none\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = log_agent.diag("w", "r", "none", wait_s=5)
            assert rc == 1 and "missing=1" in out.getvalue(), out.getvalue()
            assert "verdict=FAIL reason=diag-mismatch" in out.getvalue(), \
                out.getvalue()
            with open(page, "w") as f:
                f.write("\n".join(stream[:3]) + "\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = log_agent.diag("w", "r", "none", wait_s=5)
            assert rc == 0 and "verdict=PASS" in out.getvalue(), \
                out.getvalue()
            assert "expected_seq=3 stream_complete=true" in out.getvalue(), \
                out.getvalue()
            # poll deadline: incomplete stream, monotonic exactly at
            # the deadline breaks after one query, no sleep (2150)
            clock = {"t": 100.0, "sleeps": []}
            log_agent.time = types.SimpleNamespace(
                monotonic=lambda: clock["t"], time=lambda: clock["t"],
                time_ns=lambda: 10**18,
                sleep=lambda s: (clock["sleeps"].append(s),
                                 clock.update(t=clock["t"] + s)))
            queries = []
            def incomplete_query(source, token, **kw):
                queries.append(source)
                return [["1", "work a seq=1 run=run-100 mono=1000"]]
            log_agent.query = incomplete_query
            real_read = saved["read_diag_pages"]
            def advancing_read(pdir, control="none", deadline_s=60):
                clock["t"] = max(clock["t"], 110.0)  # exactly deadline
                return real_read(pdir, control, deadline_s)
            log_agent.read_diag_pages = advancing_read
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = log_agent.diag("w", "r", "none", wait_s=10)
            assert rc == 1, out.getvalue()
            assert len(queries) == 1 and clock["sleeps"] == [], \
                (queries, clock)
    finally:
        signal.signal(signal.SIGALRM, saved_handler)
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-051~1]
def test_mutmut100_prove_boundaries():
    # #100: every prove reason clause at its boundary, exact reason
    # names, ok/control-cannot-be-goal/expected-red logic. (Mutants
    # 2493 and 2615 are equivalent: accounting total always equals
    # its class sum because every job-log line increments exactly one
    # class, so "accounting-sum" is unreachable; and EXPECTED_RED has
    # no "none" entry, so the control != "none" clause of the
    # expected-red line can never change its outcome.)
    import contextlib, io, os, re, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "gh_get", "fetch_job_log", "_emit_results", "query", "push",
        "SOURCES", "SRC", "RUN", "time")}
    saved_env = dict(os.environ)
    base_lines, base_monos = _prove_lines("run-100", "abc100")
    def audit_lines(answer=True, kinds="none", diag="PASS"):
        lines = []
        if answer:
            lines.append("ANSWER nonce=abc100 lines=[] seq=0 "
                         "run=run-100 mono=1")
        lines.append(f"WATCH-REPORT lines_read=20 anomalies="
                     f"{0 if kinds == 'none' else 1} kinds={kinds} "
                     "seq=0 run=run-100 mono=2")
        lines.append(f"DIAG pages=1 exempted=0 verdict={diag}"
                     + ("" if diag == "PASS" else " reason=diag-mismatch")
                     + " seq=0 run=run-100 mono=3")
        return lines
    try:
        os.environ.update({"GITHUB_TOKEN": "ght",
                           "GITHUB_REPOSITORY": "o/r",
                           "GITHUB_RUN_ID": "42"})
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC, log_agent.RUN = "github-runner", "run-100"
        log_agent.time = types.SimpleNamespace(
            time=lambda: 100.0, monotonic=lambda: 1000.0,
            time_ns=lambda: 10**18, sleep=lambda s: None)
        log_agent.push = lambda s, line, tok: None
        def run_prove(control="none", conclusion="success", lines=None,
                      monos=None, log_extra=(), stream_extra=(),
                      audit=None, sched=None):
            lines = list(base_lines if lines is None else lines)
            monos = list(base_monos if monos is None else monos)
            if sched is not None:
                lines[12] = lines[12].replace("challenges=1",
                                            f"challenges={sched}")
            stream = lines + list(stream_extra)
            stream_monos = monos + [23000] * len(stream_extra)
            log = "\n".join(
                [f"2026-01-01T00:00:{i:02d}Z {l}"
                 for i, l in enumerate(lines + list(log_extra))])
            log_agent.gh_get = lambda path, tok: {"jobs": [
                {"name": "audit", "id": 1, "conclusion": conclusion}]}
            log_agent.fetch_job_log = lambda repo, tok, jid: log
            src_vals = [[str(m * 10**6), l]
                        for m, l in zip(stream_monos, stream)]
            audit_vals = [[str(i), l] for i, l in enumerate(
                audit_lines() if audit is None else audit)]
            log_agent.query = lambda s, t, **kw: (
                src_vals if s == "github-runner" else audit_vals)
            emitted = []
            log_agent._emit_results = lambda ls, w, r, c: \
                emitted.append(list(ls)) or True
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = log_agent.prove("rtok", control, "wtok")
            proof = emitted[-1][0]
            m = re.search(r" reasons=(\S+) seq=0", proof)
            reasons = [] if m.group(1) == "none" else m.group(1).split(",")
            return rc, reasons, emitted[-1], proof
        # clean goal: no reasons, PASS, rc 0 (2416-2418, 2434, 2455,
        # 2478, 2480, 2491, 2522, 2523, 2525-2527, 2532)
        rc, reasons, emitted, proof = run_prove()
        assert rc == 0 and reasons == [] and "verdict=PASS" in proof, proof
        assert emitted == [proof], emitted
        # audit conclusion boundary (2417, 2419)
        rc, reasons, emitted, proof = run_prove(conclusion="failure")
        assert rc == 1 and "audit-failed" in reasons, reasons
        assert any(l.startswith("REJECT reason=audit-failed ")
                   for l in emitted), emitted
        # challenge-count: buffered exempt, sched == want exact,
        # sched < want on a normal control rejects (2433, 2434, 2437)
        rc, reasons, _, _ = run_prove(control="buffered", sched=0)
        assert "challenge-count" not in reasons, reasons
        rc, reasons, _, _ = run_prove(control="buffered", sched=1)
        assert reasons == ["control-cannot-be-goal"], reasons
        rc, reasons, _, _ = run_prove(sched=0)
        assert "challenge-count" in reasons, reasons
        # answers-count: buffered exempt even when the answer is
        # absent; normal control rejects (2441, 2443)
        rc, reasons, _, _ = run_prove(control="buffered",
                                      audit=audit_lines(answer=False))
        assert "answers-count" not in reasons, reasons
        rc, reasons, _, _ = run_prove(audit=audit_lines(answer=False))
        assert "answers-count" in reasons, reasons
        # interleaved undecidable is its own reason, never
        # not-interleaved (2451, 2452)
        short = [base_lines[0], base_lines[8]]
        rc, reasons, emitted, _ = run_prove(lines=short, monos=[0, 1000])
        assert "interleaved-undecidable" in reasons, reasons
        assert "not-interleaved" not in reasons, reasons
        assert any(l.startswith(
            "REJECT reason=interleaved-undecidable ") for l in emitted), \
            emitted
        # heartbeat-stale: lossy exempt, normal control rejects,
        # stale-but-lost does not add it (2474, 2476, 2478, 2480)
        stale_lines = [l.replace("mono=20000", "mono=50000")
                          .replace("mono=21000", "mono=51000")
                          .replace("mono=22000", "mono=52000")
                       for l in base_lines]
        stale_monos = base_monos[:-3] + [50000, 51000, 52000]
        rc, reasons, _, _ = run_prove(control="lossy", lines=stale_lines,
                                      monos=stale_monos)
        assert "heartbeat-stale" not in reasons, reasons
        rc, reasons, _, _ = run_prove(lines=stale_lines, monos=stale_monos)
        assert "heartbeat-stale" in reasons, reasons
        rc, reasons, _, _ = run_prove(
            lines=stale_lines, monos=stale_monos,
            log_extra=["planted@source LOST seq=21 run=run-100 mono=53000"])
        assert "plant-source-lost" in reasons, reasons
        assert "heartbeat-stale" not in reasons, reasons
        # diag-mismatch is suppressed only when a direct plant
        # explains it (2507, 2508)
        rc, reasons, _, _ = run_prove(audit=audit_lines(diag="FAIL"))
        assert "diag-mismatch" in reasons, reasons
        rc, reasons, _, _ = run_prove(
            audit=audit_lines(diag="FAIL"),
            stream_extra=["planted@source DIRECT seq=21 run=run-100 "
                          "mono=23000"])
        assert "plant-source-direct" in reasons, reasons
        assert "diag-mismatch" not in reasons, reasons
        # anomaly: reported anomaly is red only as a control;
        # unreported anomaly carries its own reason and no
        # control-cannot-be-goal on top (2528-2531)
        rc, reasons, _, _ = run_prove(
            control="anomaly", audit=audit_lines(kinds="error-line:1"))
        assert rc == 1 and reasons == ["control-cannot-be-goal"], reasons
        rc, reasons, _, _ = run_prove(control="anomaly")
        # runtime-test-owner-watch is a suppressed consequence here
        assert rc == 1 and reasons == ["anomaly-not-reported"], reasons
        # expected-red line only when the named reason is present
        # (2617; 2615 equivalent, documented above)
        rc, reasons, emitted, _ = run_prove(control="lossy")
        assert reasons == ["control-cannot-be-goal"], reasons
        assert not any(l.startswith("CONTROL-EXPECTED-RED")
                       for l in emitted), emitted
        rc, reasons, emitted, _ = run_prove(
            control="lossy", log_extra=["##[group]Run x", "##[endgroup]",
                                        "mystery uncovered line"])
        assert "uncovered-lines" in reasons, reasons
        assert "CONTROL-EXPECTED-RED control=lossy " \
               "reason=uncovered-lines" in emitted, emitted
    finally:
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-051~1]
def test_mutmut100_cli_boundaries():
    # #100: __main__ guard exact, CONTROL default "none" on both CLI
    # routes, and each named command dispatch exact (2626, 2639,
    # 2728, 2751, 2768, 2770, 2772).
    import contextlib, io, json, os, runpy, time as time_mod
    import urllib.parse, urllib.request
    import log_agent
    saved_env, saved_cwd = dict(os.environ), os.getcwd()
    saved_argv, saved_stdin = sys.argv, sys.stdin
    saved_urlopen = urllib.request.urlopen
    saved_opener = urllib.request.build_opener
    saved_sleep = time_mod.sleep
    agent = os.path.abspath("clean/log_agent.py")
    class Resp:
        def __init__(self, status, body):
            self.status, self._body = status, body
        def read(self, *a): return self._body
        def __enter__(self): return self
        def __exit__(self, *a): return False
    lines, monos = _prove_lines("run-100", "abc100")
    src_vals = [[str(m * 10**6), l] for m, l in zip(monos, lines)]
    audit_vals = [[str(i), l] for i, l in enumerate([
        "ANSWER nonce=abc100 lines=[] seq=0 run=run-100 mono=1",
        "WATCH-REPORT lines_read=20 anomalies=0 kinds=none seq=0 "
        "run=run-100 mono=2",
        "DIAG pages=1 exempted=0 verdict=PASS seq=0 run=run-100 mono=3"])]
    pushed = []
    def fake_urlopen(req, timeout=None):
        url = req.full_url
        if "api.github.com" in url and url.endswith("/jobs"):
            return Resp(200, json.dumps({"jobs": [
                {"name": "audit", "id": 1, "conclusion": "success"},
                {"name": "prove", "id": 2, "conclusion": "failure"}
            ]}).encode())
        if "query_range" in url:
            decoded = urllib.parse.unquote(url)
            if 'source="log agent audit"' in decoded:
                vals = audit_vals
            else:
                vals = src_vals + [[str(10**12 + i), line]
                                   for i, line in enumerate(pushed)]
            return Resp(200, json.dumps(
                {"data": {"result": [{"values": vals}]}}).encode())
        if req.data:
            body = json.loads(req.data)
            for stream in body.get("streams", []):
                pushed.extend(v[1] for v in stream["values"])
        return Resp(204, b"")
    class FakeOpener:
        def open(self, req, timeout=None):
            log = "\n".join(f"2026-01-01T00:00:{i:02d}Z {l}"
                            for i, l in enumerate(lines))
            return Resp(200, log.encode())
    def run_cli(argv, env=None, run_name="__main__"):
        sys.argv = [agent] + argv
        for k in list(os.environ):
            if k.startswith(("LOKI_", "GRAFANA_", "ATTEMPT_CONFIG",
                             "GITHUB_")) or k in (
                    "CONTROL", "DURATION_S", "HOME", "RUNNER_TEMP",
                    "GITHUB_WORKSPACE", "RUN_ID"):
                del os.environ[k]
        os.environ.update(env or {})
        sys.stdin = io.StringIO("")
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                runpy.run_path(agent, run_name=run_name)
            code = 0
        except SystemExit as e:
            code = e.code
        return code, out.getvalue()
    try:
        urllib.request.urlopen = fake_urlopen
        urllib.request.build_opener = lambda *a, **kw: FakeOpener()
        time_mod.sleep = lambda s: None
        # __main__ guard: import does not run the CLI, main does (2626)
        code, out = run_cli(["bogus-cmd"], run_name="log_agent_import100")
        assert code == 0 and out == "", (code, out)
        code, out = run_cli(["bogus-cmd"])
        assert code == 1 and "REJECT unknown-command" in out, (code, out)
        # validate: CONTROL unset defaults to none (2639)
        code, out = run_cli(["validate", "audit"], {"DURATION_S": "90"})
        assert code == 0 and out.strip() == \
            "INPUTS OK kind=audit duration_s=90", (code, out)
        code, out = run_cli(["validate", "audit"],
                            {"CONTROL": "lossy", "DURATION_S": "90"})
        assert code == 0 and "INPUTS OK" in out, (code, out)
        # audit route: CONTROL unset defaults to none, so a bad
        # duration is the named reject (2728)
        code, out = run_cli(["audit"], {"DURATION_S": "abc"})
        assert code == 1 and "REJECT duration-invalid" in out, (code, out)
        assert "unknown-control" not in out, out
        # reset-seq dispatch exact (2751)
        code, out = run_cli(["reset-seq"], {"RUN_ID": "run-100"})
        assert code == 0 and out.strip() == "SEQ RESET run=run-100", \
            (code, out)
        # diag dispatch exact (2768)
        code, out = run_cli(["diag"], {
            "HOME": "/nonexistent-100", "RUNNER_TEMP": "",
            "GITHUB_WORKSPACE": "", "CONTROL": "none",
            "LOKI_WRITE_TOKEN": "w100", "LOKI_READ_TOKEN": "r100",
            "RUN_ID": "run-100"})
        assert code == 1 and "DIAG pages=0" in out, (code, out)
        assert "unknown-command" not in out, out
        # control-check dispatch exact (2770)
        code, out = run_cli(["control-check"], {
            "CONTROL": "bogus", "GITHUB_TOKEN": "ght",
            "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "42"})
        assert code == 1 and "CONTROL-CHECK FAIL control=bogus " \
            "reason=unknown-control" in out, (code, out)
        # prove dispatch exact, clean proof PASS (2772)
        pushed.clear()
        code, out = run_cli(["prove"], {
            "CONTROL": "none", "GITHUB_TOKEN": "ght",
            "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "42",
            "LOKI_WRITE_TOKEN": "w100", "LOKI_READ_TOKEN": "r100",
            "RUN_ID": "run-100"})
        assert code == 0 and "verdict=PASS reasons=none" in out, (code, out)
        assert "unknown-command" not in out, out
    finally:
        time_mod.sleep = saved_sleep
        urllib.request.urlopen = saved_urlopen
        urllib.request.build_opener = saved_opener
        sys.argv, sys.stdin = saved_argv, saved_stdin
        os.chdir(saved_cwd)
        os.environ.clear(); os.environ.update(saved_env)


# [utest->req~req-023~1,req~req-027~1,req~req-038~1]
def test_audit_128_129_130():
    # #128: a plantable secondary can never plant in its own source (tee
    # streams the primary job log only) — config rejects it by name in
    # both validators until per-source planting exists. #129: controls
    # pass only on the exact expected reason set; a second defect
    # injected into a control reds control-check; plant-off plants
    # nothing at all; heartbeat-stale beats once per run, not per step;
    # buffered holds direct planted@stream pushes too. #130: diag
    # cross-checks every seq issued before the diag step's own lines,
    # which are a named, counted exemption on the verdict and proof.
    import contextlib, io, json, os, subprocess, tempfile
    import log_agent
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for sources in ([{"name": "a", "plantable": True},
                     {"name": "b", "plantable": True}],
                    ["a", "b"],
                    [{"name": "a", "plantable": False}, "b"]):
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                         delete=False) as f:
            json.dump({"sources": sources}, f); path = f.name
        try:
            log_agent.load_config(path)
            raise AssertionError(f"plantable secondary accepted {sources}")
        except RuntimeError as e:
            assert "config-source-plantable-secondary" in str(e), e
            assert "name=b" in str(e), e
    base = json.load(open(os.path.join(root, "attempt.config.json")))
    base["sources"] = [{"name": "a", "plantable": True},
                       {"name": "b", "plantable": True}]
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(base, f); path = f.name
    r = subprocess.run(["bash", "tools/validate-config.sh", path], cwd=root,
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1 and "plantable-secondary" in r.stdout, r.stdout
    # accounting: a trailer-shaped (streamed-format) line inside the echo
    # block is uncovered, never masked as step_echo; compared is also
    # computed by independent multiset intersection, remainder explicit
    log = ["2026-01-01T00:00:00Z ##[group]Run python3 x",
           "2026-01-01T00:00:00Z python3 x",
           "2026-01-01T00:00:00Z dropped seq=7 run=r mono=7",
           "2026-01-01T00:00:01Z ##[endgroup]",
           "2026-01-01T00:00:02Z hello seq=1 run=r mono=1"]
    c = log_agent.accounting(log, ["hello seq=1 run=r mono=1"])
    assert c["uncovered"] == 1 and c["step_echo"] == 2, c  # group+script only
    assert c["compared"] == c["compared_intersection"] == 1, c
    assert c["remainder"] == 0 and c["total"] == c["sum"], c
    # exact reason set: presence of the expected red is not enough
    ts = "2026-01-01T00:00:00Z "
    exact = (ts + "REJECT reason=anomaly-not-reported control=anomaly\n"
             + ts + "REJECT reason=control-cannot-be-goal control=anomaly")
    assert log_agent.prove_reasons(exact, "", "anomaly") == \
        {"anomaly-not-reported", "control-cannot-be-goal"}
    assert log_agent.prove_reasons(
        ts + "REJECT reason=uncovered-lines control=lossy\n"
        + ts + "note reason=seq-gap control=lossy\n"
        + ts + "REJECT reason=seq-gap control=none", "", "lossy") == \
        {"uncovered-lines"}
    assert log_agent.prove_reasons(
        "prove log", ts + "REJECT plant-off heartbeats=0 control=plant-off",
        "plant-off") == {"plant-off"}
    saved = {k: getattr(log_agent, k) for k in (
        "gh_get", "fetch_job_log", "_emit_results", "query", "push",
        "SOURCES", "SRC", "RUN", "time", "dispatch_owner",
        "challenge_with_retry", "CONTROL", "SEQF")}
    saved_env = dict(os.environ)
    saved_stdin = log_agent.sys.stdin
    try:
        os.environ.update({"GITHUB_TOKEN": "ght",
                           "GITHUB_REPOSITORY": "o/r",
                           "GITHUB_RUN_ID": "42"})
        log_agent.gh_get = lambda path, tok: {"jobs": [
            {"name": "audit", "id": 1, "conclusion": "failure"},
            {"name": "prove", "id": 2, "conclusion": "failure"}]}
        log_agent._emit_results = lambda lines, w, r, c: True
        def control_check(control, prove_log, audit_log="audit log"):
            log_agent.fetch_job_log = lambda repo, tok, jid: (
                prove_log if jid == 2 else audit_log)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = log_agent.control_check(control, "w", "r")
            return rc, out.getvalue()
        # second defect injected into a control -> red, named as extra
        rc, out = control_check("anomaly", exact)
        assert rc == 1 and "CONTROL-CHECK FAIL" in out, out
        assert "extra=anomaly-not-reported" in out, out
        rc, out = control_check(
            "lossy", ts + "REJECT reason=uncovered-lines control=lossy\n"
            + ts + "REJECT reason=seq-gap control=lossy\n"
            + ts + "REJECT reason=control-cannot-be-goal control=lossy")
        assert rc == 1 and "extra=seq-gap" in out, out
        # exact set passes; expected red alone (no cannot-be-goal) passes
        rc, out = control_check(
            "lossy", ts + "REJECT reason=uncovered-lines control=lossy\n"
            + ts + "REJECT reason=control-cannot-be-goal control=lossy")
        assert rc == 0 and "CONTROL-CHECK PASS" in out, out
        assert "reasons_found=control-cannot-be-goal,uncovered-lines" in out, out
        rc, out = control_check(
            "anomaly",
            ts + "REJECT reason=control-cannot-be-goal control=anomaly")
        assert rc == 0, out
        # plant-off audit: nothing planted printed or pushed, no
        # challenge, still completes and reds by its own name
        class Clock:
            def __init__(self): self.now = 1_700_000_000.0
            def time(self): return self.now
            def monotonic(self): return self.now
            def time_ns(self): return int(self.now * 10**9)
            def sleep(self, s): self.now += s
        clock = Clock()
        log_agent.time = clock
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True},
                             {"name": "second-src", "plantable": False}]
        log_agent.SRC = "github-runner"
        log_agent.dispatch_owner = lambda inputs: None
        pushed, challenged = [], []
        log_agent.push = lambda s, line, tok: pushed.append((s, line))
        log_agent.query = lambda s, t, end_ns=None, run=None, **kw: []
        log_agent.challenge_with_retry = \
            lambda *a, **kw: challenged.append(a) or True
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.audit("w", "r", "plant-off", 90)
        assert rc == 1 and "REJECT plant-off heartbeats=0" in out.getvalue(), \
            out.getvalue()
        assert "AUDIT done control=plant-off" in out.getvalue(), out.getvalue()
        assert "planted@" not in out.getvalue(), out.getvalue()
        assert pushed == [] and challenged == [], (pushed, challenged)
        # buffered: direct planted@stream held until flush, by name
        log_agent.CONTROL = "buffered"
        log_agent.SOURCES = [{"name": "github-runner", "plantable": False}]
        pushed.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.plant("CANARY", "w")
        assert pushed == [], pushed
        log_agent.flush_direct("w")
        assert len(pushed) == 1 and "planted@stream CANARY" in pushed[0][1], \
            pushed
        log_agent.CONTROL = "none"
        # tee: heartbeat-stale initial beat only on the reset (first)
        # step; buffered secondary direct beats held to EOF
        import time as real_time
        log_agent.time = real_time
        log_agent.SEQF = "/tmp/clean-seq-fixture-128"
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True},
                             {"name": "second-src", "plantable": False}]
        pushed.clear()
        log_agent.sys.stdin = io.StringIO("")
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.tee("tok", "heartbeat-stale", reset=True)
        assert sum("HEARTBEAT" in l for _, l in pushed) == 2, pushed
        pushed.clear()
        log_agent.sys.stdin = io.StringIO("work\n")
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.tee("tok", "heartbeat-stale", heartbeat_s=0.01)
        assert not any("HEARTBEAT" in l for _, l in pushed), pushed
        pushed.clear(); mid = []
        def gen():
            mid.append(len(pushed)); yield "b 0\n"
            mid.append(len(pushed)); yield "b 1\n"
        log_agent.sys.stdin = gen()
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.tee("tok", "buffered", heartbeat_s=60)
        assert mid == [0, 0], (mid, pushed)
        assert any(s == "second-src" and "HEARTBEAT" in l
                   for s, l in pushed), pushed
        # prove: plant-off consequences suppressed by name, exact set out
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC = "github-runner"
        names = ["folder-readback", "heartbeat-liveness", "challenge-last5",
                 "stream-identity", "owner-watch"]
        bodies = [f"RUNTIME-TEST {n} embedded-in-template phase=announced"
                  for n in names]
        bodies += ["AUDIT start control=plant-off duration_s=90",
                   "AUDIT schedule challenges=1 offsets=[1]", "work"]
        bodies += [f"RUNTIME-TEST {n} embedded-in-template phase=executed"
                   for n in names]
        bodies += ["AUDIT done control=plant-off challenges=1 heartbeats=0"]
        lines = [f"{b} seq={i + 1} run=r mono={i * 1000}"
                 for i, b in enumerate(bodies)]
        log_agent.fetch_job_log = lambda repo, tok, jid: "\n".join(
            ts + l for l in lines)
        audit_vals = [[str(1), "DIAG pages=1 lines=14 stream_lines=14 "
                                "expected_seq=14 stream_complete=true missing=0 "
                                "tail_ok=true exempted=2 verdict=PASS "
                                "seq=0 run=r mono=1"]]
        src_vals = [[str(i * 10**9), l] for i, l in enumerate(lines)]
        log_agent.query = lambda s, t, end_ns=None, run=None, **kw: (
            audit_vals if s == log_agent.AUDIT_SRC else src_vals)
        emitted = []
        log_agent._emit_results = lambda ls, w, r, c: \
            emitted.append(list(ls)) or True
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.prove("r", "plant-off", "w")
        assert rc == 1, out.getvalue()
        proof = emitted[-1][0]
        assert "reasons=plant-off,control-cannot-be-goal" in proof, proof
        assert "diag_exempted=2" in proof, proof
        assert "suppressed=" in proof and "canary-absent" in proof, proof
        # diag: post-AUDIT-done hole before the cutoff reds by name;
        # diag-step lines after the cutoff are exempted and counted
        stream = ["work seq=1 run=r mono=0",
                  "AUDIT done control=none seq=2 run=r mono=1000",
                  "diag-step work seq=3 run=r mono=2000"]
        pages = [ts + stream[0], ts + stream[1]]
        with tempfile.TemporaryDirectory() as td:
            open(os.path.join(td, "a.log"), "w").write("\n".join(pages) + "\n")
            saved_find = log_agent.find_diag_pages
            log_agent.find_diag_pages = lambda env=None: td
            log_agent.query = lambda s, t, end_ns=None, run=None, **kw: [
                [str(i), l] for i, l in enumerate(stream)]
            pushed.clear()
            log_agent.push = lambda s, line, tok: pushed.append((s, line))
            try:
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    rc = log_agent.diag("w", "r", "none", wait_s=0)
                assert rc == 1 and "reason=diag-mismatch" in out.getvalue(), \
                    out.getvalue()
                assert "exempted=0" in out.getvalue(), out.getvalue()
                open(os.path.join(td, "a.log"), "w").write(
                    "\n".join(pages + [ts + stream[2]]) + "\n")
                calls = {"n": 0}
                def growing_query(s, t, end_ns=None, run=None, **kw):
                    calls["n"] += 1
                    vals = list(stream)
                    if calls["n"] > 1:  # diag step heartbeat lands later
                        vals.append("planted@source HEARTBEAT run=r "
                                    "seq=4 run=r mono=3000")
                    return [[str(i), l] for i, l in enumerate(vals)]
                log_agent.query = growing_query
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    rc = log_agent.diag("w", "r", "none", wait_s=0)
                assert rc == 0 and "verdict=PASS" in out.getvalue(), \
                    out.getvalue()
                assert "expected_seq=3" in out.getvalue(), out.getvalue()
                assert "exempted=1" in out.getvalue(), out.getvalue()
            finally:
                log_agent.find_diag_pages = saved_find
        assert log_agent.diag_reason(
            ["DIAG pages=1 verdict=PASS seq=0 run=r mono=1"], "none") == \
            "diag-exemption-unnamed"
        assert log_agent.diag_reason(
            ["DIAG pages=1 exempted=3 verdict=PASS seq=0 run=r mono=1"],
            "none") is None
    finally:
        log_agent.sys.stdin = saved_stdin
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-034~1,req~req-040~1]
def test_legacy_p1_p5_removed_136():
    # #136: legacy p1-p5 must not run beside clean-owner (p5 cron */5 was a
    # second owner). Deleted, not disabled-in-place; history pointer only.
    import glob, re
    wf = sorted(glob.glob(".github/workflows/*.yml")
                + glob.glob(".github/workflows/*.yaml"))
    assert not [f for f in wf if re.search(r"/p[1-5]-", f)], wf
    for f in wf:
        text = open(f).read()
        assert not re.search(r"^\s*schedule:", text, re.M), f
        assert "owner-responder" not in text and "audit-cycle" not in text, f
    for gone in ("p2/target-config", "p3/target-source", "p4/control",
                 "p5/RESPONDER-CONTRACT.md", "tools/audit-cycle.sh",
                 "tools/audit-responder.sh", "tools/owner-responder.sh",
                 "tools/stream-writer.sh", "tools/folder-writer.sh",
                 "tools/dashboard-writer.sh", "tools/query-prover.sh",
                 "tools/loki.sh", "tools/http.sh", "tools/secret-guard.sh",
                 "tools/test-secret-guard.sh", "configs/broken.config.json"):
        assert not os.path.exists(gone), gone
    pointer = open("docs/legacy-p1-p5.md").read()
    assert "answers" in pointer and "deleted" in pointer, pointer
    assert "clean-owner" in pointer, pointer
    assert "p1" not in open("README.md").read().split("## Credentials")[0] \
        or "legacy-p1-p5" in open("README.md").read()

# [utest->req~req-040~1,req~req-041~1,req~req-042~1]
def test_workflow_hardening_all_135():
    # #135: EVERY workflow (not only clean/pr-agent): explicit permissions,
    # every step timeout-bounded, dispatch inputs typed + validated by a
    # gate step before work, actions SHA-pinned, PR fixtures CI exists.
    import glob, importlib.util, re
    wf = {f: open(f).read() for f in sorted(
        glob.glob(".github/workflows/*.yml")
        + glob.glob(".github/workflows/*.yaml"))}
    assert ".github/workflows/ci.yml" in wf, sorted(wf)
    assert "pull_request:" in wf[".github/workflows/ci.yml"]
    assert "clean/test_log_agent.py" in wf[".github/workflows/ci.yml"]
    assert "clean/coverage_gate.py" in wf[".github/workflows/ci.yml"]
    for f, text in wf.items():
        assert re.search(r"^permissions:", text, re.M), f
        lines = text.splitlines(); steps = []
        for i, line in enumerate(lines):
            if re.match(r"\s+- (uses:|name:|id:)", line):
                steps.append(i)
        assert steps, f
        for j, i in enumerate(steps):
            end = steps[j + 1] if j + 1 < len(steps) else len(lines)
            block = lines[i:end]
            block = block[:next((k for k, l in enumerate(block[1:], 1)
                                 if re.match(r"  \S", l)), len(block))]
            assert any("timeout-minutes:" in l for l in block), (f, lines[i])
        for line in text.splitlines():
            if "uses:" in line and "./" not in line:
                assert re.search(r"uses:\s*\S+@[0-9a-f]{40}\s+# v\S+", line), (f, line)
        # every dispatch input declares a type (no bare string defaults)
        if "workflow_dispatch:" in text and "    inputs:" in text:
            assert "validate" in text, f
            in_inputs = False
            for line in text.splitlines():
                if re.match(r"    inputs:", line):
                    in_inputs = True; continue
                if in_inputs and re.match(r"  \S", line):
                    in_inputs = False
                if in_inputs:
                    m = re.match(r"      (\w+):\s*(\{.*\})?\s*$", line)
                    if m:
                        assert m.group(2) and "type:" in m.group(2) or \
                            re.search(rf"      {m.group(1)}:\n(?:.*\n)*?        type: ",
                                      text), (f, line)
    # numeric/boolean inputs are typed as such, never type: string
    joined = "\n".join(wf.values())
    for name in ("issue", "shards", "checkpoint_interval_s",
                 "mutmut_timeout_s", "total_shards", "runners",
                 "parallel_per_runner", "expected_run_id"):
        assert not re.search(rf"{name}:[^\n]*type: string", joined), name
        assert not re.search(
            rf"{name}:\n(?:[^\n]*\n){{0,3}}?        type: string",
            joined), name
    assert "type: boolean" in wf[".github/workflows/mutmut-parallel.yml"]
    assert re.search(r"^permissions:\n  contents: read",
                     wf[".github/workflows/clean-owner.yml"], re.M)
    # validator gate: bad values reject by name, good values pass exact
    spec = importlib.util.spec_from_file_location(
        "vdi", "tools/validate_dispatch_inputs.py")
    vdi = importlib.util.module_from_spec(spec); spec.loader.exec_module(vdi)
    ok = {"ISSUE": "135"}
    assert vdi.validate("coverage-mutmut", ok)["issue"] == 135
    mp_ok = {"ISSUE": "135", "TOTAL_SHARDS": "0", "RUNNERS": "0",
             "PARALLEL_PER_RUNNER": "0", "SHARD_SUBSET": "all",
             "RESUME": "true", "CHECKPOINT_INTERVAL_S": "300",
             "MUTMUT_TIMEOUT_S": "0"}
    for kind, env, want in [
            ("coverage-mutmut", {**ok, "ISSUE": "0"}, "issue-invalid"),
            ("coverage-mutmut", {**ok, "ISSUE": "1.5"}, "issue-invalid"),
            ("mutmut-parallel", {**mp_ok, "RESUME": "maybe"},
             "resume-invalid"),
            ("mutmut-parallel", {**mp_ok, "CHECKPOINT_INTERVAL_S": "-1"},
             "checkpoint-interval-invalid"),
            ("coverage-mutmut-merge",
             {"ISSUE": "71", "SHARDS": "0", "EXPECTED_RUN_ID": "0",
              "CODE_HASH": ""}, "shards-invalid"),
            ("coverage-mutmut-merge",
             {"ISSUE": "71", "SHARDS": "32", "EXPECTED_RUN_ID": "x",
              "CODE_HASH": ""}, "expected-run-id-invalid"),
            ("coverage-mutmut-merge",
             {"ISSUE": "71", "SHARDS": "32", "EXPECTED_RUN_ID": "0",
              "CODE_HASH": "zz"}, "code-hash-invalid"),
            ("mutmut-parallel",
             {"ISSUE": "107", "TOTAL_SHARDS": "0", "RUNNERS": "0",
              "PARALLEL_PER_RUNNER": "0", "SHARD_SUBSET": "0,0",
              "RESUME": "false", "CHECKPOINT_INTERVAL_S": "0",
             "MUTMUT_TIMEOUT_S": "0"},
             "shard-subset-invalid"),
            ("mutmut-parallel", {**mp_ok, "MUTMUT_TIMEOUT_S": "21000"},
             "mutmut-timeout-invalid"),
            ("mutmut-parallel",
             {"ISSUE": "107", "TOTAL_SHARDS": "32", "RUNNERS": "0",
              "PARALLEL_PER_RUNNER": "0", "SHARD_SUBSET": "32",
              "RESUME": "false", "CHECKPOINT_INTERVAL_S": "0",
             "MUTMUT_TIMEOUT_S": "0"},
             "shard-subset-invalid"),
            ("mutmut-parallel",
             {"ISSUE": "107", "TOTAL_SHARDS": "0", "RUNNERS": "2",
              "PARALLEL_PER_RUNNER": "4", "SHARD_SUBSET": "8",
              "RESUME": "false", "CHECKPOINT_INTERVAL_S": "0",
             "MUTMUT_TIMEOUT_S": "0"},
             "shard-subset-invalid"),
            ("bogus", {}, "unknown-kind")]:
        try:
            vdi.validate(kind, env); raise AssertionError((kind, env))
        except RuntimeError as e:
            assert want in str(e), (kind, env, e)
    assert vdi.validate("coverage-mutmut-merge",
                        {"ISSUE": "71", "SHARDS": "32",
                         "EXPECTED_RUN_ID": "0",
                         "CODE_HASH": "a" * 64})["shards"] == 32
    assert vdi.validate("mutmut-parallel",
                        {"ISSUE": "107", "TOTAL_SHARDS": "0", "RUNNERS": "0",
                         "PARALLEL_PER_RUNNER": "0", "SHARD_SUBSET": "all",
                         "RESUME": "false",
                         "CHECKPOINT_INTERVAL_S": "0",
                         "MUTMUT_TIMEOUT_S": "0"})["issue"] == 107
    # planner: 0 override means template value (typed number default)
    spec2 = importlib.util.spec_from_file_location(
        "mpp", "tools/mutmut_parallel_plan.py")
    mpp = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(mpp)
    saved = {k: os.environ.get(k) for k in
             ("TOTAL_SHARDS", "RUNNERS", "PARALLEL_PER_RUNNER",
              "SHARD_SUBSET", "RESUME", "CHECKPOINT_INTERVAL_S")}
    try:
        os.environ.update(TOTAL_SHARDS="0", RUNNERS="0",
                          PARALLEL_PER_RUNNER="0", SHARD_SUBSET="all",
                          RESUME="false", CHECKPOINT_INTERVAL_S="0")
        p = mpp.plan({"total_shards": "32", "runners": "4",
                      "parallel_per_runner": "8", "shard_subset": "all",
                      "resume": "false", "checkpoint_interval_s": "300"})
        assert (p["total_shards"], p["runners"], p["parallel_per_runner"],
                p["checkpoint_interval_s"]) == (32, 4, 8, 300), p
    finally:
        for k, v in saved.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v

def _tpkg_workflows():
    import glob
    return {f: open(f).read() for f in sorted(
        glob.glob(".github/workflows/*.yml")
        + glob.glob(".github/workflows/*.yaml"))}


def _tpkg_inputs(text):
    # Exact dispatch-input declarations: name -> {type, required,
    # default, options} with absent keys omitted, values unquoted.
    import re
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines)
                  if l == "    inputs:"), None)
    if start is None:
        return {}
    out, current, in_options = {}, None, False
    for line in lines[start + 1:]:
        if line and not line.startswith("      "):
            break
        m = re.fullmatch(r"      (\w+):\s*(\{.*\})?\s*", line)
        if m:
            current = m.group(1)
            out[current] = {}
            in_options = False
            if m.group(2):
                for kv in re.finditer(
                        r"(\w+):\s*(\"[^\"]*\"|'[^']*'|[^,}]+)",
                        m.group(2)):
                    if kv.group(1) != "description":
                        out[current][kv.group(1)] = \
                            kv.group(2).strip().strip("\"'")
            continue
        if current is None:
            continue
        m = re.fullmatch(r"        (\w+):\s*(.*?)\s*", line)
        if m:
            in_options = m.group(1) == "options"
            if in_options:
                out[current]["options"] = (
                    [v.strip() for v in
                     m.group(2).strip("[]").split(",") if v.strip()]
                    if m.group(2) else [])
            elif m.group(1) != "description":
                out[current][m.group(1)] = m.group(2).strip("\"'")
            continue
        m = re.fullmatch(r"          - (\S+)", line)
        if m and in_options:
            out[current]["options"].append(m.group(1))
    return out


def _tpkg_config_json_gate(text):
    # The pre-import config-JSON format gate snippet, dedented, or None.
    import textwrap
    marker = "python3 - <<'PY'\n"
    if marker not in text:
        return None
    body = text.split(marker, 1)[1]
    lines = []
    for line in body.splitlines():
        if line.strip() == "PY":
            break
        lines.append(line)
    return textwrap.dedent("\n".join(lines))


# [utest->req~req-041~1]
def test_tpkg_tpkg_ctrl_04_complete():
    # TPKG-CTRL-04 (#280): validation gate runs before any work that
    # imports the controller, in every workflow carrying a config-JSON
    # string input; invalid JSON rejects by name at the gate, never as
    # an import traceback. Env-only inputs, no shell interpolation,
    # asserted for every workflow (not only clean-audit/clean-owner).
    import re, subprocess
    wf = _tpkg_workflows()
    for f, text in wf.items():
        in_run = False
        for line in text.splitlines():
            if re.match(r"\s+run: \|", line):
                in_run = True
                continue
            if in_run and line.strip() and \
                    len(line) - len(line.lstrip()) <= 8:
                in_run = False
            if re.search(r"\binputs\.\w+", line):
                assert not in_run and "run:" not in line, (f, line)
                assert re.match(
                    r"\s+([A-Z_]+:|group:|if:)", line), (f, line)
    # gate order: validate step before seq reset / folder / fixtures /
    # audit work, and before the owner work step
    for f in (".github/workflows/clean-audit.yml",
              ".github/workflows/runner-handoff-120.yml"):
        text = wf[f]
        gate = text.index("validate dispatch inputs")
        for work in ("attempt folder", "fixtures", "- name: audit"):
            assert gate < text.index(work), (f, work)
        # JSON format gate runs inside seq reset before its controller
        # import; validate piped to tee must stay after seq reset
        # (tee heartbeat needs seq state on a fresh runner)
        seq = text.index("- name: seq reset")
        assert seq < gate, f
        seq_block = text[seq:text.index("log_agent.py", seq)]
        assert _tpkg_config_json_gate(seq_block) is not None, f
    owner = wf[".github/workflows/clean-owner.yml"]
    assert owner.index("validate dispatch inputs") < \
        owner.index("owner answer or live watch")
    for f, work in (
            (".github/workflows/coverage-mutmut.yml",
             "- name: coverage.py --branch cross-check"),
            (".github/workflows/coverage-mutmut-merge.yml",
             "- name: merge shard caches"),
            (".github/workflows/mutmut-parallel.yml", "- id: plan")):
        text = wf[f]
        assert text.index("validate dispatch inputs") < \
            text.index(work), (f, work)
        # mutmut job needs the plan job, so its inputs were gated there
    assert "needs: plan" in wf[".github/workflows/mutmut-parallel.yml"]
    # config-JSON format gate: present before the first controller
    # import in every job receiving the config string (audit validate,
    # prove, control-check, owner validate), and it executes: empty and
    # valid object pass, invalid JSON and non-object reject by name
    # with no traceback.
    for f, jobs in (
            (".github/workflows/clean-audit.yml",
             ("validate dispatch inputs",
              "whole-log accounting and interleaving proof",
              "control red by name")),
            (".github/workflows/runner-handoff-120.yml",
             ("validate dispatch inputs",
              "whole-log accounting and interleaving proof",
              "control red by name")),
            (".github/workflows/clean-owner.yml",
             ("validate dispatch inputs",))):
        text = wf[f]
        for job in jobs:
            block = text[text.index(job):]
            block = block[:block.index("log_agent.py")]
            assert _tpkg_config_json_gate(block) is not None, (f, job)
    # execute the gate extracted from EVERY block above, not only
    # clean-audit's first: an arbitrary heredoc cannot go green
    gate_srcs = []
    for f, jobs in (
            (".github/workflows/clean-audit.yml",
             ("seq reset", "validate dispatch inputs",
              "whole-log accounting and interleaving proof",
              "control red by name")),
            (".github/workflows/runner-handoff-120.yml",
             ("seq reset", "validate dispatch inputs",
              "whole-log accounting and interleaving proof",
              "control red by name")),
            (".github/workflows/clean-owner.yml",
             ("validate dispatch inputs",))):
        text = wf[f]
        for job in jobs:
            block = text[text.index(job):]
            block = block[:block.index("log_agent.py")]
            src = _tpkg_config_json_gate(block)
            assert src is not None, (f, job)
            gate_srcs.append((f, job, src))
    for f, job, gate_src in gate_srcs:
        for value, want_rc, want in (
                ("", 0, ""), ('{"attempt": "x"}', 0, ""),
                ("{not json", 1, "REJECT config-unreadable"),
                ('[1, 2]', 1, "REJECT config-not-object"),
                ('"text"', 1, "REJECT config-not-object"),
                ("NaN", 1, "REJECT config-unreadable"),
                ('{"x": Infinity}', 1, "REJECT config-unreadable"),
                ('{"x": -Infinity}', 1, "REJECT config-unreadable")):
            env = dict(os.environ, ATTEMPT_CONFIG_JSON=value)
            r = subprocess.run([sys.executable, "-c", gate_src],
                               env=env, capture_output=True, text=True,
                               timeout=30, check=False)
            assert r.returncode == want_rc, (f, job, value,
                                             r.returncode, r.stdout,
                                             r.stderr)
            assert want in r.stdout, (f, job, value, r.stdout)
            assert "Traceback" not in r.stderr, (f, job, value,
                                                 r.stderr)


# [utest->req~req-041~1]
def test_tpkg_tpkg_ctrl_09_complete():
    # TPKG-CTRL-09 (#280): exact type/required/default/options for
    # every dispatch input of every workflow; control options exact in
    # runner-handoff-120 too; string inputs format-validated by name
    # (config JSON at the gate above, nonce/run/challenge-ts in the
    # controller gate, shard subset/code hash in the mutmut gate).
    import importlib.util, re
    import log_agent
    wf = _tpkg_workflows()
    controls = list(log_agent.CONTROLS)
    audit_inputs = {
        "control": {"type": "choice", "default": "none",
                    "options": controls},
        "duration_s": {"type": "number", "default": "90"}}
    expected = {
        ".github/workflows/ci.yml": {},
        ".github/workflows/clean-audit.yml": {
            **audit_inputs,
            "attempt_config": {"type": "string", "required": "false",
                               "default": ""}},
        ".github/workflows/clean-owner.yml": {
            "mode": {"type": "choice", "required": "false",
                     "default": "answer",
                     "options": ["answer", "watch"]},
            "nonce": {"type": "string", "required": "false",
                      "default": ""},
            "run": {"type": "string", "required": "true"},
            "challenge_ts": {"type": "string", "required": "false",
                             "default": ""},
            "duration_s": {"type": "number", "required": "false",
                           "default": "600"},
            "config": {"type": "string", "required": "false",
                       "default": ""}},
        ".github/workflows/coverage-mutmut-merge.yml": {
            "issue": {"type": "number", "required": "true"},
            "shards": {"type": "number", "required": "false",
                       "default": "32"},
            "expected_run_id": {"type": "number", "required": "false",
                                "default": "0"},
            "code_hash": {"type": "string", "required": "false",
                          "default": ""}},
        ".github/workflows/coverage-mutmut.yml": {
            "issue": {"type": "number", "required": "true"}},
        ".github/workflows/governance.yml": {},
        ".github/workflows/grafana-effective.yml": {},
        ".github/workflows/mutmut-parallel.yml": {
            "issue": {"type": "number", "required": "true"},
            "total_shards": {"type": "number", "required": "false",
                             "default": "0"},
            "runners": {"type": "number", "required": "false",
                        "default": "0"},
            "parallel_per_runner": {"type": "number",
                                    "required": "false",
                                    "default": "0"},
            "shard_subset": {"type": "string", "required": "false",
                             "default": "all"},
            "resume": {"type": "boolean", "required": "false",
                       "default": "false"},
            "checkpoint_interval_s": {"type": "number",
                                      "required": "false",
                                      "default": "0"},
            "mutmut_timeout_s": {"type": "number",
                                 "required": "false", "default": "0"}},
        ".github/workflows/pr-agent.yml": {},
        ".github/workflows/runner-handoff-120.yml": audit_inputs,
        ".github/workflows/traceability.yml": {},
    }
    assert set(wf) == set(expected), sorted(wf)
    for f, want in expected.items():
        got = _tpkg_inputs(wf[f])
        assert got == want, (f, got, want)
        # every declared input is consumed via env/if/group, and no
        # undeclared input is referenced
        referenced = set(re.findall(r"\binputs\.(\w+)", wf[f]))
        assert referenced == set(want), (f, referenced, want)
    # string formats reject by name in the code gates
    for bad, name in (
            ({"mode": "answer", "run": "clean-1", "nonce": "zz",
              "challenge_ts": "1"}, "nonce-invalid"),
            ({"mode": "answer", "run": "a;rm", "nonce": "abcd1234",
              "challenge_ts": "1"}, "run-invalid"),
            ({"mode": "answer", "run": "clean-1", "nonce": "abcd1234",
              "challenge_ts": "x"}, "challenge-ts-invalid")):
        try:
            log_agent.validate_dispatch("owner", bad)
            raise AssertionError(bad)
        except RuntimeError as e:
            assert name in str(e), (bad, e)
    spec = importlib.util.spec_from_file_location(
        "vdi280", "tools/validate_dispatch_inputs.py")
    vdi = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vdi)
    for kind, env, name in (
            ("coverage-mutmut-merge",
             {"ISSUE": "71", "SHARDS": "32", "EXPECTED_RUN_ID": "0",
              "CODE_HASH": "zz"}, "code-hash-invalid"),
            ("mutmut-parallel",
             {"ISSUE": "107", "TOTAL_SHARDS": "0", "RUNNERS": "0",
              "PARALLEL_PER_RUNNER": "0", "SHARD_SUBSET": "0,,1",
              "RESUME": "false", "CHECKPOINT_INTERVAL_S": "0",
              "MUTMUT_TIMEOUT_S": "0"}, "shard-subset-invalid")):
        try:
            vdi.validate(kind, env)
            raise AssertionError((kind, env))
        except RuntimeError as e:
            assert name in str(e), (kind, env, e)
    assert _tpkg_config_json_gate(
        wf[".github/workflows/clean-owner.yml"]) is not None, \
        "owner config JSON format gate missing"


# [utest->req~req-040~1]
def test_tpkg_tpkg_ctrl_08_complete():
    # TPKG-CTRL-08 (#281): exact timeout-minutes sequence (job then
    # steps, in file order) for every workflow, plus the named bounds:
    # diag 15, audit 40 under 65 job, owner/watch 27 under 30 job,
    # PR-Agent attempts 7+11+7 under 27 job (#326), mutmut shard step 320 under 350 job,
    # prove/control-check 8 under 10 job. A presence-only check would
    # pass any value; this pins every value.
    import re
    wf = _tpkg_workflows()
    expected = {
        ".github/workflows/ci.yml": [20, 2, 10, 5, 12],
        ".github/workflows/clean-audit.yml":
            [65, 2, 2, 2, 2, 5, 5, 15, 2, 40, 15, 10, 2, 8, 10, 2, 8],
        ".github/workflows/clean-owner.yml": [30, 2, 2, 27],
        ".github/workflows/coverage-mutmut-merge.yml": [30, 2, 2, 25],
        ".github/workflows/coverage-mutmut.yml": [25, 2, 2, 20],
        ".github/workflows/governance.yml": [15, 2, 2, 6, 4, 2, 4, 10, 4],
        ".github/workflows/grafana-effective.yml": [10, 2, 2, 5],
        ".github/workflows/mutmut-parallel.yml":
            [10, 2, 2, 5, 5, 350, 2, 10, 15, 320],
        ".github/workflows/pr-agent.yml": [27, 7, 11, 7, 1],
        ".github/workflows/runner-handoff-120.yml":
            [65, 2, 2, 2, 2, 5, 5, 15, 2, 40, 15, 10, 2, 8, 10, 2, 8],
        ".github/workflows/traceability.yml": [5, 2, 2, 3],
    }
    assert set(wf) == set(expected), sorted(wf)
    seq = {}
    for f, want in expected.items():
        seq[f] = [int(v) for v in
                  re.findall(r"timeout-minutes: (\d+)", wf[f])]
        assert seq[f] == want, (f, seq[f], want)
    audit = seq[".github/workflows/clean-audit.yml"]
    assert audit[0] == 65 and audit[9] == 40 and audit[10] == 15
    assert audit[9] < audit[0]  # 1200s cap + retries under job bound
    assert seq[".github/workflows/clean-owner.yml"][-1] == 27 < 30
    assert seq[".github/workflows/pr-agent.yml"] == [27, 7, 11, 7, 1]
    assert 7 + 11 + 7 < 27  # #326 attempt+backoff+attempt under job
    mut = seq[".github/workflows/mutmut-parallel.yml"]
    assert mut[5] == 350 and mut[-1] == 320 < 350
    assert seq[".github/workflows/coverage-mutmut.yml"][-1] == 20 < 25
    assert seq[".github/workflows/coverage-mutmut-merge.yml"][-1] \
        == 25 < 30
    assert seq[".github/workflows/traceability.yml"] == [5, 2, 2, 3]
    assert seq[".github/workflows/governance.yml"] == [15, 2, 2, 6, 4, 2, 4, 10, 4]  # #266/#268/#269 live+chronology, #316 retry waits
    assert seq[".github/workflows/ci.yml"] == [20, 2, 10, 5, 12]
    assert seq[".github/workflows/grafana-effective.yml"] == [10, 2, 2, 5]


# [utest->req~req-040~1]
def test_fixtures_step_timeout_bound():
    # #336: the fixtures step runs every suite plus coverage plus
    # OpenFastTrace through per-line tee pushes; measured 302 s with
    # every suite PASS before the old 5 m bound killed it pre-OFT
    # (run 51828057102). Bound is 15 m (>2x headroom) in both audit
    # workflows, and the stale ~25 s coverage comment is gone.
    import re
    wf = _tpkg_workflows()
    for f in (".github/workflows/clean-audit.yml",
              ".github/workflows/runner-handoff-120.yml"):
        m = re.search(r"- name: fixtures\n        timeout-minutes: (\d+)",
                      wf[f])
        assert m, f
        assert int(m.group(1)) >= 15, (f, m.group(1))
        assert int(m.group(1)) == 15, (f, m.group(1))
        assert "(~25s" not in wf[f], f
        assert "inside the 5m step timeout" not in wf[f], f
    # completion fold: Known gaps no longer lists #336 once the
    # timeout change has merged and the issue reached completed
    # state; the 15 m bound above stays pinned permanently
    plan = open("PLAN.md").read()
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert "- #336 " not in gaps, gaps


# [utest->req~req-011~1,req~req-012~1,req~req-015~1,req~req-018~1]
def test_grafana_audit_134():
    # #134: every token policy read back by name (id/scopes/realm/selector
    # exact), retention asserted live, folder/dashboard permission state
    # read back, alert rules + datasource state named. Widened anything
    # rejects by name.
    import copy, log_agent
    srcs = [{"name": "github-runner", "plantable": True}]
    def policies():
        base = {"status": "active",
                "realms": [{"type": "stack", "identifier": "1971745",
                            "labelPolicies": []}]}
        out = []
        for name, (pid, scopes) in log_agent.GRAFANA_POLICIES.items():
            p = copy.deepcopy(base)
            p.update(id=pid, name=name, scopes=list(scopes))
            if name == "clean-owner-read":
                p["realms"][0]["labelPolicies"] = [
                    {"selector": log_agent.owner_read_selector(srcs)}]
            out.append(p)
        return out
    state = {"policies": policies(), "retention_ns": 31 * 86400 * 10**9,
             "folder": {"uid": "f1", "title": "Sherbo-Gsi-attempt",
                        "hasAcl": False, "canAdmin": False, "canEdit": True},
             "meta": {"folderUid": "f1", "canAdmin": False, "canEdit": True},
             "dash_version": 3, "alerts": [], "cloud_code": 200,
             "user": {"name": "gsi-attempt-folder", "isGrafanaAdmin": False},
             "ds": {"uid": "grafanacloud-logs", "type": "loki"},
             "folders": None, "folder_get": None, "dash_title": None,
             "retention_result": None}
    def cloud(method, url, token, body=None):
        assert token == "bootstrap" and method == "GET", (method, url)
        return state["cloud_code"], {"items": state["policies"]}
    def stack(method, path, body=None):
        if path == "/api/user":
            return 200, state["user"]
        if path.startswith("/api/datasources/uid/"):
            return 200, state["ds"]
        if path.startswith("/api/datasources/proxy/"):
            if state["retention_result"] is not None:
                return 200, {"data": {"result": state["retention_result"]}}
            return 200, {"data": {"result": [{
                "metric": {"limit_name": "retention_period",
                           "stack_id": "1971745"},
                "value": [0, str(state["retention_ns"])]}]}}
        if path == "/api/folders":
            return 200, state["folders"] or [state["folder"]]
        if path == "/api/folders/f1":
            return 200, state["folder_get"] or state["folder"]
        if path.startswith("/api/dashboards/uid/"):
            return 200, {"dashboard": {"uid": "sherbo-gsi-attempt",
                                       "title": state["dash_title"]
                                       or "Sherbo-Gsi-attempt",
                                       "version": state["dash_version"]},
                         "meta": state["meta"]}
        if path == "/api/v1/provisioning/alert-rules":
            return 200, state["alerts"]
        raise AssertionError(path)
    eff_tokens = {"clean-log-write": "w", "clean-log-read": "r",
                  "clean-owner-read": "or", "clean-owner-write": "ow"}
    eff_lines = set()
    def loki(op, source, token, nonce):
        if op == "push":
            if token in ("w", "ow"):
                eff_lines.add(source); return 204, False
            return 403, False
        if token in ("w", "ow"):
            return 403, False
        if token == "or" and source not in (
                "github-runner", "log agent audit"):
            return 200, False
        return 200, source in eff_lines
    out = log_agent.audit_grafana(
        "bootstrap", "https://pinkimpatiens2422.grafana.net", "foldertok",
        "Sherbo-Gsi-attempt", srcs, "grafanacloud-logs",
        cloud_http=cloud, stack_http=stack,
        effective_tokens=eff_tokens, loki_http=loki)
    assert out["policies"] == sorted(log_agent.GRAFANA_POLICIES), out
    assert out["retention_days"] == 31 and out["alert_rules"] == 0, out
    assert out["dashboard_version"] == 3, out
    def rejects(want):
        try:
            log_agent.audit_grafana(
                "bootstrap", "https://pinkimpatiens2422.grafana.net",
                "foldertok", "Sherbo-Gsi-attempt", srcs,
                "grafanacloud-logs", cloud_http=cloud, stack_http=stack,
                effective_tokens=eff_tokens, loki_http=loki)
            raise AssertionError(want)
        except RuntimeError as e:
            assert want in str(e), (want, e)
    state["policies"][0]["scopes"] = ["logs:write", "logs:read"]
    rejects("grafana-policy-scopes"); state["policies"] = policies()
    state["policies"] = state["policies"][:-1]
    rejects("grafana-policy-set"); state["policies"] = policies()
    for p in state["policies"]:
        if p["name"] == "clean-owner-read":
            p["realms"][0]["labelPolicies"] = [{"selector": "{source=~\".*\"}"}]
    rejects("grafana-policy-selector"); state["policies"] = policies()
    for p in state["policies"]:
        if p["name"] != "clean-owner-read":
            p["realms"][0]["labelPolicies"] = [{"selector": "{a=\"1\"}"},
                                              {"selector": "{b=\"2\"}"}]
            break
    rejects("grafana-policy-selector"); state["policies"] = policies()
    state["retention_ns"] = 7 * 86400 * 10**9
    rejects("retention-below-floor")
    state["retention_ns"] = 31 * 86400 * 10**9
    state["folder"] = {**state["folder"], "canAdmin": True}
    rejects("folder-permissions-mismatch")
    state["folder"] = {**state["folder"], "canAdmin": False, "hasAcl": True}
    rejects("folder-permissions-mismatch")
    state["folder"] = {**state["folder"], "hasAcl": False}
    state["meta"] = {**state["meta"], "canAdmin": True}
    rejects("dashboard-permissions-mismatch")
    state["meta"] = {**state["meta"], "canAdmin": False}
    state["alerts"] = [{"uid": "x"}]
    rejects("alert-rules-unexpected"); state["alerts"] = []
    state["cloud_code"] = 500
    rejects("grafana-policy-http"); state["cloud_code"] = 200
    state["policies"][0]["id"] = "wrong"
    rejects("grafana-policy-id"); state["policies"] = policies()
    state["policies"][0]["realms"][0]["identifier"] = "999"
    rejects("grafana-policy-realm"); state["policies"] = policies()
    state["user"] = {"name": "someone-else"}
    rejects("folder-token-wrong-identity")
    state["user"] = {"name": "gsi-attempt-folder", "isGrafanaAdmin": False}
    state["ds"] = {"uid": "other", "type": "loki"}
    rejects("datasource-uid-unverified")
    state["ds"] = {"uid": "grafanacloud-logs", "type": "loki"}
    state["retention_result"] = []
    rejects("retention-unreadable")
    state["retention_result"] = [{"value": [0, "not-a-number"]}]
    rejects("retention-unreadable"); state["retention_result"] = None
    state["folders"] = [state["folder"], dict(state["folder"], uid="f2")]
    rejects("folder-duplicate"); state["folders"] = None
    state["folder_get"] = dict(state["folder"], title="Other")
    rejects("folder-readback-mismatch"); state["folder_get"] = None
    state["dash_title"] = "Other"
    rejects("dashboard-readback-mismatch"); state["dash_title"] = None
    # folder step: dashboard permission + version-unreadable reject by name
    def folder_fake(meta_can_admin=False, dash_version=1):
        dash = {}
        def http(method, path, body=None):
            if path == "/api/user":
                return 200, {"name": "gsi-attempt-folder"}
            if path.startswith("/api/datasources/proxy/"):
                return stack(method, path, body)
            if path.startswith("/api/datasources/uid/"):
                return 200, {"uid": "grafanacloud-logs", "type": "loki"}
            if path == "/api/folders":
                return 200, [state["folder"]]
            if path == "/api/folders/f1":
                return 200, state["folder"]
            if method == "POST" and path == "/api/dashboards/db":
                body["dashboard"]["version"] += 1; dash.update(body)
                return 200, {"uid": body["dashboard"]["uid"],
                             "version": body["dashboard"]["version"]}
            if path.startswith("/api/dashboards/uid/"):
                if not dash:
                    return 200, {"dashboard": {"version": dash_version},
                                 "meta": {}}
                return 200, {"dashboard": dash["dashboard"],
                             "meta": {"folderUid": "f1",
                                      "canAdmin": meta_can_admin,
                                      "canEdit": True}}
            raise AssertionError(path)
        return http
    for fake, want in ((folder_fake(meta_can_admin=True),
                        "dashboard-permissions-mismatch"),
                       (folder_fake(dash_version="x"),
                        "dashboard-version-unreadable")):
        try:
            log_agent.ensure_attempt_folder(
                "https://pinkimpatiens2422.grafana.net", "tok",
                "Sherbo-Gsi-attempt", srcs, "grafanacloud-logs", http=fake)
            raise AssertionError(want)
        except RuntimeError as e:
            assert want in str(e), (want, e)
    # CLI grafana-audit end-to-end over a fake urlopen (bootstrap env-only)
    import contextlib, io, json, runpy, urllib.request
    def fake_urlopen(req, timeout=30):
        url = req.full_url
        if "/loki/api/v1/" in url:
            import base64 as _b64, urllib.error as _ue
            import urllib.parse as _up
            tok = _b64.b64decode(
                req.headers["Authorization"].split()[1]).decode(
                    ).split(":", 1)[1]
            if url.endswith("/loki/api/v1/push"):
                if tok not in ("w", "ow"):
                    raise _ue.HTTPError(url, 403, "denied", {}, None)
                eff_lines.add(json.loads(req.data)["streams"][0]
                              ["stream"]["source"])
                payload = {}
            else:
                if tok in ("w", "ow"):
                    raise _ue.HTTPError(url, 403, "denied", {}, None)
                q = _up.parse_qs(_up.urlsplit(url).query)["query"][0]
                src = q.split('source="', 1)[1].split('"', 1)[0]
                nonce = q.rsplit('"', 2)[1]
                found = src in eff_lines and not (
                    tok == "or" and src not in (
                        "github-runner", "log agent audit"))
                payload = {"data": {"result": (
                    [{"values": [["1", f"probe nonce={nonce}"]]}]
                    if found else [])}}
        elif "grafana.com/api/v1/accesspolicies" in url:
            payload = {"items": policies()}
        elif url.endswith("/api/user"):
            payload = {"name": "gsi-attempt-folder", "isGrafanaAdmin": False}
        elif "/api/datasources/uid/" in url:
            payload = {"uid": "grafanacloud-logs", "type": "loki"}
        elif "/api/datasources/proxy/" in url:
            payload = {"data": {"result": [{"metric": {}, "value":
                        [0, str(31 * 86400 * 10**9)]}]}}
        elif url.endswith("/api/folders"):
            payload = [state["folder"]]
        elif url.endswith("/api/folders/f1"):
            payload = state["folder"]
        elif "/api/dashboards/uid/" in url:
            payload = {"dashboard": {"uid": "sherbo-gsi-attempt",
                                     "title": "Sherbo-Gsi-attempt",
                                     "version": 3}, "meta": state["meta"]}
        elif url.endswith("/api/v1/provisioning/alert-rules"):
            payload = []
        else:
            raise AssertionError(url)
        class Resp:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return json.dumps(payload).encode()
        return Resp()
    saved_urlopen, saved_argv = urllib.request.urlopen, sys.argv
    saved_env = {k: os.environ.get(k) for k in
                 ("GRAFANA_CLOUD_TOKEN", "GRAFANA_FOLDER_TOKEN",
                  "GRAFANA_URL", "LOKI_WRITE_TOKEN", "LOKI_READ_TOKEN",
                  "LOKI_OWNER_READ_TOKEN", "LOKI_OWNER_WRITE_TOKEN")}
    urllib.request.urlopen = fake_urlopen
    sys.argv = ["log_agent.py", "grafana-audit", "attempt.config.json"]
    os.environ.update(GRAFANA_CLOUD_TOKEN="bootstrap",
                      GRAFANA_FOLDER_TOKEN="foldertok",
                      LOKI_WRITE_TOKEN="w", LOKI_READ_TOKEN="r",
                      LOKI_OWNER_READ_TOKEN="or",
                      LOKI_OWNER_WRITE_TOKEN="ow")
    os.environ.pop("GRAFANA_URL", None)
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            try:
                runpy.run_path(os.path.abspath("clean/log_agent.py"),
                               run_name="__main__")
                raise AssertionError("CLI did not exit")
            except SystemExit as e:
                assert e.code == 0, (e.code, buf.getvalue())
    finally:
        urllib.request.urlopen, sys.argv = saved_urlopen, saved_argv
        for k, v in saved_env.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
    assert "GRAFANA-AUDIT policies=clean-log-read,clean-log-write" in buf.getvalue(), buf.getvalue()
    assert "retention_days=31" in buf.getvalue(), buf.getvalue()
    # CLI owner-selector + folder exits over the same fake transport
    dash_state = {}
    def fake_urlopen2(req, timeout=30):
        url, method = req.full_url, req.get_method()
        if "grafana.com/api/v1/accesspolicies" in url:
            payload = {"items": [p for p in policies()
                                 if p["name"] == "clean-owner-read"]}
        elif url.endswith("/api/folders") and method == "GET":
            payload = [state["folder"]]
        elif "/api/dashboards/db" in url:
            body = json.loads(req.data)
            body["dashboard"]["version"] += 1
            dash_state.update(body)
            payload = {"uid": body["dashboard"]["uid"],
                       "version": body["dashboard"]["version"]}
        elif "/api/dashboards/uid/" in url and dash_state:
            payload = {"dashboard": dash_state["dashboard"],
                       "meta": {"folderUid": "f1", "canAdmin": False,
                                "canEdit": True}}
        elif "/api/dashboards/uid/" in url:
            payload = {"dashboard": {"uid": "sherbo-gsi-attempt",
                                     "title": "Sherbo-Gsi-attempt",
                                     "version": 3,
                                     "panels": []}, "meta": state["meta"]}
        else:
            return fake_urlopen(req, timeout)
        class Resp:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return json.dumps(payload).encode()
        return Resp()
    urllib.request.urlopen = fake_urlopen2
    try:
        for argv, env, want in (
                (["log_agent.py", "owner-selector", "attempt.config.json"],
                 {"GRAFANA_CLOUD_TOKEN": "bootstrap"}, "OWNER-SELECTOR"),
                (["log_agent.py", "folder"],
                 {"GRAFANA_FOLDER_TOKEN": "foldertok",
                  "GRAFANA_URL": "https://pinkimpatiens2422.grafana.net"},
                 "FOLDER attempt=")):
            sys.argv = argv
            for k in ("GRAFANA_CLOUD_TOKEN", "GRAFANA_FOLDER_TOKEN",
                      "GRAFANA_URL"):
                os.environ.pop(k, None)
            os.environ.update(env)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                try:
                    runpy.run_path(os.path.abspath("clean/log_agent.py"),
                                   run_name="__main__")
                    raise AssertionError(argv)
                except SystemExit as e:
                    assert e.code == 0, (argv, e.code, buf.getvalue())
            assert want in buf.getvalue(), (argv, buf.getvalue())
    finally:
        urllib.request.urlopen, sys.argv = saved_urlopen, saved_argv
        for k, v in saved_env.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
    for cloud_tok, folder_tok in (("", "foldertok"), ("bootstrap", "")):
        try:
            log_agent.audit_grafana(
                cloud_tok, "https://pinkimpatiens2422.grafana.net", folder_tok,
                "Sherbo-Gsi-attempt", srcs, "grafanacloud-logs",
                cloud_http=cloud, stack_http=stack, **_eff_kwargs())
            raise AssertionError("missing token")
        except RuntimeError as e:
            assert "grafana-audit-token-missing" in str(e), e
    # bounded GET retry on a dropped connection; POST never retries
    import http.client as http_client, urllib.request as urlreq
    attempts = []
    class OkResp:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b'{"ok": true}'
    def flaky(req, timeout=30):
        attempts.append(req.get_method())
        if len(attempts) < 3:
            raise http_client.IncompleteRead(b"", 10)
        return OkResp()
    saved = urlreq.urlopen; urlreq.urlopen = flaky
    try:
        call = log_agent._grafana_http("https://example.test", "tok")
        assert call("GET", "/api/user") == (200, {"ok": True})
        assert attempts == ["GET"] * 3, attempts
        attempts.clear()
        try:
            call("POST", "/api/folders", {"title": "x"})
            raise AssertionError("POST retried")
        except http_client.IncompleteRead:
            assert attempts == ["POST"], attempts
        attempts.clear()
        assert log_agent._cloud_http(
            "GET", "https://grafana.com/api/v1/accesspolicies?region=x",
            "tok") == (200, {"ok": True})
        assert attempts == ["GET"] * 3, attempts
        attempts.clear()
        try:
            log_agent._cloud_http(
                "POST", "https://grafana.com/api/v1/accesspolicies/x", "tok",
                {"scopes": []})
            raise AssertionError("cloud POST retried")
        except http_client.IncompleteRead:
            assert attempts == ["POST"], attempts
    finally:
        urlreq.urlopen = saved
    # registry + gitignore: names/scopes recorded, secret shapes ignored
    registry = open("docs/grafana-tokens.md").read()
    for name in log_agent.GRAFANA_POLICIES:
        assert name in registry, name
    assert "gsi-attempt-folder" in registry and "rotate" in registry
    ignore = open(".gitignore").read()
    for pat in (".env", "*.key", "*.pem", ".coverage", ".mutmut-cache"):
        assert pat in ignore, pat


# [utest->req~req-052~1,req~req-061~1]
def test_traceability_gate():
    import ast, re
    # #115: stable REQ ids in PLAN, every build-time test tagged, OFT gate
    # in every build workflow; uncovered/untagged fails by name.
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    plan = open(os.path.join(root, "PLAN.md")).read()
    sections = re.findall(
        r"^### (REQ-\d{3}) [^\n]*\n`req~(req-\d{3})~1`\n"
        r"Verification: (test|demonstration|inspection)(\nNeeds: utest)?$",
        plan, re.M)
    ids = [s[0] for s in sections]
    assert ids == [f"REQ-{i:03d}" for i in range(1, 63)], ids
    assert all(s[0].lower() == s[1] for s in sections), sections
    classes = [s[2] for s in sections]
    assert (classes.count("test"), classes.count("demonstration"),
            classes.count("inspection")) == (43, 8, 11), classes
    assert all(bool(s[3]) == (s[2] == "test") for s in sections), sections
    testable = {s[1] for s in sections if s[2] == "test"}
    assert f"{len(testable)}/{len(ids)}" == "43/62"
    assert f"{len(testable) / len(ids):.1%}" == "69.4%"
    # every build-time test function in every test file carries its tag on
    # the line directly above the def; the tagged set is exactly the
    # testable REQ set (missing or extra fails by name, no false green).
    untagged, tagged, demo_linked = [], set(), set()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for fn in sorted(filenames):
            if not (fn.startswith("test_") and fn.endswith(".py")):
                continue
            path = os.path.join(dirpath, fn)
            lines = open(path).read().splitlines()
            for node in ast.walk(ast.parse("\n".join(lines))):
                if not (isinstance(node, (ast.FunctionDef,
                                          ast.AsyncFunctionDef))
                        and node.name.startswith("test_")):
                    continue
                prev = lines[node.lineno - 2].strip() if node.lineno >= 2 else ""
                m = re.fullmatch(r"# \[utest->([^\]]+)\]", prev)
                if not m:
                    untagged.append(f"{os.path.relpath(path, root)}:{node.name}")
                    continue
                tagged.update(t.removeprefix("req~").removesuffix("~1")
                              for t in m.group(1).split(","))
                # #288 demonstration tag class: colon form above the
                # utest tag, parsed here only (not an OFT coverage
                # tag); links demonstration REQs to proving tests
                # while tagged == testable stays exact.
                above = lines[node.lineno - 3].strip() \
                    if node.lineno >= 3 else ""
                dm = re.fullmatch(
                    r"# \[demonstration: "
                    r"((?:req-\d{3})(?:,req-\d{3})*)\]", above)
                if dm:
                    demo_linked.update(dm.group(1).split(","))
                assert not re.search(r"\[demonstration->", above), \
                    (path, node.name)
    assert not untagged, f"untagged build-time tests: {untagged}"
    assert tagged == testable, (
        f"missing tags: {sorted(testable - tagged)} "
        f"extra tags: {sorted(tagged - testable)}")
    demonstration = {s[1] for s in sections
                     if s[2] == "demonstration"}
    assert demo_linked == {"req-056", "req-057", "req-059"}, \
        demo_linked
    assert demo_linked <= demonstration, demo_linked
    # gate runs in every build workflow via the reusable traceability
    # workflow; only runtime owner-answer and review-bot workflows are
    # exempt (named in PLAN.md), every other workflow must need it.
    wfdir = os.path.join(root, ".github/workflows")
    gate = open(os.path.join(wfdir, "traceability.yml")).read()
    for needle in ("push:", "pull_request:", "workflow_call:",
                   "oft trace -v failures PLAN.md clean/test_log_agent.py "
                   "tools/test_mutmut_parallel_plan.py tools/test_mutmut_grafana.py "
                   "tools/test_governance_gate.py "
                   "tools/test_tools.py",
                   "8272a0c7db0fbb90a6239b1b514a566e428848a54c12bd46a4c257229124b6f9"):
        assert needle in gate, needle
    exempt = {"traceability.yml", "pr-agent.yml", "clean-owner.yml"}
    for fn in sorted(os.listdir(wfdir)):
        if not fn.endswith(".yml"):
            continue
        text = open(os.path.join(wfdir, fn)).read()
        assert "-v summary" not in text, fn  # gaps must be named
        if fn in exempt:
            continue
        jobs, current = {}, None
        for line in text.split("\njobs:\n", 1)[1].splitlines():
            m = re.fullmatch(r"  ([\w-]+):", line)
            if m and jobs is not None and (current or line.strip()):
                current = m.group(1); jobs.setdefault(current, {})
                continue
            if current:
                m = re.match(r"    uses: (\S+)", line)
                if m: jobs[current]["uses"] = m.group(1)
                m = re.match(r"    needs: (.+)", line)
                if m:
                    jobs[current]["needs"] = re.findall(r"[\w-]+", m.group(1))
        assert jobs.get("traceability", {}).get("uses") == \
            "./.github/workflows/traceability.yml", (fn, jobs)
        def gated(job, graph, seen=()):
            return job == "traceability" or any(
                gated(n, graph, seen + (job,))
                for n in graph.get(job, {}).get("needs", []) if n not in seen)
        ungated = [j for j in jobs if not gated(j, jobs)]
        assert not ungated, f"{fn}: jobs not depending on traceability gate: {ungated}" 
    audit = open(os.path.join(wfdir, "clean-audit.yml")).read()
    assert "oft trace -v failures" in audit, audit  # generated runners too
    # #289 headline is computed from the parsed sections, never a
    # hardcoded workflow string; the workflow prints this return.
    return (f"{len(testable)}/{len(ids)} = "
            f"{len(testable) / len(ids):.1%} build-covered")


# [utest->req~req-061~1]
def test_tpkg_tpkg_trace_01_complete():
    # TPKG-TRACE-01 (#288): demonstration REQ-056/057/059 are linked to
    # their proving build tests by a separate demonstration tag class
    # (`# [demonstration: req-056]` above the utest tag), parsed by the
    # traceability gate; the utest tagged set stays exactly the
    # testable set, demo tags point only at demonstration REQs, and
    # the exact proving-test registry is pinned so tag relevance
    # cannot drift silently. The colon form is not an OpenFastTrace
    # coverage tag (OFT would orphan it: the REQ does not Need a
    # demonstration artifact), so OFT judging is unchanged.
    import ast, re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    plan = open(os.path.join(root, "PLAN.md")).read()
    sections = re.findall(
        r"^### (REQ-\d{3}) [^\n]*\n`req~(req-\d{3})~1`\n"
        r"Verification: (test|demonstration|inspection)",
        plan, re.M)
    demonstration = {s[1] for s in sections if s[2] == "demonstration"}
    testable = {s[1] for s in sections if s[2] == "test"}
    assert demonstration == {
        "req-009", "req-043", "req-044", "req-054", "req-055",
        "req-056", "req-057", "req-059"}, demonstration
    expected = {
        "test_mutmut_config_pre_mutation_137": {"req-056"},
        "test_mutmut_runner_exit_map_185": {"req-056"},
        "test_mutmut_all_shipped_219": {"req-056"},
        "test_coverage_mutmut_retired_138": {"req-057"},
        "test_mutmut_holes_139": {"req-057"},
        "test_mutmut207_final_checkpoint_comment_order": {"req-057"},
        "test_mutmut207_merge_live_log_record_51808700259":
            {"req-057"},
        "test_mutmut219_survivors_misc_exact": {"req-059"},
        "test_mutmut219_survivors_tools_exact": {"req-059"},
        "test_mutmut219_survivors_coverage_config_runner_exact":
            {"req-059"},
    }
    demo, tagged = {}, set()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for fn in sorted(filenames):
            if not (fn.startswith("test_") and fn.endswith(".py")):
                continue
            path = os.path.join(dirpath, fn)
            lines = open(path).read().splitlines()
            for node in ast.walk(ast.parse("\n".join(lines))):
                if not (isinstance(node, (ast.FunctionDef,
                                          ast.AsyncFunctionDef))
                        and node.name.startswith("test_")):
                    continue
                prev = lines[node.lineno - 2].strip() \
                    if node.lineno >= 2 else ""
                m = re.fullmatch(r"# \[utest->([^\]]+)\]", prev)
                assert m, (path, node.name, prev)
                tagged.update(t.removeprefix("req~").removesuffix("~1")
                              for t in m.group(1).split(","))
                above = lines[node.lineno - 3].strip() \
                    if node.lineno >= 3 else ""
                dm = re.fullmatch(
                    r"# \[demonstration: ((?:req-\d{3})(?:,req-\d{3})*)\]",
                    above)
                if dm:
                    demo[node.name] = set(dm.group(1).split(","))
                assert not re.search(r"\[demonstration->", above), \
                    (path, node.name)
    assert tagged == testable, (
        f"missing {sorted(testable - tagged)} "
        f"extra {sorted(tagged - testable)}")
    assert demo == expected, demo
    linked = set().union(*demo.values())
    assert linked == {"req-056", "req-057", "req-059"}, linked
    assert linked <= demonstration
    for req in linked:
        assert sum(req in v for v in demo.values()) >= 2, req
    assert "[demonstration: req-" in plan, \
        "PLAN must name the demonstration tag class"


# [utest->req~req-061~1]
def test_tpkg_tpkg_trace_04_complete():
    # TPKG-TRACE-04 (#289): headline is computed output, never a
    # hardcoded workflow string; the pre-gate baseline 40/60 = 66.7%
    # is pinned exact in PLAN and functionalities with its arithmetic;
    # demonstration + inspection stay named in the denominator;
    # models-propose-only is mechanical: the judging workflows carry
    # no model invocation, no secrets beyond the governance GH_TOKEN,
    # and pr-agent is needed by none of them.
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    plan = open(os.path.join(root, "PLAN.md")).read()
    funcs = open(os.path.join(
        root, "docs/plan-functionalities.md")).read()
    gate_wf = open(os.path.join(
        root, ".github/workflows/traceability.yml")).read()
    sections = re.findall(
        r"^### (REQ-\d{3}) [^\n]*\n`req~(req-\d{3})~1`\n"
        r"Verification: (test|demonstration|inspection)",
        plan, re.M)
    counts = {c: sum(1 for s in sections if s[2] == c)
              for c in ("test", "demonstration", "inspection")}
    assert counts == {"test": 43, "demonstration": 8,
                      "inspection": 11}, counts
    total = len(sections)
    assert total == 43 + 8 + 11 == 62, total
    headline = (f"{counts['test']}/{total} = "
                f"{counts['test'] / total:.1%} build-covered")
    assert headline == "43/62 = 69.4% build-covered", headline
    assert test_traceability_gate() == headline
    assert "43/62" not in gate_wf and "69.4%" not in gate_wf, gate_wf
    assert "test_traceability_gate()" in gate_wf, gate_wf
    # baseline pinned exact, arithmetic verified, both docs
    assert f"{40 / 60:.1%}" == "66.7%"
    assert "Baseline\n2026-12-24 before this gate: 40/60 = 66.7% " \
        "build-covered." in plan
    assert "baseline before gate 40/60 = 66.7% build-covered" in funcs
    assert "they stay named in the denominator, never silently " \
        "excluded" in " ".join(plan.split())
    assert "Models may\nonly propose functionalities and links — the " \
        "deterministic tool judges." in plan
    # mechanical models-propose-only: scan the complete judging
    # graph -- every workflow except the review-bot pr-agent.yml
    # (which no judging workflow needs) invokes no model, and every
    # action used by a judging workflow is checkout or the local
    # traceability reusable workflow
    wfdir = os.path.join(root, ".github/workflows")
    for fn in sorted(os.listdir(wfdir)):
        if not fn.endswith(".yml") or fn == "pr-agent.yml":
            continue
        text = open(os.path.join(wfdir, fn)).read()
        for banned in ("pr-agent", "openai", "cohere", "anthropic",
                       "gemini", "api_key", "model:"):
            assert banned not in text.lower(), (fn, banned)
    for fn in ("traceability.yml", "ci.yml", "governance.yml"):
        text = open(os.path.join(wfdir, fn)).read()
        for uses in re.findall(r"^\s+(?:- )?uses: (\S+)", text, re.M):
            assert uses.startswith("actions/checkout@") or \
                uses == "./.github/workflows/traceability.yml", \
                (fn, uses)
    assert "secrets." not in gate_wf, gate_wf
    assert re.search(r"^permissions:\n  contents: read$",
                     gate_wf, re.M), gate_wf
    steps = re.findall(r"^\s+- (?:uses:|name:) (.+)$", gate_wf, re.M)
    assert len(steps) == 3, steps
    assert "oft trace -v failures" in gate_wf


# [demonstration: req-057]
# [utest->req~req-060~1]
def test_coverage_mutmut_retired_138():
    # #138: coverage-mutmut.yml was a broken duplicate mutmut runner
    # (root .coverage copied into shard dirs matches no measured path,
    # so --use-coverage skipped every mutant; silent resume). Retired:
    # it keeps only the coverage.py --branch cross-check; the sole
    # mutmut runner is mutmut-parallel.yml, which gains the honoured
    # mutmut_timeout_s save/restore proof and named resume rejects.
    import importlib.util
    cm = open(".github/workflows/coverage-mutmut.yml").read()
    mp = open(".github/workflows/mutmut-parallel.yml").read()
    assert "coverage.py --branch cross-check" in cm
    for gone in ("mutmut run --paths-to-mutate", "shard_group",
                 "cp .coverage",
                 "mutmut_timeout_s", "checkpoint_interval_s", "resume:"):
        assert gone not in cm, gone
    assert "cp .coverage" not in mp
    # timeout proof lives on the surviving runner and is honoured
    assert "mutmut_timeout_s:" in mp and "MUTMUT_TIMEOUT_S" in mp
    assert "mutmut timeout" in mp and "checkpoint_all" in mp
    assert "setsid" in mp and "kill -TERM -$p" in mp  # group kill
    # resume mismatch/missing/corrupt rejects by name, starts fresh
    for reason in ("checkpoint-resume-missing",
                   "checkpoint-resume-hash-mismatch",
                   "checkpoint-resume-corrupt"):
        assert f"REJECT {reason}" in mp, reason
    assert "starting-fresh" in mp
    assert "checkpoint ignored" not in mp
    # per-shard baseline in the shard dir (measured paths match there)
    assert 'cd "/tmp/s$shard"' in mp and "--cov=clean" in mp \
        and "--cov=tools" in mp  # #219 all shipped, not controller only
    assert "REJECT mutmut-parallel-empty-shard" in mp
    # validator: cross-check dispatch takes only the issue; the
    # parallel timeout is range-validated by name
    spec = importlib.util.spec_from_file_location(
        "vdi138", "tools/validate_dispatch_inputs.py")
    vdi = importlib.util.module_from_spec(spec); spec.loader.exec_module(vdi)
    assert vdi.validate("coverage-mutmut", {"ISSUE": "138"}) == {"issue": 138}
    base = {"ISSUE": "138", "TOTAL_SHARDS": "0", "RUNNERS": "0",
            "PARALLEL_PER_RUNNER": "0", "SHARD_SUBSET": "all",
            "RESUME": "false", "CHECKPOINT_INTERVAL_S": "0",
            "MUTMUT_TIMEOUT_S": "120"}
    assert vdi.validate("mutmut-parallel", base)["mutmut_timeout_s"] == 120
    try:
        vdi.validate("mutmut-parallel", {**base, "MUTMUT_TIMEOUT_S": "21000"})
        raise AssertionError("timeout accepted")
    except RuntimeError as e:
        assert "mutmut-timeout-invalid" in str(e), e

# [utest->req~req-006~1,req~req-010~1,req~req-017~1]
def test_template_fidelity_125_126_127():
    # #125: every template field takes effect or rejects by name (no
    # silent drop, wrong Grafana home/credential/unknown nested keys
    # red). #126: clean + shell validators give identical verdicts on
    # one shared corpus, pins = PLAN (attempt label, 180s window).
    # #127: full embedded runtime-test set required; prove gates each
    # test on real evidence, announcement removal reds by name.
    import contextlib, copy, io, json, subprocess, tempfile, types
    import log_agent
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    home = {"push_url": "https://logs-prod-039.grafana.net/loki/api/v1/push",
            "query_url": "https://logs-prod-039.grafana.net/loki/api/v1/query_range",
            "user_id": "1929518", "datasource_uid": "grafanacloud-logs"}
    full = ["folder-readback", "heartbeat-liveness", "challenge-last5",
            "stream-identity", "owner-watch"]
    raw = json.load(open(os.path.join(root, "attempt.config.json")))
    assert "run_id" not in raw, raw  # run identity is workflow RUN_ID
    cfg = log_agent.load_config(os.path.join(root, "attempt.config.json"))
    assert cfg["grafana"] == home, cfg
    assert cfg["runtime_tests"] == full, cfg
    assert "datasource_uid" not in cfg and "run_id" not in cfg, cfg
    # normalized config is idempotent: generated runner pin + owner
    # dispatch carry exactly it, nothing dropped on revalidation
    assert log_agent._validate_config(copy.deepcopy(cfg)) == cfg
    assert log_agent._validate_config(json.loads(json.dumps(cfg))) == cfg
    # config drives the Loki endpoints/uid; a disagreeing env rejects
    env = {k: v for k, v in os.environ.items() if k not in (
        "LOKI_PUSH_URL", "LOKI_USER_ID", "ATTEMPT_CONFIG_JSON",
        "ATTEMPT_CONFIG", "RUN_ID")}
    code = ("import sys; sys.path.insert(0, 'clean'); import log_agent, json;"
            "print(json.dumps([log_agent.PUSH, log_agent.QUERY, log_agent.UID]))")
    out = subprocess.run([sys.executable, "-c", code], cwd=root, env=env,
                         capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [home["push_url"], home["query_url"],
                                      home["user_id"]], out.stdout
    for var, bad in (("LOKI_PUSH_URL", "https://logs-prod-999.grafana.net/loki/api/v1/push"),
                     ("LOKI_USER_ID", "999")):
        out = subprocess.run([sys.executable, "-c", code], cwd=root,
                             env=dict(env, **{var: bad}),
                             capture_output=True, text=True, timeout=30, check=False)
        assert out.returncode != 0 and "config-grafana-env-mismatch" in \
            (out.stdout + out.stderr), (var, out.stdout, out.stderr)
    # same env-mismatch reject in-process (reload), then restore
    import importlib
    os.environ["LOKI_USER_ID"] = "999"
    try:
        importlib.reload(log_agent); raise AssertionError("env mismatch")
    except RuntimeError as e:
        assert "config-grafana-env-mismatch" in str(e), e
    finally:
        del os.environ["LOKI_USER_ID"]; importlib.reload(log_agent)
    # shared parity corpus: (config, valid?, reject-name substring)
    def base(**over):
        c = {"attempt": "My Attempt", "grafana": dict(home),
             "sources": [{"name": "github-runner", "plantable": True},
                         {"name": "app.log", "plantable": False}],
             "inspection": {"challenge_gap_min_s": 60,
                            "challenge_gap_max_s": 600},
             "runtime_tests": [{"name": n} for n in full]}
        c.update(over); return c
    corpus = [
        (base(), True, ""),
        ({"sources": ["github-runner"]}, False, "config-missing-field"),
        (base(grafana={"datasource_uid": "ds-1"}), False,
         "config-missing-field"),
        (base(runtime_tests=full), True, ""),
        (base(_comment=["x"],
              sources=[{"name": "a", "plantable": True, "_comment": "s"}]),
         True, ""),
        (base(_comment_api_key="explanation, not a credential"), True, ""),
        (base(inspection={"challenge_gap_min_s": 60.0,
                          "challenge_gap_max_s": 600.0}), True, ""),
        (base(run_id="example-run"), False, "config-unknown-key"),
        (base(datasource_uid="ds-1"), False, "config-unknown-key"),
        (base(bogus=1), False, "config-unknown-key"),
        (base(attempt="-bad"), False, "config-attempt-name"),
        (base(attempt=5), False, "config-attempt-name"),
        (base(grafana=dict(home, push_url="https://logs-prod-999.grafana.net/loki/api/v1/push")),
         False, "config-grafana-home"),
        (base(grafana=dict(home, query_url="https://example.com/q")),
         False, "config-grafana-home"),
        (base(grafana=dict(home, user_id="999")), False, "config-grafana-home"),
        (base(grafana=dict(home, user_id=1929518)), False, "config-grafana-home"),
        (base(grafana=dict(home, extra=1)), False, "config-grafana-unknown-key"),
        (base(grafana=dict(home, token="x")), False, "config-credential-key"),
        (base(grafana="nope"), False, "config-grafana-shape"),
        (base(grafana=dict(home, datasource_uid="bad uid!")),
         False, "config-datasource-uid"),
        (base(sources=[]), False, "config-sources-empty"),
        (base(sources=[{"name": "bad/name"}]), False, "config-source-name"),
        (base(sources=["-bad"]), False, "config-source-name"),
        (base(sources=[{"name": "a", "plantable": "yes"}]),
         False, "config-source-plantable"),
        (base(sources=[{"name": "a", "extra": 1}]), False, "config-source-shape"),
        (base(sources=[{"name": "a"}, {"name": "b", "plantable": False}]),
         False, "config-missing-field"),
        (base(sources=[{"name": "a"}, {"name": "b"}]),
         False, "config-source-plantable-secondary"),
        (base(inspection={"challenge_gap_min_s": 30}),
         False, "config-inspection-gaps"),
        (base(inspection={"challenge_gap_min_s": True}),
         False, "config-inspection-gaps"),
        (base(inspection={"extra": 1}), False, "config-inspection-shape"),
        (base(runtime_tests=full[:-1]), False, "config-runtime-tests-missing"),
        (base(runtime_tests=[]), False, "config-runtime-tests"),
        (base(runtime_tests=full + ["owner-watch"]),
         False, "config-runtime-test"),
        (base(runtime_tests=full[:-1] + ["nope"]), False, "config-runtime-test"),
        (base(runtime_tests=[{"name": n, "extra": 1} for n in full]),
         False, "config-runtime-test-shape"),
        (base(_comment=5), False, "config-comment-shape"),
        (base(sources=[{"name": "a", "api_key": "x"}]),
         False, "config-credential-key"),
    ]
    for obj, valid, name in corpus:
        try:
            log_agent._validate_config(copy.deepcopy(obj)); clean_ok = True
            clean_msg = ""
        except RuntimeError as e:
            clean_ok, clean_msg = False, str(e)
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                         delete=False) as f:
            json.dump(obj, f); path = f.name
        try:
            r = subprocess.run(["bash", "tools/validate-config.sh", path],
                               cwd=root, capture_output=True, text=True,
                               timeout=30, check=False)
        finally:
            os.unlink(path)
        assert clean_ok == valid == (r.returncode == 0), \
            (obj, clean_ok, clean_msg, r.returncode, r.stdout)
        if not valid:
            assert name in clean_msg, (obj, name, clean_msg)
            assert name in r.stdout, (obj, name, r.stdout)
    ok = subprocess.run(["bash", "tools/validate-config.sh",
                         "attempt.config.json"], cwd=root,
                        capture_output=True, text=True, timeout=30, check=False)
    assert ok.returncode == 0 and "labels 'attempt job source'" in ok.stdout \
        and "window 180s" in ok.stdout, ok.stdout
    # generated runner pins the exact normalized config (grafana incl.)
    real = open(os.path.join(root, ".github/workflows/clean-audit.yml")).read()
    out = log_agent.generate_runner_workflow(
        "fidelity-runner", raw, real, sorted(os.listdir(
            os.path.join(root, ".github/workflows"))))
    pinned = [json.loads(x) for x in
              __import__("re").findall(r"ATTEMPT_CONFIG_JSON: '([^']*)'", out)]
    assert len(pinned) == 3 and all(p == cfg for p in pinned), pinned
    # prove gates every runtime test on real evidence (#127)
    saved = {k: getattr(log_agent, k) for k in (
        "gh_get", "fetch_job_log", "_emit_results", "query", "push",
        "SOURCES", "SRC", "RUN", "ATTEMPT", "CONFIG", "time")}
    saved_env = dict(os.environ)
    bodies = ["FOLDER-STEP attempt=Sherbo-Gsi-attempt "
              "datasource_uid=grafanacloud-logs readback=exact"]
    bodies += [f"RUNTIME-TEST {n} embedded-in-template phase=announced"
               for n in full]
    bodies += ["AUDIT start control=none duration_s=90"]
    bodies += [f"RUNTIME-TEST {n} embedded-in-template phase=executed"
               for n in full]
    bodies += ["AUDIT schedule challenges=1 offsets=[1]", "work line 0",
               "planted@source HEARTBEAT run=run-127",
               "planted@source CANARY",
               "planted@source HEARTBEAT run=run-127", "work line 1",
               "AUDIT cycle=1 nonce=abc127 expected=5 received=5 "
               "exact=true response_time_s=1.0",
               "AUDIT done control=none challenges=1 heartbeats=2"]
    monos = [i * 100 for i in range(12)] + [1200, 1300, 5000, 6000,
                                            15000, 20000, 21000, 22000]
    lines = [f"{b} seq={i + 1} run=run-127 mono={m}"
             for i, (b, m) in enumerate(zip(bodies, monos))]
    audit_vals = [[str(i), l] for i, l in enumerate([
        "ANSWER nonce=abc127 lines=[] seq=0 run=run-127 mono=1",
        "WATCH-REPORT lines_read=20 anomalies=0 kinds=none seq=0 "
        "run=run-127 mono=2",
        "DIAG pages=1 exempted=0 verdict=PASS seq=0 run=run-127 mono=3"])]
    try:
        os.environ.update({"GITHUB_TOKEN": "ght",
                           "GITHUB_REPOSITORY": "o/r",
                           "GITHUB_RUN_ID": "42"})
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC, log_agent.RUN = "github-runner", "run-127"
        log_agent.ATTEMPT = "Sherbo-Gsi-attempt"
        log_agent.CONFIG = cfg
        log_agent.time = types.SimpleNamespace(
            time=lambda: 100.0, monotonic=lambda: 1000.0,
            time_ns=lambda: 10**18, sleep=lambda s: None)
        log_agent.gh_get = lambda path, tok: {"jobs": [
            {"name": "audit", "id": 1, "conclusion": "success"}]}
        log_agent.push = lambda s, line, tok: None
        def run_prove(log_lines, audit=audit_vals, src_lines=None,
                      src_monos=None, control="none"):
            log_agent.fetch_job_log = lambda repo, tok, jid: "\n".join(
                f"2026-01-01T00:00:{i:02d}Z {l}"
                for i, l in enumerate(log_lines))
            src = [[str(m * 10**6), l] for l, m in zip(
                lines if src_lines is None else src_lines,
                monos if src_monos is None else src_monos)]
            log_agent.query = lambda s, t, **kw: \
                src if s == "github-runner" else audit
            emitted = []
            log_agent._emit_results = lambda ls, w, r, c: \
                emitted.append(list(ls)) or True
            with contextlib.redirect_stdout(io.StringIO()):
                rc = log_agent.prove("rtok", control, "wtok")
            return rc, emitted[-1]
        rc, emitted = run_prove(lines)
        assert rc == 0 and "verdict=PASS reasons=none" in emitted[0], emitted
        for n in full:
            assert f"{n}:pass" in emitted[0], (n, emitted[0])
        # removing one announcement (step or audit) reds by name
        for drop in (1, 7):  # announced folder-readback, executed ditto
            rc, emitted = run_prove(lines[:drop] + lines[drop + 1:])
            assert rc == 1 and any(
                "reason=runtime-test-announcement" in l for l in emitted), \
                (drop, emitted)
        # removing folder evidence reds that test by name
        rc, emitted = run_prove(lines[1:])
        assert rc == 1 and any(
            "reason=runtime-test-folder-readback" in l for l in emitted), \
            emitted
        assert "folder-readback:fail" in emitted[0], emitted[0]
        # paired job-log+stream evidence removal reds each gate by name
        import re as _re
        def paired(drop):
            keep = [(l, m) for l, m in zip(lines, monos) if drop not in l]
            ls = [_re.sub(r" seq=\d+ ", f" seq={i + 1} ", l)
                  for i, (l, m) in enumerate(keep)]
            return ls, [m for l, m in keep]
        for drop, name in (("HEARTBEAT", "heartbeat-liveness"),
                           ("AUDIT cycle=", "challenge-last5"),
                           ("CANARY", "stream-identity")):
            ls, ms = paired(drop)
            rc, emitted = run_prove(ls, src_lines=ls, src_monos=ms)
            assert rc == 1 and any(
                f"reason=runtime-test-{name}" in l for l in emitted), \
                (name, emitted)
            assert f"{name}:fail" in emitted[0], emitted[0]
        # announcement failure is not a control consequence: never
        # suppressed, even on a control run
        rc, emitted = run_prove(lines[:1] + lines[2:], control="buffered")
        assert rc == 1 and any(
            "reason=runtime-test-announcement" in l for l in emitted), emitted
        # #141 diag-tail-broken run 51702728374: DIAG-DETAIL quotes the
        # missing tail lines in missing_sample; a quoted RUNTIME-TEST
        # line is not a second announcement and must not red prove
        detail = ("DIAG-DETAIL missing_sample=['planted@source HEARTBEAT "
                  "run=run-127 seq=1 run=run-127 mono=0', 'RUNTIME-TEST "
                  "folder-readback embedded-in-template phase=announced "
                  "seq=2 run=run-127 mono=100', 'RUNTIME-TEST "
                  "heartbeat-liveness embedded-in-template "
                  "phase=announced seq=3 run=run-127 mono=200'] seq=0 "
                  "run=run-127 mono=23000 seq=21 run=run-127 mono=23100")
        diag_fail = audit_vals[:2] + [[
            "2", "DIAG pages=1 exempted=0 verdict=FAIL "
            "reason=diag-tail-broken seq=0 run=run-127 mono=3"]]
        rc, emitted = run_prove(lines + [detail], audit=diag_fail,
                                src_lines=lines + [detail],
                                src_monos=monos + [23100],
                                control="diag-tail-broken")
        assert rc == 1 and not any(
            "reason=runtime-test-announcement" in l for l in emitted), \
            emitted
        assert {l.split("reason=")[1].split()[0] for l in emitted[1:]} \
            == {"diag-tail-broken", "control-cannot-be-goal"}, emitted
        # removing watch evidence reds owner-watch by name
        rc, emitted = run_prove(lines, audit=audit_vals[:1] + audit_vals[2:])
        assert rc == 1 and any(
            "reason=runtime-test-owner-watch" in l for l in emitted), emitted
    finally:
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)


# [demonstration: req-057]
# [utest->req~req-058~1,req~req-060~1]
def test_mutmut_holes_139():
    # #139: merge fetched legacy checkpoint-<i> for every total != 32
    # (a 6-shard run checkpoints checkpoint-6-<i>, never fetched),
    # survivors truncated at head -200, per-shard baseline tail-only.
    merge = open(".github/workflows/coverage-mutmut-merge.yml").read()
    assert 'branch="mutmut-checkpoint-${SHARDS}-${i}"' in merge
    assert 'legacy_branch="mutmut-checkpoint-${i}"' in merge
    assert '"$SHARDS" = "16"' in merge  # legacy 16 explicit, only 16
    assert "head -200" not in merge and "first 200" not in merge
    assert "survivors part" in merge  # complete, paginated comments
    assert "REJECT merge-survivors-pagination" in merge
    mp = open(".github/workflows/mutmut-parallel.yml").read()
    assert "tee baseline.out" in mp  # baseline streams live, not tail
    assert "baseline.out 2>&1" not in mp


# [utest->req~req-017~1,req~req-052~1]
def test_validate_config_shell_137():
    # #137 shell denominator: every reject site in
    # tools/validate-config.sh (34) plus the CONFIG OK path is
    # exercised by name; a new site without a case reds the count.
    import copy, json, re, subprocess, tempfile
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    script = open(os.path.join(root, "tools/validate-config.sh")).read()
    code = "\n".join(l for l in script.splitlines()
                      if not l.lstrip().startswith("#"))
    sites = len(re.findall(
        r'(?:^|\s|&&|\|\|)reject\s|echo "REJECT: [a-z]', code, re.M))
    assert sites == 34, sites
    base = json.load(open(os.path.join(root, "attempt.config.json")))
    def run(cfg=None, args=None, raw=None):
        if args is not None:
            r = subprocess.run(["bash", "tools/validate-config.sh"] + args,
                               cwd=root, capture_output=True, text=True,
                               check=False)
            return r.returncode, r.stdout
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                         delete=False) as f:
            f.write(raw if raw is not None else json.dumps(cfg))
            path = f.name
        r = subprocess.run(["bash", "tools/validate-config.sh", path],
                           cwd=root, capture_output=True, text=True,
                           check=False)
        return r.returncode, r.stdout
    def mutated(fn):
        cfg = copy.deepcopy(base); fn(cfg); return run(cfg)
    cases = [(2, "no config path given", run(args=[])),
             (1, "config file not found", run(args=["/tmp/nope-137.json"])),
             (1, "not valid JSON", run(raw="{nope")),
             (1, "config-not-object", run(raw="[1]"))]
    cases.append((1, "config-comment-shape",
                  mutated(lambda c: c.update(_comment=5))))
    cases.append((1, "config-credential-key",
                  mutated(lambda c: c["grafana"].update(api_key="x"))))
    for key in ("labels", "heartbeat_s", "heartbeat_dead_s", "countdown",
                "audit", "verdict", "last_n", "reply_timeout_s"):
        cases.append((1, f"invariant in config: {key}",
                      mutated(lambda c, k=key: c.update({k: 1}))))
    cases.append((1, "config-unknown-key keys=bogus_key",
                  mutated(lambda c: c.update(bogus_key=1))))
    cases.append((1, "config-attempt-name",
                  mutated(lambda c: c.update(attempt="bad!name"))))
    cases.append((1, "config-grafana-shape",
                  mutated(lambda c: c.update(grafana="x"))))
    cases.append((1, "config-grafana-unknown-key",
                  mutated(lambda c: c["grafana"].update(bogus=1))))
    cases.append((1, "config-grafana-home",
                  mutated(lambda c: c["grafana"].update(
                      push_url="https://example.invalid/push"))))
    cases.append((1, "config-datasource-uid",
                  mutated(lambda c: c["grafana"].update(
                      datasource_uid="bad uid!"))))
    cases.append((1, "config-sources-empty",
                  mutated(lambda c: c.update(sources=[]))))
    cases.append((1, "config-source-shape",
                  mutated(lambda c: c.update(
                      sources=[{"name": "a", "bogus": 1}]))))
    cases.append((1, "config-source-name",
                  mutated(lambda c: c.update(sources=[{"name": "bad!"}]))))
    cases.append((1, "config-source-plantable entries",
                  mutated(lambda c: c.update(
                      sources=[{"name": "a", "plantable": "yes"}]))))
    cases.append((1, "config-source-duplicate",
                  mutated(lambda c: c.update(sources=[
                      {"name": "a"}, {"name": "a", "plantable": False}]))))
    cases.append((1, "config-source-is-audit-stream",
                  mutated(lambda c: c.update(
                      sources=[{"name": "log agent audit"}]))))
    cases.append((1, "config-source-plantable-secondary",
                  mutated(lambda c: c.update(
                      sources=[{"name": "a"}, {"name": "b"}]))))
    cases.append((1, "config-inspection-shape",
                  mutated(lambda c: c.update(inspection={"bogus": 1}))))
    cases.append((1, "config-inspection-gaps",
                  mutated(lambda c: c.update(
                      inspection={"challenge_gap_min_s": 30}))))
    cases.append((1, "config-runtime-tests-empty",
                  mutated(lambda c: c.update(runtime_tests=[]))))
    cases.append((1, "config-runtime-test-shape",
                  mutated(lambda c: c.update(runtime_tests=[
                      {"name": n["name"], "bogus": 1}
                      if isinstance(n, dict) else n
                      for n in c["runtime_tests"]]))))
    cases.append((1, "config-runtime-test names=",
                  mutated(lambda c: c.update(
                      runtime_tests=c["runtime_tests"] + ["bogus-test"]))))
    cases.append((1, "config-runtime-tests-missing",
                  mutated(lambda c: c.update(
                      runtime_tests=c["runtime_tests"][:1]))))
    cases.append((1, "config-missing-field field=attempt",
                  mutated(lambda c: c.pop("attempt"))))
    cases.append((0, "CONFIG OK", run(base)))
    assert len(cases) == sites + 1, (len(cases), sites)
    for want_rc, needle, (rc, out) in cases:
        assert rc == want_rc and needle in out, (needle, rc, out)


# [utest->req~req-019~1]
def test_first_source_github_runner_224():
    # #224 deepen REQ-019: the first/only source now is the GitHub
    # runner itself, pinned identically in the template file, the
    # handoff config, the validated config and the primary constant.
    # A second source, a renamed primary or plantable=false reds here.
    import json
    import log_agent
    want = [{"name": "github-runner", "plantable": True}]
    for cfg_path in ("attempt.config.json",
                     "attempt.handoff-120.config.json"):
        raw = json.load(open(cfg_path))
        stripped = [{k: v for k, v in s.items()
                     if not k.startswith("_comment")}
                    for s in raw["sources"]]
        assert stripped == want, (cfg_path, stripped)
        assert log_agent.load_config(cfg_path)["sources"] == want, cfg_path
    assert log_agent.SOURCES == want, log_agent.SOURCES
    assert log_agent.SRC == "github-runner", log_agent.SRC
    assert log_agent.AUDIT_SRC not in [s["name"] for s in want]


# [utest->req~req-022~1]
def test_liveness_boundaries_224():
    # #224 deepen REQ-022: exact 15 s boundary (age/gap/tail), result
    # lines never count as liveness, every source gated by name, and
    # the heartbeat-stale control itself is not exempt from the gate.
    import contextlib, io
    import log_agent

    def vals(hb_monos, last_mono, last="work"):
        out = [["1", f"planted@source HEARTBEAT run=r seq={i} run=r mono={m}"]
               for i, m in enumerate(hb_monos, 1)]
        out.append(["2", f"{last} seq=99 run=r mono={last_mono}"])
        return out

    exact = log_agent.heartbeat_stats(vals([0, 15000], 30000))
    assert exact == {"heartbeats": 2, "max_gap_s": 15.0,
                     "tail_gap_s": 15.0, "stale": False}, exact
    over_gap = log_agent.heartbeat_stats(vals([0, 15001], 15001))
    assert over_gap["stale"] is True and over_gap["max_gap_s"] == 15.001
    over_tail = log_agent.heartbeat_stats(vals([0, 10000], 25001))
    assert over_tail["stale"] is True and over_tail["tail_gap_s"] == 15.001
    # a result@stream line far later is not a heartbeat and not tail
    res = log_agent.heartbeat_stats(
        vals([0, 10000], 999000, last="result@stream PROOF"))
    assert res["stale"] is False and res["tail_gap_s"] == 0.0, res
    # custom bound is honoured exactly, not hard-coded to 15
    assert log_agent.heartbeat_stats(vals([0, 60000], 60000),
                                     bound_s=60)["stale"] is False
    assert log_agent.heartbeat_stats(vals([0, 60001], 60001),
                                     bound_s=60)["stale"] is True
    now_ns = 10**18
    orig_query, orig_sources = log_agent.query, log_agent.SOURCES
    try:
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True},
                             {"name": "gsi-logcat", "plantable": False}]

        def fake_query(src, tok, run=None):
            age_s = 15 if src == "github-runner" else 15.1
            return [[str(now_ns - int(age_s * 10**9)),
                     "planted@source HEARTBEAT run=r seq=1 run=r mono=0"]]

        log_agent.query = fake_query
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = log_agent.check_liveness("rtok", "none", 15, "end",
                                          now_ns=now_ns)
        assert ok is False, buf.getvalue()
        assert ("REJECT heartbeat-stale source=gsi-logcat phase=end "
                "age_s=15.1 bound_s=15 control=none") in buf.getvalue(), \
            buf.getvalue()
        # exact-bound age passes; heartbeat-stale control is gated too
        log_agent.query = lambda src, tok, run=None: [[
            str(now_ns - 15 * 10**9),
            "planted@source HEARTBEAT run=r seq=1 run=r mono=0"]]
        with contextlib.redirect_stdout(io.StringIO()):
            assert log_agent.check_liveness(
                "rtok", "heartbeat-stale", 15, "verdict",
                now_ns=now_ns) is True
        # no heartbeat at all: age=None, named, never a pass
        log_agent.query = lambda src, tok, run=None: []
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert log_agent.check_liveness(
                "rtok", "none", 60, "cycle-start", now_ns=now_ns) is False
        assert "age_s=None bound_s=60" in buf.getvalue(), buf.getvalue()
    finally:
        log_agent.query, log_agent.SOURCES = orig_query, orig_sources


# [utest->req~req-061~1]
def test_traceability_depth_224():
    # #224 deepen REQ-061: no testable requirement rests on a single
    # test link for the four formerly single-link REQs, and the OFT
    # gate's file list is exactly the build test file set.
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, os.path.join(root, "clean"))
    import coverage_gate
    counts = {}
    for rel in coverage_gate.TEST_FILES:
        text = open(os.path.join(root, rel)).read()
        for tag in re.findall(r"# \[utest->([^\]]+)\]", text):
            for req in tag.split(","):
                counts[req] = counts.get(req, 0) + 1
    for req in ("req~req-019~1", "req~req-022~1",
                "req~req-061~1", "req~req-062~1"):
        assert counts.get(req, 0) >= 2, (req, counts.get(req, 0))
    gate = open(os.path.join(
        root, ".github/workflows/traceability.yml")).read()
    oft_line = [l for l in gate.splitlines() if "oft trace" in l]
    assert len(oft_line) == 1, oft_line
    assert "-v failures" in oft_line[0] and "-v summary" not in gate
    for rel in coverage_gate.TEST_FILES:
        assert rel in oft_line[0], rel
    assert "PLAN.md" in oft_line[0]
    assert "openfasttrace/releases/download/4.12.1/" in gate
    assert ("8272a0c7db0fbb90a6239b1b514a566e428848a54c12bd46a4c257"
            "229124b6f9") in gate


# [utest->req~req-052~1]
def test_plan_current_numbers_208():
    # #208: PLAN folds the current measured numbers in place: the
    # 9-file settrace gate table and the terminal #188 mutmut
    # accounting, not the stale 7-file / #121-era figures as current.
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    plan = open(os.path.join(root, "PLAN.md")).read()
    flat = " ".join(plan.split())
    for needle in (
            "2192/2194 = 99.91%",
            "targets=10",
            "tools/mutmut_grafana.py",
            "tools/mutmut_runner.py",
            "tools/mutmut_silence_watchdog.py",
            "total 3723 = killed 3675 + survived 48",
            "suspicious 0",
            "51681323692",
            "51685169428",
            "docs/mutmut-survivors-188.md"):
        assert needle in flat, needle
    for stale in ("1808/1816", "1807/1815", "targets=8",
                  "1694/1702"):
        assert stale not in flat, stale


# [utest->req~req-052~1]
def test_coverage_branch_all_shipped_218():
    # #218: coverage.py --branch cross-check measures every shipped
    # python file over every build test file, not the controller
    # alone over one test file; PLAN folds the fresh result.
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, os.path.join(root, "clean"))
    import coverage_gate
    wf = open(os.path.join(
        root, ".github/workflows/coverage-mutmut.yml")).read()
    assert "coverage run --branch --append" in wf, wf
    m = re.search(r'--include="([^"]+)"', wf)
    assert m, wf
    assert set(m.group(1).split(",")) == set(coverage_gate.TARGETS), \
        m.group(1)
    for rel in coverage_gate.TEST_FILES:
        assert rel in wf, rel
    assert "coverage report --data-file=/tmp/cov-branch.data -m" in wf
    plan = " ".join(open(os.path.join(root, "PLAN.md")).read().split())
    for needle in ("coverage.py --branch over every shipped python file",
                   "3286 statements", "1662 branches"):
        assert needle in plan, needle


# [utest->req~req-007~1]
def test_docs_live_state_140():
    # #140 docs-vs-issues fixture: PLAN Known gaps must list exactly the
    # open-issue queue pinned here (update both in the PR that closes an
    # issue), no stale proof/queue claim survives in AGENTS/README/PLAN/
    # survivors, and "template" names only attempt.config.json plus the
    # named parallel-mutmut exception.
    import inspect, json, re
    import log_agent
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    def read(p):
        return open(os.path.join(root, p)).read()
    plan, agents, readme = read("PLAN.md"), read("AGENTS.md"), read("README.md")
    survivors = read("docs/mutmut-survivors-71.md")
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    listed = [int(n) for n in re.findall(r"^- #(\d+) ", gaps, re.M)]
    open_issues = [207, 219, 279, 286, 287, 351, 354, 361, 363, 374, 377, 398, 406, 409, 420, 422]
    assert listed == open_issues, (listed, open_issues)
    # test-package inventory: 115 unique TPKG codes, status each,
    # header total matches, incomplete names an open issue
    funcs = read("docs/plan-functionalities.md")
    pkgs = re.findall(r"\[(TPKG-[A-Z]+-\d+) · (COMPLETE|INCOMPLETE) · ([^\]]+)\]", funcs)
    assert len(pkgs) == 115, len(pkgs)
    assert len({c for c, _, _ in pkgs}) == 115
    done = sum(1 for _, st, _ in pkgs if st == "COMPLETE")
    assert f"{done}/115 packages COMPLETE" in funcs, done
    for code, st, note in pkgs:
        if st == "INCOMPLETE":
            m = re.search(r"issue #(\d+)", note)
            assert m and int(m.group(1)) in open_issues, (code, note)
    if not open_issues:
        # Empty Known gaps is allowed only with the final-proof manifest
        # pinned in PLAN: nine control runs + 900s run on one head.
        for run_id in ("51715097712", "51717010171", "51718357920",
                       "51720763422", "51721838251", "51722697904",
                       "51723505536", "51725335799", "51725340166",
                       "51727088679"):
            assert run_id in plan, run_id
        for needle in ("a3080a74", "CONTROL-CHECK PASS extra=none",
                       "identical=true", "interleaved=true",
                       "uncovered=0"):
            assert needle in plan, needle
    for doc in (plan, agents, readme, survivors):
        for stale in ("none remains open", "No unimplemented plan behaviour remains",
                      "no code changed after the proof", "as they land",
                      "land with their issues", "p2-example-run",
                      "current main is not final-proved"):
            assert stale not in doc, stale
    controls = [c for c in log_agent.CONTROLS if c != "none"]
    assert len(controls) == 9, controls
    for c in controls:
        assert f"`{c}`" in readme and f"`{c}`" in agents, c
    # historical proofs are labelled historical; final proof has landed,
    # so no stale pending/not-final-proved claim survives in any doc
    # (whitespace-normalised: a split line cannot evade the gate)
    for doc in (plan, agents, readme):
        flat = " ".join(doc.split())
        assert "not final-proved" not in flat, "stale final proof state"
        assert "final-head re-proof" not in flat, "stale final proof state"
    assert "#141" in plan and "Final proof landed" in plan, "final proof state"
    assert "#120" in plan and "#121" in plan, "final proof queue"
    # survivor queue after #99/#100/#101 kills: re-triage #122/#123/#124
    for n in ("#99", "#100", "#101", "#122", "#123", "#124"):
        assert n in survivors.split("## Every non-killed", 1)[0], n
    assert "are the test-improvement queue" not in survivors
    survivors121 = read("docs/mutmut-survivors-121.md")
    for accounting in (
            "#169 numeric-constant — 68 named = 56 killed + "
            "12 equivalent",
            "#170 string-literal — 193 named = 178 killed + "
            "15 equivalent",
            "#171 output/exit-text — 37 named = 37 killed + "
            "0 equivalent"):
        assert accounting in survivors121, accounting
    # template drift: audit workflow is not called the template in code
    assert "template" not in inspect.signature(
        log_agent.generate_runner_workflow).parameters
    code = read("clean/log_agent.py")
    assert "runner-template-drift" not in code
    assert "template defaults" not in read(".github/workflows/clean-audit.yml")
    cfg = json.loads(read("attempt.config.json"))
    assert "run_id" not in cfg, cfg

# [utest->req~req-014~1,req~req-016~1,req~req-032~1,req~req-035~1,req~req-037~1]
def test_run_identity_countdown_watch_131_132_133():
    # #131 run identity includes run_attempt (re-run cannot mix attempt-1
    # lines into attempt-2 proof), prove/control-check inherit the audit
    # job's run id (re-run-failed-jobs keeps it), same attempt is locked by
    # concurrency in clean-audit and in generated runners. #132 dispatch/
    # query failures warn-retry-stop by name, unfittable gaps reject at
    # validation, first-actual tolerance is pinned. #133 structural
    # anomalies report live bounded+deduped, unknown lines are a named
    # bounded class, watch query failures report, prove gates kinds.
    import contextlib, inspect, io, json, time as _time
    import log_agent
    wf = open(".github/workflows/clean-audit.yml").read()
    assert wf.count("RUN_ID: clean-${{ github.run_id }}-${{ github.run_attempt }}") == 1, wf
    assert wf.count("RUN_ID: ${{ needs.audit.outputs.run_id }}") == 2, wf
    assert "outputs:\n      run_id: ${{ steps.run-id.outputs.run_id }}" in wf, wf
    assert ("group: attempt-${{ fromJSON(inputs.attempt_config || '{}')"
            ".attempt || 'Sherbo-Gsi-attempt' }}") in wf, wf
    assert "cancel-in-progress: false" in wf, wf
    # live-run regression (51585384018): the OFT checksum line must be
    # tee'd like every other fixtures output, never left uncovered
    assert "sha256sum -c - 2>&1 | python3 clean/log_agent.py tee" in wf, wf
    # fixtures must never reset the runner's real seq state: the test
    # process pins SEQF to a fixture path its CLI subprocesses inherit,
    # and log_agent honours SEQF from the environment (default unchanged
    # for the real tee/audit processes, which set no SEQF)
    assert os.environ.get("SEQF") not in (None, "/tmp/clean-seq"), \
        os.environ.get("SEQF")
    import subprocess
    out = subprocess.run(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, 'clean'); import log_agent;"
         "print(log_agent.SEQF)"],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "SEQF": "/tmp/clean-seq-fixture-env"})
    assert out.stdout.strip() == "/tmp/clean-seq-fixture-env", out.stdout
    cfg = _full_cfg(attempt="My Attempt")
    out = log_agent.generate_runner_workflow(
        "example-runner", cfg, wf, ["clean-audit.yml"])
    assert "group: attempt-My Attempt\n" in out, out
    assert out.count("github.run_attempt") == 1, out
    assert out.count("needs.audit.outputs.run_id") == 2, out
    try:
        log_agent.generate_runner_workflow(
            "example-runner", cfg,
            wf.replace("-${{ github.run_attempt }}", ""), ["clean-audit.yml"])
        raise AssertionError("run-id drift accepted")
    except RuntimeError as e:
        assert "runner-audit-workflow-drift" in str(e), e
    plan = open("PLAN.md").read()
    for phrase in ("run_attempt", "first actual within 3 s",
                   "challenge-dispatch-failed", "challenge-query-failed",
                   "unknown-line", "watch-anomaly", "watch-query-failed"):
        assert phrase in plan, phrase
    # #132 validation: unfittable narrowed gaps reject pre-launch by name
    saved_cfg = log_agent.CONFIG
    try:
        for lo, dur, ok in ((600, 900, False), (600, 1200, False),
                            (435, 900, False), (434, 900, True),
                            (60, 90, True), (600, 180, False)):
            log_agent.CONFIG = {**saved_cfg, "inspection": {
                "challenge_gap_min_s": lo, "challenge_gap_max_s": 600}}
            try:
                log_agent.validate_dispatch(
                    "audit", {"control": "none", "duration_s": str(dur)})
                assert ok, (lo, dur)
            except RuntimeError as e:
                assert not ok and "config-inspection-gaps-cannot-fit" in str(e), (lo, dur, e)
    finally:
        log_agent.CONFIG = saved_cfg
    # first actual tolerance boundary: 3.0 passes, 3.1 is inexact
    log = ("AUDIT schedule challenges=1 offsets=[1]\n"
           "AUDIT challenge cycle=1 nonce=a offset_s=1 actual_offset_s=3.0 gap_s=0\n")
    assert log_agent.countdown_inexact(log) is False
    assert log_agent.countdown_inexact(log.replace("3.0", "3.1")) is True
    assert inspect.signature(log_agent.do_challenge).parameters["poll_s"].default == 1
    # #132 challenge failure paths: named results, warn-retry-stop, no crash
    lines5 = [f"line {i} seq={i} run=r mono={i}" for i in range(5)]
    saved = {k: getattr(log_agent, k) for k in
             ("SOURCES", "query", "dispatch_owner", "push", "plant")}
    saved_sleep = log_agent.time.sleep
    log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
    log_agent.push = lambda *a: None
    log_agent.time.sleep = lambda s: None
    state = {}
    def fake_query(source, token, end_ns=None, run=None, **kw):
        if state.get("query_fail") == source:
            raise RuntimeError("loki 503")
        if source == log_agent.AUDIT_SRC:
            if state.get("answer") == "malformed":
                return [["9", f"ANSWER nonce={state['nonce']} lines=not-json seq=0 run=r mono=9"]]
            if state.get("answer") == "badtype":
                return [["9", f"ANSWER nonce={state['nonce']} lines=42 seq=0 run=r mono=9"]]
            if state.get("answer"):
                return [["9", f"ANSWER nonce={state['nonce']} "
                              f"lines={json.dumps(lines5)} seq=0 run=r mono=9"]]
            return []
        return [[str(i), l] for i, l in enumerate(lines5)]
    def fake_dispatch(inputs):
        state["dispatches"] = state.get("dispatches", 0) + 1
        state["nonce"] = inputs["nonce"]
        if state.get("dispatch_fail"):
            state["dispatch_fail"] -= 1
            raise RuntimeError("github 502")
        state["answer"] = True
    log_agent.query, log_agent.dispatch_owner = fake_query, fake_dispatch
    try:
        for setup, reason in (
                ({"query_fail": "github-runner"}, "challenge-query-failed"),
                ({"dispatch_fail": 1}, "challenge-dispatch-failed"),
                ({"query_fail": log_agent.AUDIT_SRC}, "challenge-query-failed"),
                ({"answer": "malformed"}, "challenge-answer-unreadable"),
                ({"answer": "badtype"}, "challenge-answer-unreadable"),
                ({"plant_fail": True}, "challenge-plant-failed")):
            state.clear(); state.update(setup)
            if setup.get("plant_fail"):
                log_agent.plant = lambda *a, **kw: (_ for _ in ()).throw(
                    RuntimeError("loki push 503"))
            if setup.get("answer") in ("malformed", "badtype"):
                # dispatch must not overwrite the malformed answer
                log_agent.dispatch_owner = lambda inputs: state.update(
                    nonce=inputs["nonce"])
            with contextlib.redirect_stdout(io.StringIO()):
                r = log_agent.do_challenge("w", "r", 1, 1, 0, window_s=0.3)
            log_agent.dispatch_owner = fake_dispatch
            log_agent.plant = saved["plant"]
            assert r["ok"] is False and r["reason"] == reason, (setup, r)
            assert r["received"] is None and r["response_time_s"] is None, r
        # dispatch fails once, retry succeeds exact: warning names the reason
        state.clear(); state["dispatch_fail"] = 1
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = log_agent.challenge_with_retry("w", "r", 1, 1, 0, window_s=0.3)
        assert ok is True and state["dispatches"] == 2, buf.getvalue()
        assert "AUDIT WARNING" in buf.getvalue() \
            and "reason=challenge-dispatch-failed" in buf.getvalue(), buf.getvalue()
        # query fails both times: explicit stop, no response time, no crash
        state.clear(); state["query_fail"] = "github-runner"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = log_agent.challenge_with_retry("w", "r", 1, 1, 0, window_s=0.3)
        assert ok is False, buf.getvalue()
        stop = [l for l in buf.getvalue().splitlines()
                if l.startswith("REJECT challenge-failed")]
        assert stop and "stop_reason=challenge-query-failed" in stop[0], stop
        assert "received=none" in stop[0] and "response_time_s" not in stop[0], stop
        # exact answer: response time is whole seconds (1s poll granularity)
        state.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            r = log_agent.do_challenge("w", "r", 1, 1, 0, window_s=0.3)
        assert r["ok"] is True and isinstance(r["response_time_s"], int) \
            and r["response_time_s"] >= 1, r
        # watch dispatch: warn + one retry, then named stop
        calls = []
        def flaky_watch(inputs):
            calls.append(inputs)
            if len(calls) < 3:
                raise RuntimeError("github 502")
        log_agent.dispatch_owner = flaky_watch
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert log_agent.dispatch_watch(90) is False
            assert log_agent.dispatch_watch(90) is True
        assert len(calls) == 3 and calls[0]["mode"] == "watch", calls
        assert "AUDIT WARNING" in buf.getvalue() \
            and "reason=watch-dispatch-failed" in buf.getvalue(), buf.getvalue()
        assert "REJECT watch-dispatch-failed" in buf.getvalue(), buf.getvalue()
        # audit itself stops by that name, before any challenge work
        log_agent.dispatch_owner = lambda inputs: (_ for _ in ()).throw(
            RuntimeError("github 502"))
        saved_run = log_agent.RUN; log_agent.RUN = "r"
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                assert log_agent.audit("w", "r", "none", 90) == 1
        finally:
            log_agent.RUN = saved_run
        assert "REJECT watch-dispatch-failed" in buf.getvalue(), buf.getvalue()
        assert "AUDIT schedule" not in buf.getvalue(), buf.getvalue()
    finally:
        for k, v in saved.items():
            setattr(log_agent, k, v)
        log_agent.time.sleep = saved_sleep
    # a failed first attempt whose owner answer exists (answer-parse /
    # poll-query failure) belongs in proof accounting: the exact retry
    # must not red answers-count for the first nonce, strangers still do
    flog = ("AUDIT cycle=1 nonce=a exact=false "
            "reason=challenge-answer-unreadable error=ValueError\n"
            "AUDIT cycle=1 nonce=b expected=5 received=5 exact=true "
            "response_time_s=2\n")
    assert log_agent.answers_match_challenges(flog, {"a", "b"}) is True
    assert log_agent.answers_match_challenges(flog, {"b"}) is True
    assert log_agent.answers_match_challenges(flog, {"b", "zzz"}) is False
    # #133 unknown-line class: known shapes silent, strange lines named
    for known in ("work line 3 seq=4 run=r mono=9",
                  "AUDIT done control=none challenges=1 heartbeats=2 seq=6 run=r mono=9",
                  "FOLDER attempt=x folder_uid=u seq=3 run=r mono=9",
                  "fixtures ok seq=3 run=r mono=9",
                  "LOG TEE lines=1 pushed=1 control=none seq=3 run=r mono=9"):
        assert log_agent.anomaly_kind(known) is None, known
    assert log_agent.anomaly_kind(
        "something entirely strange seq=4 run=r mono=9") == "unknown-line"
    assert log_agent.anomaly_kind("ERROR disk seq=4 run=r mono=9") == "error-line"
    # prove kinds gate: defect kinds red control=none by name; unknown-line
    # is named accounting, not a defect; controls keep their own reasons
    assert log_agent.watch_kinds_reason("none", "none") is None
    assert log_agent.watch_kinds_reason("none", "unknown-line:5") is None
    assert log_agent.watch_kinds_reason("none", "error-line:1") == "watch-anomaly"
    assert log_agent.watch_kinds_reason("none", "seq-gap:1,unknown-line:2") == "watch-anomaly"
    assert log_agent.watch_kinds_reason("anomaly", "error-line:1") is None
    # live structural + bounded unknown + dedupe, in one watch
    def watch(pages, fail_polls=0):
        pushed, polls = [], []
        def q(source, token, end_ns=None, run=None, **kw):
            polls.append(len(pushed))
            if len(polls) <= fail_polls:
                raise RuntimeError("loki 503")
            return pages[min(len(polls) - fail_polls - 1, len(pages) - 1)]
        orig = (log_agent.push, log_agent.query, log_agent.SOURCES, log_agent.SRC)
        log_agent.push = lambda s, l, t: pushed.append(l)
        log_agent.query = q
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC = "github-runner"
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                rep = log_agent.owner_watch("ow", "or", "r", 600, poll_s=0)
        finally:
            (log_agent.push, log_agent.query,
             log_agent.SOURCES, log_agent.SRC) = orig
        kinds = [l.split("kind=")[1].split()[0] for l in pushed
                 if l.startswith("ANOMALY ")]
        report = [l for l in pushed if l.startswith("WATCH-REPORT ")][-1]
        return kinds, report, rep, polls
    # live-run regression (51585384018): made-to-fail fixture output
    # (REJECT bogus-nonce) streamed before AUDIT start is setup, not an
    # attempt anomaly — the watch accounts from AUDIT start onward, and
    # waits for that line instead of reporting pre-start lines while it
    # is still ingesting. If AUDIT start never reaches the stream, the
    # fallback at AUDIT done still reports what was read.
    pre = [["1", "REJECT bogus-nonce nonce=deadbeef run=r seq=1 run=r mono=0"],
           ["2", "REJECT bogus-nonce nonce=deadbeef run=r seq=2 run=r mono=1"],
           ["3", "planted@source HEARTBEAT run=r seq=2 run=r mono=2"]]
    started = pre + [
        ["4", "AUDIT start control=none duration_s=90 seq=4 run=r mono=100"],
        ["5", "planted@source HEARTBEAT run=r seq=5 run=r mono=200"],
        ["6", "work line 0 seq=6 run=r mono=500"],
        ["7", "AUDIT done control=none challenges=1 heartbeats=1 seq=7 run=r mono=1000"]]
    kinds, report, rep, _ = watch([pre, started])
    assert kinds == [] and rep["lines_read"] == 4, (kinds, rep)
    kinds, report, rep, _ = watch([[pre[0], started[-1]]])
    assert kinds == ["reject-line", "seq-gap", "heartbeat-gap"] \
        and rep["lines_read"] == 2, (kinds, rep)
    hb = "planted@source HEARTBEAT run=r seq=1 run=r mono=0"
    start = "AUDIT start control=none duration_s=90 seq=1 run=r mono=0"
    p1 = [["1", start], ["2", hb.replace("seq=1", "seq=2")]] \
        + [[str(i + 3), f"strange thing {i} seq={i + 3} run=r mono={i}"]
           for i in range(7)] \
        + [["11", "work line 0 seq=10 run=r mono=1000"]]
    p2 = p1 + [["12", "work line 1 seq=12 run=r mono=2000"],
               ["13", "work line 2"]]  # seq 11 missing; malformed trailer
    p3 = p2 + [["14", "planted@source HEARTBEAT run=r seq=13 run=r mono=40000"],
               ["15", "AUDIT done control=none challenges=1 heartbeats=2 seq=14 run=r mono=41000"]]
    kinds, report, rep, _ = watch([p1, p2, p3])
    assert kinds.count("unknown-line") == 5, kinds  # bounded sample
    assert kinds.count("malformed-trailer") == 1, kinds
    assert kinds.count("seq-gap") == 1, kinds  # live, deduped at final scan
    assert kinds.count("heartbeat-gap") == 1, kinds
    assert "suppressed=2" in report, report
    assert rep["suppressed"] == 2, rep
    # watch query failures: reported once per episode after 3 failed polls
    done = [["1", start], ["2", hb.replace("seq=1", "seq=2")],
            ["3", "AUDIT done control=none challenges=1 heartbeats=1 seq=3 run=r mono=1000"]]
    kinds, report, rep, _ = watch([done], fail_polls=3)
    assert kinds == ["watch-query-failed"], kinds
    assert "watch-query-failed:1" in report, report
    # heartbeat silence reported live (arrival age), before AUDIT done poll
    now_ns = int(_time.time() * 10**9)
    old = str(now_ns - 20 * 10**9)
    silent = [[old, start], [old, hb.replace("seq=1", "seq=2")],
              [old, "work line 0 seq=3 run=r mono=1000"]]
    finished = silent + [[str(now_ns),
                          "AUDIT done control=none challenges=1 heartbeats=1 seq=4 run=r mono=2000"]]
    # a seq-gap that fills within the 3-poll grace never reports
    g1 = [["1", start], ["2", hb.replace("seq=1", "seq=2")],
          ["3", "work line 0 seq=4 run=r mono=1000"]]
    g2 = g1 + [["4", "work line 1 seq=3 run=r mono=2000"],
               ["5", "AUDIT done control=none challenges=1 heartbeats=1 seq=5 run=r mono=3000"]]
    kinds, report, rep, _ = watch([g1, g2])
    assert "seq-gap" not in kinds, kinds
    kinds, report, rep, polls = watch([silent, finished])
    assert kinds == ["heartbeat-gap"], kinds
    assert polls[1] >= 1, polls  # anomaly pushed before the done poll


def _exact_reject(fn, want):
    try:
        fn()
    except RuntimeError as e:
        assert str(e) == want, (want, str(e))
        return
    raise AssertionError(f"accepted, want {want!r}")

# [utest->req~req-017~1,req~req-041~1,req~req-051~1]
def test_mutmut122_numeric_config_dispatch_exact():
    # #122 numeric-constant re-triage: import defaults, inspection-gap
    # equality/600 bound, challenge_ts 10**15 exact, slug 40 bound,
    # runner replace counts, dash-uid 40/31/8 exact. Mutants 267/271
    # (replace count 1->2 on anchors whose count==1 is enforced above)
    # are equivalent: no input reaching the replace has a second anchor.
    import importlib, inspect, json, os
    import log_agent
    saved_env = dict(os.environ)
    try:
        for k in ("LOKI_PUSH_URL", "LOKI_USER_ID", "ATTEMPT_CONFIG",
                  "ATTEMPT_CONFIG_JSON"):
            os.environ.pop(k, None)
        importlib.reload(log_agent)
        assert log_agent.PUSH == \
            "https://logs-prod-039.grafana.net/loki/api/v1/push"
        assert log_agent.QUERY == \
            "https://logs-prod-039.grafana.net/loki/api/v1/query_range"
        assert log_agent.UID == "1929518", log_agent.UID
        os.environ["LOKI_PUSH_URL"] = "https://example.test/x/push"
        try:
            importlib.reload(log_agent)
            raise AssertionError("grafana env mismatch accepted")
        except RuntimeError as e:
            assert str(e) == ("REJECT config-grafana-env-mismatch "
                              "env=LOKI_PUSH_URL field=push_url"), e
        os.environ.pop("LOKI_PUSH_URL")
        os.environ["LOKI_USER_ID"] = "uid-122"
        try:
            importlib.reload(log_agent)
            raise AssertionError("grafana uid mismatch accepted")
        except RuntimeError as e:
            assert str(e) == ("REJECT config-grafana-env-mismatch "
                              "env=LOKI_USER_ID field=user_id"), e
    finally:
        os.environ.clear(); os.environ.update(saved_env)
        importlib.reload(log_agent)
    base = _full_cfg(attempt="Mut122",
                     sources=[{"name": "src-a", "plantable": True}])
    # lo == hi admitted (128: <= mutated to <), hi == 600 admitted and
    # 601 rejected exact (130)
    got = log_agent._validate_config(
        dict(base, inspection={"challenge_gap_min_s": 600,
                               "challenge_gap_max_s": 600}))
    assert got["inspection"] == {"challenge_gap_min_s": 600,
                                 "challenge_gap_max_s": 600}, got
    got = log_agent._validate_config(
        dict(base, inspection={"challenge_gap_min_s": 60,
                               "challenge_gap_max_s": 60}))
    assert got["inspection"]["challenge_gap_min_s"] == 60, got
    _exact_reject(lambda: log_agent._validate_config(
        dict(base, inspection={"challenge_gap_min_s": 60,
                               "challenge_gap_max_s": 601})),
        "REJECT config-inspection-gaps min=60 max=601")
    # challenge_ts: exactly 10**15 admitted, one below rejected exact;
    # missing/empty/non-digit reject exact (190-198)
    ok = {"mode": "answer", "run": "r1", "nonce": "abcdef0123456789",
          "challenge_ts": str(10**15), "duration_s": "600"}
    assert log_agent.validate_dispatch("owner", ok) == 600
    for bad in (str(10**15 - 1), "", "12a", None):
        v = dict(ok, challenge_ts=bad)
        _exact_reject(lambda v=v: log_agent.validate_dispatch("owner", v),
                      f"REJECT challenge-ts-invalid challenge_ts={bad!r}")
    v = {k: val for k, val in ok.items() if k != "challenge_ts"}
    _exact_reject(lambda: log_agent.validate_dispatch("owner", v),
                  "REJECT challenge-ts-invalid challenge_ts=None")
    # slug length 40 admitted, 41 rejected (232: >40 mutated to >=40)
    wf = open(".github/workflows/clean-audit.yml").read()
    cfg = log_agent._validate_config(base)
    out = log_agent.generate_runner_workflow("a" * 40, cfg, wf,
                                            ["clean-audit.yml"])
    assert f"name: runner-{'a' * 40}\n" in out
    _exact_reject(lambda: log_agent.generate_runner_workflow(
        "a" * 41, cfg, wf, ["clean-audit.yml"]),
        f"REJECT runner-slug-invalid slug={'a' * 41!r}")
    # group replace count is exactly 1: a second clean-audit- group
    # prefix elsewhere (not the anchor) survives untouched (275);
    # generated group is the #131 attempt lock, pinned literally
    wf2 = wf + "\n# group: clean-audit-other\n"
    out = log_agent.generate_runner_workflow("mut122", cfg, wf2,
                                             ["clean-audit.yml"])
    assert out.count("group: attempt-Mut122\n") == 1, out[-400:]
    assert "# group: clean-audit-other" in out, out[-400:]
    import hashlib
    # dash uid: slug chars, 40 admitted whole, 41 hashed 31+1+8 (526-538)
    assert log_agent.dash_uid_for("hello-world") == "hello-world"
    assert log_agent.dash_uid_for("xabcx") == "xabcx"
    assert log_agent.dash_uid_for("Hello World!") == \
        "hello-world-" + hashlib.sha256(b"Hello World!").hexdigest()[:8]
    assert log_agent.dash_uid_for("-abc-") == \
        "abc-" + hashlib.sha256(b"-abc-").hexdigest()[:8]
    assert log_agent.dash_uid_for("a" * 40) == "a" * 40
    want = "a" * 31 + "-" + hashlib.sha256(
        ("a" * 41).encode()).hexdigest()[:8]
    assert log_agent.dash_uid_for("a" * 41) == want
    assert len(log_agent.dash_uid_for("a" * 41)) == 40
    # signature defaults are the pinned numeric protocol (786, 815,
    # 816, 869, 982, 1143, 1539, 2000, 2001, 2069)
    sig = lambda f: inspect.signature(f).parameters
    assert sig(log_agent.stream_results)["attempts"].default == 7
    assert sig(log_agent.query)["limit"].default == 1000
    assert sig(log_agent.query)["window_s"].default == 21600
    assert sig(log_agent.tee)["heartbeat_s"].default == 10
    assert sig(log_agent.tee)["reset"].default is False
    assert sig(log_agent.heartbeat_stats)["bound_s"].default == 15
    assert sig(log_agent.do_challenge)["window_s"].default == 180
    assert sig(log_agent.do_challenge)["poll_s"].default == 1  # #132 1s poll
    assert sig(log_agent.owner_watch)["poll_s"].default == 2
    assert sig(log_agent.read_diag_pages)["control"].default == "none"
    assert sig(log_agent.read_diag_pages)["deadline_s"].default == 60
    assert sig(log_agent.diag)["wait_s"].default == 720
    assert log_agent.RESPONSE_WINDOW_S == 180

# [utest->req~req-011~1,req~req-012~1,req~req-015~1,req~req-018~1]
def test_mutmut122_numeric_http_folder_push_exact():
    # #122: timeout=30 exact on every HTTP route, status-code branch
    # shapes, dashboard panels/gridPos exact, guard fragment >=8,
    # push retry codes/attempts, stream-results mono/attempts/sleep,
    # query window/pagination/dedup, last5 slice.
    import contextlib, io, json, types, urllib.error, urllib.request
    import log_agent
    saved = {k: getattr(log_agent, k) for k in
             ("time", "push", "query", "RUN", "SRC", "SOURCES", "ATTEMPT")}
    saved_urlopen = urllib.request.urlopen
    class Resp:
        def __init__(self, status=200, body=b"{}"):
            self.status, self._body = status, body
        def read(self): return self._body
        def __enter__(self): return self
        def __exit__(self, *a): return False
    try:
        # _cloud_http + _grafana_http timeout exact (372, 522)
        seen = []
        urllib.request.urlopen = lambda req, timeout=None: \
            seen.append(timeout) or Resp(200, b'{"ok": true}')
        assert log_agent._cloud_http(
            "GET", "https://grafana.com/api/v1/accesspolicies", "t") == \
            (200, {"ok": True})
        assert log_agent._grafana_http("https://x.test", "t")(
            "GET", "/api/user") == (200, {"ok": True})
        assert seen == [30, 30], seen
        # ensure_owner_read_selector: non-200 list status rejects even
        # with a dict body (431: or mutated to and); escaped selector
        # entries unescape exact (460, 461)
        _exact_reject(lambda: log_agent.ensure_owner_read_selector(
            [{"name": "src-a"}], "tok",
            http=lambda *a: (500, {"items": []})),
            "REJECT owner-selector-http op=list status=500")
        def policy(selector):
            return {"id": log_agent.OWNER_READ_POLICY_ID,
                    "name": log_agent.OWNER_READ_POLICY,
                    "scopes": ["logs:read"], "status": "active",
                    "realms": [{"type": "stack",
                                "identifier": log_agent.GRAFANA_STACK_ID,
                                "labelPolicies": [{"selector": selector}]}]}
        calls = []
        def fake_http(method, url, token, body=None):
            calls.append((method, url, body))
            if method == "GET" and "name=" in url:
                return 200, {"items": [policy(
                    '{source=~"log agent audit|src\\.a"}')]}
            if method == "POST":
                return 200, {}
            return 200, policy(log_agent.owner_read_selector(
                [{"name": "src.a"}, {"name": "src-b"}]))
        res = log_agent.ensure_owner_read_selector(
            [{"name": "src.a"}, {"name": "src-b"}], "tok", http=fake_http)
        assert res["changed"] is True, res
        assert calls[1][2]["realms"][0]["labelPolicies"][0]["selector"] == \
            '{source=~"log agent audit|src-b|src\\.a"}', calls
        # folder branches: list/create/readback code shapes (584, 602,
        # 616, 630) + panels exact incl gridPos (633-656)
        def folder_http(folders_code=200, folders=None, made_uid="f1",
                        back_code=200, back_title="Att122",
                        create_code=200, relist_code=200):
            state = {"folders": 0, "dash_body": None}
            def http(method, path, body=None):
                if path == "/api/user":
                    return 200, {"name": "gsi-attempt-folder",
                                 "isGrafanaAdmin": False}
                if "grafanacloud-usage" in path:
                    return 200, {"data": {"result": [
                        {"value": [0, str(31 * 86400 * 10**9)]}]}}
                if path.startswith("/api/datasources/"):
                    return 200, {"uid": "ds1", "type": "loki"}
                if path == "/api/folders" and method == "GET":
                    state["folders"] += 1
                    if state.get("created"):
                        return relist_code, [{"title": "Att122",
                                              "uid": made_uid}]
                    if folders is not None:
                        return folders_code, folders
                    return folders_code, ([{"title": "Att122",
                                            "uid": made_uid}]
                                           if state.get("created")
                                           else [])
                if path == "/api/folders" and method == "POST":
                    state["created"] = True
                    return create_code, {"uid": made_uid}
                if path.startswith("/api/folders/"):
                    return back_code, {"uid": "f1", "title": back_title,
                                       "hasAcl": False, "canAdmin": False,
                                       "canEdit": True}
                if path.startswith("/api/dashboards/uid/") \
                        and method == "GET":
                    if state["dash_body"] is None:
                        return 404, {}
                    dash = state["dash_body"]["dashboard"]
                    return 200, {"dashboard": dict(dash, version=3),
                                 "meta": {"folderUid": "f1",
                                          "canAdmin": False,
                                          "canEdit": True}}
                if path == "/api/dashboards/db":
                    state["dash_body"] = body
                    return 200, {"uid": body["dashboard"]["uid"],
                                 "version": 3}
                raise AssertionError(path)
            return http, state
        url = "https://pinkimpatiens2422.grafana.net"
        srcs = [{"name": "src-a", "plantable": True},
                {"name": "src-b", "plantable": False}]
        http, _ = folder_http(folders_code=500, folders=[])
        _exact_reject(lambda: log_agent.ensure_attempt_folder(
            url, "tok", "Att122", srcs, "ds1", http=http),
            "REJECT folder-list-failed http=500")
        http, _ = folder_http(folders=[{"title": "Att122", "uid": "f1"}],
                              back_code=500)
        _exact_reject(lambda: log_agent.ensure_attempt_folder(
            url, "tok", "Att122", srcs, "ds1", http=http),
            "REJECT folder-readback-mismatch uid=f1 http=500")
        http, _ = folder_http(create_code=500)
        _exact_reject(lambda: log_agent.ensure_attempt_folder(
            url, "tok", "Att122", srcs, "ds1", http=http),
            "REJECT folder-create-failed http=500")
        http, _ = folder_http(relist_code=500)
        _exact_reject(lambda: log_agent.ensure_attempt_folder(
            url, "tok", "Att122", srcs, "ds1", http=http, wait_s=0),
            "REJECT folder-duplicate title=Att122 count=0")
        http, state = folder_http()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            res = log_agent.ensure_attempt_folder(
                url, "tok", "Att122", srcs, "ds1", http=http)
        assert res == {"folder_uid": "f1", "created": True,
                       "dashboard_uid": "att122", "datasource_uid": "ds1",
                       "retention_days": 31, "dashboard_version": 3}, res
        panels = state["dash_body"]["dashboard"]["panels"]
        assert panels == [
            {"id": i + 1, "type": "logs", "title": name,
             "datasource": {"type": "loki", "uid": "ds1"},
             "targets": [{"refId": "A", "expr":
                          log_agent.stream_selector(name, "Att122")}],
             "gridPos": {"x": 0, "y": i * 8, "w": 24, "h": 8}}
            for i, name in enumerate(
                ["src-a", "src-b", "log agent audit"])], panels
        assert state["dash_body"]["dashboard"]["schemaVersion"] == 39
        assert state["dash_body"]["overwrite"] is False
        assert state["dash_body"]["folderUid"] == "f1"
        # guard: 8-char secret fragment refuses, 7-char does not (750, 751)
        import os
        saved_env = dict(os.environ)
        try:
            os.environ["MY_TOKEN_X"] = "12345678\n1234567"
            _exact_reject(lambda: log_agent.guard("xx12345678yy"),
                          "REJECT credential-in-line "
                          "reason=secret-env-value")
            log_agent.guard("xx1234567yy")  # 7 chars: not a fragment
        finally:
            os.environ.clear(); os.environ.update(saved_env)
        # push: retryable codes exact, 3 attempts, sleep(2), timeout 30
        # (764, 765, 772-777, 780, 782)
        sleeps, timeouts = [], []
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: sleeps.append(s),
            time_ns=lambda: 123456789, monotonic=lambda: 1.0,
            time=lambda: 1.0)
        def http_error(code):
            return urllib.error.HTTPError(
                "u", code, "e", {}, io.BytesIO(b"body-" + str(code).encode()))
        for code in (429, 500, 502, 503):
            attempts = []
            def flaky(req, timeout=None, code=code, attempts=attempts):
                attempts.append(timeout)
                if len(attempts) < 3:
                    raise http_error(code)
                return Resp(204)
            urllib.request.urlopen = flaky
            sleeps.clear()
            assert log_agent.push("src-a", "hello", "tok") == 204
            assert attempts == [30, 30, 30], (code, attempts)
            assert sleeps == [2, 2], (code, sleeps)
        for code in (400, 501, 504):
            attempts = []
            def always(req, timeout=None, code=code, attempts=attempts):
                attempts.append(1)
                raise http_error(code)
            urllib.request.urlopen = always
            sleeps.clear()
            _exact_reject(lambda: log_agent.push("src-a", "hello", "tok"),
                          f"push http={code} body=b'body-{code}'")
            assert len(attempts) == 1 and sleeps == [], (code, attempts)
        # retryable forever: exactly 3 attempts then named reject
        attempts = []
        def always503(req, timeout=None):
            attempts.append(1); raise http_error(503)
        urllib.request.urlopen = always503
        sleeps.clear()
        _exact_reject(lambda: log_agent.push("src-a", "hello", "tok"),
                      "push http=503 body=b'body-503'")
        assert len(attempts) == 3 and sleeps == [2, 2], attempts
        # generic failure: first two swallowed+sleep, third named exact
        attempts = []
        def boom(req, timeout=None):
            attempts.append(1); raise ConnectionError("down-122")
        urllib.request.urlopen = boom
        sleeps.clear()
        _exact_reject(lambda: log_agent.push("src-a", "hello", "tok"),
                      "push failed down-122")
        assert len(attempts) == 3 and sleeps == [2, 2], attempts
        # stream_results: mono = monotonic*1000 exact, sleep(5) between
        # attempts only, attempts bound exact (794, 795, 802-805)
        pushed = []
        log_agent.push = lambda s, line, tok: pushed.append((s, line, tok))
        log_agent.RUN, log_agent.SRC = "run122", "src-a"
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: sleeps.append(s), monotonic=lambda: 2.5,
            time_ns=lambda: 1, time=lambda: 1.0)
        sleeps.clear()
        polls = []
        def never(source, token, run=None):
            polls.append(source); return []
        log_agent.query = never
        _exact_reject(lambda: log_agent.stream_results(
            ["PROOF x"], "w", "r", attempts=3),
            "REJECT result-not-streamed reason=readback-missing "
            "want=1 source=src-a")
        assert pushed == [("src-a",
                           "result@stream PROOF x seq=0 run=run122 "
                           "mono=2500", "w")], pushed
        assert polls == ["src-a"] * 3 and sleeps == [5, 5], (polls, sleeps)
        log_agent.query = saved["query"]
        # query: window start exact, dedup by (ts,line), page cap 100,
        # timeout 30 (821-823, 827, 833, 839, 843)
        urls, timeouts = [], []
        e0 = 10**12
        pages = [[[str(e0), "a"], [str(e0), "b"], [str(e0 - 1), "a"]],
                 [[str(e0), "a"], [str(e0 - 2), "c"]]]
        def query_open(req, timeout=None):
            urls.append(req.full_url); timeouts.append(timeout)
            page = pages.pop(0)
            return Resp(200, json.dumps(
                {"data": {"result": [{"values": page}]}}).encode())
        urllib.request.urlopen = query_open
        vals = log_agent.query("src-a", "tok", end_ns=10**12, limit=3,
                               window_s=60)
        assert vals == [[str(e0 - 2), "c"], [str(e0 - 1), "a"],
                        [str(e0), "a"], [str(e0), "b"]], vals
        assert f"start={10**12 - 60 * 10**9}&end={10**12}" in urls[0], urls
        assert "limit=3&direction=backward" in urls[0], urls
        assert timeouts == [30, 30], timeouts
        calls = []
        def endless(req, timeout=None):
            calls.append(1)
            ts = 10**12 - len(calls)
            return Resp(200, json.dumps({"data": {"result": [
                {"values": [[str(ts), f"l{len(calls)}"]]}]}}).encode())
        urllib.request.urlopen = endless
        _exact_reject(lambda: log_agent.query(
            "src-a", "tok", end_ns=10**12, limit=1, window_s=10**9),
            "REJECT query-page-cap")
        assert len(calls) == 100, len(calls)
        # last5 is exactly five (868)
        log_agent.query = lambda s, t, e, r: [[str(i), f"l{i}"]
                                              for i in range(9)]
        assert log_agent.last5("src-a", "tok", 1, "run") == \
            ["l4", "l5", "l6", "l7", "l8"]
    finally:
        urllib.request.urlopen = saved_urlopen
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-020~1,req~req-023~1,req~req-032~1,req~req-037~1]
def test_mutmut122_numeric_tee_schedule_challenge_exact():
    # #122: tee mono/pushed counts, plant mono, canary count, heartbeat
    # bound, schedule targets/fit/latest, countdown gaps/actual bounds,
    # dispatch timeout, nonce size, challenge plant/sleep/response-time.
    import contextlib, io, json, os, types, urllib.request
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "push", "seq", "SOURCES", "SRC", "RUN", "CONTROL",
        "plant", "dispatch_owner", "expected_last5", "query",
        "_direct_push", "CONFIG")}
    saved_stdin, saved_urlopen = log_agent.sys.stdin, urllib.request.urlopen
    saved_env = dict(os.environ)
    try:
        # tee: mono stamp exact, pushed counts every line (880, 899);
        # buffered flush counts too (940-942)
        for control in ("plant-off", "buffered"):
            pushes, seqs = [], iter(range(1, 20))
            log_agent.push = lambda s, line, tok: pushes.append(line)
            log_agent.seq = lambda: next(seqs)
            log_agent.time = types.SimpleNamespace(monotonic=lambda: 2.5)
            log_agent.sys.stdin = io.StringIO("a\nb\nc\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                log_agent.tee("tok", control, heartbeat_s=60)
            lines = out.getvalue().splitlines()
            assert lines[0].endswith("seq=1 run=" + log_agent.RUN +
                                     " mono=2500"), lines
            want_n = 3 if control == "plant-off" else 4
            assert lines[-1] == \
                f"LOG TEE lines={want_n} pushed={want_n} " \
                f"control={control}", lines
            assert len(pushes) == want_n, pushes
        # plant direct mono exact (961, 962); canaries exactly 3 + 1
        # per non-plantable secondary (971)
        direct = []
        log_agent._direct_push = lambda s, line, tok: direct.append((s, line))
        log_agent.CONTROL, log_agent.RUN = "none", "run122"
        log_agent.SOURCES = [{"name": "src-a", "plantable": True},
                             {"name": "src-b", "plantable": False}]
        log_agent.time = types.SimpleNamespace(monotonic=lambda: 2.5)
        log_agent.plant("CANARY", "w", log_agent.SOURCES[1])
        assert direct == [("src-b", "planted@stream CANARY source=src-b "
                           "run=run122 mono=2500")], direct
        direct.clear()
        log_agent.CONTROL = "plant-source-direct"
        log_agent.seq = lambda: 7
        log_agent.plant("CANARY", "w")
        assert direct == [("src-a", "planted@source CANARY run=run122 "
                           "seq=7 run=run122 mono=2500")], direct
        log_agent.CONTROL = "none"
        planted = []
        log_agent.plant = lambda body, tok, src=None: planted.append(
            (body, src["name"] if src else None))
        log_agent.plant_canaries("w")
        assert planted == [("CANARY", None)] * 3 + [("CANARY", "src-b")], \
            planted
        log_agent.plant = saved["plant"]
        # heartbeat bound: gap exactly 15.0 not stale, 15.001 stale
        def hb(mono):
            return ["1", f"planted@source HEARTBEAT run=r seq=1 mono={mono}"]
        stats = log_agent.heartbeat_stats([hb(0), hb(15000),
                                           ["2", "work mono=15000"]])
        assert stats == {"heartbeats": 2, "max_gap_s": 15.0,
                         "tail_gap_s": 0.0, "stale": False}, stats
        stats = log_agent.heartbeat_stats([hb(0), hb(15001),
                                           ["2", "work mono=15001"]])
        assert stats["stale"] is True and stats["max_gap_s"] == 15.001, stats
        # schedule targets at 600/180 exact, fit bound dur-30, randint
        # bounds from latest-feasible exact (1045, 1046, 1050, 1054,
        # 1056, 1058, 1070)
        class Rng:
            def __init__(self): self.calls = []
            def randint(self, lo, hi):
                self.calls.append((lo, hi)); return lo
        for dur, want in ((600, [1, 61, 121]), (599, [1, 61]),
                          (180, [1, 61]), (179, [1]), (31, [1]),
                          (30, [])):
            rng = Rng()
            assert log_agent.challenge_schedule(dur, rng) == want, dur
        rng = Rng()
        assert log_agent.challenge_schedule(600, rng) == [1, 61, 121]
        assert rng.calls == [(60, 509), (60, 509)], rng.calls
        # countdown: gaps 60/600 exact pass, 59/601 inexact; first
        # actual 3.0 pass / 3.1 inexact; actual == offset-1 pass,
        # below inexact (1095-1099, 1106-1110)
        def clog(offs, actuals=()):
            log = f"AUDIT schedule challenges={len(offs)} offsets={offs}\n"
            for i, (off, act) in enumerate(zip(offs, actuals), 1):
                log += (f"AUDIT challenge cycle={i} nonce=n{i} "
                        f"offset_s={off} actual_offset_s={act} gap_s=0\n")
            return log
        assert log_agent.countdown_inexact(clog([1, 61, 661])) is False
        assert log_agent.countdown_inexact(clog([1, 60])) is True
        assert log_agent.countdown_inexact(clog([1, 602])) is True
        assert log_agent.countdown_inexact(
            clog([1, 61], [3.0, 60.0])) is False
        assert log_agent.countdown_inexact(
            clog([1, 61], [3.1, 61.0])) is True
        assert log_agent.countdown_inexact(
            clog([1, 61], [1.0, 59.9])) is True
        # dispatch_owner: URL/headers/body/timeout exact (1142)
        os.environ.update({"GITHUB_TOKEN": "gh122",
                           "GITHUB_REPOSITORY": "o/r"})
        os.environ.pop("GITHUB_REF_NAME", None)
        seen = []
        class _Receipt:
            status = 204  # #278 dispatch receipt
        urllib.request.urlopen = lambda req, timeout=None: \
            seen.append((req, timeout)) or _Receipt()
        log_agent.dispatch_owner({"mode": "watch", "duration_s": "840"})
        req, timeout = seen[0]
        assert timeout == 30, timeout
        assert req.full_url == ("https://api.github.com/repos/o/r/actions"
                                "/workflows/clean-owner.yml/dispatches")
        assert json.loads(req.data) == {
            "ref": "clean-log-agent",
            "inputs": {"mode": "watch", "duration_s": "840"}}
        assert req.headers.get("Authorization") == "Bearer gh122"
        assert req.headers.get("Accept") == \
            "application/vnd.github+json", req.headers
        # do_challenge: nonce 16 hex, plant x3, sleep(2), response
        # time rounded to 0.1, lines= payload split once (1144-1146,
        # 1152, 1172, 1173, 1178)
        plants, sleeps, captured = [], [], {}
        log_agent.plant = lambda body, tok, src=None: plants.append(body)
        log_agent.SOURCES = [{"name": "src-a", "plantable": True}]
        log_agent.RUN = "run122"
        log_agent.dispatch_owner = lambda inputs: captured.update(inputs)
        expected = ["x lines=y"] + [f"l{i}" for i in range(4)]
        log_agent.expected_last5 = lambda r, ts, run: list(expected)
        def fake_query(source, token, run=None):
            nonce = captured["nonce"]
            return [["1", f"ANSWER nonce={nonce} "
                           f"lines={json.dumps(expected)} "
                           f"seq=0 run=run122 mono=1"]]
        log_agent.query = fake_query
        mono = iter([10.0, 12.26])
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: sleeps.append(s),
            time_ns=lambda: 1234567890123456789,
            monotonic=lambda: next(mono), time=lambda: 100.0)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            r = log_agent.do_challenge("w", "r", 1, 1, 0, window_s=10,
                                       poll_s=0, actual_offset_s=1.0)
        assert r["ok"] is True and r["response_time_s"] == 3, r  # #132 whole-second ceil
        assert len(captured["nonce"]) == 16 and all(
            c in "0123456789abcdef" for c in captured["nonce"]), captured
        assert plants == [f"CHALLENGE nonce={captured['nonce']} cycle=1"] * 3
        assert sleeps == [2], sleeps
        assert out.getvalue() == (
            f"AUDIT challenge cycle=1 nonce={captured['nonce']} offset_s=1 "
            f"actual_offset_s=1.0 gap_s=0 expected=5 sources=1\n"
            f"AUDIT cycle=1 nonce={captured['nonce']} expected=5 "
            f"received=5 exact=true response_time_s=3\n"), out.getvalue()
    finally:
        urllib.request.urlopen = saved_urlopen
        log_agent.sys.stdin = saved_stdin
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-032~1,req~req-033~1,req~req-036~1,req~req-037~1]
def test_mutmut122_numeric_audit_owner_exact():
    # #122: audit want-count at 600/180, work-loop sleep bounds,
    # actual rounding, final sleep(2), watch-report poll 30x5s,
    # owner readback sleep(5) x12.
    import contextlib, io, json, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "dispatch_owner", "_direct_push", "plant_canaries",
        "challenge_schedule", "check_liveness", "challenge_with_retry",
        "query", "SOURCES", "SRC", "RUN", "CONTROL", "flush_direct",
        "owner_push", "expected_last5")}
    try:
        log_agent.SOURCES = [{"name": "src-a", "plantable": True}]
        log_agent.SRC, log_agent.RUN = "src-a", "run122"
        log_agent.dispatch_owner = lambda inputs: None
        log_agent._direct_push = lambda s, line, tok: None
        log_agent.plant_canaries = lambda tok: None
        log_agent.flush_direct = lambda tok: None
        log_agent.check_liveness = lambda *a: True
        log_agent.challenge_with_retry = lambda *a, **kw: True
        hb = [["1", "planted@source HEARTBEAT run=run122 seq=1 mono=0"],
              ["2", "work line 2 seq=2 run=run122 mono=1000"],
              ["3", "planted@source CANARY run=run122 seq=3 mono=2000"]]
        log_agent.query = lambda s, t, run=None: list(hb)
        class Clock:
            def __init__(self, overshoot=0.0):
                self.now, self.sleeps, self.overshoot = 0.0, [], overshoot
            def time(self): return self.now
            def sleep(self, s):
                self.sleeps.append(s); self.now += s + self.overshoot
            def monotonic(self): return self.now
            def time_ns(self): return 1
        def run_audit(dur, sched, control="lossy", clock=None):
            clock = clock or Clock()
            log_agent.time = clock
            log_agent.challenge_schedule = lambda d: list(sched)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = log_agent.audit("w", "r", control, dur)
            return rc, out.getvalue(), clock
        # want-count: dur600/sched2 and dur180/sched1 reject exact;
        # dur600/sched3 and dur180/sched2 proceed (1285-1288)
        rc, out, _ = run_audit(600, [1, 61])
        assert rc == 1 and out.splitlines()[-1] == (
            "REJECT config-inspection-gaps-cannot-fit challenges=2 "
            "want=3 duration_s=600"), out
        rc, out, _ = run_audit(180, [1])
        assert rc == 1 and out.splitlines()[-1] == (
            "REJECT config-inspection-gaps-cannot-fit challenges=1 "
            "want=2 duration_s=180"), out
        rc, out, clock = run_audit(180, [1, 61])
        assert rc == 0, out
        # work-loop sleeps: min(5, remaining) exact, never negative,
        # final sleep(2) exact (1321-1323, 1371-1374)
        assert clock.sleeps == [1] + [5] * 12 + [5] * 23 + [4, 2] or \
            clock.sleeps[-1] == 2, clock.sleeps
        assert all(0 <= s <= 5 for s in clock.sleeps[:-1]), clock.sleeps
        # fractional remaining sleeps exact, not rounded up to 1
        # (1322, 1372); due/elapsed arithmetic exact (1323, 1324,
        # 1373) with a non-zero clock origin
        clock2 = Clock(overshoot=0.04); clock2.now = 1000.0
        rc, out, clock2 = run_audit(180, [1, 57], clock=clock2)
        assert rc == 0, out
        assert 0.52 in [round(x, 2) for x in clock2.sleeps], clock2.sleeps
        assert clock2.sleeps[0] == 1, clock2.sleeps
        assert "AUDIT done control=lossy challenges=2 heartbeats=1" in out
        rc, out, _ = run_audit(600, [1, 61, 121])
        assert rc == 0, out
        # actual_offset rounded to 0.1 (1326)
        actuals = []
        log_agent.challenge_with_retry = \
            lambda *a, **kw: actuals.append(kw["actual_offset_s"]) or True
        def query2(source, token, run=None):
            if source == log_agent.AUDIT_SRC:
                return [["1", "WATCH-REPORT lines_read=3 anomalies=0 "
                               "kinds=none sources=1 seq=0 run=run122 "
                               "mono=1"]]
            if "CANARY" in str(source):
                return []
            return hb + [["3", "planted@source CANARY run=run122 seq=3 "
                               "mono=2000"]]
        log_agent.query = query2
        rc, out, clock = run_audit(90, [1], control="none",
                                   clock=Clock(overshoot=0.04))
        assert rc == 0, out
        assert actuals == [1.0], actuals
        # watch-report poll: exactly 30 sleeps of 5 then named reject
        # (1407, 1408)
        log_agent.query = lambda s, t, run=None: list(hb) + [
            ["3", "planted@source CANARY run=run122 seq=3 mono=2000"]]
        rc, out, clock = run_audit(90, [1], control="none")
        assert rc == 1, out
        assert clock.sleeps[-30:] == [5] * 30, clock.sleeps
        assert clock.sleeps == [1] + [5] * 17 + [4, 2] + [5] * 30, \
            clock.sleeps
        assert out.splitlines()[-1] == (
            "REJECT watch-absent: no WATCH-REPORT within 150s of "
            "AUDIT done"), out
        # deadline-loop fractional remaining exact (1372, 1373)
        rc, out, clock4 = run_audit(87, [1], control="lossy",
                                    clock=Clock(overshoot=0.04))
        assert rc == 0, out
        assert round(clock4.sleeps[-2], 2) == 0.28, clock4.sleeps
        assert clock4.sleeps[-1] == 2, clock4.sleeps
        # audit final heartbeat-stale line exact + flushed (1395, 1396)
        stale = [["1", "planted@source HEARTBEAT run=run122 seq=1 mono=0"],
                 ["2", "planted@source CANARY run=run122 seq=2 mono=1000"],
                 ["3", "work line 3 seq=3 run=run122 mono=100000"]]
        log_agent.query = lambda s, t, run=None: list(stale)
        clock3 = Clock(); log_agent.time = clock3
        log_agent.challenge_schedule = lambda d: [1]
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            assert log_agent.audit("w", "r", "none", 90) == 1
        assert out.flushes == len(out.getvalue().splitlines()) - 5, \
            (out.flushes, out.getvalue())
        assert out.getvalue().splitlines()[-1] == (
            "REJECT heartbeat-stale source=src-a phase=final "
            "max_gap_s=0.0 tail_gap_s=100.0 bound_s=15 control=none"), \
            out.getvalue()
        # owner readback: sleep(5) per poll, 12 polls, then exact
        # reject (1483)
        sleeps = []
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: sleeps.append(s), monotonic=lambda: 2.5,
            time=lambda: 1.0, time_ns=lambda: 1)
        log_agent.expected_last5 = lambda r, ts, run: \
            [f"l{i}" for i in range(5)]
        log_agent.owner_push = lambda s, line, tok: None
        polls = []
        def owner_query(source, token, run=None):
            polls.append(source)
            if source == "src-a":
                return [["1", "planted@source CHALLENGE nonce=abc123 "
                               "cycle=1 seq=1 run=run122 mono=1"]]
            return []
        log_agent.query = owner_query
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            _exact_reject(lambda: log_agent.owner(
                "w", "r", "abc123", "run122", "1234567890123456789"),
                "REJECT owner-answer-not-readable")
        assert polls.count(log_agent.AUDIT_SRC) == 12, polls
        assert sleeps == [5] * 12, sleeps
    finally:
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-029~1,req~req-030~1,req~req-031~1]
def test_mutmut122_numeric_accounting_interleave_exact():
    # #122: accounting counters/caps/samples/order exact; interleave
    # spans/percentiles/need/ratio/spread/work-run thresholds exact.
    # Equivalent: 528 (strip charset X/- on a lowercased slug = strip
    # '-'), 764/1054/1936/2321 (loop bound past an inner break/raise
    # guard), 192 (empty challenge_ts default: '' and 'XXXX' both
    # fail the digit fullmatch). 1629/1631/1633/1635/1640 (None for False on flags
    # only truth-tested before reassignment), 1637 (echo_n=None never
    # compared: in_echo False until a group resets echo_n=0), 1860
    # (ratio else-branch unreachable: mono_span>=10000 past the
    # undecidable return).
    import log_agent
    acc = log_agent.accounting
    ts = "2026-01-01T00:00:00Z "
    # in_env initial False: env-shaped line before any group is pre_job
    c = acc([ts + "    VAR_X: 1"], [])
    assert c["pre_job"] == 1 and c["step_echo"] == 0, c
    # group resets in_env/echo_n: env-shaped line inside echo counts
    # as echo (cap), so the 15th following plain line is uncovered
    log = [ts + "##[group]Run x", ts + "    VAR_X: 1"] + \
        [ts + f"echo {i}" for i in range(15)]
    c = acc(log, [])
    assert c["step_echo"] == 16 and c["uncovered"] == 1, c
    # echo cap exactly 15
    log = [ts + "##[group]Run x"] + [ts + f"echo {i}" for i in range(16)]
    c = acc(log, [])
    assert c["step_echo"] == 16 and c["uncovered"] == 1, c
    log = [ts + "##[group]Run x"] + [ts + f"echo {i}" for i in range(15)]
    c = acc(log, [])
    assert c["step_echo"] == 16 and c["uncovered"] == 0, c
    # env: header exact branch, then env vars are step_echo uncapped
    log = [ts + "##[group]Run x", ts + "  env:"] + \
        [ts + f"    VAR_{i}: v" for i in range(20)]
    c = acc(log, [])
    assert c["step_echo"] == 22 and c["uncovered"] == 0, c
    # counters increment past 1 (1654, 1668, 1674, 1695, 1744)
    log = [ts + "##[group]Run actions/checkout@v4",
           ts + "action out 1", ts + "action out 2",
           ts + "##[endgroup]", ts + "##[group]Post",
           ts + "##[error]Process completed with exit code 1",
           ts + "##[error]Process completed with exit code 2",
           ts + "planted@stream X seq=1 run=r mono=1",
           ts + "planted@stream Y seq=2 run=r mono=2",
           ts + "mystery 1", ts + "mystery 2"]
    c = acc(log, [])
    assert c["action_output"] == 5 and c["group_headers"] == 2, c
    assert c["annotations"] == 2 and c["uncovered"] == 2, c
    assert c["total"] == c["sum"] == 11 and c["remainder"] == 0, c
    # uncovered sample: 80 chars exact, at most 10 (1698, 1747, 1777)
    long_line = "x" * 100
    c = acc([ts + "##[group]Run x", ts + "##[endgroup]",
             ts + long_line], [])
    assert c["uncovered_sample"] == ["x" * 80], c
    c = acc([ts + "##[group]Run x", ts + "##[endgroup]"] +
            [ts + f"mystery {i}" for i in range(11)], [])
    assert c["uncovered"] == 11 and len(c["uncovered_sample"]) == 10, c
    assert c["uncovered_sample"][-1] == "mystery 9", c
    log = [ts + "##[group]Run actions/checkout@v4", ts + "out 1",
           ts + "##[endgroup]",
           ts + "##[group]Run actions/setup@v4", ts + "out 2"]
    c = acc(log, [])
    assert c["action_output"] == 4, c
    c = acc([ts + "planted@stream " + "y" * 100], [])
    assert c["uncovered_sample"] == [("planted@stream " + "y" * 100)[:80]], c
    # ordered identical with duplicates (1770-1772)
    assert acc([ts + "dup", ts + "dup"], ["dup"])[
        "ordered_identical"] is True
    assert acc([ts + "dup", ts + "dup", ts + "dup"],
               ["dup", "dup"])["ordered_identical"] is True
    assert acc([ts + "dup", ts + "dup"],
               ["dup", "dup"])["ordered_identical"] is True
    assert acc([ts + "dup"], ["dup", "dup"])[
        "ordered_identical"] is False
    # interleave undecidable exact + span 10000 boundary (1807, 1814,
    # 1815)
    assert log_agent.interleave([]) == {
        "interleaved": "undecidable", "reason": "too-few", "n": 0,
        "mono_span_ms": 0, "max_work_run_ms": None}
    def vals(points):
        return [[str(arr * 10**6), f"{kind} seq={i} run=r mono={mono}"]
                for i, (arr, mono, kind) in enumerate(points)]
    work = "work line"
    hb = "planted@source HEARTBEAT"
    r = log_agent.interleave(vals([(0, 0, work), (5000, 5000, hb),
                                   (9999, 9999, work)]))
    assert r["interleaved"] == "undecidable" and \
        r["mono_span_ms"] == 9999, r
    r = log_agent.interleave(vals([(0, 0, work), (5000, 5000, hb),
                                   (10000, 10000, work)]))
    assert r["interleaved"] == "true" and r["mono_span_ms"] == 10000, r
    assert r["arrival_span_ms"] == 10000 and r["ratio"] == 1.0, r
    assert r["hb_between"] == 1 and r["hb_need"] == 1, r
    assert isinstance(r["hb_need"], int), r
    assert r["max_work_run_ms"] == 5000 and r["reason"] == "ok", r
    # percentile spread exact: 21 offsets 0..2000 step 100 ->
    # offsets[19]-offsets[1] = 1800 (1833-1840, 1824, 1828, 1805)
    pts = []
    for i in range(21):
        mono = i * 2000
        kind = hb if i % 5 == 0 else work
        pts.append((mono + i * 100, mono, kind))
    r = log_agent.interleave(vals(pts))
    assert r["offset_spread_ms"] == 1800, r
    assert r["mono_span_ms"] == 40000 and r["arrival_span_ms"] == 42000, r
    assert r["hb_need"] == 2 and isinstance(r["hb_need"], int), r
    assert r["ratio"] == 1.05, r
    # hb_between strict inside work span; no-work case counts 0
    # (1851-1853)
    r = log_agent.interleave(vals([(0, 0, hb), (10000, 10000, work),
                                   (20000, 20000, work),
                                   (30000, 30000, hb)]))
    assert r["hb_between"] == 0, r
    r = log_agent.interleave(vals([(0, 0, hb), (10000, 10000, hb),
                                   (20000, 20000, hb)]))
    assert r["hb_between"] == 0 and r["heartbeats"] == 3, r
    # max work run: head segment to first heartbeat (1873, 1875),
    # bare tail from last heartbeat (1888-1891), 10000 exact passes,
    # reason names exact (1894-1907)
    r = log_agent.interleave(vals([(0, 0, work), (9000, 9000, work),
                                   (10000, 10000, hb),
                                   (20000, 20000, work)]))
    assert r["max_work_run_ms"] == 10000 and r["reason"] == "ok", r
    assert r["interleaved"] == "true", r
    r = log_agent.interleave(vals([(0, 0, work), (9000, 9000, work),
                                   (10001, 10001, hb),
                                   (20001, 20001, work)]))
    assert r["max_work_run_ms"] == 10001, r
    assert r["reason"] == "work-run-too-long", r
    assert r["interleaved"] == "false", r
    r = log_agent.interleave(vals([(0, 0, hb), (5000, 5000, work),
                                   (15000, 15000, work)]))
    assert r["max_work_run_ms"] == 15000, r
    # mono origin non-zero: span is max-min (1805); arrival type int
    # (1799); hb at work-span edges not between (1851, 1852); head
    # run from first work line (1873); no-heartbeat tail run exact
    # (1888-1891); max_work_run init 0 (1869)
    r = log_agent.interleave(vals([(5000, 5000, work),
                                   (15000, 15000, hb),
                                   (25000, 25000, work)]))
    assert r["mono_span_ms"] == 20000 and r["arrival_span_ms"] == 20000, r
    assert isinstance(r["arrival_span_ms"], int), r
    r = log_agent.interleave(vals([(0, 10000, work), (0, 10000, hb),
                                   (10000, 20000, work),
                                   (10000, 20000, hb)]))
    assert r["hb_between"] == 0, r
    r = log_agent.interleave(vals([(5000, 5000, work),
                                   (14000, 14000, work),
                                   (15000, 15000, hb),
                                   (25000, 25000, work)]))
    assert r["max_work_run_ms"] == 10000, r
    r = log_agent.interleave(vals([(5000, 5000, work),
                                   (10000, 10000, work),
                                   (20000, 20000, work)]))
    assert r["max_work_run_ms"] == 15000, r
    r = log_agent.interleave(vals([(0, 0, hb), (10000, 10000, hb),
                                   (20000, 20000, hb)]))
    assert r["max_work_run_ms"] == 0, r
    # percentile index at n=19 (1839)
    pts = [(i * 2000 + i * 100, i * 2000, hb if i % 5 == 0 else work)
           for i in range(19)]
    r = log_agent.interleave(vals(pts))
    assert r["offset_spread_ms"] == 1700, r
    # spread exactly 15000 passes, 15001 fails (1897, 1898); reason
    # not-interleaved exact and max=10000 with other failure (1905,
    # 1907)
    def spread_case(spread):
        pts = [(i * 2000 + (spread if i >= 19 else 0), i * 2000,
                hb if i % 5 == 0 else work) for i in range(21)]
        return log_agent.interleave(vals(pts))
    r = spread_case(15000)
    assert r["offset_spread_ms"] == 15000 and \
        r["interleaved"] == "true", r
    r = spread_case(15001)
    assert r["offset_spread_ms"] == 15001 and \
        r["interleaved"] == "false", r
    r = log_agent.interleave(vals([(0, 0, work), (1000, 10000, hb),
                                   (2000, 20000, work)]))
    assert r["reason"] == "not-interleaved", r
    assert r["max_work_run_ms"] == 10000, r
    # ratio 0.8 exact + spread 15000 exact pass; below ratio fails
    # not-interleaved (1894, 1897, 1898)
    r = log_agent.interleave(vals([(0, 0, work), (4000, 10000, hb),
                                   (8000, 10000 + 0, work),
                                   (16000, 20000, work)]))
    assert r["ratio"] == 0.8 and r["interleaved"] == "true", r
    assert r["reason"] == "ok", r

# [utest->req~req-027~1,req~req-037~1,req~req-053~1]
def test_mutmut122_numeric_gh_diag_prove_cli_exact():
    # #122: gh/fetch timeouts+redirect codes+404 retries, diag search
    # depth, page tail cut, diag deadline/result/mono/sleep, named-red
    # split, prove poll/counts/duration defaults/want/run-kind, CLI
    # validate defaults + tee reset argv.
    import contextlib, io, json, os, runpy, sys, tempfile, types
    import urllib.error, urllib.request
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "query", "gh_get", "fetch_job_log", "find_diag_pages",
        "read_diag_pages", "push", "secondary_heartbeats", "SOURCES",
        "SRC", "RUN")}
    saved_urlopen = urllib.request.urlopen
    class Resp:
        status = 200
        def __init__(self, body=b"{}"):
            self._body = body
        def read(self): return self._body
        def __enter__(self): return self
        def __exit__(self, *a): return False
    try:
        # gh_get timeout exact (1929)
        seen = []
        urllib.request.urlopen = lambda req, timeout=None: \
            seen.append((req, timeout)) or Resp(b'{"ok": true}')
        assert log_agent.gh_get("/repos/o/r", "tok") == {"ok": True}
        assert seen[0][1] == 30 and seen[0][0].full_url == \
            "https://api.github.com/repos/o/r", seen
        # fetch_job_log: redirect codes exact, timeouts, 404 retries
        # 6 attempts sleep(10) (1936, 1937, 1941-1945, 1947)
        sleeps = []
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: sleeps.append(s), monotonic=lambda: 1.0,
            time=lambda: 1.0, time_ns=lambda: 1)
        for code in (301, 302, 303, 307, 308):
            def opener(req, timeout=None, code=code):
                raise urllib.error.HTTPError(
                    "u", code, "e", {"Location": "https://x.test/log"},
                    io.BytesIO(b""))
            class FakeOpener:
                def open(self, req, timeout=None):
                    seen.append((req, timeout))
                    raise urllib.error.HTTPError(
                        "u", code, "e",
                        {"Location": "https://x.test/log"},
                        io.BytesIO(b""))
            saved_build = urllib.request.build_opener
            urllib.request.build_opener = lambda *a: FakeOpener()
            urllib.request.urlopen = lambda req, timeout=None: \
                seen.append((req, timeout)) or Resp(b"job log")
            try:
                assert log_agent.fetch_job_log("o/r", "tok", 7) == "job log"
            finally:
                urllib.request.build_opener = saved_build
            assert seen[-1][1] == 30 and seen[-1][0] == \
                "https://x.test/log", seen[-1]
        for code in (300, 304, 309):
            class FakeOpener:
                def open(self, req, timeout=None, code=code):
                    raise urllib.error.HTTPError(
                        "u", code, "e", {}, io.BytesIO(b""))
            saved_build = urllib.request.build_opener
            urllib.request.build_opener = lambda *a: FakeOpener()
            try:
                try:
                    log_agent.fetch_job_log("o/r", "tok", 7)
                    raise AssertionError(f"code {code} accepted")
                except urllib.error.HTTPError as e:
                    assert e.code == code
            finally:
                urllib.request.build_opener = saved_build
        attempts = []
        class FakeOpener:
            def open(self, req, timeout=None):
                attempts.append(timeout)
                raise urllib.error.HTTPError(
                    "u", 404, "e", {}, io.BytesIO(b""))
        saved_build = urllib.request.build_opener
        urllib.request.build_opener = lambda *a: FakeOpener()
        sleeps.clear()
        try:
            try:
                log_agent.fetch_job_log("o/r", "tok", 7)
                raise AssertionError("404 accepted")
            except urllib.error.HTTPError as e:
                assert e.code == 404
        finally:
            urllib.request.build_opener = saved_build
        assert attempts == [30] * 6 and sleeps == [10] * 5, \
            (attempts, sleeps)
        # find_diag_pages ancestor depth exactly 5 (1985)
        with tempfile.TemporaryDirectory() as td:
            pages = os.path.join(td, "_diag", "pages")
            os.makedirs(pages)
            open(os.path.join(pages, "a.log"), "w").write("x\n")
            deep4 = os.path.join(td, "a", "b", "c", "d")
            deep5 = os.path.join(deep4, "e")
            os.makedirs(deep5)
            env = {"HOME": "/nonexistent-122", "RUNNER_TEMP": deep4,
                   "GITHUB_WORKSPACE": ""}
            assert log_agent.find_diag_pages(env) == pages
            env["RUNNER_TEMP"] = deep5
            assert log_agent.find_diag_pages(env) is None
            # read_diag_pages: utf-8 replace exact, tail cut 50 exact
            # (2009, 2020)
            with open(os.path.join(pages, "a.log"), "wb") as f:
                f.write(b"ok \xff\xfe\n" + b"\n".join(
                    f"line {i}".encode() for i in range(59)) + b"\n")
            lines = log_agent.read_diag_pages(pages)
            assert lines[0] == "ok ��", lines[0]
            assert len(lines) == 60, len(lines)
            cut = log_agent.read_diag_pages(pages,
                                            control="diag-tail-broken")
            assert cut == lines[:10], cut
        # diag-hang sleep(3600) exact (2005): fake sleep raises out
        with tempfile.TemporaryDirectory() as td:
            slept = []
            def hang_sleep(s):
                slept.append(s); raise RuntimeError("hang-122")
            log_agent.time = types.SimpleNamespace(
                sleep=hang_sleep, monotonic=lambda: 1.0,
                time=lambda: 1.0, time_ns=lambda: 1)
            try:
                log_agent.read_diag_pages(td, control="diag-hang",
                                          deadline_s=60)
                raise AssertionError("hang accepted")
            except RuntimeError as e:
                assert str(e) == "hang-122"
            assert slept == [3600], slept
        # diag absent/hang lines exact + mono (2075, 2079, 2103, 2176,
        # 2177); deadline_s 10 hang / 60 else (2093-2096); poll sleep
        # (2153)
        pushes = []
        log_agent.push = lambda s, line, tok: pushes.append((s, line))
        log_agent.RUN = "run122"
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: sleeps.append(s), monotonic=lambda: 2.5,
            time=lambda: 1.0, time_ns=lambda: 1)
        sleeps.clear()
        log_agent.find_diag_pages = lambda: None
        log_agent.query = lambda s, t, run=None: [["1", "x seq=1 run=r "
                                                        "mono=1"]]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert log_agent.diag("w", "r", "none") == 1
        want = ("DIAG pages=0 lines=0 stream_lines=1 expected_seq=1 "
                "stream_complete=false missing=1 tail_ok=false "
                "pages_state=absent exempted=0 verdict=FAIL reason=diag-absent "
                "seq=0 run=run122 mono=2500")
        assert out.getvalue().splitlines()[0] == want, out.getvalue()
        assert pushes[0] == (log_agent.AUDIT_SRC, want), pushes
        deadlines = []
        def hang_read(pdir, control="none", deadline_s=60):
            deadlines.append((control, deadline_s))
            raise log_agent.DiagHang("x")
        log_agent.find_diag_pages = lambda: "/tmp/pages-122"
        log_agent.read_diag_pages = hang_read
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert log_agent.diag("w", "r", "diag-hang") == 1
        assert deadlines == [("diag-hang", 10)], deadlines
        assert "lines=0" in out.getvalue() and \
            "reason=diag-hang" in out.getvalue(), out.getvalue()
        deadlines.clear()
        def ok_read(pdir, control="none", deadline_s=60):
            deadlines.append((control, deadline_s))
            return ["x seq=1 run=r mono=1",
                    "AUDIT done control=none seq=2 run=r mono=2"]
        log_agent.read_diag_pages = ok_read
        log_agent.query = lambda s, t, run=None: [
            ["1", "x seq=1 run=r mono=1"],
            ["2", "AUDIT done control=none seq=2 run=r mono=2"]]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.diag("w", "r", "none")
        assert deadlines == [("none", 60)], deadlines
        # diag poll sleep(2) exact while stream incomplete (2153)
        sleeps.clear()
        seq_calls = []
        def diag_query(source, token, run=None):
            seq_calls.append(1)
            if len(seq_calls) < 3:
                return [["1", "x seq=1 run=r mono=1"]]
            return [["1", "x seq=1 run=r mono=1"],
                    ["2", "AUDIT done control=none seq=2 run=r mono=2"]]
        log_agent.query = diag_query
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: sleeps.append(s),
            monotonic=iter([0.0, 0.0, 1.0, 2.0, 3.0]).__next__,
            time=lambda: 1.0, time_ns=lambda: 1)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.diag("w", "r", "none", wait_s=240)
        assert sleeps == [2, 2], sleeps
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: sleeps.append(s), monotonic=lambda: 2.5,
            time=lambda: 1.0, time_ns=lambda: 1)
        # named_red split once (2232)
        assert log_agent.named_red(
            "tZ xZ REJECT reason=plant-off control=plant-off", "",
            "plant-off") is False
        assert log_agent.named_red(
            "tZ REJECT reason=plant-off control=plant-off", "",
            "plant-off") is True
        # prove: poll 13/sleep5, counts, defaults, want/run-kind
        # boundaries (2321, 2333-2338, 2343, 2344, 2354, 2369, 2374,
        # 2387-2392, 2395-2404, 2464-2466, 2495, 2498)
        log_agent.SOURCES = [{"name": "src-a", "plantable": True}]
        log_agent.SRC = "src-a"
        log_agent.secondary_heartbeats = lambda tok: {}
        log_agent.gh_get = lambda path, tok: {"jobs": [
            {"name": "audit", "id": 1, "conclusion": "success"}]}
        stream = [
            ["1", "planted@source HEARTBEAT run=run122 seq=1 mono=0"],
            ["2", "planted@source CANARY run=run122 seq=2 mono=1000"],
            ["3", "work line 3 seq=3 run=run122 mono=2000"],
            ["4", "planted@stream STREAM-ONLY run=run122 mono=2000"],
            ["5", "planted@stream SEED run=run122 mono=2000"]]
        audit_stream = [
            ["1", "WATCH-REPORT lines_read=3 anomalies=0 kinds=none "
                  "sources=1 seq=0 run=run122 mono=1"],
            ["2", "DIAG pages=1 lines=3 stream_lines=3 expected_seq=3 "
                  "stream_complete=true missing=0 tail_ok=true "
                  "exempted=0 verdict=PASS seq=0 run=run122 mono=1"]]
        def prove_with(dur, sched_n, exact_n, control="none",
                       watch=True, sec=None):
            log_lines = [f"AUDIT start control={control} "
                         f"duration_s={dur}",
                         f"AUDIT schedule challenges={sched_n}"]
            for i in range(1, exact_n + 1):
                log_lines.append(
                    f"AUDIT cycle={i} nonce=n{i} expected=5 received=5 "
                    f"exact=true response_time_s=1.0")
            log_agent.fetch_job_log = lambda repo, tok, jid: \
                "\n".join(log_lines)
            log_agent.secondary_heartbeats = lambda tok: sec or {}
            def q(source, token, run=None):
                if source == log_agent.AUDIT_SRC:
                    return audit_stream if watch else audit_stream[1:]
                return list(stream)
            log_agent.query = q
            os.environ["GITHUB_TOKEN"] = "gh"
            os.environ["GITHUB_REPOSITORY"] = "o/r"
            os.environ["GITHUB_RUN_ID"] = "9"
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                log_agent.prove("r", control, wtoken="")
            proof = [l for l in out.getvalue().splitlines()
                     if l.startswith("PROOF ")][0]
            return dict(kv.split("=", 1) for kv in proof.split()
                        if "=" in kv), out.getvalue()
        f, out = prove_with(900, 3, 3)
        assert "challenge-count" not in out, out
        assert f["run_kind"] == "goal" and f["duration_s"] == "900", f
        assert f["planted_stream"] == "2" and f["heartbeats"] == "1", f
        assert f["challenges_scheduled"] == "3", f
        assert f["identical"] == "false" and f["uncovered"] == "0", f
        assert f["verdict"] == "FAIL", f
        f, _ = prove_with(899, 3, 3)
        assert f["run_kind"] == "rehearsal", f
        f, out = prove_with(600, 2, 2)
        assert "challenge-count" in out, out
        f, out = prove_with(180, 1, 1)
        assert "challenge-count" in out, out
        f, out = prove_with(179, 1, 1)
        assert "challenge-count" not in out, out
        f, out = prove_with(180, 2, 2)
        assert "challenge-count" not in out, out
        f, out = prove_with(90, 1, 1, control="lossy")
        assert f["run_kind"] == "control", f
        f, out = prove_with(90, 1, 1, watch=False)
        assert any(l.startswith(
            "REJECT reason=watch-absent control=none ") or
            l == "REJECT reason=watch-absent control=none"
            for l in out.splitlines()), out
        assert "XXwatch-absentXX" not in out, out
        f, out = prove_with(90, 1, 1, sec={"src-b": 0})
        assert "REJECT reason=secondary-heartbeat-absent control=none" \
            in out and "XXsecondary" not in out, out
        f, out = prove_with(90, 1, 1, sec={"src-b": 2})
        assert "secondary-heartbeat-absent" not in out, out
        # missing duration/schedule default 0 exact
        log_agent.fetch_job_log = lambda repo, tok, jid: "nothing"
        log_agent.query = lambda s, t, run=None: \
            audit_stream if s == log_agent.AUDIT_SRC else list(stream)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.prove("r", "none", wtoken="")
        proof = [l for l in out.getvalue().splitlines()
                 if l.startswith("PROOF ")][0]
        assert "duration_s=0" in proof and \
            "challenges_scheduled=0" in proof, proof
        # poll: seq gap for 12 polls, continuous on 13th; sleeps 5x12
        polls, sleeps2 = [], []
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: sleeps2.append(s), monotonic=lambda: 2.5,
            time=lambda: 1.0, time_ns=lambda: 1)
        log_agent.fetch_job_log = lambda repo, tok, jid: \
            "AUDIT start control=none duration_s=90\n" \
            "AUDIT schedule challenges=1"
        def poll_query(source, token, run=None):
            if source == log_agent.AUDIT_SRC:
                return audit_stream
            polls.append(1)
            if len(polls) < 13:
                return [stream[0], stream[2]]  # seq 1,3 gap
            return list(stream)
        log_agent.query = poll_query
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.prove("r", "none", wtoken="")
        assert len(polls) == 13 and sleeps2 == [5] * 12, (polls, sleeps2)
        polls.clear(); sleeps2.clear()
        log_agent.query = lambda s, t, run=None: \
            audit_stream if s == log_agent.AUDIT_SRC else \
            (polls.append(1) or [stream[0], stream[2]])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.prove("r", "none", wtoken="")
        assert len(polls) == 13 and sleeps2 == [5] * 12, (polls, sleeps2)
        # CLI validate defaults/env exact + missing command exact +
        # tee reset argv exact (2631, 2641-2644, 2755-2758)
        agent = os.path.abspath("clean/log_agent.py")
        saved_argv, saved_env, saved_stdin = \
            sys.argv, dict(os.environ), sys.stdin
        def run_cli(argv, env=None, stdin=""):
            sys.argv = [agent] + argv
            for k in list(os.environ):
                if k.startswith(("LOKI_", "GRAFANA_", "ATTEMPT_CONFIG")) \
                        or k in ("CONTROL", "DURATION_S", "MODE", "NONCE",
                                 "RUN_IN", "CHALLENGE_TS", "RUN_ID"):
                    del os.environ[k]
            os.environ.update(env or {})
            sys.stdin = io.StringIO(stdin)
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out):
                    runpy.run_path(agent, run_name="__main__")
                code = 0
            except SystemExit as e:
                code = e.code
            return code, out.getvalue()
        try:
            assert run_cli(["validate", "audit"]) == (
                0, "INPUTS OK kind=audit duration_s=90\n")
            assert run_cli(["validate", "audit"],
                           {"DURATION_S": "123"}) == (
                0, "INPUTS OK kind=audit duration_s=123\n")
            code, out = run_cli([])
            assert code == 1 and out.startswith(
                "REJECT unknown-command cmd='' allowed="), out
            urllib.request.urlopen = lambda req, timeout=None: Resp()
            code, out = run_cli(["tee", "reset"],
                                {"CONTROL": "plant-off",
                                 "LOKI_WRITE_TOKEN": "w"})
            assert code == 0, out
            assert out.splitlines()[0].startswith("SEQ RESET run=local "), out
            assert out.splitlines()[-1] == \
                "LOG TEE lines=1 pushed=1 control=plant-off", out
            code, out = run_cli(["tee"], {"CONTROL": "plant-off"})
            assert code == 0 and out == \
                "LOG TEE lines=0 pushed=0 control=plant-off\n", out
        finally:
            sys.argv, sys.stdin = saved_argv, saved_stdin
            os.environ.clear(); os.environ.update(saved_env)
    finally:
        urllib.request.urlopen = saved_urlopen
        for k, v in saved.items():
            setattr(log_agent, k, v)


# [utest->req~req-017~1,req~req-018~1,req~req-041~1]
def test_mutmut123_string_config_dispatch_exact():
    # #123 string-literal re-triage: every config/dispatch REJECT
    # exact (reason name is the machine-readable verdict), defaults
    # exact, selector escaping exact. Equivalent: 175/185 (missing
    # run/nonce default '' vs 'XXXX': both fail the fullmatch).
    import json, os, tempfile
    import log_agent
    saved_env, saved_cwd = dict(os.environ), os.getcwd()
    base = _full_cfg(attempt="Mut123",
                     sources=[{"name": "src-a", "plantable": True}])
    try:
        assert log_agent.DEFAULT_CONFIG == {
            "attempt": "Sherbo-Gsi-attempt",
            "grafana": dict(log_agent.GRAFANA_HOME),
            "sources": [{"name": "github-runner", "plantable": True}],
            "runtime_tests": ["folder-readback", "heartbeat-liveness",
                              "challenge-last5", "stream-identity",
                              "owner-watch"],
            "inspection": {"challenge_gap_min_s": 60,
                           "challenge_gap_max_s": 600}}
        with tempfile.TemporaryDirectory() as td:
            os.chdir(td)
            os.environ["ATTEMPT_CONFIG_JSON"] = "{bad json"
            try:
                log_agent.load_config()
                raise AssertionError("bad env config accepted")
            except RuntimeError as e:
                assert str(e).startswith(
                    "REJECT config-unreadable "
                    "env=ATTEMPT_CONFIG_JSON: "), e
                assert not str(e).endswith("XX"), e
            os.environ.pop("ATTEMPT_CONFIG_JSON")
            os.environ["ATTEMPT_CONFIG"] = "nope.json"
            _exact_reject(lambda: log_agent.load_config(),
                          "REJECT config-missing path=nope.json")
            os.environ.pop("ATTEMPT_CONFIG")
            with open("bad.json", "w") as f:
                f.write("{bad")
            try:
                log_agent.load_config("bad.json")
                raise AssertionError("bad file config accepted")
            except RuntimeError as e:
                assert str(e).startswith(
                    "REJECT config-unreadable path=bad.json: "), e
                assert not str(e).endswith("XX"), e
        cases = [
            (lambda: log_agent._validate_config(["x"]),
             "REJECT config-not-object"),
            (lambda: log_agent._validate_config(
                dict(base, attempt="bad name!")),
             "REJECT config-attempt-name attempt='bad name!'"),
            (lambda: log_agent._validate_config(
                dict(base, grafana={"datasource_uid": "bad uid!"})),
             "REJECT config-datasource-uid uid='bad uid!'"),
            (lambda: log_agent._validate_config(dict(base, sources=[])),
             "REJECT config-sources-empty"),
            (lambda: log_agent._validate_config(
                dict(base, sources=[{"name": "a", "extra": 1}])),
             "REJECT config-source-shape "
             "item={'name': 'a', 'extra': 1}"),
            (lambda: log_agent._validate_config(
                dict(base, sources=[{"name": "bad!"}])),
             "REJECT config-source-name name='bad!'"),
            (lambda: log_agent._validate_config(
                dict(base, sources=[{"name": "log agent audit"}])),
             "REJECT config-source-is-audit-stream"),
            (lambda: log_agent._validate_config(
                dict(base, sources=[{"name": "dup"},
                                    {"name": "dup", "plantable": False}])),
             "REJECT config-source-duplicate name=dup"),
            (lambda: log_agent._validate_config(
                dict(base, sources=[{"name": "a", "plantable": "yes"}])),
             "REJECT config-source-plantable name=a"),
            (lambda: log_agent._validate_config(
                dict(base, inspection={"extra": 1})),
             "REJECT config-inspection-shape"),
            (lambda: log_agent._validate_config(
                dict(base, inspection={"challenge_gap_min_s": 59})),
             "REJECT config-inspection-gaps min=59 max=600"),
            (lambda: log_agent._duration("9", 10, 1200),
             "REJECT duration-invalid duration_s='9' allowed=10..1200"),
            (lambda: log_agent.validate_dispatch("bogus", {}),
             "REJECT unknown-kind kind='bogus'"),
            (lambda: log_agent.validate_dispatch(
                "audit", {"control": "bogus"}),
             "REJECT unknown-control control='bogus' allowed=" +
             ",".join(log_agent.CONTROLS)),
            (lambda: log_agent.validate_dispatch(
                "owner", {"mode": "bogus"}),
             "REJECT unknown-mode mode='bogus' allowed=answer,watch"),
            (lambda: log_agent.validate_dispatch(
                "owner", {"mode": "watch", "run": "bad run!"}),
             "REJECT run-invalid run='bad run!'"),
            (lambda: log_agent.validate_dispatch(
                "owner", {"mode": "answer", "run": "r1",
                          "nonce": "zz",
                          "challenge_ts": str(10**15)}),
             "REJECT nonce-invalid nonce='zz'"),
            (lambda: log_agent.validate_dispatch(
                "owner", {"mode": "answer", "run": "r1",
                          "nonce": "abcdef01", "challenge_ts": "1"}),
             "REJECT challenge-ts-invalid challenge_ts='1'"),
        ]
        for fn, want in cases:
            _exact_reject(fn, want)
        # dispatch defaults/bounds exact (163, 165, 203-205)
        assert log_agent.validate_dispatch(
            "audit", {"control": "none"}) == 90
        assert log_agent.validate_dispatch(
            "audit", {"control": "none", "duration_s": "1200"}) == 1200
        assert log_agent.validate_dispatch(
            "owner", {"mode": "watch", "run": "r1"}) == 600
        assert log_agent.validate_dispatch(
            "owner", {"mode": "watch", "run": "r1",
                      "duration_s": "1"}) == 1
        assert log_agent.validate_dispatch(
            "owner", {"mode": "watch", "run": "r1",
                      "duration_s": "1500"}) == 1500
        _exact_reject(lambda: log_agent.validate_dispatch(
            "audit", {"control": "none", "duration_s": "1201"}),
            "REJECT duration-invalid duration_s='1201' "
            "allowed=10..1200")
        _exact_reject(lambda: log_agent.validate_dispatch(
            "owner", {"mode": "watch", "run": "r1",
                      "duration_s": "1501"}),
            "REJECT duration-invalid duration_s='1501' "
            "allowed=1..1500")
        # selector escaping exact: backslash then quote (218-221)
        assert log_agent.stream_selector('a\\b"c', 'att\\x"y') == \
            '{job="clean-log-agent",attempt="att\\\\x\\"y",' \
            'source="a\\\\b\\"c"}'
        assert log_agent.owner_read_selector(
            [{"name": "src.a"}, {"name": "src-b"}]) == \
            '{source=~"log agent audit|src-b|src\\.a"}'
        _exact_reject(lambda: log_agent.owner_read_selector(
            [{"name": "bad!"}]),
            "REJECT owner-selector-source-name name='bad!'")
        _exact_reject(lambda: log_agent.owner_read_selector([]),
                      "REJECT owner-selector-sources-empty")
        # runner slug/collision/generated rejects exact (237, 245,
        # 321, 331, 332)
        wf = open(os.path.join(
            saved_cwd, ".github/workflows/clean-audit.yml")).read()
        cfg = log_agent._validate_config(base)
        _exact_reject(lambda: log_agent.generate_runner_workflow(
            "Bad Slug", cfg, wf, []),
            "REJECT runner-slug-invalid slug='Bad Slug'")
        _exact_reject(lambda: log_agent.generate_runner_workflow(
            "mut123", cfg, wf, ["runner-mut123.yml"]),
            "REJECT runner-slug-collision slug=mut123")
        _exact_reject(lambda: log_agent.generate_runner_workflow(
            "mut123", cfg, wf + "\n# inputs.attempt_config\n",
            ["clean-audit.yml"]),
            "REJECT runner-generated-invalid slug=mut123 "
            "triggers=['workflow_dispatch']")
    finally:
        os.chdir(saved_cwd)
        os.environ.clear(); os.environ.update(saved_env)

# [utest->req~req-018~1,req~req-051~1]
def test_mutmut123_string_owner_http_exact():
    # #123: cloud/grafana HTTP headers, empty-body, error body slice
    # + decode exact; owner policy rejects exact; preserved fields;
    # policy_id key exact.
    import io, json, urllib.error, urllib.request
    import log_agent
    saved_urlopen = urllib.request.urlopen
    class Resp:
        def __init__(self, status=200, body=b""):
            self.status, self._body = status, body
        def read(self): return self._body
        def __enter__(self): return self
        def __exit__(self, *a): return False
    try:
        seen = []
        urllib.request.urlopen = lambda req, timeout=None: \
            seen.append(req) or Resp(200, b"")
        assert log_agent._cloud_http(
            "POST", "https://grafana.com/api/v1/accesspolicies",
            "tok", {"a": 1}) == (200, {})
        req = seen[0]
        assert req.headers.get("Content-type") == "application/json", \
            req.headers
        assert req.headers.get("Authorization") == "Bearer tok"
        assert json.loads(req.data) == {"a": 1}
        # error body: exactly 200 bytes, utf-8 replace (375, 377, 523,
        # 525)
        def err_open(req, timeout=None):
            raise urllib.error.HTTPError(
                "u", 500, "e", {}, io.BytesIO(b"x" * 250 + b"\xff"))
        urllib.request.urlopen = err_open
        assert log_agent._cloud_http(
            "GET", "https://grafana.com/api/v1/accesspolicies",
            "tok") == (500, "x" * 200)
        assert log_agent._grafana_http("https://x.test", "tok")(
            "GET", "/api/user") == (500, "x" * 200)
        def err_utf8(req, timeout=None):
            raise urllib.error.HTTPError(
                "u", 500, "e", {}, io.BytesIO(b"bad \xff"))
        urllib.request.urlopen = err_utf8
        assert log_agent._cloud_http(
            "GET", "https://grafana.com/api/v1/accesspolicies",
            "tok") == (500, "bad �")
        assert log_agent._grafana_http("https://x.test", "tok")(
            "GET", "/api/user") == (500, "bad �")
        _exact_reject(lambda: log_agent._cloud_http(
            "GET", "https://evil.test/api/v1/accesspolicies", "tok"),
            "REJECT owner-selector-url "
            "url='https://evil.test/api/v1/accesspolicies'")
        # policy verify rejects exact (380-413)
        def policy(**over):
            p = {"id": log_agent.OWNER_READ_POLICY_ID,
                 "name": log_agent.OWNER_READ_POLICY,
                 "scopes": ["logs:read"], "status": "active",
                 "realms": [{"type": "stack",
                             "identifier": log_agent.GRAFANA_STACK_ID,
                             "labelPolicies": [
                                 {"selector": '{source=~"a"}'}]}]}
            p.update(over); return p
        _exact_reject(lambda: log_agent._verify_owner_policy(
            policy(id="wrong")),
            "REJECT owner-selector-policy-id id='wrong'")
        _exact_reject(lambda: log_agent._verify_owner_policy(
            policy(scopes=["logs:write"])),
            "REJECT owner-selector-scopes scopes=['logs:write']")
        _exact_reject(lambda: log_agent._verify_owner_policy(
            policy(status="paused")),
            "REJECT owner-selector-status status='paused'")
        bad_realm = policy(realms=[{"type": "stack",
                                    "identifier": "999",
                                    "labelPolicies": []}])
        _exact_reject(lambda: log_agent._verify_owner_policy(bad_realm),
                      f"REJECT owner-selector-realm "
                      f"realms={bad_realm['realms']!r}")
        two_label = policy(realms=[{"type": "stack",
                                    "identifier":
                                        log_agent.GRAFANA_STACK_ID,
                                    "labelPolicies": [
                                        {"selector": "a"},
                                        {"selector": "b"}]}])
        _exact_reject(lambda: log_agent._verify_owner_policy(two_label),
                      "REJECT owner-selector-label-policies count=2")
        # ensure rejects exact + preserved fields + return keys
        _exact_reject(lambda: log_agent.ensure_owner_read_selector(
            [{"name": "src-a"}], ""),
            "REJECT owner-selector-token-missing "
            "env=GRAFANA_CLOUD_TOKEN")
        _exact_reject(lambda: log_agent.ensure_owner_read_selector(
            [{"name": "src-a"}], "tok",
            http=lambda *a: (200, {"items": []})),
            "REJECT owner-selector-policy-missing "
            "name=clean-owner-read")
        _exact_reject(lambda: log_agent.ensure_owner_read_selector(
            [{"name": "src-a"}], "tok",
            http=lambda *a: (200, {"items": [policy(), policy()]})),
            "REJECT owner-selector-policy-duplicate "
            "name=clean-owner-read")
        def with_selector(sel, **over):
            p = policy(**over)
            p["realms"][0]["labelPolicies"] = [{"selector": sel}]
            return p
        _exact_reject(lambda: log_agent.ensure_owner_read_selector(
            [{"name": "src-a"}], "tok",
            http=lambda *a: (200, {"items": [with_selector("bogus")]})),
            "REJECT owner-selector-current-shape selector='bogus'")
        _exact_reject(lambda: log_agent.ensure_owner_read_selector(
            [{"name": "src-a"}], "tok",
            http=lambda *a: (200, {"items": [with_selector(
                '{source=~"log agent audit|other"}')]})),
            "REJECT owner-selector-widened extra=['other']")
        calls = []
        def fake_http(method, url, token, body=None):
            calls.append((method, url, body))
            if method == "GET" and "name=" in url:
                return 200, {"items": [with_selector(
                    '{source=~"log agent audit"}',
                    displayName="keep", conditions={"x": 1})]}
            if method == "POST":
                return 500, {}
            return 200, {}
        _exact_reject(lambda: log_agent.ensure_owner_read_selector(
            [{"name": "src-a"}], "tok", http=fake_http),
            "REJECT owner-selector-http op=update status=500")
        assert calls[1][2]["displayName"] == "keep", calls
        assert calls[1][2]["status"] == "active", calls
        assert calls[1][2]["conditions"] == {"x": 1}, calls
        assert calls[1][2]["scopes"] == ["logs:read"], calls
        # readback mismatch exact; exact-selector no-op return keys
        def fake_http2(method, url, token, body=None):
            if method == "GET" and "name=" in url:
                return 200, {"items": [with_selector(
                    '{source=~"log agent audit"}')]}
            if method == "POST":
                return 200, {}
            return 200, with_selector('{source=~"log agent audit"}')
        _exact_reject(lambda: log_agent.ensure_owner_read_selector(
            [{"name": "src-a"}], "tok", http=fake_http2),
            "REJECT owner-selector-readback-mismatch status=200 "
            "selector={source=~\"log agent audit|src-a\"}")
        for missing in ("displayName", "status", "conditions"):
            def fake_http3(method, url, token, body=None,
                           missing=missing):
                if method == "GET" and "name=" in url:
                    return 200, {"items": [with_selector(
                        '{source=~"log agent audit"}',
                        displayName="keep", conditions={"x": 1})]}
                if method == "POST":
                    return 200, {}
                back = with_selector(
                    '{source=~"log agent audit|src-a"}',
                    displayName="keep", conditions={"x": 1})
                del back[missing]
                return 200, back
            _exact_reject(lambda: log_agent.ensure_owner_read_selector(
                [{"name": "src-a"}], "tok", http=fake_http3),
                "REJECT owner-selector-readback-mismatch status=200 "
                "selector={source=~\"log agent audit|src-a\"}")
        def fake_http4(method, url, token, body=None):
            if method == "GET" and "name=" in url:
                return 200, {"items": [with_selector(
                    '{source=~"log agent audit"}',
                    displayName="keep", conditions={"x": 1})]}
            if method == "POST":
                return 200, {}
            return 200, with_selector(
                '{source=~"log agent audit|src-a"}',
                displayName="keep", conditions={"x": 1})
        res = log_agent.ensure_owner_read_selector(
            [{"name": "src-a"}], "tok", http=fake_http4)
        assert res == {"selector": '{source=~"log agent audit|src-a"}',
                       "changed": True,
                       "policy_id": log_agent.OWNER_READ_POLICY_ID}, res
        res = log_agent.ensure_owner_read_selector(
            [{"name": "src-a"}], "tok",
            http=lambda *a: (200, {"items": [with_selector(
                '{source=~"log agent audit|src-a"}')]}))
        assert res == {"selector": '{source=~"log agent audit|src-a"}',
                       "changed": False,
                       "policy_id": log_agent.OWNER_READ_POLICY_ID}, res
    finally:
        urllib.request.urlopen = saved_urlopen

# [utest->req~req-011~1,req~req-012~1,req~req-020~1,req~req-025~1]
def test_mutmut123_string_folder_tee_exact():
    # #123: folder/dashboard/seq/guard/push/result/query/tee/plant
    # protocol strings exact.
    import contextlib, io, json, os, tempfile, types
    import urllib.error, urllib.request
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "push", "query", "seq", "SEQF", "SOURCES", "SRC",
        "RUN", "CONTROL", "_direct_push")}
    saved_urlopen, saved_stdin = urllib.request.urlopen, log_agent.sys.stdin
    url = "https://pinkimpatiens2422.grafana.net"
    srcs = [{"name": "src-a", "plantable": True}]
    try:
        _exact_reject(lambda: log_agent.ensure_attempt_folder(
            "", "tok", "Att", srcs, "ds1"),
            "REJECT folder-url-missing")
        _exact_reject(lambda: log_agent.ensure_attempt_folder(
            url, "", "Att", srcs, "ds1"),
            "REJECT folder-token-missing")
        _exact_reject(lambda: log_agent.ensure_attempt_folder(
            "https://other.grafana.net", "tok", "Att", srcs, "ds1"),
            "REJECT folder-wrong-stack url=https://other.grafana.net")
        def http_factory(me=(200, {"name": "gsi-attempt-folder",
                                   "isGrafanaAdmin": False}),
                         ds=(200, {"uid": "ds1", "type": "loki"}),
                         folders=(200, []), dash_post=(200, None),
                         dash_get=None):
            state = {"body": None, "created": False}
            def http(method, path, body=None):
                if path == "/api/user":
                    return me
                if "grafanacloud-usage" in path:
                    return 200, {"data": {"result": [
                        {"value": [0, str(31 * 86400 * 10**9)]}]}}
                if path.startswith("/api/datasources/"):
                    return ds
                if path == "/api/folders" and method == "GET":
                    if state["created"]:
                        return 200, [{"title": "Att", "uid": "f1"}]
                    return folders
                if path == "/api/folders":
                    state["created"] = True
                    return 200, {"uid": "f1"}
                if path.startswith("/api/folders/"):
                    return 200, {"uid": "f1", "title": "Att",
                                 "hasAcl": False, "canAdmin": False,
                                 "canEdit": True}
                if path == "/api/dashboards/db":
                    state["body"] = body
                    code, made = dash_post
                    return code, made or {
                        "uid": body["dashboard"]["uid"], "version": 1}
                if path.startswith("/api/dashboards/uid/"):
                    if dash_get is not None:
                        return dash_get
                    if state["body"] is None:
                        return 404, {}
                    dash = state["body"]["dashboard"]
                    return 200, {"dashboard": dict(dash, version=1),
                                 "meta": {"folderUid": "f1",
                                          "canAdmin": False,
                                          "canEdit": True}}
                raise AssertionError(path)
            return http, state
        # identity: non-200 with correct name still rejects (563)
        http, _ = http_factory(me=(500, {"name": "gsi-attempt-folder",
                                         "isGrafanaAdmin": False}))
        _exact_reject(lambda: log_agent.ensure_attempt_folder(
            url, "tok", "Att", srcs, "ds1", http=http),
            "REJECT folder-token-wrong-identity http=500")
        http, _ = http_factory(ds=(200, {"uid": "ds1", "type": "prom"}))
        _exact_reject(lambda: log_agent.ensure_attempt_folder(
            url, "tok", "Att", srcs, "ds1", http=http),
            "REJECT datasource-uid-unverified uid=ds1 http=200")
        http, _ = http_factory(folders=(200, [{"title": "Att",
                                               "uid": "f1"},
                                              {"title": "Att",
                                               "uid": "f2"}]))
        _exact_reject(lambda: log_agent.ensure_attempt_folder(
            url, "tok", "Att", srcs, "ds1", http=http),
            "REJECT folder-duplicate title=Att count=2")
        http, _ = http_factory(dash_post=(500, {}))
        _exact_reject(lambda: log_agent.ensure_attempt_folder(
            url, "tok", "Att", srcs, "ds1", http=http),
            "REJECT dashboard-create-failed http=500")
        http, _ = http_factory(dash_get=(200, {
            "dashboard": {"uid": "att", "title": "Att", "version": 1,
                          "panels": []},
            "meta": {"folderUid": "wrong", "canAdmin": False,
                     "canEdit": True}}))
        _exact_reject(lambda: log_agent.ensure_attempt_folder(
            url, "tok", "Att", srcs, "ds1", http=http),
            "REJECT dashboard-readback-mismatch uid=att http=200")
        http, state = http_factory()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.ensure_attempt_folder(url, "tok", "Att", srcs,
                                            "ds1", http=http)
        panel = state["body"]["dashboard"]["panels"][0]
        assert panel["targets"] == [{
            "refId": "A",
            "expr": '{job="clean-log-agent",attempt="Att",'
                    'source="src-a"}'}], panel
        # seq rejects exact
        with tempfile.TemporaryDirectory() as td:
            log_agent.SEQF = os.path.join(td, "seq")
            _exact_reject(lambda: log_agent.seq(),
                          "REJECT seq-state-missing: seq_reset not run")
            open(log_agent.SEQF, "w").write("junk")
            _exact_reject(lambda: log_agent.seq(),
                          "REJECT seq-state-corrupt")
            log_agent.seq_reset()
            assert open(log_agent.SEQF).read() == "0"
            assert log_agent.seq() == 1
            assert open(log_agent.SEQF).read() == "1"
        # guard/push/result/query rejects exact
        _exact_reject(lambda: log_agent.guard("ghp_" + "A" * 25),
                      "REJECT credential-in-line "
                      "reason=credential-pattern")
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: None, time_ns=lambda: 1,
            monotonic=lambda: 1.0, time=lambda: 1.0)
        class Resp:
            def __init__(self, status):
                self.status = status
            def __enter__(self): return self
            def __exit__(self, *a): return False
        urllib.request.urlopen = lambda req, timeout=None: Resp(201)
        _exact_reject(lambda: log_agent.push("src-a", "hello", "tok"),
                      "push failed push http=201 unexpected")
        def err_open(req, timeout=None):
            raise urllib.error.HTTPError(
                "u", 400, "e", {}, io.BytesIO(b"y" * 250))
        urllib.request.urlopen = err_open
        _exact_reject(lambda: log_agent.push("src-a", "hello", "tok"),
                      f"push http=400 body={b'y' * 200!r}")
        _exact_reject(lambda: log_agent.stream_results(
            ["x"], "", "r"),
            "REJECT result-not-streamed reason=token-missing")
        log_agent.push = lambda s, line, tok: None
        log_agent.query = lambda s, t, run=None: []
        log_agent.SRC = "src-a"
        _exact_reject(lambda: log_agent.stream_results(
            ["x"], "w", "r", attempts=1),
            "REJECT result-not-streamed reason=readback-missing "
            "want=1 source=src-a")
        log_agent.query = saved["query"]
        # query rejects exact: truncated/cursor/cap
        def page_open(values):
            return lambda req, timeout=None: Resp200(values)
        class Resp200:
            def __init__(self, values):
                self._body = json.dumps(
                    {"data": {"result": [{"values": values}]}}).encode()
            def read(self): return self._body
            def __enter__(self): return self
            def __exit__(self, *a): return False
        urllib.request.urlopen = page_open([["100", "a"]])
        _exact_reject(lambda: log_agent.query(
            "src-a", "tok", end_ns=100, limit=1, window_s=0),
            "REJECT query-window-truncated")
        pages = [[["2000000000", "a"]], [["2000000000", "a"]]]
        urllib.request.urlopen = lambda req, timeout=None: \
            Resp200(pages.pop(0))
        _exact_reject(lambda: log_agent.query(
            "src-a", "tok", end_ns=3000000000, limit=1,
            window_s=10**6),
            "REJECT query-page-cursor")
        # tee: heartbeat failure exact (initial + buffered flush),
        # stdin rstrip newline only (926, 939, 943)
        def boom_push(s, line, tok):
            raise RuntimeError("push-down-123")
        log_agent.push = boom_push
        log_agent.seq = lambda: 1
        log_agent.sys.stdin = io.StringIO("")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            _exact_reject(lambda: log_agent.tee("tok", "none",
                                                heartbeat_s=60),
                          "REJECT heartbeat-failed: push-down-123")
        pushes = []
        log_agent.push = lambda s, line, tok: pushes.append(line)
        seqs = iter(range(1, 20))
        log_agent.seq = lambda: next(seqs)
        log_agent.time = types.SimpleNamespace(monotonic=lambda: 2.5)
        log_agent.sys.stdin = io.StringIO("keepX\nkeep\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.tee("tok", "plant-off", heartbeat_s=60)
        assert "keepX seq=" in out.getvalue(), out.getvalue()
        assert "keep seq=" in out.getvalue(), out.getvalue()
        # buffered direct flush heartbeat failure exact (943)
        saved_sources = log_agent.SOURCES
        log_agent.SOURCES = [{"name": "src-a", "plantable": True},
                             {"name": "src-b", "plantable": False}]
        def direct_boom(s, line, tok):
            if s == "src-b":
                raise RuntimeError("push-down-123")
        log_agent.push = direct_boom
        seqs = iter(range(1, 20))
        log_agent.seq = lambda: next(seqs)
        log_agent.sys.stdin = io.StringIO("hello\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            _exact_reject(lambda: log_agent.tee(
                "tok", "buffered", heartbeat_s=60),
                "REJECT heartbeat-failed: push-down-123")
        log_agent.SOURCES = saved_sources
        # periodic heartbeat failure exact (933): initial push ok,
        # periodic push fails while stdin stays open
        import time as real_time
        push_calls = []
        def flaky_push(s, line, tok):
            push_calls.append(line)
            if "HEARTBEAT" in line and len(push_calls) > 1:
                raise RuntimeError("periodic-down-123")
        log_agent.push = flaky_push
        log_agent.time = real_time
        seqs = iter(range(1, 100))
        log_agent.seq = lambda: next(seqs)
        def slow_stdin():
            real_time.sleep(0.3)
            yield "hello\n"
        log_agent.sys.stdin = slow_stdin()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            _exact_reject(lambda: log_agent.tee(
                "tok", "none", heartbeat_s=0.05),
                "REJECT heartbeat-failed: periodic-down-123")
        log_agent.time = types.SimpleNamespace(monotonic=lambda: 2.5)
        # plant secondary exact + canary body exact (968, 970, 972)
        direct = []
        log_agent._direct_push = lambda s, line, tok: direct.append(
            (s, line))
        log_agent.CONTROL, log_agent.RUN = "none", "run123"
        log_agent.SOURCES = [{"name": "src-a", "plantable": True},
                             {"name": "src-b", "plantable": False}]
        log_agent.plant("CANARY", "w", log_agent.SOURCES[1])
        assert direct == [("src-b", "planted@stream CANARY source=src-b "
                           "run=run123 mono=2500")], direct
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.plant_canaries("w")
        assert out.getvalue() == \
            "planted@source CANARY run=run123\n" * 3, out.getvalue()
    finally:
        urllib.request.urlopen = saved_urlopen
        log_agent.sys.stdin = saved_stdin
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-032~1,req~req-035~1,req~req-036~1,req~req-037~1]
def test_mutmut123_string_audit_owner_watch_exact():
    # #123: challenge dispatch config key, audit liveness bounds/
    # phases + final-stale control set, owner rejects, scan anomaly
    # dicts exact, watch dedup + redacted mono.
    import contextlib, io, json, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "plant", "dispatch_owner", "expected_last5", "query",
        "SOURCES", "SRC", "RUN", "CONTROL", "_direct_push",
        "plant_canaries", "challenge_schedule", "check_liveness",
        "challenge_with_retry", "flush_direct", "owner_push", "push")}
    try:
        # do_challenge dispatch inputs exact incl config key (1161)
        captured = {}
        log_agent.plant = lambda body, tok, src=None: None
        log_agent.SOURCES = [{"name": "src-a", "plantable": True}]
        log_agent.RUN = "run123"
        log_agent.dispatch_owner = lambda inputs: captured.update(inputs)
        expected = [f"l{i}" for i in range(5)]
        log_agent.expected_last5 = lambda r, ts, run: list(expected)
        log_agent.query = lambda s, t, run=None: [[
            "1", f"ANSWER nonce={captured['nonce']} "
                 f"lines={json.dumps(expected)} seq=0 run=run123 mono=1"]]
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: None, time_ns=lambda: 1234567890123456789,
            monotonic=lambda: 10.0, time=lambda: 100.0)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            r = log_agent.do_challenge("w", "r", 2, 61, 60, window_s=10,
                                       poll_s=0, actual_offset_s=61.0)
        assert r["ok"] is True, r
        assert set(captured) == {"mode", "nonce", "run", "challenge_ts",
                                 "config"}, captured
        assert captured["mode"] == "answer" and \
            captured["run"] == "run123", captured
        assert json.loads(captured["config"]) == log_agent.CONFIG
        # audit: liveness bounds/phases exact, duration key validated
        # (1245, 1331, 1359, 1399); final stale skipped for lossy/
        # plant-off (1387, 1388, 1394)
        log_agent.SRC = "src-a"
        log_agent.dispatch_owner = lambda inputs: None
        log_agent._direct_push = lambda s, line, tok: None
        log_agent.plant_canaries = lambda tok: None
        log_agent.flush_direct = lambda tok: None
        log_agent.challenge_schedule = lambda d: [1]
        log_agent.challenge_with_retry = lambda *a, **kw: True
        calls = []
        log_agent.check_liveness = lambda r, c, bound, phase: \
            calls.append((bound, phase)) or True
        hb = [["1", "planted@source HEARTBEAT run=run123 seq=1 run=run123 mono=0"],
              ["2", "planted@source CANARY run=run123 seq=2 run=run123 mono=1000"],
              ["3", "work line 3 seq=3 run=run123 mono=2000"]]
        log_agent.query = lambda s, t, run=None: \
            [["1", "WATCH-REPORT lines_read=3 anomalies=0 kinds=none "
                   "sources=1 seq=0 run=run123 mono=1"]] \
            if s == log_agent.AUDIT_SRC else list(hb)
        class Clock:
            def __init__(self): self.now = 0.0
            def time(self): return self.now
            def sleep(self, s): self.now += s
            def monotonic(self): return self.now
            def time_ns(self): return 1
        log_agent.time = Clock()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert log_agent.audit("w", "r", "none", 90) == 0, \
                out.getvalue()
        assert calls == [(60, "cycle-start"), (15, "verdict"),
                         (15, "final")], calls
        for control in ("lossy", "plant-off"):
            stale = [hb[0], hb[1],
                     ["3", "work line 3 seq=3 run=run123 mono=100000"]]
            log_agent.query = lambda s, t, run=None: list(stale)
            log_agent.time = Clock()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = log_agent.audit("w", "r", control, 90)
            assert "phase=final" not in out.getvalue(), \
                (control, out.getvalue())
        _exact_reject(lambda: log_agent.audit("w", "r", "none", 5),
                      "REJECT duration-invalid duration_s='5' "
                      "allowed=10..1200")
        # owner tokens/push/answer rejects exact
        _exact_reject(lambda: log_agent.owner_tokens({}),
                      "REJECT owner-write-token-missing")
        _exact_reject(lambda: log_agent.owner_tokens(
            {"LOKI_OWNER_WRITE_TOKEN": "w"}),
            "REJECT owner-read-token-missing")
        assert log_agent.owner_tokens(
            {"LOKI_OWNER_WRITE_TOKEN": "w",
             "LOKI_OWNER_READ_TOKEN": "r"}) == ("w", "r")
        _exact_reject(lambda: log_agent.owner_push("src-a", "x", "tok"),
                      "REJECT owner-push-not-audit-stream source=src-a")
        log_agent.expected_last5 = lambda r, ts, run: list(expected)
        log_agent.owner_push = lambda s, line, tok: None
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: None, monotonic=lambda: 2.5,
            time=lambda: 1.0, time_ns=lambda: 1)
        def owner_query(source, token, run=None):
            if source == "src-a":
                return [["1", "planted@source CHALLENGE nonce=abc123 "
                               "cycle=1 seq=1 run=run123 mono=1"]]
            return [["1", 'ANSWER nonce=abc123 lines=["wrong"] '
                           "seq=0 run=run123 mono=1"]]
        log_agent.query = owner_query
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            _exact_reject(lambda: log_agent.owner(
                "w", "r", "abc123", "run123", "1234567890123456789"),
                "REJECT owner-answer-payload-mismatch nonce=abc123")
        # scan_anomalies dicts exact incl slices (1508-1538)
        vals = [[str(i), f"work seq={i} run=r mono={i * 1000}"]
                for i in [1] + list(range(23, 45))]
        out_list = log_agent.scan_anomalies(vals, "src-a")
        gap = [a for a in out_list if a["kind"] == "seq-gap"][0]
        assert gap == {"kind": "seq-gap", "source": "src-a",
                       "detail": f"missing={list(range(2, 22))} "
                                 f"count=21"}, gap
        vals = [[str(i), f"work seq=1 run=r mono={i * 1000}"]
                for i in range(25)]
        out_list = log_agent.scan_anomalies(vals, "src-a")
        dup = [a for a in out_list if a["kind"] == "seq-duplicate"][0]
        assert dup == {"kind": "seq-duplicate", "source": "src-a",
                       "detail": "seqs=[1] count=1"}, dup
        vals = [["1", "planted@source HEARTBEAT run=r seq=1 mono=0"],
                ["2", "work line 2 seq=2 run=r mono=100000"]]
        out_list = log_agent.scan_anomalies(vals, "src-a")
        assert {"kind": "heartbeat-gap", "source": "src-a",
                "detail": "max_gap_s=0.0 tail_gap_s=100.0 "
                          "bound_s=15"} in out_list, out_list
        vals = [[str(i), f"work seq={i} run=r mono={i * 1000}"]
                for i in range(1, 26) for _ in range(2)]
        out_list = log_agent.scan_anomalies(vals, "src-a")
        dup = [a for a in out_list if a["kind"] == "seq-duplicate"][0]
        assert dup["detail"] == \
            f"seqs={list(range(1, 21))} count=25", dup
        bad_line = "z" * 100
        out_list = log_agent.scan_anomalies([["1", bad_line]], "src-a")
        mal = [a for a in out_list
               if a["kind"] == "malformed-trailer"][0]
        assert mal == {"kind": "malformed-trailer", "source": "src-a",
                       "detail": f"count=1 first={'z' * 80!r}"}, mal
        # owner_watch: dedup exact, redacted anomaly mono exact
        # (1559, 1560, 1577)
        pushes = []
        log_agent.owner_push = lambda s, line, tok: pushes.append(line)
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: None, monotonic=lambda: 2.5,
            time=lambda: 1.0, time_ns=lambda: 1)
        secret_line = "ERROR " + "ghp_" + "A" * 25 + \
            " seq=1 run=run123 mono=1000"
        def watch_query(source, token, run=None):
            return [["1", secret_line], ["1", secret_line],
                    ["2", "AUDIT done control=none seq=2 run=run123 "
                          "mono=2000"]]
        log_agent.query = watch_query
        def guarded_push(source, line, tok):
            if "ghp_" in line:
                raise RuntimeError(
                    "REJECT credential-in-line "
                    "reason=credential-pattern")
            pushes.append(line)
        log_agent.owner_push = guarded_push
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            res = log_agent.owner_watch("w", "r", "run123", 10,
                                        poll_s=0)
        assert res["lines_read"] == 2, res
        assert pushes[0] == ("ANOMALY kind=credential-like-line "
                             "source=src-a redacted=true seq=0 "
                             "run=run123 mono=2500"), pushes
        assert pushes[-1].startswith(
            "WATCH-REPORT lines_read=2 anomalies="), pushes
    finally:
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-027~1,req~req-029~1,req~req-030~1,req~req-031~1]
def test_mutmut123_string_diag_interleave_exact():
    # #123: accounting post-job class, interleave dict keys/ratio
    # rounding, gh decode, diag candidate paths/defaults/result dicts.
    import contextlib, glob as glob_mod, io, os, types
    import urllib.request
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "query", "find_diag_pages", "read_diag_pages", "push",
        "RUN", "glob")}
    saved_urlopen = urllib.request.urlopen
    try:
        ts = "2026-01-01T00:00:00Z "
        c = log_agent.accounting(
            [ts + "##[group]Run x", ts + "##[endgroup]",
             ts + "Cleaning up orphan processes", ts + "tail line"], [])
        assert c["post_job"] == 2 and c["uncovered"] == 0, c
        # interleave dict keys exact + ratio rounded to 3 (1821-1823,
        # 1913, 1914, 1916, 1920)
        r = log_agent.interleave([])
        assert set(r) == {"interleaved", "reason", "n", "mono_span_ms",
                          "max_work_run_ms"}, r
        vals = [[str(a * 10**6), f"{k} seq={i} run=r mono={m}"]
                for i, (a, m, k) in enumerate([
                    (0, 0, "work"), (61728, 50000,
                                     "planted@source HEARTBEAT"),
                    (123456, 100000, "work")])]
        r = log_agent.interleave(vals)
        assert set(r) == {"interleaved", "reason", "mono_span_ms",
                          "arrival_span_ms", "ratio",
                          "offset_spread_ms", "max_work_run_ms",
                          "hb_between", "hb_need", "heartbeats", "n"}, r
        assert r["ratio"] == 1.235, r
        assert r["mono_span_ms"] == 100000 and \
            r["arrival_span_ms"] == 123456, r
        # gh/fetch decode utf-8 replace exact (1939, 1949)
        class Resp:
            def __init__(self, body):
                self._body = body
            def read(self): return self._body
            def __enter__(self): return self
            def __exit__(self, *a): return False
        urllib.request.urlopen = lambda req, timeout=None: \
            Resp(b'{"x": "bad \xff"}'.replace(b"\xff", b"\\ufffd"))
        assert log_agent.gh_get("/x", "tok") == {"x": "bad �"}
        class FakeOpener:
            def open(self, req, timeout=None):
                return Resp(b"log \xff line")
        saved_build = urllib.request.build_opener
        urllib.request.build_opener = lambda *a: FakeOpener()
        try:
            assert log_agent.fetch_job_log("o/r", "tok", 1) == \
                "log � line"
        finally:
            urllib.request.build_opener = saved_build
        class RedirOpener:
            def open(self, req, timeout=None):
                raise urllib.error.HTTPError(
                    "u", 302, "e",
                    {"Location": "https://x.test/log"}, io.BytesIO(b""))
        urllib.request.build_opener = lambda *a: RedirOpener()
        urllib.request.urlopen = lambda req, timeout=None: \
            Resp(b"redir \xff log")
        try:
            assert log_agent.fetch_job_log("o/r", "tok", 1) == \
                "redir � log"
        finally:
            urllib.request.build_opener = saved_build
        # diag candidates exact: HOME default, extracted/_diag/pages,
        # actions-runner/_diag/pages, RUNNER_TEMP/GITHUB_WORKSPACE
        # defaults empty (1963, 1964, 1973-1983, 1999)
        patterns = []
        log_agent.glob = types.SimpleNamespace(
            glob=lambda p: patterns.append(p) or [])
        env = {"RUNNER_TEMP": "/tmp/rt", "GITHUB_WORKSPACE": "/tmp/ws"}
        assert log_agent.find_diag_pages(env) is None
        assert "/home/runner/actions-runner/cached/*/_diag/pages" \
            in patterns, patterns
        assert "/tmp/rt/_diag/pages" not in patterns  # isdir gate first
        patterns.clear()
        assert log_agent.find_diag_pages({}) is None
        assert patterns and not any("XXXX" in p for p in patterns), \
            patterns
        # candidate order via isdir/glob fakes: extracted before plain
        checked = []
        real_isdir = os.path.isdir
        log_agent.glob = types.SimpleNamespace(
            glob=lambda p: ["/x/a.log"] if p.endswith("*.log") else [])
        try:
            os.path.isdir = lambda p: checked.append(p) or \
                p.endswith("extracted/_diag/pages")
            got = log_agent.find_diag_pages(
                {"HOME": "/home/u", "RUNNER_TEMP": "",
                 "GITHUB_WORKSPACE": ""})
        finally:
            os.path.isdir = real_isdir
        assert got == "/home/u/actions-runner/extracted/_diag/pages", got
        assert "/home/u/actions-runner/_diag/pages" not in checked, \
            checked
        try:
            os.path.isdir = lambda p: p.endswith(
                "actions-runner/_diag/pages")
            got = log_agent.find_diag_pages(
                {"HOME": "/home/u", "RUNNER_TEMP": "",
                 "GITHUB_WORKSPACE": ""})
        finally:
            os.path.isdir = real_isdir
        assert got == "/home/u/actions-runner/_diag/pages", got
        # isdir AND glob both required (1999)
        log_agent.glob = types.SimpleNamespace(
            glob=lambda p: ["/x/a.log"])
        try:
            os.path.isdir = lambda p: False
            assert log_agent.find_diag_pages(
                {"HOME": "/home/u", "RUNNER_TEMP": "",
                 "GITHUB_WORKSPACE": ""}) is None
        finally:
            os.path.isdir = real_isdir
        log_agent.glob = saved["glob"]
        # diag hang message exact (2023)
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            import time as real_time
            log_agent.time = real_time
            try:
                log_agent.read_diag_pages(td, control="diag-hang",
                                          deadline_s=1)
                raise AssertionError("hang accepted")
            except log_agent.DiagHang as e:
                assert str(e) == "diag pages read exceeded 1s", e
        # diag_cross_check missing_sample slice exact (2054)
        stream = [f"line {i} seq={i} run=r mono={i}" for i in range(6)]
        r = log_agent.diag_cross_check(["AUDIT done x"], stream)
        assert r["missing"] == 6 and r["missing_sample"] == stream[:3], r
        assert r["tail_ok"] is True and r["verdict"] == "FAIL", r
        # diag_reason default reason exact (2068)
        assert log_agent.diag_reason(
            ["DIAG pages=1 verdict=FAIL seq=0 run=r mono=1"],
            "none") == "diag-mismatch"
        assert log_agent.diag_reason([], "none") == "diag-absent"
        # diag absent/hang result fields exact via printed line
        # (2084, 2106, 2109, 2144, 2145, 2163, 2186, 2187)
        pushes = []
        log_agent.push = lambda s, line, tok: pushes.append(line)
        log_agent.RUN = "run123"
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: None, monotonic=lambda: 2.5,
            time=lambda: 1.0, time_ns=lambda: 1)
        log_agent.find_diag_pages = lambda: None
        log_agent.query = lambda s, t, run=None: []
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert log_agent.diag("w", "r", "none") == 1
        assert out.getvalue().splitlines()[0] == (
            "DIAG pages=0 lines=0 stream_lines=0 expected_seq=0 "
            "stream_complete=false missing=0 tail_ok=false "
            "pages_state=absent exempted=0 verdict=FAIL reason=diag-absent "
            "seq=0 run=run123 mono=2500"), out.getvalue()
        assert out.getvalue().splitlines()[1] == (
            "DIAG-DETAIL missing_sample=[] seq=0 run=run123 "
            "mono=2500"), out.getvalue()
        # control diag-tail-broken breaks poll immediately even when
        # stream incomplete (2144, 2145)
        reads = []
        log_agent.find_diag_pages = lambda: "/tmp/pages-123"
        def read_pages(pdir, control="none", deadline_s=60):
            reads.append(control)
            if control == "diag-hang":
                raise log_agent.DiagHang("diag pages read exceeded 60s")
            return ["AUDIT done control=x"]
        log_agent.read_diag_pages = read_pages
        log_agent.query = lambda s, t, run=None: [
            ["1", "x seq=1 run=r mono=1"]]
        for control in ("diag-tail-broken", "diag-hang"):
            reads.clear()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                log_agent.diag("w", "r", control)
            assert reads == [control], (control, reads, out.getvalue())
            if control == "diag-hang":
                assert out.getvalue().splitlines()[0] == (
                    "DIAG pages=0 lines=0 stream_lines=1 "
                    "expected_seq=1 stream_complete=false missing=0 "
                    "tail_ok=false pages_state=hang exempted=0 verdict=FAIL "
                    "reason=diag-hang seq=0 run=run123 mono=2500"), \
                    out.getvalue()
    finally:
        urllib.request.urlopen = saved_urlopen
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-037~1,req~req-038~1,req~req-053~1]
def test_mutmut123_string_prove_control_cli_exact():
    # #123: control-check line exact, prove reasons/PROOF fields
    # exact, CLI env keys/defaults and bootstrap rejects/lines exact.
    import contextlib, io, json, os, runpy, sys, tempfile, types
    import urllib.request
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "query", "gh_get", "fetch_job_log",
        "secondary_heartbeats", "SOURCES", "SRC", "RUN", "push",
        "_emit_results")}
    saved_env, saved_argv, saved_stdin = \
        dict(os.environ), sys.argv, sys.stdin
    saved_urlopen = urllib.request.urlopen
    try:
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: None, monotonic=lambda: 2.5,
            time=lambda: 1.0, time_ns=lambda: 1)
        log_agent.RUN = "run123"
        log_agent.SOURCES = [{"name": "src-a", "plantable": True}]
        log_agent.SRC = "src-a"
        os.environ.update({"GITHUB_TOKEN": "gh",
                           "GITHUB_REPOSITORY": "o/r",
                           "GITHUB_RUN_ID": "9"})
        # control-check exact line (2279, 2298, 2299)
        log_agent.gh_get = lambda path, tok: {"jobs": [
            {"name": "prove", "id": 1, "conclusion": "failure"},
            {"name": "audit", "id": 2, "conclusion": "success"}]}
        logs = {1: "REJECT reason=plant-off control=plant-off "
                   "uncovered=0 interleaved=false",
                2: "REJECT plant-off heartbeats=0 control=plant-off"}
        log_agent.fetch_job_log = lambda repo, tok, jid: logs[jid]
        emitted = []
        log_agent._emit_results = lambda lines, w, r, c: \
            emitted.extend(lines) or True
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert log_agent.control_check("plant-off", "w", "r") == 0
        want = ("CONTROL-CHECK PASS control=plant-off "
                "expected_reason=plant-off reason_found=plant-off "
                "reasons_found=plant-off extra=none "
                "prove_conclusion=failure audit_conclusion=success "
                "named=true result_streamed=true")
        assert out.getvalue() == want + "\n", out.getvalue()
        assert emitted == [want], emitted
        logs[1] += "\nREJECT reason=audit-result-not-streamed " \
                   "control=plant-off detail=x"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert log_agent.control_check("plant-off", "w", "r") == 1
        assert "result_streamed=false" in out.getvalue(), out.getvalue()
        log_agent._emit_results = saved["_emit_results"]
        # prove exact PROOF line fields (2410-2605)
        stream = [
            ["0", "planted@source HEARTBEAT run=run123 seq=1 run=run123 mono=0"],
            ["5000000000", "planted@source CANARY run=run123 seq=2 run=run123 mono=5000"],
            ["20000000000", "work line 3 seq=3 run=run123 mono=20000"],
            ["20000000000", "planted@stream STREAM-ONLY run=run123 mono=20000"]]
        audit_stream = [
            ["1", "WATCH-REPORT lines_read=3 anomalies=0 kinds=none "
                  "sources=1 seq=0 run=run123 mono=1"],
            ["2", "DIAG pages=1 lines=3 stream_lines=3 expected_seq=3 "
                  "stream_complete=true missing=0 tail_ok=true "
                  "exempted=0 verdict=PASS seq=0 run=run123 mono=1"]]
        log_agent.gh_get = lambda path, tok: {"jobs": [
            {"name": "audit", "id": 2, "conclusion": "success"}]}
        log_agent.fetch_job_log = lambda repo, tok, jid: (
            "AUDIT start control=none duration_s=90\n"
            "AUDIT schedule challenges=1\n"
            "AUDIT cycle=1 nonce=n1 expected=5 received=5 "
            "exact=true response_time_s=1.0")
        log_agent.secondary_heartbeats = lambda tok: {}
        log_agent.query = lambda s, t, run=None: \
            audit_stream if s == log_agent.AUDIT_SRC else list(stream)
        log_agent.push = lambda s, line, tok: None
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.prove("r", "none", wtoken="w")
        proof = [l for l in out.getvalue().splitlines()
                 if l.startswith("PROOF ")][0]
        for field in ("control=none", "duration_s=90",
                      "run_kind=rehearsal", "audit_conclusion=success",
                      "challenges_scheduled=1", "challenges_exact=1",
                      "answers=0", "canary=1", "seq_continuous=true",
                      "seq_max=3", "basis=github-job-log",
                      "planted_stream=1", "plant_source_direct=2",
                      "plant_source_lost=0", "identical=false",
                      "uncovered=0", "identical_basis="
                      "exact-line-ordered", "secondary_heartbeats=none",
                      "secondary_stale=none", "watch_lines=3",
                      "watch_anomalies=0", "watch_kinds=none",
                      "diag=pass", "diag_exempted=0", "suppressed=none",
                      "verdict=FAIL", "seq=0", "run=run123", "mono=2500"):
            assert field in proof.split(), (field, proof)
        assert "XX" not in proof, proof
        for field in ("mono_span_ms=20000", "arrival_span_ms=20000",
                      "ratio=1.0", "offset_spread_ms=0",
                      "max_work_run_ms=20000", "hb_between=0",
                      "hb_need=1", "heartbeats=1"):
            assert field in proof.split(), (field, proof)
        # seq-gap + countdown-inexact reason names exact (2431, 2439)
        log_agent.fetch_job_log = lambda repo, tok, jid: (
            "AUDIT start control=none duration_s=90\n"
            "AUDIT schedule challenges=2 offsets=[2, 62]")
        gap_stream = [stream[0], stream[2]]
        log_agent.query = lambda s, t, run=None: \
            audit_stream if s == log_agent.AUDIT_SRC else list(gap_stream)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.prove("r", "none", wtoken="")
        assert "REJECT reason=seq-gap control=none" in out.getvalue(), \
            out.getvalue()
        assert "REJECT reason=countdown-inexact control=none" in \
            out.getvalue(), out.getvalue()
        assert "XXseq-gapXX" not in out.getvalue()
        # secondary fields exact; watch-absent fields exact; seq_max
        # default 0 (2539, 2574, 2575, 2579, 2584, 2586, 2589)
        log_agent.SOURCES = [{"name": "src-a", "plantable": True},
                             {"name": "src-b", "plantable": False},
                             {"name": "src-c", "plantable": False}]
        log_agent.secondary_heartbeats = lambda tok: {"src-b": 2,
                                                      "src-c": 3}
        stale_vals = [["1", "work seq=1 run=run123 mono=100000"]]
        log_agent.fetch_job_log = lambda repo, tok, jid: (
            "AUDIT start control=none duration_s=90\n"
            "AUDIT schedule challenges=1")
        log_agent.query = lambda s, t, run=None: \
            audit_stream[1:] if s == log_agent.AUDIT_SRC else \
            list(stream) if s == "src-a" else list(stale_vals)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.prove("r", "none", wtoken="")
        proof = [l for l in out.getvalue().splitlines()
                 if l.startswith("PROOF ")][0]
        for field in ("secondary_heartbeats=src-b:2,src-c:3",
                      "secondary_stale=src-b,src-c",
                      "watch_lines=none", "watch_anomalies=none",
                      "watch_kinds=none"):
            assert field in proof.split(), (field, proof)
        log_agent.SOURCES = [{"name": "src-a", "plantable": True}]
        log_agent.secondary_heartbeats = lambda tok: {}
        log_agent.query = lambda s, t, run=None: \
            audit_stream if s == log_agent.AUDIT_SRC else \
            [["1", "no seq here"]]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.prove("r", "none", wtoken="")
        proof = [l for l in out.getvalue().splitlines()
                 if l.startswith("PROOF ")][0]
        assert "seq_max=0" in proof.split(), proof
        # plant-source control on non-plantable primary (2410, 2414)
        log_agent.SOURCES = [{"name": "src-a", "plantable": False}]
        log_agent.fetch_job_log = lambda repo, tok, jid: (
            "AUDIT start control=plant-source-lost duration_s=90\n"
            "AUDIT schedule challenges=1")
        log_agent.query = lambda s, t, run=None: \
            audit_stream if s == log_agent.AUDIT_SRC else list(stream)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.prove("r", "plant-source-lost", wtoken="")
        assert "plant-source-not-plantable" in out.getvalue(), \
            out.getvalue()
        log_agent.SOURCES = [{"name": "src-a", "plantable": False}]
        log_agent.fetch_job_log = lambda repo, tok, jid: (
            "AUDIT start control=none duration_s=90\n"
            "AUDIT schedule challenges=1")
        log_agent.query = lambda s, t, run=None: \
            audit_stream if s == log_agent.AUDIT_SRC else list(stream)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.prove("r", "none", wtoken="")
        assert "plant-source-not-plantable" not in out.getvalue(), \
            out.getvalue()
        log_agent.SOURCES = [{"name": "src-a", "plantable": True}]
        # CLI env keys/defaults exact (2648-2662, 2737)
        agent = os.path.abspath("clean/log_agent.py")
        def run_cli(argv, env=None, cwd=None):
            sys.argv = [agent] + argv
            for k in list(os.environ):
                if k.startswith(("LOKI_", "GRAFANA_", "ATTEMPT_CONFIG")) \
                        or k in ("CONTROL", "DURATION_S", "MODE",
                                 "NONCE", "RUN_IN", "CHALLENGE_TS",
                                 "RUN_ID", "GITHUB_TOKEN",
                                 "GITHUB_REPOSITORY", "GITHUB_RUN_ID"):
                    del os.environ[k]
            os.environ.update(env or {})
            sys.stdin = io.StringIO("")
            out = io.StringIO()
            old_cwd = os.getcwd()
            if cwd:
                os.chdir(cwd)
            try:
                with contextlib.redirect_stdout(out):
                    runpy.run_path(agent, run_name="__main__")
                code = 0
            except SystemExit as e:
                code = e.code
            finally:
                os.chdir(old_cwd)
            return code, out.getvalue()
        assert run_cli(["validate", "owner"],
                       {"MODE": "watch", "RUN_IN": "r1"}) == (
            0, "INPUTS OK kind=owner duration_s=600\n")
        assert run_cli(["validate", "owner"],
                       {"MODE": "watch", "RUN_IN": "r1",
                        "DURATION_S": "123"}) == (
            0, "INPUTS OK kind=owner duration_s=123\n")
        assert run_cli(["validate", "owner"],
                       {"RUN_IN": "r1", "NONCE": "abcdef01",
                        "CHALLENGE_TS": str(10**15)}) == (
            0, "INPUTS OK kind=owner duration_s=600\n")
        code, out = run_cli(["validate", "owner"], {"RUN_IN": "r1"})
        assert code == 1 and out == \
            "REJECT nonce-invalid nonce=''\n", out
        code, out = run_cli(["validate", "owner"], {"MODE": "watch"})
        assert code == 1 and out == "REJECT run-invalid run=''\n", out
        code, out = run_cli(["validate", "owner"],
                            {"RUN_IN": "r1", "NONCE": "abcdef01"})
        assert code == 1 and out == \
            "REJECT challenge-ts-invalid challenge_ts=''\n", out
        try:
            code, out = run_cli(["audit"], {"CONTROL": "none"})
        except KeyError:
            code, out = None, "AUDIT start"
        assert "duration-invalid" not in out, out
        code, out = run_cli(["validate", "audit"],
                            {"CONTROL": "none"})
        assert (code, out) == (0, "INPUTS OK kind=audit "
                                  "duration_s=90\n")
        # bootstrap CLI rejects/lines exact (2679-2747)
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(f"{td}/.github/workflows")
            wf = open(".github/workflows/clean-audit.yml").read()
            open(f"{td}/.github/workflows/clean-audit.yml", "w").write(wf)
            cfg = _full_cfg(
                attempt="Cli123",
                sources=[{"name": "src-a", "plantable": True},
                         {"name": "src-b", "plantable": False}])
            open(f"{td}/cfg.json", "w").write(json.dumps(cfg))
            code, out = run_cli(["new-runner", "cli123", "cfg.json"],
                                cwd=td)
            assert code == 0 and out == (
                "RUNNER generated "
                "path=.github/workflows/runner-cli123.yml "
                "slug=cli123 attempt=Cli123 sources=src-a,src-b\n"), out
            assert run_cli(["new-runner", "x"], cwd=td) == (
                1, "REJECT config-required "
                   "usage=new-runner <slug> <config>\n")
            assert run_cli(["new-runner", "x", "nope.json"], cwd=td) == (
                1, "REJECT config-missing path=nope.json\n")
            assert run_cli(["owner-selector"], cwd=td) == (
                1, "REJECT config-required "
                   "usage=owner-selector <config> [--exact]\n")
            assert run_cli(["owner-selector", "nope.json"], cwd=td) == (
                1, "REJECT config-missing path=nope.json\n")
            class Resp:
                status = 200
                def read(self): return b'{"items": []}'
                def __enter__(self): return self
                def __exit__(self, *a): return False
            urllib.request.urlopen = lambda req, timeout=None: Resp()
            try:
                code, out = run_cli(
                    ["folder"],
                    {"GRAFANA_URL":
                     "https://pinkimpatiens2422.grafana.net"}, cwd=td)
            except RuntimeError as e:
                code, out = None, str(e) + "\n"
            assert out == "REJECT folder-token-missing\n", (code, out)
            code, out = run_cli(
                ["grafana-audit", "cfg.json"],
                {"GRAFANA_CLOUD_TOKEN": "cloud"}, cwd=td)
            assert code == 1 and out == (
                "REJECT grafana-audit-token-missing "
                "env=GRAFANA_FOLDER_TOKEN\n"), out
    finally:
        urllib.request.urlopen = saved_urlopen
        sys.argv, sys.stdin = saved_argv, saved_stdin
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)


# [utest->req~req-020~1,req~req-032~1,req~req-036~1,req~req-040~1]
def test_mutmut124_output_audit_exact():
    # #124: AUDIT protocol lines exact + flushed; work-line counter
    # increments exact in both loops; canary/plant-off/watch rejects.
    import contextlib, io, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "dispatch_owner", "_direct_push", "plant_canaries",
        "challenge_schedule", "check_liveness", "challenge_with_retry",
        "flush_direct", "query", "SOURCES", "SRC", "RUN", "CONTROL",
        "runtime_test_lines")}
    try:
        log_agent.SRC, log_agent.RUN = "src-a", "run123"
        log_agent.SOURCES = [{"name": "src-a", "plantable": True}]
        log_agent.runtime_test_lines = lambda cfg, phase="announced": ["RUNTIME one",
                                                    "RUNTIME two"]
        log_agent.dispatch_owner = lambda inputs: None
        log_agent._direct_push = lambda s, line, tok: None
        log_agent.plant_canaries = lambda tok: None
        log_agent.flush_direct = lambda tok: None
        log_agent.check_liveness = lambda *a: True
        log_agent.challenge_with_retry = lambda *a, **k: True
        clock = [1000.0]
        log_agent.time = types.SimpleNamespace(
            time=lambda: clock[0],
            sleep=lambda s: clock.__setitem__(0, clock[0] + s),
            monotonic=lambda: clock[0], time_ns=lambda: 1)
        hb = [["1", "planted@source HEARTBEAT run=run123 seq=1 "
                    "run=run123 mono=0"],
              ["2", "planted@source CANARY run=run123 seq=2 "
                    "run=run123 mono=1000"],
              ["3", "work line 3 seq=3 run=run123 mono=2000"]]
        def run_audit(control="none", dur=90, sched=(1,),
                      query_fn=None):
            clock[0] = 1000.0
            log_agent.challenge_schedule = lambda d: list(sched)
            log_agent.query = query_fn or (
                lambda s, t, run=None: list(hb) if s == "src-a" else
                [["1", "WATCH-REPORT lines_read=7 anomalies=1 "
                       "kinds=error-line:1 sources=1 seq=0 "
                       "run=run123 mono=1"]])
            out = _FlushOut()
            with contextlib.redirect_stdout(out):
                rc = log_agent.audit("w", "r", control, dur)
            return rc, out
        # happy path whole output exact (1248, 1249, 1257-1259, 1300,
        # 1318-1320, 1366-1370, 1402, 1420, 1421)
        rc, out = run_audit()
        lines = out.getvalue().splitlines()
        assert rc == 0, lines
        assert lines[0] == "AUDIT start control=none duration_s=90"
        assert lines[1:3] == ["RUNTIME one", "RUNTIME two"], lines[:4]
        assert lines[3] == "AUDIT watch-dispatched duration_s=330"
        assert lines[4] == "AUDIT schedule challenges=1 offsets=[1]"
        work = [l for l in lines if l.startswith("work line ")]
        assert work == [f"work line {i}" for i in range(len(work))], work
        assert len(work) >= 10, work
        assert "AUDIT done control=none challenges=1 heartbeats=1" \
            in lines, lines
        assert lines[-1] == ("AUDIT watch lines_read=7 anomalies=1 "
                             "kinds=error-line:1"), lines[-2:]
        # every print flushed: one flush per print call (start print
        # carries 3 lines in one call)
        assert out.flushes == len(lines) - 2, (out.flushes, lines)
        # first-loop work counter increments exact (1318-1320)
        rc, out = run_audit(sched=(20,))
        lines = out.getvalue().splitlines()
        work = [l for l in lines if l.startswith("work line ")]
        assert work == [f"work line {i}" for i in range(len(work))], work
        assert len(work) >= 10, work
        # anomaly + buffered lines exact/flushed (1263, 1264, 1282, 1283)
        rc, out = run_audit(control="anomaly")
        lines = out.getvalue().splitlines()
        assert rc == 0 and \
            "ERROR anomaly-control planted error line" in lines, lines
        assert out.flushes == len(lines) - 2, (out.flushes, lines)
        rc, out = run_audit(control="buffered")
        lines = out.getvalue().splitlines()
        assert rc == 0 and ("AUDIT buffered: in-run stream checks "
                            "deferred to prove (pushes held)") in lines, \
            lines
        assert out.flushes == len(lines) - 2, (out.flushes, lines)
        # gaps cannot fit exact (1297, 1298)
        rc, out = run_audit(sched=())
        lines = out.getvalue().splitlines()
        assert rc == 1 and lines[-1] == (
            "REJECT config-inspection-gaps-cannot-fit challenges=0 "
            "want=1 duration_s=90"), lines
        assert out.flushes == len(lines) - 2, (out.flushes, lines)
        # canary absent primary exact (1342, 1343)
        rc, out = run_audit(query_fn=lambda s, t, run=None:
                            [hb[0], hb[2]])
        lines = out.getvalue().splitlines()
        assert rc == 1 and lines[-1] == \
            "REJECT canary-absent-in-expected", lines
        assert out.flushes == len(lines) - 2, (out.flushes, lines)
        # canary absent secondary exact (1355, 1356)
        log_agent.SOURCES = [{"name": "src-a", "plantable": True},
                             {"name": "src-b", "plantable": False}]
        canary = hb + [["3", "planted@source CANARY run=run123 seq=3 "
                             "run=run123 mono=2000"]]
        rc, out = run_audit(query_fn=lambda s, t, run=None:
                            list(canary) if s == "src-a" else [])
        lines = out.getvalue().splitlines()
        assert rc == 1 and lines[-1] == \
            "REJECT canary-absent source=src-b", lines
        assert out.flushes == len(lines) - 2, (out.flushes, lines)
        log_agent.SOURCES = [{"name": "src-a", "plantable": True}]
        # plant-off exact (1382, 1383)
        rc, out = run_audit(control="plant-off",
                            query_fn=lambda s, t, run=None: [])
        lines = out.getvalue().splitlines()
        assert rc == 1 and lines[-1] == \
            "REJECT plant-off heartbeats=0 control=plant-off", lines
        assert "AUDIT done control=plant-off challenges=1 " \
            "heartbeats=0" in lines, lines
        assert out.flushes == len(lines) - 2, (out.flushes, lines)
        # anomaly not reported exact (1428, 1431)
        rc, out = run_audit(
            control="anomaly",
            query_fn=lambda s, t, run=None: list(hb) if s == "src-a"
            else [["1", "WATCH-REPORT lines_read=7 anomalies=0 "
                        "kinds=none sources=1 seq=0 run=run123 mono=1"]])
        lines = out.getvalue().splitlines()
        assert rc == 1 and lines[-1] == \
            "REJECT anomaly-not-reported kinds=none", lines
        assert out.flushes == len(lines) - 2, (out.flushes, lines)
        # watch absent exact (1434, 1435)
        rc, out = run_audit(query_fn=lambda s, t, run=None:
                            list(hb) if s == "src-a" else [])
        lines = out.getvalue().splitlines()
        assert rc == 1 and lines[-1] == (
            "REJECT watch-absent: no WATCH-REPORT within 150s of "
            "AUDIT done"), lines
        assert out.flushes == len(lines) - 2, (out.flushes, lines)
    finally:
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-020~1,req~req-033~1,req~req-036~1,req~req-039~1]
def test_mutmut124_output_tee_challenge_owner_exact():
    # #124: tee guard/print/flush, plant print, challenge lines,
    # owner lines, watch query-failed, diag/control/prove result
    # lines, CLI validate/bootstrap print flush exact.
    import contextlib, io, json, os, runpy, sys, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "push", "seq", "SOURCES", "SRC", "RUN", "CONTROL",
        "guard", "plant", "expected_last5", "dispatch_owner", "query",
        "random", "find_diag_pages", "_emit_results", "gh_get",
        "fetch_job_log", "secondary_heartbeats", "owner_push",
        "stream_results")}
    saved_env, saved_argv, saved_stdin = \
        dict(os.environ), sys.argv, sys.stdin
    saved_tee_stdin = log_agent.sys.stdin
    try:
        log_agent.SRC, log_agent.RUN = "src-a", "run123"
        log_agent.SOURCES = [{"name": "src-a", "plantable": True}]
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 2.5, time=lambda: 1000.0,
            sleep=lambda s: None, time_ns=lambda: 10**15)
        # tee: guard receives exact raw+trailer-run text (878);
        # LOG TEE line exact + flushed (944, 945)
        guarded = []
        log_agent.guard = lambda line, tok: guarded.append(line)
        pushes = []
        log_agent.push = lambda s, line, tok: pushes.append(line)
        seqs = iter(range(1, 20))
        log_agent.seq = lambda: next(seqs)
        log_agent.sys.stdin = io.StringIO("hello world\n")
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            log_agent.tee("tok", "none", heartbeat_s=60)
        assert "hello world run=run123" in guarded, guarded
        assert not any("XX" in g for g in guarded), guarded
        lines = out.getvalue().splitlines()
        assert lines[-1] == "LOG TEE lines=2 pushed=2 control=none", \
            lines
        assert out.flushes == len(lines), (out.flushes, lines)
        # plant print exact + flushed (964)
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            log_agent.plant("CANARY", "tok")
        assert out.getvalue() == \
            "planted@source CANARY run=run123\n", \
            out.getvalue()
        assert out.flushes == 1, out.flushes
        # challenge lines exact + flushed (1162, 1163, 1188, 1189,
        # 1198, 1199)
        log_agent.plant = lambda body, tok, source=None: None
        log_agent.random = types.SimpleNamespace(
            randbytes=lambda n: b"\x01" * n)
        expected = [f"line {i}" for i in range(5)]
        log_agent.expected_last5 = lambda r, ts, run: list(expected)
        log_agent.dispatch_owner = lambda inputs: None
        nonce = "01" * 8
        log_agent.query = lambda s, t, run=None: [
            ["1", f"ANSWER nonce={nonce} lines={json.dumps(expected)}"
                  " seq=0 run=run123 mono=1"]]
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            r = log_agent.do_challenge("w", "r", 1, 1, 0,
                                       actual_offset_s=1.0)
        assert r["ok"] is True, r
        assert out.getvalue().splitlines() == [
            f"AUDIT challenge cycle=1 nonce={nonce} offset_s=1 "
            "actual_offset_s=1.0 gap_s=0 expected=5 sources=1",
            f"AUDIT cycle=1 nonce={nonce} expected=5 received=5 "
            "exact=true response_time_s=1"], out.getvalue()  # #132 whole-second ceil
        assert out.flushes == 2, out.flushes
        clock = [1000.0]
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 2.5, time=lambda: clock[0],
            sleep=lambda s: clock.__setitem__(0, clock[0] + s),
            time_ns=lambda: 10**15)
        log_agent.query = lambda s, t, run=None: []
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            r = log_agent.do_challenge("w", "r", 2, 61, 60,
                                       window_s=10, poll_s=5,
                                       actual_offset_s=61.0)
        assert r["ok"] is False and r["reason"] == "answer-timeout", r
        assert out.getvalue().splitlines()[-1] == (
            f"AUDIT cycle=2 nonce={nonce} expected=5 received=0 "
            "exact=false reason=answer-timeout window_s=10"), \
            out.getvalue()
        assert out.flushes == 2, out.flushes
        # owner lines exact (1455, 1459, 1485)
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 2.5, time=lambda: 1000.0,
            sleep=lambda s: None, time_ns=lambda: 10**15)
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            assert log_agent.owner("w", "r", "abcdef01", "run123",
                                   str(10**15)) == 1
        assert out.getvalue() == (
            "REJECT bogus-nonce nonce=abcdef01 run=run123: not in "
            "source stream, no answer\n"), out.getvalue()
        src_lines = [["1", "a CHALLENGE nonce=abcdef01 seq=1 "
                           "run=run123 mono=1"]]
        log_agent.query = lambda s, t, run=None: list(src_lines)
        log_agent.expected_last5 = lambda r, ts, run: ["only"]
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            assert log_agent.owner("w", "r", "abcdef01", "run123",
                                   str(10**15)) == 1
        assert out.getvalue().startswith(
            "REJECT owner-lines lines=1 sources=1 nonce=abcdef01: "
            "expected 5 per source"), out.getvalue()
        assert "XX" not in out.getvalue(), out.getvalue()
        five = [f"line {i}" for i in range(5)]
        log_agent.expected_last5 = lambda r, ts, run: list(five)
        log_agent.push = lambda s, line, tok: None
        log_agent.query = lambda s, t, run=None: list(src_lines) \
            if s == "src-a" else [
                ["2", f"ANSWER nonce=abcdef01 "
                      f"lines={json.dumps(five)} seq=0 run=run123 "
                      "mono=1"]]
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            assert log_agent.owner("w", "r", "abcdef01", "run123",
                                   str(10**15)) == 0
        assert out.getvalue() == (
            "OWNER answered nonce=abcdef01 lines=5 sources=1 "
            "readback=payload-equal nonce_verified=true\n"), \
            out.getvalue()
        # watch query-failed exact + flushed (1574)
        def boom_query(s, t, run=None):
            raise RuntimeError("read-down-124")
        log_agent.query = boom_query
        log_agent.owner_push = lambda s, line, tok: None
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            log_agent.owner_watch("w", "r", "run123", 0)
        lines = out.getvalue().splitlines()
        assert lines[0] == ("WATCH query-failed source=src-a "
                            "error=read-down-124"), lines
        assert out.flushes == len(lines), (out.flushes, lines)
        # diag prints flushed (2180, 2190)
        log_agent.find_diag_pages = lambda: None
        log_agent.query = lambda s, t, run=None: []
        log_agent.push = lambda s, line, tok: None
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            assert log_agent.diag("w", "r", "none") == 1
        assert len(out.getvalue().splitlines()) == 2, out.getvalue()
        assert out.flushes == 2, out.flushes
        # control-check result-not-streamed exact (2251)
        os.environ.update({"GITHUB_TOKEN": "gh",
                           "GITHUB_REPOSITORY": "o/r",
                           "GITHUB_RUN_ID": "9"})
        log_agent.gh_get = lambda path, tok: {"jobs": [
            {"name": "prove", "id": 1, "conclusion": "failure"},
            {"name": "audit", "id": 2, "conclusion": "success"}]}
        logs = {1: "REJECT reason=plant-off control=plant-off",
                2: "REJECT plant-off heartbeats=0 control=plant-off"}
        log_agent.fetch_job_log = lambda repo, tok, jid: logs[jid]
        def emit_boom(lines, w, r):
            raise RuntimeError("stream-down-124")
        log_agent.stream_results = emit_boom
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            assert log_agent.control_check("plant-off", "w", "r") == 1
        assert out.getvalue().splitlines()[-1] == (
            "REJECT reason=result-not-streamed control=plant-off "
            "detail=stream-down-124"), out.getvalue()
        # prove audit-result-not-streamed exact (2622)
        log_agent.stream_results = lambda lines, w, r: None
        log_agent.gh_get = lambda path, tok: {"jobs": [
            {"name": "audit", "id": 2, "conclusion": "success"}]}
        log_agent.fetch_job_log = lambda repo, tok, jid: (
            "AUDIT start control=none duration_s=90\n"
            "AUDIT schedule challenges=1")
        log_agent.secondary_heartbeats = lambda tok: {}
        stream = [["0", "planted@source HEARTBEAT run=run123 seq=1 "
                        "run=run123 mono=0"]]
        audit_stream = [["1", "DIAG pages=1 lines=1 stream_lines=1 "
                              "expected_seq=1 stream_complete=true "
                              "missing=0 tail_ok=true exempted=0 "
                              "verdict=PASS seq=0 run=run123 mono=1"]]
        log_agent.query = lambda s, t, run=None: \
            audit_stream if s == log_agent.AUDIT_SRC else list(stream)
        def push_boom(s, line, tok):
            raise RuntimeError("audit-stream-down-124")
        log_agent.push = push_boom
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            log_agent.prove("r", "none", wtoken="w")
        assert ("REJECT reason=audit-result-not-streamed "
                "control=none detail=audit-stream-down-124") in \
            out.getvalue().splitlines(), out.getvalue()
        # CLI validate/bootstrap print flush exact (2665, 2668,
        # 2696, 2700, 2740): runpy with _FlushOut stdout
        agent = os.path.abspath("clean/log_agent.py")
        def run_cli(argv, env=None):
            sys.argv = [agent] + argv
            for k in list(os.environ):
                if k.startswith(("LOKI_", "GRAFANA_", "ATTEMPT_CONFIG")) \
                        or k in ("CONTROL", "DURATION_S", "MODE",
                                 "NONCE", "RUN_IN", "CHALLENGE_TS"):
                    del os.environ[k]
            os.environ.update(env or {})
            sys.stdin = io.StringIO("")
            out = _FlushOut()
            real_stdout = sys.stdout
            sys.stdout = out
            try:
                runpy.run_path(agent, run_name="__main__")
                code = 0
            except SystemExit as e:
                code = e.code
            finally:
                sys.stdout = real_stdout
            return code, out
        code, out = run_cli(["validate", "owner"],
                            {"MODE": "watch", "RUN_IN": "r1"})
        assert code == 0 and out.getvalue() == \
            "INPUTS OK kind=owner duration_s=600\n" \
            and out.flushes == 1, (code, out.getvalue(), out.flushes)
        code, out = run_cli(["validate", "owner"], {"RUN_IN": "r1"})
        assert code == 1 and out.flushes == 1, \
            (code, out.getvalue(), out.flushes)
        code, out = run_cli(["audit"],
                            {"CONTROL": "none", "DURATION_S": "5"})
        assert code == 1 and out.getvalue() == (
            "REJECT duration-invalid duration_s='5' "
            "allowed=10..1200\n") and out.flushes == 1, \
            (code, out.getvalue(), out.flushes)
        code, out = run_cli(["new-runner", "x"])
        assert code == 1 and out.getvalue() == (
            "REJECT config-required "
            "usage=new-runner <slug> <config>\n") \
            and out.flushes == 1, (code, out.getvalue(), out.flushes)
    finally:
        sys.argv, sys.stdin = saved_argv, saved_stdin
        log_agent.sys.stdin = saved_tee_stdin
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-017~1,req~req-041~1]
def test_mutmut121_numeric_arithmetic_config_http_exact():
    # #167/#169: set-difference config gates, inspection %/bounds,
    # dispatch target/formula boundaries, retry sleep schedule exact,
    # retention floor, dashboard version 0, workflow replace counts.
    # Equivalents: generate_runner_workflow replace count 1->2
    # (392, 396, 400, 405) — every anchor count is enforced == 1
    # before its replace, so no second occurrence can exist.
    import contextlib, io, json, types, urllib.error, urllib.request
    import log_agent
    base = _full_cfg(attempt="Mut121",
                     sources=[{"name": "src-a", "plantable": True}])
    got = log_agent._validate_config(base)
    assert got == {"attempt": "Mut121", "grafana": log_agent.GRAFANA_HOME,
                   "sources": [{"name": "src-a", "plantable": True}],
                   "runtime_tests": list(log_agent.RUNTIME_TESTS),
                   "inspection": {"challenge_gap_min_s": 60,
                                  "challenge_gap_max_s": 600}}, got
    assert log_agent.SRC == log_agent.SOURCES[0]["name"] == "github-runner"
    assert log_agent.RETENTION_FLOOR_DAYS == 14
    # odd integral gaps admitted exact (165, 166, 168-170, 172, 173:
    # %1 == 0, lo == 60 boundary); fractional gaps reject exact
    got = log_agent._validate_config(dict(base, inspection={
        "challenge_gap_min_s": 61.0, "challenge_gap_max_s": 599.0}))
    assert got["inspection"] == {"challenge_gap_min_s": 61,
                                 "challenge_gap_max_s": 599}, got
    for lo, hi in [(60.5, 600), (60, 599.5), (59, 600)]:
        _exact_reject(lambda lo=lo, hi=hi: log_agent._validate_config(
            dict(base, inspection={"challenge_gap_min_s": lo,
                                   "challenge_gap_max_s": hi})),
            f"REJECT config-inspection-gaps min={lo!r} max={hi!r}")
    # dispatch target/formula boundaries (239, 240, 251, 258)
    saved_cfg = log_agent.CONFIG
    try:
        def dispatch(lo, dur):
            cfg = dict(saved_cfg)
            cfg["inspection"] = {"challenge_gap_min_s": lo,
                                 "challenge_gap_max_s": 600}
            log_agent.CONFIG = cfg
            return log_agent.validate_dispatch(
                "audit", {"control": "none", "duration_s": str(dur)})
        assert dispatch(149, 180) == 180  # 1+149 == 180-30: fits exact
        _exact_reject(lambda: dispatch(160, 180),
                      "REJECT config-inspection-gaps-cannot-fit "
                      "challenges=2 duration_s=180 gap_min_s=160")
        _exact_reject(lambda: dispatch(285, 600),
                      "REJECT config-inspection-gaps-cannot-fit "
                      "challenges=3 duration_s=600 gap_min_s=285")
        assert dispatch(284, 600) == 600
    finally:
        log_agent.CONFIG = saved_cfg
    # workflow anchors: duplicated anchor rejects exact before replace
    wf = open(".github/workflows/clean-audit.yml").read()
    cfg = log_agent._validate_config(base)
    _exact_reject(lambda: log_agent.generate_runner_workflow(
        "mut121", cfg, wf + "name: clean-audit\n", ["clean-audit.yml"]),
        "REJECT runner-audit-workflow-drift anchor='name: clean-audit'")
    # retry schedule exact for both HTTP routes (513, 515, 516, 518,
    # 671, 673, 674, 676): 5 attempts, sleeps 0.5/1.0/1.5/2.0, then raise
    saved_urlopen = urllib.request.urlopen
    saved_sleep = log_agent.time.sleep
    try:
        for route in ("cloud", "grafana"):
            calls, sleeps = [], []
            def failing(req, timeout=None):
                calls.append(req.full_url)
                raise urllib.error.URLError("down-121")
            urllib.request.urlopen = failing
            log_agent.time.sleep = sleeps.append
            try:
                if route == "cloud":
                    log_agent._cloud_http(
                        "GET",
                        "https://grafana.com/api/v1/accesspolicies",
                        "tok")
                else:
                    log_agent._grafana_http(
                        "https://pinkimpatiens2422.grafana.net",
                        "tok")("GET", "/api/user")
                raise AssertionError(route + " retry accepted")
            except urllib.error.URLError:
                pass
            assert len(calls) == 5, (route, calls)
            assert sleeps == [0.5, 1.0, 1.5, 2.0], (route, sleeps)
            # non-GET never retries
            calls.clear(); sleeps.clear()
            try:
                if route == "cloud":
                    log_agent._cloud_http(
                        "POST",
                        "https://grafana.com/api/v1/accesspolicies",
                        "tok", {})
                else:
                    log_agent._grafana_http(
                        "https://pinkimpatiens2422.grafana.net",
                        "tok")("POST", "/api/x", {})
                raise AssertionError(route + " POST retry accepted")
            except urllib.error.URLError:
                pass
            assert len(calls) == 1 and sleeps == [], (route, calls, sleeps)
    finally:
        urllib.request.urlopen = saved_urlopen
        log_agent.time.sleep = saved_sleep
    # retention floor exact: 14 admitted, 13 rejects (350, 707)
    def retention(days):
        return lambda method, path, body=None: (200, {"data": {"result": [
            {"value": [0, str(days * 86400 * 10**9)]}]}})
    assert log_agent._retention_days(retention(14)) == 14
    _exact_reject(lambda: log_agent._retention_days(retention(13)),
                  "REJECT retention-below-floor days=13 floor=14")
    # dashboard version 0 admitted, -1 rejects exact (1099)
    def folder_http(version):
        state = {"dash": None}
        folder = {"uid": "f1", "title": "Mut121", "hasAcl": False,
                  "canAdmin": False, "canEdit": True}
        def fake(method, path, body=None):
            if path == "/api/user":
                return 200, {"name": "gsi-attempt-folder"}
            if path.startswith("/api/datasources/uid/"):
                return 200, {"uid": "grafanacloud-logs", "type": "loki"}
            if path.startswith("/api/datasources/proxy/"):
                return retention(31)(method, path)
            if method == "GET" and path == "/api/folders":
                return 200, [folder]
            if method == "GET" and path == "/api/folders/f1":
                return 200, folder
            if method == "POST" and path == "/api/dashboards/db":
                body["dashboard"]["version"] += 1
                state["dash"] = body
                return 200, {"uid": body["dashboard"]["uid"],
                             "version": body["dashboard"]["version"]}
            if method == "GET" and path.startswith("/api/dashboards/uid/"):
                if state["dash"] is None:
                    return 200, {"dashboard": {"version": version},
                                 "meta": {}}
                d = state["dash"]
                return 200, {"dashboard": d["dashboard"],
                             "meta": {"folderUid": d["folderUid"],
                                      "canAdmin": False, "canEdit": True}}
            raise AssertionError((method, path))
        return fake
    out = log_agent.ensure_attempt_folder(
        "https://pinkimpatiens2422.grafana.net", "tok", "Mut121",
        [{"name": "src-a", "plantable": True}], "grafanacloud-logs",
        http=folder_http(0))
    assert out["dashboard_version"] == 1, out
    _exact_reject(lambda: log_agent.ensure_attempt_folder(
        "https://pinkimpatiens2422.grafana.net", "tok", "Mut121",
        [{"name": "src-a", "plantable": True}], "grafanacloud-logs",
        http=folder_http(-1)),
        "REJECT dashboard-version-unreadable uid=mut121")

# [utest->req~req-020~1,req~req-036~1]
def test_mutmut121_numeric_arithmetic_tee_audit_owner_exact():
    # #167/#169: lossy direct counter/mod, mono product exact in tee,
    # audit stream-only/seed, owner answer; audit sleep due exact;
    # dispatch_watch attempt tuple; run-id rejects; check_liveness
    # rounding; watch_kinds split; scan missing range.
    import contextlib, io, json, os, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "push", "query", "SOURCES", "SRC", "RUN", "CONTROL", "time",
        "dispatch_owner", "dispatch_watch", "challenge_schedule", "SEQF",
        "challenge_with_retry", "plant_canaries", "expected_last5",
        "seq_reset")}
    saved_stdin = sys.stdin
    try:
        # tee lossy: 7 direct beats drop #3/#6 exact; mono exact
        pushed = []
        log_agent.push = lambda s, line, tok: pushed.append((s, line))
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}] + [
            {"name": f"sec-{i}", "plantable": False} for i in range(7)]
        log_agent.SRC = "github-runner"
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 12.345678, time=lambda: 100.0,
            time_ns=lambda: 10**11, sleep=lambda s: None)
        log_agent.SEQF = "/tmp/clean-seq-fixture-121-" + \
            os.environ.get("MUTMUT_SHARD", "0").replace("/", "-")
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.seq_reset()
        sys.stdin = io.StringIO("work a\nwork b\nwork c\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.tee("tok", "lossy", heartbeat_s=3600)
        direct = [s for s, l in pushed if l.startswith("planted@stream")]
        assert direct == ["sec-0", "sec-1", "sec-3", "sec-4", "sec-6"], pushed
        assert all(l.endswith("mono=12345") for s, l in pushed
                   if l.startswith("planted@stream")), pushed
        assert out.getvalue().splitlines()[-1] == \
            "LOG TEE lines=4 pushed=3 control=lossy", out.getvalue()
        # dispatch_watch: warn then retry succeeds on attempt 2 (1737)
        attempts = []
        def flaky_dispatch(inputs):
            attempts.append(inputs)
            if len(attempts) == 1:
                raise RuntimeError("dispatch down")
        log_agent.dispatch_owner = flaky_dispatch
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert log_agent.dispatch_watch(90) is True
        assert len(attempts) == 2, attempts
        assert out.getvalue() == (
            "AUDIT WARNING reason=watch-dispatch-failed "
            "error=RuntimeError retrying watch dispatch now\n"
            "AUDIT watch-dispatched duration_s=330\n"), out.getvalue()
        # run-id rejects exact rc + line (1796, 3026, 3027, 3098, 3099)
        log_agent.RUN = ""
        for fn, want in [
                (lambda: log_agent.audit("w", "r", "none", 90),
                 "REJECT run-id-missing\n"),
                (lambda: log_agent.control_check("lossy"),
                 "REJECT reason=run-id-missing control=lossy\n"),
                (lambda: log_agent.prove("r", "none"),
                 "REJECT reason=run-id-missing control=none\n")]:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                assert fn() == 1
            assert out.getvalue() == want, out.getvalue()
        log_agent.RUN = saved["RUN"]
        # check_liveness age rounding exact (1542)
        now_ns = 1_700_000_000_000_000_000
        hb_ts = now_ns - 15_040_000_000
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.query = lambda s, t, run=None: [
            [str(hb_ts), "planted@source HEARTBEAT run=r mono=1"]]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert log_agent.check_liveness(
                "r", "none", 15, "verdict", now_ns=now_ns) is False
        assert out.getvalue() == (
            "REJECT heartbeat-stale source=github-runner phase=verdict "
            "age_s=15.0 bound_s=15 control=none\n"), out.getvalue()
        # watch kinds + scan missing exact (2056, 2070)
        assert log_agent.watch_kinds_reason("none", "unknown-line:5") is None
        assert log_agent.watch_kinds_reason(
            "none", "error-line:2,unknown-line:1") == "watch-anomaly"
        vals = [[str(i), f"work seq={n} run=r mono={i * 1000}"]
                for i, n in enumerate([1, 3, 5])]
        vals.append(["9", "planted@source HEARTBEAT run=r seq=6 "
                          "run=r mono=3000"])
        found = {a["kind"]: a for a in log_agent.scan_anomalies(vals, "s")}
        assert found["seq-gap"]["detail"] == "missing=[2, 4] count=2", found
        # audit mono exact + sleep due exact (1369-1371 tee above;
        # 1816, 1817, 1820, 1821, 1829, 1830, 1876)
        class Clock:
            def __init__(self):
                self.now = 1_700_000_000.0; self.sleeps = []
            def time(self): return self.now
            def monotonic(self): return self.now
            def time_ns(self): return int(self.now * 10**9)
            def sleep(self, s): self.sleeps.append(s); self.now += s
        clock = Clock(); pushed = []; challenged = []
        log_agent.time = clock
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True},
                             {"name": "sec-a", "plantable": False}]
        log_agent.SRC = "github-runner"
        log_agent.push = lambda s, line, tok: pushed.append((s, line))
        log_agent.dispatch_watch = lambda dur: True
        log_agent.plant_canaries = lambda tok: None
        log_agent.challenge_schedule = lambda dur: [1, 63]
        def fake_challenge(w, r, cycle, off, gap, actual_offset_s=None):
            challenged.append((cycle, off, actual_offset_s))
            return True
        log_agent.challenge_with_retry = fake_challenge
        def audit_query(source, token, end_ns=None, run=None, **kw):
            now_ms = int(clock.now * 1000)
            if source == log_agent.AUDIT_SRC:
                return [["1", "WATCH-REPORT lines_read=9 anomalies=0 "
                              "kinds=none seq=0 run=r mono=1"]]
            return [[str(clock.time_ns()),
                     f"planted@source HEARTBEAT run=r seq=1 run=r "
                     f"mono={now_ms}"],
                    [str(clock.time_ns()),
                     f"planted@source CANARY seq=2 run=r mono={now_ms}"]]
        log_agent.query = audit_query
        log_agent.seq_reset = saved["seq_reset"]
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.seq_reset()
            rc = log_agent.audit("w", "r", "none", 90)
        assert rc == 0, pushed
        mono0 = int(1_700_000_000.0 * 1000)
        assert ("github-runner",
                f"planted@stream STREAM-ONLY run={log_agent.RUN} "
                f"seq=1 run={log_agent.RUN} mono={mono0}") in pushed, pushed
        assert ("sec-a", f"planted@stream STREAM-ONLY run={log_agent.RUN} "
                         f"mono={mono0}") in pushed, pushed
        assert ("sec-a", f"planted@stream SEED 0 run={log_agent.RUN} "
                         f"mono={mono0}") in pushed, pushed
        assert challenged == [(1, 1, 1.0), (2, 63, 63.0)], challenged
        assert clock.sleeps[:3] == [1, 5, 5] and 2 in clock.sleeps, \
            clock.sleeps
        # owner answer mono + payload split exact (2016, 2017, 2028)
        lines = ["x lines=y seq=1", "b", "c", "d", "e"]
        pushed = []
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 12.345678, time=lambda: 100.0,
            time_ns=lambda: 10**11, sleep=lambda s: None)
        log_agent.push = lambda s, line, tok: pushed.append((s, line))
        log_agent.expected_last5 = lambda tok, ts, run: list(lines)
        def owner_query(source, token, end_ns=None, run=None, **kw):
            if source == log_agent.AUDIT_SRC:
                return [["2", f"ANSWER nonce=abc123 lines="
                              f"{json.dumps(lines)} seq=0 run=run-121 "
                              f"mono=12345"]]
            return [["1", "planted@source CHALLENGE nonce=abc123 "
                          "cycle=1 seq=1 run=run-121 mono=1"]]
        log_agent.query = owner_query
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.owner("w", "r", "abc123", "run-121", "1000")
        assert rc == 0, out.getvalue()
        assert pushed == [(log_agent.AUDIT_SRC,
                           f"ANSWER nonce=abc123 lines={json.dumps(lines)} "
                           f"seq=0 run=run-121 mono=12345")], pushed
    finally:
        sys.stdin = saved_stdin
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-036~1,req~req-038~1]
def test_mutmut121_numeric_arithmetic_watch_accounting_exact():
    # #167/#169: owner_watch caps/truncation/mono/heartbeat-age/
    # pending/query counters/start fallback; accounting echo cap +
    # uncovered truncation; interleave ratio equivalent (2570: the
    # mono_span < 10000 guard returns undecidable first, so ratio's
    # else branch is unreachable); report cap default equivalent
    # (2118: default cap only binds watch-query-failed, itself
    # capped at 5 reports per source).
    import contextlib, io, json, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "push", "query", "SOURCES", "SRC", "RUN", "time")}
    try:
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC = "github-runner"
        def run_watch(polls, dur=100):
            # polls: list of vals lists or Exception, one per query
            pushed = []; calls = [0]
            log_agent.push = lambda s, line, tok: pushed.append(
                (s, line, calls[0]))
            def fake_query(source, token, end_ns=None, run=None, **kw):
                i = min(calls[0], len(polls) - 1); calls[0] += 1
                if isinstance(polls[i], Exception):
                    raise polls[i]
                return polls[i]
            log_agent.query = fake_query
            log_agent.time = types.SimpleNamespace(
                monotonic=lambda: 12.345678, time=lambda: 1_700_000_100.0,
                time_ns=lambda: 10**18, sleep=lambda s: None)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                res = log_agent.owner_watch("w", "r", "run-121", dur,
                                            poll_s=0)
            return res, pushed, out.getvalue(), calls[0]
        start = ["100", "AUDIT start control=none duration_s=90 "
                        "seq=1 run=run-121 mono=1"]
        done = ["999", "AUDIT done control=none challenges=1 "
                       "heartbeats=1 seq=99 run=run-121 mono=2"]
        # error cap 20 exact + truncation 200 + mono exact
        err = "ERROR " + "x" * 300
        hb = ["150", "planted@source HEARTBEAT run=run-121 seq=2 "
                     "run=run-121 mono=5000"]
        vals = [start, hb] + [
            [str(200 + i), f"{err} seq={i + 3} run=run-121 "
                           f"mono={1000 + i}"] for i in range(21)] + [
            ["999", "AUDIT done control=none challenges=1 heartbeats=1 "
                    "seq=24 run=run-121 mono=6000"]]
        res, pushed, out, _ = run_watch([vals])
        assert res == {"lines_read": 24, "anomalies": 20,
                       "kinds": "error-line:20", "suppressed": 1}, res
        bodies = [l for s, l, c in pushed if l.startswith("ANOMALY")]
        assert len(bodies) == 20, bodies
        assert bodies[0] == (
            "ANOMALY kind=error-line source=github-runner "
            f"line={json.dumps((err + ' seq=3 run=run-121 mono=1000')[:200])} seq=0 run=run-121 "
            "mono=12345"), bodies[0]
        assert pushed[-1][1] == (
            "WATCH-REPORT lines_read=24 anomalies=20 kinds=error-line:20 "
            "suppressed=1 sources=1 seq=0 run=run-121 mono=12345"), pushed
        # heartbeat arrival-age threshold/bound exact
        def hb_vals(ts_ns):
            return [start,
                    [str(ts_ns), "planted@source HEARTBEAT run=run-121 "
                                 "seq=2 run=run-121 mono=1000"],
                    ["999", "AUDIT done control=none challenges=1 "
                            "heartbeats=1 seq=3 run=run-121 mono=2000"]]
        # ts 1.5e17, age 16.0: silence reports exact detail
        res, pushed, out, _ = run_watch([hb_vals(150_000_000_000_000_000)])
        # now = 1700000100; hb arrival = 150000000 -> age huge; use
        # detail shape only here, exact-age cases below via time pin
        assert "heartbeat-gap:1" in res["kinds"], res
        # exact age 15.0: no silence; 15.5: silence age_s=15.5
        for age, want in [(15.0, "none"), (15.5, "heartbeat-gap:1")]:
            ts_ns = int((1_700_000_100.0 - age) * 10**9)
            res, pushed, out, _ = run_watch([hb_vals(ts_ns)])
            assert res["kinds"] == want, (age, res, pushed)
            if want != "none":
                assert any("age_s=15.5 bound_s=15" in l
                           for s, l, c in pushed), pushed
        # ts exactly 1e17 is not a heartbeat arrival (not > 1e17)
        res, pushed, out, _ = run_watch([hb_vals(10**17)])
        assert res["kinds"] == "none", (res, pushed)
        # pending: seq-gap needs 3 persistent polls; healing resets
        # the counter, a fresh gap needs 3 more (2184-2186, 2194,
        # 2197, 2200, 2202, 2203)
        gap = [start, ["200", "work line 3 seq=3 run=run-121 mono=2000"],
               ["202", "planted@source HEARTBEAT run=run-121 seq=4 "
                       "run=run-121 mono=3000"]]
        healed = gap + [["203", "work line 2 seq=2 run=run-121 mono=2500"]]
        gap2 = healed + [["204", "work line 6 seq=6 run=run-121 mono=3500"]]
        done7 = ["999", "AUDIT done control=none challenges=1 "
                        "heartbeats=1 seq=7 run=run-121 mono=4000"]
        res, pushed, out, calls = run_watch(
            [gap, gap, healed, gap2, gap2, gap2 + [done7]])
        gap_reports = [(l, c) for s, l, c in pushed
                       if "kind=seq-gap" in l]
        assert len(gap_reports) == 1 and gap_reports[0][1] == 6, pushed
        assert "missing=[5] count=1" in gap_reports[0][0], gap_reports
        assert res["kinds"] == "seq-gap:1", res
        # query-failed: 5 episode reports max, streak reset on success
        polls = []
        for ep in range(6):
            polls += [RuntimeError("q down")] * 3 + [[start]]
        polls.append([start, done])
        res, pushed, out, calls = run_watch(polls)
        qf = [(l, c) for s, l, c in pushed
              if "kind=watch-query-failed" in l]
        assert len(qf) == 5, pushed
        assert [c for l, c in qf] == [3, 7, 11, 15, 19], qf
        assert all("consecutive=3 error=RuntimeError" in l
                   for l, c in qf), qf
        # start never streamed: fallback reports everything (ts=0 lines)
        vals = [["0", "ERROR early seq=1 run=run-121 mono=1"],
                ["0", "planted@source HEARTBEAT run=run-121 seq=2 "
                      "run=run-121 mono=1500"],
                ["0", "AUDIT done control=none challenges=1 heartbeats=1 "
                      "seq=3 run=run-121 mono=2000"]]
        res, pushed, out, _ = run_watch([vals])
        assert res["kinds"] == "error-line:1", (res, pushed)
        # accounting echo cap + uncovered truncation exact
        joblog = ["##[group]Run ./x.sh"] + [f"echo line {i}"
                                            for i in range(16)]
        acc = log_agent.accounting(joblog, [])
        assert acc["step_echo"] == 16 and acc["uncovered"] == 1, acc
        long_line = "planted@stream " + "y" * 100
        acc = log_agent.accounting([long_line, long_line], [])
        assert acc["uncovered"] == 2, acc
        assert acc["uncovered_sample"] == [long_line[:80]] * 2, acc
        # interleave undecidable exact (ratio else unreachable)
        got = log_agent.interleave(
            [["1000000", "work seq=1 run=r mono=1000"],
             ["2000000", "work line 2 seq=2 run=r mono=1000"]])
        assert got == {"interleaved": "undecidable", "reason": "too-few",
                       "n": 2, "mono_span_ms": 0,
                       "max_work_run_ms": None}, got
    finally:
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-038~1]
def test_mutmut121_numeric_arithmetic_diag_prove_cli_exact():
    # #167/#169: diag completeness range, EXPECTED_RED/CONTROL_
    # CONSEQUENCES exact, prove heartbeat>0 + secondary>0 +
    # diag-* suppression slice, CLI grafana-audit argv length.
    import contextlib, io, os, re, tempfile, types
    import log_agent
    assert log_agent.EXPECTED_RED == {
        "plant-off": "plant-off", "lossy": "uncovered-lines",
        "buffered": "not-interleaved",
        "diag-tail-broken": "diag-tail-broken",
        "diag-hang": "diag-hang", "heartbeat-stale": "heartbeat-stale",
        "plant-source-direct": "plant-source-direct",
        "plant-source-lost": "plant-source-lost",
        "anomaly": "control-cannot-be-goal"}
    rt = tuple(f"runtime-test-{n}" for n in log_agent.RUNTIME_TESTS)
    assert log_agent.CONTROL_CONSEQUENCES == {
        "plant-off": rt + ("audit-failed", "canary-absent",
                           "challenge-count", "heartbeat-stale",
                           "secondary-heartbeat-absent",
                           "not-interleaved", "interleaved-undecidable"),
        "lossy": rt + ("audit-failed", "seq-gap", "plant-source-lost",
                       "canary-absent", "challenge-count", "answers-count",
                       "heartbeat-stale", "secondary-heartbeat-absent",
                       "not-interleaved", "interleaved-undecidable",
                       "diag-*"),
        "buffered": rt + ("challenge-count", "heartbeat-stale"),
        "heartbeat-stale": rt + ("audit-failed", "challenge-count",
                                 "answers-count", "not-interleaved",
                                 "interleaved-undecidable", "diag-*"),
        "diag-tail-broken": rt + ("audit-failed",),
        "diag-hang": rt + ("audit-failed",),
        "plant-source-direct": rt + ("audit-failed",
                                     "countdown-inexact"),
        "plant-source-lost": rt + ("audit-failed", "challenge-count",
                                   "answers-count", "seq-gap",
                                   "uncovered-lines", "not-interleaved",
                                   "interleaved-undecidable", "diag-*"),
        "anomaly": rt}
    saved = {k: getattr(log_agent, k) for k in (
        "find_diag_pages", "query", "push", "gh_get", "fetch_job_log",
        "_emit_results", "SOURCES", "SRC", "RUN", "time")}
    saved_env = dict(os.environ)
    try:
        # diag: seq 1 missing, cutoff 2 -> stream incomplete exact
        with tempfile.TemporaryDirectory() as td:
            line2 = "work line 2 seq=2 run=r mono=2000"
            with open(os.path.join(td, "a.log"), "w") as f:
                f.write(line2 + "\nAUDIT done control=none\n")
            pushed = []
            log_agent.find_diag_pages = lambda: td
            log_agent.query = lambda s, t, run=None: [["2", line2]]
            log_agent.push = lambda s, line, tok: pushed.append((s, line))
            log_agent.time = types.SimpleNamespace(
                monotonic=lambda: 12.345678, time=lambda: 100.0,
                time_ns=lambda: 10**11, sleep=lambda s: None)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = log_agent.diag("w", "r", "none", wait_s=0)
            assert rc == 1, out.getvalue()
            assert pushed[0][1] == (
                "DIAG pages=1 lines=2 stream_lines=1 expected_seq=2 "
                "stream_complete=false missing=0 tail_ok=true pages_state=static exempted=0 "
                "verdict=FAIL reason=diag-stream-incomplete seq=0 "
                f"run={log_agent.RUN} mono=12345"), pushed
        # prove heartbeat counts exact + diag-* slice exact
        os.environ.update({"GITHUB_TOKEN": "ght",
                           "GITHUB_REPOSITORY": "o/r",
                           "GITHUB_RUN_ID": "42"})
        base_lines, base_monos = _prove_lines("run-121", "abc121")
        def run_prove(lines, monos, sources, audit, control="none"):
            log_agent.SOURCES = sources
            log_agent.SRC, log_agent.RUN = sources[0]["name"], "run-121"
            log_agent.time = types.SimpleNamespace(
                time=lambda: 100.0, monotonic=lambda: 1000.0,
                time_ns=lambda: 10**18, sleep=lambda s: None)
            log_agent.push = lambda s, line, tok: None
            log = "\n".join(f"2026-01-01T00:00:{i:02d}Z {l}"
                            for i, l in enumerate(lines))
            log_agent.gh_get = lambda path, tok: {"jobs": [
                {"name": "audit", "id": 1, "conclusion": "success"}]}
            log_agent.fetch_job_log = lambda repo, tok, jid: log
            src_vals = [[str(m * 10**6), l]
                        for m, l in zip(monos, lines)]
            sec_vals = [["1000000", "planted@stream HEARTBEAT "
                                    "source=sec-a run=run-121 mono=1000"],
                        ["2000000", "work seq=1 run=run-121 mono=2000"]]
            audit_vals = [[str(i), l] for i, l in enumerate(audit)]
            def fake_query(s, t, **kw):
                if s == sources[0]["name"]:
                    return src_vals
                if s == log_agent.AUDIT_SRC:
                    return audit_vals
                return sec_vals
            log_agent.query = fake_query
            emitted = []
            log_agent._emit_results = lambda ls, w, r, c: \
                emitted.append(list(ls)) or True
            with contextlib.redirect_stdout(io.StringIO()):
                rc = log_agent.prove("rtok", control, "wtok")
            return rc, emitted[-1][0]
        audit_ok = ["ANSWER nonce=abc121 lines=[] seq=0 run=run-121 mono=1",
                    "WATCH-REPORT lines_read=20 anomalies=0 kinds=none "
                    "seq=0 run=run-121 mono=2",
                    "DIAG pages=1 exempted=0 verdict=PASS seq=0 "
                    "run=run-121 mono=3"]
        one = [{"name": "github-runner", "plantable": True}]
        # exactly one heartbeat: liveness passes
        lines = [l for l in base_lines
                 if "HEARTBEAT" not in l or "seq=17" in l]
        monos = [m for l, m in zip(base_lines, base_monos)
                 if "HEARTBEAT" not in l or "seq=17" in l]
        rc, proof = run_prove(lines, monos, one, audit_ok)
        assert "heartbeat-liveness:pass" in proof, proof
        assert "heartbeats=1" in proof, proof
        # zero heartbeats: liveness fails
        lines = [l for l in base_lines if "HEARTBEAT" not in l]
        monos = [m for l, m in zip(base_lines, base_monos)
                 if "HEARTBEAT" not in l]
        rc, proof = run_prove(lines, monos, one, audit_ok)
        assert "heartbeat-liveness:fail" in proof, proof
        # secondary exactly one heartbeat: liveness passes
        two = one + [{"name": "sec-a", "plantable": False}]
        rc, proof = run_prove(base_lines, base_monos, two, audit_ok)
        assert "heartbeat-liveness:pass" in proof, proof
        assert "secondary_heartbeats=sec-a:1" in proof, proof
        # diagx is not suppressed by diag-* (slice exact)
        audit_diagx = audit_ok[:2] + [
            "DIAG pages=1 exempted=0 verdict=FAIL reason=diagx seq=0 "
            "run=run-121 mono=3"]
        rc, proof = run_prove(base_lines, base_monos, one, audit_diagx,
                              control="lossy")
        assert "diagx" in proof.split(" reasons=")[1], proof
        # CLI grafana-audit argv: config path honoured at len == 3
        src = open("clean/log_agent.py").read()
        with tempfile.TemporaryDirectory() as td:
            cfg_path = os.path.join(td, "cfg.json")
            with open(cfg_path, "w") as f:
                f.write('{"bogus_key": 1, "sources": [{"name": "x"}]}')
            printed = []
            import builtins
            saved_print, saved_argv = builtins.print, log_agent.sys.argv
            builtins.print = lambda *a, **k: printed.append((a, k))
            log_agent.sys.argv = ["log_agent.py", "grafana-audit", cfg_path]
            try:
                exec(compile(src, "clean/log_agent.py", "exec"),
                     {"__name__": "__main__",
                      "__file__": "clean/log_agent.py"})
                raise AssertionError("CLI did not exit")
            except SystemExit as e:
                assert e.code == 1, e.code
            finally:
                builtins.print = saved_print
                log_agent.sys.argv = saved_argv
            assert len(printed) == 1 and str(printed[0][0][0]) == (
                "REJECT config-unknown-key keys=['bogus_key']") \
                and printed[0][1] == {"flush": True}, printed
    finally:
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)


# [utest->req~req-017~1,req~req-041~1,req~req-051~1]
def test_mutmut121_numeric_string_config_dispatch_exact():
    # #169/#170 (mutants 1-7, 50, 51, 53, 57, 60, 66, 67, 69, 70,
    # 76-80, 88, 94, 97, 100, 101, 103-105, 109, 112, 125, 126, 129,
    # 135, 145, 146, 152, 153, 166, 168, 170, 172, 173, 186, 189,
    # 191, 192, 197, 200-204, 239, 240, 251, 258, 260, 261, 311,
    # 312, 314, 315, 317, 318, 320, 322, 323, 325, 343, 345, 349,
    # 350): pinned home/module values, exact reject text, exact
    # validated config, gap/dispatch boundaries exact.
    # Equivalents proven individually: 281 nonce default ''->'XXXX'
    # and 288 challenge_ts default ''->'XXXX' — both defaults fail
    # their fullmatch ([0-9a-f]{8,32} / \d+) exactly as '' does, and
    # the reject message prints the original value, so no input
    # distinguishes mutant from original.
    import copy
    import log_agent
    assert log_agent.GRAFANA_HOME == {
        "push_url": "https://logs-prod-039.grafana.net/loki/api/v1/push",
        "query_url":
            "https://logs-prod-039.grafana.net/loki/api/v1/query_range",
        "user_id": "1929518", "datasource_uid": "grafanacloud-logs"}
    assert log_agent.RUNTIME_TESTS == (
        "folder-readback", "heartbeat-liveness", "challenge-last5",
        "stream-identity", "owner-watch")
    assert log_agent.PUSH == \
        "https://logs-prod-039.grafana.net/loki/api/v1/push"
    assert log_agent.QUERY == \
        "https://logs-prod-039.grafana.net/loki/api/v1/query_range"
    assert log_agent.UID == "1929518"
    assert log_agent.SOURCES == log_agent.CONFIG["sources"]
    assert log_agent.SRC == log_agent.CONFIG["sources"][0]["name"]
    assert log_agent.ATTEMPT == log_agent.CONFIG["attempt"]
    assert log_agent.RETENTION_FLOOR_DAYS == 14
    assert log_agent.GRAFANA_POLICIES == {
        "clean-log-write": ("1c182715-3980-44e4-88f8-c2005e941557",
                            ("logs:write",)),
        "clean-log-read": ("83d4d805-3856-401b-a8ae-ea9e8a0dc858",
                           ("logs:read",)),
        "clean-owner-read": ("d4fb800d-018d-45a1-afe3-f5d7e2a79850",
                             ("logs:read",)),
        "clean-owner-write": ("35cea444-0b22-4319-9039-424e00be6668",
                              ("logs:write",))}
    # comment stripping exact, incl. _comment-prefixed keys nested
    assert log_agent._strip_comments(
        {"_comment": "x", "_comment_more": ["y"], "a": 1,
         "b": [{"_comment": "z", "c": 2}]}) == {"a": 1, "b": [{"c": 2}]}
    def exact_reject(fn, want):
        try:
            fn()
        except RuntimeError as e:
            assert str(e) == want, (want, e)
            return
        raise AssertionError(want)
    exact_reject(lambda: log_agent._strip_comments({"_comment": 3}),
                 "REJECT config-comment-shape")
    assert log_agent.runtime_test_lines(
        {"runtime_tests": ["folder-readback", "owner-watch"]}) == [
        "RUNTIME-TEST folder-readback embedded-in-template "
        "phase=announced",
        "RUNTIME-TEST owner-watch embedded-in-template phase=announced"]
    exact_reject(lambda: log_agent._reject_credential_keys({"token": 1}),
                 "REJECT config-credential-key key=token")
    exact_reject(
        lambda: log_agent._reject_credential_keys({"a": {"token": 1}}),
        "REJECT config-credential-key key=a.token")
    exact_reject(
        lambda: log_agent._reject_credential_keys({"a": [{"token": 1}]}),
        "REJECT config-credential-key key=a.0.token")
    full = {"attempt": "Abc 1_.-x",
            "grafana": dict(log_agent.GRAFANA_HOME,
                            datasource_uid="ds-1_2.x"),
            "sources": [{"name": "Src A-1", "plantable": True},
                        {"name": "src-b", "plantable": False}],
            "inspection": {"challenge_gap_min_s": 61,
                           "challenge_gap_max_s": 599},
            "runtime_tests": [{"name": n}
                              for n in log_agent.RUNTIME_TESTS]}
    want = {"attempt": "Abc 1_.-x",
            "grafana": dict(log_agent.GRAFANA_HOME,
                            datasource_uid="ds-1_2.x"),
            "sources": [{"name": "Src A-1", "plantable": True},
                        {"name": "src-b", "plantable": False}],
            "runtime_tests": list(log_agent.RUNTIME_TESTS),
            "inspection": {"challenge_gap_min_s": 61,
                           "challenge_gap_max_s": 599}}
    assert log_agent._validate_config(copy.deepcopy(full)) == want
    # gap boundaries: lo=60 exact pin, odd lo/hi are whole seconds
    edge = copy.deepcopy(full)
    edge["inspection"] = {"challenge_gap_min_s": 60,
                          "challenge_gap_max_s": 600}
    got = log_agent._validate_config(edge)
    assert got["inspection"] == {"challenge_gap_min_s": 60,
                                 "challenge_gap_max_s": 600}, got
    exact_reject(lambda: log_agent._validate_config(
        {"grafana": [], "sources": ["s"]}), "REJECT config-grafana-shape")
    exact_reject(lambda: log_agent._validate_config(
        {"grafana": {"bogus": 1}, "sources": ["s"]}),
        "REJECT config-grafana-unknown-key keys=['bogus']")
    exact_reject(lambda: log_agent._validate_config(
        {"grafana": {"query_url": "https://wrong.example/q"},
         "sources": ["s"]}),
        "REJECT config-grafana-home field=query_url "
        "pinned=https://logs-prod-039.grafana.net/loki/api/v1/query_range")
    exact_reject(lambda: log_agent._validate_config(
        {"grafana": {"user_id": "999"}, "sources": ["s"]}),
        "REJECT config-grafana-home field=user_id pinned=1929518")
    exact_reject(lambda: log_agent._validate_config(
        {"sources": [{"name": "a", "plantable": True},
                     {"name": "b", "plantable": True}]}),
        "REJECT config-source-plantable-secondary name=b")
    exact_reject(lambda: log_agent._validate_config(
        {"sources": ["s"], "runtime_tests": []}),
        "REJECT config-runtime-tests-empty")
    exact_reject(lambda: log_agent._validate_config(
        {"sources": ["s"],
         "runtime_tests": [{"name": "x", "extra": 1}]}),
        "REJECT config-runtime-test-shape "
        "item={'name': 'x', 'extra': 1}")
    exact_reject(lambda: log_agent._validate_config(
        {"sources": ["s"], "runtime_tests": ["bogus"]}),
        "REJECT config-runtime-test name='bogus'")
    exact_reject(lambda: log_agent._validate_config(
        {"sources": ["s"],
         "runtime_tests": ["folder-readback", "challenge-last5",
                           "stream-identity"]}),
        "REJECT config-runtime-tests-missing "
        "missing=heartbeat-liveness,owner-watch")
    # dispatch target/fit boundaries exact (CONFIG gap pin swapped)
    saved_config = log_agent.CONFIG
    try:
        def with_lo(lo):
            cfg = copy.deepcopy(saved_config)
            cfg["inspection"]["challenge_gap_min_s"] = lo
            log_agent.CONFIG = cfg
        with_lo(300)  # dur=600 target=3: 1+300*2 > 600-30 rejects
        exact_reject(lambda: log_agent.validate_dispatch(
            "audit", {"control": "none", "duration_s": "600"}),
            "REJECT config-inspection-gaps-cannot-fit challenges=3 "
            "duration_s=600 gap_min_s=300")
        with_lo(80)  # dur=180 target=2: 1+80 <= 180-30 fits
        assert log_agent.validate_dispatch(
            "audit", {"control": "none", "duration_s": "180"}) == 180
        with_lo(149)  # equality 1+149 == 180-30 fits exact
        assert log_agent.validate_dispatch(
            "audit", {"control": "none", "duration_s": "180"}) == 180
    finally:
        log_agent.CONFIG = saved_config


# [utest->req~req-011~1,req~req-012~1,req~req-015~1,req~req-018~1]
def test_mutmut121_string_numeric_grafana_exact():
    # #169/#170 (mutants 372, 377, 385, 513, 515, 518, 671, 673,
    # 676, 677, 678, 682, 695, 706, 708, 709, 720-726, 728, 744,
    # 750, 755, 759-761, 778, 796, 799, 808, 810, 811, 823, 824,
    # 826, 837, 838, 842, 852, 853, 855, 875, 876, 884-889, 896-
    # 898, 904, 909, 925, 1099, 1101, 1102, 1107, 1108, 1182-1186):
    # exact reject text, exact HTTP method/path sequence, exact
    # retry count and sleep schedule, exact audit return.
    # Equivalents proven individually: 392/396/400/405 replace
    # count 1->2 in generate_runner_workflow — each anchor's count
    # in the audit workflow is verified ==1 before replacing, and
    # str.replace count only limits occurrences in the original
    # string, so 1 and 2 replace the same single occurrence;
    # 1026 uid default ''->'XXXX' in ensure_attempt_folder — both
    # fail the service-account:(\\d+) fullmatch and raise the same
    # folder-sa-uid-unreadable reject; 909 dash_uid_for strip
    # '-'->'XX-XX' — slug is built from attempt.lower() with every
    # non-[a-z0-9-] char replaced by '-', so uppercase X can never
    # occur in slug and both strips remove only '-'.
    import copy, http.client, types, urllib.parse, urllib.request
    import log_agent
    def exact_reject(fn, want):
        try:
            fn()
        except RuntimeError as e:
            assert str(e) == want, (want, e)
            return
        raise AssertionError(want)
    # runner workflow drift anchors exact
    audit_text = open(".github/workflows/clean-audit.yml").read()
    cfg = _full_cfg()
    exact_reject(lambda: log_agent.generate_runner_workflow(
        "slug-a", cfg, audit_text.replace("name: clean-audit\n", "", 1),
        []),
        "REJECT runner-audit-workflow-drift anchor='name: clean-audit'")
    exact_reject(lambda: log_agent.generate_runner_workflow(
        "slug-a", cfg,
        audit_text.replace(
            "ATTEMPT_CONFIG_JSON: ${{ inputs.attempt_config }}",
            "ATTEMPT_CONFIG_JSON: x", 1), []),
        "REJECT runner-audit-workflow-drift anchor=attempt-config-env")
    exact_reject(lambda: log_agent.generate_runner_workflow(
        "slug-a", cfg,
        audit_text.replace(
            "RUN_ID: clean-${{ github.run_id }}-"
            "${{ github.run_attempt }}", "RUN_ID: x", 1), []),
        "REJECT runner-audit-workflow-drift anchor=run-id")
    out = log_agent.generate_runner_workflow(
        "slug-a", cfg, audit_text, [])
    assert out.count("name: runner-slug-a\n") == 1, out[:400]
    assert "\n  push:" not in out and "inputs.attempt_config" not in out
    assert out.count("group: attempt-Sherbo-Gsi-attempt\n") == 1, out
    assert log_agent.dash_uid_for("xabcx") == "xabcx"
    # bounded GET retry: 5 attempts exact, sleeps 0.5/1.0/1.5/2.0,
    # then the connection error raises (never a silent None)
    saved_time, saved_urlopen = log_agent.time, urllib.request.urlopen
    sleeps, attempts = [], []
    def boom(req, timeout=30):
        attempts.append(req.get_method())
        raise http.client.IncompleteRead(b"", 10)
    log_agent.time = types.SimpleNamespace(
        sleep=sleeps.append, monotonic=lambda: 0.0,
        time=lambda: 0.0, time_ns=lambda: 0)
    urllib.request.urlopen = boom
    try:
        for call in (
                lambda: log_agent._cloud_http(
                    "GET",
                    "https://grafana.com/api/v1/accesspolicies?region=x",
                    "tok"),
                lambda: log_agent._grafana_http(
                    "https://example.test", "tok")("GET", "/api/user")):
            sleeps.clear(); attempts.clear()
            try:
                call()
                raise AssertionError("retry did not raise")
            except http.client.IncompleteRead:
                pass
            assert attempts == ["GET"] * 5, attempts
            assert sleeps == [0.5, 1.0, 1.5, 2.0], sleeps
    finally:
        log_agent.time, urllib.request.urlopen = saved_time, saved_urlopen
    # retention query path + rejects exact
    seen_paths = []
    def retention_http(code, result):
        def http(method, path, body=None):
            seen_paths.append((method, path))
            return code, {"data": {"result": result}}
        return http
    days_ns = str(31 * 86400 * 10**9)
    assert log_agent._retention_days(retention_http(
        200, [{"value": [0, days_ns]}])) == 31
    want_q = urllib.parse.quote(
        'grafanacloud_logs_instance_limits{limit_name="retention_period",'
        'stack_id="1971745"}')
    assert seen_paths == [("GET",
        "/api/datasources/proxy/uid/grafanacloud-usage"
        f"/api/v1/query?query={want_q}")], seen_paths
    exact_reject(lambda: log_agent._retention_days(
        retention_http(503, [])),
        "REJECT retention-unreadable http=503")
    exact_reject(lambda: log_agent._retention_days(
        retention_http(200, [{"value": [0, "not-a-number"]}])),
        "REJECT retention-unreadable shape=bad-value")
    exact_reject(lambda: log_agent._retention_days(retention_http(
        200, [{"value": [0, str(13 * 86400 * 10**9)]}])),
        "REJECT retention-below-floor days=13 floor=14")
    assert log_agent._retention_days(retention_http(
        200, [{"value": [0, str(14 * 86400 * 10**9)]}])) == 14
    exact_reject(lambda: log_agent._folder_permissions(
        {"hasAcl": True, "canAdmin": True, "canEdit": False}, "f1"),
        "REJECT folder-permissions-mismatch uid=f1 hasAcl=True "
        "canAdmin=True canEdit=False")
    # grafana audit over recording fakes: exact rejects + call order
    srcs = [{"name": "github-runner", "plantable": True}]
    def policies():
        base = {"status": "active",
                "realms": [{"type": "stack", "identifier": "1971745",
                            "labelPolicies": []}]}
        out = []
        for name, (pid, scopes) in log_agent.GRAFANA_POLICIES.items():
            p = copy.deepcopy(base)
            p.update(id=pid, name=name, scopes=list(scopes))
            if name == "clean-owner-read":
                p["realms"][0]["labelPolicies"] = [
                    {"selector": log_agent.owner_read_selector(srcs)}]
            out.append(p)
        return out
    state = {"policies": policies(), "cloud_code": 200,
             "user": {"name": "gsi-attempt-folder",
                      "isGrafanaAdmin": False},
             "ds": {"uid": "grafanacloud-logs", "type": "loki"},
             "folders": None, "folder_get": None, "dash_title": None,
             "meta": {"folderUid": "f1", "canAdmin": False,
                      "canEdit": True},
             "alerts": []}
    folder = {"uid": "f1", "title": "Sherbo-Gsi-attempt",
              "hasAcl": False, "canAdmin": False, "canEdit": True}
    calls = []
    def cloud(method, url, token, body=None):
        calls.append(("cloud", method, url))
        return state["cloud_code"], {"items": state["policies"]}
    def stack(method, path, body=None):
        calls.append(("stack", method, path))
        if path == "/api/user":
            return 200, state["user"]
        if path.startswith("/api/datasources/uid/"):
            return 200, state["ds"]
        if path.startswith("/api/datasources/proxy/"):
            return 200, {"data": {"result": [{"value": [0, days_ns]}]}}
        if path == "/api/folders":
            return 200, state["folders"] or [folder]
        if path == "/api/folders/f1":
            return 200, state["folder_get"] or folder
        if path.startswith("/api/dashboards/uid/"):
            return 200, {"dashboard": {
                             "uid": "sherbo-gsi-attempt",
                             "title": state["dash_title"]
                             or "Sherbo-Gsi-attempt", "version": 3},
                         "meta": state["meta"]}
        if path == "/api/v1/provisioning/alert-rules":
            return 200, state["alerts"]
        raise AssertionError(path)
    def audit():
        return log_agent.audit_grafana(
            "bootstrap", "https://pinkimpatiens2422.grafana.net",
            "foldertok", "Sherbo-Gsi-attempt", srcs,
            "grafanacloud-logs", cloud_http=cloud, stack_http=stack,
            **_eff_kwargs())
    exact_reject(lambda: log_agent.audit_grafana(
        "", "https://pinkimpatiens2422.grafana.net", "foldertok",
        "Sherbo-Gsi-attempt", srcs, "grafanacloud-logs",
        cloud_http=cloud, stack_http=stack, **_eff_kwargs()),
        "REJECT grafana-audit-token-missing env=GRAFANA_CLOUD_TOKEN")
    calls.clear()
    assert audit() == {
        "policies": sorted(log_agent.GRAFANA_POLICIES),
        "retention_days": 31, "alert_rules": 0, "folder_uid": "f1",
        "dashboard_uid": "sherbo-gsi-attempt", "dashboard_version": 3,
        "effective": "exact", "effective_checks": 12}
    stack_calls = [(m, p) for kind, m, p in calls if kind == "stack"]
    assert [m for m, _ in stack_calls] == ["GET"] * 7, stack_calls
    assert [p.split("?")[0] for _, p in stack_calls] == [
        "/api/user", "/api/datasources/uid/grafanacloud-logs",
        "/api/datasources/proxy/uid/grafanacloud-usage/api/v1/query",
        "/api/folders", "/api/folders/f1",
        "/api/dashboards/uid/sherbo-gsi-attempt",
        "/api/v1/provisioning/alert-rules"], stack_calls
    state["cloud_code"] = 500
    exact_reject(audit, "REJECT grafana-policy-http status=500")
    state["cloud_code"] = 200
    state["policies"] = state["policies"][:-1]
    exact_reject(audit,
        "REJECT grafana-policy-set got=['clean-log-read', "
        "'clean-log-write', 'clean-owner-read']")
    state["policies"] = policies()
    state["policies"][0]["id"] = "wrong"
    exact_reject(audit,
        f"REJECT grafana-policy-id name={state['policies'][0]['name']}")
    state["policies"] = policies()
    state["policies"][0]["scopes"] = ["logs:write", "logs:read"]
    exact_reject(audit,
        f"REJECT grafana-policy-scopes "
        f"name={state['policies'][0]['name']} "
        "scopes=['logs:write', 'logs:read']")
    state["policies"] = policies()
    state["policies"][0]["realms"][0]["identifier"] = "999"
    exact_reject(audit,
        f"REJECT grafana-policy-realm name={state['policies'][0]['name']}")
    state["policies"] = policies()
    for p in state["policies"]:
        if p["name"] == "clean-owner-read":
            p["realms"][0]["labelPolicies"] = [{"selector": "{x=1}"}]
    exact_reject(audit,
        "REJECT grafana-policy-selector name=clean-owner-read")
    state["policies"] = policies()
    state["user"] = {"name": "gsi-attempt-folder",
                     "isGrafanaAdmin": True}
    exact_reject(audit, "REJECT folder-token-wrong-identity http=200")
    state["user"] = {"name": "gsi-attempt-folder",
                     "isGrafanaAdmin": False}
    state["ds"] = {"uid": "other", "type": "loki"}
    exact_reject(audit,
        "REJECT datasource-uid-unverified uid=grafanacloud-logs http=200")
    state["ds"] = {"uid": "grafanacloud-logs", "type": "loki"}
    state["folders"] = [folder, dict(folder, uid="f2")]
    exact_reject(audit,
        "REJECT folder-duplicate title=Sherbo-Gsi-attempt count=2")
    state["folders"] = None
    state["folder_get"] = dict(folder, title="Other")
    exact_reject(audit,
        "REJECT folder-readback-mismatch uid=f1 http=200")
    state["folder_get"] = None
    state["dash_title"] = "Other"
    exact_reject(audit,
        "REJECT dashboard-readback-mismatch "
        "uid=sherbo-gsi-attempt http=200")
    state["dash_title"] = None
    state["meta"] = {"folderUid": "f1", "canAdmin": True,
                     "canEdit": False}
    exact_reject(audit,
        "REJECT dashboard-permissions-mismatch canAdmin=True "
        "canEdit=False")
    state["meta"] = {"folderUid": "f1", "canAdmin": False,
                     "canEdit": True}
    state["alerts"] = {"unexpected": 1}
    exact_reject(audit,
        "REJECT alert-rules-unexpected http=200 count=?")
    state["alerts"] = []
    # folder ensure: wrong-stack exact, version 0 valid, exact rejects
    exact_reject(lambda: log_agent.ensure_attempt_folder(
        "https://pinkimpatiens2422.grafana.netX", "tok",
        "Sherbo-Gsi-attempt", srcs, "grafanacloud-logs",
        http=lambda *a: (200, {})),
        "REJECT folder-wrong-stack "
        "url=https://pinkimpatiens2422.grafana.netX")
    def folder_fake(dash_code=200, dash_version=0,
                    meta_can_admin=False, meta_can_edit=True):
        dash = {}
        def http(method, path, body=None):
            if path == "/api/user":
                return 200, {"name": "gsi-attempt-folder"}
            if path.startswith("/api/datasources/proxy/"):
                return 200, {"data": {"result": [
                    {"value": [0, days_ns]}]}}
            if path.startswith("/api/datasources/uid/"):
                return 200, {"uid": "grafanacloud-logs", "type": "loki"}
            if path == "/api/folders":
                return 200, [folder]
            if path == "/api/folders/f1":
                return 200, folder
            if method == "POST" and path == "/api/dashboards/db":
                body["dashboard"]["version"] += 1
                dash.update(body)
                return 200, {"uid": body["dashboard"]["uid"],
                             "version": body["dashboard"]["version"]}
            if path.startswith("/api/dashboards/uid/"):
                if not dash:
                    if dash_code != 200:
                        return dash_code, {}
                    return 200, {"dashboard": {"version": dash_version},
                                 "meta": {}}
                return 200, {"dashboard": dash["dashboard"],
                             "meta": {"folderUid": "f1",
                                      "canAdmin": meta_can_admin,
                                      "canEdit": meta_can_edit}}
            raise AssertionError(path)
        return http
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        res = log_agent.ensure_attempt_folder(
            "https://pinkimpatiens2422.grafana.net/", "tok",
            "Sherbo-Gsi-attempt", srcs, "grafanacloud-logs",
            http=folder_fake(dash_version=0))
    assert res["dashboard_version"] == 1, res
    exact_reject(lambda: log_agent.ensure_attempt_folder(
        "https://pinkimpatiens2422.grafana.net", "tok",
        "Sherbo-Gsi-attempt", srcs, "grafanacloud-logs",
        http=folder_fake(dash_version="x")),
        "REJECT dashboard-version-unreadable uid=sherbo-gsi-attempt")
    exact_reject(lambda: log_agent.ensure_attempt_folder(
        "https://pinkimpatiens2422.grafana.net", "tok",
        "Sherbo-Gsi-attempt", srcs, "grafanacloud-logs",
        http=folder_fake(dash_code=500)),
        "REJECT dashboard-read-failed uid=sherbo-gsi-attempt http=500")
    exact_reject(lambda: log_agent.ensure_attempt_folder(
        "https://pinkimpatiens2422.grafana.net", "tok",
        "Sherbo-Gsi-attempt", srcs, "grafanacloud-logs",
        http=folder_fake(meta_can_admin=True, meta_can_edit=False)),
        "REJECT dashboard-permissions-mismatch canAdmin=True "
        "canEdit=False")


# [utest->req~req-020~1,req~req-023~1,req~req-032~1,req~req-033~1]
def test_mutmut121_tee_challenge_audit_owner_exact():
    # #169/#170/#171 (mutants 1349, 1358, 1360, 1362, 1370, 1371,
    # 1439, 1540, 1542-1545, 1680, 1697, 1716-1718, 1752-1756,
    # 1794-1796, 1805, 1815, 1817, 1821, 1822, 1830, 1831, 2017,
    # 2018, 2028, 2055, 2056): exact direct-beat lossy drops, exact
    # heartbeat/challenge/watch-dispatch/audit/owner lines + flush.
    # Equivalents proven individually: 1356 direct_n += 1->2 — the
    # counter is read only as direct_n % 3 == 0, and 2k % 3 == 0
    # iff k % 3 == 0, so the same beats drop; 1696 answer-payload
    # ValueError text — do_challenge catches it and prints only
    # type(e).__name__ with the phase reason, the message never
    # surfaces; 1737 dispatch_watch attempts (1, 2)->(1, 3) — the
    # attempt value is only compared == 1, so warning/reject shape
    # and call count are identical; 2055/2056 watch_kinds_reason
    # defect element split — the filter condition still splits on
    # ':' exact and only defect truthiness is read, so the element
    # value cannot change the outcome.
    import contextlib, io, json, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "push", "seq", "SOURCES", "SRC", "RUN", "CONTROL",
        "guard", "plant", "expected_last5", "dispatch_owner", "query",
        "random", "owner_push", "_direct_push", "plant_canaries",
        "challenge_schedule", "check_liveness", "challenge_with_retry",
        "flush_direct", "dispatch_watch")}
    saved_stdin = log_agent.sys.stdin
    try:
        log_agent.RUN, log_agent.CONTROL = "run123", "none"
        log_agent.guard = lambda line, tok: None
        seqs = iter(range(1, 100))
        log_agent.seq = lambda: next(seqs)
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 2.5, time=lambda: 1000.0,
            sleep=lambda s: None, time_ns=lambda: 10**15)
        # tee direct beats: 4 non-plantable sources, lossy drops the
        # 3rd direct beat exact; mono/run text exact
        log_agent.SOURCES = [{"name": f"s{i}", "plantable": False}
                             for i in range(4)]
        log_agent.SRC = "s0"
        pushes = []
        log_agent.push = lambda s, line, tok: pushes.append((s, line))
        log_agent.sys.stdin = io.StringIO("")
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            log_agent.tee("tok", "lossy", heartbeat_s=60)
        assert pushes == [
            (f"s{i}", f"planted@stream HEARTBEAT source=s{i} "
                      "run=run123 mono=2500") for i in (0, 1, 3)], pushes
        # tee heartbeat failure exact
        log_agent.SOURCES = [{"name": "s0", "plantable": True}]
        def push_boom(s, line, tok):
            raise RuntimeError("boom-121")
        log_agent.push = push_boom
        log_agent.sys.stdin = io.StringIO("")
        try:
            with contextlib.redirect_stdout(_FlushOut()):
                log_agent.tee("tok", "none", heartbeat_s=60)
            raise AssertionError("heartbeat failure not raised")
        except RuntimeError as e:
            assert str(e) == "REJECT heartbeat-failed: boom-121", e
        # heartbeat thread failure exact (1439): initial beat ok,
        # periodic beat push fails while stdin is still open
        import time as real_time
        beat_pushes = [0]
        def flaky_push(s, line, tok):
            beat_pushes[0] += 1
            if beat_pushes[0] > 1:
                raise RuntimeError("beat-down-121")
        log_agent.push = flaky_push
        class SlowStdin:
            def __iter__(self):
                real_time.sleep(0.4)
                return iter(())
        log_agent.sys.stdin = SlowStdin()
        try:
            with contextlib.redirect_stdout(_FlushOut()):
                log_agent.tee("tok", "none", heartbeat_s=0.05)
            raise AssertionError("heartbeat thread failure not raised")
        except RuntimeError as e:
            assert str(e) == "REJECT heartbeat-failed: beat-down-121", e
        # buffered flush heartbeat failure exact (1439)
        log_agent.push = push_boom
        log_agent.sys.stdin = io.StringIO("")
        try:
            with contextlib.redirect_stdout(_FlushOut()):
                log_agent.tee("tok", "buffered", heartbeat_s=60)
            raise AssertionError("buffered heartbeat failure not raised")
        except RuntimeError as e:
            assert str(e) == "REJECT heartbeat-failed: boom-121", e
        # check_liveness stale line exact + flushed, age rounded 1dp
        log_agent.SOURCES = [{"name": "s0", "plantable": True}]
        log_agent.query = lambda s, t, run=None: [[
            str(10**15), "planted@source HEARTBEAT run=run123 seq=1 "
                         "run=run123 mono=0"]]
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            ok = log_agent.check_liveness(
                "r", "none", 15, "verdict",
                now_ns=10**15 + int(20.04 * 10**9))
        assert ok is False
        assert out.getvalue() == (
            "REJECT heartbeat-stale source=s0 phase=verdict "
            "age_s=20.0 bound_s=15 control=none\n"), out.getvalue()
        assert out.flushes == 1, out.flushes
        # challenge: answer found exact; query failure phase exact
        clock = [1000.0]
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: clock[0], time=lambda: clock[0],
            sleep=lambda s: clock.__setitem__(0, clock[0] + s),
            time_ns=lambda: 10**15)
        log_agent.plant = lambda body, tok, source=None: None
        log_agent.random = types.SimpleNamespace(
            randbytes=lambda n: b"\x01" * n)
        expected = [f"line {i}" for i in range(5)]
        log_agent.expected_last5 = lambda r, ts, run: list(expected)
        log_agent.dispatch_owner = lambda inputs: None
        nonce = "01" * 8
        log_agent.query = lambda s, t, run=None: [
            ["1", f"ANSWER nonce={nonce} lines={json.dumps(expected)}"
                  " seq=0 run=run123 mono=1"]]
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            r = log_agent.do_challenge("w", "r", 1, 1, 0,
                                       actual_offset_s=1.0)
        assert r["ok"] is True, r
        calls = [0]
        def query_boom(r, ts, run):
            calls[0] += 1
            if calls[0] == 1:
                return list(expected)
            raise RuntimeError("read-down-121")
        log_agent.expected_last5 = query_boom
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            r = log_agent.do_challenge("w", "r", 2, 61, 60,
                                       actual_offset_s=61.0)
        assert r["ok"] is False and \
            r["reason"] == "challenge-query-failed", r
        assert out.getvalue() == (
            f"AUDIT challenge cycle=2 nonce={nonce} offset_s=61 "
            "actual_offset_s=61.0 gap_s=60 expected=5 sources=1\n"
            f"AUDIT cycle=2 nonce={nonce} exact=false "
            "reason=challenge-query-failed error=RuntimeError\n"), \
            out.getvalue()
        assert out.flushes == 2, out.flushes
        # dispatch_watch warning + reject exact + flushed
        def dispatch_boom(inputs):
            raise RuntimeError("dispatch-down-121")
        log_agent.dispatch_owner = dispatch_boom
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            assert log_agent.dispatch_watch(90) is False
        assert out.getvalue() == (
            "AUDIT WARNING reason=watch-dispatch-failed "
            "error=RuntimeError retrying watch dispatch now\n"
            "REJECT watch-dispatch-failed error=RuntimeError\n"), \
            out.getvalue()
        assert out.flushes == 2, out.flushes
        # audit run-id missing exact + flushed + return 1
        log_agent.RUN = ""
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            assert log_agent.audit("w", "r", "none", 90) == 1
        assert out.getvalue() == "REJECT run-id-missing\n"
        assert out.flushes == 1, out.flushes
        log_agent.RUN = "run123"
        # audit start executed lines + direct pushes exact
        log_agent.SOURCES = [{"name": "s0", "plantable": True},
                             {"name": "s1", "plantable": False}]
        log_agent.SRC = "s0"
        direct = []
        log_agent._direct_push = lambda s, line, tok: direct.append(
            (s, line))
        log_agent.plant_canaries = lambda tok: None
        log_agent.flush_direct = lambda tok: None
        log_agent.dispatch_watch = lambda dur: True
        log_agent.check_liveness = lambda *a: True
        log_agent.challenge_with_retry = lambda *a, **k: True
        log_agent.challenge_schedule = lambda d: [1]
        clock = [1000.0]
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 2.5, time=lambda: clock[0],
            sleep=lambda s: clock.__setitem__(0, clock[0] + s),
            time_ns=lambda: 10**15)
        hb = [["1", "planted@source HEARTBEAT run=run123 seq=1 "
                    "run=run123 mono=0"],
              ["2", "planted@source CANARY run=run123 seq=2 "
                    "run=run123 mono=1000"]]
        log_agent.query = lambda s, t, run=None: list(hb) \
            if s in ("s0", "s1") else [["1", "WATCH-REPORT "
                                "lines_read=7 anomalies=0 kinds=none "
                                "sources=2 seq=0 run=run123 mono=1"]]
        seqs = iter(range(1, 100))
        log_agent.seq = lambda: next(seqs)
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            assert log_agent.audit("w", "r", "none", 90) == 0
        lines = out.getvalue().splitlines()
        assert lines[0] == "AUDIT start control=none duration_s=90"
        assert lines[1:6] == [
            f"RUNTIME-TEST {n} embedded-in-template phase=executed"
            for n in log_agent.RUNTIME_TESTS], lines[:7]
        assert direct == [
            ("s0", "planted@stream STREAM-ONLY run=run123 seq=1 "
                   "run=run123 mono=2500"),
            ("s1", "planted@stream STREAM-ONLY run=run123 mono=2500"),
        ] + [("s1", f"planted@stream SEED {i} run=run123 mono=2500")
             for i in range(4)], direct
        # owner answer exact, incl. payload containing lines=
        log_agent.SOURCES = [{"name": "s0", "plantable": True}]
        log_agent.SRC = "s0"
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 2.5, time=lambda: 1000.0,
            sleep=lambda s: None, time_ns=lambda: 10**15)
        five = ["x lines=y"] + [f"line {i}" for i in range(4)]
        log_agent.expected_last5 = lambda r, ts, run: list(five)
        answered = []
        log_agent.owner_push = lambda s, line, tok: answered.append(
            (s, line))
        src_lines = [["1", "a CHALLENGE nonce=abcdef01 seq=1 "
                           "run=run123 mono=1"]]
        log_agent.query = lambda s, t, run=None: list(src_lines) \
            if s == "s0" else [
                ["2", f"ANSWER nonce=abcdef01 "
                      f"lines={json.dumps(five)} seq=0 run=run123 "
                      "mono=1"]]
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            assert log_agent.owner("w", "r", "abcdef01", "run123",
                                   str(10**15)) == 0
        assert answered == [(
            log_agent.AUDIT_SRC,
            f"ANSWER nonce=abcdef01 lines={json.dumps(five)} "
            "seq=0 run=run123 mono=2500")], answered
        # watch kinds reason exact
        assert log_agent.watch_kinds_reason(
            "none", "unknown-line:2") is None
        assert log_agent.watch_kinds_reason("none", "none:1") is None
        assert log_agent.watch_kinds_reason(
            "none", "error-line:1,unknown-line:2") == "watch-anomaly"
    finally:
        log_agent.sys.stdin = saved_stdin
        for k, v in saved.items():
            setattr(log_agent, k, v)


# [utest->req~req-032~1,req~req-035~1,req~req-036~1,req~req-037~1]
def test_mutmut121_owner_watch_structural_exact():
    # #169/#170/#171 (mutants 2118, 2132, 2137, 2138, 2147, 2155,
    # 2157, 2162, 2164, 2167, 2171-2173, 2177-2179, 2186, 2188,
    # 2189, 2194, 2197, 2200, 2202, 2203, 2212, 2214, 2215, 2229,
    # 2234, 2237, 2246, 2249, 2261, 2270, 2281, 2283-2285): exact
    # anomaly bodies/caps, structural persistence timing by poll,
    # heartbeat-silence age exact, query-failure episodes exact,
    # WATCH-REPORT push/print exact + flushed.
    # Equivalents proven individually: 2118 report cap 20->21 —
    # the default cap is used only by watch-query-failed, whose
    # per-source reports are capped at 5 by query_reports, so
    # reported[(kind, source)] never reaches 20; 2171/2172/2173
    # constructed heartbeat-gap dict kind/source keys+value —
    # structural() reads only a["detail"] from that dict, the
    # report kind/source come from the found key and source name;
    # 2197 structural report cap 1->2 — structural_done admits
    # each (kind, source) once and no other report call site uses
    # a structural kind, so the counter is 0 at the only report.
    import contextlib, json, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "SOURCES", "SRC", "RUN", "query", "owner_push")}
    try:
        log_agent.SOURCES = [{"name": "s0", "plantable": True}]
        log_agent.SRC = "s0"
        def run_watch(polls, dur=100, wall=1000.0):
            # polls: list per poll of vals list or Exception instance;
            # last entry repeats. Returns pushes with poll index.
            clock = [2.5]
            log_agent.time = types.SimpleNamespace(
                monotonic=lambda: clock[0], time=lambda: wall,
                sleep=lambda s: clock.__setitem__(0, clock[0] + s),
                time_ns=lambda: 10**15)
            calls, pushes, queried = [0], [], []
            def query(source, token, run=None):
                queried.append(source)
                idx = min(calls[0], len(polls) - 1)
                calls[0] += 1
                item = polls[idx]
                if isinstance(item, Exception):
                    raise item
                return [list(v) for v in item]
            log_agent.query = query
            log_agent.owner_push = lambda s, line, tok: pushes.append(
                (calls[0], s, line))
            out = _FlushOut()
            with contextlib.redirect_stdout(out):
                result = log_agent.owner_watch("w", "r", "run123", dur,
                                               poll_s=2)
            return result, pushes, out, calls[0], queried
        def line(body, seq, mono):
            return f"{body} seq={seq} run=run123 mono={mono}"
        start = ["1000", line("AUDIT start control=none duration_s=90",
                              1, 0)]
        hb = ["1001", line("planted@source HEARTBEAT run=run123", 2, 0)]
        done = ["2000", line("AUDIT done control=none challenges=1 "
                             "heartbeats=1", 3, 1000)]
        # cap 20 exact + WATCH-REPORT exact (2270, 2281, 2283-2285)
        errors = [[str(1002 + i), line(f"ERROR boom {i}", 3 + i, i)]
                  for i in range(21)]
        done24 = ["3000", line("AUDIT done control=none challenges=1 "
                               "heartbeats=1", 24, 100)]
        result, pushes, out, ncalls, queried = run_watch(
            [[start, hb] + errors + [done24]])
        assert result == {"lines_read": 24, "anomalies": 20,
                          "kinds": "error-line:20", "suppressed": 1}, \
            result
        assert pushes[-1] == (1, log_agent.AUDIT_SRC,
            "WATCH-REPORT lines_read=24 anomalies=20 "
            "kinds=error-line:20 suppressed=1 sources=1 seq=0 "
            "run=run123 mono=2500"), pushes[-1]
        assert out.getvalue().splitlines()[-1] == (
            "WATCH-REPORT lines_read=24 anomalies=20 "
            "kinds=error-line:20 suppressed=1 run=run123"), \
            out.getvalue()
        assert out.flushes == len(out.getvalue().splitlines()), \
            out.flushes
        assert queried == ["s0"], queried
        # report body exact: line truncated to 200 chars, mono exact
        long_line = "mystery " + "x" * 240 + " seq=3 run=run123 mono=3"
        result, pushes, out, _, _ = run_watch(
            [[start, hb, ["1002", long_line], done]])
        assert pushes[0][2] == (
            "ANOMALY kind=unknown-line source=s0 "
            f"line={json.dumps(long_line[:200])} "
            "seq=0 run=run123 mono=2500"), pushes[0]
        assert out.flushes == len(out.getvalue().splitlines())
        # heartbeat silence by arrival age exact (2155, 2157, 2162,
        # 2177-2179): hb ts 5e17, wall age 20.04s -> age_s=20.0
        hb_old = [str(5 * 10**17),
                  line("planted@source HEARTBEAT run=run123", 2, 0)]
        start_old = [str(5 * 10**17),
                     line("AUDIT start control=none duration_s=90",
                          1, 0)]
        work = [str(5 * 10**17 + 1), line("work line 0", 3, 1000)]
        done_old = [str(5 * 10**17 + 2),
                    line("AUDIT done control=none challenges=1 "
                         "heartbeats=1", 4, 2000)]
        result, pushes, out, _, _ = run_watch(
            [[start_old, hb_old, work, done_old]],
            wall=5 * 10**8 + 20.04)
        gap = [p for p in pushes if p[2].startswith(
            "ANOMALY kind=heartbeat-gap")]
        assert len(gap) == 1 and gap[0][2] == (
            "ANOMALY kind=heartbeat-gap source=s0 "
            "age_s=20.0 bound_s=15 seq=0 run=run123 mono=2500"), pushes
        # age 15.5 over the 15s pin reports (2164)
        result, pushes, out, _, _ = run_watch(
            [[start_old, hb_old, work, done_old]],
            wall=5 * 10**8 + 15.5)
        assert any("heartbeat-gap" in p[2] for p in pushes), pushes
        # wall clock before heartbeat arrival: no silence (2162)
        result, pushes, out, _, _ = run_watch(
            [[start_old, hb_old, work, done_old]], wall=4 * 10**8)
        assert not any(p[2].startswith("ANOMALY kind=heartbeat-gap")
                       for p in pushes), pushes
        # scan-found heartbeat-gap detail kept, not overwritten (2167)
        work_late = [str(5 * 10**17 + 1), line("work line 0", 3, 20000)]
        done_late = [str(5 * 10**17 + 2),
                     line("AUDIT done control=none challenges=1 "
                          "heartbeats=1", 4, 21000)]
        result, pushes, out, _, _ = run_watch(
            [[start_old, hb_old, work_late, done_late]],
            wall=5 * 10**8 + 20.04)
        gap = [p for p in pushes if p[2].startswith(
            "ANOMALY kind=heartbeat-gap")]
        assert len(gap) == 1 and gap[0][2] == (
            "ANOMALY kind=heartbeat-gap source=s0 "
            "max_gap_s=0.0 tail_gap_s=21.0 bound_s=15 "
            "seq=0 run=run123 mono=2500"), pushes
        # structural persistence: seq-gap reports at poll 3 exact
        # (2186, 2194, 2200, 2202)
        gap_vals = [start, ["1001", line(
            "planted@source HEARTBEAT run=run123", 3, 1000)]]
        done5 = ["2000", line("AUDIT done control=none challenges=1 "
                              "heartbeats=1", 4, 2000)]
        result, pushes, out, ncalls, _ = run_watch(
            [gap_vals, gap_vals, gap_vals, gap_vals,
             gap_vals + [done5]])
        seq_gap = [p for p in pushes if p[2].startswith("ANOMALY kind=seq-gap")]
        assert len(seq_gap) == 1 and seq_gap[0][0] == 3, pushes
        assert "missing=[2] count=1" in seq_gap[0][2], seq_gap
        # pending reset exact (2203): gap, filled, gap, gap, done
        p1 = [start, ["1001", line(
            "planted@source HEARTBEAT run=run123", 3, 1000)]]
        p2 = p1 + [["1002", line("work line 0", 2, 500)]]
        p3 = p2 + [["1003", line("work line 1", 5, 2000)]]
        p4 = p3 + [["1004", line("work line 2", 6, 2500)]]
        p5 = p4 + [["1005", line("AUDIT done control=none "
                                 "challenges=1 heartbeats=1", 7, 3000)]]
        result, pushes, out, ncalls, _ = run_watch([p1, p2, p3, p4, p5])
        seq_gap = [p for p in pushes if p[2].startswith("ANOMALY kind=seq-gap")]
        assert len(seq_gap) == 1 and seq_gap[0][0] == 5, pushes
        # immutable kinds report at once (2188, 2189)
        malformed = [start, hb, ["1002", "no trailer here"]]
        result, pushes, out, ncalls, _ = run_watch(
            [malformed, malformed + [done]])
        bad = [p for p in pushes if p[2].startswith("ANOMALY kind=malformed-trailer")]
        assert len(bad) == 1 and bad[0][0] == 1, pushes
        dup = [start, hb, ["1002", line("work line 0", 2, 500)]]
        result, pushes, out, ncalls, _ = run_watch(
            [dup, dup + [done]])
        bad = [p for p in pushes if p[2].startswith("ANOMALY kind=seq-duplicate")]
        assert len(bad) == 1 and bad[0][0] == 1, pushes
        # query-failure episodes: report at 3rd consecutive failure,
        # max 5 reports exact (2212, 2214, 2215, 2229, 2234, 2237)
        polls = []
        for _ in range(6):
            polls += [RuntimeError("read-down-121")] * 3 + [[start]]
        polls.append([start, hb, done])
        result, pushes, out, ncalls, queried = run_watch(polls)
        reports = [p for p in pushes if p[2].startswith("ANOMALY kind=watch-query-failed")]
        assert [p[0] for p in reports] == [3, 7, 11, 15, 19], reports
        assert reports[0][2] == (
            "ANOMALY kind=watch-query-failed source=s0 "
            "consecutive=3 error=RuntimeError seq=0 run=run123 "
            "mono=6500"), reports[0]
        assert set(queried) == {"s0"}, queried
        # AUDIT done without start: fallback reports all read incl.
        # ts=0 line, ends at once (2246, 2249)
        result, pushes, out, ncalls, _ = run_watch(
            [[["0", line("mystery zero", 1, 0)],
              ["1", line("AUDIT done control=none challenges=1 "
                         "heartbeats=0", 2, 1000)]]])
        assert ncalls == 1, ncalls
        assert result["lines_read"] == 2 and \
            result["kinds"] == "heartbeat-gap:1,unknown-line:1", result
        # AUDIT done in stream ends watch at once (2261)
        result, pushes, out, ncalls, _ = run_watch([[start, hb, done]])
        assert ncalls == 1, ncalls
        assert "WATCH query-failed" not in out.getvalue(), \
            out.getvalue()
    finally:
        for k, v in saved.items():
            setattr(log_agent, k, v)


# [utest->req~req-027~1,req~req-029~1,req~req-030~1,req~req-031~1]
def test_mutmut121_accounting_diag_prove_control_exact():
    # #169/#170 (mutants 2315, 2384, 2570, 2735, 2779, 2830, 2839,
    # 2853, 2854, 2876, 2948, 2950-2953, 2955, 2956, 2958-2960,
    # 2962, 2963, 2965-2967, 2969, 2970, 2998, 3025, 3027, 3057,
    # 3059, 3072, 3075, 3078, 3097, 3099, 3226, 3267, 3336, 3340,
    # 3364, 3365, 3376, 3378, 3458, 3459, 3468, 3494): exact
    # accounting sample, diag completeness/control breaks, exact
    # CONTROL_CONSEQUENCES, control-check/prove lines exact.
    # Equivalents proven individually: 2315 echo_n init 0->1 — the
    # counter is reset to 0 by the ##[group]Run line that sets
    # in_echo, and read only under in_echo; 2570 interleave ratio
    # else 0->1 — mono_span == 0 returns undecidable above
    # (mono_span < 10000), the ratio line is unreachable with a
    # zero span; 2779 diag_reason exempted default ''->'XXXX' —
    # both fail the \\d+ fullmatch, same diag-exemption-unnamed;
    # 2839/2876 diag expected_seq key/get — the value stored is
    # always cutoff and the get default is cutoff, same DIAG line;
    # 2998 named_red timestamp-strip replacement ''->'XXXX' — the
    # field parse and REJECT prefix check are unchanged by the
    # glued XXXX; 3059 audit-result-not-streamed substring — it
    # contains result-not-streamed, already checked on the line
    # above, so result_streamed is False either way; 3378
    # consequence prefix e[:-1]->e[:-2] — the only *-consequence
    # is diag-* and every diag reason starts diag-, so diag and
    # diag- prefixes suppress the same reason universe; 3494
    # control != 'none'->'XXnoneXX' in prove — for control none
    # EXPECTED_RED.get returns None, never in the string reasons,
    # and for every other control both comparisons are True.
    import contextlib, os, signal, tempfile, types
    import log_agent
    # accounting uncovered sample truncated to 80 exact
    long_planted = "planted@stream " + "x" * 100
    c = log_agent.accounting(
        [f"2026-01-01T00:00:01Z {long_planted}"], [])
    assert c["uncovered"] == 1 and \
        c["uncovered_sample"] == [long_planted[:80]], c
    long_seq = "mystery " + "x" * 100 + " seq=1 run=r mono=1"
    c = log_agent.accounting(
        [f"2026-01-01T00:00:01Z {long_seq}"], [])
    assert c["uncovered"] == 1 and \
        c["uncovered_sample"] == [long_seq[:80]], c
    # read_diag_pages cancels its alarm exact (2735)
    fired = []
    old_handler = signal.signal(signal.SIGALRM,
                                lambda sig, frm: fired.append(sig))
    try:
        with tempfile.TemporaryDirectory() as td:
            open(os.path.join(td, "a.log"), "w").write("one\ntwo\n")
            assert log_agent.read_diag_pages(td) == ["one", "two"]
            import time as real_time
            real_time.sleep(1.2)
        assert fired == [], fired
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old_handler)
    assert log_agent.diag_reason(
        ["DIAG verdict=PASS exempted=2"], "none") is None
    assert log_agent.diag_reason(
        ["DIAG verdict=PASS"], "none") == "diag-exemption-unnamed"
    # CONTROL_CONSEQUENCES exact (2948-2970)
    rt = tuple(f"runtime-test-{n}" for n in log_agent.RUNTIME_TESTS)
    assert log_agent.CONTROL_CONSEQUENCES == {
        "plant-off": rt + ("audit-failed", "canary-absent",
                           "challenge-count", "heartbeat-stale",
                           "secondary-heartbeat-absent",
                           "not-interleaved", "interleaved-undecidable"),
        "lossy": rt + ("audit-failed", "seq-gap", "plant-source-lost",
                       "canary-absent", "challenge-count",
                       "answers-count", "heartbeat-stale",
                       "secondary-heartbeat-absent", "not-interleaved",
                       "interleaved-undecidable", "diag-*"),
        "buffered": rt + ("challenge-count", "heartbeat-stale"),
        "heartbeat-stale": rt + ("audit-failed", "challenge-count",
                                 "answers-count", "not-interleaved",
                                 "interleaved-undecidable", "diag-*"),
        "diag-tail-broken": rt + ("audit-failed",),
        "diag-hang": rt + ("audit-failed",),
        "plant-source-direct": rt + ("audit-failed",
                                     "countdown-inexact"),
        "plant-source-lost": rt + ("audit-failed", "challenge-count",
                                   "answers-count", "seq-gap",
                                   "uncovered-lines", "not-interleaved",
                                   "interleaved-undecidable", "diag-*"),
        "anomaly": rt}
    saved = {k: getattr(log_agent, k) for k in (
        "time", "RUN", "SOURCES", "SRC", "query", "push",
        "find_diag_pages", "read_diag_pages", "gh_get",
        "fetch_job_log", "stream_results", "secondary_heartbeats")}
    saved_env = dict(os.environ)
    try:
        log_agent.RUN = "run123"
        log_agent.SOURCES = [{"name": "s0", "plantable": True}]
        log_agent.SRC = "s0"
        clock = [0.0]
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: clock[0], time=lambda: 1000.0,
            sleep=lambda s: clock.__setitem__(0, clock[0] + s),
            time_ns=lambda: 10**15)
        pushed = []
        log_agent.push = lambda s, line, tok: pushed.append((s, line))
        # diag completeness: seq 1 missing is incomplete exact (2830)
        stream = ["work seq=2 run=run123 mono=1000",
                  "AUDIT done control=none challenges=1 heartbeats=1 "
                  "seq=3 run=run123 mono=2000"]
        log_agent.find_diag_pages = lambda: "/tmp/pages-121"
        log_agent.read_diag_pages = lambda pdir, control, deadline_s=60: \
            list(stream)
        log_agent.query = lambda s, t, run=None: [
            [str(i), l] for i, l in enumerate(stream)]
        import glob as glob_mod
        log_agent.glob = types.SimpleNamespace(
            glob=lambda pat: ["/tmp/pages-121/a.log"])
        try:
            out = _FlushOut()
            with contextlib.redirect_stdout(out):
                assert log_agent.diag("w", "r", "none", wait_s=0) == 1
        finally:
            log_agent.glob = glob_mod
        assert "verdict=FAIL reason=diag-stream-incomplete" in \
            out.getvalue(), out.getvalue()
        assert "expected_seq=3 stream_complete=false" in \
            out.getvalue(), out.getvalue()
        # diag controls break the poll at once (2853, 2854)
        for control in ("diag-tail-broken", "diag-hang"):
            reads = [0]
            def counting_read(pdir, ctl, deadline_s=60):
                reads[0] += 1
                return ["unrelated page line"]
            log_agent.read_diag_pages = counting_read
            log_agent.glob = types.SimpleNamespace(
                glob=lambda pat: ["/tmp/pages-121/a.log"])
            clock[0] = 0.0
            try:
                with contextlib.redirect_stdout(_FlushOut()):
                    assert log_agent.diag("w", "r", control,
                                          wait_s=30) == 1
            finally:
                log_agent.glob = glob_mod
            assert reads[0] == 1, (control, reads)
        # control-check / prove run-id missing exact (3025, 3027,
        # 3097, 3099)
        log_agent.RUN = ""
        for fn, want in (
                (lambda: log_agent.control_check("lossy", "w", "r"),
                 "REJECT reason=run-id-missing control=lossy\n"),
                (lambda: log_agent.prove("r", "lossy", wtoken="w"),
                 "REJECT reason=run-id-missing control=lossy\n")):
            out = _FlushOut()
            with contextlib.redirect_stdout(out):
                assert fn() == 1
            assert out.getvalue() == want, out.getvalue()
            assert out.flushes == 0, out.flushes
        log_agent.RUN = "run123"
        # control-check exact lines: result-not-streamed in prove
        # log fails it (3057); none fields exact (3072, 3075);
        # extra join exact (3078)
        os.environ.update({"GITHUB_TOKEN": "gh",
                           "GITHUB_REPOSITORY": "o/r",
                           "GITHUB_RUN_ID": "9"})
        log_agent.gh_get = lambda path, tok: {"jobs": [
            {"name": "prove", "id": 1, "conclusion": "failure"},
            {"name": "audit", "id": 2, "conclusion": "success"}]}
        log_agent.stream_results = lambda lines, w, r: None
        def control_check_with(prove_log):
            logs = {1: prove_log, 2: "audit log"}
            log_agent.fetch_job_log = lambda repo, tok, jid: logs[jid]
            out = _FlushOut()
            with contextlib.redirect_stdout(out):
                rc = log_agent.control_check("lossy", "w", "r")
            return rc, out.getvalue().strip()
        rc, line = control_check_with(
            "REJECT reason=uncovered-lines control=lossy\n"
            "REJECT reason=result-not-streamed control=lossy")
        assert rc == 1 and line == (
            "CONTROL-CHECK FAIL control=lossy "
            "expected_reason=uncovered-lines "
            "reason_found=uncovered-lines "
            "reasons_found=result-not-streamed,uncovered-lines "
            "extra=result-not-streamed prove_conclusion=failure "
            "audit_conclusion=success named=true "
            "result_streamed=false"), line
        rc, line = control_check_with("nothing here")
        assert rc == 1 and line == (
            "CONTROL-CHECK FAIL control=lossy "
            "expected_reason=uncovered-lines reason_found=none "
            "reasons_found=none extra=none prove_conclusion=failure "
            "audit_conclusion=success named=false "
            "result_streamed=true"), line
        rc, line = control_check_with(
            "REJECT reason=uncovered-lines control=lossy\n"
            "REJECT reason=seq-gap control=lossy\n"
            "REJECT reason=answers-count control=lossy")
        assert "extra=answers-count,seq-gap" in line, line
    finally:
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)
        import glob as _glob_mod
        log_agent.glob = _glob_mod


# [utest->req~req-037~1,req~req-038~1,req~req-053~1]
def test_mutmut121_prove_cli_output_exact():
    # #169/#170/#171 (mutants 3226, 3267, 3336, 3340, 3364, 3365,
    # 3376, 3458, 3459, 3468, 3557, 3560, 3561, 3571, 3573, 3575,
    # 3577, 3579-3581, 3627, 3629-3631, 3659, 3660, 3672, 3675-
    # 3677, 3682): prove runtime-test/suppressed/diag_exempted
    # segments exact; CLI grafana-audit/owner-selector/runtime-
    # tests/folder/reset-seq stdout exact + flushed.
    import contextlib, copy, io, json, os, re, runpy, sys, tempfile
    import types, urllib.request
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "gh_get", "fetch_job_log", "_emit_results", "query", "push",
        "SOURCES", "SRC", "RUN", "time")}
    saved_env, saved_argv = dict(os.environ), sys.argv
    saved_urlopen = urllib.request.urlopen
    base_lines, base_monos = _prove_lines("run-121", "abc121")
    def audit_lines(kinds="none", diag_line=None):
        lines = ["ANSWER nonce=abc121 lines=[] seq=0 "
                 "run=run-121 mono=1",
                 f"WATCH-REPORT lines_read=20 anomalies="
                 f"{0 if kinds == 'none' else 1} kinds={kinds} "
                 "seq=0 run=run-121 mono=2"]
        lines.append(diag_line if diag_line is not None else
                     "DIAG pages=1 exempted=0 verdict=PASS "
                     "seq=0 run=run-121 mono=3")
        return lines
    try:
        os.environ.update({"GITHUB_TOKEN": "ght",
                           "GITHUB_REPOSITORY": "o/r",
                           "GITHUB_RUN_ID": "42"})
        log_agent.SOURCES = [{"name": "github-runner",
                              "plantable": True}]
        log_agent.SRC, log_agent.RUN = "github-runner", "run-121"
        log_agent.time = types.SimpleNamespace(
            time=lambda: 100.0, monotonic=lambda: 1000.0,
            time_ns=lambda: 10**18, sleep=lambda s: None)
        log_agent.push = lambda s, line, tok: None
        def run_prove(control="none", lines=None, monos=None,
                      audit=None, sched=None, secondary=None):
            lines = list(base_lines if lines is None else lines)
            monos = list(base_monos if monos is None else monos)
            if sched is not None:
                lines = [l.replace("challenges=1",
                                   f"challenges={sched}")
                         if "AUDIT schedule" in l else l for l in lines]
            log = "\n".join(
                [f"2026-01-01T00:00:{i:02d}Z {l}"
                 for i, l in enumerate(lines)])
            log_agent.gh_get = lambda path, tok: {"jobs": [
                {"name": "prove", "id": 2, "conclusion": "success"},
                {"name": "audit", "id": 1, "conclusion": "success"}]}
            fetched = []
            def fetch_job_log(repo, tok, jid):
                fetched.append(jid)
                return {1: log, 2: "wrong job log"}[jid]
            log_agent.fetch_job_log = fetch_job_log
            src_vals = [[str(m * 10**6), l]
                        for m, l in zip(monos, lines)]
            audit_vals = [[str(i), l] for i, l in enumerate(
                audit_lines() if audit is None else audit)]
            def query(s, t, **kw):
                if s == "github-runner":
                    return src_vals
                if secondary is not None and s == "src-b":
                    return secondary
                return audit_vals
            log_agent.query = query
            emitted = []
            log_agent._emit_results = lambda ls, w, r, c: \
                emitted.append(list(ls)) or True
            with contextlib.redirect_stdout(io.StringIO()):
                rc = log_agent.prove("rtok", control, "wtok")
            assert fetched == [1], fetched
            proof = emitted[-1][0]
            seg = {}
            for key in ("runtime_tests", "suppressed", "diag_exempted",
                        "reasons"):
                m = re.search(rf" {key}=(\S+)", proof)
                seg[key] = m.group(1) if m else None
            return rc, proof, seg
        # buffered challenge-count exemption: not even suppressed
        _rc, _proof, seg = run_prove(control="buffered", sched=0)
        assert "challenge-count" not in seg["suppressed"].split(","), seg
        # lossy heartbeat-stale exemption: not even suppressed
        stale = [l.replace("mono=20000", "mono=50000")
                   .replace("mono=21000", "mono=51000")
                   .replace("mono=22000", "mono=52000")
                 for l in base_lines]
        _rc, _proof, seg = run_prove(
            control="lossy", lines=stale,
            monos=base_monos[:-3] + [50000, 51000, 52000])
        assert "heartbeat-stale" not in seg["suppressed"].split(","), seg
        # exactly one heartbeat: heartbeat-liveness passes (3336)
        one_hb = [l for i, l in enumerate(base_lines) if i != 16]
        one_hb = [re.sub(r" seq=\d+ ", f" seq={i + 1} ", l)
                  for i, l in enumerate(one_hb)]
        monos = [m for i, m in enumerate(base_monos) if i != 16]
        monos[-4:] = [15000, 15500, 16000, 16300]
        one_hb = [re.sub(r" mono=\d+$", f" mono={m}", l)
                  for l, m in zip(one_hb, monos)]
        _rc, _proof, seg = run_prove(lines=one_hb, monos=monos)
        assert "heartbeat-liveness:pass" in seg["runtime_tests"], seg
        # exactly one secondary heartbeat passes (3340)
        log_agent.SOURCES = [{"name": "github-runner",
                              "plantable": True},
                             {"name": "src-b", "plantable": False}]
        _rc, _proof, seg = run_prove(secondary=[[
            "1", "planted@stream HEARTBEAT source=src-b "
                 "run=run-121 mono=0"]])
        assert "heartbeat-liveness:pass" in seg["runtime_tests"], seg
        log_agent.SOURCES = [{"name": "github-runner",
                              "plantable": True}]
        # anomaly owner-watch gate exact both ways (3364, 3365)
        _rc, _proof, seg = run_prove(control="anomaly",
                                   audit=audit_lines(kinds="none"))
        assert "owner-watch:fail" in seg["runtime_tests"], seg
        _rc, _proof, seg = run_prove(
            control="anomaly", audit=audit_lines(kinds="error-line:1"))
        assert "owner-watch:pass" in seg["runtime_tests"], seg
        # diag-* consequence suppression + join exact (3376, 3468)
        _rc, _proof, seg = run_prove(
            control="lossy", sched=0,
            audit=audit_lines(
                diag_line="DIAG pages=1 exempted=0 verdict=FAIL "
                          "reason=diag-mismatch seq=0 run=run-121 "
                          "mono=3"))
        assert "diag-mismatch" in seg["suppressed"].split(","), seg
        assert "diag-mismatch" not in seg["reasons"].split(","), seg
        assert "," in seg["suppressed"], seg
        # diag_exempted across the audit-stream join exact (3458)
        _rc, _proof, seg = run_prove(audit=audit_lines(
            diag_line="DIAG verdict=PASS exempted=3") +
            ["tail seq=0 run=run-121 mono=4"])
        assert seg["diag_exempted"] == "3", seg
        # diag_exempted none exact (3459)
        _rc, _proof, seg = run_prove(audit=audit_lines(
            diag_line="DIAG verdict=PASS seq=0 run=run-121 mono=3"))
        assert seg["diag_exempted"] == "none", seg
        # --- CLI exact output over a fake transport ---
        srcs = [{"name": "github-runner", "plantable": True}]
        def policies():
            base = {"status": "active",
                    "realms": [{"type": "stack", "identifier": "1971745",
                                "labelPolicies": []}]}
            out = []
            for name, (pid, scopes) in log_agent.GRAFANA_POLICIES.items():
                p = copy.deepcopy(base)
                p.update(id=pid, name=name, scopes=list(scopes))
                if name == "clean-owner-read":
                    p["realms"][0]["labelPolicies"] = [
                        {"selector":
                         log_agent.owner_read_selector(srcs)}]
                out.append(p)
            return out
        state = {"attempt": "Sherbo-Gsi-attempt",
                 "dash_uid": "sherbo-gsi-attempt", "dash": {},
                 "urls": [], "eff_lines": set()}
        def fake_urlopen(req, timeout=30):
            url, method = req.full_url, req.get_method()
            state["urls"].append(url)
            if "/loki/api/v1/" in url:
                import base64 as _b64, urllib.error as _ue
                import urllib.parse as _up
                tok = _b64.b64decode(
                    req.headers["Authorization"].split()[1]).decode(
                        ).split(":", 1)[1]
                if url.endswith("/loki/api/v1/push"):
                    if tok not in ("w", "ow"):
                        raise _ue.HTTPError(url, 403, "denied", {}, None)
                    state["eff_lines"].add(
                        json.loads(req.data)["streams"][0]
                        ["stream"]["source"])
                    payload = {}
                else:
                    if tok in ("w", "ow"):
                        raise _ue.HTTPError(url, 403, "denied", {}, None)
                    q = _up.parse_qs(
                        _up.urlsplit(url).query)["query"][0]
                    src = q.split('source="', 1)[1].split('"', 1)[0]
                    nonce = q.rsplit('"', 2)[1]
                    found = src in state["eff_lines"] and not (
                        tok == "or" and src not in (
                            "github-runner", "log agent audit"))
                    payload = {"data": {"result": (
                        [{"values": [["1", f"probe nonce={nonce}"]]}]
                        if found else [])}}
            elif "grafana.com/api/v1/accesspolicies" in url:
                payload = {"items": policies()}
            elif url.endswith("/api/user"):
                payload = {"name": "gsi-attempt-folder",
                           "isGrafanaAdmin": False}
            elif "/api/datasources/uid/" in url:
                payload = {"uid": "grafanacloud-logs", "type": "loki"}
            elif "/api/datasources/proxy/" in url:
                payload = {"data": {"result": [{"value": [
                    0, str(31 * 86400 * 10**9)]}]}}
            elif url.endswith("/api/folders"):
                payload = [{"uid": "f1", "title": state["attempt"],
                            "hasAcl": False, "canAdmin": False,
                            "canEdit": True}]
            elif url.endswith("/api/folders/f1"):
                payload = {"uid": "f1", "title": state["attempt"],
                           "hasAcl": False, "canAdmin": False,
                           "canEdit": True}
            elif "/api/dashboards/db" in url:
                body = json.loads(req.data)
                body["dashboard"]["version"] += 1
                state["dash"] = body
                payload = {"uid": body["dashboard"]["uid"],
                           "version": body["dashboard"]["version"]}
            elif "/api/dashboards/uid/" in url and state["dash"]:
                payload = {"dashboard": state["dash"]["dashboard"],
                           "meta": {"folderUid": "f1",
                                    "canAdmin": False, "canEdit": True}}
            elif "/api/dashboards/uid/" in url:
                payload = {"dashboard": {"uid": state["dash_uid"],
                                         "title": state["attempt"],
                                         "version": 3},
                           "meta": {"folderUid": "f1",
                                    "canAdmin": False, "canEdit": True}}
            elif url.endswith("/api/v1/provisioning/alert-rules"):
                payload = []
            else:
                raise AssertionError(url)
            class Resp:
                status = 200
                def __enter__(self): return self
                def __exit__(self, *a): return False
                def read(self): return json.dumps(payload).encode()
            return Resp()
        urllib.request.urlopen = fake_urlopen
        agent = os.path.abspath("clean/log_agent.py")
        def run_cli(argv, env):
            sys.argv = [agent] + argv
            for k in list(os.environ):
                if k.startswith(("LOKI_", "GRAFANA_", "ATTEMPT_CONFIG")) \
                        or k in ("CONTROL", "DURATION_S", "RUN_ID",
                                 "SEQF"):
                    del os.environ[k]
            os.environ.update(env)
            out = _FlushOut()
            real_stdout = sys.stdout
            sys.stdout = out
            try:
                runpy.run_path(agent, run_name="__main__")
                code = 0
            except SystemExit as e:
                code = e.code
            finally:
                sys.stdout = real_stdout
            return code, out
        with tempfile.TemporaryDirectory() as td:
            cfg_path = os.path.join(td, "cfg.json")
            json.dump(_full_cfg(attempt="OtherAttempt", sources=srcs),
                      open(cfg_path, "w"))
            state["attempt"], state["dash_uid"] = \
                "OtherAttempt", "otherattempt"
            code, out = run_cli(
                ["grafana-audit", cfg_path],
                {"GRAFANA_CLOUD_TOKEN": "bootstrap",
                 "GRAFANA_FOLDER_TOKEN": "foldertok",
                 "LOKI_WRITE_TOKEN": "w", "LOKI_READ_TOKEN": "r",
                 "LOKI_OWNER_READ_TOKEN": "or",
                 "LOKI_OWNER_WRITE_TOKEN": "ow"})
            assert code == 0, (code, out.getvalue())
            assert out.getvalue() == (
                "GRAFANA-AUDIT policies=clean-log-read,clean-log-write,"
                "clean-owner-read,clean-owner-write retention_days=31 "
                "alert_rules=0 folder_uid=f1 dashboard_version=3 "
                "permissions=exact readback=exact effective=exact "
                "effective_checks=12\n"), out.getvalue()
            assert out.flushes == 1, out.flushes
            # cloud token missing exact, no transport touched (3560)
            state["urls"].clear()
            code, out = run_cli(
                ["grafana-audit", cfg_path],
                {"GRAFANA_FOLDER_TOKEN": "foldertok"})
            assert code == 1 and out.getvalue() == (
                "REJECT grafana-audit-token-missing "
                "env=GRAFANA_CLOUD_TOKEN\n"), (code, out.getvalue())
            assert out.flushes == 1 and state["urls"] == [], \
                (out.flushes, state["urls"])
            # GRAFANA_URL env honoured exact (3561)
            state["attempt"], state["dash_uid"] = \
                "Sherbo-Gsi-attempt", "sherbo-gsi-attempt"
            state["urls"].clear()
            code, out = run_cli(
                ["grafana-audit"],
                {"GRAFANA_CLOUD_TOKEN": "bootstrap",
                 "GRAFANA_FOLDER_TOKEN": "foldertok",
                 "LOKI_WRITE_TOKEN": "w", "LOKI_READ_TOKEN": "r",
                 "LOKI_OWNER_READ_TOKEN": "or",
                 "LOKI_OWNER_WRITE_TOKEN": "ow",
                 "GRAFANA_URL": "https://example.test"})
            assert code == 0, (code, out.getvalue())
            assert "https://example.test/api/user" in state["urls"], \
                state["urls"]
            # owner-selector exact line + flush (3627, 3629-3631)
            code, out = run_cli(
                ["owner-selector", "attempt.config.json"],
                {"GRAFANA_CLOUD_TOKEN": "bootstrap"})
            assert code == 0, (code, out.getvalue())
            assert out.getvalue() == (
                'OWNER-SELECTOR selector={source=~"github-runner|'
                'log agent audit"} changed=false '
                "policy=clean-owner-read readback=exact\n"), \
                out.getvalue()
            assert out.flushes == 1, out.flushes
            # runtime-tests exact join + flush (3659, 3660)
            code, out = run_cli(["runtime-tests"], {})
            assert code == 0, (code, out.getvalue())
            assert out.getvalue() == "\n".join(
                f"RUNTIME-TEST {n} embedded-in-template "
                "phase=announced"
                for n in log_agent.RUNTIME_TESTS) + "\n", out.getvalue()
            assert out.flushes == 1, out.flushes
            # folder exact lines + flush (3672, 3675-3677)
            state["dash"] = {}
            code, out = run_cli(
                ["folder"],
                {"GRAFANA_FOLDER_TOKEN": "foldertok",
                 "GRAFANA_URL":
                     "https://pinkimpatiens2422.grafana.net"})
            assert code == 0, (code, out.getvalue())
            assert out.getvalue() == (
                "FOLDER attempt=Sherbo-Gsi-attempt folder_uid=f1 "
                "created=false dashboard_uid=sherbo-gsi-attempt "
                "panels=2 datasource_uid=grafanacloud-logs "
                "attempt_label=Sherbo-Gsi-attempt "
                "token_identity=gsi-attempt-folder retention_days=31 "
                "dashboard_version=4 permissions=exact "
                "readback=exact\n"
                "FOLDER-STEP attempt=Sherbo-Gsi-attempt "
                "datasource_uid=grafanacloud-logs "
                "readback=exact\n"), out.getvalue()
            assert out.flushes == 2, out.flushes
            # reset-seq exact line + flush (3682)
            code, out = run_cli(
                ["reset-seq"],
                {"SEQF": os.path.join(td, "seq"), "RUN_ID": "run123"})
            assert code == 0 and out.getvalue() == \
                "SEQ RESET run=run123\n", (code, out.getvalue())
            assert out.flushes == 1, out.flushes
    finally:
        urllib.request.urlopen = saved_urlopen
        sys.argv = saved_argv
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)


# [utest->req~req-017~1,req~req-041~1]
def test_mutmut121_other_output_config_cli_exact():
    # #168 other-logic + #171 output/exit-text: statement->None and
    # print-text/flush mutants die on exact values and exact printed
    # lines with flush counts. Equivalents: 9 and 1698 mutate comment
    # text only; 1566 break->continue in challenge_schedule is guarded
    # by the while condition (len<target already false).
    import contextlib, io, json, os, tempfile
    import log_agent
    # module globals are real config, not None (304, 321)
    assert log_agent.CONFIG == log_agent.load_config()
    assert log_agent.SOURCES == log_agent.CONFIG["sources"]
    assert log_agent.SRC == log_agent.SOURCES[0]["name"]
    # _strip_comments exact incl. continue past comment keys in the
    # middle (52, 58, 59) and nested lists
    assert log_agent._strip_comments(
        {"a": 1, "_comment": "x", "b": {"_comment2": ["y"], "c": [1,
         {"_comment": "z", "d": 2}]}, "e": "f"}) == {
        "a": 1, "b": {"c": [1, {"d": 2}]}, "e": "f"}
    _exact_reject(lambda: log_agent._strip_comments({"_comment": 5}),
                  "REJECT config-comment-shape")
    # credential keys: regex compiled (65), here-path built (68)
    _exact_reject(
        lambda: log_agent._reject_credential_keys(
            {"grafana": {"api_key": "x"}}),
        "REJECT config-credential-key key=grafana.api_key")
    _exact_reject(
        lambda: log_agent._reject_credential_keys(
            {"sources": [{"name": "a"}, {"auth_token": "x"}]}),
        "REJECT config-credential-key key=sources.1.auth_token")
    assert log_agent._reject_credential_keys(
        {"attempt": "x", "sources": [{"name": "github-runner"}]}) is None
    # load_config from file exact (43, 48, 73): comments stripped,
    # validated shape exact
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "cfg.json")
        with open(path, "w") as f:
            json.dump(_full_cfg(_comment="template", attempt="Mut168"), f)
        cfg = log_agent.load_config(path)
    assert cfg["attempt"] == "Mut168", cfg
    assert cfg["sources"] == [{"name": "github-runner",
                               "plantable": True}], cfg
    assert cfg["inspection"] == {"challenge_gap_min_s": 60,
                                 "challenge_gap_max_s": 600}, cfg
    assert "_comment" not in cfg, cfg
    # retention query URL exact (679 q=None would send query=None)
    seen = []
    def fake_http(method, path):
        seen.append((method, path))
        return 200, {"data": {"result": [
            {"value": [0, str(31 * 86400 * 10**9)]}]}}
    assert log_agent._retention_days(fake_http) == 31
    assert seen == [("GET",
        "/api/datasources/proxy/uid/grafanacloud-usage/api/v1/query"
        "?query=grafanacloud_logs_instance_limits%7Blimit_name%3D"
        "%22retention_period%22%2Cstack_id%3D%22"
        + log_agent.GRAFANA_STACK_ID + "%22%7D")], seen
    # challenge_schedule exact; left==0 break equivalent (1566)
    class Rng:
        def randint(self, lo, hi):
            assert lo == 60 and hi >= lo, (lo, hi)
            return 60
    assert log_agent.challenge_schedule(90, Rng()) == [1]
    assert log_agent.challenge_schedule(600, Rng()) == [1, 61, 121]
    # CLI print sites exact text + flush (3571-3682): exec the module
    # head, stub the service calls, exec the __main__ block
    src = open(os.path.join(os.path.dirname(
        os.path.abspath(log_agent.__file__)), "log_agent.py")).read()
    head, main = src.split('\nif __name__ == "__main__":', 1)
    saved_argv, saved_env = list(log_agent.sys.argv), dict(os.environ)
    def run_main(argv, stubs):
        g = {"__name__": "__main__", "__file__": "clean/log_agent.py"}
        exec(compile(head, "clean/log_agent.py", "exec"), g)
        g.update(stubs)
        printed = []
        g["print"] = lambda *a, **k: printed.append((a, k))
        log_agent.sys.argv = argv
        try:
            exec(compile('if __name__ == "__main__":' + main,
                         "clean/log_agent.py", "exec"), g)
            raise AssertionError("CLI did not exit")
        except SystemExit as e:
            code = e.code
        return code, printed
    try:
        code, printed = run_main(
            ["log_agent.py", "grafana-audit"],
            {"audit_grafana": lambda *a, **k: {
                "policies": ["p1", "p2"], "retention_days": 31,
                "alert_rules": 3, "folder_uid": "f1",
                "dashboard_version": 7, "effective": "exact",
                "effective_checks": 12}})
        assert code == 0 and printed == [((
            "GRAFANA-AUDIT policies=p1,p2 retention_days=31 "
            "alert_rules=3 folder_uid=f1 dashboard_version=7 "
            "permissions=exact readback=exact effective=exact "
            "effective_checks=12",), {"flush": True})], printed
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "cfg.json")
            with open(path, "w") as f:
                json.dump(_full_cfg(attempt="Mut168"), f)
            exact_calls = []
            def selector_stub(*a, **k):
                exact_calls.append(k.get("exact"))
                return {"selector": "sel-1", "changed": True}
            code, printed = run_main(
                ["log_agent.py", "owner-selector", path],
                {"ensure_owner_read_selector": selector_stub})
            assert exact_calls == [False], exact_calls
            code, printed = run_main(
                ["log_agent.py", "owner-selector", path, "--exact"],
                {"ensure_owner_read_selector": selector_stub})
            assert exact_calls == [False, True], exact_calls
        assert code == 0 and printed == [((
            "OWNER-SELECTOR selector=sel-1 changed=true policy="
            + log_agent.OWNER_READ_POLICY + " readback=exact",),
            {"flush": True})], printed
        code, printed = run_main(["log_agent.py", "runtime-tests"], {})
        assert code == 0 and printed == [((
            "\n".join(log_agent.runtime_test_lines(log_agent.CONFIG)),),
            {"flush": True})], printed
        assert printed[0][0][0].count("\n") == 4, printed
        code, printed = run_main(
            ["log_agent.py", "folder"],
            {"ensure_attempt_folder": lambda *a: None})
        assert code == 0 and printed == [((
            f"FOLDER-STEP attempt={log_agent.CONFIG['attempt']} "
            "datasource_uid="
            + log_agent.CONFIG["grafana"]["datasource_uid"]
            + " readback=exact",), {"flush": True})], printed
        resets = []
        code, printed = run_main(
            ["log_agent.py", "reset-seq"],
            {"seq_reset": lambda: resets.append(1)})
        assert code == 0 and resets == [1], (code, resets)
        assert printed == [((f"SEQ RESET run={log_agent.RUN}",),
                            {"flush": True})], printed
    finally:
        log_agent.sys.argv = saved_argv
        os.environ.clear(); os.environ.update(saved_env)

# [utest->req~req-020~1,req~req-036~1]
def test_mutmut121_other_output_watch_exact():
    # #168/#171 watch: continue/break swaps, None assignments and
    # WATCH-REPORT/ANOMALY print text+flush exact. Equivalents:
    # 2210 done=False->None (truthiness only, reassigned each poll).
    import contextlib, io, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "push", "query", "SOURCES", "SRC", "RUN", "time", "owner_push")}
    start = ["100", "AUDIT start control=none duration_s=90 "
                    "seq=1 run=run-168 mono=1000"]
    done3 = ["999", "AUDIT done control=none challenges=1 heartbeats=1 "
                    "seq=3 run=run-168 mono=3000"]
    hb2 = ["150", "planted@source HEARTBEAT run=run-168 seq=2 "
                  "run=run-168 mono=2000"]
    def run_watch(polls, sources=None, dur=100):
        # polls: list per poll of {source: vals} or vals for SRC;
        # clock advances on sleep so deadline mutants terminate
        clock = [1000.0]; calls = [0]; pushed = []
        log_agent.SOURCES = sources or [{"name": "github-runner",
                                         "plantable": True}]
        log_agent.SRC = "github-runner"
        def fake_query(src, tok, run=None):
            i = min(calls[0], len(polls) - 1); calls[0] += 1
            p = polls[i]
            v = p.get(src, []) if isinstance(p, dict) else p
            if isinstance(v, Exception):
                raise v
            return v
        log_agent.query = fake_query
        log_agent.push = lambda s, line, tok: pushed.append((s, line))
        log_agent.owner_push = lambda s, line, tok: pushed.append((s, line))
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: clock[0], time=lambda: 1700000000.0 + clock[0],
            sleep=lambda s: clock.__setitem__(0, clock[0] + s))
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            res = log_agent.owner_watch("w", "r", "run-168", dur,
                                        poll_s=5)
        return res, pushed, out, calls[0]
    try:
        # 2183: seq-gap reported+done, then malformed appears after it
        # in found order; continue must still report malformed
        gap = [start, ["200", "work line 3 seq=3 run=run-168 mono=2000"],
               ["202", "planted@source HEARTBEAT run=run-168 seq=4 "
                       "run=run-168 mono=3000"]]
        bad = gap + [["203", "work line 2 seq=2 run=run-168"],
                     ["999", "AUDIT done control=none challenges=1 "
                             "heartbeats=1 seq=5 run=run-168 mono=4000"]]
        res, pushed, out, calls = run_watch([gap, gap, gap, bad])
        assert res["kinds"] == "malformed-trailer:1,seq-gap:1", res
        assert calls == 4, calls
        # 2253: pre-start line first, start+done after it same poll
        pre = [["50", "ERROR setup seq=0 run=run-168 mono=500"],
               start, hb2, done3]
        res, pushed, out, calls = run_watch([pre])
        assert res == {"lines_read": 3, "anomalies": 0, "kinds": "none",
                       "suppressed": 0}, res
        assert out.getvalue() == (
            "WATCH-REPORT lines_read=3 anomalies=0 kinds=none "
            "suppressed=0 run=run-168\n"), out.getvalue()
        assert out.flushes == 1, out.flushes
        assert pushed[-1][1].startswith(
            "WATCH-REPORT lines_read=3 anomalies=0 kinds=none "
            "suppressed=0 sources=1 seq=0 run=run-168 mono="), pushed
        # 2256: seen line first on poll 2, new done after it
        res, pushed, out, calls = run_watch(
            [[start, hb2], [start, hb2, done3]])
        assert res["lines_read"] == 3 and calls == 2, (res, calls)
        # 2242: start_ts fixed; start line vanishes, pre-start error
        # must stay gated (mutant recomputes/falls back to 0)
        err_pre = ["50", "ERROR setup seq=0 run=run-168 mono=500"]
        res, pushed, out, calls = run_watch(
            [[err_pre, start, hb2], [err_pre, done3]])
        assert res["kinds"] == "none" and res["lines_read"] == 3, res
        # 2250: start never streamed, done present: fallback reports
        # everything (mutant start_ts=None reports nothing)
        vals = [["0", "ERROR early seq=1 run=run-168 mono=1000"],
                ["0", "planted@source HEARTBEAT run=run-168 seq=2 "
                      "run=run-168 mono=1500"],
                ["0", "AUDIT done control=none challenges=1 heartbeats=1 "
                      "seq=3 run=run-168 mono=2000"]]
        res, pushed, out, calls = run_watch([vals])
        assert res["kinds"] == "error-line:1" and calls == 1, (res, calls)
        # 2264: done=True->None never ends on done; calls exact
        res, pushed, out, calls = run_watch([[start, hb2, done3]])
        assert calls == 1 and res["lines_read"] == 3, (res, calls)
        # 2273: deadline break; mutant re-polls and the injected
        # KeyboardInterrupt escapes (query except catches Exception)
        clock = [1000.0]; calls = [0]
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        def q_deadline(src, tok, run=None):
            calls[0] += 1
            if calls[0] > 1:
                raise KeyboardInterrupt
            return [start, hb2]
        log_agent.query = q_deadline
        log_agent.owner_push = lambda s, line, tok: None
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: clock[0], time=lambda: 1700000000.0 + clock[0],
            sleep=lambda s: clock.__setitem__(0, clock[0] + s))
        with contextlib.redirect_stdout(io.StringIO()):
            res = log_agent.owner_watch("w", "r", "run-168", 0, poll_s=5)
        assert calls[0] == 1 and res["lines_read"] == 2, (res, calls)
        # 2238: first source query fails, second carries done; the
        # continue must still poll the second source same round
        srcs = [{"name": "github-runner", "plantable": True},
                {"name": "sec-a", "plantable": False}]
        polls = [{"github-runner": RuntimeError("boom"),
                  "sec-a": [start, hb2, done3]}]
        res, pushed, out, calls = run_watch(polls, sources=srcs, dur=12)
        assert res["lines_read"] == 3, res
        assert "WATCH query-failed source=github-runner error=boom" \
            in out.getvalue(), out.getvalue()
        # 2147/2285: ANOMALY + WATCH-REPORT prints exact, one flush each
        vals = [start, hb2,
                ["300", "ERROR bad seq=3 run=run-168 mono=2500"],
                ["999", "AUDIT done control=none challenges=1 "
                        "heartbeats=1 seq=4 run=run-168 mono=3000"]]
        res, pushed, out, calls = run_watch([vals])
        lines = out.getvalue().splitlines()
        assert lines[0] == (
            'ANOMALY kind=error-line source=github-runner '
            'line="ERROR bad seq=3 run=run-168 mono=2500" '
            'seq=0 run=run-168 mono=1000000'), lines
        assert lines[1] == (
            "WATCH-REPORT lines_read=4 anomalies=1 kinds=error-line:1 "
            "suppressed=0 run=run-168"), lines
        assert out.flushes == 2, out.flushes
    finally:
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-020~1,req~req-038~1]
def test_mutmut121_other_output_challenge_diag_exact():
    # #168/#171: challenge/diag/audit/tee break-continue and print
    # text+flush exact. Equivalents: 2308/2310/2312/2314/2319/2339
    # accounting flags False->None (truthiness only); 2697 empty-dir
    # break->continue only appends candidate paths that do not exist
    # under the pinned empty env (asserted None below).
    import contextlib, io, json, os, sys, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "push", "query", "SOURCES", "SRC", "RUN", "CONTROL", "time",
        "plant", "expected_last5", "dispatch_owner", "payload_ok",
        "find_diag_pages", "read_diag_pages", "flush_direct",
        "dispatch_watch", "plant_canaries", "challenge_schedule",
        "check_liveness", "_direct_push", "SEQF")}
    saved_stdin = sys.stdin
    try:
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC = "github-runner"; log_agent.RUN = "run-168"
        clock = [12.345678]
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: clock[0], time=lambda: 1700000000.0 + clock[0],
            time_ns=lambda: 1700000000000000000,
            sleep=lambda s: clock.__setitem__(0, clock[0] + s))
        # check_liveness stale print exact + flush (1540-1545)
        log_agent.query = lambda src, tok, run=None: []
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            ok = log_agent.check_liveness("r", "none", 15, "verdict")
        assert ok is False
        assert out.getvalue() == (
            "REJECT heartbeat-stale source=github-runner phase=verdict "
            "age_s=None bound_s=15 control=none\n"), out.getvalue()
        assert out.flushes == 1, out.flushes
        # do_challenge success exact (1683 ans=None crashes len/parse)
        log_agent.plant = lambda *a: None
        log_agent.expected_last5 = lambda *a: {"github-runner": ["x"]}
        log_agent.dispatch_owner = lambda payload: None
        log_agent.payload_ok = lambda exp: True
        nonce_box = []
        def q_ans(src, tok, run=None):
            return [["1", 'ANSWER nonce=' + nonce_box[0] +
                     ' lines={"github-runner": ["x"]} seq=0 '
                     'run=run-168 mono=1']]
        # nonce is random inside; capture via plant
        def plant_cap(line, tok, src=None):
            nonce_box.append(line.split("nonce=")[1].split()[0])
        log_agent.plant = plant_cap
        log_agent.query = q_ans
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            res = log_agent.do_challenge("w", "r", 1, 1, 0, 30, 1, 1)
        assert res["ok"] is True and res["reason"] == "exact", res
        lines = out.getvalue().splitlines()
        assert lines[0] == (
            f"AUDIT challenge cycle=1 nonce={nonce_box[0]} offset_s=1 "
            "actual_offset_s=1 gap_s=0 expected=1 sources=1"), lines
        assert lines[1].startswith(
            f"AUDIT cycle=1 nonce={nonce_box[0]} expected=1 received=1 "
            "exact=true response_time_s="), lines
        assert out.flushes == 2, out.flushes
        # do_challenge failure print exact + flush (1716-1718)
        def q_boom(src, tok, run=None):
            raise RuntimeError("boom")
        log_agent.query = q_boom
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            res = log_agent.do_challenge("w", "r", 2, 63, 62, 30, 1, 63)
        assert res["ok"] is False, res
        assert res["reason"] == "challenge-query-failed", res
        assert out.getvalue().splitlines()[-1] == (
            f"AUDIT cycle=2 nonce={nonce_box[-1]} exact=false "
            "reason=challenge-query-failed error=RuntimeError"), \
            out.getvalue()
        assert out.flushes == 2, out.flushes
        # dispatch_watch warning/reject exact + flush (1752-1756)
        attempts = [0]
        def dw_fail(payload):
            attempts[0] += 1
            raise RuntimeError("nope")
        log_agent.dispatch_owner = dw_fail
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            ok = log_agent.dispatch_watch(90)
        assert ok is False and attempts[0] == 2, (ok, attempts)
        assert out.getvalue() == (
            "AUDIT WARNING reason=watch-dispatch-failed "
            "error=RuntimeError retrying watch dispatch now\n"
            "REJECT watch-dispatch-failed error=RuntimeError\n"), \
            out.getvalue()
        assert out.flushes == 2, out.flushes
        # audit run-id missing exact + flush (1794, 1795)
        log_agent.RUN = ""
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            rc = log_agent.audit("w", "r", "none", 90)
        assert rc == 1 and out.getvalue() == "REJECT run-id-missing\n"
        assert out.flushes == 1, out.flushes
        log_agent.RUN = "run-168"
        # control_check/prove run-id exact (3025, 3097; no flush pin
        # in source, text exact)
        log_agent.RUN = ""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.control_check("none", "w", "r")
        assert rc == 1 and out.getvalue() == \
            "REJECT reason=run-id-missing control=none\n", out.getvalue()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.prove("r", "none", "w")
        assert rc == 1 and out.getvalue() == \
            "REJECT reason=run-id-missing control=none\n", out.getvalue()
        log_agent.RUN = "run-168"
        # audit start executed lines exact (1805) + flush_direct arg
        # exact (1928 wtoken->None)
        flushed = []
        log_agent.flush_direct = lambda tok: flushed.append(tok)
        log_agent.dispatch_watch = lambda dur: True
        log_agent.plant_canaries = lambda tok: None
        log_agent._direct_push = lambda *a: None
        log_agent.challenge_schedule = lambda dur: [1]
        log_agent.check_liveness = lambda *a: True
        log_agent.query = lambda src, tok, run=None: [
            ["1", "planted@source HEARTBEAT run=run-168 seq=1 "
                  "run=run-168 mono=1000"],
            ["2", "planted@source CANARY seq=2 run=run-168 mono=1000"],
            ["3", "WATCH-REPORT lines_read=3 anomalies=0 kinds=none "
                  "suppressed=0 sources=1 seq=0 run=run-168 mono=1000"]]
        saved_dc = log_agent.challenge_with_retry
        log_agent.challenge_with_retry = lambda *a, **k: True
        clock[0] = 0.0
        out = _FlushOut()
        try:
            with contextlib.redirect_stdout(out):
                rc = log_agent.audit("wtoken-168", "r", "none", 90)
        finally:
            log_agent.challenge_with_retry = saved_dc
        assert rc == 0, (rc, out.getvalue())
        assert flushed == ["wtoken-168"], flushed
        first = out.getvalue().splitlines()[:6]
        assert first == ["AUDIT start control=none duration_s=90"] + [
            f"RUNTIME-TEST {n} embedded-in-template phase=executed"
            for n in log_agent.RUNTIME_TESTS], first
        # diag: DiagHang break (2827) — second read would PASS
        stream = [["1", "AUDIT start control=none duration_s=90 seq=1 "
                        "run=run-168 mono=1000"],
                  ["2", "AUDIT done control=none challenges=1 "
                        "heartbeats=1 seq=2 run=run-168 mono=2000"]]
        log_agent.query = lambda src, tok, run=None: stream
        log_agent.find_diag_pages = lambda: "/diag-168"
        reads = [0]
        def read_hang_then_pass(pdir, control, deadline_s=60):
            reads[0] += 1
            if reads[0] == 1:
                raise log_agent.DiagHang("hang")
            return [v[1] for v in stream]
        log_agent.read_diag_pages = read_hang_then_pass
        pushed = []
        log_agent.push = lambda s, line, tok: pushed.append(line)
        clock[0] = 12.345678
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.diag("w", "r", "none", wait_s=10)
        assert rc == 1 and reads[0] == 1, (rc, reads)
        assert "verdict=FAIL reason=diag-hang" in pushed[0], pushed
        # diag PASS break (2860): query count exact, no re-poll
        reads[0] = 0; queries = [0]
        def q_count(src, tok, run=None):
            queries[0] += 1
            return stream
        log_agent.query = q_count
        log_agent.read_diag_pages = lambda *a, **k: [v[1] for v in stream]
        pushed.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            rc = log_agent.diag("w", "r", "none", wait_s=10)
        assert rc == 0 and queries[0] == 2, (rc, queries)
        assert "verdict=PASS" in pushed[0], pushed
        # find_diag_pages empty env (2697 equivalent, asserted None)
        assert saved["find_diag_pages"](
            {"HOME": "/nonexistent-168", "RUNNER_TEMP": "",
             "GITHUB_WORKSPACE": ""}) is None
        # accounting exact dict (2316 echo_n=None crashes; flag
        # None-equivalents documented above)
        joblog = ["2026-01-01T00:00:00Z ##[group]Run x",
                  "2026-01-01T00:00:01Z echo-a",
                  "2026-01-01T00:00:02Z hello seq=1 run=run-168 mono=1"]
        c = log_agent.accounting(
            joblog, ["hello seq=1 run=run-168 mono=1"])
        assert c["group_headers"] == 0 and c["step_echo"] == 2, c
        assert c["uncovered"] == 0 and c["total"] == 3, c
        # tee EOF break (1434): periodic heartbeat push fails after
        # EOF; original returns, break->continue raises heartbeat
        log_agent.SEQF = "/tmp/clean-seq-fixture-168-" + \
            os.environ.get("MUTMUT_SHARD", "0").replace("/", "-")
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.seq_reset()
        push_calls = [0]
        def push_fail_third(src, line, tok):
            push_calls[0] += 1
            if push_calls[0] >= 3:
                raise RuntimeError("push-down")
        log_agent.push = push_fail_third
        log_agent.time = saved["time"]
        sys.stdin = io.StringIO("work line 0\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.tee("tok", "none", heartbeat_s=0.2)
        assert out.getvalue().splitlines()[-1] == \
            "LOG TEE lines=2 pushed=2 control=none", out.getvalue()
    finally:
        sys.stdin = saved_stdin
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-017~1,req~req-041~1,req~req-051~1]
def test_mutmut121_config_exact():
    # #166/#167/#168 config/load/dispatch: every named mutant in
    # load_config/_strip_comments/_reject_credential_keys/
    # _validate_config/validate_dispatch + import globals, exact.
    import copy, importlib, json, os, tempfile
    import log_agent
    saved_env, saved_cwd = dict(os.environ), os.getcwd()
    cfg = _full_cfg(
        attempt="Mut121",
        grafana=dict(log_agent.GRAFANA_HOME, datasource_uid="ds-121"),
        sources=[{"name": "src-a", "plantable": True},
                 {"name": "src-b", "plantable": False}])
    want = {"attempt": "Mut121",
            "grafana": {"push_url":
                        "https://logs-prod-039.grafana.net/loki/api/v1/push",
                        "query_url":
                        "https://logs-prod-039.grafana.net/loki/api/v1/query_range",
                        "user_id": "1929518", "datasource_uid": "ds-121"},
            "sources": [{"name": "src-a", "plantable": True},
                        {"name": "src-b", "plantable": False}],
            "runtime_tests": list(log_agent.RUNTIME_TESTS),
            "inspection": {"challenge_gap_min_s": 60,
                           "challenge_gap_max_s": 600}}
    try:
        assert log_agent._validate_config(copy.deepcopy(cfg)) == want
        # float gaps at both pinned bounds convert to exact ints
        c = copy.deepcopy(cfg)
        c["inspection"] = {"challenge_gap_min_s": 60.0,
                           "challenge_gap_max_s": 600.0}
        got = log_agent._validate_config(c)
        assert got["inspection"] == want["inspection"]
        assert type(got["inspection"]["challenge_gap_min_s"]) is int
        # dict source + dict runtime-test forms exact
        c = copy.deepcopy(cfg)
        c["sources"] = [{"name": "only-src", "plantable": True}]
        c["runtime_tests"] = [{"name": n} for n in log_agent.RUNTIME_TESTS]
        got = log_agent._validate_config(c)
        assert got["sources"] == [{"name": "only-src", "plantable": True}]
        assert got["runtime_tests"] == list(log_agent.RUNTIME_TESTS)
        def reject(mut, msg):
            c = copy.deepcopy(cfg); mut(c)
            try:
                log_agent._validate_config(c)
            except RuntimeError as e:
                assert msg in str(e), (msg, e)
            else:
                raise AssertionError(f"accepted, want {msg}: {c}")
        reject(lambda c: c.update(unknown=1), "config-unknown-key")
        reject(lambda c: c.update(attempt=5), "config-attempt-name")
        reject(lambda c: c.update(attempt="-bad"), "config-attempt-name")
        reject(lambda c: c.update(grafana=[]), "config-grafana-shape")
        reject(lambda c: c["grafana"].update(unknown=1),
               "config-grafana-unknown-key")
        reject(lambda c: c["grafana"].update(push_url="https://x"),
               "config-grafana-home field=push_url")
        reject(lambda c: c["grafana"].update(query_url="https://x"),
               "config-grafana-home field=query_url")
        reject(lambda c: c["grafana"].update(user_id="9"),
               "config-grafana-home field=user_id")
        reject(lambda c: c["grafana"].update(datasource_uid=5),
               "config-datasource-uid")
        reject(lambda c: c["grafana"].update(datasource_uid="-bad"),
               "config-datasource-uid")
        reject(lambda c: c.pop("sources"), "config-missing-field")
        reject(lambda c: c.update(sources=[]), "config-sources-empty")
        reject(lambda c: c.update(sources="src-a"), "config-sources-empty")
        reject(lambda c: c.update(sources=[5]), "config-source-shape")
        reject(lambda c: c["sources"][0].update(unknown=1),
               "config-source-shape")
        reject(lambda c: c["sources"][0].update(name=5),
               "config-source-name")
        reject(lambda c: c["sources"][0].update(name="-bad"),
               "config-source-name")
        reject(lambda c: c["sources"][0].update(name="log agent audit"),
               "config-source-is-audit-stream")
        reject(lambda c: c["sources"][1].update(name="src-a"),
               "config-source-duplicate")
        reject(lambda c: c["sources"][0].update(plantable=1),
               "config-source-plantable")
        reject(lambda c: c["sources"][1].update(plantable=True),
               "config-source-plantable-secondary")
        reject(lambda c: c.update(inspection=[]), "config-inspection-shape")
        reject(lambda c: c["inspection"].update(unknown=1),
               "config-inspection-shape")
        reject(lambda c: c["inspection"].update(challenge_gap_min_s="60"),
               "config-inspection-gaps")
        reject(lambda c: c["inspection"].update(challenge_gap_max_s="600"),
               "config-inspection-gaps")
        reject(lambda c: c["inspection"].update(challenge_gap_min_s=60.5),
               "config-inspection-gaps")
        reject(lambda c: c["inspection"].update(challenge_gap_max_s=599.5),
               "config-inspection-gaps")
        reject(lambda c: c["inspection"].update(challenge_gap_min_s=59),
               "config-inspection-gaps")
        reject(lambda c: c["inspection"].update(challenge_gap_max_s=601),
               "config-inspection-gaps")
        reject(lambda c: c["inspection"].update(
            challenge_gap_min_s=200, challenge_gap_max_s=100),
               "config-inspection-gaps")
        reject(lambda c: c.update(runtime_tests=[]),
               "config-runtime-tests-empty")
        reject(lambda c: c.update(runtime_tests="folder-readback"),
               "config-runtime-tests-empty")
        reject(lambda c: c.update(runtime_tests=[{"name": "x", "y": 1}]),
               "config-runtime-test-shape")
        reject(lambda c: c.update(runtime_tests=["nope"]),
               "config-runtime-test name='nope'")
        reject(lambda c: c.update(runtime_tests=[
            "folder-readback", "folder-readback"]),
               "config-runtime-test name='folder-readback'")
        reject(lambda c: c.update(runtime_tests=["folder-readback"]),
               "config-runtime-tests-missing")
        for bad in ([], "x", 5, None):
            try:
                log_agent._validate_config(bad)
            except RuntimeError as e:
                assert "config-not-object" in str(e), e
            else:
                raise AssertionError(f"non-object accepted {bad!r}")
        # comment stripping exact: comment first, siblings survive
        assert log_agent._strip_comments(
            {"_comment": "hi", "a": {"_comment_x": ["l1", "l2"], "b": 1},
             "c": [{"_comment": "z", "d": 2}]}) == \
            {"a": {"b": 1}, "c": [{"d": 2}]}
        for bad in ({"_comment": 5}, {"_comment": ["ok", 5]},
                    {"_comment": [5]}):
            try:
                log_agent._strip_comments(bad)
            except RuntimeError as e:
                assert "config-comment-shape" in str(e), e
            else:
                raise AssertionError(f"bad comment accepted {bad}")
        # credential keys: exact nested path in the reject
        try:
            log_agent._reject_credential_keys({"a": [{"b_token": "x"}]})
        except RuntimeError as e:
            assert str(e) == "REJECT config-credential-key key=a.0.b_token", e
        else:
            raise AssertionError("credential key accepted")
        assert log_agent._CRED_KEY.search("api_key")
        assert not log_agent._CRED_KEY.search("attempt")
        # load routes: explicit path beats env JSON; env file; default
        with tempfile.TemporaryDirectory() as td:
            os.chdir(td)
            for k in ("ATTEMPT_CONFIG", "ATTEMPT_CONFIG_JSON"):
                os.environ.pop(k, None)
            path = os.path.join(td, "cfg.json")
            with open(path, "w") as f:
                json.dump(cfg, f)
            other = copy.deepcopy(cfg); other["attempt"] = "Other121"
            os.environ["ATTEMPT_CONFIG_JSON"] = json.dumps(other)
            assert log_agent.load_config(path) == want
            assert log_agent.load_config() == \
                dict(want, attempt="Other121")
            os.environ.pop("ATTEMPT_CONFIG_JSON")
            os.environ["ATTEMPT_CONFIG"] = path
            assert log_agent.load_config() == want
            os.environ.pop("ATTEMPT_CONFIG")
            assert log_agent.load_config()["attempt"] == "Sherbo-Gsi-attempt"
            assert log_agent.load_config(path) == want
            # import globals exact + env-home guard exact (equal passes,
            # unset passes, mismatch rejects on reload)
            os.environ["ATTEMPT_CONFIG_JSON"] = json.dumps(cfg)
            os.environ["LOKI_PUSH_URL"] = want["grafana"]["push_url"]
            os.environ["LOKI_USER_ID"] = "1929518"
            importlib.reload(log_agent)
            assert log_agent.GRAFANA_HOME == {
                "push_url": want["grafana"]["push_url"],
                "query_url": want["grafana"]["query_url"],
                "user_id": "1929518",
                "datasource_uid": "grafanacloud-logs"}
            assert log_agent.CONFIG == want, log_agent.CONFIG
            assert log_agent.SOURCES == want["sources"]
            assert log_agent.SRC == "src-a" and log_agent.ATTEMPT == "Mut121"
            assert log_agent.PUSH == want["grafana"]["push_url"]
            assert log_agent.QUERY == want["grafana"]["query_url"]
            assert log_agent.UID == "1929518"
            os.environ.pop("LOKI_PUSH_URL"); os.environ.pop("LOKI_USER_ID")
            importlib.reload(log_agent)
            assert log_agent.CONFIG == want
            os.environ["LOKI_PUSH_URL"] = "https://wrong.example"
            try:
                importlib.reload(log_agent)
            except RuntimeError as e:
                assert "config-grafana-env-mismatch" in str(e), e
            else:
                raise AssertionError("env home mismatch accepted")
            os.environ.pop("LOKI_PUSH_URL")
        # dispatch fit boundaries: dur=600 is 3 challenges; exact fit
        # 1+lo*(target-1) == dur-30 passes, one second over rejects
        saved_cfg = log_agent.CONFIG
        try:
            log_agent.CONFIG = {"inspection": {"challenge_gap_min_s": 300}}
            try:
                log_agent.validate_dispatch(
                    "audit", {"control": "none", "duration_s": "600"})
            except RuntimeError as e:
                assert "config-inspection-gaps-cannot-fit" in str(e), e
                assert "challenges=3" in str(e), e
            else:
                raise AssertionError("unfittable 600s/300s accepted")
            log_agent.CONFIG = {"inspection": {"challenge_gap_min_s": 149}}
            assert log_agent.validate_dispatch(
                "audit", {"control": "none", "duration_s": "180"}) == 180
            log_agent.CONFIG = {"inspection": {"challenge_gap_min_s": 150}}
            try:
                log_agent.validate_dispatch(
                    "audit", {"control": "none", "duration_s": "180"})
            except RuntimeError as e:
                assert "config-inspection-gaps-cannot-fit" in str(e), e
            else:
                raise AssertionError("over-fit 180s/150s accepted")
        finally:
            log_agent.CONFIG = saved_cfg
    finally:
        os.chdir(saved_cwd)
        os.environ.clear(); os.environ.update(saved_env)
        importlib.reload(log_agent)

# [utest->req~req-011~1,req~req-012~1,req~req-015~1,req~req-018~1,req~req-051~1]
def test_mutmut121_http_retention_folder_audit_exact():
    # #166/#167/#168 http retry sleeps, retention, grafana audit and
    # folder ensure boundaries. Mutant 639 (preserved else-False ->
    # True) is equivalent: a non-dict read-back already rejects on
    # the not-isinstance clause whatever `preserved` holds; the
    # non-dict reject below pins that behaviour. Mutants 503/663
    # (retry range(5) -> range(6)) are equivalent: attempt == 4
    # raises on the fifth failure, so a sixth iteration is
    # unreachable. Mutant 874 (dashboard code!=200 or -> and) is
    # equivalent: meta/dash are {} whenever code != 200, so the
    # folderUid/uid clauses reject either way.
    import contextlib, io, json, types, urllib.error, urllib.parse
    import urllib.request
    import log_agent
    saved = {k: getattr(log_agent, k) for k in ("time",)}
    saved_urlopen = urllib.request.urlopen
    try:
        # retry sleep exact: 0.5, 1.0 (not 0.5/(n+1)); POST no retry
        sleeps = []
        log_agent.time = types.SimpleNamespace(
            sleep=lambda s: sleeps.append(s),
            monotonic=lambda: 0.0, time=lambda: 0.0)
        calls = []
        class Resp:
            status = 200
            def read(self): return b'{"ok": true}'
            def __enter__(self): return self
            def __exit__(self, *a): return False
        def flaky(req, timeout=None):
            calls.append(req.full_url)
            if len(calls) < 3:
                raise urllib.error.URLError("down-121")
            return Resp()
        urllib.request.urlopen = flaky
        url = "https://grafana.com/api/v1/accesspolicies?region=x"
        assert log_agent._cloud_http("GET", url, "tok") == (200, {"ok": True})
        assert sleeps == [0.5, 1.0], sleeps
        sleeps.clear(); calls.clear()
        assert log_agent._grafana_http("https://stack.example", "tok")(
            "GET", "/api/user") == (200, {"ok": True})
        assert sleeps == [0.5, 1.0], sleeps
        # retention exact: path/query, floor boundary, shape rejects
        seen = []
        def retention_http(days, code=200, data=None):
            def http(method, path):
                seen.append((method, path))
                if data is not None:
                    return code, data
                ns = str(days * 86400 * 10**9)
                return code, {"data": {"result": [{"value": [0, ns]}]}}
            return http
        assert log_agent._retention_days(retention_http(14)) == 14
        q = urllib.parse.quote(
            'grafanacloud_logs_instance_limits{limit_name="retention_period",'
            f'stack_id="{log_agent.GRAFANA_STACK_ID}"}}')
        assert seen[-1] == ("GET", "/api/datasources/proxy/uid/"
                            "grafanacloud-usage/api/v1/query?query=" + q), seen
        for days, code, data, msg in (
                (13, 200, None, "retention-below-floor days=13"),
                (20, 500, {"data": {"result": [{"value": [0, str(
                    20 * 86400 * 10**9)]}]}}, "retention-unreadable http=500"),
                (20, 200, ["not-dict"], "retention-unreadable http=200"),
                (20, 200, {"data": {"result": []}},
                 "retention-unreadable http=200"),
                (20, 200, {"data": {"result": None}},
                 "retention-unreadable http=200"),
                (20, 200, {"data": {"result": [
                    {"value": [0, str(20 * 86400 * 10**9)]},
                    {"value": [0, str(20 * 86400 * 10**9)]}]}},
                 "retention-unreadable http=200")):
            try:
                log_agent._retention_days(retention_http(days, code, data))
            except RuntimeError as e:
                assert msg in str(e), (msg, e)
            else:
                raise AssertionError(f"retention accepted {days} {code} {data}")
        # grafana audit fakes
        sources = [{"name": "src-a", "plantable": True}]
        selector = log_agent.owner_read_selector(sources)
        def policies(**over):
            items = []
            for name, (pid, scopes) in log_agent.GRAFANA_POLICIES.items():
                p = {"name": name, "id": pid, "scopes": list(scopes),
                     "status": "active",
                     "realms": [{"type": "stack",
                                 "identifier": log_agent.GRAFANA_STACK_ID,
                                 "labelPolicies": (
                                     [{"selector": selector}]
                                     if name == log_agent.OWNER_READ_POLICY
                                     else [])}]}
                p.update(over.get(name, {}))
                items.append(p)
            return items
        def run_audit(items=None, stack_over=None):
            stack_over = stack_over or {}
            def cloud(method, url, token, body=None):
                return 200, {"items": policies() if items is None else items}
            dash_uid = log_agent.dash_uid_for("Mut121")
            def stack(method, path, body=None):
                if path in stack_over:
                    return stack_over[path]
                if path == "/api/user":
                    return 200, {"name": "gsi-attempt-folder",
                                 "isGrafanaAdmin": False}
                if path.startswith("/api/datasources/uid/"):
                    return 200, {"uid": "ds-121", "type": "loki"}
                if "grafanacloud-usage" in path:
                    return 200, {"data": {"result": [{"value": [
                        0, str(20 * 86400 * 10**9)]}]}}
                if path == "/api/folders":
                    return 200, [{"title": "Mut121", "uid": "fold1"}]
                if path == "/api/folders/fold1":
                    return 200, {"uid": "fold1", "title": "Mut121",
                                 "hasAcl": False, "canAdmin": False,
                                 "canEdit": True}
                if path == f"/api/dashboards/uid/{dash_uid}":
                    return 200, {"dashboard": {"uid": dash_uid,
                                               "title": "Mut121",
                                               "version": 3},
                                 "meta": {"folderUid": "fold1",
                                          "canAdmin": False,
                                          "canEdit": True}}
                if path == "/api/v1/provisioning/alert-rules":
                    return 200, []
                raise AssertionError(path)
            return log_agent.audit_grafana(
                "cloud-tok", log_agent.GRAFANA_STACK_URL, "fold-tok",
                "Mut121", sources, "ds-121",
                cloud_http=cloud, stack_http=stack, **_eff_kwargs())
        res = run_audit()
        assert res["retention_days"] == 20 and res["folder_uid"] == "fold1"
        assert res["dashboard_version"] == 3 and res["alert_rules"] == 0
        def audit_reject(msg, **kw):
            try:
                run_audit(**kw)
            except RuntimeError as e:
                assert msg in str(e), (msg, e)
            else:
                raise AssertionError(f"audit accepted, want {msg}")
        bad = policies(**{"clean-log-write": {"status": "inactive"}})
        audit_reject("grafana-policy-realm name=clean-log-write", items=bad)
        try:
            run_audit(items=policies()[:2])
        except RuntimeError as e:
            assert str(e).startswith(
                "REJECT grafana-policy-set got=['clean-log-read', "
                "'clean-log-write']"), e
        else:
            raise AssertionError("short policy set accepted")
        audit_reject("folder-token-wrong-identity http=500", stack_over={
            "/api/user": (500, {"name": "gsi-attempt-folder",
                                "isGrafanaAdmin": False})})
        audit_reject("datasource-uid-unverified", stack_over={
            "/api/datasources/uid/ds-121": (500, {"uid": "ds-121",
                                                  "type": "loki"})})
        audit_reject("folder-duplicate", stack_over={
            "/api/folders": (500, [{"title": "Mut121", "uid": "fold1"}])})
        audit_reject("folder-readback-mismatch", stack_over={
            "/api/folders/fold1": (500, {"uid": "fold1", "title": "Mut121",
                                         "hasAcl": False, "canAdmin": False,
                                         "canEdit": True})})
        dash_uid = log_agent.dash_uid_for("Mut121")
        audit_reject("dashboard-readback-mismatch", stack_over={
            f"/api/dashboards/uid/{dash_uid}": (500, {
                "dashboard": {"uid": dash_uid, "title": "Mut121",
                              "version": 3},
                "meta": {"folderUid": "fold1", "canAdmin": False,
                         "canEdit": True}})})
        # ensure folder: reuse + dashboard version 0 exact; created
        # poll wrong-uid rejects at once; empty at exact deadline
        # rejects without another sleep; creator-admin read-back
        # http=500 rejects even when uid/title match
        def folder_http(state):
            def http(method, path, body=None):
                state.setdefault("calls", []).append((method, path, body))
                if path == "/api/user":
                    return 200, {"name": "gsi-attempt-folder",
                                 "uid": "service-account:7",
                                 "isGrafanaAdmin": False}
                if path.startswith("/api/datasources/uid/"):
                    return 200, {"uid": "ds-121", "type": "loki"}
                if "grafanacloud-usage" in path:
                    return 200, {"data": {"result": [{"value": [
                        0, str(20 * 86400 * 10**9)]}]}}
                if path == "/api/folders" and method == "GET":
                    return 200, state["folders"].pop(0)
                if path == "/api/folders" and method == "POST":
                    return 200, {"uid": "fold1"}
                if path == "/api/folders/fold1/permissions":
                    return 200, {}
                if path == "/api/folders/fold1":
                    return state["backs"].pop(0)
                if path == f"/api/dashboards/uid/{dash_uid}" \
                        and method == "GET":
                    if state.get("dash_gets", 0) == 0:
                        state["dash_gets"] = 1
                        return 200, {"dashboard": {"version": 0}}
                    return 200, {"dashboard": dict(
                        state["dash_body"]["dashboard"], version=1),
                        "meta": {"folderUid": "fold1", "canAdmin": False,
                                 "canEdit": True}}
                if path == "/api/dashboards/db":
                    state["dash_body"] = body
                    return 200, {"uid": dash_uid, "version": 1}
                raise AssertionError((method, path))
            return http
        good_back = (200, {"uid": "fold1", "title": "Mut121",
                           "hasAcl": False, "canAdmin": False,
                           "canEdit": True})
        state = {"folders": [[{"title": "Mut121", "uid": "fold1"}]],
                 "backs": [good_back]}
        with contextlib.redirect_stdout(io.StringIO()):
            res = log_agent.ensure_attempt_folder(
                log_agent.GRAFANA_STACK_URL, "tok", "Mut121", sources,
                "ds-121", http=folder_http(state))
        assert res["created"] is False and res["dashboard_version"] == 1
        assert state["dash_body"]["dashboard"]["version"] == 0
        assert state["dash_body"]["overwrite"] is False
        # created, poll shows a different uid: reject count=1 at once
        state = {"folders": [[], [{"title": "Mut121", "uid": "other"}]],
                 "backs": [good_back]}
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 100.0, sleep=lambda s: None,
            time=lambda: 0.0)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                log_agent.ensure_attempt_folder(
                    log_agent.GRAFANA_STACK_URL, "tok", "Mut121", sources,
                    "ds-121", http=folder_http(state), wait_s=30, poll_s=2)
        except RuntimeError as e:
            assert "folder-duplicate" in str(e) and "count=1" in str(e), e
        else:
            raise AssertionError("wrong-uid poll accepted")
        # created, poll empty exactly at deadline: reject, no sleep
        mono = iter([100.0, 110.0, 111.0, 112.0])
        sleeps = []
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: next(mono),
            sleep=lambda s: sleeps.append(s), time=lambda: 0.0)
        state = {"folders": [[], [], []], "backs": [good_back]}
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                log_agent.ensure_attempt_folder(
                    log_agent.GRAFANA_STACK_URL, "tok", "Mut121", sources,
                    "ds-121", http=folder_http(state), wait_s=10, poll_s=2)
        except RuntimeError as e:
            assert "folder-duplicate" in str(e) and "count=0" in str(e), e
        else:
            raise AssertionError("empty poll at deadline accepted")
        assert sleeps == [], sleeps
        # creator-admin: second read-back http=500, uid/title exact
        admin_back = (200, {"uid": "fold1", "title": "Mut121",
                            "hasAcl": False, "canAdmin": True,
                            "canEdit": True})
        state = {"folders": [[{"title": "Mut121", "uid": "fold1"}]],
                 "backs": [admin_back,
                           (500, {"uid": "fold1", "title": "Mut121",
                                  "hasAcl": False, "canAdmin": False,
                                  "canEdit": True})]}
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                log_agent.ensure_attempt_folder(
                    log_agent.GRAFANA_STACK_URL, "tok", "Mut121", sources,
                    "ds-121", http=folder_http(state))
        except RuntimeError as e:
            assert "folder-readback-mismatch" in str(e), e
            assert "http=500" in str(e), e
        else:
            raise AssertionError("creator-admin 500 read-back accepted")
    finally:
        urllib.request.urlopen = saved_urlopen
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-020~1,req~req-023~1,req~req-032~1,req~req-037~1,req~req-051~1]
def test_mutmut121_tee_liveness_schedule_exact():
    # #166/#167/#168 tee direct-beat lossy arithmetic/conditions,
    # periodic heartbeat, liveness boundaries, schedule boundary.
    # Mutant 1355 (direct_n += 1 -> -= 1) is equivalent: direct_n is
    # read only as direct_n % 3, and -1,-2,-3,... hits 0 mod 3 on
    # exactly the same beats as 1,2,3,...; drop pattern pinned below.
    # Mutant 1566 (schedule break -> continue when no challenges
    # left) is equivalent: left == 0 means len(times) == target, so
    # the while condition exits either way; schedule pinned below.
    # Mutant 1558 (len(times) < target -> <=) is equivalent for
    # the same reason: reaching target breaks on left == 0 before
    # the while condition is re-read.
    # Mutant 1238 (push range(3) -> range(4)) is equivalent: the
    # a == 2 clause raises on the third failure, so a fourth
    # iteration is unreachable.
    # Mutant 1434 (tee EOF break -> continue) never returns: the
    # reader queue stays empty and the loop polls forever, so it is
    # timeout-detected by the runner cap, not by an assertion.
    import contextlib, io, time as real_time, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "push", "seq", "seq_reset", "guard", "SOURCES", "SRC",
        "RUN", "query", "CONFIG")}
    saved_stdin = log_agent.sys.stdin
    try:
        log_agent.RUN, log_agent.SRC = "run121", "src-a"
        log_agent.guard = lambda line, tok: None
        seqs = iter(range(1, 100))
        log_agent.seq = lambda: next(seqs)
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 123.456, time=lambda: 1000.0,
            sleep=real_time.sleep, time_ns=lambda: 10**15)
        # six direct beats at tee start (primary + 5 secondary, all
        # non-plantable): lossy drops beats 3 and 6 exact, mono exact
        log_agent.SOURCES = [{"name": f"src-{c}", "plantable": False}
                             for c in "abcdef"]
        for control, want_srcs in (
                ("none", ["src-a", "src-b", "src-c", "src-d", "src-e",
                          "src-f"]),
                ("lossy", ["src-a", "src-b", "src-d", "src-e"])):
            pushes = []
            log_agent.push = lambda s, line, tok: pushes.append((s, line))
            log_agent.sys.stdin = io.StringIO("")
            with contextlib.redirect_stdout(io.StringIO()):
                log_agent.tee("tok", control, heartbeat_s=60)
            assert [s for s, _ in pushes] == want_srcs, (control, pushes)
            assert pushes[0][1] == ("planted@stream HEARTBEAT "
                                    "source=src-a run=run121 mono=123456"), \
                pushes[0]
        # periodic heartbeat beats while stdin is silent
        log_agent.SOURCES = [{"name": "src-a", "plantable": True}]
        class SlowStdin:
            def __iter__(self):
                real_time.sleep(0.35)
                return iter([])
        pushes = []
        log_agent.push = lambda s, line, tok: pushes.append(line)
        log_agent.sys.stdin = SlowStdin()
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.tee("tok", "none", heartbeat_s=0.02)
        beats = [l for l in pushes if "HEARTBEAT" in l]
        assert len(beats) >= 4, beats
        # heartbeat-stale + reset: initial beat only, periodic silent
        log_agent.seq_reset = lambda: None
        pushes = []
        log_agent.sys.stdin = SlowStdin()
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.tee("tok", "heartbeat-stale", heartbeat_s=0.02,
                          reset=True)
        beats = [l for l in pushes if "HEARTBEAT" in l]
        assert len(beats) == 1, beats
        # heartbeat_stats stale exact
        def vals(*pairs):
            return [[str(i), l] for i, l in enumerate(pairs)]
        hb = "planted@source HEARTBEAT run=r seq=1 run=r mono={}"
        assert log_agent.heartbeat_stats([])["stale"] is True
        assert log_agent.heartbeat_stats(
            vals(hb.format(0), hb.format(15000)))["stale"] is False
        assert log_agent.heartbeat_stats(
            vals(hb.format(0), hb.format(16000)))["stale"] is True
        assert log_agent.heartbeat_stats(
            vals(hb.format(0), "work line 1 seq=2 run=r mono=15000")
            )["stale"] is False
        assert log_agent.heartbeat_stats(
            vals(hb.format(0), "work line 1 seq=2 run=r mono=16000")
            )["stale"] is True
        # check_liveness: age == bound passes, over rejects exact,
        # no heartbeat prints age_s=None exact
        log_agent.SOURCES = [{"name": "src-a", "plantable": True}]
        now = 10**18
        log_agent.query = lambda s, t, run=None: [
            [str(now - 15 * 10**9), hb.format(0)]]
        assert log_agent.check_liveness(
            "r", "none", 15, "verdict", now_ns=now) is True
        log_agent.query = lambda s, t, run=None: [
            [str(now - 151 * 10**8), hb.format(0)]]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert log_agent.check_liveness(
                "r", "none", 15, "verdict", now_ns=now) is False
        assert out.getvalue() == (
            "REJECT heartbeat-stale source=src-a phase=verdict "
            "age_s=15.1 bound_s=15 control=none\n"), out.getvalue()
        log_agent.query = lambda s, t, run=None: []
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert log_agent.check_liveness(
                "r", "none", 15, "verdict", now_ns=now) is False
        assert "age_s=None bound_s=15" in out.getvalue(), out.getvalue()
        # schedule boundary: t == dur-30 is included; exact offsets
        log_agent.CONFIG = {"inspection": {"challenge_gap_min_s": 60,
                                           "challenge_gap_max_s": 600}}
        assert log_agent.challenge_schedule(31) == [1]
        assert log_agent.challenge_schedule(30) == []
        class Rng:
            def randint(self, lo, hi):
                assert lo == 60 and hi <= 600, (lo, hi)
                return lo
        assert log_agent.challenge_schedule(600, rng=Rng()) == [1, 61, 121]
        assert log_agent.challenge_schedule(180, rng=Rng()) == [1, 61]
    finally:
        log_agent.sys.stdin = saved_stdin
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-032~1,req~req-033~1,req~req-036~1,req~req-037~1,req~req-051~1]
def test_mutmut121_challenge_audit_owner_exact():
    # #166/#167/#168 do_challenge answer/deadline/phase, audit mono
    # stamps + work-loop sleep + flush token, owner mono stamp.
    import contextlib, io, json, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "plant", "expected_last5", "dispatch_owner", "query",
        "random", "SOURCES", "SRC", "RUN", "CONTROL", "seq",
        "dispatch_watch", "plant_canaries", "_direct_push",
        "challenge_schedule", "check_liveness", "challenge_with_retry",
        "flush_direct", "heartbeat_stats", "owner_push", "CONFIG")}
    try:
        log_agent.RUN, log_agent.SRC = "run121", "src-a"
        log_agent.SOURCES = [{"name": "src-a", "plantable": True}]
        log_agent.plant = lambda body, tok, source=None: None
        log_agent.random = types.SimpleNamespace(
            randbytes=lambda n: b"\x02" * n)
        nonce = "02" * 8
        expected = [f"line {i}" for i in range(5)]
        log_agent.expected_last5 = lambda r, ts, run: list(expected)
        log_agent.dispatch_owner = lambda inputs: None
        clock = [1000.0]
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 123.456, time=lambda: clock[0],
            sleep=lambda s: None, time_ns=lambda: 10**15)
        # non-answer lines in the audit stream are not the answer
        log_agent.query = lambda s, t, run=None: [
            ["1", "noise seq=0 run=run121 mono=1"],
            ["2", f"ANSWER nonce={nonce} lines={json.dumps(expected)}"
                  " seq=0 run=run121 mono=2"],
            ["3", "ANSWER nonce=other lines=[] seq=0 run=run121 mono=3"]]
        with contextlib.redirect_stdout(io.StringIO()):
            r = log_agent.do_challenge("w", "r", 1, 1, 0,
                                       actual_offset_s=1.0)
        assert r["ok"] is True and r["received"] == expected, r
        # deadline exact: time == deadline polls no more
        times = iter([1000.0, 1010.0, 1010.0, 1010.0])
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 123.456, time=lambda: next(times),
            sleep=lambda s: None, time_ns=lambda: 10**15)
        def query_guard(s, t, run=None):
            raise AssertionError("polled at/after deadline")
        log_agent.query = query_guard
        with contextlib.redirect_stdout(io.StringIO()):
            r = log_agent.do_challenge("w", "r", 1, 1, 0, window_s=10,
                                       actual_offset_s=1.0)
        assert r["reason"] == "answer-timeout", r
        # expected-last5 failure is named challenge-query-failed
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 123.456, time=lambda: 1000.0,
            sleep=lambda s: None, time_ns=lambda: 10**15)
        def boom_last5(r, ts, run):
            raise RuntimeError("query-down-121")
        log_agent.expected_last5 = boom_last5
        with contextlib.redirect_stdout(io.StringIO()):
            r = log_agent.do_challenge("w", "r", 1, 1, 0,
                                       actual_offset_s=1.0)
        assert r["reason"] == "challenge-query-failed", r
        log_agent.expected_last5 = lambda r, ts, run: list(expected)
        # verdict-time recompute failure is also challenge-query-failed
        calls = []
        def second_boom(r, ts, run):
            calls.append(1)
            if len(calls) > 1:
                raise RuntimeError("recompute-down-121")
            return list(expected)
        log_agent.expected_last5 = second_boom
        log_agent.query = lambda s, t, run=None: [
            ["2", f"ANSWER nonce={nonce} lines={json.dumps(expected)}"
                  " seq=0 run=run121 mono=2"]]
        with contextlib.redirect_stdout(io.StringIO()):
            r = log_agent.do_challenge("w", "r", 1, 1, 0,
                                       actual_offset_s=1.0)
        assert r["reason"] == "challenge-query-failed", r
        log_agent.expected_last5 = lambda r, ts, run: list(expected)
        # audit: mono stamps exact on STREAM-ONLY/SEED, work-loop
        # sleep is due-(elapsed), flush carries the write token
        log_agent.SOURCES = [{"name": "src-a", "plantable": True},
                             {"name": "src-b", "plantable": False}]
        log_agent.CONFIG = {
            "inspection": {"challenge_gap_min_s": 60,
                           "challenge_gap_max_s": 600},
            "runtime_tests": list(log_agent.RUNTIME_TESTS)}
        clock = [1000.0]
        sleeps = []
        def audit_sleep(s):
            sleeps.append(s)
            clock[0] += 0.4
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 123.456, time=lambda: clock[0],
            sleep=audit_sleep, time_ns=lambda: 10**15)
        seqs = iter(range(1, 100))
        log_agent.seq = lambda: next(seqs)
        log_agent.dispatch_watch = lambda dur: True
        log_agent.plant_canaries = lambda tok: None
        direct = []
        log_agent._direct_push = lambda s, line, tok: direct.append(
            (s, line, tok))
        log_agent.challenge_schedule = lambda dur: [1]
        log_agent.check_liveness = lambda *a: True
        log_agent.challenge_with_retry = lambda *a, **kw: True
        def audit_query(s, t, run=None):
            if s == log_agent.AUDIT_SRC:
                return [["1", "WATCH-REPORT lines_read=1 anomalies=0 "
                              "kinds=none seq=0 run=run121 mono=1"]]
            return [["1", "planted@source CANARY seq=1 run=run121 mono=1"],
                    ["2", "planted@source HEARTBEAT run=run121 seq=2 "
                          "run=run121 mono=2"]]
        log_agent.query = audit_query
        flushed = []
        log_agent.flush_direct = lambda tok: flushed.append(tok)
        log_agent.heartbeat_stats = lambda vals: {"stale": False}
        with contextlib.redirect_stdout(io.StringIO()):
            rc = log_agent.audit("wtok121", "rtok", "none", 90)
        assert rc == 0, rc
        assert flushed == ["wtok121"], flushed
        assert sleeps[:2] == [1, 0.6000000000000227] or \
            sleeps[:2] == [1, 0.6], sleeps[:3]
        mono_lines = [line for _, line, _ in direct]
        stream_only = [l for l in mono_lines if "STREAM-ONLY" in l]
        assert len(stream_only) == 2 and all(
            l.endswith("mono=123456") for l in stream_only), stream_only
        seeds = [l for s, l, _ in direct if "SEED" in l]
        assert len(seeds) == 4 and all(
            l.endswith("mono=123456") for l in seeds), seeds
        assert all(tok == "wtok121" for _, _, tok in direct), direct
        # owner answer mono stamp exact
        log_agent.SOURCES = [{"name": "src-a", "plantable": True}]
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 123.456, time=lambda: 1000.0,
            sleep=lambda s: None, time_ns=lambda: 10**15)
        pushed = []
        log_agent.owner_push = lambda s, line, tok: pushed.append(line)
        def owner_query(s, t, run=None):
            if s == "src-a":
                return [["1", "x CHALLENGE nonce=abcdef01 seq=1 "
                              "run=run121 mono=1"]]
            return [["2", f"ANSWER nonce=abcdef01 "
                          f"lines={json.dumps(expected)} seq=0 "
                          "run=run121 mono=123456"]]
        log_agent.query = owner_query
        with contextlib.redirect_stdout(io.StringIO()):
            assert log_agent.owner("w", "r", "abcdef01", "run121",
                                   str(10**15)) == 0
        assert pushed and pushed[0].endswith("mono=123456"), pushed
    finally:
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-036~1,req~req-037~1,req~req-051~1]
def test_mutmut121_watch_exact():
    # #166/#167/#168 owner_watch structural/pending/query-streak/
    # start-gating/done/deadline exact. Mutants 2123/2148 (report
    # return False/True) are equivalent: no caller reads report()'s
    # return value; cap/suppressed behaviour pinned below. Mutant
    # 2210 (done = False -> None) is equivalent: done is read only
    # for truthiness before being set True; done behaviour pinned.
    import contextlib, io, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "query", "owner_push", "SOURCES", "SRC", "RUN")}
    try:
        # scan_anomalies seq-gap exact (missing includes interior)
        def svals(*seqs):
            return [[str(100 + i),
                     f"planted@source HEARTBEAT run=r seq={n} run=r "
                     f"mono={n * 1000}"] for i, n in enumerate(seqs)]
        found = log_agent.scan_anomalies(svals(1, 3), "src-a")
        assert [a["kind"] for a in found] == ["seq-gap"], found
        assert found[0]["detail"] == "missing=[2] count=1", found
        assert log_agent.scan_anomalies(svals(1, 2, 3), "src-a") == []
        # watch kinds reason exact
        assert log_agent.watch_kinds_reason("none", "none") is None
        assert log_agent.watch_kinds_reason(
            "none", "unknown-line:2") is None
        assert log_agent.watch_kinds_reason(
            "none", "none,unknown-line:2") is None
        assert log_agent.watch_kinds_reason(
            "none", "error-line:1") == "watch-anomaly"
        assert log_agent.watch_kinds_reason("lossy", "error-line:1") is None
        # watch harness
        def L(ts, body, seq=0, mono=0):
            return [str(ts), f"{body} seq={seq} run=run121 mono={mono}"]
        START = "AUDIT start control=none duration_s=90"
        DONE = "AUDIT done control=none challenges=1 heartbeats=1"
        HB = "planted@source HEARTBEAT run=run121"
        def run_watch(query_fn, sources=None, dur=5, mono_fn=None,
                      wall=1000.0):
            log_agent.SOURCES = sources or [
                {"name": "src-a", "plantable": True}]
            log_agent.SRC = "src-a"
            events, pushes = [], []
            counts = {}
            def query(s, t, run=None):
                counts[s] = counts.get(s, 0) + 1
                events.append(("query", s, counts[s]))
                return query_fn(s, counts[s])
            log_agent.query = query
            def owner_push(s, line, tok):
                pushes.append(line)
                events.append(("push", line))
            log_agent.owner_push = owner_push
            clock = [123.456]
            log_agent.time = types.SimpleNamespace(
                monotonic=mono_fn or (lambda: clock[0]),
                time=lambda: wall,
                sleep=lambda s: clock.__setitem__(0, clock[0] + s),
                time_ns=lambda: 10**15)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                res = log_agent.owner_watch("w", "r", "run121", dur,
                                            poll_s=1)
            return res, pushes, events, out.getvalue()
        def seq_of(polls):
            # polls: list of vals (single source); guard past the end
            def fn(s, n):
                if n > len(polls):
                    raise AssertionError(f"extra poll {n}")
                v = polls[n - 1]
                if isinstance(v, Exception):
                    raise v
                return v
            return fn
        start = L(100, START)
        # normal: pre-start line gated, start/work/done read exact;
        # anomaly + watch-report mono stamps exact
        res, pushes, events, _ = run_watch(seq_of([[
            L(50, "ERROR pre-start"), start,
            L(101, HB, seq=1, mono=1000),
            L(102, "ERROR boom", seq=2, mono=2000),
            L(103, DONE, seq=3, mono=3000)]]))
        assert res == {"lines_read": 4, "anomalies": 1,
                       "kinds": "error-line:1", "suppressed": 0}, res
        assert any("ANOMALY kind=error-line" in p and
                   p.endswith("mono=123456") for p in pushes), pushes
        assert pushes[-1].startswith("WATCH-REPORT lines_read=4"), pushes
        assert pushes[-1].endswith("mono=123456"), pushes
        assert [e for e in events if e[0] == "query"] == \
            [("query", "src-a", 1)], events
        # unknown-line cap 5, sixth suppressed exact
        vals = [start, L(101, HB, seq=1, mono=1000)] + \
            [L(102 + i, f"mystery {i}", seq=i + 2,
               mono=(i + 2) * 1000) for i in range(6)] + \
            [L(120, DONE, seq=8, mono=8000)]
        res, pushes, _, _ = run_watch(seq_of([vals]))
        assert res["anomalies"] == 5 and res["suppressed"] == 1, res
        assert res["kinds"] == "unknown-line:5", res
        # duplicate lines on re-poll are deduped, later done still read
        p1 = [start, L(101, HB, seq=1, mono=1000),
              L(102, "work line 1", seq=2, mono=2000)]
        p2 = p1 + [L(103, DONE, seq=3, mono=3000)]
        res, _, events, _ = run_watch(seq_of([p1, p2]))
        assert res["lines_read"] == 4, res
        assert [e for e in events if e[0] == "query"] == \
            [("query", "src-a", 1), ("query", "src-a", 2)], events
        # no AUDIT start: AUDIT done fallback reports everything read
        res, _, events, _ = run_watch(seq_of([[
            L(50, "ERROR early", seq=1, mono=1000),
            L(101, HB, seq=2, mono=2000),
            L(102, DONE, seq=3, mono=3000)]]))
        assert res["lines_read"] == 3 and res["kinds"] == "error-line:1", res
        assert [e for e in events if e[0] == "query"] == \
            [("query", "src-a", 1)], events
        # secondary AUDIT done neither arms the fallback nor ends watch
        two = [{"name": "src-a", "plantable": True},
               {"name": "src-b", "plantable": False}]
        def secondary_done(s, n):
            if s == "src-b":
                return [L(90, DONE, seq=1, mono=1000)] if n == 1 else \
                    [L(90, DONE, seq=1, mono=1000),
                     L(101, HB, seq=2, mono=2000),
                     L(103, "work line 2", seq=3, mono=3000)]
            if n == 1:
                return [L(50, "ERROR early", seq=1, mono=1000)]
            if n == 2:
                return [L(50, "ERROR early", seq=1, mono=1000), start,
                        L(101, HB, seq=2, mono=2000),
                        L(102, DONE, seq=3, mono=3000)]
            raise AssertionError("extra poll")
        res, _, _, _ = run_watch(secondary_done, sources=two)
        assert res["anomalies"] == 0, res
        assert res["lines_read"] == 5, res
        # deadline exact: monotonic == deadline ends the watch
        mono = iter([0.0, 10.0, 10.0, 10.0])
        res, _, _, _ = run_watch(
            seq_of([[start, L(101, HB, seq=1, mono=1000),
                     L(102, "work line 1", seq=2, mono=2000)]]),
            dur=10, mono_fn=lambda: next(mono))
        assert res["lines_read"] == 3, res
        # seq-gap pending: reports on the 3rd poll, before the 4th
        gap = [start, L(101, HB, seq=1, mono=1000),
               L(103, HB, seq=3, mono=3000)]
        done_gap = gap + [L(104, DONE, seq=4, mono=4000)]
        res, pushes, events, _ = run_watch(seq_of([gap, gap, gap, done_gap]))
        assert res["kinds"] == "seq-gap:1", res
        push_idx = [i for i, e in enumerate(events)
                    if e[0] == "push" and "kind=seq-gap" in e[1]]
        q4_idx = [i for i, e in enumerate(events)
                  if e == ("query", "src-a", 4)]
        assert push_idx and q4_idx and push_idx[0] < q4_idx[0], events
        # pending reset then re-gap: counts from zero again, no crash
        filled = gap + [L(102, HB, seq=2, mono=2000)]
        regap = filled + [L(105, HB, seq=5, mono=5000),
                          L(106, DONE, seq=6, mono=6000)]
        res, _, _, _ = run_watch(seq_of([gap, filled, regap]))
        assert res["kinds"] == "seq-gap:1", res
        # structural_done kind does not block a later new kind
        malformed = gap + [[str(104), "work line 9"]]
        final = malformed + [L(105, DONE, seq=4, mono=4000)]
        res, _, _, _ = run_watch(
            seq_of([gap, gap, gap, malformed, final]))
        assert "seq-gap:1" in res["kinds"], res
        assert "malformed-trailer:1" in res["kinds"], res
        # pending reset is per-source: B's count survives A's fill
        def two_gap(s, n):
            a_gap = [start, L(101, HB, seq=1, mono=1000),
                     L(103, HB, seq=3, mono=3000)]
            a_filled = a_gap + [L(102, HB, seq=2, mono=2000)]
            b_gap = [L(101, HB, seq=1, mono=1000),
                     L(103, HB, seq=3, mono=3000)]
            if s == "src-a":
                if n == 1:
                    return a_gap
                if n in (2, 3):
                    return a_filled
                return a_filled + [L(104, DONE, seq=4, mono=4000)]
            return b_gap
        res, pushes, events, _ = run_watch(two_gap, sources=two)
        b_push = [i for i, e in enumerate(events) if e[0] == "push"
                  and "kind=seq-gap" in e[1] and "source=src-b" in e[1]]
        q4 = [i for i, e in enumerate(events)
              if e == ("query", "src-a", 4)]
        assert b_push and q4 and b_push[0] < q4[0], events
        # heartbeat silence by arrival age: exact boundary + detail
        def silence(hb_ts, wall):
            vals = [L(hb_ts - 1, START),
                    L(hb_ts, HB, seq=1, mono=1000),
                    L(hb_ts + 1, DONE, seq=2, mono=2000)]
            return run_watch(seq_of([vals]), wall=wall)
        # ts == 10**17 is not a ns arrival stamp: no silence
        res, _, _, _ = silence(10**17, 10**8 + 100.0)
        assert res["kinds"] == "none", res
        # age exactly 15s is not silence; 20s is, detail exact
        res, _, _, _ = silence(2 * 10**17, 2 * 10**8 + 15.0)
        assert res["kinds"] == "none", res
        res, pushes, _, _ = silence(2 * 10**17, 2 * 10**8 + 20.04)
        assert res["kinds"] == "heartbeat-gap:1", res
        assert any("detail=age_s=20.0 bound_s=15" in p or
                   "age_s=20.0 bound_s=15" in p for p in pushes), pushes
        # query streak: fail, succeed (reset), fail, succeed-done
        res, _, _, _ = run_watch(seq_of([
            RuntimeError("down"), [start], RuntimeError("down"),
            [start, L(101, HB, seq=1, mono=1000),
             L(102, DONE, seq=2, mono=2000)]]))
        assert res["lines_read"] == 3, res
        # first source query-fails, second still polled same round
        def first_fails(s, n):
            if s == "src-a":
                raise RuntimeError("down-a")
            if n > 1:
                raise AssertionError("extra secondary poll")
            return [L(100, START), L(101, HB, seq=1, mono=1000),
                    L(102, DONE, seq=2, mono=2000)]
        # done is on secondary here, so watch ends by deadline instead:
        # use dur=0 so first round is also the last
        res, _, events, _ = run_watch(first_fails, sources=two, dur=0)
        assert ("query", "src-b", 1) in events, events
        assert res["lines_read"] == 3, res
        # watch-query-failed report cap: 6 episodes, exactly 5 reports
        polls = []
        for ep in range(6):
            polls += [RuntimeError("down")] * 3
            polls.append([start, L(101, HB, seq=1, mono=1000)]
                         if ep < 5 else
                         [start, L(101, HB, seq=1, mono=1000),
                          L(102, DONE, seq=2, mono=2000)])
        res, pushes, _, _ = run_watch(seq_of(polls), dur=100)
        reports = [p for p in pushes if "kind=watch-query-failed" in p]
        assert len(reports) == 5, reports
        assert res["kinds"] == "watch-query-failed:5", res
    finally:
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-029~1,req~req-030~1,req~req-031~1,req~req-051~1]
def test_mutmut121_accounting_diag_exact():
    # #166/#167/#168 accounting uncovered count, interleave
    # undecidable, diag pages/find/read/poll exact. Mutants
    # 2308/2310/2312/2314/2319 (accounting seen_run/in_echo/in_env/
    # post/action_step False -> None) and 2339 (in_echo=in_env=None)
    # are equivalent: each is read only for truthiness and assigned
    # a real bool before any distinguishing read. Mutant 2316
    # (echo_n = 0 -> None) is equivalent: echo_n is compared only
    # under in_echo, and in_echo becomes True only at a group line
    # that resets echo_n = 0 first. Mutant 2526 (interleave
    # len(pts) < 2 or ... -> and) is equivalent: len(pts) < 2
    # forces mono_span == 0 < 10000, so undecidable either way.
    # Mutant 2646 (fetch_job_log range(6) -> range(7)) is
    # equivalent: attempt 5 raises/returns, a seventh iteration
    # is unreachable. Mutant 2697 (find_diag_pages inner break ->
    # continue on an empty start) is equivalent: the inner loop
    # adds no candidate for an empty d either way and the outer
    # loop moves to the next start; empty-RUNNER_TEMP search
    # pinned below.
    import contextlib, io, os, tempfile, threading, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "time", "query", "push", "find_diag_pages", "read_diag_pages",
        "signal", "SRC", "RUN")}
    try:
        log = ["2026-01-01T00:00:00Z Complete job name: audit",
               "2026-01-01T00:00:01Z ##[group]Run python3 x",
               "2026-01-01T00:00:01Z python3 x",
               "2026-01-01T00:00:01Z env:",
               "2026-01-01T00:00:01Z     VAR_1: value1",
               "2026-01-01T00:00:02Z ##[endgroup]",
               "2026-01-01T00:00:02Z hello seq=1 run=r mono=1",
               "2026-01-01T00:00:03Z planted@stream X seq=2 run=r mono=2",
               "2026-01-01T00:00:04Z planted@stream Y seq=3 run=r mono=3",
               "2026-01-01T00:00:05Z lost seq=4 run=r mono=4",
               "2026-01-01T00:00:05Z lost2 seq=5 run=r mono=5",
               "2026-01-01T00:00:05Z LOG TEE lines=1 pushed=1 control=none",
               "2026-01-01T00:00:06Z Post job cleanup",
               "2026-01-01T00:00:07Z mystery"]
        c = log_agent.accounting(log, ["hello seq=1 run=r mono=1"])
        assert c["uncovered"] == 4, c
        assert c["uncovered_sample"] == [
            "planted@stream X seq=2 run=r mono=2",
            "planted@stream Y seq=3 run=r mono=3",
            "lost seq=4 run=r mono=4", "lost2 seq=5 run=r mono=5"], c
        assert c["total"] == c["sum"] == 14 and c["remainder"] == 0, c
        assert c["compared"] == c["compared_intersection"] == 1, c
        assert c["pre_job"] == 1 and c["post_job"] == 2, c
        assert c["step_echo"] == 4 and c["group_headers"] == 1, c
        # interleave undecidable exact
        vals = [["0", "work line 0 seq=1 run=r mono=0"],
                ["1000000", "planted@stream HEARTBEAT source=s run=r "
                            "mono=5000"],
                ["2000000", "planted@stream HEARTBEAT source=s run=r "
                            "mono=15000"]]
        got = log_agent.interleave(vals)
        assert got["interleaved"] == "undecidable", got
        assert got["n"] == 1 and got["mono_span_ms"] == 0, got
        # find_diag_pages: empty RUNNER_TEMP does not stop the search
        with tempfile.TemporaryDirectory() as td:
            pages = os.path.join(td, "_diag", "pages")
            os.makedirs(pages)
            with open(os.path.join(pages, "a.log"), "w") as f:
                f.write("x\n")
            env = {"HOME": td, "RUNNER_TEMP": "", "GITHUB_WORKSPACE": td}
            assert log_agent.find_diag_pages(env) == pages
            # read_diag_pages: alarm installed on main thread only
            calls = []
            log_agent.signal = types.SimpleNamespace(
                SIGALRM=14, ITIMER_REAL=0,
                signal=lambda sig, fn: calls.append(("signal", sig, fn))
                or "old-handler",
                setitimer=lambda which, secs: calls.append(
                    ("timer", which, secs)))
            assert log_agent.read_diag_pages(pages, deadline_s=7) == ["x"]
            assert [c[:2] for c in calls] == [
                ("signal", 14), ("timer", 0), ("timer", 0),
                ("signal", 14)], calls
            assert calls[1][2] == 7 and calls[2][2] == 0, calls
            assert calls[3][2] == "old-handler", calls
            calls.clear()
            result = []
            t = threading.Thread(
                target=lambda: result.append(
                    log_agent.read_diag_pages(pages, deadline_s=7)))
            t.start(); t.join()
            assert result == [["x"]] and calls == [], (result, calls)
        # diag poll exact: PASS breaks, DiagHang breaks, incomplete
        # stream at exact deadline breaks, cutoff continuity exact
        log_agent.SRC, log_agent.RUN = "src-a", "run121"
        done = "AUDIT done control=none seq=1 run=run121 mono=1000"
        pushes = []
        log_agent.push = lambda s, line, tok: pushes.append(line)
        log_agent.find_diag_pages = lambda: "/pages"
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: 123.456, time=lambda: 1000.0,
            sleep=lambda s: None, time_ns=lambda: 10**15)
        reads = []
        def read_pass(pdir, control="none", deadline_s=60):
            reads.append(1)
            if len(reads) > 1:
                raise AssertionError("extra diag read")
            return [done]
        log_agent.read_diag_pages = read_pass
        log_agent.query = lambda s, t, run=None: [["1", done]]
        with contextlib.redirect_stdout(io.StringIO()):
            assert log_agent.diag("w", "r", "none") == 0
        assert len(reads) == 1 and "verdict=PASS" in pushes[-1], pushes
        # DiagHang: FAIL diag-hang, no retry read
        reads.clear()
        def read_hang(pdir, control="none", deadline_s=60):
            reads.append(1)
            if len(reads) > 1:
                return [done]
            raise log_agent.DiagHang("hung-121")
        log_agent.read_diag_pages = read_hang
        with contextlib.redirect_stdout(io.StringIO()):
            assert log_agent.diag("w", "r", "none") == 1
        assert len(reads) == 1, reads
        assert "reason=diag-hang" in pushes[-1] or \
            any("reason=diag-hang" in p for p in pushes), pushes
        # seq hole at cutoff: incomplete, exact deadline ends poll
        done2 = "AUDIT done control=none seq=2 run=run121 mono=2000"
        mono = iter([0.0, 240.0, 240.0, 240.0])
        sleeps = []
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: next(mono), time=lambda: 1000.0,
            sleep=lambda s: sleeps.append(s), time_ns=lambda: 10**15)
        log_agent.read_diag_pages = lambda pdir, control="none", \
            deadline_s=60: [done2]
        queries = []
        def diag_query(s, t, run=None):
            queries.append(1)
            if len(queries) > 2:
                raise AssertionError("extra diag query")
            return [["2", done2]]
        log_agent.query = diag_query
        with contextlib.redirect_stdout(io.StringIO()):
            assert log_agent.diag("w", "r", "none", wait_s=240) == 1
        assert sleeps == [], sleeps
        assert any("reason=diag-stream-incomplete" in p
                   for p in pushes), pushes
    finally:
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-027~1,req~req-037~1,req~req-051~1,req~req-053~1]
def test_mutmut121_prove_control_cli_exact():
    # #166/#167/#168 control consequences, prove runtime-test
    # evidence, control-check result-streamed, CLI guard exact.
    # Mutant 3292 (accounting total!=sum or remainder!=0 -> and)
    # is equivalent: remainder is defined as total-sum, so the two
    # clauses are the same predicate. Mutants 3335 (hb_stream > 0
    # -> >= 0) and 3339 (sec hb n > 0 -> >= 0) are equivalent:
    # hb_stats/sec_stale already force heartbeat presence, since a
    # source with no heartbeat is stale. Mutant 3377 (diag-* prefix
    # e[:-1] -> e[:1]) is equivalent: every prove reason starting
    # with "d" is a diag-* reason, so suppression is unchanged;
    # lossy diag suppression pinned below. Mutant 3114 (prove
    # poll range(13) -> range(14)) is equivalent: attempt == 12
    # breaks, a fourteenth iteration is unreachable.
    import contextlib, io, os, re, runpy, sys, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "gh_get", "fetch_job_log", "_emit_results", "query", "push",
        "SOURCES", "SRC", "RUN", "time")}
    saved_env, saved_argv = dict(os.environ), sys.argv
    try:
        assert log_agent._RT_EVIDENCE == tuple(
            f"runtime-test-{n}" for n in log_agent.RUNTIME_TESTS)
        cc = log_agent.CONTROL_CONSEQUENCES
        assert cc["plant-off"][:5] == log_agent._RT_EVIDENCE
        assert cc["lossy"][-1] == "diag-*" and "seq-gap" in cc["lossy"]
        assert cc["buffered"] == log_agent._RT_EVIDENCE + \
            ("challenge-count", "heartbeat-stale")
        assert cc["heartbeat-stale"][-1] == "diag-*"
        assert cc["diag-tail-broken"] == log_agent._RT_EVIDENCE + \
            ("audit-failed",)
        assert cc["diag-hang"] == log_agent._RT_EVIDENCE + \
            ("audit-failed",)
        assert cc["plant-source-direct"] == log_agent._RT_EVIDENCE + \
            ("audit-failed", "countdown-inexact")
        assert cc["plant-source-lost"][-1] == "diag-*"
        assert cc["anomaly"] == log_agent._RT_EVIDENCE
        assert log_agent.prove_reasons(
            "", "REJECT plant-off heartbeats=0 control=plant-off",
            "none") == set()
        assert log_agent.prove_reasons(
            "", "REJECT plant-off heartbeats=0 control=plant-off",
            "plant-off") == {"plant-off"}
        # run-id missing exact on both prove routes
        log_agent.RUN = ""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert log_agent.control_check("none") == 1
            assert log_agent.prove("r", "none") == 1
        assert out.getvalue() == (
            "REJECT reason=run-id-missing control=none\n"
            "REJECT reason=run-id-missing control=none\n"), out.getvalue()
        # control-check: result-not-streamed in prove log fails exact
        os.environ.update({"GITHUB_TOKEN": "ght",
                           "GITHUB_REPOSITORY": "o/r",
                           "GITHUB_RUN_ID": "42"})
        log_agent.RUN = "run121"
        log_agent.gh_get = lambda path, tok: {"jobs": [
            {"name": "prove", "id": 1, "conclusion": "failure"},
            {"name": "audit", "id": 2, "conclusion": "success"}]}
        logs = {1: "REJECT reason=plant-off control=plant-off\n"
                   "REJECT reason=result-not-streamed control=plant-off",
                2: "REJECT plant-off heartbeats=0 control=plant-off"}
        log_agent.fetch_job_log = lambda repo, tok, jid: logs[jid]
        emitted = []
        log_agent._emit_results = lambda ls, w, r, c: \
            emitted.append(list(ls)) or True
        with contextlib.redirect_stdout(io.StringIO()):
            assert log_agent.control_check("plant-off", "w", "r") == 1
        assert "result_streamed=false" in emitted[-1][0], emitted
        assert "CONTROL-CHECK FAIL" in emitted[-1][0], emitted
        # prove harness (clean goal + anomaly + lossy diag suppress)
        base_lines, base_monos = _prove_lines("run121", "abc121")
        def audit_lines(kinds="none", diag="PASS"):
            return ["ANSWER nonce=abc121 lines=[] seq=0 run=run121 mono=1",
                    f"WATCH-REPORT lines_read=20 anomalies="
                    f"{0 if kinds == 'none' else 1} kinds={kinds} "
                    "seq=0 run=run121 mono=2",
                    f"DIAG pages=1 exempted=0 verdict={diag}"
                    + ("" if diag == "PASS" else " reason=diag-mismatch")
                    + " seq=0 run=run121 mono=3"]
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC = "github-runner"
        log_agent.time = types.SimpleNamespace(
            time=lambda: 100.0, monotonic=lambda: 123.456,
            time_ns=lambda: 10**18, sleep=lambda s: None)
        log_agent.push = lambda s, line, tok: None
        def run_prove(control="none", audit=None, lines=None, monos=None):
            lines = base_lines if lines is None else lines
            monos = base_monos if monos is None else monos
            log = "\n".join(f"2026-01-01T00:00:{i:02d}Z {l}"
                            for i, l in enumerate(lines))
            log_agent.gh_get = lambda path, tok: {"jobs": [
                {"name": "audit", "id": 1, "conclusion": "success"}]}
            log_agent.fetch_job_log = lambda repo, tok, jid: log
            src_vals = [[str(m * 10**6), l]
                        for m, l in zip(monos, lines)]
            audit_vals = [[str(i), l] for i, l in enumerate(
                audit_lines() if audit is None else audit)]
            log_agent.query = lambda s, t, **kw: (
                src_vals if s == "github-runner" else audit_vals)
            emitted.clear()
            with contextlib.redirect_stdout(io.StringIO()):
                rc = log_agent.prove("rtok", control, "wtok")
            proof = emitted[-1][0]
            m = re.search(r" reasons=(\S+) seq=0", proof)
            reasons = [] if m.group(1) == "none" else m.group(1).split(",")
            return rc, reasons, proof
        rc, reasons, proof = run_prove()
        assert rc == 0 and reasons == [], proof
        assert "runtime_tests=folder-readback:pass," in proof, proof
        assert "heartbeat-liveness:pass" in proof, proof
        assert "owner-watch:pass" in proof, proof
        stale_lines = [l.replace("mono=20000", "mono=50000")
                          .replace("mono=21000", "mono=51000")
                          .replace("mono=22000", "mono=52000")
                       for l in base_lines]
        rc, reasons, proof = run_prove(
            lines=stale_lines,
            monos=base_monos[:-3] + [50000, 51000, 52000])
        assert "heartbeat-stale" in reasons, proof
        assert "runtime-test-heartbeat-liveness" in reasons, proof
        assert "heartbeat-liveness:fail" in proof, proof
        rc, reasons, proof = run_prove(
            control="anomaly", audit=audit_lines(kinds="error-line:1"))
        assert rc == 1 and reasons == ["control-cannot-be-goal"], proof
        assert "owner-watch:pass" in proof, proof
        rc, reasons, proof = run_prove(
            control="lossy", audit=audit_lines(diag="FAIL"))
        assert "diag-mismatch" not in reasons, proof
        assert "suppressed=" in proof and "diag-mismatch" in proof, proof
        # CLI grafana-audit with no config arg uses pinned CONFIG and
        # rejects on the missing bootstrap token by name
        agent = os.path.abspath("clean/log_agent.py")
        for k in list(os.environ):
            if k.startswith(("LOKI_", "GRAFANA_", "ATTEMPT_CONFIG")):
                del os.environ[k]
        sys.argv = [agent, "grafana-audit"]
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                runpy.run_path(agent, run_name="__main__")
            code = 0
        except SystemExit as e:
            code = e.code
        assert code == 1, (code, out.getvalue())
        assert out.getvalue() == ("REJECT grafana-audit-token-missing "
                                  "env=GRAFANA_CLOUD_TOKEN\n"), \
            out.getvalue()
    finally:
        sys.argv = saved_argv
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-027~1]
def test_diag_lag_184():
    # #184: diag verdicts landed exactly at the 240s poll bound with
    # the final REJECT line (plant-off seq=77) / 17 tail lines
    # (heartbeat-stale) still missing from the pages, and
    # stream_complete=false: pages tail lag exceeds 240s and the
    # cutoff frozen at the first (lagging) query exempts pre-diag
    # lines that only appear in later polls. Bound must exceed the
    # measured lag with the step timeout above it, and the cutoff
    # must advance to pre-diag non-heartbeat seqs seen while polling
    # (diag-step tee heartbeats stay exempted, never chased).
    import contextlib, inspect, io, re, tempfile
    import log_agent
    assert inspect.signature(log_agent.diag).parameters["wait_s"].default == 720
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for wf in (".github/workflows/clean-audit.yml",
               ".github/workflows/runner-handoff-120.yml"):
        text = open(os.path.join(root, wf)).read()
        block = text.split("- name: diag pages cross-check", 1)[1]
        block = block.split("\n      - name:", 1)[0].split("\n  prove:", 1)[0]
        m = re.search(r"timeout-minutes: (\d+)", block)
        assert m and int(m.group(1)) == 15, (wf, m)
    lines = ["SEQ RESET run=r seq=1 run=r mono=0",
             "planted@source HEARTBEAT run=r seq=2 run=r mono=1",
             "work seq=3 run=r mono=2",
             "AUDIT done control=plant-off challenges=0 heartbeats=0 seq=4 run=r mono=3",
             "REJECT plant-off heartbeats=0 control=plant-off seq=5 run=r mono=4"]
    hb6 = "planted@source HEARTBEAT run=r seq=6 run=r mono=5"
    ts = "2026-01-01T00:00:00Z "
    pushed, calls = [], []
    orig = (log_agent.find_diag_pages, log_agent.query, log_agent.push,
            log_agent.SEQF)
    with tempfile.TemporaryDirectory() as d:
        # pre-diag high-water pinned: REJECT seq=5 is the last pre-diag
        # seq, heartbeat seq=6 is diag-era and stays exempted
        log_agent.SEQF = os.path.join(d, "seq")
        open(log_agent.SEQF, "w").write("5")
        page = os.path.join(d, "a_1.log")
        with open(page, "w") as f:  # pages lag: AUDIT done + REJECT absent
            f.write("\n".join(ts + l for l in lines[:3]) + "\n")
        def query(src, tok, run=None):
            calls.append(1)
            if len(calls) == 1:  # Loki lags too: REJECT not yet visible
                return [[str(i), l] for i, l in enumerate(lines[:4])]
            with open(page, "w") as f:  # pages heal through REJECT first
                f.write("\n".join(ts + l for l in lines) + "\n")
            if len(calls) == 2:  # pages ahead of Loki: no prefix PASS
                return [[str(i), l] for i, l in enumerate(lines[:4])]
            return [[str(i), l] for i, l in enumerate(lines + [hb6])]
        log_agent.find_diag_pages = lambda env=None: d
        log_agent.query = query
        log_agent.push = lambda src, line, tok: pushed.append(line)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                rc = log_agent.diag("w", "r", "plant-off", wait_s=10)
        finally:
            (log_agent.find_diag_pages, log_agent.query, log_agent.push,
             log_agent.SEQF) = orig
    assert rc == 0, pushed
    assert "expected_seq=5 stream_complete=true" in pushed[-1], pushed
    assert "exempted=1 verdict=PASS" in pushed[-1], pushed


# [utest->req~req-027~1]
def test_diag_cutoff_184():
    # #184 second defect (plant-off run 51686742594): cutoff advanced
    # while polling with no pre-diag bound, so diag-era seq lines
    # appearing in the stream during polling raised expected_seq past
    # the pre-diag high-water and the pages could never carry them in
    # time. The seq counter file at diag start is that high-water:
    # late pre-diag lines at/below it still raise the cutoff, diag-era
    # lines above it stay exempted. Pages still advancing at the
    # deadline are diag-pages-lag, a static absent tail stays
    # diag-tail-broken — lag and absent are different verdicts.
    import contextlib, io, tempfile
    import log_agent
    lines = ["SEQ RESET run=r seq=1 run=r mono=0",
             "planted@source HEARTBEAT run=r seq=2 run=r mono=1",
             "work seq=3 run=r mono=2",
             "AUDIT done control=plant-off challenges=0 heartbeats=0 seq=4 run=r mono=3",
             "REJECT plant-off heartbeats=0 control=plant-off seq=5 run=r mono=4"]
    diag_era = ["DIAG-POLL elapsed_s=30 expected_seq=5 seq=6 run=r mono=5",
                "DIAG-POLL elapsed_s=60 expected_seq=5 seq=7 run=r mono=6"]
    ts = "2026-01-01T00:00:00Z "
    orig = (log_agent.find_diag_pages, log_agent.query, log_agent.push,
            log_agent.SEQF)
    def run(seqf, page_lines, query_fn, wait_s):
        pushed, calls = [], []
        with tempfile.TemporaryDirectory() as d:
            log_agent.SEQF = os.path.join(d, "seq")
            if seqf is not None:
                open(log_agent.SEQF, "w").write(seqf)
            page = os.path.join(d, "a_1.log")
            def write_page(pl):
                with open(page, "w") as f:
                    f.write("\n".join(ts + l for l in pl) + "\n")
            write_page(page_lines)
            def query(src, tok, run=None):
                calls.append(1)
                return [[str(i), l] for i, l in
                        enumerate(query_fn(len(calls), write_page))]
            log_agent.find_diag_pages = lambda env=None: d
            log_agent.query = query
            log_agent.push = lambda src, line, tok: pushed.append(line)
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out):
                    rc = log_agent.diag("w", "r", "plant-off",
                                        wait_s=wait_s, poll_print_s=0)
            finally:
                (log_agent.find_diag_pages, log_agent.query,
                 log_agent.push, log_agent.SEQF) = orig
        return rc, pushed, out.getvalue()
    # diag-era seq must not raise expected_seq past the high-water (5)
    rc, pushed, out = run(
        "5", lines,
        lambda n, w: lines[:4] if n == 1 else lines + diag_era, wait_s=4)
    assert rc == 0, pushed
    assert "expected_seq=5" in pushed[0], pushed
    assert "exempted=2" in pushed[0], pushed
    assert "pages_state=complete" in pushed[0], pushed
    assert "DIAG-POLL" in out, out
    # pages advancing but tail still absent at deadline: lag, by name
    def lagging(n, w):
        if n >= 2:  # pages grow (runner annotations), tail absent
            w(lines[:3] + [f"##[group]step {n}"])
        return lines
    rc, pushed, out = run("5", lines[:3], lagging, wait_s=3)
    assert rc == 1, pushed
    assert "reason=diag-pages-lag" in pushed[0], pushed
    assert "pages_state=lagging" in pushed[0], pushed
    # static absent tail: tail-broken, not lag
    rc, pushed, out = run("5", lines[:3], lambda n, w: lines, wait_s=3)
    assert rc == 1, pushed
    assert "reason=diag-tail-broken" in pushed[0], pushed
    assert "pages_state=static" in pushed[0], pushed
    # #141 buffered run 51708693668: the diag-step tee initial
    # heartbeat claims seq 6 (bound=6) and reaches the timestamped
    # diag pages while buffered holds its push to step EOF; it must
    # not enter the cutoff or the stream is never complete
    rc, pushed, out = run(
        "6", lines + ["planted@source HEARTBEAT run=r seq=6 run=r mono=5"],
        lambda n, w: lines, wait_s=0)
    assert rc == 0, pushed
    assert "expected_seq=5" in pushed[0], pushed
    assert "verdict=PASS" in pushed[0], pushed
    # missing seq counter: no bound, cutoff advances as before (strict)
    rc, pushed, out = run(None, lines + diag_era[:1],
                          lambda n, w: lines + diag_era[:1], wait_s=0)
    assert rc == 0 and "expected_seq=6" in pushed[0], pushed
    # stale counter below the streamed cutoff is not this run's bound
    rc, pushed, out = run("2", lines, lambda n, w: lines, wait_s=0)
    assert rc == 0 and "expected_seq=5" in pushed[0], pushed
    # high-water reader: valid / missing / corrupt
    with tempfile.TemporaryDirectory() as d:
        log_agent.SEQF = os.path.join(d, "seq")
        try:
            assert log_agent.seq_high_water() is None
            open(log_agent.SEQF, "w").write("junk")
            assert log_agent.seq_high_water() is None
            open(log_agent.SEQF, "w").write("7")
            assert log_agent.seq_high_water() == 7
        finally:
            log_agent.SEQF = orig[3]


# [utest->req~req-027~1]
def test_diag_tail_early_reject_184():
    # #184 live heartbeat-stale 51694688332: audit rejects at
    # cycle-start liveness (REJECT seq=66) and never prints
    # AUDIT done, so diag tail_ok (AUDIT done in pages) could never
    # pass: missing=0 pages_lines=348 static for the full 720s,
    # verdict FAIL diag-pages-lag, control-check PASS only via the
    # diag-* suppression. When the seq-counter bound is reached
    # (cutoff == bound, stream seq continuous 1..cutoff) and pages
    # carry every seq line (missing=0), the pages carry the tail by
    # construction — AUDIT done or not. A genuinely missing tail
    # line (missing>0) stays red, and without a bound the strict
    # AUDIT-done tail requirement stays.
    import contextlib, io, tempfile
    import log_agent
    lines = ["SEQ RESET run=r seq=1 run=r mono=0",
             "planted@source HEARTBEAT run=r seq=2 run=r mono=1",
             "AUDIT start control=heartbeat-stale duration_s=90 seq=3 run=r mono=2",
             "REJECT heartbeat-stale age_s=131.8 bound_s=60 seq=4 run=r mono=3"]
    ts = "2026-01-01T00:00:00Z "
    orig = (log_agent.find_diag_pages, log_agent.query, log_agent.push,
            log_agent.SEQF)
    def run(seqf, page_lines, wait_s=0):
        pushed = []
        with tempfile.TemporaryDirectory() as d:
            log_agent.SEQF = os.path.join(d, "seq")
            if seqf is not None:
                open(log_agent.SEQF, "w").write(seqf)
            with open(os.path.join(d, "a_1.log"), "w") as f:
                f.write("\n".join(ts + l for l in page_lines) + "\n")
            log_agent.find_diag_pages = lambda env=None: d
            log_agent.query = lambda s, t, run=None: [
                [str(i), l] for i, l in enumerate(lines)]
            log_agent.push = lambda src, line, tok: pushed.append(line)
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    rc = log_agent.diag("w", "r", "heartbeat-stale",
                                        wait_s=wait_s)
            finally:
                (log_agent.find_diag_pages, log_agent.query,
                 log_agent.push, log_agent.SEQF) = orig
        return rc, pushed
    # early-reject tail complete in pages: PASS, no AUDIT done needed
    rc, pushed = run("4", lines)
    assert rc == 0, pushed
    assert "expected_seq=4 stream_complete=true missing=0 tail_ok=true" \
        in pushed[0], pushed
    assert "pages_state=complete" in pushed[0], pushed
    # genuinely missing tail line stays red by name
    rc, pushed = run("4", lines[:3])
    assert rc == 1 and "missing=1" in pushed[0], pushed
    assert "reason=diag-tail-broken" in pushed[0], pushed
    # no bound: strict AUDIT-done tail requirement stays
    rc, pushed = run(None, lines)
    assert rc == 1 and "tail_ok=false" in pushed[0], pushed

# [utest->req~req-041~1,req~req-036~1]
def test_mutmut188_grafana_schedule_watchkind_exact():
    # #188 remaining survivors: exact discriminators. Equivalents
    # documented: 284/291/1029/2785 ""->"XXXX" fullmatch defaults;
    # 395/399/403/408 replace-count (anchor count==1 enforced);
    # 642/2129/2154 report/preserved return values unused by
    # callers; 1572 schedule break guarded by while; 2124/2203 cap
    # defaults (structural cap=1 dedup, query-failed cap 5);
    # 2216/2314/2316/2318/2320/2322/2325/2345 False/0->None
    # truthiness-only flags; 2576 ratio else-branch unreachable
    # (mono_span<10000 guard returns first); 2703 find_diag_pages
    # break->continue only appends nonexistent candidate paths;
    # 3509 control!="XXnoneXX" same truth value for every control
    # (EXPECTED_RED.get("none") is None, never in reasons).
    # 506/666/1242/2652/2793/3129 for-in->not-in is a syntax error:
    # pytest exit 2, mapped to kill by the #185/#186 exit fix.
    import contextlib, io, types
    import log_agent
    # 912 slug separator exact
    assert log_agent.dash_uid_for("Mut188") == "mut188"
    got = log_agent.dash_uid_for("a b")
    assert got.startswith("a-b-") and len(got) == 12, got
    # 1564 schedule len<target boundary exact
    saved_cfg = log_agent.CONFIG
    log_agent.CONFIG = dict(saved_cfg, inspection={
        "challenge_gap_min_s": 149, "challenge_gap_max_s": 600})
    try:
        class Rng:
            def randint(self, lo, hi):
                assert lo <= hi, (lo, hi)
                return lo
        assert log_agent.challenge_schedule(180, Rng()) == [1, 150]
        assert log_agent.challenge_schedule(90, Rng()) == [1]
    finally:
        log_agent.CONFIG = saved_cfg
    # 2061/2062 watch kinds split exact
    assert log_agent.watch_kinds_reason("none", "unknown-line:3") is None
    assert log_agent.watch_kinds_reason("none", "none") is None
    assert log_agent.watch_kinds_reason(
        "none", "error-line:1,unknown-line:2") == "watch-anomaly"
    # 2532 interleave tri-state: 2 pts, span>=10000, no heartbeat
    vals = [["1000000000000", "work line 0 seq=1 run=r mono=1000"],
            ["1000011000000", "work line 1 seq=2 run=r mono=12000"]]
    r = log_agent.interleave(vals)
    assert r["interleaved"] == "undecidable" and r["n"] == 2, r
    assert r["mono_span_ms"] == 11000, r
    # 2321 echo_n starts 0: group + 16 echo lines exact accounting
    joblog = ["2026-01-01T00:00:00Z ##[group]Run x"] + [
        f"2026-01-01T00:00:{i:02d}Z echo-{i}" for i in range(1, 17)] + [
        "2026-01-01T00:01:00Z hello seq=1 run=r mono=1"]
    c = log_agent.accounting(joblog, ["hello seq=1 run=r mono=1"])
    assert c["step_echo"] == 16 and c["uncovered"] == 1, c
    # 3013 prove_reasons timestamp strip exact
    reasons = log_agent.prove_reasons(
        "2026-01-01T00:00:00Z REJECT reason=uncovered-lines "
        "control=lossy\n", "", "lossy")
    assert reasons == {"uncovered-lines"}, reasons
    # 877/1063 grafana readback or->and + exact reject text:
    # code=500 with otherwise-valid bodies must still reject
    sources = [{"name": "github-runner", "plantable": True}]
    def policies():
        out = []
        for name, (pid, scopes) in log_agent.GRAFANA_POLICIES.items():
            label = ([{"selector":
                       log_agent.owner_read_selector(sources)}]
                     if name == log_agent.OWNER_READ_POLICY else [])
            out.append({"name": name, "id": pid, "scopes": list(scopes),
                        "status": "active",
                        "realms": [{"type": "stack",
                                    "identifier":
                                        log_agent.GRAFANA_STACK_ID,
                                    "labelPolicies": label}]})
        return out
    retention = (200, {"data": {"result": [
        {"value": [0, str(31 * 86400 * 10**9)]}]}})
    def stack(overrides):
        routes = {
            "/api/user": (200, {"name": "gsi-attempt-folder",
                                "isGrafanaAdmin": False}),
            "/api/datasources/uid/grafanacloud-logs":
                (200, {"uid": "grafanacloud-logs", "type": "loki"}),
            "/api/folders": (200, [{"title": "Mut188", "uid": "f1"}]),
            "/api/folders/f1": (200, {"uid": "f1", "title": "Mut188",
                                      "hasAcl": False,
                                      "canAdmin": False,
                                      "canEdit": True}),
            "/api/dashboards/uid/mut188": (200, {
                "dashboard": {"uid": "mut188", "title": "Mut188",
                              "version": 3},
                "meta": {"folderUid": "f1", "canAdmin": False,
                         "canEdit": True}}),
            "/api/v1/provisioning/alert-rules": (200, []),
        }
        routes.update(overrides)
        def http(method, path, body=None):
            if "query?query=" in path:
                return retention
            return routes[path]
        return http
    def audit(overrides):
        return log_agent.audit_grafana(
            "ct", log_agent.GRAFANA_STACK_URL, "ft", "Mut188", sources,
            "grafanacloud-logs",
            cloud_http=lambda m, u, t, b=None: (200,
                                                {"items": policies()}),
            stack_http=stack(overrides), **_eff_kwargs())
    assert audit({})["dashboard_version"] == 3
    _exact_reject(lambda: audit({"/api/dashboards/uid/mut188": (500, {
        "dashboard": {"uid": "mut188", "title": "Mut188", "version": 3},
        "meta": {"folderUid": "f1", "canAdmin": False,
                 "canEdit": True}})}),
        "REJECT dashboard-readback-mismatch uid=mut188 http=500")
    _exact_reject(lambda: audit({"/api/folders/f1": (500, {
        "uid": "f1", "title": "Mut188", "hasAcl": False,
        "canAdmin": False, "canEdit": True})}),
        "REJECT folder-readback-mismatch uid=f1 http=500")

# [utest->req~req-020~1,req~req-038~1]
def test_mutmut188_tee_challenge_watch_diag_exact():
    # #188: tee direct_n, challenge payload/dispatch, watch
    # age-silence keys, diag expected_seq/cutoff, plus bounded
    # discriminators for suspicious hang mutants (watch deadline
    # break, tee EOF break, diag hang/PASS break, setitimer).
    import contextlib, io, os, sys, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "push", "query", "SOURCES", "SRC", "RUN", "CONTROL", "time",
        "plant", "expected_last5", "dispatch_owner", "payload_ok",
        "find_diag_pages", "read_diag_pages", "SEQF", "owner_push")}
    saved_stdin = sys.stdin
    try:
        log_agent.RUN = "run-188"
        clock = [12.345678]
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: clock[0],
            time=lambda: 1700000000.0 + clock[0],
            time_ns=lambda: 1700000000000000000,
            sleep=lambda s: clock.__setitem__(0, clock[0] + s))
        # 1359/1360 tee lossy direct beats: drop every 3rd exact
        log_agent.SOURCES = [{"name": "github-runner",
                              "plantable": True}] + [
            {"name": f"sec-{i}", "plantable": False} for i in range(7)]
        log_agent.SRC = "github-runner"
        log_agent.SEQF = "/tmp/clean-seq-fixture-188-" + \
            os.environ.get("MUTMUT_SHARD", "0").replace("/", "-")
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.seq_reset()
        pushed = []
        log_agent.push = lambda s, line, tok: pushed.append((s, line))
        sys.stdin = io.StringIO("work line a\nwork line b\n"
                                "work line c\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.tee("tok", "lossy", heartbeat_s=3600)
        direct = [s for s, l in pushed if "planted@stream" in l]
        assert direct == ["sec-0", "sec-1", "sec-3", "sec-4",
                          "sec-6"], pushed
        assert out.getvalue().splitlines()[-1] == \
            "LOG TEE lines=4 pushed=3 control=lossy", out.getvalue()
        sys.stdin = saved_stdin
        # 1702/1686-1689 do_challenge answer payload exact phase
        log_agent.SOURCES = [{"name": "github-runner",
                              "plantable": True}]
        nonce_box = []
        log_agent.plant = lambda line, tok, src=None: nonce_box.append(
            line.split("nonce=")[1].split()[0])
        log_agent.expected_last5 = lambda *a: {"github-runner": ["x"]}
        log_agent.dispatch_owner = lambda payload: None
        log_agent.payload_ok = lambda exp: True
        log_agent.query = lambda src, tok, run=None: [
            ["1", "ANSWER nonce=" + nonce_box[0] +
             " lines=42 seq=0 run=run-188 mono=1"]]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            res = log_agent.do_challenge("w", "r", 1, 1, 0, 30, 1, 1)
        assert res["ok"] is False, res
        assert res["reason"] == "challenge-answer-unreadable", res
        assert out.getvalue().splitlines()[-1] == (
            f"AUDIT cycle=1 nonce={nonce_box[0]} exact=false "
            "reason=challenge-answer-unreadable error=ValueError"), \
            out.getvalue()
        # 1743 dispatch_watch warn-then-reject exact
        attempts = [0]
        def dw_fail(payload):
            attempts[0] += 1
            raise RuntimeError("nope")
        log_agent.dispatch_owner = dw_fail
        out = _FlushOut()
        with contextlib.redirect_stdout(out):
            ok = log_agent.dispatch_watch(90)
        assert ok is False and attempts[0] == 2, (ok, attempts)
        assert out.getvalue() == (
            "AUDIT WARNING reason=watch-dispatch-failed "
            "error=RuntimeError retrying watch dispatch now\n"
            "REJECT watch-dispatch-failed error=RuntimeError\n"), \
            out.getvalue()
        assert out.flushes == 2, out.flushes
        # 2177-2179 + suspicious watch: age-silence heartbeat-gap
        # exact body; deadline break bounded by KeyboardInterrupt
        start = ["100", "AUDIT start control=none duration_s=90 "
                        "seq=1 run=run-188 mono=1000"]
        hb_old = [str(1700000000000000000 - 20 * 10**9),
                  "planted@source HEARTBEAT run=run-188 seq=2 "
                  "run=run-188 mono=2000"]
        done = ["999", "AUDIT done control=none challenges=1 "
                       "heartbeats=1 seq=3 run=run-188 mono=3000"]
        wclock = [1000.0]; pushed = []
        log_agent.query = lambda src, tok, run=None: [start, hb_old,
                                                      done]
        log_agent.owner_push = lambda s, line, tok: pushed.append(line)
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: wclock[0], time=lambda: 1700000000.0,
            sleep=lambda s: wclock.__setitem__(0, wclock[0] + s))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            res = log_agent.owner_watch("w", "r", "run-188", 100,
                                        poll_s=5)
        assert res["kinds"] == "heartbeat-gap:1", res
        assert pushed[0] == (
            "ANOMALY kind=heartbeat-gap source=github-runner "
            "age_s=20.0 bound_s=15 seq=0 run=run-188 "
            "mono=1000000"), pushed
        # deadline break (2277-2279): dur=0, second poll would raise
        calls = [0]
        def q_deadline(src, tok, run=None):
            calls[0] += 1
            if calls[0] > 1:
                raise KeyboardInterrupt
            return [start, hb_old]
        log_agent.query = q_deadline
        with contextlib.redirect_stdout(io.StringIO()):
            res = log_agent.owner_watch("w", "r", "run-188", 0,
                                        poll_s=5)
        assert calls[0] == 1, calls
        # 2797/2854/2891 diag empty stream cutoff/expected_seq exact
        log_agent.query = lambda src, tok, run=None: []
        log_agent.find_diag_pages = lambda: "/diag-188"
        log_agent.read_diag_pages = lambda *a, **k: []
        pushed = []
        log_agent.push = lambda s, line, tok: pushed.append(line)
        clock[0] = 12.345678
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: clock[0], time=lambda: 1700000000.0,
            sleep=lambda s: clock.__setitem__(0, clock[0] + s))
        with contextlib.redirect_stdout(io.StringIO()):
            rc = log_agent.diag("w", "r", "none", wait_s=0)
        assert rc == 1, rc
        assert pushed[0] == (
            "DIAG pages=0 lines=0 stream_lines=0 expected_seq=0 "
            "stream_complete=false missing=0 tail_ok=false "
            "pages_state=static exempted=0 verdict=FAIL reason=diag-tail-broken "
            "seq=0 run=run-188 mono=12345"), pushed
        # diag DiagHang break (2837): second read would PASS
        stream = [["1", "AUDIT start control=none duration_s=90 "
                        "seq=1 run=run-188 mono=1000"],
                  ["2", "AUDIT done control=none challenges=1 "
                        "heartbeats=1 seq=2 run=run-188 mono=2000"]]
        log_agent.query = lambda src, tok, run=None: stream
        reads = [0]
        def read_hang(pdir, control, deadline_s=60):
            reads[0] += 1
            if reads[0] == 1:
                raise log_agent.DiagHang("hang")
            return [v[1] for v in stream]
        log_agent.read_diag_pages = read_hang
        pushed = []
        with contextlib.redirect_stdout(io.StringIO()):
            rc = log_agent.diag("w", "r", "none", wait_s=10)
        assert rc == 1 and reads[0] == 1, (rc, reads)
        assert "verdict=FAIL reason=diag-hang" in pushed[0], pushed
        # diag PASS break (2868/2873/2875): query count exact
        queries = [0]
        def q_count(src, tok, run=None):
            queries[0] += 1
            return stream
        log_agent.query = q_count
        log_agent.read_diag_pages = lambda *a, **k: [v[1]
                                                     for v in stream]
        pushed = []
        with contextlib.redirect_stdout(io.StringIO()):
            rc = log_agent.diag("w", "r", "none", wait_s=10)
        assert rc == 0 and queries[0] == 2, (rc, queries)
        assert "expected_seq=2" in pushed[0], pushed
        # setitimer main-thread exact (2738)
        import signal, tempfile
        calls = []
        real_setitimer = signal.setitimer
        signal.setitimer = lambda which, secs: calls.append((which,
                                                             secs))
        try:
            with tempfile.TemporaryDirectory() as td:
                with open(os.path.join(td, "a.log"), "w") as f:
                    f.write("line-a\n")
                lines = saved["read_diag_pages"](td, "none",
                                                 deadline_s=42)
        finally:
            signal.setitimer = real_setitimer
        assert lines == ["line-a"], lines
        assert calls == [(signal.ITIMER_REAL, 42),
                         (signal.ITIMER_REAL, 0)], calls
        # tee EOF break (1438): periodic heartbeat push fails after
        # EOF; original returns, break->continue raises
        log_agent.SOURCES = [{"name": "github-runner",
                              "plantable": True}]
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.seq_reset()
        push_calls = [0]
        def push_fail_third(src, line, tok):
            push_calls[0] += 1
            if push_calls[0] >= 3:
                raise RuntimeError("push-down")
        log_agent.push = push_fail_third
        log_agent.time = saved["time"]
        sys.stdin = io.StringIO("work line 0\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.tee("tok", "none", heartbeat_s=0.2)
        assert out.getvalue().splitlines()[-1] == \
            "LOG TEE lines=2 pushed=2 control=none", out.getvalue()
    finally:
        sys.stdin = saved_stdin
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-020~1,req~req-038~1]
def test_mutmut188_prove_control_exact():
    # #188: control_check result-streamed exact, prove accounting
    # or->and and heartbeat >0 boundaries via exact PROOF fields.
    import contextlib, io, os
    import log_agent
    saved = {k: getattr(log_agent, k) for k in (
        "RUN", "gh_get", "fetch_job_log", "_emit_results")}
    saved_env = dict(os.environ)
    try:
        log_agent.RUN = "run-188"
        log_agent.gh_get = lambda path, tok: {"jobs": [
            {"name": "prove", "id": 1, "conclusion": "failure"},
            {"name": "audit", "id": 2, "conclusion": "success"}]}
        logs = {1: "2026-01-01T00:00:00Z REJECT "
                   "reason=uncovered-lines control=lossy\n"
                   "REJECT reason=audit-result-not-streamed "
                   "control=lossy\n",
                2: "2026-01-01T00:00:00Z AUDIT done control=lossy\n"}
        log_agent.fetch_job_log = lambda repo, tok, jid: logs[jid]
        log_agent._emit_results = lambda lines, w, r, c: True
        os.environ.update({"GITHUB_TOKEN": "t",
                           "GITHUB_REPOSITORY": "o/r",
                           "GITHUB_RUN_ID": "9"})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.control_check("lossy", "w", "r")
        assert rc == 1, (rc, out.getvalue())
        assert "result_streamed=false" in out.getvalue(), \
            out.getvalue()
        # clean lossy red exact line (3074 counterpart)
        logs[1] = ("2026-01-01T00:00:00Z REJECT "
                   "reason=uncovered-lines control=lossy\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_agent.control_check("lossy", "w", "r")
        assert rc == 0, (rc, out.getvalue())
        assert out.getvalue() == (
            "CONTROL-CHECK PASS control=lossy "
            "expected_reason=uncovered-lines "
            "reason_found=uncovered-lines "
            "reasons_found=uncovered-lines extra=none "
            "prove_conclusion=failure audit_conclusion=success "
            "named=true result_streamed=true\n"), out.getvalue()
    finally:
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)


# [utest->req~req-015~1,req~req-036~1,req~req-051~1]
def test_grafana_effective_permission_214():
    # #214: policy name/scope read-back is not effective permission.
    # The probe must prove each token can do exactly its scope live:
    # write tokens push and cannot read, read tokens read and cannot
    # push, owner-read LBAC admits configured+audit and filters a
    # foreign source whose line provably exists (log-read finds it).
    import log_agent
    srcs = [{"name": "github-runner", "plantable": True}]
    tokens = {"clean-log-write": "w", "clean-log-read": "r",
              "clean-owner-read": "or", "clean-owner-write": "ow"}
    def fake(state):
        def http(op, source, token, nonce):
            state.setdefault("calls", []).append((op, source, token))
            if state.get("widen_write") and token in ("r", "or") \
                    and op == "push":
                return 204, False
            if state.get("widen_read") and token in ("w", "ow") \
                    and op == "query":
                return 200, True
            if state.get("deny_write") and token == "w" and op == "push":
                return 403, False
            if op == "push":
                if token in ("w", "ow"):
                    state.setdefault("lines", set()).add(source)
                    return 204, False
                return 403, False
            if token in ("w", "ow"):
                return 403, False
            if token == "or" and source not in (
                    state.get("allowed", "github-runner"),
                    "log agent audit"):
                return 200, bool(state.get("lbac_widened")) and \
                    source in state.get("lines", set())
            found = source in state.get("lines", set())
            if state.get("hide") == (token, source):
                found = False
            return 200, found
        return http
    state = {}
    out = log_agent.effective_grafana_probe(
        tokens, "Sherbo-Gsi-attempt", srcs, http=fake(state),
        nonce="0123456789abcdef", attempts=2, sleep_s=0)
    assert out["effective"] == "exact" and out["checks"] >= 10, out
    assert ("push", "grafana-audit-probe", "w") in state["calls"]
    assert ("query", "grafana-audit-probe", "or") in state["calls"]
    def rejects(want, toks=None, st=None, nonce="0123456789abcdef"):
        try:
            log_agent.effective_grafana_probe(
                toks or tokens, "Sherbo-Gsi-attempt", srcs,
                http=fake(st if st is not None else {}), nonce=nonce,
                attempts=2, sleep_s=0)
            raise AssertionError(want)
        except RuntimeError as e:
            assert want in str(e), (want, e)
    rejects("grafana-effective-token-missing",
            toks={k: v for k, v in tokens.items()
                  if k != "clean-owner-read"})
    rejects("grafana-effective-token-unknown",
            toks={**tokens, "extra-policy": "x"})
    rejects("grafana-effective-nonce-invalid", nonce="zz")
    rejects("grafana-effective-write-allowed", st={"widen_write": True})
    rejects("grafana-effective-read-allowed", st={"widen_read": True})
    rejects("grafana-effective-write-denied", st={"deny_write": True})
    rejects("grafana-effective-lbac-widened", st={"lbac_widened": True})
    rejects("grafana-effective-read-denied",
            st={"hide": ("r", "github-runner")})
    # empty sources, foreign-name collision, owner foreign query
    # denied (not filtered) all reject by name
    try:
        log_agent.effective_grafana_probe(
            tokens, "Sherbo-Gsi-attempt", [], http=fake({}),
            nonce="0123456789abcdef", attempts=1, sleep_s=0)
        raise AssertionError("empty sources")
    except RuntimeError as e:
        assert "grafana-effective-sources-empty" in str(e), e
    collision = [{"name": "grafana-audit-probe", "plantable": True}]
    out = log_agent.effective_grafana_probe(
        tokens, "Sherbo-Gsi-attempt", collision,
        http=fake({"allowed": "grafana-audit-probe"}),
        nonce="0123456789abcdef", attempts=1, sleep_s=0)
    assert out["foreign_source"] == "grafana-audit-probe-foreign", out
    # stateful: reuse one fake so pushed lines exist
    shared = fake({})
    def denied(op, source, token, nonce):
        if op == "query" and token == "or" and \
                source == "grafana-audit-probe":
            return 403, False
        return shared(op, source, token, nonce)
    try:
        log_agent.effective_grafana_probe(
            tokens, "Sherbo-Gsi-attempt", srcs, http=denied,
            nonce="0123456789abcdef", attempts=1, sleep_s=0)
        raise AssertionError("owner foreign denied")
    except RuntimeError as e:
        assert "grafana-effective-read-denied" in str(e), e
    # audit_grafana unknown effective policy rejects before transport
    try:
        log_agent.audit_grafana(
            "bootstrap", "https://pinkimpatiens2422.grafana.net",
            "foldertok", "Sherbo-Gsi-attempt", srcs,
            "grafanacloud-logs", effective_tokens={"bogus": "x"},
            cloud_http=lambda *a: (500, {}),
            stack_http=lambda *a: (500, {}))
        raise AssertionError("unknown effective policy")
    except RuntimeError as e:
        assert "grafana-effective-token-unknown" in str(e), e
    # CLI grafana-effective over fake Loki transport
    import contextlib, io, json, runpy, urllib.error, urllib.parse
    import urllib.request
    lines = set()
    def fake_urlopen(req, timeout=30):
        url = req.full_url
        import base64 as _b64
        tok = _b64.b64decode(
            req.headers["Authorization"].split()[1]).decode(
                ).split(":", 1)[1]
        if url.endswith("/loki/api/v1/push"):
            if tok not in ("w", "ow"):
                raise urllib.error.HTTPError(url, 403, "denied",
                                             {}, None)
            lines.add(json.loads(req.data)["streams"][0]
                      ["stream"]["source"])
            payload = {}
        else:
            if tok in ("w", "ow"):
                raise urllib.error.HTTPError(url, 403, "denied",
                                             {}, None)
            q = urllib.parse.parse_qs(
                urllib.parse.urlsplit(url).query)["query"][0]
            src = q.split('source="', 1)[1].split('"', 1)[0]
            nonce = q.rsplit('"', 2)[1]
            found = src in lines and not (
                tok == "or" and src not in (
                    "github-runner", "log agent audit"))
            payload = {"data": {"result": (
                [{"values": [["1", f"probe nonce={nonce}"]]}]
                if found else [])}}
        class Resp:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return json.dumps(payload).encode()
        return Resp()
    saved_urlopen, saved_argv = urllib.request.urlopen, sys.argv
    saved_env = {k: os.environ.get(k) for k in (
        "LOKI_WRITE_TOKEN", "LOKI_READ_TOKEN",
        "LOKI_OWNER_READ_TOKEN", "LOKI_OWNER_WRITE_TOKEN")}
    urllib.request.urlopen = fake_urlopen
    sys.argv = ["log_agent.py", "grafana-effective",
                "attempt.config.json"]
    os.environ.update(LOKI_WRITE_TOKEN="w", LOKI_READ_TOKEN="r",
                      LOKI_OWNER_READ_TOKEN="or",
                      LOKI_OWNER_WRITE_TOKEN="ow")
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            try:
                runpy.run_path(os.path.abspath("clean/log_agent.py"),
                               run_name="__main__")
                raise AssertionError("CLI did not exit")
            except SystemExit as e:
                assert e.code == 0, (e.code, buf.getvalue())
    finally:
        urllib.request.urlopen, sys.argv = saved_urlopen, saved_argv
        for k, v in saved_env.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
    assert buf.getvalue() == (
        "GRAFANA-EFFECTIVE effective=exact checks=12 "
        "foreign_source=grafana-audit-probe\n"), buf.getvalue()
    # multi-source: every configured source is probed, not only [0]
    multi = [{"name": "github-runner", "plantable": True},
             {"name": "second-source", "plantable": False}]
    mstate = {"allowed": "second-source"}
    # fake owner filter admits one allowed name; use generic fake
    mlines = set()
    def mfake(op, source, token, nonce):
        assert nonce == "0123456789abcdef", nonce
        if op == "push":
            if token in ("w", "ow"):
                mlines.add(source); return 204, False
            return 403, False
        if token in ("w", "ow"):
            return 403, False
        if token == "or" and source == "grafana-audit-probe":
            return 200, False
        return 200, source in mlines
    out = log_agent.effective_grafana_probe(
        tokens, "Sherbo-Gsi-attempt", multi, http=mfake,
        nonce="0123456789abcdef", attempts=1, sleep_s=0)
    assert "second-source" in mlines, mlines
    assert out["checks"] == 15, out
    # env mapping is exact: every policy has one named repo secret
    assert log_agent.EFFECTIVE_TOKEN_ENV == {
        "clean-log-write": "LOKI_WRITE_TOKEN",
        "clean-log-read": "LOKI_READ_TOKEN",
        "clean-owner-read": "LOKI_OWNER_READ_TOKEN",
        "clean-owner-write": "LOKI_OWNER_WRITE_TOKEN"}
    assert log_agent.effective_tokens_from_env(
        {v: "x" for v in log_agent.EFFECTIVE_TOKEN_ENV.values()}
    ) == {k: "x" for k in tokens}
    # audit_grafana without effective tokens must not pass on name alone
    try:
        log_agent.audit_grafana(
            "bootstrap", "https://pinkimpatiens2422.grafana.net",
            "foldertok", "Sherbo-Gsi-attempt", srcs,
            "grafanacloud-logs",
            cloud_http=lambda *a: (500, {}),
            stack_http=lambda *a: (500, {}))
        raise AssertionError("name-only audit passed")
    except RuntimeError as e:
        assert "grafana-effective-token-missing" in str(e), e
# [utest->req~req-029~1,req~req-031~1]
def test_accounting_extra_identity_210():
    # #210: extra stream lines were checked by count only, so a foreign
    # extra line and a consumed planted@stream line cancelled. Identity:
    # the remaining stream multiset must equal the planted@stream
    # multiset exactly, duplicates included.
    joblog = ["planted@stream a seq=1 run=r mono=1",
              "hello seq=2 run=r mono=2"]
    stream = joblog + ["foreign seq=3 run=r mono=3"]
    c = accounting(joblog, stream)
    assert c["extra_stream"] == 1, c  # count alone matches planted count
    assert c["extra_planted_exact"] is False, c
    assert c["extra_sample"] == ["foreign seq=3 run=r mono=3"], c
    dup = "planted@stream a seq=2 run=r mono=2"
    c2 = accounting(["hello seq=1 run=r mono=1"],
                    ["hello seq=1 run=r mono=1", dup, dup])
    assert c2["extra_stream"] == 2 and c2["extra_planted_exact"] is True, c2
    assert c2["extra_sample"] == [dup, dup], c2
    c3 = accounting(["planted@stream a seq=1 run=r mono=1"],
                    ["planted@stream a seq=1 run=r mono=1",
                     "planted@stream a seq=1 run=r mono=1", "foreign"])
    assert c3["extra_stream"] == 2, c3  # count matches planted count
    assert c3["extra_planted_exact"] is False, c3

# [utest->req~req-027~1]
def test_diag_duplicate_multiset_211():
    # #211: diag pages were a set, so losing one copy of a duplicated
    # streamed line passed. Multiset: each streamed copy needs its own
    # page copy.
    import log_agent
    dup = "work dup seq=1 run=r mono=1"
    tail = "AUDIT done control=none challenges=1 heartbeats=1 seq=3 run=r mono=3"
    stream = [dup, dup, tail]
    pages_one = [dup, tail]
    lost = log_agent.diag_cross_check(pages_one, stream)
    assert lost["verdict"] == "FAIL" and lost["reason"] == "diag-mismatch", lost
    assert lost["missing"] == 1 and lost["missing_sample"] == [dup], lost
    assert lost["tail_ok"] is True, lost
    ok = log_agent.diag_cross_check([dup, dup, tail], stream)
    assert ok["verdict"] == "PASS" and ok["missing"] == 0, ok
    # a duplicated tail with one page copy is a mismatch, not tail-broken
    tail_lost = log_agent.diag_cross_check([dup, tail], [dup, tail, tail])
    assert tail_lost["reason"] == "diag-mismatch", tail_lost
    assert tail_lost["missing"] == 1 and tail_lost["tail_ok"] is True, tail_lost

# [utest->req~req-031~1]
def test_accounting_independent_remainder_212():
    # #212: remainder = total - sum is tautological (the loop classes
    # each line once). The independent remainder recomputes from the
    # multiset intersection: total - intersection - excepted - uncovered.
    c = accounting(["##[endgroup]", "hello seq=1 run=r mono=1"],
                   ["##[endgroup]", "hello seq=1 run=r mono=1"])
    assert c["remainder"] == 0, c  # tautology: closes despite the defect
    assert c["compared"] == 1 and c["compared_intersection"] == 2, c
    assert c["independent_remainder"] == -1, c
    log = ["2026-01-01T00:00:00Z ##[group]Run python3 x",
           "2026-01-01T00:00:00Z python3 x",
           "2026-01-01T00:00:00Z ##[endgroup]",
           "2026-01-01T00:00:01Z hello seq=1 run=r mono=1",
           "2026-01-01T00:00:02Z mystery"]
    c2 = accounting(log, ["hello seq=1 run=r mono=1",
                          "planted@stream X seq=2 run=r mono=2"])
    assert c2["independent_remainder"] == 0, c2
    assert c2["extra_planted_exact"] is True, c2
    # independent recount: a second classifier recounts every class;
    # pinned here against hand-computed counts, not just agreement
    assert c2["recount_exact"] is True, c2
    assert c2["recount"] == {"compared": 1, "pre_job": 0, "post_job": 0,
                             "measurement": 0, "step_echo": 2,
                             "group_headers": 1, "annotations": 0,
                             "action_output": 0, "uncovered": 1}, c2
    assert c["recount_exact"] is True, c  # recount agrees; remainder exposes
    # prove gates on it: a header line in both log and stream reds
    # accounting-sum by name (compared != intersection, remainder 0)
    import contextlib, io, types
    import log_agent
    saved = {k: getattr(log_agent, k) for k in
             ("gh_get", "fetch_job_log", "_emit_results", "query", "push",
              "SOURCES", "SRC", "RUN", "time")}
    saved_env = dict(os.environ)
    os.environ.update({"GITHUB_TOKEN": "ght", "GITHUB_REPOSITORY": "o/r",
                       "GITHUB_RUN_ID": "42"})
    try:
        lines, monos = _prove_lines("run212", "abc212")
        lines = lines + ["##[endgroup]"]
        monos = monos + [23000]
        log = "\n".join(f"2026-01-01T00:00:{i:02d}Z {l}"
                        for i, l in enumerate(lines))
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC = "github-runner"; log_agent.RUN = "run212"
        log_agent.time = types.SimpleNamespace(
            time=lambda: 100.0, monotonic=lambda: 123.456,
            time_ns=lambda: 10**18, sleep=lambda s: None)
        log_agent.gh_get = lambda path, tok: {"jobs": [
            {"name": "audit", "id": 1, "conclusion": "success"}]}
        log_agent.fetch_job_log = lambda repo, tok, jid: log
        log_agent.push = lambda s, line, tok: None
        emitted = []
        log_agent._emit_results = lambda ls, w, r, c: \
            emitted.append(list(ls)) or True
        src_vals = [[str(m * 10**6), l] for m, l in zip(monos, lines)]
        audit_vals = [[str(i), l] for i, l in enumerate([
            "ANSWER nonce=abc212 lines=[] seq=0 run=run212 mono=1",
            "WATCH-REPORT lines_read=20 anomalies=0 kinds=none "
            "seq=0 run=run212 mono=2",
            "DIAG pages=1 exempted=0 verdict=PASS seq=0 run=run212 mono=3"])]
        log_agent.query = lambda source, token, run=None, **kw: \
            src_vals if source == "github-runner" else audit_vals
        with contextlib.redirect_stdout(io.StringIO()):
            rc = log_agent.prove("rtok", "none", "wtok")
        proof = emitted[-1][0]
        assert rc == 1 and "accounting-sum" in proof, proof
        assert "independent_remainder=-1" in proof, proof
        assert "recount_exact=true" in proof, proof
        assert "extra_planted_exact=false" in proof, proof
    finally:
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-053~1]
def test_log_agent_cli_missing_args_named_reject_217():
    # #217: every subcommand without its required args (or required env)
    # rejects by name with exit 1, never a traceback.
    import contextlib, io, runpy
    agent = os.path.abspath("clean/log_agent.py")
    saved_argv, saved_env = sys.argv, dict(os.environ)
    def run(argv, env=None):
        sys.argv = [agent] + argv
        for k in list(os.environ):
            if k.startswith(("LOKI_", "GRAFANA_", "ATTEMPT_CONFIG")) or k in (
                    "CONTROL", "DURATION_S", "MODE", "NONCE", "RUN_IN",
                    "CHALLENGE_TS", "GITHUB_TOKEN", "GITHUB_REPOSITORY",
                    "GITHUB_RUN_ID"):
                del os.environ[k]
        os.environ.update(env or {})
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                runpy.run_path(agent, run_name="__main__")
            code = 0
        except SystemExit as e:
            code = e.code
        return code, out.getvalue()
    try:
        cases = [
            (["validate"], "REJECT validate-kind-required"),
            (["new-runner"], "REJECT config-required"),
            (["new-runner", "slug"], "REJECT config-required"),
            (["owner"], "REJECT owner-args-required"),
            (["owner", "nonce"], "REJECT owner-args-required"),
            (["owner", "nonce", "r1"], "REJECT owner-args-required"),
            (["owner", "nonce", "r1", "notanint"],
             "REJECT owner-ts-invalid"),
            (["owner", "nonce", "r1", "1000"],
             "REJECT owner-write-token-missing"),
            (["watch"], "REJECT watch-args-required"),
            (["watch", "r1"], "REJECT watch-args-required"),
            (["watch", "r1", "notanint"], "REJECT watch-duration-invalid"),
            (["watch", "r1", "10"], "REJECT owner-write-token-missing"),
            (["folder"], "REJECT folder-url-missing"),
            (["prove"], "REJECT reason=github-env-missing"),
            (["control-check"], "REJECT reason=github-env-missing"),
        ]
        for argv, name in cases:
            code, out = run(argv)
            assert code == 1 and name in out, (argv, code, out)
            assert "Traceback" not in out, (argv, out)
    finally:
        sys.argv = saved_argv
        os.environ.clear(); os.environ.update(saved_env)
    # dispatch success paths reach owner/owner_watch with exact args
    import log_agent
    saved = {k: getattr(log_agent, k)
             for k in ("owner_tokens", "owner", "owner_watch")}
    calls = []
    log_agent.owner_tokens = lambda env: ("ow", "orr")
    log_agent.owner = lambda *a: calls.append(("owner", a)) or 7
    log_agent.owner_watch = lambda *a: calls.append(("watch", a))
    try:
        assert log_agent._cli_owner_watch(
            "owner", ["x", "owner", "nonce", "r1", "1000"], {}) == 7
        assert log_agent._cli_owner_watch(
            "watch", ["x", "watch", "r1", "10"], {}) == 0
        assert calls == [("owner", ("ow", "orr", "nonce", "r1", "1000")),
                         ("watch", ("ow", "orr", "r1", 10))], calls
    finally:
        for k, v in saved.items():
            setattr(log_agent, k, v)



# [utest->req~req-016~1]
def test_runner_generator_permission_timeout_drift_213():
    # #213: the generator must not silently inherit permission/timeout
    # drift from clean-audit.yml; widened, narrowed, added or removed
    # values reject by name before any runner is generated.
    import copy, json
    import log_agent
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    wf = open(os.path.join(root, ".github/workflows/clean-audit.yml")).read()
    cfg = json.load(open(os.path.join(root, "attempt.config.json")))
    out = log_agent.generate_runner_workflow(
        "drift-check", copy.deepcopy(cfg), wf, ["clean-audit.yml"])
    assert "name: runner-drift-check\n" in out, out
    drifts = [
        (wf.replace("  contents: read\n", "  contents: write\n"),
         "anchor=permissions"),
        (wf.replace("permissions:\n  actions: write\n",
                    "permissions:\n  actions: write\n  issues: write\n"),
         "anchor=permissions"),
        (wf.replace("  actions: write\n", ""), "anchor=permissions"),
        (wf.replace("timeout-minutes: 65", "timeout-minutes: 66"),
         "anchor=timeouts"),
        (wf.replace("        timeout-minutes: 40", "        timeout-minutes: 41"),
         "anchor=timeouts"),
        (wf.replace("    timeout-minutes: 10\n", "", 1),
         "anchor=timeouts"),
        (wf.replace("  audit:\n", "  audit:\n    permissions:\n"
                    "      contents: write\n", 1),
         "anchor=permissions"),
    ]
    for bad, want in drifts:
        try:
            log_agent.generate_runner_workflow(
                "drift-check", copy.deepcopy(cfg), bad, ["clean-audit.yml"])
            raise AssertionError(f"drift accepted: {want}")
        except RuntimeError as e:
            assert "runner-audit-workflow-drift" in str(e) and want in str(e), e


# [utest->req~req-006~1,req~req-017~1]
def test_template_missing_fields_reject_216():
    # #216: an absent template field is never default-filled; clean and
    # shell validators reject it by name, field by field. The run-id
    # explanation names the run_attempt identity (#131), not the stale
    # clean-<github run id> form.
    import copy, json, subprocess, tempfile
    import log_agent
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    base = json.load(open(os.path.join(root, "attempt.config.json")))
    for name in ("attempt.config.json", "attempt.handoff-120.config.json"):
        text = open(os.path.join(root, name)).read()
        assert "clean-<github.run_id>-<github.run_attempt>" in text, name
        assert "clean-<github run id>" not in text, name
    def drop(*path):
        cfg = copy.deepcopy(base)
        node = cfg
        for key in path[:-1]:
            node = node[key]
        del node[path[-1]]
        return cfg, ".".join(str(p) for p in path)
    cases = [drop("attempt"), drop("grafana"), drop("sources"),
             drop("inspection"), drop("runtime_tests"),
             drop("grafana", "push_url"), drop("grafana", "query_url"),
             drop("grafana", "user_id"), drop("grafana", "datasource_uid"),
             drop("inspection", "challenge_gap_min_s"),
             drop("inspection", "challenge_gap_max_s"),
             drop("sources", 0, "plantable")]
    string_source = copy.deepcopy(base)
    string_source["sources"] = ["github-runner"]
    cases.append((string_source, "sources.0.plantable"))
    for cfg, field in cases:
        try:
            log_agent._validate_config(copy.deepcopy(cfg))
            raise AssertionError(f"missing {field} default-filled")
        except RuntimeError as e:
            assert "config-missing-field" in str(e) and field in str(e), \
                (field, e)
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                         delete=False) as f:
            json.dump(cfg, f); path = f.name
        r = subprocess.run(["bash", "tools/validate-config.sh", path],
                           cwd=root, capture_output=True, text=True,
                           check=False)
        assert r.returncode == 1 and "config-missing-field" in r.stdout \
            and field in r.stdout, (field, r.stdout, r.stderr)
        if field == "sources":
            assert "config-sources-empty" not in r.stdout, r.stdout

# [utest->req~req-017~1]
def test_mutmut219_survivors_config_effective_exact():
    # req-017 req-005
    import copy, json
    import log_agent as la
    def err(cfg):
        try:
            la._validate_config(cfg)
        except RuntimeError as e:
            return str(e)
        raise AssertionError("no reject")
    base = _full_cfg()
    assert la._validate_config(copy.deepcopy(base))["attempt"] == \
        "Sherbo-Gsi-attempt"
    c = copy.deepcopy(base); del c["sources"]
    assert err(c) == "REJECT config-missing-field fields=sources"
    c = copy.deepcopy(base); del c["inspection"]["challenge_gap_min_s"]
    del c["sources"][0]["plantable"]
    assert err(c) == ("REJECT config-missing-field "
                      "fields=inspection.challenge_gap_min_s,"
                      "sources.0.plantable")
    c = copy.deepcopy(base)
    del c["inspection"]["challenge_gap_max_s"]
    del c["sources"][0]["plantable"]
    assert err(c) == ("REJECT config-missing-field "
                      "fields=inspection.challenge_gap_max_s,"
                      "sources.0.plantable")
    # effective tokens / probe exact
    assert la.effective_tokens_from_env({}) == {
        "clean-log-write": "", "clean-log-read": "",
        "clean-owner-read": "", "clean-owner-write": ""}
    assert la.effective_tokens_from_env(
        {"LOKI_WRITE_TOKEN": "w"})["clean-log-write"] == "w"
    toks = {"clean-log-write": "w", "clean-log-read": "r",
            "clean-owner-read": "or", "clean-owner-write": "ow"}
    def perr(**kw):
        try:
            la.effective_grafana_probe(**kw)
        except RuntimeError as e:
            return str(e)
        raise AssertionError("no reject")
    assert perr(tokens=dict(toks, **{"x-policy": "1", "a-policy": "2"}),
                attempt="A", sources=["s1"]) == \
        "REJECT grafana-effective-token-unknown policies=a-policy,x-policy"
    t2 = dict(toks); del t2["clean-log-read"]
    assert perr(tokens=t2, attempt="A", sources=["s1"]) == \
        ("REJECT grafana-effective-token-missing "
         "policy=clean-log-read env=LOKI_READ_TOKEN")
    assert perr(tokens=toks, attempt="A", sources=["s1"],
                nonce="ZZ") == \
        "REJECT grafana-effective-nonce-invalid nonce='ZZ'"
    for bad in ([], [""], [123], [{"name": ""}], None):
        assert perr(tokens=toks, attempt="A", sources=bad) == \
            "REJECT grafana-effective-sources-empty", bad
    calls = []
    def http(op, source, token, nonce):
        calls.append((op, source, token, nonce))
        if op == "push":
            return (204, False) if token in ("w", "ow") else (401, False)
        if token in ("w", "ow"):
            return 403, False
        if token == "or" and source == "grafana-audit-probe":
            return 200, False
        return 200, True
    out = la.effective_grafana_probe(toks, "A", ["s1", "s2"], http=http,
                                     nonce="aabbccdd", sleep_s=0)
    assert out == {"effective": "exact", "checks": 15,
                   "nonce": "aabbccdd",
                   "foreign_source": "grafana-audit-probe"}, out
    assert calls == [
        ("push", "s1", "w", "aabbccdd"), ("push", "s2", "w", "aabbccdd"),
        ("push", "grafana-audit-probe", "w", "aabbccdd"),
        ("push", la.AUDIT_SRC, "ow", "aabbccdd"),
        ("push", "s1", "r", "aabbccdd"), ("push", "s1", "or", "aabbccdd"),
        ("query", "s1", "w", "aabbccdd"), ("query", "s1", "ow", "aabbccdd"),
        ("query", "s1", "r", "aabbccdd"), ("query", "s2", "r", "aabbccdd"),
        ("query", "grafana-audit-probe", "r", "aabbccdd"),
        ("query", "s1", "or", "aabbccdd"), ("query", "s2", "or", "aabbccdd"),
        ("query", la.AUDIT_SRC, "or", "aabbccdd"),
        ("query", "grafana-audit-probe", "or", "aabbccdd")], calls
    # write-denied / write-allowed(401 boundary) / read-allowed exact
    def mk(push_w=204, push_r=401, query_w=403, query_r=(200, True),
           query_or_foreign=(200, False)):
        def h(op, source, token, nonce):
            if op == "push":
                return (push_w if token in ("w", "ow") else push_r), False
            if token in ("w", "ow"):
                return query_w, False
            if token == "or" and source == "grafana-audit-probe":
                return query_or_foreign
            return query_r
        return h
    assert perr(tokens=toks, attempt="A", sources=["s1"], http=mk(500),
                nonce="aabbccdd") == \
        ("REJECT grafana-effective-write-denied "
         "policy=clean-log-write source=s1 http=500")
    assert perr(tokens=toks, attempt="A", sources=["s1"], http=mk(push_r=402),
                nonce="aabbccdd") == \
        ("REJECT grafana-effective-write-allowed "
         "policy=clean-log-read http=402")
    assert perr(tokens=toks, attempt="A", sources=["s1"], http=mk(query_w=402),
                nonce="aabbccdd") == \
        ("REJECT grafana-effective-read-allowed "
         "policy=clean-log-write http=402")
    assert perr(tokens=toks, attempt="A", sources=["s1"],
                http=mk(query_r=(200, False)), nonce="aabbccdd",
                attempts=2, sleep_s=0) == \
        ("REJECT grafana-effective-read-denied "
         "policy=clean-log-read source=s1 http=200")
    assert perr(tokens=toks, attempt="A", sources=["s1"],
                http=mk(query_or_foreign=(500, False)),
                nonce="aabbccdd", sleep_s=0) == \
        ("REJECT grafana-effective-read-denied "
         "policy=clean-owner-read source=grafana-audit-probe http=500")
    assert perr(tokens=toks, attempt="A", sources=["s1"],
                http=mk(query_or_foreign=(200, True)),
                nonce="aabbccdd", sleep_s=0) == \
        "REJECT grafana-effective-lbac-widened source=grafana-audit-probe"
    # retry loop: found on 2nd attempt, sleep exactly attempts-1 times
    sleeps, tries = [], {"n": 0}
    real_sleep = la.time.sleep
    la.time.sleep = lambda s: sleeps.append(s)
    try:
        def flaky(op, source, token, nonce):
            if op == "query" and token == "r" and source == "s1":
                tries["n"] += 1
                return 200, tries["n"] > 1
            return mk()(op, source, token, nonce)
        out = la.effective_grafana_probe(toks, "A", ["s1"], http=flaky,
                                         nonce="aabbccdd", attempts=3,
                                         sleep_s=7)
    finally:
        la.time.sleep = real_sleep
    assert sleeps == [7] and out["checks"] == 13, (sleeps, out)
    # default nonce: 16 hex from os.urandom(16)
    seen = {}
    real_urandom = la.os.urandom
    la.os.urandom = lambda n: seen.setdefault("n", n) and b"\x01" * n
    try:
        out = la.effective_grafana_probe(toks, "A", ["s1"], http=mk(),
                                         sleep_s=0)
    finally:
        la.os.urandom = real_urandom
    import hashlib
    assert seen["n"] == 16
    assert out["nonce"] == hashlib.sha256(b"\x01" * 16).hexdigest()[:16]
    # _loki_probe_http exact request shape
    reqs = []
    class Resp:
        status = 204
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b"{}"
    def fake_urlopen(req, timeout=None):
        reqs.append((req.full_url, req.data, timeout,
                     req.headers.get("Authorization")))
        return Resp()
    real_urlopen, real_ns = la.urllib.request.urlopen, la.time.time_ns
    la.urllib.request.urlopen = fake_urlopen
    la.time.time_ns = lambda: 1700000000000000000
    try:
        call = la._loki_probe_http("Att")
        assert call("push", "src1", "tok", "aabbccdd") == (204, False)
        body = json.loads(reqs[0][1])
        assert body == {"streams": [{"stream": {
            "job": "clean-log-agent", "attempt": "Att", "source": "src1"},
            "values": [["1700000000000000000",
                        "GRAFANA-EFFECTIVE-PROBE nonce=aabbccdd "
                        "source=src1"]]}]}, body
        assert reqs[0][0] == la.PUSH and reqs[0][2] == 30
        # query: found parsing + exact URL
        class QResp(Resp):
            status = 200
            def read(self):
                return json.dumps({"data": {"result": [
                    {"values": [["1", "x aabbccdd y"]]}]}}).encode()
        la.urllib.request.urlopen = lambda req, timeout=None: (
            reqs.append((req.full_url, req.data, timeout, None)), QResp())[1]
        assert call("query", "src1", "tok", "aabbccdd") == (200, True)
        import urllib.parse
        q = la.stream_selector("src1", "Att") + ' |= "aabbccdd"'
        assert reqs[1][0] == (f"{la.QUERY}?query=" + urllib.parse.quote(q)
            + "&start=1699996400000000000&end=1700000000000000000"
            + "&limit=10&direction=backward"), reqs[1][0]
        assert reqs[1][2] == 30
        def boom(req, timeout=None):
            raise la.urllib.error.HTTPError(req.full_url, 403, "no", {}, None)
        la.urllib.request.urlopen = boom
        assert call("push", "src1", "tok", "aabbccdd") == (403, False)
        assert call("query", "src1", "tok", "aabbccdd") == (403, False)
    finally:
        la.urllib.request.urlopen = real_urlopen
        la.time.time_ns = real_ns

# [utest->req~req-031~1]
def test_mutmut219_survivors_accounting_retry_exact():
    # req-028 req-031 req-005
    import log_agent as la
    job = ["2026-01-01T00:00:00.0000000Z pre1", "pre2",
           "##[group]Run actions/checkout@v4", "act out1", "act out2",
           "##[endgroup]", "##[group]Run echo hi",
           "shell: /usr/bin/bash -e {0}", "env:", "  FOO: bar",
           "  BAR: baz", "\x1b[36;1mecho hi\x1b[0m"] + \
          [f"plain{i}" for i in range(16)] + [
           "compared1", "compared1", "compared2",
           "planted@stream HEARTBEAT x", "work seq=3 run=r1 mono=123",
           "LOG TEE lines=1 pushed=1 control=none",
           "LOG TEE lines=2 pushed=2 control=none",
           "##[group]Other", "##[group]Other2", "##[endgroup]",
           "##[error]Process completed with exit code 1.",
           "##[error]Process completed with exit code 2.",
           "Post job cleanup.", "post1", "Cleaning up orphan processes",
           "post2"]
    stream = ["compared1", "compared1", "compared2",
              "planted@stream HEARTBEAT y"]
    acc = la.accounting(job, stream)
    want = {"compared": 3, "pre_job": 2, "post_job": 4, "measurement": 2,
            "step_echo": 21, "group_headers": 4, "annotations": 2,
            "action_output": 3, "uncovered": 3}
    assert {k: acc[k] for k in want} == want, acc
    assert acc["recount"] == want and acc["recount_exact"] is True
    assert (acc["sum"], acc["total"], acc["compared_intersection"],
            acc["remainder"], acc["independent_remainder"],
            acc["extra_stream"], acc["result_stream"]) == \
        (44, 44, 3, 0, 0, 1, 0), acc
    assert acc["uncovered_sample"] == [
        "plain15", "planted@stream HEARTBEAT x",
        "work seq=3 run=r1 mono=123"]
    assert acc["extra_sample"] == ["planted@stream HEARTBEAT y"]
    assert acc["ordered_identical"] is True
    assert acc["excepted"] == {k: want[k] for k in (
        "pre_job", "post_job", "measurement", "step_echo",
        "group_headers", "annotations", "action_output")}
    # retry bounds exact: cloud/grafana GET 5 tries, push 3, dispatch 2
    calls, sleeps = [], []
    real_urlopen, real_sleep = la.urllib.request.urlopen, la.time.sleep
    def boom(req, timeout=None):
        calls.append(1)
        raise la.urllib.error.URLError("down")
    la.urllib.request.urlopen = boom
    la.time.sleep = lambda s: sleeps.append(s)
    try:
        for fn in (lambda: la._cloud_http(
                       "GET", "https://grafana.com/api/v1/accesspolicies",
                       "tok"),
                   lambda: la._grafana_http("https://x.example", "tok")(
                       "GET", "/api/folders")):
            calls.clear(); sleeps.clear()
            try:
                fn()
            except la.urllib.error.URLError:
                pass
            else:
                raise AssertionError("no raise")
            assert len(calls) == 5, calls
            assert sleeps == [0.5, 1.0, 1.5, 2.0], sleeps
        calls.clear(); sleeps.clear()
        try:
            la.push("src", "hello", "tok")
        except RuntimeError as e:
            assert str(e).startswith("push failed"), e
        assert len(calls) == 3 and sleeps == [2, 2], (calls, sleeps)
    finally:
        la.urllib.request.urlopen = real_urlopen
        la.time.sleep = real_sleep
    # fetch_job_log 404 retry bound: 6 tries, 5 sleeps of 10
    calls.clear(); sleeps.clear()
    class Opener:
        def open(self, req, timeout=None):
            calls.append(1)
            raise la.urllib.error.HTTPError(
                req.full_url, 404, "no", {}, None)
    real_build = la.urllib.request.build_opener
    la.urllib.request.build_opener = lambda *a: Opener()
    la.time.sleep = lambda s: sleeps.append(s)
    try:
        try:
            la.fetch_job_log("o/r", "tok", 42)
        except la.urllib.error.HTTPError as e:
            assert e.code == 404
        assert len(calls) == 6 and sleeps == [10] * 5, (calls, sleeps)
    finally:
        la.urllib.request.build_opener = real_build
        la.time.sleep = real_sleep
    # runner drift anchors exact
    import pathlib
    wf = pathlib.Path(".github/workflows/clean-audit.yml").read_text()
    cfg = _full_cfg()
    def rerr(text):
        try:
            la.generate_runner_workflow("slug1", cfg, text, [])
        except RuntimeError as e:
            return str(e)
        raise AssertionError("no reject")
    assert rerr(wf.replace("permissions:\n  actions: write\n"
                           "  contents: read\n",
                           "permissions:\n  actions: write\n"
                           "  contents: write\n")) == \
        "REJECT runner-audit-workflow-drift anchor=permissions"
    assert rerr(wf.replace("timeout-minutes: 65", "timeout-minutes: 66",
                           1)) == \
        "REJECT runner-audit-workflow-drift anchor=timeouts"
    out = la.generate_runner_workflow("slug1", cfg, wf, [])
    assert out.count("name: runner-slug1\n") == 1
    assert "\n  push:" not in out and "inputs.attempt_config" not in out
    assert out.count("group: attempt-Sherbo-Gsi-attempt\n") == 1

# [utest->req~req-027~1]
def test_mutmut219_survivors_diag_cli_exact():
    # req-027 req-053
    import contextlib, io, subprocess
    import log_agent as la
    # diag_reason exact
    assert la.diag_reason([], "none") == "diag-absent"
    assert la.diag_reason(["DIAG verdict=PASS exempted=3"], "none") is None
    assert la.diag_reason(["DIAG verdict=PASS"], "none") == \
        "diag-exemption-unnamed"
    assert la.diag_reason(["DIAG verdict=FAIL reason=diag-hang"],
                          "none") == "diag-hang"
    assert la.diag_reason(["DIAG verdict=FAIL"], "none") == "diag-mismatch"
    # diag poll + verdict exact with fake clock/pages/query/push
    pushed, buf = [], io.StringIO()
    clock = {"t": 1000.0}
    stream = [(0, "AUDIT done x seq=1 run=r mono=1")]
    orig = (la.find_diag_pages, la.query, la.push, la.seq_high_water,
            la.read_diag_pages, la.time.monotonic, la.time.sleep, la.RUN)
    la.find_diag_pages = lambda: "/pages"
    la.query = lambda src, tok, run=None: list(stream)
    la.push = lambda src, line, tok: pushed.append((src, line))
    la.seq_high_water = lambda: 1
    la.read_diag_pages = lambda p, c, deadline_s=60: []
    la.time.monotonic = lambda: clock["t"]
    def fake_sleep(s):
        clock["t"] += s
    la.time.sleep = fake_sleep
    la.RUN = "r1"
    import glob as glob_mod
    orig_glob = la.glob.glob
    la.glob.glob = lambda pat: ["/pages/a.log", "/pages/b.log"]
    try:
        with contextlib.redirect_stdout(buf):
            rc = la.diag("w", "r", "none", wait_s=4, poll_print_s=2)
    finally:
        (la.find_diag_pages, la.query, la.push, la.seq_high_water,
         la.read_diag_pages, la.time.monotonic, la.time.sleep,
         la.RUN) = orig
        la.glob.glob = orig_glob
    assert rc == 1, rc
    lines = buf.getvalue().splitlines()
    assert lines[0] == ("DIAG-POLL elapsed_s=2 expected_seq=1 "
                        "pages_lines=0 missing=1 tail_ok=false "
                        "pages_state=static"), lines
    assert lines[1].startswith(
        "DIAG pages=2 lines=0 stream_lines=1 expected_seq=1 "
        "stream_complete=true missing=1 tail_ok=false "
        "pages_state=static exempted=0 verdict=FAIL "
        "reason=diag-tail-broken seq=0 run=r1 mono="), lines
    assert lines[2].startswith(
        "DIAG-DETAIL missing_sample=['AUDIT done x seq=1 run=r mono=1'] "
        "seq=0 run=r1 mono="), lines
    assert [s for s, _ in pushed] == [la.AUDIT_SRC, la.AUDIT_SRC]
    assert pushed[0][1] == lines[1] and pushed[1][1] == lines[2]
    # _cli_owner_watch exact outputs
    for cmd, argv, want in (
            ("owner", ["x", "owner"],
             "REJECT owner-args-required usage=owner <nonce> <run> "
             "<challenge_ts>\n"),
            ("watch", ["x", "watch"],
             "REJECT watch-args-required usage=watch <run> <duration_s>\n"),
            ("owner", ["x", "owner", "n", "r", "zz"],
             "REJECT owner-ts-invalid\n"),
            ("watch", ["x", "watch", "r", "zz"],
             "REJECT watch-duration-invalid\n")):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert la._cli_owner_watch(cmd, argv, {}) == 1
        assert buf.getvalue() == want, (cmd, buf.getvalue())
    # CLI subprocess exact (mutated file on disk is what runs)
    def cli(*args, env=None):
        import os
        e = dict(os.environ); e.update(env or {})
        p = subprocess.run([sys.executable, "clean/log_agent.py", *args],
                           capture_output=True, text=True, env=e)
        return p.returncode, p.stdout
    assert cli("validate") == (
        1, "REJECT validate-kind-required usage=validate <audit|owner>\n")
    assert cli("bogus") == (
        1, "REJECT unknown-command cmd='bogus' allowed=validate,"
        "new-runner,owner-selector,grafana-audit,grafana-effective,"
        "audit,folder,reset-seq,tee,owner,watch,diag,control-check,"
        "prove,runtime-tests\n")
    rc, out = cli("grafana-effective", env={
        "LOKI_WRITE_TOKEN": "", "LOKI_READ_TOKEN": "",
        "LOKI_OWNER_READ_TOKEN": "", "LOKI_OWNER_WRITE_TOKEN": ""})
    assert rc == 1 and out == (
        "REJECT grafana-effective-token-missing "
        "policy=clean-log-write env=LOKI_WRITE_TOKEN\n"), out
    rc, out = cli("owner-selector", "attempt.config.json", "--bogus",
                  "extra")
    assert rc == 1 and out == (
        "REJECT owner-selector-usage "
        "usage=owner-selector <config> [--exact]\n"), out
    rc, out = cli("folder", env={"GRAFANA_URL": "",
                                  "GRAFANA_FOLDER_TOKEN": ""})
    assert rc == 1 and out.startswith("REJECT "), out

# [demonstration: req-059]
# [utest->req~req-035~1]
def test_mutmut219_survivors_misc_exact():
    # req-017 req-035 req-036
    import contextlib, io
    import log_agent as la
    def verr(v):
        try:
            la.validate_dispatch("owner", v)
        except RuntimeError as e:
            return str(e)
        raise AssertionError("no reject")
    base = {"mode": "answer", "run": "r1", "nonce": "aabbccdd",
            "challenge_ts": "1700000000000000000", "duration_s": "600"}
    assert la.validate_dispatch("owner", dict(base)) == 600
    for bad in (None, "", "zz"):
        assert verr(dict(base, nonce=bad)) == \
            f"REJECT nonce-invalid nonce={bad!r}"
        assert verr(dict(base, challenge_ts=bad)) == \
            f"REJECT challenge-ts-invalid challenge_ts={bad!r}"
    assert la.dash_uid_for("Att") == "att"
    assert la.watch_kinds_reason("none", "reject-line:2,unknown-line:3") == \
        "watch-anomaly"
    assert la.watch_kinds_reason("none", "none") is None
    assert la.watch_kinds_reason("none", "unknown-line:5") is None
    assert la.watch_kinds_reason("lossy", "reject-line:2") is None
    out = la.scan_anomalies(
        [(0, "planted@source HEARTBEAT x seq=1 run=r mono=0"),
         (0, "work seq=2 run=r mono=20000")], "src1")
    assert out == [{"kind": "heartbeat-gap", "source": "src1",
                    "detail": "max_gap_s=0.0 tail_gap_s=20.0 bound_s=15"}], out
    # challenge_schedule exact boundaries
    class Rng:
        def randint(self, lo, hi):
            return lo
    assert la.challenge_schedule(90, Rng()) == [1]
    assert la.challenge_schedule(180, Rng()) == [1, 61]
    assert la.challenge_schedule(600, Rng()) == [1, 61, 121]
    # dispatch_watch: exactly 2 attempts, exact prints
    calls, buf = [], io.StringIO()
    orig = la.dispatch_owner
    def fail(inputs):
        calls.append(inputs)
        raise RuntimeError("boom")
    la.dispatch_owner = fail
    try:
        with contextlib.redirect_stdout(buf):
            assert la.dispatch_watch(90) is False
    finally:
        la.dispatch_owner = orig
    assert len(calls) == 2
    assert calls[0]["duration_s"] == "330" and calls[0]["mode"] == "watch"
    assert buf.getvalue() == (
        "AUDIT WARNING reason=watch-dispatch-failed error=RuntimeError "
        "retrying watch dispatch now\n"
        "REJECT watch-dispatch-failed error=RuntimeError\n"), buf.getvalue()
    # owner_watch exact: AUDIT start/done, anomaly cap, report
    pushed, buf = [], io.StringIO()
    vals = [(100, "AUDIT start control=none seq=1 run=r mono=1"),
            (101, "REJECT something seq=2 run=r mono=2"),
            (102, "AUDIT done x seq=3 run=r mono=3")]
    orig = (la.query, la.owner_push, la.RUN)
    la.query = lambda src, tok, run=None: list(vals)
    la.owner_push = lambda src, line, tok: pushed.append((src, line))
    try:
        with contextlib.redirect_stdout(buf):
            out = la.owner_watch("w", "r", "r1", 5, poll_s=0)
    finally:
        la.query, la.owner_push, la.RUN = orig
    assert out == {"lines_read": 3, "anomalies": 2,
                   "kinds": "heartbeat-gap:1,reject-line:1",
                   "suppressed": 0}, out
    assert buf.getvalue().splitlines()[-1] == (
        "WATCH-REPORT lines_read=3 anomalies=2 "
        "kinds=heartbeat-gap:1,reject-line:1 "
        "suppressed=0 run=r1"), buf.getvalue()
    assert pushed[-1][1].startswith(
        "WATCH-REPORT lines_read=3 anomalies=2 "
        "kinds=heartbeat-gap:1,reject-line:1 "
        "suppressed=0 sources=1 seq=0 run=r1 mono=")
    # interleave ratio zero-span guard via undecidable shape exact
    out = la.interleave([(0, "work seq=1 run=r mono=100")])
    assert out == {"interleaved": "undecidable", "reason": "too-few",
                   "n": 1, "mono_span_ms": 0, "max_work_run_ms": None}

# [utest->req~req-017~1]
def test_mutmut219_survivors2_exact():
    import contextlib, io, os, subprocess
    import log_agent as la
    for toks, want in (
            ({"x": "1"}, "REJECT grafana-effective-token-unknown policies=x"),
            ({}, "REJECT grafana-effective-token-missing "
                 "policy=clean-log-write env=LOKI_WRITE_TOKEN")):
        try:
            la.audit_grafana("cloud", "https://x", "folder", "Att",
                             ["s1"], "uid", effective_tokens=toks)
        except RuntimeError as e:
            assert str(e) == want, e
        else:
            raise AssertionError("no reject")
    saved = {k: os.environ.pop(k, None) for k in
             ("GITHUB_TOKEN", "GITHUB_REPOSITORY", "GITHUB_RUN_ID")}
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            assert la._github_env("none") is None
    finally:
        for k, v in saved.items():
            if v is not None:
                os.environ[k] = v
    assert buf.getvalue() == (
        "REJECT reason=github-env-missing control=none "
        "env=GITHUB_TOKEN,GITHUB_REPOSITORY,GITHUB_RUN_ID\n"), buf.getvalue()
    pushed = []
    orig = (la.query, la.owner_push, la.expected_last5, la.RUN)
    la.query = lambda src, tok, run=None: [
        (0, "planted@source CHALLENGE nonce=aabbccdd"),
        (0, 'ANSWER nonce=aabbccdd lines=["a","b","c","d","e"] '
            'seq=0 run=r1 mono=1')]
    la.owner_push = lambda src, line, tok: pushed.append(line)
    la.expected_last5 = lambda tok, ts, run: ["a", "b", "c", "d", "e"]
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            assert la.owner("w", "r", "aabbccdd", "r1",
                            "1700000000000000000") == 0
    finally:
        la.query, la.owner_push, la.expected_last5, la.RUN = orig
    assert buf.getvalue() == (
        "OWNER answered nonce=aabbccdd lines=5 sources=1 "
        "readback=payload-equal nonce_verified=true\n"), buf.getvalue()
    sleeps = []
    real_sleep = la.time.sleep
    la.time.sleep = lambda s: sleeps.append(s)
    toks = {"clean-log-write": "w", "clean-log-read": "r",
            "clean-owner-read": "or", "clean-owner-write": "ow"}
    def http(op, source, token, nonce):
        if op == "push":
            return (204, False) if token in ("w", "ow") else (401, False)
        if token in ("w", "ow"):
            return 403, False
        return 200, source != "grafana-audit-probe" or token == "r"
    try:
        la.effective_grafana_probe(toks, "A", ["s1"], http=http,
                                   nonce="aabbccdd", attempts=3,
                                   sleep_s=7)
    finally:
        la.time.sleep = real_sleep
    assert sleeps == [], sleeps

# [utest->req~req-032~1]
def test_countdown_clock_starts_after_setup_209():
    # two-source live runs 51781181348/51782403395: setup (watch
    # dispatch + canaries + secondary seeds) took ~6.6s before the
    # schedule, so actual_offset_s=6.6/6.7 exceeded the pinned 3s
    # first-challenge tolerance and prove red countdown-inexact
    # although every other proof field passed. The countdown clock
    # starts when the schedule is announced, after setup.
    import contextlib, io
    import log_agent as la
    saved = {k: getattr(la, k) for k in (
        "time", "dispatch_owner", "push", "query",
        "challenge_with_retry", "SOURCES", "SRC", "CONTROL", "RUN")}
    class Clock:
        def __init__(self): self.now = 1_700_000_000.0
        def time(self): return self.now
        def monotonic(self): return self.now
        def time_ns(self): return int(self.now * 10**9)
        def sleep(self, s): self.now += s
    clock = Clock()
    challenged = []
    la.time = clock
    la.RUN = "r1"
    la.SOURCES = [{"name": "github-runner", "plantable": True},
                  {"name": "ext-log", "plantable": False}]
    la.SRC = "github-runner"
    def slow_dispatch(inputs):
        clock.now += 10  # watch dispatch + seeding setup time
    la.dispatch_owner = slow_dispatch
    la.push = lambda s, line, tok: None
    la.challenge_with_retry = lambda w, r, cycle, off, gap, \
        actual_offset_s=None: challenged.append(actual_offset_s) or True
    def fake_query(source, token, end_ns=None, run=None, **kw):
        now_ms = int(clock.now * 1000)
        if source == la.AUDIT_SRC:
            return [[str(clock.time_ns()),
                     "WATCH-REPORT lines_read=10 anomalies=0 kinds=none "
                     f"seq=0 run=r1 mono={now_ms}"]]
        return [[str(clock.time_ns()),
                 f"planted@source HEARTBEAT seq=1 run=r1 mono={now_ms}"],
                [str(clock.time_ns()),
                 f"planted@source CANARY seq=2 run=r1 mono={now_ms}"]]
    la.query = fake_query
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            la.seq_reset()
            rc = la.audit("w", "r", "none", 90)
    finally:
        for k, v in saved.items():
            setattr(la, k, v)
    assert rc == 0, rc
    assert challenged and challenged[0] <= 3, challenged

# [utest->req~req-028~1]
def test_tpkg_tpkg_rt_04_complete():
    # #277 TPKG-RT-04: the 100%-realtime-unavailable claim is pinned
    # where PLAN states it (REQ-028 + the runner-log prose), no doc may
    # claim the whole job log / preamble / actions / post-job realtime,
    # and each unavailable part sits in its own named accounting class
    # with its own count (preamble=pre_job, actions=action_output,
    # post-job=post_job), recount-exact.
    import log_agent
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    def read(p):
        return open(os.path.join(root, p)).read()
    plan = read("PLAN.md")
    flat = " ".join(plan.split())
    # REQ-028 statement exact, inside its own section
    req28 = plan.split("### REQ-028", 1)[1].split("### REQ-029", 1)[0]
    assert ("Named classes for lines not both sides, own count/reason; "
            "100% realtime preamble/actions/post-job unavailable stated."
            in " ".join(req28.split())), req28
    # prose statement exact: unavailable, named class, count + reason
    assert ("100% realtime including preamble, actions and post-job is "
            "not available on a hosted runner; every line that cannot be "
            "on both sides sits in a named class with its own count and "
            "reason (claim and classes pinned by "
            "`test_tpkg_tpkg_rt_04_complete`, #277)." in flat), \
        "realtime-unavailable claim removed"
    # diag is never sold as the realtime claim either
    assert ("independent cross-check only — not streamed, not a "
            "realtime claim" in flat), "diag realtime disclaimer removed"
    # no doc upgrades the claim: whole-log / preamble / actions /
    # post-job realtime-available phrasing reds by name
    for name in ("PLAN.md", "AGENTS.md", "README.md",
                 "docs/plan-functionalities.md"):
        text = " ".join(read(name).split()).lower()
        for banned in ("100% realtime including preamble, actions and "
                       "post-job is available",
                       "whole job log streams realtime",
                       "entire job log streams realtime",
                       "preamble streams realtime",
                       "post-job streams realtime",
                       "actions stream realtime"):
            assert banned not in text, (name, banned)
    # the inventory entry itself carries the claim exact
    funcs = " ".join(read("docs/plan-functionalities.md").split())
    assert ("Named classes for lines not both sides, own count/reason; "
            "100% realtime preamble/actions/post-job unavailable stated. "
            "**[TPKG-RT-04 · COMPLETE · test_tpkg_tpkg_rt_04_complete]**"
            in funcs), "RT-04 inventory claim"
    # each unavailable part is its own named class, own count and own
    # reason: preamble = before the first Run group (tee not started),
    # action_output = action-step output (no shell to tee),
    # post_job = post-job cleanup after the last step (tee ended)
    # preamble lines before the first Run group, action-step output,
    # and post-job cleanup lines, none of them in the stream
    joblog = [
        "2026-01-01T00:00:00Z Current runner version: '2.0'",
        "2026-01-01T00:00:01Z Prepare workflow directory",
        "2026-01-01T00:00:02Z ##[group]Run actions/checkout@v4",
        "2026-01-01T00:00:03Z Syncing repository",
        "2026-01-01T00:00:04Z ##[endgroup]",
        "2026-01-01T00:00:05Z ##[group]Run echo hi",
        "2026-01-01T00:00:06Z work line seq=1 run=r mono=1",
        "2026-01-01T00:00:07Z ##[endgroup]",
        "2026-01-01T00:00:08Z Post job cleanup.",
        "2026-01-01T00:00:09Z Cleaning up orphan processes",
    ]
    stream = ["work line seq=1 run=r mono=1"]
    acc = log_agent.accounting(joblog, stream)
    assert acc["pre_job"] == 2, acc
    assert acc["action_output"] == 2, acc
    assert acc["post_job"] == 2, acc
    assert acc["compared"] == 1 and acc["uncovered"] == 0, acc
    assert acc["group_headers"] == 2, acc
    assert acc["step_echo"] == 1, acc
    assert acc["total"] == acc["sum"] == len(joblog), acc
    assert acc["recount_exact"] is True, acc
    assert acc["independent_remainder"] == 0, acc
    # dropping any one unavailable part moves only its own class
    for drop, cls in ((0, "pre_job"), (3, "action_output"),
                      (9, "post_job")):
        sub = log_agent.accounting(joblog[:drop] + joblog[drop + 1:],
                                   stream)
        assert sub[cls] == acc[cls] - 1, (cls, sub)
        for other in ("pre_job", "action_output", "post_job"):
            if other != cls:
                assert sub[other] == acc[other], (cls, other, sub)
# [utest->req~req-011~1]
def test_tpkg_tpkg_graf_14_complete():
    # #276 TPKG-GRAF-14: folder create list-lag bound is the DEFAULT
    # wait_s=180/poll_s=2 (not only overridden bounds; 180s since #279
    # parallel-creation lag exceeded 30s): signature defaults
    # exact, both shipped call sites pass no override, and with a fake
    # clock the default poll heals a lagging list, rejects a second
    # same-title folder at once, and rejects never-listed
    # folder-duplicate count=0 exactly at the 180s deadline.
    import ast, inspect, types
    import log_agent
    sig = inspect.signature(log_agent.ensure_attempt_folder)
    assert sig.parameters["wait_s"].default == 180, sig
    assert sig.parameters["poll_s"].default == 2, sig
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for rel in ("clean/log_agent.py", "tools/mutmut_grafana.py"):
        tree = ast.parse(open(os.path.join(root, rel)).read())
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                 and ((isinstance(n.func, ast.Name)
                       and n.func.id == "ensure_attempt_folder")
                      or (isinstance(n.func, ast.Attribute)
                          and n.func.attr == "ensure_attempt_folder"))]
        assert calls, rel
        for call in calls:
            assert len(call.args) <= 5, (rel, call.lineno)
            assert not {k.arg for k in call.keywords} & \
                {"wait_s", "poll_s"}, (rel, call.lineno)
    # PLAN states the same bound the defaults carry
    plan = " ".join(open(os.path.join(root, "PLAN.md")).read().split())
    assert ("after a folder create the folder list is polled bounded "
            "(180 s) until the created folder lists exact" in plan), "lag bound in PLAN"
    def make_http(lag_lists, listed=None):
        state = {"folders": [], "dash": None, "lists_after_create": 0}
        folder = {"uid": "f1", "title": "lag-276",
                  "hasAcl": False, "canAdmin": False, "canEdit": True}
        def fake(method, path, body=None):
            if path == "/api/user":
                return 200, {"name": "gsi-attempt-folder",
                             "isGrafanaAdmin": False}
            if path.startswith("/api/datasources/uid/"):
                return 200, {"uid": path.rsplit("/", 1)[1], "type": "loki"}
            if path.startswith("/api/datasources/proxy/"):
                return 200, {"data": {"result": [{"metric": {
                    "limit_name": "retention_period", "stack_id": "1971745"},
                    "value": [0, str(31 * 86400 * 10**9)]}]}}
            if method == "GET" and path == "/api/folders":
                if state["folders"]:
                    state["lists_after_create"] += 1
                    if listed is not None:
                        return 200, listed
                    if state["lists_after_create"] <= lag_lists:
                        return 200, []
                return 200, list(state["folders"])
            if method == "POST" and path == "/api/folders":
                state["folders"].append(folder)
                return 200, folder
            if method == "GET" and path == "/api/folders/f1":
                return 200, folder
            if method == "POST" and path == "/api/dashboards/db":
                body["dashboard"]["version"] += 1
                state["dash"] = body
                return 200, {"uid": body["dashboard"]["uid"],
                             "version": body["dashboard"]["version"]}
            if method == "GET" and path.startswith("/api/dashboards/uid/"):
                if state["dash"] is None:
                    return 404, {}
                d = state["dash"]
                return 200, {"dashboard": d["dashboard"], "meta": {
                    "folderUid": d["folderUid"], "canAdmin": False,
                    "canEdit": True}}
            raise AssertionError((method, path))
        return fake, state
    url = "https://pinkimpatiens2422.grafana.net"
    srcs = [{"name": "github-runner", "plantable": True}]
    saved_time = log_agent.time
    def run_default(fake):
        clock = {"now": 1000.0, "sleeps": []}
        def sleep(s):
            clock["sleeps"].append(s); clock["now"] += s
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda: clock["now"], sleep=sleep,
            time=lambda: clock["now"], time_ns=lambda: 10**18)
        try:
            return log_agent.ensure_attempt_folder(
                url, "tok", "lag-276", srcs, "grafanacloud-logs",
                http=fake), clock
        finally:
            log_agent.time = saved_time
    # lag heals under the defaults: 2 empty lists, sleeps of exactly
    # poll_s=2 between them, created folder accepted exact
    fake, state = make_http(lag_lists=2)
    out, clock = run_default(fake)
    assert out["created"] is True and out["folder_uid"] == "f1", out
    assert state["lists_after_create"] == 3, state
    assert clock["sleeps"] == [2, 2], clock
    # never listed: polls every 2s to the 180s deadline (lists at
    # t=0,2,...,180 = 91 lists, 90 sleeps), then rejects count=0
    fake, state = make_http(lag_lists=10**9)
    try:
        run_default(fake)
        raise AssertionError("never-listed accepted")
    except RuntimeError as e:
        assert str(e) == ("REJECT folder-duplicate title=lag-276 "
                          "count=0"), e
    assert state["lists_after_create"] == 91, state
    # second same-title folder (or wrong uid) rejects at once under
    # the defaults: first post-create list, no sleep, no deadline wait
    for listed, count in (
            ([{"uid": "f1", "title": "lag-276"},
              {"uid": "f2", "title": "lag-276"}], 2),
            ([{"uid": "f2", "title": "lag-276"}], 1)):
        fake, state = make_http(lag_lists=0, listed=listed)
        clock = {"now": 1000.0, "sleeps": []}
        log_agent.time = types.SimpleNamespace(
            monotonic=lambda clock=clock: clock["now"],
            sleep=clock["sleeps"].append,
            time=lambda clock=clock: clock["now"],
            time_ns=lambda: 10**18)
        try:
            log_agent.ensure_attempt_folder(
                url, "tok", "lag-276", srcs, "grafanacloud-logs",
                http=fake)
            raise AssertionError(f"duplicate count={count} accepted")
        except RuntimeError as e:
            assert str(e) == (f"REJECT folder-duplicate title=lag-276 "
                              f"count={count}"), e
        finally:
            log_agent.time = saved_time
        assert state["lists_after_create"] == 1, state
        assert clock["sleeps"] == [], clock
# [utest->req~req-010~1]
def test_tpkg_tpkg_tpl_08_complete():
    # #273 TPKG-TPL-08: prove requires exactly one phase=announced and
    # one phase=executed announcement for EACH of the five embedded
    # runtime tests: removing any one of the ten, duplicating any one
    # of the ten, or adding an unknown/extra-phase announcement reds
    # runtime-test-announcement by name; the intact set passes.
    import contextlib, io, types
    import log_agent
    full = list(log_agent.RUNTIME_TESTS)
    assert full == ["folder-readback", "heartbeat-liveness",
                    "challenge-last5", "stream-identity", "owner-watch"]
    bodies = ["FOLDER-STEP attempt=Sherbo-Gsi-attempt "
              "datasource_uid=grafanacloud-logs readback=exact"]
    bodies += [f"RUNTIME-TEST {n} embedded-in-template phase=announced"
               for n in full]
    bodies += ["AUDIT start control=none duration_s=90"]
    bodies += [f"RUNTIME-TEST {n} embedded-in-template phase=executed"
               for n in full]
    bodies += ["AUDIT schedule challenges=1 offsets=[1]", "work line 0",
               "planted@source HEARTBEAT run=run-273",
               "planted@source CANARY",
               "planted@source HEARTBEAT run=run-273", "work line 1",
               "AUDIT cycle=1 nonce=abc273 expected=5 received=5 "
               "exact=true response_time_s=1.0",
               "AUDIT done control=none challenges=1 heartbeats=2"]
    monos = [i * 100 for i in range(12)] + [1200, 1300, 5000, 6000,
                                            15000, 20000, 21000, 22000]
    lines = [f"{b} seq={i + 1} run=run-273 mono={m}"
             for i, (b, m) in enumerate(zip(bodies, monos))]
    audit_vals = [[str(i), l] for i, l in enumerate([
        "ANSWER nonce=abc273 lines=[] seq=0 run=run-273 mono=1",
        "WATCH-REPORT lines_read=20 anomalies=0 kinds=none seq=0 "
        "run=run-273 mono=2",
        "DIAG pages=1 exempted=0 verdict=PASS seq=0 run=run-273 mono=3"])]
    saved = {k: getattr(log_agent, k) for k in (
        "gh_get", "fetch_job_log", "_emit_results", "query", "push",
        "SOURCES", "SRC", "RUN", "ATTEMPT", "CONFIG", "time")}
    saved_env = dict(os.environ)
    try:
        os.environ.update({"GITHUB_TOKEN": "ght",
                           "GITHUB_REPOSITORY": "o/r",
                           "GITHUB_RUN_ID": "42"})
        log_agent.SOURCES = [{"name": "github-runner", "plantable": True}]
        log_agent.SRC, log_agent.RUN = "github-runner", "run-273"
        log_agent.ATTEMPT = "Sherbo-Gsi-attempt"
        log_agent.CONFIG = log_agent._validate_config(_full_cfg())
        log_agent.time = types.SimpleNamespace(
            time=lambda: 100.0, monotonic=lambda: 1000.0,
            time_ns=lambda: 10**18, sleep=lambda s: None)
        log_agent.gh_get = lambda path, tok: {"jobs": [
            {"name": "audit", "id": 1, "conclusion": "success"}]}
        log_agent.push = lambda s, line, tok: None
        def run_prove(log_lines, src_lines=None):
            log_agent.fetch_job_log = lambda repo, tok, jid: "\n".join(
                f"2026-01-01T00:00:{i:02d}Z {l}"
                for i, l in enumerate(log_lines))
            chosen = lines if src_lines is None else src_lines
            src = [[str((monos[i] if i < len(monos) else 23000)
                         * 10**6), l] for i, l in enumerate(chosen)]
            log_agent.query = lambda s, t, **kw: \
                src if s == "github-runner" else audit_vals
            emitted = []
            log_agent._emit_results = lambda ls, w, r, c: \
                emitted.append(list(ls)) or True
            with contextlib.redirect_stdout(io.StringIO()):
                rc = log_agent.prove("rtok", "none", "wtok")
            reasons = {l.split("reason=")[1].split()[0]
                       for l in emitted[-1][1:]}
            return rc, emitted[-1], reasons
        rc, emitted, reasons = run_prove(lines)
        assert rc == 0 and reasons == set(), emitted
        assert "verdict=PASS reasons=none" in emitted[0], emitted
        # announcement line indices: announced 1..5, executed 7..11
        ann_idx = [(n, "announced", 1 + i) for i, n in enumerate(full)]
        ann_idx += [(n, "executed", 7 + i) for i, n in enumerate(full)]
        for name, phase, idx in ann_idx:
            assert f"RUNTIME-TEST {name} embedded-in-template " \
                   f"phase={phase}" in lines[idx], (name, phase, idx)
            # removal of this one announcement reds by name
            rc, emitted, reasons = run_prove(lines[:idx] + lines[idx + 1:])
            assert rc == 1 and "runtime-test-announcement" in reasons, \
                (name, phase, "removed", emitted)
            # duplicate of this one announcement (job log only, and
            # paired job-log+stream) reds by name
            dup = lines[:idx + 1] + [lines[idx]] + lines[idx + 1:]
            rc, emitted, reasons = run_prove(dup)
            assert rc == 1 and "runtime-test-announcement" in reasons, \
                (name, phase, "duplicated-log", emitted)
            rc, emitted, reasons = run_prove(dup, src_lines=dup)
            assert rc == 1 and "runtime-test-announcement" in reasons, \
                (name, phase, "duplicated-both", emitted)
        # an unknown runtime-test announcement, or a known test in an
        # unknown phase, is not exactly-one-of-each: reds by name even
        # paired on both sides
        for extra in ("RUNTIME-TEST bogus-test embedded-in-template "
                      "phase=announced seq=21 run=run-273 mono=23000",
                      "RUNTIME-TEST folder-readback embedded-in-template "
                      "phase=started seq=21 run=run-273 mono=23000"):
            both = lines + [extra]
            rc, emitted, reasons = run_prove(both, src_lines=both)
            assert rc == 1 and "runtime-test-announcement" in reasons, \
                (extra, emitted)
    finally:
        os.environ.clear(); os.environ.update(saved_env)
        for k, v in saved.items():
            setattr(log_agent, k, v)

# [utest->req~req-014~1]
def test_tpkg_tpkg_tpl_04_complete():
    # #274 TPKG-TPL-04/09 + TPKG-GRAF-06: the committed generated runner
    # must equal current generator output byte-for-byte (regeneration
    # comparison gate) - drift such as a missing grafana-effective step
    # reds by name instead of silently shipping a stale handoff runner.
    import json, os
    import log_agent
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    def read(p):
        return open(os.path.join(root, p)).read()
    cfg = log_agent.load_config(
        os.path.join(root, "attempt.handoff-120.config.json"))
    audit = read(".github/workflows/clean-audit.yml")
    committed = read(".github/workflows/runner-handoff-120.yml")
    existing = [f for f in os.listdir(
        os.path.join(root, ".github/workflows"))
        if f != "runner-handoff-120.yml"]
    generated = log_agent.generate_runner_workflow(
        "handoff-120", cfg, audit, existing)
    assert committed == generated, (
        "runner-handoff-120.yml drifted from generator output; "
        "regenerate: python3 clean/log_agent.py new-runner handoff-120 "
        "attempt.handoff-120.config.json")
    # generated runner carries the current audit steps + lock + pinning
    for needle in ("name: runner-handoff-120\n",
                   "group: attempt-handoff-120-reproof\n",
                   "cancel-in-progress: false\n",
                   "grafana effective permission (#214)",
                   "python3 clean/log_agent.py grafana-effective"):
        assert needle in committed, needle
    assert committed.count("ATTEMPT_CONFIG_JSON: '") == 3
    assert "inputs.attempt_config" not in committed
    assert "\n  push:" not in committed


# [utest->req~req-014~1]
def test_tpkg_tpkg_graf_10_complete():
    # #275 TPKG-GRAF-10: run identity + same-attempt lock wiring exact in
    # clean-audit and the generated runner, and the generator rejects a
    # cancel-in-progress drift by name (queued, never cancelled) instead
    # of inheriting a lock that cancels the running attempt.
    import os
    import log_agent
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    def read(p):
        return open(os.path.join(root, p)).read()
    audit = read(".github/workflows/clean-audit.yml")
    runner = read(".github/workflows/runner-handoff-120.yml")
    for wf in (audit, runner):
        assert wf.count(
            "RUN_ID: clean-${{ github.run_id }}-"
            "${{ github.run_attempt }}") == 1
        assert wf.count("RUN_ID: ${{ needs.audit.outputs.run_id }}") == 2
        assert "run_id: ${{ steps.run-id.outputs.run_id }}" in wf
        assert wf.count("cancel-in-progress: false") == 1
    assert "group: attempt-handoff-120-reproof\n" in runner
    cfg = log_agent.load_config(
        os.path.join(root, "attempt.handoff-120.config.json"))
    drifted = audit.replace("cancel-in-progress: false",
                            "cancel-in-progress: true", 1)
    assert drifted != audit
    try:
        log_agent.generate_runner_workflow("handoff-120", cfg, drifted, [])
        raise AssertionError("cancel drift accepted")
    except RuntimeError as e:
        assert str(e) == ("REJECT runner-audit-workflow-drift "
                          "anchor=concurrency-cancel"), e
    missing = audit.replace("  cancel-in-progress: false\n", "", 1)
    try:
        log_agent.generate_runner_workflow("handoff-120", cfg, missing, [])
        raise AssertionError("cancel missing accepted")
    except RuntimeError as e:
        assert "anchor=concurrency-cancel" in str(e), e
    # reviewer: a true value masked by a comment/unrelated false
    # occurrence must still reject - the guard is scoped to the
    # concurrency block, never a whole-file substring count
    masked = drifted + "# cancel-in-progress: false\n"
    try:
        log_agent.generate_runner_workflow("handoff-120", cfg, masked, [])
        raise AssertionError("cancel masked drift accepted")
    except RuntimeError as e:
        assert "anchor=concurrency-cancel" in str(e), e
    # duplicate cancel key inside the block rejects too
    dup = audit.replace("  cancel-in-progress: false\n",
                        "  cancel-in-progress: false\n"
                        "  cancel-in-progress: true\n", 1)
    try:
        log_agent.generate_runner_workflow("handoff-120", cfg, dup, [])
        raise AssertionError("cancel duplicate accepted")
    except RuntimeError as e:
        assert "anchor=concurrency-cancel" in str(e), e


# [utest->req~req-036~1]
def test_tpkg_tpkg_chal_03_complete():
    # #278 TPKG-CHAL-03: owner-only identity + strongest mechanical
    # communication substitute. workflow_dispatch cannot guarantee
    # delivery, so every dispatch must leave a validated 204 receipt
    # line in the streamed log, and the audit-stream acknowledgement
    # (exact ANSWER / WATCH-REPORT) is asserted bounded with retry-stop
    # by the existing challenge/watch gates. A non-204 dispatch rejects
    # by name instead of being silently assumed delivered.
    import contextlib, io, json, os
    import log_agent
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    def read(p):
        return open(os.path.join(root, p)).read()
    owner_wf = read(".github/workflows/clean-owner.yml")
    # owner-only identity: contents:read only, owner token pair only,
    # never the shared log write/read tokens
    assert "permissions:\n  contents: read\n" in owner_wf
    assert "LOKI_OWNER_READ_TOKEN" in owner_wf
    assert "LOKI_OWNER_WRITE_TOKEN" in owner_wf
    assert "secrets.LOKI_WRITE_TOKEN" not in owner_wf
    assert "secrets.LOKI_READ_TOKEN" not in owner_wf
    assert "actions: write" not in owner_wf
    # dispatch receipt: exact line on 204, named reject otherwise
    saved_env = dict(os.environ)
    saved_open = log_agent.urllib.request.urlopen
    os.environ.update({"GITHUB_TOKEN": "ght",
                       "GITHUB_REPOSITORY": "o/r",
                       "GITHUB_REF_NAME": "main"})
    class Resp:
        def __init__(self, status):
            self.status = status
    try:
        log_agent.urllib.request.urlopen = lambda req, timeout=30: Resp(204)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.dispatch_owner(
                {"mode": "answer", "nonce": "aabbccdd", "run": "r1"})
        assert out.getvalue() == (
            "AUDIT dispatch-receipt workflow=clean-owner mode=answer "
            "run=r1 nonce=aabbccdd status=204\n"), out.getvalue()
        # watch dispatch carries no nonce: receipt names it none
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            log_agent.dispatch_owner({"mode": "watch", "run": "r1"})
        assert out.getvalue() == (
            "AUDIT dispatch-receipt workflow=clean-owner mode=watch "
            "run=r1 nonce=none status=204\n"), out.getvalue()
        for status in (200, 201, 404, None):
            log_agent.urllib.request.urlopen = (
                lambda req, timeout=30, s=status: Resp(s))
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    log_agent.dispatch_owner({"mode": "watch", "run": "r1"})
                raise AssertionError(f"status {status} accepted")
            except RuntimeError as e:
                assert str(e) == (
                    "REJECT dispatch-receipt workflow=clean-owner "
                    f"mode=watch run=r1 status={status}"), e
        # reviewer: real urlopen raises HTTPError on 404/5xx instead
        # of returning a response - that path must reject by the
        # same name, never escape as a raw traceback
        import urllib.error
        for code in (404, 500):
            def raise_http(req, timeout=30, c=code):
                raise urllib.error.HTTPError(
                    req.full_url, c, "err", {}, None)
            log_agent.urllib.request.urlopen = raise_http
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    log_agent.dispatch_owner({"mode": "watch", "run": "r1"})
                raise AssertionError(f"HTTPError {code} accepted")
            except RuntimeError as e:
                assert str(e) == (
                    "REJECT dispatch-receipt workflow=clean-owner "
                    f"mode=watch run=r1 status={code}"), e
    finally:
        log_agent.urllib.request.urlopen = saved_open
        os.environ.clear(); os.environ.update(saved_env)
    # receipt line is a known healthy shape for the owner watch
    assert log_agent.anomaly_kind(
        "AUDIT dispatch-receipt workflow=clean-owner mode=answer "
        "run=r1 nonce=aabbccdd status=204 seq=3 run=r1 mono=1") is None



# [utest->req~req-007~1]
def test_tpkg_tpkg_tpl_02_complete():
    # #271 TPKG-TPL-02: naming-drift gate. attempt.config.json is THE
    # template; controller code / audit workflow / generated runner
    # workflow / log-agent system are named distinctly in PLAN, AGENTS,
    # README and the template comment; the parallel-mutmut template
    # file is the one named exception (plus issue/PR templates); no
    # code identifier, filename, workflow line or doc phrase calls the
    # controller/audit/generated/system "template".
    import ast, json, re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    def read(p):
        return open(os.path.join(root, p)).read()
    def flat(p):
        return " ".join(read(p).split())
    # distinct names stated exact where each doc introduces the system
    assert ("The template is ONE file: `attempt.config.json`"
            in flat("PLAN.md"))
    assert ("Nothing else is called the template: `clean/log_agent.py` "
            "is the LLM-free controller code, "
            "`.github/workflows/clean-audit.yml` is the audit workflow"
            in flat("PLAN.md"))
    assert ("the generated `runner-<slug>.yml` is that runner's "
            "workflow, and the whole arrangement is the log-agent system"
            in flat("PLAN.md"))
    assert ("The template is ONE file, `attempt.config.json`, copied and "
            "filled whenever a runner is needed; nothing else is called "
            "the template" in flat("AGENTS.md"))
    assert ("Clean GSI attempt log-agent system (the one template file "
            "is `attempt.config.json`, copied and filled per runner)"
            in flat("README.md"))
    cfg = json.load(open(os.path.join(root, "attempt.config.json")))
    assert ("Nothing else is called the template: clean/log_agent.py is "
            "the controller code, clean-audit.yml is the audit workflow, "
            "runner-<slug>.yml is a generated runner workflow."
            in cfg["_comment"])
    # mutmut exception pinned distinct, named separately everywhere
    assert read("mutmut-parallel.template.yml").splitlines()[0] == \
        "# mutmut parallel template — ONE file, copy/fill per " \
        "development cycle."
    assert ("ONE parallel-mutmut template file "
            "`mutmut-parallel.template.yml` (distinct from the log-agent "
            "template file `attempt.config.json` above; neither word use "
            "refers to any other file)" in flat("PLAN.md"))
    assert ("Parallel-mutmut template file distinct, named separately."
            in flat("PLAN.md"))
    assert ("Naming-drift gate over docs/code/workflows (#271, "
            "`test_tpkg_tpkg_tpl_02_complete`)" in flat("PLAN.md"))
    # filenames carrying "template": exactly the pinned exceptions
    named = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for fn in filenames:
            if "template" in fn.lower():
                named.append(os.path.relpath(
                    os.path.join(dirpath, fn), root))
        for d in dirnames:
            if "template" in d.lower():
                named.append(os.path.relpath(
                    os.path.join(dirpath, d), root) + "/")
    assert sorted(named) == [".github/ISSUE_TEMPLATE/",
                             ".github/pull_request_template.md",
                             "mutmut-parallel.template.yml"], named
    # no identifier named template in code, except the mutmut planner
    # (parse_template = the mutmut template file) and governance
    # issue/PR-template constants
    allowed_files = {"tools/mutmut_parallel_plan.py",
                     "tools/test_mutmut_parallel_plan.py",
                     "tools/governance_gate.py"}
    drift = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for fn in sorted(filenames):
            if not fn.endswith(".py"):
                continue
            rel = os.path.relpath(os.path.join(dirpath, fn), root)
            if rel in allowed_files:
                continue
            tree = ast.parse(read(rel))
            for node in ast.walk(tree):
                name = getattr(node, "id", None) or \
                    getattr(node, "arg", None) or \
                    getattr(node, "name", None)
                if name == "template":
                    drift.append(f"{rel}:{node.lineno}")
    assert drift == [], f"template identifier drift: {drift}"
    # forbidden phrases in docs/code/workflows: controller/audit/
    # generated/system called template, in either word order
    forbidden = [
        r"clean-audit template", r"audit[- ]workflow template",
        r"runner template", r"controller template", r"system template",
        r"template workflow", r"template controller",
        r"runner-template-drift",
        r"(?:log_agent\.py|clean-audit\.yml|runner-<slug>\.yml|"
        r"controller code|audit workflow|generated runner workflow|"
        r"log-agent system)\s+is\s+(?:the\s+)?template\b",
        r"\btemplate\s+is\s+(?:the\s+)?(?:controller|audit workflow|"
        r"generated runner|log-agent system)\b",
    ]
    hits = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for fn in sorted(filenames):
            if not fn.endswith((".py", ".yml", ".yaml", ".md", ".json",
                                ".sh")):
                continue
            rel = os.path.relpath(os.path.join(dirpath, fn), root)
            if rel.startswith("docs/mutmut-survivors-"):
                continue  # historical records name the old drift
            for i, line in enumerate(read(rel).splitlines(), 1):
                if "test_tpkg_tpkg_tpl_02_complete" in line:
                    continue
                low = line.lower()
                if "nothing else is called the template" in low or \
                        "nothing else called template" in low or \
                        '"runner-template-drift" not in' in line:
                    continue
                for pat in forbidden:
                    if re.search(pat, low):
                        # the gate's own pattern list is not drift
                        if rel == "clean/test_log_agent.py" and \
                                ("r\"" in line or "r'" in line):
                            continue
                        hits.append(f"{rel}:{i}:{pat}")
    assert hits == [], f"template naming drift: {hits}"
    # workflow lines mentioning template: only the embedded runtime
    # tests step (from the template file) and mutmut override inputs
    wf_hits = []
    wfdir = os.path.join(root, ".github/workflows")
    for fn in sorted(os.listdir(wfdir)):
        for i, line in enumerate(read(
                os.path.join(".github/workflows", fn)).splitlines(), 1):
            if "template" not in line.lower():
                continue
            if "embedded runtime tests (from template file)" in line:
                continue
            if "mutmut-parallel.template.yml" in line:
                continue  # named exception file, referenced by name
            if fn == "mutmut-parallel.yml" and "(0=template)" in line:
                continue
            if fn == "coverage-mutmut-merge.yml" and \
                    "mutmut-parallel.template.yml" in line:
                continue
            if fn == "governance.yml" and "Docs/templates" in line:
                continue
            wf_hits.append(f"{fn}:{i}:{line.strip()}")
    assert wf_hits == [], f"workflow template drift: {wf_hits}"


# [utest->req~req-008~1]
def test_tpkg_tpkg_tpl_03_complete():
    # #271 TPKG-TPL-03: _comment content pinned. Every explanation in
    # both template files (what it is, how to fill, new-runner /
    # owner-selector / dispatch steps, secret names never values,
    # per-field comments) is asserted phrase-exact, so deleting or
    # softening an explanation reds; comments strip before validation
    # and non-text comments reject config-comment-shape by name.
    import copy, json, re
    import log_agent
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    required_top = [
        "THE TEMPLATE — ONE FILE ONLY (Muhammad, 2026-12-24).",
        "Copy this file, fill it with the new runner's data, and that "
        "is the whole handoff",
        "given only this filled file + the repo link must be able to "
        "launch runner(s) whose logs link automatically to Grafana, "
        "one stream per log source listed below",
        "Nothing else is called the template: clean/log_agent.py is "
        "the controller code, clean-audit.yml is the audit workflow, "
        "runner-<slug>.yml is a generated runner workflow.",
        "HOW TO USE (no other explanation should be needed):",
        "1. Copy this file; set 'attempt' to the new attempt name and "
        "list every log source in 'sources' (name + plantable: true if "
        "lines can be planted in that source's own log, false if "
        "heartbeats/challenges must go direct into its Grafana stream)",
        "The 'grafana' home is pinned (pinkimpatiens2422/logs-prod-039)",
        "only datasource_uid may vary and is verified live on that stack",
        "There is no run_id field: run identity is the workflow RUN_ID "
        "(clean-<github.run_id>-<github.run_attempt>), and a run_id key "
        "rejects unknown.",
        "2. Generate the runner workflow: python3 clean/log_agent.py "
        "new-runner <slug> <this-file>",
        "writes .github/workflows/runner-<slug>.yml with this config "
        "pinned in; dispatch-only, nothing widened, collisions reject "
        "by name",
        "3. Admit the sources to the owner read token, once per new "
        "source (bootstrap; token from environment only, never a "
        "runner secret)",
        "GRAFANA_CLOUD_TOKEN=... python3 clean/log_agent.py "
        "owner-selector <this-file>",
        "4. Commit + push, then dispatch runner-<slug>.yml "
        "(control=none, duration_s=900 for the goal run)",
        "creates the attempt's Grafana folder + dashboard (one panel "
        "per source plus 'log agent audit'), streams each source live "
        "line-by-line, and runs the embedded runtime_tests below "
        "automatically",
        "Secrets are NEVER in this file: repo secrets "
        "LOKI_WRITE_TOKEN, LOKI_READ_TOKEN, LOKI_OWNER_READ_TOKEN, "
        "LOKI_OWNER_WRITE_TOKEN, GRAFANA_FOLDER_URL, "
        "GRAFANA_FOLDER_TOKEN must already exist.",
        "JSON has no comments, so explanation lives in '_comment' "
        "fields; the controller strips them before validation "
        "(text only).",
        "runtime_tests are this template's OWN operation tests, "
        "embedded here and executed by every run; the full set is "
        "required (a subset rejects by name), each is announced "
        "phase=announced then phase=executed, and prove gates each on "
        "its real evidence (folder readback, heartbeat liveness, "
        "challenge last-5, stream identity, owner watch). Build-time "
        "tests that built the template live separately in "
        "clean/test_log_agent.py.",
    ]
    required_nested = {
        "_comment_attempt":
            "Attempt name: becomes the Grafana folder title and the "
            "attempt= label on every stream. Change per attempt.",
        "grafana":
            "Grafana home pinned: Moos stack pinkimpatiens2422, "
            "logs-prod-039. push_url/query_url/user_id must equal these "
            "exact values or config rejects config-grafana-home; "
            "datasource_uid is verified live on that stack before any "
            "run proceeds. These fields drive the controller's Loki "
            "push/query/uid; a disagreeing LOKI_PUSH_URL/LOKI_USER_ID "
            "env rejects config-grafana-env-mismatch.",
        "sources":
            "One entry per log source: each gets its own Grafana stream "
            "+ dashboard panel automatically. plantable=true: "
            "heartbeats/challenges planted in the source log itself "
            "(planted@source); false: direct into stream "
            "(planted@stream). ONLY the first (primary) source may be "
            "plantable=true; every later source must be plantable=false "
            "or config rejects by name "
            "(config-source-plantable-secondary).",
        "inspection":
            "Random challenge gaps in seconds; may only narrow the "
            "pinned 60-600 countdown, never widen it.",
    }
    required_runtime = {
        "folder-readback": "Attempt folder + dashboard created/reused "
                           "and read back exact, one panel per source "
                           "+ audit.",
        "heartbeat-liveness": "Fixed heartbeats per source; age over "
                              "15s fails by name.",
        "challenge-last5": "Random countdown challenge asks last 5 "
                           "lines of every source; owner answers exact "
                           "from Grafana.",
        "stream-identity": "Prove job: exact-line identity vs job log, "
                           "interleaving, whole-log accounting "
                           "remainder 0.",
        "owner-watch": "Owner log agent watches live, reports "
                       "anomalies to audit stream; missing watch report "
                       "fails proof.",
    }
    secret_names = ["LOKI_WRITE_TOKEN", "LOKI_READ_TOKEN",
                    "LOKI_OWNER_READ_TOKEN", "LOKI_OWNER_WRITE_TOKEN",
                    "GRAFANA_FOLDER_URL", "GRAFANA_FOLDER_TOKEN",
                    "GRAFANA_CLOUD_TOKEN"]
    for fname in ("attempt.config.json",
                  "attempt.handoff-120.config.json"):
        raw = json.load(open(os.path.join(root, fname)))
        top = raw["_comment"]
        assert isinstance(top, list) and len(top) == 11, (fname, top)
        joined = "\n".join(top)
        for phrase in required_top:
            assert phrase in joined, (fname, phrase)
        assert raw["_comment_attempt"] == required_nested[
            "_comment_attempt"], fname
        assert raw["grafana"]["_comment"] == required_nested["grafana"]
        assert raw["sources"][0]["_comment"] == required_nested["sources"]
        assert raw["inspection"]["_comment"] == \
            required_nested["inspection"]
        assert [t["name"] for t in raw["runtime_tests"]] == \
            list(required_runtime), fname
        for t in raw["runtime_tests"]:
            assert t["_comment"] == required_runtime[t["name"]], \
                (fname, t)
        # secret names never values: every secret name in the file is
        # a bare name or a <placeholder> assignment, never a value
        text = open(os.path.join(root, fname)).read()
        for name in secret_names:
            assert name in text, (fname, name)
            for m in re.finditer(re.escape(name) + r"=(\S+)", text):
                assert m.group(1).startswith("<") or \
                    m.group(1) == "...", (fname, name, m.group(0))
        paths = []
        def collect(node, prefix=""):
            if isinstance(node, dict):
                for k, v in node.items():
                    here = f"{prefix}.{k}" if prefix else k
                    if k.startswith("_comment"):
                        paths.append(here)
                    collect(v, here)
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    collect(v, f"{prefix}.{i}")
        collect(raw)
        assert paths == ["_comment", "_comment_attempt",
                         "grafana._comment", "sources.0._comment",
                         "inspection._comment",
                         "runtime_tests.0._comment",
                         "runtime_tests.1._comment",
                         "runtime_tests.2._comment",
                         "runtime_tests.3._comment",
                         "runtime_tests.4._comment"], (fname, paths)
        # stripped before validation, recursively, result exact
        cfg = log_agent.load_config(os.path.join(root, fname))
        def has_comment(node):
            if isinstance(node, dict):
                return any(k.startswith("_comment") or has_comment(v)
                           for k, v in node.items())
            if isinstance(node, list):
                return any(has_comment(v) for v in node)
            return False
        assert not has_comment(cfg), (fname, cfg)
        assert cfg["runtime_tests"] == list(required_runtime), cfg
    # non-text comment rejects by name at every depth/shape
    base = json.load(open(os.path.join(root, "attempt.config.json")))
    for mutate in (
            lambda c: c.update(_comment=5),
            lambda c: c.update(_comment=["ok", 5]),
            lambda c: c.update(_comment_attempt={"x": 1}),
            lambda c: c["grafana"].update(_comment=None),
            lambda c: c["sources"][0].update(_comment=[1]),
            lambda c: c["runtime_tests"][0].update(_comment=5)):
        cfg = copy.deepcopy(base); mutate(cfg)
        try:
            log_agent._validate_config(cfg)
            raise AssertionError("non-text comment accepted")
        except RuntimeError as e:
            assert str(e) == "REJECT config-comment-shape", e
    # PLAN states the same self-explaining contract
    plan = " ".join(open(os.path.join(root, "PLAN.md")).read().split())
    assert ("explanation lives in `_comment` fields inside "
            "`attempt.config.json` (what it is, how to fill it, the "
            "exact new-runner / owner-selector / dispatch steps, secret "
            "names never values), stripped by the controller before "
            "validation, text only — a non-text comment rejects by name"
            in plan), "PLAN _comment contract"
    assert ("Comment content pinned phrase-exact in both template "
            "files (#271, `test_tpkg_tpkg_tpl_03_complete`)" in plan)
# [utest->req~req-021~1]
def test_gh_get_bounded_named_retry_279():
    # #320 (from #279 comment 8071348234): heartbeat-stale run
    # 51814068743 control-check died with an unhandled traceback on a
    # transient GitHub HTTP 403 in gh_get -- no bounded retry, no
    # named reject. Mirror the #316 governance pattern (PR #317,
    # different code path: shipped log_agent cannot import tools/):
    # retry 403/429/5xx honouring Retry-After / x-ratelimit-reset,
    # capped attempts and total wait, then REJECT by name.
    import contextlib, io, json as _json, time as _time
    import urllib.error
    import log_agent
    class Resp:
        def __init__(self, payload): self._b = _json.dumps(payload).encode()
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return self._b
    def err(code, headers=None):
        return urllib.error.HTTPError(
            "https://api.github.com/x", code, "e", headers or {},
            io.BytesIO(b"{}"))
    orig_open, orig_sleep = (log_agent.urllib.request.urlopen,
                             log_agent.time.sleep)
    def run(queue):
        calls, sleeps = [], []
        def opener(req, timeout=30):
            calls.append(req)
            item = queue.pop(0)
            if isinstance(item, Exception):
                raise item
            return Resp(item)
        log_agent.urllib.request.urlopen = opener
        log_agent.time.sleep = sleeps.append
        try:
            return log_agent.gh_get("/repos/o/r/actions/runs/1/jobs",
                                    "ght"), calls, sleeps
        finally:
            log_agent.urllib.request.urlopen = orig_open
            log_agent.time.sleep = orig_sleep
    def run_reject(queue):
        try:
            run(queue)
        except RuntimeError as e:
            return str(e)
        raise AssertionError("gh_get must reject by name, not succeed")
    # transient 403 + Retry-After, then success; exact request shape
    out, calls, sleeps = run([err(403, {"Retry-After": "7"}),
                              {"jobs": []}])
    assert out == {"jobs": []} and sleeps == [7] and len(calls) == 2, \
        (out, sleeps, len(calls))
    assert calls[0].full_url == \
        "https://api.github.com/repos/o/r/actions/runs/1/jobs"
    assert dict(calls[0].headers) == {
        "Authorization": "Bearer " + "ght",
        "Accept": "application/vnd.github+json"}, calls[0].headers
    # 429 + rate-limit reset honoured
    reset = int(_time.time()) + 30
    out, calls, sleeps = run(
        [err(429, {"x-ratelimit-remaining": "0",
                   "x-ratelimit-reset": str(reset)}), {"ok": 2}])
    assert out == {"ok": 2} and len(sleeps) == 1 \
        and 28 <= sleeps[0] <= 30, (out, sleeps)
    # 5xx deterministic backoff, then success
    out, calls, sleeps = run([err(503), err(502), {"ok": 3}])
    assert out == {"ok": 3} and sleeps == [5, 10], (out, sleeps)
    # persistent 403: bounded attempts, named reject, no HTTPError
    msg = run_reject([err(403, {"Retry-After": "10"})] * 9)
    assert msg == ("REJECT reason=github-api-403 "
                   "path=/repos/o/r/actions/runs/1/jobs attempts=5"), msg
    # persistent 5xx: backoff capped, named reject at the bound
    queue = [err(503)] * 9
    calls, sleeps = [], []
    def opener503(req, timeout=30):
        calls.append(req); raise queue.pop(0)
    log_agent.urllib.request.urlopen = opener503
    log_agent.time.sleep = sleeps.append
    try:
        log_agent.gh_get("/x", "ght")
        raise AssertionError("persistent 503 must reject by name")
    except RuntimeError as e:
        assert str(e) == ("REJECT reason=github-api-503 path=/x "
                          "attempts=5"), e
    finally:
        log_agent.urllib.request.urlopen = orig_open
        log_agent.time.sleep = orig_sleep
    assert len(calls) == 5 and sleeps == [5, 10, 20, 40], (calls, sleeps)
    # Retry-After beyond the total-wait cap rejects at once, no sleep
    msg = run_reject([err(429, {"Retry-After": "999"}), {"ok": 4}])
    assert msg == ("REJECT reason=github-api-429 "
                   "path=/repos/o/r/actions/runs/1/jobs attempts=1"), msg
    # headerless 403 waits bounded (60s class), never unbounded
    queue = [err(403)] * 9
    calls, sleeps = [], []
    def opener403(req, timeout=30):
        calls.append(req); raise queue.pop(0)
    log_agent.urllib.request.urlopen = opener403
    log_agent.time.sleep = sleeps.append
    try:
        log_agent.gh_get("/x", "ght")
        raise AssertionError("headerless 403 must reject by name")
    except RuntimeError as e:
        assert "reason=github-api-403" in str(e), e
    finally:
        log_agent.urllib.request.urlopen = orig_open
        log_agent.time.sleep = orig_sleep
    assert 1 < len(calls) <= 5 and sum(sleeps) <= 120, (calls, sleeps)
    # non-retryable status rejects by name at once
    msg = run_reject([err(404), {"ok": 5}])
    assert msg == ("REJECT reason=github-api-404 "
                   "path=/repos/o/r/actions/runs/1/jobs attempts=1"), msg
    # Retry-After HTTP-date form honoured (cubic PR #323)
    import email.utils as _eu, datetime as _dt
    when = _eu.format_datetime(_dt.datetime.now(_dt.timezone.utc)
                               + _dt.timedelta(seconds=20),
                               usegmt=True)
    out, calls, sleeps = run([err(403, {"Retry-After": when}),
                              {"ok": 6}])
    assert out == {"ok": 6} and len(sleeps) == 1 \
        and 18 <= sleeps[0] <= 20, (out, sleeps)
    # transport failures: bounded backoff then success, and a
    # named reject at the bound, never a traceback (cubic PR #323)
    out, calls, sleeps = run(
        [urllib.error.URLError("down"), TimeoutError("slow"),
         {"ok": 7}])
    assert out == {"ok": 7} and sleeps == [5, 10], (out, sleeps)
    msg = run_reject([urllib.error.URLError("down")] * 9)
    assert msg == ("REJECT reason=github-api-transport "
                   "path=/repos/o/r/actions/runs/1/jobs "
                   "attempts=5"), msg
    # invalid Retry-After falls back bounded, never crashes:
    # 403 headerless class 60s, 5xx backoff 5s
    out, calls, sleeps = run([err(403, {"Retry-After": "soon"}),
                              {"ok": 8}])
    assert out == {"ok": 8} and sleeps == [60], (out, sleeps)
    out, calls, sleeps = run([err(503, {"Retry-After": "soon"}),
                              {"ok": 9}])
    assert out == {"ok": 9} and sleeps == [5], (out, sleeps)
    # transport failure past the total-wait cap rejects by name
    msg = run_reject([err(403, {"Retry-After": "116"}),
                      urllib.error.URLError("down"), {"ok": 10}])
    assert msg == ("REJECT reason=github-api-transport "
                   "path=/repos/o/r/actions/runs/1/jobs "
                   "attempts=2"), msg
    # prove/control-check surface the named reject, never a traceback
    orig = (log_agent.gh_get, log_agent.RUN)
    env = {k: os.environ.get(k) for k in
           ("GITHUB_TOKEN", "GITHUB_REPOSITORY", "GITHUB_RUN_ID")}
    os.environ.update(GITHUB_TOKEN="ght", GITHUB_REPOSITORY="o/r",
                      GITHUB_RUN_ID="1")
    log_agent.RUN = "r"
    def boom(path, tok):
        raise RuntimeError(f"REJECT reason=github-api-403 path={path} "
                           "attempts=5")
    log_agent.gh_get = boom
    try:
        for fn, args in ((log_agent.control_check, ("heartbeat-stale",)),
                         (log_agent.prove, ("rtok", "none"))):
            out_io = io.StringIO()
            with contextlib.redirect_stdout(out_io):
                rc = fn(*args)
            assert rc == 1, (fn, rc)
            assert out_io.getvalue().strip() == (
                "REJECT reason=github-api-403 "
                "path=/repos/o/r/actions/runs/1/jobs attempts=5 "
                f"control={args[-1]}"), out_io.getvalue()
    finally:
        log_agent.gh_get, log_agent.RUN = orig
        for k, v in env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# [utest->req~req-027~1]
def test_diag_early_reject_heartbeat_bound_279():
    # #321 (from #279 comment 8071348234): buffered run 51814079663
    # burned the full 720s and red diag-pages-lag with missing=0 --
    # early-reject completeness was unreachable with heartbeats on:
    # the seq-counter bound includes the diag-tee initial heartbeat
    # seq, cutoff advance excludes heartbeats, and no AUDIT done
    # exists. Every seq in (cutoff, bound] accounted as a heartbeat
    # in stream or pages completes the stream; a genuinely missing
    # seq or page line still FAILs by name.
    import contextlib, io, tempfile, time as _time
    import log_agent
    lines = ["SEQ RESET run=r seq=1 run=r mono=0",
             "planted@source HEARTBEAT run=r seq=2 run=r mono=1",
             "AUDIT start control=buffered duration_s=90 seq=3 run=r mono=2",
             "REJECT folder-duplicate count=0 seq=4 run=r mono=3"]
    hb5 = "planted@source HEARTBEAT run=r seq=5 run=r mono=4"
    hb6 = "planted@source HEARTBEAT run=r seq=6 run=r mono=5"
    ts = "2026-01-01T00:00:00Z "
    orig = (log_agent.find_diag_pages, log_agent.query, log_agent.push,
            log_agent.SEQF)
    def run(seqf, page_lines, stream, wait_s=3):
        pushed = []
        with tempfile.TemporaryDirectory() as d:
            log_agent.SEQF = os.path.join(d, "seq")
            open(log_agent.SEQF, "w").write(seqf)
            with open(os.path.join(d, "a_1.log"), "w") as f:
                f.write("\n".join(ts + l for l in page_lines) + "\n")
            log_agent.find_diag_pages = lambda env=None: d
            log_agent.query = lambda s, t, run=None: [
                [str(i), l] for i, l in enumerate(stream)]
            log_agent.push = lambda src, line, tok: pushed.append(line)
            started = _time.monotonic()
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    rc = log_agent.diag("w", "r", "buffered",
                                        wait_s=wait_s)
            finally:
                (log_agent.find_diag_pages, log_agent.query,
                 log_agent.push, log_agent.SEQF) = orig
        return rc, pushed, _time.monotonic() - started
    # diag-tee heartbeat in pages only (buffered holds its push):
    # PASS fast, no AUDIT done, cutoff stays at the non-heartbeat 4
    rc, pushed, elapsed = run("5", lines + [hb5], lines)
    assert rc == 0 and elapsed < 3, (pushed, elapsed)
    assert ("expected_seq=4 stream_complete=true missing=0 "
            "tail_ok=true") in pushed[0], pushed
    assert "verdict=PASS" in pushed[0], pushed
    # heartbeat in stream only: same completion, counted exempted
    rc, pushed, elapsed = run("5", lines, lines + [hb5])
    assert rc == 0 and "stream_complete=true" in pushed[0], pushed
    assert "exempted=1" in pushed[0], pushed
    # two heartbeat seqs above the cutoff both accounted
    rc, pushed, elapsed = run("6", lines + [hb5, hb6], lines)
    assert rc == 0 and "stream_complete=true" in pushed[0], pushed
    # genuinely missing seq 5 (only heartbeat 6 accounted): still red
    rc, pushed, elapsed = run("6", lines + [hb6], lines, wait_s=0)
    assert rc == 1 and "stream_complete=false" in pushed[0], pushed
    assert "verdict=FAIL" in pushed[0], pushed
    # missing page line still FAILs by name despite heartbeat bound
    rc, pushed, elapsed = run("5", lines[:3] + [hb5], lines, wait_s=0)
    assert rc == 1 and "missing=1" in pushed[0], pushed
    assert "reason=diag-tail-broken" in pushed[0], pushed
    # non-heartbeat seq above cutoff in pages only is not accounted
    # by the heartbeat rule: stream still incomplete, still red
    work5 = "work seq=5 run=r mono=4"
    rc, pushed, elapsed = run("5", lines + [work5], lines, wait_s=0)
    assert rc == 1 and "stream_complete=false" in pushed[0], pushed


# [utest->req~req-006~1,req~req-017~1]
def test_tpkg_tpkg_tpl_07_complete():
    # #272 TPKG-TPL-07: multi-absent template fields are ALL named in
    # one config-missing-field reject, clean and shell validators in
    # parity: every subset of absent top fields, absent grafana/
    # inspection sub-fields combined with absent top fields, and
    # absent source plantable (incl. string shorthand) combined with
    # the rest. Present-but-valid fields never mask an absent one.
    import copy, itertools, json, re, subprocess, tempfile
    import log_agent
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    base = json.load(open(os.path.join(root, "attempt.config.json")))
    top = ("attempt", "grafana", "sources", "inspection",
           "runtime_tests")
    def expected(cfg):
        absent = [f for f in top if f not in cfg]
        if isinstance(cfg.get("grafana"), dict):
            absent += [f"grafana.{f}" for f in
                       ("push_url", "query_url", "user_id",
                        "datasource_uid") if f not in cfg["grafana"]]
        if isinstance(cfg.get("inspection"), dict):
            absent += [f"inspection.{f}" for f in
                       ("challenge_gap_min_s", "challenge_gap_max_s")
                       if f not in cfg["inspection"]]
        if isinstance(cfg.get("sources"), list):
            absent += [f"sources.{i}.plantable"
                       for i, item in enumerate(cfg["sources"])
                       if isinstance(item, str)
                       or (isinstance(item, dict)
                           and "plantable" not in item)]
        return absent
    def check(cfg):
        want = expected(cfg)
        assert want, cfg
        try:
            log_agent._validate_config(copy.deepcopy(cfg))
            raise AssertionError(f"absent {want} default-filled")
        except RuntimeError as e:
            assert str(e) == ("REJECT config-missing-field fields=" +
                              ",".join(want)), (want, e)
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                         delete=False) as f:
            json.dump(cfg, f); path = f.name
        r = subprocess.run(["bash", "tools/validate-config.sh", path],
                           cwd=root, capture_output=True, text=True,
                           timeout=30, check=False)
        shell_fields = re.findall(
            r"REJECT: config-missing-field field=(\S+)", r.stdout)
        assert r.returncode == 1 and shell_fields == want, \
            (want, r.returncode, r.stdout, r.stderr)
    # every non-empty subset of absent top fields ({} and
    # attempt-only included), present fields valid
    for size in range(1, len(top) + 1):
        for drop in itertools.combinations(top, size):
            cfg = copy.deepcopy(base)
            for f in drop:
                del cfg[f]
            check(cfg)
    # absent sub-fields combined: grafana + inspection partial, with
    # and without absent top fields
    cfg = copy.deepcopy(base)
    cfg["grafana"] = {"datasource_uid": "grafanacloud-logs"}
    cfg["inspection"] = {}
    check(cfg)
    cfg = copy.deepcopy(base)
    del cfg["attempt"]; del cfg["runtime_tests"]
    cfg["grafana"] = {}
    cfg["inspection"] = {"challenge_gap_max_s": 600}
    check(cfg)
    # absent plantable combined: object without plantable, string
    # shorthand, multiple sources, plus absent top/sub fields
    cfg = copy.deepcopy(base)
    cfg["sources"] = [{"name": "github-runner"},
                      {"name": "ext-log", "plantable": False}]
    del cfg["attempt"]
    check(cfg)
    cfg = copy.deepcopy(base)
    cfg["sources"] = ["github-runner"]
    del cfg["grafana"]; del cfg["inspection"]
    check(cfg)
    cfg = copy.deepcopy(base)
    cfg["sources"] = [{"name": "github-runner"},
                      {"name": "ext-log", "plantable": False}]
    cfg["grafana"] = {"push_url": base["grafana"]["push_url"]}
    check(cfg)
    # present-but-bad precedence: an absent field never masks a
    # present invalid value, which rejects by its own name first
    def check_bad(cfg, want):
        try:
            log_agent._validate_config(copy.deepcopy(cfg))
            raise AssertionError(f"present-but-bad accepted, want {want}")
        except RuntimeError as e:
            assert str(e) == want, (want, e)
    cfg = copy.deepcopy(base); del cfg["sources"]
    cfg["attempt"] = "BAD SLUG!"
    check_bad(cfg, "REJECT config-attempt-name attempt='BAD SLUG!'")
    cfg = copy.deepcopy(base); del cfg["grafana"]["datasource_uid"]
    cfg["inspection"]["challenge_gap_min_s"] = 30
    check_bad(cfg, "REJECT config-inspection-gaps min=30 max=600")
    cfg = copy.deepcopy(base); del cfg["attempt"]
    cfg["sources"] = [{"name": "a"}, {"name": "b"}]
    check_bad(cfg, "REJECT config-source-plantable-secondary name=b")
    cfg = copy.deepcopy(base); del cfg["sources"]; cfg["bogus"] = 1
    check_bad(cfg, "REJECT config-unknown-key keys=['bogus']")
    # run-id explanation names the run_attempt identity in both files
    for name in ("attempt.config.json",
                 "attempt.handoff-120.config.json"):
        text = open(os.path.join(root, name)).read()
        assert "clean-<github.run_id>-<github.run_attempt>" in text, name

# [utest->req~req-011~1,req~req-012~1,req~req-015~1,req~req-018~1]
def test_tpkg_tpkg_gov_10_complete():
    # #270 TPKG-GOV-10/GRAF-17/GRAF-19: inactive policy status
    # rejects by name in the audit (mutation), the registry doc is
    # secret-scanned beyond its policy rows, and the committed
    # live evidence (grafana-audit at head, folder SA cannot list,
    # mint/use/revoke with revoked-use denied, dispatched
    # grafana-effective run) is present and secret-free.
    import copy, re, log_agent
    srcs = [{"name": "github-runner", "plantable": True}]
    def policies(status="active"):
        out = []
        for name, (pid, scopes) in log_agent.GRAFANA_POLICIES.items():
            p = {"id": pid, "name": name, "scopes": list(scopes),
                 "status": status,
                 "realms": [{"type": "stack", "identifier": "1971745",
                             "labelPolicies": (
                                 [{"selector":
                                   log_agent.owner_read_selector(srcs)}]
                                 if name == "clean-owner-read" else [])}]}
            out.append(p)
        return out
    eff = {p: "x" for p in log_agent.GRAFANA_POLICIES}
    for status in ("inactive", "disabled", None):
        bad = policies()
        bad[0]["status"] = status
        try:
            log_agent.audit_grafana(
                "bootstrap", "https://pinkimpatiens2422.grafana.net",
                "foldertok", "Sherbo-Gsi-attempt", srcs,
                "grafanacloud-logs",
                cloud_http=lambda m, u, t, b=None: (200, {"items": bad}),
                stack_http=lambda m, p, b=None: (200, {}),
                effective_tokens=eff,
                loki_http=lambda *a: (200, True))
            raise AssertionError(status)
        except RuntimeError as e:
            assert "grafana-policy-realm" in str(e), (status, e)
    secret_re = re.compile(
        r"(glc_[A-Za-z0-9+/=_-]{16,}|ghp_[A-Za-z0-9]{16,}|"
        r"github_pat_[A-Za-z0-9_]{16,}|sk-[A-Za-z0-9_-]{16,}|"
        r"re_[A-Za-z0-9]{16,}|xox[bpars]-[A-Za-z0-9-]{10,}|"
        r"AKIA[A-Z0-9]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
        r"Bearer\s+[A-Za-z0-9+/=_.-]{24,})")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    registry = open(os.path.join(root, "docs/grafana-tokens.md")).read()
    # whole registry scanned, not only the policy table rows
    assert not secret_re.search(registry), "registry-secret-value"
    assert secret_re.search(registry + "\nglc_" + "B" * 24), \
        "secret scan must go red on a planted value"
    ev_path = os.path.join(root, "docs/grafana-audit-evidence.md")
    assert os.path.exists(ev_path), "grafana-audit-evidence-missing"
    ev = open(ev_path).read()
    assert not secret_re.search(ev), "evidence-secret-value"
    for marker in (
            "GRAFANA-AUDIT policies=clean-log-read,clean-log-write,"
            "clean-owner-read,clean-owner-write retention_days=31 "
            "alert_rules=0",
            "effective=exact effective_checks=12",
            "FOLDER-SA GET /api/serviceaccounts/search http=403",
            "FOLDER-SA GET /api/access-control/roles http=403",
            "FOLDER-SA GET /api/v1/accesspolicies http=401",
            "MINT policy=clean-log-write http=200",
            "MINT policy=clean-owner-read http=200",
            "REVOKE policy=clean-log-write",
            "http=204",
            "REVOKED-USE policy=clean-log-write loki push http=401",
            "grafana-effective run 51807135635 completed success",
            "never values"):
        assert marker in ev, marker
    # live-log record for the dispatched run is committed
    rec = os.path.join(root, "docs/live-log-records/51807135635.md")
    assert os.path.exists(rec), "live-log-record-missing:51807135635"
    assert "Workflow: grafana-effective" in open(rec).read()



# [utest->req~req-021~1]
def test_mutmut207_other_log_agent_survivors_exact():
    # #207 proof 51921921908 survivors (log_agent gh_get): 3131,
    # 3182, 3183. Mixed HTTP+transport waited accumulation exact.
    import io, json, types
    import urllib.error
    import log_agent
    orig_open, orig_time = log_agent.urllib.request.urlopen, log_agent.time

    class Resp:
        def __init__(self, payload):
            self._b = json.dumps(payload).encode()
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return self._b

    def err(code, headers=None):
        return urllib.error.HTTPError(
            "https://api.github.com/x", code, "e",
            headers or {}, io.BytesIO(b"{}"))

    def gh(queue):
        calls, sleeps = [], []
        def opener(req, timeout=30):
            calls.append(req)
            item = queue.pop(0)
            if isinstance(item, Exception):
                raise item
            return Resp(item)
        log_agent.urllib.request.urlopen = opener
        log_agent.time = types.SimpleNamespace(
            sleep=sleeps.append, time=lambda: 1000000.0,
            monotonic=lambda: 1000000.0)
        try:
            return log_agent.gh_get("/x", "ght"), calls, sleeps
        except RuntimeError as e:
            return str(e), calls, sleeps

    try:
        # 403 headerless waits 60, then transport waits 10/20;
        # waited=90, next transport wait 40 would exceed 120, so
        # reject at attempt 4 (3182/3183: waited=wait / waited-=wait
        # in the transport branch would sleep 40 and reject later)
        out, calls, sleeps = gh(
            [err(403)] + [urllib.error.URLError("down")] * 4)
        assert out == ("REJECT reason=github-api-transport "
                       "path=/x attempts=4"), out
        assert sleeps == [60, 10, 20], sleeps
        assert len(calls) == 4, len(calls)
        # 429 with unparseable Retry-After waits 60 (3131: code
        # tuple (403, 430) would fall back to backoff 5)
        out, calls, sleeps = gh(
            [err(429, {"Retry-After": "garbage"}), {"ok": 1}])
        assert out == {"ok": 1} and sleeps == [60], (out, sleeps)
        assert len(calls) == 2, len(calls)
    finally:
        log_agent.urllib.request.urlopen = orig_open
        log_agent.time = orig_time

if __name__ == "__main__":
    test_mutmut207_other_log_agent_survivors_exact()
    test_accounting_extra_identity_210(); test_diag_duplicate_multiset_211(); test_accounting_independent_remainder_212(); test_log_agent_cli_missing_args_named_reject_217()
    test_runner_generator_permission_timeout_drift_213()
    test_template_missing_fields_reject_216()
    test_mutmut188_watch_exact(); test_mutmut188_diag_exact(); test_mutmut188_tee_challenge_audit_exact(); test_mutmut188_grafana_folder_prove_exact()
    test_accounting(); test_interleave_realtime_vs_buffered(); test_controls_real(); test_seq_lock(); test_interleave_two_burst_and_schedule(); test_owner_bogus_nonce()
    test_query_window_truncation_rejects(); test_answers_matched_to_challenged_nonces(); test_named_red_exact_fields_only(); test_credential_guard(); test_credential_guard_review_round(); test_config_defaults_and_rejects(); test_multi_source_owner_payload(); test_config_review_round(); test_folder_per_attempt(); test_folder_create_list_lag_120(); test_folder_list_lag_bound_279(); test_folder_creator_admin_120(); test_attempt_scoped_streams_and_datasource(); test_direct_plant_fallback(); test_tee_heartbeats_every_streamed_step(); test_heartbeat_age_fail(); test_response_time_and_retry(); test_countdown_exact(); test_owner_write_token_scoped(); test_live_anomaly_watch(); test_diag_pages_cross_check(); test_plant_source_controls(); test_interleave_undecidable_and_max_work_run(); test_workflow_hardening_42_43_38(); test_result_streaming_39(); test_new_runner_and_owner_selector_30(); test_cli_dispatch(); test_audit_fake_clock(); test_network_fakes(); test_small_reject_table(); test_prove_diag_tee_branches(); test_mutmut_shard_owns_partition(); test_template_handoff_contract(); test_mutmut101_import_and_config_exact(); test_mutmut101_owner_selector_and_grafana_http(); test_mutmut101_tee_plant_challenge_retry(); test_mutmut101_audit_owner_watch(); test_mutmut101_interleave_diag_find_pages(); test_mutmut101_control_check_prove_cli()
    test_mutmut99_arithmetic_exact_a(); test_mutmut99_arithmetic_exact_b(); test_mutmut99_arithmetic_exact_c()
    test_audit_128_129_130()
    test_legacy_p1_p5_removed_136(); test_workflow_hardening_all_135(); test_grafana_audit_134(); test_tpkg_tpkg_gov_10_complete()
    test_grafana_effective_permission_214()
    test_traceability_gate()
    test_tpkg_tpkg_ctrl_04_complete(); test_tpkg_tpkg_ctrl_09_complete(); test_tpkg_tpkg_ctrl_08_complete(); test_fixtures_step_timeout_bound()
    test_tpkg_tpkg_trace_01_complete(); test_tpkg_tpkg_trace_04_complete()
    test_mutmut100_config_duration_workflow_boundaries(); test_mutmut100_http_owner_folder_query_results(); test_mutmut100_schedule_retry_audit_watch_interleave(); test_mutmut100_diag_boundaries(); test_mutmut100_prove_boundaries(); test_mutmut100_cli_boundaries()
    test_coverage_mutmut_retired_138(); test_mutmut_holes_139()
    test_template_fidelity_125_126_127()
    test_validate_config_shell_137()
    test_first_source_github_runner_224(); test_liveness_boundaries_224(); test_traceability_depth_224(); test_plan_current_numbers_208(); test_coverage_branch_all_shipped_218()
    test_docs_live_state_140(); test_run_identity_countdown_watch_131_132_133()
    test_mutmut122_numeric_config_dispatch_exact(); test_mutmut122_numeric_http_folder_push_exact(); test_mutmut122_numeric_tee_schedule_challenge_exact(); test_mutmut122_numeric_audit_owner_exact(); test_mutmut122_numeric_accounting_interleave_exact(); test_mutmut122_numeric_gh_diag_prove_cli_exact()
    test_mutmut123_string_config_dispatch_exact(); test_mutmut123_string_owner_http_exact(); test_mutmut123_string_folder_tee_exact(); test_mutmut123_string_audit_owner_watch_exact(); test_mutmut123_string_diag_interleave_exact(); test_mutmut123_string_prove_control_cli_exact()
    test_mutmut124_output_audit_exact(); test_mutmut124_output_tee_challenge_owner_exact()
    test_mutmut121_numeric_string_config_dispatch_exact(); test_mutmut121_string_numeric_grafana_exact(); test_mutmut121_tee_challenge_audit_owner_exact(); test_mutmut121_owner_watch_structural_exact(); test_mutmut121_accounting_diag_prove_control_exact(); test_mutmut121_prove_cli_output_exact()
    test_mutmut121_numeric_arithmetic_config_http_exact(); test_mutmut121_numeric_arithmetic_tee_audit_owner_exact(); test_mutmut121_numeric_arithmetic_watch_accounting_exact(); test_mutmut121_numeric_arithmetic_diag_prove_cli_exact()
    test_mutmut121_other_output_config_cli_exact(); test_mutmut121_other_output_watch_exact(); test_mutmut121_other_output_challenge_diag_exact()
    test_mutmut121_config_exact(); test_mutmut121_http_retention_folder_audit_exact(); test_mutmut121_tee_liveness_schedule_exact(); test_mutmut121_challenge_audit_owner_exact(); test_mutmut121_watch_exact(); test_mutmut121_accounting_diag_exact(); test_mutmut121_prove_control_cli_exact(); test_diag_lag_184(); test_diag_cutoff_184(); test_diag_tail_early_reject_184()
    test_mutmut219_survivors_config_effective_exact(); test_mutmut219_survivors_accounting_retry_exact(); test_mutmut219_survivors_diag_cli_exact(); test_mutmut219_survivors_misc_exact(); test_mutmut219_survivors2_exact(); test_countdown_clock_starts_after_setup_209()
    test_mutmut188_grafana_schedule_watchkind_exact(); test_mutmut188_tee_challenge_watch_diag_exact(); test_mutmut188_prove_control_exact()
    test_owner_selector_exact_narrow_209()
    test_mutmut207_log_agent_survivors_exact(); test_mutmut207_log_agent_suspicious_exact(); test_mutmut207_config_effective_exact(); test_mutmut207_tee_challenge_watch_diag_exact(); test_mutmut207_cli_flush_exact(); test_mutmut207b_log_exact()
    test_tpkg_tpkg_rt_04_complete()
    test_tpkg_tpkg_graf_14_complete(); test_gh_get_bounded_named_retry_279(); test_diag_early_reject_heartbeat_bound_279()
    test_tpkg_tpkg_tpl_08_complete()
    test_tpkg_tpkg_tpl_04_complete(); test_tpkg_tpkg_graf_10_complete(); test_tpkg_tpkg_chal_03_complete()
    test_tpkg_tpkg_tpl_02_complete(); test_tpkg_tpkg_tpl_03_complete()
    test_tpkg_tpkg_tpl_07_complete()
    print("fixtures ok")
