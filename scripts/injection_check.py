#!/usr/bin/env python3
"""injection_check.py -- no-LLM check of what the injectors WOULD inject, run on every launch.

Called by hook-status.py (one banner line when OK, one line per failure) and runnable alone:
  py injection_check.py        exit 0 = OK, 1 = any FAIL (prints every line)

Builds each injection with the injectors' own build() functions (no copy of their logic) and checks:
  GATE      team-memory has a commit signed by the approval key (else doctrine + boards are not
            loaded at all: FAIL). Doctrine and board sources below are that commit's blobs.
  DOCTRINE  non-empty, within its budget, no text from below the AUTO-APPENDED marker
  BOARDS    for EVERY team-memory project folder with an approved board, built BY PROJECT NAME (no
            project working folder needed, so nothing can be skipped): within budget, no CANDIDATES
            text, and no distinctive HEAD line of any OTHER project (cross-project leak).
            Working HEADs that differ from the approved ones are counted as pending, not FAIL.
  ROLES     every agents/*.md role built from ONE approved-commit verification: gate configured
            and an approved commit found, within the field cap, no CANDIDATES text, and no
            distinctive line of any OTHER role's approved files (cross-role leak)
A project or role that cannot be built is a FAIL, never a skip. "Distinctive" = a stripped line of
>= 60 chars that is not also in the subject's own source (shared boilerplate is not a leak).
Builders are parameters so tests can prove each comparison goes red (anti-vacuity).
Always returns; never raises into the banner.
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _paths

MIN_LINE = 60
FIELD_CAP = 9500
DIVIDER = "=== CANDIDATES ==="
SKIP_PROJECTS = {"_archive"}


def _module(fname):
    spec = importlib.util.spec_from_file_location(fname.replace("-", "_")[:-3], os.path.join(HERE, fname))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def distinctive(text):
    return {l.strip() for l in (text or "").splitlines() if len(l.strip()) >= MIN_LINE and not l.lstrip().startswith("#")}


def below_divider(text):
    i = (text or "").find(DIVIDER)
    return distinctive(text[i:]) if i >= 0 else set()


def leaks(injected, own_source, others):
    """[(other_name, line)] for distinctive lines of OTHER sources present in injected and absent
    from the subject's own source."""
    own = distinctive(own_source)
    out = []
    for name, src in others.items():
        for line in distinctive(src) - own:
            if line in injected:
                out.append((name, line))
    return out


def board_sources():
    """{project: board_path} for every project folder that has a board on disk."""
    out = {}
    pdir = os.path.join(_paths.ROOT, "projects")
    for p in sorted(os.listdir(pdir)) if os.path.isdir(pdir) else []:
        if p in SKIP_PROJECTS or not os.path.isdir(os.path.join(pdir, p)):
            continue
        b = os.path.join(pdir, p, "knowledge", "KNOWLEDGE_BOARD.md")
        if os.path.isfile(b):
            out[p] = b
    return out


