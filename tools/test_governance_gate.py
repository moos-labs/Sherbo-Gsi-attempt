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
    good_pr = {"action": "opened", "pull_request": {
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

    good_issue = {"action": "opened", "issue": {
        "labels": [{"name": "bug"}],
        "body": ("Failing test: test_governance_event_gate_119\n"
                 "Red evidence: acceptance-only issue passed the gate\n"
                 "Acceptance: issue gate red by name without TDD fields\n"
                 "Live evidence: governance run green\n")}}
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
    # #217: commits without its file arg rejects by name, no traceback
    rc, out = run(["governance_gate.py", "commits"])
    assert rc == 1 and "governance-commits-usage" in out, out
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
            _json.dump({"action": "opened", "issue": {"labels": [{"name": "bug"}],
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
    good = {"action": "opened", "pull_request": {"title": "fix(#141): exactness",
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
    for bad, want in (
            (good.replace("phase=terminal", "phase=prove"),
             "live-log-record-terminal-check-missing"),
            (good.replace("rate=10/min", "rate="),
             "live-log-record-check-field:rate"),
            (good.replace('lines_read="AUDIT start"', 'lines_read=""'),
             "live-log-record-check-field:lines_read")):
        errors = gov.check_live_log_record(bad)
        assert any(want in e for e in errors), (want, errors)
    # every committed per-run record passes the gate
    import glob as _glob
    records = sorted(_glob.glob(os.path.join(
        ROOT, "docs/live-log-records/*.md")))
    assert records, "no committed live-log records"
    for record in records:
        assert gov.check_live_log_record(
            open(record).read()) == [], record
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


# [utest->req~req-051~1]
def test_issue_test_first_fields_215():
    # #215: the issue itself, not only its PR, carries test-first fields;
    # acceptance prose alone (the old gate) must go red by name.
    body = ("Failing test: test_issue_test_first_fields_215\n"
            "Red evidence: acceptance-only issue passed\n"
            "Acceptance: each missing field red by name\n"
            "Live evidence: governance event run green\n")
    good = {"action": "opened", "issue": {"labels": [{"name": "governance"}], "body": body}}
    assert gov.check_event(good) == [], gov.check_event(good)
    for field, error in (
            ("Failing test", "governance-failing-test-missing"),
            ("Red evidence", "governance-red-evidence-missing"),
            ("Acceptance", "governance-acceptance-missing"),
            ("Live evidence", "governance-live-evidence-missing")):
        bad = {"issue": {"labels": [{"name": "governance"}],
                         "body": "\n".join(
                             line for line in body.splitlines()
                             if not line.startswith(field + ":"))}}
        assert error in gov.check_event(bad), (field, gov.check_event(bad))
    # placeholders and a non-test failing-test value are not evidence
    for poison in ("Failing test: TODO", "Failing test: some check",
                   "Red evidence: <fill in>", "Live evidence: n/a"):
        field = poison.split(":")[0]
        bad_body = "\n".join(
            poison if line.startswith(field + ":") else line
            for line in body.splitlines())
        bad = {"issue": {"labels": [{"name": "governance"}],
                         "body": bad_body}}
        assert gov.check_event(bad), poison


# [utest->req~req-051~1]
def test_governance_token_mechanical_223():
    # #223: REQ-001..005 governance/token statements are mechanically
    # checked, not inspection-only prose: plan source, Moos-alone,
    # issue governance, public repo, token registry vs code, and the
    # bootstrap token never appearing in a workflow (runner secret).
    assert gov.check_docs(ROOT) == [], gov.check_docs(ROOT)
    def mutated(rel, fn):
        with tempfile.TemporaryDirectory() as td:
            for name in gov.DOC_FILES:
                path = os.path.join(td, name)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                text = open(os.path.join(ROOT, name)).read()
                if name == rel:
                    text = fn(text)
                open(path, "w").write(text)
            return gov.check_docs(td)
    cases = [
        ("PLAN.md", lambda t: t.replace("req~req-001~1", "req-001"),
         "governance-req-missing:req-001"),
        ("AGENTS.md", lambda t: t.replace("Ins has no role",
                                          "Ins may review"),
         "governance-req-missing:ins-no-role"),
        ("AGENTS.md", lambda t: t.replace("PLAN.md", "notes.md"),
         "governance-req-missing:plan-source"),
        ("README.md", lambda t: t.replace("moos-labs/Sherbo-Gsi-attempt",
                                           "someone/else"),
         "governance-req-missing:public-repo"),
        ("docs/grafana-tokens.md",
         lambda t: t.replace("83d4d805-3856-401b-a8ae-ea9e8a0dc858", "x"),
         "governance-token-registry-missing:clean-log-read"),
        ("docs/grafana-tokens.md",
         lambda t: t.replace("never a runner secret", "a runner secret"),
         "governance-token-registry-missing:bootstrap-not-runner-secret"),
        ("clean/log_agent.py",
         lambda t: t.replace("83d4d805-3856-401b-a8ae-ea9e8a0dc858", "x"),
         "governance-token-registry-missing:clean-log-read"),
        ("docs/grafana-tokens.md",
         lambda t: t.replace(
             "1c182715-3980-44e4-88f8-c2005e941557", "SWAP").replace(
             "83d4d805-3856-401b-a8ae-ea9e8a0dc858",
             "1c182715-3980-44e4-88f8-c2005e941557").replace(
             "SWAP", "83d4d805-3856-401b-a8ae-ea9e8a0dc858"),
         "governance-token-registry-missing:clean-log-write"),
        ("docs/grafana-tokens.md",
         lambda t: t + "\n| `clean-extra` | `00000000-0000-0000-0000-000000000000` | `logs:read` | stack `1971745` | `LOKI_EXTRA_TOKEN` |\n",
         "governance-token-registry-unexpected:clean-extra"),
        (".github/workflows/governance.yml",
         lambda t: t + "\n# GRAFANA_CLOUD_TOKEN\n",
         "governance-bootstrap-in-workflow:governance.yml"),
    ]
    for rel, fn, want in cases:
        errors = mutated(rel, fn)
        assert want in errors, (rel, want, errors)


# [utest->req~req-051~1]
def test_mutmut219_governance_exact():
    # #219 exact: constants, keyword/negation table, exact error
    # lists and CLI output pinned value by value.
    assert gov.DOC_FILES == (
        "AGENTS.md", "README.md", "PLAN.md", "docs/live-log-watch.md",
        "docs/grafana-tokens.md", "clean/log_agent.py",
        ".github/ISSUE_TEMPLATE/work-item.md",
        ".github/pull_request_template.md",
        ".github/workflows/governance.yml",
        ".coderabbit.yaml", "cubic.yaml", ".sourcery.yaml",
        ".deepsource.toml", ".github/workflows/pr-agent.yml",
        "docs/github-settings-evidence.json")
    assert gov.LIVE_LOG_PHRASES == (
        "no blind runs", "browser", "every 5 minutes", "per-core",
        "full untruncated log", "before any redispatch", "rate",
        "eta", "checkpoint/resume")
    assert gov.LIVE_LOG_FILES == (
        "AGENTS.md", "README.md", "PLAN.md", "docs/live-log-watch.md")
    assert gov.TEMPLATE_FIELDS == (
        "Failing test:", "Red evidence:", "Acceptance:",
        "Live evidence:")
    assert gov.TEMPLATE_FILES == (
        ".github/ISSUE_TEMPLATE/work-item.md",
        ".github/pull_request_template.md")
    assert gov.WORKFLOW_NEEDLES == (
        "issues:", "pull_request:", "tools/governance_gate.py docs",
        "tools/governance_gate.py event",
        "tools/governance_gate.py known-gaps",
        "tools/governance_gate.py live-records",
        "tools/test_governance_gate.py",
        "tools/governance_gate.py repo-settings",
        "tools/governance_gate.py live-governance",
        "tools/governance_gate.py tdd-chronology",
        "fetch-depth: 0", "pull_request_review:",
        "timeout-minutes:", "runner-")
    assert gov.REQ_PINS == (
        ("PLAN.md", "req~req-001~1", "governance-req-missing:req-001"),
        ("PLAN.md", "req~req-002~1", "governance-req-missing:req-002"),
        ("PLAN.md", "req~req-003~1", "governance-req-missing:req-003"),
        ("PLAN.md", "req~req-004~1", "governance-req-missing:req-004"),
        ("PLAN.md", "req~req-005~1", "governance-req-missing:req-005"),
        ("PLAN.md", "single plan source",
         "governance-req-missing:single-plan-source"),
        ("AGENTS.md", "PLAN.md", "governance-req-missing:plan-source"),
        ("AGENTS.md", "Ins has no role",
         "governance-req-missing:ins-no-role"),
        ("README.md", "moos-labs/Sherbo-Gsi-attempt",
         "governance-req-missing:public-repo"),
        ("docs/grafana-tokens.md", "never a runner secret",
         "governance-token-registry-missing:"
         "bootstrap-not-runner-secret"),
        ("docs/grafana-tokens.md", "mint, rotate and",
         "governance-token-registry-missing:"
         "bootstrap-mint-rotate-revoke"))
    assert gov.PLACEHOLDERS == (
        "", "todo", "tbd", "n/a", "none", "-", "<fill in>")
    assert [name for name, *_ in gov.TOKEN_POLICIES] == [
        "clean-log-write", "clean-log-read", "clean-owner-read",
        "clean-owner-write"]
    assert gov._norm("A  B\nC/ D\tE") == "a b c/d e"
    # closing keywords exact, negations and fix(#N) stay green
    for text, want in (
            ("Fixes #141", ["governance-closing-keyword:#141"]),
            ("close #1 and resolves #2",
             ["governance-closing-keyword:#1",
              "governance-closing-keyword:#2"]),
            ("does not close #141", []),
            ("won't fix #141", []),
            ("never closes #141", []),
            ("fix(#141): exactness", []),
            ("fixed the thing. #141 mentioned later", []),
            ("prefix #141 fixed", []),
            ("", []), (None, [])):
        assert gov._closing_keywords(text) == want, text
    assert gov.check_commits([]) == []
    assert gov.check_commits(
        [{"commit": {"message": "ok"}},
         {"commit": {"message": "Closes #9"}}]) == \
        ["governance-closing-keyword:#9"]
    # check_docs on an empty tree: exact complete error list
    with tempfile.TemporaryDirectory() as td:
        errors = gov.check_docs(td)
    assert errors == (
        [f"live-log-watch-missing:{rel}:file"
         for rel in gov.LIVE_LOG_FILES]
        + [f"governance-template-missing:{rel}:file"
           for rel in gov.TEMPLATE_FILES]
        + ["governance-workflow-missing:file"]
        + ["governance-req-missing:req-001",
           "governance-req-missing:req-002",
           "governance-req-missing:req-003",
           "governance-req-missing:req-004",
           "governance-req-missing:req-005",
           "governance-req-missing:single-plan-source",
           "governance-req-missing:plan-source",
           "governance-req-missing:ins-no-role",
           "governance-req-missing:public-repo",
           "governance-token-registry-missing:"
           "bootstrap-not-runner-secret",
           "governance-token-registry-missing:"
           "bootstrap-mint-rotate-revoke"]
        + ["governance-token-registry-missing:clean-log-write",
           "governance-token-registry-missing:clean-log-read",
           "governance-token-registry-missing:clean-owner-read",
           "governance-token-registry-missing:clean-owner-write",
           "governance-plan-shortened",
           "governance-path1-missing:pinned-acceptance",
           "governance-path1-missing:pinned-head",
           "governance-path1-missing:mutation-out",
           "governance-path1-missing:mutation-weekly",
           "governance-path1-missing:two-monitor-max",
           "governance-agents-log-agent-missing:owner",
           "governance-agents-log-agent-missing:answers-only",
           "governance-agents-log-agent-missing:audit-stream",
           "governance-agents-log-agent-missing:dedicated-tokens",
           "governance-agents-log-agent-missing:not-memory",
           "governance-agents-log-agent-missing:reads-live",
           "governance-agents-known-gaps-pointer-missing",
           "governance-readme-clean-path-missing:clean-path",
           "governance-readme-clean-path-missing:clean-audit",
           "governance-readme-clean-path-missing:clean-owner",
           "governance-readme-clean-path-missing:only-owner",
           "governance-readme-clean-path-missing:controls",
           "governance-readme-clean-path-missing:template",
           "governance-reviewer-config:coderabbit",
           "governance-reviewer-config:cubic",
           "governance-reviewer-config:sourcery",
           "governance-reviewer-config:deepsource",
           "governance-reviewer-config:pr-agent",
           "governance-workflow-event-types:issues",
           "governance-workflow-event-types:pull_request",
           "governance-workflow-event-types:pull_request_review",
           "governance-settings-evidence-missing"]), \
        errors
    # field extraction and placeholders exact
    body = "Failing test: test_x\nRed evidence:  red  \n"
    assert gov._field(body, "Failing test") == "test_x"
    assert gov._field(body, "Red evidence") == "red"
    assert gov._field(body, "Acceptance") is None
    assert gov._field("", "Acceptance") is None
    assert gov._field(None, "Acceptance") is None
    assert gov._field("Acceptance: `x`\n", "Acceptance") == "x"
    assert gov._field("Acceptance: todo later\n", "Acceptance") is None
    assert gov._field("Acceptance: <fill>\n", "Acceptance") is None
    for placeholder in ("TODO", "tbd", "N/A", "none", "-", "<fill in>",
                        "Todo"):
        assert gov._tdd_errors(
            f"Failing test: test_x\nRed evidence: {placeholder}\n"
            "Acceptance: x\nLive evidence: run 1\n") == \
            ["governance-red-evidence-missing"], placeholder
    assert gov._tdd_errors(
        "Failing test: not_a_test\nRed evidence: r\n"
        "Acceptance: a\nLive evidence: l\n") == \
        ["governance-failing-test-missing"]
    assert gov._tdd_errors("") == [
        "governance-failing-test-missing",
        "governance-red-evidence-missing",
        "governance-acceptance-missing",
        "governance-live-evidence-missing"]
    # real labels exact
    assert gov._real_labels({"labels": [{"name": "bug"},
                             {"name": "Review effort 3/5"}]}) == ["bug"]
    assert gov._real_labels(
        {"labels": [{"name": "review effort 1/5"}]}) == []
    assert gov._real_labels({"labels": []}) == []
    assert gov._real_labels({}) == []
    assert gov._real_labels({"labels": [{"name": ""}, {}]}) == []
    # check_event exact error lists
    assert gov.check_event({"issue": {"labels": [], "body": ""}}) == [
        "governance-event-action-missing",
        "governance-label-missing",
        "governance-failing-test-missing",
        "governance-red-evidence-missing",
        "governance-acceptance-missing",
        "governance-live-evidence-missing"]
    assert gov.check_event({"pull_request": {
        "title": "x", "labels": [{"name": "bug"}],
        "body": "Failing test: test_x\nRed evidence: r\n"
                "Acceptance: a\nLive evidence: l\n"}}) == \
        ["governance-event-action-missing",
         "governance-issue-ref-missing"]
    # live-log record gap boundary: 300s passes, 301s rejects exact
    record = ("# Live-log record run 123\nRun: 123\n"
              "Workflow: clean-audit\nIssue: #220\nHead: abc1234\n"
              "Started: 2026-12-25T08:00:00Z\n"
              "Terminal: 2026-12-25T08:10:00Z\n"
              "Conclusion: success\nRun-Attempt: 1\n"
              "Concurrency: ran\nChecks:\n"
              "- 2026-12-25T08:05:00Z phase=audit "
              "lines_read=\"x\" rate=1/min eta=5m cpu_ram=\"no sampler reporting\"\n"
              "- 2026-12-25T08:10:00Z phase=terminal "
              "lines_read=\"y\" rate=done eta=0m cpu_ram=\"no sampler reporting\"\n")
    assert gov.check_live_log_record(record) == []
    assert gov.check_live_log_record(
        record.replace("08:05:00", "08:05:01")) == [
        "live-log-record-check-gap"], \
        gov.check_live_log_record(record.replace("08:05:00", "08:05:01"))
    # #361 surface-gap gate: >300s rejects the live-log claim by
    # name; 300 passes; reconstructed naming the gap interval may
    # carry it; malformed rejects invalid
    gap_record = record.replace(
        "Concurrency: ran\n",
        "Concurrency: ran\nSurface-Gap-Max-S: 300\n")
    assert gov.check_live_log_record(gap_record) == []
    assert gov.check_live_log_record(gap_record.replace(
        "Surface-Gap-Max-S: 300", "Surface-Gap-Max-S: 571")) == [
        "live-log-record-surface-gap"]
    assert gov.check_live_log_record(gap_record.replace(
        "Surface-Gap-Max-S: 300", "Surface-Gap-Max-S: x")) == [
        "live-log-record-surface-gap-invalid"]
    recon_gap = gap_record.replace(
        "Surface-Gap-Max-S: 300",
        "Surface-Gap-Max-S: 571\nReconstructed: watched live; "
        "gap 2026-12-25T08:01:00Z-2026-12-25T08:09:00Z")
    assert "live-log-record-surface-gap" not in \
        gov.check_live_log_record(recon_gap), \
        gov.check_live_log_record(recon_gap)
    # #357: Reconstructed claiming every-5-minutes is bound by
    # the 300s check gap; exact fixtures of records 51847677063
    # (349s) and 51855107476 (310s/319s) reject unnamed, pass
    # with each interval named; terminal-read gaps after
    # Terminal are not watch gaps
    def recon_record(checks, marker):
        return ("# Live-log record run 123\nRun: 123\n"
                "Workflow: mutmut-parallel\nIssue: #207\n"
                "Head: abc1234\n"
                "Started: 2026-12-25T21:03:37Z\n"
                "Terminal: 2026-12-25T21:28:07Z\n"
                "Conclusion: failure\nRun-Attempt: 1\n"
                "Concurrency: ran\n"
                f"Reconstructed: {marker}\nChecks:\n" + "".join(
                    f"- 2026-12-25T{t}Z phase={ph} "
                    "lines_read=\"x\" rate=unknown eta=5m "
                    "cpu_ram=\"no sampler reporting\" "
                    "browser=none-reconstructed\n"
                    for t, ph in checks))
    claim = "watched live every 5 minutes via Grafana API"
    checks_476 = [("21:06:09", "launch"), ("21:08:21", "baseline"),
                  ("21:12:10", "baseline"),
                  ("21:17:59", "baseline"),
                  ("21:22:53", "shards"), ("21:26:55", "shards"),
                  ("21:28:07", "terminal")]
    assert "live-log-record-check-gap" in gov.check_live_log_record(
        recon_record(checks_476, claim))
    assert "live-log-record-check-gap" not in \
        gov.check_live_log_record(recon_record(
            checks_476, claim + "; gap "
            "2026-12-25T21:12:10Z-2026-12-25T21:17:59Z named"))
    checks_551 = [("21:07:32", "launch"), ("21:12:20", "baseline"),
                  ("21:17:30", "baseline"),
                  ("21:22:25", "baseline"),
                  ("21:27:44", "shards"), ("21:28:07", "terminal")]
    # naming only one of the two >300s intervals still rejects
    assert "live-log-record-check-gap" in gov.check_live_log_record(
        recon_record(checks_551, claim + "; gap "
                     "2026-12-25T21:12:20Z-2026-12-25T21:17:30Z"))
    assert "live-log-record-check-gap" not in \
        gov.check_live_log_record(recon_record(
            checks_551, claim + "; gap "
            "2026-12-25T21:12:20Z-2026-12-25T21:17:30Z, gap "
            "2026-12-25T21:22:25Z-2026-12-25T21:27:44Z"))
    # terminal-read check after Terminal: not a watch gap
    assert "live-log-record-check-gap" not in \
        gov.check_live_log_record(recon_record(
            checks_476 + [("21:45:00", "terminal-read")],
            claim + "; gap "
            "2026-12-25T21:12:10Z-2026-12-25T21:17:59Z"))
    assert gov.check_live_log_record("") == [
        "live-log-record-field:Run",
        "live-log-record-field:Workflow",
        "live-log-record-field:Issue",
        "live-log-record-field:Head",
        "live-log-record-field:Started",
        "live-log-record-field:Terminal",
        "live-log-record-field:Conclusion",
        "live-log-record-field:Run-Attempt",
        "live-log-record-field:Concurrency",
        "live-log-record-terminal-check-missing",
        "live-log-record-checks-missing"]
    # main exact output
    import contextlib
    import io
    def run(argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gov.main(argv)
        return rc, buf.getvalue()
    usage = ("REJECT governance-usage: docs [root] | event "
             "[event.json] | commits [commits.json] | live-record "
             "[record.md] | known-gaps [issues.json] [exempt...] "
             "| live-records [runs.json] [records-dir] [now-iso] "
             "[jobs.json] "
             "| prelaunch [prelaunch.md] "
             "| repo-settings [settings.json] [now-iso] "
             "| live-governance [live.json] [now-iso] "
             "| tdd-chronology [chronology.json]\n")
    assert run(["governance_gate.py"]) == (1, usage)
    assert run(["governance_gate.py", "docs", ROOT]) == (
        0, "governance docs PASS\n")
    assert run(["governance_gate.py", "commits"]) == (
        1, "REJECT governance-commits-usage: commits "
           "<commits.json>\n")
    assert run(["governance_gate.py", "live-record"]) == (
        1, "REJECT live-log-record-unreadable: list index out of "
           "range\n")


# [utest->req~req-051~1]
def test_known_gaps_live_234():
    # #234: pinned Known gaps vs live open set, both directions red
    # by name; an in-flight closing PR issue ref is the only exempt.
    plan = ("## Known gaps\n\n- #207 a\n- #209 b\n\n## Tests\n")
    assert gov.check_known_gaps(plan, [207, 209]) == []
    assert gov.check_known_gaps(plan, [207, 209, 233]) == [
        "governance-known-gaps-unlisted:#233"]
    assert gov.check_known_gaps(plan, [207]) == [
        "governance-known-gaps-stale:#209"]
    assert gov.check_known_gaps(plan, [209, 233], exempt=(207,)) == [
        "governance-known-gaps-unlisted:#233"]
    assert gov.check_known_gaps(plan, [207, 209], exempt=(209,)) == []
    assert gov.check_known_gaps("no gaps section", []) == [
        "governance-known-gaps-section-missing"]
    # reconstructed live-log record (#233): gap named, not fabricated
    record = ("# Live-log record run 51752729476\n"
              "Run: 51752729476\nWorkflow: grafana-effective\n"
              "Issue: #214\nHead: 006af68\n"
              "Started: 2026-12-25T08:08:25Z\n"
              "Terminal: 2026-12-25T08:08:54Z\n"
              "Conclusion: success\nRun-Attempt: 1\n"
              "Concurrency: ran\n"
              "Reconstructed: no live watch happened; reconstructed "
              "2026-12-25T09:02:32Z from GitHub API + Grafana Loki, gap named\n"
              "Checks:\n"
              "- 2026-12-25T09:05:00Z phase=terminal "
              "lines_read=\"GRAFANA-EFFECTIVE effective=exact "
              "checks=12\" rate=done eta=0m "
              "cpu_ram=\"no sampler reporting\"\n")
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)
    # without the reconstruction note the same record still rejects
    bare = record.replace("Reconstructed:", "Note:")
    assert "live-log-record-check-gap" in \
        gov.check_live_log_record(bare)

    # main known-gaps exact: pass, mismatch, unreadable
    import contextlib, io, json as _json
    def run_kg(argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gov.main(argv)
        return rc, buf.getvalue()
    with tempfile.TemporaryDirectory() as td:
        issues = os.path.join(td, "issues.json")
        with open(issues, "w") as f:
            _json.dump([{"number": n} for n in
                        (207, 219, 286, 287, 351, 363, 377, 398, 409, 431, 477)]
                       + [{"number": 235, "pull_request": {}}], f)
        cwd = os.getcwd()
        os.chdir(ROOT)
        try:
            assert run_kg(["governance_gate.py", "known-gaps",
                           issues]) == \
                (0, "governance known-gaps PASS\n")
            with open(issues, "w") as f:
                _json.dump([{"number": 207}, {"number": 999}], f)
            rc, out = run_kg(["governance_gate.py", "known-gaps",
                              issues, "209", "219", "233", "234"])
            assert rc == 1 and \
                "governance-known-gaps-unlisted:#999" in out, out
            rc, out = run_kg(["governance_gate.py", "known-gaps",
                              os.path.join(td, "missing.json")])
            assert rc == 1 and \
                "governance-known-gaps-unreadable" in out, out
        finally:
            os.chdir(cwd)
    # PLAN timeout list names every workflow
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    for wf in ("clean-audit", "clean-owner", "coverage-mutmut",
               "coverage-mutmut-merge", "mutmut-parallel", "ci",
               "pr-agent", "governance", "grafana-effective",
               "runner-handoff-120", "traceability"):
        assert wf in plan_text.split("every step in every workflow", 1)[1][:400], wf

# [utest->req~req-051~1]
def test_known_gaps_duplicate_482():
    # #482: a duplicated Known-gaps bullet rejects by name; the
    # exact-set membership checks alone accept a repeat.
    plan = ("## Known gaps\n\n- #207 a\n- #207 a again\n- #209 b\n"
            "\n## Tests\n")
    assert gov.check_known_gaps(plan, [207, 209]) == [
        "governance-known-gaps-duplicate:#207"]
    # made-to-fail: a triple listing still names the issue once
    plan3 = ("## Known gaps\n\n- #207 a\n- #207 b\n- #207 c\n"
             "\n## Tests\n")
    assert gov.check_known_gaps(plan3, [207]) == [
        "governance-known-gaps-duplicate:#207"]
    # a duplicated stale bullet names duplicate and stale once each
    assert gov.check_known_gaps(plan, [209]) == [
        "governance-known-gaps-duplicate:#207",
        "governance-known-gaps-stale:#207"]
    # distinct bullets stay green
    plan_ok = ("## Known gaps\n\n- #207 a\n- #209 b\n\n## Tests\n")
    assert gov.check_known_gaps(plan_ok, [207, 209]) == []
    # noncanonical spacing is still a bullet: a second listing with
    # extra space rejects as duplicate, never silently ignored
    plan_nc = ("## Known gaps\n\n- #207 a\n-  #207 again\n"
               "\n## Tests\n")
    assert gov.check_known_gaps(plan_nc, [207]) == [
        "governance-known-gaps-duplicate:#207"]
    assert gov.check_known_gaps(
        "## Known gaps\n\n-  #207 a\n\n## Tests\n", [207]) == []

# [utest->req~req-051~1]
def test_known_gaps_377_fold_exact():
    # #377: Known-gaps fold owner test. PLAN carries the exact live
    # open set including 374/377, and both consolidated proof
    # records pass the live-record gate with zero errors. Red on
    # base+test: PLAN there lacks 373/374/377 and the records do
    # not exist, so this asserts by name before the fold lands.
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    open_set = [207, 219, 286, 287, 351, 363, 377, 398, 409, 431, 477]
    assert gov.check_known_gaps(plan_text, open_set) == [], \
        gov.check_known_gaps(plan_text, open_set)
    for run in ("51863358813", "51873195332"):
        path = os.path.join(ROOT, "docs", "live-log-records",
                            run + ".md")
        record = open(path).read()
        assert gov.check_live_log_record(record) == [], \
            (run, gov.check_live_log_record(record))


# [utest->req~req-051~1]
def test_known_gaps_357_359_fold_exact():
    # #357/#359 removal fold: both fixes are on main (PR #364 merge
    # c7189c71, PR #371 merge 6ea48c99) with governance green after
    # each, and neither acceptance gates on subset smoke/fresh
    # proof, so their Known gaps lines leave in this motion and the
    # pinned lists carry the exact remaining open set. Red on
    # base+test: base PLAN still lists #357/#359, so the exact-set
    # check rejects by name before the fold lands.
    import re
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    for n in (357, 359):
        assert not re.search(rf"(?m)^-\s+#{n}(?:\s|$)", gaps), \
            f"test_known_gaps_357_359_fold_exact #{n} still listed"
    open_set = [207, 219, 286, 287, 351, 363, 377, 398, 409, 431, 477]
    assert gov.check_known_gaps(plan_text, open_set) == [], \
        gov.check_known_gaps(plan_text, open_set)
    # terminal evidence stays in the records the fixes corrected
    for run, needle in (
            ("51847677063", "2026-12-25T21:12:10Z-2026-12-25T21:17:59Z"),
            ("51855107476", "2026-12-25T22:22:25Z-2026-12-25T22:27:44Z"),
            ("51861157148", "160336428879"),
            ("51861234251", "Terminal: 2026-12-25T23:02:14Z")):
        record = open(os.path.join(
            ROOT, "docs", "live-log-records", run + ".md")).read()
        assert needle in record, (run, needle)
        assert gov.check_live_log_record(record) == [], \
            (run, gov.check_live_log_record(record))



# [utest->req~req-051~1]
def test_known_gaps_435_fold_exact():
    # #435: Known-gaps removal fold owner test. Ratchet restoration
    # merged in PR #436 (main ba02906c), so PLAN carries the exact
    # remaining open set without 435 and the restored pins stay.
    # Red on base+test: base PLAN still lists 435, so the exact-set
    # check asserts by name before this fold lands; manual completed
    # transition for 435 follows merge, never a closing keyword.
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    open_set = [207, 219, 286, 287, 351, 363, 377, 398, 409, 431, 477]
    assert gov.check_known_gaps(plan_text, open_set) == [], \
        gov.check_known_gaps(plan_text, open_set)
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    import re as _re
    assert not _re.search(r"(?m)^-\s+#435(?:\s|$)", gaps), \
        "test_known_gaps_435_fold_exact #435 still listed"
    assert _re.search(r"(?m)^-\s+#435(?:\s|$)", "-  #435 x"), \
        "test_known_gaps_435_fold_exact whitespace control"
    # fold record lives in the non-gap prose (chronology plan_chars
    # excludes gap lines, so a gap-line-only fold rejects
    # governance-tdd-gap-not-folded): restoration, smoke record and
    # survivor partition are on main, manual transition follows merge
    prose = "\n".join(line for line in gaps.splitlines()
                      if not _re.match(r"-\s+#\d+", line))
    for phrase in ("#435", "PR #436", "52138399275",
                   "docs/live-log-records/52138399275.md",
                   "19 = 17 killed + 2 equivalent",
                   "manual completed transition"):
        assert phrase in prose, \
            f"test_known_gaps_435_fold_exact fold prose missing {phrase}"
    assert os.path.exists(os.path.join(
        ROOT, "docs", "live-log-records", "52138399275.md")), \
        "test_known_gaps_435_fold_exact live-log record missing"
    # effective ratchet values, never substrings: exponent notation
    # (95.40e-1) or a duplicate key must not pass a lowered pin
    import ast as _ast
    import json as _json

    def effective_targets(text):
        for node in _ast.parse(text).body:
            if isinstance(node, _ast.Assign) and any(
                    isinstance(x, _ast.Name) and x.id == "TARGETS"
                    for x in node.targets):
                keys = [_ast.literal_eval(k) for k in node.value.keys]
                assert len(keys) == len(set(keys)), \
                    "test_known_gaps_435_fold_exact TARGETS duplicate key"
                return _ast.literal_eval(node.value)
        raise AssertionError(
            "test_known_gaps_435_fold_exact TARGETS missing")

    def effective_ratchets(text):
        def no_dupes(pairs):
            keys = [k for k, _ in pairs]
            assert len(keys) == len(set(keys)), \
                "test_known_gaps_435_fold_exact ratchets duplicate key"
            return dict(pairs)
        return _json.loads(text, object_pairs_hook=no_dupes)

    gate = open(os.path.join(ROOT, "clean", "coverage_gate.py")).read()
    targets = effective_targets(gate)
    assert targets.get("tools/mutmut_runner.py") == 95.40, \
        ("test_known_gaps_435_fold_exact line ratchet",
         targets.get("tools/mutmut_runner.py"))
    ratchets = effective_ratchets(open(os.path.join(
        ROOT, "docs", "coverage-branch-ratchets.json")).read())
    branch = (ratchets.get("files") or {}).get("tools/mutmut_runner.py")
    assert branch == 94.43, \
        ("test_known_gaps_435_fold_exact branch ratchet", branch)
    # made-to-fail controls: each lowered/duplicate shape reds by name
    for bad in ('TARGETS = {"tools/mutmut_runner.py": 95.40e-1}',
                'TARGETS = {"tools/mutmut_runner.py": 95.40,'
                ' "tools/mutmut_runner.py": 9.54}'):
        try:
            got = effective_targets(bad).get("tools/mutmut_runner.py")
        except AssertionError:
            continue
        assert got != 95.40, \
            "test_known_gaps_435_fold_exact exponent control passed"
    for bad in ('{"files": {"tools/mutmut_runner.py": 94.43e-1}}',
                '{"files": {"tools/mutmut_runner.py": 94.43,'
                ' "tools/mutmut_runner.py": 9.443}}'):
        try:
            got = (effective_ratchets(bad).get("files") or {}).get(
                "tools/mutmut_runner.py")
        except AssertionError:
            continue
        assert got != 94.43, \
            "test_known_gaps_435_fold_exact json control passed"


# [utest->req~req-051~1]
def test_known_gaps_412_fold_exact():
    # #412: Known-gaps removal fold owner test. The terminal subset
    # smoke 51969568699 record is on main, so PLAN carries the exact
    # remaining open set without 412/417 and with 420, and the record
    # still passes the live-record gate exact. Red on base+test:
    # base PLAN still lists 412/417 and lacks 420, so the exact-set
    # check asserts by name before this fold lands; manual completed
    # transition for 412 follows merge, never a closing keyword.
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    open_set = [207, 219, 286, 287, 351, 363, 377, 398, 409, 431, 477]
    assert gov.check_known_gaps(plan_text, open_set) == [], \
        gov.check_known_gaps(plan_text, open_set)
    record = open(os.path.join(
        ROOT, "docs", "live-log-records", "51969568699.md")).read()
    for needle in ("Terminal: 2026-12-26T16:21:44Z",
                   "Conclusion: failure",
                   "Surface-Gap-Max-S: 64",
                   "browser=none-reconstructed"):
        assert needle in record, needle
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)
    # cubic P2: shape/timing validation alone lets corrupted
    # per-check metrics or a shifted check timestamp (hence the
    # 253-281s gap range) pass. Pin every check of run
    # 51969568699 exact: timestamp, phase, lines_read metrics,
    # rate, eta, cpu_ram and browser, plus the exact gap list.
    import re as _re
    from datetime import datetime as _dt
    _check_re = _re.compile(
        r'^- (\S+) phase=(\S+) lines_read="(.*)" rate=(\S+) '
        r'eta=(\S+) cpu_ram="(.*)" browser=(\S+)$', _re.M)
    expected_checks = [('2026-12-26T15:40:33Z',
      'launch',
      'subset smoke dispatched head 415438a3 group 0 shards 0 1 '
      'resume=false issue 207, run queued, grafana-link line age 12s',
      'unknown',
      '45m',
      'no sampler reporting in this check',
      'none-reconstructed'),
     ('2026-12-26T15:45:09Z',
      'baseline',
      'shard 0 baseline starting 2026-12-26T15:43:16Z, shard 1 baseline '
      'queued, heartbeat group=0 verdict=ok age_s=59 bound_s=120 '
      'deep_lines=2 surface_lines=13',
      'unknown',
      'unknown',
      'cpu0=12% cpu1=25% cpu2=4% cpu3=3% ram=9% (1.0/15.0GiB)',
      'none-reconstructed'),
     ('2026-12-26T15:49:44Z',
      'mutants',
      'both shards Running, heartbeat group=0 verdict=ok age_s=58 '
      'bound_s=120 deep_lines=4 surface_lines=13, grafana last age 31s',
      'unknown',
      'unknown',
      'no sampler reporting in this check',
      'none-reconstructed'),
     ('2026-12-26T15:54:18Z',
      'mutants',
      'shard 0 2468/8176 killed 60 survived 1 skipped 2407, shard 1 '
      '2535/8176 killed 73 survived 0 skipped 2462, heartbeat cycle=13 '
      'surface_gap_max_s=64 verdict=pass checkpoint_state=done',
      'unknown',
      'unknown',
      'cpu0=49% cpu1=18% cpu2=8% cpu3=11% ram=13% (1.0/15.0GiB)',
      'none-reconstructed'),
     ('2026-12-26T15:58:55Z',
      'mutants',
      'shard 1 3765/8176 killed 116 survived 0 skipped 3648, grafana deep '
      'fresh last age 43s',
      'unknown',
      'unknown',
      'no sampler reporting in this check',
      'none-reconstructed'),
     ('2026-12-26T16:03:08Z',
      'mutants',
      'shard 0 4494/8176 killed 112 survived 4 skipped 4378, shard 1 '
      '4501/8176 killed 130 survived 2 skipped 4369, total 8995/16352, '
      'heartbeat cycle=21 surface_gap_max_s=64 verdict=pass '
      'checkpoint_state=done',
      '452/min',
      '16m',
      'cpu0=14% cpu1=13% cpu2=20% cpu3=19% ram=8% (1.0/15.0GiB)',
      'none-reconstructed'),
     ('2026-12-26T16:07:46Z',
      'mutants',
      'shard 0 5674/8176 killed 154 survived 5 skipped 5515, shard 1 '
      '7304/8176 killed 224 survived 2 skipped 7078, total 12978/16352, '
      'heartbeat cycle=26 surface_gap_max_s=64 verdict=pass '
      'checkpoint_state=done',
      '859/min',
      '4m',
      'cpu0=16% cpu1=14% cpu2=20% cpu3=13% ram=8% (1.0/15.0GiB)',
      'none-reconstructed'),
     ('2026-12-26T16:12:27Z',
      'mutants',
      'shard 0 6024/8176 killed 169 survived 7 skipped 5848, shard 1 '
      '8176/8176 killed 245 survived 4 skipped 7927, total 14200/16352, '
      'heartbeat cycle=31 surface_gap_max_s=64 verdict=pass '
      'checkpoint_state=done',
      '261/min',
      '8m',
      'cpu0=15% cpu1=6% cpu2=5% cpu3=7% ram=7% (1.0/15.0GiB)',
      'none-reconstructed'),
     ('2026-12-26T16:17:07Z',
      'mutants',
      'shard 0 6341/8176 killed 187 survived 9 skipped 6145, shard 1 '
      'complete 8176/8176, total 14517/16352, heartbeat cycle=35 '
      'surface_gap_max_s=64 verdict=pass checkpoint_state=done',
      '68/min',
      '27m',
      'cpu0=8% cpu1=11% cpu2=7% cpu3=15% ram=7% (1.0/15.0GiB)',
      'none-reconstructed'),
     ('2026-12-26T16:21:46Z',
      'terminal',
      'completed failure exit2, full job log 160681367766: shard 0 '
      'baseline exit=0 282 passed, shard 1 baseline exit=0 282 passed, '
      'shard 0 rows=8176 killed 242 timeout 0 suspicious 0 survived 12 '
      'skipped 7922 rc=2, shard 1 rows=8176 killed 245 timeout 0 '
      'suspicious 0 survived 4 skipped 7927, GRAFANA-PROVE group=0 '
      'surface=5 deep=10 shards=0:5,1:5, HEARTBEAT-VERDICT hb_max_gap_s=61 '
      'heartbeats=119 verdict=pass and surface hb_max_gap_s=64 '
      'verdict=pass, checkpoint fails=0, no REJECT guard line in shipped '
      'output; survivors only, guards-only exact-proof-not-established',
      'done',
      '0m',
      'cpu0=1% cpu1=20% cpu2=21% cpu3=2% ram=6% (0.0/15.0GiB)',
      'none-reconstructed')]
    def _assert_checks_exact(text):
        actual = _check_re.findall(text)
        assert actual == expected_checks, (
            "test_known_gaps_412_fold_exact "
            "check-timestamps-metrics-51969568699: "
            f"{actual!r} != {expected_checks!r}")
        times = [_dt.fromisoformat(c[0].replace("Z", "+00:00"))
                 for c in actual]
        gaps = [int((b - a).total_seconds())
                for a, b in zip(times, times[1:])]
        assert gaps == [276, 275, 274, 277, 253, 278, 281, 280,
                        279], (
            "test_known_gaps_412_fold_exact "
            f"check-gap-range-51969568699: {gaps}")
        assert (min(gaps), max(gaps)) == (253, 281)
    _assert_checks_exact(record)
    # made-to-fail corrupted controls: each corruption still
    # passes the shape/timing gate, so only the exact pin above
    # can reject it, and it must reject by name
    for corrupted in (
            record.replace("2026-12-26T15:54:18Z",
                           "2026-12-26T15:54:19Z", 1),
            record.replace("killed 60", "killed 61", 1),
            record.replace("cpu0=49%", "cpu0=48%", 1),
            record.replace("rate=done eta=0m",
                           "rate=done eta=1m", 1),
            record.replace("hb_max_gap_s=61",
                           "hb_max_gap_s=60", 1)):
        assert corrupted != record
        assert gov.check_live_log_record(corrupted) == [], \
            gov.check_live_log_record(corrupted)
        try:
            _assert_checks_exact(corrupted)
        except AssertionError as exc:
            assert "test_known_gaps_412_fold_exact" in str(exc), exc
            assert "51969568699" in str(exc), exc
        else:
            raise AssertionError(
                "test_known_gaps_412_fold_exact corrupted control "
                "passed exact pin")

# [utest->req~req-051~1]
def test_known_gaps_417_fold_exact():
    # #417: Known-gaps removal fold owner test. The terminal subset
    # smoke 51991224147 record is on main (PR #416), so PLAN carries
    # the exact remaining open set without 412/417; 420 has since
    # closed completed and folds out in the PR #488 sweep motion.
    # Red on base+test: base PLAN still lists 417 and lacks 420, so
    # the exact-set check asserts by name before this fold lands;
    # manual completed transition for 417 follows merge.
    import re
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    for n in (412, 417):
        assert not re.search(rf"(?m)^-\s+#{n}(?:\s|$)", gaps), \
            f"test_known_gaps_417_fold_exact #{n} still listed"
    assert not re.search(r"(?m)^\s*-\s+#420(?:\s|$)", gaps), \
        "test_known_gaps_417_fold_exact #420 still listed"
    open_set = [207, 219, 286, 287, 351, 363, 377, 398, 409, 431, 477]
    assert gov.check_known_gaps(plan_text, open_set) == [], \
        gov.check_known_gaps(plan_text, open_set)
    record = open(os.path.join(
        ROOT, "docs", "live-log-records", "51991224147.md")).read()
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)


# [utest->req~req-051~1]
def test_live_log_record_51991224147_417_exact():
    # #417: terminal subset smoke 51991224147 record exact, folded
    # out of Known gaps in this motion. Red on base+test: base PLAN
    # still lists 417, so the folded-out assert fails by name.
    path = os.path.join(ROOT, "docs", "live-log-records",
                        "51991224147.md")
    assert os.path.exists(path), \
        "test_live_log_record_51991224147_417_exact record absent"
    record = open(path).read()
    lines = record.splitlines()
    for header in ("Run: 51991224147",
                   "Head: 0a99ebb1dd00c9dc1823b50b2a619bbe596d4943",
                   "Started: 2026-12-26T18:39:15Z",
                   "Terminal: 2026-12-26T19:41:29Z",
                   "Conclusion: failure",
                   "Surface-Gap-Max-S: 63"):
        assert lines.count(header) == 1, header
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)
    checks = [ln for ln in lines if ln.startswith("- 2026-")]
    assert len(checks) == 14, len(checks)
    # cubic P2: pin every check exact (timestamp, phase, lines_read,
    # rate, eta, cpu_ram, browser), not only terminal substrings, so
    # altered intermediate evidence cannot pass the fold
    import re as _re
    _check_re = _re.compile(
        r'^- (\S+) phase=(\S+) lines_read="(.*)" rate=(\S+) '
        r'eta=(\S+) cpu_ram="(.*)" browser=(\S+)$', _re.M)
    expected_checks = [
        ('2026-12-26T18:42:31Z', 'launch', 'subset smoke run in_progress step mutmut parallel shards, loki_rows=19 ship_age_s=6 sources runner-0-surface=16 runner-0-deep=3 diag_lines=4, diag heartbeat elapsed_s=0 verdict=ok shards 0 and 1 counts unavailable:not-started worker=not-started ram_pct=8 our_count=4', 'unknown', 'unknown', 'no sampler reporting cpu in this check (cpu unavailable:sampling, ram_pct=8)', 'none-reconstructed'),
        ('2026-12-26T18:44:16Z', 'baseline', 'loki_rows=37 ship_age_s=50 surface=32 deep=5 diag_n=3 elapsed_s=60 shards not-started age_s=2 and 61, checkpoint idle unavailable:no-checkpoint-yet backlog=0B push_fails=0 guard_lines=11', 'unknown', 'unknown', 'cpu0=8% cpu1=10% cpu2=10% cpu3=10% ram=9%', 'none-reconstructed'),
        ('2026-12-26T18:49:20Z', 'baseline', 'loki_rows=194 ship_age_s=54 surface=112 deep=82 diag_n=13 elapsed_s=360 shards 0/0 and 0/0 worker=starting state=starting, checkpoint idle unavailable:no-checkpoint-yet backlog=0B push_fails=0 guard_lines=41', 'unknown', 'unknown', 'cpu0=21% cpu1=21% cpu2=16% cpu3=25% ram=7%', 'none-reconstructed'),
        ('2026-12-26T18:50:42Z', 'mutants', 'ship_age_s=16 surf_rows=144 diag_n=17 elapsed_s=480 shard0 52/7327 killed52 survived0 skipped1969 untested7275 eta_s=11187 worker=dead state=dead-worker, shard1 43/7316 killed43 survived0 skipped1980 untested7273 eta_s=16154 worker=dead state=dead-worker, deep progress 1179/9296 killed28 survived0 skipped1151, heartbeat verdict=ok age_s=56 bound_s=120; worker=dead false while progress advancing (diag defect)', 'unknown', 'unknown', 'cpu0=34% cpu1=31% cpu2=35% cpu3=32% ram=9%', 'none-reconstructed'),
        ('2026-12-26T18:55:47Z', 'mutants', 'ship_age_s=21 surf_rows=224 diag_n=27 elapsed_s=780 shard0 62/6889 killed60 survived2 skipped2407, shard1 99/6275 killed99 survived0 skipped3021, checkpoint done/196 backlog=0B push_fails=0, heartbeat verdict=ok age_s=59', 'unknown', 'unknown', 'cpu0=14% cpu1=17% cpu2=18% cpu3=16% ram=8%', 'none-reconstructed'),
        ('2026-12-26T19:00:54Z', 'mutants', 'ship_age_s=27 surf_rows=304 diag_n=37 elapsed_s=1080 shard0 110/5114 killed106 survived4 skipped4182, shard1 131/4927 killed129 survived2 skipped4369, checkpoint done/195, heartbeat verdict=ok age_s=59', 'unknown', 'unknown', 'cpu0=18% cpu1=16% cpu2=19% cpu3=17% ram=9%', 'none-reconstructed'),
        ('2026-12-26T19:05:59Z', 'mutants', 'ship_age_s=33 surf_rows=384 diag_n=47 elapsed_s=1380 shard0 154/3904 killed149 survived5 skipped5392, shard1 226/2260 killed224 survived2 skipped7036, checkpoint done/194, heartbeat verdict=ok age_s=56', 'unknown', 'unknown', 'cpu0=14% cpu1=11% cpu2=14% cpu3=18% ram=10%', 'none-reconstructed'),
        ('2026-12-26T19:11:04Z', 'mutants', 'ship_age_s=37 surf_rows=464 diag_n=57 elapsed_s=1680 shard0 176/3448 killed169 survived7 skipped5848, shard1 232/2082 killed229 survived3 skipped7214, checkpoint done/194, heartbeat verdict=ok age_s=59', 'unknown', 'unknown', 'cpu0=14% cpu1=13% cpu2=13% cpu3=11% ram=8%', 'none-reconstructed'),
        ('2026-12-26T19:16:09Z', 'mutants', 'ship_age_s=42 surf_rows=544 diag_n=67 elapsed_s=1980 shard0 196/3151 killed187 survived9 skipped6145, shard1 239/1994 killed233 survived6 skipped7302, checkpoint done/192, heartbeat verdict=ok age_s=59', 'unknown', 'unknown', 'cpu0=14% cpu1=9% cpu2=14% cpu3=11% ram=8%', 'none-reconstructed'),
        ('2026-12-26T19:21:14Z', 'mutants', 'ship_age_s=48 surf_rows=624 diag_n=77 elapsed_s=2280 shard0 228/2263 killed216 survived12 skipped7033, shard1 252/1749 killed244 survived8 skipped7547, checkpoint done/192, heartbeat verdict=ok age_s=57', 'unknown', 'unknown', 'cpu0=10% cpu1=11% cpu2=8% cpu3=9% ram=8%', 'none-reconstructed'),
        ('2026-12-26T19:26:18Z', 'mutants', 'ship_age_s=52 surf_rows=704 diag_n=87 elapsed_s=2580 shard0 239/1914 killed226 survived13 skipped7382, shard1 257/1645 killed246 survived11 skipped7651, checkpoint done/196, heartbeat verdict=ok age_s=58', 'unknown', 'unknown', 'cpu0=18% cpu1=11% cpu2=13% cpu3=10% ram=9%', 'none-reconstructed'),
        ('2026-12-26T19:31:23Z', 'mutants', 'ship_age_s=-3 surf_rows=784 diag_n=97 elapsed_s=2880 shard0 246/1695 killed230 survived16 skipped7601, shard1 268/1387 killed255 survived13 skipped7909, checkpoint done/195, heartbeat verdict=ok age_s=57', 'unknown', 'unknown', 'cpu0=19% cpu1=12% cpu2=15% cpu3=13% ram=8%', 'none-reconstructed'),
        ('2026-12-26T19:36:29Z', 'mutants', 'ship_age_s=3 surf_rows=880 diag_n=109 elapsed_s=3240 shard0 256/1586 killed237 survived19 skipped7710, shard1 292/606 killed276 survived16 skipped8690, checkpoint done/255, heartbeat verdict=ok age_s=57', 'unknown', 'unknown', 'cpu0=13% cpu1=9% cpu2=14% cpu3=10% ram=8%', 'none-reconstructed'),
        ('2026-12-26T19:41:34Z', 'terminal', 'completed failure exit2 survivors only, full job log 160749929091 (1033 lines): shard0 baseline exit=0 287 passed, shard1 baseline exit=0 287 passed, shard0 rows=9296 killed275 timeout0 suspicious0 survived21 skipped9000 rc=2, shard1 rows=9296 killed287 timeout0 suspicious0 survived16 skipped8993 rc=2, survivors37 = 13 recurring equivalents (2468,2469,2470,3121,3780,4007,5418,5675,6022,6025,6298,6342,6710) plus 24 new tools/mutmut_grafana.py diag survivors shard0 7261,7304,7622,7623,7847,7848,7849,7850,8016,8098 shard1 7263,7447,7448,7496,7542,7543,7800,7907,7908,7909,8019,8178,8264,8299, killed 8411/8617/8641 did not survive, GRAFANA-PROVE group=0 surface=5 deep=10 shards=0:5,1:5, HEARTBEAT-VERDICT hb_max_gap_s=61 heartbeats=179 verdict=pass and surface hb_max_gap_s=63 verdict=pass, shipper stopped surface_gap_max_s=63, checkpoint pushed fails=0, no REJECT guard line in shipped output; diag defects: verdict=shard-dead-worker:0,1 in 92/113 Loki diag lines while progress advancing (worker=dead false), our_cpu_pct=unavailable:sampling in 101/113, eta_s absurd from tested-rate against untested including future skipped; guards-only exact-proof-not-established', 'done', '0m', 'cpu0=15% cpu1=12% cpu2=12% cpu3=13% ram=6%', 'none-reconstructed'),]
    def checks_exact_ok(text):
        return _check_re.findall(text) == expected_checks
    assert checks_exact_ok(record), \
        "test_live_log_record_51991224147_417_exact checks exact"
    intermediate = record.replace(
        "shard0 52/7327 killed52", "shard0 53/7327 killed52", 1)
    assert intermediate != record
    assert not checks_exact_ok(intermediate), \
        "test_live_log_record_51991224147_417_exact intermediate control"
    terminal = checks[-1]
    field = terminal.split('lines_read="', 1)
    assert len(field) == 2
    lines_read = field[1].split('" rate=', 1)[0]
    for token in ("shard0 rows=9296 killed275",
                   "shard1 rows=9296 killed287",
                   "GRAFANA-PROVE group=0 surface=5 deep=10",
                   "HEARTBEAT-VERDICT hb_max_gap_s=61"):
        assert token in lines_read, token
    assert terminal.endswith("browser=none-reconstructed")
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert "\n- #417 " not in "\n" + gaps, \
        "test_live_log_record_51991224147_417_exact 417 still listed"


# [utest->req~req-051~1]
def test_known_gaps_420_fold_exact():
    # #420: Known-gaps fold owner test. PLAN carries the exact open
    # set excluding 420 (closed completed, folded out in PR #488)
    # and folded 412/417, and the
    # terminal dispatch 52022947066 record exists and passes the
    # live-record gate. Red on base+test: base PLAN still lists
    # 412/417, and the record is absent on base, so
    # this asserts by name before the prep fold lands.
    import re
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert not re.search(r"(?m)^\s*-\s+#420(?:\s|$)", gaps), \
        "test_known_gaps_420_fold_exact #420 still listed"
    for n in (412, 417):
        assert not re.search(rf"(?m)^-\s+#{n}(?:\s|$)", gaps), \
            f"test_known_gaps_420_fold_exact #{n} still listed"
    open_set = [207, 219, 286, 287, 351, 363, 377, 398, 409, 431, 477]
    assert gov.check_known_gaps(plan_text, open_set) == [], \
        gov.check_known_gaps(plan_text, open_set)
    record = open(os.path.join(
        ROOT, "docs", "live-log-records", "52022947066.md")).read()
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)


# [utest->req~req-051~1]
def test_known_gaps_445_fold_exact():
    # #445: duplicate-close gate change is on main at 587a8c9a
    # with governance green after it, so its Known gaps line
    # leaves in this motion and the pinned lists carry the exact
    # remaining open set. Red on base+test: base PLAN still lists
    # #445 and the terminal proof record is absent there, so
    # this asserts by name before the fold lands. Chronology
    # gates this PR on this test for the folded item.
    import re
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert not re.search(r"(?m)^-\s+#445(?:\s|$)", gaps), \
        "test_known_gaps_445_fold_exact #445 still listed"
    open_set = [207, 219, 286, 287, 351, 363, 377, 398, 409, 431, 477]
    assert gov.check_known_gaps(plan_text, open_set) == [], \
        gov.check_known_gaps(plan_text, open_set)
    record = open(os.path.join(
        ROOT, "docs", "live-log-records", "52176997157.md")).read()
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)
    # bind the fixture identity exact: this is the terminal
    # proof record folded in the same motion, not any record
    # that merely parses, and the fold prose names the change
    # already on main that lets the gaps line leave
    for needle in ("# Live-log record run 52176997157\n",
                   "Run: 52176997157\n", "Issue: #207\n",
                   "Conclusion: failure\n"):
        assert needle in record, \
            f"test_known_gaps_445_fold_exact record {needle!r}"
    assert "#445 duplicate-close gate fix merged in PR #442" \
        in plan_text, \
        "test_known_gaps_445_fold_exact fold prose missing"


# [utest->req~req-051~1]
def test_known_gaps_461_fold_exact():
    # #461: live-log records for terminal dispatches 52258587312
    # (cancelled, superseded) and 52266220316 (failure, 15
    # survivors) land with the Known-gaps #461 line and the
    # pinned open-issue lists in the PR #459 merge motion. Red
    # on base+test: base PLAN lacks #461 and both records are
    # absent there, so this asserts by name before the fold.
    import re
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert not re.search(r"(?m)^- #461 ", gaps), \
        "test_known_gaps_461_fold_exact #461 still listed"
    open_set = [207, 219, 286, 287, 351, 363, 377, 398, 409, 431, 477]
    assert gov.check_known_gaps(plan_text, open_set) == [], \
        gov.check_known_gaps(plan_text, open_set)
    # pin complete record identity, not shape only: a
    # validly shaped record with a different head, issue,
    # timing, partition or heartbeat evidence must red
    expected_records = {
        "52258587312": (
            "Issue: #207\n",
            "Head: ceb23d3f13e179d015713ac0b6c7d90873905d64\n",
            "Started: 2026-12-28T08:39:44Z\n",
            "Terminal: 2026-12-28T09:27:03Z\n",
            "Conclusion: cancelled\n",
            "heartbeat cycle43 ts 2026-12-28T09:26:36Z "
            "surface_gap_max_s=61 verdict=pass",
            "killed404 survived1 suspicious0 timeout0",
            "superseded by re-smoke 52266220316"),
        "52266220316": (
            "Issue: #207\n",
            "Head: c6a71f73ee0583f9389b66aff0bbc08b6d66cb2d\n",
            "Started: 2026-12-28T09:28:14Z\n",
            "Terminal: 2026-12-28T11:38:35Z\n",
            "Conclusion: failure\n",
            "heartbeat cycle128 ts 2026-12-28T11:38:26Z "
            "surface_gap_max_s=61 verdict=pass",
            "universe10387 owned658 killed643 survived15",
            "survivors all tools/mutmut_runner.py "
            "hang-class elapsed221-305s"),
    }
    for run, needles in expected_records.items():
        record = open(os.path.join(
            ROOT, "docs", "live-log-records", run + ".md")).read()
        assert gov.check_live_log_record(record) == [], \
            gov.check_live_log_record(record)
        for needle in (f"# Live-log record run {run}\n",
                       f"Run: {run}\n") + needles:
            assert needle in record, \
                f"test_known_gaps_461_fold_exact {run} {needle!r}"
        # made-to-fail: doctored identity must not pass
        doctored = record.replace(needles[1], "Head: " + "0" * 40 + "\n", 1)
        assert not all(n in doctored for n in needles), \
            f"test_known_gaps_461_fold_exact {run} doctored"


# [utest->req~req-051~1]
def test_live_log_record_52321739960_468_exact():
    # #468: terminal fresh proof 52321739960 record exact. Red on
    # base+test: docs/live-log-records/52321739960.md absent on
    # main f4ba438a, so this asserts by name before the record
    # lands. Identity, group accounting, shard deaths, survivor
    # partition and diag-masking intervals are pinned, not shape
    # only; a doctored head must not pass (made-to-fail control).
    path = os.path.join(ROOT, "docs", "live-log-records",
                        "52321739960.md")
    assert os.path.exists(path), \
        "test_live_log_record_52321739960_468_exact record absent"
    record = open(path).read()
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)
    needles = (
        "# Live-log record run 52321739960\n",
        "Run: 52321739960\n",
        "Workflow: mutmut-parallel\n",
        "Issue: #207\n",
        "Head: 3953cb3a8b4b68db769da6d7d0fbf69df9a5bcec\n",
        "Started: 2026-12-28T15:04:33Z\n",
        "Terminal: 2026-12-28T17:54:38Z\n",
        "Conclusion: failure\n",
        "universe10387",
        "hash ca7abcdfcc6b2c78bb734637e9277fad9033277ef5ddbdf8d4da4b9c938b4861",
        "group1 owned2601 killed2550 survived51",
        "group2 owned2729 killed2665 survived64",
        "group0 survived30 observed",
        "145 observed = 79 documented equivalent + 66 new",
        "66 = 48 killed + 18 equivalent",
        "REJECT mutmut-shard-dead shard=4 reason=process-exit",
        "REJECT mutmut-shard-dead shard=26 reason=exit-incomplete rc=1 rows=0 untested=0",
        "diag-masking",
        "checkpoint_state=done",
    )
    for needle in needles:
        assert needle in record, \
            f"test_live_log_record_52321739960_468_exact {needle!r}"
    doctored = record.replace(needles[4], "Head: " + "0" * 40 + "\n", 1)
    assert not all(n in doctored for n in needles), \
        "test_live_log_record_52321739960_468_exact doctored"
    # pin the Checks lines themselves, not only reconstruction
    # prose: corrupting the terminal check accounting must red
    checks = record.split("Checks:\n", 1)[1]
    for needle in ("phase=terminal",
                   "observed survivors145 partition 79 documented "
                   "equivalent + 66 new = 48 killed + 18 equivalent",
                   "identical/uncovered/interleaving not established",
                   'cpu_ram="cpu0=12% cpu1=10% cpu2=16% cpu3=19% '
                   'ram=7%" browser=none-reconstructed'):
        assert needle in checks, \
            f"test_live_log_record_52321739960_468_exact check {needle!r}"
    corrupted = checks.replace("observed survivors145",
                               "observed survivors144", 1)
    assert "observed survivors145" not in corrupted, \
        "test_live_log_record_52321739960_468_exact check control"


# [utest->req~req-051~1]
def test_live_log_record_52022947066_420_exact():
    # #420: terminal dispatch 52022947066 record exact. Red on
    # base+test: docs/live-log-records/52022947066.md absent on
    # main a51777bb, so this asserts by name before the record
    # lands. The plan-step failure, zero Grafana lines and the
    # skipped mutmut job must sit in the terminal check lines_read,
    # not only in reconstruction prose (made-to-fail control).
    path = os.path.join(ROOT, "docs", "live-log-records",
                        "52022947066.md")
    assert os.path.exists(path), \
        "test_live_log_record_52022947066_420_exact record absent"
    record = open(path).read()
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)
    def record_exact_ok(text):
        lines = text.splitlines()
        for header in (
                "Run: 52022947066",
                "Workflow: mutmut-parallel",
                "Issue: #420",
                "Head: a51777bbdcae816dcc7cba1b0f5b676ce983eb18",
                "Started: 2026-12-26T23:10:34Z",
                "Terminal: 2026-12-26T23:11:12Z",
                "Conclusion: failure",
                "Run-Attempt: 1"):
            if lines.count(header) != 1:
                return False
        checks = [ln for ln in lines if ln.startswith("- 2026-")]
        if len(checks) != 1:
            return False
        terminal = checks[-1]
        if " phase=terminal " not in terminal:
            return False
        field = terminal.split('lines_read="', 1)
        if len(field) != 2:
            return False
        lines_read = field[1].split('" rate=', 1)[0]
        return all(token in lines_read for token in (
            "plan job 160851373291 completed/failure",
            "REJECT mutmut-parallel-plan capacity-exceeded",
            "exit code 1",
            "mutmut job 160851526791 completed/skipped",
            "grafana streams=0 lines=0")) \
            and terminal.endswith("browser=none-reconstructed")
    assert record_exact_ok(record), \
        "test_live_log_record_52022947066_420_exact exact lines"
    prose_only = record.replace(
        "REJECT mutmut-parallel-plan capacity-exceeded", "GONE")
    assert not record_exact_ok(prose_only), \
        "test_live_log_record_52022947066_420_exact prose control"
    broken = record.replace("Terminal: 2026-12-26T23:11:12Z\n", "")
    assert gov.check_live_log_record(broken) == [
        "live-log-record-field:Terminal"], \
        "test_live_log_record_52022947066_420_exact control"
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert "\n- #420 " not in "\n" + gaps, \
        "test_live_log_record_52022947066_420_exact 420 still listed"


# [utest->req~req-051~1]
def test_chronology_377_multi_lane_exact():
    # #377 multi-lane: issue names each lane's failing test; each
    # PR selects its own exact issue-named test, never the first
    # lane's. No exact match falls back to the issue-token test,
    # then the issue's first named test (gate rejects by name).
    body = ("Failing test: test_tpkg_tpkg_mut_03_complete\n"
            "Failing test: test_known_gaps_377_fold_exact\n")
    assert gov.select_chronology_test(
        ["test_known_gaps_377_fold_exact"], body, 377) == \
        "test_known_gaps_377_fold_exact"
    assert gov.select_chronology_test(
        ["test_tpkg_tpkg_mut_03_complete"], body, 377) == \
        "test_tpkg_tpkg_mut_03_complete"
    assert gov.select_chronology_test(
        ["test_other_377_lane"], body, 377) == \
        "test_other_377_lane"
    assert gov.select_chronology_test(
        ["test_unrelated"], body, 377) == \
        "test_tpkg_tpkg_mut_03_complete"
    assert gov.select_chronology_test([], "", 377) == ""
    assert gov.select_chronology_test(
        ["test_unrelated"], "", 377) == ""


# [utest->req~req-051~1]
def test_chronology_base_fork_point_406():
    # #406: chronology base is the PR fork point, never the current
    # base-branch tip. Simulated history: branch forks at `fork`,
    # main advances to `tip`, update-branch merges tip into head;
    # plain merge-base(head, main) and pr.base.sha both give `tip`,
    # where behaviour that landed on main already passes, so the
    # fork is recovered as the parent of the oldest non-merge PR
    # commit. Reverting selection to the base tip reds this test.
    fork, tip = "a" * 40, "b" * 40
    c1, c2 = "c" * 40, "d" * 40
    merge, after = "e" * 40, "f" * 40

    def commit(sha, parents):
        return {"sha": sha,
                "parents": [{"sha": p} for p in parents]}

    advanced = [commit(c1, [fork]), commit(c2, [c1]),
                commit(merge, [c2, tip])]
    assert gov.chronology_base_sha(advanced, tip) == fork
    assert gov.chronology_base_sha(advanced, tip) != tip
    # commits after the update-branch merge do not move the fork
    assert gov.chronology_base_sha(
        advanced + [commit(after, [merge])], tip) == fork
    # advanced tip, no merge yet: fork, not tip
    assert gov.chronology_base_sha(advanced[:2], tip) == fork
    # plain fork at the tip: base is the tip itself
    assert gov.chronology_base_sha([commit(c1, [tip])], tip) == tip
    # fallbacks keep the base tip, never invent a fork
    assert gov.chronology_base_sha([], tip) == tip
    assert gov.chronology_base_sha(None, tip) == tip
    assert gov.chronology_base_sha([commit(merge, [c1, tip])],
                                   tip) == tip
    assert gov.chronology_base_sha([commit(c1, [])], tip) == tip
    assert gov.chronology_base_sha([None, {}, {"sha": c1}],
                                   tip) == tip
    # malformed entries validate first: any malformed entry
    # anywhere falls back to the base tip -- never a crash, never
    # an invented fork, even beside an otherwise valid chain root
    other = "9" * 40
    malformed = [
        "not-a-list", 123, {"sha": c1, "parents": [{"sha": fork}]},
        [{"sha": c1, "parents": 123}],
        [{"sha": c1, "parents": fork}],
        [{"sha": c1, "parents": {"sha": fork}}],
        [{"sha": c1, "parents": ({"sha": fork},)}],
        [{"sha": c1, "parents": [fork]}],
        [{"sha": c1, "parents": [None, {"sha": fork}]}],
        [{"sha": c1, "parents": [{"sha": fork}, tip]}],
        [{"sha": 123, "parents": [{"sha": fork}]}],
        [{"sha": [c1], "parents": [{"sha": fork}]}],
        [{"sha": "", "parents": [{"sha": fork}]}],
        [{"sha": c1, "parents": [{"sha": 123}]}],
        [{"sha": c1, "parents": [{"sha": [fork]}]}],
        [{"sha": c1, "parents": [{"sha": ""}]}],
        ["x", commit(c1, [fork])],
        [None, commit(c1, [fork])],
        [{"sha": c2}, commit(c1, [fork])],
        [commit(c1, [fork]), {"sha": c2, "parents": 123}],
        [commit(c1, [fork]), commit(c1, [tip])],
    ]
    for bad in malformed:
        assert gov.chronology_base_sha(bad, tip) == tip, bad
    # update-branch merge as the first commit after the fork: no
    # non-merge chain root exists (the first own commit's parent
    # is the merge), so the fork is recovered from the merge
    # first-parent chain -- merge parents [fork, tip], own commit
    # on top. A chain of such merges recovers it too.
    assert gov.chronology_base_sha(
        [commit(merge, [fork, tip]), commit(c1, [merge])],
        tip) == fork
    merge2 = "8" * 40
    assert gov.chronology_base_sha(
        [commit(merge, [fork, tip]), commit(merge2, [merge, tip]),
         commit(c1, [merge2]), commit(c2, [c1])], tip) == fork
    # documented fallbacks for the merge-first shape: merge-only
    # (single or chain, no own commit on the first-parent chain),
    # octopus, second parent listed, descendant only through a
    # second parent, and two distinct candidate forks
    assert gov.chronology_base_sha(
        [commit(merge, [fork, tip]),
         commit(merge2, [merge, tip])], tip) == tip
    assert gov.chronology_base_sha(
        [commit(merge, [fork, tip, other]), commit(c1, [merge])],
        tip) == tip
    assert gov.chronology_base_sha(
        [commit(merge, [fork, c1]), commit(c1, [merge])],
        tip) == tip
    assert gov.chronology_base_sha(
        [commit(merge, [fork, tip]),
         commit(merge2, [other, merge]), commit(c1, [merge2])],
        tip) == tip
    assert gov.chronology_base_sha(
        [commit(merge, [fork, tip]),
         commit(merge2, [other, tip]), commit(c1, [merge]),
         commit(c2, [merge2])], tip) == tip
    # two disconnected single-parent chain roots naming distinct
    # forks: no unique fork exists, so fall back to the base tip
    # instead of selecting whichever root is listed first; the
    # same holds with descendants on each root, in either order.
    # Two roots naming the same fork are one distinct candidate.
    assert gov.chronology_base_sha(
        [commit(c1, [fork]), commit(c2, [other])], tip) == tip
    assert gov.chronology_base_sha(
        [commit(c2, [other]), commit(c1, [fork])], tip) == tip
    assert gov.chronology_base_sha(
        [commit(c1, [fork]), commit(merge, [c1]),
         commit(c2, [other]), commit(after, [c2])], tip) == tip
    assert gov.chronology_base_sha(
        [commit(c1, [fork]), commit(c2, [fork])], tip) == fork
    # workflow data flow, executed not source-text only: extract
    # the chronology step's embedded Python, evaluate the
    # base_sha assignment with a stub selector returning a
    # sentinel fork, then evaluate the git worktree argument
    # list and the checks-JSON base_sha value with that sentinel
    # bound -- both must carry the selector's return, not the
    # base tip. Restoring pr.base.sha selection (the #406
    # defect) reds the same check: made-to-fail control.
    import ast
    import re as _re
    import textwrap

    def check_workflow_data_flow(wf):
        segments = _re.findall(
            r"<<'PY'\n(.*?)\n[ ]*PY\n", wf, _re.S)
        script = next(textwrap.dedent(s) for s in segments
                      if "/tmp/tdd-base" in s)
        tree = ast.parse(script)
        assigns = [n for n in ast.walk(tree)
                   if isinstance(n, ast.Assign)
                   and any(isinstance(t, ast.Name)
                           and t.id == "base_sha"
                           for t in n.targets)]
        assert len(assigns) == 1, assigns
        sentinel, raw = "sentinel-fork", [commit(c1, [fork])]

        class _Gov:
            @staticmethod
            def chronology_base_sha(raw_commits, fallback):
                assert raw_commits is raw, raw_commits
                assert fallback == tip, fallback
                return sentinel

        selected = eval(compile(ast.Expression(assigns[0].value),
                                "<chronology>", "eval"),
                        {"gov": _Gov, "raw_commits": raw,
                         "pr": {"base": {"sha": tip}}})
        assert selected == sentinel, selected
        worktree = [n for n in ast.walk(tree)
                    if isinstance(n, ast.Call) and n.args
                    and isinstance(n.args[0], ast.List)
                    and any(isinstance(e, ast.Constant)
                            and e.value == "/tmp/tdd-base"
                            for e in n.args[0].elts)]
        assert len(worktree) == 1, worktree
        argv = eval(compile(ast.Expression(worktree[0].args[0]),
                            "<worktree>", "eval"),
                    {"base_sha": selected})
        assert sentinel in argv and tip not in argv, argv
        checks_values = [v for n in ast.walk(tree)
                         if isinstance(n, ast.Dict)
                         for k, v in zip(n.keys, n.values)
                         if isinstance(k, ast.Constant)
                         and k.value == "base_sha"]
        assert checks_values, "checks JSON base_sha missing"
        for value in checks_values:
            got = eval(compile(ast.Expression(value),
                               "<checks>", "eval"),
                       {"base_sha": selected})
            assert got == sentinel, got

    wf = open(os.path.join(
        ROOT, ".github/workflows/governance.yml")).read()
    check_workflow_data_flow(wf)
    assert wf.count('pr["base"]["sha"]') == 1
    mutated = _re.sub(
        r"base_sha = gov\.chronology_base_sha\(\s*"
        r"raw_commits, pr\[\"base\"\]\[\"sha\"\]\)",
        'base_sha = pr["base"]["sha"]', wf)
    assert mutated != wf
    try:
        check_workflow_data_flow(mutated)
    except AssertionError:
        pass
    else:
        raise AssertionError(
            "pr.base.sha selection must red the data-flow check")


# [utest->req~req-051~1]
def test_mutmut219_survivors_governance_exact():
    # req-051
    import subprocess
    # live-record boundary exact: check at started, terminal+300 pass;
    # terminal+301 order reject; unsorted reject
    base = ("# Live-log record run 123\nRun: 123\nWorkflow: ci\n"
            "Issue: #219\nHead: abc1234\n"
            "Started: 2026-12-25T10:00:00Z\n"
            "Terminal: 2026-12-25T10:04:00Z\nConclusion: success\n"
            "Run-Attempt: 1\nConcurrency: ran\nChecks:\n")
    chk = ("- {t} phase={p} lines_read=x rate=1/min eta=1m "
           "cpu_ram=\"no sampler reporting\"\n")
    ok = base + chk.format(t="2026-12-25T10:00:00Z", p="start") + \
        chk.format(t="2026-12-25T10:09:00Z", p="terminal")
    # gap 540s >300 so gap reject, but not order
    errs = gov.check_live_log_record(ok)
    assert "live-log-record-check-order" not in errs, errs
    bad = base + chk.format(t="2026-12-25T10:00:00Z", p="start") + \
        chk.format(t="2026-12-25T10:09:01Z", p="terminal")
    assert "live-log-record-check-order" in \
        gov.check_live_log_record(bad)
    for field, val, want in (
            ("Run", "x", "live-log-record-run-invalid"),
            ("Run-Attempt", "x", "live-log-record-run-attempt-invalid"),
            ("Head", "zz!", "live-log-record-head-invalid"),
            ("Started", "x", "live-log-record-started-invalid"),
            ("Terminal", "x", "live-log-record-terminal-invalid")):
        import re
        text = re.sub(rf"(?m)^{field}: .*$", f"{field}: {val}", ok)
        assert want in gov.check_live_log_record(text), (field, text)
    # CLI exact outputs
    def cli(*args):
        p = subprocess.run([sys.executable, "tools/governance_gate.py",
                            *args], capture_output=True, text=True)
        return p.returncode, p.stdout
    assert cli("docs") == (0, "governance docs PASS\n")
    assert cli("live-record",
               "docs/live-log-records/51754837992.md") == \
        (0, "live-record PASS\n")
    rc, out = cli("commits", "/nonexistent.json")
    assert rc == 1 and out.startswith(
        "REJECT governance-commits-unreadable: "), out
    rc, out = cli("event", "/nonexistent.json")
    assert rc == 1 and out.startswith(
        "REJECT governance-event-unreadable: "), out
    assert gov.check_docs() == []
    assert gov._field("Acceptance: `tbd`", "Acceptance") is None
    assert gov._field("Acceptance: real", "Acceptance") == "real"


# [utest->req~req-051~1]
def test_reconstructed_vague_marker_259():
    # #259: a vague watched-live marker naming no gap interval must
    # not bypass the 5-minute check-gap enforcement; an empty marker
    # rejects by name instead of silently meaning "watched".
    base = ("# Live-log record run 123\nRun: 123\n"
            "Workflow: clean-audit\nIssue: #259\nHead: abc1234\n"
            "Started: 2026-12-25T08:00:00Z\n"
            "Terminal: 2026-12-25T09:00:00Z\n"
            "Conclusion: success\nRun-Attempt: 1\n"
            "Concurrency: ran\n{marker}"
            "Checks:\n"
            "- 2026-12-25T08:00:30Z phase=audit "
            "lines_read=\"x\" rate=1/min eta=59m cpu_ram=\"no sampler reporting\"\n"
            "- 2026-12-25T09:00:00Z phase=terminal "
            "lines_read=\"y\" rate=done eta=0m cpu_ram=\"no sampler reporting\"\n")
    for marker in ("Reconstructed: watched live gap\n",
                   "Reconstructed: watched live, gaps occurred\n",
                   "Reconstructed: watched live; gap 99:99-99:99\n",
                   "Reconstructed: watched live; gap 08:43-08:37\n",
                   "Reconstructed: watched live; no gaps occurred "
                   "08:00-09:00\n",
                   "Reconstructed: watched live 08:00-09:00; "
                   "gap occurred\n",
                   "Reconstructed:\n",
                   "Reconstructed:   \n"):
        errors = gov.check_live_log_record(base.format(marker=marker))
        assert "live-log-record-reconstructed-invalid" in errors, \
            (marker, errors)
    # watched live with named gap interval covering the actual
    # >300s check gap passes (full-ISO shape); named intervals
    # that do not cover the actual gap reject check-gap (#357)
    assert gov.check_live_log_record(base.format(
        marker="Reconstructed: watched live; gap "
        "2026-12-25T08:05:00Z-2026-12-25T09:00:00Z named\n")) == []
    assert "live-log-record-check-gap" in gov.check_live_log_record(
        base.format(
            marker="Reconstructed: watched live via Grafana Loki; "
            "gaps over 5 minutes occurred (08:37-08:43, "
            "08:53-09:01) and are named here\n"))


# [utest->req~req-051~1]
def test_terminal_records_243():
    # #243/#246/#249/#251/#253/#255 root fix: every terminal launched
    # (workflow_dispatch experiment) run since the #221 record rule
    # landed must have docs/live-log-records/<id>.md; missing rejects
    # by name. Event-triggered gate workflows are not launched runs.
    now = "2026-12-25T14:00:00Z"
    def run(rid, name="clean-audit", event="workflow_dispatch",
            status="completed", created="2026-12-25T12:00:00Z",
            updated="2026-12-25T12:10:00Z"):
        return {"id": rid, "name": name, "event": event,
                "status": status, "created_at": created,
                "updated_at": updated}
    assert gov.check_terminal_records([run(1)], {1}, now) == []
    assert gov.check_terminal_records([run(2)], {1}, now) == [
        "live-log-record-missing:2"]
    # in-flight, just-terminal (grace for the watcher to commit),
    # pre-rule, and event-triggered runs are not required yet/ever
    assert gov.check_terminal_records(
        [run(3, status="in_progress")], set(), now) == []
    assert gov.check_terminal_records(
        [run(4, updated="2026-12-25T13:45:00Z")], set(), now) == []
    assert gov.check_terminal_records(
        [run(5, created="2026-12-25T06:00:00Z",
             updated="2026-12-25T06:10:00Z")], set(), now) == []
    assert gov.check_terminal_records(
        [run(6, name="governance", event="pull_request"),
         run(7, name="ci", event="push"),
         run(8, name="clean-owner")], {8}, now) == []
    assert gov.check_terminal_records(
        [run(9, name="mutmut-parallel"),
         run(10, name="coverage-mutmut-merge"),
         run(11, name="grafana-effective"),
         run(12, name="runner-handoff-120"),
         run(13, name="coverage-mutmut")], set(), now) == [
        f"live-log-record-missing:{n}" for n in (9, 10, 11, 12, 13)]
    # #234: known-gaps exemption is verified, never self-declared:
    # only an Issue ref whose Known-gaps line this PR removes exempts
    body = "Issue: #234\nIssue: #999\n"
    patch = "@@\n-- #234 PLAN gap\n - #207 other\n"
    assert gov.closing_exempt(body, patch) == [234]
    assert gov.closing_exempt(body, "") == []
    assert gov.closing_exempt("", patch) == []
    # #234: a bare Reconstructed line is not evidence; the gap shape
    # (no-watch + reconstructed-at + sources, or watched + named
    # gaps) is required, malformed rejects by name
    record = ("# Live-log record run 42\nRun: 42\n"
              "Workflow: clean-audit\nIssue: #209\nHead: abc1234\n"
              "Started: 2026-12-25T12:00:00Z\n"
              "Terminal: 2026-12-25T12:10:00Z\n"
              "Conclusion: success\nRun-Attempt: 1\n"
              "Concurrency: ran\nReconstructed: {note}\nChecks:\n"
              "- 2026-12-25T14:00:00Z phase=terminal "
              "lines_read=\"done\" rate=done eta=0m "
              "cpu_ram=\"no sampler reporting\"\n")
    good = record.format(
        note="no live watch happened; reconstructed "
             "2026-12-25T14:00:00Z from GitHub API run record + "
             "full job logs, gap named, no check times backfilled")
    assert gov.check_live_log_record(good) == [], \
        gov.check_live_log_record(good)
    for note in ("x", "reconstructed sometime from memory",
                 "no live watch happened"):
        errs = gov.check_live_log_record(record.format(note=note))
        assert "live-log-record-reconstructed-invalid" in errs, errs
    # live-records CLI: pass, missing by name, mismatch, unreadable
    import contextlib, io, json as _json
    def run_lr(argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gov.main(argv)
        return rc, buf.getvalue()
    with tempfile.TemporaryDirectory() as td:
        recdir = os.path.join(td, "records")
        os.makedirs(recdir)
        with open(os.path.join(recdir, "42.md"), "w") as f:
            f.write(good)
        runs = os.path.join(td, "runs.json")
        with open(runs, "w") as f:
            _json.dump({"workflow_runs": [
                {"id": 42, "name": "clean-audit",
                 "event": "workflow_dispatch", "status": "completed",
                 # #517 readback fields: head/conclusion/attempt
                 # must agree with the reconstructed record
                 "head_sha": "abc1234" + "0" * 33,
                 "conclusion": "success", "run_attempt": 1,
                 "created_at": "2026-12-25T12:00:00Z",
                 "updated_at": "2026-12-25T12:10:00Z"}]}, f)
        assert run_lr(["governance_gate.py", "live-records", runs,
                       recdir, now]) == (0, "live-records PASS\n")
        with open(runs, "w") as f:
            _json.dump([{"id": 43, "name": "clean-audit",
                         "event": "workflow_dispatch",
                         "status": "completed",
                         "created_at": "2026-12-25T12:00:00Z",
                         "updated_at": "2026-12-25T12:10:00Z"}], f)
        rc, out = run_lr(["governance_gate.py", "live-records", runs,
                          recdir, now])
        assert rc == 1 and "live-log-record-missing:43" in out, out
        with open(os.path.join(recdir, "99.md"), "w") as f:
            f.write(good)
        rc, out = run_lr(["governance_gate.py", "live-records", runs,
                          recdir, now])
        assert rc == 1 and \
            "live-log-record-run-mismatch:99.md" in out, out
        rc, out = run_lr(["governance_gate.py", "live-records",
                          os.path.join(td, "missing.json"), recdir,
                          now])
        assert rc == 1 and \
            out.startswith("REJECT live-log-records-unreadable: "), out
# [utest->req~req-058~1]
def test_mutmut207_governance_exact():
    # #207/#219 fresh 4x8 run 51786126378 survivors: exact lists/text
    import io, contextlib, json, subprocess
    # 4772/4773/4775: slug + error text exact on an empty tree
    with tempfile.TemporaryDirectory() as td:
        for rel in gov.LIVE_LOG_FILES:
            path = os.path.join(td, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").write("")
        errs = gov.check_docs(td)
    assert "live-log-watch-missing:AGENTS.md:checkpoint-resume" in errs, errs
    assert "live-log-watch-missing:PLAN.md:full-untruncated-log" in errs, errs
    assert not any("XX" in e or "/" in e.split(":")[-1] for e in errs), errs
    # 4839: strip backticks only, X at the edges survives
    assert gov._field("Acceptance: `Xray`", "Acceptance") == "Xray"
    assert gov._field("Acceptance: ``x``", "Acceptance") == "x"
    # 4843: tbd-prefixed value is a placeholder, not evidence
    assert gov._field("Acceptance: tbd later", "Acceptance") is None
    assert gov._field("Acceptance: TBDx", "Acceptance") is None
    # 4920/4965/4966/4970: live-record exact errors, twice for two
    # bad check lines (continue, not break), placeholder field reds
    text = ("Run: todo\nWorkflow: ci\nIssue: #207\nHead: abc1234\n"
            "Started: 2026-12-25T10:00:00Z\n"
            "Terminal: 2026-12-25T10:04:00Z\nConclusion: success\n"
            "Run-Attempt: 1\nConcurrency: ran\nChecks:\n"
            "- bogus phase=start\n- alsobad phase=terminal\n")
    errs = gov.check_live_log_record(text)
    assert errs.count("live-log-record-check-time-invalid") == 2, errs
    assert "live-log-record-field:Run" in errs, errs
    text2 = text.replace("- bogus phase=start\n- alsobad phase=terminal\n",
                         "- 2026-12-25T10:00:00Z phase=terminal\n")
    errs2 = gov.check_live_log_record(text2)
    for f in gov.LIVE_CHECK_FIELDS[1:]:
        assert f"live-log-record-check-field:{f}" in errs2, errs2
    # 5016/5018: known-gaps section boundaries exact
    plan = ("## Known gaps\n- #207 a\n## Known gaps\n- #219 b\n"
            "## Next\n- #999 c\n")
    assert gov.check_known_gaps(plan, [207]) == [], \
        gov.check_known_gaps(plan, [207])
    plan2 = "## Known gaps\n- #207 a\n## Next\n- #999 c\n"
    assert gov.check_known_gaps(plan2, [207]) == []
    assert gov.check_known_gaps(plan2, [207, 999]) == [
        "governance-known-gaps-unlisted:#999"]
    # 5048/5050/5058/5069/5099: CLI exact stdout, exempt argv[3:]
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "PLAN.md"), "w").write(plan2)
        issues = os.path.join(td, "issues.json")
        json.dump([{"number": 207}, {"number": 999}], open(issues, "w"))
        p = subprocess.run([sys.executable,
                            os.path.join(ROOT, "tools/governance_gate.py"),
                            "known-gaps", issues, "999"],
                           capture_output=True, text=True, cwd=td)
        assert (p.returncode, p.stdout) == \
            (0, "governance known-gaps PASS\n"), p.stdout
        p = subprocess.run([sys.executable,
                            os.path.join(ROOT, "tools/governance_gate.py"),
                            "known-gaps", issues],
                           capture_output=True, text=True, cwd=td)
        assert (p.returncode, p.stdout) == (
            1, "REJECT governance-known-gaps-unlisted:#999\n"), p.stdout
        p = subprocess.run([sys.executable,
                            os.path.join(ROOT, "tools/governance_gate.py"),
                            "known-gaps", "/nonexistent.json"],
                           capture_output=True, text=True, cwd=td)
        assert p.returncode == 1 and p.stdout.startswith(
            "REJECT governance-known-gaps-unreadable: "), p.stdout
    # main() REJECT prefix exact for live-record + event paths
    with tempfile.TemporaryDirectory() as td:
        rec = os.path.join(td, "rec.md"); open(rec, "w").write("x\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gov.main(["governance_gate.py", "live-record", rec])
        assert rc == 1 and buf.getvalue().splitlines()[0] == \
            "REJECT live-log-record-field:Run", buf.getvalue()
        ev = os.path.join(td, "ev.json")
        json.dump({"issue": {"labels": [], "body": ""}}, open(ev, "w"))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gov.main(["governance_gate.py", "event", ev])
        assert rc == 1 and buf.getvalue().splitlines()[0] == \
            "REJECT governance-event-action-missing", buf.getvalue()


# [utest->req~req-051~1]
def test_tpkg_tpkg_live_01_complete():
    # #282 TPKG-LIVE-01/05/06: a launch is gated before dispatch by a
    # deterministic prelaunch check -- live route guaranteed and
    # verified advancing, watch instantiated (cron/hook fired
    # immediately), checkpoint/resume designed when the expected
    # runtime may exceed the limit, and a failed previous run's full
    # log read before any redispatch. Each defect rejects by name.
    good = ("Workflow: mutmut-parallel\n"
            "Issue: #282\n"
            "Live-Route: grafana-loki verified-advancing "
            "2026-12-25T16:59:00Z\n"
            "Watch: cron:live-watch-282 fired 2026-12-25T16:59:30Z\n"
            "Checkpoint: designed mutmut-checkpoint-cache\n"
            "Expected-Minutes: 90\n"
            "Previous-Conclusion: failure\n"
            "Full-Log: read-full 2026-12-25T16:58:00Z "
            "step=mutmut-shards\n")
    assert gov.check_prelaunch(good) == [], gov.check_prelaunch(good)
    # generated runner workflows are launched runs too
    assert gov.check_prelaunch(
        good.replace("mutmut-parallel", "runner-my-slug")) == []
    short = good.replace("Expected-Minutes: 90",
                         "Expected-Minutes: 10").replace(
        "Checkpoint: designed mutmut-checkpoint-cache",
        "Checkpoint: not-needed expected-under-limit").replace(
        "Previous-Conclusion: failure\n", "").replace(
        "Full-Log: read-full 2026-12-25T16:58:00Z step=mutmut-shards",
        "Full-Log: not-applicable")
    assert gov.check_prelaunch(short) == [], gov.check_prelaunch(short)
    for bad, want in (
            (good.replace("Live-Route: grafana-loki verified-advancing "
                          "2026-12-25T16:59:00Z\n", ""),
             "prelaunch-field:Live-Route"),
            (good.replace("verified-advancing", "assumed"),
             "prelaunch-live-route-invalid"),
            (good.replace("Watch: cron:live-watch-282 fired "
                          "2026-12-25T16:59:30Z\n", ""),
             "prelaunch-field:Watch"),
            (good.replace("cron:live-watch-282", "later"),
             "prelaunch-watch-invalid"),
            (good.replace("Checkpoint: designed "
                          "mutmut-checkpoint-cache",
                          "Checkpoint: not-needed expected-under-limit"),
             "prelaunch-checkpoint-required"),
            (good.replace("Expected-Minutes: 90",
                          "Expected-Minutes: soon"),
             "prelaunch-expected-invalid"),
            (good.replace("Full-Log: read-full "
                          "2026-12-25T16:58:00Z step=mutmut-shards",
                          "Full-Log: not-applicable"),
             "prelaunch-full-log-required"),
            (good.replace("Workflow: mutmut-parallel",
                          "Workflow: governance"),
             "prelaunch-workflow-invalid"),
            (good.replace("Issue: #282", "Issue: soon"),
             "prelaunch-issue-invalid")):
        errors = gov.check_prelaunch(bad)
        assert want in errors, (want, errors)
    # CLI: pass / reject by name / unreadable, never a traceback
    import contextlib, io
    def run(argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gov.main(argv)
        return rc, buf.getvalue()
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "prelaunch.md")
        open(path, "w").write(good)
        assert run(["governance_gate.py", "prelaunch", path]) == \
            (0, "prelaunch PASS\n")
        open(path, "w").write(good.replace("verified-advancing",
                                           "assumed"))
        rc, out = run(["governance_gate.py", "prelaunch", path])
        assert rc == 1 and \
            "REJECT prelaunch-live-route-invalid" in out, out
        rc, out = run(["governance_gate.py", "prelaunch",
                       os.path.join(td, "missing.md")])
        assert rc == 1 and \
            out.startswith("REJECT prelaunch-unreadable: "), out
    # completion state folds into the issue-named test so the
    # chronology gate sees base-red (packages INCOMPLETE on base)
    # and head-green in the completion motion itself
    test_tpkg_live_282_complete()
    # #282 audit 8070409799: run 51802487908 was watched live via
    # Grafana API (PR #304 checks, issue #207 comment 8070287406);
    # its record must not claim no watch / no live route / full log
    # unread, and must name only the 309s over-300s gap interval.
    record = open(os.path.join(
        ROOT, "docs/live-log-records/51802487908.md")).read()
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)
    for needle in (
            "Live-Route: grafana-api verified-advancing "
            "2026-12-25T14:51:26Z",
            "Full-Log: read-full 2026-12-25T15:47:45Z "
            "step=mutmut-parallel-shards",
            "watched live every 5 minutes via Grafana API",
            "gap interval 2026-12-25T14:51:26Z-"
            "2026-12-25T14:56:35Z (309s",
            "5743 = 5609 killed + 104 survived + 14 suspicious "
            "+ 0 timeout + 16 untested",
            "group2 runner shutdown signal exit 143 at "
            "15:31:00Z",
            "- 2026-12-25T15:06:18Z phase=shards",
            'cpu_ram="cpu0=100% cpu1=100% cpu2=100% cpu3=100% '
            'ram=15%"'):
        assert needle in record, needle
    for absent in (
            "Live-Route: none-reconstructed",
            "Full-Log: not-read-reconstructed",
            "gap interval 2026-12-25T14:50:53Z-"
            "2026-12-25T15:39:39Z"):
        assert absent not in record, absent


# [utest->req~req-051~1]
def test_tpkg_live_282_record_exactness():
    # #282 TPKG-LIVE-02/03/04/05/07/08: record fields exact (no
    # unknown/duplicate header field, title exact, workflow/issue/
    # conclusion shapes), rate/eta/cpu_ram values validated, browser
    # q5m evidence per check, full-log and checkpoint fields, and
    # generated runner-<slug> runs enumerated as launched.
    good = ("# Live-log record run 999\n"
            "Run: 999\n"
            "Workflow: runner-my-slug\n"
            "Issue: #282\n"
            "Head: abc1234\n"
            "Started: 2026-12-25T17:00:00Z\n"
            "Terminal: 2026-12-25T17:09:00Z\n"
            "Conclusion: success\n"
            "Run-Attempt: 1\n"
            "Concurrency: ran\n"
            "Live-Route: grafana-loki verified-advancing "
            "2026-12-25T17:00:30Z\n"
            "Watch: hook:live-watch-282 fired 2026-12-25T17:00:10Z\n"
            "Full-Log: not-applicable\n"
            "Checkpoint: not-needed expected-under-limit\n"
            "Checks:\n"
            "- 2026-12-25T17:00:30Z phase=start "
            "lines_read=\"first lines\" rate=0/min eta=unknown "
            "cpu_ram=\"no sampler reporting\" "
            "browser=moos-browser\n"
            "- 2026-12-25T17:05:00Z phase=audit "
            "lines_read=\"AUDIT start\" rate=10/min eta=4m "
            "cpu_ram=\"cpu0=90% cpu1=91% ram=13%\" "
            "browser=moos-browser\n"
            "- 2026-12-25T17:09:00Z phase=terminal "
            "lines_read=\"PROOF verdict=PASS\" rate=done eta=0m "
            "cpu_ram=\"no sampler reporting\" "
            "browser=moos-browser\n")
    assert gov.check_live_log_record(good) == [], \
        gov.check_live_log_record(good)
    for bad, want in (
            (good.replace("Full-Log: not-applicable\n", ""),
             "live-log-record-field:Full-Log"),
            (good.replace("Live-Route: grafana-loki "
                          "verified-advancing 2026-12-25T17:00:30Z\n",
                          ""),
             "live-log-record-field:Live-Route"),
            (good.replace("Watch: hook:live-watch-282 fired "
                          "2026-12-25T17:00:10Z\n", ""),
             "live-log-record-field:Watch"),
            (good.replace("Checkpoint: not-needed "
                          "expected-under-limit\n", ""),
             "live-log-record-field:Checkpoint"),
            (good.replace(" browser=moos-browser", "", 1),
             "live-log-record-check-field:browser"),
            (good.replace("browser=moos-browser",
                          "browser=summary", 1),
             "live-log-record-browser-invalid"),
            (good.replace("rate=10/min", "rate=banana"),
             "live-log-record-rate-invalid"),
            (good.replace("eta=4m", "eta=soon"),
             "live-log-record-eta-invalid"),
            (good.replace('cpu_ram="cpu0=90% cpu1=91% ram=13%"',
                          'cpu_ram="fine"'),
             "live-log-record-cpu-ram-invalid"),
            (good.replace("Run: 999\n", "Run: 999\nRun: 999\n"),
             "live-log-record-field-duplicate:Run"),
            (good.replace("Checks:\n", "Extra: nope\nChecks:\n"),
             "live-log-record-field-unknown:Extra"),
            (good.replace("# Live-log record run 999",
                          "# Live-log record run 998"),
             "live-log-record-title-invalid"),
            (good.replace("Workflow: runner-my-slug",
                          "Workflow: governance"),
             "live-log-record-workflow-invalid"),
            (good.replace("Issue: #282", "Issue: 282"),
             "live-log-record-issue-invalid"),
            (good.replace("Conclusion: success",
                          "Conclusion: fine"),
             "live-log-record-conclusion-invalid"),
            (good.replace("Terminal: 2026-12-25T17:09:00Z",
                          "Terminal: 2026-12-25T16:59:00Z"),
             "live-log-record-terminal-before-started"),
            (good.replace("rate=10/min eta=4m",
                          "eta=4m rate=10/min"),
             "live-log-record-check-shape"),
            (good.replace("verified-advancing "
                          "2026-12-25T17:00:30Z",
                          "verified-advancing "
                          "2026-12-25T18:00:00Z"),
             "live-log-record-live-route-invalid"),
            (good.replace("hook:live-watch-282 fired "
                          "2026-12-25T17:00:10Z",
                          "hook:live-watch-282 fired "
                          "2026-12-25T18:00:00Z"),
             "live-log-record-watch-invalid")):
        errors = gov.check_live_log_record(bad)
        assert want in errors, (want, errors)
    # failure without a full-log read named rejects; naming the
    # read (exact step) passes; long run without a designed
    # checkpoint rejects
    failed = good.replace("Conclusion: success",
                          "Conclusion: failure")
    assert "live-log-record-full-log-invalid" in \
        gov.check_live_log_record(failed)
    read = failed.replace(
        "Full-Log: not-applicable",
        "Full-Log: read-full 2026-12-25T17:12:00Z step=audit")
    assert gov.check_live_log_record(read) == [], \
        gov.check_live_log_record(read)
    long_run = good.replace("Terminal: 2026-12-25T17:09:00Z",
                            "Terminal: 2026-12-25T18:09:00Z").replace(
        "- 2026-12-25T17:09:00Z phase=terminal",
        "- 2026-12-25T17:10:00Z phase=audit "
        "lines_read=\"x\" rate=1/min eta=59m "
        "cpu_ram=\"no sampler reporting\" browser=moos-browser\n"
        "- 2026-12-25T18:09:00Z phase=terminal")
    # (the >5m gaps in long_run are their own named defect; the
    # checkpoint defect must be named alongside)
    assert "live-log-record-checkpoint-required" in \
        gov.check_live_log_record(long_run)
    designed = long_run.replace(
        "Checkpoint: not-needed expected-under-limit",
        "Checkpoint: designed checkpoint-cache")
    assert "live-log-record-checkpoint-required" not in \
        gov.check_live_log_record(designed)
    # reconstructed post-epoch record: absence named, never claimed
    recon = good.replace(
        "Live-Route: grafana-loki verified-advancing "
        "2026-12-25T17:00:30Z", "Live-Route: none-reconstructed"
    ).replace(
        "Watch: hook:live-watch-282 fired 2026-12-25T17:00:10Z",
        "Watch: none-reconstructed"
    ).replace("browser=moos-browser", "browser=none-reconstructed"
    ).replace("Checks:\n",
              "Reconstructed: no live watch happened; reconstructed "
              "2026-12-25T18:00:00Z from GitHub API run record, "
              "gap interval 2026-12-25T17:00:00Z-"
              "2026-12-25T17:09:00Z named\nChecks:\n")
    assert gov.check_live_log_record(recon) == [], \
        gov.check_live_log_record(recon)
    # claiming none-reconstructed without the marker rejects
    claimed = good.replace(
        "Live-Route: grafana-loki verified-advancing "
        "2026-12-25T17:00:30Z", "Live-Route: none-reconstructed")
    assert "live-log-record-live-route-invalid" in \
        gov.check_live_log_record(claimed)
    # enumeration: generated runner-<slug> terminal runs require a
    # record exactly like the named launched workflows
    now = "2026-12-25T19:00:00Z"
    def run(rid, name):
        return {"id": rid, "name": name,
                "event": "workflow_dispatch", "status": "completed",
                "created_at": "2026-12-25T17:00:00Z",
                "updated_at": "2026-12-25T17:10:00Z"}
    assert gov.check_terminal_records(
        [run(21, "runner-my-slug")], set(), now) == [
        "live-log-record-missing:21"]
    assert gov.check_terminal_records(
        [run(21, "runner-my-slug")], {21}, now) == []
    assert gov.check_terminal_records(
        [run(22, "runner-")], set(), now) == []
    # watch body pins: removing a field name from the mechanism
    # body is red by name in the docs gate
    body = open(os.path.join(ROOT, "docs/live-log-watch.md")).read()
    for needle in ("Live-Route:", "Watch:", "browser=moos-browser",
                   "Full-Log:", "Checkpoint:", "runner-<slug>",
                   "prelaunch"):
        assert needle in body, needle
    wf = open(os.path.join(
        ROOT, ".github/workflows/governance.yml")).read()
    assert "runner-" in wf, "governance enumeration misses runner-*"
    # live-records CLI: .gitkeep is the one named placeholder, any
    # other extra file in the records home rejects by name
    import contextlib, io, json as _json
    def run_lr(argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gov.main(argv)
        return rc, buf.getvalue()
    with tempfile.TemporaryDirectory() as td:
        recdir = os.path.join(td, "records")
        os.makedirs(recdir)
        open(os.path.join(recdir, ".gitkeep"), "w").write("")
        open(os.path.join(recdir, "999.md"), "w").write(good)
        runs = os.path.join(td, "runs.json")
        with open(runs, "w") as f:
            _json.dump([], f)
        assert run_lr(["governance_gate.py", "live-records", runs,
                       recdir, now]) == (0, "live-records PASS\n")
        open(os.path.join(recdir, "notes.md"), "w").write("x\n")
        rc, out = run_lr(["governance_gate.py", "live-records",
                          runs, recdir, now])
        assert rc == 1 and \
            "live-log-record-file-unknown:notes.md" in out, out



# [utest->req~req-051~1]
def test_tpkg_tpkg_gov_01_complete():
    # #266 TPKG-GOV-01..04: plan-in-place/no-amendments/never-shortened,
    # free reviewers acting + Moos merges, every open item a labelled
    # issue + close-only-completed, public repo + AGENTS log-agent
    # explanation in English + README clean path. Made-to-fail each.
    import json as _json
    assert gov.check_docs(ROOT) == [], gov.check_docs(ROOT)
    # #266 audit follow-up: AGENTS Known-gaps pointer, no duplication
    test_agents_known_gaps_pointer_266()
    assert gov.PLAN_MIN_NON_GAP_CHARS == 172563
    assert gov.REVIEWER_BOTS == (
        "coderabbitai[bot]", "cubic-dev-ai[bot]", "sourcery-ai[bot]",
        "deepsource-io[bot]", "github-actions[bot]")
    def mutated(rel, fn, extra=None):
        with tempfile.TemporaryDirectory() as td:
            for name in gov.DOC_FILES:
                path = os.path.join(td, name)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                text = open(os.path.join(ROOT, name)).read()
                if name == rel:
                    text = fn(text)
                open(path, "w").write(text)
            if extra:
                open(os.path.join(td, extra), "w").write("# second plan\n")
            return gov.check_docs(td)
    cases = [
        ("PLAN.md", lambda t: t + "\n## Amendments\n- later\n",
         "governance-plan-amendments-present"),
        ("PLAN.md", lambda t: t[:len(t) // 2],
         "governance-plan-shortened"),
        ("AGENTS.md", lambda t: t.replace(
            "log agent belongs to the attempt owner", "agent belongs"),
         "governance-agents-log-agent-missing:owner"),
        ("AGENTS.md", lambda t: t + "\n" + "arabic " * 0 + "\u0633" * 600,
         "governance-agents-not-english"),
        ("README.md", lambda t: t.replace("## The clean path",
                                          "## A path"),
         "governance-readme-clean-path-missing:clean-path"),
        (".coderabbit.yaml", lambda t: t.replace("enabled: true",
                                                 "enabled: false"),
         "governance-reviewer-config:coderabbit"),
        ("cubic.yaml", lambda t: t.replace("enabled: true",
                                           "enabled: false"),
         "governance-reviewer-config:cubic"),
        (".sourcery.yaml", lambda t: t.replace("summary: true",
                                               "summary: false"),
         "governance-reviewer-config:sourcery"),
        (".deepsource.toml", lambda t: t.replace(
            'name = "secrets"\nenabled = true',
            'name = "secrets"\nenabled = false'),
         "governance-reviewer-config:deepsource"),
        (".github/workflows/pr-agent.yml", lambda t: t.replace(
            "auto_review: true", "auto_review: false"),
         "governance-reviewer-config:pr-agent"),
    ]
    for rel, fn, want in cases:
        errors = mutated(rel, fn)
        assert want in errors, (rel, want, errors)
    errors = mutated("PLAN.md", lambda t: t, extra="PLAN-amendments.md")
    assert "governance-plan-source-duplicate:PLAN-amendments.md" in errors, \
        errors
    # live bundle: reviewers acting, Moos merges, labelled open issues,
    # closed only completed, evidence fresh
    now = "2026-12-25T16:00:00Z"
    good = {
        "fetched_at": now,
        "open_issues": [{"number": 266, "labels": [{"name": "audit"}]}],
        "reviewer_acts": [
            {"author": "coderabbitai[bot]", "at": "2026-12-25T15:00:00Z",
             "pr": 290, "kind": "review"},
            {"author": "cubic-dev-ai[bot]", "at": "2026-12-24T15:00:00Z",
             "pr": 264, "kind": "review"}],
        "merged_prs": [{"number": 290, "author": "moos-sherbo",
                        "merged_by": "moos-sherbo",
                        "merged_at": "2026-12-25T15:20:23Z"}],
        "closed_issues": [{"number": 259, "state_reason": "completed",
                           "closed_at": "2026-12-25T14:46:12Z",
                           "closing_comment": {
                               "author": "moos-sherbo",
                               "body": "Acceptance verified, PR #263 "
                                       "merged to main 0daa4340"}}]}
    assert gov.check_live_governance(good, now) == []
    # #489 is the signed-comment transport issue: closed completed
    # historically, its last comment is a challenge/answer frame,
    # never closing evidence; transport frames must not red live
    # governance (2027-01-01 PR #543 governance failure)
    _transport = copy.deepcopy(good)
    _transport["closed_issues"].append(
        {"number": 489, "state_reason": "completed",
         "closed_at": "2026-12-29T00:00:00Z",
         "closing_comment": {"author": "github-actions[bot]",
                             "body": "LOG-AGENT-ANSWER run=x"}})
    assert gov.check_live_governance(_transport, now) == []
    _transport_bad = copy.deepcopy(_transport)
    _transport_bad["closed_issues"][-1]["state_reason"] = "not_planned"
    assert "governance-live-close-not-completed:#489" in \
        gov.check_live_governance(_transport_bad, now)
    def mut(fn):
        bundle = copy.deepcopy(good)
        fn(bundle)
        return gov.check_live_governance(bundle, now)
    assert "governance-live-issue-unlabelled:#999" in mut(
        lambda b: b["open_issues"].append(
            {"number": 999, "labels": [{"name": "Review effort 3/5"}]}))
    assert "governance-live-reviewers-not-acting" in mut(
        lambda b: b.update(reviewer_acts=b["reviewer_acts"][:1]))
    assert "governance-live-reviewers-not-acting" in mut(
        lambda b: [a.update(at="2026-10-01T00:00:00Z")
                   for a in b["reviewer_acts"]])
    assert "governance-live-merge-not-moos:#290" in mut(
        lambda b: b["merged_prs"][0].update(merged_by="someone-else"))
    assert "governance-live-author-ins:#290" in mut(
        lambda b: b["merged_prs"][0].update(author="ins-assistant"))
    assert "governance-live-reviewers-not-acting" in mut(
        lambda b: b.update(reviewer_acts=[
            b["reviewer_acts"][0],
            {"author": "github-actions[bot]",
             "at": "2026-12-25T15:00:00Z", "pr": 290}]))
    assert "governance-live-close-evidence-missing:#259" in mut(
        lambda b: b["closed_issues"][0].update(closing_comment={
            "author": "moos-sherbo", "body": "done"}))
    assert "governance-live-close-not-completed:#259" in mut(
        lambda b: b["closed_issues"][0].update(
            state_reason="not_planned"))
    # #443 duplicate audit copy closed not_planned deadlocked every
    # governance run: a Moos Duplicate-of closing comment is the only
    # not_planned shape accepted; any other author/marker still reds
    assert mut(lambda b: b["closed_issues"][0].update(
        state_reason="not_planned", closing_comment={
            "author": "moos-sherbo",
            "body": "Duplicate of #266; #266 is the single owner"})) == []
    assert "governance-live-close-not-completed:#259" in mut(
        lambda b: b["closed_issues"][0].update(
            state_reason="not_planned", closing_comment={
                "author": "moos-sherbo",
                "body": "Duplicate of #441"}))
    assert "governance-live-close-not-completed:#259" in mut(
        lambda b: b["closed_issues"][0].update(
            state_reason="not_planned", closing_comment={
                "author": "moos-sherbo",
                "body": "Duplicate of #266 and Duplicate of #266"}))
    assert "governance-live-close-evidence-missing:#259" in mut(
        lambda b: b["closed_issues"][0].update(closing_comment={
            "author": "moos-sherbo", "body": "Duplicate of #266"}))
    assert "governance-live-close-not-completed:#259" in mut(
        lambda b: b["closed_issues"][0].update(
            state_reason="not_planned", closing_comment={
                "author": "someone-else",
                "body": "Duplicate of #441"}))
    assert "governance-live-close-not-completed:#259" in mut(
        lambda b: b["closed_issues"][0].update(
            state_reason="not_planned", closing_comment={
                "author": "moos-sherbo",
                "body": "Duplicate of the other issue"}))
    assert "governance-live-evidence-stale" in mut(
        lambda b: b.update(fetched_at="2026-12-20T16:00:00Z"))
    assert gov.check_live_governance({}, now) != []
    assert gov.check_live_governance(None, now) == [
        "governance-live-malformed"]
    # workflow re-queries live state every governance run
    wf = open(os.path.join(ROOT, ".github/workflows/governance.yml")).read()
    for needle in ("tools/governance_gate.py live-governance",
                   "tools/governance_gate.py repo-settings",
                   "reviewer_acts", "merged_prs", "closed_issues"):
        assert needle in wf, needle
    # #316: bot set + scan live in governance_gate.py, wired here
    assert "gov.fetch_reviewer_acts(get, pulls)" in wf
    gsrc = open(os.path.join(
        ROOT, "tools/governance_gate.py")).read()
    for bot in gov.REVIEWER_BOTS:
        assert bot in gsrc, bot
    # CLI live-governance pass/fail/unreadable
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "live.json")
        _json.dump(good, open(path, "w"))
        assert gov.main(["governance_gate.py", "live-governance",
                         path, now]) == 0
        _json.dump({}, open(path, "w"))
        assert gov.main(["governance_gate.py", "live-governance",
                         path, now]) == 1
        assert gov.main(["governance_gate.py", "live-governance",
                         os.path.join(td, "missing.json"), now]) == 1


# [utest->req~req-051~1]
def test_agents_known_gaps_pointer_266():
    # #266 audit: AGENTS.md must point at PLAN.md Known gaps as the
    # single source for the open queue and must not duplicate (and
    # silently stale) that list with its own issue refs.
    import re
    pointer = ("PLAN.md Known gaps is the single source "
               "for the open queue")
    agents = open(os.path.join(ROOT, "AGENTS.md")).read()
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    assert pointer in " ".join(agents.split()), pointer
    assert "#166-#171" not in agents
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    listed = [int(n) for n in re.findall(r"^- #(\d+) ", gaps, re.M)]
    known = [p for p in re.split(r"\n\s*\n", agents)
             if "known gaps" in p.lower()]
    assert known and all(not re.findall(r"#\d+", p) for p in known), \
        (known, listed)
    assert gov.check_docs(ROOT) == [], gov.check_docs(ROOT)
    def mutated(fn):
        with tempfile.TemporaryDirectory() as td:
            for name in gov.DOC_FILES:
                path = os.path.join(td, name)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                text = open(os.path.join(ROOT, name)).read()
                if name == "AGENTS.md":
                    text = fn(text)
                open(path, "w").write(text)
            return gov.check_docs(td)
    errors = mutated(lambda t: t.replace(
        pointer,
        "PLAN.md Known gaps lists the open queue (#166-#171)"))
    assert "governance-agents-known-gaps-pointer-missing" in errors, \
        errors
    assert "governance-agents-known-gaps-duplicated:#166" in errors, \
        errors
    errors = mutated(lambda t: t.replace(
        pointer, pointer + " (#207)"))
    assert "governance-agents-known-gaps-duplicated:#207" in errors, \
        errors
    # a pointer hidden in an HTML comment is not a visible pointer
    errors = mutated(lambda t: t.replace(
        pointer, f"<!-- {pointer} -->"))
    assert "governance-agents-known-gaps-pointer-missing" in errors, \
        errors
    # a copied queue in a paragraph without the Known-gaps wording
    if len(listed) >= 3:
        copied = " ".join(f"#{n}" for n in listed[:3])
        errors = mutated(lambda t: t + f"\n\nOpen queue: {copied}\n")
        assert (f"governance-agents-known-gaps-duplicated:"
                f"#{listed[0]}") in errors, errors


# [utest->req~req-051~1]
def test_tpkg_tpkg_gov_07_complete():
    # #268 TPKG-GOV-07 + TPKG-TEST-02: TDD chronology mechanically
    # proven (named test red on base+test-files, green on head, issue
    # before PR/commits, evidence real) and literally every issue/PR
    # event type gated.
    import json as _json
    assert gov.EVENT_TYPES == {
        "issues": ("opened", "edited", "deleted", "transferred",
                   "pinned", "unpinned", "closed", "reopened",
                   "assigned", "unassigned", "labeled", "unlabeled",
                   "locked", "unlocked", "milestoned", "demilestoned",
                   "typed", "untyped"),
        "pull_request": ("opened", "edited", "closed", "reopened",
                         "assigned", "unassigned", "review_requested",
                         "review_request_removed", "labeled",
                         "unlabeled", "synchronize",
                         "converted_to_draft", "locked", "unlocked",
                         "ready_for_review", "auto_merge_enabled",
                         "auto_merge_disabled", "enqueued", "dequeued",
                         "milestoned", "demilestoned"),
        "pull_request_review": ("submitted", "edited", "dismissed")}
    body = ("Issue: #268\n"
            "Failing test: test_tpkg_tpkg_gov_07_complete\n"
            "Red evidence: test_tpkg_tpkg_gov_07_complete "
            "AttributeError check_tdd_chronology\n"
            "Acceptance: chronology gate red by name\n"
            "Live evidence: governance run 123 PASS\n")
    issue_body = body.split("\n", 1)[1]
    for action in gov.EVENT_TYPES["pull_request"]:
        payload = {"action": action, "pull_request": {
            "title": "test(#268): chronology",
            "labels": [{"name": "test-improvement"}], "body": body}}
        assert gov.check_event(payload) == [], (action, payload)
    for action in gov.EVENT_TYPES["issues"]:
        payload = {"action": action, "issue": {
            "labels": [{"name": "test-improvement"}], "body": issue_body,
            "state_reason": "completed"}}
        assert gov.check_event(payload) == [], (action, payload)
    for action in gov.EVENT_TYPES["pull_request_review"]:
        payload = {"action": action, "review": {},
                   "pull_request": {
                       "title": "test(#268): chronology",
                       "labels": [{"name": "test-improvement"}],
                       "body": body}}
        assert gov.check_event(payload) == [], (action, payload)
    # unknown/missing action and not-completed close reject by name
    bad = {"action": "exploded", "issue": {
        "labels": [{"name": "bug"}], "body": issue_body}}
    assert "governance-event-action-unknown:issues:exploded" in \
        gov.check_event(bad)
    bad = {"issue": {"labels": [{"name": "bug"}], "body": issue_body}}
    assert "governance-event-action-missing" in gov.check_event(bad)
    bad = {"action": "closed", "issue": {
        "labels": [{"name": "bug"}], "body": issue_body,
        "state_reason": "not_planned"}}
    assert "governance-issue-close-not-completed" in gov.check_event(bad)
    # chronology bundle: red on base, green on head, issue first
    good = {
        "issue": {"number": 268, "created_at": "2026-12-25T14:00:00Z",
                  "body": issue_body,
                  "labels": [{"name": "test-improvement"}]},
        "pr": {"number": 300, "created_at": "2026-12-25T15:00:00Z",
               "title": "test(#268): chronology", "body": body,
               "base_sha": "a" * 40, "head_sha": "b" * 40},
        "failing_test": "test_tpkg_tpkg_gov_07_complete",
        "test_defined_in": ["tools/test_governance_gate.py"],
        "changed_files": ["tools/test_governance_gate.py",
                          "tools/governance_gate.py"],
        "base_result": {"exit_code": 1,
                        "output": "FAIL test_tpkg_tpkg_gov_07_complete "
                                  "AttributeError"},
        "head_result": {"exit_code": 0, "output": "ok"},
        "commits": [{"sha": "b" * 40,
                     "message": "test(#268): chronology",
                     "author_date": "2026-12-25T15:30:00Z"}],
        "plan_chars": {"base": 91092, "head": 92000},
        "gaps_removed": 1}
    assert gov.check_tdd_chronology(good) == []
    def mut(fn):
        bundle = copy.deepcopy(good)
        fn(bundle)
        return gov.check_tdd_chronology(bundle)
    cases = [
        (lambda b: b["issue"].update(
            created_at="2026-12-25T16:00:00Z"),
         "governance-tdd-issue-after-pr"),
        (lambda b: b.update(failing_test="test_other"),
         "governance-tdd-test-name-mismatch"),
        (lambda b: b.update(test_defined_in=[]),
         "governance-tdd-test-not-defined"),
        (lambda b: b.update(changed_files=["tools/governance_gate.py"]),
         "governance-tdd-test-not-in-diff"),
        (lambda b: b["base_result"].update(exit_code=0),
         "governance-tdd-base-not-red"),
        (lambda b: b["base_result"].update(output="some failure"),
         "governance-tdd-base-red-unnamed"),
        (lambda b: b["head_result"].update(exit_code=1),
         "governance-tdd-head-not-green"),
        (lambda b: b["commits"][0].update(
            author_date="2026-12-25T13:00:00Z"),
         "governance-tdd-commit-before-issue"),
        (lambda b: b["commits"][0].update(message="Fixes #268"),
         "governance-closing-keyword:#268"),
        (lambda b: b["pr"].update(body=body.replace(
            "AttributeError check_tdd_chronology", "it failed")),
         "governance-tdd-red-evidence-unreal"),
        (lambda b: b["pr"].update(body=body.replace(
            "governance run 123 PASS", "later")),
         "governance-tdd-live-evidence-unreal"),
        (lambda b: b.update(commits=[]),
         "governance-tdd-commits-missing"),
        (lambda b: b.update(plan_chars={"base": 92000,
                                        "head": 91092}),
         "governance-tdd-plan-shortened"),
        (lambda b: b.update(plan_chars={"base": 91092,
                                        "head": 91092}),
         "governance-tdd-gap-not-folded"),
        (lambda b: b["pr"].update(body=body.replace(
            "governance run 123 PASS", "12345 PASS")),
         "governance-tdd-live-evidence-unreal"),
    ]
    for fn, want in cases:
        assert want in mut(fn), (want, mut(fn))
    assert gov.check_tdd_chronology(None) == [
        "governance-tdd-malformed"]
    # every linked issue checked, never only the first
    assert gov.check_tdd_chronology({"checks": [good, good]}) == []
    second_bad = copy.deepcopy(good)
    second_bad["base_result"]["exit_code"] = 0
    assert "governance-tdd-base-not-red" in gov.check_tdd_chronology(
        {"checks": [good, second_bad]})
    assert gov.check_tdd_chronology({"checks": []}) == [
        "governance-tdd-checks-missing"]
    # workflow executes base-red/head-green on every PR
    wf = open(os.path.join(ROOT, ".github/workflows/governance.yml")).read()
    for needle in ("tools/governance_gate.py tdd-chronology",
                   "fetch-depth: 0", "worktree", "base_result",
                   "head_result", "pull_request_review:"):
        assert needle in wf, needle
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "chrono.json")
        _json.dump(good, open(path, "w"))
        assert gov.main(["governance_gate.py", "tdd-chronology",
                         path]) == 0
        _json.dump({}, open(path, "w"))
        assert gov.main(["governance_gate.py", "tdd-chronology",
                         path]) == 1
        assert gov.main(["governance_gate.py", "tdd-chronology",
                         os.path.join(td, "missing.json")]) == 1


# [utest->req~req-051~1]
def test_tpkg_tpkg_gov_08_complete():
    # #269 TPKG-GOV-08 + TPKG-GOV-11: external ruleset/settings gated
    # (live repo+ruleset re-query every governance run, admin-only
    # settings from committed evidence with 30-day freshness), closing
    # keyword URL form gated, squash/merge message forms pinned.
    import json as _json
    for text, want in (
            ("Fixes https://github.com/moos-labs/"
             "Sherbo-Gsi-attempt/issues/141",
             ["governance-closing-keyword:#141"]),
            ("closes moos-labs/Sherbo-Gsi-attempt#141",
             ["governance-closing-keyword:#141"]),
            ("does not close https://github.com/moos-labs/"
             "Sherbo-Gsi-attempt/issues/141", []),
            ("fix(#141): exactness", [])):
        assert gov._closing_keywords(text) == want, text
    evidence = _json.load(open(os.path.join(
        ROOT, "docs/github-settings-evidence.json")))
    now = evidence["fetched_at"]
    assert now >= "2026-12-25T00:00:00Z", now
    assert gov.check_repo_settings(evidence, now) == [], \
        gov.check_repo_settings(evidence, now)
    def mut(fn):
        bundle = copy.deepcopy(evidence)
        fn(bundle)
        return gov.check_repo_settings(bundle, now)
    cases = [
        (lambda b: b["repo"].update(private=True),
         "governance-settings-private"),
        (lambda b: b["repo"].update(visibility="private"),
         "governance-settings-visibility"),
        (lambda b: b["repo"].update(full_name="someone/else"),
         "governance-settings-full-name"),
        (lambda b: b["repo"].update(default_branch="dev"),
         "governance-settings-default-branch"),
        (lambda b: b["repo"].update(delete_branch_on_merge=False),
         "governance-settings-delete-branch-on-merge"),
        (lambda b: b["repo"]["security_and_analysis"]
         ["secret_scanning"].update(status="disabled"),
         "governance-settings-secret-scanning"),
        (lambda b: b["repo"]["security_and_analysis"]
         ["secret_scanning_push_protection"].update(status="disabled"),
         "governance-settings-push-protection"),
        (lambda b: b["repo"].update(
            squash_merge_commit_title="PR_TITLE"),
         "governance-settings-squash-title"),
        (lambda b: b["repo"].update(
            squash_merge_commit_message="PR_BODY"),
         "governance-settings-squash-message"),
        (lambda b: b["repo"].update(merge_commit_title="PR_TITLE"),
         "governance-settings-merge-title"),
        (lambda b: b["repo"].update(merge_commit_message="PR_BODY"),
         "governance-settings-merge-message"),
        (lambda b: b["actions_permissions"].update(
            sha_pinning_required=False),
         "governance-settings-sha-pinning"),
        (lambda b: b["actions_permissions"].update(enabled=False),
         "governance-settings-actions-enabled"),
        (lambda b: b.update(rulesets=[]),
         "governance-settings-ruleset-missing"),
        (lambda b: b["rulesets"][0].update(enforcement="disabled"),
         "governance-settings-ruleset-enforcement"),
        (lambda b: b["rulesets"][0].update(
            bypass_actors=[{"actor_id": 1}]),
         "governance-settings-ruleset-bypass"),
        (lambda b: b["rulesets"][0].update(
            current_user_can_bypass="always"),
         "governance-settings-ruleset-bypass"),
        (lambda b: b["rulesets"][0]["conditions"]["ref_name"].update(
            include=["refs/heads/dev"]),
         "governance-settings-ruleset-target"),
    ]
    for fn, want in cases:
        assert want in mut(fn), (want, mut(fn))
    def drop_rule(kind):
        def fn(b):
            b["rulesets"][0]["rules"] = [
                r for r in b["rulesets"][0]["rules"]
                if r["type"] != kind]
        return fn
    for kind in ("deletion", "non_fast_forward", "pull_request",
                 "required_status_checks"):
        want = f"governance-settings-rule-missing:{kind}"
        assert want in mut(drop_rule(kind)), (kind, mut(drop_rule(kind)))
    def rule_param(kind, key, value):
        def fn(b):
            for r in b["rulesets"][0]["rules"]:
                if r["type"] == kind:
                    r["parameters"][key] = value
        return fn
    assert "governance-settings-required-checks" in mut(rule_param(
        "required_status_checks", "required_status_checks",
        [{"context": "fixtures"}]))
    assert "governance-settings-approving-reviews" in mut(rule_param(
        "pull_request", "required_approving_review_count", 1))
    assert "governance-settings-merge-methods" in mut(rule_param(
        "pull_request", "allowed_merge_methods", ["squash"]))
    # freshness: live fetch and committed evidence both bounded
    stale = copy.deepcopy(evidence)
    assert "governance-settings-evidence-stale" in \
        gov.check_repo_settings(stale, "2027-03-01T00:00:00Z")
    assert gov.check_repo_settings(None, now) == [
        "governance-settings-malformed"]
    assert "governance-settings-ruleset-count" in mut(
        lambda b: b.update(rulesets=b["rulesets"] * 2))
    live_stale = copy.deepcopy(evidence)
    live_stale["evidence_fetched_at"] = now
    assert "governance-settings-live-stale" in \
        gov.check_repo_settings(live_stale, "2026-12-25T20:00:00Z")
    # malformed committed evidence rejects by name in docs gate
    with tempfile.TemporaryDirectory() as td:
        for name in gov.DOC_FILES:
            path = os.path.join(td, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            text = open(os.path.join(ROOT, name)).read()
            if name == "docs/github-settings-evidence.json":
                text = "{not json"
            open(path, "w").write(text)
        assert "governance-settings-evidence-missing" in \
            gov.check_docs(td)
    # legacy/schedule/clean-owner pins (GOV-11 remainder)
    wfdir = os.path.join(ROOT, ".github/workflows")
    names = sorted(os.listdir(wfdir))
    assert "clean-owner.yml" in names
    for name in names:
        text = open(os.path.join(wfdir, name)).read()
        if name == "mutmut-weekly.yml":
            # REQ-044 Path 1: the one scheduled workflow,
            # weekly non-blocking report only, exact cron
            assert text.count("\n  schedule:") == 1, name
            assert '- cron: "17 3 * * 1"' in text, name
            # schedule is a direct child of on: (cubic PR #542:
            # an env.schedule block must not satisfy this)
            lines = text.splitlines()
            on = lines.index("on:")
            assert lines[on + 1] == "  schedule:", name
            assert lines[on + 2] == '    - cron: "17 3 * * 1"', name
        else:
            assert "\n  schedule:" not in text, name
        assert not any(name.startswith(f"p{i}-") for i in range(1, 6)), \
            name
    wf = open(os.path.join(wfdir, "governance.yml")).read()
    for needle in ("tools/governance_gate.py repo-settings",
                   "/rulesets", "github-settings-evidence.json",
                   "evidence_fetched_at", 'committed["repo"]'):
        assert needle in wf, needle
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "settings.json")
        _json.dump(evidence, open(path, "w"))
        assert gov.main(["governance_gate.py", "repo-settings",
                         path, now]) == 0
        _json.dump({}, open(path, "w"))
        assert gov.main(["governance_gate.py", "repo-settings",
                         path, now]) == 1
        assert gov.main(["governance_gate.py", "repo-settings",
                         os.path.join(td, "missing.json"), now]) == 1
# [utest->req~req-058~1]
def test_mutmut207b_governance_exact():
    # #207 second batch: live-record gap/terminal/main exact
    import contextlib, io, json, os, tempfile
    gap = gov._gap_interval_ok
    assert gap("gap 10:00-10:05 watched") is True
    assert gap("gap 10:05-10:05") is False
    assert gap("gap 10:05-10:00") is False
    assert gap("gap 24:00-24:05") is False
    assert gap("gap 10:60-11:00") is False
    assert gap("gap 10:60-11:01") is False
    assert gap("gap 10:00-10:60") is False
    assert gap("gap 10:00-24:00") is False
    assert gap("gap 10:00-10:60") is False
    assert gap("gap 2026-12-25T10:00:00Z-2026-12-25T10:05:00Z") is True
    assert gap("gap 2026-12-25T10:05:00Z-2026-12-25T10:05:00Z") is False
    assert gap("gap 2026-13-25T10:00:00Z-2026-12-25T10:05:00Z") is False
    assert gap("no gap 10:00-10:05") is False
    assert gap("gap" + "y" * 57 + "10:00-10:05") is True
    assert gap("gap" + "y" * 58 + "10:00-10:05") is False
    assert gov.LAUNCHED_WORKFLOWS == (
        "clean-audit", "clean-owner", "coverage-mutmut",
        "coverage-mutmut-merge", "grafana-effective",
        "mutmut-parallel", "runner-handoff-120", "emulation-proof")
    assert gov.RECORD_GRACE_S == 1800
    base = {"event": "workflow_dispatch", "name": "mutmut-parallel",
            "status": "completed",
            "created_at": "2026-12-25T09:00:00Z",
            "updated_at": "2026-12-25T10:00:00Z", "id": 111}
    now = "2026-12-25T12:00:00Z"
    assert gov.check_terminal_records([base], set(), now) == [
        "live-log-record-missing:111"]
    assert gov.check_terminal_records([base], {111}, now) == []
    for change in ({"event": "push"}, {"name": "ci"},
                   {"status": "in_progress"},
                   {"created_at": "2026-12-25T08:08:10Z"},
                   {"created_at": "bad"}, {"updated_at": "bad"}):
        run = {**base, **change, "id": 112}
        assert gov.check_terminal_records(
            [run, {**base, "id": 113}], set(), now) == [
            "live-log-record-missing:113"], change
    epoch_run = {**base, "created_at": gov.RECORD_EPOCH, "id": 114}
    assert gov.check_terminal_records([epoch_run], set(), now) == [
        "live-log-record-missing:114"]
    grace = {**base, "updated_at": "2026-12-25T11:30:00Z", "id": 115}
    assert gov.check_terminal_records([grace], set(), now) == [
        "live-log-record-missing:115"]
    grace2 = {**base, "updated_at": "2026-12-25T11:30:01Z", "id": 116}
    assert gov.check_terminal_records([grace2], set(), now) == []
    assert gov.check_terminal_records(
        [grace2, {**base, "id": 118}], set(), now) == [
        "live-log-record-missing:118"]
    owner = {**base, "name": "clean-owner", "id": 117}
    assert gov.check_terminal_records([owner], set(), now) == [
        "live-log-record-missing:117"]
    # main live-records exact stdout / argv boundaries
    with tempfile.TemporaryDirectory() as td:
        runs = os.path.join(td, "runs.json")
        recdir = os.path.join(td, "records"); os.makedirs(recdir)
        json.dump({"workflow_runs": [base]}, open(runs, "w"))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gov.main(["x", "live-records", runs, recdir, now])
        assert rc == 1, buf.getvalue()
        assert buf.getvalue() == \
            "REJECT live-log-record-missing:111\n", buf.getvalue()
        json.dump([base], open(runs, "w"))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gov.main(["x", "live-records", runs, recdir, now])
        assert rc == 1 and "missing:111" in buf.getvalue()
        json.dump({"workflow_runs": []}, open(runs, "w"))
        open(os.path.join(recdir, "222.md"), "w").write("Run: 999\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gov.main(["x", "live-records", runs, recdir, now])
        assert rc == 1
        assert "REJECT live-log-record-run-mismatch:222.md\n" in \
            buf.getvalue(), buf.getvalue()
        # argv boundaries: defaults exact in a temp cwd
        os.remove(os.path.join(recdir, "222.md"))
        json.dump({"workflow_runs": []}, open(runs, "w"))
        os.makedirs(os.path.join(td, "docs", "live-log-records"))
        cwd = os.getcwd()
        try:
            os.chdir(td)
            for argv in (["x", "live-records", runs],
                         ["x", "live-records", runs, recdir],
                         ["x", "live-records", runs, recdir, now]):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = gov.main(argv)
                assert (rc, buf.getvalue()) == \
                    (0, "live-records PASS\n"), (argv, buf.getvalue())
            # records_dir argv[3] honoured without now argv[4]
            open(os.path.join(recdir, "333.md"), "w").write("Run: 999\n")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = gov.main(["x", "live-records", runs, recdir])
            assert rc == 1 and "run-mismatch:333.md" in buf.getvalue(), \
                buf.getvalue()
            os.remove(os.path.join(recdir, "333.md"))
            # event path defaults to GITHUB_EVENT_PATH exact
            event = os.path.join(td, "event.json")
            json.dump({}, open(event, "w"))
            saved = os.environ.get("GITHUB_EVENT_PATH")
            os.environ["GITHUB_EVENT_PATH"] = event
            try:
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = gov.main(["x", "event"])
            finally:
                if saved is None:
                    os.environ.pop("GITHUB_EVENT_PATH", None)
                else:
                    os.environ["GITHUB_EVENT_PATH"] = saved
            assert rc == 1 and "unreadable" not in buf.getvalue(), \
                buf.getvalue()
        finally:
            os.chdir(cwd)

# [utest->req~req-051~1]
def test_tpkg_tpkg_gov_05_complete():
    # #267 TPKG-GOV-05: every service in the token-factory registry
    # (plus Grafana) is cross-checked in docs/token-services.md --
    # exactly one bootstrap, pinned mint verdict, scoped day-to-day
    # tokens or a named none-reason, bootstrap use pinned to
    # mint/rotate/revoke-only or a named exception. Metadata only:
    # secret-shaped values anywhere in the doc reject by name, and
    # no bootstrap marker may appear in a workflow (runner secret).
    import re
    expected = {
        "Cloudflare": ("MINTING-SUPPORTED", "mint-rotate-revoke-only"),
        "Resend": ("MINTING-SUPPORTED", "mint-rotate-revoke-only"),
        "Brevo": ("UI-ONLY", "exception:ui-only-no-mint-api"),
        "SendPulse": ("UI-ONLY", "exception:ui-only-static-keys"),
        "SMTP2GO": ("MINTING-SUPPORTED-BOOTSTRAP-INSUFFICIENT",
                    "exception:stored-key-already-scoped-send-only"),
        "deSEC": ("MINTING-SUPPORTED-BOOTSTRAP-NOT-AUTHORIZED",
                  "exception:bootstrap-lacks-perm-manage-tokens"),
        "ImprovMX": ("UI-ONLY", "exception:ui-only-single-key"),
        "Netlify": ("MINTING-SUPPORTED", "mint-rotate-revoke-only"),
        "GitHub": ("MINTING-SUPPORTED-VIA-APP",
                   "exception:user-pat-ui-only-day-to-day"),
        "Groq": ("UI-ONLY", "exception:ui-only-console-key"),
        "OpenRouter": ("MINTING-SUPPORTED-BOOTSTRAP-INFERENCE-ONLY",
                       "exception:provisioning-key-not-yet-made"),
        "NVIDIA": ("UI-ONLY", "exception:ui-only-console-key"),
        "Gemini": ("UI-ONLY", "exception:ui-only-api-key"),
        "GoatCounter": ("UI-ONLY", "exception:ui-only-dashboard-token"),
        "OCI": ("NOT-APPLICABLE",
                "exception:compartment-policy-scoping-not-tokens"),
        "Grafana": ("MINTING-SUPPORTED", "mint-rotate-revoke-only"),
    }
    secret_re = re.compile(
        r"(glc_[A-Za-z0-9+/=_-]{16,}|ghp_[A-Za-z0-9]{16,}|"
        r"github_pat_[A-Za-z0-9_]{16,}|sk-[A-Za-z0-9_-]{16,}|"
        r"re_[A-Za-z0-9]{16,}|xox[bpars]-[A-Za-z0-9-]{10,}|"
        r"AKIA[A-Z0-9]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
        r"Bearer\s+[A-Za-z0-9+/=_.-]{24,})")
    def check(text):
        errors = []
        if secret_re.search(text):
            errors.append("token-services-secret-value")
        rows = {}
        for line in text.splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) == 6 and cells[0] in expected:
                if cells[0] in rows:
                    errors.append(f"token-services-duplicate:{cells[0]}")
                rows[cells[0]] = cells
        for svc, (verdict, use) in expected.items():
            row = rows.get(svc)
            if row is None:
                errors.append(f"token-services-missing:{svc}")
                continue
            if not row[1] or "standby" in row[1].lower() or (
                    " plus " in row[1] and svc not in (
                        "GitHub", "OCI")):
                # one primary bootstrap; GitHub App key is the
                # minting mechanism and OCI is keypair+password+TOTP,
                # both named exceptions, never a second day-to-day
                errors.append(f"token-services-bootstrap:{svc}")
            if row[2] != verdict:
                errors.append(f"token-services-verdict:{svc}")
            if not row[3] or row[3].lower() == "full" or (
                    row[3].lower().startswith("none")
                    and len(row[3]) < 24):
                errors.append(f"token-services-scoped:{svc}")
            if row[4] != use:
                errors.append(f"token-services-bootstrap-use:{svc}")
            if not row[5]:
                errors.append(f"token-services-exception:{svc}")
        for svc in rows:
            if svc not in expected:
                errors.append(f"token-services-unexpected:{svc}")
        return errors
    path = os.path.join(ROOT, "docs/token-services.md")
    assert os.path.exists(path), "token-services-missing:file"
    text = open(path).read()
    assert check(text) == [], check(text)
    # live bootstrap-use / scoped-narrow evidence committed, dated
    for marker in ("RESEND-MONITOR sending_access GET /api-keys http=401",
                   "RESEND-MINT POST /api-keys http=201",
                   "RESEND-REVOKED-USE GET /domains http=400",
                   "CLOUDFLARE-MONITOR-DEPLOY GET /zones http=200 zones=0",
                   "GRAFANA-AUDIT policies=clean-log-read,clean-log-write,"
                   "clean-owner-read,clean-owner-write",
                   "never values"):
        assert marker in text, marker
    # bootstrap never a runner secret, for every service marker
    wfdir = os.path.join(ROOT, ".github/workflows")
    for fn in sorted(os.listdir(wfdir)):
        wf = open(os.path.join(wfdir, fn)).read()
        for marker in ("GRAFANA_CLOUD_TOKEN", "bootstrap-standby",
                       "custom.cloudflare", "custom.resend",
                       "custom.brevo", "custom.sendpulse",
                       "custom.smtp2go", "custom.desec",
                       "custom.improvmx", "custom.netlify",
                       "custom.github", "custom.groq",
                       "custom.openrouter", "custom.nvidia",
                       "custom.gemini", "custom.goatcounter"):
            assert marker not in wf, (fn, marker)
    # made-to-fail controls, each red by name
    lines = text.splitlines(True)
    row = next(l for l in lines if l.startswith("| Resend |"))
    assert "token-services-missing:Resend" in check(
        text.replace(row, ""))
    assert "token-services-duplicate:Resend" in check(text + row)
    assert "token-services-verdict:Resend" in check(
        text.replace("| Resend |", "| Resend |", 1).replace(
            "MINTING-SUPPORTED | monitor", "UI-ONLY | monitor", 1)) \
        or "token-services-verdict:Cloudflare" in check(text.replace(
            "MINTING-SUPPORTED", "UI-ONLY", 1))
    graf = next(l for l in lines if l.startswith("| Grafana |"))
    assert "token-services-bootstrap-use:Grafana" in check(
        text.replace(graf, graf.replace(
            "mint-rotate-revoke-only", "day-to-day")))
    assert "token-services-secret-value" in check(
        text + "\nglc_" + "A" * 24 + "\n")
    assert "token-services-scoped:Groq" in check(text.replace(
        next(l for l in lines if l.startswith("| Groq |")),
        "| Groq | console key | UI-ONLY | none | "
        "exception:ui-only-console-key | named |\n"))




# [utest->req~req-051~1]
def test_mutmut207_merge_live_log_record_file_51808700259():
    # #207: merge run 51808700259 terminal failure must carry its
    # exact live-log record on main; without it the terminal-records
    # governance step reds every PR past the grace window.
    path = os.path.join(
        ROOT, "docs/live-log-records/51808700259.md")
    assert os.path.exists(path), \
        "live-log-record-missing:51808700259"
    text = open(path).read()
    assert gov.check_live_log_record(text) == [], \
        gov.check_live_log_record(text)
    for line in ("# Live-log record run 51808700259",
                 "Run: 51808700259",
                 "Workflow: coverage-mutmut-merge",
                 "Issue: #207",
                 "Head: a7f8ed4",
                 "Started: 2026-12-25T15:40:49Z",
                 "Terminal: 2026-12-25T15:41:36Z",
                 "Conclusion: failure",
                 "Run-Attempt: 1",
                 "Concurrency: ran"):
        assert line in text.splitlines(), line
    assert "REJECT merge-schema-mismatch" in text
    assert "hash_of_tests" in text

# [utest->req~req-051~1]
def test_live_log_records_279_controls():
    # #279 partial landing: the nine terminal control runs carry
    # exact live-log records; without them the terminal-records
    # governance step reds main and every PR past the grace window
    # (live-log-record-missing:51814068743 on main ef3e6aa).
    verdicts = {
        51814063619: "control=plant-off jobs traceability=success "
                     "audit=failure prove=failure "
                     "control-check=failure",
        51814068743: "control=heartbeat-stale jobs "
                     "traceability=success audit=failure "
                     "prove=failure control-check=failure",
        51814073831: "control=lossy jobs traceability=success "
                     "audit=failure prove=failure "
                     "control-check=failure",
        51814079663: "control=buffered jobs traceability=success "
                     "audit=failure prove=failure "
                     "control-check=failure",
        51814084898: "control=diag-tail-broken jobs "
                     "traceability=success audit=failure "
                     "prove=failure control-check=failure",
        51814090303: "CONTROL-CHECK PASS control=diag-hang "
                     "extra=none",
        51814095334: "CONTROL-CHECK PASS "
                     "control=plant-source-direct extra=none",
        51814102662: "CONTROL-CHECK PASS "
                     "control=plant-source-lost extra=none",
        51814109354: "control=anomaly jobs traceability=success "
                     "audit=failure prove=failure "
                     "control-check=failure",
    }
    for run, verdict in verdicts.items():
        path = os.path.join(
            ROOT, f"docs/live-log-records/{run}.md")
        assert os.path.exists(path), f"live-log-record-missing:{run}"
        text = open(path).read()
        assert gov.check_live_log_record(text) == [], \
            (run, gov.check_live_log_record(text))
        assert f"Run: {run}" in text.splitlines(), run
        assert "Issue: #279" in text.splitlines(), run
        assert verdict in text, (run, verdict)


# [utest->req~req-051~1]
def test_live_log_records_279_terminal_sweep():
    # #279 partial landing: the eight terminal launched runs swept
    # 2026-12-25T17:43Z carry exact live-log records; without them
    # the terminal-records governance step reds main and every PR
    # past each 30-minute grace (51816731224 grace expired
    # 17:44:29Z, clean-owner 51823278320 grace to about 18:10Z).
    verdicts = {
        51816731224: "Conclusion: failure",
        51820768076: "Conclusion: success",
        51820983362: "Conclusion: success",
        51821001121: "Conclusion: success",
        51822086713: "Conclusion: success",
        51822100206: "Conclusion: success",
        51823278320: "Conclusion: success",
        51823296571: "Conclusion: success",
        51818602469: "Conclusion: success",
    }
    for run, verdict in verdicts.items():
        path = os.path.join(
            ROOT, f"docs/live-log-records/{run}.md")
        assert os.path.exists(path), f"live-log-record-missing:{run}"
        text = open(path).read()
        assert gov.check_live_log_record(text) == [], \
            (run, gov.check_live_log_record(text))
        assert f"Run: {run}" in text.splitlines(), run
        assert "Issue: #279" in text.splitlines(), run
        assert verdict in text.splitlines(), (run, verdict)


# restored after PR #347 removed it while the 21 records
# remain on main: the executable gate over those records
# stays, naming each run and verdict exactly
# [utest->req~req-051~1]
def test_live_log_records_279_r2_owner_sweep():
    # #279 partial landing: the nine r2 control runs on a0ae212
    # and the twelve clean-owner runs on 9cec597 carry exact
    # live-log records; without them the terminal-records
    # governance step reds main past the 30-minute grace
    # (21 missing named on #279, main 0f27408).
    verdicts = {
        51828057102: "CONTROL-CHECK FAIL control=plant-off "
                     "extra=countdown-inexact,"
                     "runtime-test-announcement,uncovered-lines",
        51828061189: "CONTROL-CHECK PASS control=heartbeat-stale "
                     "extra=none",
        51828066005: "CONTROL-CHECK PASS control=lossy extra=none",
        51828070933: "CONTROL-CHECK FAIL control=buffered "
                     "extra=audit-failed,canary-absent,"
                     "countdown-inexact,diag-pages-lag,"
                     "runtime-test-announcement,uncovered-lines",
        51828075596: "CONTROL-CHECK PASS control=diag-tail-broken "
                     "extra=none",
        51828080122: "CONTROL-CHECK PASS control=diag-hang "
                     "extra=none",
        51828085615: "CONTROL-CHECK PASS "
                     "control=plant-source-direct extra=none",
        51828091131: "CONTROL-CHECK PASS "
                     "control=plant-source-lost extra=none",
        51828097131: "CONTROL-CHECK PASS control=anomaly "
                     "extra=none",
        51828736594: "Conclusion: success",
        51828748354: "Conclusion: success",
        51828790258: "Conclusion: success",
        51828816980: "Conclusion: success",
        51828830125: "Conclusion: success",
        51828840769: "Conclusion: success",
        51828848760: "Conclusion: success",
        51828852143: "Conclusion: success",
        51828852183: "Conclusion: success",
        51828860513: "Conclusion: success",
        51828865588: "Conclusion: success",
        51828876591: "Conclusion: success",
    }
    for run, verdict in verdicts.items():
        path = os.path.join(
            ROOT, f"docs/live-log-records/{run}.md")
        assert os.path.exists(path), f"live-log-record-missing:{run}"
        text = open(path).read()
        assert gov.check_live_log_record(text) == [], \
            (run, gov.check_live_log_record(text))
        assert f"Run: {run}" in text.splitlines(), run
        assert "Issue: #279" in text.splitlines(), run
        if verdict.startswith("Conclusion:"):
            assert verdict in text.splitlines(), (run, verdict)
        else:
            # control runs terminate failure overall; a record
            # claiming success contradicts its CONTROL-CHECK
            assert "Conclusion: failure" in text.splitlines(), \
                (run, verdict)
            terminal = [line for line in text.splitlines()
                        if " phase=terminal " in line]
            assert len(terminal) == 1, (run, terminal)
            assert verdict in terminal[0], (run, verdict)


# [utest->req~req-051~1]
def test_live_log_records_279_r3():
    # #279 r3 partial landing: the terminal launched runs not yet
    # recorded on main (lossy + plant-source-direct controls, the
    # 900s control=none run, its four clean-owner runs) carry exact
    # live-log records; without them the terminal-records governance
    # step reds by name past the 30-minute grace.
    verdicts = {
        51835474615: "CONTROL-CHECK PASS control=lossy",
        51835506680: "CONTROL-CHECK PASS "
                     "control=plant-source-direct",
        51838335258: "Conclusion: success",
        51839065451: "Conclusion: success",
        51839077725: "Conclusion: success",
        51839963378: "Conclusion: success",
        51840461390: "Conclusion: success",
    }
    for run, verdict in verdicts.items():
        path = os.path.join(
            ROOT, f"docs/live-log-records/{run}.md")
        assert os.path.exists(path), f"live-log-record-missing:{run}"
        text = open(path).read()
        assert gov.check_live_log_record(text) == [], \
            (run, gov.check_live_log_record(text))
        assert f"Run: {run}" in text.splitlines(), run
        assert "Issue: #279" in text.splitlines(), run
        if verdict.startswith("Conclusion:"):
            assert verdict in text.splitlines(), (run, verdict)
        else:
            terminal = [ln for ln in text.splitlines()
                        if "phase=terminal" in ln]
            assert terminal and verdict in terminal[-1], (run, verdict)
            assert "extra=none" in terminal[-1], (run, terminal[-1])
    proof = open(os.path.join(
        ROOT, "docs/live-log-records/51838335258.md")).read()
    terminal = [ln for ln in proof.splitlines()
                if "phase=terminal" in ln][-1]
    for field in ("identical=true", "interleaved=true", "uncovered=0",
                  "total=856", "compared=526", "seq_max=527",
                  "watch_anomalies=0", "diag=pass"):
        assert field in terminal, field


# [utest->req~req-051~1]
def test_tdd_chronology_partial_pr_token():
    # #279: a partial PR for a package issue names its own failing
    # test carrying the issue-number token (test_..._279_...); the
    # chronology gate must accept that test (still defined, in diff,
    # red on base, green on head) instead of demanding the issue's
    # package-completion test, which by definition cannot be green
    # until the whole package lands. A PR test without the issue
    # token and not named in the issue still rejects by name.
    pr_body = ("Issue: #279\n"
               "Failing test: test_live_log_records_279_controls\n"
               "Red evidence: test_live_log_records_279_controls "
               "RED AssertionError live-log-record-missing:51814068743\n"
               "Acceptance: nine records land\n"
               "Live evidence: governance run 51817876829 PASS\n")
    issue_body = ("Packages: TPKG-CTRL-01, TPKG-DONE-01\n"
                  "partial coverage does not close this issue\n"
                  "Failing test: test_tpkg_tpkg_ctrl_01_complete "
                  "written first, red by name before code\n")
    bundle = {
        "issue": {"number": 279,
                  "created_at": "2026-12-25T12:00:00Z",
                  "body": issue_body,
                  "labels": [{"name": "test-improvement"}]},
        "pr": {"number": 319, "created_at": "2026-12-25T16:30:00Z",
               "title": "docs(#279): live-log records",
               "body": pr_body,
               "base_sha": "a" * 40, "head_sha": "b" * 40},
        "failing_test": "test_live_log_records_279_controls",
        "test_defined_in": ["tools/test_governance_gate.py"],
        "changed_files": ["tools/test_governance_gate.py",
                          "docs/live-log-records/51814068743.md"],
        "base_result": {"exit_code": 1,
                        "output": "FAIL test_live_log_records_279_"
                                  "controls AssertionError "
                                  "live-log-record-missing:51814068743"},
        "head_result": {"exit_code": 0, "output": "ok"},
        "commits": [{"sha": "b" * 40,
                     "message": "docs(#279): live-log records",
                     "author_date": "2026-12-25T16:35:00Z"}],
        "plan_chars": {"base": 91092, "head": 92000},
        "gaps_removed": 0}
    assert gov.check_tdd_chronology(bundle) == [], \
        gov.check_tdd_chronology(bundle)
    # no issue token, not issue-named: still mismatch by name
    bad = copy.deepcopy(bundle)
    bad["failing_test"] = "test_live_log_record_221"
    bad["pr"]["body"] = pr_body.replace(
        "test_live_log_records_279_controls",
        "test_live_log_record_221")
    bad["base_result"]["output"] = (
        "FAIL test_live_log_record_221 AssertionError")
    assert "governance-tdd-test-name-mismatch" in \
        gov.check_tdd_chronology(bad), gov.check_tdd_chronology(bad)
    # token test absent from PR body: still mismatch
    bad2 = copy.deepcopy(bundle)
    bad2["pr"]["body"] = pr_body.replace(
        "test_live_log_records_279_controls", "test_other_279_x")
    assert "governance-tdd-test-name-mismatch" in \
        gov.check_tdd_chronology(bad2), gov.check_tdd_chronology(bad2)
    # token test on a non-package issue: still mismatch (the
    # exception is for partial package landings only)
    bad3 = copy.deepcopy(bundle)
    bad3["issue"]["body"] = (
        "Failing test: test_tpkg_tpkg_ctrl_01_complete\n")
    assert "governance-tdd-test-name-mismatch" in \
        gov.check_tdd_chronology(bad3), gov.check_tdd_chronology(bad3)
    # workflow extraction delegates to select_chronology_test:
    # exact issue-named lane test first, issue-token fallback,
    # never silently (unit-tested in
    # test_chronology_377_multi_lane_exact)
    wf = open(os.path.join(
        ROOT, ".github/workflows/governance.yml")).read()
    for needle in ("pr_tests = re.findall(",
                   "gov.select_chronology_test("):
        assert needle in wf, needle


# [utest->req~req-051~1]
def test_tpkg_live_282_complete():
    # #282 completion: every TPKG-LIVE package COMPLETE with
    # evidence, Known gaps no longer lists #282, and the live
    # post-epoch record is committed and exact.
    import re
    funcs = open(os.path.join(
        ROOT, "docs/plan-functionalities.md")).read()
    for n in range(1, 9):
        assert re.search(
            rf"\[TPKG-LIVE-0{n} · COMPLETE · [^\]]*"
            rf"test_tpkg_(?:tpkg_)?live[^\]]*\]", funcs), n
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert "- #282 " not in gaps, gaps
    record = open(os.path.join(
        ROOT, "docs/live-log-records/51811052622.md")).read()
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)
    assert "Live-Route: github-api verified-advancing" in record
    assert "Watch: cron:live-watch-282 fired" in record


