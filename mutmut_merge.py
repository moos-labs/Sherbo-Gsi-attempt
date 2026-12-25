"""Merge sharded mutmut caches with exact accounting (#71).

Each shard process owns mutants by current_line_index % shards (see
mutmut_config.py) and records every other mutant as skipped in its own
.mutmut-cache. This merger proves the union is the whole mutant set:

- every cache must carry the same tables and, per mutant id, identical
  non-status columns (REJECT merge-schema-mismatch otherwise) -- ids are
  only trusted after that identity is verified, never assumed. The
  MiscData keys in VOLATILE_MISC_KEYS are per-runner progress, not
  identity: baseline_time_elapsed is each runner's own timing and
  hash_of_tests differs per runner even when run/head/code_hash and
  the SourceFile/Line tables match (merge run 51808700259, #287);
  every other MiscData row is identity and must match exactly;
- a mutant with two different non-skipped statuses across shards is
  REJECT merge-conflict;
- a mutant with a real status in any shard merges as that status:
  a lagging shard's untested/statusless row is progress, not a
  verdict (shard 18's periodic cache in run 51802487908 carried
  583 untested rows, 567 with a real owner status elsewhere);
  untested only when no shard recorded a real status and at least
  one shard had not reached it: incomplete, exact count;
- a mutant skipped in every shard was reached and skipped by its owner
  too (uncovered line under --use-coverage): counted skipped_all;
- otherwise the single non-skipped status is the merged status.

Writes the merged cache (first cache as base, statuses updated) and
prints one JSON accounting line. Exit 0 only when accounting is
complete (no conflict, no untested, no skipped-in-every-shard);
survivors are reported in the accounting, the caller owns the
red/green verdict on them.
"""
import json
import shutil
import sqlite3
import sys
from collections import Counter

SKIPPED = "skipped"
VOLATILE_MISC_KEYS = {"baseline_time_elapsed", "hash_of_tests"}


def clean_merge_env(env):
    """Env for a nested merge process (#351, #207): the merge must
    run the original code, never the mutant under test, so
    MUTANT_UNDER_TEST never leaks into it; and it runs a temp
    copy of this file, so the coverage subprocess env never
    leaks either -- measured temp paths are deleted with the
    temp dir and mutmut --use-coverage rejects the .coverage
    filepaths. Every other key is preserved exact and the input
    mapping is not mutated."""
    cleaned = dict(env)
    for key in [k for k in cleaned if k == "MUTANT_UNDER_TEST" or k.startswith(("COVERAGE_", "COV_CORE_"))]: cleaned.pop(key)
    return cleaned


def meta_reject(meta, code_hash, shard, expected_run_id):
    """Checkpoint meta schema (#286/#287): every field required and
    type-exact (shard an int, never true/3.0; the rest strings), no
    defaulting a missing shard/run to the expected value. Returns ""
    when exact, else the reject reason."""
    if not isinstance(meta, dict):
        return "meta-not-object"
    for field in ("code_hash", "run_id", "head", "saved_at", "shard"):
        if field not in meta or meta[field] in ("", None):
            return "meta-missing-field %s" % field
    for field in ("code_hash", "run_id", "head", "saved_at"):
        if type(meta[field]) is not str:
            return "meta-field-type %s" % field
    if type(meta["shard"]) is not int:
        return "meta-field-type shard"
    if meta["code_hash"] != code_hash:
        return "meta-hash-mismatch"
    if meta["shard"] != shard:
        return "meta-shard-mismatch"
    if expected_run_id not in (None, "", "0") \
            and str(meta["run_id"]) != str(expected_run_id):
        return "meta-run-mismatch"
    return ""


def paginate_survivors(text, limit=60000):
    """Split survivors text into comment parts of at most `limit`
    bytes each (#286: by bytes, not lines; a line longer than the
    limit is hard-split). Concatenating the parts is the input."""
    if not text:
        return [""]
    parts, cur, cur_bytes = [], "", 0
    for line in text.splitlines(keepends=True):
        line_bytes = len(line.encode())
        if line_bytes > limit:
            if cur:
                parts.append(cur)
                cur, cur_bytes = "", 0
            chunk, chunk_bytes = "", 0
            for ch in line:
                ch_bytes = len(ch.encode())
                if chunk_bytes + ch_bytes > limit:
                    parts.append(chunk)
                    chunk, chunk_bytes = "", 0
                chunk += ch
                chunk_bytes += ch_bytes
            cur, cur_bytes = chunk, chunk_bytes
        elif cur_bytes + line_bytes > limit:
            parts.append(cur)
            cur, cur_bytes = line, line_bytes
        else:
            cur += line
            cur_bytes += line_bytes
    if cur or not parts:
        parts.append(cur)
    return parts


def q(name):
    return '"' + name.replace('"', '""') + '"'
UNTESTED = {"untested", "", None}


