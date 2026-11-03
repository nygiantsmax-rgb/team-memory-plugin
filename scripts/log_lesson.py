#!/usr/bin/env python3
"""log_lesson.py -- capture a takeaway into the team-memory loop from ANY work, agentic or not.

This is the WRITE side of non-agentic learning. The rollup hook ingests anything in inbox/, so the
main session (or a human) can drop a lesson here and it rolls into RESUME.md + LESSONS.md on the next
Stop-hook fire -- exactly like a subagent's run-log entry.

Path-agnostic (resolves base from THIS file's folder), pure stdlib, cross-platform. Usage:

  python log_lesson.py --lesson "what you learned" [--project "Name"] [--role main-session]
                       [--task "..."] [--deliverables "a,b"] [--friction "..."]

One entry per (project, role) per turn -- re-running overwrites your own file (matches the
"overwrite only your own file" convention), so the rollup never double-counts.
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths


def main():
    ap = argparse.ArgumentParser(description="Log a lesson into the team-memory loop.")
    ap.add_argument('--lesson', required=True, help="the durable, reusable takeaway")
    ap.add_argument('--project', default=None, help="defaults to the current directory name")
    ap.add_argument('--role', default='main-session')
    ap.add_argument('--task', default='')
    ap.add_argument('--deliverables', default='')
    ap.add_argument('--status', default='delivered')
    ap.add_argument('--friction', default='none')
    ap.add_argument('--domain', default=None,
                    help="route the lesson to team-memory/domains/<domain>.md (e.g. finance-tools, "
                         "presentations, agent-config) instead of shared LESSONS.md")
    a = ap.parse_args()

    project = a.project or Path.cwd().name
    inbox = Path(_paths.project_dir(project, make=True)) / 'inbox'
    dest = inbox / "{0}.md".format(a.role)
    _paths.assert_in_claude(str(dest))
    body = "project: {0}\nrole: {1}\ntask: {2}\ndeliverables: {3}\nstatus: {4}\nlesson: {5}\nfriction: {6}\n".format(
        project, a.role, a.task, a.deliverables, a.status, a.lesson, a.friction)
    if a.domain:
        body += "domain: {0}\n".format(a.domain)
    dest.write_text(body, encoding='utf-8')
    print("Logged lesson to {0}".format(dest))
    target = ("projects/{0}/knowledge/KNOWLEDGE_BOARD.md".format(_paths.slug(project)) if a.domain
              else "LESSONS.md")
    print("Rolls into RESUME.md + {0} on the next Stop-hook fire (end of a turn).".format(target))


if __name__ == '__main__':
    _paths.utf8_stdio()
    main()
