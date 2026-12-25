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
            os.chdir(td); os.makedirs("/tmp/s0", exist_ok=True)
            os.makedirs("/tmp/s1", exist_ok=True)
            open("/tmp/progress.md", "w").write("surface line\n")
            open("/tmp/s0/out", "w").write("deep0\n")
            open("/tmp/s1/out", "w").write("deep1\n")
            for f in ("/tmp/grafana-surface.state",):
                try: os.remove(f)
                except OSError: pass
            assert mg.main(["x", "ship"]) == 0
            assert mg.main(["x", "prove"]) == 0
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
    # deep tail capped at last 200, empty shards omitted, no surface
    s = mg.streams_for(run="7", group=2, shards=[3, 4], surface=[],
                       deep={3: [f"m{i}" for i in range(250)], 4: []})
    assert len(s) == 1 and len(s[0]["values"]) == 200, s
    assert s[0]["values"][0][1] == "m50" and s[0]["values"][-1][1] == "m249"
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
    except RuntimeError as e:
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
        "LOKI_WRITE_TOKEN", "LOKI_READ_TOKEN", "GRAFANA_FOLDER_TOKEN")}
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
        os.makedirs("/tmp/s0", exist_ok=True)
        open("/tmp/progress.md", "w").write("surface line\n")
        open("/tmp/s0/out", "w").write("deep0\n")
        for state in ("/tmp/grafana-surface.state",
                      "/tmp/grafana-deep-0.state"):
            try: os.remove(state)
            except OSError: pass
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

if __name__ == "__main__":
    test_mutmut_grafana(); test_cli_missing_env_named_reject_217(); test_mutmut_grafana_rejects_224()
