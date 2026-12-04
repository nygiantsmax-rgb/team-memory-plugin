#!/usr/bin/env python3
"""subagent-memory.py -- SubagentStart hook: auto-load the spawned role's own memory.

Role = payload agent_type, with any plugin prefix stripped (everything up to the last ':').
Loads ~/.claude/agent-memory/<role>/MEMORY.md first, then the other *.md files in sorted order,
up to BUDGET chars. Every file passes through _paths.trim_sections (never cut mid-text); text
below a '=== CANDIDATES ===' divider is not loaded. Anything left out is named in a footer:
"[Not loaded - read on demand in <dir>: ...]".

APPROVAL GATE (v2.1.0): files are read from the newest agent-memory commit SIGNED by the approval
key pinned in config/memory-signing.json ({"gnupghome", "fingerprint"}), via `git show`, never
from the working tree. Unsigned commits, commits signed by any other key, and uncommitted edits
are not loaded; the footer counts them as pending approval. No config, no gpg, or no signed
commit -> a one-line notice and no memory (fail closed). Verification runs HERE, not in a git
hook (git hooks are skippable with --no-verify). The command line pins gpg.program and
gpg.format, so a repo-local git config cannot swap the verifier.

Output ONLY via hookSpecificOutput.additionalContext JSON (plain stdout does not reach a
subagent). No folder (built-in agents, workflow-subagent) -> no output. One log line per spawn
to state/subagent-memory.log: ts, role, chars, dropped, approved commit. Always exit 0.
"""
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths

BUDGET = 9000
DIVIDER = "=== CANDIDATES ==="
AGENT_MEMORY = os.environ.get("AGENT_MEMORY_DIR") or os.path.join(_paths.CLAUDE, "agent-memory")
SIGNING_CONFIG = "memory-signing.json"
SCAN = 30          # newest commits searched for an approved one
GIT_TIMEOUT = 4
GIT_GPG = r"C:\Program Files\Git\usr\bin\gpg.exe"


def _gpg():
    for p in (GIT_GPG, shutil.which("gpg")):
        if p and os.path.isfile(p):
            return p
    return None


def _gnupghome(gpg, home):
    """MSYS gpg (Git for Windows) reads C:/... as a RELATIVE path; give it /c/... instead."""
    h = home.replace("\\", "/")
    if "/usr/bin/" in gpg.replace("\\", "/").lower() and len(h) > 2 and h[1] == ":":
        return "/" + h[0].lower() + h[2:]
    return h


