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

# #374 shipper bounds live at their use sites: per-shard deep
# delta budget (MUTMUT_GRAFANA_DEEP_BUDGET_BYTES), packed request
# value/byte bounds, bounded push concurrency and a total push
# deadline, so one ship drains inside the 60s cadence.
# #363 named silence/heartbeat verdict, clean-audit equivalent:
# ship/PATCH cadence is 60s, so silence past two cadences is stale
# by name. A blocked watch loop (slow checkpoint, run 51863358813
# ages to 571.1s) cannot speak while blocked; the first ship after
# it judges the gap and names the blind interval truthfully.
HEARTBEAT_CADENCE_S = 60
HEARTBEAT_STALE_BOUND_S = 2 * HEARTBEAT_CADENCE_S

def _iso(ts):
    return time.strftime("%FT%TZ", time.gmtime(ts))

def heartbeat_verdict(group, now, last):
    """One named verdict per group per ship cycle. last=None is
    the first cycle (start, no silence to judge); age over the
    bound is mutmut-heartbeat-stale with group, age and the exact
    blind interval; healthy cadence is verdict=ok, never stale."""
    if last is None:
        return (f"heartbeat group={group} "
                f"verdict=mutmut-heartbeat-start age_s=0 "
                f"bound_s={HEARTBEAT_STALE_BOUND_S} ts={_iso(now)}")
    age = int(now - last)
    if now - last > HEARTBEAT_STALE_BOUND_S:
        return (f"heartbeat group={group} "
                f"verdict=mutmut-heartbeat-stale age_s={age} "
                f"bound_s={HEARTBEAT_STALE_BOUND_S} "
                f"blind_from={_iso(last)} blind_to={_iso(now)} "
                f"ts={_iso(now)}")
    return (f"heartbeat group={group} verdict=ok age_s={age} "
            f"bound_s={HEARTBEAT_STALE_BOUND_S} ts={_iso(now)}")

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
    # stricter (a cross-line fragment only over-rejects).
    try:
        log_agent.guard("\n".join(line for s in streams
                                  for _, line in s["values"]), token)
    except RuntimeError as e:
        raise SystemExit(str(e))
    # Loki rejects oversized pushes (HTTP 400 killed group 0 of
    # run 51754837992 at 1421 lines): pack multiple streams into
    # requests bounded by named value/byte limits (#374: 1000
    # values / 512KiB per request, not 100 values sequential at
    # ~100 lines/s), each line capped, surface stream first
    chunks = []
    cur, cur_values, cur_bytes = [], 0, 0
    for s in streams:
        for ts, line in s["values"]:
            value = [ts, line[:4000]]
            vbytes = len(json.dumps(value[1], ensure_ascii=False)
                         .encode()) + 40
            if cur and (cur_values >= 1000 or
                        cur_bytes + vbytes > 524288):
                chunks.append({"streams": cur})
                cur, cur_values, cur_bytes = [], 0, 0
            if cur and cur[-1]["stream"] is s["stream"]:
                cur[-1]["values"].append(value)
            else:
                cur.append({"stream": s["stream"],
                            "values": [value]})
            cur_values += 1
            cur_bytes += vbytes
    if cur:
        chunks.append({"streams": cur})
    # #361: total push deadline, not only per-request timeout:
    # a huge deep backlog must not stretch one ship past the
    # shipper cadence. Surface chunk ships first (streams_for
    # order), state commits only on full success, so a deadline
    # reject queues a retry that re-sends (duplicates over loss).
    if deadline_s is None:
        try:
            deadline_s = float(os.environ.get(
                "MUTMUT_GRAFANA_PUSH_TIMEOUT_S", "40"))
            if not (0 < deadline_s < float("inf")):
                raise ValueError("non-finite deadline")
        except ValueError:
            raise SystemExit(
                "REJECT mutmut-grafana-env-invalid "
                "env=MUTMUT_GRAFANA_PUSH_TIMEOUT_S")
    push_start = time.monotonic()
    def _send(chunk):
        body = json.dumps(chunk).encode()
        req = urllib.request.Request(
            log_agent.GRAFANA_HOME["push_url"], data=body,
            method="POST",
            headers={"Authorization": _auth(token),
                     "Content-Type": "application/json"})
        # #374: every request bounded by the remaining deadline,
        # first chunk included, so a slow Loki cannot stretch
        # the ship past cadence; expiry rejects by name
        remaining = deadline_s - (time.monotonic() - push_start)
        try:
            resp = _open(req, "push",
                         timeout=max(0.1, min(30, remaining)))
        except SystemExit:
            if time.monotonic() - push_start >= deadline_s:
                raise SystemExit(
                    "REJECT mutmut-grafana-push-timeout "
                    f"chunks_sent=?/{len(chunks)} "
                    f"deadline_s={deadline_s}")
            raise
        with resp as r:
            if r.status not in (200, 204):
                raise SystemExit(
                    f"REJECT mutmut-grafana-push http={r.status}")
    # surface chunk first/whole, then bounded-concurrency deep
    # chunks (#374): named concurrency, first failure rejects by
    # name with no state commit, deadline bounds the whole ship
    try:
        concurrency = int(os.environ.get(
            "MUTMUT_GRAFANA_PUSH_CONCURRENCY", "4"))
    except ValueError:
        raise SystemExit(
            "REJECT mutmut-grafana-env-invalid "
            "env=MUTMUT_GRAFANA_PUSH_CONCURRENCY")
    if chunks:
        _send(chunks[0])
    if len(chunks) > 1:
        if time.monotonic() - push_start > deadline_s:
            raise SystemExit(
                "REJECT mutmut-grafana-push-timeout "
                f"chunks_sent=1/{len(chunks)} "
                f"deadline_s={deadline_s}")
        import concurrent.futures
        pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=max(1, concurrency))
        try:
            futures = [pool.submit(_send, c) for c in chunks[1:]]
            remaining = deadline_s - (
                time.monotonic() - push_start)
            _done, pending = concurrent.futures.wait(
                futures, timeout=max(0.0, remaining))
            if pending:
                raise SystemExit(
                    "REJECT mutmut-grafana-push-timeout "
                    f"chunks_sent=?/{len(chunks)} "
                    f"deadline_s={deadline_s}")
            for fut in futures:
                fut.result()
        finally:
            pool.shutdown(wait=False)
    return sum(len(s["values"]) for s in streams)

