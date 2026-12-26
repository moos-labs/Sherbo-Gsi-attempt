#!/usr/bin/env python3
"""#163 Grafana auto-link for parallel mutmut: realtime Loki streams
per runner/shard/source. Surface = progress/util/checkpoint lines;
deep = each shard's raw mutmut output tail, shipped incrementally.
Folder/dashboard ensured via clean/log_agent.ensure_attempt_folder.
Query proof via Loki API with exact label selector."""
import base64, concurrent.futures, hashlib, json, os, sys, time
import urllib.error, urllib.parse, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "clean"))
import log_agent

ATTEMPT = "mutmut-parallel"

# #374 shipper bounds: one ship must drain inside the 60s cadence.
# Per-shard delta byte budget per cycle (remainder next cycle),
# per-request value+byte bounds, bounded push concurrency, and a
# total push deadline (env override, same interface as #361 PR).
SHIP_DELTA_MAX_BYTES = 524288
PUSH_MAX_VALUES = 1000
PUSH_MAX_BYTES = 262144
PUSH_WORKERS = 4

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
    # #374: timestamps increase across streams in ship order
    # (surface first), so concurrent chunk arrival order cannot
    # reorder lines in Loki, which orders by entry timestamp
    ts = [time.time_ns()]
    def stream(source, shard, lines):
        values = []
        for line in lines:
            values.append([str(ts[0]), line])
            ts[0] += 1
        return {"stream": {"job": "mutmut-parallel", "attempt": ATTEMPT,
                           "run": str(run), "group": str(group),
                           "shard": str(shard), "source": source},
                "values": values}
    out = []
    if surface:
        out.append(stream(f"runner-{group}-surface", "all", surface))
    for shard in shards:
        lines = deep.get(shard) or deep.get(str(shard)) or []
        if lines:
            # #286: no per-cycle cap; push_streams chunks requests,
            # capping here dropped lines the tail state had passed
            out.append(stream(f"runner-{group}-deep", shard, lines))
    return out

def tail_peek(path, state_path, max_bytes=None):
    """New lines since last committed ship WITHOUT advancing state
    (#286: state commits only after the push succeeds, so a failed
    ship re-sends instead of losing lines). CR progress lines split;
    a shrunk file (new run) restarts from 0. Returns (lines, offset);
    offset None means nothing to commit (missing file).
    #374: max_bytes bounds one ship's delta to a prefix ending at a
    line boundary (a line longer than the budget ships as bounded
    segments); committing the returned offset ships exactly that
    prefix and the remainder stays for the next cycle."""
    try:
        state = json.load(open(state_path))
    except Exception:
        state = {}
    off = int(state.get(path, 0))
    try:
        size = os.path.getsize(path)
    except OSError:
        return [], None
    if size < off:
        off = 0
    with open(path, "rb") as fh:
        fh.seek(off)
        data = fh.read() if max_bytes is None else fh.read(max_bytes)
    if max_bytes is not None and off + len(data) < size:
        cut = max(data.rfind(b"\n"), data.rfind(b"\r"))
        if cut >= 0:
            data = data[:cut + 1]
    text = data.decode("utf-8", "replace").replace("\r", "\n")
    return [l for l in text.split("\n") if l.strip()], off + len(data)

def tail_commit(state_path, path, offset):
    if offset is None:
        return
    try:
        state = json.load(open(state_path))
    except Exception:
        state = {}
    state[path] = offset
    json.dump(state, open(state_path, "w"))

def tail_new(path, state_path):
    lines, offset = tail_peek(path, state_path)
    tail_commit(state_path, path, offset)
    return lines

def surface_peek(path, state_path):
    """progress.md is rewritten whole each cycle, so a byte offset
    loses/mangles lines (#286); ship the whole file when its hash
    changed since the last committed ship. Returns (lines, hash)."""
    try:
        data = open(path, "rb").read()
    except OSError:
        return [], None
    digest = hashlib.sha256(data).hexdigest()
    try:
        state = json.load(open(state_path))
    except Exception:
        state = {}
    if state.get(path) == digest:
        return [], digest
    text = data.decode("utf-8", "replace").replace("\r", "\n")
    return [l for l in text.split("\n") if l.strip()], digest

