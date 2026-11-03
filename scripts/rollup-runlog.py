#!/usr/bin/env python3
"""rollup-runlog.py -- Stop hook: roll inbox run-logs into RESUME.md, LESSONS.md and boards.

Port of rollup-runlog.ps1 plus the step-3 machinery:
  LOCK    state/rollup.lock via O_CREAT|O_EXCL. Taken -> exit at once (a lesson that arrives
          after the holder listed the inbox waits for the next turn's rollup: by design).
          Older than 60s -> try to unlink; PermissionError on Windows means the holder is
          alive, so exit. finally: close the fd BEFORE unlinking.
  LEDGER  team-memory/ledger.jsonl, one row per lesson identity:
          {key, first_seen, last_seen, hits, hits_since_promotion, status, dest, norm_text, near_dups}
          key = sha256(norm(project)|norm(role)|norm(lesson)). Seeded on first run from the
          LESSONS head (promoted), LESSONS tail + archive and every board (candidate).
  DEDUP   exact key -> hits += 1, nothing appended. Else word-3-gram Jaccard >= 0.8 against the
          destination's HEAD and CANDIDATES rows -> the match's hits += 1, pair logged to
          CONSOLIDATION.md, nothing appended. Else a new candidate row and an appended block.
  WRITES  temp file + os.replace for every target; the inbox file moves to processed/ only
          after all of its writes succeeded.
  DIVIDER appends go to EOF below '=== CANDIDATES ===', else below the AUTO-APPENDED marker,
          else the divider is appended first. Nothing is ever written above the curated part.
  CAP     tail blocks capped at CAP per file; the oldest move to <stem>-archive.md.
  DAILY   at most once per day, commit ONLY hook-written paths in team-memory (registry
          state/hook-writes.txt, plus state/); skipped while any other file there is unsaved,
          or a curated HEAD was hand-edited. agents/ and agent-memory/ are warn-only (the
          banner names unsaved files). 10s timeout per git call.
Routing: a 'domain:' line -> that project's knowledge board; otherwise LESSONS.md.
Bulletproof: always exit 0, no output, never blocks a turn.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths

MARKER = "<!-- AUTO-APPENDED LESSONS BELOW (rollup-runlog.ps1) -->"
DIVIDER = "=== CANDIDATES ==="
CAP = 20
BOARD_CAP = 30  # board CANDIDATES cap (step 3c); LESSONS tail stays at CAP
STALE_S = 60
JACCARD = 0.8
GIT_TIMEOUT = 10
LOCK = _paths.state("rollup.lock")
LEDGER = os.path.join(_paths.ROOT, "ledger.jsonl")
DAILY = _paths.state(".daily-commit")
AGENTS_DIR = os.environ.get("AGENTS_DIR") or os.path.join(_paths.CLAUDE, "agents")
AGENT_MEMORY = os.environ.get("AGENT_MEMORY_DIR") or os.path.join(_paths.CLAUDE, "agent-memory")


# ---------------------------------------------------------------- text helpers
def norm(s):
    return re.sub(r"[^a-z0-9 ]", "", re.sub(r"\s+", " ", (s or "").lower())).strip()


def key_of(project, role, lesson):
    return hashlib.sha256(("%s|%s|%s" % (norm(project), norm(role), norm(lesson))).encode()).hexdigest()


def shingles(text):
    w = norm(text).split()
    if len(w) < 3:
        return {" ".join(w)} if w else set()
    return {" ".join(w[i:i + 3]) for i in range(len(w) - 2)}


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / float(len(a | b))


def read_raw(path):
    try:
        data = open(path, "rb").read()
    except OSError:
        return None, False
    return data.decode("utf-8-sig"), data.startswith(b"\xef\xbb\xbf")


def write_atomic(path, text, bom=False):
    path = _paths.assert_in_claude(path)
    tmp = path + ".tmp"
    payload = text.encode("utf-8")
    with open(tmp, "wb") as fh:
        fh.write((b"\xef\xbb\xbf" if bom else b"") + payload)
    os.replace(tmp, path)
    _paths.note_write(path)


def nl_of(text):
    return "\r\n" if "\r\n" in (text or "") else "\n"


def split_point(raw):
    """Index just past the divider (preferred) or the AUTO-APPENDED marker, else None."""
    for tok in (DIVIDER, MARKER):
        i = raw.find(tok)
        if i >= 0:
            return i + len(tok)
    return None


def tail_blocks(tail):
    heads = [m.start() for m in re.finditer(r"(?m)^###\s", tail)]
    if not heads:
        return tail, []
    return tail[:heads[0]], [tail[s:(heads[i + 1] if i + 1 < len(heads) else len(tail))]
                             for i, s in enumerate(heads)]


def block_lessons(block):
    """(project, role, [lessons]) from a '### date - project / role' block."""
    first = block.splitlines()[0] if block.splitlines() else ""
    m = re.match(r"###\s+\S+\s+-\s+(.*?)\s*/\s*(.*?)(\s*\(.*\))?\s*$", first)
    proj, role = (m.group(1), m.group(2)) if m else ("", "")
    lessons = [x.strip() for x in re.findall(r"(?mi)^\s*lesson\s*:\s*(.*)$", block) if x.strip()]
    return proj, role, lessons


def head_bullets(head):
    """Top-level '- ' items of a curated head, continuation lines folded in."""
    out, cur = [], None
    for line in head.splitlines():
        if re.match(r"^- ", line):
            if cur:
                out.append(cur)
            cur = line[2:].strip()
        elif cur is not None and line.startswith("  ") and line.strip():
            cur += " " + line.strip()
        else:
            if cur:
                out.append(cur)
            cur = None
    if cur:
        out.append(cur)
    return out


# ---------------------------------------------------------------- lock
def acquire():
    _paths.ensure_state_dir()
    for attempt in (1, 2):
        try:
            fd = os.open(_paths.assert_in_claude(LOCK), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            return fd
        except FileExistsError:
            if attempt == 2:
                return None
            try:
                age = time.time() - os.path.getmtime(LOCK)
            except OSError:
                continue  # vanished between the two calls: retry once
            if age < STALE_S:
                return None
            try:
                os.unlink(LOCK)
            except PermissionError:
                return None  # Windows: an open handle means the holder is alive
            except FileNotFoundError:
                pass
    return None


def release(fd):
    try:
        os.close(fd)  # close BEFORE unlink, or Windows refuses the unlink
    finally:
        try:
            os.unlink(LOCK)
        except OSError:
            pass


# ---------------------------------------------------------------- ledger
def rel(path):
    return os.path.relpath(path, _paths.ROOT).replace("\\", "/")


def board_files():
    import glob
    return sorted(glob.glob(os.path.join(_paths.PROJECTS_DIR, "*", "knowledge", "KNOWLEDGE_BOARD.md")))


def load_ledger():
    rows = {}
    try:
        with open(LEDGER, encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                    rows[r["key"]] = r
                except (ValueError, KeyError):
                    continue
    except OSError:
        return None
    return rows


def save_ledger(rows):
    write_atomic(LEDGER, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows.values()))


def _add(rows, key, text, dest, status, ts):
    r = rows.get(key)
    if r:
        r["hits"] += 1
        return
    rows[key] = {"key": key, "first_seen": ts, "last_seen": ts, "hits": 1, "hits_since_promotion": 0,
                 "status": status, "dest": dest, "norm_text": norm(text), "near_dups": []}


def seed_ledger():
    """First run: every existing lesson gets an identity so its first repeat is recognized."""
    rows, ts = {}, datetime.now().isoformat(timespec="seconds")
    sources = [(_paths.LESSONS, "LESSONS.md")]
    arch = os.path.join(_paths.ROOT, "LESSONS-archive.md")
    sources.append((arch, "LESSONS.md"))
    for b in board_files():
        sources.append((b, rel(b)))
        sources.append((b.replace("KNOWLEDGE_BOARD.md", "KNOWLEDGE_BOARD-archive.md"), rel(b)))
    for path, dest in sources:
        raw, _bom = read_raw(path)
        if raw is None:
            continue
        cut = split_point(raw)
        is_archive = path.endswith("-archive.md")
        head = "" if is_archive else (raw[:cut] if cut is not None else raw)
        tail = raw if is_archive else (raw[cut:] if cut is not None else "")
        for bullet in head_bullets(head):
            _add(rows, key_of("", "", bullet), bullet, dest, "promoted", ts)
        _pre, blocks = tail_blocks(tail)
        for blk in blocks:
            proj, role, lessons = block_lessons(blk)
            for les in lessons:
                _add(rows, key_of(proj, role, les), les, dest, "candidate", ts)
    return rows


def dedup(rows, project, role, lesson, dest, ts):
    """Returns ('exact'|'near'|'new', matched_row_or_None)."""
    k = key_of(project, role, lesson)
    r = rows.get(k)
    if r:
        r["hits"] += 1
        r["last_seen"] = ts
        if r["status"] == "promoted":
            r["hits_since_promotion"] += 1
        return "exact", r
    sh = shingles(lesson)
    best, best_j = None, 0.0
    for row in rows.values():
        if row["dest"] != dest:
            continue
        j = jaccard(sh, shingles(row["norm_text"]))
        if j > best_j:
            best, best_j = row, j
    if best is not None and best_j >= JACCARD:
        best["hits"] += 1
        best["last_seen"] = ts
        if best["status"] == "promoted":
            best["hits_since_promotion"] += 1
        best.setdefault("near_dups", [])
        if len(best["near_dups"]) < 5:
            best["near_dups"].append(lesson[:300])
        log_near(lesson, best, best_j)
        return "near", best
    rows[k] = {"key": k, "first_seen": ts, "last_seen": ts, "hits": 1, "hits_since_promotion": 0,
               "status": "candidate", "dest": dest, "norm_text": norm(lesson), "near_dups": []}
    return "new", None


def log_near(lesson, row, j):
    """Visible to the curator now; consolidate-memory re-renders near-dups from the ledger."""
    try:
        raw, bom = read_raw(_paths.CONSOLIDATION)
        raw = raw or "# Memory Consolidation -- promotion candidates\n"
        if "## Near-duplicates logged by rollup" not in raw:
            raw = raw.rstrip("\n") + "\n\n## Near-duplicates logged by rollup\n"
        raw = raw.rstrip("\n") + "\n- %s J=%.2f %s: \"%s\" ~ existing \"%s\"\n" % (
            datetime.now().strftime("%Y-%m-%d %H:%M"), j, row["status"],
            " ".join(lesson.split())[:160], row["norm_text"][:160])
        write_atomic(_paths.CONSOLIDATION, raw, bom)
    except (OSError, ValueError):
        pass


# ---------------------------------------------------------------- appends + cap
def board_path(project):
    return os.path.join(_paths.project_dir(project, make=True), "knowledge", "KNOWLEDGE_BOARD.md")


def append_block(path, block_lines):
    raw, bom = read_raw(path)
    if raw is None:
        slug = os.path.basename(os.path.dirname(os.path.dirname(path)))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        raw, bom = "# Knowledge board -- %s\n\n%s\n" % (slug, DIVIDER), False
    nl = nl_of(raw)
    if split_point(raw) is None:  # neither divider nor marker: add the divider at EOF first
        raw = raw.rstrip("\r\n") + nl + nl + DIVIDER + nl
    if not raw.endswith(("\n", "\r")):
        raw += nl
    raw += nl + nl.join(block_lines) + nl
    write_atomic(path, raw, bom)


def cap_file(path, cap):
    raw, bom = read_raw(path)
    if raw is None:
        return
    cut = split_point(raw)
    if cut is None:
        return
    head, tail = raw[:cut], raw[cut:]
    prefix, blocks = tail_blocks(tail)
    if len(blocks) <= cap:
        return
    drop, keep = blocks[:len(blocks) - cap], blocks[len(blocks) - cap:]
    stem = os.path.splitext(os.path.basename(path))[0]
    arch = os.path.join(os.path.dirname(path), stem + "-archive.md")
    araw, abom = read_raw(arch)
    nl = nl_of(raw)
    if araw is None:
        araw, abom = "# %s archive (older auto-appended entries rolled off by rollup-runlog)%s" % (stem, nl), False
    araw = araw.rstrip("\r\n") + nl + "".join(drop).rstrip("\r\n") + nl
    write_atomic(arch, araw, abom)           # archive first: a crash leaves a duplicate, never a loss
    write_atomic(path, head + prefix + "".join(keep), bom)


# ---------------------------------------------------------------- run-logs
def parse_runlog(path):
    h = {}
    with open(path, encoding="utf-8-sig") as fh:
        for line in fh:
            m = re.match(r"^\s*([A-Za-z_]+)\s*:\s*(.*)$", line)
            if m:
                h[m.group(1).lower()] = m.group(2).strip()
    return h


def inbox_files():
    out = []
    try:
        for slug in sorted(os.listdir(_paths.PROJECTS_DIR)):
            inbox = os.path.join(_paths.PROJECTS_DIR, slug, "inbox")
            if os.path.isdir(inbox):
                out += [os.path.join(inbox, f) for f in sorted(os.listdir(inbox))
                        if f.endswith(".md") and os.path.isfile(os.path.join(inbox, f))]
    except OSError:
        pass
    return out


def process(path, rows, ts):
    h = parse_runlog(path)
    date = datetime.now().strftime("%Y-%m-%d")
    base = os.path.basename(path)[:-3]
    proj = h.get("project") or os.path.basename(os.path.dirname(os.path.dirname(path)))
    role = h.get("role") or base.split("__", 1)[0]
    resume_row = "| %s | %s | %s | %s | %s | %s |" % (date, proj, role, h.get("task", ""),
                                                       h.get("deliverables", ""), h.get("status", ""))
    raw, bom = read_raw(_paths.RESUME)
    raw = raw if raw is not None else ""
    if raw and not raw.endswith(("\n", "\r")):
        raw += nl_of(raw)
    write_atomic(_paths.RESUME, raw + resume_row + nl_of(raw or "\n"), bom)

    lesson = h.get("lesson")
    if lesson:
        target = board_path(proj) if h.get("domain") else _paths.LESSONS
        outcome, _row = dedup(rows, proj, role, lesson, rel(target), ts)
        if outcome == "new":
            lines = ["### %s - %s / %s" % (date, proj, role), "lesson: %s" % lesson]
            fr = h.get("friction")
            if fr and fr.lower() != "none":
                lines.append("friction: %s" % fr)
            append_block(target, lines)

    processed = os.path.join(os.path.dirname(path), "processed")
    os.makedirs(processed, exist_ok=True)
    dest = _paths.assert_in_claude(os.path.join(processed, "%s__%s.md" % (base, datetime.now().strftime("%Y%m%d%H%M%S"))))
    os.replace(path, dest)
    _paths.note_write(path)   # the inbox file's removal is a hook write too
    _paths.note_write(dest)


# ---------------------------------------------------------------- daily commit
def _git(repo, *args):
    return subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True,
                          timeout=GIT_TIMEOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _dirty(repo):
    """Repo-relative paths with unsaved changes (untracked files listed individually)."""
    p = _git(repo, "status", "--porcelain", "-z", "-uall")
    if p.returncode != 0:
        return None
    out, parts, i = [], p.stdout.split("\0"), 0
    while i < len(parts):
        e = parts[i]
        if len(e) > 3:
            code, path = e[:2], e[3:]
            if code[0] in "RC":   # rename/copy: the next field is the old path
                i += 1
            if "__pycache__" not in path:
                out.append(path)
        i += 1
    return out


def _head_unchanged(repo, relpath):
    """For files with a curated HEAD (LESSONS.md, boards): True when the text above the
    divider/marker matches the last commit, i.e. the hooks only appended below it."""
    try:
        old = _git(repo, "show", "HEAD:" + relpath).stdout
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return False
    new, _bom = read_raw(os.path.join(repo, relpath))
    if new is None:
        return False
    if not old:
        return True   # a board the rollup created this period: nothing curated yet
    co, cn = split_point(old), split_point(new)
    if co is None or cn is None:
        return old.replace("\r\n", "\n") == new.replace("\r\n", "\n")
    return old[:co].replace("\r\n", "\n").strip() == new[:cn].replace("\r\n", "\n").strip()


def _split_file(relpath):
    r = relpath.replace("\\", "/")
    return r == "LESSONS.md" or (r.startswith("projects/") and r.endswith("/knowledge/KNOWLEDGE_BOARD.md"))


def daily_status():
    """{repo: {"machine": [...], "other": [...]}} for team-memory (hook-written vs everything
    else) and, warn-only, agents/ and agent-memory/ (every change there is a hand edit).
    Shared with hook-status.py so the startup banner names the same blocking files."""
    status = {}
    written = _paths.hook_written()
    try:
        d = _dirty(_paths.ROOT) if os.path.isdir(os.path.join(_paths.ROOT, ".git")) else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        d = None
    if d is not None:
        machine, other = [], []
        for rp in d:
            ap = os.path.normcase(os.path.abspath(os.path.join(_paths.ROOT, rp)))
            is_hook = rp.replace("\\", "/").startswith("state/") or ap in written
            if is_hook and _split_file(rp) and not _head_unchanged(_paths.ROOT, rp):
                is_hook = False   # hooks appended, but the curated HEAD was also hand-edited
            (machine if is_hook else other).append(rp)
        status[_paths.ROOT] = {"machine": machine, "other": other}
    for repo in (AGENTS_DIR, AGENT_MEMORY):
        try:
            if os.path.isdir(os.path.join(repo, ".git")):
                d = _dirty(repo)
                if d is not None:
                    status[repo] = {"machine": [], "other": d}
        except (OSError, subprocess.TimeoutExpired, ValueError):
            continue
    return status


def daily_commit():
    """Once per day: commit ONLY hook-written paths in team-memory, and only when no other file
    there is unsaved (otherwise skip and retry next Stop; the banner names the files).
    agents/ and agent-memory/ are never auto-committed: warn only."""
    today = datetime.now().strftime("%Y-%m-%d")
    try:
        if open(DAILY, encoding="utf-8").read().strip() == today:
            return
    except OSError:
        pass
    st = daily_status().get(_paths.ROOT)
    if st is None or st["other"]:
        return    # hand edits pending (or not a repo): never bundle; retry next Stop
    try:
        if st["machine"]:
            for i in range(0, len(st["machine"]), 50):
                _git(_paths.ROOT, "add", "-A", "--", *st["machine"][i:i + 50])
            if _git(_paths.ROOT, "diff", "--cached", "--quiet").returncode == 1:
                _git(_paths.ROOT, "commit", "-q", "-m", "daily memory snapshot %s (hook-written files only)" % today)
            # keep registry entries whose files are still dirty (written after the status call)
            still = {os.path.normcase(os.path.abspath(os.path.join(_paths.ROOT, p))) for p in (_dirty(_paths.ROOT) or [])}
            keep = [p for p in _paths.hook_written() if p in still]
            write_atomic(_paths.HOOK_WRITES, "".join(p + "\n" for p in keep))
        write_atomic(DAILY, today + "\n")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass


# ---------------------------------------------------------------- main
def main():
    try:
        sys.stdin.buffer.read()
    except Exception:
        pass
    fd = acquire()
    if fd is None:
        return  # another rollup is running (or a live holder): next turn picks up the rest
    try:
        rows = load_ledger()
        if rows is None:
            rows = seed_ledger()
            save_ledger(rows)
        ts = datetime.now().isoformat(timespec="seconds")
        files = inbox_files()
        for f in files:
            try:
                process(f, rows, ts)
            except Exception:
                continue  # malformed entry: leave it in the inbox, keep going
        if files:
            # saved even when an entry failed part-way: a block that was appended must be
            # recognised as a repeat when its file is retried next turn
            save_ledger(rows)
        for path in [_paths.LESSONS] + board_files():
            try:
                cap_file(path, CAP if path == _paths.LESSONS else BOARD_CAP)
            except Exception:
                pass
    finally:
        release(fd)
    try:
        daily_commit()
    except Exception:
        pass
    try:
        start_backup()
    except Exception:
        pass


def start_backup():
    """Once per day, after the daily save: start backup-memory.py DETACHED (git bundles of the three
    repos to OneDrive). The Stop hook never waits for it; a failure only shows on the banner.
    A failed day is retried on a later Stop, at most once an hour."""
    status = _paths.state("backup-status.json")
    today = datetime.now().strftime("%Y%m%d")
    try:
        st = json.load(open(status, encoding="utf-8"))
        if st.get("date") == today and st.get("ok"):
            return
        when = datetime.fromisoformat(st.get("when", "2000-01-01T00:00:00"))
        if st.get("date") == today and (datetime.now() - when).total_seconds() < 3600:
            return
    except (OSError, ValueError, TypeError):
        pass
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backup-memory.py")
    flags = (getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
             | getattr(subprocess, "CREATE_NO_WINDOW", 0))
    subprocess.Popen([sys.executable, script, "--quiet"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, close_fds=True, creationflags=flags)


if __name__ == "__main__":
    _paths.utf8_stdio()
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