def _git(args, env=None):
    return subprocess.run(["git", "-C", AGENT_MEMORY] + args, capture_output=True, env=env,
                          timeout=GIT_TIMEOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def approved_commit():
    """(sha, None) for the newest commit signed by the pinned key, else (None, reason)."""
    try:
        with open(_paths.config(SIGNING_CONFIG), encoding="utf-8-sig") as fh:
            cfg = json.load(fh)
    except (OSError, ValueError):
        return None, "approval gate not configured (config/%s)" % SIGNING_CONFIG
    fpr = str(cfg.get("fingerprint", "")).replace(" ", "").upper()
    home = str(cfg.get("gnupghome", ""))
    if len(fpr) != 40 or not home:
        return None, "config/%s needs a 40-hex fingerprint and gnupghome" % SIGNING_CONFIG
    gpg = _gpg()
    if not gpg:
        return None, "gpg not found"
    env = dict(os.environ, GNUPGHOME=_gnupghome(gpg, home))
    p = _git(["-c", "gpg.program=" + gpg.replace("\\", "/"), "-c", "gpg.format=openpgp",
              "log", "-n", str(SCAN), "--format=%H%x09%G?%x09%GF%x09%GP"], env)
    for line in p.stdout.decode("utf-8", "replace").splitlines():
        sha, st, gf, gp = (line.split("\t") + ["", "", "", ""])[:4]
        if st in ("G", "U") and fpr in (gf.strip().upper(), gp.strip().upper()):
            return sha, None
    return None, "no commit signed by the approval key in the newest %d" % SCAN


def approved_files(role, sha):
    """{name: text} for the role folder's *.md blobs AT the approved commit."""
    out = {}
    p = _git(["ls-tree", "%s:%s" % (sha, role)])
    for line in p.stdout.decode("utf-8", "replace").splitlines():
        meta, _tab, name = line.partition("\t")
        if meta.split()[1:2] != ["blob"] or not name.endswith(".md"):
            continue
        b = _git(["show", "%s:%s/%s" % (sha, role, name)])
        if b.returncode == 0:
            out[name] = b.stdout.decode("utf-8-sig", "replace").replace("\r\n", "\n")
    return out


def pending(role, sha):
    """Files in the role folder that differ from the approved commit (later commits, edits, new files)."""
    names = set()
    for args in (["diff", "--name-only", sha, "--", role + "/"],
                 ["ls-files", "--others", "--exclude-standard", "--", role + "/"]):
        p = _git(args)
        names.update(n for n in p.stdout.decode("utf-8", "replace").splitlines() if n.strip())
    return sorted(names)


def role_of(payload):
    raw = (payload.get("agent_type") or payload.get("agentType") or "").strip()
    role = raw.rsplit(":", 1)[-1].strip()
    if not role or "/" in role or "\\" in role or ".." in role:
        return None
    return role


def _head(text):
    i = text.find(DIVIDER)
    return (text[:i] if i >= 0 else text).strip()


def build(role):
    """Returns (context or "", info). info = {dir, chars, dropped, files, approved, pending}."""
    d = os.path.join(AGENT_MEMORY, role)
    info = {"dir": d, "chars": 0, "dropped": [], "files": 0, "approved": None, "pending": 0}
    if not os.path.isdir(d):
        return "", info
    sha, why = approved_commit()
    if not sha:
        info["approved"] = "none"
        text = "[Role memory for %s NOT loaded: %s. Unapproved files are not trusted.]" % (role, why)
        info["chars"] = len(text)
        return text, info
    info["approved"] = sha[:8]
    files = approved_files(role, sha)
    waiting = pending(role, sha)
    info["pending"] = len(waiting)
    # *-archive.md is moved-out craft: kept on disk for on-demand reading, never injected
    names = sorted(n for n in files if n != "MEMORY.md" and not n.endswith("-archive.md"))
    order = (["MEMORY.md"] if "MEMORY.md" in files else []) + names
    info["files"] = len(order)
    parts, used, dropped = [], 0, []
    for name in order:
        text = _head(files[name])
        if not text:
            continue
        block_head = "### %s\n" % name
        room = BUDGET - used - len(block_head) - 2
        if room < 200:  # not enough room for anything meaningful: name the whole file
            dropped.append(name)
            continue
        kept, lost, _fb = _paths.trim_sections(text, room)
        if not kept:
            dropped.append(name)
            continue
        parts.append(block_head + kept)
        used += len(block_head) + len(kept) + 2
        if lost:
            dropped.append("%s (%d sections)" % (name, len(lost)))
    footer = ""
    if dropped:
        footer = "\n\n[Not loaded - read on demand in %s: %s]" % (d, "; ".join(dropped))
    if waiting:
        footer += ("\n\n[%d file(s) in %s changed since the last approved commit %s; NOT loaded "
                   "until the user approves them]" % (len(waiting), d, sha[:8]))
    if not parts:
        if not waiting:
            return "", info
        text = footer.strip()
        info["chars"] = len(text)
        return text, info
    body = "\n\n".join(parts)
    text = ("## Your role memory (%s), approved commit %s, auto-loaded by the SubagentStart hook\n\n%s%s"
            % (role, sha[:8], body, footer))
    info["chars"] = len(text)
    info["dropped"] = dropped
    return text, info


def log(role, info):
    try:
        _paths.ensure_state_dir()
        path = _paths.assert_in_claude(_paths.state("subagent-memory.log"))
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("%s role=%s chars=%d dropped=%s approved=%s pending=%d\n" % (
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"), role or "(none)",
                info.get("chars", 0), ",".join(info.get("dropped") or []) or "-",
                info.get("approved") or "-", info.get("pending", 0)))
    except (OSError, ValueError):
        pass


def main():
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
    except Exception:
        payload = {}
    role = role_of(payload)
    text, info = build(role) if role else ("", {"chars": 0, "dropped": [], "approved": None, "pending": 0})
    log(role or (payload.get("agent_type") or "(none)"), info)
    if text:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {
            "hookEventName": "SubagentStart", "additionalContext": text}}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    _paths.utf8_stdio()
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
