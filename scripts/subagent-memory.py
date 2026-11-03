#!/usr/bin/env python3
"""subagent-memory.py -- SubagentStart hook: auto-load the spawned role's own memory.

Role = payload agent_type, with any plugin prefix stripped (everything up to the last ':').
Loads ~/.claude/agent-memory/<role>/MEMORY.md first, then the other *.md files in sorted order,
up to BUDGET chars. Every file passes through _paths.trim_sections (never cut mid-text); text
below a '=== CANDIDATES ===' divider is not loaded. Anything left out is named in a footer:
"[Not loaded - read on demand in <dir>: ...]".

Output ONLY via hookSpecificOutput.additionalContext JSON (plain stdout does not reach a
subagent). No folder (built-in agents, workflow-subagent) -> no output. One log line per spawn
to state/subagent-memory.log: ts, role, chars, dropped. Always exit 0.
"""
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths

BUDGET = 9000
DIVIDER = "=== CANDIDATES ==="
AGENT_MEMORY = os.environ.get("AGENT_MEMORY_DIR") or os.path.join(_paths.CLAUDE, "agent-memory")


def role_of(payload):
    raw = (payload.get("agent_type") or payload.get("agentType") or "").strip()
    role = raw.rsplit(":", 1)[-1].strip()
    if not role or "/" in role or "\\" in role or ".." in role:
        return None
    return role


def _read(path):
    try:
        with open(path, encoding="utf-8-sig") as fh:
            text = fh.read()
    except OSError:
        return None
    i = text.find(DIVIDER)
    return (text[:i] if i >= 0 else text).strip()


def build(role):
    """Returns (context or "", info). info = {dir, chars, dropped, files}."""
    d = os.path.join(AGENT_MEMORY, role)
    info = {"dir": d, "chars": 0, "dropped": [], "files": 0}
    if not os.path.isdir(d):
        return "", info
    # *-archive.md is moved-out craft: kept on disk for on-demand reading, never injected
    names = sorted(n for n in os.listdir(d)
                   if n.endswith(".md") and n != "MEMORY.md" and not n.endswith("-archive.md"))
    order = (["MEMORY.md"] if os.path.isfile(os.path.join(d, "MEMORY.md")) else []) + names
    info["files"] = len(order)
    parts, used, dropped = [], 0, []
    for name in order:
        text = _read(os.path.join(d, name))
        if not text:
            continue
        block_head = "### %s\n" % name
        room = BUDGET - used - len(block_head) - 2
        if room < 200:  # not enough room for anything meaningful: name the whole file
            dropped.append(name)
            continue
        kept, lost, _fb = _paths.trim_sections(text, room)
        if not kept:
            dropped.append(name)
            continue
        parts.append(block_head + kept)
        used += len(block_head) + len(kept) + 2
        if lost:
            dropped.append("%s (%d sections)" % (name, len(lost)))
    if not parts:
        return "", info
    body = "\n\n".join(parts)
    footer = ""
    if dropped:
        footer = "\n\n[Not loaded - read on demand in %s: %s]" % (d, "; ".join(dropped))
    text = ("## Your role memory (%s), auto-loaded by the SubagentStart hook\n\n%s%s"
            % (role, body, footer))
    info["chars"] = len(text)
    info["dropped"] = dropped
    return text, info


def log(role, info):
    try:
        _paths.ensure_state_dir()
        path = _paths.assert_in_claude(_paths.state("subagent-memory.log"))
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("%s role=%s chars=%d dropped=%s\n" % (
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"), role or "(none)",
                info.get("chars", 0), ",".join(info.get("dropped") or []) or "-"))
    except (OSError, ValueError):
        pass


def main():
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
    except Exception:
        payload = {}
    role = role_of(payload)
    text, info = build(role) if role else ("", {"chars": 0, "dropped": []})
    log(role or (payload.get("agent_type") or "(none)"), info)
    if text:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {
            "hookEventName": "SubagentStart", "additionalContext": text}}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    _paths.utf8_stdio()
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
