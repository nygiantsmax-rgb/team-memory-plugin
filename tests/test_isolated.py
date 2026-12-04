#!/usr/bin/env python3
"""test_isolated.py -- run every plugin hook against a COPY of the live team-memory tree.

Isolation (standing doctrine for write-capable code):
  - TEAM_MEMORY_DIR points at a fresh copy under a temp dir; LLM judge/consolidate forced OFF in it
  - live files' mtimes are snapshotted before and asserted unchanged after
  - nonces planted in the copy prove each reader read the COPY, not the live tree
Usage: py tests/test_isolated.py <scratch-dir>      Exit 0 = all pass, 1 = any failure.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(REPO, "scripts")
LIVE = os.path.join(os.path.expanduser("~"), ".claude", "team-memory")
SETTINGS = os.path.join(os.path.expanduser("~"), ".claude", "settings.json")
CWD = r"C:\Users\nygia\OneDrive\Desktop\Projects\Volitility Model"
NONCE = "NONCE-%d" % int(time.time())
FAILS = []


def check(cond, msg):
    print(("PASS  " if cond else "FAIL  ") + msg)
    if not cond:
        FAILS.append(msg)


def live_snapshot():
    snap = {}
    for root, _dirs, files in os.walk(LIVE):
        for f in files:
            p = os.path.join(root, f)
            try:
                snap[p] = os.stat(p).st_mtime_ns
            except OSError:
                pass
    snap[SETTINGS] = os.stat(SETTINGS).st_mtime_ns
    return snap


def run(cmd, payload, env):
    p = subprocess.run(cmd, input=json.dumps(payload).encode("utf-8"), capture_output=True,
                       env=env, cwd=CWD, timeout=120)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def py(script):
    return ["py", os.path.join(SCRIPTS, script)]


def ps(script):
    return ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(SCRIPTS, script)]


def main():
    scratch = os.path.abspath(sys.argv[1])
    copy = os.path.join(scratch, "team-memory")
    if os.path.exists(copy):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import smoke
        shutil.rmtree(copy, onexc=smoke._force_remove)  # git objects are read-only
    shutil.copytree(LIVE, copy, ignore=shutil.ignore_patterns("__pycache__"))
    before = live_snapshot()

    # force LLM calls off in the copy; delete one config to prove seeding; keep one to prove no-overwrite
    for name, key in (("monitor-config.json", "llm_judge"), ("consolidate-config.json", "llm_consolidate")):
        p = os.path.join(copy, "config", name)
        d = json.load(open(p, encoding="utf-8-sig"))
        d[key] = False
        json.dump(d, open(p, "w", encoding="utf-8"), indent=2)
    os.remove(os.path.join(copy, "config", "judge-prompt.txt"))
    mc_before = open(os.path.join(copy, "config", "monitor-config.json"), encoding="utf-8").read()

    # plant nonces in the copy
    # read BEFORE opening for write: open(p, "w") truncates, so a nested read would see an empty
    # file (it did until v2.1.0: the copy's doctrine and board were just the nonce line)
    lp = os.path.join(copy, "LESSONS.md")
    old = open(lp, encoding="utf-8-sig").read()
    open(lp, "w", encoding="utf-8").write("- " + NONCE + " doctrine\n" + old)
    kp = os.path.join(copy, "projects", "Volitility-Model", "knowledge", "KNOWLEDGE_BOARD.md")
    old = open(kp, encoding="utf-8-sig").read()
    open(kp, "w", encoding="utf-8").write(NONCE + " board\n" + old)
    check(len(open(lp, encoding="utf-8").read()) > 1000 and len(open(kp, encoding="utf-8").read()) > 1000,
          "nonces planted without truncating the copy's LESSONS.md and board")
    # approval gate (v2.1.0): doctrine and boards load only from a commit the pinned key signed.
    # Throwaway key; the signed commit lands in the COPY's own .git (copytree), never the live repo.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import smoke
    gnupg = tempfile.mkdtemp(prefix="tmi-")
    fpr = smoke.make_key(gnupg, "Isolated Approver <ok@isolated>")
    json.dump({"gnupghome": gnupg, "fingerprint": fpr},
              open(os.path.join(copy, "config", "memory-signing.json"), "w", encoding="utf-8"))
    if not os.path.isdir(os.path.join(copy, ".git")):
        subprocess.run(["git", "-C", copy, "init", "-q", "-b", "main"], capture_output=True)
    smoke.am_commit(copy, gnupg, fpr, "isolated: approve the nonce copy")

    # redirect the rollup's daily-commit repos too, so no git commit can reach a live repo
    norepo = os.path.join(scratch, "norepo")
    os.makedirs(norepo, exist_ok=True)
    env = dict(os.environ, TEAM_MEMORY_DIR=copy, AGENTS_DIR=norepo, AGENT_MEMORY_DIR=norepo,
               TEAM_MEMORY_BACKUP_DIR=os.path.join(scratch, "backups"))
    payload = {"cwd": CWD, "source": "startup", "hook_event_name": "SessionStart"}

    # 1. bootstrap
    rc, out, err = run(py("bootstrap.py"), payload, env)
    check(rc == 0, "bootstrap exit 0 (%s)" % err.strip()[:200])
    check(os.path.isfile(os.path.join(copy, "config", "judge-prompt.txt")), "bootstrap seeded missing judge-prompt.txt")
    check(open(os.path.join(copy, "config", "monitor-config.json"), encoding="utf-8").read() == mc_before,
          "bootstrap did not overwrite existing monitor-config.json")
    for tool in ("flow-board.py", "log_lesson.py", "set-tiers.py"):
        shim = open(os.path.join(copy, "bin", tool), encoding="utf-8").read()
        check("AUTO-GENERATED by the team-memory plugin" in shim and SCRIPTS in shim, "shim written: bin/" + tool)
        # an original NON-shim file is backed up once before being replaced; a shim is just rewritten
        live_was_shim = "AUTO-GENERATED by the team-memory plugin" in open(os.path.join(LIVE, "bin", tool), encoding="utf-8").read()
        check(live_was_shim or os.path.isfile(os.path.join(copy, "bin", "pre-plugin", tool)),
              "non-shim original backed up before replacing: bin/" + tool)
    extra = sorted(f for f in os.listdir(os.path.join(copy, "bin"))
                   if f not in ("flow-board.py", "log_lesson.py", "set-tiers.py", "README.md", "pre-plugin", "__pycache__"))
    check(not extra, "bin/ holds only the three forwarders + README (extra: %s)" % extra)
    rc2, out2, _ = run(py("bootstrap.py"), payload, env)
    check(rc2 == 0 and out2.strip() == "", "bootstrap second run is a silent no-op")

    # 2. hook-status (live settings.json still wires the hooks -> every hook must show DOUBLE)
    rc, out, err = run(py("hook-status.py"), payload, env)
    check(rc == 0, "hook-status exit 0")
    try:
        banner = json.loads(out)["systemMessage"]
    except Exception:
        banner = ""
    print("      banner:\n" + "\n".join("        " + l for l in banner.splitlines()))
    legacy_wired = "rollup-runlog.ps1" in open(SETTINGS, encoding="utf-8-sig").read()
    if legacy_wired:
        check("DOUBLE" in banner and "WARNING" in banner, "hook-status flags double wiring (settings.json still wired)")
    else:
        check("[OK]" in banner and "DOUBLE" not in banner, "hook-status reports OK with plugin-only wiring")
    check(all(ord(c) < 128 for c in banner), "banner is ASCII-only")

    # 3. inject-lessons reads the COPY
    rc, out, err = run(ps("inject-lessons.ps1"), payload, env)
    check(rc == 0 and NONCE in out, "inject-lessons exit 0 and reads TEAM_MEMORY_DIR copy")
    check("Domain stores available" in out, "inject-lessons emits domains manifest")

    # 4. inject-knowledge reads the COPY and logs to the copy's state
    rc, out, err = run(py("inject-knowledge.py"), payload, env)
    ctx = ""
    try:
        ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"]
    except Exception:
        pass
    check(rc == 0 and NONCE in ctx, "inject-knowledge exit 0 and injects the copy's board")
    check(CWD in open(os.path.join(copy, "state", "inject-knowledge.log"), encoding="utf-8").read().splitlines()[-1],
          "inject-knowledge logged to the copy's state/")

    # 5. consolidate (LLM off)
    rc, out, err = run(py("consolidate-memory.py"), payload, env)
    check(rc == 0, "consolidate-memory exit 0")

    # 6. log_lesson THROUGH THE SHIM, then rollup moves it into the copy's LESSONS tail
    rc = subprocess.run(["py", os.path.join(copy, "bin", "log_lesson.py"), "--lesson", NONCE + " rollup",
                         "--project", "Volitility-Model", "--role", "plugin-test"], env=env, cwd=CWD,
                        capture_output=True).returncode
    import glob as _g
    inbox_glob = os.path.join(copy, "projects", "Volitility-Model", "inbox", "plugin-test__*__*.md")
    check(rc == 0 and len(_g.glob(inbox_glob)) == 1, "log_lesson via shim wrote one <role>__<ts>__<sha8>.md entry")
    rc, out, err = run(ps("rollup-runlog.ps1"), {"cwd": CWD, "hook_event_name": "Stop"}, env)
    tail = open(lp, encoding="utf-8").read()
    check(rc == 0 and tail.count(NONCE + " rollup") == 1, "rollup-runlog appended the lesson exactly once")
    check(not _g.glob(inbox_glob), "rollup-runlog moved the inbox entry to processed/")

    # 7. rollup-scorecard and score-subagent (minimal payload; must stay bulletproof)
    rc, out, err = run(py("rollup-scorecard.py"), {"cwd": CWD, "hook_event_name": "Stop"}, env)
    check(rc == 0, "rollup-scorecard exit 0")
    rc, out, err = run(py("score-subagent.py"), {"cwd": CWD, "hook_event_name": "SubagentStop",
                                                 "agent_type": "plugin-test", "agent_id": "t1"}, env)
    check(rc == 0, "score-subagent exit 0 on a minimal payload")

    # 8. flow-board via shim
    rc = subprocess.run(["py", os.path.join(copy, "bin", "flow-board.py"), "--show"], env=env, cwd=CWD,
                        capture_output=True).returncode
    check(rc == 0, "flow-board --show via shim exit 0")

    # 9. live tree untouched
    after = live_snapshot()
    changed = [p for p in before if after.get(p) != before[p]]
    added = [p for p in after if p not in before]
    check(not changed, "live team-memory + settings.json mtimes unchanged (%d changed: %s)" % (len(changed), changed[:3]))
    check(not added, "no files added to the live tree (%s)" % added[:3])

    print("\n%d failure(s)" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
