"""mutmut test selection (#71): only run tests whose coverage context
covers the mutated line. Contexts come from pytest-cov --cov-context=test,
form 'clean/test_log_agent.py::test_name|run'. Without this hook
--use-coverage only skips uncovered lines and every mutant would run the
full suite. --rerun-all re-checks survivors against the full suite, so a
selection miss cannot manufacture a survivor."""
import os.path
import re

def pre_mutation(context):
    if not context.config.coverage_data:
        return
    fname = os.path.abspath(context.filename)
    contexts_for_line = context.config.coverage_data.get(fname, {}).get(
        context.current_line_index, [])
    names = []
    for ctx in contexts_for_line:
        if not ctx or "::" not in ctx:
            continue
        name = ctx.rsplit("::", 1)[-1].split("|", 1)[0]
        if re.fullmatch(r"test_\w+", name) and name not in names:
            names.append(name)
    if names:
        context.config.test_command += ' -k "' + " or ".join(names) + '"'
