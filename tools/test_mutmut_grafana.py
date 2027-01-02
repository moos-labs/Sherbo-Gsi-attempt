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
                          LOKI_WRITE_TOKEN="wtok-409", LOKI_READ_TOKEN="r",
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
        assert len(out_lines) == 3 and out_lines[0].startswith(
            "heartbeat group=1 verdict=mutmut-heartbeat-start "
            "age_s=0 bound_s=120 ts="), buf.getvalue()
        assert out_lines[1] == ("GRAFANA-SHIP group=1 lines=4 "
            "backlog_bytes=0"), \
            buf.getvalue()
        assert out_lines[2].startswith(
            "diag=heartbeat group=1 "), buf.getvalue()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert mg.main(["x", "prove"]) == 0
        assert buf.getvalue() == (
            "GRAFANA-PROVE group=1 surface=4 deep=1 shards=8:1\n"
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
        assert surface_shipped[3].startswith(
            "diag=heartbeat group=1 "), surface_shipped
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
                  GITHUB_RUN_ATTEMPT="3", LOKI_WRITE_TOKEN="wtok-409",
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
        reset_env(RUNNERS="1", LOKI_WRITE_TOKEN="wtok-409",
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
        reset_env(RUNNERS="1", LOKI_WRITE_TOKEN="wtok-409")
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
        reset_env(GROUP="1", SHARDS="8 9", LOKI_WRITE_TOKEN="wtok-409",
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
        assert pushed[0][1] == "wtok-409"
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
                              LOKI_WRITE_TOKEN="wtok-409",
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
                not ship_out[0].splitlines()[1].endswith(
                    "backlog_bytes=0"), ship_out
            assert ship_out[-1].splitlines()[1].endswith(
                "backlog_bytes=0"), ship_out
            assert ship_out[-1].splitlines()[2].startswith(
                "diag=heartbeat group=0 "), ship_out
            got = [l for src, l in shipped_lines()
                   if src == "runner-0-deep"]
            assert got == want, (len(got), len(want))
            surface = [l for src, l in shipped_lines()
                       if src == "runner-0-surface"]
            assert surface[0] == "surface-374" and all(
                l.startswith("heartbeat group=0")
                or l.startswith("diag=heartbeat group=0")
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
            assert len(lines) == 2 and lines[0].startswith(
                "heartbeat group=0 verdict=mutmut-heartbeat-start "
                "age_s=0 bound_s=120 ts="), lines
            assert "deep_lines=0" in lines[0], lines
            assert lines[1].startswith(
                "diag=heartbeat group=0 "), lines
            # second ship, still zero new lines: heartbeat again
            pushed.clear()
            assert mg.main(["x", "ship"]) == 0
            lines = [v[1] for c in pushed
                     for st in c["streams"] for v in st["values"]]
            assert len(lines) == 2 and \
                lines[0].startswith("heartbeat group=0") and \
                lines[1].startswith("diag=heartbeat group=0"), lines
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
                "GRAFANA-SHIP group=1 lines=5 backlog_bytes=7"), \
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
    # subset smoke 51969568699 survivors, re-enumerated
    # on merged main a2f9f157 as 8411/8617/8641 (exact
    # diffs enumerated vs main 415438a3 coverage): watchdog
    # repeat-suppression continue, push deadline >= boundary,
    # pending-futures remaining arithmetic
    import threading
    import time as _time
    # 8411 (continue -> break; smoke 7305): group 0 silent but inside the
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
    # 8617 (>= -> >; smoke 7511): elapsed exactly deadline_s when _open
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
    # 8641 (remaining = deadline - elapsed -> deadline +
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
            "wait used deadline+elapsed remaining (8641)"
    finally:
        mg.urllib.request.urlopen = orig_urlopen


# [utest->req~req-062~1]
def test_kill_207_smoke_51969568699_partition_exact():
    # Machine-readable per-row evidence gate (cubic P2 on
    # #411): every row must carry id, file:line, the exact
    # diff, the individual result and an evidence token, all
    # exact-matched below; arbitrary prose is not proof and
    # a prose-only, altered-diff, altered-evidence or
    # swapped-result row rejects by name (controls at end).
    import re
    root = os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))
    text = open(os.path.join(
        root, "docs/mutmut-survivors-207.md")).read()
    marker = ("## Run 51969568699 subset smoke survivors (16)")
    assert marker in text, \
        "smoke 51969568699 partition section absent (#207)"
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    row_re = re.compile(
        r"(?m)^- (\d+) ([^\s:]+:\d+) diff=`([^`]+)`->`([^`]+)` "
        r"result=(killed|equivalent) evidence=(\S+)"
        r"(?: -- .*)?$")
    kill_ev = ("test_kill_207_smoke_51969568699_"
               "grafana_survivors_exact:red-alone")
    probe_ev = "differential-probe:identical"
    expected = [
        (8411, "tools/mutmut_grafana.py:865", "continue",
         "break", "killed", kill_ev),
        (8617, "tools/mutmut_grafana.py:1088",
         ">= deadline_s", "> deadline_s", "killed", kill_ev),
        (8641, "tools/mutmut_grafana.py:1121",
         "remaining = deadline_s - (",
         "remaining = deadline_s + (", "killed", kill_ev),
        (2468, "clean/log_agent.py:2387", '"kind"',
         '"XXkindXX"', "equivalent", "proof:unread-dict-key"),
        (2469, "clean/log_agent.py:2387", '"heartbeat-gap"',
         '"XXheartbeat-gapXX"', "equivalent",
         "proof:unread-dict-value"),
        (2470, "clean/log_agent.py:2387", '"source"',
         '"XXsourceXX"', "equivalent",
         "proof:unread-dict-key"),
        (3121, "clean/log_agent.py:2699", '"x-ratelimit-reset", ""', '"x-ratelimit-reset", "XXXX"',
         "equivalent", probe_ev),
        (3780, "clean/log_agent.py:3277", "range(13)",
         "range(14)", "equivalent",
         "proof:unreachable-iteration"),
        (4007, "clean/log_agent.py:3386", "hb_stream > 0",
         "hb_stream >= 0", "equivalent",
         "proof:clause-already-decides"),
        (5418, "tools/governance_gate.py:481", 'else ""', 'else "XXXX"', "equivalent", probe_ev),
        (5675, "tools/governance_gate.py:673", 'a.get("at") or ""', 'a.get("at") or "XXXX"',
         "equivalent", probe_ev),
        (6022, "tools/governance_gate.py:969", 'pr.get("body") or ""', 'pr.get("body") or "XXXX"',
         "equivalent", probe_ev),
        (6025, "tools/governance_gate.py:969", '"Red evidence") or ""',
         '"Red evidence") or "XXXX"', "equivalent", probe_ev),
        (6298, "tools/governance_gate.py:1161", 'value or ""', 'value or "XXXX"',
         "equivalent", probe_ev),
        (6342, "tools/governance_gate.py:1193", 'value or ""', 'value or "XXXX"',
         "equivalent", probe_ev),
        (6710, "tools/governance_gate.py:1481", 'run.get("updated_at") or ""',
         'run.get("updated_at") or "XXXX"',
         "equivalent", probe_ev)]
    def validate(sec):
        rows = [(int(i), loc, old, new, result, ev)
                for i, loc, old, new, result, ev
                in row_re.findall(sec)]
        bullets = re.findall(r"(?m)^- ", sec)
        if len(bullets) != 16 or len(rows) != 16:
            return (f"smoke partition machine rows "
                    f"{len(rows)}/16 bullets {len(bullets)} "
                    f"(#207)")
        if rows != expected:
            for got, want in zip(rows, expected):
                if got != want:
                    return (f"smoke partition row evidence "
                            f"{got} != {want} (#207)")
            return "smoke partition row order (#207)"
        ids = [r[0] for r in rows]
        if len(set(ids)) != 16:
            return "smoke partition overlap (#207)"
        if "16 = 3 killed + 13 equivalent" not in sec:
            return "smoke partition arithmetic absent (#207)"
        return None
    reject = validate(section)
    assert reject is None, reject
    # made-to-fail controls: each defect class reds by name
    first = row_re.search(section).group(0)
    for label, bad in (
            ("prose-only", section.replace(
                first, "- 8411 tools/mutmut_grafana.py:865: "
                "trust me, it is killed", 1)),
            ("altered-diff", section.replace(
                "diff=`continue`->`break`",
                "diff=`continue`->`pass`", 1)),
            ("altered-evidence", section.replace(
                "evidence=" + kill_ev,
                "evidence=prose:trust-me", 1)),
            ("swapped-result", section.replace(
                "result=killed", "result=equivalent", 1))):
        assert validate(bad) is not None, \
            f"smoke partition control {label} accepted (#207)"


# [utest->req~req-062~1]
def test_kill_207_smoke_51991224147_grafana_survivors_exact():
    # subset smoke 51991224147 on main 0a99ebb1, shards 0+1:
    # 24 new tools/mutmut_grafana.py survivors, exact diffs
    # from the run checkpoint caches (mutmut-checkpoint-32-0/1,
    # meta run 51991224147 head 0a99ebb1, universe 9296).
    # 22 killable below; 7496/7543 equivalent (partition doc).
    import re, sqlite3
    ts = 1700000000.0
    # 7261/7263: named diag defaults exact (PLAN budget 4000)
    assert mg.DIAG_BUDGET_MS == 4000, mg.DIAG_BUDGET_MS
    assert mg.DIAG_STALL_S == 180, mg.DIAG_STALL_S
    # 7304: shard without a state key defaults state=ok
    sample = {"group": 0, "ts": ts, "prev_ts": ts - 60,
              "clk_tck": 100, "unavailable": {},
              "sampler_failures": [], "shards": [
                  {"shard": 0, "done": 1, "total": 1,
                   "killed": 1, "survived": 0, "suspicious": 0,
                   "timeout": 0, "skipped": 0, "untested": 0,
                   "progress_age_s": 0, "prev_done": 1,
                   "worker": "terminal"}]}
    line = mg.heartbeat_diag_line(sample)
    assert "worker=terminal,state=ok" in line, line
    # 7622: missing duration names the checkpoint reason;
    # 7623: with no reason it names no-checkpoint-yet exact
    sample["unavailable"] = {"checkpoint": "locked"}
    line = mg.heartbeat_diag_line(sample)
    assert "checkpoint_duration_s=unavailable:locked" \
        in line, line
    sample["unavailable"] = {}
    line = mg.heartbeat_diag_line(sample)
    assert ("checkpoint_duration_s="
            "unavailable:no-checkpoint-yet") in line, line
    # 7447/7448: safe name truncates at 24, empty is unknown
    assert mg._diag_safe_name("a" * 30) == "a" * 24
    assert mg._diag_safe_name("") == "unknown"
    assert mg._diag_safe_name("a b!") == "a_b_"
    # 7542: known-CPU other ranks before unknown-CPU other,
    # however large the unknown RSS
    sample["procs"] = [
        {"pid": 201, "name": "known", "state": "R",
         "rss_bytes": 100, "ticks": 30, "prev_ticks": 0,
         "ours": False},
        {"pid": 202, "name": "unknown", "state": "S",
         "rss_bytes": 999999, "ticks": 0, "prev_ticks": None,
         "ours": False}]
    line = mg.heartbeat_diag_line(sample)
    assert ("top_other=known:0.5:100,"
            "unknown:unavailable:sampling:999999") in line, line
    saved_env = dict(os.environ)

    def fake_proc(root, pid, name, state, rss_kb, ticks, cwd,
                  cmdline):
        pdir = os.path.join(root, str(pid))
        os.makedirs(pdir)
        parts = [state] + ["0"] * 21
        parts[11] = str(ticks)
        parts[19] = "940000"
        open(os.path.join(pdir, "stat"), "w").write(
            f"{pid} ({name}) " + " ".join(parts) + "\n")
        open(os.path.join(pdir, "status"), "w").write(
            f"VmRSS:\t{rss_kb} kB\n")
        open(os.path.join(pdir, "cmdline"), "wb").write(
            cmdline.replace(" ", "\0").encode() + b"\0")
        os.symlink(cwd, os.path.join(pdir, "cwd"))

    def fake_system(proc):
        open(os.path.join(proc, "stat"), "w").write(
            "cpu  1 0 1 8 0 0 0 0 0 0\n"
            "cpu0 10 20 30 40 50 60 0 0 0 0\n"
            f"btime {int(ts - 10000)}\n")
        open(os.path.join(proc, "meminfo"), "w").write(
            "MemTotal:       1000 kB\n"
            "MemAvailable:   400 kB\n"
            "SwapTotal:      200 kB\n"
            "SwapFree:       50 kB\n")
        open(os.path.join(proc, "loadavg"), "w").write(
            "1.25 2.50 3.75 1/100 999\n")

    try:
        with tempfile.TemporaryDirectory() as td:
            proc = os.path.join(td, "proc")
            os.makedirs(proc)
            fake_system(proc)
            # 7847-7850 cpu idle+iowait exact, 7907-7909
            # load5 exact key/value (not load15, not None)
            sys_sample = {"unavailable": {},
                          "sampler_failures": []}
            mg._diag_sample_system(proc, sys_sample)
            assert sys_sample["cpu"] == {"cpu0": [210, 90]}, \
                sys_sample
            assert sys_sample["load1"] == 1.25, sys_sample
            assert sys_sample["load5"] == 2.50, sys_sample
            assert sys_sample["load15"] == 3.75, sys_sample
            assert sys_sample["ram_used_bytes"] == 600 * 1024
            # 7800: mutmut cmdline outside a shard dir is ours
            fake_proc(proc, os.getpid() + 100000, "mutmut",
                      "S", 1000, 6000, td,
                      "mutmut run --paths-to-mutate x")
            procs, parents, _btime, reason = \
                mg._diag_sample_procs(proc, td, [0], {})
            assert reason is None and parents == {}, parents
            assert len(procs) == 1 and procs[0]["ours"] is True \
                and procs[0]["shard"] is None, procs
            os.makedirs(os.path.join(td, "s0"))
            # 8019: default proc root is /proc exact;
            # 8016: budget_ms/1000 deadline exact boundary
            seen = {}
            orig_procs = mg._diag_sample_procs
            orig_system = mg._diag_sample_system
            orig_mono = mg.time.monotonic
            mg._diag_sample_procs = lambda root, *a, **k: (
                seen.__setitem__("root", root),
                ([], {}, None, None))[1]
            mg._diag_sample_system = lambda *a, **k: None
            try:
                for key in ("MUTMUT_DIAG_PROC_ROOT",
                            "MUTMUT_DIAG_BUDGET_MS",
                            "MUTMUT_DIAG_STALL_S",
                            "MUTMUT_DIAG_LAUNCH_GRACE_S"):
                    os.environ.pop(key, None)
                line = mg._diag_for_ship(0, [0], td, ts,
                                         {0: ([], None)})
                assert seen["root"] == "/proc", seen
                assert "shards=0:" in line, line
                seen.clear()
                os.environ["MUTMUT_DIAG_BUDGET_MS"] = "100000"
                calls = [0]
                def fake_mono():
                    calls[0] += 1
                    return 0.0 if calls[0] == 1 else 99.95
                mg.time.monotonic = fake_mono
                line = mg._diag_for_ship(0, [0], td, ts,
                                         {0: ([], None)})
                assert seen.get("root") == "/proc", (seen, line)
                assert "shards=0:" in line, line
                assert "unavailable:deadline" not in line, line
            finally:
                mg._diag_sample_procs = orig_procs
                mg._diag_sample_system = orig_system
                mg.time.monotonic = orig_mono
                os.environ.pop("MUTMUT_DIAG_BUDGET_MS", None)
            os.environ["MUTMUT_DIAG_PROC_ROOT"] = proc
            # 8098: launched (not terminal) shard with a
            # missing cache names sampler-unavailable counts
            sdir = os.path.join(td, "s0")
            open(os.path.join(sdir, "launched"), "w").write(
                str(int(ts - 600)))
            out = os.path.join(sdir, "out")
            open(out, "w").write("x\n")
            os.utime(out, (ts, ts))
            line = mg._diag_for_ship(0, [0], td, ts,
                                     {0: ([], 2)})
            assert ("verdict=shard-dead-worker:0,"
                    "sampler-unavailable:shard0-counts") \
                in line, line
            assert "counts=unavailable:cache-missing" in line, \
                line
            # 8178: progress age exactly stall_s is not stalled
            con = sqlite3.connect(
                os.path.join(sdir, ".mutmut-cache"))
            con.execute("CREATE TABLE Mutant (id INTEGER, "
                        "status TEXT)")
            con.executemany(
                "INSERT INTO Mutant VALUES (?, ?)",
                [(0, "ok_killed"), (1, "untested")])
            con.commit(); con.close()
            fake_proc(proc, 111, "mutmut", "S", 1000, 6000,
                      sdir, "python3 /tmp/mutmut_runner.py --enhanced")
            os.utime(out, (ts - 180, ts - 180))
            line = mg._diag_for_ship(0, [0], td, ts,
                                     {0: ([], 2)})
            assert "age_s=180" in line, line
            assert "worker=alive:111:" in line, line
            assert ",state=ok" in line, line
            assert "shard-stalled" not in line, line
            # 8264/8299: truncated backlog/tmp tokens exact
            # digits-plus form, never XX-wrapped
            open(out, "w").write("a\nb\nc\nd\n")
            os.utime(out, (ts, ts))
            orig_cap = mg.DIAG_TMP_ENTRY_CAP
            orig_scan = mg.DIAG_BACKLOG_SCAN_BYTES
            mg.DIAG_TMP_ENTRY_CAP = 1
            mg.DIAG_BACKLOG_SCAN_BYTES = 5
            try:
                line = mg._diag_for_ship(0, [0], td, ts,
                                         {0: ([], 0)})
            finally:
                mg.DIAG_TMP_ENTRY_CAP = orig_cap
                mg.DIAG_BACKLOG_SCAN_BYTES = orig_scan
            assert "backlog_lines=2+ " in line, line
            assert re.search(r"tmp_bytes=\d+\+ ", line), line
            assert "XX" not in line, line
    finally:
        os.environ.clear()
        os.environ.update(saved_env)


# [utest->req~req-062~1]
def test_kill_207_smoke_51991224147_partition_exact():
    # Machine-readable per-row evidence gate: every row must
    # carry id, file:line, the exact diff, the individual
    # result and an evidence token, all exact-matched below;
    # a prose-only, altered-diff, altered-evidence or
    # swapped-result row rejects by name (controls at end).
    # Static exact-match fixture over the doc rows; run
    # provenance and red-alone/probe evidence are recorded
    # in the doc section, not re-executed by this gate.
    import re
    root = os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))
    text = open(os.path.join(
        root, "docs/mutmut-survivors-207.md")).read()
    marker = ("## Run 51991224147 subset smoke survivors (37)")
    assert marker in text, \
        "smoke 51991224147 partition section absent (#207)"
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    row_re = re.compile(
        r"(?m)^- (\d+) ([^\s:]+:\d+) diff=`([^`]+)`->`([^`]+)` "
        r"result=(killed|equivalent) evidence=(\S+)"
        r"(?: -- .*)?$")
    kill_ev = ("test_kill_207_smoke_51991224147_"
               "grafana_survivors_exact:red-alone")
    probe_ev = "differential-probe:identical"
    grafana = "tools/mutmut_grafana.py"
    expected = [
        (7261, grafana + ":65", "DIAG_BUDGET_MS = 4000",
         "DIAG_BUDGET_MS = 4001", "killed", kill_ev),
        (7263, grafana + ":66", "DIAG_STALL_S = 180",
         "DIAG_STALL_S = 181", "killed", kill_ev),
        (7304, grafana + ":97", "shard.get('state', 'ok')",
         "shard.get('state', 'XXokXX')", "killed", kill_ev),
        (7470, grafana + ":185", "cleaned[:24]",
         "cleaned[:25]", "killed", kill_ev),
        (7471, grafana + ":185", 'or "unknown"',
         'or "XXunknownXX"', "killed", kill_ev),
        (7565, grafana + ":249", "else -1", "else +1",
         "killed", kill_ev),
        (7645, grafana + ":280", "reason_key='checkpoint'",
         "reason_key='XXcheckpointXX'", "killed", kill_ev),
        (7646, grafana + ":280",
         "default='no-checkpoint-yet'",
         "default='XXno-checkpoint-yetXX'", "killed", kill_ev),
        (7862, grafana + ":451", '"mutmut" in cmdline',
         '"XXmutmutXX" in cmdline', "killed", kill_ev),
        (7903, grafana + ":481", "values[3] + values[4]",
         "values[4] + values[4]", "killed", kill_ev),
        (7904, grafana + ":481", "values[3] + values[4]",
         "values[3] - values[4]", "killed", kill_ev),
        (7905, grafana + ":481", "values[3] + values[4]",
         "values[3] + values[5]", "killed", kill_ev),
        (7906, grafana + ":481",
         "cpu[parts[0]] = [sum(values),",
         "cpu[parts[0]] = None", "killed", kill_ev),
        (7963, grafana + ":514",
         'sample["load5"] = float(load[1])',
         'sample["XXload5XX"] = float(load[1])',
         "killed", kill_ev),
        (7964, grafana + ":514",
         'sample["load5"] = float(load[1])',
         'sample["load5"] = float(load[2])',
         "killed", kill_ev),
        (7965, grafana + ":514",
         'sample["load5"] = float(load[1])',
         'sample["load5"] = None', "killed", kill_ev),
        (8072, grafana + ":609", "budget_ms / 1000.0",
         "budget_ms / 1001.0", "killed", kill_ev),
        (8075, grafana + ":610",
         'os.environ.get("MUTMUT_DIAG_PROC_ROOT", "/proc")',
         'os.environ.get("MUTMUT_DIAG_PROC_ROOT", "XX/procXX")',
         "killed", kill_ev),
        (8154, grafana + ":673", "(launched or terminal)",
         "(launched and terminal)", "killed", kill_ev),
        (8236, grafana + ":739", "age > stall_s",
         "age >= stall_s", "killed", kill_ev),
        (8322, grafana + ":803", 'f"{backlog_lines}+"',
         'f"XX{backlog_lines}+XX"', "killed", kill_ev),
        (8357, grafana + ":835", 'f"{tmp_bytes}+"',
         'f"XX{tmp_bytes}+XX"', "killed", kill_ev),
        (2468, "clean/log_agent.py:2387", '"kind"',
         '"XXkindXX"', "equivalent", "proof:unread-dict-key"),
        (2469, "clean/log_agent.py:2387", '"heartbeat-gap"',
         '"XXheartbeat-gapXX"', "equivalent",
         "proof:unread-dict-value"),
        (2470, "clean/log_agent.py:2387", '"source"',
         '"XXsourceXX"', "equivalent",
         "proof:unread-dict-key"),
        (3121, "clean/log_agent.py:2699", '"x-ratelimit-reset", ""', '"x-ratelimit-reset", "XXXX"',
         "equivalent", probe_ev),
        (3780, "clean/log_agent.py:3277", "range(13)",
         "range(14)", "equivalent",
         "proof:unreachable-iteration"),
        (4007, "clean/log_agent.py:3386", "hb_stream > 0",
         "hb_stream >= 0", "equivalent",
         "proof:clause-already-decides"),
        (5418, "tools/governance_gate.py:481", 'else ""', 'else "XXXX"', "equivalent", probe_ev),
        (5675, "tools/governance_gate.py:673", 'a.get("at") or ""', 'a.get("at") or "XXXX"',
         "equivalent", probe_ev),
        (6022, "tools/governance_gate.py:969", 'pr.get("body") or ""', 'pr.get("body") or "XXXX"',
         "equivalent", probe_ev),
        (6025, "tools/governance_gate.py:969", '"Red evidence") or ""',
         '"Red evidence") or "XXXX"', "equivalent", probe_ev),
        (6298, "tools/governance_gate.py:1161", 'value or ""', 'value or "XXXX"',
         "equivalent", probe_ev),
        (6342, "tools/governance_gate.py:1193", 'value or ""', 'value or "XXXX"',
         "equivalent", probe_ev),
        (6710, "tools/governance_gate.py:1481", 'run.get("updated_at") or ""',
         'run.get("updated_at") or "XXXX"',
         "equivalent", probe_ev),
        (7519, grafana + ":217",
         '[_diag_unavail(sample, "ram")] * 3',
         '[_diag_unavail(sample, "ram")] * 4',
         "equivalent", probe_ev),
        (7566, grafana + ":249", "else -1", "else -2",
         "equivalent", probe_ev)]
    def validate(sec):
        rows = [(int(i), loc, old, new, result, ev)
                for i, loc, old, new, result, ev
                in row_re.findall(sec)]
        bullets = re.findall(r"(?m)^- ", sec)
        if len(bullets) != 37 or len(rows) != 37:
            return (f"smoke2 partition machine rows "
                    f"{len(rows)}/37 bullets {len(bullets)} "
                    f"(#207)")
        if rows != expected:
            for got, want in zip(rows, expected):
                if got != want:
                    return (f"smoke2 partition row evidence "
                            f"{got} != {want} (#207)")
            return "smoke2 partition row order (#207)"
        ids = [r[0] for r in rows]
        if len(set(ids)) != 37:
            return "smoke2 partition overlap (#207)"
        if "37 = 22 killed + 15 equivalent" not in sec:
            return "smoke2 partition arithmetic absent (#207)"
        return None
    reject = validate(section)
    assert reject is None, reject
    # made-to-fail controls: each defect class reds by name
    first = row_re.search(section).group(0)
    for label, bad in (
            ("prose-only", section.replace(
                first, "- 7261 tools/mutmut_grafana.py:65: "
                "trust me, it is killed", 1)),
            ("altered-diff", section.replace(
                "diff=`DIAG_BUDGET_MS = 4000`"
                "->`DIAG_BUDGET_MS = 4001`",
                "diff=`DIAG_BUDGET_MS = 4000`"
                "->`DIAG_BUDGET_MS = 4002`", 1)),
            ("altered-evidence", section.replace(
                "evidence=" + kill_ev,
                "evidence=prose:trust-me", 1)),
            ("swapped-result", section.replace(
                "result=killed", "result=equivalent", 1))):
        assert validate(bad) is not None, \
            f"smoke2 partition control {label} accepted (#207)"



# [utest->req~req-062~1]
def test_kill_207_smoke_52009530632_grafana_survivors_exact():
    # subset smoke 52009530632 on main b7064bd0, shards 0+1:
    # 9 new tools/mutmut_grafana.py survivors, exact diffs
    # enumerated from the runner universe 9354 (local coverage
    # enumeration 9360, six local-only mutants, grafana offset
    # +5 past line 79; shard ownership line_index mod 32
    # confirms every id). 8 killable below; 7535 equivalent
    # (partition doc).
    import sqlite3
    ts = 1700000000.0
    # 7431: clk_tck key exact; 7432: clk_tck default 100 exact
    proc = {"ticks": 600, "prev_ticks": 0}
    sample = {"ts": ts + 60, "prev_ts": ts, "clk_tck": 50}
    assert mg._diag_proc_cpu(sample, proc) == 20.0, \
        mg._diag_proc_cpu(sample, proc)
    sample = {"ts": ts + 60, "prev_ts": ts}
    assert mg._diag_proc_cpu(sample, proc) == 10.0, \
        mg._diag_proc_cpu(sample, proc)
    # 7669: line-bound rebuild keeps backlog_bytes token exact
    sample = {"group": 0, "ts": ts, "prev_ts": ts - 60,
              "clk_tck": 100, "unavailable": {},
              "sampler_failures": [], "procs": [],
              "backlog_bytes": 123, "backlog_lines": 4,
              "checkpoint_state": "x" * 4000,
              "shards": [
                  {"shard": 0, "done": 1, "total": 1,
                   "killed": 1, "survived": 0, "suspicious": 0,
                   "timeout": 0, "skipped": 0, "untested": 0,
                   "progress_age_s": 0, "prev_done": 1,
                   "worker": "terminal"}]}
    line = mg.heartbeat_diag_line(sample)
    assert ("top_other=unavailable:line-bound "
            "backlog_bytes=123 backlog_lines=4") in line, line
    assert "XX" not in line, line
    # 7686/7687: busy_timeout clamp exact, captured at the
    # PRAGMA the sampler issues (0 past deadline, 250 cap)
    saved_env = dict(os.environ)
    orig_connect = mg.sqlite3.connect
    orig_mono = mg.time.monotonic
    try:
        with tempfile.TemporaryDirectory() as td:
            cache = os.path.join(td, ".mutmut-cache")
            open(cache, "w").write("")
            issued = []

            class FakeCon:
                def execute(self, sql):
                    issued.append(sql)
                    return []

                def set_progress_handler(self, fn, n):
                    pass

                def close(self):
                    pass

            mg.sqlite3.connect = lambda *a, **k: FakeCon()
            mg._diag_shard_counts(
                cache, deadline=orig_mono() + 10)
            assert "PRAGMA busy_timeout=250" in issued, issued
            issued.clear()
            calls = [0]

            def fake_mono():
                calls[0] += 1
                return 999.0 if calls[0] == 1 else 1000.01

            mg.time.monotonic = fake_mono
            mg._diag_shard_counts(cache, deadline=1000.0)
            assert "PRAGMA busy_timeout=0" in issued, issued
            mg.time.monotonic = orig_mono
            mg.sqlite3.connect = orig_connect
            # 8232: worker age exact seconds, never None;
            # 8319/8320: backlog_bytes sampled exact, never
            # XX-keyed or None
            proc_root = os.path.join(td, "proc")
            os.makedirs(proc_root)
            open(os.path.join(proc_root, "stat"), "w").write(
                "cpu  1 0 1 8 0 0 0 0 0 0\n"
                "cpu0 10 20 30 40 50 60 0 0 0 0\n"
                f"btime {int(ts - 10000)}\n")
            open(os.path.join(proc_root, "meminfo"), "w").write(
                "MemTotal:       1000 kB\n"
                "MemAvailable:   400 kB\n"
                "SwapTotal:      200 kB\n"
                "SwapFree:       50 kB\n")
            open(os.path.join(proc_root, "loadavg"), "w").write(
                "1.25 2.50 3.75 1/100 999\n")
            sdir = os.path.join(td, "s0")
            os.makedirs(sdir)
            open(os.path.join(sdir, "launched"), "w").write(
                str(int(ts - 600)))
            out = os.path.join(sdir, "out")
            open(out, "w").write("a\nb\nc\n")
            os.utime(out, (ts, ts))
            con = sqlite3.connect(
                os.path.join(sdir, ".mutmut-cache"))
            con.execute("CREATE TABLE Mutant (id INTEGER, "
                        "status TEXT)")
            con.executemany(
                "INSERT INTO Mutant VALUES (?, ?)",
                [(0, "ok_killed"), (1, "untested")])
            con.commit(); con.close()
            pdir = os.path.join(proc_root, "111")
            os.makedirs(pdir)
            parts = ["S"] + ["0"] * 21
            parts[11] = "6000"
            parts[19] = "940000"
            open(os.path.join(pdir, "stat"), "w").write(
                "111 (mutmut) " + " ".join(parts) + "\n")
            open(os.path.join(pdir, "status"), "w").write(
                "VmRSS:\t1000 kB\n")
            open(os.path.join(pdir, "cmdline"), "wb").write(
                b"python3\0/tmp/mutmut_runner.py\0--enhanced\0")
            os.symlink(sdir, os.path.join(pdir, "cwd"))
            for key in ("MUTMUT_DIAG_BUDGET_MS",
                        "MUTMUT_DIAG_STALL_S",
                        "MUTMUT_DIAG_LAUNCH_GRACE_S"):
                os.environ.pop(key, None)
            os.environ["MUTMUT_DIAG_PROC_ROOT"] = proc_root
            line = mg._diag_for_ship(0, [0], td, ts,
                                     {0: ([], 0)})
            assert "worker=alive:111:600,state=ok" in line, \
                line
            assert "backlog_bytes=6 backlog_lines=3" in line, \
                line
            assert "XX" not in line, line
    finally:
        mg.sqlite3.connect = orig_connect
        mg.time.monotonic = orig_mono
        os.environ.clear()
        os.environ.update(saved_env)


