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

if __name__ == "__main__":
    test_4x8_assignment(); test_1x6_and_subset()
    test_rejects_by_name(); test_template_file_parses()
    test_planner_rejects_139()
    print("mutmut-parallel-plan tests PASS")