def run(board_builder=None, role_builder=None, team_gate=None):
    """Returns (ok_summary or None, [fail lines]). team_gate: a precomputed team-memory
    (sha, why) so the banner verifies the signature once."""
    fails = []
    ik = _module("inject-knowledge.py")
    sm = _module("subagent-memory.py")
    il = _module("inject-lessons.py")
    G = _module("gate.py")

    # TEAM-MEMORY GATE: doctrine and boards are injected from the newest commit signed by the
    # approval key, so every source below is that commit's blob, never the working tree.
    try:
        tgate = team_gate or G.approved_commit(_paths.ROOT)
    except Exception as e:  # noqa: BLE001
        tgate = (None, "gate check failed (%s)" % e)
    tsha = tgate[0]
    if not tsha:
        fails.append("team-memory gate (doctrine + boards NOT loaded): %s" % tgate[1])
    board_builder = board_builder or (lambda project: ik.build("", project=project, gate=tgate)[0])
    tpend = []

    # DOCTRINE
    try:
        text, info = il.build(gate=tgate)
        raw = (G.show(_paths.ROOT, tsha, os.path.relpath(_paths.LESSONS, _paths.ROOT)) if tsha else None) or ""
        tail = raw[raw.find(il.MARKER):] if il.MARKER in raw else ""
        if tsha and not raw:
            fails.append("doctrine: LESSONS.md is not in approved commit %s" % tsha[:8])
        elif tsha and not text:
            fails.append("doctrine: nothing would be injected")
        if info.get("over"):
            fails.append("doctrine over budget (%d/%d)" % (info["head_chars"], il.HEAD_BUDGET))
        if info.get("pending"):
            tpend.append("LESSONS.md")
        bad = [l for l in distinctive(tail) - distinctive(raw[:raw.find(il.MARKER)] if tail else raw) if l in text]
        if bad:
            fails.append("doctrine carries LESSONS tail text: %s" % bad[0][:70])
    except Exception as e:  # noqa: BLE001 -- reported, never raised
        fails.append("doctrine: build failed (%s)" % e)

    # BOARDS (sources = approved blobs; a board absent from the approved commit is pending)
    srcs = {}
    for p, path in board_sources().items() if tsha else []:
        try:
            with open(path, encoding="utf-8-sig") as fh:
                working = ik.head_of(fh.read())
        except OSError as e:
            fails.append("board %s: unreadable (%s)" % (p, e))
            continue
        full = G.show(_paths.ROOT, tsha, os.path.relpath(path, _paths.ROOT))
        if full is None or G.norm(ik.head_of(full)) != G.norm(working):
            tpend.append("board " + p)
        if full is not None:
            srcs[p] = ik.head_of(full), full
    nboards = 0
    for p, (head, full) in srcs.items():
        try:
            inj = board_builder(p)
        except Exception as e:  # noqa: BLE001
            fails.append("board %s: build failed (%s)" % (p, e))
            continue
        nboards += 1
        if head.strip() and not inj:
            fails.append("board %s: has a HEAD but nothing would be injected" % p)
        if len(inj) > FIELD_CAP:
            fails.append("board %s: %d chars > %d" % (p, len(inj), FIELD_CAP))
        cand = [l for l in below_divider(full) - distinctive(head) if l in inj]
        if cand:
            fails.append("board %s: CANDIDATES text injected: %s" % (p, cand[0][:70]))
        lk = leaks(inj, head, {o: h for o, (h, _f) in srcs.items() if o != p})
        if lk:
            fails.append("LEAK board %s carries %s's line: %s" % (p, lk[0][0], lk[0][1][:70]))

    # ROLES
    roles = sorted(os.path.splitext(n)[0] for n in os.listdir(os.path.join(_paths.CLAUDE, "agents"))
                   if n.endswith(".md")) if os.path.isdir(os.path.join(_paths.CLAUDE, "agents")) else []
    no_folder = [r for r in roles if not os.path.isdir(os.path.join(sm.AGENT_MEMORY, r))]
    if no_folder:  # such a role silently gets no memory: report it, never shrink the count quietly
        fails.append("role(s) with no agent-memory folder (would get no role memory): %s" % ", ".join(no_folder))
    roles = [r for r in roles if r not in no_folder]
    nroles, pend, approved = 0, 0, "none"
    try:
        gate = sm.approved_commit()
    except Exception as e:  # noqa: BLE001
        gate = (None, "gate check failed (%s)" % e)
    if not gate[0]:
        fails.append("role memory gate: %s" % gate[1])
    else:
        approved = gate[0][:8]
        tree = sm.approved_tree(gate[0])
        role_src = {r: "\n".join(sm.approved_files(r, gate[0], tree).values()) for r in roles}
        builder = role_builder or (lambda r: sm.build(r, gate=gate, tree=tree))
        for r in roles:
            try:
                inj, info = builder(r)
            except Exception as e:  # noqa: BLE001
                fails.append("role %s: build failed (%s)" % (r, e))
                continue
            nroles += 1
            pend += info.get("pending", 0)
            if len(inj) > FIELD_CAP:
                fails.append("role %s: %d chars > %d" % (r, len(inj), FIELD_CAP))
            files = sm.approved_files(r, gate[0], tree)
            cand = set().union(*[below_divider(t) for t in files.values()]) if files else set()
            if [l for l in cand if l in inj]:
                fails.append("role %s: CANDIDATES text injected" % r)
            lk = leaks(inj, role_src.get(r, ""), {o: s for o, s in role_src.items() if o != r})
            if lk:
                fails.append("LEAK role %s carries %s's line: %s" % (r, lk[0][0], lk[0][1][:70]))
    if fails:
        return None, fails
    return ("injection OK: doctrine + %d boards (approved %s, %d pending), %d roles isolated (approved %s, %d file(s) pending)"
            % (nboards, tsha[:8], len(tpend), nroles, approved, pend)), []


if __name__ == "__main__":
    _paths.utf8_stdio()
    ok, bad = run()
    for line in bad:
        print("FAIL  " + line)
    if ok:
        print("OK    " + ok)
    sys.exit(1 if bad else 0)
