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
import ast
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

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
    ".coderabbit.yaml",
    "cubic.yaml",
    ".sourcery.yaml",
    ".deepsource.toml",
    ".github/workflows/pr-agent.yml",
    "docs/github-settings-evidence.json",
)

# #266 TPKG-GOV-01..04: plan never shortened (non-Known-gaps chars
# floor; removing a gap line and folding the fix in cannot shrink
# the plan body), free reviewers configured to act, AGENTS.md
# explains the log agent in English, README describes the clean path.
PLAN_MIN_NON_GAP_CHARS = 172563  # REQ-067 plan growth
REVIEWER_BOTS = ("coderabbitai[bot]", "cubic-dev-ai[bot]",
                 "sourcery-ai[bot]", "deepsource-io[bot]",
                 "github-actions[bot]")
REVIEWER_PINS = (
    (".coderabbit.yaml", "coderabbit",
     "auto_review:\n    enabled: true"),
    ("cubic.yaml", "cubic", "reviews:\n  enabled: true"),
    (".sourcery.yaml", "sourcery", "summary: true"),
    (".deepsource.toml", "deepsource",
     'name = "secrets"\nenabled = true'),
    (".github/workflows/pr-agent.yml", "pr-agent",
     "github_action_config.auto_review: true"),
)
AGENTS_PINS = (
    ("log agent belongs to the attempt owner", "owner"),
    ("only answers, never challenges", "answers-only"),
    ("log agent audit", "audit-stream"),
    ("dedicated tokens", "dedicated-tokens"),
    ("never from memory or summary", "not-memory"),
    ("reads the logs live", "reads-live"),
)
README_PINS = (
    ("## the clean path", "clean-path"),
    ("clean-audit.yml", "clean-audit"),
    ("clean-owner.yml", "clean-owner"),
    ("only owner path", "only-owner"),
    ("made to fail, red by name", "controls"),
    ("attempt.config.json", "template"),
)
# #268: literally every issue/PR event type is gated; the workflow
# trigger types must equal this table exactly (check_docs).
EVENT_TYPES = {
    "issues": ("opened", "edited", "deleted", "transferred", "pinned",
               "unpinned", "closed", "reopened", "assigned",
               "unassigned", "labeled", "unlabeled", "locked",
               "unlocked", "milestoned", "demilestoned", "typed",
               "untyped"),
    "pull_request": ("opened", "edited", "closed", "reopened",
                     "assigned", "unassigned", "review_requested",
                     "review_request_removed", "labeled", "unlabeled",
                     "synchronize", "converted_to_draft", "locked",
                     "unlocked", "ready_for_review",
                     "auto_merge_enabled", "auto_merge_disabled",
                     "enqueued", "dequeued", "milestoned",
                     "demilestoned"),
    "pull_request_review": ("submitted", "edited", "dismissed"),
}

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
                    "tools/governance_gate.py repo-settings",
                    "tools/governance_gate.py live-governance",
                    "tools/governance_gate.py tdd-chronology",
                    "fetch-depth: 0",
                    "pull_request_review:",
                    "timeout-minutes:", "runner-")

# #282 TPKG-LIVE-01..08: the watch mechanism body must name the
# exact record/prelaunch fields; removing one is red by name.
WATCH_BODY_PINS = ("Live-Route:", "Watch:", "browser=moos-browser",
                   "Full-Log:", "Checkpoint:", "runner-<slug>",
                   "prelaunch", "Job-Started:")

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
# #269: the full-URL form auto-closes too and carries no '#'.
_CLOSING_URL_RE = re.compile(
    r"(?i)(?<!not )(?<!n't )(?<!never )"
    r"\b(?:close|closes|closed|fix|fixes|fixed|resolve|resolves|resolved)"
    r"\b(?!\()[^\n]*?github\.com/[\w.-]+/[\w.-]+/issues/(\d+)")


def _closing_keywords(text):
    hits = [(m.start(), m.group(1))
            for m in _CLOSING_RE.finditer(text or "")]
    hits += [(m.start(), m.group(1))
             for m in _CLOSING_URL_RE.finditer(text or "")]
    return [f"governance-closing-keyword:#{n}"
            for _, n in sorted(hits)]


# #316: every live GitHub API fetch in the governance workflow goes
# through api_get -- bounded retry on 403/429 (and transient 5xx /
# network) honouring Retry-After and x-ratelimit-reset, a per-process
# call budget + cache bounding event fan-out cost, and a named
# REJECT after the bound instead of an unnamed urllib traceback
# (run 51813398443 died that way on the first call under fan-out:
# 264 governance runs in ~72 minutes, each ~45 API calls against
# the shared per-repo GITHUB_TOKEN budget). Explicit User-Agent:
# GitHub requires one; the urllib default was not the cause (the
# identical blobs succeeded minutes earlier), but it is named now.
LIVE_API_MAX_ATTEMPTS = 5
LIVE_API_MAX_WAIT_S = 120
# worst live step: ~16 settings/issues/pulls/merged/closed calls
# + reviewer scan 3 attempts x (15 PRs x 2 + 1 pulls re-fetch)
# = 109, plus headroom for api_get transient retries charged
# to the same budget; early exit keeps normal cost far below
LIVE_API_CALL_BUDGET = 150
# #316 follow-up: reviewer-acting evidence scan window + retry.
# Top-5-by-updated churned real reviews out (runs 51835359924 /
# 51836687739: sourcery acting on the 6th PR, deepsource on the
# 9th, gate red reviewers-not-acting); 15 PRs with early exit,
# then bounded backoff re-scans for reviewer lag, named reject
# governance-live-reviewers-not-acting after the bound.
REVIEWER_SCAN_PR_LIMIT = 15
REVIEWER_SCAN_ATTEMPTS = 3
REVIEWER_SCAN_BACKOFF_S = (5, 15)
LIVE_API_USER_AGENT = "moos-governance-gate"


class LiveApiError(Exception):
    """Named live-API reject; str is detail, .name is the reject."""

    def __init__(self, name, detail=""):
        super().__init__(detail)
        self.name = name


def _header_map(headers):
    if headers is None:
        return {}
    items = headers.items() if hasattr(headers, "items") else []
    return {str(k).lower(): str(v) for k, v in items}


def _retry_wait_s(code, headers, attempt, now_epoch):
    """Wait before the next attempt: Retry-After first, then the
    rate-limit reset, else deterministic backoff. A headerless
    403/429 (secondary limit can arrive that way) waits 60 s, per
    GitHub guidance, which the total-wait cap then bounds."""
    # floor: a reset already past or Retry-After 0 must not burn
    # every attempt in a zero-wait burst inside one second
    floor = min(5 * 2 ** (attempt - 1), 40)
    retry_after = headers.get("retry-after", "")
    if retry_after.isdigit():
        return max(int(retry_after), floor)
    reset = headers.get("x-ratelimit-reset", "")
    if headers.get("x-ratelimit-remaining") == "0" \
            and reset.isdigit():
        return max(int(reset) - int(now_epoch), floor)
    if code in (403, 429):
        return 60
    return min(5 * 2 ** (attempt - 1), 40)