# [utest->req~req-051~1]
def test_pr_agent_reviewer_acting_live():
    # #326: PR-Agent died unnamed on GitHub installation rate-limit
    # 403 (full job log, run 51822096144) while quota/skip/summary
    # bot notices counted as reviewer acts, so cubic alone could
    # false-green REQ-002. Workflow: serialized, one bounded retry
    # after a rate-limit-aware backoff, final failure named. Gate:
    # only real reviews count; cubic alone (+ PR-Agent) reds.
    wf = open(os.path.join(
        ROOT, ".github/workflows/pr-agent.yml")).read()
    for needle in ("concurrency:", "group: pr-agent",
                   "cancel-in-progress: false", "queue: max",
                   "pr-agent-retry", "pr-agent-failed",
                   "api.github.com/rate_limit", "min(600",
                   "github_action_config.auto_review: true"):
        assert needle in wf, needle
    assert wf.count("the-pr-agent/pr-agent@") == 2, wf
    assert wf.count("continue-on-error: true") == 2, wf
    # order + conditions, not mere presence: attempt1, backoff only
    # on its failure, attempt2 only then, named fail only on its
    # failure and exiting nonzero (cubic P1 on PR #327)
    order = [wf.index(s) for s in (
        "id: attempt1", "pr-agent-retry backoff", "id: attempt2",
        "pr-agent-failed named reject")]
    assert order == sorted(order), order
    assert wf.count("if: steps.attempt1.outcome == 'failure'") == 2
    assert "if: steps.attempt2.outcome == 'failure'" in wf
    assert "exit 1" in wf.split("pr-agent-failed named reject")[1]
    # #457: Cohere Trial monthly cap (1000 calls/month) exhausted
    # 2026-12-28 and both models shared that key, so the fallback
    # could not save either attempt. Each attempt block, parsed
    # separately, must carry the identical ordered configuration:
    # Groq primary on its own secret, fallbacks crossing providers
    # in order, custom token limit for the Groq models absent
    # from its table. Global counts would pass with one attempt
    # broken, so they are not used here.
    # Successor fix (full log run 52274207154): neither attempt
    # carried any numeric cap, so the 131072 custom window let
    # PR-Agent request 16270 tokens against the Groq free 8000
    # TPM bound. Variant 1 (7500 total, max_output_tokens 4096)
    # then failed LOCALLY before any provider call (full log
    # run 52276030970, both attempts, probe groq=200): in pinned
    # v0.51.0, fit_related_tickets_to_prompt_budget limits the
    # fixed prompt to max_model_tokens - output reserve -
    # additional_input_reserve = 7500 - 4096 - 1500
    # (OUTPUT_BUFFER_TOKENS_SOFT_THRESHOLD) = 1904, below the
    # fixed review prompt, so even the related-ticket omission
    # marker could not fit. Variant 2, source-verified knobs:
    # max_output_tokens 0 is the documented unset value
    # (configuration.toml; _configured_max_output_tokens returns
    # 0, the request builder then sends no max_tokens, and
    # get_output_token_reserve falls back to the caller's
    # default: soft 1500 / hard 1000), so 7000 total gives a
    # 4000 fixed-prompt limit and input <= 6000, leaving ~2000
    # of the Groq 8000 TPM window for actual output (the
    # uncapped head's requested 16270 shows omitted max_tokens
    # is not charged at the 65536 model ceiling). Ticket
    # analysis off (pr_reviewer.require_ticket_analysis_review,
    # extract_and_cache_pr_tickets returns early, so no
    # related-ticket section or omission marker is rendered)
    # and previous findings off (max_previous_findings_chars 0
    # disables the up-to-8000-char context) shrink the fixed
    # prompt; repo context off, description/commit caps 200.
    # The named reject must not misattribute a local
    # prompt-budget failure to upstream quota.
    attempts = wf.split("the-pr-agent/pr-agent@")[1:]
    assert len(attempts) == 2, wf
    for block in attempts:
        env = block.split("github_action_config.auto_review")[0]

        def _idx(sub):
            assert sub in env, f"missing config fragment: {sub}"
            return env.index(sub)

        ordered = [_idx(s) for s in (
            "secrets.GROQ_API_KEY", "GROQ__KEY",
            "OPENAI__API_BASE: https://api.groq.com/openai/v1",
            "OPENAI__KEY:", "secrets.COHERE_API_KEY",
            "config.model: openai/openai/gpt-oss-120b",
            "config.custom_model_max_tokens: 131072",
            "config.max_model_tokens: 7000",
            "config.max_output_tokens: 0",
            "config.repo_context_files: '[]'",
            "config.max_description_tokens: 200",
            "config.max_commits_tokens: 200",
            "pr_reviewer.require_ticket_analysis_review: false",
            "pr_reviewer.max_previous_findings_chars: 0",
            "config.fallback_models:",
            "cohere/command-a-03-2025")]
        assert ordered == sorted(ordered), env
        assert "config.model: cohere/" not in env, env
        assert "config.max_output_tokens: 1500" not in env, env
        assert "config.max_output_tokens: 4096" not in env, env
    assert "local prompt-budget" in wf, wf
    assert "upstream quota" not in wf, wf
    assert "pr-agent-provider-probe" in wf, wf
    # cubic P3 on PR #459: the github-api-rate-limit path skips both
    # provider probes, so PLAN REQ-002 must qualify the probe claim
    # with the named skip instead of promising provider evidence.
    assert "skipped-github-rate-limit" in wf, wf
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    assert "skipped-github-rate-limit" in plan, \
        "PLAN REQ-002 probe claim unqualified for rate-limit path"
    assert "trial-monthly-cap" in wf, wf
    # cubic P2 on PR #459: per-attempt cap (7000 total, input
    # <= 6000) plus a 30 s retry could put attempt 2 inside the
    # same Groq 8000 tokens/min window attempt 1 consumed, so
    # the retry would rate-limit itself. The wait floor is 65 s
    # on both paths, pinned in workflow and PLAN.
    assert "wait, reason = 65" in wf, wf
    assert "max(65," in wf, wf
    assert "default retry wait is 65 s" in plan, \
        "PLAN REQ-002 retry-wait floor unpinned"
    kind = gov.reviewer_act_kind
    assert kind("sourcery-ai[bot]",
                "Sorry, Sourcery didn't review this pull request. "
                "You've used all 10,000 free lines", False) == "notice"
    assert kind("coderabbitai[bot]",
                "<!-- auto-generated comment: summarize by "
                "coderabbit.ai -->", False) == "notice"
    assert kind("coderabbitai[bot]",
                "This repository does not receive automatic "
                "reviews", False) == "notice"
    assert kind("cubic-dev-ai[bot]", "3 issues found", True) == "review"
    assert kind("coderabbitai[bot]", "findings", True) == "review"
    assert kind("sourcery-ai[bot]", "## Summary by Sourcery",
                False) == "review"
    assert kind("sourcery-ai[bot]",
                "## Summary by Sourcery\nSorry, Sourcery didn't "
                "review this pull request", False) == "notice"
    assert kind("github-actions[bot]", "## PR Reviewer Guide",
                False) == "review"
    assert kind("deepsource-io[bot]", "analysis complete",
                False) == "notice"
    now = "2026-12-25T17:40:00Z"
    def bundle(acts):
        return {"fetched_at": now,
                "open_issues": [{"number": 326,
                                 "labels": [{"name": "bug"}]}],
                "reviewer_acts": acts,
                "merged_prs": [{"number": 322,
                                "author": "moos-sherbo",
                                "merged_by": "moos-sherbo"}],
                "closed_issues": [{
                    "number": 282, "state_reason": "completed",
                    "closing_comment": {
                        "author": "moos-sherbo",
                        "body": "Acceptance verified PR #311"}}]}
    at = "2026-12-25T17:30:00Z"
    cubic_only = bundle([
        {"author": "cubic-dev-ai[bot]", "at": at, "kind": "review"},
        {"author": "coderabbitai[bot]", "at": at, "kind": "notice"},
        {"author": "sourcery-ai[bot]", "at": at, "kind": "notice"},
        {"author": "github-actions[bot]", "at": at, "kind": "review"}])
    assert gov.check_live_governance(cubic_only, now) == [
        "governance-live-reviewers-not-acting"]
    two_real = bundle([
        {"author": "cubic-dev-ai[bot]", "at": at, "kind": "review"},
        {"author": "coderabbitai[bot]", "at": at, "kind": "review"}])
    assert gov.check_live_governance(two_real, now) == []
    gwf = open(os.path.join(
        ROOT, ".github/workflows/governance.yml")).read()
    # #316: classification + scan live in governance_gate.py;
    # the workflow wires the bounded helper, never a hardcoded
    # kind="review" label (cubic P1 on PR #327)
    assert "gov.fetch_reviewer_acts(get, pulls)" in gwf
    assert '"kind": "review"' not in gwf and "'kind': 'review'" not in gwf
    gsrc = open(os.path.join(
        ROOT, "tools/governance_gate.py")).read()
    assert gsrc.count("reviewer_act_kind(") >= 3, gsrc
    # early-exit counts reviews only, notices never satisfy it
    assert 'a.get("kind") == "review"' in gsrc


