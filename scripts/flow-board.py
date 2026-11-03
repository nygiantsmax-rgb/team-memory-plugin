#!/usr/bin/env python3
"""flow-board.py -- per-project live shared scratchpad for a multi-agent flow.

Lowers INTRA-flow lookups: subagents in the same fan-out are otherwise isolated, so agent B
re-discovers what agent A just found. The flow board is a per-project append-only note file that
agents CHECK before a broad search and APPEND to after a reusable finding.

Per project: team-memory/projects/<slug>/flow-board.md   (slug from cwd, like the rest of the system)

Usage:
  py flow-board.py --show                                 # read the board (agents: before searching)
  py flow-board.py --note "fact + where" --role <role>    # append a finding (atomic; parallel-safe)
  py flow-board.py --reset                                 # archive + start fresh (orchestrator, at flow start)

Atomic single-write appends so parallel agents don't clobber. Guarded to ~/.claude. ASCII; exit 0.
"""
import argparse
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths

HEADER = ("# Flow board -- %s\n"
          "Shared findings for the CURRENT multi-agent flow. Agents: CHECK before a broad search;\n"
          "APPEND anything another agent would otherwise re-look-up. Cite the board instead of re-searching.\n\n")


def board_path(project):
    return os.path.join(_paths.project_dir(project, make=True), "flow-board.md")


def ensure_header(path, project):
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        _paths.assert_in_claude(path)
        with open(path, "w", encoding="utf-8") as f:
            f.write(HEADER % project)
        _paths.note_write(path)


def main():
    ap = argparse.ArgumentParser(description="Per-project flow board (shared scratchpad).")
    ap.add_argument("--note")
    ap.add_argument("--role", default="agent")
    ap.add_argument("--project", default=None)
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--reset", action="store_true")
    a = ap.parse_args()

    project = _paths.project_name(explicit=a.project)
    path = board_path(project)

    if a.reset:
        if os.path.isfile(path) and os.path.getsize(path) > len(HEADER % project):
            arch = os.path.join(_paths.project_dir(project, make=True), "inbox", "processed",
                                "flow-board-%s.md" % datetime.now().strftime("%Y%m%d%H%M%S"))
            try:
                _paths.assert_in_claude(arch)
                os.replace(path, arch)
                _paths.note_write(path)
                _paths.note_write(arch)
            except (OSError, ValueError):
                pass
        ensure_header(path, project)
        print("flow board reset: %s" % path)
        return

    if a.note:
        ensure_header(path, project)
        line = "- %s [%s] %s\n" % (datetime.now().strftime("%H:%M"), a.role, a.note.strip())
        try:
            _paths.assert_in_claude(path)
            with open(path, "a", encoding="utf-8") as f:   # atomic append
                f.write(line)
            _paths.note_write(path)
            print("noted to flow board (%s)" % os.path.basename(_paths.project_dir(project)))
        except (OSError, ValueError) as e:
            sys.stderr.write("flow-board note failed: %s\n" % e)
        return

    # default / --show
    if os.path.isfile(path):
        try:
            sys.stdout.write(open(path, encoding="utf-8-sig").read())
        except OSError:
            pass
    else:
        print("(flow board empty for this project)")


if __name__ == "__main__":
    _paths.utf8_stdio()
    try:
        main()
    except Exception as e:
        sys.stderr.write("flow-board error: %s\n" % e)
    sys.exit(0)
