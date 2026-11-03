#!/usr/bin/env python3
"""wire_settings_hooks.py -- engine of revert-to-settings-hooks.ps1 (use when plugin LOADING fails).

Wires settings.json hooks straight to the LIVE clone's scripts, using the LIVE clone's own
hooks/hooks.json with ${CLAUDE_PLUGIN_ROOT} replaced by the LIVE path, so the fallback always runs
the currently deployed code (never the frozen team-memory/bin copies, never DEV). Sets
enabledPlugins[team-memory@team-memory-local] = false in the same write, so nothing double-fires.

Safety: backs settings.json up first (settings.json.pre-revert-<ts>); keeps every other key;
refuses if any resulting hook command points at team-memory\\bin or the DEV clone, or names a
script that does not exist; validates by re-reading. Writes via temp file + os.replace.
Usage: py wire_settings_hooks.py [--claude-dir DIR] [--live DIR]      Exit 0 ok, 1 refused.
"""
import argparse
import json
import os
import shutil
import sys
from datetime import datetime

PLUGIN_ID = "team-memory@team-memory-local"
FORBIDDEN = ("\\team-memory\\bin\\", "/team-memory/bin/", "\\dev\\team-memory-plugin", "/dev/team-memory-plugin")


def main():
    home = os.path.expanduser("~")
    ap = argparse.ArgumentParser()
    ap.add_argument("--claude-dir", default=os.path.join(home, ".claude"))
    ap.add_argument("--live", default=os.path.join(home, ".claude", "team-memory-plugin-live"))
    a = ap.parse_args()
    settings_p = os.path.join(a.claude_dir, "settings.json")
    live = os.path.abspath(a.live)
    with open(os.path.join(live, "hooks", "hooks.json"), encoding="utf-8-sig") as fh:
        plugin_hooks = json.load(fh)["hooks"]
    with open(settings_p, encoding="utf-8-sig") as fh:
        settings = json.load(fh)

    hooks, cmds = {}, []
    for event, entries in plugin_hooks.items():
        hooks[event] = []
        for e in entries:
            ne = {k: v for k, v in e.items() if k != "hooks"}
            ne["hooks"] = []
            for h in e.get("hooks", []):
                nh = dict(h)
                nh["command"] = h["command"].replace("${CLAUDE_PLUGIN_ROOT}/", live + "\\").replace(
                    "${CLAUDE_PLUGIN_ROOT}", live).replace("/", "\\")
                ne["hooks"].append(nh)
                cmds.append(nh["command"])
            hooks[event].append(ne)

    bad = [c for c in cmds if any(f.lower() in c.lower() for f in FORBIDDEN)]
    missing = []
    for c in cmds:
        q = c.split('"')
        if len(q) >= 2 and not os.path.isfile(q[1]):
            missing.append(q[1])
    if bad or missing:
        print("FAIL refused: forbidden=%s missing=%s" % (bad, missing))
        return 1

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    shutil.copy2(settings_p, settings_p + ".pre-revert-" + stamp)
    settings["hooks"] = hooks
    settings.setdefault("enabledPlugins", {})[PLUGIN_ID] = False
    tmp = settings_p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(settings, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, settings_p)

    with open(settings_p, encoding="utf-8-sig") as fh:
        check = json.load(fh)
    n = sum(len(e["hooks"]) for es in check["hooks"].values() for e in es)
    print("OK settings.json wired to LIVE scripts (%d hook commands, plugin disabled; backup %s)"
          % (n, os.path.basename(settings_p) + ".pre-revert-" + stamp))
    for c in cmds:
        print("   " + c)
    return 0


if __name__ == "__main__":
    sys.exit(main())
