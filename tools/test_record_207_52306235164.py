#!/usr/bin/env python3
"""Exact-pin gate for the live-log record of subset re-smoke
run 52306235164 (issue #207)."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# [utest->req~req-062~1]
def test_record_207_run52306235164_exact():
    # Terminal accounting exact: counts, survivor rows and
    # rate verdicts pinned against the record on disk.
    path = os.path.join(
        ROOT, "docs/live-log-records/52306235164.md")
    assert os.path.exists(path), path
    text = open(path).read()
    for pin in (
            "# Live-log record run 52306235164",
            "Workflow: mutmut-parallel",
            "Issue: #207",
            "Head: 3953cb3a8b4b68db769da6d7d0fbf69df9a5bcec",
            "Started: 2026-12-28T13:36:05Z",
            "Terminal: 2026-12-28T15:02:05Z",
            "Conclusion: failure",
            "Surface-Gap-Max-S: 61",
            "ok_killed=329 bad_survived=4",
            "ok_killed=325 bad_survived=0",
            "833:0 done9698",
            "1153:0 done10022",
            "1249:0 done10095",
            "1249:1 done10096",
            "owned658 killed654 survived4",
            "shard0 4.12/min shard1 5.80/min",
            "browser=none-reconstructed",
    ):
        assert pin in text, pin
    # made-to-fail: a doctored count must not match
    assert "ok_killed=330" not in text
    assert text.count("phase=terminal") == 1


if __name__ == "__main__":
    test_record_207_run52306235164_exact()
    print("record 52306235164 exact PASS")
