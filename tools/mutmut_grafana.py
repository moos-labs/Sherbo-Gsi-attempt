#!/usr/bin/env python3
"""#163 Grafana auto-link for parallel mutmut: realtime Loki streams
per runner/shard/source. Surface = progress/util/checkpoint lines;
deep = each shard's raw mutmut output tail, shipped incrementally.
Folder/dashboard ensured via clean/log_agent.ensure_attempt_folder.
Query proof via Loki API with exact label selector."""
import base64, concurrent.futures, hashlib, json, os, shutil, sqlite3, sys, time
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

# #409 diagnostic heartbeat: one bounded key=value diag line per
# ship cycle (per-shard progress/age/rate/ETA/worker, cpu/RAM/
# swap/load, our + top-other processes, shipper backlog/push,
# checkpoint, disk/tmp/cache, elapsed), because the thin
# heartbeat verdict masked a stalled/dead shard behind
# verdict=ok. Sampling is deadline-bounded inside every
# sampler (cache busy-timeout/query abort, per-entry proc
# scan, between-section system reads, per-shard backlog,
# per-directory/file tmp walk), a launched marker inside
# the launch grace is starting rather than a false
# dead-worker, every sampler failure is a named unavailable
# field with a sampler-unavailable verdict, and sampling
# never blocks or fails the ship. heartbeat_diag_line is
# the deterministic formatting/aggregation core (FTLC-first
# preflight experiment 4: C++ counterpart byte-identical
# over the fixture cases).
DIAG_BUDGET_MS = 4000
DIAG_STALL_S = 180
DIAG_LAUNCH_GRACE_S = 90
DIAG_TMP_ENTRY_CAP = 20000
DIAG_BACKLOG_SCAN_BYTES = 262144
DIAG_LINE_MAX = 3500

def _diag_reason(sample, key, default="missing"):
    return sample.get("unavailable", {}).get(key, default)

def _diag_unavail(sample, key, default="missing"):
    return "unavailable:" + _diag_reason(sample, key, default)

def _diag_field(sample, key, fmt="{:d}", reason_key=None,
                default="missing"):
    value = sample.get(key)
    if value is None:
        return _diag_unavail(sample, reason_key or key, default)
    return fmt.format(value)

def _diag_shard_token(sample, shard):
    sid = shard["shard"]
    age = shard.get("progress_age_s")
    age_text = (str(age) if age is not None else
                _diag_unavail(sample, f"shard{sid}-age",
                              "out-missing"))
    worker = shard.get("worker", "unavailable:worker-missing")
    if worker == "alive":
        wage = shard.get("worker_age_s")
        worker = (f"alive:{shard.get('worker_pid')}:"
                  + (str(wage) if wage is not None
                     else "unavailable:proc-stat"))
    tail = (f"worker={worker},state={shard.get('state', 'ok')}")
    if shard.get("done") is None:
        reason = _diag_reason(sample, f"shard{sid}-counts")
        return (f"{sid}:counts=unavailable:{reason},"
                f"age_s={age_text},"
                f"rate_min=unavailable:{reason},"
                f"eta_s=unavailable:{reason},{tail}")
    prev_done = shard.get("prev_done")
    prev_ts = sample.get("prev_ts")
    if prev_done is None or prev_ts is None \
            or sample["ts"] - prev_ts <= 0:
        rate_text = eta_text = "unavailable:sampling"
    elif shard["done"] < prev_done:
        rate_text = eta_text = "unavailable:reset"
    else:
        rate = (shard["done"] - prev_done) * 60.0 \
            / (sample["ts"] - prev_ts)
        rate_text = f"{rate:.1f}"
        if shard["total"] <= shard["done"]:
            eta_text = "0"
        elif rate == 0:
            eta_text = "unavailable:zero-rate"
        else:
            # #477: non-owned mutants are pre-marked
            # skipped after enumeration, so untested is
            # owned-unmeasured only and total is the
            # enhanced-done owned denominator; ETA is
            # untested/rate exact, never scaled by the
            # skipped count (proof 52402077344 inflated
            # denominator, false shard-stalled verdict).
            # Dead-shard remainder likewise exact, no phantom.
            remaining = shard["untested"]
            eta_text = str(int(round(remaining / rate * 60)))
    return (f"{sid}:{shard['done']}/{shard['total']},"
            f"k={shard['killed']},surv={shard['survived']},"
            f"sus={shard['suspicious']},to={shard['timeout']},"
            f"skip={shard['skipped']},un={shard['untested']},"
            f"age_s={age_text},rate_min={rate_text},"
            f"eta_s={eta_text},{tail}")