def _query_values(run, group, shard, source, token, minutes,
                  limit, direction):
    if not token:
        raise SystemExit("REJECT mutmut-grafana-read-token-missing")
    end = time.time_ns(); start = end - minutes * 60 * 10**9
    q = urllib.parse.urlencode({
        "query": selector(run, group, shard, source),
        "start": start, "end": end, "limit": limit,
        "direction": direction})
    req = urllib.request.Request(
        log_agent.GRAFANA_HOME["query_url"] + "?" + q,
        headers={"Authorization": _auth(token)})
    with _open(req, "query") as r:
        try:
            data = json.load(r)
        except ValueError:
            raise SystemExit(
                "REJECT mutmut-grafana-query-invalid-response")
    return [v for stream in data.get("data", {}).get("result", [])
            for v in stream.get("values", [])]

def query_count(run, group, shard, source, token, minutes=24 * 60):
    # window covers run start, not just the last 30m (#286):
    # prove runs at the end of a job allowed 350m, so a shard
    # quiet since early in the run read as false empty-stream;
    # selector pins the exact run, so 24h cannot borrow lines
    # from another run, and limit=5 bounds the response
    return len(_query_values(run, group, shard, source, token,
                             minutes, 5, "backward"))

def heartbeat_max_gap_s(run, group, token, minutes=400):
    """#361 clean-audit heartbeat-gap equivalent for mutmut: max
    gap between heartbeat surface lines in Loki, by arrival ts.
    Silence past the bound is a named verdict, never a quiet age."""
    values = _query_values(run, group, "all",
                           f"runner-{group}-surface", token,
                           minutes, 10000, "forward")
    ts = sorted(int(v[0]) / 1e9 for v in values
                if v[1].startswith("heartbeat"))
    if len(ts) < 2:
        return 0.0, len(ts)
    return max(b - a for a, b in zip(ts, ts[1:])), len(ts)

def watchdog_verdict(now_s, latest_by_group, status,
                     bound_s=120, state=None):
    """#362 watchdog alarm: surface-stream silence over bound_s
    for any group while the run is in_progress raises an
    immediate named alarm (run/group/age), repeats on each
    watchdog pass until streams advance or the run is terminal,
    and recovery announces the blind interval by name. Pure
    verdict over fixture timestamps; CLI supplies live ages.
    Returns (lines, alarming, new_state)."""
    state = dict(state or {})
    lines = []
    if status != "in_progress":
        return lines, False, {}
    alarming = False
    for group in sorted(latest_by_group, key=lambda g: int(g)):
        latest = latest_by_group[group]
        age = now_s - latest if latest else bound_s + 1
        key = str(group)
        if age > bound_s:
            alarming = True
            state.setdefault(key, latest or now_s - age)
            lines.append(
                f"WATCHDOG-ALARM mutmut-surface-silence "
                f"group={group} age_s={age:.0f} "
                f"bound_s={bound_s} verdict=mutmut-heartbeat-stale")
        elif key in state:
            start = state.pop(key)
            lines.append(
                f"WATCHDOG-RECOVERY group={group} "
                f"blind_interval_s={now_s - start:.0f} "
                f"age_s={age:.0f} verdict=recovered")
    return lines, alarming, state

