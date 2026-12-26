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
    # #374: streams packed into one bounded request, surface first
    assert seen["bodies"] == [{"streams": streams}], seen

    # push chunking: Loki 400 on the 1421-line ship (run 51754837992
    # group 0) must not recur; #374 packed <=1000 values and
    # <=512KiB per request, lines capped (250x4000B => 2 requests)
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
                  for r in chunk_reqs) == [121, 129], chunk_reqs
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
    # default window covers run start, not just last 30m: prove
    # runs at end of a job allowed 350m, and a shard quiet since
    # early in the run must not read as false empty-stream; the
    # selector pins the exact run, so widening cannot borrow
    # another run's lines
    assert params["start"] == [str(1_700_000_000_000_000_000
                                   - 24 * 60 * 60 * 10 ** 9)], \
        f"prove window start={params['start']} misses run start"
    assert params["end"] == ["1700000000000000000"]
    assert params["limit"] == ["5"] and seen["timeout"] == 30, seen
    assert params["direction"] == ["backward"], params
    # fake Loki honouring start/end: only line is from run start,
    # 5h before prove; default query_count must still find it
    run_start = 1_700_000_000_000_000_000 - 5 * 60 * 60 * 10 ** 9
    def windowed(req, timeout=0):
        q = urllib.parse.parse_qs(
            urllib.parse.urlparse(req.full_url).query)
        inside = int(q["start"][0]) <= run_start <= int(q["end"][0])
        body = {"data": {"result": [{"values": [[str(run_start),
                                                 "early"]]}]
                         if inside else []}}
        class WResp:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def read(self): return json.dumps(body).encode()
        return WResp()
    mg.time.time_ns = lambda: 1_700_000_000_000_000_000
    mg.urllib.request.urlopen = windowed
    try:
        assert mg.query_count("42-1", 1, 8, "runner-1-deep",
                              "rtok") == 1, \
            "run-start line outside prove window: false empty-stream"
    finally:
        mg.urllib.request.urlopen = orig_urlopen
        mg.time.time_ns = orig_time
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
        # #390: heartbeat query carries |~ "^heartbeat" filter;
        # fake Loki applies it like the real server
        query = params["query"][0]
        lines = shipped.get(query.split(" |")[0], [])
        if ' |~ "^heartbeat"' in query:
            lines = [ln for ln in lines
                     if ln.startswith("heartbeat")]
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
        # #363: ship stdout carries the named heartbeat verdict
        # (ts varies) before the ship line; lines count it
        out_lines = buf.getvalue().splitlines()
        assert len(out_lines) == 2 and out_lines[0].startswith(
            "heartbeat group=1 verdict=mutmut-heartbeat-start "
            "age_s=0 bound_s=120 ts="), buf.getvalue()
        assert out_lines[1] == ("GRAFANA-SHIP group=1 lines=3 "
            "backlog_bytes=0"), \
            buf.getvalue()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert mg.main(["x", "prove"]) == 0
        assert buf.getvalue() == (
            "GRAFANA-PROVE group=1 surface=3 deep=1 shards=8:1\n"
            "HEARTBEAT-VERDICT group=1 hb_max_gap_s=0 "
            "heartbeats=1 bound_s=300 verdict=pass\n"), \
            buf.getvalue()
        surface_shipped = shipped[mg.selector(
            "42-1", 1, "all", "runner-1-surface")]
        assert surface_shipped[:2] == \
            ["grafana-link run=42-1", "surface-219"], shipped
        assert surface_shipped[2].startswith(
            "heartbeat group=1 verdict=mutmut-heartbeat-start"), \
            surface_shipped
        assert shipped[mg.selector("42-1", 1, "8",
                                   "runner-1-deep")] == \
            ["deep-219"], shipped
        assert [m for m, _u in requests_seen] == \
            ["POST", "GET", "GET",
             "POST", "GET", "GET", "GET"], requests_seen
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
        # #393: isolate under temp base; default /tmp base is the
        # live shipper state on a runner and must never be written
        # by the baseline suite
        tmp207 = tempfile.mkdtemp()
        reset_env(GROUP="1", SHARDS="8 9", LOKI_WRITE_TOKEN="w",
                  MUTMUT_GRAFANA_TMP=tmp207)
        with contextlib.redirect_stdout(io.StringIO()):
            assert mg.main(["x", "ship"]) == 0
        assert tail_calls == [
            (tmp207 + "/progress.md", tmp207 + "/grafana-surface.state"),
            (tmp207 + "/s8/out", tmp207 + "/grafana-deep-8.state",
             262144),
            (tmp207 + "/s9/out", tmp207 + "/grafana-deep-9.state",
             262144)], \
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
                    # monkeypatches time.sleep process-wide; a
                    # request timeout cuts the wait like urllib
                    if timeout and delay > timeout:
                        threading.Event().wait(timeout)
                        raise mg.urllib.error.URLError("timed out")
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
            assert len(body) <= 540000, len(body)
            for s in json.loads(body)["streams"]:
                assert len(s["values"]) <= 1000
        # byte bound: long lines split by bytes, not only by count,
        # every request body bounded, no line lost or duplicated
        seen.update(bodies=[], cur=0, max_cur=0)
        mg.urllib.request.urlopen = fake_factory()
        big = [{"stream": {"job": "mutmut-parallel", "source": "deep"},
                "values": [[str(i), "x" * 4000] for i in range(300)]}]
        assert mg.push_streams(big, "tok") == 300
        assert len(seen["bodies"]) >= 3, len(seen["bodies"])
        assert all(len(b) <= 540000 for b in seen["bodies"])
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
        os.environ["MUTMUT_GRAFANA_PUSH_TIMEOUT_S"] = "inf"
        try:
            mg.push_streams(streams, "tok")
            raise AssertionError("inf deadline env accepted")
        except SystemExit as e:
            assert "REJECT mutmut-grafana-env-invalid" in str(e), e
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
            import contextlib, io
            ship_out = []
            for cycle in range(8):
                before = len(seen["bodies"])
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    assert mg.main(["x", "ship"]) == 0
                ship_out.append(buf.getvalue())
                if cycle == 0:
                    first = shipped_lines()
                    deep_bytes = sum(len(l) + 1 for src, l in first
                                     if src == "runner-0-deep")
                    assert deep_bytes <= 262144, deep_bytes
                    assert first[0] == ("runner-0-surface", "surface-374"), \
                        first[:2]
                if len(seen["bodies"]) == before:
                    break
            assert "backlog_bytes=" in ship_out[0] and \
                not ship_out[0].rstrip().endswith("backlog_bytes=0"), \
                ship_out
            assert ship_out[-1].rstrip().endswith(
                "backlog_bytes=0"), ship_out
            got = [l for src, l in shipped_lines()
                   if src == "runner-0-deep"]
            assert got == want, (len(got), len(want))
            surface = [l for src, l in shipped_lines()
                       if src == "runner-0-surface"]
            assert surface[0] == "surface-374" and all(
                l.startswith("heartbeat group=0")
                for l in surface[1:]), surface
    finally:
        mg.urllib.request.urlopen = orig_urlopen
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("mutmut-shipper bounded-async-delta tests PASS")


# [utest->req~req-062~1]
def test_mutmut_named_silence_verdict():
    # #363 made-to-fail: a blocked watch cycle (slow checkpoint, no
    # ship for 571s -- the run 51863358813 blind age) must yield the
    # named mutmut-heartbeat-stale verdict with group+age+blind
    # interval on the next ship; healthy 60s cadence yields none;
    # every ship carries a heartbeat verdict even with zero new
    # mutant/deep lines and an unchanged progress file.
    import contextlib, io
    # boundary exact: age == bound is ok, bound+1 is stale
    assert "verdict=ok" in mg.heartbeat_verdict(2, 1120.0, 1000.0)
    stale = mg.heartbeat_verdict(2, 1121.0, 1000.0)
    assert "verdict=mutmut-heartbeat-stale" in stale, stale
    assert "group=2" in stale and "age_s=121" in stale, stale
    # raw elapsed judges the bound: 120.9s is stale, not floored ok
    assert "mutmut-heartbeat-stale" in \
        mg.heartbeat_verdict(2, 1120.9, 1000.0)
    saved_env = dict(os.environ)
    orig_push, orig_time = mg.push_streams, mg.time.time
    pushed = []
    clock = {"now": 1700000000.0}
    mg.push_streams = lambda s, t: (
        pushed.extend(l for x in s for _ts, l in x["values"]),
        sum(len(x["values"]) for x in s))[1]
    mg.time.time = lambda: clock["now"]
    try:
        with tempfile.TemporaryDirectory() as td:
            os.environ.update(GROUP="2", SHARDS="16 17",
                              MUTMUT_GRAFANA_TMP=td,
                              LOKI_WRITE_TOKEN="tok")
            os.makedirs(os.path.join(td, "s16"))
            os.makedirs(os.path.join(td, "s17"))
            # zero deep lines, no progress.md: ship still verdicts
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                assert mg.main(["x", "ship"]) == 0
            assert any("heartbeat group=2" in l and
                       "verdict=mutmut-heartbeat-start" in l
                       for l in pushed), pushed
            assert "mutmut-heartbeat-stale" not in buf.getvalue()
            status = open(os.path.join(
                td, "heartbeat.status")).read()
            assert "heartbeat group=2" in status, status
            # healthy cadence: +60s, still zero lines, ok, no stale
            pushed.clear(); clock["now"] += 60
            with contextlib.redirect_stdout(io.StringIO()):
                assert mg.main(["x", "ship"]) == 0
            assert any("verdict=ok" in l and "age_s=60" in l
                       for l in pushed), pushed
            assert not any("mutmut-heartbeat-stale" in l
                           for l in pushed), pushed
            # blocked cycle: checkpoint stalls the loop 571s, no
            # ship happens; the next ship names the blind interval
            pushed.clear(); clock["now"] += 571
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                assert mg.main(["x", "ship"]) == 0
            named = [l for l in pushed
                     if "mutmut-heartbeat-stale" in l]
            assert len(named) == 1, pushed
            assert "group=2" in named[0] and "age_s=571" in named[0]
            import time as _time
            blind_from = _time.strftime(
                "%FT%TZ", _time.gmtime(clock["now"] - 571))
            blind_to = _time.strftime(
                "%FT%TZ", _time.gmtime(clock["now"]))
            assert f"blind_from={blind_from}" in named[0], named
            assert f"blind_to={blind_to}" in named[0], named
            # run record (stdout) and live-comment status carry it
            assert "mutmut-heartbeat-stale" in buf.getvalue()
            status = open(os.path.join(
                td, "heartbeat.status")).read()
            assert "mutmut-heartbeat-stale" in status, status
            # failed push commits nothing: age keeps growing and
            # the retry names the full silence, never smoothed
            def boom(s, t):
                raise SystemExit("REJECT mutmut-grafana-push http=500")
            mg.push_streams = boom
            clock["now"] += 200
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    mg.main(["x", "ship"])
                raise AssertionError("failed ship accepted")
            except SystemExit as e:
                assert "mutmut-grafana-push" in str(e), e
            pushed.clear()
            mg.push_streams = lambda s, t: (
                pushed.extend(l for x in s
                              for _ts, l in x["values"]),
                sum(len(x["values"]) for x in s))[1]
            clock["now"] += 60
            with contextlib.redirect_stdout(io.StringIO()):
                assert mg.main(["x", "ship"]) == 0
            assert any("mutmut-heartbeat-stale" in l and
                       "age_s=260" in l for l in pushed), pushed
    finally:
        mg.push_streams, mg.time.time = orig_push, orig_time
        os.environ.clear(); os.environ.update(saved_env)
    # live comment + terminal record reflect the verdict file
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    wf = open(os.path.join(
        root, ".github/workflows/mutmut-parallel.yml")).read()
    assert wf.count("cat /tmp/heartbeat.status") >= 2, \
        "progress_body + terminal comment must carry the verdict"
    body_fn = wf.split("progress_body() {", 1)[1].split("nap_for()", 1)[0]
    assert "cat /tmp/heartbeat.status" in body_fn, body_fn
    assert "cat /tmp/heartbeat.status" in \
        wf.split("mutmut-parallel group $GROUP", 1)[1][:600]
    print("mutmut named silence verdict tests PASS")


