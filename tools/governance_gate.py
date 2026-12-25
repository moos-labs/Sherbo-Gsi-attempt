#!/usr/bin/env python3
"""Deterministic, LLM-free governance gate (#118 + #119).

  python3 tools/governance_gate.py docs [root]
      AGENTS.md / README.md / PLAN.md / docs/live-log-watch.md carry the
      live-log-watch rule; issue+PR templates require a real label and
      TDD evidence; the governance workflow runs this gate in CI.
  python3 tools/governance_gate.py event [event.json]
      A GitHub issue/PR event payload carries a real label (a review-
      effort label alone is not one) and, for PRs, failing-test-first
      evidence. Models may propose; this tool judges.

Every failure is named: REJECT governance-<name> / live-log-watch-... .
"""
import datetime
import json
import os
import re
import sys

DOC_FILES = (
    "AGENTS.md",
    "README.md",
    "PLAN.md",
    "docs/live-log-watch.md",
    ".github/ISSUE_TEMPLATE/work-item.md",
    ".github/pull_request_template.md",
    ".github/workflows/governance.yml",
)

LIVE_LOG_PHRASES = (
    "no blind runs",
    "browser",
    "every 5 minutes",
    "per-core",
    "full untruncated log",
    "before any redispatch",
    "rate",
    "eta",
    "checkpoint/resume",
)
LIVE_LOG_FILES = ("AGENTS.md", "README.md", "PLAN.md",
                  "docs/live-log-watch.md")

TEMPLATE_FIELDS = ("Failing test:", "Red evidence:", "Acceptance:",
                   "Live evidence:")
TEMPLATE_FILES = (".github/ISSUE_TEMPLATE/work-item.md",
                  ".github/pull_request_template.md")

WORKFLOW_NEEDLES = ("issues:", "pull_request:",
                    "tools/governance_gate.py docs",
                    "tools/governance_gate.py event",
                    "tools/test_governance_gate.py",
                    "timeout-minutes:")

PLACEHOLDERS = ("", "todo", "tbd", "n/a", "none", "-", "<fill in>")

# #200: GitHub auto-closes an issue when a merged PR's title/body or a
# commit message carries a closing keyword + issue ref — anywhere,
# including a review bot's appended summary ("Fixes #141" in cubic's
# summary closed #141 twice before acceptance). No PR may carry one;
# issues close manually only after acceptance is verified. Negations
# ("does not close #141") and conventional prefixes ("fix(#141):")
# are not closing keywords and stay green.
_CLOSING_RE = re.compile(
    r"(?i)(?<!not )(?<!n't )(?<!never )"
    r"\b(?:close|closes|closed|fix|fixes|fixed|resolve|resolves|resolved)"
    r"\b(?!\()[^.\n]*?#(\d+)")


def _closing_keywords(text):
    return [f"governance-closing-keyword:#{n}"
            for n in _CLOSING_RE.findall(text or "")]


def check_commits(commits):
    if not isinstance(commits, list):
        return ["governance-commits-malformed"]
    errors = []
    for entry in commits:
        message = ((entry.get("commit") or {}).get("message")
                   if isinstance(entry, dict) else None)
        if not isinstance(message, str):
            return ["governance-commits-malformed"]
        errors.extend(_closing_keywords(message))
    return errors


def _norm(text):
    return re.sub(r"\s+", " ", text.lower()).replace("/ ", "/")


def _read(root, rel):
    path = os.path.join(root, rel)
    if not os.path.exists(path):
        return None
    with open(path) as fh:
        return fh.read()


def check_docs(root="."):
    errors = []
    for rel in LIVE_LOG_FILES:
        text = _read(root, rel)
        if text is None:
            errors.append(f"live-log-watch-missing:{rel}:file")
            continue
        norm = _norm(text)
        for phrase in LIVE_LOG_PHRASES:
            if phrase not in norm:
                slug = phrase.replace(" ", "-").replace("/", "-")
                errors.append(f"live-log-watch-missing:{rel}:{slug}")
    for rel in TEMPLATE_FILES:
        text = _read(root, rel)
        if text is None:
            errors.append(f"governance-template-missing:{rel}:file")
            continue
        for field in TEMPLATE_FIELDS:
            if field not in text:
                slug = field.rstrip(":").lower().replace(" ", "-")
                errors.append(f"governance-template-missing:{rel}:{slug}")
        if "real label" not in text.lower():
            errors.append(f"governance-template-missing:{rel}:real-label")
    wf = _read(root, ".github/workflows/governance.yml")
    if wf is None:
        errors.append("governance-workflow-missing:file")
    else:
        for needle in WORKFLOW_NEEDLES:
            if needle not in wf:
                errors.append(f"governance-workflow-missing:{needle}")
    return errors


def _field(body, name):
    m = re.search(rf"(?im)^{re.escape(name)}:\s*(.+)$", body or "")
    if not m:
        return None
    value = m.group(1).strip().strip("`")
    return None if value.lower() in PLACEHOLDERS or \
        value.lower().startswith(("todo", "tbd", "<")) else value


def _real_labels(item):
    return [label.get("name", "") for label in item.get("labels") or []
            if label.get("name") and
            not label["name"].lower().startswith("review effort")]


