"""#431 enhanced Python mutant execution engine.

Muhammad switch decision 2026-12-27: replace the `mutmut run`
launch in mutmut-parallel.yml with this engine, entered through
tools/mutmut_runner.py --enhanced. Measured basis: pytest
startup+collect+report and mutmut per-mutant reparse dominated
per-mutant cost, and proof 52057864855 group2 died on process
multiplication (REJECT mutmut-memory-guard our136>128).

Three mechanisms, verdicts identical to mutmut 2.5.1:
(1) fork-worker: the parent imports pytest once per shard and
forks exactly one child per mutant (fixed pool bound 1 live
child, reaped before the next fork, no accumulation); the child
runs pytest.main in-process on the mutated file written to disk.
(2) cheapest-test-first: covering tests ordered by measured
cost (baseline durations, then adaptive per-test durations
reported by each child), fail-fast -x, unknown costs last.
(3) held AST: parso parses each file once, mutation sites are
captured in mutmut traversal order, apply/revert happens on the
held tree, no reparse per mutant.

Enumeration identity: traversal, exclusion (pragma + coverage),
index assignment and mutation functions are mutmut 2.5.1's own
(mutations_by_type imported, never reimplemented), captured in
ALL mode exactly as list_mutations walks, then each site's new
value is recomputed on the pristine held tree so the applied
diff is mutmut's single-mutant diff. The .mutmut-cache schema,
register/resume semantics, hash_of_tests, status strings, exit
code bit-or and checkpoint format are mutmut's, so merge,
checkpoint, shard-liveness, memory-guard, heartbeat/diag,
Grafana ship/prove and exact accounting guards are preserved
unchanged around the launch.

Per-mutant timeout mirrors mutmut: baseline*10 is the timeout
verdict, the 300s runner cap kills as killed. A child crash
(signal / no result) is named REJECT enhanced-worker-crash and
verdicted killed, mirroring the runner's nonzero mapping; a
baseline crash rejects the shard. Ins has no role.
"""
import hashlib
import json
import os
import pickle
import shlex
import signal
import sqlite3
import sys
import time

TEST_FILES = (
    "clean/test_log_agent.py",
    "tools/test_mutmut_parallel_plan.py",
    "tools/test_governance_gate.py",
    "tools/test_tools.py",
    "tools/test_mutmut_grafana.py",
)
RUNNER_CAP_S = 300
STATUSES = ("ok_killed", "bad_survived", "ok_suspicious",
            "bad_timeout", "skipped", "untested")


def order_tests(nodeids, costs):
    """Cheapest measured cost first, unknown costs last, stable."""
    return [n for _i, n in sorted(
        enumerate(nodeids),
        key=lambda p: (costs.get(p[1]) is None,
                       costs.get(p[1]) or 0.0, p[0]))]


def check_ordering(nodeids, costs):
    if list(nodeids) != order_tests(nodeids, costs):
        raise ValueError(
            "REJECT enhanced-ordering-expensive-first "
            f"order={list(nodeids)} costs={costs}")


def verdict_for(survived, elapsed, baseline, multiplier=2.0,
                base=0.0, timed_out=False):
    """mutmut run_mutation verdict mapping, exact."""
    if timed_out:
        return "bad_timeout"
    if not survived and elapsed > base + baseline * multiplier:
        return "ok_suspicious"
    return "bad_survived" if survived else "ok_killed"


def identity_hash(rows):
    return hashlib.sha256(
        json.dumps(rows, sort_keys=True).encode()).hexdigest()


def check_enumeration_identity(expected, actual):
    if [tuple(r) for r in expected] != [tuple(r) for r in actual]:
        raise ValueError(
            "REJECT enhanced-enumeration-identity "
            f"expected={identity_hash([list(r) for r in expected])} "
            f"actual={identity_hash([list(r) for r in actual])}")


def check_verdict_identity(expected, actual):
    if dict(expected) != dict(actual):
        raise ValueError(
            "REJECT enhanced-verdict-identity "
            f"expected={identity_hash(sorted(expected.items()))} "
            f"actual={identity_hash(sorted(actual.items()))}")


class Site:
    __slots__ = ("filename", "line", "line_number", "index",
                 "node", "key", "old", "new", "stack", "alt_pos",
                 "mutation")

    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