# [utest->req~req-062~1]
def test_mutmut_grafana_heartbeat_and_push_deadline_361():
    # #361: every ship lands a heartbeat surface line even with
    # zero mutant/deep lines and unchanged progress (silence is
    # detectable), and the total push is deadline-bounded by name
    saved_env = dict(os.environ)
    orig_urlopen = mg.urllib.request.urlopen
    pushed = []
    class Resp:
        status = 204
        def __enter__(self): return self
        def __exit__(self, *a): pass
    def fake_open(req, timeout=0):
        pushed.append(json.loads(req.data.decode()))
        return Resp()
    mg.urllib.request.urlopen = fake_open
    try:
        with tempfile.TemporaryDirectory() as td:
            os.environ.update(GROUP="0", SHARDS="0",
                              GITHUB_RUN_ID="361",
                              LOKI_WRITE_TOKEN="tok",
                              MUTMUT_GRAFANA_TMP=td)
            os.makedirs(os.path.join(td, "s0"))
            open(os.path.join(td, "s0", "out"), "w").close()
            # no progress.md at all, zero deep lines: still ships
            assert mg.main(["x", "ship"]) == 0
            lines = [v[1] for c in pushed
                     for st in c["streams"] for v in st["values"]]
            assert len(lines) == 1 and lines[0].startswith(
                "heartbeat group=0 verdict=mutmut-heartbeat-start "
                "age_s=0 bound_s=120 ts="), lines
            assert "deep_lines=0" in lines[0], lines
            # second ship, still zero new lines: heartbeat again
            pushed.clear()
            assert mg.main(["x", "ship"]) == 0
            lines = [v[1] for c in pushed
                     for st in c["streams"] for v in st["values"]]
            assert len(lines) == 1 and \
                lines[0].startswith("heartbeat group=0"), lines
        # heartbeat silence verdict: Loki heartbeat gap >300
        # rejects mutmut-grafana-heartbeat-gap by name
        import io as _io
        class HbResp:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def read(self):
                vals = [["1000000000000000000",
                         "heartbeat group=0"],
                        ["1000000400000000000",
                         "heartbeat group=0"]]
                return json.dumps({"data": {"result": [
                    {"values": vals}]}}).encode()
        mg.urllib.request.urlopen = lambda req, timeout=0: HbResp()
        gap, count = mg.heartbeat_max_gap_s("361-1", 0, "tok")
        assert (gap, count) == (400.0, 2), (gap, count)
        mg.urllib.request.urlopen = fake_open
        # total push deadline: second chunk past deadline rejects
        big = mg.streams_for("7", 0, [0], ["surface"],
                             {0: [f"m{i}" for i in range(2500)]})
        try:
            mg.push_streams(big, "tok", deadline_s=0)
            raise AssertionError("push deadline not enforced")
        except SystemExit as e:
            assert "REJECT mutmut-grafana-push-timeout" in str(e), e
    finally:
        mg.urllib.request.urlopen = orig_urlopen
        os.environ.clear(); os.environ.update(saved_env)


# [utest->req~req-062~1]
# [utest->req~req-062~1]
def test_mutmut_shipper_throughput_374():
    # #374 made-to-fail: bounded delta prefix commit/no-loss,
    # packed chunks (request count drops), bounded concurrency
    # with sleeping fake Loki, deadline reject by name
    import threading, time as _time
    saved_env = dict(os.environ)
    orig_urlopen = mg.urllib.request.urlopen
    calls = {"n": 0, "peak": 0, "cur": 0}
    lock = threading.Lock()
    class Resp:
        status = 204
        def __enter__(self): return self
        def __exit__(self, *a): pass
    def slow_open(req, timeout=0):
        with lock:
            calls["n"] += 1
            calls["cur"] += 1
            calls["peak"] = max(calls["peak"], calls["cur"])
        threading.Event().wait(0.3)
        with lock:
            calls["cur"] -= 1
        return Resp()
    mg.urllib.request.urlopen = slow_open
    try:
        # 2500 deep lines: packed <=1000 values/request => 3
        # requests (100-line chunks would be 25), concurrency
        # bounded at 4 and actually parallel, wall << sequential
        big = mg.streams_for("7", 0, [0], ["surface"],
                             {0: [f"m{i}" for i in range(4500)]})
        t0 = _time.time()
        assert mg.push_streams(big, "tok") == 4501
        elapsed = _time.time() - t0
        assert calls["n"] <= 6, calls
        assert 2 <= calls["peak"] <= 4, calls
        # settrace coverage run inflates wall time;
        # peak concurrency above is the parallelism proof
        assert elapsed < 6.0, elapsed
        # bounded delta: prefix commits, remainder next ship,
        # no loss and no re-send of the committed prefix
        with tempfile.TemporaryDirectory() as td:
            f = os.path.join(td, "out")
            st = os.path.join(td, "state")
            lines = [f"line-{i:04d}-" + "x" * 40
                     for i in range(100)]
            open(f, "w").write("\n".join(lines) + "\n")
            first, off = mg.tail_peek(f, st, max_bytes=1000)
            assert 0 < len(first) < 100, len(first)
            mg.tail_commit(st, f, off)
            second, off2 = mg.tail_peek(f, st, max_bytes=100000)
            assert first + second == lines, \
                (len(first), len(second))
            assert off2 == os.path.getsize(f)
        # deadline reject by name on slow Loki
        try:
            mg.push_streams(big, "tok", deadline_s=0)
            raise AssertionError("deadline not enforced")
        except SystemExit as e:
            assert "REJECT mutmut-grafana-push-timeout" in str(e), e
    finally:
        mg.urllib.request.urlopen = orig_urlopen
        os.environ.clear(); os.environ.update(saved_env)


# [utest->req~req-062~1]
def test_mutmut_grafana_branch_coverage_361():
    # every named-reject branch of the #361/#362/#374 shipper:
    # env-invalid, token-missing, invalid query response,
    # surface unchanged, concurrent deadline, prove heartbeat
    # gap reject, surface_latest_ts empty/non-empty
    saved_env = dict(os.environ)
    orig_urlopen = mg.urllib.request.urlopen
    class Resp:
        status = 204
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self): return b"not-json"
    def expect_reject(fn, needle):
        try:
            fn()
        except SystemExit as e:
            assert needle in str(e), (needle, e)
        else:
            raise AssertionError(f"no reject {needle}")
    try:
        os.environ["MUTMUT_GRAFANA_PUSH_TIMEOUT_S"] = "bogus"
        one = mg.streams_for("7", 0, [], ["surface"], {})
        expect_reject(lambda: mg.push_streams(one, "tok"),
                      "mutmut-grafana-env-invalid")
        del os.environ["MUTMUT_GRAFANA_PUSH_TIMEOUT_S"]
        os.environ["MUTMUT_GRAFANA_PUSH_CONCURRENCY"] = "bogus"
        expect_reject(lambda: mg.push_streams(one, "tok"),
                      "mutmut-grafana-env-invalid")
        del os.environ["MUTMUT_GRAFANA_PUSH_CONCURRENCY"]
        expect_reject(
            lambda: mg.heartbeat_max_gap_s("7", 0, ""),
            "mutmut-grafana-read-token-missing")
        expect_reject(lambda: mg.surface_latest_ts("7", 0, ""),
                      "mutmut-grafana-read-token-missing")
        mg.urllib.request.urlopen = lambda req, timeout=0: Resp()
        expect_reject(
            lambda: mg.heartbeat_max_gap_s("7", 0, "tok"),
            "mutmut-grafana-query-invalid-response")
        # surface_latest_ts empty and non-empty
        import io as _io
        class QResp(Resp):
            def __init__(self, payload): self.payload = payload
            def read(self):
                return json.dumps(self.payload).encode()
        mg.urllib.request.urlopen = lambda req, timeout=0: QResp(
            {"data": {"result": []}})
        assert mg.surface_latest_ts("7", 0, "tok") == 0
        mg.urllib.request.urlopen = lambda req, timeout=0: QResp(
            {"data": {"result": [{"values": [
                ["2000000000", "x"], ["5000000000", "y"]]}]}})
        assert mg.surface_latest_ts("7", 0, "tok") == 5.0
        # surface unchanged since committed hash
        with tempfile.TemporaryDirectory() as td:
            f = os.path.join(td, "progress.md")
            st = os.path.join(td, "state")
            open(f, "w").write("line\n")
            lines, digest = mg.surface_peek(f, st)
            assert lines == ["line"] and digest
            mg.surface_commit(st, f, digest)
            assert mg.surface_peek(f, st) == ([], digest)
        # concurrent chunk deadline reject by name
        import threading as _th
        calls = {"n": 0}
        def slow(req, timeout=0):
            calls["n"] += 1
            if calls["n"] > 1:
                _th.Event().wait(1.0)
            return Resp()
        mg.urllib.request.urlopen = slow
        big = mg.streams_for("7", 0, [0], ["surface"],
                             {0: [f"m{i}" for i in range(2500)]})
        expect_reject(
            lambda: mg.push_streams(big, "tok", deadline_s=0.2),
            "REJECT mutmut-grafana-push-timeout")
        # ship env deep-budget invalid + prove heartbeat reject
        os.environ.update({
            "RUN_ID": "7", "GROUP": "0", "SHARDS": "0",
            "LOKI_WRITE_TOKEN": "tok", "LOKI_READ_TOKEN": "tok",
            "MUTMUT_GRAFANA_DEEP_BUDGET_BYTES": "bogus"})
        expect_reject(lambda: mg.main(["x", "ship"]),
                      "mutmut-grafana-env-invalid")
        del os.environ["MUTMUT_GRAFANA_DEEP_BUDGET_BYTES"]
        orig_qc = mg.query_count
        orig_hb = mg.heartbeat_max_gap_s
        mg.query_count = lambda *a, **k: 1
        mg.heartbeat_max_gap_s = lambda *a, **k: (571.0, 3)
        try:
            expect_reject(lambda: mg.main(["x", "prove"]),
                          "REJECT mutmut-grafana-heartbeat-gap")
        finally:
            mg.query_count = orig_qc
            mg.heartbeat_max_gap_s = orig_hb
    finally:
        mg.urllib.request.urlopen = orig_urlopen

