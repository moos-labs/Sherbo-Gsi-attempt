"""#185 mutmut test runner: pytest in its own session, whole process
group killed on timeout (#160), and every nonzero pytest exit mapped
to 1. mutmut 2.5.1 tests_pass() treats returncode != 1 as SURVIVED,
so pytest exit 2 (collection error), 4 (usage) and 5 (no tests
selected) manufactured survivors for mutants that break import or
selection; local red/nonzero kill proofs did not transfer.

#219: argv carries exact covering-test nodeids chosen by
mutmut_config.pre_mutation (any build test file); no argv is the
--rerun-all / baseline full suite: every build test file.

#398: pytest start_new_session=True survives a group SIGTERM that
kills this runner (shard-death watchdog), orphaned past its 300s
timeout owner; the runner terminates the pytest process group
itself on SIGTERM/SIGINT before exiting.

#431 enhanced Python mutant execution (Muhammad 2026-12-27 switch
decision): --enhanced replaces the `mutmut run` launch. Measured
basis: pytest startup+collect 0.91s/mutant and mutmut reparse
0.32s/mutant dominated per-mutant cost. The engine keeps mutmut
2.5.1 enumeration, coverage selection, cache format and verdict
formula exact, and changes only execution: (1) fork-worker - the
shard parent imports pytest once, forks exactly one child per
mutant (fixed pool, reaped before the next fork), the child runs
pytest.main in-process against the mutated file on disk;
(2) cheapest-test-first ordering of covering tests by measured
cost, fail-fast; (3) held AST - parso parses each file once,
mutation sites are captured in mutmut traversal order and
applied/reverted on the held tree, no reparse per mutant.
Root fix for the shard22 process explosion (proofs 52023241288
and 52057864855, our136>128): after every mutant the child's
whole process group is killed/reaped and any orphan left in the
shard cwd is swept by name, so a left-behind looping spawner
cannot accumulate across mutants; the per-shard memory-guard
bound 32 remains as the naming backstop, not the fix.
Crash decision (#431 gaps, ported from #432): a fork child that
dies by signal / no result is verdicted killed, never abort --
identity with mutmut, whose runner wrapper maps the dead pytest
process to exit 1 (killed); aborting would leave the mutant
unrecorded and resume would retry it forever. The crash is
named REJECT enhanced-worker-crash with a bounded redacted
child-output tail, and the engine continues; a baseline crash
rejects the shard. SIGTERM/SIGINT to the engine kill the child
group, sweep the shard cwd, restore the mutated file, exit 1.
Verdict identity is an executable gate, not PR-body evidence:
--verdict-identity-gate runs 100+ synthetic mutants through
both this engine and mutmut 2.5.1 run_mutation and hash-checks
the per-mutant statuses against the committed hash."""
import fcntl
import hashlib
import json
import math
import os
import re
import select
import signal
import subprocess
import sys
import tempfile
import time

# Every build test file (clean/coverage_gate.py TEST_FILES; the
# #219 fixture derives the list from there, so drift reds by name).
TEST_FILES = (
    "clean/test_log_agent.py",
    "tools/test_mutmut_parallel_plan.py",
    "tools/test_governance_gate.py",
    "tools/test_tools.py",
    "tools/test_mutmut_grafana.py",
)


def map_exit(rc):
    return 0 if rc == 0 else 1


def _terminate(p):
    try:
        os.killpg(p.pid, signal.SIGTERM)
        return p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        return p.wait()
    except ProcessLookupError:
        return p.wait()


# --- #431 enhanced engine: pure gates (made-to-fail controls) ---

class EnhancedTimeout(RuntimeError):
    pass


class EnhancedCrash(RuntimeError):
    pass


# signal-handler state: live fork child + mutated file to restore
_active_child = [None]
_active_file = [None]
# shard ownership marker: random per engine process, exported
# before fork so every worker descendant inherits it; the
# orphan sweep kills only marker/session-owned processes,
# never an unrelated process sharing the shard cwd (#433)
_shard_marker = [None]
_cli_entry = [False]  # True only via __main__ (re-exec gate)


def _ensure_shard_marker():
    if _shard_marker[0] is None:
        _shard_marker[0] = os.environ.get(
            "ENHANCED_SHARD_MARKER") or (
                f"enh-{os.getpid()}-{os.urandom(8).hex()}")
        os.environ["ENHANCED_SHARD_MARKER"] = _shard_marker[0]
    return _shard_marker[0]


def order_tests(nodeids, costs):
    """Cheapest measured test first, stable ties, unknown last."""
    return [n for _i, n in sorted(
        enumerate(nodeids),
        key=lambda p: (costs.get(p[1], float("inf")), p[0]))]


def check_order(ordered, costs):
    seen = [costs.get(n, float("inf")) for n in ordered]
    if seen != sorted(seen):
        raise RuntimeError(
            f"REJECT enhanced-order ordered={ordered} costs={seen}")
    return ordered


def verdict(survived, elapsed, baseline):
    """mutmut 2.5.1 run_mutation verdict, exact boundaries."""
    if survived:
        return "bad_survived"
    if elapsed > baseline * 2.0:
        return "ok_suspicious"
    return "ok_killed"


def enumeration_hash(rows):
    h = hashlib.sha256()
    for row in rows:
        h.update(("\0".join(str(x) for x in row) + "\n").encode())
    return h.hexdigest()


def check_identity(label, expected, actual):
    if expected != actual:
        raise RuntimeError(
            f"REJECT enhanced-{label}-identity "
            f"expected={expected} actual={actual}")
    return actual


def check_unreaped(unreaped_exited, bound=1):
    """waitpid(-1, WNOHANG) counts exited children not yet
    reaped, never live ones; name the bound for what it
    measures (#433)."""
    if unreaped_exited > bound:
        raise RuntimeError(
            f"REJECT enhanced-unreaped-children "
            f"unreaped={unreaped_exited} bound={bound}")
    return unreaped_exited


