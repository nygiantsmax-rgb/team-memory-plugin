#!/usr/bin/env python3
"""gate.py -- the approval gate shared by every injector (v2.1.0).

What gets injected is read from the NEWEST commit of a repo whose signature verifies (git %G? G
or U) AND whose signing key (or its primary) fingerprint equals the one pinned in
team-memory/config/memory-signing.json {"gnupghome", "fingerprint"}. Never from the working tree.
  agent-memory repo -> role memory        (subagent-memory.py)
  team-memory repo  -> LESSONS.md head    (inject-lessons.py, subagent-doctrine.py)
                    -> board HEADs        (inject-knowledge.py)
Fail closed: no config, no gpg, no approved commit -> (None, reason).

Verification is in the injector, not a git hook (git hooks are skippable with --no-verify).
gpg.program (Git for Windows' gpg) and gpg.format=openpgp are pinned on the command line, so a
repo-local git config cannot swap the verifier. Signed commits are found with ONE
`git log --pretty=raw` (gpgsig header, no verification), then verified newest first, so a long run
of unsigned daily-save commits costs nothing extra. One deadline bounds the whole search.
"""
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths

SIGNING_CONFIG = "memory-signing.json"
SCAN = 400                 # newest commits searched for an approved one
GIT_TIMEOUT = 4
VERIFY_DEADLINE_S = 6      # whole search, under the 10 s hook timeouts
GIT_GPG = r"C:\Program Files\Git\usr\bin\gpg.exe"
EMPTY = "(no approved commit)"
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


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


def git(repo, args, env=None, data=None):
    return subprocess.run(["git", "-C", repo] + args, capture_output=True, env=env, input=data,
                          timeout=GIT_TIMEOUT, creationflags=_NOWIN)


def signing_config():
    """(fingerprint, gnupghome) or (None, reason)."""
    try:
        with open(_paths.config(SIGNING_CONFIG), encoding="utf-8-sig") as fh:
            cfg = json.load(fh)
    except (OSError, ValueError):
        return None, "approval gate not configured (config/%s)" % SIGNING_CONFIG
    fpr = str(cfg.get("fingerprint", "")).replace(" ", "").upper()
    home = str(cfg.get("gnupghome", ""))
    if len(fpr) != 40 or not home:
        return None, "config/%s needs a 40-hex fingerprint and gnupghome" % SIGNING_CONFIG
    return fpr, home


def signed_candidates(repo, scan=SCAN):
    """Shas (newest first) among the newest `scan` commits that CARRY a signature (unverified)."""
    out, cur = [], None
    raw = git(repo, ["log", "-n", str(scan), "--pretty=raw"]).stdout.decode("utf-8", "replace")
    for line in raw.splitlines():
        if line.startswith("commit "):
            cur = line.split()[1]
        elif line.startswith("gpgsig ") and cur and (not out or out[-1] != cur):
            out.append(cur)
    return out


def approved_commit(repo, scan=SCAN):
    """(sha, None) for the newest commit in repo signed by the pinned key, else (None, reason)."""
    fpr, home = signing_config()
    if not fpr:
        return None, home
    gpg = _gpg()
    if not gpg:
        return None, "gpg not found"
    if not os.path.isdir(os.path.join(repo, ".git")) and not os.path.isfile(os.path.join(repo, ".git")):
        return None, "%s is not a git repo" % repo
    env = dict(os.environ, GNUPGHOME=_gnupghome(gpg, home))
    pin = ["-c", "gpg.program=" + gpg.replace("\\", "/"), "-c", "gpg.format=openpgp"]
    deadline = time.monotonic() + VERIFY_DEADLINE_S
    for sha in signed_candidates(repo, scan):
        if time.monotonic() > deadline:
            return None, "signature verification exceeded %ds (fail closed)" % VERIFY_DEADLINE_S
        p = git(repo, pin + ["log", "-n", "1", "--format=%G?%x09%GF%x09%GP", sha], env)
        st, gf, gp = (p.stdout.decode("utf-8", "replace").strip().split("\t") + ["", "", ""])[:3]
        if st in ("G", "U") and fpr in (gf.strip().upper(), gp.strip().upper()):
            return sha, None
    return None, "no commit signed by the approval key in the newest %d of %s" % (scan, os.path.basename(repo.rstrip("\\/")))


def tree(repo, sha, prefix=None, suffix=".md"):
    """{path: text} for blobs at sha (one ls-tree + one cat-file --batch). Paths use '/'."""
    args = ["ls-tree", "-r", "--full-tree", sha] + (["--", prefix] if prefix else [])
    entries = []
    for line in git(repo, args).stdout.decode("utf-8", "replace").splitlines():
        meta, _tab, path = line.partition("\t")
        f = meta.split()
        if len(f) == 3 and f[1] == "blob" and path.endswith(suffix):
            entries.append((f[2], path))
    if not entries:
        return {}
    p = git(repo, ["cat-file", "--batch"], data="".join(b + "\n" for b, _p in entries).encode("ascii"))
    out, data, pos = {}, p.stdout, 0
    for _blob, path in entries:
        nl = data.find(b"\n", pos)
        head = data[pos:nl].split()
        if len(head) < 3 or head[1] != b"blob":
            break
        size = int(head[2])
        out[path] = data[nl + 1:nl + 1 + size].decode("utf-8-sig", "replace").replace("\r\n", "\n")
        pos = nl + 1 + size + 1
    return out


def show(repo, sha, path):
    """Text of one file at sha, or None if absent."""
    p = git(repo, ["show", "%s:%s" % (sha, path.replace("\\", "/"))])
    if p.returncode != 0:
        return None
    return p.stdout.decode("utf-8-sig", "replace").replace("\r\n", "\n")


def norm(text):
    """Comparison form for 'is the working copy the approved copy': LF, no BOM, stripped."""
    return (text or "").replace("\r\n", "\n").lstrip("\ufeff").strip()