# [utest->req~req-062~1]
def test_mutmut207c_grafana_exact():
    # #207 run 51863358813 survivors 7154-7156, 7162, 7170,
    # 7171, 7230, 7248, 7274, 7338, 7342 exact.
    import contextlib, hashlib, io
    src = open(os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "mutmut_grafana.py")).read()
    # 7248: cmd default "" equivalent removed (None is not a
    # command, unknown-command reject unchanged)
    assert "cmd = argv[1] if len(argv) > 1 else None" in src, \
        "207c-grafana-cmd-default"
    # 7154-7156 + 7162: surface_peek invalid utf8 replaced,
    # CR split exact; surface_commit stores the digest exact
    # so an unchanged surface is not re-shipped
    with tempfile.TemporaryDirectory() as td:
        f = os.path.join(td, "progress.md")
        st = os.path.join(td, "surface.state")
        data = b"a\xffb\rc\r\nd\n"
        open(f, "wb").write(data)
        lines, digest = mg.surface_peek(f, st)
        assert lines == ["a\ufffdb", "c", "d"], lines
        assert digest == hashlib.sha256(data).hexdigest(), digest
        mg.surface_commit(st, f, digest)
        assert json.load(open(st)) == {f: digest}
        assert mg.surface_peek(f, st) == ([], digest)
        open(f, "wb").write(b"e\rf\n")
        lines, digest2 = mg.surface_peek(f, st)
        assert lines == ["e", "f"] and digest2 != digest, lines
        assert mg.surface_peek(f + ".missing", st) == ([], None)
        mg.surface_commit(st, f, None)
        assert json.load(open(st)) == {f: digest}
    # 7170/7171/7230: _open HTTP/network rejects and query
    # invalid-response reject, exact texts
    orig_urlopen = mg.urllib.request.urlopen
    def http_error(req, timeout=0):
        raise mg.urllib.error.HTTPError(
            req.full_url, 503, "unavailable", None, None)
    mg.urllib.request.urlopen = http_error
    try:
        for fn, want in (
                (lambda: mg.push_streams(
                    [{"stream": {}, "values": [["1", "x"]]}], "tok"),
                 "REJECT mutmut-grafana-push http=503"),
                (lambda: mg.query_count("r", 0, "all", "s", "tok"),
                 "REJECT mutmut-grafana-query http=503")):
            try:
                fn(); raise AssertionError(want)
            except SystemExit as e:
                assert str(e) == want, e
        for exc, want in (
                (mg.urllib.error.URLError("down"),
                 "REJECT mutmut-grafana-network detail=URLError"),
                (OSError("reset"),
                 "REJECT mutmut-grafana-network detail=OSError")):
            def boom(req, timeout=0, exc=exc):
                raise exc
            mg.urllib.request.urlopen = boom
            try:
                mg.query_count("r", 0, "all", "s", "tok")
                raise AssertionError(want)
            except SystemExit as e:
                assert str(e) == want, e
        class BadResp:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def read(self): return b"not json"
        mg.urllib.request.urlopen = lambda req, timeout=0: BadResp()
        try:
            mg.query_count("r", 0, "all", "s", "tok")
            raise AssertionError("invalid response accepted")
        except SystemExit as e:
            assert str(e) == \
                "REJECT mutmut-grafana-query-invalid-response", e
    finally:
        mg.urllib.request.urlopen = orig_urlopen
    # 7248/7274/7338/7342: main exact — missing command,
    # ensure REJECT passthrough vs wrap, prove token read
    # once (default "" exact on every query) and prove line
    saved_env = dict(os.environ)
    orig_query = mg.query_count
    orig_hb = mg.heartbeat_max_gap_s
    orig_ensure = mg.log_agent.ensure_attempt_folder
    def reset_env(**kw):
        for k in ("RUNNERS", "GROUP", "SHARDS", "GITHUB_RUN_ID",
                  "GITHUB_RUN_ATTEMPT", "LOKI_WRITE_TOKEN",
                  "LOKI_READ_TOKEN", "GRAFANA_URL",
                  "GRAFANA_FOLDER_TOKEN", "MUTMUT_GRAFANA_TMP"):
            os.environ.pop(k, None)
        os.environ.update(kw)
    try:
        for argv in (["x"], ["x", "bogus"], ["x", ""]):
            reset_env()
            try:
                mg.main(argv); raise AssertionError(argv)
            except SystemExit as e:
                assert str(e) == \
                    "REJECT mutmut-grafana-unknown-command", e
        for err, want in (
                ("REJECT folder-broken count=1",
                 "REJECT folder-broken count=1"),
                ("boom", "REJECT mutmut-grafana-ensure boom")):
            def fail(*a, err=err):
                raise RuntimeError(err)
            mg.log_agent.ensure_attempt_folder = fail
            reset_env(RUNNERS="1")
            try:
                mg.main(["x", "ensure"]); raise AssertionError(err)
            except SystemExit as e:
                assert str(e) == want, e
        calls = []
        def fake_query(run, group, shard, source, token):
            calls.append((run, group, shard, source, token))
            # prove main read the token once: changing the env
            # after the first query must not change later tokens
            os.environ["LOKI_READ_TOKEN"] = "changed-after-first"
            return {"all": 2, 8: 1, 9: 2}[shard]
        mg.query_count = fake_query
        hb_calls = []
        def fake_hb(run, group, token):
            hb_calls.append((run, group, token))
            return (0.0, 1)
        mg.heartbeat_max_gap_s = fake_hb
        reset_env(GROUP="1", SHARDS="8 9")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert mg.main(["x", "prove"]) == 0
        assert buf.getvalue() == (
            "GRAFANA-PROVE group=1 surface=2 deep=3 "
            "shards=8:1,9:2\n"
            "HEARTBEAT-VERDICT group=1 hb_max_gap_s=0 "
            "heartbeats=1 bound_s=300 verdict=pass\n"), \
            buf.getvalue()
        assert hb_calls == [("local-1", 1, "")], hb_calls
        assert calls == [
            ("local-1", 1, "all", "runner-1-surface", ""),
            ("local-1", 1, 8, "runner-1-deep", ""),
            ("local-1", 1, 9, "runner-1-deep", "")], calls
        calls.clear()
        reset_env(GROUP="1", SHARDS="8", LOKI_READ_TOKEN="rtok")
        with contextlib.redirect_stdout(io.StringIO()):
            assert mg.main(["x", "prove"]) == 0
        assert [c[4] for c in calls] == ["rtok", "rtok"], calls
        assert hb_calls[-1] == ("local-1", 1, "rtok"), hb_calls
    finally:
        mg.query_count = orig_query
        mg.heartbeat_max_gap_s = orig_hb
        mg.log_agent.ensure_attempt_folder = orig_ensure
        os.environ.clear(); os.environ.update(saved_env)