def capture_sites(filename, source, config=None):
    """Held AST: parse once, capture every mutation site in
    mutmut.mutate_node traversal order (children first, index
    resets per line, same exclusions), recording
    (line_number, index, line, node, key, old, new) instead of
    applying. Identity vs mutmut list_mutations is asserted by
    the caller and by test_enhanced_python_mutant_engine_exact."""
    import mutmut
    from parso import parse
    ctx = mutmut.Context(mutation_id=mutmut.ALL, filename=filename,
                         dict_synonyms=[], config=config,
                         source=source, index=0)
    tree = parse(ctx.source, error_recovery=False)
    sites = []

    def walk_list(node):
        return_annotation = False
        for child in node.children:
            if child.type == "operator" and child.value == "->":
                return_annotation = True
            if return_annotation and child.type == "operator" \
                    and child.value == ":":
                return_annotation = False
            if return_annotation:
                continue
            walk(child)

    def walk(node):
        ctx.stack.append(node)
        try:
            if node.type in ("tfpdef", "import_from", "import_name"):
                return
            if node.type == "atom_expr" and node.children \
                    and node.children[0].type == "name" \
                    and node.children[0].value == "__import__":
                return
            if node.start_pos[0] - 1 != ctx.current_line_index:
                ctx.current_line_index = node.start_pos[0] - 1
                ctx.index = 0
            if node.type == "expr_stmt":
                first = node.children[0]
                if first.type == "name" \
                        and first.value.startswith("__") \
                        and first.value.endswith("__") \
                        and first.value[2:-2] in mutmut.dunder_whitelist:
                    return
            if node.type == "annassign" and len(node.children) == 2:
                return
            if hasattr(node, "children"):
                walk_list(node)
            mutation = mutmut.mutations_by_type.get(node.type)
            if mutation is None:
                return
            for key, fn in sorted(mutation.items()):
                old = getattr(node, key)
                if ctx.exclude_line():
                    continue
                new = fn(context=ctx, node=node,
                         value=getattr(node, "value", None),
                         children=getattr(node, "children", None))
                new_list = new if isinstance(new, list) \
                    and not isinstance(old, list) else [new]
                for candidate in reversed(new_list):
                    if candidate is not None and candidate != old:
                        sites.append((ctx.current_line_index, ctx.index,
                                      ctx.current_source_line, node,
                                      key, old, candidate))
                        ctx.index += 1
        finally:
            ctx.stack.pop()

    walk_list(tree)
    return tree, sites


def mutated_source(tree, site, remove_newline=False):
    _line_no, _index, _line, node, key, old, new = site
    setattr(node, key, new)
    try:
        out = tree.get_code().replace(" not not ", " ")
    finally:
        setattr(node, key, old)
    if remove_newline and out.endswith("\n"):
        out = out[:-1]
    return out


def _ancestor_pids(proc_root="/proc"):
    pids = {os.getpid()}
    pid = os.getpid()
    while pid > 1:
        try:
            stat = open(os.path.join(proc_root, str(pid), "stat")).read()
            pid = int(stat[stat.rindex(")") + 2:].split()[1])
        except Exception:
            break
        if pid in pids:
            break
        pids.add(pid)
    return pids


def _proc_stat(proc_root, pid):
    """(ppid, pgrp, session) from /proc/<pid>/stat, or None."""
    try:
        stat = open(os.path.join(
            proc_root, str(pid), "stat")).read()
        fields = stat[stat.rindex(")") + 2:].split()
        return int(fields[1]), int(fields[2]), int(fields[3])
    except Exception:
        return None


def _shard_owned(proc_root, pid, marker, worker):
    """Shard ownership, never cwd alone (#433): the inherited
    marker in the process environment, membership of the
    active worker's session/process group, or descent from
    the active worker."""
    if marker:
        try:
            env = open(os.path.join(
                proc_root, str(pid), "environ"), "rb").read()
            if b"ENHANCED_SHARD_MARKER=" + marker.encode() \
                    in env.split(b"\0"):
                return True
        except OSError:
            pass
    if worker is None:
        return False
    stat = _proc_stat(proc_root, pid)
    if stat is None:
        return False
    ppid, pgrp, session = stat
    if pgrp == worker or session == worker:
        return True
    seen = set()
    while ppid > 1 and ppid not in seen:
        if ppid == worker:
            return True
        seen.add(ppid)
        parent = _proc_stat(proc_root, ppid)
        if parent is None:
            return False
        ppid = parent[0]
    return False


def sweep_orphans(root=None, proc_root="/proc", deadline_s=5.0):
    """Kill shard-owned processes left in the shard cwd
    (root): inherited ownership marker, active-worker
    session/group, or worker descent. An unrelated process
    sharing the cwd survives (#433). Repeats until clean: a
    looping spawner that keeps spawning is killed with its
    children, never left to accumulate across mutants
    (shard22 root; its spawner inherits the marker through
    the fork worker). Returns the sorted killed pids;
    still-dirty past the deadline rejects by name."""
    root = os.path.abspath(root if root is not None else os.getcwd())
    exclude = _protected_pids(proc_root)
    marker = _shard_marker[0] or os.environ.get(
        "ENHANCED_SHARD_MARKER")
    killed = []
    deadline = time.monotonic() + deadline_s
    while True:
        found = []
        for entry in os.listdir(proc_root):
            if not entry.isdigit() or int(entry) in exclude:
                continue
            try:
                cwd = os.readlink(os.path.join(proc_root, entry, "cwd"))
            except OSError:
                continue
            if cwd == root or cwd.startswith(root + "/"):
                if _shard_owned(proc_root, int(entry), marker,
                                _active_child[0]):
                    found.append(int(entry))
        if not found:
            return sorted(killed)
        for pid in [q for q in found if q > 1 and q not in _protected_pids(proc_root)]:
            try:
                os.kill(pid, signal.SIGKILL)
                killed.append(pid)
            except (ProcessLookupError, PermissionError):
                pass
        if time.monotonic() >= deadline:
            raise RuntimeError(
                f"REJECT enhanced-orphan-sweep root={root} "
                f"remaining={found} killed={sorted(killed)}")
        time.sleep(0.05)


