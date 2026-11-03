#!/usr/bin/env python3
"""inject-lessons.py -- SessionStart hook: inject the team's standing doctrine.

Injects ONLY the curated head of LESSONS.md (everything above the AUTO-APPENDED marker) plus a
filename manifest of domains/. Budgeted: hook stdout over 10,000 chars is replaced by a 2KB
preview that Claude is not told to open, so the doctrine gets HEAD_BUDGET chars and the whole
output stays under OUT_CAP. Over budget it says so on the FIRST line and trims whole sections
from the bottom (never mid-text) via _paths.trim_sections.

Bulletproof: always exit 0, no-op if LESSONS.md is missing.
"""
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths

MARKER = "<!-- AUTO-APPENDED LESSONS BELOW"
HEAD_BUDGET = 8000
OUT_CAP = 9500


def build():
    """Returns (text, info). info = {head_chars, injected_chars, dropped, over}."""
    info = {"head_chars": 0, "injected_chars": 0, "dropped": [], "over": False}
    try:
        with open(_paths.LESSONS, encoding="utf-8-sig") as fh:
            raw = fh.read()
    except OSError:
        return "", info
    i = raw.find(MARKER)
    head = (raw[:i] if i >= 0 else raw).strip()
    info["head_chars"] = len(head)
    if not head:
        return "", info

    lines = []
    if len(head) > HEAD_BUDGET:
        info["over"] = True
        lines.append("DOCTRINE OVER BUDGET (%d/%d) - curator must trim" % (len(head), HEAD_BUDGET))
    kept, dropped, fallback = _paths.trim_sections(head, HEAD_BUDGET)
    info["dropped"] = dropped
    if fallback and dropped:
        lines.append("NO ## SECTIONS IN LESSONS.md head - trimmed at paragraph boundaries")
    lines.append("## Team standing doctrine (apply this session; source: ~/.claude/team-memory/LESSONS.md)")
    lines.append(kept)
    if dropped:
        lines.append(_paths.not_loaded_line(dropped))
    info["injected_chars"] = len(kept)

    names = sorted(os.path.splitext(os.path.basename(p))[0]
                   for p in glob.glob(os.path.join(_paths.DOMAINS_DIR, "*.md"))
                   if not p.endswith("-archive.md"))
    if names:
        manifest = ("\nDomain stores available (read on demand, not injected): " + ", ".join(names)
                    + " -- at ~/.claude/team-memory/domains/<name>.md")
        if len("\n".join(lines)) + len(manifest) + 1 <= OUT_CAP:
            lines.append(manifest)
    text = "\n".join(lines)
    if len(text) > OUT_CAP:  # cannot happen with the budgets above; belt and braces
        text = "\n".join(lines[:-1]) if len(lines) > 1 else text
    return text, info


def main():
    try:
        sys.stdin.buffer.read()
    except Exception:
        pass
    text, _info = build()
    if text:
        # JSON additionalContext (not plain stdout): one field, measured against the cap.
        # ensure_ascii=False so non-ASCII is not inflated 6x by \\u escapes.
        sys.stdout.write(json.dumps({"hookSpecificOutput": {
            "hookEventName": "SessionStart", "additionalContext": text}},
            ensure_ascii=False) + "\n")


if __name__ == "__main__":
    _paths.utf8_stdio()
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
