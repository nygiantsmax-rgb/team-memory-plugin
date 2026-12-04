#!/usr/bin/env python3
"""hook-status.py -- SessionStart hook: show which team-memory hooks are live this session.

Prints a concise status banner via systemMessage (user-visible at session start) AND
additionalContext (so the model can restate it). Shows the SessionStart source
(startup/resume/compact) and the char count of every injected block, so an over-budget or
truncated injection is visible instead of silent. ASCII-only. Always exit 0.

Wiring check: run from the plugin (a sibling hooks/hooks.json exists) a hook is OK when the
plugin wires it, DOUBLE when settings.json wires it too. Run from team-memory/bin (pre-plugin)
a hook is OK when settings.json wires it.
"""
import importlib.util
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths

SETTINGS = os.environ.get("TEAM_MEMORY_SETTINGS") or os.path.join(_paths.CLAUDE, "settings.json")
BIN = os.path.dirname(os.path.abspath(__file__))
PLUGIN_HOOKS = os.path.join(os.path.dirname(BIN), "hooks", "hooks.json")
PLUGIN_ID = "team-memory@team-memory-local"


def _plugin_enabled():
    try:
        with open(SETTINGS, encoding="utf-8-sig") as fh:
            return json.load(fh).get("enabledPlugins", {}).get(PLUGIN_ID) is True
    except (OSError, ValueError, AttributeError):
        return False


# Plugin mode = this script sits in a plugin checkout AND the plugin is enabled. After
# revert-to-settings-hooks.ps1 the same LIVE scripts run via settings.json with the plugin
# disabled; that is settings mode, not DOUBLE.
FROM_PLUGIN = os.path.isfile(PLUGIN_HOOKS) and _plugin_enabled()

# expected team-memory hooks: (event, script stem, label). Stem matches .py or .ps1.
EXPECTED = [
    ("SessionStart", "consolidate-memory", "consolidate"),
    ("SessionStart", "inject-lessons", "inject-lessons"),
    ("SessionStart", "inject-knowledge", "inject-knowledge"),
    ("SubagentStart", "subagent-memory", "role-memory"),
    ("SubagentStart", "subagent-doctrine", "role-doctrine"),
    ("SubagentStop", "score-subagent", "monitor"),
    ("Stop", "rollup-runlog", "rollup-runlog"),
    ("Stop", "rollup-scorecard", "rollup-scorecard"),
]


