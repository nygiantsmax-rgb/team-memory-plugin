#!/usr/bin/env python3
"""_paths.py -- shared path model for the team-memory system (imported by every bin/ script).

Decouples CODE location (bin/) from DATA location so scripts can move without breaking.
Layout:
  team-memory/                      ROOT (override with env TEAM_MEMORY_DIR for testing)
    LESSONS.md RESUME.md CONSOLIDATION.md CONTEXT-DISCIPLINE.md   <- cross-cutting corpus
    domains/<domain>.md                                          <- cross-project, by domain
    bin/                                                         <- code (this dir)
    config/  routing.json consolidate-config.json monitor-config.json judge-prompt.txt
    state/   .consolidate-state.json inject-domain-memory.log    <- framework watermarks/logs
    projects/<project-slug>/                                     <- PER-PROJECT generated data
      inbox/ (+ processed/)  runs.jsonl  SCORECARD.md  VIOLATIONS.md  .scorecard-state.json

WRITE GUARD: every write-side script routes output paths through assert_in_claude() so the
system can NEVER write into a project's own repo -- only under ~/.claude.
"""
import os
import re

HOME = os.path.expanduser("~")
CLAUDE = os.path.join(HOME, ".claude")
ROOT = os.environ.get("TEAM_MEMORY_DIR") or os.path.join(CLAUDE, "team-memory")

# cross-cutting corpus (top-level)
LESSONS = os.path.join(ROOT, "LESSONS.md")
RESUME = os.path.join(ROOT, "RESUME.md")
CONSOLIDATION = os.path.join(ROOT, "CONSOLIDATION.md")
DOMAINS_DIR = os.path.join(ROOT, "domains")

# framework
CONFIG_DIR = os.path.join(ROOT, "config")
STATE_DIR = os.path.join(ROOT, "state")
PROJECTS_DIR = os.path.join(ROOT, "projects")

# harness-written subagent transcripts (NOT ours -- we only read these)
HARNESS_PROJECTS = os.path.join(CLAUDE, "projects")


def slug(project):
    """Project folder-name -> slug: spaces to hyphens (matches the agents' run-log convention,
    so the inbox an agent writes == the folder the monitor/rollup read)."""
    return re.sub(r"\s+", "-", (project or "unknown").strip()) or "unknown"


def project_dir(project, make=False):
    d = os.path.join(PROJECTS_DIR, slug(project))
    if make:
        try:
            os.makedirs(os.path.join(d, "inbox", "processed"), exist_ok=True)
        except OSError:
            pass
    return d


def config(name):
    return os.path.join(CONFIG_DIR, name)


def state(name):
    return os.path.join(STATE_DIR, name)


def ensure_state_dir():
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
    except OSError:
        pass


def assert_in_claude(path):
    """Write guard: refuse any output path outside the safe zone. Safe = under the team-memory
    ROOT (covers a TEAM_MEMORY_DIR test override) OR under ~/.claude. A project repo path is
    neither, so the system can never write into a project's own files. Returns abspath or raises."""
    ap = os.path.abspath(path)
    for base in (os.path.abspath(ROOT), os.path.abspath(CLAUDE)):
        try:
            if os.path.commonpath([ap, base]) == base:
                return ap
        except ValueError:
            continue  # different drive
    raise ValueError("refusing to write outside the team-memory/.claude safe zone: %s" % ap)
