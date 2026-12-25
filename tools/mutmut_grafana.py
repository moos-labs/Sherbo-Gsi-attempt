#!/usr/bin/env python3
"""#163 Grafana auto-link for parallel mutmut: realtime Loki streams
per runner/shard/source. Surface = progress/util/checkpoint lines;
deep = each shard's raw mutmut output tail, shipped incrementally.
Folder/dashboard ensured via clean/log_agent.ensure_attempt_folder.
Query proof via Loki API with exact label selector."""
import base64, json, os, sys, time, urllib.parse, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "clean"))
import log_agent

ATTEMPT = "mutmut-parallel"

def dashboard_sources(runners):
    out = []
    for g in range(int(runners)):
        out.append({"name": f"runner-{g}-surface", "plantable": False})
        out.append({"name": f"runner-{g}-deep", "plantable": False})
    return out

def selector(run, group, shard, source):
    return ('{job="mutmut-parallel",attempt="mutmut-parallel",'
            f'run="{run}",group="{group}",shard="{shard}",source="{source}"}}')

def streams_for(run, group, shards, surface, deep):
    ts = time.time_ns()
    def stream(source, shard, lines):
        return {"stream": {"job": "mutmut-parallel", "attempt": ATTEMPT,
                           "run": str(run), "group": str(group),
                           "shard": str(shard), "source": source},
                "values": [[str(ts + i), l] for i, l in enumerate(lines)]}
    out = []
    if surface:
        out.append(stream(f"runner-{group}-surface", "all", surface))
    for shard in shards:
        lines = deep.get(shard) or deep.get(str(shard)) or []
        if lines:
            out.append(stream(f"runner-{group}-deep", shard, lines[-200:]))
    return out

def tail_new(path, state_path):
    """Only bytes since last ship; CR progress lines split; a shrunk
    file (new run) restarts from 0."""
    try:
        state = json.load(open(state_path))
    except Exception:
        state = {}
    off = int(state.get(path, 0))
    try:
        size = os.path.getsize(path)
    except OSError:
        return []
    if size < off:
        off = 0
    with open(path, "rb") as fh:
        fh.seek(off)
        data = fh.read()
    state[path] = off + len(data)
    json.dump(state, open(state_path, "w"))
    text = data.decode("utf-8", "replace").replace("\r", "\n")
    return [l for l in text.split("\n") if l.strip()][-200:]

def _auth(token):
    user = log_agent.GRAFANA_HOME["user_id"]
    return "Basic " + base64.b64encode(f"{user}:{token}".encode()).decode()