class HeldFile:
    """One parso parse per file; sites captured in mutmut ALL
    traversal order; apply/revert on the held tree.

    covered_lines: None = no coverage filtering, False = file
    unmeasured under --use-coverage (every line excluded, as
    mutmut should_exclude), else a set of 1-based covered lines.
    """

    def __init__(self, filename, source, dict_synonyms=None,
                 covered_lines=None):
        from parso import parse
        if source and not source.endswith("\n"):
            source += "\n"
            self._strip_newline = True
        else:
            self._strip_newline = False
        self.filename = filename
        self.source = source
        self.lines = source.split("\n")
        self.dict_synonyms = list(dict_synonyms or []) + ["dict"]
        self.covered_lines = covered_lines
        self.pragma_lines = {
            i for i, line in enumerate(self.lines)
            if "# pragma:" in line
            and "no mutate" in line.partition("# pragma:")[-1]}
        self.tree = parse(source, error_recovery=False)
        self.sites = []
        self._line_index = 0
        self._index = 0
        self._stack = []
        self._walk_list(self.tree)
        self._recompute_pristine()

    def _excluded(self):
        if self._line_index in self.pragma_lines:
            return True
        if self.covered_lines is False:
            return True
        if self.covered_lines is not None and \
                self._line_index + 1 not in self.covered_lines:
            return True
        return False

    def _walk_list(self, node):
        return_annotation = False
        for child in node.children:
            if child.type == "operator" and child.value == "->":
                return_annotation = True
            if return_annotation and child.type == "operator" \
                    and child.value == ":":
                return_annotation = False
            if return_annotation:
                continue
            self._walk(child)

    def _walk(self, node):
        from mutmut import dunder_whitelist, mutations_by_type
        self._stack.append(node)
        try:
            if node.type in ("tfpdef", "import_from", "import_name"):
                return
            if node.type == "atom_expr" and node.children and \
                    node.children[0].type == "name" and \
                    node.children[0].value == "__import__":
                return
            if node.start_pos[0] - 1 != self._line_index:
                self._line_index = node.start_pos[0] - 1
                self._index = 0
            if node.type == "expr_stmt":
                first = node.children[0]
                if first.type == "name" and \
                        first.value.startswith("__") and \
                        first.value.endswith("__") and \
                        first.value[2:-2] in dunder_whitelist:
                    return
            if node.type == "annassign" and len(node.children) == 2:
                return
            if hasattr(node, "children"):
                self._walk_list(node)
            mutation = mutations_by_type.get(node.type)
            if mutation is None:
                return
            for key, fn in sorted(mutation.items()):
                old = getattr(node, key)
                if self._excluded():
                    continue
                new = fn(context=self._context(), node=node,
                         value=getattr(node, "value", None),
                         children=getattr(node, "children", None))
                if isinstance(new, list) and \
                        not isinstance(old, list):
                    new_list = new
                else:
                    new_list = [new]
                for alt_pos, cand in enumerate(reversed(new_list)):
                    if cand is not None and cand != old:
                        self.sites.append(Site(
                            filename=self.filename,
                            line=self.lines[self._line_index],
                            line_number=self._line_index,
                            index=self._index, node=node, key=key,
                            old=old, new=cand,
                            stack=tuple(self._stack),
                            alt_pos=alt_pos, mutation=fn))
                        setattr(node, key, cand)
                        self._index += 1
        finally:
            self._stack.pop()

    def _context(self):
        # mutmut mutation functions read context.stack and
        # context.dict_synonyms only (argument_mutation).
        return self

    @property
    def stack(self):
        return self._stack

    def _recompute_pristine(self):
        # Revert every captured mutation, then recompute each
        # site's new value on the pristine tree so the applied
        # diff equals mutmut's single-mutant diff (ALL-mode
        # capture can see already-mutated children).
        for site in reversed(self.sites):
            setattr(site.node, site.key, site.old)
        for site in self.sites:
            self._stack = list(site.stack)
            try:
                new = site.mutation(
                    context=self, node=site.node,
                    value=getattr(site.node, "value", None),
                    children=getattr(site.node, "children", None))
            finally:
                self._stack = []
            if isinstance(new, list) and \
                    not isinstance(site.old, list):
                cands = list(reversed(new))
                cand = cands[site.alt_pos] \
                    if site.alt_pos < len(cands) else None
            else:
                cand = new
            if cand is not None and cand != site.old:
                site.new = cand

    def mutated_source(self, site):
        setattr(site.node, site.key, site.new)
        try:
            code = self.tree.get_code().replace(" not not ", " ")
        finally:
            setattr(site.node, site.key, site.old)
        if self._strip_newline and code.endswith("\n"):
            code = code[:-1]
        return code