# [utest->req~req-062~1]
def test_mutmut_watchdog_silence_alarm():
    # #362 made-to-fail control first: injected surface-stream
    # silence over 120s during a simulated in_progress run alarms
    # by name (run/group/age); under threshold and terminal runs
    # do not alarm; repeats are cadence-bounded; recovery names
    # the blind interval. Evidence ages: run 51863358813 surface
    # ages 571.1/487.3/315.2/268.0s with no alarm before the audit.
    import contextlib, io
    assert mg.SILENCE_THRESHOLD_S == 120 and mg.WATCHDOG_REPEAT_S == 60
    run, now = "51863358813-1", 1_000_000.0
    last = {0: now - 571.1, 1: now - 487.3, 2: now - 315.2,
            3: now - 268.0}
    lines, state, alarming = mg.watchdog_verdict(
        run, "in_progress", now, last)
    assert alarming and len(lines) == 4, lines
    assert lines[0] == ("WATCHDOG-ALARM mutmut-surface-silence "
                        f"run={run} group=0 stream_age_s=571.1 "
                        "threshold_s=120 status=in_progress "
                        "alarm=1"), lines[0]
    assert "group=3 stream_age_s=268.0" in lines[3], lines[3]
    # boundary: at/under 120s no alarm, over 120s alarms
    for age, want in ((119.9, 0), (120.0, 0), (120.1, 1)):
        l, _s, a = mg.watchdog_verdict(
            run, "in_progress", now, {0: now - age})
        assert len(l) == want and a == bool(want), (age, l)
    # terminal/queued runs never alarm, however old the stream
    for status in ("completed", "queued", "failure"):
        l, _s, a = mg.watchdog_verdict(
            run, status, now, {0: now - 9999})
        assert l == [] and not a, (status, l)
    # no surface line in window during in_progress alarms unknown
    l, _s, a = mg.watchdog_verdict(run, "in_progress", now, {0: None})
    assert a and "stream_age_s=unknown" in l[0], l
    # repeat cadence: suppressed inside 60s (still alarming),
    # repeats at 60s with alarm count escalated
    _l, st, _a = mg.watchdog_verdict(
        run, "in_progress", now, {0: now - 300})
    l, st, a = mg.watchdog_verdict(
        run, "in_progress", now + 30, {0: now - 300}, st)
    assert l == [] and a, (l, a)
    l, st, a = mg.watchdog_verdict(
        run, "in_progress", now + 60, {0: now - 300}, st)
    assert len(l) == 1 and "alarm=2" in l[0] and \
        "stream_age_s=360.0" in l[0], l
    # recovery when the stream advances names the blind interval
    l, st, a = mg.watchdog_verdict(
        run, "in_progress", now + 90, {0: now + 85}, st)
    assert not a and st == {}, (l, st)
    assert l == [f"WATCHDOG-RECOVERED mutmut-surface-silence "
                 f"run={run} group=0 reason=stream-advanced "
                 "blind_interval_s=385.0 alarms=2"], l
    # terminal after an alarm: recovery, never a fresh alarm
    _l, st, _a = mg.watchdog_verdict(
        run, "in_progress", now, {0: now - 300})
    l, st, a = mg.watchdog_verdict(
        run, "completed", now + 120, {0: now - 300}, st)
    assert not a and "reason=terminal" in l[0] and \
        "blind_interval_s=420.0" in l[0], l
    # query_latest: newest stamp parsed, empty window None,
    # missing token rejects by name
    class QResp:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self): return json.dumps({"data": {"result": [
            {"values": [["1700000000500000000", "x"],
                        ["1700000000000000000", "y"]]}]}}).encode()
    orig_urlopen = mg.urllib.request.urlopen
    seen = {}
    mg.urllib.request.urlopen = lambda req, timeout=0: (
        seen.update(url=req.full_url), QResp())[1]
    try:
        assert mg.query_latest(run, 2, "rtok") == 1700000000.5
        import urllib.parse as _up
        params = _up.parse_qs(_up.urlparse(seen["url"]).query)
        assert params["query"] == [mg.selector(
            run, 2, "all", "runner-2-surface")], params
        assert params["limit"] == ["1"], params
        class Empty(QResp):
            def read(self): return json.dumps(
                {"data": {"result": []}}).encode()
        mg.urllib.request.urlopen = lambda req, timeout=0: Empty()
        assert mg.query_latest(run, 2, "rtok") is None
        try:
            mg.query_latest(run, 2, ""); raise AssertionError("token")
        except SystemExit as e:
            assert str(e) == \
                "REJECT mutmut-grafana-read-token-missing", e
        class BadJson(QResp):
            def read(self): return b"not-json"
        mg.urllib.request.urlopen = lambda req, timeout=0: BadJson()
        try:
            mg.query_latest(run, 2, "rtok")
            raise AssertionError("invalid response accepted")
        except SystemExit as e:
            assert str(e) == \
                "REJECT mutmut-grafana-query-invalid-response", e
    finally:
        mg.urllib.request.urlopen = orig_urlopen
    # CLI watchdog: alarm exit 2, suppressed repeat exit 2,
    # recovery + OK exit 0, missing/invalid env rejects by name
    saved_env = dict(os.environ)
    orig_latest = mg.query_latest
    try:
        with tempfile.TemporaryDirectory() as td:
            state_path = os.path.join(td, "watchdog-state.json")
            os.environ.update(
                RUNNERS="1", WATCHDOG_RUN=run,
                WATCHDOG_STATUS="in_progress",
                WATCHDOG_STATE=state_path, LOKI_READ_TOKEN="rtok",
                WATCHDOG_NOW=str(now))
            mg.query_latest = lambda r, g, t: now - 571.1
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                assert mg.main(["x", "watchdog"]) == 2
            assert "WATCHDOG-ALARM mutmut-surface-silence" in \
                buf.getvalue() and "stream_age_s=571.1" in \
                buf.getvalue(), buf.getvalue()
            os.environ["WATCHDOG_NOW"] = str(now + 30)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                assert mg.main(["x", "watchdog"]) == 2
            assert buf.getvalue() == (
                f"WATCHDOG-ALARM-SUPPRESSED run={run} "
                "repeat_s=60\n"), buf.getvalue()
            mg.query_latest = lambda r, g, t: now + 85
            os.environ["WATCHDOG_NOW"] = str(now + 90)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                assert mg.main(["x", "watchdog"]) == 0
            assert "WATCHDOG-RECOVERED" in buf.getvalue() and \
                "blind_interval_s=656.1" in buf.getvalue(), \
                buf.getvalue()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                assert mg.main(["x", "watchdog"]) == 0
            assert buf.getvalue() == (
                f"WATCHDOG-OK run={run} groups=1 threshold_s=120 "
                "status=in_progress\n"), buf.getvalue()
            os.environ.pop("WATCHDOG_STATUS", None)
            try:
                mg.main(["x", "watchdog"])
                raise AssertionError("status env accepted missing")
            except SystemExit as e:
                assert "env=WATCHDOG_STATUS" in str(e), e
            os.environ.update(WATCHDOG_STATUS="bogus-status",
                              WATCHDOG_NOW=str(now + 90))
            try:
                mg.main(["x", "watchdog"])
                raise AssertionError("status env accepted invalid")
            except SystemExit as e:
                assert "env=WATCHDOG_STATUS" in str(e), e
            os.environ.update(WATCHDOG_STATUS="in_progress",
                              WATCHDOG_NOW="notanumber")
            try:
                mg.main(["x", "watchdog"])
                raise AssertionError("now env accepted invalid")
            except SystemExit as e:
                assert "env=WATCHDOG_NOW" in str(e), e
            # corrupt state file + run mismatch reset clean, and
            # WATCHDOG_RUN/WATCHDOG_NOW defaults (env run, wall
            # clock) poll OK instead of rejecting or alarming
            with open(state_path, "w") as fh:
                fh.write("{corrupt")
            os.environ.update(WATCHDOG_STATUS="in_progress")
            os.environ.pop("WATCHDOG_RUN", None)
            os.environ.pop("WATCHDOG_NOW", None)
            mg.query_latest = lambda r, g, t: __import__("time").time()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                assert mg.main(["x", "watchdog"]) == 0
            assert "WATCHDOG-OK" in buf.getvalue(), buf.getvalue()
            # terminal CLI poll after an alarm recovers by name
            os.environ.update(WATCHDOG_RUN=run,
                              WATCHDOG_STATUS="in_progress",
                              WATCHDOG_NOW=str(now))
            mg.query_latest = lambda r, g, t: now - 571.1
            with contextlib.redirect_stdout(io.StringIO()):
                assert mg.main(["x", "watchdog"]) == 2
            os.environ.update(WATCHDOG_STATUS="completed",
                              WATCHDOG_NOW=str(now + 120))
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                assert mg.main(["x", "watchdog"]) == 0
            assert "WATCHDOG-RECOVERED" in buf.getvalue() and \
                "reason=terminal" in buf.getvalue(), buf.getvalue()
        # push response-status reject (non-2xx response object, not
        # HTTPError) and credential guard reject by name
        class Resp500:
            status = 500
            def __enter__(self): return self
            def __exit__(self, *a): pass
        orig_urlopen = mg.urllib.request.urlopen
        mg.urllib.request.urlopen = lambda req, timeout=0: Resp500()
        try:
            try:
                mg.push_streams(mg.streams_for("7", 0, [0], ["s"], {}),
                                "tok")
                raise AssertionError("http 500 response accepted")
            except SystemExit as e:
                assert "REJECT mutmut-grafana-push http=500" in str(e), e
            try:
                mg.push_streams(
                    mg.streams_for("7", 0, [0], ["tok-secret"], {}),
                    "tok-secret")
                raise AssertionError("guard accepted secret line")
            except SystemExit as e:
                assert "credential-in-line" in str(e), e
                assert "tok-secret" not in str(e), e
        finally:
            mg.urllib.request.urlopen = orig_urlopen
        # empty-input branches: no streams, missing tail/surface
        # files, string shard keys, single heartbeat stamp
        assert mg.push_streams([], "tok") == 0
        with tempfile.TemporaryDirectory() as td:
            missing = os.path.join(td, "nope")
            assert mg.tail_peek(missing, missing + ".state") == \
                ([], None)
            assert mg.surface_peek(missing, missing + ".state") == \
                ([], None)
        streams = mg.streams_for("7", 0, [0], [], {"0": ["deep"]})
        assert streams[0]["values"][0][1] == "deep", streams
        # wiring pin (#362 cubic P1): the per-run watch mechanism
        # body must keep the exact watchdog invocation and the
        # GSI-chat relay of its stdout; removing either is red
        # by this test name, never a silent false-green REQ-046.
        # Fold pin: PLAN Known gaps no longer lists #362 (red on
        # base+test-files, where the line is still present).
        root = os.path.dirname(os.path.dirname(
            os.path.abspath(__file__)))
        watch = open(os.path.join(
            root, "docs", "live-log-watch.md")).read()
        assert ("python3 tools/mutmut_grafana.py watchdog"
                in watch), "watchdog-invocation-missing"
        assert ("at most every 60 seconds" in watch), \
            "watchdog-cadence-missing"
        assert ("relays every `WATCHDOG-ALARM` and\n"
                "`WATCHDOG-RECOVERED` line to the GSI chat "
                "immediately" in watch), "watchdog-relay-missing"
        plan = open(os.path.join(root, "PLAN.md")).read()
        gaps = plan.split("## Known gaps", 1)[1].split(
            "\n## ", 1)[0]
        assert "- #362 " not in gaps, "known-gaps-362-listed"
    finally:
        mg.query_latest = orig_latest
        os.environ.clear(); os.environ.update(saved_env)