def _group_gone(pid):
    try:
        os.killpg(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


def _kill_group(pid):
    """SIGTERM, then SIGKILL, the whole worker group; the
    SIGKILL stage runs even when the leader is reaped first
    (a SIGTERM-ignoring descendant must not survive, #433).
    Returns only once the group is proven gone; a group
    still present past the bound rejects by name, so no
    caller proceeds on unproven isolation."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(pid, sig)
        except ProcessLookupError:
            return
        except PermissionError:
            break
        deadline = time.monotonic() + (5.0 if sig == signal.SIGTERM
                                       else 2.0)
        while time.monotonic() < deadline:
            try:
                os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                pass
            if _group_gone(pid):
                return
            time.sleep(0.02)
    if not _group_gone(pid):
        raise RuntimeError(
            f"REJECT enhanced-worker-group pid={pid} "
            f"still-present-after-sigkill")


def _child_tail(out_path, limit=4000):
    """Bounded tail of child output, credential-shaped env
    values redacted before it can reach the shard log.
    Redaction runs on a wider window before truncating, so a
    long secret crossing the tail boundary cannot leak a
    chunk; credential URLs (LOKI_PUSH_URL shape) are covered
    by key words and by userinfo redaction."""
    try:
        with open(out_path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 65536))
            tail = fh.read().decode("utf-8", "replace")
    except OSError:
        return ""
    for key, value in os.environ.items():
        if len(value) >= 8 and any(
                word in key.upper() for word in
                ("TOKEN", "SECRET", "PASSWORD", "API_KEY", "KEY",
                 "AUTH", "CREDENTIAL", "LOKI", "URL")):
            tail = tail.replace(value, "[redacted]")
    tail = re.sub(r"://[^/@\s]+@", "://[redacted]@", tail)
    bounded = tail[-limit:]
    # #444: the bounded tail alone lost the failing test name
    # (shard7 rc=1, 1 failed/275 passed, no name surfaced);
    # keep pytest FAILED/ERROR summary lines from the wider
    # redacted window ahead of the tail, still bounded
    summary = [line for line in tail.splitlines()
               if line.startswith(("FAILED ", "ERROR "))
               and line not in bounded]
    if summary:
        head = "\n".join(summary[:5]) + "\n"
        bounded = head + bounded[-(limit - len(head)):]
    return bounded[-limit:]


def _dump_child_tail(out_path=None):
    tail = _child_tail(out_path) if out_path else _last_child_output[0]
    if tail.strip():
        print("enhanced child output tail:\n" + tail, flush=True)
    return tail


def _acquire_baseline_slot(slots, slot_dir, wait_s=3600.0,
                           progress=None):
    """Bound concurrent enhanced baselines (#444): all 8
    shards launching full-suite baselines at once on a
    4-core runner failed shard7 under contention while
    parallel 2 was clean. flock slot files in a shared dir;
    the held fd is the slot, released by closing it (or by
    process death). A nested baseline inside a baseline
    child (ENHANCED_BASELINE_ACTIVE) never waits: its parent
    already holds the slot and waiting would deadlock.
    Waiting is bounded and progress-reported, never silent."""
    if slots < 0: raise RuntimeError(f"REJECT enhanced-baseline-slots value={slots!r}")
    if slots == 0 or os.environ.get("ENHANCED_BASELINE_ACTIVE"): return None
    started = time.monotonic()
    last_progress = None
    while True:
        for index in range(slots):
            fd = os.open(os.path.join(
                slot_dir, f"enhanced-baseline-slot-{index}.lock"),
                os.O_CREAT | os.O_RDWR, 0o644)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return fd
            except BlockingIOError:
                os.close(fd)
        waited = time.monotonic() - started
        if waited >= wait_s:
            raise RuntimeError(
                f"REJECT enhanced-baseline-slot-timeout "
                f"slots={slots} waited_s={waited:.0f}")
        if progress is not None and (
                last_progress is None
                or waited - last_progress >= 60):
            progress(waited)
            last_progress = waited
        time.sleep(min(0.25, max(0.01, wait_s - waited)))


def _invalidate_bytecode(filename):
    """#431 warm bytecode: delete ONLY the mutated module's
    .pyc entries. Test/unmutated modules keep warm bytecode
    (baseline pre-warms); deleting the whole tree + no-write
    made every fork child recompile/rewrite huge test files
    per mutant (98% of cycle). A same-size same-mtime mutant
    can never be masked: its .pyc is gone before the fork."""
    import importlib.util
    cache = importlib.util.cache_from_source(
        os.path.abspath(filename))
    directory, base = os.path.split(cache)
    stem = base.rsplit(".", 2)[0]  # keep dotted names
    try:
        names = os.listdir(directory)
    except FileNotFoundError:
        names = []
    for name in names:  # exact stem + one cache tag only
        parts = name.rsplit(".", 2)
        if len(parts) == 3 and parts[0] == stem \
                and parts[2] == "pyc":
            try:
                os.unlink(os.path.join(directory, name))
            except FileNotFoundError:
                pass


def run_tests_forked(nodeids, timeout_s, cap_s=300.0,
                     progress_label=None):
    """Fork one worker (pytest already imported in the parent,
    startup paid once per shard); the child runs pytest.main
    in-process fail-fast and reports rc + measured per-test
    durations. timeout_s is the mutmut bad_timeout bound
    (baseline*10); cap_s is the #160 runner cap whose expiry
    maps to killed, exactly as the subprocess runner did.
    The child's whole process group is killed/reaped and the
    shard cwd swept for orphans after every run, on every
    path; the child-output temp file is removed on every path.
    Worker crash raises EnhancedCrash named
    REJECT enhanced-worker-crash with the bounded redacted
    tail dumped; the caller verdicts it killed (mutant) or
    rejects the shard (baseline), never silent."""
    import pytest  # parent import: fork inherits it per shard
    _ensure_shard_marker()  # descendants inherit ownership
    read_fd, write_fd = os.pipe()
    out_fd, out_path = tempfile.mkstemp(prefix="enh-child-")
    start = time.monotonic()
    # block delivery across fork + child-pid publication: a
    # SIGTERM landing in that window would run the engine
    # handler with no child published and orphan the session
    mask = signal.pthread_sigmask(
        signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT})
    try:
        pid = os.fork()
    except BaseException:
        signal.pthread_sigmask(signal.SIG_SETMASK, mask)
        os.close(read_fd); os.close(write_fd); os.close(out_fd)
        os.unlink(out_path)
        raise
    if pid == 0:  # child worker
        signal.pthread_sigmask(signal.SIG_SETMASK, mask)
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, signal.SIG_DFL)
        try:
            os.setsid()
            os.close(read_fd)
            os.dup2(out_fd, 1)
            os.dup2(out_fd, 2)
            # rebind: a redirected parent sys.stdout (StringIO
            # in tests) would otherwise swallow pytest output
            # in the child and the tail file would stay empty
            sys.stdout = open(1, "w", closefd=False)
            sys.stderr = open(2, "w", closefd=False)
            durations = {}

            class _Durations:
                def pytest_runtest_logreport(self, report):
                    durations[report.nodeid] = durations.get(
                        report.nodeid, 0.0) + report.duration

            # warm bytecode (#431): test/unmutated .pyc reused;
            # the mutated module's .pyc was invalidated by the
            # parent before fork, so no stale mask. Fresh
            # imports only: evict parent modules loaded
            # from the shard cwd (mutated files must re-import)
            # and stale modules whose file is gone
            cwd = os.getcwd()
            for _name, _mod in list(sys.modules.items()):
                _file = getattr(_mod, "__file__", None)
                if _file and (os.path.abspath(_file).startswith(
                        cwd + "/") or not os.path.exists(_file)):
                    del sys.modules[_name]
            sys.dont_write_bytecode = False
            args = ["-x", "-q", "-p", "no:cacheprovider"] + list(nodeids)
            sys.argv = ["pytest"] + args
            rc = int(pytest.main(args, plugins=[_Durations()]))
            sys.stdout.flush()
            sys.stderr.flush()
            os.write(write_fd, json.dumps(
                {"rc": rc, "durations": durations}).encode())
        except BaseException:
            os._exit(70)
        os._exit(0)
    _active_child[0] = pid
    signal.pthread_sigmask(signal.SIG_SETMASK, mask)
    os.close(write_fd)
    os.close(out_fd)
    deadline_s = min(timeout_s, cap_s)
    payload = b""
    timed_out = False
    # #444: a long phase (baseline) names itself in the shard
    # out while it runs, so diag age / silence watchdog see
    # progress instead of a cache-clearing last line
    try:
        progress_s = float(os.environ.get(
            "MUTMUT_PHASE_PROGRESS_S", "60"))
    except ValueError:
        progress_s = 60.0
    last_progress = start
    try:
        while True:
            if progress_label and progress_s > 0 and \
                    time.monotonic() - last_progress \
                    >= progress_s:
                last_progress = time.monotonic()
                print(f"enhanced-phase {progress_label} "
                      f"elapsed_s={last_progress - start:.0f}",
                      flush=True)
            remaining = start + deadline_s - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            ready, _w, _x = select.select([read_fd], [], [],
                                          min(remaining, 0.5))
            if ready:
                chunk = os.read(read_fd, 65536)
                if not chunk:
                    break
                payload += chunk
                try:
                    json.loads(payload)
                    break  # grandchildren may hold the pipe open
                except ValueError:
                    pass
            else:
                done, _status = os.waitpid(pid, os.WNOHANG)
                if done == pid:
                    # drain whatever the child wrote before exit
                    while True:
                        ready, _w, _x = select.select(
                            [read_fd], [], [], 0)
                        if not ready:
                            break
                        chunk = os.read(read_fd, 65536)
                        if not chunk:
                            break
                        payload += chunk
                    _reap_status[0] = _status
                    break
    except BaseException:
        # exceptional exit still owns the worker: kill the
        # group and sweep before propagating (#433)
        try:
            _kill_group(pid)
        except RuntimeError:
            pass
        try:
            sweep_orphans()
        except RuntimeError:
            pass
        raise
    finally:
        os.close(read_fd)
        _last_child_output[0] = _child_tail(out_path)
        try:
            os.unlink(out_path)
        except OSError:
            pass
        # _active_child stays published through group kill +
        # sweep below: clearing it here left the handler with
        # no worker to escalate on interrupt (#433)
    try:
        if timed_out:
            _kill_group(pid)
            swept = sweep_orphans()
            if swept:
                print(f"enhanced-orphan-sweep killed={swept} "
                      f"after=timeout", flush=True)
            if timeout_s <= cap_s:
                raise EnhancedTimeout(
                    f"REJECT enhanced-timeout bound_s={timeout_s} "
                    f"nodeids={len(nodeids)}")
            return 1, {}, time.monotonic() - start
        status = _reap_status[0]
        if status is None:
            _done, status = os.waitpid(pid, 0)
        _reap_status[0] = None
        # whole group proven gone + owned orphans swept,
        # every path (shard22 root fix, #433 ownership)
        _kill_group(pid)
        swept = sweep_orphans()
        if swept:
            print(f"enhanced-orphan-sweep killed={swept}",
                  flush=True)
        elapsed = time.monotonic() - start
        if not os.WIFEXITED(status) or os.WEXITSTATUS(status) != 0 \
                or not payload:
            _dump_child_tail()
            raise EnhancedCrash(
                f"REJECT enhanced-worker-crash pid={pid} "
                f"death={_worker_death(status)} status={status} payload_bytes={len(payload)}")
        result = json.loads(payload)
        return result["rc"], result["durations"], elapsed
    finally:
        _active_child[0] = None


_reap_status = [None]
_last_child_output = [""]


def _parse_enhanced(argv):
    opts = {"paths": [], "tests_dirs": ["clean", "tools"],
            "test_files": list(TEST_FILES), "use_coverage": False,
            "rerun_all": False, "baseline_s": None,
            "config": "mutmut_config.py", "config_explicit": False}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--paths-to-mutate", "--tests-dir",
                   "--test-files", "--baseline-s", "--config") \
                and i + 1 >= len(argv):
            raise RuntimeError(
                f"REJECT enhanced-arg missing-value arg={arg!r}")
        if arg == "--paths-to-mutate":
            i += 1
            opts["paths"] = argv[i].split(",")
        elif arg == "--tests-dir":
            i += 1
            opts["tests_dirs"] = argv[i].split(",")
        elif arg == "--test-files":
            i += 1
            opts["test_files"] = argv[i].split(",")
        elif arg == "--config":
            i += 1
            opts["config"] = argv[i]
            opts["config_explicit"] = True
        elif arg == "--use-coverage":
            opts["use_coverage"] = True
        elif arg == "--rerun-all":
            opts["rerun_all"] = True
        elif arg == "--baseline-s":
            i += 1
            try:
                value = float(argv[i])
            except ValueError:
                value = float("nan")
            if not math.isfinite(value) or value <= 0:
                raise RuntimeError(
                    "REJECT enhanced-arg baseline-s "
                    f"value={argv[i]!r}")
            opts["baseline_s"] = value
        else:
            raise RuntimeError(f"REJECT enhanced-arg arg={arg!r}")
        i += 1
    if not opts["paths"]:
        raise RuntimeError("REJECT enhanced-arg paths-to-mutate empty")
    return opts


def _enhanced_term_handler(signum, frame):
    # bounded escalation + reap of the whole worker group,
    # never SIGTERM-only (#433); signals blocked across
    # cleanup so a second signal cannot reenter mid-restore
    mask = signal.pthread_sigmask(
        signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT})
    try:
        if _active_child[0] is not None:
            try:
                _kill_group(_active_child[0])
            except RuntimeError:
                pass
        if _active_file[0] is not None:
            with open(_active_file[0][0], "w") as fh:
                fh.write(_active_file[0][1])
            _invalidate_bytecode(_active_file[0][0])
        try:
            sweep_orphans()
        except RuntimeError:
            pass
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, mask)
    raise SystemExit(1)


def main_enhanced(argv):
    olds = {sig: signal.signal(sig, _enhanced_term_handler)
            for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        return _main_enhanced(argv)
    finally:
        for sig, old in olds.items():
            signal.signal(sig, old)


def _main_enhanced(argv):
    import glob
    import shlex
    opts = _parse_enhanced(argv)
    # warm bytecode (#431): baseline pre-warms test/unmutated
    # .pyc; per mutant only the mutated module is invalidated
    # (_invalidate_bytecode), never a whole-tree drop.
    os.environ.pop("PYTHONDONTWRITEBYTECODE", None)
    sys.dont_write_bytecode = False
    if os.getcwd() not in sys.path:
        sys.path.insert(0, os.getcwd())
    import mutmut
    # pony cache binds once per process; a shard process is
    # fresh, but in-process callers (tests) may move cwd: reload
    # the cache module so .mutmut-cache is this cwd's, never a
    # previous directory's rows
    import mutmut.cache as _cache
    if _cache.db.provider is not None:
        bound = getattr(getattr(_cache.db.provider, "pool", None),
                        "filename", None)
        if bound != os.path.abspath(".mutmut-cache"):
            import importlib
            importlib.reload(_cache)
    from mutmut.cache import (cached_hash_of_tests, cached_test_time,
                              # exact statuses reader (#477)
                              hash_of_tests, set_cached_test_time,
                              update_mutant_status)
    # covering-test selection hook from the shard cwd, exact
    # mutmut_config.pre_mutation (shard ownership + nodeids)
    mutmut_config = None
    if opts["config_explicit"] and not os.path.exists(opts["config"]):
        raise RuntimeError(
            f"REJECT enhanced-config-missing path={opts['config']!r}")
    if os.path.exists(opts["config"]):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "mutmut_config_enhanced", opts["config"])
        mutmut_config = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mutmut_config)
    tests_dirs = []
    for path in opts["tests_dirs"]:
        tests_dirs.extend(glob.glob(path, recursive=True))
    tests_hash = hash_of_tests(tests_dirs)
    coverage_data = None
    covered = None
    if opts["use_coverage"]:
        coverage_data = mutmut.read_coverage_data()
        mutmut.check_coverage_data_filepaths(coverage_data)
        covered = {}
    config = mutmut.Config(
        swallow_output=True,
        test_command="python3 /tmp/mutmut_runner.py",
        covered_lines_by_filename=covered,
        baseline_time_elapsed=0.0,
        test_time_multiplier=2.0, test_time_base=0.0,
        dict_synonyms=[""], total=0, using_testmon=False,
        tests_dirs=tests_dirs, hash_of_tests=tests_hash,
        post_mutation=None, pre_mutation=None,
        coverage_data=coverage_data, paths_to_mutate=opts["paths"],
        mutation_types_to_apply=set(mutmut.mutations_by_type),
        no_progress=True, ci=False, rerun_all=opts["rerun_all"])
    # baseline: cached time on exact tests-hash match, else one
    # full-suite forked run (mutmut time_test_suite semantics);
    # its measured per-test durations seed cheapest-first costs
    costs = {}
    if opts["baseline_s"] is not None:
        baseline = opts["baseline_s"]
    elif cached_test_time() is not None \
            and cached_hash_of_tests() == tests_hash:
        baseline = cached_test_time()
        try:
            costs = {k: float(v) for k, v in json.load(
                open(".enhanced-costs.json")).items()}
        except (OSError, ValueError, AttributeError):
            costs = {}
        print(f"enhanced-baseline cached_s={baseline:.3f} "
              f"costs={len(costs)}", flush=True)
    else:
        # #444: bound concurrent full-suite baselines across
        # shards (workflow pins MUTMUT_BASELINE_SLOTS=2, the
        # proven-clean parallel-2 shape) and name the phase
        # in the shard out from the start, waiting included
        try:
            slots = int(os.environ.get(
                "MUTMUT_BASELINE_SLOTS", "0"))
        except ValueError:
            raise RuntimeError(
                "REJECT enhanced-baseline-slots value="
                f"{os.environ.get('MUTMUT_BASELINE_SLOTS')!r}")
        print(f"enhanced-phase baseline-start slots={slots}",
              flush=True)
        slot_fd = _acquire_baseline_slot(
            slots,
            os.environ.get("MUTMUT_BASELINE_SLOT_DIR", "/tmp"),
            progress=lambda waited: print(
                f"enhanced-phase baseline-waiting "
                f"waited_s={waited:.0f} slots={slots}",
                flush=True))
        prior_active = os.environ.get("ENHANCED_BASELINE_ACTIVE")
        os.environ["ENHANCED_BASELINE_ACTIVE"] = "1"
        try:
            rc, costs, baseline = run_tests_forked(
                opts["test_files"], timeout_s=600.0, cap_s=600.0,
                progress_label="baseline")
        except (EnhancedCrash, EnhancedTimeout) as e:
            print(f"REJECT enhanced-baseline phase=baseline {e}",
                  flush=True)
            return 1
        finally:
            if prior_active is None:
                del os.environ["ENHANCED_BASELINE_ACTIVE"]
            else:
                os.environ["ENHANCED_BASELINE_ACTIVE"] = prior_active
            if slot_fd is not None:
                os.close(slot_fd)
        if rc != 0:
            print(f"REJECT enhanced-baseline rc={rc}", flush=True)
            _dump_child_tail()
            return 1
        set_cached_test_time(baseline, tests_hash)
        with open(".enhanced-costs.json", "w") as fh:
            json.dump(costs, fh)
        print(f"enhanced-baseline elapsed_s={baseline:.3f} "
              f"costs={len(costs)}", flush=True)
    config.baseline_time_elapsed = baseline
    print("enhanced-phase enumeration-start", flush=True)
    # enumeration: mutmut registers cache rows in its own order;
    # held-AST sites must match that universe exact or reject
    mutations_by_file = {}
    held = {}
    for filename in opts["paths"]:
        from mutmut.cache import update_line_numbers
        update_line_numbers(filename)
        mutmut.add_mutations_by_file(
            mutations_by_file, filename, [""], config)
        source = open(filename).read()
        tree, sites = capture_sites(filename, source, config)
        ids = mutations_by_file[filename]
        check_identity(
            "enumeration",
            enumeration_hash([(filename, m.line_number, m.index,
                               m.line) for m in ids]),
            enumeration_hash([(filename, s[0], s[1], s[2])
                              for s in sites]))
        held[filename] = (source, tree, sites)
    total = sum(len(v) for v in mutations_by_file.values())
    config.total = total
    enum_hash = enumeration_hash([
        (f, m.line_number, m.index, m.line)
        for f in opts["paths"] for m in mutations_by_file[f]])
    print(f"enhanced-enumeration mutants={total} hash={enum_hash} "
          f"baseline_s={baseline:.3f}", flush=True)
    counts = {"ok_killed": 0, "bad_survived": 0, "ok_suspicious": 0,
              "bad_timeout": 0, "skipped": 0}; done = 0
    premark_non_owned(mutations_by_file, opts["paths"], cached_statuses_exact, update_mutant_status, tests_hash)  # #477
    for filename in opts["paths"]:
        source, tree, sites = held[filename]
        remove_newline = bool(source) and not source.endswith("\n")
        cached = cached_statuses_exact(
            filename, mutations_by_file[filename], tests_hash)
        for mutation_id, site in zip(mutations_by_file[filename],
                                     sites):
            done += 1
            if cached.get(mutation_id, "untested") != "untested":
                counts[cached[mutation_id]] = \
                    counts.get(cached[mutation_id], 0) + 1
                continue
            nodeids = None
            if mutmut_config is not None \
                    and hasattr(mutmut_config, "pre_mutation"):
                from copy import copy as copy_obj
                ctx = mutmut.Context(
                    mutation_id=mutation_id, filename=filename,
                    dict_synonyms=[""], config=copy_obj(config),
                    source=source, index=0)
                ctx.current_line_index = mutation_id.line_number
                mutmut_config.pre_mutation(context=ctx)
                if ctx.skip:
                    counts["skipped"] += 1
                    update_mutant_status(
                        file_to_mutate=filename,
                        mutation_id=mutation_id, status="skipped",
                        tests_hash=tests_hash)
                    continue
                argv = shlex.split(ctx.config.test_command)
                if len(argv) > 2:
                    nodeids = argv[2:]
            ordered = check_order(order_tests(nodeids, costs), costs) \
                if nodeids else list(opts["test_files"])
            mutated = mutated_source(tree, site, remove_newline)
            # publish restore state before the write: a signal
            # landing between write and publication would leave
            # the mutated file in place
            _active_file[0] = (filename, source)
            start = time.monotonic()
            try:
                # write inside the restoration try/finally: a
                # signal mid-write flushes the mutant on writer
                # close, then the finally restores over it; a
                # partial write failure restores too (#433)
                with open(filename, "w") as fh:
                    fh.write(mutated)
                _invalidate_bytecode(filename)
                try:
                    rc, durations, _e = run_tests_forked(
                        ordered, timeout_s=baseline * 10.0,
                        cap_s=300.0)
                    survived = map_exit(rc) == 0
                    if survived and nodeids and opts["rerun_all"]:
                        rc, durations2, _e2 = run_tests_forked(
                            opts["test_files"],
                            timeout_s=baseline * 10.0, cap_s=300.0)
                        durations.update(durations2)
                        survived = map_exit(rc) == 0
                    status = verdict(
                        survived, time.monotonic() - start, baseline)
                except EnhancedTimeout:
                    durations = {}
                    status = "bad_timeout"
                except EnhancedCrash as crash:
                    # killed, mutmut identity (see module doc):
                    print(f"enhanced-worker-crash-detail crash={crash}", flush=True)  # #467 signal+mutant below
                    durations = {}
                    status = verdict(
                        False, time.monotonic() - start, baseline)
                    print(f"REJECT enhanced-worker-crash "
                          f"mutant={filename}:"
                          f"{mutation_id.line_number + 1}:"
                          f"{mutation_id.index} "
                          f"verdict={status}", flush=True)
            finally:
                with open(filename, "w") as fh:
                    fh.write(source)
                # mutant .pyc must not outlive the restore
                _invalidate_bytecode(filename)
                _active_file[0] = None
            costs.update(durations)
            counts[status] += 1
            update_mutant_status(
                file_to_mutate=filename, mutation_id=mutation_id,
                status=status, tests_hash=tests_hash)
            unreaped = 0
            try:
                while True:
                    done_pid, _st = os.waitpid(-1, os.WNOHANG)
                    if done_pid <= 0:
                        break
                    unreaped += 1
            except ChildProcessError:
                pass
            check_unreaped(unreaped)
            print(f"enhanced-mutant {filename}:"
                  f"{mutation_id.line_number + 1}:{mutation_id.index} "
                  f"status={status} done={done}/{total} "
                  f"elapsed_s={time.monotonic() - start:.3f}",
                  flush=True)
    print(f"enhanced-done total={total} counts={counts} hash={enum_hash}", flush=True)
    remaining = untested_remaining(mutations_by_file, opts["paths"], cached_statuses_exact, tests_hash)
    code = _untested_code(remaining)
    if counts["bad_survived"]:
        code |= 2
    if counts["bad_timeout"]:
        code |= 4
    if counts["ok_suspicious"]:
        code |= 8
    return code



# --- #431 executable verdict-identity gate vs mutmut 2.5.1 ---
# Committed expected hash of the per-mutant status rows below;
# a verdict flip anywhere reds REJECT enhanced-verdict-identity.
VERDICT_IDENTITY_HASH = (
    "d6ce11ae460e29aae6c254b5ae50e15f19be9d10b366ceb903a6aab155dd0f21")


def _verdict_identity_fixture(td):
    lines = []
    for i in range(8):
        lines.append(
            f"def f{i}(a):\n"
            f"    x = (a + {i + 2}) * 3 - 1\n"
            f"    if a > {i} and a != 99:\n"
            f"        return x + {i + 1}\n"
            f"    return x - {i + 3}\n")
    lines.append("def equiv():\n    return 1\n")
    source = "".join(lines)
    with open(os.path.join(td, "target.py"), "w") as fh:
        fh.write(source)
    tests = "import target\n\n\ndef test_all():\n"
    for i in range(8):
        for a in (i - 1, i, i + 1):
            x = (a + i + 2) * 3 - 1
            expected = x + i + 1 if a > i else x - (i + 3)
            tests += f"    assert target.f{i}({a}) == {expected}\n"
    with open(os.path.join(td, "test_target.py"), "w") as fh:
        fh.write(tests)
    # reference test command: same assertions, plain interpreter;
    # AssertionError exits 1, which mutmut counts killed exactly
    # as the runner wrapper maps a pytest failure to 1
    with open(os.path.join(td, "check.py"), "w") as fh:
        fh.write("import test_target\ntest_target.test_all()\n")
    return source


def _verdict_identity_rows(reference, statuses):
    if len(reference) < 100 or len(statuses) != len(reference):
        raise RuntimeError(
            f"REJECT enhanced-verdict-identity "
            f"reference={len(reference)} enhanced={len(statuses)}")
    return [row[:-1] + (status,)
            for row, status in zip(reference, statuses)]


def verdict_identity_gate(expected_hash=None):
    """Run 100+ synthetic mutants through mutmut 2.5.1
    run_mutation (reference) and this enhanced engine, compare
    per-mutant statuses exact, hash-check against the committed
    hash. Returns the enhanced rows. Baseline pinned at 10s on
    both sides so no timeout/suspicious timing shape can drift
    the comparison; those shapes are pinned separately."""
    import contextlib
    import io
    import shlex
    import sqlite3
    import mutmut
    saved = os.getcwd()
    with tempfile.TemporaryDirectory() as ref_td, \
            tempfile.TemporaryDirectory() as enh_td:
        source = _verdict_identity_fixture(ref_td)
        _verdict_identity_fixture(enh_td)
        # reference first, in its own cache: a cache bound to a
        # previous directory would serve stale statuses
        os.chdir(ref_td)
        # stale .pyc must never mask a reference mutant either
        os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
        real_config = mutmut.mutmut_config
        mutmut.mutmut_config = None
        try:
            import mutmut.cache as _cache
            bound = getattr(
                getattr(_cache.db.provider, "pool", None),
                "filename", None)
            if bound != os.path.abspath(".mutmut-cache"):
                import importlib
                importlib.reload(_cache)
            config = mutmut.Config(
                swallow_output=True,
                test_command=shlex.quote(sys.executable)
                + " check.py",
                covered_lines_by_filename=None,
                baseline_time_elapsed=10.0, test_time_multiplier=2.0,
                test_time_base=0.0, dict_synonyms=[""], total=999,
                using_testmon=False, tests_dirs=["."],
                hash_of_tests="verdict-identity", post_mutation=None,
                pre_mutation=None, coverage_data=None,
                paths_to_mutate=["target.py"],
                mutation_types_to_apply=set(mutmut.mutations_by_type),
                no_progress=True, ci=False, rerun_all=False)
            config._default_test_command = config.test_command
            from mutmut.cache import update_line_numbers
            update_line_numbers("target.py")
            by_file = {}
            mutmut.add_mutations_by_file(
                by_file, "target.py", [""], config)
            reference = []
            for mutation_id in by_file["target.py"]:
                ctx = mutmut.Context(
                    mutation_id=mutation_id, filename="target.py",
                    dict_synonyms=[""], config=config,
                    source=source, index=0)
                reference.append((
                    "target.py", mutation_id.line_number,
                    mutation_id.index, mutation_id.line,
                    mutmut.run_mutation(ctx, lambda _line: None)))
        finally:
            mutmut.mutmut_config = real_config
            os.chdir(saved)
        # enhanced engine on the identical fixture
        os.chdir(enh_td)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                main_enhanced(
                    ["--paths-to-mutate", "target.py",
                     "--tests-dir", ".", "--test-files",
                     "test_target.py", "--baseline-s", "10"])
            con = sqlite3.connect(".mutmut-cache")
            statuses = [row[0] for row in con.execute(
                "SELECT status FROM Mutant ORDER BY id")]
            con.close()
        finally:
            os.chdir(saved)
    rows = _verdict_identity_rows(reference, statuses)
    check_identity("verdict", enumeration_hash(reference),
                   enumeration_hash(rows))
    check_identity("verdict",
                   expected_hash or VERDICT_IDENTITY_HASH,
                   enumeration_hash(rows))
    counts = {}
    for row in rows:
        counts[row[-1]] = counts.get(row[-1], 0) + 1
    print(f"verdict-identity mutants={len(rows)} counts={counts} "
          f"hash={enumeration_hash(rows)}", flush=True)
    return rows


def main(argv):
    if argv and argv[0] == "--verdict-identity-gate":
        if len(argv) != 1:
            print(f"REJECT enhanced-arg arg={argv[1]!r}", flush=True)
            return 1
        try:
            verdict_identity_gate()
            return 0
        except RuntimeError as e:
            print(str(e), flush=True)
            return 1
    if argv and argv[0] == "--enhanced":
        if _cli_entry[0] and \
                "ENHANCED_SHARD_MARKER" not in os.environ:
            # re-exec once with the ownership marker in the
            # initial environment: a runtime-added marker is
            # invisible in fork-only descendants' /proc
            # environ, an initial-env marker is inherited by
            # every fork descendant (cubic #433 P1)
            _ensure_shard_marker()
            os.execv(sys.executable,
                     [sys.executable,
                      os.path.abspath(__file__)] + sys.argv[1:])
        try:
            return main_enhanced(argv[1:])
        except RuntimeError as e:
            print(str(e), flush=True)
            return 1
    p = None

    def _on_term(signum, frame):
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        signal.signal(signal.SIGINT, signal.SIG_DFL)
        if p is not None:
            _terminate(p)
        raise SystemExit(1)

    olds = {s: signal.signal(s, _on_term)
            for s in (signal.SIGTERM, signal.SIGINT)}
    try:
        # block delivery across Popen: a SIGTERM landing after
        # pytest creation but before p assignment would take
        # the p-is-None branch and orphan the session (cubic)
        mask = signal.pthread_sigmask(
            signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT})
        try:
            p = subprocess.Popen(
                [sys.executable, "-m", "pytest", "-x", "-q",
                 "-p", "no:cacheprovider"]
                + (list(argv) if argv else list(TEST_FILES)),
                start_new_session=True,
                preexec_fn=lambda: signal.pthread_sigmask(
                    signal.SIG_UNBLOCK,
                    {signal.SIGTERM, signal.SIGINT}))
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, mask)
        try:
            rc = p.wait(timeout=300)
        except subprocess.TimeoutExpired:
            _terminate(p)
            rc = 1
    finally:
        for sig, old in olds.items():
            signal.signal(sig, old)
    return map_exit(rc)



def _protected_pids(proc_root="/proc"):
    """Pids the orphan sweep must never SIGKILL (#467): an
    independent union, so no single mutant can unprotect
    the wrapper -- getpid/getppid/getsid/getpgid, the stat
    ancestor chain (_ancestor_pids), and a second ancestor
    chain parsed from /proc/<pid>/status PPid lines. The
    shard4 wrapper died when the stat ppid parse was the
    sole exclusion and a mutant broke it. Defined after
    main() so pinned survivor line numbers above do not
    shift; module load defines it before any sweep runs."""
    protected = {os.getpid(), os.getppid()}
    for fn in (os.getsid, os.getpgid):
        try:
            protected.add(fn(0))
        except OSError:
            pass
    protected |= _ancestor_pids(proc_root)
    pid = os.getpid()
    seen = set()
    while pid > 1 and pid not in seen:
        seen.add(pid)
        parent = None
        try:
            with open(os.path.join(
                    proc_root, str(pid), "status")) as fh:
                for line in fh:
                    if line.startswith("PPid:"):
                        parent = int(line.split()[1])
                        break
        except Exception:
            break
        if parent is None:
            break
        protected.add(parent)
        pid = parent
    protected.discard(0)
    return protected


def _worker_death(status):
    """Named worker death for REJECT lines (#467): the
    signal or exit code, never a bare status integer."""
    if os.WIFSIGNALED(status):
        num = os.WTERMSIG(status)
        try:
            name = signal.Signals(num).name
        except ValueError:
            name = f"SIG{num}"
        return f"signal={name}({num})"
    if os.WIFEXITED(status):
        return f"exit={os.WEXITSTATUS(status)}"
    return f"status={status}"


def cached_statuses_exact(filename, mutations, tests_hash,
                          cache_path=".mutmut-cache"):
    """#477: mutmut 2.5.1 get_cached_mutation_statuses keys
    its Line cache by line TEXT, so an owned mutant whose
    line duplicates an earlier non-owned line reads back
    skipped (pre-marked), is counted skipped and never
    tested; its DB row stays untested and diag un= never
    reaches 0 (smoke 53090049794 shard 0 diag 430/448
    un=18 vs enhanced-done owned 430, false shard-dead
    killed shard 1 unfinished). Read statuses exact by
    (line_number, index); hash rule mirrors mutmut: killed
    stays killed, any other status under a mismatched
    tests hash reads untested, missing row untested."""
    import sqlite3
    try:
        con = sqlite3.connect(
            f"file:{cache_path}?mode=ro", uri=True)
    except sqlite3.OperationalError:
        raise RuntimeError(
            f"REJECT enhanced-cache-missing path={cache_path!r}"
        ) from None
    try:
        rows = con.execute(
            "SELECT l.line_number, m.\"index\", m.status, "
            "m.tested_against_hash FROM Mutant m "
            "JOIN Line l ON m.line = l.id "
            "JOIN SourceFile sf ON l.sourcefile = sf.id "
            "WHERE sf.filename = ?", (filename,)).fetchall()
    except sqlite3.DatabaseError:
        raise RuntimeError(
            f"REJECT enhanced-cache-unreadable path={cache_path!r}") from None
    finally:
        con.close()
    by_key = {(ln, idx): (status, tested)
              for ln, idx, status, tested in rows}
    result = {}
    for mutation_id in mutations:
        status, tested = by_key.get(
            (mutation_id.line_number, mutation_id.index),
            ("untested", ""))
        if status not in ("ok_killed", "bad_survived",
                          "ok_suspicious", "bad_timeout",
                          "skipped") or (status != "ok_killed"
                                         and tested != tests_hash):
            status = "untested"
        result[mutation_id] = status
    return result


def untested_remaining(mutations_by_file, paths, get_cached,
                       tests_hash):
    """#477 terminal reconciliation: mutants still untested
    after the loop, exact by (file, line_number, index).
    A completed shard whose diag owned count differs from
    enhanced-done owned rejects by name in the shard out,
    never a silent rc0 mismatch (smoke 53090049794)."""
    remaining = []
    for filename in paths:
        cached = get_cached(filename,
                            mutations_by_file[filename],
                            tests_hash)
        for mutation_id in mutations_by_file[filename]:
            if cached.get(mutation_id, "untested") == "untested":
                remaining.append((filename,
                                  mutation_id.line_number,
                                  mutation_id.index))
    return remaining


def _untested_code(remaining):
    """#477: terminal mismatch rejects by name, code 16."""
    if not remaining:
        return 0
    print(f"REJECT enhanced-untested-remaining "
          f"count={len(remaining)} "
          f"first={remaining[0][0]}:"
          f"{remaining[0][1] + 1}:{remaining[0][2]}",
          flush=True)
    return 16


def premark_non_owned(mutations_by_file, paths, get_cached,
                      update, tests_hash, shard_env=None):
    """#477: mark every non-owned untested mutant skipped
    right after enumeration, before any testing. Diag then
    reads un= as owned-unmeasured only and done/total as the
    enhanced-done owned denominator at every heartbeat;
    interleaved skip-marking inflated the last-finishing
    shard (proof 52402077344 diag 331/632 un=301 vs owned
    338, false shard-stalled, dead-shard remainder masked).
    Cached rows are never overwritten (resume exact); an
    empty shard env owns everything and marks nothing."""
    env = os.environ.get("MUTMUT_SHARD", "") \
        if shard_env is None else str(shard_env or "")
    if env == "":
        return 0
    parts = env.split("/")
    try:
        if len(parts) != 2:
            raise ValueError(env)
        shard, total = int(parts[0]), int(parts[1])
        if str(shard) != parts[0] or str(total) != parts[1] \
                or not 0 <= shard < total:
            raise ValueError(env)
    except ValueError:
        raise ValueError(
            f"REJECT mutmut-shard-invalid MUTMUT_SHARD={env!r}"
        ) from None
    marked = 0
    for filename in paths:
        ids = mutations_by_file[filename]
        cached = get_cached(filename, ids, tests_hash)
        for mutation_id in ids:
            if cached.get(mutation_id, "untested") == "untested" \
                    and mutation_id.line_number % total != shard:
                update(file_to_mutate=filename,
                       mutation_id=mutation_id,
                       status="skipped", tests_hash=tests_hash)
                marked += 1
    return marked


if __name__ == "__main__":
    _cli_entry[0] = True
    sys.exit(main(sys.argv[1:]))