# [utest->req~req-062~1]
def test_kill_207_smoke_52009530632_partition_exact():
    # Machine-readable per-row evidence gate: every row must
    # carry id, file:line, the exact diff, the individual
    # result and an evidence token, all exact-matched below;
    # a prose-only, altered-diff, altered-evidence or
    # swapped-result row rejects by name (controls at end).
    # Rows are also bound outside the doc: the old-side diff
    # fragment must sit on the exact cited source line (a
    # stale row reds when source moves), shard counts must
    # sum to the 9354 universe and 22 survivors, and the
    # live-log record must carry the same survivor id set
    # with liveness claimed only for diag-bearing checks
    # (diag_n=0 / Loki-error checks are unobserved). The
    # smoke itself is not re-executed here; red-alone/probe
    # evidence and the fresh exact proof stay as recorded.
    import re
    root = os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))
    text = open(os.path.join(
        root, "docs/mutmut-survivors-207.md")).read()
    record = open(os.path.join(
        root, "docs/live-log-records/52009530632.md")).read()
    sources = {p: open(os.path.join(root, p)).readlines()
               for p in ("tools/mutmut_grafana.py",
                         "clean/log_agent.py",
                         "tools/governance_gate.py")}
    marker = ("## Run 52009530632 subset smoke survivors (22)")
    assert marker in text, \
        "smoke 52009530632 partition section absent (#207)"
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    row_re = re.compile(
        r"(?m)^- (\d+) ([^\s:]+:\d+) diff=`([^`]+)`->`([^`]+)` "
        r"result=(killed|equivalent) evidence=(\S+)"
        r"(?: -- .*)?$")
    kill_ev = ("test_kill_207_smoke_52009530632_"
               "grafana_survivors_exact:red-alone")
    probe_ev = "differential-probe:identical"
    grafana = "tools/mutmut_grafana.py"
    expected = [
        (7431, grafana + ":161",
         'sample.get("clk_tck", 100)',
         'sample.get("XXclk_tckXX", 100)', "killed", kill_ev),
        (7432, grafana + ":161",
         'sample.get("clk_tck", 100)',
         'sample.get("clk_tck", 101)', "killed", kill_ev),
        (7669, grafana + ":289", '+ " backlog_bytes=" + rest',
         '+ "XX backlog_bytes=XX" + rest', "killed", kill_ev),
        (7686, grafana + ":322", "busy_ms = max(0, min(250, int(",
         "busy_ms = max(1, min(250, int(", "killed", kill_ev),
        (7687, grafana + ":322", "busy_ms = max(0, min(250, int(",
         "busy_ms = max(0, min(251, int(", "killed", kill_ev),
        (8232, grafana + ":708", 'row["worker_age_s"] = (',
         'row["worker_age_s"] = None', "killed", kill_ev),
        (8319, grafana + ":776",
         'sample["backlog_bytes"] = backlog_bytes',
         'sample["XXbacklog_bytesXX"] = backlog_bytes',
         "killed", kill_ev),
        (8320, grafana + ":776",
         'sample["backlog_bytes"] = backlog_bytes',
         'sample["backlog_bytes"] = None', "killed", kill_ev),
        (2468, "clean/log_agent.py:2387", '"kind"',
         '"XXkindXX"', "equivalent", "proof:unread-dict-key"),
        (2469, "clean/log_agent.py:2387", '"heartbeat-gap"',
         '"XXheartbeat-gapXX"', "equivalent",
         "proof:unread-dict-value"),
        (2470, "clean/log_agent.py:2387", '"source"',
         '"XXsourceXX"', "equivalent",
         "proof:unread-dict-key"),
        (3121, "clean/log_agent.py:2699", '"x-ratelimit-reset", ""', '"x-ratelimit-reset", "XXXX"',
         "equivalent", probe_ev),
        (3780, "clean/log_agent.py:3277", "range(13)",
         "range(14)", "equivalent",
         "proof:unreachable-iteration"),
        (4007, "clean/log_agent.py:3386", "hb_stream > 0",
         "hb_stream >= 0", "equivalent",
         "proof:clause-already-decides"),
        (5418, "tools/governance_gate.py:481", 'else ""', 'else "XXXX"', "equivalent", probe_ev),
        (5675, "tools/governance_gate.py:673", 'a.get("at") or ""', 'a.get("at") or "XXXX"',
         "equivalent", probe_ev),
        (6022, "tools/governance_gate.py:969", 'pr.get("body") or ""', 'pr.get("body") or "XXXX"',
         "equivalent", probe_ev),
        (6025, "tools/governance_gate.py:969", '"Red evidence") or ""',
         '"Red evidence") or "XXXX"', "equivalent", probe_ev),
        (6298, "tools/governance_gate.py:1161", 'value or ""', 'value or "XXXX"',
         "equivalent", probe_ev),
        (6342, "tools/governance_gate.py:1193", 'value or ""', 'value or "XXXX"',
         "equivalent", probe_ev),
        (6710, "tools/governance_gate.py:1481", 'run.get("updated_at") or ""',
         'run.get("updated_at") or "XXXX"',
         "equivalent", probe_ev),
        (7535, grafana + ":226",
         'our = [_diag_unavail(sample, "procs")] * 4',
         'our = [_diag_unavail(sample, "procs")] * 5',
         "equivalent", probe_ev)]
    def validate(sec, rec=record, src=sources):
        rows = [(int(i), loc, old, new, result, ev)
                for i, loc, old, new, result, ev
                in row_re.findall(sec)]
        bullets = re.findall(r"(?m)^- ", sec)
        if len(bullets) != 22 or len(rows) != 22:
            return (f"smoke3 partition machine rows "
                    f"{len(rows)}/22 bullets {len(bullets)} "
                    f"(#207)")
        if rows != expected:
            for got, want in zip(rows, expected):
                if got != want:
                    return (f"smoke3 partition row evidence "
                            f"{got} != {want} (#207)")
            return "smoke3 partition row order (#207)"
        ids = [r[0] for r in rows]
        if len(set(ids)) != 22:
            return "smoke3 partition overlap (#207)"
        if "22 = 8 killed + 14 equivalent" not in sec:
            return "smoke3 partition arithmetic absent (#207)"
        split = (sum(r[4] == "killed" for r in rows),
                 sum(r[4] == "equivalent" for r in rows))
        if split != (8, 14):
            return f"smoke3 partition split {split} (#207)"
        flat = " ".join(sec.split())
        for token in ("Subset smoke run 52009530632 on main "
                      "`b7064bd0`",
                      "universe 9354 exact both shards",
                      "terminal comment 8104518537",
                      "full mutmut job log 160808678882"):
            if token not in flat:
                return (f"smoke3 partition provenance "
                        f"{token!r} absent (#207)")
        shards = [(int(n), int(k), int(sv), int(sk))
                  for n, k, sv, sk in re.findall(
                      r"shard ([01]) killed (\d+) "
                      r"survived (\d+) skipped (\d+)", flat)]
        if ([x[0] for x in shards] != [0, 1]
                or [sum(x[1:]) for x in shards] != [9354, 9354]
                or sum(x[2] for x in shards) != 22):
            return f"smoke3 partition shard sums {shards} (#207)"
        for mid, loc, old_frag, new_frag, _r, _e in rows:
            path, _, line_no = loc.rpartition(":")
            line = src[path][int(line_no) - 1]
            if old_frag not in line or new_frag in line:
                return (f"smoke3 partition stale source "
                        f"{mid} {loc} (#207)")
        for token in ("Run: 52009530632",
                      "Head: b7064bd05c05129740162f658bce21"
                      "da39049f08",
                      "survived17", "survived5"):
            if token not in rec:
                return (f"smoke3 partition record {token!r} "
                        f"absent (#207)")
        rec_ids = set()
        for group in re.findall(
                r"recurring equivalents \(([\d,]+)\)"
                r"|survivors shard0 ([\d,]+)"
                r"|shard1 ([\d,]+), equivalents", rec):
            rec_ids.update(int(x) for g in group if g
                           for x in g.split(","))
        if rec_ids != set(ids):
            return (f"smoke3 partition record survivor set "
                    f"{sorted(rec_ids)} != {sorted(ids)} (#207)")
        for phrase in ("throughout the recorded checks",
                       "at every recorded check",
                       "worker alive/terminal never dead,"):
            if phrase in rec:
                return (f"smoke3 partition record liveness "
                        f"overstated {phrase!r} (#207)")
        for token in ("liveness unobserved",
                      "diag-bearing checks from 21:26:13Z",
                      "21:20:02Z-21:23:42Z"):
            if token not in rec:
                return (f"smoke3 partition record liveness "
                        f"scope {token!r} absent (#207)")
        checks = [ln for ln in rec.splitlines()
                  if ln.startswith("- 2026-")]
        blind = [ln for ln in checks
                 if 'diag_n=0"' in ln or "loki_err=" in ln]
        seen = [ln for ln in checks if "worker=" in ln]
        if (len(checks) != 15 or len(blind) != 4
                or any("worker=" in ln for ln in blind)
                or len(seen) != 10
                or any(not re.search(r"diag_n=[1-9]\d*", ln)
                       for ln in seen)):
            return (f"smoke3 partition record checks "
                    f"{len(checks)}/{len(blind)}/{len(seen)} "
                    f"(#207)")
        return None
    reject = validate(section)
    assert reject is None, reject
    # made-to-fail controls: each defect class reds by name
    first = row_re.search(section).group(0)
    for label, bad in (
            ("prose-only", section.replace(
                first, "- 7431 tools/mutmut_grafana.py:161: "
                "trust me, it is killed", 1)),
            ("altered-diff", section.replace(
                'diff=`sample.get("clk_tck", 100)`'
                '->`sample.get("XXclk_tckXX", 100)`',
                'diff=`sample.get("clk_tck", 100)`'
                '->`sample.get("XXclk_tckXX", 101)`', 1)),
            ("altered-evidence", section.replace(
                "evidence=" + kill_ev,
                "evidence=prose:trust-me", 1)),
            ("swapped-result", section.replace(
                "result=killed", "result=equivalent", 1)),
            ("altered-provenance", section.replace(
                "killed 297 survived 17",
                "killed 298 survived 17", 1))):
        assert validate(bad) is not None, \
            f"smoke3 partition control {label} accepted (#207)"
    stale = {k: list(v) for k, v in sources.items()}
    stale["tools/mutmut_grafana.py"][160] = "clk = 100\n"
    assert validate(section, src=stale) is not None, \
        "smoke3 partition control stale-source accepted (#207)"
    assert validate(section, rec=record.replace(
        "shard0 7431,", "shard0 7439,", 1)) is not None, \
        "smoke3 partition control fabricated-record accepted"
    assert validate(section.replace(
        "shard 1\nkilled 281", "shard 0\nkilled 281", 1)
        ) is not None, \
        "smoke3 partition control duplicate-shard accepted"
    assert validate(section, rec=record.replace(
        "diag_n=20", "diag_n=absent", 1)) is not None, \
        "smoke3 partition control worker-no-diag accepted"
    assert validate(section, rec=record.replace(
        "liveness unobserved",
        "worker alive/terminal throughout the recorded "
        "checks", 1)) is not None, \
        "smoke3 partition control overstated-liveness accepted"