def load(path):
    try:  # #217: missing/unreadable cache rejects by name
        con = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    except sqlite3.Error as e:
        raise SystemExit("REJECT merge-cache-unreadable path=%s detail=%s"
                         % (path, e))
    mutant_table = None
    for t in tables:
        cols = [r[1] for r in con.execute("PRAGMA table_info(%s)" % q(t))]
        if "status" in cols and "id" in cols:
            mutant_table = (t, cols)
    if mutant_table is None:
        raise SystemExit("REJECT merge-schema-mismatch no status table in %s"
                         % path)
    table, cols = mutant_table
    rows = {}
    for row in con.execute("SELECT %s FROM %s" % (",".join(q(c) for c in cols), q(table))):
        rec = dict(zip(cols, row))
        rows[rec["id"]] = rec
    others = {}
    for t in tables:
        if t == table:
            continue
        rows_o = con.execute("SELECT * FROM %s" % q(t)).fetchall()
        if t == "MiscData":
            rows_o = [r for r in rows_o
                          if r[0] not in VOLATILE_MISC_KEYS]
        others[t] = sorted(rows_o, key=repr)
    con.close()
    return table, cols, rows, others


def main(argv):
    if len(argv) < 4 or argv[1] != "--out":  # #217: named usage reject
        raise SystemExit(
            "REJECT merge-usage usage=mutmut_merge.py --out MERGED CACHE...")
    out, paths = argv[2], argv[3:]
    loaded = [load(p) for p in paths]
    table, cols, base_rows, base_others = loaded[0]
    for path, (t, c, rows, others) in zip(paths, loaded):
        if t != table or c != cols or set(rows) != set(base_rows) \
                or others != base_others:
            raise SystemExit(
                "REJECT merge-schema-mismatch %s table/ids/other-tables "
                "differ from %s" % (path, paths[0]))
        for mid, rec in rows.items():
            base = base_rows[mid]
            # tested_against_hash is empty until a shard tests the
            # mutant: it is progress, not identity (#207 shard 16
            # incomplete merge misreported as schema-mismatch)
            if any(rec[k] != base[k] for k in cols
                   if k not in ("status", "tested_against_hash")):
                raise SystemExit(
                    "REJECT merge-schema-mismatch %s mutant %s non-status "
                    "columns differ" % (path, mid))
    merged = {}
    conflicts = []
    per_shard_owned = []
    for rows in [r for _, _, r, _ in loaded]:
        per_shard_owned.append(sum(
            1 for rec in rows.values()
            if rec["status"] not in UNTESTED and rec["status"] != SKIPPED))
    for mid in sorted(base_rows):
        statuses = [rows[mid]["status"] for _, _, rows, _ in loaded]
        real = {s for s in statuses
                if s != SKIPPED and s not in UNTESTED}
        if not real and any(s in UNTESTED for s in statuses):
            merged[mid] = "untested"
            continue
        if len(real) > 1:
            conflicts.append({"id": mid, "statuses": sorted(real)})
            merged[mid] = "conflict"
        elif real:
            merged[mid] = real.pop()
        else:
            merged[mid] = SKIPPED
    def norm(s):
        return s.split("_",1)[1] if s.startswith(("ok_","bad_")) else s
    counts = Counter(norm(s) for s in merged.values())
    accounting = {
        "shards": len(paths),
        "total": len(merged),
        "per_shard_owned": per_shard_owned,
        "killed": counts.get("killed", 0),
        "survived": counts.get("survived", 0),
        "timeout": counts.get("timeout", 0),
        "suspicious": counts.get("suspicious", 0),
        "skipped_all": counts.get(SKIPPED, 0),
        "untested": counts.get("untested", 0),
        "conflicts": conflicts,
        "other_statuses": {k: v for k, v in sorted(counts.items())
                           if k not in ("killed", "survived", "timeout",
                                        "suspicious", SKIPPED, "untested",
                                        "conflict")},
    }
    # #287: skipped in every shard is an uncovered mutant, never a
    # green merge (zero-unexplained standard, REQ-059)
    accounting["complete"] = not conflicts and accounting["untested"] == 0 \
        and not accounting["other_statuses"] \
        and accounting["skipped_all"] == 0
    shutil.copyfile(paths[0], out)
    con = sqlite3.connect(out)
    for mid, status in merged.items():
        if status != "conflict":
            con.execute("UPDATE %s SET status=? WHERE id=?" % q(table),
                        (status, mid))
    con.commit()
    con.close()
    print(json.dumps(accounting, sort_keys=True))
    if conflicts:
        print("REJECT merge-conflict %d mutants" % len(conflicts))
        return 1
    if accounting["untested"]:
        print("REJECT merge-incomplete untested=%d" % accounting["untested"])
        return 1
    if accounting["other_statuses"]:
        print("REJECT merge-unknown-status %s" % accounting["other_statuses"])
        return 1
    if accounting["skipped_all"]:
        print("REJECT merge-skipped-all skipped_all=%d"
              % accounting["skipped_all"])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
