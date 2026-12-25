"""mutmut test selection (#71, all shipped files #219): only run tests
whose coverage context covers the mutated line. Contexts come from
pytest-cov --cov-context=test, form
'clean/test_log_agent.py::test_name|run' or
'tools/test_tools.py::test_name|run'; selection appends exact nodeids
(file::name) to the runner command, because a bare -k name against
the clean file alone selects no tools test (pytest exit 5, mapped to
1 by the runner, would manufacture kills for tools mutants).
Without this hook --use-coverage only skips uncovered lines and
every mutant would run the full suite. --rerun-all re-checks
survivors against the full suite (every build test file, the runner
default), so a selection miss cannot manufacture a survivor."""
import os
import os.path
import re

# Every build test file (clean/coverage_gate.py TEST_FILES; the
# #219 fixture derives the list from there, so drift reds by name).
TEST_FILES = (
    "clean/test_log_agent.py",
    "tools/test_mutmut_parallel_plan.py",
    "tools/test_governance_gate.py",
    "tools/test_tools.py",
    "tools/test_mutmut_grafana.py",
)


def pre_mutation(context):
    if not shard_owns(context.current_line_index, os.environ.get("MUTMUT_SHARD", "")):
        context.skip = True
        return
    if not context.config.coverage_data:
        return
    fname = os.path.abspath(context.filename)
    data = context.config.coverage_data
    if fname not in data:  # shard copies live under /tmp/s<shard>/
        # longest path suffix shared with a coverage key wins, so
        # /tmp/s3/tools/x.py matches /elsewhere/tools/x.py (#219)
        parts = [part for part in
                 context.filename.replace(os.sep, "/").split("/") if part]
        for i in range(len(parts)):
            suffix = "/" + "/".join(parts[i:])
            match = next((k for k in sorted(data)
                          if k.replace(os.sep, "/").endswith(suffix)),
                         None)
            if match is not None:
                fname = match
                break
    contexts_for_line = data.get(fname, {}).get(
        context.current_line_index + 1, [])  # contexts_by_lineno is 1-based; mutation line_number is 0-based (#185)
    nodeids = []
    for ctx in contexts_for_line:
        if not ctx or "::" not in ctx:
            continue
        test_file, _, rest = ctx.partition("::")
        name = rest.split("|", 1)[0]
        if test_file in TEST_FILES and re.fullmatch(r"test_\w+", name):
            nodeid = test_file + "::" + name
            if nodeid not in nodeids:
                nodeids.append(nodeid)
    if nodeids:
        context.config.test_command += "".join(
            ' "' + nodeid + '"' for nodeid in nodeids)


def shard_owns(line_index, shard_env):
    """#71: MUTMUT_SHARD="i/N" -> this runner owns lines i mod N.
    Line-index only, so ownership is identical after checkpoint resume.
    Empty env owns everything (single-runner behaviour); a non-empty
    invalid env rejects by name (#139: it silently owned everything,
    duplicating the whole mutant set in that shard)."""
    env = str(shard_env or "")
    if env == "":
        return True
    parts = env.split("/")
    try:
        if len(parts) != 2:
            raise ValueError(env)
        i, n = int(parts[0]), int(parts[1])
        if str(i) != parts[0] or str(n) != parts[1] or n <= 0 \
                or not 0 <= i < n:
            raise ValueError(env)
    except ValueError:
        raise ValueError(
            f"REJECT mutmut-shard-invalid MUTMUT_SHARD={env!r}") from None
    return line_index % n == i


def prune_stale_coverage_paths(path=".coverage"):
    """#354: baseline tests copy shipped modules into temp dirs;
    --cov=<module> measures those copies, the temp dirs are
    deleted, and mutmut check_coverage_data_filepaths rejects
    any .coverage filepath that no longer exists (run
    51855107476, every group). Prune non-existent filepaths
    after the baseline, before mutmut launch; live paths and
    their contexts stay. Returns the sorted pruned paths."""
    # CoverageData.purge_files deletes line data but keeps the
    # file row, and mutmut iterates measured_files(), so the
    # stale path would still reject; delete the file rows (and
    # their line/arc/tracer rows) from the coverage sqlite db,
    # leaving live paths, contexts and meta untouched.
    import sqlite3
    from coverage import CoverageData
    data = CoverageData(basename=path)
    data.read()
    stale = sorted(f for f in data.measured_files()
                   if not os.path.exists(f))
    if stale:
        con = sqlite3.connect(path)
        try:
            for table in ("line_bits", "arc", "tracer"):
                con.executemany(
                    f"DELETE FROM {table} WHERE file_id IN "
                    "(SELECT id FROM file WHERE path=?)",
                    [(f,) for f in stale])
            con.executemany("DELETE FROM file WHERE path=?",
                            [(f,) for f in stale])
            con.commit()
        finally:
            con.close()
    return stale
