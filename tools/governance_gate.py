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
    "docs/grafana-tokens.md",
    "clean/log_agent.py",
    ".github/ISSUE_TEMPLATE/work-item.md",
    ".github/pull_request_template.md",
    ".github/workflows/governance.yml",
)

# #223: REQ-001..005 are mechanical, not inspection prose. Each pinned
# statement must be present in its named file, the token registry must
# agree with the controller's policy table, and the bootstrap token
# name must never appear in a workflow (never a runner secret).
REQ_PINS = (
    ("PLAN.md", "req~req-001~1", "governance-req-missing:req-001"),
    ("PLAN.md", "req~req-002~1", "governance-req-missing:req-002"),
    ("PLAN.md", "req~req-003~1", "governance-req-missing:req-003"),
    ("PLAN.md", "req~req-004~1", "governance-req-missing:req-004"),
    ("PLAN.md", "req~req-005~1", "governance-req-missing:req-005"),
    ("PLAN.md", "single plan source",
     "governance-req-missing:single-plan-source"),
    ("AGENTS.md", "PLAN.md", "governance-req-missing:plan-source"),
    ("AGENTS.md", "Ins has no role", "governance-req-missing:ins-no-role"),
    ("README.md", "moos-labs/Sherbo-Gsi-attempt",
     "governance-req-missing:public-repo"),
    ("docs/grafana-tokens.md", "never a runner secret",
     "governance-token-registry-missing:bootstrap-not-runner-secret"),
    ("docs/grafana-tokens.md", "mint, rotate and",
     "governance-token-registry-missing:bootstrap-mint-rotate-revoke"),
)
TOKEN_POLICIES = (
    ("clean-log-write", "1c182715-3980-44e4-88f8-c2005e941557",
     "logs:write", "LOKI_WRITE_TOKEN"),
    ("clean-log-read", "83d4d805-3856-401b-a8ae-ea9e8a0dc858",
     "logs:read", "LOKI_READ_TOKEN"),
    ("clean-owner-read", "d4fb800d-018d-45a1-afe3-f5d7e2a79850",
     "logs:read", "LOKI_OWNER_READ_TOKEN"),
    ("clean-owner-write", "35cea444-0b22-4319-9039-424e00be6668",
     "logs:write", "LOKI_OWNER_WRITE_TOKEN"),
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
                    "tools/governance_gate.py known-gaps",
                    "tools/governance_gate.py live-records",
                    "tools/test_governance_gate.py",
                    "timeout-minutes:", "runner-")

# #282 TPKG-LIVE-01..08: the watch mechanism body must name the
# exact record/prelaunch fields; removing one is red by name.
WATCH_BODY_PINS = ("Live-Route:", "Watch:", "browser=moos-browser",
                   "Full-Log:", "Checkpoint:", "runner-<slug>",
                   "prelaunch")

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
    body = _read(root, "docs/live-log-watch.md")
    if body is not None:
        for pin in WATCH_BODY_PINS:
            if pin not in body:
                slug = pin.rstrip(":").lower().replace("=", "-") \
                    .replace("<", "").replace(">", "")
                errors.append(
                    f"live-log-watch-missing:docs/live-log-watch.md:"
                    f"{slug}")
    for rel, needle, error in REQ_PINS:
        text = _read(root, rel)
        if text is None or _norm(needle) not in _norm(text):
            errors.append(error)
    registry = _read(root, "docs/grafana-tokens.md") or ""
    controller = _read(root, "clean/log_agent.py") or ""
    rows = {m.group(1): m.groups()[1:] for m in re.finditer(
        r"(?m)^\| `([\w-]+)` \| `([0-9a-f-]{36})` \| `(logs:\w+)`"
        r" \|[^|]*\| `(\w+)` \|$", registry)}
    owner_id = re.search(
        r'OWNER_READ_POLICY_ID = "([0-9a-f-]{36})"', controller)
    entries = {}
    for m in re.finditer(
            r'"([\w-]+)": \((?:"([0-9a-f-]{36})"|OWNER_READ_POLICY_ID),'
            r'\s*\("(logs:\w+)",\)\)', controller):
        entries[m.group(1)] = (
            m.group(2) or (owner_id.group(1) if owner_id else ""),
            m.group(3))
    for name, policy_id, scope, secret in TOKEN_POLICIES:
        if rows.get(name) != (policy_id, scope, secret) or \
                entries.get(name) != (policy_id, scope):
            errors.append(f"governance-token-registry-missing:{name}")
    for name in sorted(set(rows) | set(entries)):
        if name not in {p[0] for p in TOKEN_POLICIES}:
            errors.append(f"governance-token-registry-unexpected:{name}")
    wfdir = os.path.join(root, ".github/workflows")
    if os.path.isdir(wfdir):
        for fn in sorted(os.listdir(wfdir)):
            text = _read(root, os.path.join(".github/workflows", fn))
            if text and "GRAFANA_CLOUD_TOKEN" in text:
                errors.append(f"governance-bootstrap-in-workflow:{fn}")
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