# [utest->req~req-058~1,req~req-062~1]
def test_heartbeat_diag_409_exact():
    # Diagnostic heartbeat (Muhammad 2026-12-26): one bounded
    # key=value diag line per ship cycle naming per-shard
    # progress/age/rate/ETA/worker, cpu/RAM/swap/load, our and
    # top-other processes, shipper backlog/push, checkpoint,
    # disk/tmp/cache and elapsed. Made-to-fail controls: a
    # stalled shard and a dead worker are named in the diag
    # verdict (never masked by heartbeat verdict=ok), sampler
    # failure is a named unavailable field, and sampling never
    # blocks or fails the ship. Red on base: no diag formatter.
    import copy
    ts = 1700000000.0
    sample = {
        "group": 0, "ts": ts, "elapsed_s": 3600, "sampler_ms": 12,
        "prev_ts": ts - 60, "clk_tck": 100,
        "shards": [
            {"shard": 0, "done": 100, "total": 200, "killed": 90,
             "survived": 5, "suspicious": 1, "timeout": 4,
             "skipped": 8000, "untested": 100,
             "progress_age_s": 30, "prev_done": 40,
             "worker": "alive", "worker_pid": 111,
             "worker_age_s": 600, "state": "ok"},
            {"shard": 1, "done": 200, "total": 200, "killed": 190,
             "survived": 10, "suspicious": 0, "timeout": 0,
             "skipped": 8000, "untested": 0,
             "progress_age_s": 5, "prev_done": 200,
             "worker": "terminal", "worker_pid": None,
             "worker_age_s": None, "state": "terminal"}],
        "cpu": {"cpu0": [1000, 800], "cpu1": [1000, 900]},
        "cpu_prev": {"cpu0": [0, 0], "cpu1": [0, 500]},
        "ram_used_bytes": 1073741824,
        "ram_total_bytes": 16106127360,
        "swap_used_bytes": 0, "swap_total_bytes": 2147483648,
        "load1": 1.0, "load5": 0.5, "load15": 0.25,
        "procs": [
            {"pid": 111, "name": "mutmut", "state": "S",
             "rss_bytes": 1000000, "ticks": 6000,
             "prev_ticks": 0, "ours": True},
            {"pid": 112, "name": "pytest", "state": "R",
             "rss_bytes": 2000000, "ticks": 3000,
             "prev_ticks": 0, "ours": True},
            {"pid": 201, "name": "chrome", "state": "R",
             "rss_bytes": 5000000, "ticks": 12000,
             "prev_ticks": 0, "ours": False},
            {"pid": 202, "name": "systemd", "state": "S",
             "rss_bytes": 100000, "ticks": 600,
             "prev_ticks": 0, "ours": False}],
        "backlog_bytes": 123, "backlog_lines": 4,
        "last_push_ms": 250, "push_fails": 0,
        "checkpoint_state": "done", "checkpoint_age_s": 120,
        "checkpoint_duration_s": 45,
        "disk_free_bytes": 999, "tmp_bytes": 888,
        "cache_bytes": 777, "unavailable": {},
        "sampler_failures": []}
    want = (
        "diag=heartbeat group=0 ts=2023-11-14T22:13:20Z "
        "elapsed_s=3600 verdict=ok "
        "shards=0:100/200,k=90,surv=5,sus=1,to=4,skip=8000,"
        "un=100,age_s=30,rate_min=60.0,eta_s=100,"
        "worker=alive:111:600,state=ok;"
        "1:200/200,k=190,surv=10,sus=0,to=0,skip=8000,un=0,"
        "age_s=5,rate_min=0.0,eta_s=0,worker=terminal,"
        "state=terminal "
        "cpu=cpu0:20,cpu1:60 ram_used_bytes=1073741824 "
        "ram_total_bytes=16106127360 ram_pct=7 "
        "swap_used_bytes=0 swap_total_bytes=2147483648 "
        "load1=1.00 load5=0.50 load15=0.25 our_count=2 "
        "our_cpu_pct=150.0 our_rss_bytes=3000000 "
        "our_states=R:1,S:1,D:0,Z:0 "
        "top_other=chrome:200.0:5000000,systemd:10.0:100000 "
        "backlog_bytes=123 backlog_lines=4 last_push_ms=250 "
        "push_fails=0 checkpoint_state=done "
        "checkpoint_age_s=120 checkpoint_duration_s=45 "
        "disk_free_bytes=999 tmp_bytes=888 cache_bytes=777 "
        "sampler_ms=12")
    got = mg.heartbeat_diag_line(sample)
    assert got == want, (got, want)
    # exact schema: one line, bounded, key order exact
    keys = [t.split("=", 1)[0] for t in got.split()]
    assert keys == [
        "diag", "group", "ts", "elapsed_s", "verdict", "shards",
        "cpu", "ram_used_bytes", "ram_total_bytes", "ram_pct",
        "swap_used_bytes", "swap_total_bytes", "load1", "load5",
        "load15", "our_count", "our_cpu_pct", "our_rss_bytes",
        "our_states", "top_other", "backlog_bytes",
        "backlog_lines", "last_push_ms", "push_fails",
        "checkpoint_state", "checkpoint_age_s",
        "checkpoint_duration_s", "disk_free_bytes", "tmp_bytes",
        "cache_bytes", "sampler_ms"], keys
    assert "\n" not in got and len(got) <= 3500, len(got)
    # stalled shard named, never verdict=ok
    stalled = copy.deepcopy(sample)
    stalled["shards"][0]["progress_age_s"] = 999
    stalled["shards"][0]["state"] = "stalled"
    line = mg.heartbeat_diag_line(stalled)
    assert "verdict=shard-stalled:0" in line, line
    assert "age_s=999" in line and "state=stalled" in line, line
    # dead worker named
    dead = copy.deepcopy(sample)
    dead["shards"][0].update(worker="dead", worker_pid=None,
                             worker_age_s=None,
                             state="dead-worker")
    line = mg.heartbeat_diag_line(dead)
    assert "verdict=shard-dead-worker:0" in line, line
    assert "worker=dead,state=dead-worker" in line, line
    # sampler failure named unavailable fields + verdict
    failed = copy.deepcopy(sample)
    failed["cpu"] = None
    failed["shards"][1].update(
        done=None, worker="alive", worker_pid=113,
        worker_age_s=10, state="unavailable:cache-locked")
    failed["unavailable"] = {"cpu": "proc-stat-missing",
                             "shard1-counts": "cache-locked"}
    failed["sampler_failures"] = ["cpu", "shard1-counts"]
    line = mg.heartbeat_diag_line(failed)
    assert "cpu=unavailable:proc-stat-missing" in line, line
    assert ("1:counts=unavailable:cache-locked,age_s=5,"
            "rate_min=unavailable:cache-locked,"
            "eta_s=unavailable:cache-locked,"
            "worker=alive:113:10,"
            "state=unavailable:cache-locked") in line, line
    assert ("verdict=sampler-unavailable:cpu,shard1-counts"
            in line), line
    # first cycle: sampling unavailable, verdict still ok;
    # zero-rate and reset rates named; empty proc sets exact
    first = copy.deepcopy(sample)
    first["prev_ts"] = None
    first["cpu_prev"] = None
    for shard in first["shards"]:
        shard["prev_done"] = None
    for proc in first["procs"]:
        proc["prev_ticks"] = None
    line = mg.heartbeat_diag_line(first)
    assert "verdict=ok" in line, line
    assert "cpu=unavailable:sampling" in line, line
    assert "rate_min=unavailable:sampling" in line, line
    assert "eta_s=unavailable:sampling" in line, line
    assert "our_cpu_pct=unavailable:sampling" in line, line
    assert "top_other=chrome:unavailable:sampling:5000000" \
        in line, line
    zero = copy.deepcopy(sample)
    zero["shards"][0]["prev_done"] = 100
    line = mg.heartbeat_diag_line(zero)
    assert "rate_min=0.0,eta_s=unavailable:zero-rate" in line, \
        line
    reset = copy.deepcopy(sample)
    reset["shards"][0]["prev_done"] = 150
    line = mg.heartbeat_diag_line(reset)
    assert "rate_min=unavailable:reset" in line, line
    assert "eta_s=unavailable:reset" in line, line
    # #477 ETA shape: non-owned pre-marked skipped, so
    # untested is owned-only (done=60 total=296 skip=9000
    # un=236, prev_done=59, rate 1.0/min) and ETA is
    # 236*60=14160 exact, never scaled by skipped.
    smoke_eta = copy.deepcopy(sample)
    smoke_eta["shards"][0].update(
        done=60, total=296, killed=60, survived=0,
        suspicious=0, timeout=0, skipped=9000, untested=236,
        prev_done=59)
    line = mg.heartbeat_diag_line(smoke_eta)
    assert "0:60/296,k=60,surv=0,sus=0,to=0,skip=9000," \
        "un=236,age_s=30,rate_min=1.0,eta_s=14160," in line, \
        line
    # smoke 51991224147 our_cpu shape: pytest children churn
    # every mutant, so a proc spawned since prev_ts has no
    # prev_ticks; that one new proc must not poison the sum
    # to unavailable:sampling (101/113 lines). Its ticks all
    # accrued inside the interval: 3000 ticks/100clk over
    # 60s = 50.0, plus 100.0+50.0 sampled = 200.0 exact.
    churn = copy.deepcopy(sample)
    churn["btime"] = ts - 10000
    churn["procs"].append(
        {"pid": 115, "name": "pytest", "state": "R",
         "rss_bytes": 500000, "ticks": 3000,
         "prev_ticks": None, "ours": True,
         "start_ticks": 997000})
    line = mg.heartbeat_diag_line(churn)
    assert "our_count=3 our_cpu_pct=200.0" in line, line
    # pid reuse: prev_ticks from a dead incarnation, start
    # after prev_ts -> total ticks, never a negative delta
    churn["procs"][4]["prev_ticks"] = 99999
    line = mg.heartbeat_diag_line(churn)
    assert "our_count=3 our_cpu_pct=200.0" in line, line
    # a proc older than prev_ts with no prev sample stays
    # honestly unavailable, never a fabricated delta
    churn["procs"][4].update(prev_ticks=None,
                             start_ticks=940000)
    line = mg.heartbeat_diag_line(churn)
    assert "our_cpu_pct=unavailable:sampling" in line, line
    empty = copy.deepcopy(sample)
    empty["procs"] = []
    line = mg.heartbeat_diag_line(empty)
    assert "our_count=0 our_cpu_pct=0.0 our_rss_bytes=0" in line
    assert "our_states=R:0,S:0,D:0,Z:0 top_other=none" in line
    # unavailable scalar fields keep exact schema positions
    bare = {"group": 3, "ts": ts, "shards": [],
            "unavailable": {"elapsed_s": "deadline",
                            "cpu": "deadline", "ram": "deadline",
                            "swap": "deadline", "load": "deadline",
                            "procs": "deadline",
                            "backlog": "deadline",
                            "last_push_ms": "no-push-yet",
                            "checkpoint": "deadline",
                            "disk": "deadline", "tmp": "deadline",
                            "cache": "deadline",
                            "sampler_ms": "deadline"},
            "sampler_failures": ["deadline"],
            "checkpoint_state": "idle", "push_fails": 0}
    line = mg.heartbeat_diag_line(bare)
    assert "verdict=sampler-unavailable:deadline" in line, line
    assert "elapsed_s=unavailable:deadline" in line, line
    assert "shards=none" in line, line
    assert "ram_used_bytes=unavailable:deadline" in line, line
    assert "load1=unavailable:deadline" in line, line
    assert "our_count=unavailable:deadline" in line, line
    assert "top_other=unavailable:deadline" in line, line
    assert "backlog_bytes=unavailable:deadline" in line, line
    assert "last_push_ms=unavailable:no-push-yet" in line, line
    assert "checkpoint_age_s=unavailable:deadline" in line, line
    assert "disk_free_bytes=unavailable:deadline" in line, line
    assert "sampler_ms=unavailable:deadline" in line, line
    # bound: 8 shards + 32 cpus stays one bounded line
    wide = copy.deepcopy(sample)
    wide["shards"] = [dict(sample["shards"][0], shard=n)
                      for n in range(8)]
    wide["cpu"] = {f"cpu{n}": [1000, 500] for n in range(32)}
    wide["cpu_prev"] = {f"cpu{n}": [0, 0] for n in range(32)}
    line = mg.heartbeat_diag_line(wide)
    assert len(line) <= 3500 and "\n" not in line, len(line)

    # ship integration: fake /proc + caches, dead shard named,
    # ship still succeeds; second cycle rate/cpu/push numeric
    import contextlib, io, sqlite3, subprocess
    saved_env = dict(os.environ)
    orig_push, orig_time = mg.push_streams, mg.time.time
    pushed = []
    clock = {"now": ts}
    mg.push_streams = lambda s, t: (
        pushed.extend(l for x in s for _t, l in x["values"]),
        sum(len(x["values"]) for x in s))[1]
    mg.time.time = lambda: clock["now"]

    def fake_proc(root, pid, name, state, rss_kb, ticks, cwd,
                  cmdline):
        pdir = os.path.join(root, str(pid))
        os.makedirs(pdir)
        parts = [state] + ["0"] * 21
        parts[11] = str(ticks)
        parts[12] = "0"
        parts[19] = str(940000)
        open(os.path.join(pdir, "stat"), "w").write(
            f"{pid} ({name}) " + " ".join(parts) + "\n")
        open(os.path.join(pdir, "status"), "w").write(
            f"Name:\t{name}\nState:\t{state}\n"
            f"VmRSS:\t{rss_kb} kB\n")
        open(os.path.join(pdir, "cmdline"), "wb").write(
            cmdline.replace(" ", "\0").encode() + b"\0")
        os.symlink(cwd, os.path.join(pdir, "cwd"))

    def cache(path, statuses):
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE Mutant (id INTEGER, "
                    "status TEXT)")
        con.executemany("INSERT INTO Mutant VALUES (?, ?)",
                        list(enumerate(statuses)))
        con.commit(); con.close()

    try:
        with tempfile.TemporaryDirectory() as td:
            proc = os.path.join(td, "proc")
            os.makedirs(proc)
            open(os.path.join(proc, "stat"), "w").write(
                "cpu  1 0 1 8 0 0 0 0 0 0\n"
                "cpu0 500 0 500 4000 0 0 0 0 0 0\n"
                "cpu1 500 0 500 4500 0 0 0 0 0 0\n"
                f"btime {int(ts - 10000)}\n")
            open(os.path.join(proc, "meminfo"), "w").write(
                "MemTotal:       15728640 kB\n"
                "MemAvailable:   14680064 kB\n"
                "SwapTotal:       2097152 kB\n"
                "SwapFree:        2097152 kB\n")
            open(os.path.join(proc, "loadavg"), "w").write(
                "1.00 0.50 0.25 1/100 999\n")
            for shard, statuses in (
                    (0, ["ok_killed"] * 90 + ["bad_survived"] * 5
                     + ["suspicious"] + ["bad_timeout"] * 4
                     + ["skipped"] * 10 + ["untested"] * 100),
                    (1, ["ok_killed"] * 50 + ["untested"] * 50)):
                sdir = os.path.join(td, f"s{shard}")
                os.makedirs(sdir)
                cache(os.path.join(sdir, ".mutmut-cache"),
                      statuses)
                open(os.path.join(sdir, "launched"), "w").write(
                    str(int(ts - 600)))
                out = os.path.join(sdir, "out")
                open(out, "w").write("deep-a\n" * 50)
                os.utime(out, (ts - 999, ts - 999))
            fake_proc(proc, 111, "mutmut", "S", 1000, 6000,
                      os.path.join(td, "s0"),
                      "python3 /tmp/mutmut_runner.py --enhanced "
                      "--paths-to-mutate x")
            fake_proc(proc, 112, "pytest", "R", 2000, 3000,
                      os.path.join(td, "s0"),
                      "python3 /tmp/mutmut_runner.py")
            fake_proc(proc, 201, "chrome", "R", 5000, 12000,
                      td, "chrome --type=renderer")
            # malformed / vanished proc entries never fail ship
            os.makedirs(os.path.join(proc, "999"))
            open(os.path.join(proc, "999", "stat"), "w").write(
                "garbage\n")
            os.makedirs(os.path.join(proc, "notapid"))
            open(os.path.join(td, "progress.md"), "w").write(
                "surface-a\n")
            open(os.path.join(td, "checkpoint.state"),
                 "w").write("done\n")
            open(os.path.join(td, "checkpoint.timing"),
                 "w").write(f"{int(ts - 120)} 45\n")
            os.environ.update(
                GROUP="0", SHARDS="0 1",
                MUTMUT_GRAFANA_TMP=td,
                MUTMUT_DIAG_PROC_ROOT=proc,
                MUTMUT_GRAFANA_DEEP_BUDGET_BYTES="10",
                LOKI_WRITE_TOKEN="tok")
            os.environ.pop("MUTMUT_DIAG_BUDGET_MS", None)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                assert mg.main(["x", "ship"]) == 0
            diag = [l for l in pushed
                    if l.startswith("diag=heartbeat ")]
            assert len(diag) == 1, pushed
            # shard0 stalled (age 999, worker alive), shard1
            # dead worker: both named, heartbeat verdict start
            assert "verdict=shard-dead-worker:1," \
                "shard-stalled:0" in diag[0], diag
            assert "0:100/200,k=90,surv=5,sus=1,to=4,skip=10," \
                "un=100,age_s=999" in diag[0], diag
            assert "worker=alive:111:" in diag[0], diag
            assert "worker=dead,state=dead-worker" in diag[0], \
                diag
            assert "cpu=unavailable:sampling" in diag[0], diag
            assert "ram_pct=" in diag[0], diag
            assert "load1=1.00" in diag[0], diag
            assert "our_count=2" in diag[0], diag
            assert "top_other=chrome:" in diag[0], diag
            assert "backlog_bytes=" in diag[0] and \
                "backlog_bytes=0 " not in diag[0], diag
            assert "last_push_ms=unavailable:no-push-yet" \
                in diag[0], diag
            assert "checkpoint_state=done " \
                "checkpoint_age_s=120 " \
                "checkpoint_duration_s=45" in diag[0], diag
            assert "disk_free_bytes=" in diag[0], diag
            assert "cache_bytes=" in diag[0], diag
            assert "elapsed_s=0" in diag[0], diag
            status = open(os.path.join(
                td, "heartbeat-diag.status")).read()
            assert status == diag[0] + "\n", status
            out_lines = buf.getvalue().splitlines()
            assert out_lines[0].startswith("heartbeat group=0")
            assert out_lines[1].startswith("GRAFANA-SHIP ")
            assert out_lines[2] == diag[0], out_lines
            # second cycle: rate/cpu/push stats numeric
            pushed.clear(); clock["now"] += 60
            with contextlib.redirect_stdout(io.StringIO()):
                assert mg.main(["x", "ship"]) == 0
            diag = [l for l in pushed
                    if l.startswith("diag=heartbeat ")][0]
            assert "cpu=cpu0:" in diag, diag
            assert "rate_min=0.0" in diag, diag
            assert "last_push_ms=unavailable" not in diag, diag
            assert "push_fails=0" in diag, diag
            assert "elapsed_s=60" in diag, diag
            # sampler failure: proc root missing, ship succeeds
            os.environ["MUTMUT_DIAG_PROC_ROOT"] = os.path.join(
                td, "no-proc")
            pushed.clear(); clock["now"] += 60
            with contextlib.redirect_stdout(io.StringIO()):
                assert mg.main(["x", "ship"]) == 0
            diag = [l for l in pushed
                    if l.startswith("diag=heartbeat ")][0]
            assert "cpu=unavailable:proc-missing" in diag, diag
            assert "sampler-unavailable:" in diag, diag
            assert "worker=unavailable:proc-missing" in diag, \
                diag
            # bounded timeout: zero budget, named deadline
            os.environ["MUTMUT_DIAG_PROC_ROOT"] = proc
            os.environ["MUTMUT_DIAG_BUDGET_MS"] = "0"
            pushed.clear(); clock["now"] += 60
            with contextlib.redirect_stdout(io.StringIO()):
                assert mg.main(["x", "ship"]) == 0
            diag = [l for l in pushed
                    if l.startswith("diag=heartbeat ")][0]
            assert "verdict=sampler-unavailable:deadline" \
                in diag, diag
            assert "shards=unavailable:deadline" in diag, diag
            # invalid budget env named, ship still succeeds
            os.environ["MUTMUT_DIAG_BUDGET_MS"] = "x"
            pushed.clear(); clock["now"] += 60
            with contextlib.redirect_stdout(io.StringIO()):
                assert mg.main(["x", "ship"]) == 0
            diag = [l for l in pushed
                    if l.startswith("diag=heartbeat ")][0]
            assert "verdict=sampler-unavailable:diag-env" \
                in diag, diag
            os.environ.pop("MUTMUT_DIAG_BUDGET_MS", None)
            # push failure recorded, original reject preserved,
            # next diag names push_fails=1 then resets
            def boom(s, t):
                raise SystemExit(
                    "REJECT mutmut-grafana-push http=500")
            mg.push_streams = boom
            clock["now"] += 60
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    mg.main(["x", "ship"])
                raise AssertionError("failed ship accepted")
            except SystemExit as e:
                assert "mutmut-grafana-push" in str(e), e
            mg.push_streams = lambda s, t: (
                pushed.extend(l for x in s
                              for _t, l in x["values"]),
                sum(len(x["values"]) for x in s))[1]
            pushed.clear(); clock["now"] += 60
            with contextlib.redirect_stdout(io.StringIO()):
                assert mg.main(["x", "ship"]) == 0
            diag = [l for l in pushed
                    if l.startswith("diag=heartbeat ")][0]
            assert "push_fails=1" in diag, diag
            pushed.clear(); clock["now"] += 60
            with contextlib.redirect_stdout(io.StringIO()):
                assert mg.main(["x", "ship"]) == 0
            diag = [l for l in pushed
                    if l.startswith("diag=heartbeat ")][0]
            assert "push_fails=0" in diag, diag
        # corrupt/missing cache + missing out + malformed
        # checkpoint timing named, ship succeeds
        with tempfile.TemporaryDirectory() as td:
            proc = os.path.join(td, "proc")
            os.makedirs(proc)
            open(os.path.join(proc, "stat"), "w").write(
                "cpu0 500 0 500 4000 0 0 0 0 0 0\n"
                f"btime {int(ts - 10000)}\n")
            for shard in (2, 3):
                sdir = os.path.join(td, f"s{shard}")
                os.makedirs(sdir)
                open(os.path.join(sdir, "launched"), "w").write(
                    str(int(ts - 600)))
            open(os.path.join(td, "s2", ".mutmut-cache"),
                 "w").write("not sqlite")
            open(os.path.join(td, "s2", "out"), "w").write("x\n")
            open(os.path.join(td, "checkpoint.timing"),
                 "w").write("garbage\n")
            os.environ.update(
                GROUP="0", SHARDS="2 3",
                MUTMUT_GRAFANA_TMP=td,
                MUTMUT_DIAG_PROC_ROOT=proc,
                LOKI_WRITE_TOKEN="tok")
            os.environ.pop(
                "MUTMUT_GRAFANA_DEEP_BUDGET_BYTES", None)
            pushed.clear(); clock["now"] = ts
            with contextlib.redirect_stdout(io.StringIO()):
                assert mg.main(["x", "ship"]) == 0
            diag = [l for l in pushed
                    if l.startswith("diag=heartbeat ")][0]
            assert "counts=unavailable:cache-unreadable" \
                in diag, diag
            assert "counts=unavailable:cache-missing" in diag, \
                diag
            assert "age_s=unavailable:out-missing" in diag, diag
            assert "ram_used_bytes=unavailable:" in diag, diag
            assert "load1=unavailable:" in diag, diag
            assert "checkpoint_age_s=unavailable:" \
                "checkpoint-timing-invalid" in diag, diag
            assert "sampler-unavailable:" in diag, diag
    finally:
        mg.push_streams, mg.time.time = orig_push, orig_time
        os.environ.clear(); os.environ.update(saved_env)
    # formatter branch controls: cpu delta invalid/sampling,
    # ram total zero, line bound, safe-name truncation
    delta = copy.deepcopy(sample)
    delta["cpu"] = {"cpu0": [1000, 800], "cpu1": [500, 400]}
    delta["cpu_prev"] = {"cpu0": [1000, 800],
                         "cpu1": [1000, 500]}
    line = mg.heartbeat_diag_line(delta)
    assert "cpu=cpu0:unavailable:sampling," \
        "cpu1:unavailable:cpu-delta-invalid" in line, line
    clamped = copy.deepcopy(sample)
    clamped["cpu"] = {"cpu0": [1000, 1200], "cpu1": [1000, 0]}
    clamped["cpu_prev"] = {"cpu0": [0, 0], "cpu1": [0, 500]}
    clamped["procs"][2]["prev_ticks"] = 99999
    line = mg.heartbeat_diag_line(clamped)
    assert "cpu=cpu0:0,cpu1:100" in line, line
    assert "top_other=systemd:10.0:100000," \
        "chrome:unavailable:sampling:5000000" in line, line
    zero_ram = copy.deepcopy(sample)
    zero_ram["ram_used_bytes"] = 0
    zero_ram["ram_total_bytes"] = 0
    line = mg.heartbeat_diag_line(zero_ram)
    assert "ram_pct=unavailable:ram-total-zero" in line, line
    long_line = copy.deepcopy(wide)
    long_line["checkpoint_state"] = "x" * 3000
    long_line["procs"] = [
        {"pid": 201, "name": "a b/c" * 20, "state": "R",
         "rss_bytes": 5, "ticks": 600, "prev_ticks": 0,
         "ours": False}]
    line = mg.heartbeat_diag_line(long_line)
    assert len(line) == 3500, len(line)
    assert "top_other=unavailable:line-bound" in line, line
    # sampler branch controls via direct diag calls: negative
    # budget, mid-sample deadlines, terminal/not-started/alive
    # corrupt-cache states, unknown status, empty cache table,
    # proc stat missing, disk/tmp/backlog bounds, state faults
    saved_env2 = dict(os.environ)
    try:
        with tempfile.TemporaryDirectory() as td:
            proc = os.path.join(td, "proc")
            os.makedirs(proc)
            for shard in (0, 1, 2, 3):
                os.makedirs(os.path.join(td, f"s{shard}"))
                open(os.path.join(td, f"s{shard}", "out"),
                     "w").write("x\n" * 20)
            # shard0 terminal, shard1 not-started, shard2 alive
            # parent + corrupt cache fresh age, shard3 unknown
            # status counts as untested
            open(os.path.join(td, "s0", "launched"), "w").write("1")
            open(os.path.join(td, "s0", "rc"), "w").write("0")
            cache(os.path.join(td, "s0", ".mutmut-cache"),
                  ["ok_killed"])
            open(os.path.join(td, "s2", "launched"), "w").write("1")
            con = sqlite3.connect(
                os.path.join(td, "s2", ".mutmut-cache"))
            con.execute("CREATE TABLE Other (x INTEGER)")
            con.commit(); con.close()
            cache(os.path.join(td, "s3", ".mutmut-cache"),
                  ["weird-status", "ok_killed"])
            open(os.path.join(td, "s3", "launched"), "w").write("1")
            fake_proc(proc, 111, "mutmut", "S", 1000, 6000,
                      os.path.join(td, "s2"),
                      "python3 /tmp/mutmut_runner.py --enhanced")
            fake_proc(proc, 113, "mutmut", "D", 1000, 6000,
                      os.path.join(td, "s3"),
                      "python3 /tmp/mutmut_runner.py --enhanced")
            os.environ.update(MUTMUT_DIAG_PROC_ROOT=proc)
            os.environ.pop("MUTMUT_DIAG_BUDGET_MS", None)
            peeks = {s: ([], 0) for s in (0, 1, 2, 3)}
            line = mg._diag_line_for_ship(0, [0, 1, 2, 3], td,
                                          ts, peeks)
            assert "worker=terminal,state=terminal" in line, line
            assert "worker=not-started,state=not-started" \
                in line, line
            assert "counts=unavailable:cache-unreadable" in line
            assert "state=unavailable:cache-unreadable" in line, \
                line
            assert "3:1/2,k=1" in line and "un=1" in line, line
            assert "worker=alive:111:unavailable:proc-stat" \
                in line, line
            assert "cpu=unavailable:proc-stat-missing" in line
            # cpu-empty stat + garbage meminfo lines named
            open(os.path.join(proc, "stat"), "w").write(
                f"btime {int(ts - 10000)}\n")
            open(os.path.join(proc, "meminfo"), "w").write(
                "garbage-line\nMemTotal: 1024 kB\n")
            line = mg._diag_line_for_ship(0, [0], td, ts,
                                          {0: ([], 0)})
            assert "cpu=unavailable:proc-stat-missing" in line
            assert "ram_used_bytes=unavailable:" \
                "meminfo-incomplete" in line, line
            mark = {"unavailable": {}, "sampler_failures": []}
            mg._diag_mark_unavailable(mark, "deadline", ["cpu"])
            mg._diag_mark_unavailable(mark, "deadline", ["ram"])
            assert mark["sampler_failures"] == ["deadline"], mark
            # negative budget named diag-env
            os.environ["MUTMUT_DIAG_BUDGET_MS"] = "-1"
            line = mg._diag_line_for_ship(0, [0], td, ts,
                                          {0: ([], 0)})
            assert "verdict=sampler-unavailable:diag-env" in line
            os.environ.pop("MUTMUT_DIAG_BUDGET_MS", None)
            # launch grace: fresh launched marker, no worker yet
            # is starting, never dead-worker (cubic PR #410);
            # old marker with no worker stays dead-worker
            open(os.path.join(td, "s1", "launched"), "w").write(
                str(int(ts - 5)))
            line = mg._diag_line_for_ship(0, [1], td, ts,
                                          {1: ([], 0)})
            assert "worker=starting,state=starting" in line, line
            assert "dead-worker" not in line, line
            open(os.path.join(td, "s1", "launched"), "w").write(
                str(int(ts - 10000)))
            line = mg._diag_line_for_ship(0, [1], td, ts,
                                          {1: ([], 0)})
            assert "worker=dead,state=dead-worker" in line, line
            os.remove(os.path.join(td, "s1", "launched"))
            # cache probe honours an expired deadline by name
            counts, reason = mg._diag_shard_counts(
                os.path.join(td, "s0", ".mutmut-cache"),
                deadline=mg.time.monotonic() - 1)
            assert counts is None and reason == "deadline", \
                (counts, reason)
            # invalid launch grace named diag-env
            os.environ["MUTMUT_DIAG_LAUNCH_GRACE_S"] = "-1"
            line = mg._diag_line_for_ship(0, [0], td, ts,
                                          {0: ([], 0)})
            assert "verdict=sampler-unavailable:diag-env" in line
            os.environ.pop("MUTMUT_DIAG_LAUNCH_GRACE_S", None)
            # mid-sample deadlines: after shards, after procs
            orig_mono = mg.time.monotonic
            for seq in ([0.0, 0.0, 10.0], [0.0, 0.0, 0.0, 10.0]):
                ticks = iter(seq)
                mg.time.monotonic = lambda: next(
                    ticks, 10.0)
                try:
                    line = mg._diag_line_for_ship(
                        0, [0], td, ts, {0: ([], 0)})
                finally:
                    mg.time.monotonic = orig_mono
                assert "sampler-unavailable:" in line and \
                    "deadline shards=" in line, line
                assert "backlog_bytes=unavailable:deadline" \
                    in line, line
            # disk failure, tmp cap + broken symlink, backlog
            # scan truncation named/bounded
            orig_disk = mg.shutil.disk_usage
            orig_cap = mg.DIAG_TMP_ENTRY_CAP
            orig_scan = mg.DIAG_BACKLOG_SCAN_BYTES
            mg.shutil.disk_usage = lambda p: (_ for _ in ()).throw(
                OSError("disk gone"))
            mg.DIAG_TMP_ENTRY_CAP = 1
            mg.DIAG_BACKLOG_SCAN_BYTES = 5
            os.symlink(os.path.join(td, "missing-target"),
                       os.path.join(td, "broken-link"))
            try:
                line = mg._diag_line_for_ship(0, [0], td, ts,
                                              {0: ([], 0)})
            finally:
                mg.shutil.disk_usage = orig_disk
                mg.DIAG_TMP_ENTRY_CAP = orig_cap
                mg.DIAG_BACKLOG_SCAN_BYTES = orig_scan
            assert "disk_free_bytes=unavailable:disk-stat" \
                in line, line
            assert "tmp_bytes=" in line and "+" in line.split(
                "tmp_bytes=")[1].split()[0], line
            assert "backlog_lines=" in line and "+" in \
                line.split("backlog_lines=")[1].split()[0], line
            # non-dict state + future first_ts/checkpoint clamp
            open(os.path.join(td, "grafana-diag.state"),
                 "w").write("[]")
            open(os.path.join(td, "checkpoint.timing"),
                 "w").write(f"{int(ts + 999)} 3\n")
            line = mg._diag_line_for_ship(0, [0], td, ts,
                                          {0: ([], 0)})
            assert "checkpoint_age_s=0" in line, line
            # unexpected sampler failure fallback named
            orig_diag = mg._diag_for_ship
            mg._diag_for_ship = lambda *a: (_ for _ in ()).throw(
                RuntimeError("boom"))
            try:
                line = mg._diag_line_for_ship(0, [0], td, ts,
                                              {0: ([], 0)})
            finally:
                mg._diag_for_ship = orig_diag
            assert "verdict=sampler-unavailable:" \
                "diag-failed-RuntimeError" in line, line
    finally:
        os.environ.clear(); os.environ.update(saved_env2)
    # diag status write failure never fails the ship
    saved_env3 = dict(os.environ)
    orig_push3 = mg.push_streams
    mg.push_streams = lambda s, t: sum(
        len(x["values"]) for x in s)
    try:
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "s0"))
            os.makedirs(os.path.join(td, "heartbeat-diag.status"))
            os.makedirs(os.path.join(td, "grafana-diag.state"))
            open(os.path.join(td, "s0", "out"), "w").write("x\n")
            os.environ.update(
                GROUP="0", SHARDS="0", MUTMUT_GRAFANA_TMP=td,
                LOKI_WRITE_TOKEN="wtok-409")
            with contextlib.redirect_stdout(io.StringIO()):
                assert mg.main(["x", "ship"]) == 0
    finally:
        mg.push_streams = orig_push3
        os.environ.clear(); os.environ.update(saved_env3)
    # cubic P2 controls (#410 review): cache probe bounded by
    # the remaining diag budget, launch grace instead of a
    # false dead-worker, tmp walk deadline checked per
    # directory/file, sampler deadlines enforced inside the
    # proc/system samplers. Each fails on the pre-fix head.
    import time as _time
    saved_env4 = dict(os.environ)
    try:
        with tempfile.TemporaryDirectory() as td:
            proc = os.path.join(td, "proc")
            os.makedirs(proc)
            open(os.path.join(proc, "stat"), "w").write(
                "cpu0 500 0 500 4000 0 0 0 0 0 0\n"
                f"btime {int(ts - 10000)}\n")
            open(os.path.join(proc, "meminfo"), "w").write(
                "MemTotal:       15728640 kB\n"
                "MemAvailable:   14680064 kB\n"
                "SwapTotal:       2097152 kB\n"
                "SwapFree:        2097152 kB\n")
            open(os.path.join(proc, "loadavg"), "w").write(
                "1.00 0.50 0.25 1/100 999\n")
            os.environ.update(MUTMUT_DIAG_PROC_ROOT=proc)
            os.environ.pop("MUTMUT_DIAG_BUDGET_MS", None)
            os.environ.pop("MUTMUT_DIAG_LAUNCH_GRACE_S", None)
            # launch grace: marker younger than grace (or in
            # the future) with no parent yet is launching,
            # never dead-worker; exactly at grace and a
            # malformed marker are dead-worker
            for shard, marker in ((0, str(int(ts - 5))),
                                  (1, str(int(ts - 90))),
                                  (2, "garbage"),
                                  (3, str(int(ts + 999)))):
                sdir = os.path.join(td, f"s{shard}")
                os.makedirs(sdir)
                open(os.path.join(sdir, "launched"), "w").write(
                    marker)
                if shard:
                    cache(os.path.join(sdir, ".mutmut-cache"),
                          ["ok_killed"])
                    open(os.path.join(sdir, "out"), "w").write(
                        "x\n")
            peeks = {s: ([], 0) for s in (0, 1, 2, 3)}
            line = mg._diag_line_for_ship(0, [0, 1, 2, 3], td,
                                          ts, peeks)
            assert "worker=starting,state=starting" in line, \
                line
            assert "counts=unavailable:starting" in line, line
            assert "verdict=shard-dead-worker:1,2 " in line, \
                line
            assert line.count("state=dead-worker") == 2, line
            assert "sampler-unavailable" not in line, line
            # grace is env-tunable; zero grace restores the
            # immediate dead-worker verdict, invalid env is
            # the named diag-env failure
            os.environ["MUTMUT_DIAG_LAUNCH_GRACE_S"] = "0"
            line = mg._diag_line_for_ship(0, [0], td, ts,
                                          {0: ([], 0)})
            assert "worker=dead,state=dead-worker" in line, line
            os.environ["MUTMUT_DIAG_LAUNCH_GRACE_S"] = "x"
            line = mg._diag_line_for_ship(0, [0], td, ts,
                                          {0: ([], 0)})
            assert "verdict=sampler-unavailable:diag-env" \
                in line, line
            os.environ.pop("MUTMUT_DIAG_LAUNCH_GRACE_S", None)
            # locked cache: the probe honours the remaining
            # budget (30ms), not a fixed 250ms busy timeout,
            # and names deadline instead of cache-unreadable
            open(os.path.join(td, "s0", "out"), "w").write("x\n")
            cache(os.path.join(td, "s0", ".mutmut-cache"),
                  ["ok_killed"] * 10)
            open(os.path.join(td, "s0", "launched"), "w").write(
                str(int(ts - 600)))
            locker = sqlite3.connect(
                os.path.join(td, "s0", ".mutmut-cache"))
            locker.execute("BEGIN EXCLUSIVE")
            os.environ["MUTMUT_DIAG_BUDGET_MS"] = "30"
            try:
                line = mg._diag_line_for_ship(0, [0], td, ts,
                                              {0: ([], 0)})
            finally:
                locker.rollback(); locker.close()
                os.environ.pop("MUTMUT_DIAG_BUDGET_MS", None)
            # no wall-clock ceiling (cubic P2: a correctly
            # bounded probe can be descheduled past any fixed
            # elapsed bound); the bound itself is proven
            # deterministically below from the busy timeout
            # and progress handler the probe installs
            assert "counts=unavailable:deadline" in line, line
            assert "sampler-unavailable:deadline" in line, line
            recorded = {}
            clock = [100.0]
            class _FakeCon:
                def set_progress_handler(self, fn, n):
                    recorded["handler"] = fn
                    recorded["handler_n"] = n
                def execute(self, sql):
                    recorded.setdefault("sql", []).append(sql)
                    if "busy_timeout" in sql:
                        return self
                    clock[0] = 100.03
                    raise RuntimeError("stop after pragma")
                def close(self):
                    recorded["closed"] = True
            orig_connect = mg.sqlite3.connect
            orig_mono2 = mg.time.monotonic
            mg.sqlite3.connect = lambda *a, **k: _FakeCon()
            mg.time.monotonic = lambda: clock[0]
            try:
                got = mg._diag_shard_counts(
                    os.path.join(td, "s0", ".mutmut-cache"),
                    deadline=100.03)
                handler = recorded["handler"]
                clock[0] = 100.0
                before = handler()
                clock[0] = 100.03
                at_deadline = handler()
            finally:
                mg.sqlite3.connect = orig_connect
                mg.time.monotonic = orig_mono2
            assert recorded["sql"][0] == \
                "PRAGMA busy_timeout=31", recorded
            assert recorded["handler_n"] == 100, recorded
            assert before == 0 and at_deadline == 1, recorded
            assert got == (None, "deadline"), got
            # cache probe direct: past deadline never probes,
            # a running query aborts at the deadline, a live
            # deadline returns exact counts
            big = os.path.join(td, "big-cache")
            cache(big, ["ok_killed"] * 5000
                  + ["untested"] * 5000)
            assert mg._diag_shard_counts(
                big, deadline=_time.monotonic() - 1) == (
                None, "deadline")
            assert mg._diag_shard_counts(
                big, deadline=_time.monotonic() + 0.0001) == (
                None, "deadline")
            counts, reason = mg._diag_shard_counts(
                big, deadline=_time.monotonic() + 30)
            assert reason is None and counts["done"] == 5000 \
                and counts["total"] == 10000, counts
            # tmp walk: deadline checked per directory (empty
            # dirs cannot walk unbounded) and per file
            walk_root = os.path.join(td, "walk")
            for i in range(3):
                os.makedirs(os.path.join(walk_root, f"d{i}"))
            orig_mono = mg.time.monotonic
            orig_walk = os.walk
            yielded = []
            def counting_walk(base):
                for item in orig_walk(base):
                    yielded.append(item[0])
                    yield item
            try:
                os.walk = counting_walk
                assert mg._diag_tmp_bytes(
                    walk_root, _time.monotonic() - 1) == (
                    0, True, "deadline")
                assert len(yielded) <= 1, yielded
                yielded.clear()
                ticks = iter([0.0, 0.0, 10.0])
                mg.time.monotonic = lambda: next(ticks, 10.0)
                assert mg._diag_tmp_bytes(walk_root, 5.0) == (
                    0, True, "deadline")
                assert len(yielded) == 3, yielded
            finally:
                os.walk = orig_walk
                mg.time.monotonic = orig_mono
            files_root = os.path.join(td, "files")
            os.makedirs(files_root)
            for i, size in enumerate((3, 5, 7)):
                open(os.path.join(files_root, f"f{i}"),
                     "wb").write(b"x" * size)
            assert mg._diag_tmp_bytes(
                files_root, _time.monotonic() + 30) == (
                15, False, None)
            ticks = iter([0.0, 0.0, 10.0])
            mg.time.monotonic = lambda: next(ticks, 10.0)
            try:
                got = mg._diag_tmp_bytes(files_root, 5.0)
            finally:
                mg.time.monotonic = orig_mono
            assert got[1] is True and got[2] == "deadline" \
                and got[0] in (3, 5, 7), got
            # final file crossing the deadline: recheck after
            # the walk, never a complete numeric tmp_bytes
            ticks = iter([0.0, 0.0, 0.0, 0.0, 10.0])
            mg.time.monotonic = lambda: next(ticks, 10.0)
            try:
                got = mg._diag_tmp_bytes(files_root, 5.0)
            finally:
                mg.time.monotonic = orig_mono
            assert got == (15, True, "deadline"), got
            # proc sampler: deadline inside the entry loop
            # aborts the whole sample by name, so an incomplete
            # parent map can never name a false dead-worker
            fake_proc(proc, 111, "mutmut", "S", 1000, 6000,
                      os.path.join(td, "s0"),
                      "python3 /tmp/mutmut_runner.py --enhanced")
            fake_proc(proc, 112, "pytest", "R", 2000, 3000,
                      os.path.join(td, "s0"),
                      "python3 /tmp/mutmut_runner.py")
            procs, parents, btime, reason = \
                mg._diag_sample_procs(
                    proc, td, [0], {},
                    deadline=_time.monotonic() - 1)
            assert (procs, parents, reason) == (
                None, {}, "deadline"), (procs, reason)
            ticks = iter([0.0, 10.0])
            mg.time.monotonic = lambda: next(ticks, 10.0)
            try:
                procs, parents, btime, reason = \
                    mg._diag_sample_procs(proc, td, [0], {},
                                          deadline=5.0)
            finally:
                mg.time.monotonic = orig_mono
            assert reason == "deadline" and procs is None, reason
            # system sampler: deadline between sections names
            # the remaining fields deadline, sampled fields stay
            for seq, want_cpu, want_load in (
                    ([10.0], False, False),
                    ([0.0, 10.0], True, False),
                    ([0.0, 0.0, 10.0], True, True)):
                sample = {"unavailable": {},
                          "sampler_failures": []}
                ticks = iter(seq)
                mg.time.monotonic = lambda: next(ticks, 10.0)
                try:
                    mg._diag_sample_system(proc, sample,
                                           deadline=5.0)
                finally:
                    mg.time.monotonic = orig_mono
                assert ("cpu" in sample) == want_cpu, sample
                assert ("ram_total_bytes" in sample) == \
                    want_load, sample
                assert "load1" not in sample, sample
                assert sample["unavailable"]["load"] == \
                    "deadline", sample
                assert sample["sampler_failures"] == [
                    "deadline"], sample
            sample = {"unavailable": {}, "sampler_failures": []}
            mg._diag_sample_system(
                proc, sample, deadline=_time.monotonic() + 30)
            assert sample["load1"] == 1.0 and \
                not sample["sampler_failures"], sample
            # backlog scan: deadline expiring mid-scan (the
            # first shard's read advances the clock past the
            # budget) names backlog/checkpoint/disk/tmp/cache
            # deadline; sampled cpu/shard fields stay numeric
            clock = [0.0]
            orig_getsize = os.path.getsize
            def advancing_getsize(path):
                if path == os.path.join(td, "s0", "out"):
                    clock[0] = 10.0
                return orig_getsize(path)
            mg.time.monotonic = lambda: clock[0]
            os.path.getsize = advancing_getsize
            try:
                line = mg._diag_line_for_ship(
                    0, [0, 1], td, ts,
                    {0: ([], 0), 1: ([], 0)})
            finally:
                mg.time.monotonic = orig_mono
                os.path.getsize = orig_getsize
            assert "backlog_bytes=unavailable:deadline" in line
            assert "tmp_bytes=unavailable:deadline" in line, line
            assert "cpu=cpu0:" in line, line
            assert "0:10/10,k=10" in line, line
            assert "sampler-unavailable:deadline" in line, line
            # backlog final shard: the deadline expiring during
            # the last shard's own read still names deadline
            # (recheck after the loop), never numeric backlog
            # sampled past the budget
            clock = [0.0]
            mg.time.monotonic = lambda: clock[0]
            os.path.getsize = advancing_getsize
            try:
                line = mg._diag_line_for_ship(
                    0, [0], td, ts, {0: ([], 0)})
            finally:
                mg.time.monotonic = orig_mono
                os.path.getsize = orig_getsize
            assert "backlog_bytes=unavailable:deadline" in line, \
                line
            assert "tmp_bytes=unavailable:deadline" in line, line
    finally:
        os.environ.clear(); os.environ.update(saved_env4)
    # workflow reflection: progress_body + watch heartbeat
    # carry the diag status line or its named unavailable
    # form; launch writes the launched marker; checkpoint_all
    # records timing. Executable progress_body fixture.
    root = os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))
    wf = open(os.path.join(
        root, ".github/workflows/mutmut-parallel.yml")).read()
    body = wf[wf.index("progress_body() {"):
              wf.index("checkpoint_shard() {")]
    assert "heartbeat-diag.status" in body, body
    assert "diag=heartbeat verdict=" \
        "unavailable:diag-status-missing" in body, body
    assert wf.count("heartbeat-diag.status") >= 3, wf
    assert "/launched" in wf, "launched marker missing"
    assert "checkpoint.timing" in wf, "checkpoint timing"
    fns = "\n".join(
        l[10:] if l.startswith(" " * 10) else l
        for l in body.splitlines())
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "s0"))
        open(os.path.join(td, "s0", "out"), "w").write("x\n")
        open(os.path.join(td, "util.py"), "w").write(
            "print('util: cpu0=1% ram=1%')\n")
        open(os.path.join(td, "checkpoint.status"), "w").write(
            "checkpoint: fresh\n")
        open(os.path.join(td, "restore.status"), "w").write(
            "shard 0 fresh\n")
        open(os.path.join(td, "heartbeat-diag.status"),
             "w").write("diag=heartbeat group=0 "
                        "verdict=shard-stalled:0\n")
        script = (
            "GROUP=0; SHARDS='0'; TOTAL_SHARDS=32; "
            "RESUME=false; GITHUB_RUN_ID=1; GITHUB_SHA=s; "
            f"MUTMUT_CKPT_TMP={td}; cd {td}; "
            + fns.replace("/tmp/", td + "/")
            + "\nprogress_body; cat progress.md")
        p = subprocess.run(["bash", "-c", script],
                           capture_output=True, text=True,
                           timeout=30)
        assert "diag=heartbeat group=0 " \
            "verdict=shard-stalled:0" in p.stdout, p.stdout
        os.unlink(os.path.join(td, "heartbeat-diag.status"))
        p = subprocess.run(["bash", "-c", script],
                           capture_output=True, text=True,
                           timeout=30)
        assert "diag=heartbeat verdict=" \
            "unavailable:diag-status-missing" in p.stdout, \
            p.stdout
    print("heartbeat diag tests PASS")

