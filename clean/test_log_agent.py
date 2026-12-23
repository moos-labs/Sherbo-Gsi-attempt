import sys; sys.path.insert(0, "clean")
from log_agent import accounting, interleave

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

def test_interleave_realtime_vs_buffered():
    def vals(arr):
        lines = ["work line 0", "planted@source HEARTBEAT run=r", "work line 1"]
        monos = [0, 10000, 20000]
        return [[str(a * 10**6), f"{l} seq={i} run=r mono={m}"]
                for i, (a, l, m) in enumerate(zip(arr, lines, monos))]
    assert interleave(vals([0, 10000, 20000]))["interleaved"] is True
    b = interleave(vals([20000, 20010, 20020]))  # buffered: arrival collapses
    assert b["interleaved"] is False and b["ratio"] < 0.5, b

def test_controls_real():
    # Behaviour, not source text: lossy drops pushes, buffered holds to EOF,
    # plant-off producer emits no heartbeat.
    import io, contextlib, threading, time
    import log_agent
    log_agent.SEQF = "/tmp/clean-seq-fixture"
    with contextlib.redirect_stdout(io.StringIO()):
        log_agent.seq_reset()
    pushed = []
    orig_push, orig_stdin = log_agent.push, log_agent.sys.stdin
    log_agent.push = lambda src, line, tok: pushed.append(line)
    try:
        log_agent.sys.stdin = io.StringIO("".join(f"line {i}\n" for i in range(9)))
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.tee("tok", "lossy")
        assert len(pushed) == 6, pushed  # every 3rd dropped
        pushed.clear()
        mid = []
        def gen():
            for i in range(4):
                mid.append(len(pushed)); yield f"b {i}\n"
        log_agent.sys.stdin = gen()
        with contextlib.redirect_stdout(io.StringIO()):
            log_agent.tee("tok", "buffered")
        assert mid == [0, 0, 0, 0] and len(pushed) == 4, (mid, pushed)
    finally:
        log_agent.push, log_agent.sys.stdin = orig_push, orig_stdin
    for control, want in [("plant-off", False), ("none", True)]:
        buf = io.StringIO(); stop = threading.Event()
        with contextlib.redirect_stdout(buf):
            t = threading.Thread(target=log_agent.producer, args=(control, stop)); t.start()
            time.sleep(0.3); stop.set(); t.join(2)
        assert ("HEARTBEAT" in buf.getvalue()) is want, (control, buf.getvalue())

def test_seq_lock():
    # cross-process: concurrent claimants get unique seqs (flock in seq())
    import multiprocessing as mp, os
    os.environ["RUN_ID"] = "fixture"
    import log_agent
    log_agent.SEQF = "/tmp/clean-seq-fixture"  # tee claims live seq concurrently
    try: os.remove(log_agent.SEQF)
    except FileNotFoundError: pass
    try:
        log_agent.seq(); raise AssertionError("silent zero")
    except RuntimeError as e:
        assert "seq-state-missing" in str(e)
    import io, contextlib
    with contextlib.redirect_stdout(io.StringIO()):
        log_agent.seq_reset()
    with mp.Pool(4, initializer=_init_claim) as pool:
        got = pool.map(_claim, range(40))
    pids = {pid for pid, _ in got}
    assert len(pids) > 1, f"claims not from distinct processes: {pids}"
    assert sorted(n for _, n in got) == list(range(1, 41)), got
def _init_claim():
    import log_agent; log_agent.SEQF = "/tmp/clean-seq-fixture"
def _claim(_):
    import log_agent, os; return (os.getpid(), log_agent.seq())


def test_interleave_two_burst_and_schedule():
    import random
    from log_agent import challenge_schedule
    # two-burst: arrivals at start+end, mono uniform -> ratio~1 but offset spread huge
    lines = [f"work line {i}" for i in range(20)]
    monos = [i * 10000 for i in range(20)]
    arr = [0] * 10 + [190000] * 10
    vals = [[str(a * 10**6), f"{l} seq={i} run=r mono={m}"] for i, (a, l, m) in enumerate(zip(arr, lines, monos))]
    vals[5][1] = vals[5][1].replace("work line 5", "planted@source HEARTBEAT run=r")
    assert interleave(vals)["interleaved"] is False, interleave(vals)
    for dur, want in [(900, 3), (240, 2), (90, 1)]:
        for seed in range(20):
            t = challenge_schedule(dur, random.Random(seed))
            assert len(t) == want, (dur, t)
            gaps = [b - a for a, b in zip(t, t[1:])]
            assert all(60 <= g <= 600 for g in gaps), (dur, t)

def test_owner_bogus_nonce():
    import log_agent
    orig = log_agent.query
    log_agent.query = lambda *a, **k: [[ "1", "work seq=1 run=r mono=1"]]
    try:
        assert log_agent.owner("w", "r", "deadbeef", "r", "123") == 1
    finally:
        log_agent.query = orig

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

def test_answers_matched_to_challenged_nonces():
    # Same count, wrong nonce must NOT pass (old distinct-count check passed it).
    from log_agent import challenged_nonces, answer_nonces
    log = ("AUDIT cycle=1 nonce=aaa expected=5 received=5 exact=true\n"
           "AUDIT cycle=2 nonce=bbb expected=5 received=5 exact=true\n"
           "AUDIT cycle=3 nonce=ccc expected=5 received=4 exact=false\n")
    assert challenged_nonces(log) == {"aaa", "bbb"}
    assert answer_nonces(["ANSWER nonce=aaa lines=[]", "ANSWER nonce=zzz lines=[]"]) != challenged_nonces(log)
    assert answer_nonces(["ANSWER nonce=bbb lines=[]", "ANSWER nonce=aaa lines=[]"]) == challenged_nonces(log)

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


def test_config_defaults_and_rejects():
    import json, os, tempfile
    import log_agent
    # defaults reproduce proven single-source behaviour
    assert log_agent.SOURCES == [{"name": "github-runner", "plantable": True}]
    assert log_agent.SRC == "github-runner"
    assert log_agent.load_config("/nonexistent/attempt.config.json")["sources"] == log_agent.SOURCES
    # legacy string form still valid
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump({"sources": ["github-runner", {"name": "gsi-logcat", "plantable": False}]}, f); path = f.name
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
        return [[str(i), l] for i, l in enumerate(lines)]
    pushed = []
    log_agent.query = fake_query
    log_agent.push = lambda src, line, tok: pushed.append(line)
    try:
        assert log_agent.owner("w", "r", "abc", "r", "123") == 0
        payload = json.loads(pushed[0].split("lines=", 1)[1].rsplit(" seq=", 1)[0])
        assert set(payload) == {"github-runner", "gsi-logcat"}, payload
        assert all(len(v) == 5 for v in payload.values()), payload
        assert log_agent.payload_ok(payload) and log_agent.payload_count(payload) == 10
        assert not log_agent.payload_ok({"github-runner": payload["github-runner"]})
    finally:
        log_agent.SOURCES, log_agent.query, log_agent.push = orig_sources, orig_query, orig_push

if __name__ == "__main__":
    test_accounting(); test_interleave_realtime_vs_buffered(); test_controls_real(); test_seq_lock(); test_interleave_two_burst_and_schedule(); test_owner_bogus_nonce()
    test_query_window_truncation_rejects(); test_answers_matched_to_challenged_nonces(); test_named_red_exact_fields_only(); test_config_defaults_and_rejects(); test_multi_source_owner_payload()
    print("fixtures ok")