def api_get(url, token, opener=None, sleep=time.sleep, now=time.time,
            cache=None, budget=None):
    """GET JSON with bounded named retry. budget is a one-item list
    counting real (uncached) calls, shared by make_api_get."""
    if cache is not None and url in cache:
        return cache[url]
    open_url = opener or urllib.request.urlopen
    waited = 0
    for attempt in range(1, LIVE_API_MAX_ATTEMPTS + 1):
        # budget counts real HTTP attempts, retries included, so
        # the fan-out bound cannot be multiplied by retrying
        if budget is not None:
            if budget[0] <= 0:
                raise LiveApiError(
                    "governance-live-api-call-budget", f"url={url}")
            budget[0] -= 1
        req = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": LIVE_API_USER_AGENT,
            "X-GitHub-Api-Version": "2022-11-28"})
        try:
            with open_url(req, timeout=30) as resp:
                payload = json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            headers = _header_map(exc.headers)
            body = exc.read().decode("utf-8", "replace")[:200] \
                if exc.fp is not None else ""
            rate = exc.code == 429 or \
                headers.get("x-ratelimit-remaining") == "0" or \
                "retry-after" in headers or \
                "rate limit" in body.lower()
            kind = "rate-limited" if rate else \
                "forbidden" if exc.code == 403 else "http"
            name = f"governance-live-api-{exc.code}:{kind}"
            detail = (f"url={url} attempt={attempt} "
                      f"remaining={headers.get('x-ratelimit-remaining')} "
                      f"reset={headers.get('x-ratelimit-reset')} "
                      f"retry-after={headers.get('retry-after')} "
                      f"body={body!r}")
            if exc.code not in (403, 429, 500, 502, 503, 504) \
                    or attempt == LIVE_API_MAX_ATTEMPTS:
                raise LiveApiError(name, detail) from None
            wait = _retry_wait_s(exc.code, headers, attempt, now())
            if waited + wait > LIVE_API_MAX_WAIT_S:
                raise LiveApiError(name, detail) from None
            print(f"live-api retry attempt={attempt} "
                  f"status={exc.code} wait={wait}s url={url}",
                  flush=True)
            sleep(wait)
            waited += wait
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            name = "governance-live-api-network"
            if attempt == LIVE_API_MAX_ATTEMPTS:
                raise LiveApiError(
                    name, f"url={url} attempt={attempt} {exc}"
                ) from None
            wait = _retry_wait_s(0, {}, attempt, now())
            if waited + wait > LIVE_API_MAX_WAIT_S:
                raise LiveApiError(
                    name, f"url={url} attempt={attempt} {exc}"
                ) from None
            print(f"live-api retry attempt={attempt} "
                  f"status=network wait={wait}s url={url}",
                  flush=True)
            sleep(wait)
            waited += wait
        else:
            if cache is not None:
                cache[url] = payload
            return payload


def make_api_get(repo, token, opener=None, sleep=time.sleep,
                 now=time.time, budget=LIVE_API_CALL_BUDGET):
    """Repo-bound get(path) sharing one cache + call budget across
    every fetch in the process, so fan-out cost is bounded."""
    cache, left = {}, [budget]

    def get(path):
        return api_get(
            f"https://api.github.com/repos/{repo}{path}", token,
            opener=opener, sleep=sleep, now=now, cache=cache,
            budget=left)

    return get


def named_api_excepthook(exc_type, exc, tb):
    if isinstance(exc, LiveApiError):
        print(f"REJECT {exc.name} {exc}", flush=True)
        return
    sys.__excepthook__(exc_type, exc, tb)


def install_named_api_reject():
    sys.excepthook = named_api_excepthook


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


def check_duplicate_tests(root="."):
    """#330: duplicate test function names reject by name.

    A second definition shadows the first within a file, and the
    same name across test files makes the enumerated test ambiguous
    (the traceability enumeration counts definitions, so a shadowed
    test can be counted yet never run by name). Every test_*.py
    under root is AST-scanned; each repeated test_* name, within or
    across files, rejects as governance-duplicate-test:<file>:<name>
    and an unparseable test file as governance-test-parse:<file>,
    never a traceback or a silent skip."""
    errors = []
    seen = set()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d != ".git")
        for fn in sorted(filenames):
            if not (fn.startswith("test_") and fn.endswith(".py")):
                continue
            rel = os.path.relpath(
                os.path.join(dirpath, fn), root).replace(os.sep, "/")
            try:
                with open(os.path.join(root, rel), "rb") as fh:
                    # bytes: ast honours the PEP 263 coding cookie,
                    # a declared non-UTF-8 source parses instead of
                    # dying on decode before the named reject
                    tree = ast.parse(fh.read())
            except (SyntaxError, ValueError, UnicodeDecodeError):
                errors.append(f"governance-test-parse:{rel}")
                continue
            for node in ast.walk(tree):
                if not (isinstance(node, (ast.FunctionDef,
                                          ast.AsyncFunctionDef))
                        and node.name.startswith("test_")):
                    continue
                if node.name in seen:
                    error = (f"governance-duplicate-test:{rel}:"
                             f"{node.name}")
                    if error not in errors:
                        errors.append(error)
                seen.add(node.name)
    return errors


def check_docs(root="."):
    errors = check_duplicate_tests(root)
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
    errors.extend(_check_docs_governance(root, wf))
    return errors