def check_event(payload):
    errors = []
    if "pull_request" in payload:
        pr = payload["pull_request"]
        body = pr.get("body") or ""
        if not _real_labels(pr):
            errors.append("governance-label-missing")
        if not re.search(r"(?i)\bissue:\s*#\d+", body):
            errors.append("governance-issue-ref-missing")
        failing = _field(body, "Failing test")
        if not failing or not re.search(r"\btest_\w+", failing):
            errors.append("governance-failing-test-missing")
        if not _field(body, "Red evidence"):
            errors.append("governance-red-evidence-missing")
        if not _field(body, "Acceptance"):
            errors.append("governance-acceptance-missing")
        if not _field(body, "Live evidence"):
            errors.append("governance-live-evidence-missing")
        errors.extend(_closing_keywords(pr.get("title")))
        errors.extend(_closing_keywords(body))
    elif "issue" in payload:
        issue = payload["issue"]
        if not _real_labels(issue):
            errors.append("governance-label-missing")
        if not re.search(r"(?i)acceptance", issue.get("body") or ""):
            errors.append("governance-acceptance-missing")
    else:
        errors.append("governance-event-unknown")
    return errors


LIVE_RECORD_FIELDS = ("Run", "Workflow", "Issue", "Head", "Started",
                      "Terminal", "Conclusion", "Run-Attempt",
                      "Concurrency")
LIVE_CHECK_FIELDS = ("phase", "lines_read", "rate", "eta", "cpu_ram")


def _parse_ts(value):
    try:
        return datetime.datetime.strptime(
            value, "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return None


def check_live_log_record(text):
    """#221 auditable per-run live-log record: named fields, checks at
    most 5 minutes apart from start to terminal, each check carrying
    phase/lines actually read/rate/ETA/per-core CPU+RAM (or the
    explicit no-sampler statement). Every defect rejects by name."""
    errors = []
    fields = {}
    for name in LIVE_RECORD_FIELDS:
        m = re.search(rf"(?m)^{re.escape(name)}:[ \t]*(.+)$", text or "")
        value = m.group(1).strip() if m else ""
        if not value or value.lower() in PLACEHOLDERS:
            errors.append(f"live-log-record-field:{name}")
        fields[name] = value
    if fields["Run"] and not fields["Run"].isdigit():
        errors.append("live-log-record-run-invalid")
    if fields["Run-Attempt"] and not (
            fields["Run-Attempt"].isdigit()
            and int(fields["Run-Attempt"]) >= 1):
        errors.append("live-log-record-run-attempt-invalid")
    if fields["Head"] and not re.fullmatch(
            r"[0-9a-f]{7,40}", fields["Head"]):
        errors.append("live-log-record-head-invalid")
    started = _parse_ts(fields["Started"])
    terminal = _parse_ts(fields["Terminal"])
    if fields["Started"] and started is None:
        errors.append("live-log-record-started-invalid")
    if fields["Terminal"] and terminal is None:
        errors.append("live-log-record-terminal-invalid")
    checks = []
    for line in (text or "").splitlines():
        m = re.match(r"^- (\S+) (.*)$", line)
        if not m:
            continue
        when = _parse_ts(m.group(1))
        if when is None:
            errors.append("live-log-record-check-time-invalid")
            continue
        for field in LIVE_CHECK_FIELDS:
            if not re.search(rf"\b{field}=", m.group(2)):
                errors.append(f"live-log-record-check-field:{field}")
        checks.append(when)
    if not checks:
        errors.append("live-log-record-checks-missing")
    elif started is not None and terminal is not None:
        points = [started] + sorted(checks) + [terminal]
        if checks != sorted(checks) or checks[0] < started \
                or (checks[-1] - terminal).total_seconds() > 300:
            errors.append("live-log-record-check-order")
        if any((b - a).total_seconds() > 300
               for a, b in zip(points, points[1:])):
            errors.append("live-log-record-check-gap")
    return errors


def main(argv):
    if len(argv) < 2 or argv[1] not in (
            "docs", "event", "commits", "live-record"):
        print("REJECT governance-usage: docs [root] | event [event.json]"
              " | commits [commits.json] | live-record [record.md]")
        return 1
    if argv[1] == "live-record":
        try:
            with open(argv[2]) as fh:
                errors = check_live_log_record(fh.read())
        except (IndexError, OSError) as exc:
            print(f"REJECT live-log-record-unreadable: {exc}")
            return 1
        for error in errors:
            print(f"REJECT {error}")
        if errors:
            return 1
        print("live-record PASS")
        return 0
    if argv[1] == "docs":
        errors = check_docs(argv[2] if len(argv) > 2 else ".")
    elif argv[1] == "commits":
        try:
            with open(argv[2]) as fh:
                errors = check_commits(json.load(fh))
        except (IndexError, OSError, ValueError) as exc:
            print(f"REJECT governance-commits-unreadable: {exc}")
            return 1
    else:
        path = argv[2] if len(argv) > 2 else os.environ.get(
            "GITHUB_EVENT_PATH", "")
        try:
            with open(path) as fh:
                payload = json.load(fh)
        except (OSError, ValueError) as exc:
            print(f"REJECT governance-event-unreadable: {exc}")
            return 1
        errors = check_event(payload)
    for error in errors:
        print(f"REJECT {error}")
    if errors:
        return 1
    print(f"governance {argv[1]} PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
