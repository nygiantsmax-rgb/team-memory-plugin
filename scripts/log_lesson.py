#!/usr/bin/env python3
"""log_lesson.py -- capture a takeaway into the team-memory loop from ANY work, agentic or not.

This is the WRITE side of non-agentic learning. The rollup hook ingests anything in inbox/, so the
main session (or a human) can drop a lesson here and it rolls into RESUME.md + LESSONS.md on the next
Stop-hook fire -- exactly like a subagent's run-log entry.

Path-agnostic (resolves base from THIS file's folder), pure stdlib, cross-platform. Usage:

  python log_lesson.py --lesson "what you learned" [--project "Name"] [--role main-session]
                       [--task "..."] [--deliverables "a,b"] [--friction "..."]

Each call writes its own inbox file <role>__<ts>__<sha8>.md (temp file + os.replace), so two
same-role logs in one turn are both kept; the rollup's ledger dedups repeats by content identity.
Project: --project NAME, else _paths.project_root() ($CLAUDE_PROJECT_DIR / git repo root / cwd).
"""
import argparse
import hashlib
import os
from datetime import datetime
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths


def main():
    ap = argparse.ArgumentParser(description="Log a lesson into the team-memory loop.")
    ap.add_argument('--lesson', default=None, help="the durable, reusable takeaway")
    ap.add_argument('--init-project', default=None, metavar="NAME",
                    help="deliberately create projects/<slug>/ (inbox + knowledge). Hooks never create "
                         "project folders; lessons for a project with no folder go to projects/_unscoped/")
    ap.add_argument('--project', default=None,
                    help="defaults to the resolved project: $CLAUDE_PROJECT_DIR, else git repo root, else cwd")
    ap.add_argument('--role', default='main-session')
    ap.add_argument('--task', default='')
    ap.add_argument('--deliverables', default='')
    ap.add_argument('--status', default='delivered')
    ap.add_argument('--friction', default='none')
    ap.add_argument('--domain', default=None,
                    help="route the lesson to team-memory/domains/<domain>.md (e.g. finance-tools, "
                         "presentations, agent-config) instead of shared LESSONS.md")
    a = ap.parse_args()

    if a.init_project:
        d = _paths.init_project(a.init_project)
        print("Project folder ready: {0}".format(d))
        if not a.lesson:
            return
    if not a.lesson:
        ap.error("--lesson is required (or use --init-project NAME)")

    project = _paths.project_name(explicit=a.project)
    scoped = os.path.isdir(_paths.project_dir(project))
    inbox = Path(_paths.project_dir(project, make=True)) / 'inbox'
    body = "project: {0}\nrole: {1}\ntask: {2}\ndeliverables: {3}\nstatus: {4}\nlesson: {5}\nfriction: {6}\n".format(
        project, a.role, a.task, a.deliverables, a.status, a.lesson, a.friction)
    if a.domain:
        body += "domain: {0}\n".format(a.domain)
    # Unique name: two same-role logs in one turn must not overwrite each other (lessons were lost).
    # Identical content in the same second maps to the same name, which is harmless.
    sha8 = hashlib.sha256(body.encode("utf-8")).hexdigest()[:8]
    dest = inbox / "{0}__{1}__{2}.md".format(a.role, datetime.now().strftime("%Y%m%d%H%M%S"), sha8)
    _paths.assert_in_claude(str(dest))
    tmp = dest.with_suffix(".md.tmp")
    tmp.write_text(body, encoding='utf-8')
    os.replace(str(tmp), str(dest))
    print("Logged lesson to {0}".format(dest))
    if not scoped:
        print("WARNING: project '{0}' has no team-memory folder, so this lesson went to projects/{1}/. "
              "If it is a real project, run: log_lesson.py --init-project \"{2}\"".format(
                  _paths.slug(project), _paths.UNSCOPED, project))
    elif not os.path.isdir(os.path.join(_paths.project_dir(project), "knowledge")):
        print("NOTE: project '{0}' has no knowledge board yet -- check --project / cwd if unexpected.".format(
            _paths.slug(project)))
    target = ("projects/{0}/knowledge/KNOWLEDGE_BOARD.md".format(_paths.slug(project)) if a.domain
              else "LESSONS.md")
    print("Rolls into RESUME.md + {0} on the next Stop-hook fire (end of a turn).".format(target))


if __name__ == '__main__':
    _paths.utf8_stdio()
    main()