# [utest->req~req-058~1,req~req-062~1]
def test_diag_worker_liveness_409_exact():
    # Live-shaped argv control (smoke 51991224147): the real
    # launch is bash -c '... mutmut run ... --runner
    # "python3 /tmp/mutmut_runner.py" ...', so the bash
    # wrapper, the mutmut parent and its forked workers ALL
    # carry mutmut_runner in argv. A probe excluding any
    # cmdline containing mutmut_runner therefore matches no
    # parent and names every live shard dead-worker while
    # progress advances (our_count=12). Live parent+worker
    # with the exact live argv must read alive; a shard left
    # with only wrapper+runner+pytest must read dead.
    import sqlite3
    ts = 1700000000.0
    saved_env = dict(os.environ)
    try:
        with tempfile.TemporaryDirectory() as td:
            proc = os.path.join(td, "proc")
            os.makedirs(proc)
            open(os.path.join(proc, "stat"), "w").write(
                "cpu  1 0 1 8 0 0 0 0 0 0\n"
                "cpu0 500 0 500 4000 0 0 0 0 0 0\n"
                f"btime {int(ts - 10000)}\n")
            open(os.path.join(proc, "meminfo"), "w").write(
                "MemTotal:       15728640 kB\n"
                "MemAvailable:   14680064 kB\n"
                "SwapTotal:       2097152 kB\n"
                "SwapFree:        2097152 kB\n")
            open(os.path.join(proc, "loadavg"), "w").write(
                "1.00 0.50 0.25 1/100 999\n")

            def fake_argv(pid, name, cwd, argv,
                          start_ticks="940000"):
                pdir = os.path.join(proc, str(pid))
                os.makedirs(pdir)
                parts = ["S"] + ["0"] * 21
                parts[11] = "6000"
                parts[19] = start_ticks
                open(os.path.join(pdir, "stat"), "w").write(
                    f"{pid} ({name}) " + " ".join(parts) + "\n")
                open(os.path.join(pdir, "status"), "w").write(
                    f"Name:\t{name}\nVmRSS:\t1000 kB\n")
                open(os.path.join(pdir, "cmdline"), "wb").write(
                    b"\0".join(a.encode() for a in argv) + b"\0")
                os.symlink(cwd, os.path.join(pdir, "cwd"))

            wrapper = ["bash", "-c",
                       "ulimit -v 3145728; python3 "
                       "/tmp/mutmut_runner.py --enhanced "
                       "--paths-to-mutate clean/log_agent.py "
                       "--use-coverage > out 2>&1; echo $? > rc"]
            parent = ["/opt/hostedtoolcache/Python/3.12/x64/"
                      "bin/python3", "/tmp/mutmut_runner.py",
                      "--enhanced", "--paths-to-mutate",
                      "clean/log_agent.py,tools/"
                      "mutmut_grafana.py", "--tests-dir",
                      "clean,tools", "--use-coverage",
                      "--rerun-all"]
            runner = ["python3", "/tmp/mutmut_runner.py"]
            pytest = ["python3", "-m", "pytest", "-q",
                      "tools/test_mutmut_grafana.py"]
            for shard in (0, 1):
                sdir = os.path.join(td, f"s{shard}")
                os.makedirs(sdir)
                con = sqlite3.connect(
                    os.path.join(sdir, ".mutmut-cache"))
                con.execute("CREATE TABLE Mutant (id INTEGER, "
                            "status TEXT)")
                con.executemany(
                    "INSERT INTO Mutant VALUES (?, ?)",
                    [(0, "ok_killed"), (1, "untested")])
                con.commit(); con.close()
                open(os.path.join(sdir, "launched"),
                     "w").write(str(int(ts - 600)))
                out = os.path.join(sdir, "out")
                open(out, "w").write("progress\n")
                os.utime(out, (ts - 5, ts - 5))
            # shard0 live: wrapper + parent + forked worker
            # (argv inherited) + runner + pytest children
            fake_argv(100, "bash", os.path.join(td, "s0"),
                      wrapper)
            fake_argv(111, "python3", os.path.join(td, "s0"),
                      parent)
            fake_argv(112, "python3", os.path.join(td, "s0"),
                      parent)
            fake_argv(113, "python3", os.path.join(td, "s0"),
                      runner)
            fake_argv(114, "python3", os.path.join(td, "s0"),
                      pytest)
            # shard1 dead: parent/workers gone, only wrapper,
            # runner and pytest remain; none may mask it
            fake_argv(200, "bash", os.path.join(td, "s1"),
                      wrapper)
            fake_argv(212, "python3", os.path.join(td, "s1"),
                      runner)
            fake_argv(213, "python3", os.path.join(td, "s1"),
                      pytest)
            fake_argv(214, "python3", os.path.join(td, "s1"),
                      [])
            # foreign mutmut runs in the dead shard cwd must
            # not false-alive it (cubic P2): no --runner
            # marker, a non-mutmut_runner --runner, and
            # mutmut_runner only as a paths argument
            fake_argv(215, "python3", os.path.join(td, "s1"),
                      ["python3", "/opt/bin/mutmut", "run",
                       "--paths-to-mutate", "x"])
            fake_argv(216, "python3", os.path.join(td, "s1"),
                      ["python3", "/opt/bin/mutmut", "run",
                       "--runner", "python3 -m pytest"])
            fake_argv(217, "python3", os.path.join(td, "s1"),
                      ["python3", "/opt/bin/mutmut", "run",
                       "--paths-to-mutate",
                       "tools/mutmut_runner.py"])
            os.environ.update(MUTMUT_DIAG_PROC_ROOT=proc)
            os.environ.pop("MUTMUT_DIAG_BUDGET_MS", None)
            line = mg._diag_line_for_ship(
                0, [0, 1], td, ts, {0: ([], 0), 1: ([], 0)})
            assert "verdict=shard-dead-worker:1 " in line, line
            assert "worker=alive:111:" in line, line
            assert "state=ok;" in line, line
            assert line.count("state=dead-worker") == 1, line
            assert "our_count=12" in line, line
            # predicate forms: enhanced parent exact; old-stack
            # mutmut run, marker behind a later flag, and a
            # runner without --enhanced never false-alive
            assert mg._diag_is_mutmut_parent(
                "python3 /tmp/mutmut_runner.py --enhanced "
                "--paths-to-mutate x")
            assert not mg._diag_is_mutmut_parent(
                "python3 /opt/bin/mutmut run --runner "
                "python3 /tmp/mutmut_runner.py")
            assert not mg._diag_is_mutmut_parent(
                "python3 /tmp/mutmut_runner.py --paths-to-mutate x "
                "--enhanced")
            assert not mg._diag_is_mutmut_parent(
                "python3 /tmp/mutmut_runner.py")
            assert not mg._diag_is_mutmut_parent(
                "evil /tmp/mutmut_runner.py --enhanced")
            assert not mg._diag_is_mutmut_parent(
                "bash -c python3 /tmp/mutmut_runner.py --enhanced")
            # second cycle with a churned pytest child
            # spawned after prev_ts (start ts+30, btime
            # ts-10000, clk from sysconf): our_cpu numeric,
            # never unavailable:sampling from churn alone
            clk = os.sysconf("SC_CLK_TCK")
            fake_argv(115, "python3", os.path.join(td, "s0"),
                      pytest,
                      start_ticks=str(int((10030) * clk)))
            line = mg._diag_line_for_ship(
                0, [0, 1], td, ts + 60,
                {0: ([], 0), 1: ([], 0)})
            assert "our_cpu_pct=unavailable" not in line, line
            assert "verdict=shard-dead-worker:1 " in line, line
    finally:
        os.environ.clear(); os.environ.update(saved_env)
    print("diag worker liveness tests PASS")


# Proof 52023241288 survivor kills (main a51777bb): exact tests,
# each killable mutant red-alone against these tests.
def _proof_sample(**over):
    sample = {"group": 0, "ts": 1700000000.0, "elapsed_s": 60,
              "sampler_ms": 3, "prev_ts": 1699999940.0,
              "clk_tck": 100, "shards": [], "cpu": {},
              "cpu_prev": {}, "ram_used_bytes": 50,
              "ram_total_bytes": 200, "swap_used_bytes": 1,
              "swap_total_bytes": 2, "load1": 1.0, "load5": 2.0,
              "load15": 3.0, "procs": [], "backlog_bytes": 0,
              "backlog_lines": 0, "last_push_ms": 5,
              "push_fails": 0, "checkpoint_state": "idle",
              "checkpoint_age_s": 1, "checkpoint_duration_s": 2,
              "disk_free_bytes": 9, "tmp_bytes": 8,
              "cache_bytes": 7, "unavailable": {},
              "sampler_failures": []}
    sample.update(over)
    return sample

class _ProofClock:
    """Fake mg.time: monotonic from a script, then last value."""
    def __init__(self, values):
        self.values = list(values); self.calls = 0
        self._real = mg.time
    def monotonic(self):
        self.calls += 1
        if len(self.values) > 1:
            return self.values.pop(0)
        return self.values[0]
    def __getattr__(self, name):
        return getattr(self._real, name)
    def __enter__(self):
        mg.time = self; return self
    def __exit__(self, *exc):
        mg.time = self._real; return False

def _proof_env(**kw):
    old = {k: os.environ.get(k) for k in kw}
    for k, v in kw.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    return old

def _proof_env_restore(old):
    for k, v in old.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

def _proof_proc_entry(root, pid, name="mutmut", state="S",
                      utime=100, stime=50, start=1000,
                      rss_kb=2048, cmdline=b"python3 /tmp/mutmut_runner.py --enhanced",
                      cwd=None, status=True):
    pdir = os.path.join(root, str(pid)); os.makedirs(pdir)
    rest = [state] + ["0"] * 10 + [str(utime), str(stime)] + \
        ["0"] * 6 + [str(start)]
    with open(os.path.join(pdir, "stat"), "w") as fh:
        fh.write(f"{pid} ({name}) " + " ".join(rest) + "\n")
    with open(os.path.join(pdir, "status"), "w") as fh:
        if status:
            fh.write(f"Name:\t{name}\nVmRSS:\t{rss_kb} kB\n")
        else:
            fh.write(f"Name:\t{name}\n")
    with open(os.path.join(pdir, "cmdline"), "wb") as fh:
        fh.write(cmdline.replace(b" ", b"\0") + b"\0")
    if cwd is not None:
        os.symlink(cwd, os.path.join(pdir, "cwd"))
    return pdir

def _proof_diag_base(td, now=1700000000.0, state=None,
                     checkpoint_state=None, timing=None):
    base = os.path.join(td, "base"); os.makedirs(base)
    root = os.path.join(td, "proc"); os.makedirs(root)
    with open(os.path.join(root, "stat"), "w") as fh:
        fh.write("cpu 100 0 100 800 0 0 0 0 0 0\n"
                 "cpu0 50 0 50 400 0 0 0 0 0 0\n"
                 "btime 1699999000\n")
    with open(os.path.join(root, "meminfo"), "w") as fh:
        fh.write("MemTotal: 1000 kB\nMemAvailable: 250 kB\n"
                 "SwapTotal: 200 kB\nSwapFree: 50 kB\n")
    with open(os.path.join(root, "loadavg"), "w") as fh:
        fh.write("1.50 0.50 0.25 1/100 999\n")
    if state is not None:
        with open(os.path.join(base, "grafana-diag.state"), "w") as fh:
            json.dump(state, fh)
    if checkpoint_state is not None:
        with open(os.path.join(base, "checkpoint.state"), "w") as fh:
            fh.write(checkpoint_state)
    if timing is not None:
        with open(os.path.join(base, "checkpoint.timing"), "w") as fh:
            fh.write(timing)
    return base, root

def _proof_shard_dir(base, shard, now=1700000000.0, launched_age=None,
                     terminal=False, out_age=None, cache_rows=None):
    sdir = os.path.join(base, f"s{shard}"); os.makedirs(sdir)
    if launched_age is not None:
        with open(os.path.join(sdir, "launched"), "w") as fh:
            fh.write(str(now - launched_age))
    if terminal:
        with open(os.path.join(sdir, "rc"), "w") as fh:
            fh.write("2")
    if out_age is not None:
        path = os.path.join(sdir, "out")
        with open(path, "w") as fh:
            fh.write("line\n")
        os.utime(path, (now - out_age, now - out_age))
    if cache_rows is not None:
        import sqlite3
        con = sqlite3.connect(os.path.join(sdir, ".mutmut-cache"))
        con.execute("CREATE TABLE Mutant (id INTEGER, status TEXT)")
        con.executemany("INSERT INTO Mutant VALUES (?,?)",
                        [(i + 1, s) for i, s in enumerate(cache_rows)])
        con.commit(); con.close()
    return sdir

def _proof_diag_env(root, **kw):
    env = {"MUTMUT_DIAG_PROC_ROOT": root,
           "MUTMUT_DIAG_BUDGET_MS": "4000",
           "MUTMUT_DIAG_STALL_S": "180",
           "MUTMUT_DIAG_LAUNCH_GRACE_S": "90"}
    env.update(kw)
    return _proof_env(**env)

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_a_constants_defaults():
    assert (mg.DIAG_BUDGET_MS, mg.DIAG_STALL_S,
            mg.DIAG_LAUNCH_GRACE_S, mg.DIAG_TMP_ENTRY_CAP,
            mg.DIAG_BACKLOG_SCAN_BYTES, mg.DIAG_LINE_MAX) == \
        (4000, 180, 90, 20000, 262144, 3500)
    assert mg._diag_reason({}, "cpu") == "missing"
    assert mg._diag_unavail({}, "cpu") == "unavailable:missing"
    assert mg._diag_field({}, "x") == "unavailable:missing"
    # shard token: age/worker defaults exact
    tok = mg._diag_shard_token(
        {"ts": 100.0, "unavailable": {}},
        {"shard": 3, "done": None})
    assert tok == ("3:counts=unavailable:missing,"
                   "age_s=unavailable:out-missing,"
                   "rate_min=unavailable:missing,"
                   "eta_s=unavailable:missing,"
                   "worker=unavailable:worker-missing,state=ok"), tok
    tok = mg._diag_shard_token(
        {"ts": 100.0,
         "unavailable": {"shard3-age": "age-reason",
                         "shard3-counts": "counts-reason"}},
        {"shard": 3, "done": None, "worker": "dead",
         "state": "dead-worker"})
    assert tok == ("3:counts=unavailable:counts-reason,"
                   "age_s=unavailable:age-reason,"
                   "rate_min=unavailable:counts-reason,"
                   "eta_s=unavailable:counts-reason,"
                   "worker=dead,state=dead-worker"), tok
    # rate boundary: prev 1s ago computes, prev_done without
    # prev_ts (and vice versa) is sampling
    shard = {"shard": 0, "done": 10, "total": 20, "killed": 9,
             "survived": 1, "suspicious": 0, "timeout": 0,
             "skipped": 0, "untested": 10, "progress_age_s": 1,
             "prev_done": 4, "worker": "terminal",
             "state": "terminal"}
    tok = mg._diag_shard_token(
        {"ts": 100.0, "prev_ts": 99.0, "unavailable": {}}, shard)
    assert "rate_min=360.0" in tok and "eta_s=2" in tok, tok
    for sample in ({"ts": 100.0, "prev_ts": None,
                    "unavailable": {}},
                   {"ts": 100.0, "prev_ts": 40.0,
                    "unavailable": {}}):
        s2 = dict(shard)
        if sample["prev_ts"] is not None:
            s2["prev_done"] = None
        tok = mg._diag_shard_token(sample, s2)
        assert "rate_min=unavailable:sampling" in tok, tok
    # cpu text: 33 cpus capped at 32, pct formula, empty
    cpu = {f"cpu{i}": [1000, 500] for i in range(33)}
    prev = {f"cpu{i}": [0, 0] for i in range(33)}
    text = mg._diag_cpu_text({"cpu": cpu, "cpu_prev": prev,
                              "unavailable": {}})
    assert text == ",".join(f"cpu{i}:50" for i in range(32)), text
    text = mg._diag_cpu_text(
        {"cpu": {"cpu0": [300, 100]},
         "cpu_prev": {"cpu0": [100, 50]}, "unavailable": {}})
    assert text == "cpu0:75", text
    assert mg._diag_cpu_text({"cpu": {}, "cpu_prev": {},
                              "unavailable": {}}) == \
        "unavailable:cpu-empty"
    # proc cpu: 1s interval, started==prev_ts, delta exact
    sample = {"ts": 100.0, "prev_ts": 99.0, "clk_tck": 100,
              "btime": 0}
    assert mg._diag_proc_cpu(sample, {"ticks": 50,
                                      "prev_ticks": 0,
                                      "start_ticks": 0}) == 50.0
    sample = {"ts": 160.0, "prev_ts": 100.0, "clk_tck": 100,
              "btime": 0}
    assert mg._diag_proc_cpu(sample, {"ticks": 600,
                                      "prev_ticks": 99999,
                                      "start_ticks": 10000}) == 10.0
    assert mg._diag_proc_cpu(sample, {"ticks": 700,
                                      "prev_ticks": 100,
                                      "start_ticks": 0}) == 10.0

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_a_diag_line_exact():
    # two stalled shards join exact; ram_pct formula exact
    shard = {"done": 1, "total": 2, "killed": 1, "survived": 0,
             "suspicious": 0, "timeout": 0, "skipped": 0,
             "untested": 1, "progress_age_s": 9, "prev_done": 1,
             "worker": "alive", "worker_pid": 7,
             "worker_age_s": 3, "state": "stalled"}
    sample = _proof_sample(shards=[dict(shard, shard=1),
                                   dict(shard, shard=2)],
                           ram_used_bytes=1, ram_total_bytes=3)
    line = mg.heartbeat_diag_line(sample)
    assert "verdict=shard-stalled:1,2 " in line, line
    assert " ram_pct=33 " in line, line
    # top_other capped at 3, ranked exact
    procs = [{"pid": 10 + i, "name": f"p{i}", "state": "R",
              "rss_bytes": 100 - i, "ticks": 0, "prev_ticks": 0,
              "ours": False} for i in range(5)]
    line = mg.heartbeat_diag_line(_proof_sample(procs=procs))
    assert "top_other=p0:0.0:100,p1:0.0:99,p2:0.0:98 " in line, line
    # unavailable reason keys + defaults exact in whole line
    sample = _proof_sample(
        swap_used_bytes=None, swap_total_bytes=None,
        load5=None, load15=None, backlog_lines=None,
        cache_bytes=None, checkpoint_age_s=None,
        unavailable={"swap": "swap-reason", "load": "load-reason",
                     "backlog": "backlog-reason",
                     "cache": "cache-reason",
                     "checkpoint": "ckpt-reason"})
    del sample["push_fails"]; del sample["checkpoint_state"]
    line = mg.heartbeat_diag_line(sample)
    for frag in ("swap_used_bytes=unavailable:swap-reason",
                 "swap_total_bytes=unavailable:swap-reason",
                 "load5=unavailable:load-reason",
                 "load15=unavailable:load-reason",
                 "backlog_lines=unavailable:backlog-reason",
                 "cache_bytes=unavailable:cache-reason",
                 "checkpoint_age_s=unavailable:ckpt-reason",
                 "push_fails=0", "checkpoint_state=idle"):
        assert frag in line, (frag, line)
    # checkpoint_age default when no reason recorded
    sample = _proof_sample(checkpoint_age_s=None)
    line = mg.heartbeat_diag_line(sample)
    assert "checkpoint_age_s=unavailable:no-checkpoint-yet" in line
    # line exactly at bound is not truncated
    sample = _proof_sample(checkpoint_state="")
    base = mg.heartbeat_diag_line(sample)
    pad = mg.DIAG_LINE_MAX - len(base)
    sample["checkpoint_state"] = "x" * pad
    line = mg.heartbeat_diag_line(sample)
    assert len(line) == mg.DIAG_LINE_MAX, len(line)
    assert "top_other=none" in line, line[-200:]

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_a_shard_counts():
    import sqlite3
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "cache.db")
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE Mutant (id INTEGER, status TEXT)")
        con.executemany("INSERT INTO Mutant VALUES (?,?)",
                        [(1, "ok_killed"), (2, "bad_killed"),
                         (3, "bad_survived_x"), (4, "ok_survived"),
                         (5, ""), (6, None), (7, "skipped")])
        con.commit(); con.close()
        counts, reason = mg._diag_shard_counts(path)
        assert reason is None, reason
        assert counts == {"killed": 2, "survived": 1,
                          "suspicious": 0, "timeout": 0,
                          "skipped": 1, "untested": 3,
                          "done": 3, "total": 6}, counts
        # deadline equality names deadline
        with _ProofClock([100.0]):
            assert mg._diag_shard_counts(path, deadline=100.0) == \
                (None, "deadline")
        # busy_timeout exact, deadline-bounded exact
        seen = []
        class FakeCon:
            def set_progress_handler(self, fn, n):
                seen.append(("handler", n))
            def execute(self, sql):
                seen.append(sql)
                class Cur:
                    def __iter__(self_inner):
                        return iter(self_inner.fetchall())
                    def fetchall(self_inner):
                        if "sqlite_master" in sql:
                            return [("Mutant",)]
                        if "table_info" in sql:
                            return [(0, "id"), (1, "status")]
                        return [("ok_killed", 3), ("bad_killed", 4)]
                return Cur()
            def close(self):
                seen.append("close")
        real_connect = mg.sqlite3.connect
        mg.sqlite3.connect = lambda *a, **k: FakeCon()
        try:
            counts, reason = mg._diag_shard_counts(path)
            assert counts["killed"] == 7, counts
            assert "PRAGMA busy_timeout=250" in seen, seen
            seen.clear()
            with _ProofClock([100.0, 100.0001]):
                counts, reason = mg._diag_shard_counts(
                    path, deadline=100.2)
            # remaining 0.1999s -> busy 200ms exact
            assert "PRAGMA busy_timeout=200" in seen, seen
        finally:
            mg.sqlite3.connect = real_connect

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_a_mutmut_parent():
    f = mg._diag_is_mutmut_parent
    assert f("python3 /tmp/mutmut_runner.py --enhanced")
    assert f("/opt/bin/python3 /tmp/mutmut_runner.py --enhanced "
             "--paths-to-mutate x")
    # old-stack mutmut run is not the enhanced parent
    assert not f("mutmut run --runner python3 /tmp/mutmut_runner.py")
    assert not f("--enhanced python3 /tmp/mutmut_runner.py")
    assert not f("python3 /tmp/mutmut_runner.py")
    assert not f("python3 other.py --enhanced")
    assert not f("bash -c python3 /tmp/mutmut_runner.py --enhanced")

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_a_sample_procs():
    with tempfile.TemporaryDirectory() as td:
        root = os.path.join(td, "proc"); base = os.path.join(td, "base")
        os.makedirs(root); os.makedirs(os.path.join(base, "s0", "sub"))
        with open(os.path.join(root, "stat"), "w") as fh:
            fh.write("cpu 1 2 3\nbtime 1700000000\n")
        # malformed + non-digit entries first, then valid ones
        os.makedirs(os.path.join(root, "111"))
        with open(os.path.join(root, "111", "stat"), "w") as fh:
            fh.write("garbage\n")
        os.makedirs(os.path.join(root, "notapid"))
        os.makedirs(os.path.join(root, "0abc"))
        _proof_proc_entry(root, 222, cwd=os.path.join(base, "s0", "sub"))
        _proof_proc_entry(root, 333, name="grafana", state="R",
                          utime=10, stime=5, start=2000,
                          rss_kb=1024,
                          cmdline=b"python3 mutmut_grafana.py ship",
                          cwd=td)
        _proof_proc_entry(root, 444, name="other", state="Z",
                          utime=1, stime=2, start=3000, status=False,
                          cmdline=b"other --flag", cwd=td)
        procs, parents, btime, reason = mg._diag_sample_procs(
            root, base, [0], {"222": 100})
        assert reason is None and btime == 1700000000, (reason, btime)
        by_pid = {p["pid"]: p for p in procs}
        assert sorted(by_pid) == [222, 333, 444], by_pid
        p = by_pid[222]
        assert (p["name"], p["state"], p["ticks"], p["start_ticks"],
                p["rss_bytes"], p["prev_ticks"], p["ours"],
                p["shard"]) == ("mutmut", "S", 150, 1000,
                                2048 * 1024, 100, True, 0), p
        assert parents[0]["pid"] == 222, parents
        # mutmut_grafana cmdline is not ours; no VmRSS -> 0
        assert by_pid[333]["ours"] is False, by_pid[333]
        assert by_pid[333]["rss_bytes"] == 1024 * 1024
        assert by_pid[444]["rss_bytes"] == 0, by_pid[444]
        assert by_pid[444]["state"] == "Z"
        # deadline equality aborts by name
        with _ProofClock([50.0]):
            assert mg._diag_sample_procs(
                root, base, [0], {}, deadline=50.0) == \
                (None, {}, None, "deadline")
        # invalid utf8 cmdline decodes with replace, entry kept;
        # missing cwd symlink is not a crash and not ours-by-cwd
        _proof_proc_entry(root, 555, name="bad", cmdline=b"bad \xff\xfe")
        procs, parents, btime, reason = mg._diag_sample_procs(
            root, base, [0], {})
        assert 555 in {p["pid"] for p in procs}, procs

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_a_sample_system():
    with tempfile.TemporaryDirectory() as td:
        root = os.path.join(td, "proc"); os.makedirs(root)
        with open(os.path.join(root, "stat"), "w") as fh:
            fh.write("cpu 100 0 100 800 0 0 0 0 0 0\n"
                     "cpu0 50 0 50 400 0 0 0 0 0 0\n"
                     "cpu1 50 0 50 300 100 0 0 0 0 0\n")
        with open(os.path.join(root, "meminfo"), "w") as fh:
            fh.write("MemTotal: 1000 kB\nMemAvailable: 250 kB\n"
                     "SwapTotal: 200 kB\nSwapFree: 50 kB\n")
        with open(os.path.join(root, "loadavg"), "w") as fh:
            fh.write("1.50 0.50 0.25 1/100 999\n")
        sample = {"unavailable": {}, "sampler_failures": []}
        mg._diag_sample_system(root, sample)
        assert sample == {
            "unavailable": {}, "sampler_failures": [],
            "cpu": {"cpu0": [500, 400], "cpu1": [500, 400]},
            "ram_total_bytes": 1000 * 1024,
            "ram_used_bytes": 750 * 1024,
            "swap_total_bytes": 200 * 1024,
            "swap_used_bytes": 150 * 1024,
            "load1": 1.5, "load5": 0.5, "load15": 0.25}, sample
        # expired at entry: exact unavailable keys + failure
        sample = {"unavailable": {}, "sampler_failures": []}
        with _ProofClock([10.0]):
            mg._diag_sample_system(root, sample, deadline=10.0)
        assert sample == {
            "unavailable": {"cpu": "deadline", "ram": "deadline",
                            "swap": "deadline", "load": "deadline"},
            "sampler_failures": ["deadline"]}, sample
        # cpu ok, then expired before ram: ram/swap/load named
        sample = {"unavailable": {}, "sampler_failures": []}
        with _ProofClock([0.0, 10.0]):
            mg._diag_sample_system(root, sample, deadline=10.0)
        assert sample["unavailable"] == {
            "ram": "deadline", "swap": "deadline",
            "load": "deadline"}, sample
        assert "cpu" in sample and "ram_total_bytes" not in sample
        # expired before load only
        sample = {"unavailable": {}, "sampler_failures": []}
        with _ProofClock([0.0, 0.0, 10.0]):
            mg._diag_sample_system(root, sample, deadline=10.0)
        assert sample["unavailable"] == {"load": "deadline"}, sample
        assert sample["ram_total_bytes"] == 1000 * 1024
        # failures: no cpu lines, meminfo incomplete, load missing
        empty = os.path.join(td, "empty"); os.makedirs(empty)
        with open(os.path.join(empty, "stat"), "w") as fh:
            fh.write("intr 1\n")
        with open(os.path.join(empty, "meminfo"), "w") as fh:
            fh.write("MemTotal: 1000 kB\n")
        sample = {"unavailable": {}, "sampler_failures": []}
        mg._diag_sample_system(empty, sample)
        assert sample["unavailable"] == {
            "cpu": "proc-stat-missing",
            "ram": "meminfo-incomplete",
            "swap": "meminfo-incomplete",
            "load": "loadavg-missing"}, sample
        assert sample["sampler_failures"] == \
            ["cpu", "ram", "swap", "load"], sample
        assert "swap_total_bytes" not in sample
        # _diag_expired equality
        sample = {"unavailable": {}, "sampler_failures": []}
        with _ProofClock([7.0]):
            assert mg._diag_expired(sample, 7.0, ["cpu"]) is True
        assert sample == {"unavailable": {"cpu": "deadline"},
                          "sampler_failures": ["deadline"]}

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_a_tmp_bytes():
    with tempfile.TemporaryDirectory() as td:
        for name, size in (("a", 3), ("b", 4)):
            with open(os.path.join(td, name), "wb") as fh:
                fh.write(b"x" * size)
        with _ProofClock([0.0]):
            assert mg._diag_tmp_bytes(td, 100.0) == (7, False, None)
        # deadline equality at walk start
        with _ProofClock([100.0]):
            assert mg._diag_tmp_bytes(td, 100.0) == \
                (0, True, "deadline")
        # deadline equality on first file
        with _ProofClock([0.0, 100.0]):
            assert mg._diag_tmp_bytes(td, 100.0) == \
                (0, True, "deadline")
        # deadline equality after walk (final recheck)
        with _ProofClock([0.0, 0.0, 0.0, 100.0]):
            assert mg._diag_tmp_bytes(td, 100.0) == \
                (7, True, "deadline")
        # entry cap exact: cap=2, third file truncates by cap;
        # entries counted from 1 per file, cap is strict >
        with open(os.path.join(td, "c"), "wb") as fh:
            fh.write(b"y" * 5)
        old = mg.DIAG_TMP_ENTRY_CAP
        mg.DIAG_TMP_ENTRY_CAP = 2
        try:
            with _ProofClock([0.0]):
                got = mg._diag_tmp_bytes(td, 100.0)
            assert got[1:] == (True, "cap"), got
            assert got[0] in (7, 8, 9), got  # two of 3/4/5 bytes
            mg.DIAG_TMP_ENTRY_CAP = 3
            with _ProofClock([0.0]):
                assert mg._diag_tmp_bytes(td, 100.0) == \
                    (12, False, None)
        finally:
            mg.DIAG_TMP_ENTRY_CAP = old
        # break on cap: files after cap not counted even in
        # later dirs
        sub = os.path.join(td, "sub"); os.makedirs(sub)
        with open(os.path.join(sub, "d"), "wb") as fh:
            fh.write(b"z" * 100)
        mg.DIAG_TMP_ENTRY_CAP = 1
        try:
            with _ProofClock([0.0]):
                got = mg._diag_tmp_bytes(td, 100.0)
            assert got[1:] == (True, "cap") and got[0] < 100, got
        finally:
            mg.DIAG_TMP_ENTRY_CAP = old

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_a_diag_for_ship_env():
    now = 1700000000.0
    with tempfile.TemporaryDirectory() as td:
        base, root = _proof_diag_base(td, state={"first_ts": now - 60,
                                                 "prev_ts": now - 60})
        _proof_shard_dir(base, 0, launched_age=100, out_age=5,
                         cache_rows=["ok_killed", "bad_survived",
                                     "skipped", "untested"])
        old = _proof_diag_env(root)
        try:
            with _ProofClock([1000.0]):
                line = mg._diag_for_ship(0, [0], base, now,
                                         {0: ([], 5)})
        finally:
            _proof_env_restore(old)
        assert "push_fails=0" in line, line
        assert "checkpoint_state=idle" in line, line
        cache_size = os.path.getsize(
            os.path.join(base, "s0", ".mutmut-cache"))
        assert f"cache_bytes={cache_size} " in line, line
        assert "sampler_ms=0" in line, line
        # empty checkpoint.state -> idle; long token truncates 32
        with open(os.path.join(base, "checkpoint.state"), "w") as fh:
            fh.write("")
        old = _proof_diag_env(root)
        try:
            with _ProofClock([1000.0]):
                line = mg._diag_for_ship(0, [0], base, now,
                                         {0: ([], 5)})
            assert "checkpoint_state=idle" in line, line
            with open(os.path.join(base, "checkpoint.state"),
                      "w") as fh:
                fh.write("x" * 40)
            with _ProofClock([1000.0]):
                line = mg._diag_for_ship(0, [0], base, now,
                                         {0: ([], 5)})
            assert "checkpoint_state=" + "x" * 32 + " " in line, line
            # stall env name is read: invalid value names diag-env
            old2 = _proof_env(MUTMUT_DIAG_STALL_S="bogus")
            try:
                with _ProofClock([1000.0, 1002.0]):
                    line = mg._diag_for_ship(0, [0], base, now,
                                             {0: ([], 5)})
            finally:
                _proof_env_restore(old2)
            assert "shards=unavailable:diag-env" in line, line
            assert "sampler_ms=2000" in line, line
            # stall=0 is a valid bound, not diag-env
            old2 = _proof_env(MUTMUT_DIAG_STALL_S="0")
            try:
                with _ProofClock([1000.0]):
                    line = mg._diag_for_ship(0, [0], base, now,
                                             {0: ([], 5)})
            finally:
                _proof_env_restore(old2)
            assert "diag-env" not in line, line
            # budget=0: deadline equality at start names deadline
            old2 = _proof_env(MUTMUT_DIAG_BUDGET_MS="0")
            try:
                with _ProofClock([1000.0]):
                    line = mg._diag_for_ship(0, [0], base, now,
                                             {0: ([], 5)})
            finally:
                _proof_env_restore(old2)
            assert "shards=unavailable:deadline" in line, line
            assert "cpu=unavailable:deadline" in line, line
        finally:
            _proof_env_restore(old)

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_a_diag_deadline_rows():
    now = 1700000000.0
    with tempfile.TemporaryDirectory() as td:
        base, root = _proof_diag_base(td)
        _proof_shard_dir(base, 0, launched_age=100, out_age=5,
                         cache_rows=["ok_killed"])
        _proof_shard_dir(base, 1, launched_age=100, out_age=5,
                         cache_rows=["ok_killed"])
        old = _proof_diag_env(root, MUTMUT_DIAG_BUDGET_MS="1000")
        try:
            # started=1000, start-check 1000, shard-loop 1001 ==
            # deadline: both shards named deadline exactly once
            with _ProofClock([1000.0, 1000.0, 1001.0]):
                line = mg._diag_for_ship(
                    0, [0, 1], base, now, {0: ([], 5), 1: ([], 5)})
        finally:
            _proof_env_restore(old)
        for sid in (0, 1):
            token = (f"{sid}:counts=unavailable:deadline,"
                     "age_s=unavailable:deadline,"
                     "rate_min=unavailable:deadline,"
                     "eta_s=unavailable:deadline,"
                     "worker=unavailable:deadline,"
                     "state=unavailable:deadline")
            assert line.count(token) == 1, (token, line)

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_a_diag_launching():
    now = 1700000000.0
    with tempfile.TemporaryDirectory() as td:
        base, root = _proof_diag_base(td)
        # not launched: counts named not-started, no starting
        _proof_shard_dir(base, 0)
        # terminal with fresh launched marker, no cache:
        # launching must stay False (terminal earns no grace)
        _proof_shard_dir(base, 1, launched_age=0, terminal=True)
        # launching within grace=1 at age 0
        _proof_shard_dir(base, 2, launched_age=0)
        old = _proof_diag_env(root, MUTMUT_DIAG_LAUNCH_GRACE_S="1")
        try:
            with _ProofClock([1000.0]):
                line = mg._diag_for_ship(
                    0, [0, 1, 2], base, now,
                    {0: ([], None), 1: ([], None), 2: ([], None)})
        finally:
            _proof_env_restore(old)
        assert "0:counts=unavailable:not-started" in line, line
        assert "1:counts=unavailable:cache-missing" in line, line
        assert "2:counts=unavailable:starting" in line, line
        # out mtime == now: progress age 0 exact
        _proof_shard_dir(base, 3, launched_age=100, out_age=0,
                         cache_rows=["ok_killed", "untested"])
        old = _proof_diag_env(root)
        try:
            with _ProofClock([1000.0]):
                line = mg._diag_for_ship(0, [3], base, now,
                                         {3: ([], 5)})
        finally:
            _proof_env_restore(old)
        assert "age_s=0," in line, line
        # counts deadline while launching names deadline, not
        # starting: clock crosses deadline inside shard_counts
        old = _proof_diag_env(root, MUTMUT_DIAG_BUDGET_MS="1000")
        try:
            # started, start-check, shard-check, counts-check
            with _ProofClock([1000.0, 1000.0, 1000.0, 1001.0]):
                line = mg._diag_for_ship(0, [2], base, now,
                                         {2: ([], None)})
        finally:
            _proof_env_restore(old)
        assert "2:counts=unavailable:deadline" in line, line



# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_a_partition_exact():
    # Lane A partition gate: doc section exact, 133 rows =
    # 103 killed + 30 equivalent, ids unique, evidence token
    # per result; altered counts reject (control below).
    import re
    root = os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))
    text = open(os.path.join(
        root, "docs/mutmut-survivors-207.md")).read()
    marker = ("## Run 52023241288 lane graf-a "
              "(133 = 103 killed + 30 equivalent)")
    assert marker in text, \
        "proof 52023241288 graf-a partition section absent (#207)"
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    rows = re.findall(
        r"(?m)^- (\d+) tools/mutmut_grafana\.py:(\d+) "
        r"diff=`[^`]+`->`[^`]+` result=(killed|equivalent) "
        r"evidence=(\S+)", section)
    assert len(rows) == 133, len(rows)
    assert len({r[0] for r in rows}) == 133, "duplicate ids"
    killed = [r for r in rows if r[2] == "killed"]
    equiv = [r for r in rows if r[2] == "equivalent"]
    assert len(killed) == 103 and len(equiv) == 30, \
        (len(killed), len(equiv))
    assert all(r[3] == "test_kill_207_proof52023241288_"
               "graf_a_*:red-alone" for r in killed)
    assert all(r[3] == "proof" for r in equiv)
    assert all(int(r[1]) < 650 for r in rows)
    # exact row pin: any fabricated/altered id, line, diff,
    # result or evidence token changes this hash
    import hashlib
    row_lines = [l for l in section.splitlines()
                 if l.startswith("- ")]
    assert hashlib.sha256(
        "\n".join(row_lines).encode()).hexdigest() == \
        "d5bcba033f2f47920b7b71b2c122844fbbf5725365b6318c3c015319336893e3"
    # made-to-fail control: one swapped result breaks counts
    swapped = section.replace("result=killed",
                              "result=equivalent", 1)
    bad = re.findall(r"result=(killed|equivalent)", swapped)
    assert (bad.count("killed"), bad.count("equivalent")) \
        != (103, 30)


# Proof 52023241288 survivor kills (main a51777bb): exact tests,
# each killable mutant red-alone against these tests.
def _proof_sample(**over):
    sample = {"group": 0, "ts": 1700000000.0, "elapsed_s": 60,
              "sampler_ms": 3, "prev_ts": 1699999940.0,
              "clk_tck": 100, "shards": [], "cpu": {},
              "cpu_prev": {}, "ram_used_bytes": 50,
              "ram_total_bytes": 200, "swap_used_bytes": 1,
              "swap_total_bytes": 2, "load1": 1.0, "load5": 2.0,
              "load15": 3.0, "procs": [], "backlog_bytes": 0,
              "backlog_lines": 0, "last_push_ms": 5,
              "push_fails": 0, "checkpoint_state": "idle",
              "checkpoint_age_s": 1, "checkpoint_duration_s": 2,
              "disk_free_bytes": 9, "tmp_bytes": 8,
              "cache_bytes": 7, "unavailable": {},
              "sampler_failures": []}
    sample.update(over)
    return sample

class _ProofClock:
    """Fake mg.time: monotonic from a script, then last value."""
    def __init__(self, values):
        self.values = list(values); self.calls = 0
        self._real = mg.time
    def monotonic(self):
        self.calls += 1
        if len(self.values) > 1:
            return self.values.pop(0)
        return self.values[0]
    def __getattr__(self, name):
        return getattr(self._real, name)
    def __enter__(self):
        mg.time = self; return self
    def __exit__(self, *exc):
        mg.time = self._real; return False

def _proof_env(**kw):
    old = {k: os.environ.get(k) for k in kw}
    for k, v in kw.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    return old

def _proof_env_restore(old):
    for k, v in old.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

def _proof_proc_entry(root, pid, name="mutmut", state="S",
                      utime=100, stime=50, start=1000,
                      rss_kb=2048, cmdline=b"python3 /tmp/mutmut_runner.py --enhanced",
                      cwd=None, status=True):
    pdir = os.path.join(root, str(pid)); os.makedirs(pdir)
    rest = [state] + ["0"] * 10 + [str(utime), str(stime)] + \
        ["0"] * 6 + [str(start)]
    with open(os.path.join(pdir, "stat"), "w") as fh:
        fh.write(f"{pid} ({name}) " + " ".join(rest) + "\n")
    with open(os.path.join(pdir, "status"), "w") as fh:
        if status:
            fh.write(f"Name:\t{name}\nVmRSS:\t{rss_kb} kB\n")
        else:
            fh.write(f"Name:\t{name}\n")
    with open(os.path.join(pdir, "cmdline"), "wb") as fh:
        fh.write(cmdline.replace(b" ", b"\0") + b"\0")
    if cwd is not None:
        os.symlink(cwd, os.path.join(pdir, "cwd"))
    return pdir

def _proof_diag_base(td, now=1700000000.0, state=None,
                     checkpoint_state=None, timing=None):
    base = os.path.join(td, "base"); os.makedirs(base)
    root = os.path.join(td, "proc"); os.makedirs(root)
    with open(os.path.join(root, "stat"), "w") as fh:
        fh.write("cpu 100 0 100 800 0 0 0 0 0 0\n"
                 "cpu0 50 0 50 400 0 0 0 0 0 0\n"
                 "btime 1699999000\n")
    with open(os.path.join(root, "meminfo"), "w") as fh:
        fh.write("MemTotal: 1000 kB\nMemAvailable: 250 kB\n"
                 "SwapTotal: 200 kB\nSwapFree: 50 kB\n")
    with open(os.path.join(root, "loadavg"), "w") as fh:
        fh.write("1.50 0.50 0.25 1/100 999\n")
    if state is not None:
        with open(os.path.join(base, "grafana-diag.state"), "w") as fh:
            json.dump(state, fh)
    if checkpoint_state is not None:
        with open(os.path.join(base, "checkpoint.state"), "w") as fh:
            fh.write(checkpoint_state)
    if timing is not None:
        with open(os.path.join(base, "checkpoint.timing"), "w") as fh:
            fh.write(timing)
    return base, root

def _proof_shard_dir(base, shard, now=1700000000.0, launched_age=None,
                     terminal=False, out_age=None, cache_rows=None):
    sdir = os.path.join(base, f"s{shard}"); os.makedirs(sdir)
    if launched_age is not None:
        with open(os.path.join(sdir, "launched"), "w") as fh:
            fh.write(str(now - launched_age))
    if terminal:
        with open(os.path.join(sdir, "rc"), "w") as fh:
            fh.write("2")
    if out_age is not None:
        path = os.path.join(sdir, "out")
        with open(path, "w") as fh:
            fh.write("line\n")
        os.utime(path, (now - out_age, now - out_age))
    if cache_rows is not None:
        import sqlite3
        con = sqlite3.connect(os.path.join(sdir, ".mutmut-cache"))
        con.execute("CREATE TABLE Mutant (id INTEGER, status TEXT)")
        con.executemany("INSERT INTO Mutant VALUES (?,?)",
                        [(i + 1, s) for i, s in enumerate(cache_rows)])
        con.commit(); con.close()
    return sdir

def _proof_diag_env(root, **kw):
    env = {"MUTMUT_DIAG_PROC_ROOT": root,
           "MUTMUT_DIAG_BUDGET_MS": "4000",
           "MUTMUT_DIAG_STALL_S": "180",
           "MUTMUT_DIAG_LAUNCH_GRACE_S": "90"}
    env.update(kw)
    return _proof_env(**env)

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_b_diag_launching():
    now = 1700000000.0
    with tempfile.TemporaryDirectory() as td:
        base, root = _proof_diag_base(td)
        # not launched: counts named not-started, no starting
        _proof_shard_dir(base, 0)
        # terminal with fresh launched marker, no cache:
        # launching must stay False (terminal earns no grace)
        _proof_shard_dir(base, 1, launched_age=0, terminal=True)
        # launching within grace=1 at age 0
        _proof_shard_dir(base, 2, launched_age=0)
        old = _proof_diag_env(root, MUTMUT_DIAG_LAUNCH_GRACE_S="1")
        try:
            with _ProofClock([1000.0]):
                line = mg._diag_for_ship(
                    0, [0, 1, 2], base, now,
                    {0: ([], None), 1: ([], None), 2: ([], None)})
        finally:
            _proof_env_restore(old)
        assert "0:counts=unavailable:not-started" in line, line
        assert "1:counts=unavailable:cache-missing" in line, line
        assert "2:counts=unavailable:starting" in line, line
        # out mtime == now: progress age 0 exact
        _proof_shard_dir(base, 3, launched_age=100, out_age=0,
                         cache_rows=["ok_killed", "untested"])
        old = _proof_diag_env(root)
        try:
            with _ProofClock([1000.0]):
                line = mg._diag_for_ship(0, [3], base, now,
                                         {3: ([], 5)})
        finally:
            _proof_env_restore(old)
        assert "age_s=0," in line, line
        # counts deadline while launching names deadline, not
        # starting: clock crosses deadline inside shard_counts
        old = _proof_diag_env(root, MUTMUT_DIAG_BUDGET_MS="1000")
        try:
            # started, start-check, shard-check, counts-check
            with _ProofClock([1000.0, 1000.0, 1000.0, 1001.0]):
                line = mg._diag_for_ship(0, [2], base, now,
                                         {2: ([], None)})
        finally:
            _proof_env_restore(old)
        assert "2:counts=unavailable:deadline" in line, line

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_b_diag_worker_states():
    now = 1700000000.0
    with tempfile.TemporaryDirectory() as td:
        base, root = _proof_diag_base(
            td, state={"first_ts": now - 60, "prev_ts": now - 60,
                       "procs": {"222": 0, "223": 0, "224": 0}, "push_ms": 42})
        # shard0: parent alive, age>stall, done<total -> stalled
        sdir = _proof_shard_dir(base, 0, launched_age=1000,
                                out_age=999,
                                cache_rows=["ok_killed", "untested"])
        _proof_proc_entry(root, 222, cwd=sdir, start=1000)
        # shard1: parent alive, age>stall, done==total -> ok
        sdir1 = _proof_shard_dir(base, 1, launched_age=1000,
                                 out_age=999,
                                 cache_rows=["ok_killed"])
        _proof_proc_entry(root, 223, cwd=sdir1, start=1000)
        # shard2: parent alive, age>stall, done None -> stalled
        sdir2 = _proof_shard_dir(base, 2, launched_age=1000,
                                 out_age=999)
        _proof_proc_entry(root, 224, cwd=sdir2, start=1000)
        old = _proof_diag_env(root)
        try:
            with _ProofClock([1000.0]):
                line = mg._diag_for_ship(
                    0, [0, 1, 2], base, now,
                    {0: ([], 5), 1: ([], 5), 2: ([], 5)})
        finally:
            _proof_env_restore(old)
        assert "verdict=shard-stalled:0,2" in line, line
        assert "our_cpu_pct=" in line and \
            "our_cpu_pct=unavailable" not in line, line
        state = json.load(open(os.path.join(
            base, "grafana-diag.state")))
        assert state["push_ms"] == 42, state
        assert "state=ok" in line, line
        # worker age 0 exact: parent started exactly now
        # btime=1699999000, start_ticks=(now-btime)*100
        _proof_proc_entry(root, 225, cwd=sdir, start=100000)
        # remove older parent so 225 is the shard0 parent
        import shutil as _sh
        _sh.rmtree(os.path.join(root, "222"))
        old = _proof_diag_env(root)
        try:
            with _ProofClock([1000.0]):
                line = mg._diag_for_ship(0, [0], base, now,
                                         {0: ([], 5)})
        finally:
            _proof_env_restore(old)
        assert "worker=alive:225:0," in line, line
        # proc root missing: worker/state unavailable exact
        old = _proof_diag_env(os.path.join(td, "no-proc"))
        try:
            with _ProofClock([1000.0]):
                line = mg._diag_for_ship(0, [0], base, now,
                                         {0: ([], 5)})
        finally:
            _proof_env_restore(old)
        assert "worker=unavailable:proc-missing," \
               "state=unavailable:proc-missing" in line, line
        # out missing: launched+terminal no age failure;
        # launched alive not launching names shard-age failure
        _proof_shard_dir(base, 3, launched_age=1000, terminal=True,
                         cache_rows=["ok_killed"])
        _proof_shard_dir(base, 4, launched_age=1000,
                         cache_rows=["ok_killed"])
        old = _proof_diag_env(root)
        try:
            with _ProofClock([1000.0]):
                line = mg._diag_for_ship(0, [3, 4], base, now,
                                         {3: ([], None),
                                          4: ([], None)})
        finally:
            _proof_env_restore(old)
        assert "age_s=unavailable:out-missing" in line, line
        assert "sampler-unavailable:shard4-age" in line, line
        assert "shard3-age" not in line.split("verdict=")[1] \
            .split(" ")[0], line

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_b_diag_deadline_after_loop():
    now = 1700000000.0
    with tempfile.TemporaryDirectory() as td:
        base, root = _proof_diag_base(td)
        _proof_shard_dir(base, 0, launched_age=1000, out_age=5,
                         cache_rows=["ok_killed"])
        old = _proof_diag_env(root, MUTMUT_DIAG_BUDGET_MS="1000")
        try:
            # started, start-check, shard-check, counts, then
            # after-loop check hits deadline exactly
            clock = _ProofClock([1000.0, 1000.0, 1000.0, 1000.0,
                                 1000.0, 1001.0])
            with clock:
                line = mg._diag_for_ship(0, [0], base, now,
                                         {0: ([], 5)})
        finally:
            _proof_env_restore(old)
        assert "worker=unavailable:deadline," \
               "state=unavailable:deadline" in line, line
        assert "cpu=unavailable:deadline" in line, line

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_b_diag_backlog():
    now = 1700000000.0
    with tempfile.TemporaryDirectory() as td:
        base, root = _proof_diag_base(td, timing=f"{now - 10} 3")
        # shard0 offset None (skipped), shard1 partial line,
        # shard2 two lines; backlog sums exact
        _proof_shard_dir(base, 0, launched_age=1000, out_age=1,
                         cache_rows=["ok_killed"])
        sdir1 = _proof_shard_dir(base, 1, launched_age=1000,
                                 cache_rows=["ok_killed"])
        with open(os.path.join(sdir1, "out"), "wb") as fh:
            fh.write(b"abc")  # 3 bytes, no newline
        os.utime(os.path.join(sdir1, "out"), (now - 1, now - 1))
        sdir2 = _proof_shard_dir(base, 2, launched_age=1000,
                                 cache_rows=["ok_killed"])
        with open(os.path.join(sdir2, "out"), "wb") as fh:
            fh.write(b"a\nb\n")  # 4 bytes, 2 lines
        os.utime(os.path.join(sdir2, "out"), (now - 1, now - 1))
        old = _proof_diag_env(root)
        try:
            with _ProofClock([1000.0]):
                line = mg._diag_for_ship(
                    0, [0, 1, 2], base, now,
                    {0: ([], None), 1: ([], 0), 2: ([], 0)})
            assert "backlog_bytes=7 backlog_lines=3 " in line, line
            assert "checkpoint_age_s=10 " in line, line
            assert "checkpoint_duration_s=3 " in line, line
            assert "cache_bytes=" in line and \
                "cache_bytes=unavailable" not in line, line
            # offset == size: remaining 0, lines 0, not truncated
            with _ProofClock([1000.0]):
                line = mg._diag_for_ship(0, [1], base, now,
                                         {1: ([], 3)})
            assert "backlog_bytes=0 backlog_lines=0 " in line, line
            # scan cap: take == remaining truncates marker only
            # when take < remaining; exact cap boundary below
            old_cap = mg.DIAG_BACKLOG_SCAN_BYTES
            mg.DIAG_BACKLOG_SCAN_BYTES = 3
            try:
                with _ProofClock([1000.0]):
                    line = mg._diag_for_ship(0, [1], base, now,
                                             {1: ([], 0)})
                assert "backlog_lines=1 " in line, line
                mg.DIAG_BACKLOG_SCAN_BYTES = 2
                with _ProofClock([1000.0]):
                    line = mg._diag_for_ship(0, [1], base, now,
                                             {1: ([], 0)})
                assert "backlog_lines=0+ " in line, line
            finally:
                mg.DIAG_BACKLOG_SCAN_BYTES = old_cap
        finally:
            _proof_env_restore(old)

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_b_diag_backlog_deadline():
    now = 1700000000.0
    with tempfile.TemporaryDirectory() as td:
        base, root = _proof_diag_base(td)
        _proof_shard_dir(base, 0, launched_age=1000, out_age=1,
                         cache_rows=["ok_killed"])
        old = _proof_diag_env(root, MUTMUT_DIAG_BUDGET_MS="1000")
        try:
            # count monotonic calls to the backlog-loop check by
            # scripting: started + checks stay 1000, then 1001
            # from call 12 onward (determined by code path)
            vals = [1000.0] * 11 + [1001.0]
            with _ProofClock(vals):
                line = mg._diag_for_ship(0, [0], base, now,
                                         {0: ([], 0)})
            assert "backlog_bytes=unavailable:deadline" in line, line
        finally:
            _proof_env_restore(old)

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_b_diag_checkpoint_disk_tmp():
    now = 1700000000.0
    with tempfile.TemporaryDirectory() as td:
        base, root = _proof_diag_base(td, timing="bogus")
        _proof_shard_dir(base, 0, launched_age=1000, out_age=1,
                         cache_rows=["ok_killed"])
        old = _proof_diag_env(root)
        try:
            with _ProofClock([1000.0]):
                line = mg._diag_for_ship(0, [0], base, now,
                                         {0: ([], 5)})
            assert "checkpoint_age_s=" \
                   "unavailable:checkpoint-timing-invalid" in line, line
            assert "sampler-unavailable:checkpoint" in line, line
            # disk failure named
            real_usage = mg.shutil.disk_usage
            mg.shutil.disk_usage = lambda p: (_ for _ in ()).throw(
                OSError("no disk"))
            try:
                with _ProofClock([1000.0]):
                    line = mg._diag_for_ship(0, [0], base, now,
                                             {0: ([], 5)})
            finally:
                mg.shutil.disk_usage = real_usage
            assert "disk_free_bytes=unavailable:disk-stat" in line
            assert "sampler-unavailable:checkpoint,disk" in line, line
            # sampler_ms exact with 2s elapsed at final read:
            # script clock: start 1000, all checks 1000, final 1002
            vals = [1000.0] * 30 + [1002.0]
            # final monotonic call is the sampler_ms read; make
            # every call after the 20th return 1002 is wrong for
            # deadline checks (budget 4000 -> deadline 1004, ok)
            vals = [1000.0] + [1002.0]
            with _ProofClock(vals):
                line = mg._diag_for_ship(0, [0], base, now,
                                         {0: ([], 5)})
            assert "sampler_ms=2000" in line, line
            assert "cache_bytes=" in line and \
                "cache_bytes=unavailable" not in line, line
            # state write: push_ms preserved exact, procs exact
            state = json.load(open(os.path.join(
                base, "grafana-diag.state")))
            assert "push_ms" in state and "procs" in state, state
        finally:
            _proof_env_restore(old)
        # tmp deadline: tmp walk crosses deadline -> tmp named
        base2, root2 = _proof_diag_base(
            os.path.join(td, "second"))
        _proof_shard_dir(base2, 0, launched_age=1000, out_age=1,
                         cache_rows=["ok_killed"])
        old = _proof_diag_env(root2, MUTMUT_DIAG_BUDGET_MS="1000")
        try:
            vals = [1000.0] * 14 + [1001.0]
            with _ProofClock(vals):
                line = mg._diag_for_ship(0, [0], base2, now,
                                         {0: ([], 5)})
            assert "tmp_bytes=unavailable:deadline" in line, line
        finally:
            _proof_env_restore(old)

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_b_record_push_and_failure():
    with tempfile.TemporaryDirectory() as td:
        base = os.path.join(td, "base"); os.makedirs(base)
        with open(os.path.join(base, "grafana-diag.state"), "w") as fh:
            json.dump({"push_ms": 1, "push_fails": 2}, fh)
        mg._diag_record_push(base, 123, False)
        state = json.load(open(os.path.join(base,
                                            "grafana-diag.state")))
        assert state == {"push_ms": 123, "push_fails": 3}, state
        with open(os.path.join(base, "grafana-diag.state"), "w") as fh:
            json.dump({}, fh)
        mg._diag_record_push(base, 9, False)
        state = json.load(open(os.path.join(base,
                                            "grafana-diag.state")))
        assert state == {"push_ms": 9, "push_fails": 1}, state
        mg._diag_record_push(base, 7, True)
        state = json.load(open(os.path.join(base,
                                            "grafana-diag.state")))
        assert state == {"push_ms": 7, "push_fails": 0}, state
        # prev procs from state: exact our_cpu via prev_ticks
        # (covered by state procs write in diag test); failure
        # line exact tokens
        real = mg._diag_for_ship
        mg._diag_for_ship = lambda *a: (_ for _ in ()).throw(
            RuntimeError("boom"))
        try:
            line = mg._diag_line_for_ship(0, [0], base,
                                          1700000000.0, {})
        finally:
            mg._diag_for_ship = real
        reason = "unavailable:diag-failed-RuntimeError"
        for frag in (f"shards={reason}", f"cpu={reason}",
                     f"ram_used_bytes={reason}",
                     f"swap_used_bytes={reason}",
                     f"load1={reason}", f"our_count={reason}",
                     f"backlog_bytes={reason}",
                     f"checkpoint_age_s={reason}",
                     f"disk_free_bytes={reason}",
                     f"tmp_bytes={reason}",
                     f"cache_bytes={reason}",
                     f"elapsed_s={reason}",
                     f"sampler_ms={reason}",
                     "checkpoint_state=idle", "push_fails=0",
                     "verdict=sampler-unavailable:"
                     "diag-failed-RuntimeError"):
            assert frag in line, (frag, line)

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_b_push_exact():
    seen = {}
    real_guard = mg.log_agent.guard
    real_open = mg._open
    mg.log_agent.guard = lambda text, token: seen.update(
        guard=text, token=token)
    class Resp:
        status = 200
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            return False
    def fake_open(req, what, timeout=30):
        seen["headers"] = dict(req.header_items())
        seen["what"] = what; seen["timeout"] = timeout
        return Resp()
    mg._open = fake_open
    try:
        streams = [{"stream": {"job": "x"},
                    "values": [["1", "alpha"], ["2", "beta"]]}]
        n = mg.push_streams(streams, "tok", deadline_s=40)
        assert n == 2
        assert seen["guard"] == "alpha\nbeta", seen
        headers = {k.lower(): v for k, v in seen["headers"].items()}
        assert headers["authorization"] == mg._auth("tok"), headers
        # non-finite deadline env rejects by exact name
        old = _proof_env(MUTMUT_GRAFANA_PUSH_TIMEOUT_S="inf")
        try:
            try:
                mg.push_streams(streams, "tok")
                raise AssertionError("no reject")
            except SystemExit as e:
                assert str(e) == ("REJECT mutmut-grafana-env-invalid "
                                  "env=MUTMUT_GRAFANA_PUSH_TIMEOUT_S"), e
        finally:
            _proof_env_restore(old)
    finally:
        mg.log_agent.guard = real_guard
        mg._open = real_open

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_b_main_ship_watchdog():
    now = 1700000000.0
    with tempfile.TemporaryDirectory() as td:
        base = os.path.join(td, "base"); os.makedirs(base)
        os.makedirs(os.path.join(base, "s0"))
        calls = {}
        real = {name: getattr(mg, name) for name in
                ("surface_peek", "tail_peek", "streams_for",
                 "push_streams", "_diag_line_for_ship",
                 "_diag_record_push", "surface_commit",
                 "tail_commit", "heartbeat_verdict", "query_latest")}
        mg.surface_peek = lambda p, s: (["surface"], "digest")
        mg.tail_peek = lambda p, s, max_bytes=None: ([], 0)
        mg.streams_for = lambda *a, **k: []
        mg.push_streams = lambda streams, token: 3
        mg._diag_line_for_ship = lambda g, s, b, n, p: (
            calls.update(diag_base=b), "diag=heartbeat x")[1]
        mg._diag_record_push = lambda b, ms, ok: calls.update(
            record=(b, ms, ok))
        mg.surface_commit = lambda *a: None
        mg.tail_commit = lambda *a: None
        mg.heartbeat_verdict = lambda g, n, last: "HEARTBEAT ok"
        old = _proof_env(GROUP="0", SHARDS="0",
                         MUTMUT_GRAFANA_TMP=base,
                         MUTMUT_GRAFANA_DEEP_BUDGET_BYTES=None)
        try:
            with _ProofClock([1000.0, 1002.0]):
                rc = mg.main(["prog", "ship"])
            assert rc == 0
            assert calls["diag_base"] == base, calls
            assert calls["record"] == (base, 2000.0, True), calls
            # deep budget invalid rejects exact
            old2 = _proof_env(
                MUTMUT_GRAFANA_DEEP_BUDGET_BYTES="bogus")
            try:
                try:
                    mg.main(["prog", "ship"])
                    raise AssertionError("no reject")
                except SystemExit as e:
                    assert str(e) == (
                        "REJECT mutmut-grafana-env-invalid "
                        "env=MUTMUT_GRAFANA_DEEP_BUDGET_BYTES"), e
            finally:
                _proof_env_restore(old2)
            # default base is /tmp exact (#465: push sentinel
            # raises before any status/state commit, so this
            # leg never writes live /tmp heartbeat files;
            # executing ship to completion overwrote the
            # live shipper status with fixture strings on
            # proof 52321739960)
            class _ShipSentinel465(Exception):
                pass
            def _sentinel_465(streams, token):
                raise _ShipSentinel465
            old2 = _proof_env(MUTMUT_GRAFANA_TMP=None)
            try:
                mg.push_streams = _sentinel_465
                try:
                    with _ProofClock([1000.0, 1002.0]):
                        mg.main(["prog", "ship"])
                    raise AssertionError("no sentinel")
                except _ShipSentinel465:
                    pass
                assert calls["diag_base"] == "/tmp", calls
            finally:
                mg.push_streams = lambda streams, token: 3
                _proof_env_restore(old2)
        finally:
            _proof_env_restore(old)
            for name, fn in real.items():
                setattr(mg, name, fn)
        # watchdog: queued is a valid status; bogus rejects exact
        state_path = os.path.join(td, "wd.json")
        mg.query_latest = lambda run, g, token: now
        old = _proof_env(WATCHDOG_STATUS="queued", RUNNERS="1",
                         WATCHDOG_RUN="42", WATCHDOG_NOW=str(now),
                         WATCHDOG_STATE=state_path)
        try:
            rc = mg.main(["prog", "watchdog"])
            assert rc == 0, rc
            old2 = _proof_env(WATCHDOG_STATUS="bogus")
            try:
                try:
                    mg.main(["prog", "watchdog"])
                    raise AssertionError("no reject")
                except SystemExit as e:
                    assert str(e) == (
                        "REJECT mutmut-grafana-env-invalid "
                        "env=WATCHDOG_STATUS"), e
            finally:
                _proof_env_restore(old2)
        finally:
            _proof_env_restore(old)
            mg.query_latest = real["query_latest"]

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_b_deadline_clock_advance():
    now = 1700000000.0
    with tempfile.TemporaryDirectory() as td:
        base, root = _proof_diag_base(td)
        _proof_shard_dir(base, 0, launched_age=1000, out_age=1,
                         cache_rows=["ok_killed"])
        old = _proof_diag_env(root, MUTMUT_DIAG_BUDGET_MS="1000")
        try:
            # clock advances to deadline during shard counts:
            # after-loop check equality names deadline fields
            clock = _ProofClock([1000.0])
            real_counts = mg._diag_shard_counts
            def counts_advance(path, deadline=None):
                out = real_counts(path, deadline=deadline)
                clock.values = [1001.0]
                return out
            mg._diag_shard_counts = counts_advance
            try:
                with clock:
                    line = mg._diag_for_ship(0, [0], base, now,
                                             {0: ([], 5)})
            finally:
                mg._diag_shard_counts = real_counts
            assert "worker=unavailable:deadline," \
                   "state=unavailable:deadline" in line, line
            assert "cpu=unavailable:deadline" in line, line
            # clock advances during system sampling: backlog
            # loop first check equality names backlog deadline
            clock = _ProofClock([1000.0])
            real_system = mg._diag_sample_system
            def system_advance(proc_root, sample, deadline=None):
                real_system(proc_root, sample, deadline=deadline)
                clock.values = [1001.0]
            mg._diag_sample_system = system_advance
            try:
                with clock:
                    line = mg._diag_for_ship(0, [0], base, now,
                                             {0: ([], 0)})
            finally:
                mg._diag_sample_system = real_system
            assert "backlog_bytes=unavailable:deadline" in line, line
            # clock advances during backlog getsize: recheck
            # equality after loop names backlog deadline
            clock = _ProofClock([1000.0])
            real_getsize = mg.os.path.getsize
            def getsize_advance(path):
                out = real_getsize(path)
                if path.endswith("/out"):
                    clock.values = [1001.0]
                return out
            mg.os.path.getsize = getsize_advance
            try:
                with clock:
                    line = mg._diag_for_ship(0, [0], base, now,
                                             {0: ([], 0)})
            finally:
                mg.os.path.getsize = real_getsize
            assert "backlog_bytes=unavailable:deadline" in line, line
            # tmp deadline reason names tmp unavailable exact
            real_tmp = mg._diag_tmp_bytes
            mg._diag_tmp_bytes = lambda b, d: (0, True, "deadline")
            try:
                with _ProofClock([1000.0]):
                    line = mg._diag_for_ship(0, [0], base, now,
                                             {0: ([], 5)})
            finally:
                mg._diag_tmp_bytes = real_tmp
            assert "tmp_bytes=unavailable:deadline" in line, line
        finally:
            _proof_env_restore(old)

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_b_query_and_push_failure():
    seen = {}
    real_open = mg._open
    class Resp:
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            return False
        def read(self):
            return b'{"data":{"result":[]}}'
    def fake_open(req, what, timeout=30):
        seen["headers"] = {k.lower(): v
                           for k, v in req.header_items()}
        seen["what"] = what
        return Resp()
    mg._open = fake_open
    try:
        assert mg.query_latest("42", 0, "tok") is None
        assert seen["headers"]["authorization"] == \
            mg._auth("tok"), seen
        assert seen["what"] == "query"
    finally:
        mg._open = real_open
    # push failure records exact push_ms and re-raises
    with tempfile.TemporaryDirectory() as td:
        base = os.path.join(td, "base"); os.makedirs(base)
        os.makedirs(os.path.join(base, "s0"))
        calls = {}
        real = {name: getattr(mg, name) for name in
                ("surface_peek", "tail_peek", "streams_for",
                 "push_streams", "_diag_line_for_ship",
                 "_diag_record_push", "heartbeat_verdict")}
        mg.surface_peek = lambda p, s: (["surface"], "digest")
        mg.tail_peek = lambda p, s, max_bytes=None: ([], 0)
        mg.streams_for = lambda *a, **k: []
        def boom(streams, token):
            raise SystemExit("REJECT push")
        mg.push_streams = boom
        mg._diag_line_for_ship = lambda *a: "diag=heartbeat x"
        mg._diag_record_push = lambda b, ms, ok: calls.update(
            record=(b, ms, ok))
        mg.heartbeat_verdict = lambda g, n, last: "HEARTBEAT ok"
        old = _proof_env(GROUP="0", SHARDS="0",
                         MUTMUT_GRAFANA_TMP=base)
        try:
            with _ProofClock([1000.0, 1002.0]):
                try:
                    mg.main(["prog", "ship"])
                    raise AssertionError("no reject")
                except SystemExit as e:
                    assert str(e) == "REJECT push"
            assert calls["record"] == (base, 2000.0, False), calls
        finally:
            _proof_env_restore(old)
            for name, fn in real.items():
                setattr(mg, name, fn)

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_b_state_procs_preserved():
    now = 1700000000.0
    with tempfile.TemporaryDirectory() as td:
        base, root = _proof_diag_base(
            td, state={"procs": {"222": 150}, "push_ms": 42})
        _proof_shard_dir(base, 0, launched_age=1000, out_age=1,
                         cache_rows=["ok_killed"])
        old = _proof_diag_env(root, MUTMUT_DIAG_BUDGET_MS="0")
        try:
            with _ProofClock([1000.0]):
                line = mg._diag_for_ship(0, [0], base, now,
                                         {0: ([], 5)})
        finally:
            _proof_env_restore(old)
        assert "shards=unavailable:deadline" in line, line
        state = json.load(open(os.path.join(
            base, "grafana-diag.state")))
        assert state["procs"] == {"222": 150}, state
        assert state["push_ms"] == 42, state