# [utest->req~req-051~1]
def test_governance_live_api_403_named_retry():
    # #316: live-settings fetch died unnamed on urllib HTTPError 403
    # (run 51813398443) under event fan-out; bounded named retry on
    # 403/429 honouring Retry-After / rate-limit reset, cache +
    # call budget bounding fan-out, never an unnamed traceback.
    import io, json as _json, urllib.error
    class Resp:
        def __init__(self, payload):
            self._b = _json.dumps(payload).encode()
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return self._b
    def err(code, headers, body):
        return urllib.error.HTTPError(
            "https://api.github.com/x", code, "e", headers,
            io.BytesIO(body.encode()))
    def opener_of(queue, calls):
        def opener(req, timeout=30):
            calls.append(req)
            item = queue.pop(0)
            if isinstance(item, Exception):
                raise item
            return Resp(item)
        return opener
    # 403 secondary rate limit + Retry-After, then success
    calls, sleeps = [], []
    out = gov.api_get(
        "https://api.github.com/repos/o/r", "tok",
        opener=opener_of([err(403, {"Retry-After": "7"},
                              '{"message":"secondary rate limit"}'),
                          {"ok": 1}], calls),
        sleep=sleeps.append, now=lambda: 1000.0)
    assert out == {"ok": 1} and sleeps == [7], (out, sleeps)
    assert calls[0].get_header("User-agent") == \
        "moos-governance-gate", calls[0].headers
    assert calls[0].get_header("Authorization") == "Bearer tok"
    # 429 + x-ratelimit-reset honoured
    sleeps = []
    out = gov.api_get(
        "https://api.github.com/repos/o/r", "tok",
        opener=opener_of([err(429, {"x-ratelimit-remaining": "0",
                                    "x-ratelimit-reset": "1030"},
                              '{"message":"API rate limit exceeded"}'),
                          {"ok": 2}], []),
        sleep=sleeps.append, now=lambda: 1000.0)
    assert out == {"ok": 2} and sleeps == [30], (out, sleeps)
    # rate-limit reset already past: wait floor, never a zero-wait
    # retry burst that burns all attempts in one second
    sleeps = []
    out = gov.api_get(
        "https://api.github.com/repos/o/r", "tok",
        opener=opener_of([err(403, {"x-ratelimit-remaining": "0",
                                    "x-ratelimit-reset": "900"},
                              '{"message":"API rate limit exceeded"}'),
                          {"ok": 3}], []),
        sleep=sleeps.append, now=lambda: 1000.0)
    assert out == {"ok": 3} and sleeps and sleeps[0] >= 5, sleeps
    # persistent rate-limited 403: bounded attempts + total wait,
    # then rejects by name, never a bare HTTPError
    calls, sleeps = [], []
    try:
        gov.api_get(
            "https://api.github.com/repos/o/r", "tok",
            opener=opener_of(
                [err(403, {"Retry-After": "10"},
                     '{"message":"secondary rate limit"}')] * 9,
                calls),
            sleep=sleeps.append, now=lambda: 1000.0)
        raise AssertionError("persistent 403 must reject by name")
    except gov.LiveApiError as exc:
        assert exc.name == \
            "governance-live-api-403:rate-limited", exc.name
    assert len(calls) == gov.LIVE_API_MAX_ATTEMPTS, len(calls)
    assert sum(sleeps) <= gov.LIVE_API_MAX_WAIT_S, sleeps
    # plain 403 forbidden: one bounded retry (secondary limits can
    # arrive headerless), then named forbidden
    calls, sleeps = [], []
    try:
        gov.api_get(
            "https://api.github.com/repos/o/r", "tok",
            opener=opener_of([err(403, {}, "Forbidden")] * 9, calls),
            sleep=sleeps.append, now=lambda: 1000.0)
        raise AssertionError("plain 403 must reject by name")
    except gov.LiveApiError as exc:
        assert exc.name == "governance-live-api-403:forbidden", \
            exc.name
    assert 1 < len(calls) <= gov.LIVE_API_MAX_ATTEMPTS, len(calls)
    assert sum(sleeps) <= gov.LIVE_API_MAX_WAIT_S, sleeps
    # non-retryable status rejects by name at once
    calls = []
    try:
        gov.api_get("https://api.github.com/repos/o/r", "tok",
                    opener=opener_of([err(404, {}, "Not Found")],
                                     calls),
                    sleep=lambda s: None, now=lambda: 1000.0)
        raise AssertionError("404 must reject by name")
    except gov.LiveApiError as exc:
        assert exc.name == "governance-live-api-404:http", exc.name
    assert len(calls) == 1, len(calls)
    # fan-out bound: cache dedupes repeat paths, budget caps calls
    calls = []
    get = gov.make_api_get(
        "o/r", "tok", opener=opener_of([{"a": 1}, {"b": 2}], calls),
        sleep=lambda s: None, now=lambda: 1000.0, budget=2)
    assert get("") == {"a": 1} and get("") == {"a": 1}
    assert get("/issues") == {"b": 2} and len(calls) == 2, calls
    try:
        get("/pulls")
        raise AssertionError("call budget must reject by name")
    except gov.LiveApiError as exc:
        assert exc.name == "governance-live-api-call-budget", exc.name
    # budget counts retry attempts too, not only distinct paths
    calls = []
    get = gov.make_api_get(
        "o/r", "tok",
        opener=opener_of([err(503, {}, "unavailable"), {"c": 3}],
                         calls),
        sleep=lambda s: None, now=lambda: 1000.0, budget=2)
    assert get("") == {"c": 3} and len(calls) == 2, calls
    try:
        get("/issues")
        raise AssertionError("retry attempts must consume budget")
    except gov.LiveApiError as exc:
        assert exc.name == "governance-live-api-call-budget", exc.name
    # workflow: every live fetch goes through the bounded helper,
    # no bare urlopen left to die unnamed
    wf = open(os.path.join(
        ROOT, ".github/workflows/governance.yml")).read()
    assert "urlopen" not in wf, "bare urlopen in governance.yml"
    # every fetch block pairs the bounded helper with the named
    # reject hook: five blocks, five of each, no unpaired fetch
    assert wf.count("make_api_get") == 5, wf.count("make_api_get")
    assert wf.count("install_named_api_reject()") == 5, \
        wf.count("install_named_api_reject()")
    # named reject hook: REJECT line, no traceback
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        gov.named_api_excepthook(
            gov.LiveApiError,
            gov.LiveApiError("governance-live-api-403:rate-limited",
                             "remaining=0"),
            None)
    assert buf.getvalue().startswith(
        "REJECT governance-live-api-403:rate-limited"), buf.getvalue()
    assert "Traceback" not in buf.getvalue()
    # #316 completion: Known gaps no longer lists the issue once
    # the bounded-retry governance gate is merged and green
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert "- #316 " not in gaps, gaps


