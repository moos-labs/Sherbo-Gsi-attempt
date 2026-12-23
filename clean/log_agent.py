#!/usr/bin/env python3
"""Clean log agent: tee job-log lines to Grafana realtime, heartbeats planted
in the source stream, owner answers last-5 exact, second job accounts whole log."""
import base64, fcntl, json, os, random, re, sys, threading, time
import urllib.error, urllib.parse, urllib.request
from collections import Counter

PUSH = os.environ.get("LOKI_PUSH_URL", "https://logs-prod-012.grafana.net/loki/api/v1/push")
QUERY = PUSH.replace("/push", "/query_range")
UID = os.environ.get("LOKI_USER_ID", "1833339")
RUN = os.environ.get("RUN_ID", "local")
SEQF = "/tmp/clean-seq"
SRC, AUDIT_SRC = "github-runner", "log agent audit"

def seq_reset():
    with open(SEQF + ".lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        open(SEQF, "w").write("0")
    print(f"SEQ RESET run={RUN}", flush=True)

def seq():
    with open(SEQF + ".lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            n = int(open(SEQF).read())
        except FileNotFoundError:
            raise RuntimeError("REJECT seq-state-missing: seq_reset not run")
        except ValueError:
            raise RuntimeError("REJECT seq-state-corrupt")
        n += 1
        open(SEQF, "w").write(str(n))
        return n

def _req(url, token, data=None):
    return urllib.request.Request(url, data=data, headers={
        "Content-Type": "application/json",
        "Authorization": "Basic " + base64.b64encode(f"{UID}:{token}".encode()).decode()})

def push(source, line, token):
    body = json.dumps({"streams": [{"stream": {"job": "clean-log-agent", "source": source},
                                     "values": [[str(time.time_ns()), line]]}]}).encode()
    for a in range(3):
        try:
            with urllib.request.urlopen(_req(PUSH, token, body), timeout=30) as r:
                if r.status not in (200, 204):
                    raise RuntimeError(f"push http={r.status} unexpected")
                return r.status
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503) or a == 2:
                raise RuntimeError(f"push http={e.code} body={e.read()[:200]!r}")
        except Exception as e:
            if a == 2: raise RuntimeError(f"push failed {e}")
        time.sleep(2)

def trailer(raw, mono_ms):
    return f"{raw} seq={seq()} run={RUN} mono={mono_ms}"

def query(source, token, end_ns=None, run=None, limit=1000):
    end = end_ns or time.time_ns(); start = end - 3600 * 10**9
    q = f'{{job="clean-log-agent",source="{source}"}}'
    vals, seen, cursor = [], set(), end
    for _ in range(100):  # paginate backward; a full page is never truncation
        url = (f"{QUERY}?query=" + urllib.parse.quote(q)
               + f"&start={start}&end={cursor}&limit={limit}&direction=backward")
        with urllib.request.urlopen(_req(url, token), timeout=30) as r:
            d = json.load(r)
        page = [v for s in d["data"]["result"] for v in s["values"]]
        fresh = [v for v in page if (v[0], v[1]) not in seen]
        for v in fresh: seen.add((v[0], v[1]))
        vals += fresh
        if len(page) < limit:
            break
        nxt = min(int(v[0]) for v in page) - 1
        if nxt >= cursor:
            raise RuntimeError("REJECT query-page-cursor")
        cursor = nxt
    else:
        raise RuntimeError("REJECT query-page-cap")
    vals.sort(key=lambda x: int(x[0]))
    if run:
        vals = [v for v in vals if f" run={run} " in v[1]]
    return vals

def last5(source, token, end_ns, run):
    return [v[1] for v in query(source, token, end_ns, run)[-5:]]

def tee(token, control):
    """Print every stdin line (job log) and push it realtime, same stream.
    mono stamped at receipt. buffered holds pushes to EOF (arrival span
    collapses vs mono span). lossy drops every 3rd push."""
    n = pushed = 0; buf = []
    for raw in sys.stdin:
        raw = raw.rstrip("\n"); mono = int(time.monotonic() * 1000)
        line = trailer(raw, mono)
        print(line, flush=True); n += 1  # suffix printed: job log line == stream line exact
        if control == "lossy" and n % 3 == 0:
            continue
        if control == "buffered":
            buf.append(line)
        else:
            push(SRC, line, token); pushed += 1
    for line in buf:
        push(SRC, line, token); pushed += 1
    print(f"LOG TEE lines={n} pushed={pushed} control={control}", flush=True)

def producer(control, stop):
    while not stop.is_set():
        if control != "plant-off":
            print(f"planted@source HEARTBEAT run={RUN}", flush=True)
        stop.wait(10)

def audit(wtoken, rtoken, control, dur):
    stop = threading.Event()
    threading.Thread(target=producer, args=(control, stop), daemon=True).start()
    print(f"AUDIT start control={control} duration_s={dur}", flush=True)
    push(SRC, trailer(f"planted@stream STREAM-ONLY run={RUN}", int(time.monotonic() * 1000)), wtoken)
    deadline = time.time() + dur; i = 0
    while time.time() < deadline:
        print(f"work line {i}", flush=True); i += 1
        time.sleep(min(5, max(0, deadline - time.time())))
    time.sleep(2)
    vals = query(SRC, rtoken, run=RUN)
    hb = [v for v in vals if "HEARTBEAT" in v[1]]
    if not hb:
        print(f"REJECT plant-off heartbeats=0 control={control}", flush=True); stop.set(); return 1
    print(f"planted@source CANARY run={RUN}", flush=True); time.sleep(2)
    vals = query(SRC, rtoken, run=RUN)
    if not any("CANARY" in v[1] for v in vals[-5:]):
        print("REJECT canary-absent-in-expected", flush=True); stop.set(); return 1
    nonce = random.randbytes(8).hex()
    print(f"planted@source CHALLENGE nonce={nonce}", flush=True); time.sleep(2)
    ts = time.time_ns()
    expected = last5(SRC, rtoken, ts, RUN)
    gh, repo = os.environ["GITHUB_TOKEN"], os.environ["GITHUB_REPOSITORY"]
    body = json.dumps({"ref": os.environ.get("GITHUB_REF_NAME", "clean-log-agent"),
                       "inputs": {"nonce": nonce, "run": RUN, "challenge_ts": str(ts)}}).encode()
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/actions/workflows/clean-owner.yml/dispatches",
        data=body, headers={"Authorization": f"Bearer {gh}", "Accept": "application/vnd.github+json"})
    urllib.request.urlopen(req, timeout=30)
    print(f"AUDIT challenge nonce={nonce} expected={len(expected)}", flush=True)
    deadline = time.time() + 180
    while time.time() < deadline:
        ans = [v[1] for v in query(AUDIT_SRC, rtoken, run=RUN) if f"ANSWER nonce={nonce}" in v[1]]
        if ans:
            got = json.loads(ans[-1].split("lines=", 1)[1].rsplit(" seq=", 1)[0])
            ok = got == expected and len(expected) == 5
            print(f"AUDIT nonce={nonce} expected={len(expected)} received={len(got)} exact={str(ok).lower()} heartbeats={len(hb)}", flush=True)
            stop.set()
            return 0 if ok else 1
        time.sleep(5)
    print("REJECT answer-timeout", flush=True); stop.set(); return 1