# [utest->req~req-062~1]
def test_kill_207_proof52023241288_graf_b_partition_exact():
    # Machine-readable per-row evidence gate: every row must
    # carry id, file:line, the exact diff, the individual
    # result and an evidence token, all exact-matched below;
    # a prose-only, altered-diff, altered-evidence or
    # swapped-result row rejects by name (controls at end).
    # Static exact-match fixture over the doc rows; run
    # provenance and red-alone evidence are recorded in
    # the doc section, not re-executed by this gate.
    import re
    root = os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))
    text = open(os.path.join(
        root, "docs/mutmut-survivors-207.md")).read()
    marker = ("## Run 52023241288 lane graf-b "
              "(86 = 65 killed + 21 equivalent)")
    assert marker in text, \
        "proof 52023241288 graf-b partition section absent (#207)"
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    row_re = re.compile(
        r"(?m)^- (\d+) ([^\s:]+:\d+) diff=`([^`]+)`->`([^`]+)` "
        r"result=(killed|equivalent) evidence=(\S+)"
        r"(?: -- .*)?$")
    kill_ev = ("test_kill_207_proof52023241288_graf_b_"
               "*:red-alone")
    expected = [
        (8127, 'tools/mutmut_grafana.py:652', 'launching = False',
         'launching = None', 'equivalent', 'proof'),
        (8140, 'tools/mutmut_grafana.py:665', 'row["done"] = None',
         'row["XXdoneXX"] = None', 'equivalent', 'proof'),
        (8144, 'tools/mutmut_grafana.py:667', 'and reason != "deadline"',
         'and reason != "XXdeadlineXX"', 'killed', kill_ev),
        (8147, 'tools/mutmut_grafana.py:669', 'else "not-started")',
         'else "XXnot-startedXX")', 'killed', kill_ev),
        (8163, 'tools/mutmut_grafana.py:683', '0, int(now - mtime))',
         '1, int(now - mtime))', 'killed', kill_ev),
        (8166, 'tools/mutmut_grafana.py:685', 'row["progress_age_s"] = None',
         'row["XXprogress_age_sXX"] = None', 'equivalent', 'proof'),
        (8169, 'tools/mutmut_grafana.py:687', 'f"shard{shard}-age"] = "out-missing"',
         'f"XXshard{shard}-ageXX"] = "out-missing"', 'equivalent', 'proof'),
        (8172, 'tools/mutmut_grafana.py:688', 'if launched and not terminal \\',
         'if launched and  terminal \\', 'killed', kill_ev),
        (8176, 'tools/mutmut_grafana.py:691', 'f"shard{shard}-age")',
         'f"XXshard{shard}-ageXX")', 'killed', kill_ev),
        (8179, 'tools/mutmut_grafana.py:694', 'if time.monotonic() >= deadline:',
         'if time.monotonic() > deadline:', 'equivalent', 'proof'),
        (8181, 'tools/mutmut_grafana.py:700', 'row.setdefault("worker",',
         'row.setdefault("XXworkerXX",', 'killed', kill_ev),
        (8182, 'tools/mutmut_grafana.py:701', '"unavailable:deadline")',
         '"XXunavailable:deadlineXX")', 'killed', kill_ev),
        (8183, 'tools/mutmut_grafana.py:702', 'row.setdefault("state",',
         'row.setdefault("XXstateXX",', 'killed', kill_ev),
        (8184, 'tools/mutmut_grafana.py:703', '"unavailable:deadline")',
         '"XXunavailable:deadlineXX")', 'killed', kill_ev),
        (8213, 'tools/mutmut_grafana.py:728', 'row["state"] = f"unavailable:{proc_reason}"',
         'row["XXstateXX"] = f"unavailable:{proc_reason}"', 'killed', kill_ev),
        (8214, 'tools/mutmut_grafana.py:728', 'row["state"] = f"unavailable:{proc_reason}"',
         'row["state"] = f"XXunavailable:{proc_reason}XX"', 'killed', kill_ev),
        (8215, 'tools/mutmut_grafana.py:728', 'row["state"] = f"unavailable:{proc_reason}"',
         'row["state"] = None', 'killed', kill_ev),
        (8225, 'tools/mutmut_grafana.py:734', 'max(0, int(now - (btime',
         'max(1, int(now - (btime', 'killed', kill_ev),
        (8237, 'tools/mutmut_grafana.py:740', 'row.get("done") is None',
         'row.get("XXdoneXX") is None', 'killed', kill_ev),
        (8238, 'tools/mutmut_grafana.py:740', 'row.get("done") is None',
         'row.get("done") is not None', 'killed', kill_ev),
        (8240, 'tools/mutmut_grafana.py:741', 'or row["done"] < row["total"]):',
         'or row["done"] <= row["total"]):', 'killed', kill_ev),
        (8255, 'tools/mutmut_grafana.py:748', 'row["state"] = "ok"',
         'row["XXstateXX"] = "ok"', 'equivalent', 'proof'),
        (8276, 'tools/mutmut_grafana.py:762', 'truncated = False',
         'truncated = True', 'killed', kill_ev),
        (8277, 'tools/mutmut_grafana.py:762', 'truncated = False',
         'truncated = None', 'equivalent', 'proof'),
        (8279, 'tools/mutmut_grafana.py:763', 'backlog_expired = False',
         'backlog_expired = None', 'equivalent', 'proof'),
        (8280, 'tools/mutmut_grafana.py:765', 'if time.monotonic() >= deadline:',
         'if time.monotonic() > deadline:', 'equivalent', 'proof'),
        (8281, 'tools/mutmut_grafana.py:766', 'backlog_expired = True',
         'backlog_expired = False', 'equivalent', 'proof'),
        (8282, 'tools/mutmut_grafana.py:766', 'backlog_expired = True',
         'backlog_expired = None', 'equivalent', 'proof'),
        (8283, 'tools/mutmut_grafana.py:767', 'break',
         'continue', 'equivalent', 'proof'),
        (8289, 'tools/mutmut_grafana.py:772', 'continue',
         'break', 'killed', kill_ev),
        (8290, 'tools/mutmut_grafana.py:775', '0, os.path.getsize(path) - offset)',
         '1, os.path.getsize(path) - offset)', 'killed', kill_ev),
        (8291, 'tools/mutmut_grafana.py:775', '0, os.path.getsize(path) - offset)',
         '0, os.path.getsize(path) + offset)', 'killed', kill_ev),
        (8295, 'tools/mutmut_grafana.py:778', 'backlog_bytes += remaining',
         'backlog_bytes = remaining', 'killed', kill_ev),
        (8298, 'tools/mutmut_grafana.py:780', 'if take < remaining:',
         'if take <= remaining:', 'killed', kill_ev),
        (8303, 'tools/mutmut_grafana.py:786', 'backlog_lines += chunk.count(b"\\n") + (',
         'backlog_lines = chunk.count(b"\\n") + (', 'killed', kill_ev),
        (8306, 'tools/mutmut_grafana.py:786', 'backlog_lines += chunk.count(b"\\n") + (',
         'backlog_lines += chunk.count(b"\\n") - (', 'killed', kill_ev),
        (8315, 'tools/mutmut_grafana.py:794', 'time.monotonic() >= deadline',
         'time.monotonic() > deadline', 'killed', kill_ev),
        (8336, 'tools/mutmut_grafana.py:815', 'sample["unavailable"]["checkpoint"] = \\',
         'sample["unavailable"]["XXcheckpointXX"] = \\', 'equivalent', 'proof'),
        (8344, 'tools/mutmut_grafana.py:821', '"checkpoint")',
         '"XXcheckpointXX")', 'killed', kill_ev),
        (8352, 'tools/mutmut_grafana.py:827', 'sample["sampler_failures"].append("disk")',
         'sample["sampler_failures"].append("XXdiskXX")', 'killed', kill_ev),
        (8355, 'tools/mutmut_grafana.py:830', 'if tmp_reason == "deadline":',
         'if tmp_reason == "XXdeadlineXX":', 'killed', kill_ev),
        (8359, 'tools/mutmut_grafana.py:837', 'sample["cache_bytes"] = cache_bytes',
         'sample["XXcache_bytesXX"] = cache_bytes', 'killed', kill_ev),
        (8360, 'tools/mutmut_grafana.py:837', 'sample["cache_bytes"] = cache_bytes',
         'sample["cache_bytes"] = None', 'killed', kill_ev),
        (8361, 'tools/mutmut_grafana.py:838', 'sample["sampler_ms"] = int(',
         'sample["XXsampler_msXX"] = int(', 'killed', kill_ev),
        (8362, 'tools/mutmut_grafana.py:839', '(time.monotonic() - started) * 1000)',
         '(time.monotonic() + started) * 1000)', 'killed', kill_ev),
        (8363, 'tools/mutmut_grafana.py:839', '(time.monotonic() - started) * 1000)',
         '(time.monotonic() - started) / 1000)', 'killed', kill_ev),
        (8364, 'tools/mutmut_grafana.py:839', '(time.monotonic() - started) * 1000)',
         '(time.monotonic() - started) * 1001)', 'killed', kill_ev),
        (8365, 'tools/mutmut_grafana.py:839', 'sample["sampler_ms"] = int( / (time.monotonic() - started) * 1000)',
         'sample["sampler_ms"] = None', 'killed', kill_ev),
        (8378, 'tools/mutmut_grafana.py:847', 'else state.get("procs", {})),',
         'else state.get("XXprocsXX", {})),', 'killed', kill_ev),
        (8383, 'tools/mutmut_grafana.py:850', '"push_ms": state.get("push_ms"),',
         '"XXpush_msXX": state.get("push_ms"),', 'killed', kill_ev),
        (8384, 'tools/mutmut_grafana.py:850', '"push_ms": state.get("push_ms"),',
         '"push_ms": state.get("XXpush_msXX"),', 'killed', kill_ev),
        (8395, 'tools/mutmut_grafana.py:859', 'state.get("push_fails", 0) + 1',
         'state.get("XXpush_failsXX", 0) + 1', 'killed', kill_ev),
        (8396, 'tools/mutmut_grafana.py:859', 'state.get("push_fails", 0) + 1',
         'state.get("push_fails", 1) + 1', 'killed', kill_ev),
        (8404, 'tools/mutmut_grafana.py:868', '"group": group, "ts": now, "shards": None,',
         '"group": group, "ts": now, "XXshardsXX": None,', 'equivalent', 'proof'),
        (8405, 'tools/mutmut_grafana.py:869', '"unavailable": {"shards": reason, "cpu": reason,',
         '"XXunavailableXX": {"shards": reason, "cpu": reason,', 'killed', kill_ev),
        (8406, 'tools/mutmut_grafana.py:869', '"unavailable": {"shards": reason, "cpu": reason,',
         '"unavailable": {"XXshardsXX": reason, "cpu": reason,', 'killed', kill_ev),
        (8407, 'tools/mutmut_grafana.py:869', '"unavailable": {"shards": reason, "cpu": reason,',
         '"unavailable": {"shards": reason, "XXcpuXX": reason,', 'killed', kill_ev),
        (8408, 'tools/mutmut_grafana.py:870', '"ram": reason, "swap": reason,',
         '"XXramXX": reason, "swap": reason,', 'killed', kill_ev),
        (8409, 'tools/mutmut_grafana.py:870', '"ram": reason, "swap": reason,',
         '"ram": reason, "XXswapXX": reason,', 'killed', kill_ev),
        (8410, 'tools/mutmut_grafana.py:871', '"load": reason, "procs": reason,',
         '"XXloadXX": reason, "procs": reason,', 'killed', kill_ev),
        (8411, 'tools/mutmut_grafana.py:871', '"load": reason, "procs": reason,',
         '"load": reason, "XXprocsXX": reason,', 'killed', kill_ev),
        (8412, 'tools/mutmut_grafana.py:872', '"backlog": reason,',
         '"XXbacklogXX": reason,', 'killed', kill_ev),
        (8413, 'tools/mutmut_grafana.py:873', '"checkpoint": reason,',
         '"XXcheckpointXX": reason,', 'killed', kill_ev),
        (8414, 'tools/mutmut_grafana.py:874', '"disk": reason, "tmp": reason,',
         '"XXdiskXX": reason, "tmp": reason,', 'killed', kill_ev),
        (8415, 'tools/mutmut_grafana.py:874', '"disk": reason, "tmp": reason,',
         '"disk": reason, "XXtmpXX": reason,', 'killed', kill_ev),
        (8416, 'tools/mutmut_grafana.py:875', '"cache": reason,',
         '"XXcacheXX": reason,', 'killed', kill_ev),
        (8417, 'tools/mutmut_grafana.py:876', '"elapsed_s": reason,',
         '"XXelapsed_sXX": reason,', 'killed', kill_ev),
        (8418, 'tools/mutmut_grafana.py:877', '"sampler_ms": reason},',
         '"XXsampler_msXX": reason},', 'killed', kill_ev),
        (8420, 'tools/mutmut_grafana.py:879', '"checkpoint_state": "idle", "push_fails": 0})',
         '"XXcheckpoint_stateXX": "idle", "push_fails": 0})', 'equivalent', 'proof'),
        (8421, 'tools/mutmut_grafana.py:879', '"checkpoint_state": "idle", "push_fails": 0})',
         '"checkpoint_state": "XXidleXX", "push_fails": 0})', 'killed', kill_ev),
        (8422, 'tools/mutmut_grafana.py:879', '"checkpoint_state": "idle", "push_fails": 0})',
         '"checkpoint_state": "idle", "XXpush_failsXX": 0})', 'equivalent', 'proof'),
        (8423, 'tools/mutmut_grafana.py:879', '"checkpoint_state": "idle", "push_fails": 0})',
         '"checkpoint_state": "idle", "push_fails": 1})', 'killed', kill_ev),
        (8428, 'tools/mutmut_grafana.py:891', 'fixture = src[start:] if start >= 0 else ""',
         'fixture = src[start:] if start >= 0 else "XXXX"', 'equivalent', 'proof'),
        (8431, 'tools/mutmut_grafana.py:892', 'end = fixture.find("\\ndef test_", 1)',
         'end = fixture.find("\\ndef test_", 2)', 'equivalent', 'proof'),
        (8433, 'tools/mutmut_grafana.py:893', 'fixture = fixture[:end] if end >= 0 else fixture',
         'fixture = fixture[:end] if end > 0 else fixture', 'equivalent', 'proof'),
        (8434, 'tools/mutmut_grafana.py:893', 'fixture = fixture[:end] if end >= 0 else fixture',
         'fixture = fixture[:end] if end >= 1 else fixture', 'equivalent', 'proof'),
        (8604, 'tools/mutmut_grafana.py:1093', 'log_agent.guard("\\n".join(line for s in streams',
         'log_agent.guard("XX\\nXX".join(line for s in streams', 'killed', kill_ev),
        (8656, 'tools/mutmut_grafana.py:1132', 'raise ValueError("non-finite deadline")',
         'raise ValueError("XXnon-finite deadlineXX")', 'equivalent', 'proof'),
        (8798, 'tools/mutmut_grafana.py:1266', 'headers={"Authorization": _auth(token)})',
         'headers={"XXAuthorizationXX": _auth(token)})', 'killed', kill_ev),
        (8883, 'tools/mutmut_grafana.py:1343', 'base = os.environ.get("MUTMUT_GRAFANA_TMP", "/tmp")',
         'base = os.environ.get("MUTMUT_GRAFANA_TMP", "XX/tmpXX")', 'killed', kill_ev),
        (8893, 'tools/mutmut_grafana.py:1352', '"REJECT mutmut-grafana-env-invalid "',
         '"XXREJECT mutmut-grafana-env-invalid XX"', 'killed', kill_ev),
        (8916, 'tools/mutmut_grafana.py:1389', 'base, (time.monotonic() - push_started) * 1000,',
         'base, (time.monotonic() + push_started) * 1000,', 'killed', kill_ev),
        (8917, 'tools/mutmut_grafana.py:1389', 'base, (time.monotonic() - push_started) * 1000,',
         'base, (time.monotonic() - push_started) / 1000,', 'killed', kill_ev),
        (8918, 'tools/mutmut_grafana.py:1389', 'base, (time.monotonic() - push_started) * 1000,',
         'base, (time.monotonic() - push_started) * 1001,', 'killed', kill_ev),
        (8995, 'tools/mutmut_grafana.py:1466', 'if status not in ("queued", "in_progress", "completed",',
         'if status not in ("XXqueuedXX", "in_progress", "completed",', 'killed', kill_ev),
        (8998, 'tools/mutmut_grafana.py:1470', 'raise SystemExit("REJECT mutmut-grafana-env-invalid "',
         'raise SystemExit("XXREJECT mutmut-grafana-env-invalid XX"', 'killed', kill_ev)]
    def validate(sec):
        rows = [(int(i), loc, old, new, result, ev)
                for i, loc, old, new, result, ev
                in row_re.findall(sec)]
        bullets = re.findall(r"(?m)^- ", sec)
        if len(bullets) != 86 or len(rows) != 86:
            return (f"graf-b partition machine rows "
                    f"{len(rows)}/86 bullets {len(bullets)} "
                    f"(#207)")
        if rows != expected:
            for got, want in zip(rows, expected):
                if got != want:
                    return (f"graf-b partition row evidence "
                            f"{got} != {want} (#207)")
            return "graf-b partition row order (#207)"
        ids = [r[0] for r in rows]
        if len(set(ids)) != 86:
            return "graf-b partition overlap (#207)"
        killed = sum(r[4] == "killed" for r in rows)
        equiv = sum(r[4] == "equivalent" for r in rows)
        if (killed, equiv) != (65, 21):
            return (f"graf-b partition arithmetic "
                    f"{killed}+{equiv} != 65+21 (#207)")
        return None
    reject = validate(section)
    assert reject is None, reject
    # made-to-fail controls: each defect class reds by name
    first = row_re.search(section).group(0)
    for label, bad in (
            ("prose-only", section.replace(
                first, "- 8127 tools/mutmut_grafana.py:652: "
                "trust me, it is equivalent", 1)),
            ("altered-diff", section.replace(
                "diff=`launching = False`"
                "->`launching = None`",
                "diff=`launching = False`"
                "->`launching = True`", 1)),
            ("altered-evidence", section.replace(
                "evidence=" + kill_ev,
                "evidence=prose:trust-me", 1)),
            ("swapped-result", section.replace(
                "result=equivalent", "result=killed", 1))):
        assert validate(bad) is not None, \
            f"graf-b partition control {label} accepted (#207)"

