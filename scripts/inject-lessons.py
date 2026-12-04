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
import gate as G

MARKER = "<!-- AUTO-APPENDED LESSONS BELOW"
HEAD_BUDGET = 8000
OUT_CAP = 9500


def head_of(raw):
    i = raw.find(MARKER)
    return (raw[:i] if i >= 0 else raw).strip()


def build(gate=None):
    """Returns (text, info). info = {head_chars, injected_chars, dropped, over, approved, pending}.
    APPROVAL GATE (v2.1.0): the head comes from the newest team-memory commit signed by the pinned
    key (gate.py), never from the working tree. No approved commit -> a one-line notice instead.
    gate: precomputed (sha, why) from G.approved_commit (injection_check)."""
    info = {"head_chars": 0, "injected_chars": 0, "dropped": [], "over": False, "approved": None, "pending": False}
    repo = _paths.ROOT
    sha, why = gate or G.approved_commit(repo)
    raw = G.show(repo, sha, os.path.relpath(_paths.LESSONS, repo)) if sha else None
    if raw is None:
        info["approved"] = "none"
        why = why or "LESSONS.md is not in the approved commit"
        return "[Standing doctrine NOT loaded: %s. Unapproved doctrine is not trusted.]" % why, info
    info["approved"] = sha[:8]
    try:
        with open(_paths.LESSONS, encoding="utf-8-sig") as fh:
            info["pending"] = G.norm(head_of(fh.read())) != G.norm(head_of(raw))
    except OSError:
        pass
    head = head_of(raw)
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
    lines.append("## Team standing doctrine (apply this session; source: ~/.claude/team-memory/LESSONS.md, approved commit %s)"
                 % sha[:8])
    lines.append(kept)
    if dropped:
        lines.append(_paths.not_loaded_line(dropped))
    if info["pending"]:
        lines.append("[The LESSONS.md head has edits pending user approval; they are NOT loaded and not trusted.]")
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