def enumeration_rows(held):
    return [(site.filename, site.line_number, site.index,
             site.line,
             hashlib.sha256(
                 held.mutated_source(site).encode()).hexdigest())
            for site in held.sites]


class ForkPool:
    """Fixed pool bound: exactly one live child, reaped before
    the next fork. run(fn, timeout) -> (result, timed_out,
    crash); crash is the wait status when the child died by
    signal or produced no result."""

    def __init__(self, max_live=1):
        self.max_live = max_live
        self.live = 0
        self.max_live_seen = 0
        self._child_pid = None

    def check_bound(self):
        if self.live >= self.max_live:
            raise ValueError(
                "REJECT enhanced-fork-pool-accumulation "
                f"live={self.live} bound={self.max_live}")

    def kill_child(self, sig=signal.SIGTERM):
        if self._child_pid is not None:
            try:
                os.killpg(self._child_pid, sig)
            except (ProcessLookupError, PermissionError):
                try:
                    os.kill(self._child_pid, sig)
                except ProcessLookupError:
                    pass

    def run(self, fn, timeout):
        self.check_bound()
        read_fd, write_fd = os.pipe()
        # block delivery across fork + _child_pid publication:
        # a SIGTERM landing in that window would run the engine
        # handler with _child_pid still None and orphan the
        # child session (cubic P1, PR #432)
        mask = signal.pthread_sigmask(
            signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT})
        try:
            pid = os.fork()
        except BaseException:
            signal.pthread_sigmask(signal.SIG_SETMASK, mask)
            raise
        if pid == 0:  # child
            signal.pthread_sigmask(signal.SIG_SETMASK, mask)
            try:
                os.close(read_fd)
                os.setsid()
                for sig in (signal.SIGTERM, signal.SIGINT):
                    signal.signal(sig, signal.SIG_DFL)
                result = fn()
                data = pickle.dumps(result)
                os.write(write_fd, data)
            except BaseException:
                os._exit(70)
            os._exit(0)
        os.close(write_fd)
        self.live += 1
        self.max_live_seen = max(self.max_live_seen, self.live)
        self._child_pid = pid
        signal.pthread_sigmask(signal.SIG_SETMASK, mask)
        deadline = time.monotonic() + timeout
        timed_out = False
        status = None
        try:
            while True:
                done, status = os.waitpid(pid, os.WNOHANG)
                if done:
                    break
                if time.monotonic() >= deadline:
                    timed_out = True
                    self.kill_child(signal.SIGKILL)
                    _done, status = os.waitpid(pid, 0)
                    break
                time.sleep(0.005)
        finally:
            self.live -= 1
            self._child_pid = None
        chunks = []
        os.set_blocking(read_fd, False)
        try:
            while True:
                chunk = os.read(read_fd, 65536)
                if not chunk:
                    break
                chunks.append(chunk)
        except BlockingIOError:
            pass
        os.close(read_fd)
        if timed_out:
            return None, True, None
        if not os.WIFEXITED(status) or os.WEXITSTATUS(status) != 0 \
                or not chunks:
            return None, False, status
        return pickle.loads(b"".join(chunks)), False, None


_CACHE_DDL = (
    'CREATE TABLE IF NOT EXISTS "MiscData" (\n'
    '  "key" TEXT NOT NULL PRIMARY KEY,\n'
    '  "value" TEXT NOT NULL\n)',
    'CREATE TABLE IF NOT EXISTS "SourceFile" (\n'
    '  "id" INTEGER PRIMARY KEY AUTOINCREMENT,\n'
    '  "filename" TEXT NOT NULL,\n'
    '  "hash" TEXT NOT NULL\n)',
    'CREATE TABLE IF NOT EXISTS "Line" (\n'
    '  "id" INTEGER PRIMARY KEY AUTOINCREMENT,\n'
    '  "sourcefile" INTEGER NOT NULL REFERENCES "SourceFile" '
    '("id") ON DELETE CASCADE,\n'
    '  "line" TEXT NOT NULL,\n'
    '  "line_number" INTEGER NOT NULL\n)',
    'CREATE TABLE IF NOT EXISTS "Mutant" (\n'
    '  "id" INTEGER PRIMARY KEY AUTOINCREMENT,\n'
    '  "line" INTEGER NOT NULL REFERENCES "Line" ("id") '
    'ON DELETE CASCADE,\n'
    '  "index" INTEGER NOT NULL,\n'
    '  "tested_against_hash" TEXT NOT NULL,\n'
    '  "status" TEXT NOT NULL\n)',
    'CREATE INDEX IF NOT EXISTS "idx_line__sourcefile" '
    'ON "Line" ("sourcefile")',
    'CREATE INDEX IF NOT EXISTS "idx_mutant__line" '
    'ON "Mutant" ("line")',
)