# [utest->req~req-062~1]
def test_kill_207_proof52057864855_diag_pressure_disk_exact():
    # Proof 52057864855 killable survivors, keyed by file:line+diff,
    # re-enumerated on main 1fe928d (runner-calibrated ids
    # 8324, 9021-9026, 9035, 9038, 9039, 9041, 9042):
    # tools/mutmut_grafana.py:798 sample["disk_free_bytes"] key
    # rename; :1494-1502 _diag_pressure total/used/procs reads,
    # counts + 1 -> + 2, 100.0 factor, * -> /, > 85 -> >= 85 / > 86.
    # Each mutant applied alone reds this test; green unmutated.
    p = mg._diag_pressure
    # ram leg: past 85 true, at 85 false, 85.5 true, 84.5 false
    assert p({"ram_total_bytes": 100, "ram_used_bytes": 90,
              "procs": []}) is True
    assert p({"ram_total_bytes": 100, "ram_used_bytes": 85,
              "procs": []}) is False
    assert p({"ram_total_bytes": 1000, "ram_used_bytes": 855,
              "procs": []}) is True
    assert p({"ram_total_bytes": 1000, "ram_used_bytes": 845,
              "procs": []}) is False
    # procs leg: 129 shard procs true, 65 false, non-shard ignored
    assert p({"procs": [{"shard": i} for i in range(129)]}) is True
    assert p({"procs": [{"shard": i} for i in range(65)]}) is False
    assert p({"procs": [{"shard": None}] * 200}) is False
    assert p({}) is False
    # disk_free_bytes sampled value reaches the diag line exact
    import collections
    orig_disk = mg.shutil.disk_usage
    mg.shutil.disk_usage = lambda path: collections.namedtuple(
        "usage", "total used free")(1000, 576, 424)
    try:
        with tempfile.TemporaryDirectory() as td:
            line = mg._diag_line_for_ship(
                0, [0], td, 1767225600, {0: ([], 0)})
    finally:
        mg.shutil.disk_usage = orig_disk
    assert "disk_free_bytes=424" in line, line

# [utest->req~req-062~1]
def test_kill_207_proof52057864855_partition_exact():
    # Machine-readable gate for the 20-row proof 52057864855
    # partition section (12 killed + 8 equivalent): exact
    # id/file:line/diff/result/evidence rows plus row-block
    # sha256; fabricated, swapped-result, altered-diff and
    # prose-only controls must reject by name.
    import hashlib, re
    root = os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))
    text = open(os.path.join(
        root, "docs/mutmut-survivors-207.md")).read()
    marker = ("## Run 52057864855 partition "
              "(20 = 12 killed + 8 equivalent)")
    assert marker in text, \
        "proof 52057864855 partition section absent (#207)"
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    row_re = re.compile(
        r"(?m)^- (\d+) ([^\s:]+:\d+) diff=`([^`]+)`->`([^`]+)` "
        r"result=(killed|equivalent) evidence=(\S+)"
        r"(?: -- .*)?$")
    kill_ev = ("test_kill_207_proof52057864855_"
               "diag_pressure_disk_exact:red-alone")
    expected = [(1517, 'clean/log_agent.py:1554', 'for a in range(3):', 'for a in range(4):', 'equivalent', 'proof'), (2445, 'clean/log_agent.py:2374', 'return True', 'return False', 'equivalent', 'proof'), (2507, 'clean/log_agent.py:2404', 'done = False', 'done = None', 'equivalent', 'proof'), (2604, 'clean/log_agent.py:2478', 'echo_n = 0', 'echo_n = None', 'equivalent', 'proof'), (3097, 'clean/log_agent.py:2725', 'for attempt in range(1, GH_GET_MAX_ATTEMPTS + 1):', 'for attempt in range(1, GH_GET_MAX_ATTEMPTS + 2):', 'equivalent', 'proof'), (3194, 'clean/log_agent.py:2785', 'for attempt in range(6):', 'for attempt in range(7):', 'equivalent', 'proof'), (3447, 'clean/log_agent.py:3028', 'result["expected_seq"] = cutoff', 'result["XXexpected_seqXX"] = cutoff', 'equivalent', 'proof'), (5852, 'tools/governance_gate.py:814', 'r"(?im)^Failing test:\\s*\\u0060?(test_\\w+)", issue_body or "")', 'r"(?im)^Failing test:\\s*\\u0060?(test_\\w+)", issue_body or "XXXX")', 'equivalent', 'proof'), (8324, 'tools/mutmut_grafana.py:798', 'sample["disk_free_bytes"] = \\', 'sample["XXdisk_free_bytesXX"] = \\', 'killed', 'test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone'), (9021, 'tools/mutmut_grafana.py:1494', 'total = sample.get("ram_total_bytes")', 'total = sample.get("XXram_total_bytesXX")', 'killed', 'test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone'), (9022, 'tools/mutmut_grafana.py:1494', 'total = sample.get("ram_total_bytes")', 'total = None', 'killed', 'test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone'), (9023, 'tools/mutmut_grafana.py:1495', 'used = sample.get("ram_used_bytes")', 'used = sample.get("XXram_used_bytesXX")', 'killed', 'test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone'), (9024, 'tools/mutmut_grafana.py:1495', 'used = sample.get("ram_used_bytes")', 'used = None', 'killed', 'test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone'), (9025, 'tools/mutmut_grafana.py:1496', 'procs = sample.get("procs")', 'procs = sample.get("XXprocsXX")', 'killed', 'test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone'), (9026, 'tools/mutmut_grafana.py:1496', 'procs = sample.get("procs")', 'procs = None', 'killed', 'test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone'), (9035, 'tools/mutmut_grafana.py:1500', 'counts[p["shard"]] = counts.get(p["shard"], 0) + 1', 'counts[p["shard"]] = counts.get(p["shard"], 0) + 2', 'killed', 'test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone'), (9038, 'tools/mutmut_grafana.py:1502', 'and 100.0 * used / total > 85)', 'and 101.0 * used / total > 85)', 'killed', 'test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone'), (9039, 'tools/mutmut_grafana.py:1502', 'and 100.0 * used / total > 85)', 'and 100.0 / used / total > 85)', 'killed', 'test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone'), (9041, 'tools/mutmut_grafana.py:1502', 'and 100.0 * used / total > 85)', 'and 100.0 * used / total >= 85)', 'killed', 'test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone'), (9042, 'tools/mutmut_grafana.py:1502', 'and 100.0 * used / total > 85)', 'and 100.0 * used / total > 86)', 'killed', 'test_kill_207_proof52057864855_diag_pressure_disk_exact:red-alone')]
    # normalise kill evidence token in expected rows
    expected = [(i, loc, old, new, res,
                 kill_ev if res == "killed" else ev)
                for i, loc, old, new, res, ev in expected]
    def validate(sec):
        rows = [(int(i), loc, old, new, result, ev)
                for i, loc, old, new, result, ev
                in row_re.findall(sec)]
        bullets = re.findall(r"(?m)^- ", sec)
        if len(bullets) != 20 or len(rows) != 20:
            return (f"proof52057864855 partition machine rows "
                    f"{len(rows)}/20 bullets {len(bullets)} "
                    f"(#207)")
        if rows != expected:
            for got, want in zip(rows, expected):
                if got != want:
                    return (f"proof52057864855 partition row "
                            f"evidence {got} != {want} (#207)")
            return "proof52057864855 partition row order (#207)"
        ids = [r[0] for r in rows]
        if len(set(ids)) != 20:
            return "proof52057864855 partition overlap (#207)"
        killed = sum(r[4] == "killed" for r in rows)
        equiv = sum(r[4] == "equivalent" for r in rows)
        if (killed, equiv) != (12, 8):
            return (f"proof52057864855 partition arithmetic "
                    f"{killed}+{equiv} != 12+8 (#207)")
        block = "\n".join(
            ln for ln in sec.splitlines()
            if ln.startswith("- ")) + "\n"
        digest = hashlib.sha256(block.encode()).hexdigest()
        if digest != "01222b0f9ec8865490dc19c5e6eb26303e92a307d8a7d49f1e766b0fec4c8856":
            return (f"proof52057864855 partition row-block "
                    f"sha256 {digest} (#207)")
        return None
    def source_reject(rows):
        # Cubic P2, completed at rebase onto main 1fe928d:
        # exact doc rows alone could be jointly altered
        # with the fixture, so each cited old fragment
        # must occur on the exact cited source line.
        # No exemptions: the proof-head sum(1 for p in
        # procs) row is re-keyed to its current analogue
        # counts.get(p["shard"], 0) + 1 -> + 2.
        cache = {}
        for i, loc, old_frag, new_frag, result, ev in rows:
            rel, _, lineno = loc.rpartition(":")
            if rel not in cache:
                cache[rel] = open(os.path.join(
                    root, rel)).read().splitlines()
            frag = old_frag.replace("\\u0060", "`")
            lines = cache[rel]
            if not 1 <= int(lineno) <= len(lines) \
                    or frag not in lines[int(lineno) - 1]:
                return (f"proof52057864855 partition source "
                        f"line mismatch {i} {loc} (#207)")
        return None
    reject = validate(section)
    assert reject is None, reject
    rows = [(int(i), loc, old_f, new_f, result, ev)
            for i, loc, old_f, new_f, result, ev
            in row_re.findall(section)]
    reject = source_reject(rows)
    assert reject is None, reject
    assert source_reject([(
        999999, "tools/mutmut_grafana.py:1",
        "no such fragment xyzzy", "y", "killed",
        kill_ev)]) is not None, \
        "proof52057864855 partition control " \
        "fabricated-fragment accepted (#207)"
    assert source_reject([(
        999998, "tools/mutmut_grafana.py:799",
        'sample["disk_free_bytes"] = \\', "y", "killed",
        kill_ev)]) is not None, \
        "proof52057864855 partition control " \
        "stale-line accepted (#207)"
    first = row_re.search(section).group(0)
    for label, bad in (
            ("fabricated", section + "\n- 999999 "
             "tools/mutmut_grafana.py:1 diff=`x`->`y` "
             "result=killed evidence=" + kill_ev),
            ("swapped-result", section.replace(
                "result=equivalent", "result=killed", 1)),
            ("altered-diff", section.replace(
                "diff=`for a in range(3):`",
                "diff=`for a in range(5):`", 1)),
            ("prose-only", section.replace(
                first, "- 1517 clean/log_agent.py:1554: "
                "trust me, it is equivalent", 1))):
        assert validate(bad) is not None, \
            f"proof52057864855 partition control {label} " \
            f"accepted (#207)"



# [utest->req~req-062~1]
def test_kill_207_smoke_52138399275_survivors_exact():
    # Enhanced smoke 52138399275 (shards 0-1) killable survivors,
    # keyed by exact file:line+diff in docs/mutmut-survivors-207.md:
    # grafana 8256/8258/8409, runner 9195/9196/9273/9309/9310/
    # 9338/9374/9411/9414/9525/9547/9576/9713/9866. Each mutant
    # applied alone reds this test; green unmutated. Equivalents
    # 8040/9651 are documented with proof + differential probe:
    # the diag-env line below is identical either way (8040), and
    # the stubbed enhanced run below survives identically with
    # nodeids None or "" (9651, both falsy at both reads).
    import collections, contextlib, importlib.util, io, types
    _Mid = collections.namedtuple(
        "_Mid", "line_number index line")
    root = os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))
    spec = importlib.util.spec_from_file_location(
        "mutmut_runner_smoke19",
        os.path.join(root, "tools/mutmut_runner.py"))
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)
    # 8409: fixture region starting at offset 0 is found exact
    src0 = ("def test_mutmut207_grafana_exact():\n"
            "    tmp207 = tempfile.mkdtemp()\n"
            "    env = 'MUTMUT_GRAFANA_TMP=tmp207'\n")
    assert mg.baseline_isolation_guard(src0) is True
    assert mg.baseline_isolation_guard("x\n" + src0) is True
    assert mg.baseline_isolation_guard("no fixture\n") is False
    # 8256/8258 (+8040 probe): untruncated, unexpired backlog
    # exact; diag-env line names shards unavailable exact
    with tempfile.TemporaryDirectory() as td:
        sdir = os.path.join(td, "s0"); os.makedirs(sdir)
        open(os.path.join(sdir, "out"), "w").write("a\nb\nc\n")
        saved_env = dict(os.environ)
        for key in ("MUTMUT_DIAG_BUDGET_MS", "MUTMUT_DIAG_STALL_S",
                    "MUTMUT_DIAG_LAUNCH_GRACE_S",
                    "MUTMUT_DIAG_PROC_ROOT"):
            os.environ.pop(key, None)
        try:
            line = mg._diag_for_ship(0, [0], td, 1767225600,
                                     {0: ([], 0)})
            assert "backlog_bytes=6 backlog_lines=3 " in line, line
            os.environ["MUTMUT_DIAG_BUDGET_MS"] = "bad"
            line = mg._diag_for_ship(0, [0], td, 1767225600,
                                     {0: ([], 0)})
            assert "shards=unavailable:diag-env " in line, line
        finally:
            os.environ.clear(); os.environ.update(saved_env)
    # 9195/9196: ancestor walk includes 2 and 1, never 0
    with tempfile.TemporaryDirectory() as td:
        chain = {os.getpid(): 2, 2: 1, 1: 0}
        for pid, ppid in chain.items():
            os.makedirs(os.path.join(td, str(pid)))
            open(os.path.join(td, str(pid), "stat"), "w").write(
                f"{pid} (x) S {ppid} 0 0")
        assert mr._ancestor_pids(td) == {os.getpid(), 2, 1}
    # 9273: orphan-sweep reject names remaining/killed exact
    with tempfile.TemporaryDirectory() as td:
        proc = os.path.join(td, "proc"); root_dir = os.path.join(
            td, "shard"); os.makedirs(root_dir)
        entry = os.path.join(proc, "424242"); os.makedirs(entry)
        os.symlink(root_dir, os.path.join(entry, "cwd"))
        open(os.path.join(entry, "environ"), "wb").write(
            b"ENHANCED_SHARD_MARKER=m19\0")
        saved_marker = mr._shard_marker[0]
        mr._shard_marker[0] = "m19"
        real_kill = os.kill; kills = []
        os.kill = lambda pid, sig: kills.append((pid, sig))
        try:
            try:
                mr.sweep_orphans(root=root_dir, proc_root=proc,
                                 deadline_s=0)
                raise AssertionError("sweep accepted dirty shard")
            except RuntimeError as e:
                assert str(e) == (
                    f"REJECT enhanced-orphan-sweep root={root_dir} "
                    "remaining=[424242] killed=[424242]"), e
        finally:
            os.kill = real_kill; mr._shard_marker[0] = saved_marker
        assert kills and kills[0][0] == 424242, kills
    # 9309/9310: credential URL userinfo redacted exact
    with tempfile.TemporaryDirectory() as td:
        tail_path = os.path.join(td, "tail")
        open(tail_path, "w").write(
            "push https://user:pass@host.example/x done\n")
        assert mr._child_tail(tail_path) == (
            "push https://[redacted]@host.example/x done\n")
    # 9411/9414: enhanced option defaults exact by key
    assert mr._parse_enhanced(
            ["--paths-to-mutate", "target.py"]) == {
        "paths": ["target.py"], "tests_dirs": ["clean", "tools"],
        "test_files": list(mr.TEST_FILES), "use_coverage": False,
        "rerun_all": False, "baseline_s": None,
        "config": "mutmut_config.py", "config_explicit": False}
    opts = mr._parse_enhanced(
        ["--paths-to-mutate", "target.py", "--rerun-all",
         "--config", "c.py"])
    assert opts["rerun_all"] is True and opts["config"] == "c.py"
    assert opts["config_explicit"] is True
    # 9338/9374: payload ready exactly at the deadline is a
    # timeout (remaining == 0), cap expiry returns rc 1 exact
    real_fork, real_read = os.fork, os.read
    real_waitpid = os.waitpid
    real_select = mr.select.select
    real_mono = mr.time.monotonic
    real_kill_group, real_sweep = mr._kill_group, mr.sweep_orphans
    clock = [100.0]
    os.fork = lambda: 424243
    os.read = lambda fd, n: json.dumps(
        {"rc": 0, "durations": {}}).encode()
    os.waitpid = lambda pid, flags: (pid, 0)
    mr.select.select = lambda r, w, x, t: (list(r), [], [])
    mr.time.monotonic = lambda: clock[0]
    mr._kill_group = lambda pid: None
    mr.sweep_orphans = lambda *a, **k: []
    try:
        # start=100, deadline_s=min(10, 5)=5; first loop read
        # is exactly at start+deadline after start is taken
        calls = [0]
        def fake_mono():
            calls[0] += 1
            return 100.0 if calls[0] == 1 else 105.0
        mr.time.monotonic = fake_mono
        rc, durations, _elapsed = mr.run_tests_forked(
            ["t::x"], timeout_s=10.0, cap_s=5.0)
        assert rc == 1 and durations == {}, (rc, durations)
    finally:
        os.fork, os.read, os.waitpid = (
            real_fork, real_read, real_waitpid)
        mr.select.select = real_select
        mr.time.monotonic = real_mono
        mr._kill_group, mr.sweep_orphans = (
            real_kill_group, real_sweep)
    # 9525/9547/9576/9713 (+9651 probe): stubbed enhanced run
    # inserts cwd, globs tests dirs recursive, reads the exact
    # costs file, clears _active_file, survivor verdict exact
    with tempfile.TemporaryDirectory() as td:
        for rel in ("a/b", "a/x/b", "a/x/y/b"):
            os.makedirs(os.path.join(td, rel))
        open(os.path.join(td, "target.py"), "w").write("x = 1\n")
        open(os.path.join(td, ".enhanced-costs.json"), "w").write(
            json.dumps({"t::x": 0.5}))
        captured = {}
        fake_cache = types.ModuleType("mutmut.cache")
        class _Pool:
            @property
            def filename(self):
                return os.path.abspath(".mutmut-cache")
        fake_cache.db = types.SimpleNamespace(
            provider=types.SimpleNamespace(pool=_Pool()))
        def fake_hash(dirs):
            captured["tests_dirs"] = list(dirs)
            return "hash19"
        fake_cache.hash_of_tests = fake_hash
        fake_cache.cached_hash_of_tests = lambda: "hash19"
        fake_cache.cached_test_time = lambda: 1.0
        fake_cache.set_cached_test_time = lambda *a: None
        state = {}
        def fake_exact(filename, mids, tests_hash,
                       cache_path=".mutmut-cache"):
            return {m: state.get(m, "untested")
                    for m in mids}
        def fake_update(**kw):
            state[kw["mutation_id"]] = kw["status"]
        fake_cache.update_mutant_status = fake_update
        fake_cache.update_line_numbers = lambda f: None
        fake_mutmut = types.ModuleType("mutmut")
        fake_mutmut.cache = fake_cache
        fake_mutmut.Config = lambda **kw: types.SimpleNamespace(
            **kw)
        fake_mutmut.mutations_by_type = {}
        def fake_add(by_file, filename, synonyms, config):
            by_file[filename] = [_Mid(0, 0, "x = 1")]
        fake_mutmut.add_mutations_by_file = fake_add
        saved_modules = {k: sys.modules.get(k) for k in
                         ("mutmut", "mutmut.cache")}
        saved_cwd = os.getcwd()
        saved_path = list(sys.path)
        real_capture, real_mutated = (
            mr.capture_sites, mr.mutated_source)
        real_run = mr.run_tests_forked
        real_exact = mr.cached_statuses_exact
        sys.modules["mutmut"] = fake_mutmut
        sys.modules["mutmut.cache"] = fake_cache
        mr.capture_sites = lambda f, s, c=None: (
            None, [(0, 0, "x = 1", None, None, None, None)])
        mr.mutated_source = lambda tree, site, rm=False: "x = 2\n"
        mr.cached_statuses_exact = fake_exact
        mr.run_tests_forked = lambda nodeids, timeout_s, cap_s=300.0: (
            captured.__setitem__("nodeids", list(nodeids))
            or (0, {}, 0.01))
        buf = io.StringIO()
        try:
            os.chdir(td)
            while td in sys.path:
                sys.path.remove(td)
            with contextlib.redirect_stdout(buf):
                rc = mr.main_enhanced(
                    ["--paths-to-mutate", "target.py",
                     "--tests-dir", "a/**/b",
                     "--test-files", "test_target.py",
                     "--rerun-all"])
            assert sys.path[0] == td, sys.path[:3]
        finally:
            os.chdir(saved_cwd)
            sys.path[:] = saved_path
            mr.capture_sites, mr.mutated_source = (
                real_capture, real_mutated)
            mr.run_tests_forked = real_run
            mr.cached_statuses_exact = real_exact
            for key, mod in saved_modules.items():
                if mod is None:
                    sys.modules.pop(key, None)
                else:
                    sys.modules[key] = mod
        out = buf.getvalue()
        assert rc == 2, out
        assert "enhanced-baseline cached_s=1.000 costs=1" in out, out
        assert set(captured["tests_dirs"]) == {
            "a/b", "a/x/b", "a/x/y/b"}, captured
        assert captured["nodeids"] == ["test_target.py"], captured
        assert mr._active_file == [None], mr._active_file
        assert open(os.path.join(td, "target.py")).read() == "x = 1\n"
    # 9866: verdict-identity reject label exact on hash mismatch
    with tempfile.TemporaryDirectory() as td:
        fake_cache = types.ModuleType("mutmut.cache")
        class _Pool2:
            @property
            def filename(self):
                return os.path.abspath(".mutmut-cache")
        fake_cache.db = types.SimpleNamespace(
            provider=types.SimpleNamespace(pool=_Pool2()))
        fake_cache.update_line_numbers = lambda f: None
        fake_mutmut = types.ModuleType("mutmut")
        fake_mutmut.cache = fake_cache
        fake_mutmut.mutmut_config = None
        fake_mutmut.Config = lambda **kw: types.SimpleNamespace(
            **kw)
        fake_mutmut.Context = lambda **kw: types.SimpleNamespace(
            **kw)
        fake_mutmut.mutations_by_type = {}
        fake_mutmut.add_mutations_by_file = (
            lambda by_file, filename, synonyms, config:
            by_file.__setitem__(filename, [
                _Mid(i, 0, "x")
                for i in range(101)]))
        fake_mutmut.run_mutation = lambda ctx, cb: "ok_killed"
        saved_modules = {k: sys.modules.get(k) for k in
                         ("mutmut", "mutmut.cache")}
        real_main_enhanced = mr.main_enhanced
        real_rows = mr._verdict_identity_rows
        real_hash = mr.enumeration_hash
        def fake_main_enhanced(argv):
            import sqlite3
            con = sqlite3.connect(".mutmut-cache")
            con.execute("CREATE TABLE Mutant (id INTEGER, "
                        "status TEXT)")
            con.executemany(
                "INSERT INTO Mutant VALUES (?, 'ok_killed')",
                [(i,) for i in range(101)])
            con.commit(); con.close()
            return 0
        sys.modules["mutmut"] = fake_mutmut
        sys.modules["mutmut.cache"] = fake_cache
        mr.main_enhanced = fake_main_enhanced
        mr._verdict_identity_rows = lambda ref, st: ref
        mr.enumeration_hash = lambda rows: "actual19"
        try:
            try:
                mr.verdict_identity_gate(expected_hash="wrong19")
                raise AssertionError("verdict gate accepted hash")
            except RuntimeError as e:
                assert str(e) == (
                    "REJECT enhanced-verdict-identity "
                    "expected=wrong19 actual=actual19"), e
        finally:
            mr.main_enhanced = real_main_enhanced
            mr._verdict_identity_rows = real_rows
            mr.enumeration_hash = real_hash
            for key, mod in saved_modules.items():
                if mod is None:
                    sys.modules.pop(key, None)
                else:
                    sys.modules[key] = mod


