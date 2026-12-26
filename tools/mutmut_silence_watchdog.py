#!/usr/bin/env python3
"""GSI mutmut surface-silence watchdog (#362 alarm, #373 jobs fetch).

Mechanical, LLM-free. One narrow Grafana/Loki query per in_progress
mutmut group, selector pinned to the surface stream only
(job/attempt/run/group/shard="all"/source="runner-<g>-surface",
the mutmut_grafana.selector shape -- a deep stream still shipping
must never keep a stalled surface fresh), limit=1
direction=backward, so the answer is exactly the newest surface
line's timestamp -- never a 5000-line tail whose cap can hide or
fake freshness.

Jobs state comes ONLY through the authenticated custom.github
helper (moos-sherbo token, 5000/h). The old unauthenticated curl
poll (60/h quota at 30s cadence = 120/h) guaranteed a 403 in a
long run and wrote the 403 body over the last good jobs cache
(#373): poisoned cache, blind polls, stale in_progress jobs left
to fake silence. Now: cache is written only on HTTP 200 with a
validated jobs payload, atomically (temp + rename); any non-200
leaves cache bytes untouched and raises, so the verdict is
QUERY_FAILED (blind) -- stale cached jobs are never verdict input.

Verdicts (one JSON line on stdout):
  OK                      newest line age <= threshold (default 120s)
  MUTMUT_SURFACE_SILENCE  group in_progress, newest line age > threshold
  MUTMUT_SURFACE_NEVER    group in_progress > threshold, no line in window
  NOT_IN_PROGRESS         no mutmut group in_progress (or no run dispatched)
  QUERY_FAILED            GitHub/Grafana query failed; blind != silent

Exit codes: 0 ok/not-in-progress, 2 silence/never, 3 query failed.
Run id comes from --run or the watch state file's "Run:" line,
re-read on every invocation.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone

REPO = "moos-labs/Sherbo-Gsi-attempt"
STATE_DEFAULT = os.path.expanduser("~/workspace/gsi-mutmut-race-watch-state.md")
KEY_FILE = os.path.expanduser("~/.secrets/grafana-stack-gsi-query.key")
GITHUB_API_HELPER = os.environ.get(
    "GITHUB_API_HELPER",
    os.path.expanduser(
        "~/workspace/custom-connectors/custom.github/bin/github_api.py"))
LOKI = ("https://pinkimpatiens2422.grafana.net/api/datasources/proxy/uid/"
        "grafanacloud-logs/loki/api/v1/query_range")
GROUP_RE = re.compile(r"^mutmut \((\d+),")


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%FT%TZ")


def parse_ts(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=timezone.utc).timestamp()


def verdict_for_group(now, threshold, job_started, newest_ts):
    """Pure verdict: (name, age_secs|None). Made-to-fail tested below."""
    if newest_ts is None:
        if now - job_started > threshold:
            return "MUTMUT_SURFACE_NEVER", None
        return "OK", None  # startup grace: job younger than threshold
    age = now - newest_ts
    if age > threshold:
        return "MUTMUT_SURFACE_SILENCE", age
    return "OK", age


def curl_json(args, timeout=20):
    out = subprocess.run(["curl", "--http1.1", "-s", "-m", str(timeout)] + args,
                         capture_output=True, text=True)
    if out.returncode != 0 or not out.stdout.strip():
        raise RuntimeError(f"curl rc={out.returncode} {out.stderr.strip()[:200]}")
    return json.loads(out.stdout)


def authenticated_jobs_fetch(run_id):
    """(status, payload) via the authenticated custom.github helper.

    Never unauthenticated: the helper carries the moos-sherbo token
    surrogate; 30s polling stays far under the 5000/h quota (#373).
    """
    path = f"/repos/{REPO}/actions/runs/{run_id}/jobs?per_page=100"
    out = subprocess.run([sys.executable, GITHUB_API_HELPER, "get", path],
                         capture_output=True, text=True, timeout=60)
    if out.returncode == 0:
        return 200, json.loads(out.stdout)
    m = re.search(r"HTTP (\d+)", out.stderr)
    return (int(m.group(1)) if m else 0), {"message": out.stderr.strip()[:200]}


def valid_jobs(payload):
    """Validated jobs payload: dict whose jobs is a list of job
    records (name/status strings; started_at parseable when the
    job is in_progress, since check() verdicts read it). Anything
    else is a malformed 200 and must not poison the cache (#373)."""
    if not isinstance(payload, dict) \
            or not isinstance(payload.get("jobs"), list):
        return False
    for j in payload["jobs"]:
        if not isinstance(j, dict) \
                or not isinstance(j.get("name"), str) or not j["name"] \
                or not isinstance(j.get("status"), str) \
                or not j["status"]:
            return False
        if j["status"] == "in_progress":
            try:
                parse_ts(j["started_at"])
            except Exception:
                return False
    return True


def github_jobs(run_id, fetch=authenticated_jobs_fetch, cache_path=None):
    """Fresh jobs or raise. Cache written only on 200+valid jobs.

    Non-200 (403/429/5xx/network) never overwrites the cache and
    stale cached jobs are never returned (#373 made-to-fail test).
    """
    if fetch is None:
        fetch = authenticated_jobs_fetch
    cache_path = cache_path or f"/tmp/gsi_mutmut_silence_watchdog_jobs_{run_id}.body"
    status, payload = fetch(run_id)
    if status != 200:
        raise RuntimeError(f"github jobs http={status}")
    if not valid_jobs(payload):
        raise RuntimeError(f"github jobs: {str(payload)[:200]}")
    tmp = cache_path + f".tmp{os.getpid()}"  # #388: unique per process, parallel shards share cache path
    with open(tmp, "w") as f:
        json.dump(payload, f)
    os.replace(tmp, cache_path)
    return payload["jobs"]


def newest_line_ts(run_label, group, now, window=7200):
    key = open(KEY_FILE).read().strip()
    q = ('{job="mutmut-parallel",attempt="mutmut-parallel",'
         'run="%s",group="%s",shard="all",source="runner-%s-surface"}'
         % (run_label, group, group))
    d = curl_json(["-H", f"Authorization: Bearer {key}", "-G", LOKI,
                   "--data-urlencode", f"query={q}",
                   "--data-urlencode", f"start={int(now - window) * 10**9}",
                   "--data-urlencode", f"end={int(now) * 10**9}",
                   "--data-urlencode", "limit=1",
                   "--data-urlencode", "direction=backward"])
    if d.get("status") != "success":
        raise RuntimeError(f"loki: {str(d)[:200]}")
    stamps = [int(v[0]) for s in d["data"]["result"] for v in s["values"]]
    return max(stamps) / 1e9 if stamps else None


def run_id_from_state(path):
    try:
        for line in open(path):
            if line.startswith("Run:"):
                v = line.split(":", 1)[1].strip()
                return v if v.isdigit() else None
    except OSError:
        pass
    return None


def check(run_id, threshold, now, fetch=None, cache_path=None):
    jobs = github_jobs(run_id, fetch=fetch, cache_path=cache_path)
    groups = []
    for j in jobs:
        m = GROUP_RE.match(j["name"])
        if m and j["status"] == "in_progress":
            groups.append((m.group(1), j))
    if not groups:
        return {"verdict": "NOT_IN_PROGRESS", "run": run_id, "at": iso(now)}, 0
    results, worst = [], 0
    for group, job in sorted(groups):
        label = f"{run_id}-{job.get('run_attempt', 1)}"
        newest = newest_line_ts(label, group, now)
        name, age = verdict_for_group(now, threshold,
                                      parse_ts(job["started_at"]), newest)
        results.append({"group": group, "verdict": name,
                        "newest_line": iso(newest) if newest else None,
                        "age_secs": round(age) if age is not None else None,
                        "job_started": job["started_at"]})
        if name != "OK":
            worst = 2
    overall = ("MUTMUT_SURFACE_SILENCE" if any(
        r["verdict"] == "MUTMUT_SURFACE_SILENCE" for r in results) else
        "MUTMUT_SURFACE_NEVER" if worst else "OK")
    return {"verdict": overall, "run": run_id, "threshold_secs": threshold,
            "at": iso(now), "groups": results}, worst


def check_or_query_failed(run_id, threshold, now, fetch=None,
                          cache_path=None):
    """Blind is its own named verdict, never silence (#373)."""
    try:
        return check(run_id, threshold, now, fetch=fetch,
                     cache_path=cache_path)
    except Exception as e:
        return {"verdict": "QUERY_FAILED", "run": run_id,
                "error": str(e)[:300], "at": iso(now)}, 3


def self_test():
    now, th = 1_800_000_000.0, 120
    cases = [
        (now - 3600, now - 121, "MUTMUT_SURFACE_SILENCE"),
        (now - 3600, now - 600, "MUTMUT_SURFACE_SILENCE"),
        (now - 3600, now - 119, "OK"),
        (now - 3600, now - 120, "OK"),          # strict > threshold
        (now - 3600, None, "MUTMUT_SURFACE_NEVER"),
        (now - 60, None, "OK"),                 # startup grace
        (now - 121, None, "MUTMUT_SURFACE_NEVER"),
    ]
    for started, newest, expected in cases:
        got, _ = verdict_for_group(now, th, started, newest)
        assert got == expected, (started, newest, got, expected)
    # #373: 403 must not poison cache nor fake silence from stale jobs
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        cache = os.path.join(td, "jobs.body")
        stale = {"jobs": [{"name": "mutmut (1, x)",
                           "status": "in_progress",
                           "started_at": "2026-12-26T00:00:00Z",
                           "run_attempt": 1}]}
        with open(cache, "w") as f:
            json.dump(stale, f)
        before = open(cache, "rb").read()
        out, code = check_or_query_failed(
            "51863358813", th, now,
            fetch=lambda run_id: (403, {"message": "rate limit"}),
            cache_path=cache)
        assert out["verdict"] == "QUERY_FAILED" and code == 3, out
        assert open(cache, "rb").read() == before
    print(json.dumps({"verdict": "SELF_TEST_PASS",
                      "cases": len(cases) + 1}))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run")
    ap.add_argument("--state", default=STATE_DEFAULT)
    ap.add_argument("--threshold", type=int, default=120)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    now = time.time()
    run_id = a.run or run_id_from_state(a.state)
    if not run_id:
        print(json.dumps({"verdict": "NOT_IN_PROGRESS", "run": None,
                          "reason": "no dispatched run in state file",
                          "at": iso(now)}))
        return 0
    out, code = check_or_query_failed(run_id, a.threshold, now)
    print(json.dumps(out))
    return code


if __name__ == "__main__":
    sys.exit(main())