def _check_docs_governance(root, wf):
    """#266/#268/#269 docs-side pins: plan in place, reviewers on,
    AGENTS/README content, workflow event types exact, committed
    settings evidence present."""
    errors = []
    plan = _read(root, "PLAN.md") or ""
    if re.search(r"(?im)^##+ .*amendment", plan):
        errors.append("governance-plan-amendments-present")
    non_gap = len(plan) - sum(
        len(line) + 1 for line in plan.splitlines()
        if re.match(r"^- #\d+ ", line))
    # Path 1 pins + plan floor (#473), helper at EOF.
    errors.extend(_path1_errors(plan, non_gap))
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for fn in sorted(filenames):
            rel = os.path.relpath(os.path.join(dirpath, fn), root)
            if rel in ("PLAN.md", "docs/plan-functionalities.md"):
                continue
            if re.fullmatch(r"(?i)(plan.*|.*amendments.*)\.md", fn):
                errors.append(f"governance-plan-source-duplicate:{rel}")
    agents = _read(root, "AGENTS.md") or ""
    for needle, slug in AGENTS_PINS:
        if _norm(needle) not in _norm(agents):
            errors.append(f"governance-agents-log-agent-missing:{slug}")
    if agents and sum(ord(c) > 127 for c in agents) / len(agents) > 0.02:
        errors.append("governance-agents-not-english")
    # #266 audit: AGENTS points at PLAN Known gaps, never duplicates
    # the queue (a duplicated list silently stales, #166-#171 did).
    # Visible text only: a pointer hidden in a comment/fence is none.
    visible = re.sub(r"<!--.*?-->|```.*?```", "", agents, flags=re.S)
    if ("plan.md known gaps is the single source for the open queue"
            not in _norm(visible)):
        errors.append("governance-agents-known-gaps-pointer-missing")
    gaps = plan.split("## Known gaps", 1)[1].split("\n## ", 1)[0] \
        if "## Known gaps" in plan else ""
    listed = {int(n) for n in re.findall(r"^-\s+#(\d+)(?:\s|$)", gaps, re.M)}
    for para in re.split(r"\n\s*\n", visible):
        refs = [int(n) for n in re.findall(r"#(\d+)", para)]
        # any ref in the Known-gaps paragraph, or a copied queue
        # (>=3 current PLAN gap ids) in any other paragraph
        if "known gaps" in _norm(para) or \
                len(set(refs) & listed) >= 3:
            for n in refs:
                if "known gaps" in _norm(para) or n in listed:
                    errors.append(
                        "governance-agents-known-gaps-"
                        f"duplicated:#{n}")
    readme = _read(root, "README.md") or ""
    for needle, slug in README_PINS:
        if _norm(needle) not in _norm(readme):
            errors.append(f"governance-readme-clean-path-missing:{slug}")
    for rel, slug, needle in REVIEWER_PINS:
        if needle not in (_read(root, rel) or ""):
            errors.append(f"governance-reviewer-config:{slug}")
    for kind, types in EVENT_TYPES.items():
        m = re.search(rf"(?m)^  {kind}:\n    types: \[([^\]]+)\]",
                      wf or "")
        listed = tuple(t.strip() for t in m.group(1).split(",")) \
            if m else ()
        if listed != types:
            errors.append(f"governance-workflow-event-types:{kind}")
    evidence = _read(root, "docs/github-settings-evidence.json")
    try:
        fetched = json.loads(evidence or "{}").get("fetched_at", "")
    except ValueError:
        fetched = ""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",
                        fetched or ""):
        errors.append("governance-settings-evidence-missing")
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
    kind = ("pull_request_review" if "review" in payload else
            "pull_request" if "pull_request" in payload else
            "issues" if "issue" in payload else None)
    if kind is not None:
        action = payload.get("action")
        if action is None:
            errors.append("governance-event-action-missing")
        elif action not in EVENT_TYPES[kind]:
            errors.append(
                f"governance-event-action-unknown:{kind}:{action}")
        if kind == "issues" and action == "closed" and \
                payload["issue"].get("state_reason") != "completed":
            errors.append("governance-issue-close-not-completed")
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


def _fresh(bundle, now, max_age_s, error):
    fetched = _parse_ts(bundle.get("fetched_at") or "")
    moment = _parse_ts(now) if now else fetched
    if fetched is None or moment is None or not (
            -300 <= (moment - fetched).total_seconds() <= max_age_s):
        return [error]
    return []


def reviewer_act_kind(author, body, is_review):
    """#326: a real review vs a bot notice. Quota apologies,
    automatic-review refusals and summary-only comments are
    notices -- counting them let cubic alone false-green REQ-002
    while CodeRabbit/Sourcery/DeepSource skipped. Review objects
    count; comments count only on a known review marker."""
    text = (body or "").lower()
    if any(phrase in text for phrase in (
            "didn't review", "did not review", "used all",
            "does not receive automatic reviews", "skip review")):
        return "notice"
    if is_review:
        return "review"
    if author == "github-actions[bot]" and "pr reviewer guide" in text:
        return "review"
    if author == "sourcery-ai[bot]" and "summary by sourcery" in text:
        return "review"
    return "notice"


def _acting_reviewers(acts, moment):
    return {a["author"] for a in acts
            if a.get("kind") == "review"
            and a.get("author") in REVIEWER_BOTS
            and a["author"] != "github-actions[bot]"
            and _parse_ts(a.get("at") or "") is not None
            and 0 <= (moment - _parse_ts(a["at"])).total_seconds()
            <= 30 * 86400}


def fetch_reviewer_acts(get, pulls, sleep=time.sleep, now=None):
    """Reviewer acts from the most-recently-updated PRs, bounded:
    scan at most REVIEWER_SCAN_PR_LIMIT PRs, stop as soon as two
    distinct non-actions reviewers acted within 30 days; if the
    window still shows fewer, re-scan after bounded backoff
    (reviewer lag is transient live state), cache-busted so the
    per-process cache cannot replay the stale window. After the
    bound the acts return as-is and check_live_governance rejects
    by name governance-live-reviewers-not-acting."""
    moment = now or datetime.datetime.now(datetime.timezone.utc)
    acts = []
    for attempt in range(1, REVIEWER_SCAN_ATTEMPTS + 1):
        if attempt > 1:
            wait = REVIEWER_SCAN_BACKOFF_S[attempt - 2]
            print(f"reviewer-scan retry attempt={attempt} "
                  f"wait={wait}s acting="
                  f"{sorted(_acting_reviewers(acts, moment))}",
                  flush=True)
            sleep(wait)
            pulls = get("/pulls?state=all&per_page=30"
                        "&sort=updated&direction=desc"
                        f"&gov_attempt={attempt}")
        suffix = f"?gov_attempt={attempt}" if attempt > 1 else ""
        # acts merge across attempts (deduped): PR-update churn
        # between re-scans must not discard acting evidence
        # already proven in an earlier window
        seen = {(a["author"], a["at"], a["pr"], a["kind"])
                for a in acts}
        for pr in pulls[:REVIEWER_SCAN_PR_LIMIT]:
            if len(_acting_reviewers(acts, moment)) >= 2:
                break
            found = []
            for rev in get(f"/pulls/{pr['number']}/reviews{suffix}"):
                if rev["user"]["login"] in REVIEWER_BOTS:
                    found.append({
                        "author": rev["user"]["login"],
                        "at": rev["submitted_at"],
                        "pr": pr["number"],
                        "kind": reviewer_act_kind(
                            rev["user"]["login"],
                            rev.get("body"), True)})
            for com in get(f"/issues/{pr['number']}/comments"
                           f"{suffix}"):
                if com["user"]["login"] in REVIEWER_BOTS:
                    # #326: quota/skip/summary notices carry
                    # kind=notice and never count as acting
                    found.append({
                        "author": com["user"]["login"],
                        "at": com["created_at"],
                        "pr": pr["number"],
                        "kind": reviewer_act_kind(
                            com["user"]["login"],
                            com.get("body"), False)})
            for act in found:
                key = (act["author"], act["at"], act["pr"],
                       act["kind"])
                if key not in seen:
                    seen.add(key)
                    acts.append(act)
        if len(_acting_reviewers(acts, moment)) >= 2:
            break
    return acts