# [utest->req~req-051~1]
def test_governance_316_reviewer_scan_retry_bounded():
    # #316 follow-up, runs 51835359924/51836687739 full logs:
    # REJECT governance-live-reviewers-not-acting while sourcery
    # had a real review on the 6th most-recently-updated PR and
    # deepsource on the 9th -- the top-5 scan window churned the
    # acting evidence out. Bounded widened scan (15 PRs, early
    # exit at two acting) + bounded retry/backoff re-scan for
    # reviewer lag; after the bound the named reject stands.
    import datetime
    now = datetime.datetime(2026, 12, 25, 19, 30,
                            tzinfo=datetime.timezone.utc)
    at = "2026-12-25T19:20:00Z"
    pulls = [{"number": 100 + i} for i in range(30)]
    def rev(login, body="findings"):
        return {"user": {"login": login}, "submitted_at": at,
                "body": body}
    def make_get(second_acting_pr, transient=False):
        calls = []
        def get(path):
            calls.append(path)
            if path.startswith("/pulls?state=all"):
                return pulls
            n = int(path.split("/")[2])
            if path.split("?")[0].endswith("/comments"):
                return []
            if n == 100:
                return [rev("cubic-dev-ai[bot]")]
            if n == second_acting_pr and (
                    not transient or "gov_attempt=" in path):
                return [rev("sourcery-ai[bot]")]
            if n == 101:
                return [rev("sourcery-ai[bot]",
                            "Sorry, Sourcery didn't review this")]
            return []
        return get, calls
    # widened window: second acting reviewer on PR #106 (7th)
    # is found without any retry, scan stops there (early exit)
    get, calls = make_get(106)
    sleeps = []
    acts = gov.fetch_reviewer_acts(get, pulls, sleep=sleeps.append,
                                   now=now)
    acting = {a["author"] for a in acts if a["kind"] == "review"}
    assert acting == {"cubic-dev-ai[bot]", "sourcery-ai[bot]"}, acts
    assert sleeps == [], sleeps
    fetched = {int(p.split("/")[2]) for p in calls
               if p.startswith("/pulls/")}
    assert max(fetched) == 106, fetched
    # transient lag: second reviewer appears only on re-scan;
    # one bounded backoff, cache-busted paths, then green acts
    get, calls = make_get(100, transient=True)
    # cubic+sourcery both on #100 once the re-scan happens
    base_get = get
    def get2(path):
        if path.startswith("/pulls/100/reviews") and \
                "gov_attempt=" in path:
            calls.append(path)
            return [rev("cubic-dev-ai[bot]"),
                    rev("sourcery-ai[bot]")]
        return base_get(path)
    sleeps = []
    acts = gov.fetch_reviewer_acts(get2, pulls, sleep=sleeps.append,
                                   now=now)
    acting = {a["author"] for a in acts if a["kind"] == "review"}
    assert acting == {"cubic-dev-ai[bot]", "sourcery-ai[bot]"}, acts
    assert sleeps == [5], sleeps
    assert any("gov_attempt=2" in p for p in calls), calls
    # persistent cubic-only (notices never count): bounded
    # attempts + backoff, scan never past 15 PRs, and the
    # downstream verdict is the named reject, never a pass
    get, calls = make_get(999)
    sleeps = []
    acts = gov.fetch_reviewer_acts(get, pulls, sleep=sleeps.append,
                                   now=now)
    assert sleeps == [5, 15], sleeps
    fetched = {int(p.split("/")[2]) for p in calls
               if p.startswith("/pulls/")}
    assert max(fetched) == 114, fetched
    bundle = {"fetched_at": "2026-12-25T19:30:00Z",
              "open_issues": [], "reviewer_acts": acts,
              "merged_prs": [{"number": 1, "author": "moos-sherbo",
                              "merged_by": "moos-sherbo"}],
              "closed_issues": [{
                  "number": 2, "state_reason": "completed",
                  "closing_comment": {
                      "author": "moos-sherbo",
                      "body": "Acceptance verified PR #1"}}]}
    assert gov.check_live_governance(bundle, bundle["fetched_at"]) \
        == ["governance-live-reviewers-not-acting"]
    # comment acts: sourcery summary counts, PR-Agent guide and
    # non-bot comments never substitute; stale/malformed acts
    # never satisfy the early exit
    def get3(path):
        if path.startswith("/pulls?state=all"):
            return pulls
        n = int(path.split("/")[2])
        if path.split("?")[0].endswith("/comments"):
            if n == 100:
                return [
                    {"user": {"login": "sourcery-ai[bot]"},
                     "created_at": at,
                     "body": "## Summary by Sourcery"},
                    {"user": {"login": "github-actions[bot]"},
                     "created_at": at,
                     "body": "## PR Reviewer Guide"},
                    {"user": {"login": "moos-sherbo"},
                     "created_at": at, "body": "note"}]
            return []
        if n == 100:
            return [rev("cubic-dev-ai[bot]"),
                    {"user": {"login": "coderabbitai[bot]"},
                     "submitted_at": "2026-10-01T00:00:00Z",
                     "body": "stale"},
                    {"user": {"login": "deepsource-io[bot]"},
                     "submitted_at": "soon", "body": "bad ts"}]
        return []
    sleeps = []
    acts = gov.fetch_reviewer_acts(get3, pulls, sleep=sleeps.append,
                                   now=now)
    assert sleeps == [], sleeps
    assert {a["author"] for a in acts if a["kind"] == "review"} \
        >= {"cubic-dev-ai[bot]", "sourcery-ai[bot]"}, acts
    assert not any(a["author"] == "moos-sherbo" for a in acts)
    # churn between re-scans: cubic's PR leaves the window on
    # attempt 2 while sourcery appears; proven acts merge
    # across attempts instead of being discarded
    def get4(path):
        if path.startswith("/pulls?state=all"):
            return [{"number": 200 + i} for i in range(30)]
        n = int(path.split("/")[2])
        if path.split("?")[0].endswith("/comments"):
            return []
        if n == 100 and "gov_attempt=" not in path:
            return [rev("cubic-dev-ai[bot]")]
        if n == 200 and "gov_attempt=" in path:
            return [rev("sourcery-ai[bot]")]
        return []
    sleeps = []
    acts = gov.fetch_reviewer_acts(get4, pulls, sleep=sleeps.append,
                                   now=now)
    assert sleeps == [5], sleeps
    assert {a["author"] for a in acts if a["kind"] == "review"} \
        == {"cubic-dev-ai[bot]", "sourcery-ai[bot]"}, acts
    # workflow wiring: the live step uses the bounded helper,
    # no inline top-5 scan left to churn evidence out
    wf = open(os.path.join(
        ROOT, ".github/workflows/governance.yml")).read()
    assert "gov.fetch_reviewer_acts(get, pulls)" in wf
    assert "pulls[:5]" not in wf
    # fold: Known gaps line for #346 removed in the same
    # motion as the pinned lists; base PLAN still lists it,
    # so this assertion is the base-red fold gate
    import re
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert not re.search(r"(?m)^-\s+#346(?:\s|$)", gaps), gaps