class Cache:
    """mutmut 2.5.1 .mutmut-cache, same schema and register /
    resume semantics, written with sqlite3 directly."""

    def __init__(self, path):
        self.con = sqlite3.connect(path)
        self.con.execute("PRAGMA busy_timeout=30000")
        for ddl in _CACHE_DDL:
            self.con.execute(ddl)
        row = self.con.execute(
            'SELECT value FROM "MiscData" WHERE key=?',
            ("version",)).fetchone()
        if row is not None and row[0] != "4":
            print("mutmut cache is out of date, clearing it...")
            for table in ("Mutant", "Line", "SourceFile", "MiscData"):
                self.con.execute(f'DROP TABLE IF EXISTS "{table}"')
            for ddl in _CACHE_DDL:
                self.con.execute(ddl)
        self.set_misc("version", "4")
        self.con.commit()

    def get_misc(self, key):
        row = self.con.execute(
            'SELECT value FROM "MiscData" WHERE key=?',
            (key,)).fetchone()
        return row[0] if row else None

    def set_misc(self, key, value):
        self.con.execute(
            'INSERT INTO "MiscData" (key, value) VALUES (?, ?) '
            'ON CONFLICT(key) DO UPDATE SET value=excluded.value',
            (key, value))

    def _sourcefile(self, filename):
        row = self.con.execute(
            'SELECT id, hash FROM "SourceFile" WHERE filename=?',
            (filename,)).fetchone()
        if row is None:
            cur = self.con.execute(
                'INSERT INTO "SourceFile" (filename, hash) '
                'VALUES (?, ?)', (filename, ""))
            return cur.lastrowid, ""
        return row

    def update_line_numbers(self, filename):
        from difflib import SequenceMatcher
        file_hash = _hash_of(filename)
        sf_id, sf_hash = self._sourcefile(filename)
        if file_hash == sf_hash:
            self.con.commit()
            return
        cached = self.con.execute(
            'SELECT id, line, line_number FROM "Line" '
            'WHERE sourcefile=? ORDER BY line_number',
            (sf_id,)).fetchall()
        with open(filename) as fh:
            existing = [line.strip("\n") for line in fh]
        if not cached:
            self.con.executemany(
                'INSERT INTO "Line" (sourcefile, line, line_number) '
                'VALUES (?, ?, ?)',
                [(sf_id, line, i) for i, line in enumerate(existing)])
            self.con.commit()
            return
        cached_lines = [row[1] for row in cached]
        matcher = SequenceMatcher(a=cached_lines, b=existing)
        for tag, a1, a2, b1, b2 in matcher.get_opcodes():
            if tag == "equal":
                for off in range(a2 - a1):
                    if a1 + off != b1 + off:
                        self.con.execute(
                            'UPDATE "Line" SET line_number=? '
                            'WHERE id=?',
                            (b1 + off, cached[a1 + off][0]))
            elif tag in ("delete", "replace"):
                for off in range(a2 - a1):
                    self.con.execute(
                        'DELETE FROM "Line" WHERE id=?',
                        (cached[a1 + off][0],))
                if tag == "replace":
                    for off in range(b2 - b1):
                        self.con.execute(
                            'INSERT INTO "Line" (sourcefile, line, '
                            'line_number) VALUES (?, ?, ?)',
                            (sf_id, existing[b1 + off], b1 + off))
            elif tag == "insert":
                for off in range(b2 - b1):
                    self.con.execute(
                        'INSERT INTO "Line" (sourcefile, line, '
                        'line_number) VALUES (?, ?, ?)',
                        (sf_id, existing[b1 + off], b1 + off))
        # hash stays stale until register() inserts the new
        # sites and marks it current; marking it here made
        # register() return early after a source edit, leaving
        # new sites unregistered (cubic P1, PR #432)
        self.con.commit()

    def register(self, filename, sites):
        file_hash = _hash_of(filename)
        sf_id, sf_hash = self._sourcefile(filename)
        if file_hash == sf_hash:
            self.con.commit()
            return
        for site in sites:
            row = self.con.execute(
                'SELECT id FROM "Line" WHERE sourcefile=? AND '
                'line=? AND line_number=?',
                (sf_id, site.line, site.line_number)).fetchone()
            if row is None:
                raise ValueError(
                    f"Obtained null line for mutation_id: {site}")
            exists = self.con.execute(
                'SELECT id FROM "Mutant" WHERE line=? AND "index"=?',
                (row[0], site.index)).fetchone()
            if exists is None:
                self.con.execute(
                    'INSERT INTO "Mutant" (line, "index", '
                    'tested_against_hash, status) VALUES (?, ?, ?, ?)',
                    (row[0], site.index, "", "untested"))
        self.con.execute(
            'UPDATE "SourceFile" SET hash=? WHERE id=?',
            (file_hash, sf_id))
        self.con.commit()

    def _mutant_row(self, site):
        return self.con.execute(
            'SELECT m.id, m.status, m.tested_against_hash '
            'FROM "Mutant" m JOIN "Line" l ON m.line=l.id '
            'JOIN "SourceFile" s ON l.sourcefile=s.id '
            'WHERE s.filename=? AND l.line=? AND '
            'l.line_number=? AND m."index"=?',
            (site.filename, site.line, site.line_number,
             site.index)).fetchone()

    def cached_status(self, site, tests_hash):
        row = self._mutant_row(site)
        if row is None:
            return "untested"
        _mid, status, tested = row
        if status == "ok_killed":
            return status
        if tested != tests_hash or tested == "NO TESTS FOUND" \
                or tests_hash == "NO TESTS FOUND":
            return "untested"
        return status

    def update_status(self, site, status, tests_hash):
        row = self._mutant_row(site)
        self.con.execute(
            'UPDATE "Mutant" SET status=?, tested_against_hash=? '
            'WHERE id=?', (status, tests_hash, row[0]))
        self.con.commit()


