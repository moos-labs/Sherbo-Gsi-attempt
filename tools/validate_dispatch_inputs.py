#!/usr/bin/env python3
"""#135 dispatch-input gate for the mutmut workflows: typed number/boolean
inputs are the first gate, this rejects out-of-range env/code-path values
by name before any work. Env-only inputs, never shell interpolation."""
import os, re, sys

def _int(env, name, lo, hi, label):
    v = env.get(name, "")
    if not re.fullmatch(r"\d+", v or "") or not lo <= int(v) <= hi:
        raise RuntimeError(f"REJECT {label}-invalid {name.lower()}={v!r} "
                           f"allowed={lo}..{hi}")
    return int(v)

def _bool(env, name, label):
    v = env.get(name, "")
    if v not in ("true", "false"):
        raise RuntimeError(f"REJECT {label}-invalid {name.lower()}={v!r}")
    return v == "true"

def validate(kind, env):
    if kind == "coverage-mutmut":
        return {"issue": _int(env, "ISSUE", 1, 999999, "issue"),
                "checkpoint_interval_s": _int(
                    env, "CHECKPOINT_INTERVAL_S", 0, 3600,
                    "checkpoint-interval"),
                "mutmut_timeout_s": _int(env, "MUTMUT_TIMEOUT_S", 0, 18000,
                                         "mutmut-timeout"),
                "resume": _bool(env, "RESUME", "resume")}
    if kind == "coverage-mutmut-merge":
        code_hash = env.get("CODE_HASH", "")
        if code_hash and not re.fullmatch(r"[0-9a-f]{64}", code_hash):
            raise RuntimeError(f"REJECT code-hash-invalid {code_hash!r}")
        return {"issue": _int(env, "ISSUE", 1, 999999, "issue"),
                "shards": _int(env, "SHARDS", 1, 128, "shards"),
                "expected_run_id": _int(env, "EXPECTED_RUN_ID", 0, 10**12,
                                        "expected-run-id"),
                "code_hash": code_hash}
    if kind == "mutmut-parallel":
        subset = env.get("SHARD_SUBSET", "")
        total = _int(env, "TOTAL_SHARDS", 0, 128, "total-shards")
        runners = _int(env, "RUNNERS", 0, 16, "runners")
        parallel = _int(env, "PARALLEL_PER_RUNNER", 0, 16,
                        "parallel-per-runner")
        # 0 override = template value (32 total, 4 runners, 8 parallel)
        effective = total or (runners or 4) * (parallel or 8)
        if subset != "all":
            parts = subset.split(",")
            if not all(re.fullmatch(r"\d+", p) for p in parts) \
                    or len(set(parts)) != len(parts) \
                    or any(int(p) >= effective for p in parts):
                raise RuntimeError(
                    f"REJECT shard-subset-invalid shard_subset={subset!r} "
                    f"effective_shards={effective}")
        return {"issue": _int(env, "ISSUE", 1, 999999, "issue"),
                "total_shards": total,
                "runners": runners,
                "parallel_per_runner": parallel,
                "shard_subset": subset,
                "resume": _bool(env, "RESUME", "resume"),
                "checkpoint_interval_s": _int(
                    env, "CHECKPOINT_INTERVAL_S", 0, 3600,
                    "checkpoint-interval")}
    raise RuntimeError(f"REJECT unknown-kind kind={kind!r}")

if __name__ == "__main__":
    try:
        out = validate(sys.argv[1] if len(sys.argv) > 1 else "", os.environ)
    except RuntimeError as e:
        print(e, flush=True); sys.exit(1)
    print(f"INPUTS OK kind={sys.argv[1]} " +
          " ".join(f"{k}={v}" for k, v in out.items()), flush=True)