def check_live_governance(bundle, now=None):
    """#266 live: open issues labelled, >=2 free reviewers acted in
    30 days, recent merges by Moos (never Ins), closes completed."""
    if not isinstance(bundle, dict):
        return ["governance-live-malformed"]
    errors = _fresh(bundle, now, 3600, "governance-live-evidence-stale")
    for issue in bundle.get("open_issues") or []:
        if not _real_labels(issue):
            errors.append(
                f"governance-live-issue-unlabelled:#{issue.get('number')}")
    fetched = _parse_ts(bundle.get("fetched_at") or "")
    acting = {act.get("author") for act in bundle.get("reviewer_acts")
              or [] if act.get("kind") == "review"
              and act.get("author") in REVIEWER_BOTS
              and fetched is not None
              and _parse_ts(act.get("at") or "") is not None
              and 0 <= (fetched - _parse_ts(act["at"])).total_seconds()
              <= 30 * 86400}
    if len(acting - {"github-actions[bot]"}) < 2:
        # PR-Agent acts via github-actions; it never substitutes
        # for two independent free reviewers
        errors.append("governance-live-reviewers-not-acting")
    if not bundle.get("merged_prs"):
        errors.append("governance-live-merged-missing")
    for pr in bundle.get("merged_prs") or []:
        if pr.get("merged_by") != "moos-sherbo":
            errors.append(
                f"governance-live-merge-not-moos:#{pr.get('number')}")
        if re.match(r"(?i)ins([-_]|$)|instinct",
                    pr.get("author") or ""):
            errors.append(
                f"governance-live-author-ins:#{pr.get('number')}")
    if not bundle.get("closed_issues"):
        errors.append("governance-live-closed-missing")
    for issue in bundle.get("closed_issues") or []:
        if issue.get("number") == 489:
            # signed-comment transport issue: later comments are
            # challenge/answer frames, never closing evidence, so
            # only the completed close itself is gated (#526)
            if issue.get("state_reason") != "completed":
                errors.append(
                    "governance-live-close-not-completed:#489")
            continue
        comment = issue.get("closing_comment") or {}
        body = comment.get("body") or ""
        if issue.get("state_reason") != "completed" and not (issue.get("state_reason") == "not_planned" and comment.get("author") == "moos-sherbo" and \
                len(re.findall(r"Duplicate of #(\d+)", body)) == 1 and int(re.findall(r"Duplicate of #(\d+)", body)[0]) in ({i.get("number") for i in bundle.get("open_issues") or []} | {i.get("number") for i in bundle.get("closed_issues") or [] if i.get("state_reason") == "completed"})):
            errors.append("governance-live-close-not-completed:"
                          f"#{issue.get('number')}")
        if comment.get("author") != "moos-sherbo" or \
                (issue.get("state_reason") == "completed" and (not re.search(r"Acceptance verified|COMPLETE|Done\.", body) or not re.search(r"PR #\d+|run \d+|main [0-9a-f]{7}", body))) or \
                (issue.get("state_reason") != "completed" and not re.search(r"Duplicate of #\d+", body)):
            errors.append("governance-live-close-evidence-missing:"
                          f"#{issue.get('number')}")
    return errors


def select_chronology_test(pr_tests, issue_body, ref):
    """Multi-lane issue chronology selection.

    An issue with several surviving lanes names each lane's failing
    test on its own ``Failing test:`` line. The chronology test for
    a PR is the first PR-named test that the issue also names, so
    each lane is gated on its own red-by-name test instead of the
    first lane's test deadlocking every other lane. With no exact
    issue-named match, the issue-number-token test is next (the
    package partial-landing rule, #279; the gate still rejects a
    token test on a non-package issue), then the issue's first
    named test, so a PR naming no issue test still rejects by name
    in check_tdd_chronology instead of silently passing.
    """
    issue_tests = re.findall(
        r"(?im)^Failing test:\s*`?(test_\w+)", issue_body or "")
    for test in pr_tests or []:
        if test in issue_tests:
            return test
    for test in pr_tests or []:
        if re.search(rf"_{ref}(_|$)", test):
            return test
    return issue_tests[0] if issue_tests else ""


def chronology_base_sha(raw_commits, base_sha):
    """#406: chronology base is the PR fork point, not the current
    base-branch tip.

    The named test must be red before the PR's own commits and
    green on head. Using pr.base.sha (the live main tip) breaks
    that once main advances past the fork: behaviour that landed
    on main in the meantime already passes on base, and the gate
    rejects governance-tdd-base-not-red for a test that was red
    when the branch forked. Plain git merge-base(head, main) does
    not recover the fork either once update-branch has merged the
    main tip into the head -- merge-base is then the tip itself.

    The fork is the parent of the oldest non-merge PR commit: the
    chain root among the listed commits, i.e. the single-parent
    commit whose parent is not itself listed, and only when every
    such root names the same parent -- two disconnected roots
    naming distinct forks have no unique fork and fall back.
    Merge commits (update-branch) and commits after them never
    move it. When
    the first commit after the fork is itself an update-branch
    merge (parents [fork, base tip], own commits on top) there
    is no non-merge chain root, so the fork is recovered from
    the merge first-parent chain: the unique two-parent root
    merge whose parents are both unlisted and which has a
    non-merge first-parent descendant contributes its first
    parent. Every other shape falls back to the base tip
    unchanged, so selection never invents a fork: empty or
    non-list input, any malformed entry anywhere (non-dict
    commit, missing/non-string/empty/duplicate sha, parents
    missing or non-list, non-dict parent, non-string/empty
    parent sha -- validated before any selection), merges only
    (no own commit on the first-parent chain), a root commit,
    an octopus or second-parent-listed root merge, a descendant
    only through a second parent, or two distinct candidate
    forks.
    """
    if not isinstance(raw_commits, list) or not raw_commits:
        return base_sha
    parents_of = {}
    for commit in raw_commits:
        if not isinstance(commit, dict):
            return base_sha
        sha, parents = commit.get("sha"), commit.get("parents")
        if not isinstance(sha, str) or not sha or \
                sha in parents_of or not isinstance(parents, list):
            return base_sha
        parent_shas = []
        for parent in parents:
            if not isinstance(parent, dict) or \
                    not isinstance(parent.get("sha"), str) or \
                    not parent["sha"]:
                return base_sha
            parent_shas.append(parent["sha"])
        parents_of[sha] = parent_shas
    candidates = {ps[0] for ps in parents_of.values()
                  if len(ps) == 1 and ps[0] not in parents_of}
    if candidates:
        return candidates.pop() if len(candidates) == 1 else base_sha
    root_merges = [(sha, ps) for sha, ps in parents_of.items()
                   if len(ps) > 1 and ps[0] not in parents_of]
    if not root_merges or any(
            len(ps) != 2 or ps[1] in parents_of
            for _sha, ps in root_merges) or \
            len({ps[0] for _sha, ps in root_merges}) != 1:
        return base_sha
    children = {}
    for sha, parent_shas in parents_of.items():
        if parent_shas:
            children.setdefault(parent_shas[0], []).append(sha)
    stack = [sha for sha, _ps in root_merges]
    seen = set()
    while stack:
        sha = stack.pop()
        if sha in seen:
            continue
        seen.add(sha)
        for child in children.get(sha, []):
            if len(parents_of[child]) == 1:
                return root_merges[0][1][0]
            stack.append(child)
    return base_sha