# [utest->req~req-062~1]
def test_heartbeat_gap_query_within_loki_limit():
    # #390: Loki max_entries_limit_per_query=5000; limit=10000
    # made prove http=400 after both smoke shards completed.
    # Query must stay within max and filter heartbeat lines so
    # a 400-minute window cannot truncate at the entry cap.
    import urllib.parse as _up
    orig = mg.urllib.request.urlopen
    seen = {}
    class Resp:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self):
            return json.dumps({"data": {"result": []}}).encode()
    def fake(req, timeout=0):
        seen["url"] = req.full_url
        return Resp()
    mg.urllib.request.urlopen = fake
    try:
        mg.heartbeat_max_gap_s("390-1", 0, "tok")
    finally:
        mg.urllib.request.urlopen = orig
    q = _up.parse_qs(_up.urlparse(seen["url"]).query)
    limit = int(q["limit"][0])
    assert limit <= 5000, f"limit {limit} exceeds Loki max 5000"
    assert '|~ "^heartbeat"' in q["query"][0], q["query"][0]


# [utest->req~req-062~1]
def test_baseline_fixture_isolation_393():
    # #393: baseline suite must not write live /tmp heartbeat
    # state; baseline failure REJECT must ship before stop
    # Region-scoped guard lives in mutmut_grafana (non-test
    # module): a whole-file assert in this test self-matches
    # its own literal and stays green if fixture isolation is
    # removed (audit 2026-12-26, false-green class).
    src = open(__file__).read()
    assert mg.baseline_isolation_guard(src), \
        "baseline fixture not isolated (#393)"
    # made-to-fail controls: de-isolating the fixture region
    # reds the guard even with the literal present elsewhere
    # in the file; each isolation literal is required in-region
    fixture = ("def test_mutmut207_grafana_exact():\n"
               "    tmp207 = tempfile.mkdtemp()\n"
               "    reset_env(MUTMUT_GRAFANA_TMP=tmp207)\n"
               "\ndef test_other():\n    pass\n")
    assert mg.baseline_isolation_guard(fixture)
    assert mg.baseline_isolation_guard(
        fixture[:fixture.index("\ndef test_other")])
    deisolated = fixture.replace(
        "MUTMUT_GRAFANA_TMP=tmp207", "MUTMUT_GRAFANA_TMP='/tmp'")
    assert not mg.baseline_isolation_guard(
        deisolated + "\n# MUTMUT_GRAFANA_TMP=tmp207\n"), \
        "literal outside fixture region satisfied guard (#393)"
    assert not mg.baseline_isolation_guard(fixture.replace(
        "tmp207 = tempfile.mkdtemp()", "tmp207 = '/tmp'")), \
        "missing temp base satisfied guard (#393)"
    assert not mg.baseline_isolation_guard(
        "# MUTMUT_GRAFANA_TMP=tmp207\n"), \
        "missing fixture region satisfied guard (#393)"
    wf = open(os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".github/workflows/mutmut-parallel.yml")).read()
    assert ('echo "REJECT mutmut-parallel-baseline shard=$shard" '
            '>> "' + "/tmp" + '/s$shard/out"') in wf, \
        "baseline REJECT not shipped (#393)"
    assert 'tail -40 /tmp/s$shard/baseline.out >>' not in wf, "baseline tail duplicated in out (#393)"
    plan = open(os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "PLAN.md")).read()
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert "\n- #393 " not in "\n" + gaps, \
        "test_baseline_fixture_isolation_393 #393 still listed"
    assert "shipper_stop; progress_body; for attempt in 1 2 3; do ship_patch && break; sleep 5; done; exit 1" in wf, \
        "baseline final ship missing (#393)"



# [utest->req~req-062~1]
def test_kill207_grafana_heartbeat_verdict_exact():
    # survivors 7195/7197/7198/7199/7201: exact full verdict
    # lines, not substrings (XX-wrapped fragments must fail)
    assert mg.heartbeat_verdict(2, 1121.0, 1000.0) == (
        "heartbeat group=2 verdict=mutmut-heartbeat-stale "
        "age_s=121 bound_s=120 "
        "blind_from=1970-01-01T00:16:40Z "
        "blind_to=1970-01-01T00:18:41Z "
        "ts=1970-01-01T00:18:41Z")
    assert mg.heartbeat_verdict(2, 1060.0, 1000.0) == (
        "heartbeat group=2 verdict=ok age_s=60 bound_s=120 "
        "ts=1970-01-01T00:17:40Z")


# [utest->req~req-062~1]
def test_kill207_grafana_tail_peek_boundaries():
    # survivors 7312/7313/7316/7318/7319: truncated-delta cut
    # boundaries at EOF, CR, and cut==0, exact (lines, offset)
    with tempfile.TemporaryDirectory() as td:
        def peek(data, off, max_bytes):
            path = os.path.join(td, "out")
            state = os.path.join(td, "state")
            with open(path, "wb") as fh:
                fh.write(data)
            with open(state, "w") as fh:
                json.dump({path: off}, fh)
            return mg.tail_peek(path, state, max_bytes=max_bytes)
        # 7312: delta reaches EOF exactly (off+len == size):
        # partial last line ships whole, offset == size
        assert peek(b"y" * 95 + b"ab\ncd", 95, 5) == \
            (["ab", "cd"], 100)
        # 7313: max_bytes == size from offset 0: no cut
        assert peek(b"ab\ncd", 0, 5) == (["ab", "cd"], 5)
        # 7316: truncated delta ending past a CR cuts at the CR
        assert peek(b"ab\rcdXYZ", 0, 5) == (["ab"], 3)
        # 7318/7319: cut == 0 keeps only the newline
        assert peek(b"\nabcXYZ", 0, 4) == ([], 1)


# [utest->req~req-062~1]
def test_kill207_grafana_push_chunk_boundaries():
    # survivors 7375/7377/7382/7383/7387/7388: exact chunk
    # counts at the 524288-byte / 1000-value packing bounds.
    # ASCII line of n chars: vbytes = n + 42 (json quotes + 40)
    saved_env = dict(os.environ)
    os.environ.pop("MUTMUT_GRAFANA_PUSH_CONCURRENCY", None)
    orig_urlopen = mg.urllib.request.urlopen
    captured = []
    class Resp:
        status = 204
        def __enter__(self): return self
        def __exit__(self, *a): pass
    def fake_open(req, timeout=0):
        captured.append(json.loads(req.data.decode()))
        return Resp()
    mg.urllib.request.urlopen = fake_open
    def counts(lines):
        captured.clear()
        stream = {"stream": {"job": "mutmut-parallel"},
                  "values": [[str(i), line]
                             for i, line in enumerate(lines)]}
        assert mg.push_streams([stream], "tok",
                               deadline_s=60) == len(lines)
        return sorted(sum(len(s["values"])
                          for s in chunk["streams"])
                      for chunk in captured)
    def exact_bytes(total):
        lines, remaining = [], total
        while remaining > 4042:
            lines.append("x" * 4000)
            remaining -= 4042
        lines.append("x" * (remaining - 42))
        return lines
    try:
        # 7382 (>= splits) + 7377 (+41/line crosses): a chunk
        # summing to exactly 524288 ships as ONE chunk
        assert counts(exact_bytes(524288)) == [130]
        # 7383 (>524289 keeps one): 524289 splits before last
        assert counts(exact_bytes(524289)) == [1, 129]
        # 7388 (cur_bytes reset to 1): two exact-bound groups
        # ship as exactly two chunks, never three
        assert counts(exact_bytes(524288) * 2) == [130, 130]
        # 7387 (cur_values reset to 1): 2000 small values pack
        # as [1000, 1000], never [1000, 999, 1]
        assert counts(["x"] * 2000) == [1000, 1000]
        # 7375 (ensure_ascii=True): non-ASCII lines whose raw
        # UTF-8 json size fits one chunk (200 x 2042 = 408400)
        # but whose \\uXXXX-escaped size crosses the bound
        assert counts(["\u00e9" * 1000] * 200) == [200]
    finally:
        mg.urllib.request.urlopen = orig_urlopen
        os.environ.clear(); os.environ.update(saved_env)


# [utest->req~req-062~1]
def test_kill207_grafana_push_deadline_exact():
    # survivors 7427/7431/7446/7448/7451/7452/7453/7454/7455:
    # exact timeout arithmetic, timeout reject text, env
    # reject text, single-chunk deadline, worker bound
    import types
    saved_env = dict(os.environ)
    orig_urlopen = mg.urllib.request.urlopen
    orig_time = mg.time
    timeouts, sent = [], []
    class Resp:
        status = 204
        def __enter__(self): return self
        def __exit__(self, *a): pass
    def fake_open(req, timeout=0):
        timeouts.append(timeout)
        sent.append(json.loads(req.data.decode()))
        return Resp()
    mg.urllib.request.urlopen = fake_open
    def stream(n):
        return [{"stream": {"job": "mutmut-parallel"},
                 "values": [[str(i), "x"] for i in range(n)]}]
    def clock(values):
        seq = list(values)
        mg.time = types.SimpleNamespace(
            monotonic=lambda: seq.pop(0) if len(seq) > 1
            else seq[0])
    try:
        os.environ.pop("MUTMUT_GRAFANA_PUSH_CONCURRENCY", None)
        # 7446: concurrency env invalid, exact reject text
        os.environ["MUTMUT_GRAFANA_PUSH_CONCURRENCY"] = "x"
        try:
            mg.push_streams(stream(1), "tok", deadline_s=60)
            raise AssertionError("concurrency env accepted")
        except SystemExit as e:
            assert str(e) == ("REJECT mutmut-grafana-env-invalid "
                              "env=MUTMUT_GRAFANA_PUSH_"
                              "CONCURRENCY"), e
        os.environ.pop("MUTMUT_GRAFANA_PUSH_CONCURRENCY", None)
        # 7427: remaining = deadline - elapsed (10 - 9 = 1),
        # request timeout is exactly the remaining second
        clock([0, 9]); timeouts.clear()
        assert mg.push_streams(stream(1), "tok",
                               deadline_s=10) == 1
        assert timeouts == [1], timeouts
        # 7431: timeout floor is exactly 0.1 at/past deadline
        clock([0]); timeouts.clear()
        assert mg.push_streams(stream(1), "tok",
                               deadline_s=0) == 1
        assert timeouts == [0.1], timeouts
        # 7448: a single chunk never enters the between-chunk
        # deadline check, even with the deadline already past
        clock([0]); sent.clear()
        assert mg.push_streams(stream(1), "tok",
                               deadline_s=-1) == 1
        assert len(sent) == 1, sent
        # 7452/7453/7454: exact push-timeout reject text
        clock([0, 0, 1])
        try:
            mg.push_streams(stream(1500), "tok", deadline_s=0)
            raise AssertionError("push deadline not enforced")
        except SystemExit as e:
            assert str(e) == ("REJECT mutmut-grafana-push-"
                              "timeout chunks_sent=1/2 "
                              "deadline_s=0"), e
        # 7451: elapsed exactly == deadline does not reject;
        # both chunks ship (later clock reads return to 0 so
        # the pool wait keeps a positive remaining budget)
        clock([0, 0, 10, 0]); sent.clear()
        assert mg.push_streams(stream(1500), "tok",
                               deadline_s=10) == 1500
        assert len(sent) == 2, sent
        # 7455: concurrency=1 means max_workers exactly 1
        import concurrent.futures as cf
        orig_pool = cf.ThreadPoolExecutor
        workers = []
        class FakePool:
            def __init__(self, max_workers=None):
                workers.append(max_workers)
            def submit(self, fn, chunk):
                fut = cf.Future()
                fut.set_result(fn(chunk))
                return fut
            def shutdown(self, wait=True):
                pass
        cf.ThreadPoolExecutor = FakePool
        os.environ["MUTMUT_GRAFANA_PUSH_CONCURRENCY"] = "1"
        clock([0])
        try:
            assert mg.push_streams(stream(1500), "tok",
                                   deadline_s=60) == 1500
        finally:
            cf.ThreadPoolExecutor = orig_pool
            os.environ.pop("MUTMUT_GRAFANA_PUSH_CONCURRENCY",
                           None)
        assert workers == [1], workers
    finally:
        mg.time = orig_time
        mg.urllib.request.urlopen = orig_urlopen
        os.environ.clear(); os.environ.update(saved_env)


