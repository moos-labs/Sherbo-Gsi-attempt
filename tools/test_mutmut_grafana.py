#!/usr/bin/env python3
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mutmut_grafana as mg

# [utest->req~req-062~1]
def test_mutmut_grafana():
    # streams per runner/shard/source, deep+surface distinct
    s = mg.streams_for(run="42", group=1, shards=[8, 9],
                       surface=["util cpu=1%"], deep={8: ["m1"], 9: ["m2", "m3"]})
    labels = [(x["stream"]["source"], x["stream"]["shard"]) for x in s]
    assert ("runner-1-surface", "all") in labels, labels
    assert ("runner-1-deep", "8") in labels and ("runner-1-deep", "9") in labels
    assert all(x["stream"]["job"] == "mutmut-parallel" and x["stream"]["run"] == "42"
               and x["stream"]["group"] == "1" for x in s)
    # incremental tail: only new bytes, CR progress split, no re-ship
    with tempfile.TemporaryDirectory() as td:
        f = os.path.join(td, "out"); st = os.path.join(td, "state.json")
        open(f, "w").write("a\rb\n")
        assert mg.tail_new(f, st) == ["a", "b"]
        assert mg.tail_new(f, st) == []
        open(f, "a").write("c\n")
        assert mg.tail_new(f, st) == ["c"]
    # dashboard sources cover every runner surface+deep
    src = mg.dashboard_sources(4)
    assert len(src) == 8 and src[0]["name"] == "runner-0-surface"
    assert src[-1]["name"] == "runner-3-deep"
    # query selector exact labels for API proof
    q = mg.selector(run="42", group=1, shard=8, source="runner-1-deep")
    assert 'job="mutmut-parallel"' in q and 'run="42"' in q and 'shard="8"' in q
    # workflow wiring: secrets, ship in loop, ensure before launch
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    wf = open(os.path.join(root, ".github/workflows/mutmut-parallel.yml")).read()
    for needle in ("LOKI_WRITE_TOKEN", "GRAFANA_FOLDER_TOKEN",
                   "mutmut_grafana.py ensure", "mutmut_grafana.py ship",
                   "mutmut_grafana.py prove"):
        assert needle in wf, needle
    tpl = open(os.path.join(root, "mutmut-parallel.template.yml")).read()
    assert "Grafana" in tpl and "deep" in tpl and "surface" in tpl

    # fake Loki HTTP: push + query + main ensure/ship/prove paths
    import io
    class Resp:
        status = 204
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self): return json.dumps(
            {"data": {"result": [{"values": [["1", "x"]]}]}}).encode()
    orig_urlopen = mg.urllib.request.urlopen
    mg.urllib.request.urlopen = lambda req, timeout=0: Resp()
    try:
        assert mg.push_streams(s, "tok") == 4
        assert mg.query_count("42", 1, 8, "runner-1-deep", "tok") == 1
        calls = {"n": 0}
        def flaky(*a, **k):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("REJECT folder-duplicate count=0")
            return "mutmut-parallel"
        mg.log_agent.ensure_attempt_folder = flaky
        mg.time.sleep = lambda s: None
        os.environ.update(RUNNERS="2", GITHUB_RUN_ID="42",
                          LOKI_WRITE_TOKEN="w", LOKI_READ_TOKEN="r",
                          GRAFANA_FOLDER_TOKEN="f", GROUP="0", SHARDS="0 1")
        assert mg.main(["x", "ensure"]) == 0
        with tempfile.TemporaryDirectory() as td:
            os.environ["MUTMUT_GRAFANA_TMP"] = td
            os.makedirs(os.path.join(td, "s0"))
            os.makedirs(os.path.join(td, "s1"))
            open(os.path.join(td, "progress.md"), "w").write(
                "surface line\n")
            open(os.path.join(td, "s0", "out"), "w").write("deep0\n")
            open(os.path.join(td, "s1", "out"), "w").write("deep1\n")
            assert mg.main(["x", "ship"]) == 0
            assert mg.main(["x", "prove"]) == 0
            os.environ.pop("MUTMUT_GRAFANA_TMP", None)
    finally:
        mg.urllib.request.urlopen = orig_urlopen
    print("mutmut-grafana tests PASS")

