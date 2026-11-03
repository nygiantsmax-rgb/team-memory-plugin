#!/usr/bin/env python3
"""inject-knowledge.py -- SessionStart hook: auto-load THIS project's knowledge tree.

Per-project knowledge model: each project has its own tree at team-memory/projects/<slug>/knowledge/
(facts, conventions, findings). This hook injects that tree for the current cwd's project, so the
session starts knowing the project's specifics -- WITHOUT bleeding one project's knowledge into
another. Cross-cutting PROCESS doctrine (LESSONS.md) is injected separately by inject-lessons.ps1;
reusable role craft lives in agent-memory/<role>/ (read by agents at their own startup).

Bulletproof: always exit 0; silent no-op if the project has no knowledge tree yet. utf-8-sig stdin.
"""
import glob as _glob
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths

MAX_CHARS = 6000


def main():
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
    except Exception:
        payload = {}
    cwd = payload.get("cwd") or os.getcwd()
    project = os.path.basename(cwd.rstrip("\\/")) or "unknown"
    kdir = os.path.join(_paths.project_dir(project), "knowledge")

    files = sorted(_glob.glob(os.path.join(kdir, "*.md")))
    files = [f for f in files if not f.endswith("-archive.md")]

    # ground-truth firing log
    try:
        _paths.ensure_state_dir()
        with open(_paths.state("inject-knowledge.log"), "a", encoding="utf-8") as lg:
            lg.write("%s source=%s cwd=%s -> %s\n" % (
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                payload.get("source", "?"), cwd,
                _paths.slug(project) if files else "(no knowledge tree)"))
    except OSError:
        pass

    if not files:
        return
    parts, total = [], 0
    for f in files:
        try:
            text = open(f, encoding="utf-8-sig").read().strip()
        except OSError:
            continue
        if total + len(text) > MAX_CHARS:
            text = text[:max(0, MAX_CHARS - total)] + "\n[... truncated -- read the file for the rest]"
        parts.append(text)
        total += len(text)
        if total >= MAX_CHARS:
            break
    if not parts:
        return
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": ("## Project knowledge auto-loaded: %s "
                                  "(~/.claude/team-memory/projects/%s/knowledge/)\n%s"
                                  % (_paths.slug(project), _paths.slug(project), "\n\n".join(parts))),
        },
        "suppressOutput": True,
    }))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