def _tdd_errors(body):
    # #215: issues carry the same test-first fields as PRs; acceptance
    # prose alone is not evidence on either.
    errors = []
    failing = _field(body, "Failing test")
    if not failing or not re.search(r"\btest_\w+", failing):
        errors.append("governance-failing-test-missing")
    if not _field(body, "Red evidence"):
        errors.append("governance-red-evidence-missing")
    if not _field(body, "Acceptance"):
        errors.append("governance-acceptance-missing")
    if not _field(body, "Live evidence"):
        errors.append("governance-live-evidence-missing")
    return errors


def check_event(payload):
    errors = []
    if "pull_request" in payload:
        pr = payload["pull_request"]
        body = pr.get("body") or ""
        if not _real_labels(pr):
            errors.append("governance-label-missing")
        if not re.search(r"(?i)\bissue:\s*#\d+", body):
            errors.append("governance-issue-ref-missing")
        errors.extend(_tdd_errors(body))
        errors.extend(_closing_keywords(pr.get("title")))
        errors.extend(_closing_keywords(body))
    elif "issue" in payload:
        issue = payload["issue"]
        if not _real_labels(issue):
            errors.append("governance-label-missing")
        errors.extend(_tdd_errors(issue.get("body") or ""))
    else:
        errors.append("governance-event-unknown")
    return errors


LIVE_RECORD_FIELDS = ("Run", "Workflow", "Issue", "Head", "Started",
                      "Terminal", "Conclusion", "Run-Attempt",
                      "Concurrency")
# #282: exactness fields required on records of runs started at or
# after this epoch (earlier records are grandfathered, the same
# transition shape as RECORD_EPOCH; a field present earlier is
# still validated). Live-Route = pre-launch guarantee verified
# advancing, Watch = cron/hook instantiation fired immediately,
# Full-Log = full untruncated log read before redispatch,
# Checkpoint = checkpoint/resume design for long runs; each check
# additionally carries browser=moos-browser q5m evidence, or the
# named none-reconstructed absence on a Reconstructed record.
LIVE_EXACT_FIELDS = ("Live-Route", "Watch", "Full-Log", "Checkpoint")
LIVE_EXACT_EPOCH = "2026-12-25T16:00:00Z"
LIVE_CHECK_FIELDS = ("phase", "lines_read", "rate", "eta", "cpu_ram")
_CHECK_RE = re.compile(
    r'^- (\S+) phase=(\S+) lines_read=("[^"]+"|\S+) rate=(\S+) '
    r'eta=(\S+) cpu_ram=("[^"]+"|\S+)(?: browser=(\S+))?$')
_RATE_RE = re.compile(
    r"^(done|unknown|~?\d+(?:\.\d+)?(?:/[a-z]+|[a-z]+(?:/[a-z]+)?))$")