def check_tdd_chronology(bundle):
    """#268: named test red by name on base+test-files, green on
    head, issue before PR and commits, evidence real, no closing
    keyword in any commit."""
    if not isinstance(bundle, dict):
        return ["governance-tdd-malformed"]
    if bundle.get("checks") is not None:
        # one chronology check per linked issue, never only the first
        if not bundle["checks"]:
            return ["governance-tdd-checks-missing"]
        errors = []
        for check in bundle["checks"]:
            errors.extend(check_tdd_chronology(check))
        return errors
    errors = []
    issue = bundle.get("issue") or {}
    pr = bundle.get("pr") or {}
    failing = bundle.get("failing_test") or ""
    # partial PR for a package issue: the PR's own failing test
    # carrying the issue-number token (test_..._<issue>_...) is a
    # valid chronology test; the issue's package-completion test
    # cannot be green until the whole package lands, so demanding
    # it deadlocks every partial landing (#279, PR #318/#319).
    # Every other check (defined, in diff, red base, green head,
    # real evidence) still applies unchanged.
    package_issue = bool(re.search(
        r"(?im)^Packages?:.*TPKG-", issue.get("body") or ""))
    issue_token = package_issue and bool(issue.get("number")) \
        and bool(re.search(
            rf"_{issue.get('number')}(_|$)", failing))
    if not re.fullmatch(r"test_\w+", failing) or \
            failing not in (pr.get("body") or "") or \
            (failing not in (issue.get("body") or "")
             and not issue_token):
        errors.append("governance-tdd-test-name-mismatch")
    if not _real_labels(issue):
        errors.append("governance-tdd-issue-unlabelled")
    defined = bundle.get("test_defined_in") or []
    if not defined:
        errors.append("governance-tdd-test-not-defined")
    if not set(defined) & set(bundle.get("changed_files") or []):
        errors.append("governance-tdd-test-not-in-diff")
    issue_at = _parse_ts(issue.get("created_at") or "")
    pr_at = _parse_ts(pr.get("created_at") or "")
    if issue_at is None or pr_at is None or issue_at > pr_at:
        errors.append("governance-tdd-issue-after-pr")
    base = bundle.get("base_result") or {}
    if base.get("exit_code") in (0, None):
        errors.append("governance-tdd-base-not-red")
    elif failing not in (base.get("output") or ""):
        errors.append("governance-tdd-base-red-unnamed")
    if (bundle.get("head_result") or {}).get("exit_code") != 0:
        errors.append("governance-tdd-head-not-green")
    commits = bundle.get("commits") or []
    if not commits:
        errors.append("governance-tdd-commits-missing")
    for commit in commits:
        errors.extend(_closing_keywords(commit.get("message")))
        at = _parse_ts(commit.get("author_date") or "")
        if at is None or issue_at is None or at < issue_at:
            errors.append("governance-tdd-commit-before-issue")
    red = _field(pr.get("body") or "", "Red evidence") or ""
    if failing not in red or not re.search(
            r"AssertionError|AttributeError|REJECT|Traceback|RED", red):
        errors.append("governance-tdd-red-evidence-unreal")
    live = _field(pr.get("body") or "", "Live evidence") or ""
    if not re.search(r"governance|fixtures|actions/runs/\d+", live,
                     re.I) or not re.search(
            r"PASS|green|success", live, re.I):
        errors.append("governance-tdd-live-evidence-unreal")
    plan = bundle.get("plan_chars") or {}
    if plan:
        if plan.get("head", 0) < plan.get("base", 0):
            errors.append("governance-tdd-plan-shortened")
        if bundle.get("gaps_removed", 0) and \
                plan.get("head", 0) <= plan.get("base", 0):
            errors.append("governance-tdd-gap-not-folded")
    return errors