def push_streams(streams, token):
    if not streams:
        return 0
    if not token:
        raise SystemExit("REJECT mutmut-grafana-token-missing")
    for s in streams:
        for _, line in s["values"]:
            log_agent.guard(line, token)
    # Loki rejects oversized pushes (HTTP 400 killed group 0 of run
    # 51754837992 at 1421 lines): chunk to <=100 values per request
    # and cap each line, so ship size is bounded by construction
    chunks = []
    for s in streams:
        values = [[ts, line[:4000]] for ts, line in s["values"]]
        for i in range(0, len(values), 100):
            chunks.append({"stream": s["stream"],
                           "values": values[i:i + 100]})
    for chunk in chunks:
        body = json.dumps({"streams": [chunk]}).encode()
        req = urllib.request.Request(
            log_agent.GRAFANA_HOME["push_url"], data=body, method="POST",
            headers={"Authorization": _auth(token),
                     "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            if r.status not in (200, 204):
                raise SystemExit(
                    f"REJECT mutmut-grafana-push http={r.status}")
    return sum(len(s["values"]) for s in streams)

def query_count(run, group, shard, source, token, minutes=30):
    if not token:
        raise SystemExit("REJECT mutmut-grafana-read-token-missing")
    end = time.time_ns(); start = end - minutes * 60 * 10**9
    q = urllib.parse.urlencode({
        "query": selector(run, group, shard, source),
        "start": start, "end": end, "limit": 5, "direction": "backward"})
    req = urllib.request.Request(
        log_agent.GRAFANA_HOME["query_url"] + "?" + q,
        headers={"Authorization": _auth(token)})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    return sum(len(s.get("values", []))
               for s in data.get("data", {}).get("result", []))

def _env_int(name):
    """#217: required env missing/invalid rejects by name, never a
    KeyError/ValueError traceback."""
    raw = os.environ.get(name, "")
    if not raw:
        raise SystemExit(f"REJECT mutmut-grafana-env-missing env={name}")
    try:
        return int(raw)
    except ValueError:
        raise SystemExit(f"REJECT mutmut-grafana-env-invalid env={name}")

def _env_shards():
    raw = os.environ.get("SHARDS", "")
    if not raw:
        raise SystemExit("REJECT mutmut-grafana-env-missing env=SHARDS")
    try:
        return [int(x) for x in raw.split()]
    except ValueError:
        raise SystemExit("REJECT mutmut-grafana-env-invalid env=SHARDS")

def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    run = os.environ.get("GITHUB_RUN_ID", "local") + "-" + os.environ.get("GITHUB_RUN_ATTEMPT", "1")
    if cmd == "ensure":
        runners = _env_int("RUNNERS")
        for attempt_no in range(4):
            try:
                out = log_agent.ensure_attempt_folder(
                    os.environ.get("GRAFANA_URL", log_agent.GRAFANA_STACK_URL),
                    os.environ.get("GRAFANA_FOLDER_TOKEN", ""), ATTEMPT,
                    dashboard_sources(runners),
                    log_agent.GRAFANA_HOME["datasource_uid"])
                break
            except RuntimeError as e:
                if "folder-duplicate" not in str(e) or attempt_no == 3:
                    raise
                time.sleep(15)
        print(f"GRAFANA-LINK folder={ATTEMPT} dashboard={out} "
              f"runners={runners} sources={2*runners}")
        # marker + API read-back proof before any shard launches
        push_streams(streams_for(run, 0, [], [f"grafana-link run={run}"], {}),
                     os.environ.get("LOKI_WRITE_TOKEN", ""))
        for _ in range(7):
            n = query_count(run, 0, "all", "runner-0-surface",
                            os.environ.get("LOKI_READ_TOKEN", ""))
            if n:
                print(f"GRAFANA-PROVE run={run} lines={n} "
                      f"selector={selector(run,0,'all','runner-0-surface')}")
                return 0
            time.sleep(5)
        raise SystemExit("REJECT mutmut-grafana-prove readback-missing")
    if cmd == "ship":
        group = _env_int("GROUP")
        shards = _env_shards()
        # #239: base env-overridable so fixtures ship from an isolated
        # temp dir and never truncate live /tmp/s<shard>/out outputs
        base = os.environ.get("MUTMUT_GRAFANA_TMP", "/tmp")
        surface = tail_new(os.path.join(base, "progress.md"),
                           os.path.join(base, "grafana-surface.state"))
        deep = {s: tail_new(os.path.join(base, f"s{s}", "out"),
                            os.path.join(base,
                                         f"grafana-deep-{s}.state"))
                for s in shards}
        n = push_streams(streams_for(run, group, shards, surface, deep),
                         os.environ.get("LOKI_WRITE_TOKEN", ""))
        print(f"GRAFANA-SHIP group={group} lines={n}")
        return 0
    if cmd == "prove":
        group = _env_int("GROUP")
        shards = _env_shards()
        total = query_count(run, group, "all", f"runner-{group}-surface",
                            os.environ.get("LOKI_READ_TOKEN", ""))
        deep = sum(query_count(run, group, s, f"runner-{group}-deep",
                               os.environ.get("LOKI_READ_TOKEN", ""))
                   for s in shards)
        print(f"GRAFANA-PROVE group={group} surface={total} deep={deep}")
        if not total or not deep:
            raise SystemExit("REJECT mutmut-grafana-prove empty-stream")
        return 0
    raise SystemExit("REJECT mutmut-grafana-unknown-command")

if __name__ == "__main__":
    sys.exit(main(sys.argv))