def surface_commit(state_path, path, digest):
    if digest is None:
        return
    try:
        state = json.load(open(state_path))
    except Exception:
        state = {}
    state[path] = digest
    json.dump(state, open(state_path, "w"))

def _auth(token):
    user = log_agent.GRAFANA_HOME["user_id"]
    return "Basic " + base64.b64encode(f"{user}:{token}".encode()).decode()

def _open(req, what, timeout=30):
    """#286: network/HTTP failures reject by name, never traceback
    (real urllib raises HTTPError for non-2xx, it does not return
    a response object with that status)."""
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"REJECT mutmut-grafana-{what} http={e.code}")
    except (urllib.error.URLError, OSError) as e:
        raise SystemExit(
            f"REJECT mutmut-grafana-network detail={type(e).__name__}")

def _push_chunk(chunk, token, timeout):
    body = json.dumps({"streams": [chunk]},
                      ensure_ascii=False).encode()
    req = urllib.request.Request(
        log_agent.GRAFANA_HOME["push_url"], data=body, method="POST",
        headers={"Authorization": _auth(token),
                 "Content-Type": "application/json"})
    with _open(req, "push", timeout=timeout) as r:
        if r.status not in (200, 204):
            raise SystemExit(
                f"REJECT mutmut-grafana-push http={r.status}")