def check_repo_settings(bundle, now=None):
    """#269: external GitHub state exact — public repo, ruleset
    (PR required, fixtures+governance required, deletion/force-push
    blocked, no bypass), merged-branch deletion, secret scanning +
    push protection, Actions SHA pinning, squash/merge message
    forms pinned so no closing keyword can ride a merge. Live
    repo+ruleset are re-queried every governance run; admin-only
    fields come from committed evidence, fresh within 30 days."""
    if not isinstance(bundle, dict):
        return ["governance-settings-malformed"]
    errors = []
    evidence = dict(bundle)
    evidence["fetched_at"] = bundle.get("evidence_fetched_at") or \
        bundle.get("fetched_at")
    errors.extend(_fresh(evidence, now, 30 * 86400,
                         "governance-settings-evidence-stale"))
    if bundle.get("evidence_fetched_at"):
        errors.extend(_fresh(bundle, now, 3600,
                             "governance-settings-live-stale"))
    repo = bundle.get("repo") or {}
    sec = repo.get("security_and_analysis") or {}
    checks = (
        (repo.get("full_name") == "moos-labs/Sherbo-Gsi-attempt",
         "governance-settings-full-name"),
        (repo.get("private") is False, "governance-settings-private"),
        (repo.get("visibility") == "public",
         "governance-settings-visibility"),
        (repo.get("default_branch") == "main",
         "governance-settings-default-branch"),
        (repo.get("delete_branch_on_merge") is True,
         "governance-settings-delete-branch-on-merge"),
        ((sec.get("secret_scanning") or {}).get("status") == "enabled",
         "governance-settings-secret-scanning"),
        ((sec.get("secret_scanning_push_protection") or {})
         .get("status") == "enabled",
         "governance-settings-push-protection"),
        (repo.get("squash_merge_commit_title") ==
         "COMMIT_OR_PR_TITLE", "governance-settings-squash-title"),
        (repo.get("squash_merge_commit_message") == "COMMIT_MESSAGES",
         "governance-settings-squash-message"),
        (repo.get("merge_commit_title") == "MERGE_MESSAGE",
         "governance-settings-merge-title"),
        (repo.get("merge_commit_message") == "PR_TITLE",
         "governance-settings-merge-message"),
    )
    errors.extend(error for ok, error in checks if not ok)
    actions = bundle.get("actions_permissions") or {}
    if actions.get("enabled") is not True:
        errors.append("governance-settings-actions-enabled")
    if actions.get("sha_pinning_required") is not True:
        errors.append("governance-settings-sha-pinning")
    rulesets = bundle.get("rulesets") or []
    if not rulesets:
        errors.append("governance-settings-ruleset-missing")
        return errors
    if len(rulesets) != 1:
        errors.append("governance-settings-ruleset-count")
    rs = rulesets[0]
    if rs.get("enforcement") != "active" or rs.get("target") != "branch":
        errors.append("governance-settings-ruleset-enforcement")
    if rs.get("bypass_actors") or \
            rs.get("current_user_can_bypass") != "never":
        errors.append("governance-settings-ruleset-bypass")
    ref = (rs.get("conditions") or {}).get("ref_name") or {}
    if ref.get("include") != ["~DEFAULT_BRANCH"] or ref.get("exclude"):
        errors.append("governance-settings-ruleset-target")
    rules = {r.get("type"): r for r in rs.get("rules") or []}
    for kind in ("deletion", "non_fast_forward", "pull_request",
                 "required_status_checks"):
        if kind not in rules:
            errors.append(f"governance-settings-rule-missing:{kind}")
    contexts = sorted(
        c.get("context") for c in
        (rules.get("required_status_checks") or {}).get(
            "parameters", {}).get("required_status_checks") or [])
    if contexts != ["fixtures", "governance"]:
        errors.append("governance-settings-required-checks")
    pr_params = (rules.get("pull_request") or {}).get("parameters") or {}
    if pr_params.get("required_approving_review_count") != 0:
        errors.append("governance-settings-approving-reviews")
    if sorted(pr_params.get("allowed_merge_methods") or []) != \
            ["merge", "rebase", "squash"]:
        errors.append("governance-settings-merge-methods")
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
# #279 run 51818602469: optional Job-Started (earliest job
# started_at) names the concurrency queue wait between Started
# (run creation) and the first job actually running. When it is
# present and valid, the checkpoint duration is measured
# job-start-to-terminal, excluding that queue wait — a queued
# run whose jobs ran under the limit truthfully needs no
# checkpoint, and a workflow with no checkpoint mechanism must
# not claim designed. Absent or invalid, the full
# Started-to-Terminal span is measured, so the queue truth must
# be named to be excluded; a job span over the limit still
# rejects not-needed.
LIVE_OPTIONAL_FIELDS = ("Job-Started", "Surface-Gap-Max-S")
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
    for name in LIVE_RECORD_FIELDS + LIVE_EXACT_FIELDS + \
            LIVE_OPTIONAL_FIELDS:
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
        set(LIVE_OPTIONAL_FIELDS) | {"Reconstructed", "Checks"}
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
    job_started = _parse_ts(fields["Job-Started"]) \
        if fields["Job-Started"] else None
    if fields["Job-Started"] and (job_started is None or
            (started is not None and job_started < started) or
            (terminal is not None and job_started > terminal)):
        # a Job-Started outside Started..Terminal (or malformed)
        # names no queue wait; it must never shorten the
        # measured checkpoint duration
        errors.append("live-log-record-job-started-invalid")
        job_started = None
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
        if state is None or not _checkpoint_slug_ok(
                fields["Checkpoint"], fields["Workflow"]):
            errors.append("live-log-record-checkpoint-invalid"
                          if state is None else
                          "live-log-record-checkpoint-"
                          "slug-mismatch")
        elif state == "not-needed" and terminal is not None \
                and (job_started or started) is not None and \
                (terminal - (job_started or started)
                 ).total_seconds() > 1800:
            # long run: designed, not waved away (#279 span)
            errors.append("live-log-record-checkpoint-required")
    # #361: a surface-stream gap over 300s rejects the live-log
    # claim by name; only a Reconstructed record naming the gap
    # interval may carry it, never a watched-live claim
    if fields["Surface-Gap-Max-S"]:
        if not fields["Surface-Gap-Max-S"].isdigit():
            errors.append("live-log-record-surface-gap-invalid")
        elif int(fields["Surface-Gap-Max-S"]) > 300 and not (
                recon and _gap_interval_ok(recon.group(1))):
            errors.append("live-log-record-surface-gap")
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
        # #357: a Reconstructed record claiming watched-live /
        # every-5-minutes watching is bound by the same 300s check
        # gap: every >300s interval must be named explicitly in
        # the marker, otherwise the claim rejects by name (the
        # reconstructed exemption never greenwashes a false
        # every-5-minutes claim)
        marker = recon.group(1).lower()
        if re.search(r"watched live|every[- ]5[- ]minutes|"
                     r"every 5 min\b|q5m watch", marker):
            named = []
            for m in re.finditer(
                    r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)-"
                    r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)",
                    recon.group(1)):
                named.append((_parse_ts(m.group(1)),
                              _parse_ts(m.group(2))))
            named_hm = [(m.group(1), m.group(2)) for m in
                        re.finditer(
                            r"(?<![\dT])(\d{2}:\d{2})-"
                            r"(\d{2}:\d{2})(?![\d:])",
                            recon.group(1))]
            def _gap_named(a, b):
                # explicit naming: ISO interval covering the gap
                # (minute-level tolerance, or covering at least
                # half of it as the named blind window), or an
                # HH:MM-HH:MM interval matching the check times
                # within a minute (rounded naming)
                for x, y in named_hm:
                    def _mins(t):
                        return int(t[:2]) * 60 + int(t[3:])
                    if abs(_mins(x) - _mins(
                            a.strftime("%H:%M"))) <= 1 and \
                            abs(_mins(y) - _mins(
                                b.strftime("%H:%M"))) <= 1:
                        return True
                span = (b - a).total_seconds()
                for x, y in named:
                    if x is None or y is None:
                        continue
                    overlap = (min(b, y) - max(a, x)).total_seconds()
                    if overlap >= span / 2:
                        return True
                return False
            for a, b in zip(sorted(checks), sorted(checks)[1:]):
                # terminal-read checks after Terminal are not a
                # watch gap during the run; the bound covers the
                # Started..Terminal window only
                if terminal is not None and a >= terminal:
                    continue
                if terminal is not None and b > terminal and \
                        (terminal - a).total_seconds() <= 300:
                    continue
                if (b - a).total_seconds() > 300 and \
                        not _gap_named(a, b):
                    errors.append("live-log-record-check-gap")
                    break
    elif started is not None and terminal is not None:
        points = [started] + sorted(checks) + [terminal]
        if checks != sorted(checks) or checks[0] < started \
                or (checks[-1] - terminal).total_seconds() > 300:
            errors.append("live-log-record-check-order")
        if any((b - a).total_seconds() > 300
               for a, b in zip(points, points[1:])):
            errors.append("live-log-record-check-gap")
    return errors + _reconstructed_source_errors(recon, fields, terminal)  # #517


