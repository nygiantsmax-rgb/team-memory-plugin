#!/usr/bin/env python3
"""subagent-doctrine.py -- SubagentStart hook: give a named custom role the standing doctrine.

SessionStart output reaches only the main session (verified 2026-11-02: no subagent transcript
contained the LESSONS head), so without this a role's craft rules that point at "the LESSONS
head" pointed at text the role never saw. Injects the same budgeted LESSONS head that
inject-lessons.py builds (one source of truth for the budget and trimming), as its OWN
additionalContext field, separate from subagent-memory.py's role memory. Since v2.1.0 that head is
read from the newest team-memory commit signed by the approval key (gate.py), so a subagent gets
only approved doctrine, or the one-line "NOT loaded" notice when there is none.

Named custom roles only: agent_type (plugin prefix stripped) must have a definition file in
~/.claude/agents/<role>.md (override AGENTS_DIR). Built-ins (Explore, general-purpose, Plan,
claude-code-guide, ...) and workflow-subagent get nothing. Always exit 0.
"""
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _paths

AGENTS_DIR = os.environ.get("AGENTS_DIR") or os.path.join(_paths.CLAUDE, "agents")


def custom_role(payload):
    raw = (payload.get("agent_type") or payload.get("agentType") or "").strip()
    role = raw.rsplit(":", 1)[-1].strip()
    if not role or "/" in role or "\\" in role or ".." in role:
        return None
    return role if os.path.isfile(os.path.join(AGENTS_DIR, role + ".md")) else None


def doctrine_text():
    spec = importlib.util.spec_from_file_location("inject_lessons", os.path.join(HERE, "inject-lessons.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    text, info = mod.build()
    # the main-session manifest line points at files by path; keep it, it is short and useful
    return text, info


def main():
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
    except Exception:
        payload = {}
    role = custom_role(payload)
    if not role:
        return
    text, _info = doctrine_text()
    if not text:
        return
    text = text.replace("## Team standing doctrine (apply this session;",
                        "## Team standing doctrine for %s (auto-loaded by the SubagentStart hook;" % role, 1)
    sys.stdout.write(json.dumps({"hookSpecificOutput": {
        "hookEventName": "SubagentStart", "additionalContext": text}}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    _paths.utf8_stdio()
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