def _hash_of(filename):
    with open(filename, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def hash_of_tests(tests_dirs):
    m = hashlib.sha256()
    found = False
    for tests_dir in tests_dirs:
        for root, _dirs, files in os.walk(tests_dir):
            for filename in files:
                if not filename.endswith(".py"):
                    continue
                if not filename.startswith("test") and \
                        not filename.endswith("_tests.py") and \
                        "test" not in root:
                    continue
                with open(os.path.join(root, filename), "rb") as fh:
                    m.update(fh.read())
                found = True
    return m.hexdigest() if found else "NO TESTS FOUND"


def _read_coverage(cwd):
    from coverage import Coverage
    cov = Coverage(os.path.join(cwd, ".coverage"))
    cov.load()
    data = cov.get_data()
    return {fp: data.contexts_by_lineno(fp)
            for fp in data.measured_files()}


class _Durations:
    """pytest plugin: per-test durations for cheapest-first."""

    def __init__(self):
        self.durations = {}

    def pytest_runtest_logreport(self, report):
        self.durations[report.nodeid] = \
            self.durations.get(report.nodeid, 0.0) + report.duration


def _child_pytest(cwd, args, purge_paths):
    """Runs in the forked child only."""
    os.chdir(cwd)
    if cwd not in sys.path:
        sys.path.insert(0, cwd)
    # The parent imported mutmut_config (selection logic, as
    # mutmut's worker does); tests must see the mutated file on
    # disk, never the parent's copy, so purge every module
    # loaded from a mutated path before pytest imports tests.
    for name, module in list(sys.modules.items()):
        path = getattr(module, "__file__", None)
        if path and os.path.abspath(path) in purge_paths:
            del sys.modules[name]
    import pytest
    plugin = _Durations()
    out_path = os.path.join(cwd, ".enhanced-child.out")
    fd = os.open(out_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
    os.dup2(fd, 1)
    os.dup2(fd, 2)
    # rebind: a redirected parent sys.stdout (StringIO in
    # tests) would otherwise swallow pytest output in the
    # child and the output file would stay empty
    sys.stdout = open(1, "w", closefd=False)
    sys.stderr = open(2, "w", closefd=False)
    rc = pytest.main(
        ["-x", "-q", "-p", "no:cacheprovider"] + list(args),
        plugins=[plugin])
    # fork child exits via os._exit: flush or the pytest
    # summary stays in the buffered writer and the child
    # output file holds only the progress dot
    sys.stdout.flush()
    sys.stderr.flush()
    os.fsync(fd)
    return {"rc": int(rc), "durations": plugin.durations}


def _dump_child_out(cwd):
    # per-mutant pytest output stays in .enhanced-child.out
    # (inherited stdout would flood the shard log); surface
    # its tail when a child crashes or baseline fails so
    # collection errors/tracebacks reach the live log
    # (cubic P2, PR #432)
    try:
        with open(os.path.join(cwd, ".enhanced-child.out"),
                  "rb") as fh:
            # bounded tail read: a noisy failing test cannot
            # exhaust the shard parent (cubic P2, PR #432)
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 4000))
            tail = fh.read().decode("utf-8", "replace")
    except OSError:
        return
    # redact credential-shaped env values before the tail
    # reaches the shard log (cubic P1, PR #432)
    for key, value in os.environ.items():
        if len(value) >= 8 and any(
                word in key.upper() for word in
                ("TOKEN", "SECRET", "PASSWORD", "API_KEY")):
            tail = tail.replace(value, "[redacted]")
    if tail.strip():
        print("enhanced child output tail:\n" + tail, flush=True)