# [utest->req~req-062~1]
def test_kill_207_smoke_52138399275_partition_exact():
    # Machine-readable gate for the 19-row smoke 52138399275
    # partition section (17 killed + 2 equivalent): exact
    # id/file:line/diff/result/evidence rows plus row-block
    # sha256 and exact cited source-line fragments; fabricated,
    # swapped-result, altered-diff, prose-only, fabricated-
    # fragment and stale-line controls must reject by name.
    import hashlib, re
    root = os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))
    text = open(os.path.join(
        root, "docs/mutmut-survivors-207.md")).read()
    marker = ("## Run 52138399275 smoke partition "
              "(19 = 17 killed + 2 equivalent)")
    assert marker in text, \
        "smoke 52138399275 partition section absent (#207)"
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    row_re = re.compile(
        r"(?m)^- (\d+) ([^\s:]+:\d+) diff=`([^`]+)`->`([^`]+)` "
        r"result=(killed|equivalent) evidence=(\S+)"
        r"(?: -- .*)?$")
    kill_ev = ("test_kill_207_smoke_52138399275_"
               "survivors_exact:red-alone")
    expected = [(8040, 'tools/mutmut_grafana.py:577', 'sample["shards"] = None', 'sample["XXshardsXX"] = None', 'equivalent', 'proof'),
                 (8256, 'tools/mutmut_grafana.py:737', 'truncated = False', 'truncated = True', 'killed', 'test_kill_207_smoke_52138399275_survivors_exact:red-alone'),
                 (8258, 'tools/mutmut_grafana.py:738', 'backlog_expired = False', 'backlog_expired = True', 'killed', 'test_kill_207_smoke_52138399275_survivors_exact:red-alone'),
                 (8409, 'tools/mutmut_grafana.py:866', 'fixture = src[start:] if start >= 0 else ""', 'fixture = src[start:] if start > 0 else ""', 'killed', 'test_kill_207_smoke_52138399275_survivors_exact:red-alone'),
                 (9195, 'tools/mutmut_runner.py:258', 'while pid > 1:', 'while pid >= 1:', 'killed', 'test_kill_207_smoke_52138399275_survivors_exact:red-alone'),
                 (9196, 'tools/mutmut_runner.py:258', 'while pid > 1:', 'while pid > 2:', 'killed', 'test_kill_207_smoke_52138399275_survivors_exact:red-alone'),
                 (9273, 'tools/mutmut_runner.py:355', 'f"remaining={found} killed={sorted(killed)}")', 'f"XXremaining={found} killed={sorted(killed)}XX")', 'killed', 'test_kill_207_smoke_52138399275_survivors_exact:red-alone'),
                 (9309, 'tools/mutmut_runner.py:419', 'tail = re.sub(r"://[^/@\\s]+@", "://[redacted]@", tail)', 'tail = re.sub(r"XX://[^/@\\s]+@XX", "://[redacted]@", tail)', 'killed', 'test_kill_207_smoke_52138399275_survivors_exact:red-alone'),
                 (9310, 'tools/mutmut_runner.py:419', 'tail = re.sub(r"://[^/@\\s]+@", "://[redacted]@", tail)', 'tail = re.sub(r"://[^/@\\s]+@", "XX://[redacted]@XX", tail)', 'killed', 'test_kill_207_smoke_52138399275_survivors_exact:red-alone'),
                 (9338, 'tools/mutmut_runner.py:607', 'if remaining <= 0:', 'if remaining < 0:', 'killed', 'test_kill_207_smoke_52138399275_survivors_exact:red-alone'),
                 (9374, 'tools/mutmut_runner.py:670', 'return 1, {}, time.monotonic() - start', 'return 2, {}, time.monotonic() - start', 'killed', 'test_kill_207_smoke_52138399275_survivors_exact:red-alone'),
                 (9411, 'tools/mutmut_runner.py:702', '"rerun_all": False, "baseline_s": None,', '"XXrerun_allXX": False, "baseline_s": None,', 'killed', 'test_kill_207_smoke_52138399275_survivors_exact:red-alone'),
                 (9414, 'tools/mutmut_runner.py:703', '"config": "mutmut_config.py", "config_explicit": False}', '"XXconfigXX": "mutmut_config.py", "config_explicit": False}', 'killed', 'test_kill_207_smoke_52138399275_survivors_exact:red-alone'),
                 (9525, 'tools/mutmut_runner.py:792', 'if os.getcwd() not in sys.path:', 'if os.getcwd()  in sys.path:', 'killed', 'test_kill_207_smoke_52138399275_survivors_exact:red-alone'),
                 (9547, 'tools/mutmut_runner.py:824', 'tests_dirs.extend(glob.glob(path, recursive=True))', 'tests_dirs.extend(glob.glob(path, recursive=False))', 'killed', 'test_kill_207_smoke_52138399275_survivors_exact:red-alone'),
                 (9576, 'tools/mutmut_runner.py:855', 'open(".enhanced-costs.json")).items()}', 'open("XX.enhanced-costs.jsonXX")).items()}', 'killed', 'test_kill_207_smoke_52138399275_survivors_exact:red-alone'),
                 (9651, 'tools/mutmut_runner.py:950', 'nodeids = None', 'nodeids = ""', 'equivalent', 'proof'),
                 (9713, 'tools/mutmut_runner.py:1018', '_active_file[0] = None', '_active_file[1] = None', 'killed', 'test_kill_207_smoke_52138399275_survivors_exact:red-alone'),
                 (9866, 'tools/mutmut_runner.py:1178', 'check_identity("verdict",', 'check_identity("XXverdictXX",', 'killed', 'test_kill_207_smoke_52138399275_survivors_exact:red-alone')]
    expected = [(i, loc, old, new, res,
                 kill_ev if res == "killed" else ev)
                for i, loc, old, new, res, ev in expected]
    def validate(sec):
        meta = ("Enhanced smoke run 52138399275 on main "
                "6a4f46774e142fd11a7000c15fdc9e3c51af39c6, "
                "shards 0-1 survivors-only: universe 10213, "
                "killed 660 in shards 0-1, survived 19, "
                "guards pass. Survivors shard0: 8040, 8256, "
                "9195, 9196, 9374, 9411, 9576, 9651; shard1: "
                "8258, 8409, 9273, 9309, 9310, 9338, 9414, "
                "9525, 9547, 9713, 9866.")
        if sec.count(meta) != 1:
            return ("smoke52138399275 partition run "
                    "metadata mismatch (#207)")
        rows = [(int(i), loc, old, new, result, ev)
                for i, loc, old, new, result, ev
                in row_re.findall(sec)]
        bullets = re.findall(r"(?m)^- ", sec)
        if len(bullets) != 19 or len(rows) != 19:
            return (f"smoke52138399275 partition machine rows "
                    f"{len(rows)}/19 bullets {len(bullets)} "
                    f"(#207)")
        if rows != expected:
            for got, want in zip(rows, expected):
                if got != want:
                    return (f"smoke52138399275 partition row "
                            f"evidence {got} != {want} (#207)")
            return "smoke52138399275 partition row order (#207)"
        ids = [r[0] for r in rows]
        if len(set(ids)) != 19:
            return "smoke52138399275 partition overlap (#207)"
        killed = sum(r[4] == "killed" for r in rows)
        equiv = sum(r[4] == "equivalent" for r in rows)
        if (killed, equiv) != (17, 2):
            return (f"smoke52138399275 partition arithmetic "
                    f"{killed}+{equiv} != 17+2 (#207)")
        block = "\n".join(
            ln for ln in sec.splitlines()
            if ln.startswith("- ")) + "\n"
        digest = hashlib.sha256(block.encode()).hexdigest()
        if digest != "305f7136fc70060029210f67abcc8fa22205615ada4face741f139c18102d4ba":
            return (f"smoke52138399275 partition row-block "
                    f"sha256 {digest} (#207)")
        # declared hash in the section prose must equal the
        # recomputed digest (#444 cubic: loc-ref shift updated
        # the pin but not the declaration, gate stayed green)
        declared = re.findall(
            r"Row-block sha256=([0-9a-f]{64})", sec)
        if declared != [digest]:
            return (f"smoke52138399275 partition declared "
                    f"row-block sha256 {declared} != "
                    f"{digest} (#207)")
        return None
    def source_reject(rows):
        cache = {}
        for i, loc, old_frag, new_frag, result, ev in rows:
            rel, _, lineno = loc.rpartition(":")
            if rel not in cache:
                cache[rel] = open(os.path.join(
                    root, rel)).read().splitlines()
            lines = cache[rel]
            if not 1 <= int(lineno) <= len(lines) \
                    or old_frag not in lines[int(lineno) - 1]:
                return (f"smoke52138399275 partition source "
                        f"line mismatch {i} {loc} (#207)")
        return None
    reject = validate(section)
    assert reject is None, reject
    rows = [(int(i), loc, old_f, new_f, result, ev)
            for i, loc, old_f, new_f, result, ev
            in row_re.findall(section)]
    reject = source_reject(rows)
    assert reject is None, reject
    assert source_reject([(
        999999, "tools/mutmut_runner.py:258",
        "no such fragment xyzzy", "y", "killed",
        kill_ev)]) is not None, \
        "smoke52138399275 partition control " \
        "fabricated-fragment accepted (#207)"
    assert source_reject([(
        999998, "tools/mutmut_runner.py:259",
        "while pid > 1:", "y", "killed",
        kill_ev)]) is not None, \
        "smoke52138399275 partition control " \
        "stale-line accepted (#207)"
    first = row_re.search(section).group(0)
    for label, bad in (
            ("fabricated", section + "\n- 999999 "
             "tools/mutmut_runner.py:258 diff=`x`->`y` "
             "result=killed evidence=" + kill_ev),
            ("swapped-result", section.replace(
                "result=equivalent", "result=killed", 1)),
            ("altered-diff", section.replace(
                "diff=`truncated = False`",
                "diff=`truncated = None`", 1)),
            ("altered-evidence", section.replace(
                "evidence=" + kill_ev,
                "evidence=prose:trust-me", 1)),
            ("altered-metadata", section.replace(
                "universe 10213", "universe 10214", 1)),
            ("altered-main-sha", section.replace(
                "6a4f46774e142fd11a7000c15fdc9e3c51af39c6",
                "6a4f46774e142fd11a7000c15fdc9e3c51af39c7", 1)),
            ("altered-declared-hash", section.replace(
                "Row-block sha256=305f7136fc70060029210f67abcc8fa222"
                "05615ada4face741f139c18102d4ba",
                "Row-block sha256=" + "0" * 64, 1)),
            ("duplicate-metadata", section + "\n" + (
                "Enhanced smoke run 52138399275 on main "
                "6a4f46774e142fd11a7000c15fdc9e3c51af39c6, "
                "shards 0-1 survivors-only: universe 10213, "
                "killed 660 in shards 0-1, survived 19, "
                "guards pass. Survivors shard0: 8040, 8256, "
                "9195, 9196, 9374, 9411, 9576, 9651; shard1: "
                "8258, 8409, 9273, 9309, 9310, 9338, 9414, "
                "9525, 9547, 9713, 9866.")),
            ("prose-only", section.replace(
                first, "- 8040 tools/mutmut_grafana.py:577: "
                "trust me, it is equivalent", 1))):
        assert validate(bad) is not None, \
            f"smoke52138399275 partition control {label} " \
            f"accepted (#207)"


# [utest->req~req-058~1,req~req-062~1]
def test_mutmut_zero_progress_444_exact():
    # #444 proof 52176997157 group0: launched shards sat at
    # 0/0 rows with no phase line past cache-clearing and the
    # diag verdict stayed ok because stalled required
    # done<total (0<0 false). A launched, non-terminal shard
    # with 0/0 and out age past the stall bound must name
    # shard-zero-progress in the verdict, never ok; fresh
    # zero-progress and progressing stalled shards keep their
    # own verdicts.
    import sqlite3
    ts = 1700000000.0
    saved_env = dict(os.environ)
    try:
        with tempfile.TemporaryDirectory() as td:
            proc = os.path.join(td, "proc")
            os.makedirs(proc)
            open(os.path.join(proc, "stat"), "w").write(
                "cpu  1 0 1 8 0 0 0 0 0 0\n"
                "cpu0 10 20 30 40 50 60 0 0 0 0\n"
                f"btime {int(ts - 10000)}\n")
            open(os.path.join(proc, "meminfo"), "w").write(
                "MemTotal:       1000 kB\n"
                "MemAvailable:   400 kB\n"
                "SwapTotal:      200 kB\n"
                "SwapFree:       50 kB\n")
            open(os.path.join(proc, "loadavg"), "w").write(
                "1.25 2.50 3.75 1/100 999\n")
            sdir = os.path.join(td, "s0")
            os.makedirs(sdir)
            open(os.path.join(sdir, "launched"), "w").write(
                str(int(ts - 600)))
            out = os.path.join(sdir, "out")
            open(out, "w").write(
                "mutmut cache is out of date, clearing it...\n")
            con = sqlite3.connect(
                os.path.join(sdir, ".mutmut-cache"))
            con.execute("CREATE TABLE Mutant (id INTEGER, "
                        "status TEXT)")
            con.commit(); con.close()
            pdir = os.path.join(proc, "111")
            os.makedirs(pdir)
            open(os.path.join(pdir, "stat"), "w").write(
                "111 (mutmut) S 1 111 111 0 -1 0 0 0 0 0 "
                "1000 0 0 0 20 0 1 0 6000 0 0\n")
            open(os.path.join(pdir, "status"), "w").write(
                "VmRSS:\t1000 kB\n")
            open(os.path.join(pdir, "cmdline"), "wb").write(
                b"python3\0/tmp/mutmut_runner.py\0--enhanced\0")
            os.symlink(sdir, os.path.join(pdir, "cwd"))
            os.environ["MUTMUT_DIAG_PROC_ROOT"] = proc
            for key in ("MUTMUT_DIAG_BUDGET_MS",
                        "MUTMUT_DIAG_STALL_S",
                        "MUTMUT_DIAG_LAUNCH_GRACE_S"):
                os.environ.pop(key, None)
            # zero rows, out silent past stall bound: named
            os.utime(out, (ts - 999, ts - 999))
            line = mg._diag_for_ship(0, [0], td, ts,
                                     {0: ([], 2)})
            assert "0:0/0" in line, line
            assert "age_s=999" in line, line
            assert "verdict=shard-zero-progress:0" in line, line
            assert "verdict=ok" not in line, line
            # zero rows but fresh phase line: not stalled
            os.utime(out, (ts - 30, ts - 30))
            line = mg._diag_for_ship(0, [0], td, ts,
                                     {0: ([], 2)})
            assert "shard-zero-progress" not in line, line
            assert "shard-stalled" not in line, line
            assert "verdict=ok" in line, line
            # rows exist but silent: stalled, not zero-progress
            con = sqlite3.connect(
                os.path.join(sdir, ".mutmut-cache"))
            con.executemany(
                "INSERT INTO Mutant VALUES (?, ?)",
                [(0, "ok_killed"), (1, "untested")])
            con.commit(); con.close()
            os.utime(out, (ts - 999, ts - 999))
            line = mg._diag_for_ship(0, [0], td, ts,
                                     {0: ([], 2)})
            assert "verdict=shard-stalled:0" in line, line
            assert "shard-zero-progress" not in line, line
    finally:
        os.environ.clear()
        os.environ.update(saved_env)



# [utest->req~req-062~1]
def test_kill_207_proof52176997157_grafana_exact():
    # Proof 52176997157 killable grafana survivors (5, keyed
    # by exact file:line+diff in docs/mutmut-survivors-207.md):
    # scan_left multi-shard accounting, push_fails state
    # key/default exact, watchdog _run group exclusion,
    # _diag_pressure sum boundary 128/129 exact. Each mutant
    # applied alone reds this test; green unmutated.
    now = 1700000000.0
    # _diag_pressure aggregate boundary exact: 128 procs
    # across 4 shards (max 32) is not pressure, 129 is
    procs128 = [{"shard": i % 4} for i in range(128)]
    assert mg._diag_pressure({"procs": procs128}) is False
    assert mg._diag_pressure(
        {"procs": procs128 + [{"shard": 0}]}) is True
    with tempfile.TemporaryDirectory() as td:
        base, root = _proof_diag_base(td, timing=f"{now - 10} 3")
        sdir0 = _proof_shard_dir(
            base, 0, launched_age=1000,
            cache_rows=["ok_killed"])
        sdir1 = _proof_shard_dir(
            base, 1, launched_age=1000,
            cache_rows=["ok_killed"])
        for sdir in (sdir0, sdir1):
            with open(os.path.join(sdir, "out"), "wb") as fh:
                fh.write(b"a\n" * 4)  # 8 bytes, 4 lines
            os.utime(os.path.join(sdir, "out"),
                     (now - 1, now - 1))
        old = _proof_diag_env(root)
        old_cap = mg.DIAG_BACKLOG_SCAN_BYTES
        mg.DIAG_BACKLOG_SCAN_BYTES = 10
        try:
            with _ProofClock([1000.0]):
                line = mg._diag_for_ship(
                    0, [0, 1], base, now,
                    {0: ([], 0), 1: ([], 0)})
        finally:
            mg.DIAG_BACKLOG_SCAN_BYTES = old_cap
            _proof_env_restore(old)
        # shard0 scans 8 of the 10-byte budget, shard1 only
        # the remaining 2: backlog lines 4 + 1 truncated
        assert "backlog_bytes=16 backlog_lines=5+ " in line, \
            line
        # push_fails state written exact: key present with
        # the default 0 when prior state had none
        state = json.load(open(os.path.join(
            base, "grafana-diag.state")))
        assert state["push_fails"] == 0, state
        assert "XXpush_failsXX" not in state, state
    # watchdog groups exclude the _run key exact
    with tempfile.TemporaryDirectory() as td:
        state_path = os.path.join(td, "watchdog.json")
        json.dump({"_run": "42", "0": {"alarmed": True},
                   "1": {"alarmed": False}},
                  open(state_path, "w"))
        captured = {}
        real_query = mg.query_latest
        real_verdict = mg.watchdog_verdict
        mg.query_latest = lambda run, g, token: None
        def fake_verdict(run_id, status, now_, last_seen,
                         groups):
            captured["groups"] = groups
            return [], groups, False
        mg.watchdog_verdict = fake_verdict
        old = _proof_env(
            WATCHDOG_STATUS="in_progress", RUNNERS="2",
            WATCHDOG_RUN="42", WATCHDOG_NOW="1700000000",
            WATCHDOG_STATE=state_path, RUN_ID="42",
            LOKI_READ_TOKEN="tok")
        try:
            rc = mg.main(["mutmut_grafana.py", "watchdog"])
        finally:
            mg.query_latest = real_query
            mg.watchdog_verdict = real_verdict
            _proof_env_restore(old)
        assert rc == 0, rc
        assert captured["groups"] == {
            "0": {"alarmed": True},
            "1": {"alarmed": False}}, captured
        assert json.load(open(state_path)) == {
            "_run": "42", "0": {"alarmed": True},
            "1": {"alarmed": False}}

# [utest->req~req-062~1]
def test_465_default_base_ship_isolation_exact():
    # #465 proof 52321739960: live diag masked by fixture
    # placeholder diag=heartbeat x in all groups. Root
    # cause: the default-base leg of
    # test_kill_207_proof52023241288_graf_b_main_ship_watchdog
    # unset MUTMUT_GRAFANA_TMP and ran ship for real, so a
    # covering-test run in a shard worker overwrote the
    # live shipper /tmp heartbeat.status,
    # heartbeat-diag.status and grafana-heartbeat.state
    # with fixture strings. The leg must assert base /tmp
    # exact via a push sentinel raising before any
    # status/state commit; a covering-test run leaves the
    # live files without fixture bytes, and the
    # region-scoped guard reds if the sentinel leaves the
    # default-base leg (#393 false-green class).
    diag_path = "/tmp/heartbeat-diag.status"
    hb_path = "/tmp/heartbeat.status"
    test_kill_207_proof52023241288_graf_b_main_ship_watchdog()
    diag = open(diag_path).read() if os.path.exists(
        diag_path) else ""
    hb = open(hb_path).read() if os.path.exists(hb_path) else ""
    assert diag != "diag=heartbeat x\n", \
        "test_465_default_base_ship_isolation_exact: " \
        "fixture diag written to live /tmp (#465)"
    assert hb != "HEARTBEAT ok deep_lines=0 " \
        "surface_lines=1\n", \
        "test_465_default_base_ship_isolation_exact: " \
        "fixture heartbeat written to live /tmp (#465)"
    src = open(__file__).read()
    assert mg.default_base_ship_guard(src), \
        "test_465_default_base_ship_isolation_exact: " \
        "default-base sentinel missing (#465)"
    fixture = (
        "def test_kill_207_proof52023241288_graf_b_"
        "main_ship_watchdog():\n"
        "    old2 = _proof_env(MUTMUT_GRAFANA_TMP=None)\n"
        "    mg.push_streams = _sentinel_465\n"
        "\ndef test_other():\n    pass\n")
    assert mg.default_base_ship_guard(fixture)
    assert mg.default_base_ship_guard(
        fixture[:fixture.index("\ndef test_other")])
    deisolated = fixture.replace(
        "    mg.push_streams = _sentinel_465\n", "")
    assert not mg.default_base_ship_guard(
        deisolated + "\n# mg.push_streams = _sentinel_465\n"), \
        "literal outside region satisfied guard (#465)"
    early = fixture.replace(
        "    old2 = _proof_env(MUTMUT_GRAFANA_TMP=None)\n"
        "    mg.push_streams = _sentinel_465\n",
        "    mg.push_streams = _sentinel_465\n"
        "    old2 = _proof_env(MUTMUT_GRAFANA_TMP=None)\n")
    assert not mg.default_base_ship_guard(early), \
        "sentinel before default-base leg satisfied guard"
    assert not mg.default_base_ship_guard(
        "# mg.push_streams = _sentinel_465\n"), \
        "missing fixture region satisfied guard (#465)"
    plan = open(os.path.join(
        os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "PLAN.md")).read()
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert "\n- #465 " not in "\n" + gaps and \
        "#465 (default-base ship sentinel)" in gaps, \
        "test_465_default_base_ship_isolation_exact " \
        "#465 fold record missing from PLAN"


# [utest->req~req-062~1]
def test_diag_owned_denominator_477_exact():
    # #477: non-owned mutants are pre-marked skipped right
    # after enumeration, so diag un= is owned-unmeasured only
    # and total=done+un is the enhanced-done owned denominator
    # at every heartbeat. ETA is un/rate exact, never scaled
    # by the skipped count (proof 52402077344: diag 331/632
    # un=301 vs enhanced-done owned 338, false shard-stalled).
    import collections, importlib.util
    spec = importlib.util.spec_from_file_location(
        "mutmut_runner_477", os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "mutmut_runner.py"))
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)
    mid = collections.namedtuple("Mid", "line_number index line")
    ids = [mid(i, 0, "x = 1") for i in range(8)]
    updates = []
    n = mr.premark_non_owned(
        {"f.py": ids}, ["f.py"],
        lambda f, mids, h: {ids[1]: "ok_killed",
                            ids[3]: "skipped"},
        lambda **kw: updates.append(kw), "h", shard_env="0/4")
    # owned lines 0,4 stay untested; cached 1,3 untouched;
    # non-owned untested 2,5,6,7 pre-marked skipped
    assert n == 4, n
    assert [u["mutation_id"].line_number for u in updates] == \
        [2, 5, 6, 7], updates
    assert all(u["status"] == "skipped"
               and u["tests_hash"] == "h" for u in updates)
    assert mr.premark_non_owned(
        {"f.py": ids}, ["f.py"], lambda f, m, h: {},
        lambda **kw: updates.append(kw), "h",
        shard_env="") == 0
    try:
        mr.premark_non_owned(
            {"f.py": ids}, ["f.py"], lambda f, m, h: {},
            lambda **kw: None, "h", shard_env="9/4")
        raise AssertionError("invalid shard env accepted")
    except ValueError as e:
        assert "mutmut-shard-invalid" in str(e), e
    # diag token: done=60 total=296 (owned) skip=9000 un=236
    # rate 1.0/min -> eta 236*60=14160 exact
    ts = 1700000000.0
    line = mg.heartbeat_diag_line({
        "group": 0, "ts": ts, "elapsed_s": 600,
        "sampler_ms": 1, "prev_ts": ts - 60, "clk_tck": 100,
        "shards": [{"shard": 8, "done": 60, "total": 296,
                    "killed": 55, "survived": 5,
                    "suspicious": 0, "timeout": 0,
                    "skipped": 9000, "untested": 236,
                    "progress_age_s": 5, "prev_done": 59,
                    "worker": "alive", "worker_pid": 111,
                    "worker_age_s": 60, "state": "ok"}],
        "unavailable": {}, "sampler_failures": [],
        "checkpoint_state": "done", "push_fails": 0})
    assert "8:60/296,k=55,surv=5,sus=0,to=0,skip=9000," \
        "un=236,age_s=5,rate_min=1.0,eta_s=14160," in line, line
    # weekly non-blocking report (#207 Path 1): schedule
    # wrapper calls the parallel workflow for issue 207,
    # resume=false; never a required check / acceptance gate
    root = os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))
    weekly = open(os.path.join(
        root, ".github/workflows/mutmut-weekly.yml")).read()
    assert '- cron: "17 3 * * 1"' in weekly, weekly
    assert "uses: ./.github/workflows/mutmut-parallel.yml" \
        in weekly, weekly
    assert "issue: 207" in weekly, weekly
    assert "resume: false" in weekly, weekly
    parallel = open(os.path.join(
        root, ".github/workflows/mutmut-parallel.yml")).read()
    assert "workflow_call:" in parallel, parallel[:2000]
    # exact-zero is computed, not asserted (cubic PR #542): the
    # weekly run chains the cross-shard merge on its own run id
    assert "uses: ./.github/workflows/coverage-mutmut-merge.yml" \
        in weekly, weekly
    assert "expected_run_id: ${{ github.run_id }}" in weekly, weekly
    merge_wf = open(os.path.join(
        root, ".github/workflows/coverage-mutmut-merge.yml")).read()
    assert "workflow_call:" in merge_wf, merge_wf[:2000]
    # runner integration (sourcery PR #542): _main_enhanced
    # pre-marks before the mutant loop, never after accounting
    runner = open(os.path.join(
        root, "tools/mutmut_runner.py")).read()
    main_body = runner.split("def _main_enhanced(argv):", 1)[1]
    assert main_body.index("premark_non_owned(") < \
        main_body.index("done += 1")


# [utest->req~req-062~1]
def test_diag_owned_duplicate_line_477_exact():
    # #477 terminal smoke 53090049794: shard 0 diag 430/448
    # un=18 vs enhanced-done owned 430. mutmut 2.5.1
    # get_cached_mutation_statuses keys its Line cache by
    # line TEXT: an owned mutant duplicating an earlier
    # non-owned line (pre-marked skipped) reads back skipped,
    # is counted skipped and never tested, DB row untested.
    # The exact reader keys by (line_number, index).
    import collections, importlib.util, sqlite3, tempfile
    spec = importlib.util.spec_from_file_location(
        "mutmut_runner_477dup", os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "mutmut_runner.py"))
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)
    mid = collections.namedtuple("Mid", "line_number index line")
    with tempfile.TemporaryDirectory() as td:
        cache = os.path.join(td, ".mutmut-cache")
        con = sqlite3.connect(cache)
        con.executescript(
            "CREATE TABLE SourceFile (id INTEGER PRIMARY KEY,"
            " filename TEXT, hash TEXT);"
            "CREATE TABLE Line (id INTEGER PRIMARY KEY,"
            " sourcefile INTEGER, line TEXT,"
            " line_number INTEGER);"
            "CREATE TABLE Mutant (id INTEGER PRIMARY KEY,"
            " line INTEGER, \"index\" INTEGER,"
            " tested_against_hash TEXT, status TEXT);"
            "INSERT INTO SourceFile VALUES (1, 'f.py', 'h');")
        # line 1 non-owned skipped, line 4 owned untested,
        # identical text; line 8 killed under an old hash;
        # line 12 survived under an old hash
        rows = [(1, 1, "return True", 1, "skipped", "h"),
                (2, 4, "return True", 4, "untested", ""),
                (3, 8, "x = 1", 8, "ok_killed", "old"),
                (4, 12, "y = 2", 12, "bad_survived", "old"),
                (5, 20, "w = 4", 20, None, "h"),
                (6, 24, "v = 5", 24, "", "h")]
        for lid, ln, text, _n, status, tested in rows:
            con.execute("INSERT INTO Line VALUES (?,?,?,?)",
                        (lid, 1, text, ln))
            con.execute("INSERT INTO Mutant VALUES (?,?,?,?,?)",
                        (lid, lid, 0, tested, status))
        con.commit(); con.close()
        ids = [mid(1, 0, "return True"),
               mid(4, 0, "return True"),
               mid(8, 0, "x = 1"), mid(12, 0, "y = 2"),
               mid(16, 0, "z = 3"), mid(20, 0, "w = 4"),
               mid(24, 0, "v = 5")]
        got = mr.cached_statuses_exact(
            "f.py", ids, "h", cache_path=cache)
        assert got[ids[0]] == "skipped", got
        assert got[ids[1]] == "untested", got
        assert got[ids[2]] == "ok_killed", got
        assert got[ids[3]] == "untested", got
        assert got[ids[4]] == "untested", got
        assert got[ids[5]] == "untested", got
        assert got[ids[6]] == "untested", got
        # missing cache rejects by name, never a traceback
        try:
            mr.cached_statuses_exact(
                "f.py", ids, "h",
                cache_path=os.path.join(td, "missing.db"))
            raise AssertionError("missing cache accepted")
        except RuntimeError as e:
            assert "enhanced-cache-missing" in str(e), e
        # malformed cache rejects by name, never a traceback
        bad = os.path.join(td, "bad.db")
        with open(bad, "w") as fh:
            fh.write("not sqlite")
        try:
            mr.cached_statuses_exact(
                "f.py", ids, "h", cache_path=bad)
            raise AssertionError("malformed cache accepted")
        except RuntimeError as e:
            assert "enhanced-cache-unreadable" in str(e), e
        # terminal reconciliation: the owned duplicate is
        # the one untested remaining; a skipped count that
        # changes mid-run (premark landing between reads)
        # is read exact each time, never cached by text
        remaining = mr.untested_remaining(
            {"f.py": ids[:2]}, ["f.py"],
            lambda f, m, h: mr.cached_statuses_exact(
                f, m, h, cache_path=cache), "h")
        assert remaining == [("f.py", 4, 0)], remaining
        reads = [{ids[0]: "untested", ids[1]: "untested"},
                 {ids[0]: "skipped", ids[1]: "untested"},
                 {ids[0]: "skipped", ids[1]: "ok_killed"}]
        seen = [len(mr.untested_remaining(
            {"f.py": ids[:2]}, ["f.py"],
            lambda f, m, h, r=r: r, "h")) for r in reads]
        assert seen == [2, 1, 0], seen
        assert mr._untested_code([]) == 0
        import contextlib, io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = mr._untested_code([("f.py", 4, 0)])
        assert code == 16, code
        assert buf.getvalue().strip() == (
            "REJECT enhanced-untested-remaining count=1 "
            "first=f.py:4:0"), buf.getvalue()
    # runner integration: premark and the mutant loop read
    # exact statuses, never the text-keyed mutmut reader
    root = os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))
    runner = open(os.path.join(
        root, "tools/mutmut_runner.py")).read()
    assert "get_cached_mutation_statuses(" not in runner
    main_body = runner.split(
        "def _main_enhanced(argv):", 1)[1].split(
        "\ndef cached_statuses_exact(", 1)[0]
    assert main_body.count("cached_statuses_exact") == 3
    assert "enhanced-untested-remaining" in runner


if __name__ == "__main__":
    test_mutmut_named_silence_verdict()
    test_mutmut_grafana()
    test_cli_missing_env_named_reject_217()
    test_mutmut_grafana_rejects_224()
    test_mutmut219_grafana_exact()
    test_mutmut219_survivors_grafana_exact()
    test_mutmut207_grafana_exact()
    test_mutmut_grafana_heartbeat_and_push_deadline_361()
    test_mutmut_watchdog_silence_alarm()
    test_mutmut_shipper_throughput_374()
    test_mutmut_grafana_branch_coverage_361()
    test_mutmut207c_grafana_exact()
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
    test_kill_207_smoke_51991224147_grafana_survivors_exact()
    test_kill_207_smoke_51991224147_partition_exact()
    test_kill_207_smoke_52009530632_grafana_survivors_exact()
    test_kill_207_smoke_52009530632_partition_exact()
    test_heartbeat_diag_409_exact()
    test_diag_worker_liveness_409_exact()
    test_kill_207_proof52023241288_graf_a_constants_defaults()
    test_kill_207_proof52023241288_graf_a_diag_line_exact()
    test_kill_207_proof52023241288_graf_a_shard_counts()
    test_kill_207_proof52023241288_graf_a_mutmut_parent()
    test_kill_207_proof52023241288_graf_a_sample_procs()
    test_kill_207_proof52023241288_graf_a_sample_system()
    test_kill_207_proof52023241288_graf_a_tmp_bytes()
    test_kill_207_proof52023241288_graf_a_diag_for_ship_env()
    test_kill_207_proof52023241288_graf_a_diag_deadline_rows()
    test_kill_207_proof52023241288_graf_a_diag_launching()
    test_kill_207_proof52023241288_graf_a_partition_exact()
    test_kill_207_proof52023241288_graf_b_diag_launching()
    test_kill_207_proof52023241288_graf_b_diag_worker_states()
    test_kill_207_proof52023241288_graf_b_diag_deadline_after_loop()
    test_kill_207_proof52023241288_graf_b_diag_backlog()
    test_kill_207_proof52023241288_graf_b_diag_backlog_deadline()
    test_kill_207_proof52023241288_graf_b_diag_checkpoint_disk_tmp()
    test_kill_207_proof52023241288_graf_b_record_push_and_failure()
    test_kill_207_proof52023241288_graf_b_push_exact()
    test_kill_207_proof52023241288_graf_b_main_ship_watchdog()
    test_kill_207_proof52023241288_graf_b_deadline_clock_advance()
    test_kill_207_proof52023241288_graf_b_query_and_push_failure()
    test_kill_207_proof52023241288_graf_b_state_procs_preserved()
    test_kill_207_proof52023241288_graf_b_partition_exact()
    test_kill_207_proof52057864855_diag_pressure_disk_exact()
    test_kill_207_proof52057864855_partition_exact()
    test_kill_207_smoke_52138399275_survivors_exact()
    test_kill_207_smoke_52138399275_partition_exact()
    test_mutmut_zero_progress_444_exact()
    test_kill_207_proof52176997157_grafana_exact()
    test_465_default_base_ship_isolation_exact()
    test_diag_owned_denominator_477_exact()
    test_diag_owned_duplicate_line_477_exact()
