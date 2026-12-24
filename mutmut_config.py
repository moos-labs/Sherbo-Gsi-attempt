"""mutmut test selection (#71): only run tests whose coverage context
covers the mutated line. Contexts come from pytest-cov --cov-context=test,
form 'clean/test_log_agent.py::test_name|run'. Without this hook
--use-coverage only skips uncovered lines and every mutant would run the
full suite. --rerun-all re-checks survivors against the full suite, so a
selection miss cannot manufacture a survivor."""
import os
import os.path
import re

def pre_mutation(context):
    if not shard_owns(context.current_line_index, os.environ.get("MUTMUT_SHARD", "")):
        context.skip = True
        return
    if not context.config.coverage_data:
        return
    fname = os.path.abspath(context.filename)
    data = context.config.coverage_data
    if fname not in data:  # shard copies live under /tmp/s<shard>/
        fname = next((k for k in data if k.endswith("clean/log_agent.py")), fname)
    contexts_for_line = data.get(fname, {}).get(
        context.current_line_index + 1, [])  # contexts_by_lineno is 1-based; mutation line_number is 0-based (#185)
    names = []
    for ctx in contexts_for_line:
        if not ctx or "::" not in ctx:
            continue
        name = ctx.rsplit("::", 1)[-1].split("|", 1)[0]
        if re.fullmatch(r"test_\w+", name) and name not in names:
            names.append(name)
    if names:
        context.config.test_command += ' -k "' + " or ".join(names) + '"'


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