_ETA_RE = re.compile(r"^(unknown|\d+(?:\.\d+)?[smh])$")
_RUNNER_RE = re.compile(r"runner-[a-z0-9][a-z0-9-]*")


def _parse_ts(value):
    try:
        return datetime.datetime.strptime(
            value, "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return None


def _gap_interval_ok(text):
    """A named gap interval: HH:MM-HH:MM or full-ISO range with
    real clock times, end after start, tied to a positive gap
    label just before it — a negated "no gaps" or an unrelated
    range elsewhere in the marker names no gap (#259)."""
    low = text.lower()
    spans = []
    for m in re.finditer(
            r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)-"
            r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)", text):
        start, end = _parse_ts(m.group(1)), _parse_ts(m.group(2))
        if start is not None and end is not None and end > start:
            spans.append(m.start())
    for m in re.finditer(
            r"(?<![\dT])(\d{2}):(\d{2})-(\d{2}):(\d{2})(?![\d:])",
            text):
        ah, am, bh, bm = (int(g) for g in m.groups())
        if ah < 24 and bh < 24 and am < 60 and bm < 60 \
                and bh * 60 + bm > ah * 60 + am:
            spans.append(m.start())
    for pos in spans:
        label = low[max(0, pos - 60):pos]
        if "gap" in label and not re.search(
                r"\b(no|without|zero)\s+gaps?\b|gap-free", label):
            return True
    return False


def _reconstructed_shape_ok(marker):
    """#234/#259: reconstructed-at + sources, or watched live +
    named gap intervals. The word "gap" alone names nothing."""
    if re.search(r"reconstructed \d{4}-\d{2}-\d{2}T"
                 r"\d{2}:\d{2}:\d{2}Z from \S", marker):
        return True
    low = marker.lower()
    return "watched live" in low and "gap" in low \
        and _gap_interval_ok(marker)


def _live_route_ok(value, started, reconstructed):
    if value == "none-reconstructed":
        return reconstructed
    m = re.fullmatch(r"[\w-]+ verified-advancing (\S+)", value or "")
    if not m:
        return False
    when = _parse_ts(m.group(1))
    if when is None:
        return False
    # guaranteed before launch, verified advancing within the
    # first 5-minute check window after it
    return started is None or \
        -3600 <= (when - started).total_seconds() <= 300


def _watch_ok(value, started, reconstructed):
    if value == "none-reconstructed":
        return reconstructed
    m = re.fullmatch(r"(?:cron|hook):[\w-]+ fired (\S+)",
                     value or "")
    if not m:
        return False
    when = _parse_ts(m.group(1))
    if when is None:
        return False
    # instantiated per launch and fired immediately to verify
    return started is None or \
        -300 <= (when - started).total_seconds() <= 300


def _full_log_ok(value, conclusion, reconstructed):
    if conclusion == "success" and value == "not-applicable":
        return True
    if value == "not-read-reconstructed":
        return reconstructed
    m = re.fullmatch(r"read-full (\S+) step=\S+", value or "")
    return bool(m) and _parse_ts(m.group(1)) is not None


def _checkpoint_state(value):
    """'designed', 'not-needed', or None when the shape is wrong."""
    if re.fullmatch(r"designed [\w-]+", value or ""):
        return "designed"
    if re.fullmatch(r"not-needed [\w-]+", value or ""):
        return "not-needed"
    return None


def _cpu_ram_ok(value):
    text = (value or "").strip('"')
    if text.startswith("no sampler reporting"):
        return True
    return bool(re.search(r"cpu0=\d+%", text)
                and re.search(r"ram=\d+%", text))


