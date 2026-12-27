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

#431: --enhanced delegates to tools/mutmut_runner_enh.py, the
enhanced Python mutant engine (fork-worker, cheapest-test-first,
held AST) replacing the mutmut run launch; the plain argv form
above stays the per-mutant runner contract."""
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


def _terminate(p):
    try:
        os.killpg(p.pid, signal.SIGTERM)
        return p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        return p.wait()
    except ProcessLookupError:
        return p.wait()


def main(argv):
    if argv and argv[0] == "--enhanced":
        # engine lives beside this file in the repo and beside
        # the /tmp copy in the shard launch; cwd tools/ is the
        # fallback when only the runner was copied
        for cand in (os.path.dirname(os.path.abspath(__file__)),
                     os.path.join(os.getcwd(), "tools")):
            if cand not in sys.path:
                sys.path.insert(0, cand)
        import mutmut_runner_enh as enh
        return enh.main(list(argv[1:]))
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


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