def _diag_cpu_text(sample):
    cpu = sample.get("cpu")
    if cpu is None:
        return _diag_unavail(sample, "cpu")
    prev = sample.get("cpu_prev")
    if prev is None:
        return "unavailable:sampling"
    parts = []
    for name in sorted(cpu, key=lambda n: int(n[3:]))[:32]:
        cur, old = cpu[name], prev.get(name)
        if old is None or cur[0] - old[0] < 0:
            parts.append(f"{name}:unavailable:cpu-delta-invalid")
        elif cur[0] - old[0] == 0:
            parts.append(f"{name}:unavailable:sampling")
        else:
            pct = min(100.0, max(0.0, 100.0 * (
                1 - (cur[1] - old[1]) / (cur[0] - old[0]))))
            parts.append(f"{name}:{pct:.0f}")
    return ",".join(parts) or "unavailable:cpu-empty"

def _diag_proc_cpu(sample, proc):
    prev_ts = sample.get("prev_ts")
    if prev_ts is None or sample["ts"] - prev_ts <= 0:
        return None
    clk = sample.get("clk_tck", 100)
    btime, start_ticks = sample.get("btime"), \
        proc.get("start_ticks")
    started = (btime + start_ticks / clk
               if btime is not None
               and start_ticks is not None else None)
    if started is not None and started >= prev_ts:
        # spawned inside the interval (pytest children churn
        # every mutant): every tick accrued since prev_ts,
        # and any prev_ticks belongs to a dead pid
        # incarnation. Without this one churned child
        # poisoned our_cpu_pct to unavailable:sampling in
        # 101/113 diag lines of smoke 51991224147.
        delta = proc["ticks"]
    elif proc.get("prev_ticks") is None \
            or proc["ticks"] < proc["prev_ticks"]:
        return None
    else:
        delta = proc["ticks"] - proc["prev_ticks"]
    return delta / clk / (sample["ts"] - prev_ts) * 100.0

def _diag_safe_name(name):
    cleaned = "".join(c if c.isalnum() or c in "_.-" else "_"
                      for c in str(name))
    return cleaned[:24] or "unknown"

def heartbeat_diag_line(sample):
    """Exact bounded diag schema; see test_heartbeat_diag_409_exact.
    Aggregation (rate/ETA, per-core CPU, our/top-other CPU) is
    computed here from sampled raw values so it is deterministic
    and counterpart-testable; unavailable values keep their
    schema position as unavailable:<reason>."""
    shards = sample.get("shards")
    if shards is None:
        shards_text = _diag_unavail(sample, "shards")
        shard_list = []
    else:
        shard_list = shards
        shards_text = ";".join(
            _diag_shard_token(sample, s)
            for s in shard_list) or "none"
    dead = [str(s["shard"]) for s in shard_list if s.get("state") == "dead-worker"]
    zero = [str(s["shard"]) for s in shard_list if s.get("state") == "stalled" and s.get("done") == 0 and s.get("total") == 0]  # #444 zero-progress
    stalled = [str(s["shard"]) for s in shard_list if s.get("state") == "stalled" and str(s["shard"]) not in zero]
    verdict_parts = (
        (["memory-pressure"] if _diag_pressure(sample) else [])
        + ([f"shard-dead-worker:{','.join(dead)}"] if dead else [])
        + ([f"shard-zero-progress:{','.join(zero)}"] if zero else [])
        + ([f"shard-stalled:{','.join(stalled)}"] if stalled else [])
        + ([f"sampler-unavailable:"
            f"{','.join(sample.get('sampler_failures', []))}"]
           if sample.get("sampler_failures") else []))
    verdict = ",".join(verdict_parts) or "ok"
    ram_used = sample.get("ram_used_bytes")
    ram_total = sample.get("ram_total_bytes")
    if ram_used is None or ram_total is None:
        ram_text = [_diag_unavail(sample, "ram")] * 3
    elif ram_total == 0:
        ram_text = [str(ram_used), str(ram_total),
                    "unavailable:ram-total-zero"]
    else:
        ram_text = [str(ram_used), str(ram_total),
                    f"{100.0 * ram_used / ram_total:.0f}"]
    procs = sample.get("procs")
    if procs is None:
        our = [_diag_unavail(sample, "procs")] * 4
        top_text = _diag_unavail(sample, "procs")
    else:
        ours = [p for p in procs if p.get("ours")]
        others = [p for p in procs if not p.get("ours")]
        our_cpus = [_diag_proc_cpu(sample, p) for p in ours]
        if not ours:
            our_cpu = "0.0"
        elif any(c is None for c in our_cpus):
            our_cpu = "unavailable:sampling"
        else:
            our_cpu = f"{sum(our_cpus):.1f}"
        states = {s: sum(1 for p in ours
                         if p.get("state") == s)
                  for s in "RSDZ"}
        our = [str(len(ours)), our_cpu,
               str(sum(p["rss_bytes"] for p in ours)),
               ",".join(f"{s}:{states[s]}" for s in "RSDZ")]
        ranked = sorted(
            others,
            key=lambda p: (
                -(_diag_proc_cpu(sample, p)
                  if _diag_proc_cpu(sample, p) is not None
                  else -1),
                -p["rss_bytes"],
                _diag_safe_name(p["name"])))[:3]
        top_text = ",".join(
            f"{_diag_safe_name(p['name'])}:"
            + (f"{_diag_proc_cpu(sample, p):.1f}"
               if _diag_proc_cpu(sample, p) is not None
               else "unavailable:sampling")
            + f":{p['rss_bytes']}" for p in ranked) or "none"
    line = (
        f"diag=heartbeat group={sample['group']} "
        f"ts={_iso(sample['ts'])} "
        f"elapsed_s={_diag_field(sample, 'elapsed_s')} "
        f"verdict={verdict} shards={shards_text} "
        f"cpu={_diag_cpu_text(sample)} "
        f"ram_used_bytes={ram_text[0]} "
        f"ram_total_bytes={ram_text[1]} ram_pct={ram_text[2]} "
        f"swap_used_bytes={_diag_field(sample, 'swap_used_bytes', reason_key='swap')} "
        f"swap_total_bytes={_diag_field(sample, 'swap_total_bytes', reason_key='swap')} "
        f"load1={_diag_field(sample, 'load1', '{:.2f}', 'load')} "
        f"load5={_diag_field(sample, 'load5', '{:.2f}', 'load')} "
        f"load15={_diag_field(sample, 'load15', '{:.2f}', 'load')} "
        f"our_count={our[0]} our_cpu_pct={our[1]} "
        f"our_rss_bytes={our[2]} our_states={our[3]} "
        f"top_other={top_text} "
        f"backlog_bytes={_diag_field(sample, 'backlog_bytes', reason_key='backlog')} "
        f"backlog_lines={_diag_field(sample, 'backlog_lines', '{}', 'backlog')} "
        f"last_push_ms={_diag_field(sample, 'last_push_ms', default='no-push-yet')} "
        f"push_fails={sample.get('push_fails', 0)} "
        f"checkpoint_state={sample.get('checkpoint_state', 'idle')} "
        f"checkpoint_age_s={_diag_field(sample, 'checkpoint_age_s', reason_key='checkpoint', default='no-checkpoint-yet')} "
        f"checkpoint_duration_s={_diag_field(sample, 'checkpoint_duration_s', reason_key='checkpoint', default='no-checkpoint-yet')} "
        f"disk_free_bytes={_diag_field(sample, 'disk_free_bytes', reason_key='disk')} "
        f"tmp_bytes={_diag_field(sample, 'tmp_bytes', '{}', 'tmp')} "
        f"cache_bytes={_diag_field(sample, 'cache_bytes', reason_key='cache')} "
        f"sampler_ms={_diag_field(sample, 'sampler_ms')}")
    if len(line) > DIAG_LINE_MAX:
        head, _sep, tail = line.partition(" top_other=")
        _top, _sep2, rest = tail.partition(" backlog_bytes=")
        line = (head + " top_other=unavailable:line-bound"
                + " backlog_bytes=" + rest)
    return line[:DIAG_LINE_MAX]

