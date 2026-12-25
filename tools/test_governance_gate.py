#!/usr/bin/env python3
"""Build-time tests for #118 (live-log watch) + #119 (issue/TDD governance).

Run: python3 tools/test_governance_gate.py
"""
import copy
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import governance_gate as gov  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# [utest->req~req-051~1]
def test_live_log_watch_docs_118():
    # AGENTS.md + README.md + PLAN.md carry the rule, and the watch
    # mechanism body exists in-repo; removing any of it is red by name.
    assert gov.check_docs(ROOT) == [], gov.check_docs(ROOT)
    for rel in ("AGENTS.md", "README.md", "docs/live-log-watch.md"):
        text = open(os.path.join(ROOT, rel)).read().lower()
        for phrase in ("no blind runs", "browser", "every 5 minutes",
                       "per-core", "full untruncated log",
                       "before any redispatch", "rate", "eta",
                       "checkpoint/resume"):
            assert phrase in text, (rel, phrase)
    # made-to-fail: a tree whose AGENTS.md lost the rule goes red by name
    with tempfile.TemporaryDirectory() as td:
        for rel in gov.DOC_FILES:
            path = os.path.join(td, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            src = os.path.join(ROOT, rel)
            text = open(src).read() if os.path.exists(src) else ""
            if rel == "AGENTS.md":
                import re
                text = re.sub(r"(?i)no blind runs", "blind runs allowed",
                              text)
            open(path, "w").write(text)
        errors = gov.check_docs(td)
        assert any("live-log-watch-missing:AGENTS.md:no-blind-runs" in e
                   for e in errors), errors


# [utest->req~req-051~1]
def test_governance_event_gate_119():
    good_pr = {"pull_request": {
        "labels": [{"name": "audit"}],
        "body": ("Issue: #119\n"
                 "Failing test: test_governance_event_gate_119\n"
                 "Red evidence: ModuleNotFoundError governance_gate\n"
                 "Acceptance: gate red by name on unlabelled/TDD-less\n"
                 "Live evidence: governance run 123 green\n")}}
    assert gov.check_event(good_pr) == [], gov.check_event(good_pr)

    # made-to-fail controls, each red by its own name
    unlabelled = copy.deepcopy(good_pr)
    unlabelled["pull_request"]["labels"] = [{"name": "Review effort 3/5"}]
    assert "governance-label-missing" in gov.check_event(unlabelled)

    no_tdd = copy.deepcopy(good_pr)
    no_tdd["pull_request"]["body"] = "Issue: #119\nlooks fine\n"
    errors = gov.check_event(no_tdd)
    assert "governance-failing-test-missing" in errors, errors
    assert "governance-red-evidence-missing" in errors, errors

    placeholder = copy.deepcopy(good_pr)
    placeholder["pull_request"]["body"] = (
        "Issue: #119\nFailing test: test_x\nRed evidence: TODO\n"
        "Acceptance: x\nLive evidence: TODO\n")
    errors = gov.check_event(placeholder)
    assert "governance-red-evidence-missing" in errors, errors
    assert "governance-live-evidence-missing" in errors, errors

    good_issue = {"issue": {
        "labels": [{"name": "bug"}],
        "body": "Acceptance (TDD, test-first):\n- failing test by name\n"}}
    assert gov.check_event(good_issue) == [], gov.check_event(good_issue)
    bad_issue = {"issue": {"labels": [], "body": "something broke"}}
    errors = gov.check_event(bad_issue)
    assert "governance-label-missing" in errors, errors
    assert "governance-acceptance-missing" in errors, errors


# [utest->req~req-051~1]
def test_governance_templates_and_ci_119():
    # issue/PR templates require label + TDD evidence; CI runs the gate
    # deterministically (LLM-free) on issue and PR events.
    issue_tpl = open(os.path.join(
        ROOT, ".github/ISSUE_TEMPLATE/work-item.md")).read()
    pr_tpl = open(os.path.join(
        ROOT, ".github/pull_request_template.md")).read()
    for text in (issue_tpl, pr_tpl):
        for field in ("Failing test:", "Red evidence:", "Acceptance:",
                      "Live evidence:"):
            assert field in text, field
        assert "real label" in text.lower()
    wf = open(os.path.join(
        ROOT, ".github/workflows/governance.yml")).read()
    for needle in ("issues:", "pull_request:",
                   "tools/governance_gate.py docs",
                   "tools/governance_gate.py event",
                   "tools/test_governance_gate.py",
                   "timeout-minutes:"):
        assert needle in wf, needle


# [utest->req~req-051~1]
def test_governance_main_137():
    # #137: CLI entry + remaining event branches, red by name
    import contextlib
    import io
    import json as _json
    def run(argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gov.main(argv)
        return rc, buf.getvalue()
    rc, out = run(["governance_gate.py"])
    assert rc == 1 and "governance-usage" in out, out
    rc, out = run(["governance_gate.py", "docs", ROOT])
    assert rc == 0 and "governance docs PASS" in out, out
    with tempfile.TemporaryDirectory() as td:
        rc, out = run(["governance_gate.py", "docs", td])
        assert rc == 1 and "live-log-watch-missing" in out, out
        event = os.path.join(td, "event.json")
        with open(event, "w") as f:
            _json.dump({"pull_request": {"labels": [{"name": "bug"}],
                                         "body": "no fields"}}, f)
        rc, out = run(["governance_gate.py", "event", event])
        assert rc == 1 and "governance-issue-ref-missing" in out, out
        assert "governance-acceptance-missing" in out, out
        with open(event, "w") as f:
            _json.dump({"issue": {"labels": [{"name": "bug"}],
                                  "body": ("Failing test: test_x\n"
                                           "Red evidence: red\n"
                                           "Acceptance: x\n"
                                           "Live evidence: run 1")}}, f)
        rc, out = run(["governance_gate.py", "event", event])
        assert rc == 0 and "governance event PASS" in out, out
        rc, out = run(["governance_gate.py", "event",
                       os.path.join(td, "missing.json")])
        assert rc == 1 and "governance-event-unreadable" in out, out
    assert gov.check_event({}) == ["governance-event-unknown"]


# [utest->req~req-051~1]
def test_governance_closing_keyword_200():
    # #200: cubic's auto-summary appended "Fixes #141" to PR #198/#199
    # bodies that said "does not close #141"; GitHub parsed the keyword
    # and auto-closed #141 before acceptance, twice. No PR title/body/
    # commit may carry a closing keyword; issues close manually only
    # after acceptance is verified.
    base = ("Issue: #141\n"
            "Failing test: test_governance_closing_keyword_200\n"
            "Red evidence: red\n"
            "Acceptance: gate red by name on closing keywords\n"
            "Live evidence: pending; this PR does not close #141\n")
    good = {"pull_request": {"title": "fix(#141): exactness",
                             "labels": [{"name": "bug"}], "body": base}}
    assert gov.check_event(good) == [], gov.check_event(good)
    for poison in ("Fixes #141 control exactness",
                   "fixes: #141", "Closes #184", "resolved #141",
                   "This will close owner/repo#141",
                   # PR #199's actual cubic sentence: keyword and ref
                   # in one sentence, not adjacent, still auto-closed
                   "Fixes the diag cutoff advance so a heartbeat can no "
                   "longer enter the cutoff, failing the job (#141)."):
        bad = copy.deepcopy(good)
        bad["pull_request"]["body"] = base + "\n" + poison + "\n"
        errors = gov.check_event(bad)
        assert any(e.startswith("governance-closing-keyword:")
                   for e in errors), (poison, errors)
    bad_title = copy.deepcopy(good)
    bad_title["pull_request"]["title"] = "Fixes #141 exactness"
    assert any(e.startswith("governance-closing-keyword:")
               for e in gov.check_event(bad_title))
    # commit messages are scanned too (squash/merge closes from them)
    assert gov.check_commits(
        [{"commit": {"message": "fix(#141): exactness"}}]) == []
    errors = gov.check_commits(
        [{"commit": {"message": "fix exactness\n\nFixes #141"}}])
    assert errors == ["governance-closing-keyword:#141"], errors
    # CLI commits path, good/bad/unreadable
    import json as _json
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "commits.json")
        with open(path, "w") as f:
            _json.dump([{"commit": {"message": "fix(#200): gate"}}], f)
        assert gov.main(["governance_gate.py", "commits", path]) == 0
        with open(path, "w") as f:
            _json.dump([{"commit": {"message": "Fixes #141"}}], f)
        assert gov.main(["governance_gate.py", "commits", path]) == 1
        assert gov.main(["governance_gate.py", "commits",
                         os.path.join(td, "missing.json")]) == 1
    # malformed payloads reject by name, never pass as zero commits
    for bad in (None, {}, [{"commit": {}}], [{"nope": 1}], ["x"]):
        assert gov.check_commits(bad) == [
            "governance-commits-malformed"], bad


# [utest->req~req-051~1]
def test_live_log_record_221():
    # #221: every launched run leaves an auditable per-run record in
    # the repo; a record with a >5m check gap, missing rate/ETA or
    # CPU/RAM field, or no terminal state rejects by name.
    good = """# Live-log record run 123
Run: 123
Workflow: clean-audit
Issue: #220
Head: abc1234
Started: 2026-12-25T08:00:00Z
Terminal: 2026-12-25T08:09:00Z
Conclusion: success
Run-Attempt: 2
Concurrency: queued-then-ran
Checks:
- 2026-12-25T08:00:30Z phase=queued lines_read="run queued" rate=0/min eta=unknown cpu_ram="no sampler reporting"
- 2026-12-25T08:05:00Z phase=audit lines_read="AUDIT start" rate=10/min eta=4m cpu_ram="no sampler reporting"
- 2026-12-25T08:09:00Z phase=terminal lines_read="PROOF verdict=PASS" rate=done eta=0m cpu_ram="no sampler reporting"
"""
    assert gov.check_live_log_record(good) == []
    for bad, want in (
            (good.replace("2026-12-25T08:05:00Z",
                          "2026-12-25T08:06:00Z"),
             "live-log-record-check-gap"),
            (good.replace(" rate=10/min", ""),
             "live-log-record-check-field:rate"),
            (good.replace(' cpu_ram="no sampler reporting"', "", 1),
             "live-log-record-check-field:cpu_ram"),
            (good.replace("Conclusion: success\n", ""),
             "live-log-record-field:Conclusion"),
            (good.replace("Run: 123", "Run: x"),
             "live-log-record-run-invalid"),
            (good.replace("Run-Attempt: 2", "Run-Attempt: 0"),
             "live-log-record-run-attempt-invalid"),
            (good.split("Checks:")[0], "live-log-record-checks-missing")):
        errors = gov.check_live_log_record(bad)
        assert any(want in e for e in errors), (want, errors)
    for bad, want in (
            (good.replace("Head: abc1234", "Head: zz"),
             "live-log-record-head-invalid"),
            (good.replace("Started: 2026-12-25T08:00:00Z",
                          "Started: soon"),
             "live-log-record-started-invalid"),
            (good.replace("Terminal: 2026-12-25T08:09:00Z",
                          "Terminal: later"),
             "live-log-record-terminal-invalid"),
            (good.replace("- 2026-12-25T08:05:00Z", "- soon"),
             "live-log-record-check-time-invalid"),
            (good.replace("- 2026-12-25T08:00:30Z",
                          "- 2026-12-25T07:59:00Z"),
             "live-log-record-check-order")):
        errors = gov.check_live_log_record(bad)
        assert any(want in e for e in errors), (want, errors)
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "123.md")
        open(path, "w").write(good)
        assert gov.main(["governance_gate.py", "live-record", path]) == 0
        open(path, "w").write(good.replace("Conclusion: success",
                                           "Conclusion:"))
        assert gov.main(["governance_gate.py", "live-record", path]) == 1
        assert gov.main(["governance_gate.py", "live-record",
                         os.path.join(td, "missing.md")]) == 1
    # the mechanism body names the record home + validator
    body = open(os.path.join(ROOT, "docs/live-log-watch.md")).read()
    assert "docs/live-log-records/" in body, body
    assert "live-record" in body, body



if __name__ == "__main__":
    test_governance_closing_keyword_200()
    test_live_log_watch_docs_118()
    test_governance_event_gate_119()
    test_governance_templates_and_ci_119()
    test_governance_main_137()
    test_live_log_record_221()
    print("governance fixtures ok")