def push_streams(streams, token, deadline_s=None):
    if not streams:
        return 0
    if not token:
        raise SystemExit("REJECT mutmut-grafana-token-missing")
    # #374: one guard call over the joined lines, not per line:
    # guard rescans os.environ per call (~0.5ms/line measured), so
    # per-line guarding alone capped a backlog ship near the old
    # ~100 lines/s. Patterns are unanchored and secret fragments
    # survive the join, so the joined check is equivalent-or-
    # stricter (a cross-line Bearer match only over-rejects).
    try:
        log_agent.guard("\n".join(line for s in streams
                                  for _, line in s["values"]), token)
    except RuntimeError as e:
        raise SystemExit(str(e))
    # #374: Loki rejects oversized pushes (HTTP 400 killed group 0
    # of run 51754837992 at 1421 lines), so every request stays
    # bounded by construction -- but by bytes and a larger value
    # bound, not 100 values: sequential 100-value chunks drained
    # at ~100 lines/s and one ship broke the 60s cadence on any
    # backlog. Chunks send with bounded concurrency under a total
    # deadline (same interface/reject as #361); state commits only
    # on full success, so a failed ship re-sends (duplicates over
    # loss) and the bounded delta keeps the retry drainable.
    if deadline_s is None:
        try:
            deadline_s = float(os.environ.get(
                "MUTMUT_GRAFANA_PUSH_TIMEOUT_S", "40"))
        except ValueError:
            raise SystemExit(
                "REJECT mutmut-grafana-env-invalid "
                "env=MUTMUT_GRAFANA_PUSH_TIMEOUT_S")
    chunks = []
    for s in streams:
        chunk, size = [], 256
        for ts, line in s["values"]:
            line = line[:4000]
            cost = len(json.dumps(line, ensure_ascii=False)
                       .encode()) + 40
            if chunk and (len(chunk) >= PUSH_MAX_VALUES
                          or size + cost > PUSH_MAX_BYTES):
                chunks.append({"stream": s["stream"], "values": chunk})
                chunk, size = [], 256
            chunk.append([ts, line])
            size += cost
        if chunk:
            chunks.append({"stream": s["stream"], "values": chunk})
    if not chunks:
        return 0
    start = time.monotonic()
    pool = concurrent.futures.ThreadPoolExecutor(
        max_workers=min(PUSH_WORKERS, len(chunks)))
    futures = [pool.submit(_push_chunk, chunk, token,
                           min(30, max(1, deadline_s)))
               for chunk in chunks]
    done, pending = concurrent.futures.wait(
        futures, timeout=max(0, deadline_s - (time.monotonic() - start)))
    if pending:
        pool.shutdown(wait=False, cancel_futures=True)
        raise SystemExit(
            "REJECT mutmut-grafana-push-timeout "
            f"chunks_sent={len(done) - sum(1 for f in done if f.exception())}"
            f"/{len(chunks)} deadline_s={deadline_s}")
    pool.shutdown(wait=True)
    for future in futures:
        if future.exception() is not None:
            raise future.exception()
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
    with _open(req, "query") as r:
        try:
            data = json.load(r)
        except ValueError:
            raise SystemExit(
                "REJECT mutmut-grafana-query-invalid-response")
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
                    # #286: named reject, never a traceback
                    raise SystemExit(str(e) if str(e).startswith(
                        "REJECT") else
                        f"REJECT mutmut-grafana-ensure {e}")
                time.sleep(15)
        print(f"GRAFANA-LINK folder={ATTEMPT} dashboard={out} "
              f"runners={runners} sources={2*runners}")
        # marker + API read-back proof for EVERY runner surface
        # before any shard launches (#286: runner-0 only left the
        # other runners' streams unproven)
        markers = []
        for g in range(runners):
            markers += streams_for(run, g, [],
                                   [f"grafana-link run={run}"], {})
        push_streams(markers, os.environ.get("LOKI_WRITE_TOKEN", ""))
        for _ in range(7):
            counts = [query_count(run, g, "all", f"runner-{g}-surface",
                                  os.environ.get("LOKI_READ_TOKEN", ""))
                      for g in range(runners)]
            if all(counts):
                for g, n in enumerate(counts):
                    print(f"GRAFANA-PROVE run={run} lines={n} "
                          f"selector={selector(run,g,'all',f'runner-{g}-surface')}")
                return 0
            time.sleep(5)
        raise SystemExit("REJECT mutmut-grafana-prove readback-missing")
    if cmd == "ship":
        group = _env_int("GROUP")
        shards = _env_shards()
        # #239: base env-overridable so fixtures ship from an isolated
        # temp dir and never truncate live /tmp/s<shard>/out outputs
        base = os.environ.get("MUTMUT_GRAFANA_TMP", "/tmp")
        surface_path = os.path.join(base, "progress.md")
        surface_state = os.path.join(base, "grafana-surface.state")
        surface, digest = surface_peek(surface_path, surface_state)
        # #374: bounded delta per shard per ship; the committed
        # offset is exactly the shipped prefix, remainder next
        # cycle, so a backlog drains over cycles at cadence instead
        # of stretching one ship past it
        peeks = {s: tail_peek(os.path.join(base, f"s{s}", "out"),
                              os.path.join(base,
                                           f"grafana-deep-{s}.state"),
                              max_bytes=SHIP_DELTA_MAX_BYTES)
                 for s in shards}
        deep = {s: lines for s, (lines, _off) in peeks.items()}
        n = push_streams(streams_for(run, group, shards, surface, deep),
                         os.environ.get("LOKI_WRITE_TOKEN", ""))
        # #286: commit tail/surface state only after push succeeds;
        # a failed ship re-sends (duplicates over silent loss)
        surface_commit(surface_state, surface_path, digest)
        backlog = 0
        for s, (_lines, offset) in peeks.items():
            path = os.path.join(base, f"s{s}", "out")
            tail_commit(os.path.join(base, f"grafana-deep-{s}.state"),
                        path, offset)
            if offset is not None:
                try:
                    backlog += max(0, os.path.getsize(path) - offset)
                except OSError:
                    pass
        print(f"GRAFANA-SHIP group={group} lines={n} "
              f"backlog_bytes={backlog}")
        return 0
    if cmd == "prove":
        group = _env_int("GROUP")
        shards = _env_shards()
        total = query_count(run, group, "all", f"runner-{group}-surface",
                            os.environ.get("LOKI_READ_TOKEN", ""))
        # #286: per-shard deep proof; an aggregate sum masked a
        # shard whose deep stream never landed
        per_shard = {s: query_count(run, group, s,
                                    f"runner-{group}-deep",
                                    os.environ.get("LOKI_READ_TOKEN", ""))
                     for s in shards}
        deep = sum(per_shard.values())
        print(f"GRAFANA-PROVE group={group} surface={total} deep={deep} "
              f"shards={','.join(f'{s}:{per_shard[s]}' for s in shards)}")
        if not total:
            raise SystemExit("REJECT mutmut-grafana-prove empty-stream")
        for s in shards:
            if not per_shard[s]:
                raise SystemExit("REJECT mutmut-grafana-prove "
                                 f"empty-stream shard={s}")
        return 0
    raise SystemExit("REJECT mutmut-grafana-unknown-command")

if __name__ == "__main__":
    sys.exit(main(sys.argv))
