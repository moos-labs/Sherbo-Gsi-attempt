"""#185 mutmut test runner: pytest in its own session, whole process
group killed on timeout (#160), and every nonzero pytest exit mapped
to 1. mutmut 2.5.1 tests_pass() treats returncode != 1 as SURVIVED,
so pytest exit 2 (collection error), 4 (usage) and 5 (no tests
selected) manufactured survivors for mutants that break import or
selection; local red/nonzero kill proofs did not transfer."""
import os
import signal
import subprocess
import sys


def map_exit(rc):
    return 0 if rc == 0 else 1


def main(argv):
    p = subprocess.Popen(
        [sys.executable, "-m", "pytest", "-x", "-q",
         "-p", "no:cacheprovider", "clean/test_log_agent.py"]
        + argv, start_new_session=True)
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
