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


if __name__ == "__main__":
    test_live_log_watch_docs_118()
    test_governance_event_gate_119()
    test_governance_templates_and_ci_119()
    print("governance fixtures ok")