def _diag_read_json(path):
    try:
        value = json.load(open(path))
    except Exception:
        return {}
    return value if isinstance(value, dict) else {}

def _diag_write_json(path, value):
    try:
        json.dump(value, open(path, "w"))
    except Exception:
        pass

def _diag_shard_counts(path, deadline=None):
    """(counts dict, None) or (None, reason); read-only, with
    the busy timeout and the query itself bounded by the
    remaining diag deadline (progress-handler abort), so a
    locked or huge live cache names deadline instead of
    delaying the ship past MUTMUT_DIAG_BUDGET_MS."""
    if deadline is not None and time.monotonic() >= deadline:
        return None, "deadline"
    if not os.path.exists(path):
        return None, "cache-missing"
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            busy_ms = 250
            if deadline is not None:
                # round up: a busy wait that expires at the
                # deadline names deadline, not cache-unreadable
                busy_ms = max(0, min(250, int(
                    (deadline - time.monotonic()) * 1000) + 1))
                con.set_progress_handler(
                    lambda: 1 if time.monotonic() >= deadline
                    else 0, 100)
            con.execute(f"PRAGMA busy_timeout={busy_ms}")
            tables = [r[0] for r in con.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table'")
                if {"id", "status"} <= {r[1] for r in con.execute(
                    'PRAGMA table_info("%s")' % r[0])}]
            if not tables:
                return None, "cache-unreadable"
            rows = con.execute(
                'SELECT status, COUNT(*) FROM "%s" '
                "GROUP BY status" % tables[0]).fetchall()
        finally:
            con.close()
    except Exception:
        if deadline is not None \
                and time.monotonic() >= deadline:
            return None, "deadline"
        return None, "cache-unreadable"
    counts = {"killed": 0, "survived": 0, "suspicious": 0,
              "timeout": 0, "skipped": 0, "untested": 0}
    for status, n in rows:
        name = status or "untested"
        if name.startswith(("ok_", "bad_")):
            name = name.split("_", 1)[1]
        counts[name if name in counts else "untested"] += n
    counts["done"] = sum(counts[k] for k in
                         ("killed", "survived", "suspicious",
                          "timeout"))
    counts["total"] = counts["done"] + counts["untested"]
    return counts, None