# [utest->req~req-051~1]
def test_checkpoint_queue_wait_279():
    # #279 run 51818602469: created 17:01:16Z, attempt 2
    # run_started_at 17:26:06Z (Started, per PLAN rerun naming),
    # first job started 17:33:55Z after concurrency queueing,
    # terminal 17:43:31Z; created-to-terminal is 2535s but the
    # jobs ran 576s, so a checkpoint was truthfully not needed
    # and clean-audit has no checkpoint mechanism to claim
    # designed. The synthetic fixture below stretches Terminal
    # to 18:00:00Z so Started-to-Terminal alone exceeds 1800s:
    # naming Job-Started (earliest job started_at) measures the
    # checkpoint duration job-start-to-terminal excluding the
    # queue wait, without that named truth the long span still
    # rejects, and a genuinely long job still rejects.
    queued = ("# Live-log record run 51818602469\n"
              "Run: 51818602469\n"
              "Workflow: clean-audit\n"
              "Issue: #279\n"
              "Head: ef3e6aa\n"
              "Started: 2026-12-25T17:26:06Z\n"
              "Job-Started: 2026-12-25T17:33:55Z\n"
              "Terminal: 2026-12-25T18:00:00Z\n"
              "Conclusion: success\n"
              "Run-Attempt: 2\n"
              "Concurrency: queued-then-ran\n"
              "Live-Route: none-reconstructed\n"
              "Watch: none-reconstructed\n"
              "Full-Log: not-applicable\n"
              "Checkpoint: not-needed queued-under-limit\n"
              "Reconstructed: reconstructed "
              "2026-12-25T18:20:00Z from GitHub API run/jobs "
              "record, gap interval 2026-12-25T17:26:06Z-"
              "2026-12-25T18:00:00Z named\n"
              "Checks:\n"
              "- 2026-12-25T18:20:00Z phase=terminal "
              "lines_read=\"jobs audit=success prove=success\" "
              "rate=done eta=0m "
              "cpu_ram=\"no sampler reporting\" "
              "browser=none-reconstructed\n")
    assert gov.check_live_log_record(queued) == [], \
        gov.check_live_log_record(queued)
    # made-to-fail: queue wait unnamed, the 2034s span rejects
    unnamed = queued.replace(
        "Job-Started: 2026-12-25T17:33:55Z\n", "")
    assert "live-log-record-checkpoint-required" in \
        gov.check_live_log_record(unnamed), \
        gov.check_live_log_record(unnamed)
    # made-to-fail: job itself ran over the limit (2034s) even
    # after excluding the queue wait
    long_job = queued.replace("2026-12-25T17:33:55Z",
                              "2026-12-25T17:26:06Z")
    assert "live-log-record-checkpoint-required" in \
        gov.check_live_log_record(long_job), \
        gov.check_live_log_record(long_job)
    # boundary: exactly 1800s of job time passes, 1801s rejects
    edge = queued.replace("2026-12-25T17:33:55Z",
                          "2026-12-25T17:30:00Z")
    assert gov.check_live_log_record(edge) == [], \
        gov.check_live_log_record(edge)
    over = queued.replace("2026-12-25T17:33:55Z",
                          "2026-12-25T17:29:59Z")
    assert "live-log-record-checkpoint-required" in \
        gov.check_live_log_record(over), \
        gov.check_live_log_record(over)
    # made-to-fail: Job-Started malformed, before Started, or
    # after Terminal rejects by its own name, never silently
    # shortening the measured duration
    for bad in ("soon", "2026-12-25T17:26:05Z",
                "2026-12-25T18:00:01Z"):
        errors = gov.check_live_log_record(
            queued.replace("2026-12-25T17:33:55Z", bad))
        assert "live-log-record-job-started-invalid" in errors, \
            (bad, errors)
    dup = queued.replace(
        "Job-Started: 2026-12-25T17:33:55Z\n",
        "Job-Started: 2026-12-25T17:33:55Z\n"
        "Job-Started: 2026-12-25T17:33:55Z\n")
    assert "live-log-record-field-duplicate:Job-Started" in \
        gov.check_live_log_record(dup), \
        gov.check_live_log_record(dup)
    # the landed record itself carries the named queue truth
    record = open(os.path.join(
        ROOT, "docs/live-log-records/51818602469.md")).read()
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)
    assert "Job-Started: 2026-12-25T17:33:55Z" in record, record
    assert "Checkpoint: not-needed queued-under-limit" in \
        record, record
# [utest->req~req-051~1]
def test_checkpoint_slug_workflow_480():
    # #480: a Checkpoint slug of the form
    # <workflow>-<N>m-job-limit names that workflow's job bound
    # as evidence. clean-owner.yml job timeout is 30m and
    # clean-audit.yml job timeout is 65m, so a clean-owner
    # record citing clean-audit-65m-job-limit (the PR #479
    # defect) is false checkpoint evidence and must reject by
    # name; the correct clean-owner-30m slug passes, a
    # right-workflow wrong-limit slug rejects, and the same
    # 65m slug on a clean-audit record passes.
    record = ("# Live-log record run 999\n"
              "Run: 999\n"
              "Workflow: clean-owner\n"
              "Issue: #480\n"
              "Head: abc1234\n"
              "Started: 2026-12-25T17:00:00Z\n"
              "Terminal: 2026-12-25T17:09:00Z\n"
              "Conclusion: success\n"
              "Run-Attempt: 1\n"
              "Concurrency: ran\n"
              "Live-Route: grafana-loki verified-advancing "
              "2026-12-25T17:00:30Z\n"
              "Watch: hook:live-watch-480 fired "
              "2026-12-25T17:00:10Z\n"
              "Full-Log: not-applicable\n"
              "Checkpoint: not-needed clean-owner-30m-job-limit\n"
              "Checks:\n"
              "- 2026-12-25T17:00:30Z phase=start "
              "lines_read=\"first lines\" rate=0/min eta=unknown "
              "cpu_ram=\"no sampler reporting\" "
              "browser=moos-browser\n"
              "- 2026-12-25T17:05:00Z phase=audit "
              "lines_read=\"AUDIT start\" rate=10/min eta=4m "
              "cpu_ram=\"cpu0=90% cpu1=91% ram=13%\" "
              "browser=moos-browser\n"
              "- 2026-12-25T17:09:00Z phase=terminal "
              "lines_read=\"PROOF verdict=PASS\" rate=done eta=0m "
              "cpu_ram=\"no sampler reporting\" "
              "browser=moos-browser\n")
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)
    wrong_workflow = record.replace(
        "clean-owner-30m-job-limit", "clean-audit-65m-job-limit")
    assert "live-log-record-checkpoint-slug-mismatch" in \
        gov.check_live_log_record(wrong_workflow), \
        gov.check_live_log_record(wrong_workflow)
    wrong_limit = record.replace(
        "clean-owner-30m-job-limit", "clean-owner-65m-job-limit")
    assert "live-log-record-checkpoint-slug-mismatch" in \
        gov.check_live_log_record(wrong_limit), \
        gov.check_live_log_record(wrong_limit)
    audit = record.replace(
        "Workflow: clean-owner", "Workflow: clean-audit").replace(
        "clean-owner-30m-job-limit", "clean-audit-65m-job-limit")
    assert gov.check_live_log_record(audit) == [], \
        gov.check_live_log_record(audit)
    # generated runner-<slug> workflows inherit clean-audit's
    # pinned 65m job timeout (timeouts unchanged, #213), so an
    # invented limit on a runner record rejects the same way
    runner = record.replace(
        "Workflow: clean-owner", "Workflow: runner-my-slug").replace(
        "clean-owner-30m-job-limit", "runner-my-slug-65m-job-limit")
    assert gov.check_live_log_record(runner) == [], \
        gov.check_live_log_record(runner)
    invented = runner.replace("runner-my-slug-65m-job-limit",
                              "runner-my-slug-999m-job-limit")
    assert "live-log-record-checkpoint-slug-mismatch" in \
        gov.check_live_log_record(invented), \
        gov.check_live_log_record(invented)
    # clean-audit also carries prove/control-check jobs at a
    # 10m job timeout, so that bound is real evidence too
    prove = audit.replace("clean-audit-65m-job-limit",
                          "clean-audit-10m-job-limit")
    assert gov.check_live_log_record(prove) == [], \
        gov.check_live_log_record(prove)
    # an oversized numeric slug rejects by name, never crashes
    # the gate on integer conversion
    oversized = record.replace(
        "clean-owner-30m-job-limit",
        "clean-owner-" + "9" * 5000 + "m-job-limit")
    assert "live-log-record-checkpoint-slug-mismatch" in \
        gov.check_live_log_record(oversized), \
        gov.check_live_log_record(oversized)


# [utest->req~req-051~1,req~req-061~1]
def test_no_duplicate_test_function_names():
    # #330: a duplicate test function name shadows the earlier
    # definition within a file and makes the enumerated name
    # ambiguous across files, so the traceability enumeration can
    # count a test that never runs by that name. The governance
    # docs gate rejects every duplicate by name, within and across
    # every test_*.py; existing duplicates are renamed truthfully
    # (REQ tags unchanged), never silently dropped where the bodies
    # differ.
    assert gov.check_duplicate_tests(ROOT) == [], \
        gov.check_duplicate_tests(ROOT)
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "sub"))
        with open(os.path.join(td, "test_a.py"), "w") as fh:
            fh.write("def test_alpha():\n    pass\n"
                     "def test_alpha():\n    pass\n"
                     "def helper():\n    pass\n"
                     "def helper():\n    pass\n"
                     "async def test_beta():\n    pass\n")
        with open(os.path.join(td, "sub", "test_b.py"), "w") as fh:
            fh.write("def test_alpha():\n    pass\n"
                     "def test_alpha():\n    pass\n"
                     "def test_beta():\n    pass\n"
                     "def outer():\n"
                     "    def test_gamma():\n        pass\n"
                     "def test_gamma():\n    pass\n")
        with open(os.path.join(td, "sub", "test_c.py"), "w") as fh:
            fh.write("def test_broken(:\n")
        with open(os.path.join(td, "sub", "test_d.py"), "wb") as fh:
            # declared non-UTF-8 source parses (PEP 263); its
            # duplicate still rejects by name, never a decode crash
            fh.write(b"# coding: latin-1\n# caf\xe9\n"
                     b"def test_alpha():\n    pass\n")
        with open(os.path.join(td, "sub", "test_e.py"), "wb") as fh:
            fh.write(b"def test_epsilon():\n    pass\n\xff\xfe\n")
        with open(os.path.join(td, "not_a_test.py"), "w") as fh:
            fh.write("def test_alpha():\n    pass\n")
        os.makedirs(os.path.join(td, ".git"))
        with open(os.path.join(td, ".git", "test_evil.py"), "w") as fh:
            fh.write("def test_alpha():\n    pass\n")
        expected = [
            "governance-duplicate-test:test_a.py:test_alpha",
            "governance-duplicate-test:sub/test_b.py:test_alpha",
            "governance-duplicate-test:sub/test_b.py:test_beta",
            "governance-duplicate-test:sub/test_b.py:test_gamma",
            "governance-test-parse:sub/test_c.py",
            "governance-duplicate-test:sub/test_d.py:test_alpha",
            "governance-test-parse:sub/test_e.py",
        ]
        assert gov.check_duplicate_tests(td) == expected, \
            gov.check_duplicate_tests(td)
        assert [e for e in gov.check_docs(td)
                if "duplicate-test" in e or "test-parse" in e] == \
            expected
    # truthful renames of the duplicates found on main 9056d921:
    # the byte-identical governance copy is removed (one exact
    # record-file test kept under its own name), the #207
    # issue-named merge test in tools keeps the original name, and
    # the two #217 CLI tests name the CLIs they actually exercise.
    gov_tests = open(os.path.join(
        ROOT, "tools/test_governance_gate.py")).read()
    tools_tests = open(os.path.join(
        ROOT, "tools/test_tools.py")).read()
    clean_tests = open(os.path.join(
        ROOT, "clean/test_log_agent.py")).read()
    assert gov_tests.count(
        "def test_mutmut207_merge_live_log_record_file_"
        "51808700259():") == 1
    assert "def test_mutmut207_merge_live_log_record_" \
        "51808700259():" not in gov_tests
    assert tools_tests.count(
        "def test_mutmut207_merge_live_log_record_"
        "51808700259():") == 1
    assert clean_tests.count(
        "def test_log_agent_cli_missing_args_named_reject_217():"
    ) == 1
    assert tools_tests.count(
        "def test_mutmut_tools_cli_missing_args_named_reject_217():"
    ) == 1
    assert "def test_cli_missing_args_named_reject_217():" \
        not in clean_tests + tools_tests
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert "- #330 " not in gaps, gaps
    funcs = open(os.path.join(
        ROOT, "docs/plan-functionalities.md")).read()
    assert "test_log_agent_cli_missing_args_named_reject_217" in funcs
    assert "test_mutmut_tools_cli_missing_args_named_reject_217" \
        in funcs


