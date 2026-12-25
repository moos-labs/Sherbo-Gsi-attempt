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

if __name__ == "__main__":
    test_mutmut_grafana(); test_cli_missing_env_named_reject_217()
