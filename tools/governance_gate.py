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
    elif "issue" in payload:
        issue = payload["issue"]
        if not _real_labels(issue):
            errors.append("governance-label-missing")
        if not re.search(r"(?i)acceptance", issue.get("body") or ""):
            errors.append("governance-acceptance-missing")
    else:
        errors.append("governance-event-unknown")
    return errors


def main(argv):
    if len(argv) < 2 or argv[1] not in ("docs", "event"):
        print("REJECT governance-usage: docs [root] | event [event.json]")
        return 1
    if argv[1] == "docs":
        errors = check_docs(argv[2] if len(argv) > 2 else ".")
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