def _diag_is_mutmut_parent(cmdline):
    """True only for the actual enhanced-engine parent/worker
    argv (#431): a python program token, then a mutmut_runner.py
    script token, then --enhanced as the next token. The forked
    per-mutant worker inherits the parent argv, so parent and
    worker both match; the bash wrapper script contains the
    same words but is not the worker, a foreign old-stack
    `mutmut run` or a runner/pytest child without --enhanced
    must not false-alive a dead shard (cubic P2, PR #415;
    smoke 51991224147 false dead-worker root)."""
    tokens = cmdline.split()
    if len(tokens) < 3 or not os.path.basename(
            tokens[0]).startswith("python"):
        return False
    return os.path.basename(tokens[1]) == "mutmut_runner.py" \
        and tokens[2] == "--enhanced"

def _diag_sample_procs(proc_root, base, shards, prev_procs,
                       deadline=None):
    """(procs, parents, btime, reason). parents maps shard to
    its mutmut parent proc; malformed/vanished entries skip.
    The deadline is checked per entry and aborts the whole
    sample by name: an incomplete parent map must never name
    a false dead-worker."""
    if not os.path.isdir(proc_root):
        return None, {}, None, "proc-missing"
    shard_dirs = {os.path.join(base, f"s{s}"): s for s in shards}
    procs, parents, btime = [], {}, None
    try:
        stat_lines = open(os.path.join(proc_root, "stat")).read()
    except OSError:
        stat_lines = ""
    for row in stat_lines.splitlines():
        if row.startswith("btime "):
            btime = int(row.split()[1])
    for entry in sorted(os.listdir(proc_root)):
        if deadline is not None \
                and time.monotonic() >= deadline:
            return None, {}, None, "deadline"
        if not entry.isdigit() or int(entry) == os.getpid():
            continue
        pdir = os.path.join(proc_root, entry)
        try:
            raw_stat = open(os.path.join(pdir, "stat")).read()
            name = raw_stat[raw_stat.index("(") + 1:
                            raw_stat.rindex(")")]
            parts = raw_stat[raw_stat.rindex(")") + 2:].split()
            state = parts[0]
            ticks = int(parts[11]) + int(parts[12])
            start_ticks = int(parts[19])
            rss_bytes = 0
            for row in open(os.path.join(pdir, "status")):
                if row.startswith("VmRSS:"):
                    rss_bytes = int(row.split()[1]) * 1024
            cmdline = open(os.path.join(pdir, "cmdline"),
                           "rb").read().decode(
                               "utf-8", "replace").replace(
                                   "\0", " ").strip()
            try:
                cwd = os.readlink(os.path.join(pdir, "cwd"))
            except OSError:
                cwd = ""
        except Exception:
            continue
        shard = next((s for d, s in shard_dirs.items()
                      if cwd == d or cwd.startswith(d + "/")),
                     None)
        ours = shard is not None or (
            "mutmut" in cmdline
            and "mutmut_grafana" not in cmdline)
        proc = {"pid": int(entry), "name": name, "state": state,
                "rss_bytes": rss_bytes, "ticks": ticks,
                "prev_ticks": prev_procs.get(entry),
                "ours": ours, "shard": shard,
                "start_ticks": start_ticks}
        procs.append(proc)
        if ours and shard is not None \
                and _diag_is_mutmut_parent(cmdline) \
                and shard not in parents:
            parents[shard] = proc
    return procs, parents, btime, None

def _diag_sample_system(proc_root, sample, deadline=None):
    """cpu/ram/swap/load into sample; each failure named.
    The deadline is checked between sections; fields not yet
    sampled name deadline instead of delaying the ship."""
    failures = sample["sampler_failures"]
    if deadline is not None and _diag_expired(
            sample, deadline, ["cpu", "ram", "swap", "load"]):
        return
    try:
        cpu = {}
        for row in open(os.path.join(proc_root, "stat")):
            parts = row.split()
            if parts and parts[0].startswith("cpu") \
                    and parts[0] != "cpu":
                values = list(map(int, parts[1:]))
                cpu[parts[0]] = [sum(values),
                                 values[3] + values[4]]
        if not cpu:
            raise ValueError("no cpu lines")
        sample["cpu"] = cpu
    except Exception:
        sample["unavailable"]["cpu"] = "proc-stat-missing"
        failures.append("cpu")
    if deadline is not None and _diag_expired(
            sample, deadline, ["ram", "swap", "load"]):
        return
    try:
        mem = {}
        for row in open(os.path.join(proc_root, "meminfo")):
            key, _sep, rest = row.partition(":")
            if rest.split():
                mem[key] = int(rest.split()[0]) * 1024
        sample["ram_total_bytes"] = mem["MemTotal"]
        sample["ram_used_bytes"] = (mem["MemTotal"]
                                    - mem["MemAvailable"])
        sample["swap_total_bytes"] = mem["SwapTotal"]
        sample["swap_used_bytes"] = (mem["SwapTotal"]
                                     - mem["SwapFree"])
    except Exception:
        sample["unavailable"]["ram"] = "meminfo-incomplete"
        sample["unavailable"]["swap"] = "meminfo-incomplete"
        failures.extend(["ram", "swap"])
    if deadline is not None and _diag_expired(
            sample, deadline, ["load"]):
        return
    try:
        load = open(os.path.join(proc_root, "loadavg")).read(
            ).split()
        sample["load1"] = float(load[0])
        sample["load5"] = float(load[1])
        sample["load15"] = float(load[2])
    except Exception:
        sample["unavailable"]["load"] = "loadavg-missing"
        failures.append("load")