def check_live_log_record(text):
    """#221 auditable per-run live-log record: named fields, checks at
    most 5 minutes apart from start to terminal, each check carrying
    phase/lines actually read/rate/ETA/per-core CPU+RAM (or the
    explicit no-sampler statement). #282: fields exact (unknown or
    duplicate header field, title, workflow/issue/conclusion shapes
    reject), rate/eta/cpu_ram values validated, and post-epoch
    records carry Live-Route/Watch/Full-Log/Checkpoint plus
    browser= q5m evidence per check. Every defect rejects by name."""
    errors = []
    fields = {}
    for name in LIVE_RECORD_FIELDS + LIVE_EXACT_FIELDS:
        found = re.findall(rf"(?m)^{re.escape(name)}:[ \t]*(.*)$",
                           text or "")
        if len(found) > 1:
            errors.append(f"live-log-record-field-duplicate:{name}")
        value = found[0].strip() if found else ""
        fields[name] = value
    for name in LIVE_RECORD_FIELDS:
        if not fields[name] or \
                fields[name].lower() in PLACEHOLDERS:
            errors.append(f"live-log-record-field:{name}")
    allowed = set(LIVE_RECORD_FIELDS) | set(LIVE_EXACT_FIELDS) | \
        {"Reconstructed", "Checks"}
    for name in re.findall(r"(?m)^([A-Z][A-Za-z-]*):", text or ""):
        if name not in allowed:
            errors.append(f"live-log-record-field-unknown:{name}")
    if fields["Run"].isdigit():
        first = (text or "").splitlines()[:1]
        if first != [f"# Live-log record run {fields['Run']}"]:
            errors.append("live-log-record-title-invalid")
    if fields["Run"] and not fields["Run"].isdigit():
        errors.append("live-log-record-run-invalid")
    if fields["Workflow"] and fields["Workflow"] not in \
            LAUNCHED_WORKFLOWS and not _RUNNER_RE.fullmatch(
                fields["Workflow"]):
        errors.append("live-log-record-workflow-invalid")
    if fields["Issue"] and not re.fullmatch(r"#\d+", fields["Issue"]):
        errors.append("live-log-record-issue-invalid")
    if fields["Conclusion"] and fields["Conclusion"] not in (
            "success", "failure", "cancelled", "skipped"):
        errors.append("live-log-record-conclusion-invalid")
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
    if started is not None and terminal is not None \
            and terminal < started:
        errors.append("live-log-record-terminal-before-started")
    recon = re.search(r"(?m)^Reconstructed:[ \t]*(.*)$", text or "")
    reconstructed = bool(recon)
    if recon and not _reconstructed_shape_ok(recon.group(1)):
        # #234/#259: a bare or vague Reconstructed line is not
        # evidence; the gap shape (reconstructed-at + sources, or
        # watched live + named gap intervals with times) is
        # required, and an empty marker rejects by name instead of
        # silently meaning "watched"
        errors.append("live-log-record-reconstructed-invalid")
    exact = started is not None and \
        started >= _parse_ts(LIVE_EXACT_EPOCH)
    for name in LIVE_EXACT_FIELDS:
        if exact and (not fields[name] or
                      fields[name].lower() in PLACEHOLDERS):
            errors.append(f"live-log-record-field:{name}")
    if fields["Live-Route"] and not _live_route_ok(
            fields["Live-Route"], started, reconstructed):
        errors.append("live-log-record-live-route-invalid")
    if fields["Watch"] and not _watch_ok(
            fields["Watch"], started, reconstructed):
        errors.append("live-log-record-watch-invalid")
    if fields["Full-Log"] and not _full_log_ok(
            fields["Full-Log"], fields["Conclusion"], reconstructed):
        errors.append("live-log-record-full-log-invalid")
    if fields["Checkpoint"]:
        state = _checkpoint_state(fields["Checkpoint"])
        if state is None:
            errors.append("live-log-record-checkpoint-invalid")
        elif state == "not-needed" and started is not None \
                and terminal is not None and \
                (terminal - started).total_seconds() > 1800:
            # a long run may exceed the job limit: checkpoint/
            # resume must be designed in, not waved away
            errors.append("live-log-record-checkpoint-required")
    checks = []
    for line in (text or "").splitlines():
        m = re.match(r"^- (\S+) (.*)$", line)
        if not m:
            continue
        when = _parse_ts(m.group(1))
        if when is None:
            errors.append("live-log-record-check-time-invalid")
            continue
        missing = [field for field in LIVE_CHECK_FIELDS
                   if not re.search(
                       rf'\b{field}=(?:"[^"]+"|[^\s"]+)',
                       m.group(2))]
        for field in missing:
            errors.append(f"live-log-record-check-field:{field}")
        parsed = _CHECK_RE.match(line)
        if not missing and parsed is None:
            # every field present but extra, duplicated or
            # out-of-order tokens: the check line is not exact
            errors.append("live-log-record-check-shape")
        if parsed is not None:
            phase, rate, eta, cpu_ram, browser = (
                parsed.group(2), parsed.group(4), parsed.group(5),
                parsed.group(6), parsed.group(7))
            if not re.fullmatch(r"[a-z0-9-]+", phase):
                errors.append("live-log-record-phase-invalid")
            if not _RATE_RE.match(rate):
                errors.append("live-log-record-rate-invalid")
            if not _ETA_RE.match(eta):
                errors.append("live-log-record-eta-invalid")
            if not _cpu_ram_ok(cpu_ram):
                errors.append("live-log-record-cpu-ram-invalid")
            if exact and browser is None:
                errors.append("live-log-record-check-field:browser")
            elif browser is not None and browser not in (
                    "moos-browser", "none-reconstructed"):
                errors.append("live-log-record-browser-invalid")
            elif browser == "none-reconstructed" \
                    and not reconstructed:
                errors.append("live-log-record-browser-invalid")
        checks.append(when)
    phases = re.findall(r"(?m)^- \S+ phase=(\S+)", text or "")
    if not phases or not phases[-1].startswith("terminal"):
        errors.append("live-log-record-terminal-check-missing")
    if not checks:
        errors.append("live-log-record-checks-missing")
    elif reconstructed:
        # #233: a run nobody watched live may be recorded only as an
        # explicit reconstruction naming the gap; check times stay
        # truthful (actual read time), never backfilled
        if checks != sorted(checks):
            errors.append("live-log-record-check-order")
    elif started is not None and terminal is not None:
        points = [started] + sorted(checks) + [terminal]
        if checks != sorted(checks) or checks[0] < started \
                or (checks[-1] - terminal).total_seconds() > 300:
            errors.append("live-log-record-check-order")
        if any((b - a).total_seconds() > 300
               for a, b in zip(points, points[1:])):
            errors.append("live-log-record-check-gap")
    return errors