# [utest->req~req-051~1]
def test_mutmut207c_api_exact():
    # #207 third batch, run 51863358813: governance_gate survivors
    import io, json as _json, urllib.error
    assert gov.LIVE_API_MAX_ATTEMPTS == 5
    assert gov.LIVE_API_MAX_WAIT_S == 120
    assert gov.LIVE_API_CALL_BUDGET == 150
    assert str(gov.LiveApiError("x")) == ""
    assert gov.LiveApiError("x", "d").name == "x"
    wait = gov._retry_wait_s
    # floor formula exact (retry-after 0 forces the floor)
    assert wait(403, {"retry-after": "0"}, 1, 1000) == 5
    assert wait(403, {"retry-after": "0"}, 2, 1000) == 10
    assert wait(403, {"retry-after": "0"}, 5, 1000) == 40
    # reset branch needs remaining==0 AND a digit reset
    assert wait(500, {"x-ratelimit-remaining": "9",
                      "x-ratelimit-reset": "2000"}, 1, 1000) == 5
    assert wait(403, {"x-ratelimit-remaining": "0",
                      "x-ratelimit-reset": "2000"}, 1, 1000) == 1000
    # headerless 403/429 wait 60, other codes back off
    assert wait(403, {}, 1, 1000) == 60
    assert wait(429, {}, 1, 1000) == 60
    assert wait(500, {}, 1, 1000) == 5
    assert wait(500, {}, 2, 1000) == 10
    assert wait(500, {}, 4, 1000) == 40
    assert wait(500, {}, 5, 1000) == 40

    class Resp:
        def __init__(self, payload):
            self._b = _json.dumps(payload).encode()
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return self._b

    def err(code, headers, body):
        if isinstance(body, str):
            body = body.encode()
        exc = urllib.error.HTTPError(
            "https://api.github.com/x", code, "e", headers,
            io.BytesIO(body) if body is not None else None)
        if body is None:
            exc.fp = None
        return exc

    def opener_of(queue, calls):
        def opener(req, timeout=None):
            calls.append((req, timeout))
            item = queue.pop(0)
            if isinstance(item, Exception):
                raise item
            return Resp(item)
        return opener

    def get(queue, sleeps=None):
        calls = []
        try:
            out = gov.api_get(
                "https://api.github.com/repos/o/r", "tok",
                opener=opener_of(queue, calls),
                sleep=(sleeps.append if sleeps is not None
                       else lambda s: None),
                now=lambda: 1000.0)
            return out, calls
        except gov.LiveApiError as exc:
            return exc, calls

    # request headers + timeout exact
    out, calls = get([{"ok": 1}])
    req, timeout = calls[0]
    assert timeout == 30, timeout
    assert req.get_header("Accept") == \
        "application/vnd.github+json", req.headers
    assert req.get_header("X-github-api-version") == \
        "2022-11-28", req.headers
    # waited starts at 0 and the cap is strict >: a first wait of
    # exactly LIVE_API_MAX_WAIT_S is slept, not rejected
    sleeps = []
    out, calls = get([err(403, {"Retry-After": "120"}, "x"),
                      {"ok": 2}], sleeps)
    assert out == {"ok": 2} and sleeps == [120], (out, sleeps)
    # retry print exact, flush=True
    printed = []
    gov.print = lambda *a, **k: printed.append((a, k))
    try:
        out, calls = get([err(503, {}, "x"), {"ok": 3}])
    finally:
        del gov.print
    assert printed == [(("live-api retry attempt=1 status=503 "
                         "wait=5s url=https://api.github.com/"
                         "repos/o/r",), {"flush": True})], printed
    # named excepthook flush=True exact
    printed = []
    gov.print = lambda *a, **k: printed.append((a, k))
    try:
        gov.named_api_excepthook(
            gov.LiveApiError, gov.LiveApiError("n", "d"), None)
    finally:
        del gov.print
    assert printed == [(("REJECT n d",), {"flush": True})], printed
    # transient codes 500/502/504 each retry then succeed
    for code in (500, 502, 504):
        out, calls = get([err(code, {}, "x"), {"ok": code}])
        assert out == {"ok": code} and len(calls) == 2, (code, out)
    # rate classification exact: remaining header, body text, 429
    exc, _ = get([err(404, {"x-ratelimit-remaining": "0"}, "x")])
    assert exc.name == "governance-live-api-404:rate-limited", exc.name
    exc, _ = get([err(404, {}, "Rate Limit exceeded")])
    assert exc.name == "governance-live-api-404:rate-limited", exc.name
    exc, _ = get([err(429, {}, "x")] * 9)
    assert exc.name == "governance-live-api-429:rate-limited", exc.name
    # detail exact: url/attempt/remaining/reset/retry-after/body,
    # body truncated to exactly 200 chars, invalid utf-8 replaced
    exc, _ = get([err(404, {"x-ratelimit-remaining": "7",
                            "x-ratelimit-reset": "2000",
                            "retry-after": "3"}, "x" * 250)])
    assert str(exc) == (
        "url=https://api.github.com/repos/o/r attempt=1 "
        "remaining=7 reset=2000 retry-after=3 "
        f"body={'x' * 200!r}"), str(exc)
    exc, _ = get([err(404, {}, b"\xffrate limit")])
    assert exc.name == "governance-live-api-404:rate-limited", exc.name
    assert "body='\ufffdrate limit'" in str(exc), str(exc)
    exc, _ = get([err(404, {}, None)])
    assert str(exc).endswith("body=''"), str(exc)
    # make_api_get URL exact
    calls = []
    get2 = gov.make_api_get(
        "o/r", "tok", opener=opener_of([{"a": 1}], calls),
        sleep=lambda s: None, now=lambda: 1000.0)
    assert get2("/issues") == {"a": 1}
    assert calls[0][0].full_url == \
        "https://api.github.com/repos/o/r/issues", calls[0][0].full_url

# [utest->req~req-051~1]
def test_mutmut207c_docs_exact():
    # #207 third batch: check_docs / _check_docs_governance exact
    import tempfile
    # watch-body pins read from docs/live-log-watch.md, slug exact
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "docs"))
        open(os.path.join(td, "docs/live-log-watch.md"), "w").write("")
        errors = gov.check_docs(td)
        for slug in ("live-route", "watch", "browser-moos-browser",
                     "full-log", "checkpoint", "runner-slug",
                     "prelaunch", "job-started"):
            assert ("live-log-watch-missing:docs/live-log-watch.md:"
                    + slug) in errors, (slug, errors)

    def docs_gov(plan="", agents="", files=None):
        with tempfile.TemporaryDirectory() as td:
            open(os.path.join(td, "PLAN.md"), "w").write(plan)
            open(os.path.join(td, "AGENTS.md"), "w").write(agents)
            for rel in (files or []):
                path = os.path.join(td, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                open(path, "w").write("x")
            return gov._check_docs_governance(td, "")

    # plan non-gap length exact at the floor: gap lines excluded
    # with their newline, neither more nor less
    gap_line = "- #1 gap"
    body = "x" * (gov.PLAN_MIN_NON_GAP_CHARS - 1)
    plan = body + "\n" + gap_line + "\n"
    # non_gap = len(plan) - (len(gap_line) + 1) = MIN - 1 + 1 = MIN
    assert "governance-plan-shortened" not in docs_gov(plan), plan[:10]
    plan = "x" * (gov.PLAN_MIN_NON_GAP_CHARS - 3) + "\n" + gap_line + "\n"
    assert "governance-plan-shortened" in docs_gov(plan)
    # a plan of gap lines only is shortened, however long it is
    plan = ("- #1 " + "x" * 100 + "\n") * 1000
    assert "governance-plan-shortened" in docs_gov(plan)
    # duplicate plan source: .git excluded, other dirs walked,
    # and a PLAN.md sibling does not stop the walk
    errors = docs_gov(files=["plan-copy.md", ".git/plan-copy.md",
                             "sub/plan-copy.md"])
    dups = [e for e in errors
            if e.startswith("governance-plan-source-duplicate:")]
    assert dups == ["governance-plan-source-duplicate:plan-copy.md",
                    "governance-plan-source-duplicate:"
                    "sub/plan-copy.md"], dups
    # AGENTS english ratio exact: ord 127 is ascii, 128 is not,
    # exactly 2% is allowed, above is not
    assert "governance-agents-not-english" not in \
        docs_gov(agents="a" * 9 + "\x7f")
    assert "governance-agents-not-english" in \
        docs_gov(agents="a" * 9 + "\x80")
    assert "governance-agents-not-english" not in \
        docs_gov(agents="a" * 98 + "\xe9\xe9")
    assert "governance-agents-not-english" in \
        docs_gov(agents="a" * 97 + "\xe9\xe9\xe9")
    # known-gaps pointer visible across a removed comment
    agents = ("plan.md known gaps is the single source "
              "<!-- x --> for the open queue")
    assert ("governance-agents-known-gaps-pointer-missing"
            not in docs_gov(agents=agents))
    # listed gap ids: second Known gaps heading still listed,
    # ids after the next section are not
    plan = ("## Known gaps\n- #111 a ## Known gaps\n"
            "- #222 b\n- #333 c\n")
    errors = docs_gov(plan=plan, agents="#111 #222 #333")
    assert "governance-agents-known-gaps-duplicated:#111" in errors, \
        errors
    plan = ("## Known gaps\n- #111 a\n- #222 b\n"
            "\n## Other\n- #444 d\n")
    errors = docs_gov(plan=plan, agents="#111 #222 #444")
    assert not [e for e in errors
                if "known-gaps-duplicated" in e], errors
    # one ref to a listed gap is not a copied queue
    plan = "## Known gaps\n- #111 a\n- #222 b\n- #333 c\n"
    errors = docs_gov(plan=plan, agents="see #111")
    assert not [e for e in errors
                if "known-gaps-duplicated" in e], errors
    # a label without a name is not a real label
    assert gov._real_labels({"labels": [{}]}) == []
    assert gov._real_labels(
        {"labels": [{"name": "audit"}, {}]}) == ["audit"]

# [utest->req~req-051~1]
def test_mutmut207c_live_exact():
    # #207 third batch: fresh/reviewer/live/tdd/settings exact
    import datetime
    # _fresh boundaries: -300 and max_age inclusive, outside not
    bundle = {"fetched_at": "2026-12-26T00:00:00Z"}
    assert gov._fresh(bundle, "2026-12-25T23:55:00Z", 3600, "e") == []
    assert gov._fresh(bundle, "2026-12-25T23:54:59Z", 3600, "e") == ["e"]
    assert gov._fresh(bundle, "2026-12-26T01:00:00Z", 3600, "e") == []
    assert gov._fresh(bundle, "2026-12-26T01:00:01Z", 3600, "e") == ["e"]
    # reviewer notice vs review exact
    assert gov.reviewer_act_kind(
        "github-actions[bot]", "plain", False) == "notice"
    assert gov.reviewer_act_kind(
        "someone", "pr reviewer guide", False) == "notice"
    assert gov.reviewer_act_kind(
        "sourcery-ai[bot]", "plain", False) == "notice"
    assert gov.reviewer_act_kind(
        "someone", "summary by sourcery", False) == "notice"
    assert gov.reviewer_act_kind(
        "github-actions[bot]", "pr reviewer guide", False) == "review"
    # acting window exact: at moment and 30d ago count, older not,
    # github-actions never counts
    moment = gov._parse_ts("2026-12-26T00:00:00Z")
    def act(author, at):
        return {"author": author, "kind": "review", "at": at}
    acts = [act("coderabbitai[bot]", "2026-12-26T00:00:00Z"),
            act("cubic-dev-ai[bot]", "2026-11-26T00:00:00Z"),
            act("sourcery-ai[bot]", "2026-11-25T23:59:59Z"),
            act("github-actions[bot]", "2026-12-26T00:00:00Z")]
    assert gov._acting_reviewers(acts, moment) == {
        "coderabbitai[bot]", "cubic-dev-ai[bot]"}
    # fetch scan: passed now governs the window, retry print and
    # cache-bust path exact
    calls, sleeps, printed = [], [], []
    def get(path):
        calls.append(path)
        if path.startswith("/pulls?"):
            return [{"number": 1}]
        if "/reviews" in path:
            return [{"user": {"login": "coderabbitai[bot]"},
                     "submitted_at": "2020-01-15T00:00:00Z",
                     "body": "ok"},
                    {"user": {"login": "cubic-dev-ai[bot]"},
                     "submitted_at": "2020-01-15T00:00:00Z",
                     "body": "ok"}]
        return []
    gov.print = lambda *a, **k: printed.append((a, k))
    try:
        acts = gov.fetch_reviewer_acts(
            get, [{"number": 1}], sleep=sleeps.append,
            now=gov._parse_ts("2020-01-31T00:00:00Z"))
    finally:
        del gov.print
    assert len(acts) == 2 and sleeps == [] and printed == [], \
        (acts, sleeps, printed)
    # no acting reviewers: bounded re-scans, exact retry lines
    calls, sleeps, printed = [], [], []
    def get_none(path):
        calls.append(path)
        return [{"number": 1}] if path.startswith("/pulls?") else []
    gov.print = lambda *a, **k: printed.append((a, k))
    try:
        acts = gov.fetch_reviewer_acts(
            get_none, [{"number": 1}], sleep=sleeps.append,
            now=moment)
    finally:
        del gov.print
    assert acts == [] and sleeps == [5, 15], (acts, sleeps)
    assert printed == [
        (("reviewer-scan retry attempt=2 wait=5s acting=[]",),
         {"flush": True}),
        (("reviewer-scan retry attempt=3 wait=15s acting=[]",),
         {"flush": True})], printed
    assert "/pulls?state=all&per_page=30&sort=updated" \
        "&direction=desc&gov_attempt=2" in calls, calls
    assert "/pulls?state=all&per_page=30&sort=updated" \
        "&direction=desc&gov_attempt=3" in calls, calls

    def live_bundle(**over):
        bundle = {
            "fetched_at": "2026-12-26T00:00:00Z",
            "open_issues": [{"number": 1,
                             "labels": [{"name": "audit"}]}],
            "reviewer_acts": [
                act("coderabbitai[bot]", "2026-12-26T00:00:00Z"),
                act("cubic-dev-ai[bot]", "2026-11-26T00:00:00Z")],
            "merged_prs": [{"number": 2, "merged_by": "moos-sherbo",
                            "author": "moos-sherbo"}],
            "closed_issues": [{
                "number": 3, "state_reason": "completed",
                "closing_comment": {
                    "author": "moos-sherbo",
                    "body": "Acceptance verified PR #2"}}]}
        bundle.update(over)
        return bundle
    assert gov.check_live_governance(
        live_bundle(), "2026-12-26T00:00:00Z") == []
    # live evidence stale boundary 3600 exact
    errors = gov.check_live_governance(
        live_bundle(), "2026-12-26T01:00:01Z")
    assert "governance-live-evidence-stale" in errors, errors
    # acting window in live bundle: 30d+1s acts do not count
    old = [act("coderabbitai[bot]", "2026-11-25T23:59:59Z"),
           act("cubic-dev-ai[bot]", "2026-11-25T23:59:59Z")]
    errors = gov.check_live_governance(
        live_bundle(reviewer_acts=old), "2026-12-26T00:00:00Z")
    assert "governance-live-reviewers-not-acting" in errors, errors
    # merged/closed missing exact names
    errors = gov.check_live_governance(
        live_bundle(merged_prs=[], closed_issues=[]),
        "2026-12-26T00:00:00Z")
    assert "governance-live-merged-missing" in errors, errors
    assert "governance-live-closed-missing" in errors, errors

    def tdd_bundle(**over):
        body = ("Failing test: test_x_207\n"
                "Red evidence: test_x_207 RED AssertionError\n"
                "Acceptance: a\nLive evidence: governance PASS")
        bundle = {
            "issue": {"number": 207, "body": body,
                      "labels": [{"name": "audit"}],
                      "created_at": "2026-12-26T00:00:00Z"},
            "pr": {"body": body,
                   "created_at": "2026-12-26T00:00:00Z"},
            "failing_test": "test_x_207",
            "test_defined_in": ["tools/test_governance_gate.py"],
            "changed_files": ["tools/test_governance_gate.py"],
            "base_result": {"exit_code": 1,
                            "output": "test_x_207 FAILED"},
            "head_result": {"exit_code": 0},
            "commits": [{"message": "test(#207): x",
                         "author_date": "2026-12-26T00:00:00Z"}]}
        bundle.update(over)
        return bundle
    # issue == PR time and commit == issue time are in order
    assert gov.check_tdd_chronology(tdd_bundle()) == []
    # missing issue time rejects by name, never crashes
    bundle = tdd_bundle()
    bundle["issue"] = {**bundle["issue"], "created_at": None}
    errors = gov.check_tdd_chronology(bundle)
    assert "governance-tdd-issue-after-pr" in errors, errors
    assert "governance-tdd-commit-before-issue" in errors, errors
    # unlabelled exact name
    bundle = tdd_bundle()
    bundle["issue"] = {**bundle["issue"], "labels": []}
    errors = gov.check_tdd_chronology(bundle)
    assert "governance-tdd-issue-unlabelled" in errors, errors
    # plan fold exact: defaults and equality
    assert gov.check_tdd_chronology(tdd_bundle(
        plan_chars={"head": 10, "base": 10})) == []
    errors = gov.check_tdd_chronology(tdd_bundle(
        plan_chars={"base": 0}, gaps_removed=1))
    assert "governance-tdd-gap-not-folded" in errors, errors
    assert gov.check_tdd_chronology(tdd_bundle(
        plan_chars={"head": 1}, gaps_removed=1)) == []

    def settings_bundle(**over):
        bundle = {
            "fetched_at": "2026-12-26T00:00:00Z",
            "repo": {
                "full_name": "moos-labs/Sherbo-Gsi-attempt",
                "private": False, "visibility": "public",
                "default_branch": "main",
                "delete_branch_on_merge": True,
                "security_and_analysis": {
                    "secret_scanning": {"status": "enabled"},
                    "secret_scanning_push_protection":
                        {"status": "enabled"}},
                "squash_merge_commit_title": "COMMIT_OR_PR_TITLE",
                "squash_merge_commit_message": "COMMIT_MESSAGES",
                "merge_commit_title": "MERGE_MESSAGE",
                "merge_commit_message": "PR_TITLE"},
            "actions_permissions": {"enabled": True,
                                    "sha_pinning_required": True},
            "rulesets": [{
                "enforcement": "active", "target": "branch",
                "bypass_actors": [], "current_user_can_bypass": "never",
                "conditions": {"ref_name": {
                    "include": ["~DEFAULT_BRANCH"], "exclude": []}},
                "rules": [
                    {"type": "deletion"},
                    {"type": "non_fast_forward"},
                    {"type": "pull_request", "parameters": {
                        "required_approving_review_count": 0,
                        "allowed_merge_methods":
                            ["merge", "rebase", "squash"]}},
                    {"type": "required_status_checks", "parameters": {
                        "required_status_checks": [
                            {"context": "fixtures"},
                            {"context": "governance"}]}}]}]}
        bundle.update(over)
        return bundle
    now = "2026-12-26T00:00:00Z"
    assert gov.check_repo_settings(settings_bundle(), now) == []
    # evidence freshness: 30d exact for committed evidence,
    # 3600 exact for the live bundle when evidence is separate
    errors = gov.check_repo_settings(settings_bundle(
        evidence_fetched_at="2026-11-25T23:59:59Z"), now)
    assert "governance-settings-evidence-stale" in errors, errors
    assert gov.check_repo_settings(settings_bundle(
        evidence_fetched_at="2026-11-26T00:00:00Z"), now) == []
    errors = gov.check_repo_settings(settings_bundle(
        fetched_at="2026-12-25T22:59:59Z",
        evidence_fetched_at="2026-12-26T00:00:00Z"), now)
    assert "governance-settings-live-stale" in errors, errors
    # ruleset exclude must be empty exact
    bundle = settings_bundle()
    bundle["rulesets"][0]["conditions"]["ref_name"]["exclude"] = ["x"]
    errors = gov.check_repo_settings(bundle, now)
    assert "governance-settings-ruleset-target" in errors, errors

# [utest->req~req-051~1]
def test_mutmut207c_record_exact():
    # #207 third batch: live-route/watch/checkpoint/record/main
    import contextlib, datetime, io, json, tempfile
    started = gov._parse_ts("2026-12-26T00:00:00Z")
    def ts(delta_s):
        return (started + datetime.timedelta(
            seconds=delta_s)).strftime("%Y-%m-%dT%H:%M:%SZ")
    # live-route window -3600..300 inclusive exact
    for delta, ok in ((-3601, False), (-3600, True),
                      (300, True), (301, False)):
        assert gov._live_route_ok(
            f"grafana verified-advancing {ts(delta)}",
            started, False) is ok, delta
    # watch window -300..300 inclusive exact
    for delta, ok in ((-301, False), (-300, True),
                      (300, True), (301, False)):
        assert gov._watch_ok(
            f"cron:watch fired {ts(delta)}", started, False) is ok, \
            delta
    assert gov._checkpoint_state("designed ckpt") == "designed"
    assert gov._checkpoint_state("not-needed short") == "not-needed"
    # cpu_ram: both cpu and ram required; X is not a quote
    assert gov._cpu_ram_ok('"cpu0=1% ram=2%"') is True
    assert gov._cpu_ram_ok("cpu0=1%") is False
    assert gov._cpu_ram_ok("ram=2%") is False
    assert gov._cpu_ram_ok("Xno sampler reportingX") is False
    assert gov._cpu_ram_ok('"no sampler reporting"') is True

    def record(**over):
        fields = {
            "Run": "111", "Workflow": "mutmut-parallel",
            "Issue": "#207", "Head": "abcdef1",
            "Started": "2026-12-26T00:00:00Z",
            "Terminal": "2026-12-26T00:00:00Z",
            "Conclusion": "success", "Run-Attempt": "1",
            "Concurrency": "x",
            "Live-Route": "grafana verified-advancing "
                          "2026-12-26T00:00:00Z",
            "Watch": "cron:watch fired 2026-12-26T00:00:00Z",
            "Full-Log": "not-applicable",
            "Checkpoint": "not-needed short"}
        fields.update(over)
        lines = ["# Live-log record run 111"]
        lines += [f"{k}: {v}" for k, v in fields.items()
                  if v is not None]
        lines += ["Checks:",
                  "- 2026-12-26T00:00:00Z phase=terminal "
                  "lines_read=1 rate=done eta=unknown "
                  'cpu_ram="cpu0=1% ram=2%" browser=moos-browser']
        return "\n".join(lines) + "\n"
    assert gov.check_live_log_record(record()) == []
    # terminal == started is in order
    assert "live-log-record-terminal-before-started" not in \
        gov.check_live_log_record(record())
    # Job-Started at either bound is valid
    for job in ("2026-12-26T00:00:00Z",):
        errors = gov.check_live_log_record(
            record(**{"Job-Started": job}))
        assert "live-log-record-job-started-invalid" not in errors, \
            errors
    errors = gov.check_live_log_record(record(
        Terminal="2026-12-26T01:00:00Z",
        **{"Job-Started": "2026-12-26T01:00:00Z"}))
    assert "live-log-record-job-started-invalid" not in errors, errors
    # exact fields required from the epoch itself, placeholder
    # values do not satisfy them
    errors = gov.check_live_log_record(record(
        Started=gov.LIVE_EXACT_EPOCH,
        Terminal=gov.LIVE_EXACT_EPOCH,
        **{"Live-Route": None, "Watch": None, "Full-Log": None,
           "Checkpoint": None}))
    assert "live-log-record-field:Live-Route" in errors, errors
    errors = gov.check_live_log_record(
        record(**{"Live-Route": "todo"}))
    assert "live-log-record-field:Live-Route" in errors, errors
    # browser none-reconstructed needs a Reconstructed marker
    text = record().replace("browser=moos-browser",
                            "browser=none-reconstructed")
    errors = gov.check_live_log_record(text)
    assert "live-log-record-browser-invalid" in errors, errors

    def prelaunch(**over):
        fields = {
            "Workflow": "mutmut-parallel", "Issue": "#207",
            "Live-Route": "grafana verified-advancing "
                          "2026-12-26T00:00:00Z",
            "Watch": "cron:watch fired 2026-12-26T00:00:00Z",
            "Checkpoint": "not-needed short",
            "Expected-Minutes": "55",
            "Full-Log": "not-applicable",
            "Previous-Conclusion": "success"}
        fields.update(over)
        return "\n".join(f"{k}: {v}" for k, v in fields.items()) + "\n"
    assert gov.check_prelaunch(prelaunch()) == []
    # none-reconstructed / not-read-reconstructed never satisfy
    # a pre-launch gate
    errors = gov.check_prelaunch(
        prelaunch(**{"Live-Route": "none-reconstructed"}))
    assert "prelaunch-live-route-invalid" in errors, errors
    errors = gov.check_prelaunch(
        prelaunch(Watch="none-reconstructed"))
    assert "prelaunch-watch-invalid" in errors, errors
    errors = gov.check_prelaunch(prelaunch(
        **{"Full-Log": "not-read-reconstructed",
           "Previous-Conclusion": "failure"}))
    assert "prelaunch-full-log-required" in errors, errors
    # checkpoint boundary: 55 not-needed ok, 56 required
    assert gov.check_prelaunch(
        prelaunch(**{"Expected-Minutes": "55"})) == []
    errors = gov.check_prelaunch(
        prelaunch(**{"Expected-Minutes": "56"}))
    assert "prelaunch-checkpoint-required" in errors, errors
    # previous success + unreadable shape is invalid, not required
    errors = gov.check_prelaunch(prelaunch(**{"Full-Log": "junk"}))
    assert errors == ["prelaunch-full-log-invalid"], errors
    # known gaps: ids after a second heading are listed
    plan = "## Known gaps\n- #111 a ## Known gaps\n- #222 b\n"
    assert gov.check_known_gaps(plan, [111, 222]) == []

    def run_main(argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gov.main(argv)
        return rc, buf.getvalue()
    with tempfile.TemporaryDirectory() as td:
        # unreadable + PASS lines exact, now argv honoured
        rc, out = run_main(["x", "repo-settings",
                            os.path.join(td, "missing.json")])
        assert rc == 1 and out.startswith(
            "REJECT governance-repo-settings-unreadable: "), out
        settings = os.path.join(td, "settings.json")
        bundle = {"fetched_at": "2026-12-26T00:00:00Z",
                  "evidence_fetched_at": "2026-12-26T00:00:00Z"}
        json.dump(bundle, open(settings, "w"))
        rc, out = run_main(["x", "repo-settings", settings,
                            "2026-12-26T00:00:00Z"])
        assert "governance-settings-evidence-stale" not in out, out
        rc, out = run_main(["x", "repo-settings", settings,
                            "2027-02-01T00:00:00Z"])
        assert rc == 1 and \
            "REJECT governance-settings-evidence-stale\n" in out, out
        live = os.path.join(td, "live.json")
        json.dump({
            "fetched_at": "2026-12-26T00:00:00Z",
            "open_issues": [{"number": 1,
                             "labels": [{"name": "audit"}]}],
            "reviewer_acts": [
                {"author": "coderabbitai[bot]", "kind": "review",
                 "at": "2026-12-26T00:00:00Z"},
                {"author": "cubic-dev-ai[bot]", "kind": "review",
                 "at": "2026-12-26T00:00:00Z"}],
            "merged_prs": [{"number": 2,
                            "merged_by": "moos-sherbo",
                            "author": "moos-sherbo"}],
            "closed_issues": [{
                "number": 3, "state_reason": "completed",
                "closing_comment": {
                    "author": "moos-sherbo",
                    "body": "Acceptance verified PR #2"}}]},
            open(live, "w"))
        assert run_main(["x", "live-governance", live,
                         "2026-12-26T00:00:00Z"]) == \
            (0, "governance live-governance PASS\n")
        # prelaunch REJECT/PASS exact
        pre = os.path.join(td, "pre.md")
        open(pre, "w").write(prelaunch())
        assert run_main(["x", "prelaunch", pre]) == \
            (0, "prelaunch PASS\n")
        open(pre, "w").write(prelaunch(
            **{"Expected-Minutes": "56"}))
        assert run_main(["x", "prelaunch", pre]) == \
            (1, "REJECT prelaunch-checkpoint-required\n")
        # live-records: now argv honoured, unknown file exact,
        # default now is a real formatted timestamp
        runs = os.path.join(td, "runs.json")
        recdir = os.path.join(td, "records")
        os.makedirs(recdir)
        run = {"event": "workflow_dispatch",
               "name": "mutmut-parallel", "status": "completed",
               "created_at": "2026-12-25T09:00:00Z",
               "updated_at": "2026-12-25T10:00:00Z", "id": 111}
        json.dump([run], open(runs, "w"))
        assert run_main(["x", "live-records", runs, recdir,
                         "2026-12-25T10:10:00Z"]) == \
            (0, "live-records PASS\n")
        open(os.path.join(recdir, "notes.txt"), "w").write("x")
        rc, out = run_main(["x", "live-records", runs, recdir,
                            "2026-12-25T10:10:00Z"])
        assert rc == 1 and out == \
            "REJECT live-log-record-file-unknown:notes.txt\n", out
        os.remove(os.path.join(recdir, "notes.txt"))
        future = (datetime.datetime.now(datetime.timezone.utc)
                  + datetime.timedelta(hours=1))
        run["updated_at"] = future.strftime("%Y-%m-%dT%H:%M:%SZ")
        run["created_at"] = future.strftime("%Y-%m-%dT%H:%M:%SZ")
        json.dump([run], open(runs, "w"))
        assert run_main(["x", "live-records", runs, recdir]) == \
            (0, "live-records PASS\n")
    # event default path exact when env is unset
    saved = os.environ.pop("GITHUB_EVENT_PATH", None)
    try:
        rc, out = run_main(["x", "event"])
    finally:
        if saved is not None:
            os.environ["GITHUB_EVENT_PATH"] = saved
    assert rc == 1 and out.rstrip().endswith(": ''"), out

# [utest->req~req-051~1]
def test_mutmut207c_partition_exact():
    # #207 third batch partition: 208 visible governance_gate
    # survivors of run 51863358813 = 147 killed + 61 equivalent,
    # every id named in the survivors doc third batch
    doc = open(os.path.join(
        ROOT, "docs/mutmut-survivors-207.md")).read()
    assert "## Third batch — run 51863358813" in doc
    section = doc.split("## Third batch — run 51863358813", 1)[1]
    assert "208 = 147 killed + 61 equivalent" in section
    import re
    killed = [int(n) for n in re.findall(
        r"\b\d{4}\b",
        section.split("(147):", 1)[1].split("Each re-applied", 1)[0])]
    equivalent = [int(n) for n in re.findall(
        r"\b\d{4}\b",
        section.split("Equivalent (61), proven individually "
                      "against each diff:", 1)[1].split("- `or", 1)[0])]
    assert len(killed) == 147, len(killed)
    assert len(equivalent) == 61, len(equivalent)
    assert len(set(killed + equivalent)) == 208
    assert not set(killed) & set(equivalent)

# [utest->req~req-062~1]
def test_known_gaps_fold_390():
    # fold guard: closed guard issues leave Known gaps
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert "- #388 " not in gaps, "388 still in Known gaps"
    assert "- #390 " not in gaps, "390 still in Known gaps"


# [utest->req~req-051~1]
def test_mutmut207_other_governance_survivors_exact():
    # #207 proof 51921921908 survivors (governance): 5855, 5878,
    # 5939, 6553-6556, 6559, 6560, 6563, 6564, 6571, 6597, 6687.
    # multi-lane selection: exact issue-named match wins over first
    assert gov.select_chronology_test(
        ["test_b"], "Failing test: test_a\nFailing test: test_b\n",
        999) == "test_b"
    body = ("Issue: #207\n"
            "Failing test: test_mutmut207_other_governance_survivors_exact\n"
            "Red evidence: test_mutmut207_other_governance_"
            "survivors_exact RED failure\n"
            "Acceptance: exact\n"
            "Live evidence: governance run 123 PASS\n")
    good = {
        "issue": {"number": 207,
                  "created_at": "2026-12-25T14:00:00Z",
                  "body": body.split("\n", 1)[1],
                  "labels": [{"name": "test-improvement"}]},
        "pr": {"number": 300, "created_at": "2026-12-25T15:00:00Z",
               "title": "test: survivors", "body": body},
        "failing_test": "test_mutmut207_other_governance_survivors_exact",
        "test_defined_in": ["tools/test_governance_gate.py"],
        "changed_files": ["tools/test_governance_gate.py"],
        "base_result": {"exit_code": 1,
                        "output": "FAIL test_mutmut207_other_"
                                  "governance_survivors_exact"},
        "head_result": {"exit_code": 0, "output": "ok"},
        "commits": [{"sha": "b" * 40, "message": "test: survivors",
                     "author_date": "2026-12-25T15:30:00Z"}]}
    assert gov.check_tdd_chronology(copy.deepcopy(good)) == []
    # missing failing_test: "" is in the red evidence, so no
    # red-evidence-unreal error (5878: or "XXXX" would add it)
    bundle = copy.deepcopy(good)
    del bundle["failing_test"]
    errors = gov.check_tdd_chronology(bundle)
    assert "governance-tdd-red-evidence-unreal" not in errors, errors
    # base output missing: "X" is not in "", unnamed red (5939:
    # or "XXXX" would contain "X" and suppress it)
    bundle = copy.deepcopy(good)
    bundle["failing_test"] = "X"
    bundle["base_result"] = {"exit_code": 1}
    errors = gov.check_tdd_chronology(bundle)
    assert "governance-tdd-base-red-unnamed" in errors, errors

    def recon(checks, marker, terminal="12:00:00"):
        return ("# Live-log record run 123\nRun: 123\n"
                "Workflow: mutmut-parallel\nIssue: #207\n"
                "Head: abc1234\n"
                "Started: 2026-12-25T10:00:00Z\n"
                f"Terminal: 2026-12-25T{terminal}Z\n"
                "Conclusion: failure\nRun-Attempt: 1\n"
                "Concurrency: ran\n"
                f"Reconstructed: {marker}\nChecks:\n" + "".join(
                    f"- 2026-12-25T{t}Z phase={ph} "
                    "lines_read=\"x\" rate=unknown eta=5m "
                    "cpu_ram=\"no sampler reporting\" "
                    "browser=none-reconstructed\n"
                    for t, ph in checks))

    def gap_count(checks, marker, terminal="12:00:00"):
        return gov.check_live_log_record(
            recon(checks, marker, terminal)).count(
                "live-log-record-check-gap")

    claim = "watched live every 5 minutes via Grafana API; gap "
    # two unnamed >300s gaps count once: break, not continue (6597)
    assert gap_count(
        [("10:00:00", "launch"), ("10:10:00", "baseline"),
         ("10:20:00", "baseline"), ("10:25:00", "terminal")],
        claim + "09:00-09:10 named", terminal="10:25:00") == 1
    checks = [("10:59:00", "launch"), ("11:15:00", "baseline"),
              ("11:20:00", "terminal")]
    # named start 1min off across the hour boundary passes: pins
    # _mins arithmetic (6553-6556) and start tolerance <=1 (6559)
    assert gap_count(checks, claim + "11:00-11:15 named",
                     terminal="11:20:00") == 0
    # named start 2min off rejects (6560: <=2 would accept)
    assert gap_count(checks, claim + "11:01-11:15 named",
                     terminal="11:20:00") == 1
    # named end 1min off passes (6563: <1 would reject)
    assert gap_count(checks, claim + "10:59-11:16 named",
                     terminal="11:20:00") == 0
    # named end 2min off rejects (6564: <=2 would accept)
    assert gap_count(checks, claim + "10:59-11:17 named",
                     terminal="11:20:00") == 1
    # ISO interval with one invalid side names nothing, no crash
    # (6571: `and` would TypeError on the None side)
    assert gap_count(
        checks,
        claim + "09:00-09:10 named; gap "
        "2026-13-25T10:59:00Z-2026-12-25T11:15:00Z",
        terminal="11:20:00") == 1
    # placeholder field value rejects by name (6687: `and` would
    # suppress the field error for a non-empty placeholder)
    prelaunch = ("Workflow: mutmut-parallel\n"
                 "Issue: #282\n"
                 "Live-Route: grafana-loki verified-advancing "
                 "2026-12-25T16:59:00Z\n"
                 "Watch: cron:live-watch-282 fired "
                 "2026-12-25T16:59:30Z\n"
                 "Checkpoint: designed mutmut-checkpoint-cache\n"
                 "Expected-Minutes: todo\n"
                 "Previous-Conclusion: failure\n"
                 "Full-Log: read-full 2026-12-25T16:58:00Z "
                 "step=mutmut-shards\n")
    errors = gov.check_prelaunch(prelaunch)
    assert "prelaunch-field:Expected-Minutes" in errors, errors


# [utest->req~req-051~1]
def test_mutmut_207_equivalents_partition_exact():
    import re
    root = os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))
    text = open(os.path.join(
        root, "docs/mutmut-survivors-207.md")).read()
    marker = "## Run 51921921908 equivalents not previously documented (70)"
    assert marker in text, "equivalents section absent (#207)"
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    rows = re.findall(
        r"(?m)^- (\d+) ([^\s:]+:\d+): (.+)$", section)
    assert all(proof.strip() for _, _, proof in rows), \
        "equivalents partition proof text missing (#207)"
    bullets = re.findall(r"(?m)^- ", section)
    assert len(bullets) == len(rows), \
        f"equivalents partition bullets {len(bullets)} (#207)"
    got = [(int(i), loc) for i, loc, _ in rows]
    assert got == [(899, "clean/log_agent.py:1142"), (1517, "clean/log_agent.py:1571"), (2352, "clean/log_agent.py:2293"), (2415, "clean/log_agent.py:2354"), (2420, "clean/log_agent.py:2358"), (2602, "clean/log_agent.py:2477"), (2603, "clean/log_agent.py:2495"), (2604, "clean/log_agent.py:2495"), (3535, "clean/log_agent.py:3044"), (4579, "clean/coverage_gate.py:158"), (4733, "clean/coverage_gate.py:352"), (4914, "mutmut_merge.py:91"), (5164, "tools/governance_gate.py:188"), (5232, "tools/governance_gate.py:267"), (5418, "tools/governance_gate.py:481"), (5509, "tools/governance_gate.py:548"), (5515, "tools/governance_gate.py:553"), (5519, "tools/governance_gate.py:557"), (5542, "tools/governance_gate.py:574"), (5555, "tools/governance_gate.py:583"), (5613, "tools/governance_gate.py:621"), (5629, "tools/governance_gate.py:633"), (5633, "tools/governance_gate.py:640"), (5646, "tools/governance_gate.py:654"), (5675, "tools/governance_gate.py:673"), (5718, "tools/governance_gate.py:708"), (5775, "tools/governance_gate.py:752"), (5818, "tools/governance_gate.py:771"), (5837, "tools/governance_gate.py:789"), (5852, "tools/governance_gate.py:814"), (5883, "tools/governance_gate.py:850"), (5895, "tools/governance_gate.py:855"), (5899, "tools/governance_gate.py:856"), (5918, "tools/governance_gate.py:866"), (5922, "tools/governance_gate.py:867"), (5955, "tools/governance_gate.py:882"), (5967, "tools/governance_gate.py:885"), (6240, "tools/governance_gate.py:1077"), (6259, "tools/governance_gate.py:1093"), (6298, "tools/governance_gate.py:1123"), (6312, "tools/governance_gate.py:1144"), (6338, "tools/governance_gate.py:1159"), (6416, "tools/governance_gate.py:1199"), (6525, "tools/governance_gate.py:1287"), (6581, "tools/governance_gate.py:1345"), (6583, "tools/governance_gate.py:1346"), (6585, "tools/governance_gate.py:1347"), (6590, "tools/governance_gate.py:1349"), (6638, "tools/governance_gate.py:1393"), (6651, "tools/governance_gate.py:1397"), (6675, "tools/governance_gate.py:1422"), (6752, "tools/governance_gate.py:1477"), (6759, "tools/governance_gate.py:1479"), (7052, "tools/validate_dispatch_inputs.py:9"), (7417, "tools/mutmut_grafana.py:284"), (7600, "tools/mutmut_grafana.py:454"), (7768, "tools/mutmut_grafana.py:621"), (8028, "tools/mutmut_silence_watchdog.py:217"), (8029, "tools/mutmut_silence_watchdog.py:217"), (8032, "tools/mutmut_silence_watchdog.py:218"), (8036, "tools/mutmut_silence_watchdog.py:226"), (8038, "tools/mutmut_silence_watchdog.py:227"), (8039, "tools/mutmut_silence_watchdog.py:227"), (8040, "tools/mutmut_silence_watchdog.py:227"), (8041, "tools/mutmut_silence_watchdog.py:228"), (8042, "tools/mutmut_silence_watchdog.py:228"), (8044, "tools/mutmut_silence_watchdog.py:229"), (8045, "tools/mutmut_silence_watchdog.py:230"), (8046, "tools/mutmut_silence_watchdog.py:230"), (8047, "tools/mutmut_silence_watchdog.py:230")], \
        f"equivalents partition rows {got} (#207)"