# #243 root fix: launched = workflow_dispatch experiment workflows
# (event-triggered gate workflows ci/governance/pr-agent/traceability
# are not launched runs). The record rule landed 2026-12-25T08:08:11Z
# (#221, commit 006af68); earlier runs are out of scope. A terminal
# run gets a 30-minute grace for its watcher to commit the record
# with the work it watched; after that a missing record rejects by
# name on every governance run until the record lands.
LAUNCHED_WORKFLOWS = ("clean-audit", "clean-owner", "coverage-mutmut",
                      "coverage-mutmut-merge", "grafana-effective",
                      "mutmut-parallel", "runner-handoff-120", "emulation-proof")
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
               re.findall(r"(?m)^--\s+#(\d+)(?:\s|$)", plan_patch or "")}
    return [n for n in refs if n in removed]


def check_known_gaps(plan_text, open_issues, exempt=()):
    """#234: PLAN Known gaps must list exactly the live open-issue
    set; an issue whose closing PR is in flight is the only exempt
    (manual close follows merge). Both directions reject by name."""
    if "## Known gaps" not in (plan_text or ""):
        return ["governance-known-gaps-section-missing"]
    gaps = plan_text.split("## Known gaps", 1)[1].split("\n## ", 1)[0]
    listed = [int(n) for n in re.findall(r"^-\s+#(\d+)(?:\s|$)", gaps, re.M)]
    expected = sorted(set(open_issues) - set(exempt))
    # #482: a repeated bullet rejects by name; membership checks
    # alone accept a duplicate of an expected issue.
    errors = ([f"governance-known-gaps-duplicate:#{n}"
               for n in sorted(set(listed)) if listed.count(n) > 1]
              + [f"governance-known-gaps-unlisted:#{n}"
                 for n in expected if n not in listed])
    errors += [f"governance-known-gaps-stale:#{n}"
               for n in sorted(set(listed)) if n not in expected
               and n not in set(exempt)]
    return errors


# #473 Path 1 acceptance pins (Muhammad 2026-12-28): removing any
# phrase rejects by name.
PATH1_PINS = (
    ("step acceptance is one clean controls + 900s", "pinned-acceptance"),
    ("frozen pinned head", "pinned-head"),
    ("Mutation testing is out of step acceptance", "mutation-out"),
    ("non-blocking weekly report", "mutation-weekly"),
    ("two monitors maximum", "two-monitor-max"),
)

def _path1_errors(plan, non_gap):
    errors = []
    if non_gap < PLAN_MIN_NON_GAP_CHARS:
        errors.append("governance-plan-shortened")
    for needle, slug in PATH1_PINS:
        if _norm(needle) not in _norm(plan):
            errors.append(f"governance-path1-missing:{slug}")
    return errors

def main(argv):
    if len(argv) < 2 or argv[1] not in (
            "docs", "event", "commits", "live-record", "known-gaps",
            "live-records", "prelaunch", "repo-settings",
            "live-governance", "tdd-chronology"):
        print("REJECT governance-usage: docs [root] | event [event.json]"
              " | commits [commits.json] | live-record [record.md]"
              " | known-gaps [issues.json] [exempt...]"
              " | live-records [runs.json] [records-dir] [now-iso]"
              " [jobs.json]"
              " | prelaunch [prelaunch.md]"
              " | repo-settings [settings.json] [now-iso]"
              " | live-governance [live.json] [now-iso]"
              " | tdd-chronology [chronology.json]")
        return 1
    if argv[1] == "prelaunch":
        try:
            with open(argv[2]) as fh:
                errors = check_prelaunch(fh.read())
        except (IndexError, OSError) as exc:
            print(f"REJECT prelaunch-unreadable: {exc}")
            return 1
    elif argv[1] in ("repo-settings", "live-governance",
                      "tdd-chronology"):
        try:
            with open(argv[2]) as fh:
                bundle = json.load(fh)
        except (IndexError, OSError, ValueError) as exc:
            print(f"REJECT governance-{argv[1]}-unreadable: {exc}")
            return 1
        now = argv[3] if len(argv) > 3 else None
        if argv[1] == "repo-settings":
            errors = check_repo_settings(bundle, now)
        elif argv[1] == "live-governance":
            errors = check_live_governance(bundle, now)
        else:
            errors = check_tdd_chronology(bundle)
    if argv[1] in ("prelaunch", "repo-settings", "live-governance",
                   "tdd-chronology"):
        for error in errors:
            print(f"REJECT {error}")
        if errors:
            return 1
        print("prelaunch PASS" if argv[1] == "prelaunch"
              else f"governance {argv[1]} PASS")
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
            jobs_by_run = None
            if len(argv) > 5:
                with open(argv[5]) as fh:
                    jobs_by_run = json.load(fh)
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
                errors += check_reconstructed_readback(
                    text, runs, jobs_by_run)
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


# #480: job timeout-minutes per launched workflow, read from
# .github/workflows/<workflow>.yml job-level timeouts on main
# (mutmut-parallel carries two jobs: plan 10m, mutmut 350m). A
# Checkpoint slug <workflow>-<N>m-job-limit names that bound as
# evidence, so it must name the record's own workflow and that
# workflow's real limit; clean-owner records citing
# clean-audit-65m-job-limit passed before this check. Defined
# at module end so pinned source-line partitions above keep
# their line numbers.
WORKFLOW_JOB_LIMITS_M = {
    "clean-audit": (65, 10),  # audit 65m, prove/control-check 10m
    "clean-owner": (30,),
    "coverage-mutmut": (25,),
    "coverage-mutmut-merge": (30,),
    "grafana-effective": (10,),
    "mutmut-parallel": (10, 350),
    "runner-handoff-120": (65, 10),
    "runner-control": (15,),  # REQ-063 control agent job 15m
    "emulation-proof": (60,),  # REQ-067 proof job 60m
}
_JOB_LIMIT_SLUG_RE = re.compile(r"^(.+)-(\d+)m-job-limit$")


def _checkpoint_slug_ok(value, workflow):
    """A <workflow>-<N>m-job-limit slug must match the record's
    Workflow and that workflow's job limit (#480); slugs not of
    that form name no bound and are judged by shape alone."""
    slug = (value or "").split(" ", 1)[-1]
    m = _JOB_LIMIT_SLUG_RE.match(slug)
    if not m:
        return True
    if m.group(1) != workflow:
        return False
    limits = WORKFLOW_JOB_LIMITS_M.get(workflow)
    if limits is None and _RUNNER_RE.fullmatch(workflow or ""):
        # generated runner-<slug> workflows are generated from
        # clean-audit with timeouts pinned unchanged (#213), so
        # their job limit is clean-audit's 65m, never invented
        limits = WORKFLOW_JOB_LIMITS_M["clean-audit"]
    # compare as strings: an oversized digit slug must reject
    # by name, never crash integer conversion
    return limits is not None and \
        m.group(2) in {str(limit) for limit in limits}