# [utest->req~req-062~1]
def test_kill207_grafana_query_exact():
    # survivors 7508/7522/7561: exact query direction/limit/
    # filter/window arguments and exact query reject label
    orig_values = mg._query_values
    orig_urlopen = mg.urllib.request.urlopen
    calls = []
    try:
        mg._query_values = lambda *a, **k: (
            calls.append((a, k)), [])[1]
        assert mg.heartbeat_max_gap_s("7-1", 2, "tok") == \
            (0.0, 0)
        assert calls == [(("7-1", 2, "all", "runner-2-surface",
                           "tok", 400, 5000, "forward"),
                          {"line_filter": ' |~ "^heartbeat"'})], \
            calls
        calls.clear()
        mg._query_values = lambda *a, **k: (
            calls.append((a, k)), [["5000000000", "x"]])[1]
        assert mg.surface_latest_ts("7-1", 2, "tok") == 5.0
        assert calls == [(("7-1", 2, "all", "runner-2-surface",
                           "tok", 400, 1, "backward"), {})], calls
        # 7561: HTTP failure on the query path names "query"
        import urllib.error
        def boom(req, timeout=0):
            raise urllib.error.HTTPError(
                req.full_url, 503, "err", hdrs=None, fp=None)
        mg.urllib.request.urlopen = boom
        try:
            mg.query_latest("7-1", 2, "tok")
            raise AssertionError("http 503 accepted")
        except SystemExit as e:
            assert str(e) == \
                "REJECT mutmut-grafana-query http=503", e
    finally:
        mg._query_values = orig_values
        mg.urllib.request.urlopen = orig_urlopen


# [utest->req~req-062~1]
def test_kill207_grafana_prove_heartbeat_boundaries():
    # survivors 7720/7721/7722/7728/7729/7730/7731: exact
    # HEARTBEAT-VERDICT line and heartbeat-gap reject at the
    # 300s bound (300.0 passes, 300.5 and 301 reject stale)
    import contextlib, io
    saved_env = dict(os.environ)
    orig_count, orig_gap = mg.query_count, mg.heartbeat_max_gap_s
    gap = {"value": 301.0}
    mg.query_count = lambda *a, **k: 1
    mg.heartbeat_max_gap_s = lambda *a, **k: (gap["value"], 7)
    try:
        os.environ.update(GROUP="0", SHARDS="0",
                          LOKI_READ_TOKEN="tok")
        for value, verdict, rejects in (
                (301.0, "mutmut-heartbeat-stale", "301"),
                (300.5, "mutmut-heartbeat-stale", "300"),
                (300.0, "pass", None)):
            gap["value"] = value
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    assert mg.main(["x", "prove"]) == 0
                assert rejects is None, (value, buf.getvalue())
            except SystemExit as e:
                assert rejects is not None, (value, e)
                assert str(e) == (
                    "REJECT mutmut-grafana-heartbeat-gap "
                    f"hb_max_gap_s={rejects} bound_s=300"), e
            shown = f"{value:.0f}"
            assert (f"HEARTBEAT-VERDICT group=0 "
                    f"hb_max_gap_s={shown} heartbeats=7 "
                    f"bound_s=300 verdict={verdict}\n"
                    in buf.getvalue()), buf.getvalue()
    finally:
        mg.query_count, mg.heartbeat_max_gap_s = \
            orig_count, orig_gap
        os.environ.clear(); os.environ.update(saved_env)


# [utest->req~req-062~1]
def test_kill207_grafana_ship_verdict_exact():
    # survivors 7660/7667/7668/7691: seeded heartbeat state
    # file is read and rewritten under its exact name, the
    # verdict line carries exact deep/surface counts, and
    # heartbeat.status holds verdict + one newline exactly
    import contextlib, io
    saved_env = dict(os.environ)
    orig_push, orig_time = mg.push_streams, mg.time.time
    pushed = []
    mg.push_streams = lambda s, t: (
        pushed.extend(line for x in s
                      for _ts, line in x["values"]),
        sum(len(x["values"]) for x in s))[1]
    mg.time.time = lambda: 1700000000.0
    try:
        with tempfile.TemporaryDirectory() as td:
            os.environ.update(GROUP="2", SHARDS="16",
                              MUTMUT_GRAFANA_TMP=td,
                              LOKI_WRITE_TOKEN="tok")
            os.makedirs(os.path.join(td, "s16"))
            with open(os.path.join(td, "progress.md"), "w") as fh:
                fh.write("surface-a\nsurface-b\n")
            with open(os.path.join(td, "s16", "out"), "w") as fh:
                fh.write("deep-a\ndeep-b\ndeep-c\n")
            state = os.path.join(td, "grafana-heartbeat.state")
            with open(state, "w") as fh:
                json.dump({"last_ts": 1699999940.0}, fh)
            with contextlib.redirect_stdout(io.StringIO()):
                assert mg.main(["x", "ship"]) == 0
            verdict = ("heartbeat group=2 verdict=ok age_s=60 "
                       "bound_s=120 ts=2023-11-14T22:13:20Z "
                       "deep_lines=3 surface_lines=2")
            assert verdict in pushed, pushed
            with open(os.path.join(td, "heartbeat.status")) as fh:
                assert fh.read() == verdict + "\n"
            with open(state) as fh:
                assert json.load(fh) == \
                    {"last_ts": 1700000000.0}
            assert not os.path.exists(os.path.join(
                td, "XXgrafana-heartbeat.stateXX"))
    finally:
        mg.push_streams, mg.time.time = orig_push, orig_time
        os.environ.clear(); os.environ.update(saved_env)


# [utest->req~req-062~1]
def test_kill207_grafana_watchdog_cli_exact():
    # survivors 7736/7755/7756/7762/7764/7765: exact env
    # names/defaults, state file read from WATCHDOG_STATE,
    # exact _run key in the dumped state, exact token pass
    import contextlib, io
    saved_env = dict(os.environ)
    orig_latest = mg.query_latest
    now = 1000000.0
    captured = []
    mg.query_latest = lambda r, g, t: (
        captured.append((r, g, t)), now)[1]
    try:
        with tempfile.TemporaryDirectory() as td:
            state_path = os.path.join(td, "watchdog-state.json")
            os.environ.update(
                RUNNERS="1", WATCHDOG_RUN="run1",
                WATCHDOG_STATUS="in_progress",
                WATCHDOG_STATE=state_path,
                LOKI_READ_TOKEN="tok123",
                WATCHDOG_NOW=str(now))
            # 7762 + 7764: run mismatch resets state with the
            # exact _run key; the read token passes through
            with open(state_path, "w") as fh:
                json.dump({"_run": "other"}, fh)
            with contextlib.redirect_stdout(io.StringIO()):
                assert mg.main(["x", "watchdog"]) == 0
            assert captured == [("run1", 0, "tok123")], captured
            with open(state_path) as fh:
                assert json.load(fh) == {"_run": "run1"}
            # 7755: state is read from the WATCHDOG_STATE path:
            # a seeded alarm for this run recovers by name
            with open(state_path, "w") as fh:
                json.dump({"_run": "run1", "0": {
                    "alarms": 1, "last_alarm_at": now - 1000,
                    "blind_since": now - 2000}}, fh)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                assert mg.main(["x", "watchdog"]) == 0
            assert buf.getvalue() == (
                "WATCHDOG-RECOVERED mutmut-surface-silence "
                "run=run1 group=0 reason=stream-advanced "
                "blind_interval_s=2000.0 alarms=1\n"), \
                buf.getvalue()
            with open(state_path) as fh:
                assert json.load(fh) == {"_run": "run1"}
            # 7765: unset read token defaults to exactly ""
            captured.clear()
            os.environ.pop("LOKI_READ_TOKEN", None)
            with contextlib.redirect_stdout(io.StringIO()):
                assert mg.main(["x", "watchdog"]) == 0
            assert captured == [("run1", 0, "")], captured
            # 7736: unset status is env-missing, exact text
            os.environ.pop("WATCHDOG_STATUS", None)
            try:
                mg.main(["x", "watchdog"])
                raise AssertionError("missing status accepted")
            except SystemExit as e:
                assert str(e) == ("REJECT mutmut-grafana-env-"
                                  "missing env=WATCHDOG_"
                                  "STATUS"), e
        # 7756: without WATCHDOG_STATE the default state path
        # is exactly /tmp/mutmut-watchdog-state.json (recorded
        # environ.get default + captured write path; no real
        # file is touched)
        calls, opened = [], []
        class RecordingEnv(dict):
            def get(self, key, default=None):
                calls.append((key, default))
                return super().get(key, default)
        def fake_open(path, mode="r", *args, **kwargs):
            opened.append((path, mode))
            if "w" in mode:
                return io.StringIO()
            raise OSError("no state file")
        orig_environ = os.environ
        os.environ = RecordingEnv(
            RUNNERS="1", WATCHDOG_RUN="run1",
            WATCHDOG_STATUS="in_progress",
            WATCHDOG_NOW=str(now))
        mg.open = fake_open
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                assert mg.main(["x", "watchdog"]) == 0
        finally:
            del mg.open
            os.environ = orig_environ
        assert ("WATCHDOG_STATE",
                "/tmp/mutmut-watchdog-state.json") in calls, calls
        assert ("/tmp/mutmut-watchdog-state.json", "w") in \
            opened, opened
    finally:
        mg.query_latest = orig_latest
        os.environ.clear(); os.environ.update(saved_env)