def surface_latest_ts(run, group, token, minutes=400):
    values = _query_values(run, group, "all",
                           f"runner-{group}-surface", token,
                           minutes, 1, "backward")
    ts = [int(v[0]) / 1e9 for v in values]
    return max(ts) if ts else 0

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
    cmd = argv[1] if len(argv) > 1 else None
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
        try:
            deep_budget = int(os.environ.get(
                "MUTMUT_GRAFANA_DEEP_BUDGET_BYTES", "262144"))
        except ValueError:
            raise SystemExit(
                "REJECT mutmut-grafana-env-invalid "
                "env=MUTMUT_GRAFANA_DEEP_BUDGET_BYTES")
        peeks = {s: tail_peek(os.path.join(base, f"s{s}", "out"),
                              os.path.join(base,
                                           f"grafana-deep-{s}.state"),
                              max_bytes=deep_budget)
                 for s in shards}
        deep = {s: lines for s, (lines, _off) in peeks.items()}
        # #363: named heartbeat verdict every cycle, even with zero
        # new mutant/deep lines and an unchanged progress file, so
        # silence is judged by name instead of looking like a
        # healthy quiet phase. Age is measured from the last
        # COMMITTED ship; a blocked loop or failed push therefore
        # grows the age and the next ship names the blind interval.
        # #361 counts ride the same line (silence detectable).
        hb_state = os.path.join(base, "grafana-heartbeat.state")
        try:
            last_hb = float(json.load(open(hb_state))["last_ts"])
        except Exception:
            last_hb = None
        now = time.time()
        verdict = heartbeat_verdict(group, now, last_hb) + (
            f" deep_lines={sum(len(v) for v in deep.values())}"
            f" surface_lines={len(surface)}")
        surface = surface + [verdict]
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
        # #363: heartbeat state + live-comment status commit only
        # after the push lands; heartbeat.status is what
        # progress_body/terminal comment reflect, stdout is the
        # run record
        json.dump({"last_ts": time.time()}, open(hb_state, "w"))
        with open(os.path.join(base, "heartbeat.status"), "w") as fh:
            fh.write(verdict + "\n")
        print(verdict)
        print(f"GRAFANA-SHIP group={group} lines={n} "
              f"backlog_bytes={backlog}")
        return 0
    if cmd == "prove":
        group = _env_int("GROUP")
        shards = _env_shards()
        read_token = os.environ.get("LOKI_READ_TOKEN", "")
        total = query_count(run, group, "all", f"runner-{group}-surface",
                            read_token)
        # #286: per-shard deep proof; an aggregate sum masked a
        # shard whose deep stream never landed
        per_shard = {s: query_count(run, group, s,
                                    f"runner-{group}-deep", read_token)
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
        hb_gap, hb_count = heartbeat_max_gap_s(
            run, group, read_token)
        hb_verdict = ("mutmut-heartbeat-stale" if hb_gap > 300 else "pass")
        print(f"HEARTBEAT-VERDICT group={group} "
              f"hb_max_gap_s={hb_gap:.0f} heartbeats={hb_count} "
              f"bound_s=300 verdict={hb_verdict}")
        if hb_gap > 300:
            raise SystemExit(
                "REJECT mutmut-grafana-heartbeat-gap "
                f"hb_max_gap_s={hb_gap:.0f} bound_s=300")
        return 0
    if cmd == "watchdog":
        # #362: run every minute by the watch mechanism while a
        # mutmut run is in_progress; alarm lines relay to the
        # GSI chat immediately, exit 2 while alarming so the
        # caller repeats/escalates on its bounded cadence
        runners = _env_int("RUNNERS")
        status = os.environ.get("RUN_STATUS", "")
        if status not in ("in_progress", "completed"):
            raise SystemExit(
                "REJECT mutmut-watchdog-env-invalid env=RUN_STATUS")
        state_path = os.environ.get(
            "WATCHDOG_STATE", "/tmp/mutmut-watchdog.state")
        try:
            state = json.load(open(state_path))
        except Exception:
            state = {}
        latest = {g: surface_latest_ts(
            run, g, os.environ.get("LOKI_READ_TOKEN", ""))
            for g in range(runners)} if status == "in_progress" \
            else {}
        lines, alarming, state = watchdog_verdict(
            time.time(), latest, status, state=state)
        for line in lines:
            print(f"{line} run={run}")
        json.dump(state, open(state_path, "w"))
        if not lines:
            print(f"WATCHDOG-OK run={run} status={status} "
                  f"bound_s=120")
        return 2 if alarming else 0
    raise SystemExit("REJECT mutmut-grafana-unknown-command")

if __name__ == "__main__":
    sys.exit(main(sys.argv))
