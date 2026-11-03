#!/usr/bin/env python3
"""retag-phantoms.py -- one-time cleanup of runs.jsonl history.

Rule (not a count): a row is a phantom when its transcript is not its own
agent-<agent_id>.jsonl, i.e. the old 'last resort' scored a neighbour's file for a SubagentStop
event that had no transcript. Such rows are rewritten to a compact phantom row with the copied
metrics stripped: {kind, agent_id, ts, session_id, retagged, agent_type_was}.

Safety: each runs.jsonl is backed up to runs.jsonl.pre-retag-<stamp> first; the rewrite goes
through a temp file + os.replace. Idempotent: already-tagged rows are left alone.
Usage: py tools/retag-phantoms.py [--root <team-memory dir>] [--dry-run]
Prints per-file and total counts. Exit 0 on success, 1 on any error.
"""
import argparse
import glob
import json
import os
import shutil
import sys
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import _paths


def is_legacy_phantom(row):
    if row.get("kind") == "phantom":
        return False
    t, aid = row.get("transcript"), row.get("agent_id")
    return bool(t and aid and t != "agent-%s.jsonl" % aid)


def retag_file(path, dry):
    out, tagged, kept, already = [], 0, 0, 0
    with open(path, encoding="utf-8-sig") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            try:
                row = json.loads(s)
            except ValueError:
                out.append(s)  # keep unreadable lines verbatim
                kept += 1
                continue
            if row.get("kind") == "phantom":
                already += 1
                out.append(s)
            elif is_legacy_phantom(row):
                tagged += 1
                out.append(json.dumps({"kind": "phantom", "agent_id": row.get("agent_id"),
                                       "ts": row.get("ts"), "session_id": row.get("session_id"),
                                       "retagged": True,
                                       "agent_type_was": row.get("agent_type")}))
            else:
                kept += 1
                out.append(s)
    if tagged and not dry:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.copy2(path, _paths.assert_in_claude(path + ".pre-retag-" + stamp))
        tmp = _paths.assert_in_claude(path + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(out) + "\n")
        os.replace(tmp, path)
    return tagged, kept, already


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=_paths.ROOT)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    totals = [0, 0, 0]
    for path in sorted(glob.glob(os.path.join(a.root, "projects", "*", "runs.jsonl"))):
        t, k, al = retag_file(path, a.dry_run)
        totals = [totals[0] + t, totals[1] + k, totals[2] + al]
        print("%-70s tagged=%d real/other=%d already-phantom=%d" % (path, t, k, al))
    print("TOTAL tagged=%d real/other=%d already-phantom=%d%s"
          % (totals[0], totals[1], totals[2], "  (dry run, nothing written)" if a.dry_run else ""))
    return 0


if __name__ == "__main__":
    _paths.utf8_stdio()
    try:
        sys.exit(main())
    except Exception as e:
        print("FAIL %s" % e)
        sys.exit(1)