# #243 root fix: launched = workflow_dispatch experiment workflows
# (event-triggered gate workflows ci/governance/pr-agent/traceability
# are not launched runs). The record rule landed 2026-12-25T08:08:11Z
# (#221, commit 006af68); earlier runs are out of scope. A terminal
# run gets a 30-minute grace for its watcher to commit the record
# with the work it watched; after that a missing record rejects by
# name on every governance run until the record lands.
LAUNCHED_WORKFLOWS = ("clean-audit", "clean-owner", "coverage-mutmut",
                      "coverage-mutmut-merge", "grafana-effective",
                      "mutmut-parallel", "runner-handoff-120")
RECORD_EPOCH = "2026-12-25T08:08:11Z"
RECORD_GRACE_S = 1800


def check_terminal_records(runs, record_ids, now):
    """Every terminal launched run since RECORD_EPOCH (past the
    grace) must have docs/live-log-records/<id>.md."""
    epoch = _parse_ts(RECORD_EPOCH)
    moment = _parse_ts(now)
    errors = []
    for run in runs or []:
        if not isinstance(run, dict):
            continue
        # #282: generated runner-<slug> workflows are launched
        # runs exactly like the named experiment workflows
        if run.get("event") != "workflow_dispatch" or \
                (run.get("name") not in LAUNCHED_WORKFLOWS
                 and not _RUNNER_RE.fullmatch(
                     run.get("name") or "")) or \
                run.get("status") != "completed":
            continue
        created = _parse_ts(run.get("created_at") or "")
        updated = _parse_ts(run.get("updated_at") or "")
        if created is None or updated is None or created < epoch:
            continue
        if moment is not None and \
                (moment - updated).total_seconds() < RECORD_GRACE_S:
            continue
        if run.get("id") not in set(record_ids):
            errors.append(run.get("id"))
    return [f"live-log-record-missing:{rid}"
            for rid in sorted(errors)]