def _selection(mutmut_config, site, coverage_data, shard_env):
    """Covering nodeids via mutmut_config.pre_mutation exactly
    as mutmut calls it; (skip, nodeids)."""
    if mutmut_config is None:
        return False, []

    class _Config:
        pass

    class _Context:
        pass

    context = _Context()
    context.current_line_index = site.line_number
    context.filename = site.filename
    context.skip = False
    context.config = _Config()
    context.config.coverage_data = coverage_data
    context.config.test_command = "python3 /tmp/mutmut_runner.py"
    os.environ["MUTMUT_SHARD"] = shard_env
    mutmut_config.pre_mutation(context=context)
    if context.skip:
        return True, []
    appended = context.config.test_command[
        len("python3 /tmp/mutmut_runner.py"):]
    return False, shlex.split(appended)


def run_engine(paths, tests_dirs, cwd=".", use_coverage=False,
               rerun_all=False, shard_env="", test_files=None,
               dict_synonyms=None, multiplier=2.0, base=0.0,
               baseline_override=None):
    cwd = os.path.abspath(cwd)
    test_files = list(test_files or TEST_FILES)
    pool = ForkPool()
    state = {"file": None, "original": None}

    def _on_term(signum, frame):
        pool.kill_child(signal.SIGTERM)
        if state["file"] is not None:
            with open(state["file"], "wb") as fh:
                fh.write(state["original"])
        raise SystemExit(1)

    olds = {s: signal.signal(s, _on_term)
            for s in (signal.SIGTERM, signal.SIGINT)}
    try:
        return _run(pool, state, paths, tests_dirs, cwd,
                    use_coverage, rerun_all, shard_env, test_files,
                    dict_synonyms, multiplier, base,
                    baseline_override)
    finally:
        for sig, old in olds.items():
            signal.signal(sig, old)


