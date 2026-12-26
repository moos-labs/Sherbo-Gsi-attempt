#!/usr/bin/env python3
"""#163 Grafana auto-link for parallel mutmut: realtime Loki streams
per runner/shard/source. Surface = progress/util/checkpoint lines;
deep = each shard's raw mutmut output tail, shipped incrementally.
Folder/dashboard ensured via clean/log_agent.ensure_attempt_folder.
Query proof via Loki API with exact label selector."""
import base64, hashlib, json, os, sys, time, urllib.error
import urllib.parse, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "clean"))
import log_agent

ATTEMPT = "mutmut-parallel"

# #362 silence watchdog: surface-stream silence over the threshold
# during an in_progress mutmut run alarms by name at once, repeats
# on a bounded cadence, and recovery names the blind interval.
# Pull-based watching with no threshold let run 51863358813 sit
# blind (surface ages 571.1/487.3/315.2/268.0s) until the 30m audit.
SILENCE_THRESHOLD_S = 120
WATCHDOG_REPEAT_S = 60

def watchdog_verdict(run, status, now, last_seen, state=None,
                     threshold=SILENCE_THRESHOLD_S,
                     repeat=WATCHDOG_REPEAT_S):
    """Pure verdict over fixture/stubbed stream timestamps.

    last_seen: {group: epoch seconds of newest surface line, or
    None when the group has no surface line in the query window}.
    state: prior per-group alarm state (JSON-able, str keys).
    Returns (lines, new_state, alarming). Alarm lines are named
    WATCHDOG-ALARM mutmut-surface-silence with run/group/age;
    repeats are suppressed inside `repeat` seconds (alarming stays
    True so the caller still exits non-zero); recovery lines name
    the blind interval. Non-in_progress runs never alarm."""
    state = dict(state or {})
    lines, alarming = [], False
    for group in sorted(last_seen, key=lambda g: int(g)):
        key, seen = str(group), last_seen[group]
        age = None if seen is None else now - seen
        silent = (status == "in_progress"
                  and (age is None or age > threshold))
        prev = state.get(key)
        if silent:
            alarming = True
            if prev and now - prev["last_alarm_at"] < repeat:
                continue
            count = prev["alarms"] + 1 if prev else 1
            blind_since = prev["blind_since"] if prev else (
                seen if seen is not None else now)
            state[key] = {"alarms": count, "last_alarm_at": now,
                          "blind_since": blind_since}
            age_text = "unknown" if age is None else f"{age:.1f}"
            lines.append(
                f"WATCHDOG-ALARM mutmut-surface-silence run={run} "
                f"group={group} stream_age_s={age_text} "
                f"threshold_s={threshold:g} status=in_progress "
                f"alarm={count}")
        elif prev:
            del state[key]
            reason = ("terminal" if status != "in_progress"
                      else "stream-advanced")
            blind = (seen if seen is not None
                     and seen > prev["blind_since"] else now)
            lines.append(
                f"WATCHDOG-RECOVERED mutmut-surface-silence run={run} "
                f"group={group} reason={reason} "
                f"blind_interval_s={blind - prev['blind_since']:.1f} "
                f"alarms={prev['alarms']}")
    return lines, state, alarming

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
            # #286: no per-cycle cap; push_streams chunks requests,
            # capping here dropped lines the tail state had passed
            out.append(stream(f"runner-{group}-deep", shard, lines))
    return out

def tail_peek(path, state_path):
    """New lines since last committed ship WITHOUT advancing state
    (#286: state commits only after the push succeeds, so a failed
    ship re-sends instead of losing lines). CR progress lines split;
    a shrunk file (new run) restarts from 0. Returns (lines, offset);
    offset None means nothing to commit (missing file)."""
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
        data = fh.read()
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

def _open(req, what):
    """#286: network/HTTP failures reject by name, never traceback
    (real urllib raises HTTPError for non-2xx, it does not return
    a response object with that status)."""
    try:
        return urllib.request.urlopen(req, timeout=30)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"REJECT mutmut-grafana-{what} http={e.code}")
    except (urllib.error.URLError, OSError) as e:
        raise SystemExit(
            f"REJECT mutmut-grafana-network detail={type(e).__name__}")

def push_streams(streams, token):
    if not streams:
        return 0
    if not token:
        raise SystemExit("REJECT mutmut-grafana-token-missing")
    for s in streams:
        for _, line in s["values"]:
            try:
                log_agent.guard(line, token)
            except RuntimeError as e:
                raise SystemExit(str(e))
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
        with _open(req, "push") as r:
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
    with _open(req, "query") as r:
        try:
            data = json.load(r)
        except ValueError:
            raise SystemExit(
                "REJECT mutmut-grafana-query-invalid-response")
    return sum(len(s.get("values", []))
               for s in data.get("data", {}).get("result", []))