# #517: a Reconstructed marker alone false-greens a cancelled run
# (PR #516 cubic P2): the exemption must rest on actual readback,
# not marker prose. Two binds, both by name:
# (1) source IDs: a reconstructed record terminal at/after
# RECONSTRUCTED_SOURCE_EPOCH carries immutable source IDs in the
# marker -- github-run=<run id> (must equal the Run field),
# github-jobs=<job id>[,<job id>...], loki-source=<stream slug>
# and loki-sha256=<64 hex digest of the Loki readback> -- or
# rejects live-log-record-reconstructed-source-missing:<field> /
# -source-mismatch:github-run. Earlier records are grandfathered
# from source IDs (their markers predate the shape; rewriting
# history would fabricate digests nobody computed), reason named
# in docs/live-log-watch.md.
# (2) GitHub readback: the live-records gate already fetches the
# launched-runs payload from the GitHub API every run; every
# reconstructed record at/after RECORD_EPOCH is cross-checked
# against it -- a run absent from the payload rejects
# live-log-record-reconstructed-run-unknown:<id>, a workflow /
# head / conclusion / run-attempt / status / event disagreement
# rejects live-log-record-reconstructed-mismatch:<id>:<field>.
# Started/Terminal are not cross-checked exact: a re-run attempt
# keeps the original created_at and updated_at lags the terminal
# job end, so exact equality would false-red true records
# (measured on all 392 records vs the live payload, #517).
# Defined at module end so pinned source-line partitions above
# keep their line numbers.
RECONSTRUCTED_SOURCE_EPOCH = "2027-01-01T00:00:00Z"
_SOURCE_PATTERNS = (
    ("github-run", r"(?<![\w-])github-run=(\d+)(?![\w-])"),
    ("github-jobs",
     r"(?<![\w-])github-jobs=(\d+(?:,\d+)*)(?![\w,-])"),
    ("loki-source",
     r"(?<![\w-])loki-source=([a-z0-9][a-z0-9-]*)(?![\w-])"),
    ("loki-sha256",
     r"(?<![\w-])loki-sha256=([0-9a-f]{64})(?![\w-])"),
)


def _reconstructed_source_errors(recon, fields, terminal):
    if not recon or terminal is None or terminal < _parse_ts(
            RECONSTRUCTED_SOURCE_EPOCH):
        return []
    marker = recon.group(1)
    errors = []
    found = {}
    for field, pattern in _SOURCE_PATTERNS:
        if len(re.findall(rf"{field}=", marker)) > 1:
            errors.append(
                "live-log-record-reconstructed-source-duplicate:"
                + field)
        m = re.search(pattern, marker)
        if m is None:
            errors.append(
                "live-log-record-reconstructed-source-missing:"
                + field)
        else:
            found[field] = m.group(1)
    if "github-run" in found and \
            found["github-run"] != fields.get("Run"):
        errors.append(
            "live-log-record-reconstructed-source-mismatch:"
            "github-run")
    return errors


def check_reconstructed_readback(text, runs, jobs_by_run=None):
    """#517: verify a reconstructed record against the actual
    GitHub runs payload; no payload entry, no exemption. A
    post-epoch record's github-jobs IDs are validated against
    the actual jobs payload for that run (jobs_by_run maps run
    id to job ids, fetched by the governance workflow); syntax
    alone never substantiates them."""
    if not re.search(r"(?m)^Reconstructed:", text or ""):
        return []
    fields = {}
    for name in ("Run", "Workflow", "Head", "Conclusion",
                 "Run-Attempt", "Started", "Terminal"):
        m = re.search(rf"(?m)^{re.escape(name)}:[ \t]*(.*)$",
                      text or "")
        fields[name] = m.group(1).strip() if m else ""
    if not fields["Run"].isdigit():
        return []
    rid = int(fields["Run"])
    run = next((r for r in runs or []
                if isinstance(r, dict) and r.get("id") == rid),
               None)
    if run is None:
        started = _parse_ts(fields["Started"])
        if started is not None and started < _parse_ts(
                RECORD_EPOCH):
            # outside the fetched payload window (grandfathered);
            # a run present in the payload is verified whatever
            # Started claims, so backdating cannot bypass
            return []
        return [f"live-log-record-reconstructed-run-unknown:{rid}"]
    checks = (
        ("workflow", fields["Workflow"] == run.get("name")),
        ("head", bool(fields["Head"]) and
         (run.get("head_sha") or "").startswith(fields["Head"])),
        ("conclusion",
         fields["Conclusion"] == run.get("conclusion")),
        ("run-attempt",
         fields["Run-Attempt"] == str(run.get("run_attempt"))),
        ("status", run.get("status") == "completed"),
        ("event", run.get("event") == "workflow_dispatch"),
    )
    errors = [f"live-log-record-reconstructed-mismatch:"
              f"{rid}:{field}" for field, ok in checks if not ok]
    terminal = _parse_ts(fields["Terminal"])
    run_terminal = _parse_ts(run.get("updated_at") or "")
    epoch = _parse_ts(RECONSTRUCTED_SOURCE_EPOCH)
    if run_terminal is not None and run_terminal >= epoch and \
            (terminal is None or terminal < epoch):
        # Terminal backdated before the source epoch against a
        # post-epoch run: source IDs cannot be evaded by dating
        errors.append(
            f"live-log-record-reconstructed-mismatch:{rid}:terminal")
    if (terminal is not None and terminal >= epoch) or \
            (run_terminal is not None and run_terminal >= epoch):
        marker = re.search(r"(?m)^Reconstructed:[ \t]*(.*)$",
                           text or "")
        claimed = re.search(
            r"(?<![\w-])github-jobs=(\d+(?:,\d+)*)(?![\w,-])",
            marker.group(1) if marker else "")
        actual = None
        for key in (rid, str(rid)):
            if isinstance(jobs_by_run, dict) and \
                    key in jobs_by_run:
                actual = jobs_by_run[key]
        if actual is None:
            errors.append(
                "live-log-record-reconstructed-jobs-unverified:"
                f"{rid}")
        elif claimed is None or {int(j) for j in
                                 claimed.group(1).split(",")} != \
                {int(j) for j in actual}:
            errors.append(
                "live-log-record-reconstructed-mismatch:"
                f"{rid}:github-jobs")
    return errors


if __name__ == "__main__":
    sys.exit(main(sys.argv))