def _run(pool, state, paths, tests_dirs, cwd, use_coverage,
         rerun_all, shard_env, test_files, dict_synonyms,
         multiplier, base, baseline_override):
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    # fork children inherit the interpreter, so the env var
    # alone does not stop mutated-module bytecode being cached
    # and then served for the restored file (same size, coarse
    # mtime); mutmut's subprocess runner got this from the env
    sys.dont_write_bytecode = True
    if cwd not in sys.path:
        sys.path.insert(0, cwd)
    try:
        import mutmut_config
    except ImportError:
        mutmut_config = None
    # parent imports pytest once per shard; forked children
    # inherit it instead of repeating pytest startup per
    # mutant (#431 acceptance; cubic P2, PR #432)
    import pytest  # noqa: F401
    coverage_data = None
    if use_coverage:
        if not os.path.exists(os.path.join(cwd, ".coverage")):
            print("REJECT enhanced-coverage-missing "
                  f"cwd={cwd}", flush=True)
            return 1
        coverage_data = _read_coverage(cwd)
        for filepath in coverage_data:
            if not os.path.exists(filepath):
                print("REJECT enhanced-coverage-filepaths "
                      f"path={filepath}", flush=True)
                return 1
    tests_hash = hash_of_tests(
        [os.path.join(cwd, d) for d in tests_dirs])
    cache = Cache(os.path.join(cwd, ".mutmut-cache"))
    held_files = []
    for filename in paths:
        with open(os.path.join(cwd, filename)) as fh:
            source = fh.read()
        covered = None
        if use_coverage:
            contexts = coverage_data.get(
                os.path.abspath(os.path.join(cwd, filename)))
            covered = set(contexts) if contexts is not None else False
        held = HeldFile(filename, source,
                        dict_synonyms=dict_synonyms,
                        covered_lines=covered)
        # cache rows key on the relative filename mutmut used
        _register_relative(cache, cwd, filename, held)
        held_files.append(held)
    total = sum(len(h.sites) for h in held_files)
    purge_paths = {os.path.abspath(os.path.join(cwd, p))
                   for p in paths}
    # baseline: fork child, full suite, durations for ordering
    start = time.monotonic()
    result, timed_out, crash = pool.run(
        lambda: _child_pytest(cwd, test_files, purge_paths),
        timeout=600)
    baseline = time.monotonic() - start
    if crash is not None or timed_out or result["rc"] != 0:
        print("REJECT enhanced-worker-crash phase=baseline "
              f"crash={crash} timed_out={timed_out} "
              f"rc={None if result is None else result['rc']}",
              flush=True)
        _dump_child_out(cwd)
        return 1
    costs = dict(result["durations"])
    if baseline_override is not None:
        baseline = baseline_override
    cache.set_misc("baseline_time_elapsed", str(baseline))
    cache.set_misc("hash_of_tests", tests_hash)
    cache.con.commit()
    print(f"enhanced baseline elapsed={baseline:.3f} "
          f"total={total} shard={shard_env or 'all'}", flush=True)
    counts = {s: 0 for s in STATUSES}
    done = 0
    cached = 0
    for held in held_files:
        for site in held.sites:
            done += 1
            status = cache.cached_status(site, tests_hash)
            if status != "untested":
                counts[status] += 1
                cached += 1
                continue
            skip, nodeids = _selection(
                mutmut_config, site, coverage_data, shard_env)
            if skip:
                status = "skipped"
                cache.update_status(site, status, tests_hash)
                counts[status] += 1
                _progress(done, total, counts, site, status, 0.0)
                continue
            selected = bool(nodeids)
            ordered = order_tests(nodeids, costs) \
                if selected else list(test_files)
            check_ordering(ordered, costs) if selected else None
            status, elapsed = _check_mutant(
                pool, state, cwd, held, site, ordered, selected,
                rerun_all, test_files, purge_paths, costs,
                baseline, multiplier, base)
            cache.update_status(site, status, tests_hash)
            counts[status] += 1
            _progress(done, total, counts, site, status, elapsed)
    print(f"enhanced {done}/{total} killed={counts['ok_killed']} "
          f"survived={counts['bad_survived']} "
          f"suspicious={counts['ok_suspicious']} "
          f"timeout={counts['bad_timeout']} "
          f"skipped={counts['skipped']} cached={cached} "
          f"max_live={pool.max_live_seen}", flush=True)
    code = 0
    if counts["bad_survived"]:
        code |= 2
    if counts["bad_timeout"]:
        code |= 4
    if counts["ok_suspicious"]:
        code |= 8
    return code


def _register_relative(cache, cwd, filename, held):
    # update_line_numbers/register read the file by path; run
    # them from cwd so SourceFile.filename stays the relative
    # path mutmut recorded (merge identity across shards).
    old = os.getcwd()
    os.chdir(cwd)
    try:
        cache.update_line_numbers(filename)
        cache.register(filename, held.sites)
    finally:
        os.chdir(old)


def _progress(done, total, counts, site, status, elapsed):
    print(f"enhanced {done}/{total} "
          f"killed={counts['ok_killed']} "
          f"survived={counts['bad_survived']} "
          f"suspicious={counts['ok_suspicious']} "
          f"timeout={counts['bad_timeout']} "
          f"skipped={counts['skipped']} "
          f"mutant={site.filename}:{site.line_number + 1}:"
          f"{site.index} status={status} "
          f"elapsed={elapsed:.3f}", flush=True)


