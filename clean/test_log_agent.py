import sys; sys.path.insert(0, "clean")
from log_agent import accounting, interleave

def test_accounting():
    log = ["2026-01-01T00:00:00Z Current runner version: '2'",
           "2026-01-01T00:00:01Z ##[group]Run python3 x",
           "2026-01-01T00:00:01Z python3 x",
           "2026-01-01T00:00:01Z ##[endgroup]",
           "2026-01-01T00:00:02Z hello seq=1 run=r mono=1",
           "2026-01-01T00:00:03Z LOG TEE lines=1 pushed=1 control=none",
           "2026-01-01T00:00:04Z mystery"]
    c = accounting(log, ["hello seq=1 run=r mono=1", "planted@stream X seq=2 run=r mono=2"])
    assert c["compared"] == 1 and c["pre_job"] == 1 and c["step_echo"] == 2, c
    assert c["measurement"] == 1 and c["uncovered"] == 1 and c["total"] == c["sum"] == 7, c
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
    src = open("clean/log_agent.py").read()
    for name in ["plant-off", "lossy", "buffered"]:
        assert f'control == "{name}"' in src or f'control != "{name}"' in src, name



def test_seq_lock():
    # cross-process: concurrent claimants get unique seqs (flock in seq())
    import multiprocessing as mp, os
    os.environ["RUN_ID"] = "fixture"
    import log_agent
    try: os.remove(log_agent.SEQF)
    except FileNotFoundError: pass
    try:
        log_agent.seq(); raise AssertionError("silent zero")
    except RuntimeError as e:
        assert "seq-state-missing" in str(e)
    log_agent.seq_reset()
    with mp.Pool(4) as pool:
        got = pool.map(_claim, range(40))
    assert sorted(got) == list(range(1, 41)), got
def _claim(_):
    import log_agent; return log_agent.seq()

if __name__ == "__main__":
    test_accounting(); test_interleave_realtime_vs_buffered(); test_controls_real(); test_seq_lock()
    print("fixtures ok")