# [utest->req~req-062~1]
def test_mutmut_207_grafana_kill_partition_exact():
    import re
    root = os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))
    text = open(os.path.join(
        root, "docs/mutmut-survivors-207.md")).read()
    marker = "## Run 51921921908 grafana killed (45)"
    assert marker in text, "grafana kill section absent (#207)"
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    rows = re.findall(
        r"(?m)^- (\d+) ([^\s:]+:\d+)$", section)
    bullets = re.findall(r"(?m)^- ", section)
    assert len(bullets) == len(rows), \
        f"grafana kill partition bullets {len(bullets)} (#207)"
    got = [(int(i), loc) for i, loc in rows]
    assert got == [(7195, "tools/mutmut_grafana.py:41"), (7197, "tools/mutmut_grafana.py:43"), (7198, "tools/mutmut_grafana.py:44"), (7199, "tools/mutmut_grafana.py:45"), (7201, "tools/mutmut_grafana.py:47"), (7312, "tools/mutmut_grafana.py:167"), (7313, "tools/mutmut_grafana.py:167"), (7316, "tools/mutmut_grafana.py:168"), (7318, "tools/mutmut_grafana.py:169"), (7319, "tools/mutmut_grafana.py:169"), (7375, "tools/mutmut_grafana.py:259"), (7377, "tools/mutmut_grafana.py:260"), (7382, "tools/mutmut_grafana.py:262"), (7383, "tools/mutmut_grafana.py:262"), (7387, "tools/mutmut_grafana.py:264"), (7388, "tools/mutmut_grafana.py:264"), (7427, "tools/mutmut_grafana.py:300"), (7431, "tools/mutmut_grafana.py:303"), (7446, "tools/mutmut_grafana.py:323"), (7448, "tools/mutmut_grafana.py:327"), (7451, "tools/mutmut_grafana.py:328"), (7452, "tools/mutmut_grafana.py:330"), (7453, "tools/mutmut_grafana.py:331"), (7454, "tools/mutmut_grafana.py:332"), (7455, "tools/mutmut_grafana.py:335"), (7508, "tools/mutmut_grafana.py:392"), (7522, "tools/mutmut_grafana.py:400"), (7561, "tools/mutmut_grafana.py:419"), (7660, "tools/mutmut_grafana.py:519"), (7667, "tools/mutmut_grafana.py:526"), (7668, "tools/mutmut_grafana.py:527"), (7691, "tools/mutmut_grafana.py:550"), (7720, "tools/mutmut_grafana.py:577"), (7721, "tools/mutmut_grafana.py:577"), (7722, "tools/mutmut_grafana.py:577"), (7728, "tools/mutmut_grafana.py:581"), (7729, "tools/mutmut_grafana.py:581"), (7730, "tools/mutmut_grafana.py:583"), (7731, "tools/mutmut_grafana.py:584"), (7736, "tools/mutmut_grafana.py:592"), (7755, "tools/mutmut_grafana.py:611"), (7756, "tools/mutmut_grafana.py:611"), (7762, "tools/mutmut_grafana.py:617"), (7764, "tools/mutmut_grafana.py:619"), (7765, "tools/mutmut_grafana.py:619")], \
        f"grafana kill partition rows {got} (#207)"


# [utest->req~req-062~1]
def test_kill_207_g3_grafana_push_survivors_exact():
    # group-3 survivors 7368/7369/7413/7414/7418/7465/7466/7467
    # (exact diffs via mutmut show vs checkpoint caches): chunk
    # packing initial counters, deadline env bounds/text, pending
    # futures timeout text, pool shutdown wait flag
    import time as _time
    saved_env = {k: os.environ.get(k) for k in (
        "MUTMUT_GRAFANA_PUSH_TIMEOUT_S",
        "MUTMUT_GRAFANA_PUSH_CONCURRENCY")}
    os.environ.pop("MUTMUT_GRAFANA_PUSH_CONCURRENCY", None)
    orig_urlopen = mg.urllib.request.urlopen
    captured = []
    class Resp:
        status = 204
        def __enter__(self): return self
        def __exit__(self, *a): pass
    def fake_open(req, timeout=0):
        captured.append(json.loads(req.data.decode()))
        return Resp()
    def counts(lines):
        captured.clear()
        stream = {"stream": {"job": "mutmut-parallel"},
                  "values": [[str(i), line]
                             for i, line in enumerate(lines)]}
        assert mg.push_streams([stream], "tok",
                               deadline_s=60) == len(lines)
        return [sum(len(s["values"]) for s in c["streams"])
                for c in captured]
    try:
        mg.urllib.request.urlopen = fake_open
        # 7368 (cur_values 0->1): exactly 1000 values pack into
        # ONE chunk; a counter starting at 1 splits 999+1
        assert counts(["x"] * 1000) == [1000]
        # 7369 (cur_bytes 0->1): total vbytes exactly 524288
        # (129 lines of 4042 + one of 2870; vbytes = len+42)
        # packs into ONE chunk; starting at 1 splits before last
        lines = ["x" * 4000] * 129 + ["x" * 2828]
        assert counts(lines) == [130]
        # 7413 (0<deadline -> 1<deadline): 0.5s is a valid
        # deadline and the push succeeds
        os.environ["MUTMUT_GRAFANA_PUSH_TIMEOUT_S"] = "0.5"
        stream = {"stream": {"job": "mutmut-parallel"},
                  "values": [["1", "x"]]}
        assert mg.push_streams([stream], "tok") == 1
        # 7414 (< -> <=) + 7418 (reject text XX-wrapped): 0 and
        # inf reject with the exact named text
        for raw in ("0", "inf", "garbage"):
            os.environ["MUTMUT_GRAFANA_PUSH_TIMEOUT_S"] = raw
            try:
                mg.push_streams([stream], "tok")
            except SystemExit as e:
                assert str(e) == (
                    "REJECT mutmut-grafana-env-invalid "
                    "env=MUTMUT_GRAFANA_PUSH_TIMEOUT_S"), (raw, e)
            else:
                raise AssertionError(
                    f"deadline env {raw!r} must reject")
        os.environ.pop("MUTMUT_GRAFANA_PUSH_TIMEOUT_S", None)
        # 7465/7466 (timeout text XX-wrapped) + 7467
        # (shutdown wait=False -> True): second chunk hangs past
        # the deadline; exact reject text and NO wait for the
        # hung worker on shutdown
        calls = [0]
        import threading
        def hanging_open(req, timeout=0):
            calls[0] += 1
            if calls[0] > 1:
                # Event.wait, not time.sleep: earlier fixtures
                # stub time.sleep to a no-op in this process
                threading.Event().wait(3)
            return Resp()
        mg.urllib.request.urlopen = hanging_open
        stream = {"stream": {"job": "mutmut-parallel"},
                  "values": [[str(i), "x"] for i in range(1001)]}
        t0 = _time.monotonic()
        try:
            mg.push_streams([stream], "tok", deadline_s=0.3)
        except SystemExit as e:
            assert str(e) == (
                "REJECT mutmut-grafana-push-timeout "
                "chunks_sent=?/2 deadline_s=0.3"), e
        else:
            raise AssertionError("pending chunk must time out")
        assert _time.monotonic() - t0 < 1.5, \
            "shutdown waited for hung worker (7467)"
    finally:
        mg.urllib.request.urlopen = orig_urlopen
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# [utest->req~req-062~1]
def test_kill_207_g3_grafana_query_survivors_exact():
    # group-3 survivors 7504/7537-7544/7548/7549/7552/7553/7754:
    # heartbeat default window, exact query start/end arithmetic
    # and parameter names/values, WATCHDOG_NOW reject text
    import urllib.parse
    # 7504: heartbeat_max_gap_s default minutes=400 exact, with
    # the full _query_values argument tuple
    seen = []
    orig_qv = mg._query_values
    mg._query_values = lambda *a, **k: (seen.append((a, k)), [])[1]
    try:
        assert mg.heartbeat_max_gap_s("42-1", 3, "tok") == (0.0, 0)
    finally:
        mg._query_values = orig_qv
    assert seen == [(("42-1", 3, "all", "runner-3-surface",
                      "tok", 400, 5000, "forward"),
                     {"line_filter": ' |~ "^heartbeat"'})], seen
    # 7537-7544 (start arithmetic) in _query_values and
    # 7548/7549/7552/7553 (param names/value) in query_latest:
    # captured request URLs carry exact start/end/limit/direction
    end_ns = 1_800_000_000_000_000_000
    urls = []
    class QResp:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self):
            return json.dumps(
                {"data": {"result": []}}).encode()
    orig_open = mg._open
    orig_time_ns = mg.time.time_ns
    mg._open = lambda req, what, timeout=30: (
        urls.append(req.full_url), QResp())[1]
    mg.time.time_ns = lambda: end_ns
    try:
        assert mg._query_values("42-1", 3, 25, "runner-3-deep",
                                "tok", 7, 5, "backward") == []
        assert mg.query_latest("42-1", 3, "tok") is None
    finally:
        mg._open = orig_open
        mg.time.time_ns = orig_time_ns
    params = [urllib.parse.parse_qs(
        urllib.parse.urlparse(u).query) for u in urls]
    assert params[0] == {
        "query": [mg.selector("42-1", 3, 25, "runner-3-deep")],
        "start": [str(end_ns - 7 * 60 * 10**9)],
        "end": [str(end_ns)], "limit": ["5"],
        "direction": ["backward"]}, params[0]
    assert params[1] == {
        "query": [mg.selector("42-1", 3, "all",
                              "runner-3-surface")],
        "start": [str(end_ns - 60 * 60 * 10**9)],
        "end": [str(end_ns)], "limit": ["1"],
        "direction": ["backward"]}, params[1]
    # 7754: WATCHDOG_NOW garbage rejects with exact text
    saved_env = {k: os.environ.get(k) for k in (
        "WATCHDOG_STATUS", "RUNNERS", "WATCHDOG_NOW")}
    os.environ.update(WATCHDOG_STATUS="in_progress", RUNNERS="1",
                      WATCHDOG_NOW="garbage")
    try:
        try:
            mg.main(["x", "watchdog"])
        except SystemExit as e:
            assert str(e) == (
                "REJECT mutmut-grafana-env-invalid "
                "env=WATCHDOG_NOW"), e
        else:
            raise AssertionError("WATCHDOG_NOW garbage must reject")
    finally:
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# [utest->req~req-062~1]
def test_kill_207_g3_grafana_ship_backlog_survivors_exact():
    # group-3 survivors 7682 (backlog += -> =) / 7683 (+= -> -=):
    # two shards each leave an exact unshipped remainder under a
    # 5-byte deep budget; backlog_bytes is their SUM
    import contextlib
    import io
    saved_env = {k: os.environ.get(k) for k in (
        "GROUP", "SHARDS", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT",
        "LOKI_WRITE_TOKEN", "MUTMUT_GRAFANA_TMP",
        "MUTMUT_GRAFANA_DEEP_BUDGET_BYTES")}
    orig_urlopen = mg.urllib.request.urlopen
    class Resp:
        status = 204
        def __enter__(self): return self
        def __exit__(self, *a): pass
    mg.urllib.request.urlopen = lambda req, timeout=0: Resp()
    try:
        with tempfile.TemporaryDirectory() as td:
            for shard, data in ((8, "1234567890"), (9, "1234567")):
                os.makedirs(os.path.join(td, f"s{shard}"))
                with open(os.path.join(td, f"s{shard}", "out"),
                          "w") as fh:
                    fh.write(data)
            with open(os.path.join(td, "progress.md"), "w") as fh:
                fh.write("surface-g3\n")
            os.environ.update(
                GROUP="1", SHARDS="8 9", GITHUB_RUN_ID="42",
                GITHUB_RUN_ATTEMPT="1", LOKI_WRITE_TOKEN="tok",
                MUTMUT_GRAFANA_TMP=td,
                MUTMUT_GRAFANA_DEEP_BUDGET_BYTES="5")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                assert mg.main(["x", "ship"]) == 0
            out_lines = buf.getvalue().splitlines()
            # remainders: s8 10-5=5, s9 7-5=2, sum 7 (mutants
            # report last-only 2 or negative -7)
            assert out_lines[1] == (
                "GRAFANA-SHIP group=1 lines=4 backlog_bytes=7"), \
                buf.getvalue()
    finally:
        mg.urllib.request.urlopen = orig_urlopen
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