def _diag_mark_unavailable(sample, reason, keys):
    for key in keys:
        sample["unavailable"][key] = reason
    if reason not in sample["sampler_failures"]:
        sample["sampler_failures"].append(reason)

def _diag_expired(sample, deadline, keys):
    """True (marking keys unavailable:deadline) when the diag
    deadline has passed; the between-sections bound."""
    if time.monotonic() < deadline:
        return False
    _diag_mark_unavailable(sample, "deadline", keys)
    return True

def _diag_tmp_bytes(base, deadline):
    """(bytes, truncated, reason) for the tmp tree; the
    deadline is checked on every directory and every file,
    so a tree of empty directories cannot walk past the
    diag budget, and the entry cap bounds the walk either
    way. Deadline truncation names deadline (the caller
    marks tmp unavailable:deadline); only entry-cap
    truncation keeps the truncated byte count with +."""
    tmp_bytes, entries, truncated, reason = 0, 0, False, None
    for root, _dirs, files in os.walk(base):
        if time.monotonic() >= deadline:
            truncated, reason = True, "deadline"
            break
        for name in files:
            entries += 1
            if time.monotonic() >= deadline:
                truncated, reason = True, "deadline"
                break
            if entries > DIAG_TMP_ENTRY_CAP:
                truncated, reason = True, "cap"
                break
            try:
                tmp_bytes += os.path.getsize(
                    os.path.join(root, name))
            except OSError:
                pass
        if truncated:
            break
    if reason is None and time.monotonic() >= deadline:
        # final file operation crossed the deadline
        truncated, reason = True, "deadline"
    return tmp_bytes, truncated, reason