def query_latest(run, group, token, minutes=60):
    """#362: epoch seconds of the newest surface line for a group,
    or None when the window holds none (watchdog silence input)."""
    if not token:
        raise SystemExit("REJECT mutmut-grafana-read-token-missing")
    end = time.time_ns(); start = end - minutes * 60 * 10**9
    q = urllib.parse.urlencode({
        "query": selector(run, group, "all", f"runner-{group}-surface"),
        "start": start, "end": end, "limit": 1, "direction": "backward"})
    req = urllib.request.Request(
        log_agent.GRAFANA_HOME["query_url"] + "?" + q,
        headers={"Authorization": _auth(token)})
    with _open(req, "query") as r:
        try:
            data = json.load(r)
        except ValueError:
            raise SystemExit(
                "REJECT mutmut-grafana-query-invalid-response")
    stamps = [int(v[0]) for s in data.get("data", {}).get("result", [])
              for v in s.get("values", [])]
    return max(stamps) / 10**9 if stamps else None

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
        peeks = {s: tail_peek(os.path.join(base, f"s{s}", "out"),
                              os.path.join(base,
                                           f"grafana-deep-{s}.state"))
                 for s in shards}
        deep = {s: lines for s, (lines, _off) in peeks.items()}
        n = push_streams(streams_for(run, group, shards, surface, deep),
                         os.environ.get("LOKI_WRITE_TOKEN", ""))
        # #286: commit tail/surface state only after push succeeds;
        # a failed ship re-sends (duplicates over silent loss)
        surface_commit(surface_state, surface_path, digest)
        for s, (_lines, offset) in peeks.items():
            tail_commit(os.path.join(base, f"grafana-deep-{s}.state"),
                        os.path.join(base, f"s{s}", "out"), offset)
        print(f"GRAFANA-SHIP group={group} lines={n}")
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
    if cmd == "watchdog":
        # #362: one poll; the watch cron/hook calls this at most
        # every 60s and relays WATCHDOG-ALARM/WATCHDOG-RECOVERED
        # lines to the GSI chat at once (docs/live-log-watch.md).
        # Exit 2 while any group is silent over threshold, even
        # when the repeat line is cadence-suppressed.
        status = os.environ.get("WATCHDOG_STATUS", "")
        if not status:
            raise SystemExit("REJECT mutmut-grafana-env-missing "
                             "env=WATCHDOG_STATUS")
        if status not in ("queued", "in_progress", "completed",
                          "failure", "cancelled", "timed_out",
                          "action_required", "neutral", "skipped",
                          "stale", "startup_failure"):
            raise SystemExit("REJECT mutmut-grafana-env-invalid "
                             "env=WATCHDOG_STATUS")
        runners = _env_int("RUNNERS")
        run_id = os.environ.get("WATCHDOG_RUN") or run
        raw_now = os.environ.get("WATCHDOG_NOW", "")
        try:
            now = float(raw_now) if raw_now else time.time()
        except ValueError:
            raise SystemExit("REJECT mutmut-grafana-env-invalid "
                             "env=WATCHDOG_NOW")
        state_path = os.environ.get(
            "WATCHDOG_STATE", "/tmp/mutmut-watchdog-state.json")
        try:
            state = json.load(open(state_path))
        except Exception:
            state = {}
        if state.get("_run") != run_id:
            state = {"_run": run_id}
        last_seen = {g: query_latest(
            run_id, g, os.environ.get("LOKI_READ_TOKEN", ""))
            for g in range(runners)}
        groups = {k: v for k, v in state.items() if k != "_run"}
        lines, groups, alarming = watchdog_verdict(
            run_id, status, now, last_seen, groups)
        json.dump({"_run": run_id, **groups}, open(state_path, "w"))
        for line in lines:
            print(line)
        if not lines and alarming:
            print(f"WATCHDOG-ALARM-SUPPRESSED run={run_id} "
                  f"repeat_s={WATCHDOG_REPEAT_S:g}")
        elif not lines:
            print(f"WATCHDOG-OK run={run_id} groups={runners} "
                  f"threshold_s={SILENCE_THRESHOLD_S:g} "
                  f"status={status}")
        return 2 if alarming else 0
    raise SystemExit("REJECT mutmut-grafana-unknown-command")

if __name__ == "__main__":
    sys.exit(main(sys.argv))