def check_prelaunch(text):
    """#282 TPKG-LIVE-01/04/05/06: deterministic pre-launch gate.
    No blind runs: the live route is guaranteed and verified
    advancing, the watch is instantiated (cron/hook fired
    immediately), checkpoint/resume is designed when the expected
    runtime may exceed the limit, and a failed previous run's
    full untruncated log is read before any redispatch."""
    errors = []
    fields = {}
    for name in ("Workflow", "Issue", "Live-Route", "Watch",
                 "Checkpoint", "Expected-Minutes", "Full-Log",
                 "Previous-Conclusion"):
        m = re.search(rf"(?m)^{re.escape(name)}:[ \t]*(.+)$",
                      text or "")
        fields[name] = m.group(1).strip() if m else ""
    for name in ("Workflow", "Issue", "Live-Route", "Watch",
                 "Checkpoint", "Expected-Minutes", "Full-Log"):
        if not fields[name] or \
                fields[name].lower() in PLACEHOLDERS:
            errors.append(f"prelaunch-field:{name}")
    if fields["Workflow"] and fields["Workflow"] not in \
            LAUNCHED_WORKFLOWS and not _RUNNER_RE.fullmatch(
                fields["Workflow"]):
        errors.append("prelaunch-workflow-invalid")
    if fields["Issue"] and not re.fullmatch(r"#\d+",
                                            fields["Issue"]):
        errors.append("prelaunch-issue-invalid")
    if fields["Live-Route"] and not _live_route_ok(
            fields["Live-Route"], None, False):
        errors.append("prelaunch-live-route-invalid")
    if fields["Watch"] and not _watch_ok(fields["Watch"],
                                         None, False):
        errors.append("prelaunch-watch-invalid")
    expected = fields["Expected-Minutes"]
    if expected and not expected.isdigit():
        errors.append("prelaunch-expected-invalid")
    if fields["Checkpoint"]:
        state = _checkpoint_state(fields["Checkpoint"])
        if state is None:
            errors.append("prelaunch-checkpoint-invalid")
        elif state == "not-needed" and expected.isdigit() \
                and int(expected) > 55:
            errors.append("prelaunch-checkpoint-required")
    if fields["Full-Log"]:
        previous = fields["Previous-Conclusion"] or "success"
        if not _full_log_ok(fields["Full-Log"], previous, False):
            errors.append("prelaunch-full-log-required"
                          if previous != "success"
                          else "prelaunch-full-log-invalid")
    return errors


def closing_exempt(body, plan_patch):
    """#234: known-gaps exemption is verified, never self-declared.
    Only an Issue ref in the PR body whose Known-gaps line this PR
    itself removes from PLAN.md is exempt (manual close follows
    merge); a bare Issue ref exempts nothing."""
    refs = [int(n) for n in
            re.findall(r"(?m)^Issue: #(\d+)", body or "")]
    removed = {int(n) for n in
               re.findall(r"(?m)^-- #(\d+) ", plan_patch or "")}
    return [n for n in refs if n in removed]


