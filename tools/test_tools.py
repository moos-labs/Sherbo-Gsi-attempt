#!/usr/bin/env python3
"""Build-time tests for shipped tools without their own test file
(#139 mutmut_merge; extended #137). Run: python3 tools/test_tools.py"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _cache(path, rows):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE Mutant (id INTEGER, status TEXT, line INTEGER)")
    con.execute("CREATE TABLE MiscData (key TEXT, value TEXT)")
    con.executemany("INSERT INTO Mutant VALUES (?, ?, ?)", rows)
    con.execute("INSERT INTO MiscData VALUES ('baseline_time_elapsed', '1')")
    con.commit()
    con.close()


def _merge(caches):
    with tempfile.TemporaryDirectory() as td:
        paths = []
        for i, rows in enumerate(caches):
            path = os.path.join(td, f"shard-{i}.cache")
            _cache(path, rows)
            paths.append(path)
        out = os.path.join(td, "merged.cache")
        r = subprocess.run(
            [sys.executable, os.path.join(ROOT, "mutmut_merge.py"),
             "--out", out] + paths,
            capture_output=True, text=True, check=False)
        accounting = json.loads(r.stdout.splitlines()[0]) \
            if r.stdout.splitlines() else {}
        return r, accounting


# [utest->req~req-058~1]
def test_mutmut_merge_accounting_139():
    # complete union: owner status wins, skipped everywhere is its class
    r, a = _merge([
        [(1, "ok_killed", 10), (2, "skipped", 11), (3, "skipped", 12)],
        [(1, "skipped", 10), (2, "bad_survived", 11), (3, "skipped", 12)],
    ])
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert a == {"shards": 2, "total": 3, "per_shard_owned": [1, 1],
                 "killed": 1, "survived": 1, "timeout": 0,
                 "suspicious": 0, "skipped_all": 1, "untested": 0,
                 "conflicts": [], "other_statuses": {},
                 "complete": True}, a
    # two real statuses conflict by name, exact accounting
    r, a = _merge([[(1, "ok_killed", 10)], [(1, "bad_survived", 10)]])
    assert r.returncode == 1 and "REJECT merge-conflict" in r.stdout, r.stdout
    assert a["conflicts"] == [{"id": 1,
                                "statuses": ["bad_survived", "ok_killed"]}], a
    assert a["per_shard_owned"] == [1, 1] and a["complete"] is False, a
    # untested in any shard is incomplete, never a partial verdict
    r, a = _merge([[(1, "untested", 10)], [(1, "skipped", 10)]])
    assert r.returncode == 1 and "REJECT merge-incomplete" in r.stdout, r.stdout
    assert a == {"shards": 2, "total": 1, "per_shard_owned": [0, 0],
                 "killed": 0, "survived": 0, "timeout": 0,
                 "suspicious": 0, "skipped_all": 0, "untested": 1,
                 "conflicts": [], "other_statuses": {},
                 "complete": False}, a
    # non-status identity is verified, ids never assumed
    r, _ = _merge([[(1, "ok_killed", 10)], [(1, "skipped", 99)]])
    assert r.returncode != 0 and "merge-schema-mismatch" in (
        r.stdout + r.stderr), (r.stdout, r.stderr)


if __name__ == "__main__":
    test_mutmut_merge_accounting_139()
    print("tools tests PASS")
