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
import sys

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


UNSCOPED = "_unscoped"


def project_dir(project, make=False):
    """Folder of `project`. make=False: the path, whether or not it exists (for reads/checks).
    make=True (every WRITER): the existing project folder, with inbox/processed ensured inside it;
    if projects/<slug>/ does NOT exist, projects/_unscoped/ instead. A hook never creates a project
    folder: sessions started in the home folder or a temp dir made stray projects (<username>, tmp, Temp).
    New projects are created deliberately with init_project() (log_lesson.py --init-project NAME)."""
    d = os.path.join(PROJECTS_DIR, slug(project))
    if make:
        if not os.path.isdir(d):
            d = os.path.join(PROJECTS_DIR, UNSCOPED)
        try:
            os.makedirs(os.path.join(d, "inbox", "processed"), exist_ok=True)
        except OSError:
            pass
    return d


def init_project(project):
    """The ONLY way a project folder is created: projects/<slug>/{inbox/processed, knowledge}."""
    d = assert_in_claude(os.path.join(PROJECTS_DIR, slug(project)))
    os.makedirs(os.path.join(d, "inbox", "processed"), exist_ok=True)
    os.makedirs(os.path.join(d, "knowledge"), exist_ok=True)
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


def _git_common_parent(start):
    """Parent of `git rev-parse --git-common-dir` (which returns the .git folder itself, possibly
    relative). Maps a worktree to its parent repo. None if not in a repo or git is unavailable."""
    import subprocess
    try:
        p = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=start, capture_output=True,
                           text=True, timeout=3, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    out = (p.stdout or "").strip()
    if p.returncode != 0 or not out:
        return None
    gd = out if os.path.isabs(out) else os.path.join(start, out)
    return os.path.dirname(os.path.abspath(gd).rstrip("\\/"))


def project_root(cwd=None):
    """Directory that names the project, resolved in order:
      1. $CLAUDE_PROJECT_DIR (stable when cwd changes mid-session), else cwd
      2. mapped through the parent of `git rev-parse --git-common-dir`, so a worktree or a repo
         subfolder resolves to the parent repo (applied to (1) as well: a session launched INSIDE a
         worktree still names the parent project)
    An explicit --project NAME (log_lesson / flow-board) bypasses this entirely."""
    start = os.environ.get("CLAUDE_PROJECT_DIR") or cwd or os.getcwd()
    start = os.path.abspath(start)
    if os.path.isdir(start):
        repo = _git_common_parent(start)
        if repo:
            return repo
    return start


def project_name(cwd=None, explicit=None):
    """Project folder name for slug(): explicit name > project_root(cwd) basename."""
    if explicit:
        return explicit
    return os.path.basename(project_root(cwd).rstrip("\\/")) or "unknown"


def utf8_stdio():
    """Every hook calls this first: Windows Python defaults stdout to cp1252, which crashes or
    garbles lessons containing arrows / em-dashes."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def transcript_slug(cwd):
    """Claude's own project-dir name for a cwd: every non-alphanumeric char -> '-'."""
    return re.sub(r"[^A-Za-z0-9]", "-", cwd or "")


def own_transcript(payload):
    """Path of THIS agent's transcript if it exists, else None. Checks only
    agent_transcript_path and the direct agent-<agent_id>.jsonl path: no glob, so it is cheap
    enough for the phantom path that fires every ~32s."""
    p = payload.get("agent_transcript_path") or payload.get("agentTranscriptPath")
    if p and os.path.isfile(p):
        return p
    agent_id = payload.get("agent_id") or payload.get("agentId")
    session_id = payload.get("session_id") or payload.get("sessionId")
    cwd = payload.get("cwd") or ""
    if agent_id and session_id and cwd:
        p = os.path.join(HARNESS_PROJECTS, transcript_slug(cwd), session_id, "subagents",
                         "agent-%s.jsonl" % agent_id)
        if os.path.isfile(p):
            return p
    return None


def is_phantom(payload):
    """Phantom SubagentStop = agent_type empty AND no transcript file of its own.
    Claude Code 2.1.x fires these for background-agent ticks (#87689), internal forks (#87065)
    and the Windows desktop app (#88995). A transcript PATH that is merely present does not make
    the event real. Phantoms never feed memory: no judge, no lesson, no memory file."""
    agent_type = (payload.get("agent_type") or payload.get("agentType") or "").strip()
    return not agent_type and own_transcript(payload) is None


def trim_sections(text, budget):
    """Fit text into budget chars WITHOUT cutting mid-text. Returns (kept, dropped_titles,
    used_fallback). Splits on '\\n## '; a chunk still over budget (or a file with no '## ') falls
    back to '\\n### ', then to blank lines, then to list items (a line starting '- ', '* ' or
    'N. ' at column 0, continuation lines kept with their item). Whole chunks are dropped from
    the bottom; a single item larger than the budget is dropped whole, never cut."""
    text = (text or "").strip()
    if len(text) <= budget:
        return text, [], False

    def split(t, sep):
        parts = t.split(sep)
        return [parts[0]] + [sep.lstrip("\n") + p for p in parts[1:]]

    used_fallback = "\n## " not in "\n" + text
    chunks = split(text, "\n## ") if not used_fallback else [text]
    refined = []
    for c in chunks:
        if len(c) <= budget:
            refined.append(c)
            continue
        used_fallback = True
        sub = split(c, "\n### ") if "\n### " in c else [c]
        for s in sub:
            if len(s) <= budget:
                refined.append(s)
                continue
            for para in re.split(r"\n\s*\n", s):
                if len(para) <= budget:
                    refined.append(para)
                else:
                    refined.extend(re.split(r"\n(?=(?:[-*]|\d+\.) )", para))

    # Rejoin with the separator the text actually had: list items that were adjacent lines stay
    # single-newline separated; sections/paragraphs get a blank line.
    kept, dropped, used, stop, prev = [], [], 0, False, None
    for c in refined:
        c = c.strip("\n")
        if not c:
            continue
        sep = "\n" if (prev is not None and (prev + "\n" + c) in text) else "\n\n"
        add = len(c) + (len(sep) if kept else 0)
        if not stop and used + add <= budget:
            kept.append((sep if kept else "") + c)
            used += add
            prev = c
        else:
            stop = True  # keep order: once something is dropped, drop everything after it
            title = c.splitlines()[0].strip().lstrip("#").strip()
            dropped.append(title[:60] + ("..." if len(title) > 60 else ""))
    return "".join(kept), dropped, used_fallback


def not_loaded_line(dropped, limit=12):
    """'Not loaded (read the file): ...' with at most `limit` titles, so the footer itself can
    never push an injection over the cap."""
    shown = dropped[:limit]
    more = len(dropped) - len(shown)
    return "Not loaded (read the file): " + "; ".join(shown) + (" (+%d more)" % more if more else "")


HOOK_WRITES = state("hook-writes.txt")


def note_write(path):
    """Record that a memory HOOK wrote `path`. The daily save commits only hook-written paths
    (plus state/), so a hand edit can never be bundled into a 'daily memory snapshot'."""
    try:
        ensure_state_dir()
        with open(HOOK_WRITES, "a", encoding="utf-8") as fh:
            fh.write(os.path.abspath(path) + "\n")
    except OSError:
        pass


def hook_written():
    try:
        with open(HOOK_WRITES, encoding="utf-8") as fh:
            return {os.path.normcase(l.strip()) for l in fh if l.strip()}
    except OSError:
        return set()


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
