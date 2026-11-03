#!/usr/bin/env python3
"""hook-status.py -- SessionStart hook: show which team-memory hooks are live this session.

Prints a concise status banner via systemMessage (user-visible at session start, before the
first message) AND additionalContext (so the model can restate it in its first reply as a
backstop if the UI doesn't render systemMessage). ASCII-only. Bulletproof: always exit 0.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths

SETTINGS = os.path.join(_paths.CLAUDE, "settings.json")
BIN = os.path.dirname(os.path.abspath(__file__))
# plugin layout: <plugin>/scripts/ (this dir) and <plugin>/hooks/hooks.json
PLUGIN_HOOKS = os.path.join(os.path.dirname(BIN), "hooks", "hooks.json")

# expected team-memory hooks: (event, script-basename, label)
EXPECTED = [
    ("SessionStart", "consolidate-memory.py", "consolidate"),
    ("SessionStart", "inject-lessons.ps1", "inject-lessons"),
    ("SessionStart", "inject-knowledge.py", "inject-knowledge"),
    ("SubagentStop", "score-subagent.py", "monitor"),
    ("Stop", "rollup-runlog.ps1", "rollup-runlog"),
    ("Stop", "rollup-scorecard.py", "rollup-scorecard"),
]


def wired_commands(settings, event):
    out = []
    try:
        for entry in settings.get("hooks", {}).get(event, []):
            for h in entry.get("hooks", []):
                cmd = h.get("command", "")
                if cmd:
                    out.append(cmd)
    except Exception:
        pass
    return out


def status_of(settings, plugin, event, script):
    """OK = wired by the plugin and present. DOUBLE = ALSO wired in settings.json: hooks on one
    event run in parallel, so two rollups can both read an inbox file before either moves it
    (duplicate lesson blocks that evict real ones from the capped tail). settings = legacy wiring
    only (plugin hooks.json does not list it)."""
    in_plugin = any(script in c for c in wired_commands(plugin, event))
    in_settings = any(script in c for c in wired_commands(settings, event))
    exists = os.path.isfile(os.path.join(BIN, script))
    if in_plugin and in_settings:
        return "DOUBLE"
    if in_plugin:
        return "OK" if exists else "no-file"
    return "settings" if in_settings else "unwired"


def flag(path, key):
    try:
        return bool(json.load(open(path, encoding="utf-8-sig")).get(key))
    except (OSError, ValueError):
        return False


def main():
    try:
        settings = json.load(open(SETTINGS, encoding="utf-8-sig"))
    except (OSError, ValueError):
        settings = {}
    try:
        plugin = json.load(open(PLUGIN_HOOKS, encoding="utf-8-sig"))
    except (OSError, ValueError):
        plugin = {}
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
    except Exception:
        payload = {}
    cwd = payload.get("cwd") or os.getcwd()
    slug = _paths.slug(os.path.basename(cwd.rstrip("\\/")) or "unknown")

    st = {label: status_of(settings, plugin, ev, scr) for ev, scr, label in EXPECTED}
    judge = "on" if flag(_paths.config("monitor-config.json"), "llm_judge") else "off"
    dream = "on" if flag(_paths.config("consolidate-config.json"), "llm_consolidate") else "off"

    lines = [
        "Team-memory system -- hooks live this session:",
        "  READ     inject-lessons [%s]  inject-knowledge [%s]  consolidate [%s]" % (
            st["inject-lessons"], st["inject-knowledge"], st["consolidate"]),
        "  MONITOR  score-subagent [%s]   (LLM judge: %s)" % (st["monitor"], judge),
        "  WRITE    rollup-runlog [%s]    rollup-scorecard [%s]   (dream: %s)" % (
            st["rollup-runlog"], st["rollup-scorecard"], dream),
        "  Knowledge -> projects/%s/knowledge/ (per-project)   Process -> LESSONS.md   Craft -> agent-memory/" % slug,
    ]
    doubled = sorted(label for label, s in st.items() if s == "DOUBLE")
    if doubled:
        lines.append("  WARNING  wired TWICE (plugin + settings.json): %s -- remove the settings.json "
                     "entries or run the plugin's revert script" % ", ".join(doubled))
    lines.insert(1, "  (team-memory plugin, scripts at %s)" % BIN)
    banner = "\n".join(lines)

    print(json.dumps({
        "systemMessage": banner,
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": "[startup status] " + banner,
        },
    }))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
