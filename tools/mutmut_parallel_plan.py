#!/usr/bin/env python3
"""Plan parallel mutmut assignment from mutmut-parallel.template.yml.

Stdlib only. Overrides via env: TOTAL_SHARDS RUNNERS PARALLEL_PER_RUNNER
SHARD_SUBSET RESUME CHECKPOINT_INTERVAL_S (empty = template value).
Prints JSON: {"include":[{"group":0,"shards":"0 1 ..."}], ...config}
Rejects by name on invalid config (REJECT mutmut-parallel-plan ...).
"""
import json, os, sys

KNOWN_KEYS = ("total_shards", "runners", "parallel_per_runner",
              "shard_subset", "resume", "checkpoint_interval_s")

def parse_template(path):
    cfg = {}
    try:
        fh = open(path)
    except OSError:  # #217: missing template rejects by name
        raise SystemExit(
            f"REJECT mutmut-parallel-plan template-missing path={path}")
    with fh:
     for line in fh:
        line = line.split("#")[0].strip()
        if not line or ":" not in line:
            continue
        k, v = line.split(":", 1)
        k = k.strip()
        # #139: unknown/duplicate keys reject by name, never silent
        if k not in KNOWN_KEYS:
            raise SystemExit(
                f"REJECT mutmut-parallel-plan unknown-key {k}")
        if k in cfg:
            raise SystemExit(
                f"REJECT mutmut-parallel-plan duplicate-key {k}")
        cfg[k] = v.strip()
    return cfg

def plan(cfg):
    def get(k, env):
        v = os.environ.get(env, "").strip()
        # typed number dispatch inputs default 0 = template value (#135)
        if v and not (v == "0" and k in (
                "total_shards", "runners", "parallel_per_runner",
                "checkpoint_interval_s")):
            return v
        return str(cfg.get(k, "")).strip()
    try:
        total = int(get("total_shards", "TOTAL_SHARDS"))
        runners = int(get("runners", "RUNNERS"))
        parallel = int(get("parallel_per_runner", "PARALLEL_PER_RUNNER"))
        ckpt_raw = get("checkpoint_interval_s", "CHECKPOINT_INTERVAL_S")
        ckpt = int(ckpt_raw) if ckpt_raw else 300
    except ValueError:
        raise SystemExit("REJECT mutmut-parallel-plan non-integer-field")
    subset_raw = get("shard_subset", "SHARD_SUBSET") or "all"
    resume = (get("resume", "RESUME") or "false").lower()
    # #139: bounds match the dispatch validator; checkpoint 0/negative
    # and unbounded fields reject by name instead of silent defaults
    for name, value, hi in (("total_shards", total, 128),
                            ("runners", runners, 16),
                            ("parallel_per_runner", parallel, 16),
                            ("checkpoint_interval_s", ckpt, 3600)):
        if not 1 <= value <= hi:
            raise SystemExit(
                f"REJECT mutmut-parallel-plan {name}-out-of-range "
                f"{name}={value} allowed=1..{hi}")
    if resume not in ("true", "false"):
        raise SystemExit("REJECT mutmut-parallel-plan resume-not-bool")
    if subset_raw == "all":
        shards = list(range(total))
    else:
        try:
            shards = [int(x) for x in subset_raw.split(",") if x.strip() != ""]
        except ValueError:
            raise SystemExit("REJECT mutmut-parallel-plan subset-non-integer")
        if not shards or len(set(shards)) != len(shards) or any(s < 0 or s >= total for s in shards):
            raise SystemExit("REJECT mutmut-parallel-plan subset-out-of-range")
    if len(shards) > runners * parallel:
        raise SystemExit("REJECT mutmut-parallel-plan capacity-exceeded")
    # contiguous blocks per runner, at most parallel_per_runner each
    include = []
    for g in range(runners):
        block = shards[g * parallel:(g + 1) * parallel]
        if block:
            include.append({"group": g, "shards": " ".join(map(str, block))})
    return {"include": include, "total_shards": total, "runners": runners,
            "parallel_per_runner": parallel, "resume": resume,
            "checkpoint_interval_s": ckpt, "shards": shards}

if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "mutmut-parallel.template.yml"
    print(json.dumps(plan(parse_template(path))))