def _diag_for_ship(group, shards, base, now, peeks):
    """Sample + format the diag line for one ship cycle. Never
    raises: env/deadline/unexpected failures return a schema-
    exact line naming the unavailable fields."""
    started = time.monotonic()
    state_path = os.path.join(base, "grafana-diag.state")
    state = _diag_read_json(state_path)
    first_ts = state.get("first_ts", now)
    sample = {
        "group": group, "ts": now,
        "elapsed_s": max(0, int(now - first_ts)),
        "prev_ts": state.get("prev_ts"),
        "clk_tck": os.sysconf("SC_CLK_TCK"),
        "cpu_prev": state.get("cpu"),
        "last_push_ms": state.get("push_ms"),
        "push_fails": state.get("push_fails", 0),
        "checkpoint_state": "idle",
        "unavailable": {}, "sampler_failures": []}
    try:
        sample["checkpoint_state"] = (
            open(os.path.join(base, "checkpoint.state")).read(
                ).split() or ["idle"])[0][:32]
    except OSError:
        pass
    try:
        budget_ms = int(os.environ.get(
            "MUTMUT_DIAG_BUDGET_MS", str(DIAG_BUDGET_MS)))
        stall_s = int(os.environ.get(
            "MUTMUT_DIAG_STALL_S", str(DIAG_STALL_S)))
        grace_s = int(os.environ.get(
            "MUTMUT_DIAG_LAUNCH_GRACE_S",
            str(DIAG_LAUNCH_GRACE_S)))
        if budget_ms < 0 or stall_s < 0 or grace_s < 0:
            raise ValueError("negative diag bound")
    except ValueError:
        sample["shards"] = None
        _diag_mark_unavailable(sample, "diag-env", [
            "shards", "cpu", "ram", "swap", "load", "procs",
            "backlog", "checkpoint", "disk", "tmp", "cache"])
        sample["sampler_ms"] = int(
            (time.monotonic() - started) * 1000)
        return heartbeat_diag_line(sample)
    deadline = started + budget_ms / 1000.0
    proc_root = os.environ.get("MUTMUT_DIAG_PROC_ROOT", "/proc")
    prev_shards = state.get("shards", {})
    shard_rows, parents, cache_bytes = [], {}, 0
    if time.monotonic() >= deadline:
        sample["shards"] = None
        _diag_mark_unavailable(sample, "deadline", [
            "shards", "cpu", "ram", "swap", "load", "procs",
            "backlog", "checkpoint", "disk", "tmp", "cache"])
    else:
        for pos, shard in enumerate(shards):
            if time.monotonic() >= deadline:
                # remaining shards name deadline, never a
                # false dead-worker from an unsampled row
                for rest in shards[pos:]:
                    shard_rows.append({
                        "shard": rest, "launched": True,
                        "terminal": False, "launching": False,
                        "prev_done": prev_shards.get(
                            str(rest)),
                        "done": None, "progress_age_s": None,
                        "worker": "unavailable:deadline",
                        "state": "unavailable:deadline"})
                    sample["unavailable"][
                        f"shard{rest}-counts"] = "deadline"
                    sample["unavailable"][
                        f"shard{rest}-age"] = "deadline"
                break
            sdir = os.path.join(base, f"s{shard}")
            launched_path = os.path.join(sdir, "launched")
            launched = os.path.exists(launched_path)
            terminal = os.path.exists(os.path.join(sdir, "rc"))
            # the marker is written before the background
            # worker exists; inside the launch grace a missing
            # parent/cache/out is starting, not dead-worker.
            # A malformed marker earns no grace.
            launching = False
            if launched and not terminal:
                try:
                    launched_age = max(0, int(now - float(
                        open(launched_path).read().split()[0])))
                    launching = launched_age < grace_s
                except Exception:
                    launching = False
            cache_path = os.path.join(sdir, ".mutmut-cache")
            counts, reason = _diag_shard_counts(
                cache_path, deadline=deadline)
            try:
                cache_bytes += os.path.getsize(cache_path)
            except OSError:
                pass
            row = {"shard": shard, "launched": launched,
                   "terminal": terminal,
                   "launching": launching,
                   "prev_done": prev_shards.get(str(shard))}
            if counts is None:
                row["done"] = None
                named = ("starting" if launching
                         and reason != "deadline"
                         else reason if launched or terminal
                         else "not-started")
                sample["unavailable"][
                    f"shard{shard}-counts"] = named
                if reason != "deadline" and (
                        (launched or terminal)
                        and not launching):
                    sample["sampler_failures"].append(
                        f"shard{shard}-counts")
            else:
                row.update(counts)
            try:
                mtime = os.path.getmtime(
                    os.path.join(sdir, "out"))
                row["progress_age_s"] = max(
                    0, int(now - mtime))
            except OSError:
                row["progress_age_s"] = None
                sample["unavailable"][
                    f"shard{shard}-age"] = "out-missing"
                if launched and not terminal \
                        and not launching:
                    sample["sampler_failures"].append(
                        f"shard{shard}-age")
            shard_rows.append(row)
        sample["shards"] = shard_rows
        if time.monotonic() >= deadline:
            _diag_mark_unavailable(sample, "deadline", [
                "cpu", "ram", "swap", "load", "procs",
                "backlog", "checkpoint", "disk", "tmp",
                "cache"])
            for row in shard_rows:
                row.setdefault("worker",
                               "unavailable:deadline")
                row.setdefault("state",
                               "unavailable:deadline")
        else:
            procs, parents, btime, proc_reason = \
                _diag_sample_procs(proc_root, base, shards,
                                   state.get("procs", {}),
                                   deadline=deadline)
            if proc_reason is not None:
                _diag_mark_unavailable(sample, proc_reason, [
                    "cpu", "ram", "swap", "load", "procs"])
            else:
                sample["procs"] = procs
                sample["btime"] = btime
                _diag_sample_system(proc_root, sample,
                                    deadline=deadline)
            for row in shard_rows:
                shard = row["shard"]
                if row["terminal"]:
                    row["worker"] = "terminal"
                    row["state"] = "terminal"
                elif not row["launched"]:
                    row["worker"] = "not-started"
                    row["state"] = "not-started"
                elif proc_reason is not None:
                    row["worker"] = \
                        f"unavailable:{proc_reason}"
                    row["state"] = f"unavailable:{proc_reason}"
                elif shard in parents:
                    parent = parents[shard]
                    row["worker"] = "alive"
                    row["worker_pid"] = parent["pid"]
                    row["worker_age_s"] = (
                        max(0, int(now - (btime
                           + parent["start_ticks"]
                           / sample["clk_tck"])))
                        if btime is not None else None)
                    age = row.get("progress_age_s")
                    if age is not None and age > stall_s and (
                            row.get("done") is None
                            or row["done"] < row["total"] or row["total"] == 0):
                        row["state"] = "stalled"  # #444: 0/0 too, never ok
                    elif row.get("done") is None:
                        row["state"] = "unavailable:" + \
                            sample["unavailable"][
                                f"shard{shard}-counts"]
                    else:
                        row["state"] = "ok"
                elif row.get("launching"):
                    row["worker"] = "starting"
                    row["state"] = "starting"
                else:
                    row["worker"] = "dead"
                    row["state"] = "dead-worker"
            if time.monotonic() >= deadline:
                _diag_mark_unavailable(sample, "deadline", [
                    "backlog", "checkpoint", "disk", "tmp",
                    "cache"])
            else:
                backlog_bytes, backlog_lines = 0, 0
                scan_left = DIAG_BACKLOG_SCAN_BYTES
                truncated = False
                backlog_expired = False
                for shard in shards:
                    if time.monotonic() >= deadline:
                        backlog_expired = True
                        break
                    _lines, offset = peeks[shard]
                    path = os.path.join(base, f"s{shard}",
                                        "out")
                    if offset is None:
                        continue
                    try:
                        remaining = max(
                            0, os.path.getsize(path) - offset)
                    except OSError:
                        remaining = 0
                    backlog_bytes += remaining
                    take = min(remaining, scan_left)
                    if take < remaining:
                        truncated = True
                    if take:
                        with open(path, "rb") as fh:
                            fh.seek(offset)
                            chunk = fh.read(take)
                        backlog_lines += chunk.count(b"\n") + (
                            1 if chunk
                            and not chunk.endswith(b"\n")
                            and take == remaining else 0)
                        scan_left -= len(chunk)
                # recheck after the loop: the final shard's
                # own read can cross the deadline
                backlog_expired = backlog_expired or \
                    time.monotonic() >= deadline
                if backlog_expired:
                    _diag_mark_unavailable(
                        sample, "deadline", [
                            "backlog", "checkpoint",
                            "disk", "tmp", "cache"])
                else:
                    sample["backlog_bytes"] = backlog_bytes
                    sample["backlog_lines"] = (
                        f"{backlog_lines}+" if truncated
                        else backlog_lines)
                    try:
                        timing = open(os.path.join(
                            base, "checkpoint.timing")).read(
                            ).split()
                        last_ckpt = float(timing[0])
                        sample["checkpoint_age_s"] = max(
                            0, int(now - last_ckpt))
                        sample["checkpoint_duration_s"] = int(
                            float(timing[1]))
                    except FileNotFoundError:
                        sample["unavailable"]["checkpoint"] = \
                            "no-checkpoint-yet"
                    except Exception:
                        sample["unavailable"]["checkpoint"] = \
                            "checkpoint-timing-invalid"
                        sample["sampler_failures"].append(
                            "checkpoint")
                    try:
                        sample["disk_free_bytes"] = \
                            shutil.disk_usage(base).free
                    except Exception:
                        sample["unavailable"]["disk"] = "disk-stat"
                        sample["sampler_failures"].append("disk")
                    tmp_bytes, tmp_truncated, tmp_reason = \
                        _diag_tmp_bytes(base, deadline)
                    if tmp_reason == "deadline":
                        _diag_mark_unavailable(
                            sample, "deadline", ["tmp"])
                    else:
                        sample["tmp_bytes"] = (
                            f"{tmp_bytes}+" if tmp_truncated
                            else tmp_bytes)
                    sample["cache_bytes"] = cache_bytes
    sample["sampler_ms"] = int(
        (time.monotonic() - started) * 1000)
    line = heartbeat_diag_line(sample)
    _diag_write_json(state_path, {
        "first_ts": first_ts, "prev_ts": now,
        "cpu": sample.get("cpu", state.get("cpu")),
        "procs": ({str(p["pid"]): p["ticks"]
                   for p in sample["procs"]}
                  if sample.get("procs") is not None
                  else state.get("procs", {})),
        "shards": {str(r["shard"]): r.get("done")
                   for r in shard_rows} or prev_shards,
        "push_ms": state.get("push_ms"),
        "push_fails": state.get("push_fails", 0)})
    return line