# [utest->req~req-053~1,req~req-062~1]
def test_cli_missing_env_named_reject_217():
    # #217: subcommands without their required env reject by name,
    # never a KeyError/ValueError traceback.
    saved = {k: os.environ.pop(k, None)
             for k in ("RUNNERS", "GROUP", "SHARDS")}
    try:
        for argv, name in ((["x", "ensure"], "env=RUNNERS"),
                           (["x", "ship"], "env=GROUP"),
                           (["x", "prove"], "env=GROUP")):
            try:
                mg.main(argv); raise AssertionError(argv)
            except SystemExit as e:
                assert "REJECT mutmut-grafana-env-missing" in str(e), e
                assert name in str(e), e
        os.environ.update(RUNNERS="notanint", GROUP="x", SHARDS="a b")
        for argv, name in ((["x", "ensure"], "env=RUNNERS"),
                           (["x", "ship"], "env=GROUP"),
                           (["x", "prove"], "env=GROUP")):
            try:
                mg.main(argv); raise AssertionError(argv)
            except SystemExit as e:
                assert "REJECT mutmut-grafana-env-invalid" in str(e), e
                assert name in str(e), e
        os.environ.update(GROUP="0", SHARDS="a b")
        for argv in (["x", "ship"], ["x", "prove"]):
            try:
                mg.main(argv); raise AssertionError(argv)
            except SystemExit as e:
                assert "REJECT mutmut-grafana-env-invalid" in str(e), e
                assert "env=SHARDS" in str(e), e
        for k in ("RUNNERS", "GROUP", "SHARDS"):
            os.environ.pop(k, None)
        os.environ.update(GROUP="0")
        for argv in (["x", "ship"], ["x", "prove"]):
            try:
                mg.main(argv); raise AssertionError(argv)
            except SystemExit as e:
                assert "REJECT mutmut-grafana-env-missing" in str(e), e
                assert "env=SHARDS" in str(e), e
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# [utest->req~req-062~1]
def test_mutmut_grafana_rejects_224():
    # #224 deepen REQ-062: every failure rejects by name (missing
    # tokens, push HTTP error, credential in line, empty/missing
    # readback, unknown command); selector/dashboard/streams exact.
    import base64
    assert mg.selector("42-1", 0, "all", "runner-0-surface") == (
        '{job="mutmut-parallel",attempt="mutmut-parallel",run="42-1",'
        'group="0",shard="all",source="runner-0-surface"}')
    assert mg.dashboard_sources(0) == []
    assert mg.dashboard_sources(1) == [
        {"name": "runner-0-surface", "plantable": False},
        {"name": "runner-0-deep", "plantable": False}]
    # deep uncapped (#286 no line loss), empty shards omitted
    s = mg.streams_for(run="7", group=2, shards=[3, 4], surface=[],
                       deep={3: [f"m{i}" for i in range(250)], 4: []})
    assert len(s) == 1 and len(s[0]["values"]) == 250, s
    assert s[0]["values"][0][1] == "m0" and s[0]["values"][-1][1] == "m249"
    assert s[0]["stream"] == {"job": "mutmut-parallel",
                              "attempt": "mutmut-parallel", "run": "7",
                              "group": "2", "shard": "3",
                              "source": "runner-2-deep"}, s[0]["stream"]
    assert mg.push_streams([], "") == 0  # nothing to ship is not a reject
    for fn, want in (
            (lambda: mg.push_streams(s, ""), "mutmut-grafana-token-missing"),
            (lambda: mg.query_count("7", 2, 3, "runner-2-deep", ""),
             "mutmut-grafana-read-token-missing"),
            (lambda: mg.main(["x", "bogus"]),
             "mutmut-grafana-unknown-command"),
            (lambda: mg.main(["x"]), "mutmut-grafana-unknown-command")):
        try:
            fn(); raise AssertionError(want)
        except SystemExit as e:
            assert want in str(e), (want, e)
    # credential value in a shipped line refuses before any push
    try:
        mg.push_streams(mg.streams_for("7", 0, [], ["leak tok123"], {}),
                        "tok123")
        raise AssertionError("credential line shipped")
    except SystemExit as e:
        assert "credential-in-line" in str(e), e
    # auth header exact: pinned Grafana user id, basic scheme
    user = mg.log_agent.GRAFANA_HOME["user_id"]
    assert mg._auth("tok") == "Basic " + base64.b64encode(
        f"{user}:tok".encode()).decode()
    # tail_new: missing file empty, shrunk file restarts from zero
    with tempfile.TemporaryDirectory() as td:
        f = os.path.join(td, "out"); st = os.path.join(td, "state.json")
        assert mg.tail_new(f, st) == []
        open(f, "w").write("one\ntwo\n")
        assert mg.tail_new(f, st) == ["one", "two"]
        open(f, "w").write("new\n")
        assert mg.tail_new(f, st) == ["new"]
    # HTTP + readback failures reject by name through main()
    class Resp:
        def __init__(self, status=204, payload=None):
            self.status = status
            self._payload = payload or {"data": {"result": []}}
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self): return json.dumps(self._payload).encode()
    orig_urlopen = mg.urllib.request.urlopen
    orig_sleep = mg.time.sleep
    orig_ensure = mg.log_agent.ensure_attempt_folder
    saved_env = {k: os.environ.get(k) for k in (
        "GROUP", "SHARDS", "RUNNERS", "GITHUB_RUN_ID",
        "LOKI_WRITE_TOKEN", "LOKI_READ_TOKEN", "GRAFANA_FOLDER_TOKEN",
        "MUTMUT_GRAFANA_TMP")}
    try:
        mg.urllib.request.urlopen = lambda req, timeout=0: Resp(500)
        try:
            mg.push_streams(s, "tok"); raise AssertionError("http 500 ok")
        except SystemExit as e:
            assert "REJECT mutmut-grafana-push http=500" in str(e), e
        # prove with empty surface+deep rejects empty-stream
        mg.urllib.request.urlopen = lambda req, timeout=0: Resp(200)
        os.environ.update(GROUP="0", SHARDS="0", LOKI_READ_TOKEN="rtok")
        try:
            mg.main(["x", "prove"]); raise AssertionError("empty prove ok")
        except SystemExit as e:
            assert "mutmut-grafana-prove empty-stream" in str(e), e
        # ensure whose marker never reads back rejects readback-missing
        mg.log_agent.ensure_attempt_folder = lambda *a: "mutmut-parallel"
        mg.time.sleep = lambda s: None
        os.environ.update(RUNNERS="1", GITHUB_RUN_ID="42",
                          LOKI_WRITE_TOKEN="wtok", LOKI_READ_TOKEN="rtok",
                          GRAFANA_FOLDER_TOKEN="ftok")
        try:
            mg.main(["x", "ensure"]); raise AssertionError("no readback ok")
        except SystemExit as e:
            assert "mutmut-grafana-prove readback-missing" in str(e), e
        # ship with lines but no write token rejects token-missing
        ship_td = tempfile.mkdtemp()
        os.environ["MUTMUT_GRAFANA_TMP"] = ship_td
        os.makedirs(os.path.join(ship_td, "s0"))
        open(os.path.join(ship_td, "progress.md"), "w").write(
            "surface line\n")
        open(os.path.join(ship_td, "s0", "out"), "w").write("deep0\n")
        os.environ.update(GROUP="0", SHARDS="0", LOKI_WRITE_TOKEN="")
        try:
            mg.main(["x", "ship"]); raise AssertionError("tokenless ship ok")
        except SystemExit as e:
            assert "mutmut-grafana-token-missing" in str(e), e
    finally:
        mg.urllib.request.urlopen = orig_urlopen
        mg.time.sleep = orig_sleep
        mg.log_agent.ensure_attempt_folder = orig_ensure
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# [utest->req~req-062~1]
def test_mutmut219_grafana_exact():
    # #219 exact: stream timestamps/order, push/query request shape,
    # env parsing, tail cap and main prints pinned value by value.
    import base64, contextlib, io, urllib.parse
    assert mg.ATTEMPT == "mutmut-parallel"
    src = open(os.path.abspath(__file__)).read()
    needle = '"/tmp' + '/s'
    assert needle not in src and '"/tmp' + '/progress' not in src, \
        "fixture writes live shard paths (#239)"
    assert mg.dashboard_sources(3) == [
        {"name": f"runner-{i}-{kind}", "plantable": False}
        for i in range(3) for kind in ("surface", "deep")]
    orig_ns = mg.time.time_ns
    mg.time.time_ns = lambda: 1_000_000_000
    try:
        streams = mg.streams_for("42-1", 1, [8], ["s1", "s2"],
                                 {8: ["d1"]})
    finally:
        mg.time.time_ns = orig_ns
    assert streams == [
        {"stream": {"job": "mutmut-parallel",
                    "attempt": "mutmut-parallel", "run": "42-1",
                    "group": "1", "shard": "all",
                    "source": "runner-1-surface"},
         "values": [["1000000000", "s1"], ["1000000001", "s2"]]},
        {"stream": {"job": "mutmut-parallel",
                    "attempt": "mutmut-parallel", "run": "42-1",
                    "group": "1", "shard": "8",
                    "source": "runner-1-deep"},
         "values": [["1000000002", "d1"]]}], streams
    # push request exact shape
    seen = {}
    class Resp:
        status = 204
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self): return b""
    orig_urlopen = mg.urllib.request.urlopen
    def capture(req, timeout=0):
        seen["url"] = req.full_url
        seen["method"] = req.get_method()
        seen["timeout"] = timeout
        seen["headers"] = {k.lower(): v for k, v in req.header_items()}
        seen.setdefault("bodies", []).append(json.loads(req.data))
        return Resp()
    mg.urllib.request.urlopen = capture
    try:
        assert mg.push_streams(streams, "tok") == 3
    finally:
        mg.urllib.request.urlopen = orig_urlopen
    user = mg.log_agent.GRAFANA_HOME["user_id"]
    assert seen["url"] == ("https://logs-prod-039.grafana.net"
                           "/loki/api/v1/push"), seen
    assert seen["method"] == "POST" and seen["timeout"] == 30, seen
    assert seen["headers"]["authorization"] == "Basic " + \
        base64.b64encode(f"{user}:tok".encode()).decode(), seen
    assert seen["headers"]["content-type"] == "application/json", seen
    # #374: chunk requests are concurrent, arrival order is not
    # pinned; each body shape is exact
    assert sorted(seen["bodies"],
                  key=lambda b: b["streams"][0]["stream"]["source"]) == \
        [{"streams": [streams[1]]}, {"streams": [streams[0]]}], seen

    # push chunking: Loki 400 on the 1421-line ship (run 51754837992
    # group 0) must not recur; #374 requests bounded by 1000 values
    # and 262144 bytes, lines capped: 4000-char lines pack 64/request
    chunk_reqs = []
    mg.urllib.request.urlopen = lambda req, timeout=0: (
        chunk_reqs.append(json.loads(req.data)), Resp())[1]
    try:
        big = [{"stream": {"job": "mutmut-parallel"},
                "values": [[str(i), "x" * 5000] for i in range(250)]}]
        assert mg.push_streams(big, "tok") == 250
    finally:
        mg.urllib.request.urlopen = orig_urlopen
    assert sorted(len(r["streams"][0]["values"])
                  for r in chunk_reqs) == [58, 64, 64, 64], chunk_reqs
    assert all(len(v[1]) == 4000 for r in chunk_reqs
               for v in r["streams"][0]["values"])
    # query request exact params and count across result series
    payload = {"data": {"result": [{"values": [["1", "a"], ["2", "b"]]},
                                   {"values": [["3", "c"]]}]}}
    class QResp:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self): return json.dumps(payload).encode()
    orig_time = mg.time.time_ns
    mg.time.time_ns = lambda: 1_700_000_000_000_000_000
    mg.urllib.request.urlopen = lambda req, timeout=0: (
        seen.update(url=req.full_url, timeout=timeout), QResp())[1]
    try:
        assert mg.query_count("42-1", 1, 8, "runner-1-deep",
                              "rtok") == 3
    finally:
        mg.urllib.request.urlopen = orig_urlopen
        mg.time.time_ns = orig_time
    parts = urllib.parse.urlparse(seen["url"])
    params = urllib.parse.parse_qs(parts.query)
    assert parts.scheme == "https" and \
        parts.netloc == "logs-prod-039.grafana.net", seen
    assert parts.path == "/loki/api/v1/query_range", seen
    assert params["query"] == [mg.selector("42-1", 1, 8,
                                           "runner-1-deep")], params
    assert params["start"] == [str(1_700_000_000_000_000_000
                                   - 30 * 60 * 10 ** 9)]
    assert params["end"] == ["1700000000000000000"]
    assert params["limit"] == ["5"] and seen["timeout"] == 30, seen
    assert params["direction"] == ["backward"], params
    # env parsing exact
    saved = {k: os.environ.get(k) for k in ("X219", "SHARDS")}
    try:
        os.environ["X219"] = "7"
        assert mg._env_int("X219") == 7
        os.environ["X219"] = "-3"
        assert mg._env_int("X219") == -3
        for bad, want in ((None, "REJECT mutmut-grafana-env-missing "
                                 "env=X219"),
                          ("", "REJECT mutmut-grafana-env-missing "
                               "env=X219"),
                          ("1.5", "REJECT mutmut-grafana-env-invalid "
                                  "env=X219")):
            if bad is None:
                os.environ.pop("X219", None)
            else:
                os.environ["X219"] = bad
            try:
                mg._env_int("X219"); raise AssertionError(bad)
            except SystemExit as e:
                assert str(e) == want, (bad, e)
        os.environ["SHARDS"] = "0 8 31"
        assert mg._env_shards() == [0, 8, 31]
        os.environ["SHARDS"] = "5"
        assert mg._env_shards() == [5]
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    # tail exact: 250 new lines all ship (#286 no cap)
    with tempfile.TemporaryDirectory() as td:
        f = os.path.join(td, "out"); st = os.path.join(td, "state")
        open(f, "w").write(chr(10).join(f"line{i}" for i in range(250))
                           + chr(10))
        assert mg.tail_new(f, st) == [f"line{i}" for i in range(250)]
        assert mg.tail_new(f, st) == []
        # corrupt state restarts from zero
        open(st, "w").write("not json")
        assert mg.tail_new(f, st) == [f"line{i}" for i in range(250)]

    # main ensure/ship/prove prints exact, faked HTTP + folder
    saved_env = {k: os.environ.get(k) for k in (
        "RUNNERS", "GROUP", "SHARDS", "GITHUB_RUN_ID",
        "GITHUB_RUN_ATTEMPT", "LOKI_WRITE_TOKEN", "LOKI_READ_TOKEN",
        "GRAFANA_FOLDER_TOKEN", "MUTMUT_GRAFANA_TMP")}
    orig_ensure = mg.log_agent.ensure_attempt_folder
    orig_sleep = mg.time.sleep
    # stateful fake: query readback returns only lines actually
    # pushed under that exact selector; requests captured + asserted
    shipped = {}
    requests_seen = []
    class MResp:
        def __init__(self, payload=None):
            self.status = 204
            self._payload = payload
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self):
            return json.dumps(self._payload or {}).encode()
    def fake_loki(req, timeout=0):
        requests_seen.append((req.get_method(), req.full_url))
        if req.get_method() == "POST":
            for stream in json.loads(req.data)["streams"]:
                labels = stream["stream"]
                key = mg.selector(labels["run"], labels["group"],
                                  labels["shard"], labels["source"])
                shipped.setdefault(key, []).extend(
                    v[1] for v in stream["values"])
            return MResp()
        params = urllib.parse.parse_qs(
            urllib.parse.urlparse(req.full_url).query)
        lines = shipped.get(params["query"][0], [])
        # prove counts surface/deep shipped by ship; ensure marker
        # was pushed by ensure itself under runner-0-surface
        return MResp({"data": {"result": [
            {"values": [[str(i), line] for i, line in
                        enumerate(lines)]}]}})
    try:
        mg.urllib.request.urlopen = fake_loki
        mg.log_agent.ensure_attempt_folder = lambda *a: "mutmut-parallel"
        mg.time.sleep = lambda s: None
        os.environ.update(RUNNERS="2", GROUP="1", SHARDS="8",
                          GITHUB_RUN_ID="42", GITHUB_RUN_ATTEMPT="1",
                          LOKI_WRITE_TOKEN="wt", LOKI_READ_TOKEN="rt",
                          GRAFANA_FOLDER_TOKEN="ft")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert mg.main(["x", "ensure"]) == 0
        assert buf.getvalue() == (
            "GRAFANA-LINK folder=mutmut-parallel "
            "dashboard=mutmut-parallel runners=2 sources=4\n"
            "GRAFANA-PROVE run=42-1 lines=1 selector="
            + mg.selector("42-1", 0, "all", "runner-0-surface") + "\n"
            "GRAFANA-PROVE run=42-1 lines=1 selector="
            + mg.selector("42-1", 1, "all", "runner-1-surface")
            + "\n"), buf.getvalue()
        ship_td = tempfile.mkdtemp()
        os.environ["MUTMUT_GRAFANA_TMP"] = ship_td
        os.makedirs(os.path.join(ship_td, "s8"))
        open(os.path.join(ship_td, "progress.md"), "w").write(
            "surface-219\n")
        open(os.path.join(ship_td, "s8", "out"), "w").write(
            "deep-219\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert mg.main(["x", "ship"]) == 0
        assert buf.getvalue() == ("GRAFANA-SHIP group=1 lines=2 "
            "backlog_bytes=0\n"), \
            buf.getvalue()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert mg.main(["x", "prove"]) == 0
        assert buf.getvalue() == \
            "GRAFANA-PROVE group=1 surface=2 deep=1 shards=8:1\n", \
            buf.getvalue()
        assert shipped[mg.selector("42-1", 1, "all",
                                   "runner-1-surface")] == \
            ["grafana-link run=42-1", "surface-219"], shipped
        assert shipped[mg.selector("42-1", 1, "8",
                                   "runner-1-deep")] == \
            ["deep-219"], shipped
        assert [m for m, _u in requests_seen] == \
            ["POST", "POST", "GET", "GET",
             "POST", "POST", "GET", "GET"], requests_seen
    finally:
        mg.urllib.request.urlopen = orig_urlopen
        mg.log_agent.ensure_attempt_folder = orig_ensure
        mg.time.sleep = orig_sleep
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

# [utest->req~req-062~1]
def test_mutmut219_survivors_grafana_exact():
    # req-062
    import subprocess
    def cli(args, env):
        e = dict(os.environ); e.update(env)
        for k in list(e):
            if env.get(k) is None:
                e.pop(k, None)
        p = subprocess.run([sys.executable, "tools/mutmut_grafana.py",
                            *args], capture_output=True, text=True, env=e)
        return p.returncode, p.stdout, p.stderr
    rc, out, err = cli([], {})
    assert rc == 1 and "REJECT mutmut-grafana-unknown-command" in err, err
    rc, out, err = cli(["ship"], {"GROUP": None, "SHARDS": "0"})
    assert "REJECT mutmut-grafana-env-missing env=GROUP" in err, err
    rc, out, err = cli(["ship"], {"GROUP": "0", "SHARDS": None})
    assert "REJECT mutmut-grafana-env-missing env=SHARDS" in err, err
    rc, out, err = cli(["ship"], {"GROUP": "0", "SHARDS": "x"})
    assert "REJECT mutmut-grafana-env-invalid env=SHARDS" in err, err
    # tail_new invalid utf8 replaced, CR split
    with tempfile.TemporaryDirectory() as td:
        f = os.path.join(td, "out"); st = os.path.join(td, "st")
        open(f, "wb").write(b"a\xffb\rc\n")
        assert mg.tail_new(f, st) == ["a\ufffdb", "c"]
    # push/query token missing exact
    for fn, want in ((lambda: mg.push_streams(
                          [{"stream": {}, "values": [["1", "x"]]}], ""),
                      "REJECT mutmut-grafana-token-missing"),
                     (lambda: mg.query_count("r", 0, "all", "s", ""),
                      "REJECT mutmut-grafana-read-token-missing")):
        try:
            fn()
        except SystemExit as e:
            assert str(e) == want, e
        else:
            raise AssertionError("no reject")

# [utest->req~req-062~1]
def test_mutmut207_grafana_exact():
    # #207 run 51786126378 grafana survivors exact
    import contextlib, io, subprocess
    # 5443 push http reject text; 5469 query Authorization header
    class Resp:
        def __init__(self, status=204, payload=None):
            self.status = status; self._p = payload
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self): return json.dumps(self._p or {}).encode()
    orig_urlopen = mg.urllib.request.urlopen
    mg.urllib.request.urlopen = lambda req, timeout=0: Resp(500)
    try:
        mg.push_streams([{"stream": {}, "values": [["1", "x"]]}], "tok")
        raise AssertionError("push 500 accepted")
    except SystemExit as e:
        assert str(e) == "REJECT mutmut-grafana-push http=500", e
    seen = {}
    def capture(req, timeout=0):
        seen["headers"] = {k.lower(): v for k, v in req.header_items()}
        return Resp(200, {"data": {"result": []}})
    mg.urllib.request.urlopen = capture
    try:
        assert mg.query_count("42-1", 0, "all", "s", "rtok") == 0
    finally:
        mg.urllib.request.urlopen = orig_urlopen
    import base64
    user = mg.log_agent.GRAFANA_HOME["user_id"]
    assert seen["headers"] == {"authorization": "Basic " + base64.b64encode(
        f"{user}:rtok".encode()).decode()}, seen
    # main() fakes: exact env defaults, retry counts, sleeps, texts
    saved_env = dict(os.environ)
    orig = {k: getattr(mg, k) for k in
            ("push_streams", "query_count", "tail_new", "tail_peek",
             "tail_commit", "surface_peek", "surface_commit")}
    orig_ensure = mg.log_agent.ensure_attempt_folder
    orig_sleep = mg.time.sleep
    def reset_env(**kw):
        for k in ("RUNNERS", "GROUP", "SHARDS", "GITHUB_RUN_ID",
                  "GITHUB_RUN_ATTEMPT", "LOKI_WRITE_TOKEN",
                  "LOKI_READ_TOKEN", "GRAFANA_URL",
                  "GRAFANA_FOLDER_TOKEN", "MUTMUT_GRAFANA_TMP"):
            os.environ.pop(k, None)
        os.environ.update(kw)
    try:
        # ensure: defaults run=local-1, url/token env honoured, one
        # ensure call, marker line + tokens exact
        calls = {"ensure": [], "push": [], "query": [], "sleep": []}
        mg.log_agent.ensure_attempt_folder = lambda *a: (
            calls["ensure"].append(a), "dash207")[1]
        mg.push_streams = lambda s, t: (
            calls["push"].append((s, t)), 1)[1]
        mg.query_count = lambda *a: (calls["query"].append(a), 1)[1]
        mg.time.sleep = lambda s: calls["sleep"].append(s)
        reset_env(RUNNERS="2", GRAFANA_URL="https://example.invalid",
                  GRAFANA_FOLDER_TOKEN="ftok",
                  LOKI_WRITE_TOKEN="wtok", LOKI_READ_TOKEN="rtok")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert mg.main(["x", "ensure"]) == 0
        assert calls["ensure"] == [(
            "https://example.invalid", "ftok", "mutmut-parallel",
            mg.dashboard_sources(2),
            mg.log_agent.GRAFANA_HOME["datasource_uid"])], calls
        assert calls["push"][0][1] == "wtok"
        assert calls["push"][0][0][0]["values"][0][1] == \
            "grafana-link run=local-1", calls
        assert calls["query"] == [("local-1", 0, "all",
                                   "runner-0-surface", "rtok"),
                                  ("local-1", 1, "all",
                                   "runner-1-surface", "rtok")], calls
        assert "GRAFANA-PROVE run=local-1 lines=1" in buf.getvalue()
        # env run/attempt honoured exact
        calls["push"].clear(); calls["query"].clear()
        reset_env(RUNNERS="1", GITHUB_RUN_ID="99",
                  GITHUB_RUN_ATTEMPT="3", LOKI_WRITE_TOKEN="w",
                  LOKI_READ_TOKEN="r")
        with contextlib.redirect_stdout(io.StringIO()):
            assert mg.main(["x", "ensure"]) == 0
        assert calls["push"][0][0][0]["values"][0][1] == \
            "grafana-link run=99-3", calls
        assert calls["ensure"][-1][0] == \
            mg.log_agent.GRAFANA_STACK_URL, calls
        assert calls["ensure"][-1][1] == "", calls
        # folder-duplicate retry: 4 attempts exact, 5th never happens
        n = {"ensure": 0}
        def dup(*a):
            n["ensure"] += 1
            raise RuntimeError("REJECT folder-duplicate count=0")
        mg.log_agent.ensure_attempt_folder = dup
        mg.time.sleep = lambda s: calls["sleep"].append(s)
        calls["sleep"].clear()
        reset_env(RUNNERS="1", LOKI_WRITE_TOKEN="w",
                  LOKI_READ_TOKEN="r")
        try:
            mg.main(["x", "ensure"]); raise AssertionError("dup accepted")
        except SystemExit as e:
            assert "folder-duplicate" in str(e), e
        assert n["ensure"] == 4, n
        assert calls["sleep"] == [15, 15, 15], calls
        # readback never lands: 7 queries, 6 sleeps of 5, exact reject
        mg.log_agent.ensure_attempt_folder = lambda *a: "dash207"
        mg.query_count = lambda *a: 0
        calls["sleep"].clear()
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                mg.main(["x", "ensure"])
            raise AssertionError("readback accepted")
        except SystemExit as e:
            assert str(e) == \
                "REJECT mutmut-grafana-prove readback-missing", e
        assert calls["sleep"] == [5] * 7, calls
        # token defaults "" exact (missing-token rejects downstream)
        mg.push_streams = orig["push_streams"]
        mg.query_count = orig["query_count"]
        reset_env(RUNNERS="1")
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                mg.main(["x", "ensure"])
            raise AssertionError("missing write token accepted")
        except SystemExit as e:
            assert str(e) == "REJECT mutmut-grafana-token-missing", e
        reset_env(RUNNERS="1", LOKI_WRITE_TOKEN="w")
        mg.push_streams = lambda s, t: 1
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                mg.main(["x", "ensure"])
            raise AssertionError("missing read token accepted")
        except SystemExit as e:
            assert str(e) == \
                "REJECT mutmut-grafana-read-token-missing", e
        # ship: default base /tmp + state filenames exact via peek,
        # commits only after push (#286)
        tail_calls, commit_calls = [], []
        mg.surface_peek = lambda p, s: (
            tail_calls.append((p, s)), (["x"], "digest"))[1]
        mg.tail_peek = lambda p, s, max_bytes=None: (
            tail_calls.append((p, s, max_bytes)), (["x"], 7))[1]
        mg.surface_commit = lambda s, p, d: commit_calls.append((s, p, d))
        mg.tail_commit = lambda s, p, o: commit_calls.append((s, p, o))
        pushed = []
        mg.push_streams = lambda s, t: (pushed.append((s, t)), 2)[1]
        reset_env(GROUP="1", SHARDS="8 9", LOKI_WRITE_TOKEN="w")
        with contextlib.redirect_stdout(io.StringIO()):
            assert mg.main(["x", "ship"]) == 0
        tmp207 = "/" + "tmp"
        assert tail_calls == [
            (tmp207 + "/progress.md", tmp207 + "/grafana-surface.state"),
            (tmp207 + "/s8/out", tmp207 + "/grafana-deep-8.state",
             524288),
            (tmp207 + "/s9/out", tmp207 + "/grafana-deep-9.state",
             524288)], \
            tail_calls
        assert commit_calls == [
            (tmp207 + "/grafana-surface.state",
             tmp207 + "/progress.md", "digest"),
            (tmp207 + "/grafana-deep-8.state",
             tmp207 + "/s8/out", 7),
            (tmp207 + "/grafana-deep-9.state",
             tmp207 + "/s9/out", 7)], commit_calls
        assert pushed[0][1] == "w"
        for k in ("tail_peek", "tail_commit", "surface_peek",
                  "surface_commit"):
            setattr(mg, k, orig[k])
        ship_td2 = tempfile.mkdtemp()
        os.makedirs(os.path.join(ship_td2, "s8"))
        open(os.path.join(ship_td2, "progress.md"), "w").write("s\n")
        open(os.path.join(ship_td2, "s8", "out"), "w").write("d\n")
        reset_env(GROUP="1", SHARDS="8",
                  MUTMUT_GRAFANA_TMP=ship_td2)
        mg.push_streams = orig["push_streams"]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                mg.main(["x", "ship"])
            raise AssertionError("ship missing token accepted")
        except SystemExit as e:
            assert str(e) == "REJECT mutmut-grafana-token-missing", e
        # prove: either side empty rejects exact; token default ""
        for surface, deep, want in (
                (1, 0, "REJECT mutmut-grafana-prove empty-stream shard=8"),
                (0, 1, "REJECT mutmut-grafana-prove empty-stream"),
                (0, 0, "REJECT mutmut-grafana-prove empty-stream")):
            mg.query_count = lambda *a, s=surface, d=deep: \
                s if a[3].endswith("surface") else d
            reset_env(GROUP="1", SHARDS="8", LOKI_READ_TOKEN="r")
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    mg.main(["x", "prove"])
                raise AssertionError((surface, deep))
            except SystemExit as e:
                assert str(e) == want, e
        mg.query_count = orig["query_count"]
        reset_env(GROUP="1", SHARDS="8")
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                mg.main(["x", "prove"])
            raise AssertionError("prove missing token accepted")
        except SystemExit as e:
            assert str(e) == \
                "REJECT mutmut-grafana-read-token-missing", e
        # unknown / missing command + SHARDS env texts exact
        for argv, env, want in (
                (["x"], {}, "REJECT mutmut-grafana-unknown-command"),
                (["x", "bogus"], {},
                 "REJECT mutmut-grafana-unknown-command"),
                (["x", "ship"], {"GROUP": "0"},
                 "REJECT mutmut-grafana-env-missing env=SHARDS"),
                (["x", "ship"], {"GROUP": "0", "SHARDS": "x"},
                 "REJECT mutmut-grafana-env-invalid env=SHARDS")):
            reset_env(**env)
            try:
                mg.main(argv); raise AssertionError(argv)
            except SystemExit as e:
                assert str(e) == want, (argv, e)
    finally:
        for k, v in orig.items():
            setattr(mg, k, v)
        mg.log_agent.ensure_attempt_folder = orig_ensure
        mg.time.sleep = orig_sleep
        os.environ.clear(); os.environ.update(saved_env)
    # 5355: clean/ inserted at sys.path[0] wins over a foreign
    # log_agent earlier on PYTHONPATH
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "log_agent.py"), "w").write(
            "raise RuntimeError('foreign log_agent')\n")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        p = subprocess.run(
            [sys.executable, "-c",
             f"import sys; sys.path.insert(0, {td!r});"
             "sys.path.append('tools');"
             "import mutmut_grafana; print(mutmut_grafana.ATTEMPT)"],
            capture_output=True, text=True, env=env, cwd=root)
        assert (p.returncode, p.stdout) == (0, "mutmut-parallel\n"), \
            (p.stdout, p.stderr)


