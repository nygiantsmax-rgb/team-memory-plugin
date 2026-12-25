#!/usr/bin/env python3
"""backup-memory.py -- daily off-machine backup of the three memory repos as verified git bundles.

For team-memory, agents and agent-memory: `git bundle create <dest>/<repo>-YYYYMMDD.bundle --all`
(written to a .tmp name first), `git bundle verify`, then renamed into place. Destination:
$TEAM_MEMORY_BACKUP_DIR if set, else ~/OneDrive/Backups/claude-memory when ~/OneDrive exists (OneDrive
syncs the bundles off the machine), else ~/claude-memory-backups. Bundles are inert files, never
executed or opened live.

Retention, applied ONLY when every repo bundled and verified OK: per repo keep the 14 newest daily
bundles plus the first bundle of each month for the 6 most recent months; delete the rest. On any
failure nothing is pruned, so older bundles always survive a bad day.

Status -> state/backup-status.json {date, ok, dest, repos: {name: {file, bytes, verify}}, error};
the startup banner shows it. Started DETACHED by rollup-runlog.py once per day after the daily
save, so it can never block or slow the Stop hook. Run by hand: py backup-memory.py [--force].
Always exits 0 (a failed backup only warns).
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths

_ONEDRIVE = os.path.join(_paths.HOME, "OneDrive")
DEST = os.environ.get("TEAM_MEMORY_BACKUP_DIR") or (
    os.path.join(_ONEDRIVE, "Backups", "claude-memory") if os.path.isdir(_ONEDRIVE)
    else os.path.join(_paths.HOME, "claude-memory-backups"))
REPOS = {
    "team-memory": _paths.ROOT,
    "agents": os.environ.get("AGENTS_DIR") or os.path.join(_paths.CLAUDE, "agents"),
    "agent-memory": os.environ.get("AGENT_MEMORY_DIR") or os.path.join(_paths.CLAUDE, "agent-memory"),
}
STATUS = _paths.state("backup-status.json")
KEEP_DAILY = 14
KEEP_MONTHS = 6
TIMEOUT = 120
NAME = re.compile(r"^(?P<repo>.+)-(?P<date>\d{8})\.bundle$")


def git(repo, *args):
    return subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True, timeout=TIMEOUT,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def write_status(st):
    try:
        _paths.ensure_state_dir()
        tmp = STATUS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(st, fh, indent=2)
        os.replace(tmp, STATUS)
        _paths.note_write(STATUS)
    except OSError:
        pass


def keep_set(dates):
    """Dates to keep: the KEEP_DAILY newest, plus the first date of each of the KEEP_MONTHS newest months."""
    ds = sorted(set(dates), reverse=True)
    keep = set(ds[:KEEP_DAILY])
    first_of_month = {}
    for d in sorted(ds):
        first_of_month.setdefault(d[:6], d)
    for month in sorted(first_of_month, reverse=True)[:KEEP_MONTHS]:
        keep.add(first_of_month[month])
    return keep


def prune(dest):
    removed = []
    by_repo = {}
    for f in os.listdir(dest):
        m = NAME.match(f)
        if m:
            by_repo.setdefault(m.group("repo"), []).append(m.group("date"))
    for repo, dates in by_repo.items():
        keep = keep_set(dates)
        for d in dates:
            if d not in keep:
                os.remove(os.path.join(dest, "%s-%s.bundle" % (repo, d)))
                removed.append("%s-%s.bundle" % (repo, d))
    return removed


def run(force=False, today=None):
    today = today or datetime.now().strftime("%Y%m%d")
    try:
        prev = json.load(open(STATUS, encoding="utf-8"))
        if not force and prev.get("date") == today and prev.get("ok"):
            return prev
    except (OSError, ValueError):
        pass
    st = {"date": today, "when": datetime.now().isoformat(timespec="seconds"), "ok": False,
          "dest": DEST, "repos": {}, "error": None, "pruned": []}
    try:
        os.makedirs(DEST, exist_ok=True)
        all_ok = True
        for name, repo in REPOS.items():
            r = {"file": None, "bytes": 0, "verify": "not run"}
            st["repos"][name] = r
            if not os.path.isdir(os.path.join(repo, ".git")):
                r["verify"] = "FAILED: not a git repo (%s)" % repo
                all_ok = False
                continue
            final = os.path.join(DEST, "%s-%s.bundle" % (name, today))
            tmp = final + ".tmp"
            c = git(repo, "bundle", "create", tmp, "--all")
            if c.returncode != 0 or not os.path.isfile(tmp):
                r["verify"] = "FAILED: bundle create: %s" % (c.stderr.strip()[:200])
                all_ok = False
                continue
            v = git(repo, "bundle", "verify", tmp)
            if v.returncode != 0:
                r["verify"] = "FAILED: %s" % (v.stderr.strip()[:200])
                all_ok = False
                os.remove(tmp)
                continue
            os.replace(tmp, final)
            r.update(file=os.path.basename(final), bytes=os.path.getsize(final), verify="OK")
        st["ok"] = all_ok
        if all_ok:
            st["pruned"] = prune(DEST)
        else:
            st["error"] = "one or more repos failed; nothing pruned"
    except Exception as e:  # never raise out of a backup
        st["ok"] = False
        st["error"] = "%s: %s" % (type(e).__name__, str(e)[:200])
    write_status(st)
    return st


if __name__ == "__main__":
    _paths.utf8_stdio()
    try:
        s = run(force="--force" in sys.argv)
        if "--quiet" not in sys.argv:
            print(json.dumps(s, indent=2))
    except Exception:
        pass
    sys.exit(0)