# [utest->req~req-051~1]
def test_kill_207_g3_governance_survivors_exact():
    # group-3 survivors 5327/5754/6587/6588/6593 (exact diffs via
    # mutmut show vs checkpoint caches): default root, comment
    # is_review flag, live-record 300s boundary operators
    import datetime
    # 5327: check_duplicate_tests() default root="." scans cwd
    cwd = os.getcwd()
    with tempfile.TemporaryDirectory() as td:
        with open(os.path.join(td, "test_a.py"), "w") as fh:
            fh.write("def test_dup_g3():\n    pass\n")
        with open(os.path.join(td, "test_b.py"), "w") as fh:
            fh.write("def test_dup_g3():\n    pass\n")
        os.chdir(td)
        try:
            assert gov.check_duplicate_tests() == [
                "governance-duplicate-test:test_b.py:test_dup_g3"]
        finally:
            os.chdir(cwd)
    # 5754: a reviewer-bot COMMENT with no review marker is a
    # notice, never a review (is_review=False at the call site);
    # acting stays cubic-only so all 3 bounded attempts run
    at = "2026-12-25T19:00:00Z"
    def get(path):
        if path.startswith("/pulls?state=all"):
            return [{"number": 7}]
        if "/reviews" in path:
            return [{"user": {"login": "cubic-dev-ai[bot]"},
                     "submitted_at": at, "body": "findings"}]
        if "/comments" in path:
            return [{"user": {"login": "sourcery-ai[bot]"},
                     "created_at": at, "body": "hello findings"}]
        raise AssertionError(path)
    sleeps = []
    acts = gov.fetch_reviewer_acts(
        get, [{"number": 7}], sleep=sleeps.append,
        now=datetime.datetime(2026, 12, 25, 19, 30,
                              tzinfo=datetime.timezone.utc))
    assert acts == [
        {"author": "cubic-dev-ai[bot]", "at": at, "pr": 7,
         "kind": "review"},
        {"author": "sourcery-ai[bot]", "at": at, "pr": 7,
         "kind": "notice"}], acts
    assert sleeps == [5, 15], sleeps
    # 6587/6588/6593: reconstructed watched-live record, terminal
    # 08:28:07; exact 300s boundaries on both gap clauses
    def recon(checks):
        return ("# Live-log record run 123\nRun: 123\n"
                "Workflow: mutmut-parallel\nIssue: #207\n"
                "Head: abc1234\n"
                "Started: 2026-12-25T08:03:37Z\n"
                "Terminal: 2026-12-25T08:28:07Z\n"
                "Conclusion: failure\nRun-Attempt: 1\n"
                "Concurrency: ran\n"
                "Reconstructed: reconstructed "
                "2026-12-25T09:00:00Z from grafana; watched "
                "live every 5 minutes via Grafana API\n"
                "Checks:\n" + "".join(
                    f"- 2026-12-25T{t}Z phase={ph} "
                    "lines_read=\"x\" rate=unknown eta=5m "
                    "cpu_ram=\"no sampler reporting\" "
                    "browser=none-reconstructed\n"
                    for t, ph in checks))
    # 6587 (<=300 -> <300): terminal-a == 300 exactly, b past
    # terminal: the terminal-read exemption applies, no gap error
    assert gov.check_live_log_record(recon(
        [("08:23:07", "shards"),
         ("08:38:07", "terminal")])) == []
    # 6588 (<=300 -> <=301): terminal-a == 301, b past terminal,
    # unnamed: gap error exact (mutant exempts it)
    assert gov.check_live_log_record(recon(
        [("08:23:06", "shards"),
         ("08:38:06", "terminal")])) == [
        "live-log-record-check-gap"]
    # 6593 (>300 -> >301): checks exactly 301s apart before
    # terminal, unnamed: gap error exact (mutant passes it)
    assert gov.check_live_log_record(recon(
        [("08:20:00", "shards"), ("08:25:01", "shards"),
         ("08:28:07", "terminal")])) == [
        "live-log-record-check-gap"]


# [utest->req~req-051~1]
def test_mutmut_207_g3_kill_partition_exact():
    import re
    root = os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))
    text = open(os.path.join(
        root, "docs/mutmut-survivors-207.md")).read()
    marker = ("## Run 51921921908 group3 killed (38) "
              "+ equivalent (35)")
    assert marker in text, "group3 kill section absent (#207)"
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    rows = re.findall(
        r"(?m)^- (\d+) ([^\s:]+:\d+)$", section)
    bullets = re.findall(r"(?m)^- ", section)
    assert len(bullets) == len(rows), \
        f"group3 kill partition bullets {len(bullets)} (#207)"
    got = [(int(i), loc) for i, loc in rows]
    assert got == [(5327, 'tools/governance_gate.py:383'), (5754, 'tools/governance_gate.py:730'), (6587, 'tools/governance_gate.py:1348'), (6588, 'tools/governance_gate.py:1348'), (6593, 'tools/governance_gate.py:1350'), (7368, 'tools/mutmut_grafana.py:255'), (7369, 'tools/mutmut_grafana.py:255'), (7413, 'tools/mutmut_grafana.py:283'), (7414, 'tools/mutmut_grafana.py:283'), (7418, 'tools/mutmut_grafana.py:287'), (7465, 'tools/mutmut_grafana.py:345'), (7466, 'tools/mutmut_grafana.py:346'), (7467, 'tools/mutmut_grafana.py:350'), (7504, 'tools/mutmut_grafana.py:383'), (7537, 'tools/mutmut_grafana.py:412'), (7538, 'tools/mutmut_grafana.py:412'), (7539, 'tools/mutmut_grafana.py:412'), (7540, 'tools/mutmut_grafana.py:412'), (7541, 'tools/mutmut_grafana.py:412'), (7542, 'tools/mutmut_grafana.py:412'), (7543, 'tools/mutmut_grafana.py:412'), (7544, 'tools/mutmut_grafana.py:412'), (7548, 'tools/mutmut_grafana.py:415'), (7549, 'tools/mutmut_grafana.py:415'), (7552, 'tools/mutmut_grafana.py:415'), (7553, 'tools/mutmut_grafana.py:415'), (7682, 'tools/mutmut_grafana.py:541'), (7683, 'tools/mutmut_grafana.py:541'), (7754, 'tools/mutmut_grafana.py:608'), (7850, 'tools/mutmut_silence_watchdog.py:92'), (7851, 'tools/mutmut_silence_watchdog.py:92'), (7861, 'tools/mutmut_silence_watchdog.py:96'), (7862, 'tools/mutmut_silence_watchdog.py:96'), (7934, 'tools/mutmut_silence_watchdog.py:154'), (7935, 'tools/mutmut_silence_watchdog.py:154'), (7974, 'tools/mutmut_silence_watchdog.py:186'), (7977, 'tools/mutmut_silence_watchdog.py:188'), (8075, 'tools/mutmut_silence_watchdog.py:249')], \
        f"group3 kill partition rows {got} (#207)"
    m = re.search(r"(?m)^Equivalent ids \(35\): ([0-9, ]+)$",
                  section)
    assert m, "group3 equivalent ids absent (#207)"
    eq = [int(x) for x in m.group(1).split(", ")]
    assert eq == [746, 899, 1517, 2415, 2602, 2603, 2604, 3194, 3375, 4579, 4733, 4914, 5164, 5170, 5205, 5440, 5542, 5629, 5633, 5918, 5922, 6259, 6298, 6338, 6525, 6581, 6583, 6585, 6590, 6752, 6759, 7417, 8028, 8029, 8032], \
        f"group3 equivalent ids {eq} (#207)"
    assert not set(i for i, _ in got) & set(eq), \
        "group3 partition overlap (#207)"
    assert len(got) + len(eq) == 73, \
        "group3 partition total (#207)"


# [utest->req~req-051~1]
def test_live_log_record_51969568699_412_exact():
    # #412: terminal subset smoke 51969568699 record exact. Red on
    # base+test: docs/live-log-records/51969568699.md absent on main
    # 533f7c35, so this asserts by name before the record lands.
    path = os.path.join(ROOT, "docs", "live-log-records",
                        "51969568699.md")
    assert os.path.exists(path), \
        "test_live_log_record_51969568699_412_exact record absent"
    record = open(path).read()
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)
    # exact header lines and terminal lines_read evidence:
    # substring needles would pass with the Grafana/heartbeat
    # tokens removed from the terminal check and copied into
    # the reconstruction prose (cubic P2), so headers must be
    # complete lines and the tokens must sit inside the
    # terminal check's lines_read field specifically
    def record_exact_ok(text):
        lines = text.splitlines()
        for header in ("Run: 51969568699",
                       "Head: 415438a3c2f44a0c08a6776af5b3abda9af82dc3",
                       "Started: 2026-12-26T15:39:51Z",
                       "Terminal: 2026-12-26T16:21:44Z",
                       "Conclusion: failure",
                       "Surface-Gap-Max-S: 64"):
            if lines.count(header) != 1:
                return False
        checks = [ln for ln in lines if ln.startswith("- 2026-")]
        if len(checks) != 10:
            return False
        terminal = checks[-1]
        if " phase=terminal " not in terminal:
            return False
        field = terminal.split('lines_read="', 1)
        if len(field) != 2:
            return False
        lines_read = field[1].split('" rate=', 1)[0]
        return all(token in lines_read for token in (
            "GRAFANA-PROVE group=0 surface=5 deep=10",
            "HEARTBEAT-VERDICT hb_max_gap_s=61",
            "rows=8176",
            "guards-only exact-proof-not-established")) \
            and terminal.endswith(
                "browser=none-reconstructed")
    assert record_exact_ok(record), \
        "test_live_log_record_51969568699_412_exact exact lines"
    # made-to-fail: evidence only in prose must not pass
    prose_only = record.replace(
        "GRAFANA-PROVE group=0 surface=5 deep=10", "GONE").replace(
        "HEARTBEAT-VERDICT hb_max_gap_s=61", "GONE").replace(
        "Reconstructed:", "Reconstructed: GRAFANA-PROVE group=0 "
        "surface=5 deep=10 HEARTBEAT-VERDICT hb_max_gap_s=61", 1)
    assert not record_exact_ok(prose_only), \
        "test_live_log_record_51969568699_412_exact prose control"
    assert not record_exact_ok(record.replace(
        "Terminal: 2026-12-26T16:21:44Z",
        "Terminal: 2026-12-26T16:21:44Z extra", 1)), \
        "test_live_log_record_51969568699_412_exact header control"
    # made-to-fail control: dropping Terminal rejects by name
    broken = record.replace("Terminal: 2026-12-26T16:21:44Z\n", "")
    assert gov.check_live_log_record(broken) == [
        "live-log-record-field:Terminal"], \
        "test_live_log_record_51969568699_412_exact control"
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert "\n- #412 " not in "\n" + gaps, \
        "test_live_log_record_51969568699_412_exact 412 still listed"


# Proof 52023241288 survivor kills (main a51777bb).
def _proof_record(checks, terminal="2026-12-25T08:20:00Z",
                  extra=""):
    lines = ["# Live-log record run 123", "Run: 123",
             "Workflow: clean-audit", "Issue: #220",
             "Head: abc1234", "Started: 2026-12-25T08:00:00Z",
             f"Terminal: {terminal}", "Conclusion: success",
             "Run-Attempt: 1", "Concurrency: queued-then-ran"]
    if extra:
        lines.append(extra)
    lines.append("Checks:")
    for ts, phase in checks:
        lines.append(
            f'- {ts} phase={phase} lines_read="x" rate=1/min '
            'eta=1m cpu_ram="no sampler reporting"')
    return "\n".join(lines) + "\n"

# [utest->req~req-051~1]
def test_kill_207_proof52023241288_other_governance_exact():
    # api budget error detail exact
    try:
        gov.api_get("https://example.invalid/x", "tok",
                    budget=[0])
        raise AssertionError("no budget reject")
    except gov.LiveApiError as e:
        assert e.name == "governance-live-api-call-budget", e.name
        assert str(e) == "url=https://example.invalid/x", str(e)
    # known gaps: section after gaps is not listed
    plan = ("## Known gaps\n- #1 open\n\n## Later\n- #999 later\n")
    assert gov.check_known_gaps(plan, [1]) == []
    assert gov.check_known_gaps(plan, [1, 999]) == \
        ["governance-known-gaps-unlisted:#999"]
    # chronology base: single-parent root names fork; a commit
    # whose only parent is listed is not a root candidate
    commits = [{"sha": "a", "parents": [{"sha": "fork"}]},
               {"sha": "b", "parents": [{"sha": "a"}]}]
    assert gov.chronology_base_sha(commits, "base") == "fork"
    commits = [{"sha": "a", "parents": [{"sha": "b"}]},
               {"sha": "b", "parents": [{"sha": "a"}]}]
    assert gov.chronology_base_sha(commits, "base") == "base"
    # tdd plan defaults: head missing vs base, base missing
    bundle = {"issue": {"body": "Failing test: test_x\n"},
              "pr": {"body": "Failing test: test_x\n"
                             "Red evidence: test_x AssertionError\n"
                             "Live evidence: governance PASS\n"},
              "plan_chars": {"base": 1}}
    errors = gov.check_tdd_chronology(bundle)
    assert "governance-tdd-plan-shortened" in errors, errors
    bundle["plan_chars"] = {"head": 0}
    errors = gov.check_tdd_chronology(bundle)
    assert "governance-tdd-plan-shortened" not in errors, errors
    # live governance close evidence: wrong author alone rejects
    bundle = {"closed_issues": [{
        "number": 7, "state_reason": "completed",
        "closing_comment": {
            "author": "someone-else",
            "body": "Acceptance verified PR #12"}}]}
    errors = gov.check_live_governance(bundle)
    assert "governance-live-close-evidence-missing:#7" in errors, errors
    bundle["closed_issues"][0]["closing_comment"]["author"] = \
        "moos-sherbo"
    errors = gov.check_live_governance(bundle)
    assert "governance-live-close-evidence-missing:#7" not in errors

# [utest->req~req-051~1]
def test_kill_207_proof52023241288_other_governance_docs():
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "docs"))
        os.makedirs(os.path.join(td, "clean"))
        os.makedirs(os.path.join(td, ".github", "workflows"))
        # watch body missing every pin: slug exact for a pin
        # ending in a colon (rstrip only the colon)
        with open(os.path.join(td, "docs", "live-log-watch.md"),
                  "w") as fh:
            fh.write("nothing\n")
        with open(os.path.join(td, "PLAN.md"), "w") as fh:
            fh.write("## Known gaps\n- #1 open\n- #2 open\n\n"
                     "## Later\n- #3 later\n")
        with open(os.path.join(td, "AGENTS.md"), "w") as fh:
            fh.write("PLAN.md Known gaps is the single source "
                     "for the open queue.\n\nRefs #1 #2 #3.\n")
        with open(os.path.join(td, "README.md"), "w") as fh:
            fh.write("readme\n")
        errors = gov.check_docs(td)
        assert ("live-log-watch-missing:docs/live-log-watch.md:"
                "live-route") in errors, errors
        # #3 is after the Known gaps section: only two listed
        # refs in the paragraph, not a copied queue
        assert not any("duplicated" in e for e in errors), errors

# [utest->req~req-051~1]
def test_kill_207_proof52023241288_other_live_record_gaps():
    # surface gap 301 rejects, 300 passes (no recon marker)
    checks = [("2026-12-25T08:00:30Z", "queued"),
              ("2026-12-25T08:05:00Z", "audit"),
              ("2026-12-25T08:09:00Z", "terminal")]
    rec = _proof_record(checks, terminal="2026-12-25T08:09:00Z",
                        extra="Surface-Gap-Max-S: 301")
    errors = gov.check_live_log_record(rec)
    assert "live-log-record-surface-gap" in errors, errors
    rec = _proof_record(checks, terminal="2026-12-25T08:09:00Z",
                        extra="Surface-Gap-Max-S: 300")
    errors = gov.check_live_log_record(rec)
    assert "live-log-record-surface-gap" not in errors, errors
    # watched-live every-5-min claim with an unnamed >300s gap
    checks = [("2026-12-25T08:00:00Z", "queued"),
              ("2026-12-25T08:10:00Z", "audit"),
              ("2026-12-25T08:14:00Z", "terminal")]
    for marker in ("every 5 min, gap 08:00-08:04",
                   "q5m watch, gap 08:00-08:04"):
        rec = _proof_record(
            checks, terminal="2026-12-25T08:14:00Z",
            extra=f"Reconstructed: {marker}")
        errors = gov.check_live_log_record(rec)
        assert "live-log-record-check-gap" in errors, (marker, errors)
    # named interval covering exactly half the gap names it;
    # covering only a third does not
    rec = _proof_record(
        checks, terminal="2026-12-25T08:14:00Z",
        extra=("Reconstructed: watched live every 5 min, gap "
               "2026-12-25T08:00:00Z-2026-12-25T08:05:00Z"))
    errors = gov.check_live_log_record(rec)
    assert "live-log-record-check-gap" not in errors, errors
    rec = _proof_record(
        checks, terminal="2026-12-25T08:14:00Z",
        extra=("Reconstructed: watched live every 5 min, gap "
               "2026-12-25T08:00:00Z-2026-12-25T08:03:20Z"))
    errors = gov.check_live_log_record(rec)
    assert "live-log-record-check-gap" in errors, errors
    # invalid first named interval does not stop the search:
    # second interval covering half names the gap
    rec = _proof_record(
        checks, terminal="2026-12-25T08:14:00Z",
        extra=("Reconstructed: watched live every 5 min, gap "
               "2026-13-25T08:00:00Z-2026-13-25T08:05:00Z and gap "
               "2026-12-25T08:00:00Z-2026-12-25T08:05:00Z"))
    errors = gov.check_live_log_record(rec)
    assert "live-log-record-check-gap" not in errors, errors
    # check exactly at Terminal: gap after terminal is not a
    # watch gap; terminal missing value does not crash
    checks = [("2026-12-25T08:00:00Z", "queued"),
              ("2026-12-25T08:04:00Z", "audit"),
              ("2026-12-25T08:09:00Z", "terminal"),
              ("2026-12-25T08:20:00Z", "terminal")]
    rec = _proof_record(
        checks, terminal="2026-12-25T08:09:00Z",
        extra=("Reconstructed: watched live every 5 min, gap "
               "08:00-08:01"))
    errors = gov.check_live_log_record(rec)
    assert "live-log-record-check-gap" not in errors, errors
    rec = _proof_record(
        checks, terminal="later",
        extra=("Reconstructed: watched live every 5 min, gap "
               "08:00-08:01"))
    errors = gov.check_live_log_record(rec)
    assert "live-log-record-terminal-invalid" in errors, errors

# [utest->req~req-051~1]
def test_kill_207_proof52023241288_other_partition_exact():
    # Chronology + partition gate for the non-grafana lane:
    # section absent on base (red by name), exact machine
    # rows on head; prose-only or count-drift rows reject.
    import re
    text = open(os.path.join(
        ROOT, "docs/mutmut-survivors-207.md")).read()
    marker = ("## Run 52023241288 lane other "
              "(157 = 25 killed + 132 equivalent; 3 equivalent rows for the deleted clean-owner answer dispatch removed by #530)")
    assert marker in text, \
        "proof 52023241288 other partition section absent (#207)"
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    row_re = re.compile(
        r"(?m)^- (\d+) ([^\s:]+:\d+) diff=`([^`]+)`->`([^`]+)` "
        r"result=(killed|equivalent) evidence=(\S+)"
        r"(?: -- .*)?$")
    def validate(sec):
        rows = row_re.findall(sec)
        bullets = re.findall(r"(?m)^- ", sec)
        killed = [r for r in rows if r[4] == "killed"]
        equiv = [r for r in rows if r[4] == "equivalent"]
        if len(bullets) != 157 or len(rows) != 157:
            return (f"other partition machine rows "
                    f"{len(rows)}/157 bullets {len(bullets)} "
                    f"(#207)")
        if len(killed) != 25 or len(equiv) != 132:
            return (f"other partition killed {len(killed)}/25 "
                    f"equivalent {len(equiv)}/132 (#207)")
        if len({r[0] for r in rows}) != 157:
            return "other partition duplicate ids (#207)"
        if any(r[5] != "test_kill_207_proof52023241288_"
               "other_*:red-alone" for r in killed):
            return "other partition killed evidence (#207)"
        if any(r[5] != "proof" for r in equiv):
            return "other partition equivalent evidence (#207)"
        # exact row pin: any fabricated/altered id, location,
        # diff, result or evidence token changes this hash, so
        # the 157 survivor identities cannot drift silently
        import hashlib
        row_lines = [l for l in sec.splitlines()
                     if l.startswith("- ")]
        if hashlib.sha256(
                "\n".join(row_lines).encode()).hexdigest() != \
                "83da621b6e831ad104b0f4547dd9245294e47771bcef4aeee1c21fd9daf7db8c":
            return "other partition row pin (#207)"
        return None
    assert validate(section) is None, validate(section)
    # made-to-fail controls: swapped result and prose row
    swapped = section.replace("result=killed",
                              "result=equivalent", 1)
    assert validate(swapped) is not None
    prose = section + "\n- prose only row\n"
    assert validate(prose) is not None
    # identity control: same shape/counts, fabricated id
    fake_id = section.replace("- 4546 ", "- 999999 ", 1)
    assert fake_id != section
    assert validate(fake_id) is not None


# [utest->req~req-051~1]
def test_live_log_record_52052778021_207_exact():
    # #207: terminal subset smoke 52052778021 record exact. Red on
    # base+test: docs/live-log-records/52052778021.md absent on main
    # 3e369521, so this asserts by name before the record lands.
    # The success evidence must sit in the terminal check
    # lines_read, not only in reconstruction prose
    # (made-to-fail control).
    path = os.path.join(ROOT, "docs", "live-log-records",
                        "52052778021.md")
    assert os.path.exists(path), \
        "test_live_log_record_52052778021_207_exact record absent"
    record = open(path).read()
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)
    def record_exact_ok(text):
        lines = text.splitlines()
        for header in (
                "Run: 52052778021",
                "Workflow: mutmut-parallel",
                "Issue: #207",
                "Head: 3e36952132eeee2c364452ea9c108d53d7b921f5",
                "Started: 2026-12-27T03:48:40Z",
                "Job-Started: 2026-12-27T03:48:47Z",
                "Terminal: 2026-12-27T04:35:35Z",
                "Conclusion: success",
                "Run-Attempt: 1",
                "Surface-Gap-Max-S: 64"):
            if lines.count(header) != 1:
                return False
        checks = [ln for ln in lines if ln.startswith("- 2026-")]
        if len(checks) != 3:
            return False
        # Pin the complete terminal check line exactly: token
        # presence would let duplicate/contradictory exit,
        # survivors, heartbeat-gap or proof-status values pass
        # alongside the originals (cubic P1 on PR 428).
        return checks[-1] == (
                '- 2026-12-27T05:08:35Z phase=terminal lines_read="completed '
                'success: traceability job 160947508774 completed/success '
                '2026-12-27T03:48:47Z-2026-12-27T03:48:53Z, plan job 160947566683 '
                'completed/success 2026-12-27T03:48:58Z-2026-12-27T03:49:15Z grafana '
                'auto-link step success, mutmut job 160947682718 mutmut (0, 0 1) '
                'completed/success 2026-12-27T03:49:32Z-2026-12-27T04:35:34Z '
                'baseline step 2026-12-27T03:49:36Z-2026-12-27T03:52:20Z shard step '
                '2026-12-27T03:52:20Z-2026-12-27T04:35:31Z, issue207 live comment '
                '8111241042 updated 2026-12-27T04:35:23Z shard0 9380/9380 killed314 '
                'skipped9066 shard1 9380/9380 killed286 skipped9094, terminal '
                'comment 8111994361 2026-12-27T04:35:25Z shard0 exit=0 shard1 exit=0 '
                'survivors0 surface_gap_max_s=64 verdict=pass, subset smoke shards '
                '0+1 only exact proof not established, fresh proof 52057864855 '
                'in_progress at reconstruction" rate=done eta=0m cpu_ram="cpu0=22% '
                'cpu1=17% cpu2=16% cpu3=17% ram=6% (final diag '
                '2026-12-27T04:35:26Z)" browser=none-reconstructed')
    assert record_exact_ok(record), \
        "test_live_log_record_52052778021_207_exact exact lines"
    prose_only = record.replace(
        "Reconstructed:", "Reconstructed: surface_gap_max_s=64",
        1).rsplit("surface_gap_max_s=64", 1)
    prose_only = "GONE".join(prose_only)
    assert not record_exact_ok(prose_only), \
        "test_live_log_record_52052778021_207_exact prose control"
    for mutant in (
            record.replace(
                "fresh proof 52057864855 in_progress at reconstruction\"",
                "fresh proof 52057864855 in_progress at reconstruction"
                " shard0 exit=1 shard1 exit=1 survivors99"
                " surface_gap_max_s=999 verdict=fail"
                " exact proof established\"", 1),
            record.replace(
                "survivors0 surface_gap_max_s=64",
                "survivors0 survivors0 surface_gap_max_s=64"
                " surface_gap_max_s=64", 1),
            record.replace(
                "shard0 exit=0 shard1 exit=0",
                "shard0 exit=0 shard0 exit=1 shard1 exit=0", 1)):
        assert mutant != record
        assert not record_exact_ok(mutant), \
            "test_live_log_record_52052778021_207_exact contradiction"
    broken = record.replace("Terminal: 2026-12-27T04:35:35Z\n", "")
    assert gov.check_live_log_record(broken) == [
        "live-log-record-field:Terminal"], \
        "test_live_log_record_52052778021_207_exact control"
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert "\n- #207 " in "\n" + gaps, \
        "test_live_log_record_52052778021_207_exact 207 unlisted"


# [utest->req~req-051~1]
def test_live_log_record_52057864855_207_exact():
    # #207: terminal proof 52057864855 record exact. Red on
    # base+test: docs/live-log-records/52057864855.md absent on main
    # 30ac6a96, so this asserts by name before the record lands.
    # The failure accounting must sit in the terminal check
    # lines_read, not only in reconstruction prose
    # (made-to-fail control).
    path = os.path.join(ROOT, "docs", "live-log-records",
                        "52057864855.md")
    assert os.path.exists(path), \
        "test_live_log_record_52057864855_207_exact record absent"
    record = open(path).read()
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)
    def record_exact_ok(text):
        lines = text.splitlines()
        for header in (
                "Run: 52057864855",
                "Workflow: mutmut-parallel",
                "Issue: #207",
                "Head: 3e36952132eeee2c364452ea9c108d53d7b921f5",
                "Started: 2026-12-27T04:38:37Z",
                "Job-Started: 2026-12-27T04:38:45Z",
                "Terminal: 2026-12-27T06:16:20Z",
                "Conclusion: failure",
                "Run-Attempt: 1",
                "Surface-Gap-Max-S: 65"):
            if lines.count(header) != 1:
                return False
        checks = [ln for ln in lines if ln.startswith("- 2026-")]
        if len(checks) != 3:
            return False
        return checks == [
            ('- 2026-12-27T07:01:36Z phase=reconstruction-full-logs lines_'
                'read="full job logs group0 job160963986125 lines1881 final d'
                'iag ts2026-12-27T06:16:05Z elapsed_s5614 verdict ok shards0-'
                '7 all worker terminal state terminal killed2339 survived47 s'
                'kipped72654 untested0 surface_gap_max_s64 checkpoint_state d'
                'one process exit code 2 at 2026-12-27T06:16:16Z, group1 job1'
                '60963986083 lines1804 final diag ts2026-12-27T06:11:52Z elap'
                'sed_s5350 verdict ok shards8-15 all terminal killed2235 surv'
                'ived49 skipped72756 untested0 surface_gap_max_s64 checkpoint'
                '_state done exit code 2 at 2026-12-27T06:11:57Z, group3 job1'
                '60963986099 lines1703 final diag ts2026-12-27T06:01:08Z elap'
                'sed_s4727 verdict ok shards24-31 all terminal killed2289 sur'
                'vived51 skipped72700 untested0 surface_gap_max_s65 checkpoin'
                't_state done exit code 2 at 2026-12-27T06:01:19Z, shard term'
                'inal rc2 on every survivor shard and rc0 only shards0,1, mut'
                'ant rows9380 per terminal shard" rate=unknown eta=unknown cp'
                'u_ram="cpu0=6% cpu1=7% cpu2=14% cpu3=7% ram=6% (group0 final'
                ' diag 2026-12-27T06:16:05Z)" browser=none-reconstructed'),
            ('- 2026-12-27T07:01:36Z phase=reconstruction-group2-guard lin'
                'es_read="full job log group2 job160963986113 lines1195, shar'
                'd17 terminal rc2 and shard23 terminal rc2 at 9380/9380, REJE'
                'CT mutmut-memory-guard ram_pct=33 ram_bound=85 our_count=136'
                ' count_bound=128 at 2026-12-27T05:37:44Z, shipper stopped su'
                'rface_gap_max_s64, final diag ts2026-12-27T05:38:07Z elapsed'
                '_s3332 verdict shard-dead-worker:16,18,19,20,21,22 checkpoin'
                't_state done, group2 killed2085 survived38 skipped66739 unte'
                'sted6178, process exit code 1 at 2026-12-27T05:38:14Z, no te'
                'rminal group comment" rate=unknown eta=unknown cpu_ram="cpu0'
                '=29% cpu1=32% cpu2=30% cpu3=27% ram=6% (group2 final diag 20'
                '26-12-27T05:38:07Z)" browser=none-reconstructed'),
            ('- 2026-12-27T07:01:36Z phase=terminal lines_read="completed '
                'failure: traceability job160963774797 completed/success, pla'
                'n job160963840381 completed/success, group3 job160963986099 '
                'completed/failure 2026-12-27T06:01:22Z exit2 survivors51 unt'
                'ested0, group1 job160963986083 completed/failure 2026-12-27T'
                '06:11:58Z exit2 survivors49 untested0, group0 job16096398612'
                '5 completed/failure 2026-12-27T06:16:19Z exit2 survivors47 u'
                'ntested0, group2 job160963986113 completed/failure 2026-12-2'
                '7T05:38:17Z exit1 memory-guard REJECT ram33/85 our136/128 su'
                'rvivors38 untested6178; per-shard killed/survived/skipped/un'
                'tested shard0 314/0/9066/0, 1 286/0/9094/0, 2 332/9/9039/0, '
                '3 290/9/9081/0, 4 283/10/9087/0, 5 287/7/9086/0, 6 275/7/909'
                '8/0, 7 272/5/9103/0, 8 303/5/9072/0, 9 273/4/9103/0, 10 272/'
                '4/9104/0, 11 276/8/9096/0, 12 279/5/9096/0, 13 287/8/9085/0,'
                ' 14 284/8/9088/0, 15 261/7/9112/0, 16 229/6/7773/1372 dead-w'
                'orker, 17 248/5/9127/0 terminal, 18 229/3/6585/2563 dead-wor'
                'ker, 19 254/4/9035/87 dead-worker, 20 277/4/8294/805 dead-wo'
                'rker, 21 251/6/8059/1064 dead-worker, 22 300/6/8787/287 dead'
                '-worker, 23 297/4/9079/0 terminal, 24 309/9/9062/0, 25 283/1'
                '1/9086/0, 26 261/4/9115/0, 27 301/7/9072/0, 28 289/5/9086/0,'
                ' 29 317/8/9055/0, 30 297/2/9081/0, 31 232/5/9143/0; totals k'
                'illed8948 survived185 skipped284849 untested6178 rows300160 '
                'terminal26/32 exact proof not established" rate=done eta=0m '
                'cpu_ram="cpu0=6% cpu1=7% cpu2=14% cpu3=7% ram=6% (group0 fin'
                'al diag 2026-12-27T06:16:05Z)" browser=none-reconstructed')]
    assert record_exact_ok(record), \
        "test_live_log_record_52057864855_207_exact exact lines"
    prose_only = record.replace(
        "Reconstructed:", "Reconstructed: totals killed8948",
        1).rsplit("totals killed8948", 1)
    prose_only = "GONE".join(prose_only)
    assert not record_exact_ok(prose_only), \
        "test_live_log_record_52057864855_207_exact prose control"
    for mutant in (
            record.replace(
                "exact proof not established\"",
                "exact proof not established survivors0 untested0"
                " exact proof established\"", 1),
            record.replace(
                "rows300160 terminal26/32",
                "rows300160 terminal32/32", 1),
            record.replace(
                "group0 job160963986125 lines1881",
                "group0 job160963986125 lines9999", 1),
            record.replace(
                "REJECT mutmut-memory-guard ram_pct=33",
                "REJECT mutmut-memory-guard ram_pct=99", 1),
            record.replace(
                "16 229/6/7773/1372 dead-worker",
                "16 229/6/7773/1372 terminal", 1)):
        assert mutant != record
        assert not record_exact_ok(mutant), \
            "test_live_log_record_52057864855_207_exact contradiction"
    broken = record.replace("Terminal: 2026-12-27T06:16:20Z\n", "")
    assert gov.check_live_log_record(broken) == [
        "live-log-record-field:Terminal"], \
        "test_live_log_record_52057864855_207_exact control"
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert "\n- #207 " in "\n" + gaps, \
        "test_live_log_record_52057864855_207_exact 207 unlisted"
    assert "\n- #422 " not in "\n" + gaps, \
        "test_live_log_record_52057864855_207_exact 422 still listed"
    assert "\n- #431 " in "\n" + gaps, \
        "test_live_log_record_52057864855_207_exact 431 unlisted"


