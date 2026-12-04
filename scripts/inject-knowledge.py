#!/usr/bin/env python3
"""inject-knowledge.py -- SessionStart hook: auto-load THIS project's knowledge tree.

Per-project knowledge model: each project has its own tree at team-memory/projects/<slug>/knowledge/
(facts, conventions, findings). This hook injects that tree for the current cwd's project, so the
session starts knowing the project's specifics -- WITHOUT bleeding one project's knowledge into
another. Cross-cutting PROCESS doctrine (LESSONS.md) is injected separately by inject-lessons.py.

Only each file's curated HEAD (above '=== CANDIDATES ===', or the legacy AUTO-APPENDED marker) is
injected, budget MAX_CHARS. Trimming is section-aware (_paths.trim_sections): whole sections are
dropped from the bottom and listed as "Not loaded", never cut mid-text.

Bulletproof: always exit 0; silent no-op if the project has no knowledge tree yet. utf-8-sig stdin.
"""
import glob as _glob
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths

MAX_CHARS = 5000
DIVIDER = "=== CANDIDATES ==="
MARKER = "<!-- AUTO-APPENDED LESSONS BELOW"


def head_of(text):
    """Only the curated HEAD is injected: text above the CANDIDATES divider, else above the
    legacy AUTO-APPENDED marker, else the whole file. The comment line that introduces the
    divider is dropped with it."""
    for tok in (DIVIDER, MARKER):
        i = text.find(tok)
        if i >= 0:
            head = text[:i]
            lines = head.rstrip().splitlines()
            if lines and lines[-1].lstrip().startswith("<!--") and "divider" in lines[-1].lower():
                lines = lines[:-1]
            return "\n".join(lines).strip()
    return text.strip()


def build(cwd, project=None):
    """Returns (context_text or "", info). info = {slug, chars, injected_chars, dropped, files}.
    project: build for this team-memory project name instead of resolving cwd (injection_check)."""
    project = project or _paths.project_name(cwd)
    slug = _paths.slug(project)
    kdir = os.path.join(_paths.project_dir(project), "knowledge")
    files = [f for f in sorted(_glob.glob(os.path.join(kdir, "*.md"))) if not f.endswith("-archive.md")]
    info = {"slug": slug, "chars": 0, "injected_chars": 0, "dropped": [], "files": len(files)}
    texts = []
    for f in files:
        try:
            with open(f, encoding="utf-8-sig") as fh:
                texts.append(head_of(fh.read()))
        except OSError:
            continue
    full = "\n\n".join(t for t in texts if t)
    info["chars"] = len(full)
    if not full:
        return "", info
    kept, dropped, fallback = _paths.trim_sections(full, MAX_CHARS)
    info["dropped"] = dropped
    info["injected_chars"] = len(kept)
    head = "## Project knowledge auto-loaded: %s (~/.claude/team-memory/projects/%s/knowledge/)" % (slug, slug)
    parts = []
    if dropped:
        parts.append("BOARD OVER BUDGET (%d/%d)" % (len(full), MAX_CHARS))
        if fallback:
            parts.append("NO ## SECTIONS IN %s board - trimmed at paragraph boundaries" % slug)
    parts += [head, kept]
    if dropped:
        parts.append(_paths.not_loaded_line(dropped))
    return "\n".join(parts), info


def main():
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
    except Exception:
        payload = {}
    cwd = payload.get("cwd") or os.getcwd()
    text, info = build(cwd)

    # ground-truth firing log
    try:
        _paths.ensure_state_dir()
        with open(_paths.state("inject-knowledge.log"), "a", encoding="utf-8") as lg:
            lg.write("%s source=%s cwd=%s -> %s\n" % (
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                payload.get("source", "?"), cwd,
                "%s (%d/%d chars)" % (info["slug"], info["injected_chars"], info["chars"])
                if info["files"] else "(no knowledge tree)"))
    except OSError:
        pass

    if not text:
        return
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": text,
        },
        "suppressOutput": True,
    }))


if __name__ == "__main__":
    _paths.utf8_stdio()
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