def owner(wtoken, rtoken, nonce, run, ts):
    lines = last5(SRC, rtoken, int(ts), run)
    global RUN; RUN = run
    push(AUDIT_SRC, f"ANSWER nonce={nonce} lines={json.dumps(lines)} seq=1 run={run} mono=0", wtoken)
    for _ in range(12):  # readback: answer must be readable in Grafana
        if any(f"ANSWER nonce={nonce}" in v[1] for v in query(AUDIT_SRC, rtoken, run=run)):
            break
        time.sleep(5)
    else:
        raise RuntimeError("REJECT owner-answer-not-readable")
    print(f"OWNER answered nonce={nonce} lines={len(lines)} readback=ok")

TRAILER = re.compile(r" seq=\d+ run=\S+ mono=\d+$")
def strip_trailer(line):
    return TRAILER.sub("", line)

def accounting(joblog, streamlines):
    stream = Counter(streamlines)  # exact-line: no stripping either side
    c = Counter(); seen_run = False; in_echo = False; post = False
    for l in joblog:
        s = re.sub(r"^\S+Z ", "", l)
        if s.startswith("##[group]Run "):
            seen_run, in_echo = True, True; c["step_echo"] += 1; continue
        if s.startswith("##[endgroup]"):
            in_echo = False; c["group_headers"] += 1; continue
        if s.startswith("##[group]"):
            c["group_headers"] += 1; continue
        if s.startswith("##[error]Process completed"):
            c["annotations"] += 1; continue
        if "Complete job" in s or s.startswith("Cleaning up"):
            post = True
        if stream[s] > 0:
            stream[s] -= 1; c["compared"] += 1; continue
        if s.startswith("planted@stream"):
            c["uncovered"] += 1; continue
        if in_echo:
            c["step_echo"] += 1
        elif s.startswith("LOG TEE"):
            c["measurement"] += 1
        elif not seen_run:
            c["pre_job"] += 1
        elif post:
            c["post_job"] += 1
        else:
            c["uncovered"] += 1
    classes = {k: c[k] for k in ["compared", "pre_job", "post_job", "measurement",
                                 "step_echo", "group_headers", "annotations", "uncovered"]}
    classes["sum"] = sum(classes.values())
    classes["total"] = len(joblog)
    classes["extra_stream"] = sum(stream.values())
    # ordered exact after defined strip only (runner timestamp prefix, above):
    # compared job-log lines in order must equal stream order minus planted@stream
    stream_seq = [l for l in streamlines if not l.startswith("planted@stream")]
    avail = Counter(stream_seq); ordered = []
    for l in joblog:
        s2 = re.sub(r"^\S+Z ", "", l)
        if avail[s2] > 0:
            avail[s2] -= 1; ordered.append(s2)
    classes["ordered_identical"] = ordered == stream_seq
    return classes