def _diag_record_push(base, push_ms, ok):
    state_path = os.path.join(base, "grafana-diag.state")
    state = _diag_read_json(state_path)
    state["push_ms"] = int(push_ms)
    state["push_fails"] = 0 if ok else \
        state.get("push_fails", 0) + 1
    _diag_write_json(state_path, state)

def _diag_line_for_ship(group, shards, base, now, peeks):
    try:
        return _diag_for_ship(group, shards, base, now, peeks)
    except Exception as e:
        reason = f"diag-failed-{type(e).__name__}"
        return heartbeat_diag_line({
            "group": group, "ts": now, "shards": None,
            "unavailable": {"shards": reason, "cpu": reason,
                            "ram": reason, "swap": reason,
                            "load": reason, "procs": reason,
                            "backlog": reason,
                            "checkpoint": reason,
                            "disk": reason, "tmp": reason,
                            "cache": reason,
                            "elapsed_s": reason,
                            "sampler_ms": reason},
            "sampler_failures": [reason],
            "checkpoint_state": "idle", "push_fails": 0})

def baseline_isolation_guard(src):
    """#393 region-scoped baseline isolation guard over test
    source `src`: True only when the test_mutmut207_grafana_exact
    fixture region itself (up to the next test def) creates its
    temp base and points MUTMUT_GRAFANA_TMP at it. A whole-file
    literal check self-matches the guard's own assertion and
    stays green with the fixture de-isolated (audit 2026-12-26,
    false-green class); the literal elsewhere never satisfies
    this guard, and a missing fixture region is False."""
    start = src.find("def test_mutmut207_grafana_exact():")
    fixture = src[start:] if start >= 0 else ""
    end = fixture.find("\ndef test_", 1)
    fixture = fixture[:end] if end >= 0 else fixture
    return ("tmp207 = tempfile.mkdtemp()" in fixture
            and "MUTMUT_GRAFANA_TMP=tmp207" in fixture)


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
                  limit, direction, line_filter=""):
    if not token:
        raise SystemExit("REJECT mutmut-grafana-read-token-missing")
    end = time.time_ns(); start = end - minutes * 60 * 10**9
    q = urllib.parse.urlencode({
        "query": selector(run, group, shard, source) + line_filter,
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
    # #390: Loki max_entries_limit_per_query=5000; limit=10000
    # made prove http=400. Filter heartbeat lines server-side
    # so a 400m window (<=400 heartbeats) cannot truncate.
    values = _query_values(run, group, "all",
                           f"runner-{group}-surface", token,
                           minutes, 5000, "forward",
                           line_filter=' |~ "^heartbeat"')
    ts = sorted(int(v[0]) / 1e9 for v in values
                if v[1].startswith("heartbeat"))
    if len(ts) < 2:
        return 0.0, len(ts)
    return max(b - a for a, b in zip(ts, ts[1:])), len(ts)

def surface_latest_ts(run, group, token, minutes=400):
    values = _query_values(run, group, "all",
                           f"runner-{group}-surface", token,
                           minutes, 1, "backward")
    ts = [int(v[0]) / 1e9 for v in values]
    return max(ts) if ts else 0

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
        # #409: one bounded diag line per ship cycle rides the
        # surface beside the verdict; sampling never blocks or
        # fails the ship, push timing/failures are recorded for
        # the next cycle's diag line, original reject preserved
        diag = _diag_line_for_ship(group, shards, base, now, peeks)
        surface = surface + [verdict, diag]
        push_started = time.monotonic()
        try:
            n = push_streams(
                streams_for(run, group, shards, surface, deep),
                os.environ.get("LOKI_WRITE_TOKEN", ""))
        except BaseException:
            _diag_record_push(
                base, (time.monotonic() - push_started) * 1000,
                False)
            raise
        _diag_record_push(
            base, (time.monotonic() - push_started) * 1000, True)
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
        try:
            with open(os.path.join(
                    base, "heartbeat-diag.status"), "w") as fh:
                fh.write(diag + "\n")
        except OSError:
            pass
        print(verdict)
        print(f"GRAFANA-SHIP group={group} lines={n} "
              f"backlog_bytes={backlog}")
        print(diag)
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


def _diag_pressure(sample):
    """#422 aggregate bounds, same values as the workflow
    memory_guard (ram_pct past 85 or our_count past 128):
    diag verdict names memory-pressure, never verdict=ok
    at ram89/our438 (proof 52023241288 group2). Per-shard
    bound 32 too (proof 52057864855 group2 elapsed3301:
    our96/ram25, one shard tree ~61, verdict was ok a
    minute before the guard tripped at our136/ram33;
    legitimate maxima our55/ram31, ~6-7 per shard tree).
    Defined late so survivor-cited line numbers above
    never shift."""
    total = sample.get("ram_total_bytes")
    used = sample.get("ram_used_bytes")
    procs = sample.get("procs")
    counts = {}
    for p in procs or []:
        if p.get("shard") is not None:
            counts[p["shard"]] = counts.get(p["shard"], 0) + 1
    return bool((total and used is not None
                 and 100.0 * used / total > 85)
                or sum(counts.values()) > 128
                or max(counts.values(), default=0) > 32)

def default_base_ship_guard(src):
    """#465 region-scoped default-base isolation guard over
    test source `src`: True only when the
    test_kill_207_proof52023241288_graf_b_main_ship_watchdog
    region itself unsets MUTMUT_GRAFANA_TMP and then arms
    the push sentinel, so the default-base leg raises
    before any live /tmp status/state commit. A whole-file
    literal check self-matches and stays green with the
    leg de-isolated (the #393 false-green class); the
    literal elsewhere, or armed before the default-base
    leg, never satisfies this guard."""
    start = src.find(
        "def test_kill_207_proof52023241288_graf_b_"
        "main_ship_watchdog():")
    region = src[start:] if start >= 0 else ""
    end = region.find("\ndef test_", 1)
    region = region[:end] if end >= 0 else region
    default_at = region.find("MUTMUT_GRAFANA_TMP=None")
    sentinel_at = region.find(
        "mg.push_streams = _sentinel_465")
    return default_at >= 0 and sentinel_at > default_at


if __name__ == "__main__":
    sys.exit(main(sys.argv))