def _load(name):
    try:
        with open(name, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def wired_commands(cfg, event):
    out = []
    try:
        for entry in cfg.get("hooks", {}).get(event, []):
            for h in entry.get("hooks", []):
                if h.get("command"):
                    out.append(h["command"])
    except Exception:
        pass
    return out


def _wired(cfg, event, stem):
    return any((stem + ".py") in c or (stem + ".ps1") in c for c in wired_commands(cfg, event))


def status_of(settings, plugin, event, stem):
    """OK / DOUBLE (plugin + settings: parallel rollups duplicate lessons) / settings (legacy
    wiring while running from the plugin) / no-file / unwired."""
    in_plugin = _wired(plugin, event, stem)
    in_settings = _wired(settings, event, stem)
    exists = any(os.path.isfile(os.path.join(BIN, stem + ext)) for ext in (".py", ".ps1"))
    if FROM_PLUGIN:
        if in_plugin and in_settings:
            return "DOUBLE"
        if in_plugin:
            return "OK" if exists else "no-file"
        return "settings" if in_settings else "unwired"
    if in_settings:
        return "OK" if exists else "no-file"
    return "unwired"


def _module(fname):
    spec = importlib.util.spec_from_file_location(fname.replace("-", "_")[:-3],
                                                  os.path.join(BIN, fname))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def budgets(cwd, gate=None):
    """Char counts of the injected blocks, computed by the injectors' own build() functions.
    gate: the team-memory (sha, why), verified ONCE per banner (each verification may take seconds)."""
    out = []
    try:
        _t, li = _module("inject-lessons.py").build(gate=gate)
        tag = " OVER BUDGET" if li["over"] else ""
        if li["approved"] == "none":
            out.append("doctrine NOT LOADED (no approved commit)")
        else:
            out.append(("doctrine %d/%d chars%s (approved %s%s)" % (
                li["injected_chars"], li["head_chars"], tag, li["approved"],
                ", edits pending" if li["pending"] else ""))
                if li["head_chars"] else "doctrine: none")
    except Exception:
        out.append("doctrine: n/a")
    try:
        _t, ki = _module("inject-knowledge.py").build(cwd, gate=gate)
        if ki["files"] and ki["approved"] == "none":
            out.append("board NOT LOADED (no approved commit)")
        elif ki["files"]:
            tag = " TRIMMED (%d sections not loaded)" % len(ki["dropped"]) if ki["dropped"] else ""
            pend = " (%d pending)" % len(ki["pending"]) if ki["pending"] else ""
            out.append("board %d/%d chars%s%s" % (ki["injected_chars"], ki["chars"], tag, pend))
        else:
            out.append("board: none")
    except Exception:
        out.append("board: n/a")
    return "   ".join(out)


BACKUP_FAILED = []


def backup_line():
    """'last 2026-11-03 OK (3 bundles, 1.2 MB) -> <dest>' or FAILED / stale / none yet."""
    try:
        st = json.load(open(_paths.state("backup-status.json"), encoding="utf-8"))
    except (OSError, ValueError):
        BACKUP_FAILED.append("no backup has run yet (backup-memory.py)")
        return "none yet"
    d = st.get("date", "?")
    pretty = "%s-%s-%s" % (d[:4], d[4:6], d[6:8]) if len(d) == 8 else d
    repos = st.get("repos", {})
    size = sum(r.get("bytes", 0) for r in repos.values()) / 1048576.0
    if not st.get("ok"):
        bad = ["%s: %s" % (n, r.get("verify")) for n, r in repos.items() if r.get("verify") != "OK"]
        BACKUP_FAILED.append("backup FAILED on %s (%s) -- older bundles kept" % (
            pretty, "; ".join(bad)[:160] or st.get("error")))
        return "last %s FAILED -> %s" % (pretty, st.get("dest"))
    try:
        age = (datetime.now() - datetime.strptime(d, "%Y%m%d")).days
    except ValueError:
        age = 0
    if age > 2:
        BACKUP_FAILED.append("last good backup is %d days old" % age)
    return "last %s OK (%d bundles, %.1f MB) -> %s" % (pretty, len(repos), size, st.get("dest"))


def over_budget_roles():
    """Role memory folders whose *.md total exceeds the SubagentStart budget (9k)."""
    try:
        sm = _module("subagent-memory.py")
        root, budget = sm.AGENT_MEMORY, sm.BUDGET
    except Exception:
        return []
    out = []
    try:
        for role in sorted(os.listdir(root)):
            d = os.path.join(root, role)
            if not os.path.isdir(d):
                continue
            total = 0
            for n in os.listdir(d):
                if n.endswith(".md") and not n.endswith("-archive.md"):  # archives are never injected
                    try:
                        total += len(open(os.path.join(d, n), encoding="utf-8-sig").read())
                    except OSError:
                        pass
            if total > budget:
                out.append("%s %.1fk" % (role, total / 1000.0))
    except OSError:
        pass
    return out


def flag(path, key):
    return bool(_load(path).get(key))


def main():
    settings = _load(SETTINGS)
    plugin = _load(PLUGIN_HOOKS) if FROM_PLUGIN else {}
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
    except Exception:
        payload = {}
    cwd = payload.get("cwd") or os.getcwd()
    source = payload.get("source") or "?"
    slug = _paths.slug(_paths.project_name(cwd))
    slug_missing = not os.path.isdir(_paths.project_dir(slug))

    st = {label: status_of(settings, plugin, ev, stem) for ev, stem, label in EXPECTED}
    judge = "on" if flag(_paths.config("monitor-config.json"), "llm_judge") else "off"
    dream = "on" if flag(_paths.config("consolidate-config.json"), "llm_consolidate") else "off"
    try:
        tgate = _module("gate.py").approved_commit(_paths.ROOT)
    except Exception as e:  # noqa: BLE001 -- the banner must never die
        tgate = (None, "gate check failed (%s)" % e)

    lines = [
        "Team-memory system -- hooks live this session (source: %s):" % source,
        "  (%s, scripts at %s)" % ("team-memory plugin" if FROM_PLUGIN else
                                   "settings.json wiring (plugin disabled or absent)", BIN),
        "  READ     inject-lessons [%s]  inject-knowledge [%s]  consolidate [%s]" % (
            st["inject-lessons"], st["inject-knowledge"], st["consolidate"]),
        "  MONITOR  subagent-memory [%s]  subagent-doctrine [%s]  score-subagent [%s]   (LLM judge: %s)" % (
            st["role-memory"], st["role-doctrine"], st["monitor"], judge),
        "  WRITE    rollup-runlog [%s]    rollup-scorecard [%s]   (dream: %s)" % (
            st["rollup-runlog"], st["rollup-scorecard"], dream),
        "  INJECTED %s" % budgets(cwd, tgate),
        "  BACKUP   %s" % backup_line(),
        "  Knowledge -> projects/%s/knowledge/ (per-project)   Process -> LESSONS.md   Craft -> agent-memory/" % slug,
    ]
    try:  # no-LLM injection check every launch (injection_check.py); loud on any failure
        ok, bad = _module("injection_check.py").run(team_gate=tgate)
    except Exception as e:  # noqa: BLE001 -- the banner must never die
        ok, bad = None, ["injection check crashed: %s" % e]
    if ok:
        lines.insert(6, "  CHECK    " + ok)
    else:
        lines.insert(6, "  CHECK    FAILED (%d) -- see FAIL lines; run scripts/injection_check.py" % len(bad))
        for b in bad[:6]:
            lines.append("  FAIL     " + b)
        if len(bad) > 6:
            lines.append("  FAIL     ... %d more" % (len(bad) - 6))
    if slug_missing:
        lines.append("  WARNING  project '%s' (from %s) has no team-memory folder: this session's lessons and "
                     "runs go to projects/%s/. Real project? log_lesson.py --init-project \"%s\"" % (
                         slug, _paths.project_root(cwd), _paths.UNSCOPED, _paths.project_name(cwd)))
    try:
        for repo, s in sorted(_module("rollup-runlog.py").daily_status().items()):
            if s["other"]:
                names = s["other"][:6]
                more = len(s["other"]) - len(names)
                what = ("daily save SKIPPED, unsaved non-hook files" if repo == _paths.ROOT
                        else "unsaved hand edits (never auto-committed)")
                lines.append("  WARNING  %s: %s: %s%s -- commit them with their own message" % (
                    os.path.basename(repo.rstrip("\\/")), what, ", ".join(names),
                    " (+%d more)" % more if more else ""))
    except Exception:
        pass
    for b in BACKUP_FAILED:
        lines.append("  WARNING  %s" % b)
    over = over_budget_roles()
    if over:
        lines.append("  WARNING  role memory over 9k (partly loaded; curator should trim): %s" % ", ".join(over))
    doubled = sorted(label for label, s in st.items() if s == "DOUBLE")
    if doubled:
        lines.append("  WARNING  wired TWICE (plugin + settings.json): %s -- remove the settings.json "
                     "entries or run the plugin's revert script" % ", ".join(doubled))
    banner = "\n".join(lines).encode("ascii", "replace").decode("ascii")

    print(json.dumps({
        "systemMessage": banner,
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": "[startup status] " + banner,
        },
    }))


if __name__ == "__main__":
    _paths.utf8_stdio()
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