def check_known_gaps(plan_text, open_issues, exempt=()):
    """#234: PLAN Known gaps must list exactly the live open-issue
    set; an issue whose closing PR is in flight is the only exempt
    (manual close follows merge). Both directions reject by name."""
    if "## Known gaps" not in (plan_text or ""):
        return ["governance-known-gaps-section-missing"]
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    listed = [int(n) for n in re.findall(r"^- #(\d+) ", gaps, re.M)]
    expected = sorted(set(open_issues) - set(exempt))
    errors = [f"governance-known-gaps-unlisted:#{n}"
              for n in expected if n not in listed]
    errors += [f"governance-known-gaps-stale:#{n}"
               for n in listed if n not in expected
               and n not in set(exempt)]
    return errors


def main(argv):
    if len(argv) < 2 or argv[1] not in (
            "docs", "event", "commits", "live-record", "known-gaps",
            "live-records", "prelaunch"):
        print("REJECT governance-usage: docs [root] | event [event.json]"
              " | commits [commits.json] | live-record [record.md]"
              " | known-gaps [issues.json] [exempt...]"
              " | live-records [runs.json] [records-dir] [now-iso]"
              " | prelaunch [prelaunch.md]")
        return 1
    if argv[1] == "prelaunch":
        try:
            with open(argv[2]) as fh:
                errors = check_prelaunch(fh.read())
        except (IndexError, OSError) as exc:
            print(f"REJECT prelaunch-unreadable: {exc}")
            return 1
        for error in errors:
            print(f"REJECT {error}")
        if errors:
            return 1
        print("prelaunch PASS")
        return 0
    if argv[1] == "live-records":
        try:
            with open(argv[2]) as fh:
                payload = json.load(fh)
            runs = payload.get("workflow_runs") \
                if isinstance(payload, dict) else payload
            records_dir = argv[3] if len(argv) > 3 else \
                "docs/live-log-records"
            now = argv[4] if len(argv) > 4 else \
                datetime.datetime.now(
                    datetime.timezone.utc).strftime(
                        "%Y-%m-%dT%H:%M:%SZ")
            record_ids, errors = set(), []
            for fn in sorted(os.listdir(records_dir)):
                m = re.fullmatch(r"(\d+)\.md", fn)
                if not m:
                    # #282: an extra file in the records home is
                    # not a record; name it instead of skipping
                    # (.gitkeep is the one named placeholder)
                    if fn != ".gitkeep":
                        errors.append(
                            f"live-log-record-file-unknown:{fn}")
                    continue
                record_ids.add(int(m.group(1)))
                with open(os.path.join(records_dir, fn)) as fh:
                    text = fh.read()
                if not re.search(rf"(?m)^Run: {m.group(1)}$", text):
                    errors.append(
                        f"live-log-record-run-mismatch:{fn}")
                errors += check_live_log_record(text)
            errors += check_terminal_records(runs, record_ids, now)
        except (IndexError, OSError, ValueError) as exc:
            print(f"REJECT live-log-records-unreadable: {exc}")
            return 1
        for error in errors:
            print(f"REJECT {error}")
        if errors:
            return 1
        print("live-records PASS")
        return 0
    if argv[1] == "known-gaps":
        try:
            with open(argv[2]) as fh:
                issues = json.load(fh)
            with open("PLAN.md") as fh:
                plan_text = fh.read()
            exempt = [int(x) for x in argv[3:]]
        except (IndexError, OSError, ValueError) as exc:
            print(f"REJECT governance-known-gaps-unreadable: {exc}")
            return 1
        open_issues = [i["number"] for i in issues
                       if isinstance(i, dict)
                       and "pull_request" not in i]
        errors = check_known_gaps(plan_text, open_issues, exempt)
        for error in errors:
            print(f"REJECT {error}")
        if errors:
            return 1
        print("governance known-gaps PASS")
        return 0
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
        if len(argv) < 3:  # #217: missing file arg rejects by name
            print("REJECT governance-commits-usage: commits <commits.json>")
            return 1
        try:
            with open(argv[2]) as fh:
                errors = check_commits(json.load(fh))
        except (OSError, ValueError) as exc:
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