# [utest->req~req-062~1]
def test_mutmut_shipper_bounded_async_delta():
    # #374: one ship must drain a backlog inside the 60s cadence:
    # larger byte/value-bounded chunks sent with bounded concurrency
    # (not 100-value sequential round-trips at ~100 lines/s), a
    # bounded delta per shard per ship committing exactly the
    # shipped prefix, and a total push deadline rejecting by name.
    import threading, time as _time
    class Resp:
        status = 204
        def __enter__(self): return self
        def __exit__(self, *a): pass
    orig_urlopen = mg.urllib.request.urlopen
    saved_env = {k: os.environ.get(k) for k in (
        "GROUP", "SHARDS", "LOKI_WRITE_TOKEN", "MUTMUT_GRAFANA_TMP",
        "MUTMUT_GRAFANA_PUSH_TIMEOUT_S")}
    lock = threading.Lock()
    seen = {"bodies": [], "cur": 0, "max_cur": 0}
    def fake_factory(delay=0.0, fail=False):
        def fake(req, timeout=0):
            with lock:
                seen["cur"] += 1
                seen["max_cur"] = max(seen["max_cur"], seen["cur"])
                seen["bodies"].append(req.data)
            try:
                if delay:
                    # Event.wait, not time.sleep: an earlier test
                    # monkeypatches time.sleep process-wide
                    threading.Event().wait(delay)
                if fail:
                    raise mg.urllib.error.HTTPError(
                        req.full_url, 500, "boom", None, None)
                return Resp()
            finally:
                with lock:
                    seen["cur"] -= 1
        return fake
    def shipped_lines():
        # concurrent chunks may arrive out of order; Loki orders by
        # entry timestamp, so sort by ts like a query would
        out = []
        for body in seen["bodies"]:
            for s in json.loads(body)["streams"]:
                out += [(int(v[0]), s["stream"].get("source"), v[1])
                        for v in s["values"]]
        return [(src, line) for _ts, src, line in sorted(out)]
    try:
        # throughput: 4000 short lines, 0.2s per request. Sequential
        # 100-value chunks = 40 requests / 8s; bounded async larger
        # chunks must land in a few requests, concurrently, fast.
        seen.update(bodies=[], cur=0, max_cur=0)
        mg.urllib.request.urlopen = fake_factory(delay=0.2)
        streams = mg.streams_for("7", 0, [0], [],
                                 {0: [f"line-{i}" for i in range(4000)]})
        start = _time.monotonic()
        assert mg.push_streams(streams, "tok") == 4000
        wall = _time.monotonic() - start
        assert len(seen["bodies"]) <= 8, len(seen["bodies"])
        assert wall < 2.0, wall
        assert 2 <= seen["max_cur"] <= 4, seen["max_cur"]
        got = [line for _src, line in shipped_lines()]
        assert sorted(got) == sorted(f"line-{i}" for i in range(4000))
        for body in seen["bodies"]:
            assert len(body) <= 262144, len(body)
            for s in json.loads(body)["streams"]:
                assert len(s["values"]) <= 1000
        # byte bound: long lines split by bytes, not only by count,
        # every request body bounded, no line lost or duplicated
        seen.update(bodies=[], cur=0, max_cur=0)
        mg.urllib.request.urlopen = fake_factory()
        big = [{"stream": {"job": "mutmut-parallel", "source": "deep"},
                "values": [[str(i), "x" * 4000] for i in range(300)]}]
        assert mg.push_streams(big, "tok") == 300
        assert len(seen["bodies"]) >= 5, len(seen["bodies"])
        assert all(len(b) <= 262144 for b in seen["bodies"])
        assert sum(len(s["values"]) for b in seen["bodies"]
                   for s in json.loads(b)["streams"]) == 300
        # deadline: slow Loki rejects by name inside the bound
        # instead of stretching the ship past cadence (#361/#374)
        seen.update(bodies=[], cur=0, max_cur=0)
        mg.urllib.request.urlopen = fake_factory(delay=2.0)
        start = _time.monotonic()
        try:
            mg.push_streams(streams, "tok", deadline_s=0.3)
            raise AssertionError("deadline accepted")
        except SystemExit as e:
            assert "REJECT mutmut-grafana-push-timeout" in str(e), e
        assert _time.monotonic() - start < 1.5
        # invalid deadline env rejects by name, never a traceback
        os.environ["MUTMUT_GRAFANA_PUSH_TIMEOUT_S"] = "abc"
        try:
            mg.push_streams(streams, "tok")
            raise AssertionError("invalid deadline env accepted")
        except SystemExit as e:
            assert "REJECT mutmut-grafana-env-invalid" in str(e), e
            assert "env=MUTMUT_GRAFANA_PUSH_TIMEOUT_S" in str(e), e
        os.environ.pop("MUTMUT_GRAFANA_PUSH_TIMEOUT_S", None)
        # failure among concurrent chunks rejects by name
        seen.update(bodies=[], cur=0, max_cur=0)
        mg.urllib.request.urlopen = fake_factory(delay=0.05, fail=True)
        try:
            mg.push_streams(streams, "tok")
            raise AssertionError("http 500 accepted")
        except SystemExit as e:
            assert "REJECT mutmut-grafana-push http=500" in str(e), e
        # bounded delta unit: peek/commit drains exactly, prefix by
        # prefix, no loss, no re-send; a line longer than the budget
        # ships as bounded segments instead of one unbounded read
        with tempfile.TemporaryDirectory() as td:
            f = os.path.join(td, "out"); st = os.path.join(td, "st")
            want = [f"{i:04d}" + "y" * 96 for i in range(100)]
            open(f, "w").write("\n".join(want) + "\n")
            got = []
            for _ in range(20):
                lines, offset = mg.tail_peek(f, st, max_bytes=1000)
                if not lines:
                    break
                assert sum(len(l) + 1 for l in lines) <= 1000, lines
                got += lines
                mg.tail_commit(st, f, offset)
            assert got == want, (len(got), len(want))
            open(f, "w").write("z" * 5000 + "\nnext\n")
            os.remove(st)
            got = []
            for _ in range(20):
                lines, offset = mg.tail_peek(f, st, max_bytes=1000)
                if not lines:
                    break
                assert all(len(l) <= 1000 for l in lines)
                got += lines
                mg.tail_commit(st, f, offset)
            assert "".join(got[:-1]) == "z" * 5000 and got[-1] == "next", got
        # bounded delta at ship level: 1.2MiB shard backlog ships a
        # bounded prefix per cycle, surface first, drains exactly
        # over cycles with no duplicates
        seen.update(bodies=[], cur=0, max_cur=0)
        mg.urllib.request.urlopen = fake_factory()
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "s0"))
            want = [f"deep-{i:05d}-" + "d" * 190 for i in range(6000)]
            open(os.path.join(td, "s0", "out"), "w").write(
                "\n".join(want) + "\n")
            open(os.path.join(td, "progress.md"), "w").write("surface-374\n")
            os.environ.update(GROUP="0", SHARDS="0",
                              LOKI_WRITE_TOKEN="w",
                              MUTMUT_GRAFANA_TMP=td)
            first = None
            for cycle in range(6):
                before = len(seen["bodies"])
                assert mg.main(["x", "ship"]) == 0
                if cycle == 0:
                    first = shipped_lines()
                    deep_bytes = sum(len(l) + 1 for src, l in first
                                     if src == "runner-0-deep")
                    assert deep_bytes <= 524288, deep_bytes
                    assert first[0] == ("runner-0-surface", "surface-374"), \
                        first[:2]
                if len(seen["bodies"]) == before:
                    break
            got = [l for src, l in shipped_lines()
                   if src == "runner-0-deep"]
            assert got == want, (len(got), len(want))
            surface = [l for src, l in shipped_lines()
                       if src == "runner-0-surface"]
            assert surface == ["surface-374"], surface
    finally:
        mg.urllib.request.urlopen = orig_urlopen
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("mutmut-shipper bounded-async-delta tests PASS")


if __name__ == "__main__":
    test_mutmut_grafana()
    test_cli_missing_env_named_reject_217()
    test_mutmut_grafana_rejects_224()
    test_mutmut219_grafana_exact(); test_mutmut219_survivors_grafana_exact(); test_mutmut207_grafana_exact()
    test_mutmut_shipper_bounded_async_delta()
