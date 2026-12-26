#!/usr/bin/env python3
"""Build-time tests for the parallel mutmut template planner (#107)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mutmut_parallel_plan import parse_template, plan

CFG = {"total_shards": "32", "runners": "4", "parallel_per_runner": "8",
       "shard_subset": "all", "resume": "false", "checkpoint_interval_s": "300"}

def clean_env():
    for k in ("TOTAL_SHARDS","RUNNERS","PARALLEL_PER_RUNNER","SHARD_SUBSET","RESUME","CHECKPOINT_INTERVAL_S"):
        os.environ.pop(k, None)

# [utest->req~req-060~1]
def test_4x8_assignment():
    clean_env(); p = plan(CFG)
    assert [i["shards"] for i in p["include"]] == [
        "0 1 2 3 4 5 6 7", "8 9 10 11 12 13 14 15",
        "16 17 18 19 20 21 22 23", "24 25 26 27 28 29 30 31"], p

# [utest->req~req-060~1]
def test_1x6_and_subset():
    clean_env(); os.environ.update(RUNNERS="1", PARALLEL_PER_RUNNER="2", SHARD_SUBSET="0,1")
    p = plan(CFG); assert p["include"] == [{"group": 0, "shards": "0 1"}], p
    clean_env()

# [utest->req~req-060~1]
def test_rejects_by_name():
    clean_env()
    for env in ({"SHARD_SUBSET": "32"}, {"RUNNERS": "1", "PARALLEL_PER_RUNNER": "1"},
                {"RESUME": "maybe"}, {"TOTAL_SHARDS": "x"}):
        os.environ.update(env)
        try:
            plan(CFG); raise AssertionError(f"accepted {env}")
        except SystemExit as e:
            assert "REJECT mutmut-parallel-plan" in str(e), e
        clean_env()

# [utest->req~req-060~1]
def test_template_file_parses():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = parse_template(os.path.join(root, "mutmut-parallel.template.yml"))
    clean_env(); p = plan(cfg)
    assert p["total_shards"] == p["runners"] * p["parallel_per_runner"], p

# [utest->req~req-060~1]
def test_planner_rejects_139():
    # #139: unknown/duplicate template keys, checkpoint negative/zero,
    # and unbounded fields were silently accepted.
    import tempfile
    clean_env()
    for text, want in (
            ("total_shards: 32\nbogus_key: 1\n", "unknown-key"),
            ("total_shards: 32\ntotal_shards: 16\n", "duplicate-key")):
        with tempfile.NamedTemporaryFile("w", suffix=".yml",
                                         delete=False) as f:
            f.write(text); path = f.name
        try:
            parse_template(path); raise AssertionError(text)
        except SystemExit as e:
            assert "REJECT mutmut-parallel-plan" in str(e) and want in str(e), e
    for cfg, env in (
            ({**CFG, "checkpoint_interval_s": "0"}, {}),
            ({**CFG, "checkpoint_interval_s": "-5"}, {}),
            ({**CFG, "checkpoint_interval_s": "3601"}, {}),
            ({**CFG, "total_shards": "129"}, {}),
            ({**CFG, "runners": "17"}, {}),
            ({**CFG, "parallel_per_runner": "17"}, {}),
            (CFG, {"CHECKPOINT_INTERVAL_S": "-1"}),
            (CFG, {"TOTAL_SHARDS": "1000"})):
        clean_env(); os.environ.update(env)
        try:
            plan(cfg); raise AssertionError((cfg, env))
        except SystemExit as e:
            assert "REJECT mutmut-parallel-plan" in str(e), e
    clean_env()

# [utest->req~req-060~1]
def test_mutmut219_plan_exact():
    # #219 exact assertions: every boundary, message and default
    # pinned so a mutated constant/operator/string cannot survive.
    import tempfile
    import mutmut_parallel_plan as planner
    assert planner.KNOWN_KEYS == (
        "total_shards", "runners", "parallel_per_runner",
        "shard_subset", "resume", "checkpoint_interval_s")
    def rejects(fn, want):
        try:
            fn()
        except SystemExit as e:
            assert str(e) == want, (want, e)
            return
        raise AssertionError(f"accepted, expected {want}")
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "tpl.yml")
        open(path, "w").write(
            "# comment line\n"
            "\n"
            "no colon here\n"
            " total_shards : 32 # trailing\n"
            "runners:4\n"
            "parallel_per_runner: 8\n"
            "shard_subset: 0,1\n"
            "resume: true\n"
            "checkpoint_interval_s: 300\n")
        assert parse_template(path) == {
            "total_shards": "32", "runners": "4",
            "parallel_per_runner": "8", "shard_subset": "0,1",
            "resume": "true", "checkpoint_interval_s": "300"}
        open(path, "w").write("bogus: 1\n")
        rejects(lambda: parse_template(path),
                "REJECT mutmut-parallel-plan unknown-key bogus")
        open(path, "w").write("runners: 1\nrunners: 2\n")
        rejects(lambda: parse_template(path),
                "REJECT mutmut-parallel-plan duplicate-key runners")
        rejects(lambda: parse_template(path + ".missing"),
                "REJECT mutmut-parallel-plan template-missing "
                f"path={path}.missing")
    clean_env()
    assert plan(CFG) == {
        "include": [{"group": 0, "shards": "0 1 2 3 4 5 6 7"},
                    {"group": 1, "shards": "8 9 10 11 12 13 14 15"},
                    {"group": 2, "shards": "16 17 18 19 20 21 22 23"},
                    {"group": 3, "shards": "24 25 26 27 28 29 30 31"}],
        "total_shards": 32, "runners": 4, "parallel_per_runner": 8,
        "resume": "false", "checkpoint_interval_s": 300,
        "shards": list(range(32))}
    # missing checkpoint defaults 300 exact; missing subset/resume too
    bare = {"total_shards": "2", "runners": "1",
            "parallel_per_runner": "2"}
    assert plan(bare) == {
        "include": [{"group": 0, "shards": "0 1"}],
        "total_shards": 2, "runners": 1, "parallel_per_runner": 2,
        "resume": "false", "checkpoint_interval_s": 300,
        "shards": [0, 1]}
    # env overrides exact; numeric 0 means template, subset 0 is shard 0
    os.environ.update(TOTAL_SHARDS="0", RUNNERS="0",
                      PARALLEL_PER_RUNNER="0", CHECKPOINT_INTERVAL_S="0",
                      SHARD_SUBSET="0", RESUME="TRUE")
    p = plan(CFG)
    assert (p["total_shards"], p["runners"], p["parallel_per_runner"],
            p["checkpoint_interval_s"], p["shards"], p["resume"],
            p["include"]) == (32, 4, 8, 300, [0], "true",
                              [{"group": 0, "shards": "0"}]), p
    clean_env()
    os.environ.update(TOTAL_SHARDS="6", RUNNERS="3",
                      PARALLEL_PER_RUNNER="2", CHECKPOINT_INTERVAL_S="60",
                      SHARD_SUBSET="5,2", RESUME="False")
    assert plan(CFG) == {
        "include": [{"group": 0, "shards": "5 2"}],
        "total_shards": 6, "runners": 3, "parallel_per_runner": 2,
        "resume": "false", "checkpoint_interval_s": 60,
        "shards": [5, 2]}
    clean_env()
    # subset empty parts filtered, order kept
    assert plan({**CFG, "shard_subset": "1,,3"})["shards"] == [1, 3]
    # boundaries: each field 1 and hi pass, 0 and hi+1 reject exact
    for field, hi in (("total_shards", 128), ("runners", 16),
                      ("parallel_per_runner", 16),
                      ("checkpoint_interval_s", 3600)):
        for value in ("0", "-1", str(hi + 1)):
            cfg = {**CFG, field: value, "shard_subset": "0"}
            if field == "total_shards" and value == "0":
                cfg["shard_subset"] = "0"
            rejects(lambda c=cfg: plan(c),
                    f"REJECT mutmut-parallel-plan {field}-out-of-range "
                    f"{field}={int(value)} allowed=1..{hi}")
    assert plan({**CFG, "total_shards": "128", "runners": "16",
                 "parallel_per_runner": "16",
                 "checkpoint_interval_s": "3600"})["total_shards"] == 128
    assert plan({**CFG, "total_shards": "1", "runners": "1",
                 "parallel_per_runner": "1",
                 "checkpoint_interval_s": "1"})["shards"] == [0]
    rejects(lambda: plan({**CFG, "total_shards": "x"}),
            "REJECT mutmut-parallel-plan non-integer-field")
    rejects(lambda: plan({**CFG, "checkpoint_interval_s": "x"}),
            "REJECT mutmut-parallel-plan non-integer-field")
    rejects(lambda: plan({**CFG, "resume": "maybe"}),
            "REJECT mutmut-parallel-plan resume-not-bool")
    rejects(lambda: plan({**CFG, "resume": "0"}),
            "REJECT mutmut-parallel-plan resume-not-bool")
    for subset in ("32", "-1", "1,1", ",", ""):
        cfg = {**CFG, "shard_subset": subset}
        if subset == "":
            continue  # empty means all, pinned below
        rejects(lambda c=cfg: plan(c),
                "REJECT mutmut-parallel-plan subset-out-of-range")
    assert plan({**CFG, "shard_subset": ""})["shards"] == list(range(32))
    rejects(lambda: plan({**CFG, "shard_subset": "a"}),
            "REJECT mutmut-parallel-plan subset-non-integer")
    rejects(lambda: plan({**CFG, "runners": "1",
                           "parallel_per_runner": "1"}),
            "REJECT mutmut-parallel-plan capacity-exceeded")
    # capacity exactly equal passes; one over rejects
    assert plan({**CFG, "total_shards": "4", "runners": "2",
                 "parallel_per_runner": "2"})["include"] == [
        {"group": 0, "shards": "0 1"}, {"group": 1, "shards": "2 3"}]
    clean_env()


# [utest->req~req-060~1]
def test_mutmut207_plan_exact():
    # #207 run 51786126378 survivors 5122/5138/5222 exact
    import subprocess, tempfile, json
    clean_env()
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "tpl.yml")
        open(path, "w").write(
            "total_shards: 2\nrunners: 1\nparallel_per_runner: 2\n"
            "resume: true:extra\ncheckpoint_interval_s:\n")
        cfg = parse_template(path)
        assert cfg == {"total_shards": "2", "runners": "1",
                       "parallel_per_runner": "2",
                       "resume": "true:extra",
                       "checkpoint_interval_s": ""}, cfg
        # CLI argv[1] template honoured exact (len>1, not >2)
        open(path, "w").write(
            "total_shards: 2\nrunners: 1\nparallel_per_runner: 2\n"
            "shard_subset: all\nresume: false\n"
            "checkpoint_interval_s: 60\n")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = {k: v for k, v in os.environ.items()
               if k not in ("TOTAL_SHARDS", "RUNNERS",
                            "PARALLEL_PER_RUNNER", "SHARD_SUBSET",
                            "RESUME", "CHECKPOINT_INTERVAL_S")}
        p = subprocess.run(
            [sys.executable,
             os.path.join(root, "tools/mutmut_parallel_plan.py"), path],
            capture_output=True, text=True, env=env, cwd=td)
        assert p.returncode == 0, p.stdout + p.stderr
        assert json.loads(p.stdout) == {
            "include": [{"group": 0, "shards": "0 1"}],
            "total_shards": 2, "runners": 1, "parallel_per_runner": 2,
            "resume": "false", "checkpoint_interval_s": 60,
            "shards": [0, 1]}, p.stdout
    clean_env()


# [utest->req~req-060~1]
def test_mutmut207c_plan_exact():
    # #207 run 51863358813 survivors 6850/6875: split("#")
    # maxsplit and v="" assign-None equivalents removed,
    # pinned absent; env-0/template behaviour exact.
    import tempfile
    src = open(os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "mutmut_parallel_plan.py")).read()
    assert 'split("#", 1)' not in src, "207c-plan-split-maxsplit"
    assert 'v = ""' not in src, "207c-plan-v-empty-assign"
    clean_env()
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "tpl.yml")
        open(path, "w").write(
            "total_shards: 2 # comment # more\n"
            "runners: 1\nparallel_per_runner: 2\n"
            "shard_subset: all\nresume: false\n"
            "checkpoint_interval_s: 60\n")
        assert parse_template(path)["total_shards"] == "2"
    # numeric env 0 means template for every numeric field,
    # subset 0 is shard 0, resume 0 is not bool
    os.environ.update(TOTAL_SHARDS="0", RUNNERS="0",
                      PARALLEL_PER_RUNNER="0",
                      CHECKPOINT_INTERVAL_S="0", SHARD_SUBSET="0")
    p = plan(CFG)
    assert (p["total_shards"], p["runners"], p["parallel_per_runner"],
            p["checkpoint_interval_s"], p["shards"]) == \
        (32, 4, 8, 300, [0]), p
    clean_env()
    os.environ.update(RESUME="0")
    try:
        plan(CFG); raise AssertionError("resume 0 accepted")
    except SystemExit as e:
        assert str(e) == \
            "REJECT mutmut-parallel-plan resume-not-bool", e
    clean_env()
    # env whitespace-only and cfg whitespace fall back exact;
    # non-zero env wins over cfg
    os.environ.update(TOTAL_SHARDS="  ", RUNNERS=" 2 ")
    p = plan({**CFG, "total_shards": " 6 "})
    assert (p["total_shards"], p["runners"]) == (6, 2), p
    clean_env()


if __name__ == "__main__":
    test_4x8_assignment(); test_1x6_and_subset()
    test_rejects_by_name(); test_template_file_parses()
    test_planner_rejects_139(); test_mutmut219_plan_exact(); test_mutmut207_plan_exact(); test_mutmut207c_plan_exact()
    print("mutmut-parallel-plan tests PASS")
