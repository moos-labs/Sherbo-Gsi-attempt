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
        assert "s3cr3t" not in buf.getvalue() and len(pushed) == 1, (buf.getvalue(), pushed)
        # push refuses without touching network
        try:
            log_agent.push("s", "ghp_" + "A" * 36, "tok"); raise AssertionError("push passed")
        except RuntimeError as e:
            assert "credential-in-line" in str(e)
    finally:
        del os.environ["FAKE_WRITE_TOKEN"]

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

if __name__ == "__main__":
    test_accounting(); test_interleave_realtime_vs_buffered(); test_controls_real(); test_seq_lock(); test_interleave_two_burst_and_schedule(); test_owner_bogus_nonce()
    test_query_window_truncation_rejects(); test_answers_matched_to_challenged_nonces(); test_named_red_exact_fields_only(); test_credential_guard(); test_credential_guard_review_round()
    print("fixtures ok")
