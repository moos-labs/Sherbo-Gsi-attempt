"""Merge sharded mutmut caches with exact accounting (#71).

Each shard process owns mutants by current_line_index % shards (see
mutmut_config.py) and records every other mutant as skipped in its own
.mutmut-cache. This merger proves the union is the whole mutant set:

- every cache must carry the same tables and, per mutant id, identical
  non-status columns (REJECT merge-schema-mismatch otherwise) -- ids are
  only trusted after that identity is verified, never assumed;
- a mutant with two different non-skipped statuses across shards is
  REJECT merge-conflict;
- a mutant untested (or statusless) in any shard is incomplete: its
  owner had not reached it, whatever the other shards recorded;
- a mutant skipped in every shard was reached and skipped by its owner
  too (uncovered line under --use-coverage): counted skipped_all;
- otherwise the single non-skipped status is the merged status.

Writes the merged cache (first cache as base, statuses updated) and
prints one JSON accounting line. Exit 0 only when accounting is
complete (no conflict, no untested); survivors are reported in the
accounting, the caller owns the red/green verdict on them.
"""
import json
import shutil
import sqlite3
import sys
from collections import Counter

SKIPPED = "skipped"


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
            rows_o = [r for r in rows_o if r[0] != "baseline_time_elapsed"]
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
        if any(s in UNTESTED for s in statuses):
            merged[mid] = "untested"
            continue
        real = {s for s in statuses if s != SKIPPED}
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
    accounting["complete"] = not conflicts and accounting["untested"] == 0 \
        and not accounting["other_statuses"]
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
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