# [utest->req~req-062~1]
def test_kill_207_smoke_51969568699_grafana_survivors_exact():
    # subset smoke 51969568699 survivors 7305/7511/7535 (exact
    # diffs enumerated vs main 415438a3 coverage): watchdog
    # repeat-suppression continue, push deadline >= boundary,
    # pending-futures remaining arithmetic
    import threading
    import time as _time
    # 7305 (continue -> break): group 0 silent but inside the
    # repeat window must not stop group 1's first alarm
    lines, state, alarming = mg.watchdog_verdict(
        "42", "in_progress", 1000, {0: 0, 1: 0},
        state={"0": {"alarms": 1, "last_alarm_at": 990,
                     "blind_since": 0}})
    assert lines == [
        "WATCHDOG-ALARM mutmut-surface-silence run=42 group=1 "
        "stream_age_s=1000.0 threshold_s=120 "
        "status=in_progress alarm=1"], lines
    assert state == {
        "0": {"alarms": 1, "last_alarm_at": 990,
              "blind_since": 0},
        "1": {"alarms": 1, "last_alarm_at": 1000,
              "blind_since": 0}}, state
    assert alarming is True
    stream = {"stream": {"job": "mutmut-parallel"},
              "values": [["1", "x"]]}
    # 7511 (>= -> >): elapsed exactly deadline_s when _open
    # rejects converts to the named push-timeout reject; the
    # mutant re-raises the original SystemExit text
    orig_open, orig_mono = mg._open, mg.time.monotonic
    times = iter([100.0, 100.0, 110.0])
    def rejecting_open(req, what, timeout=30):
        raise SystemExit("REJECT original-open")
    mg._open = rejecting_open
    mg.time.monotonic = lambda: next(times)
    try:
        try:
            mg.push_streams([stream], "tok", deadline_s=10)
        except SystemExit as e:
            assert str(e) == (
                "REJECT mutmut-grafana-push-timeout "
                "chunks_sent=?/1 deadline_s=10"), e
        else:
            raise AssertionError(
                "exact-deadline push must reject by name")
    finally:
        mg._open, mg.time.monotonic = orig_open, orig_mono
    # 7535 (remaining = deadline - elapsed -> deadline +
    # elapsed): first chunk takes 0.3s of a 0.4s deadline, the
    # second hangs; the wait must expire at the deadline
    # (~0.4s total), not deadline+elapsed later (~1.0s)
    orig_urlopen = mg.urllib.request.urlopen
    calls = [0]
    class Resp:
        status = 204
        def __enter__(self): return self
        def __exit__(self, *a): pass
    def slow_then_hang(req, timeout=0):
        calls[0] += 1
        threading.Event().wait(0.3 if calls[0] == 1 else 3)
        return Resp()
    mg.urllib.request.urlopen = slow_then_hang
    try:
        big = {"stream": {"job": "mutmut-parallel"},
               "values": [[str(i), "x"] for i in range(1001)]}
        t0 = _time.monotonic()
        try:
            mg.push_streams([big], "tok", deadline_s=0.4)
        except SystemExit as e:
            assert str(e) == (
                "REJECT mutmut-grafana-push-timeout "
                "chunks_sent=?/2 deadline_s=0.4"), e
        else:
            raise AssertionError("pending chunk must time out")
        assert _time.monotonic() - t0 < 0.7, \
            "wait used deadline+elapsed remaining (7535)"
    finally:
        mg.urllib.request.urlopen = orig_urlopen


# [utest->req~req-062~1]
def test_kill_207_smoke_51969568699_partition_exact():
    import re
    root = os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))
    text = open(os.path.join(
        root, "docs/mutmut-survivors-207.md")).read()
    marker = ("## Run 51969568699 subset smoke survivors (16)")
    assert marker in text, \
        "smoke 51969568699 partition section absent (#207)"
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    killed_part, eq_part = section.split(
        "### Equivalent (13)", 1)
    killed = [(int(i), loc) for i, loc in re.findall(
        r"(?m)^- (\d+) ([^\s:]+:\d+)$", killed_part)]
    assert killed == [
        (7305, "tools/mutmut_grafana.py:98"),
        (7511, "tools/mutmut_grafana.py:321"),
        (7535, "tools/mutmut_grafana.py:354")], \
        f"smoke killed rows {killed} (#207)"
    eq_rows = [(int(i), loc) for i, loc, proof in re.findall(
        r"(?m)^- (\d+) ([^\s:]+:\d+): (.+)$", eq_part)
        if proof.strip()]
    assert eq_rows == [
        (2468, "clean/log_agent.py:1761"),
        (2469, "clean/log_agent.py:1761"),
        (2470, "clean/log_agent.py:1761"),
        (3121, "clean/log_agent.py:2082"),
        (3780, "clean/log_agent.py:2593"),
        (4007, "clean/log_agent.py:2690"),
        (5418, "tools/governance_gate.py:481"),
        (5675, "tools/governance_gate.py:673"),
        (6022, "tools/governance_gate.py:961"),
        (6025, "tools/governance_gate.py:961"),
        (6298, "tools/governance_gate.py:1153"),
        (6342, "tools/governance_gate.py:1185"),
        (6710, "tools/governance_gate.py:1473")], \
        f"smoke equivalent rows {eq_rows} (#207)"
    bullets = re.findall(r"(?m)^- ", section)
    assert len(bullets) == 16, \
        f"smoke partition bullets {len(bullets)} (#207)"
    ids = [i for i, _ in killed + eq_rows]
    assert sorted(ids) == [2468, 2469, 2470, 3121, 3780,
                           4007, 5418, 5675, 6022, 6025,
                           6298, 6342, 6710, 7305, 7511,
                           7535], f"smoke ids {sorted(ids)}"
    assert len(set(ids)) == 16 and \
        not {i for i, _ in killed} & {i for i, _ in eq_rows}, \
        "smoke partition overlap (#207)"
    assert "16 = 3 killed + 13 equivalent" in section, \
        "smoke partition arithmetic absent (#207)"


if __name__ == "__main__":
    test_mutmut_named_silence_verdict()
    test_mutmut_grafana()
    test_cli_missing_env_named_reject_217()
    test_mutmut_grafana_rejects_224()
    test_mutmut219_grafana_exact(); test_mutmut219_survivors_grafana_exact(); test_mutmut207_grafana_exact(); test_mutmut_grafana_heartbeat_and_push_deadline_361(); test_mutmut_watchdog_silence_alarm(); test_mutmut_shipper_throughput_374(); test_mutmut_grafana_branch_coverage_361(); test_mutmut207c_grafana_exact()
    test_mutmut_shipper_bounded_async_delta()
    test_heartbeat_gap_query_within_loki_limit()
    test_baseline_fixture_isolation_393()
    test_kill207_grafana_heartbeat_verdict_exact()
    test_kill207_grafana_tail_peek_boundaries()
    test_kill207_grafana_push_chunk_boundaries()
    test_kill207_grafana_push_deadline_exact()
    test_kill207_grafana_query_exact()
    test_kill207_grafana_prove_heartbeat_boundaries()
    test_kill207_grafana_ship_verdict_exact()
    test_kill207_grafana_watchdog_cli_exact()
    test_mutmut_207_grafana_kill_partition_exact()
    test_kill_207_g3_grafana_push_survivors_exact()
    test_kill_207_g3_grafana_query_survivors_exact()
    test_kill_207_g3_grafana_ship_backlog_survivors_exact()
    test_kill_207_smoke_51969568699_grafana_survivors_exact()
    test_kill_207_smoke_51969568699_partition_exact()
