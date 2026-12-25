"""#185 mutmut test runner: pytest in its own session, whole process
group killed on timeout (#160), and every nonzero pytest exit mapped
to 1. mutmut 2.5.1 tests_pass() treats returncode != 1 as SURVIVED,
so pytest exit 2 (collection error), 4 (usage) and 5 (no tests
selected) manufactured survivors for mutants that break import or
selection; local red/nonzero kill proofs did not transfer.

#219: argv carries exact covering-test nodeids chosen by
mutmut_config.pre_mutation (any build test file); no argv is the
--rerun-all / baseline full suite: every build test file."""
import os
import signal
import subprocess
import sys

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


def main(argv):
    p = subprocess.Popen(
        [sys.executable, "-m", "pytest", "-x", "-q",
         "-p", "no:cacheprovider"]
        + (list(argv) if argv else list(TEST_FILES)),
        start_new_session=True)
    try:
        rc = p.wait(timeout=300)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGTERM)
        try:
            rc = p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            rc = p.wait()
    return map_exit(rc)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