def _check_mutant(pool, state, cwd, held, site, ordered, selected,
                  rerun_all, test_files, purge_paths, costs,
                  baseline, multiplier, base):
    path = os.path.join(cwd, site.filename)
    with open(path, "rb") as fh:
        original = fh.read()
    with open(path + ".bak", "wb") as fh:
        fh.write(original)
    state["file"] = path
    state["original"] = original
    start = time.monotonic()
    try:
        with open(path, "w") as fh:
            fh.write(held.mutated_source(site))
        survived, timed_out = _run_tests(
            pool, cwd, ordered, purge_paths, costs, baseline, site)
        if survived and selected and rerun_all and not timed_out:
            survived, timed_out = _run_tests(
                pool, cwd, list(test_files), purge_paths, costs,
                baseline, site)
    finally:
        with open(path, "wb") as fh:
            fh.write(original)
        state["file"] = None
        state["original"] = None
        try:
            os.unlink(path + ".bak")
        except FileNotFoundError:
            pass
    elapsed = time.monotonic() - start
    return verdict_for(survived, elapsed, baseline, multiplier,
                       base, timed_out=timed_out), elapsed


def _run_tests(pool, cwd, args, purge_paths, costs, baseline,
               site):
    """One fork child; (survived, timed_out). Deadline is the
    earlier of baseline*10 (timeout verdict) and the 300s
    runner cap (killed verdict, mirroring the runner)."""
    timeout_deadline = baseline * 10
    cap = min(timeout_deadline, RUNNER_CAP_S)
    result, timed_out, crash = pool.run(
        lambda: _child_pytest(cwd, args, purge_paths), timeout=cap)
    if timed_out:
        return False, timeout_deadline <= RUNNER_CAP_S
    if crash is not None:
        print("REJECT enhanced-worker-crash "
              f"mutant={site.filename}:{site.line_number + 1}:"
              f"{site.index} crash={crash} verdict=ok_killed",
              flush=True)
        _dump_child_out(cwd)
        return False, False
    costs.update(result["durations"])
    return result["rc"] == 0, False


def main(argv):
    paths = None
    tests_dirs = ["clean", "tools"]
    use_coverage = False
    rerun_all = False
    dict_synonyms = []
    test_files = None
    multiplier = 2.0
    base = 0.0
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--paths-to-mutate" and i + 1 < len(argv):
            paths = argv[i + 1].split(",")
            i += 2
        elif arg == "--tests-dir" and i + 1 < len(argv):
            tests_dirs = argv[i + 1].split(",")
            i += 2
        elif arg == "--test-files" and i + 1 < len(argv):
            test_files = argv[i + 1].split(",")
            i += 2
        elif arg == "--dict-synonyms" and i + 1 < len(argv):
            dict_synonyms = argv[i + 1].split(",")
            i += 2
        elif arg == "--test-time-multiplier" and i + 1 < len(argv):
            multiplier = float(argv[i + 1])
            i += 2
        elif arg == "--test-time-base" and i + 1 < len(argv):
            base = float(argv[i + 1])
            i += 2
        elif arg == "--use-coverage":
            use_coverage = True
            i += 1
        elif arg == "--rerun-all":
            rerun_all = True
            i += 1
        else:
            print(f"REJECT enhanced-usage arg={arg} "
                  "usage=mutmut_runner.py --enhanced "
                  "--paths-to-mutate FILES --tests-dir DIRS "
                  "[--use-coverage] [--rerun-all]", flush=True)
            return 1
    if not paths:
        print("REJECT enhanced-usage missing=--paths-to-mutate "
              "usage=mutmut_runner.py --enhanced "
              "--paths-to-mutate FILES --tests-dir DIRS "
              "[--use-coverage] [--rerun-all]", flush=True)
        return 1
    return run_engine(
        paths=paths, tests_dirs=tests_dirs, cwd=os.getcwd(),
        use_coverage=use_coverage, rerun_all=rerun_all,
        shard_env=os.environ.get("MUTMUT_SHARD", ""),
        test_files=test_files,
        dict_synonyms=dict_synonyms, multiplier=multiplier,
        base=base)