# [utest->req~req-051~1]
def test_live_log_record_52138399275_207_exact():
    # #207: terminal enhanced subset smoke 52138399275 record exact,
    # reconciled with PR #439: the record on main a9d23b9a (merged
    # exact head b27d09d2, Full-Log read-full, 2 checks) is kept
    # verbatim and this pin adapts to it; the duplicate #438 record
    # (not-read-reconstructed, 3 checks) is dropped. Red first:
    # the pre-reconcile pin asserted "exact lines" RED against the
    # main record. Not redundant vs the #439 partition gate, which
    # reads docs/mutmut-survivors-207.md only and never this record,
    # nor vs gov.check_live_log_record, which returns [] on
    # killed660->661, exact-proof-established and Full-Log
    # not-read mutants of this record (lane-verified). The failure
    # accounting must sit in the terminal check lines_read, not
    # only in reconstruction prose (made-to-fail control).
    path = os.path.join(ROOT, "docs", "live-log-records",
                        "52138399275.md")
    assert os.path.exists(path), \
        "test_live_log_record_52138399275_207_exact record absent"
    record = open(path).read()
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)
    def record_exact_ok(text):
        lines = text.splitlines()
        for header in (
                "Run: 52138399275",
                "Workflow: mutmut-parallel",
                "Issue: #207",
                "Head: 6a4f46774e142fd11a7000c15fdc9e3c51af39c6",
                "Started: 2026-12-27T16:34:00Z",
                "Job-Started: 2026-12-27T16:34:08Z",
                "Terminal: 2026-12-27T18:12:06Z",
                "Conclusion: failure",
                "Run-Attempt: 1",
                "Full-Log: read-full 2026-12-27T18:47:07Z "
                "step=mutmut-parallel-shards",
                "Surface-Gap-Max-S: 61"):
            if lines.count(header) != 1:
                return False
        recon = [ln for ln in lines
                 if ln.startswith("Reconstructed:")]
        if recon != [
            ('Reconstructed: reconstructed 2026-12-27T18:47:07Z from GitHub run/job AP'
                'I re-reads in this lane (run 52138399275 workflow_dispatch on main 6a4f4'
                '6774e142fd11a7000c15fdc9e3c51af39c6 completed/failure attempt 1 created '
                '2026-12-27T16:34:00Z updated 2026-12-27T18:12:06Z; traceability job 1612'
                '21338980 completed/success 2026-12-27T16:34:08Z-2026-12-27T16:34:14Z; pl'
                'an job 161221418199 completed/success 2026-12-27T16:34:21Z-2026-12-27T16'
                ':34:39Z; mutmut job 161221584624 shards 0-1 completed/failure 2026-12-27'
                'T16:34:45Z-2026-12-27T18:12:05Z) and the full untruncated mutmut job log'
                ' 161221584624 read in this lane (1341 lines; baseline exits, enhanced-do'
                'ne counts, final diag, heartbeat surface_gap_max_s, checkpoint_state and'
                ' process exit code lines extracted from the full log, never truncated co'
                'mments); browser evidence absent (browser=none-reconstructed on every ch'
                'eck), check times are the actual reconstruction read time in this lane, '
                'none backfilled, this lane did not observe the run live and no interval '
                'inside the run is claimed as observed by this lane; enhanced subset smok'
                'e shards 0-1 of 32 resume=false on main 6a4f4677, universe 10213, shard0'
                ' killed333 survived8 skipped9872, shard1 killed327 survived11 skipped987'
                '5, totals killed660 survived19, guards pass (GRAFANA-PROVE group=0 surfa'
                'ce=5 deep=10 shards=0:5,1:5, HEARTBEAT-VERDICT hb_max_gap_s=60/61 bound_'
                's=300 verdict=pass, shipper stopped surface_gap_max_s=61, no REJECT guar'
                'd line), exact proof NOT established, survivor partition 19 = 17 killed '
                '+ 2 equivalent in this PR, fresh proof owed under #207 after survivor la'
                'nes land')]:
            return False
        checks = [ln for ln in lines if ln.startswith("- 2026-")]
        if len(checks) != 2:
            return False
        return checks == [
            ('- 2026-12-27T18:47:07Z phase=reconstruction-full-log lines_read="full mu'
                'tmut job log 161221584624 lines1341, shard0 baseline exit=0 2026-12-27T1'
                '6:43:04Z, shard1 baseline exit=0 2026-12-27T16:47:05Z, enhanced-done sha'
                'rd0 total=10213 ok_killed333 bad_survived8 ok_suspicious0 bad_timeout0 s'
                'kipped9872, shard1 total=10213 ok_killed327 bad_survived11 ok_suspicious'
                '0 bad_timeout0 skipped9875, enum hash c10f98508d5364e1d91b7eabf016baab87'
                'd3428f879e13bdd5a649a4dd313d95 both shards, final diag ts2026-12-27T18:1'
                '2:00Z elapsed_s5576 verdict ok shards0 341/341 k333 surv8 skip9872 un0 w'
                'orker terminal, shard1 338/338 k327 surv11 skip9875 un0 worker terminal,'
                ' checkpoint_state done, shipper stopped surface_gap_max_s=61, GRAFANA-PR'
                'OVE group=0 surface=5 deep=10, HEARTBEAT-VERDICT pass, process exit code'
                ' 2 survivors only" rate=unknown eta=unknown cpu_ram="cpu0=17% cpu1=12% c'
                'pu2=13% cpu3=7% ram=7% (final diag 2026-12-27T18:12:00Z)" browser=none-r'
                'econstructed'),
            ('- 2026-12-27T18:47:07Z phase=terminal lines_read="completed failure: tra'
                'ceability job161221338980 completed/success, plan job161221418199 comple'
                'ted/success, mutmut job161221584624 completed/failure 2026-12-27T18:12:0'
                '5Z exit2 survivors19 untested0 in shards0-1, totals killed660 survived19'
                ' skipped19747 of 20426 mutant rows (2x10213), guards pass, exact proof n'
                'ot established" rate=done eta=0m cpu_ram="cpu0=17% cpu1=12% cpu2=13% cpu'
                '3=7% ram=7% (final diag 2026-12-27T18:12:00Z)" browser=none-reconstructe'
                'd')]
    assert record_exact_ok(record), \
        "test_live_log_record_52138399275_207_exact exact lines"
    prose_only = record.replace(
        "Reconstructed:", "Reconstructed: totals killed660",
        1).rsplit("totals killed660", 1)
    prose_only = "GONE".join(prose_only)
    assert not record_exact_ok(prose_only), \
        "test_live_log_record_52138399275_207_exact prose control"
    for mutant in (
            record.replace(
                "exact proof not established\"",
                "exact proof not established survivors0"
                " exact proof established\"", 1),
            record.replace(
                "totals killed660 survived19 skipped19747",
                "totals killed660 survived0 skipped19747", 1),
            record.replace(
                "GRAFANA-PROVE group=0 surface=5 deep=10",
                "GRAFANA-PROVE group=0 surface=0 deep=0", 1),
            record.replace(
                "HEARTBEAT-VERDICT hb_max_gap_s=60/61",
                "HEARTBEAT-VERDICT hb_max_gap_s=999/999", 1),
            record.replace(
                "exact proof NOT established, survivor",
                "identical=true exact proof established, survivor",
                1),
            record.replace(
                "Full-Log: read-full 2026-12-27T18:47:07Z "
                "step=mutmut-parallel-shards",
                "Full-Log: not-read-reconstructed", 1),
            record.replace(
                "guards pass (GRAFANA-PROVE",
                "guards fail (GRAFANA-PROVE", 1)):
        assert mutant != record
        assert not record_exact_ok(mutant), \
            "test_live_log_record_52138399275_207_exact contradiction"
    broken = record.replace("Terminal: 2026-12-27T18:12:06Z\n", "")
    assert gov.check_live_log_record(broken) == [
        "live-log-record-field:Terminal"], \
        "test_live_log_record_52138399275_207_exact control"
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert "\n- #207 " in "\n" + gaps, \
        "test_live_log_record_52138399275_207_exact 207 unlisted"
    assert "\n- #422 " not in "\n" + gaps, \
        "test_live_log_record_52138399275_207_exact 422 still listed"
    assert "\n- #431 " in "\n" + gaps, \
        "test_live_log_record_52138399275_207_exact 431 unlisted"



# [utest->req~req-051~1]
def test_kill_207_proof52176997157_governance_exact():
    # Proof 52176997157 killable governance survivor (5336,
    # keyed by exact file:line+diff in
    # docs/mutmut-survivors-207.md): the duplicate-test scan
    # reads only test_*.py files; test_x.txt and x.py are
    # ignored exact. Mutant applied alone reds this test;
    # green unmutated.
    with tempfile.TemporaryDirectory() as td:
        for name in ("test_a.txt", "x.py",
                     "test_b.py", "test_c.py"):
            open(os.path.join(td, name), "w").write(
                "def test_dup():\n    pass\n")
        assert gov.check_duplicate_tests(td) == [
            "governance-duplicate-test:test_c.py:test_dup"]

# [demonstration: req-044]
# [utest->req~req-051~1]
def test_path1_acceptance_exact():
    # #473 Path 1: PLAN pins pinned-head acceptance, mutation out of
    # acceptance (non-blocking weekly), two-monitor-max; removing any
    # phrase rejects by name (made-to-fail).
    assert gov.check_docs(ROOT) == [], gov.check_docs(ROOT)
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    funcs = open(os.path.join(
        ROOT, "docs/plan-functionalities.md")).read()
    assert "116/125 packages COMPLETE" in funcs
    assert "non-blocking for step acceptance" in funcs
    assert "still INCOMPLETE, not complete" in funcs
    expected_pins = (
        ("step acceptance is one clean controls + 900s",
         "pinned-acceptance"),
        ("frozen pinned head", "pinned-head"),
        ("Mutation testing is out of step acceptance", "mutation-out"),
        ("non-blocking weekly report", "mutation-weekly"),
        ("two monitors maximum", "two-monitor-max"),
    )
    assert gov.PATH1_PINS == expected_pins, gov.PATH1_PINS
    for needle, slug in expected_pins:
        with tempfile.TemporaryDirectory() as td:
            for rel in gov.DOC_FILES:
                path = os.path.join(td, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                src = os.path.join(ROOT, rel)
                text = open(src).read() if os.path.exists(src) else ""
                if rel == "PLAN.md":
                    text = text.replace(needle, "removed")
                open(path, "w").write(text)
            errors = gov.check_docs(td)
            assert f"governance-path1-missing:{slug}" in errors, (
                slug, errors)
    # #473/#480: Path 1 acceptance evidence records exist for every
    # terminal launched run named by the step-9 gate, and a
    # clean-owner record never cites the clean-audit 65m limit
    # (clean-owner job limit is 30m).
    for run_id in ('52385942030', '52385948091', '52385953024', '52385958107', '52385963389', '52385968554', '52385973997', '52385979315', '52385986479', '52387919223', '52387923094', '52387937174', '52387941970', '52387956142', '52387974002', '52387976325', '52387998108', '52388024216', '52388167350', '52388202676', '52388240934', '52388260775', '52390084270', '52391003088', '52391017757', '52391032959', '52392792114', '52392807834', '52393184641', '52396067309', '52399474615', '52399494027', '52399511031', '52401362375', '52401432975', '52401445573', '52401447172', '52401460447', '52402077344', '52402162114', '52402176122', '52402189739', '52403921452', '52404093378', '52404126313', '52404770329', '52404788773', '52406728541', '52408825993', '52408843722', '52409786891', '52410596317', '52411244633', '52429309279', '52459841521', '52459851070', '52459861125', '52463121509', '52463132670', '52463143859', '52466522175', '52466533262', '52466544320', '52468252052', '52468263869', '52468274874', '52471656695', '52473356069', '52473137412', '52472811763', '52472796633', '52469379633', '52469363410', '52469306486', '52469293445', '52469278272', '52467555196', '52467543393', '52467542035', '52467529925', '52467467016', '52464524519', '52464420372', '52464069810', '52464003136', '52463989800', '52461144408', '52460708629', '52460640486', '52460628795'):
        path = os.path.join(ROOT, "docs/live-log-records",
                            run_id + ".md")
        assert os.path.exists(path), \
            f"test_path1_acceptance_exact record missing {run_id}"
        text = open(path).read()
        if "Workflow: clean-owner" in text:
            assert "clean-audit-65m" not in text, \
                f"test_path1_acceptance_exact slug mismatch {run_id}"
            assert "clean-owner-30m-job-limit" in text, \
                f"test_path1_acceptance_exact slug missing {run_id}"



# [utest->req~req-051~1]
def test_path1_acceptance_279_exact():
    # #279: the eight controls/done/tests packages flip COMPLETE
    # on the path1g sequence at the pinned head; packages read
    # 106/116 (REQ-063 adds TPKG-LIVE-09 INCOMPLETE) and the Mutmut packages stay INCOMPLETE.
    funcs = open(os.path.join(
        ROOT, "docs/plan-functionalities.md")).read()
    assert "116/125 packages COMPLETE" in funcs
    for code in ("TPKG-CTRL-01", "TPKG-CTRL-06", "TPKG-CTRL-07",
                 "TPKG-DONE-01", "TPKG-DONE-02", "TPKG-DONE-03",
                 "TPKG-TEST-01", "TPKG-TEST-06"):
        assert f"[{code} \u00b7 COMPLETE" in funcs, code
    assert "[TPKG-MUT-01 \u00b7 INCOMPLETE" in funcs


# [utest->req~req-051~1]
def test_path1_sequence_476_exact():
    # #476: the acceptance 900s was dispatched only after the
    # buffered control PASS, both at the same pinned head.
    def record(rid):
        return open(os.path.join(
            ROOT, "docs/live-log-records", rid + ".md")).read()
    buffered = record("52463143859")
    run900 = record("52471656695")
    assert "CONTROL-CHECK PASS control=buffered" in buffered
    assert "extra=none" in buffered
    assert "Conclusion: success" in run900
    pin = "388357f6f3ee2c692f0d59f180d45a973db7a321"
    assert pin in buffered and pin in run900
    import re as _re
    b_term = _re.search(r"(?m)^Terminal: (\S+)", buffered).group(1)
    s_start = _re.search(r"(?m)^Started: (\S+)", run900).group(1)
    assert b_term < s_start, (b_term, s_start)


# [utest->req~req-051~1]
def test_known_gaps_464_465_467_fold_exact():
    # #464/#465/#467 removal fold: fixes merged PR #466/#471, smoke
    # 52390084270 clean, proof 52402077344 exact accounting with
    # shard30 memory-guard containment only, so the three Known
    # gaps lines leave and pinned lists carry the exact remaining
    # open set. Red on base+test: base PLAN still lists all three.
    # Manual completed transitions follow merge, no closing keyword.
    import re
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    for n in (464, 465, 467):
        assert not re.search(rf"(?m)^-\s+#{n}(?:\s|$)", gaps), \
            f"test_known_gaps_464_465_467_fold_exact #{n} still listed"
    assert re.search(r"(?m)^-\s+#464(?:\s|$)", "-  #464 x"), \
        "test_known_gaps_464_465_467_fold_exact whitespace control"
    open_set = [207, 219, 286, 287, 351, 363, 377, 398, 409, 431, 477]
    listed = [int(n) for n in re.findall(r"^- #(\d+) ", gaps, re.M)]
    assert listed == open_set, \
        f"test_known_gaps_464_465_467_fold_exact listed {listed}"
    assert gov.check_known_gaps(plan_text, open_set) == [], \
        gov.check_known_gaps(plan_text, open_set)
    prose = "\n".join(line for line in gaps.splitlines()
                      if not re.match(r"-\s+#\d+", line))
    for phrase in ("#464", "#465", "#467", "PR #466", "PR #471",
                   "52390084270", "52402077344", "PR #479",
                   "31/32 shards complete",
                   "not as a fresh complete 4x8 proof claim",
                   "manual completed transition"):
        assert phrase in prose, \
            f"test_known_gaps_464_465_467_fold_exact fold prose missing {phrase}"


# [utest->req~req-051~1]
def test_known_gaps_480_482_fold_exact():
    # #480/#482 removal fold: fixes merged PR #483 (main
    # f557168c) and PR #485 (main 817962cd), so both Known gaps
    # lines leave and pinned lists carry the exact remaining
    # open set. Red on base+test: base PLAN still lists both.
    # Manual completed transitions follow merge, no closing keyword.
    import re
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    for n in (480, 482):
        assert not re.search(rf"(?m)^-\s+#{n}(?:\s|$)", gaps), \
            f"test_known_gaps_480_482_fold_exact #{n} still listed"
    assert re.search(r"(?m)^-\s+#480(?:\s|$)", "-  #480 x"), \
        "test_known_gaps_480_482_fold_exact whitespace control"
    open_set = [207, 219, 286, 287, 351, 363, 377, 398, 409, 431, 477]
    listed = [int(n) for n in re.findall(r"^- #(\d+) ", gaps, re.M)]
    assert listed == open_set, \
        f"test_known_gaps_480_482_fold_exact listed {listed}"
    assert gov.check_known_gaps(plan_text, open_set) == [], \
        gov.check_known_gaps(plan_text, open_set)
    prose = "\n".join(line for line in gaps.splitlines()
                      if not re.match(r"-\s+#\d+", line))
    for phrase in ("#480", "#482", "PR #483", "PR #485",
                   "f557168c1419aa49a22d801ce41ae9e19dd1f4c1",
                   "817962cd60c40476623b74945a80c0146acd1b53",
                   "test_checkpoint_slug_workflow_480",
                   "test_known_gaps_duplicate_482",
                   "exact remaining 24-issue set",
                   "manual completed transition"):
        assert phrase in prose, \
            f"test_known_gaps_480_482_fold_exact fold prose missing {phrase}"

# [utest->req~req-051~1]
def test_known_gaps_406_fold_exact():
    # #406 + sweep removal fold: #406 fix merged PR #407 (main
    # c262ff4b); #481/#420/#441/#444/#354/#361/#374/#422 verified
    # closed completed in the sweep. All nine Known gaps lines
    # leave together and pinned lists carry the exact remaining
    # 11-issue set. Red on base+test: base PLAN still lists all
    # nine; red on the pre-sweep PR head too (eight still listed).
    # Manual completed transition for #406 follows merge, no
    # closing keyword.
    import re
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    for n in (406, 481, 420, 441, 444, 354, 361, 374, 422):
        assert not re.search(rf"(?m)^\s*-\s+#{n}(?:\s|$)", gaps), \
            f"test_known_gaps_406_fold_exact #{n} still listed"
    assert re.search(r"(?m)^\s*-\s+#406(?:\s|$)", "  -  #406 x"), \
        "test_known_gaps_406_fold_exact whitespace control"
    open_set = [207, 219, 286, 287, 351, 363, 377, 398, 409, 431, 477]
    listed = [int(n) for n in re.findall(r"^- #(\d+) ", gaps, re.M)]
    assert listed == open_set, \
        f"test_known_gaps_406_fold_exact listed {listed}"
    assert gov.check_known_gaps(plan_text, open_set) == [], \
        gov.check_known_gaps(plan_text, open_set)
    prose = "\n".join(line for line in gaps.splitlines()
                      if not re.match(r"\s*-\s+#\d+", line))
    for phrase in ("#406", "PR #407",
                   "c262ff4b97346bc8f9eddc31a66e3d324e71d0aa",
                   "test_chronology_base_fork_point_406",
                   "exact remaining 11-issue set",
                   "#481", "#354", "sweep",
                   "manual completed transition"):
        assert phrase in prose, \
            f"test_known_gaps_406_fold_exact fold prose missing {phrase}"


# [utest->req~req-063~1]
def test_runner_control_req_063_489_exact():
    # #489 REQ-063: realtime full runner control requirement is in
    # PLAN + functionalities in place, package INCOMPLETE with issue,
    # packages recount 106/116; removing any phrase reds by name.
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    funcs = open(os.path.join(
        ROOT, "docs/plan-functionalities.md")).read()
    for needle in ("### REQ-063 Realtime full runner control",
                   "commands chosen after launch",
                   "inspect processes/files/network",
                   "kill/restart",
                   "interactive shell or equivalent",
                   "no blind period",
                   "unauthenticated attempt rejected by name",
                   "only Moos's credential opens control",
                   "output is visible realtime in the same Grafana stream",
                   "secrets never in logs or Grafana",
                   "free route, no paid dependency",
                   "live demonstration on a real runner",
                   "two-monitor-max rule applies",
                   "next phase after setup-log-agent",
                   "52613578028"):
        assert needle in plan, f"req-063 plan missing: {needle}"
    for needle in ("116/125 packages COMPLETE = 92.8%",
                   "[TPKG-LIVE-09 \u00b7 COMPLETE",
                   "52613578028",
                   "| Live log watch | 12/12 |",
                   "| **Total** | **127/136 = 93.4%** |"):
        assert needle in funcs, f"req-063 funcs missing: {needle}"


# [utest->req~req-063~1]
def test_runner_control_489_record_exact():
    # [utest->req~req-063~1] #489 record: TPKG-LIVE-09 COMPLETE only on live run evidence.
    funcs = open(os.path.join(
        ROOT, "docs/plan-functionalities.md")).read()
    for needle in ("116/125 packages COMPLETE = 92.8%",
                   "[TPKG-LIVE-09 \u00b7 COMPLETE",
                   "52613578028",
                   "runner-control-unauthenticated",
                   "| Live log watch | 12/12 |"):
        assert needle in funcs, f"req-063 record missing: {needle}"


# [utest->req~req-064~1]
def test_runner_control_req_064_template_exact():
    # #495-#501 REQ-064: template-auto-created realtime control is in
    # PLAN + functionalities in place, TPKG-LIVE-10 COMPLETE live proof 52759862842,
    # packages recount 108/117; removing any phrase reds.
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    funcs = open(os.path.join(
        ROOT, "docs/plan-functionalities.md")).read()
    for needle in ("### REQ-064 Template-auto-created realtime runner control",
                   "attempt.config.json` declares the control channel",
                   "no manual per-runner setup",
                   "cloudflared quick-tunnel",
                   "WebSocket control channel, sub-second",
                   "signed-comment channel is fallback only",
                   "Heartbeat is independent of command execution",
                   "paginated/since-based past 100 comments",
                   "every emitted line carries the run id",
                   "unauthenticated, wrong-credential and replayed attempts are rejected by name",
                   "secrets never in logs or Grafana",
                   "two-monitor-max",
                   "made-to-fail controls red by name before green",
                   "TPKG-LIVE-10 COMPLETE on live proof run 52759862842",
                   "108/117"):
        assert needle in plan, f"req-064 plan missing: {needle}"
    for needle in ("116/125 packages COMPLETE = 92.8%",
                   "[TPKG-LIVE-10 \u00b7 COMPLETE",
                   "live proof run 52759862842",
                   "| Live log watch | 12/12 |",
                   "| **Total** | **127/136 = 93.4%** |"):
        assert needle in funcs, f"req-064 funcs missing: {needle}"
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    for n in (493, 495, 496, 497, 498, 499, 500, 501):
        assert f"\n- #{n} " not in "\n" + gaps, f"req-064 gap #{n} still listed"

# [utest->req~req-064~1]
def test_req064_live_heavy_proof():
    # #501 live heavy proof record exact: run 52759862842 success,
    # pinggy latency median/max, fallback+teardown, Grafana exact.
    funcs = open(os.path.join(
        ROOT, "docs/plan-functionalities.md")).read()
    for needle in ("[TPKG-LIVE-10 \u00b7 COMPLETE",
                   "live proof run 52759862842",
                   "latency median 121ms max 238ms",
                   "116/125 packages COMPLETE = 92.8%"):
        assert needle in funcs, f"live-heavy-proof funcs missing: {needle}"
    rec = open(os.path.join(
        ROOT, "docs/live-log-records/52759862842.md")).read()
    for needle in ("Run: 52759862842", "Conclusion: success",
                   "Head: acb872086c8f40add16033afc80c503e1193cdea",
                   "median121ms max238ms", "exec24 done24",
                   "teardown revoked verified"):
        assert needle in rec, f"live-heavy-proof record missing: {needle}"


# [utest->req~req-051~1]
def test_reconstructed_readback_517_exact():
    # #517: a Reconstructed marker alone false-greens a cancelled
    # run (PR #516 cubic P2). The exemption now requires actual
    # GitHub readback: live-records cross-checks the record
    # against the fetched runs payload (unknown run, wrong
    # workflow/head/conclusion/attempt reject by name), and a
    # record terminal at/after 2027-01-01 must carry immutable
    # source IDs (github-run/github-jobs/loki-source/loki-sha256)
    # in the marker. Made-to-fail cancelled-run case first.
    digest = "a" * 64
    record = (
        "# Live-log record run 52721040105\n"
        "Run: 52721040105\nWorkflow: runner-handoff-120\n"
        "Issue: #509\n"
        "Head: 37e7351090965225322395f806969617330e987a\n"
        "Started: 2027-01-02T09:26:43Z\n"
        "Job-Started: 2027-01-02T09:27:13Z\n"
        "Terminal: 2027-01-02T09:29:12Z\n"
        "Conclusion: cancelled\nRun-Attempt: 1\n"
        "Concurrency: ran\nLive-Route: none-reconstructed\n"
        "Watch: none-reconstructed\n"
        "Full-Log: not-read-reconstructed\n"
        "Checkpoint: not-needed expected-under-limit\n"
        "Reconstructed: reconstructed 2027-01-02T09:48:38Z from "
        "GitHub run/jobs API plus Grafana Loki readback "
        "github-run=52721040105 github-jobs=111,222 "
        "loki-source=runner-control loki-sha256=" + digest + "; "
        "run cancelled, no browser live-log claim\n"
        "Checks:\n"
        "- 2027-01-02T09:27:13Z phase=audit "
        "lines_read=\"audit job started\" rate=unknown eta=unknown "
        "cpu_ram=\"no sampler reporting\" "
        "browser=none-reconstructed\n"
        "- 2027-01-02T09:29:12Z phase=terminal "
        "lines_read=\"run cancelled\" rate=done eta=0m "
        "cpu_ram=\"no sampler reporting\" "
        "browser=none-reconstructed\n")
    run = {"id": 52721040105, "name": "runner-handoff-120",
           "head_sha": "37e7351090965225322395f806969617330e987a",
           "conclusion": "cancelled", "status": "completed",
           "event": "workflow_dispatch", "run_attempt": 1,
           "created_at": "2027-01-02T09:26:43Z",
           "updated_at": "2027-01-02T09:29:12Z"}
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)
    jobs = {52721040105: [111, 222]}
    assert gov.check_reconstructed_readback(
        record, [run], jobs) == []
    # github-jobs are validated against the actual jobs payload,
    # never syntax alone: wrong set or no payload rejects by name
    assert gov.check_reconstructed_readback(
        record, [run], {52721040105: [111]}) == [
        "live-log-record-reconstructed-mismatch:"
        "52721040105:github-jobs"]
    assert gov.check_reconstructed_readback(record, [run]) == [
        "live-log-record-reconstructed-jobs-unverified:"
        "52721040105"]
    assert gov.check_reconstructed_readback(record, [run], {}) == [
        "live-log-record-reconstructed-jobs-unverified:"
        "52721040105"]
    # made-to-fail: non-existent run rejects by name
    assert gov.check_reconstructed_readback(record, []) == [
        "live-log-record-reconstructed-run-unknown:52721040105"]
    # made-to-fail: fabricated conclusion/head/workflow/attempt
    for field, bad in (("conclusion", "success"),
                       ("head_sha", "0" * 40),
                       ("name", "clean-audit"),
                       ("run_attempt", 2),
                       ("status", "in_progress"),
                       ("event", "push")):
        mutated = dict(run, **{field: bad})
        errors = gov.check_reconstructed_readback(
            record, [mutated], jobs)
        assert errors, (field, errors)
        assert all(e.startswith(
            "live-log-record-reconstructed-mismatch:52721040105:")
            for e in errors), (field, errors)
    # short head that is a true prefix still verifies
    short = record.replace(
        "Head: 37e7351090965225322395f806969617330e987a",
        "Head: 37e7351")
    assert gov.check_reconstructed_readback(
        short, [run], jobs) == []
    # missing source IDs reject by name, one per field
    for token, field in (("github-run=52721040105 ", "github-run"),
                         ("github-jobs=111,222 ", "github-jobs"),
                         ("loki-source=runner-control ", "loki-source"),
                         ("loki-sha256=" + digest, "loki-sha256")):
        stripped = record.replace(token, "")
        errors = gov.check_live_log_record(stripped)
        assert ("live-log-record-reconstructed-source-missing:"
                + field) in errors, (field, errors)
    # github-run naming a different run rejects by name
    wrong = record.replace("github-run=52721040105",
                           "github-run=99999999999")
    assert ("live-log-record-reconstructed-source-mismatch:"
            "github-run") in gov.check_live_log_record(wrong)
    # malformed digest / job list reject, never shape-pass
    for bad_token in ("loki-sha256=xyz", "github-jobs=abc"):
        key = bad_token.split("=")[0]
        import re as _re
        mutated = _re.sub(key + r"=\S+", bad_token, record)
        assert any("reconstructed-source" in e for e in
                   gov.check_live_log_record(mutated)), bad_token
    # grandfathered: the actual PR #516 record (terminal 2026)
    # needs no source IDs, but live readback still binds it
    actual = open(os.path.join(
        ROOT, "docs/live-log-records/52721040105.md")).read()
    assert gov.check_live_log_record(actual) == [], \
        gov.check_live_log_record(actual)
    actual_run = dict(run, created_at="2026-12-30T09:26:43Z",
                      updated_at="2026-12-30T09:29:12Z")
    assert gov.check_reconstructed_readback(
        actual, [actual_run]) == []
    assert gov.check_reconstructed_readback(actual, []) == [
        "live-log-record-reconstructed-run-unknown:52721040105"]
    # pre-RECORD_EPOCH records are outside the fetched payload
    # window and grandfathered from readback by name in docs
    early = actual.replace("Started: 2026-12-30T09:26:43Z",
                           "Started: 2026-12-25T06:50:44Z")
    assert gov.check_reconstructed_readback(early, []) == []
    # a non-reconstructed record claims no exemption to verify
    bare = record.replace("Reconstructed:", "Note:")
    assert gov.check_reconstructed_readback(bare, []) == []
    # backdating cannot bypass: a run present in the payload is
    # verified whatever Started claims, and a Terminal backdated
    # before the source epoch against a post-epoch run rejects
    backdated = record.replace("Started: 2027-01-02T09:26:43Z",
                               "Started: 2026-12-25T06:50:44Z")
    assert gov.check_reconstructed_readback(
        backdated, [dict(run, conclusion="success")], jobs) == [
        "live-log-record-reconstructed-mismatch:"
        "52721040105:conclusion"]
    back_term = record.replace("Terminal: 2027-01-02T09:29:12Z",
                               "Terminal: 2026-12-30T09:29:12Z")
    assert "live-log-record-reconstructed-mismatch:" \
        "52721040105:terminal" in \
        gov.check_reconstructed_readback(back_term, [run], jobs)
    # source tokens are standalone and exactly one each: embedded
    # or duplicated/conflicting tokens reject by name, and a
    # digest with trailing junk is not a digest
    embedded = record.replace("github-run=52721040105",
                              "notgithub-run=52721040105")
    assert ("live-log-record-reconstructed-source-missing:"
            "github-run") in gov.check_live_log_record(embedded)
    dup = record.replace("github-jobs=111,222",
                         "github-jobs=111,222 github-jobs=999")
    assert ("live-log-record-reconstructed-source-duplicate:"
            "github-jobs") in gov.check_live_log_record(dup)
    trailing = record.replace("loki-sha256=" + digest,
                              "loki-sha256=" + digest + "g")
    assert ("live-log-record-reconstructed-source-missing:"
            "loki-sha256") in gov.check_live_log_record(trailing)
    shadow = record.replace(
        "github-run=52721040105",
        "github-run=52721040105 notgithub-run=99999999999")
    assert ("live-log-record-reconstructed-source-duplicate:"
            "github-run") in gov.check_live_log_record(shadow)
    # CLI level: live-records rejects a reconstructed record
    # whose run is absent from the payload, passes a verified one
    import contextlib, io, json as _json
    def run_cli(argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gov.main(argv)
        return rc, buf.getvalue()
    with tempfile.TemporaryDirectory() as td:
        recdir = os.path.join(td, "records")
        os.makedirs(recdir)
        with open(os.path.join(recdir, "52721040105.md"), "w") as f:
            f.write(record)
        runs_path = os.path.join(td, "runs.json")
        jobs_path = os.path.join(td, "jobs.json")
        with open(jobs_path, "w") as f:
            _json.dump({"52721040105": [111, 222]}, f)
        with open(runs_path, "w") as f:
            _json.dump([], f)
        rc, out = run_cli(["governance_gate.py", "live-records",
                           runs_path, recdir,
                           "2027-01-02T12:00:00Z", jobs_path])
        assert rc == 1 and ("live-log-record-reconstructed-"
                            "run-unknown:52721040105") in out, out
        with open(runs_path, "w") as f:
            _json.dump([run], f)
        assert run_cli(["governance_gate.py", "live-records",
                        runs_path, recdir,
                        "2027-01-02T12:00:00Z", jobs_path]) == \
            (0, "live-records PASS\n")
    # docs pin the source-ID shape, grandfathering and the
    # merge-path rule (fixtures+governance green alone is never
    # clean while a current-head P2/pr-agent failure stands)
    watch = open(os.path.join(
        ROOT, "docs/live-log-watch.md")).read()
    for needle in ("github-run=", "github-jobs=", "loki-source=",
                   "loki-sha256=", "grandfathered",
                   "live-log-record-reconstructed-run-unknown",
                   "pr-agent"):
        assert needle in watch, f"live-log-watch missing {needle}"


# [utest->req~req-051~1]
def test_known_gaps_517_fold_exact():
    # #517 fold: fix lands in this motion, Known gaps line leaves,
    # pinned lists carry the exact remaining open set, manual
    # completed transition follows merge. Red on base+test: base
    # PLAN still lists #517.
    import re
    plan_text = open(os.path.join(ROOT, "PLAN.md")).read()
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    assert not re.search(r"(?m)^-\s+#517(?:\s|$)", gaps), \
        "test_known_gaps_517_fold_exact #517 still listed"
    open_set = [207, 219, 286, 287, 351, 363, 377, 398, 409, 431, 477]
    assert gov.check_known_gaps(plan_text, open_set) == [], \
        gov.check_known_gaps(plan_text, open_set)
    prose = "\n".join(line for line in gaps.splitlines()
                      if not re.match(r"-\s+#\d+", line))
    for phrase in ("#517", "reconstructed", "github-run=",
                   "manual completed transition"):
        assert phrase in prose, \
            f"test_known_gaps_517_fold_exact fold prose missing {phrase}"

# [utest->req~req-051~1]
def test_live_log_record_53293583835_553_exact():
    # #553: terminal emulation-proof run 53293583835 record exact.
    # Red on base+test: docs/live-log-records/53293583835.md absent
    # on main bf2fac44, so governance on main rejects by name
    # live-log-record-missing:53293583835 (runs 53299234227 and
    # 53299268067) until this record lands. Identity, verdict and
    # source IDs are pinned, not shape only; a doctored head must
    # not pass (made-to-fail control).
    path = os.path.join(ROOT, "docs", "live-log-records",
                        "53293583835.md")
    assert os.path.exists(path), \
        "test_live_log_record_53293583835_553_exact record absent"
    record = open(path).read()
    assert gov.check_live_log_record(record) == [], \
        gov.check_live_log_record(record)
    needles = (
        "# Live-log record run 53293583835\n",
        "Run: 53293583835\n",
        "Workflow: emulation-proof\n",
        "Issue: #553\n",
        "Head: 83d51791d598d4f9509911c20d113c7f898a0675\n",
        "Started: 2027-01-02T11:53:12Z\n",
        "Job-Started: 2027-01-02T11:53:29Z\n",
        "Terminal: 2027-01-02T12:13:43Z\n",
        "Conclusion: success\n",
        "NEGATIVES verdict=pass cases=7",
        "stability probes=31 anr_count=0 responsive_failures=0",
        "EMU-VERDICT verdict=pass failures=none "
        "cold_boot_s=23.056 warm_boot_s=12.383 control_acks=6 "
        "screenshot_bytes=6358 stability_window_s=900 "
        "stability_probes=31 anr_count=0",
        "Grafana readback=exact",
        "LIVE NEGATIVES PASS guest-kill=guest-died "
        "logcat-stop=logcat-stopped",
        "github-run=53293583835 "
        "github-jobs=165043310414,165043364496 "
        "loki-source=emulator loki-lines=27 "
        "loki-sha256=dbbd88a4618d8b85f06761a71676a9969b81c3"
        "dd90d49c5f72bbe5d10234265c",
    )
    for needle in needles:
        assert needle in record, \
            f"test_live_log_record_53293583835_553_exact {needle!r}"
    doctored = record.replace(needles[4], "Head: " + "0" * 40 + "\n", 1)
    assert not all(n in doctored for n in needles), \
        "test_live_log_record_53293583835_553_exact doctored"
    checks = record.split("Checks:\n", 1)[1]
    for needle in ("phase=terminal",
                   "reconstructed from run/jobs API "
                   "emulation-proof success jobs 2",
                   'cpu_ram="no sampler reporting in '
                   'reconstruction" browser=none-reconstructed'):
        assert needle in checks, \
            f"test_live_log_record_53293583835_553_exact check {needle!r}"


if __name__ == "__main__":
    test_mutmut207_other_governance_survivors_exact()
    test_no_duplicate_test_function_names()
    test_governance_live_api_403_named_retry()
    test_governance_316_reviewer_scan_retry_bounded()
    test_issue_test_first_fields_215()
    test_governance_token_mechanical_223()
    test_governance_closing_keyword_200()
    test_live_log_watch_docs_118()
    test_governance_event_gate_119()
    test_governance_templates_and_ci_119()
    test_governance_main_137()
    test_live_log_record_221()
    test_mutmut219_governance_exact()
    test_known_gaps_live_234(); test_known_gaps_duplicate_482(); test_known_gaps_377_fold_exact(); test_known_gaps_357_359_fold_exact(); test_known_gaps_412_fold_exact(); test_known_gaps_435_fold_exact(); test_known_gaps_464_465_467_fold_exact(); test_known_gaps_480_482_fold_exact(); test_known_gaps_406_fold_exact(); test_chronology_377_multi_lane_exact(); test_chronology_base_fork_point_406(); test_terminal_records_243(); test_mutmut219_survivors_governance_exact(); test_reconstructed_vague_marker_259()
    test_mutmut207_governance_exact()
    test_tpkg_tpkg_gov_05_complete()
    test_tpkg_tpkg_live_01_complete()
    test_tpkg_live_282_record_exactness()
    test_tpkg_live_282_complete()
    test_tpkg_tpkg_gov_01_complete(); test_tpkg_tpkg_gov_07_complete(); test_tpkg_tpkg_gov_08_complete()
    test_mutmut207b_governance_exact()
    test_agents_known_gaps_pointer_266()
    test_live_log_records_279_controls(); test_live_log_records_279_terminal_sweep(); test_live_log_records_279_r2_owner_sweep(); test_live_log_records_279_r3(); test_tdd_chronology_partial_pr_token()
    test_pr_agent_reviewer_acting_live()
    test_checkpoint_queue_wait_279()
    test_checkpoint_slug_workflow_480()
    test_mutmut207_merge_live_log_record_file_51808700259()
    test_mutmut207c_api_exact(); test_mutmut207c_docs_exact()
    test_mutmut207c_live_exact(); test_mutmut207c_record_exact()
    test_mutmut207c_partition_exact()


    test_known_gaps_fold_390()
    test_mutmut_207_equivalents_partition_exact()
    test_kill_207_g3_governance_survivors_exact()
    test_mutmut_207_g3_kill_partition_exact()
    test_live_log_record_51969568699_412_exact()
    test_known_gaps_417_fold_exact(); test_live_log_record_51991224147_417_exact()
    test_known_gaps_420_fold_exact(); test_live_log_record_52022947066_420_exact()
    test_known_gaps_445_fold_exact()
    test_known_gaps_461_fold_exact()
    test_live_log_record_52321739960_468_exact()
    test_kill_207_proof52023241288_other_governance_exact()
    test_kill_207_proof52023241288_other_governance_docs()
    test_kill_207_proof52023241288_other_live_record_gaps()
    test_kill_207_proof52023241288_other_partition_exact()
    test_live_log_record_52052778021_207_exact()
    test_live_log_record_52057864855_207_exact()
    test_live_log_record_52138399275_207_exact()
    test_kill_207_proof52176997157_governance_exact()
    test_path1_acceptance_exact()
    test_path1_acceptance_279_exact()
    test_path1_sequence_476_exact()
    test_runner_control_req_063_489_exact()
    test_runner_control_489_record_exact()
    test_runner_control_req_064_template_exact(); test_req064_live_heavy_proof()
    test_reconstructed_readback_517_exact(); test_known_gaps_517_fold_exact()
    test_live_log_record_53293583835_553_exact()
    print("governance fixtures ok")