def interleave(vals):
    pts = []
    for ts, line in vals:
        m = re.search(r" mono=(\d+)$", line)
        if m: pts.append((int(ts) // 10**6, int(m.group(1)), line))
    if len(pts) < 3:
        return {"interleaved": False, "reason": "too-few", "n": len(pts)}
    mono_span = max(p[1] for p in pts) - min(p[1] for p in pts)
    arr_span = max(p[0] for p in pts) - min(p[0] for p in pts)
    hb = [p[1] for p in pts if "HEARTBEAT" in p[2]]
    work = [p[1] for p in pts if "HEARTBEAT" not in p[2] and "planted@stream" not in p[2]]
    hb_between = sum(1 for h in hb if work and min(work) < h < max(work))
    ratio = (arr_span / mono_span) if mono_span else 0
    ok = mono_span >= 10000 and ratio >= 0.5 and hb_between >= 1
    return {"interleaved": ok, "mono_span_ms": mono_span, "arrival_span_ms": arr_span,
            "ratio": round(ratio, 3), "hb_between": hb_between, "heartbeats": len(hb), "n": len(pts)}

def gh_get(path, token):
    req = urllib.request.Request(f"https://api.github.com{path}", headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def prove(rtoken, control):
    gh, repo = os.environ["GITHUB_TOKEN"], os.environ["GITHUB_REPOSITORY"]
    jobs = gh_get(f"/repos/{repo}/actions/runs/{os.environ['GITHUB_RUN_ID']}/jobs", gh)["jobs"]
    audit_job = [j for j in jobs if j["name"] == "audit"][0]
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/actions/jobs/{audit_job['id']}/logs",
        headers={"Authorization": f"Bearer {gh}", "Accept": "application/vnd.github+json"})
    class NoRedir(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k): return None
    try:
        with urllib.request.build_opener(NoRedir).open(req, timeout=30) as r:
            log = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code not in (301, 302, 303, 307, 308): raise
        with urllib.request.urlopen(e.headers["Location"], timeout=30) as r:
            log = r.read().decode("utf-8", "replace")
    vals = query(SRC, rtoken, run=RUN)
    streamlines = [v[1] for v in vals]
    acc = accounting(log.splitlines(), streamlines)
    inter = interleave(vals)
    planted_stream = sum(1 for l in streamlines if l.startswith("planted@stream"))
    identical = (acc["uncovered"] == 0 and acc["extra_stream"] == planted_stream
                 and acc["ordered_identical"])
    ok = acc["total"] == acc["sum"] and identical and inter["interleaved"] and control == "none"
    print(f"PROOF control={control} basis=github-job-log total={acc['total']} sum={acc['sum']} "
          f"compared={acc['compared']} pre_job={acc['pre_job']} post_job={acc['post_job']} "
          f"measurement={acc['measurement']} step_echo={acc['step_echo']} group_headers={acc['group_headers']} "
          f"annotations={acc['annotations']} uncovered={acc['uncovered']} extra_stream={acc['extra_stream']} "
          f"planted_stream={planted_stream} identical={str(identical).lower()} interleaved={str(inter['interleaved']).lower()} "
          f"mono_span_ms={inter.get('mono_span_ms')} arrival_span_ms={inter.get('arrival_span_ms')} "
          f"ratio={inter.get('ratio')} hb_between={inter.get('hb_between')} verdict={'PASS' if ok else 'FAIL'}")
    if control != "none":
        print(f"REJECT control-cannot-be-goal control={control}")
    if not ok:
        print(f"REJECT proof control={control} uncovered={acc['uncovered']} interleaved={inter['interleaved']}")
    return 0 if ok else 1

if __name__ == "__main__":
    cmd = sys.argv[1]
    w, r = os.environ.get("LOKI_WRITE_TOKEN", ""), os.environ.get("LOKI_READ_TOKEN", "")
    control = os.environ.get("CONTROL", "none")
    if cmd == "audit":
        sys.exit(audit(w, r, control, int(os.environ.get("DURATION_S", "90"))))
    if cmd == "reset-seq":
        seq_reset()
    if cmd == "tee":
        tee(w, control)
    if cmd == "owner":
        owner(w, os.environ["LOKI_OWNER_READ_TOKEN"], sys.argv[2], sys.argv[3], sys.argv[4])
    if cmd == "prove":
        sys.exit(prove(r, control))
