#!/usr/bin/env python3
"""Plan parallel mutmut assignment from mutmut-parallel.template.yml.

Stdlib only. Overrides via env: TOTAL_SHARDS RUNNERS PARALLEL_PER_RUNNER
SHARD_SUBSET RESUME CHECKPOINT_INTERVAL_S (empty = template value).
Prints JSON: {"include":[{"group":0,"shards":"0 1 ..."}], ...config}
Rejects by name on invalid config (REJECT mutmut-parallel-plan ...).
"""
import json, os, sys

def parse_template(path):
    cfg = {}
    with open(path) as fh:
     for line in fh:
        line = line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        k, v = line.split(":", 1)
        cfg[k.strip()] = v.strip()
    return cfg

def plan(cfg):
    def get(k, env):
        v = os.environ.get(env, "").strip()
        # typed number dispatch inputs default 0 = template value (#135)
        if v == "0" and k in ("total_shards", "runners",
                              "parallel_per_runner", "checkpoint_interval_s"):
            v = ""
        return v if v else str(cfg.get(k, "")).strip()
    try:
        total = int(get("total_shards", "TOTAL_SHARDS"))
        runners = int(get("runners", "RUNNERS"))
        parallel = int(get("parallel_per_runner", "PARALLEL_PER_RUNNER"))
        ckpt = int(get("checkpoint_interval_s", "CHECKPOINT_INTERVAL_S") or 300)
    except ValueError:
        raise SystemExit("REJECT mutmut-parallel-plan non-integer-field")
    subset_raw = get("shard_subset", "SHARD_SUBSET") or "all"
    resume = (get("resume", "RESUME") or "false").lower()
    if total <= 0 or runners <= 0 or parallel <= 0:
        raise SystemExit("REJECT mutmut-parallel-plan non-positive-field")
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
