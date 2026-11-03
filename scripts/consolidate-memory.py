#!/usr/bin/env python3
"""consolidate-memory.py -- SessionStart hook: improve the memory store before work begins.

The WRITE-side counterpart to the inject-* read hooks. Runs a mechanical "consolidation pass"
over LESSONS.md and domains/*.md:
  1. DEDUP  -- drop exact-duplicate dated lesson blocks (keep the newest copy).
  2. SURFACE -- detect facts that keep recurring across blocks/stores and write them to
     CONSOLIDATION.md as promotion candidates (the memory-curator / user promotes).
  3. (opt-in) DREAM -- if consolidate-config.json {"llm_consolidate": true}, a throttled,
     recursion-guarded `claude -p` drafts doctrine-promotion suggestions from the candidates.

SAFETY: standing doctrine ABOVE the AUTO-APPENDED marker is preserved byte-for-byte -- only
dated blocks below it are touched, and only exact duplicates are removed. Bulletproof: always
exit 0. utf-8-sig stdin. Base dir overridable via TEAM_MEMORY_DIR for testing.
"""
import glob as _glob
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths

BASE = _paths.ROOT
MARKER = "<!-- AUTO-APPENDED LESSONS BELOW (rollup-runlog.ps1) -->"
CONSOLIDATION = _paths.CONSOLIDATION
STATE = _paths.state(".consolidate-state.json")
CONFIG = _paths.config("consolidate-config.json")
RECUR_THRESHOLD = 3          # a fact seen in >= N blocks is a promotion candidate
SIG_LEN = 55                 # chars of normalized lesson used as a coarse signature
DEFAULT_THROTTLE_H = 12      # min hours between recurring-scan / CONSOLIDATION rewrites
CELL_CAP = 160               # display only: max chars of a fact rendered in a table cell
LLM_FACT_CAP = 1500          # prompt only: max chars of a fact sent to the dream model
NO_CANDIDATES = "(no promotion candidates this pass)"   # grounding rule 5 sentinel


def stores():
    files = [os.path.join(BASE, "LESSONS.md")]
    files += sorted(p for p in _glob.glob(os.path.join(BASE, "domains", "*.md"))
                    if not p.endswith("-archive.md"))
    return [f for f in files if os.path.isfile(f)]


def read_raw(path):
    """Read WITHOUT newline translation (preserve CRLF) and report a UTF-8 BOM, so a
    rewrite round-trips byte-for-byte on untouched parts."""
    try:
        data = open(path, "rb").read()
    except OSError:
        return None, False
    bom = data.startswith(b"\xef\xbb\xbf")
    return data.decode("utf-8-sig"), bom


def write_raw(path, text, bom):
    payload = text.encode("utf-8")
    if bom:
        payload = b"\xef\xbb\xbf" + payload
    with open(path, "wb") as f:
        f.write(payload)


def split_marker(raw):
    i = raw.find(MARKER)
    if i < 0:
        return None, None, None
    cut = i + len(MARKER)
    return raw[:cut], raw[cut:], cut


def block_spans(tail):
    """Yield each dated block's EXACT text plus the tail's leading text before the first
    block -- so reassembly is byte-preserving."""
    heads = [m.start() for m in re.finditer(r"(?m)^###\s", tail)]
    if not heads:
        return tail, []
    prefix = tail[:heads[0]]
    blocks = []
    for idx, start in enumerate(heads):
        end = heads[idx + 1] if idx + 1 < len(heads) else len(tail)
        blocks.append(tail[start:end])
    return prefix, blocks


def blocks_of(tail):
    _, blocks = block_spans(tail)
    return blocks


def lesson_text(block):
    m = re.search(r"(?mi)^\s*lesson\s*:\s*(.*)$", block)
    return m.group(1).strip() if m else ""


def norm(s):
    return re.sub(r"[^a-z0-9 ]", "", re.sub(r"\s+", " ", s.lower())).strip()


def block_key(block):
    """Dedup identity = normalized(header line + lesson). Only genuinely identical blocks
    are duplicates; the SAME lesson on a DIFFERENT date is a recurring signal, not a
    duplicate -- it survives for candidate detection."""
    header = block.splitlines()[0] if block.splitlines() else ""
    return norm(header + " " + lesson_text(block))


def dedup_file(path):
    """Remove genuinely-duplicate dated blocks (keep the newest). Byte-preserving on every
    untouched part (doctrine above marker, inter-block whitespace, newlines, BOM)."""
    raw, bom = read_raw(path)
    if raw is None:
        return 0
    head, tail, _ = split_marker(raw)
    if head is None:
        return 0
    prefix, blocks = block_spans(tail)
    if not blocks:
        return 0
    seen, kept_rev = set(), []
    for b in reversed(blocks):          # keep newest occurrence
        k = block_key(b)
        if k and k in seen:
            continue
        if k:
            seen.add(k)
        kept_rev.append(b)
    kept = list(reversed(kept_rev))
    removed = len(blocks) - len(kept)
    if removed <= 0:
        return 0
    new = head + prefix + "".join(kept)
    try:
        _paths.assert_in_claude(path)
        write_raw(path, new, bom)
        _paths.note_write(path)
    except (OSError, ValueError):
        return 0
    return removed


def gather_candidates():
    """Group kept lesson blocks across all stores by coarse signature; groups with
    >= RECUR_THRESHOLD members are promotion candidates."""
    groups = {}
    for path in stores():
        raw, _bom = read_raw(path)
        if raw is None:
            continue
        head, tail, _ = split_marker(raw)
        if head is None:
            continue
        store = os.path.basename(path)
        for b in blocks_of(tail):
            lt = lesson_text(b)
            sig = norm(lt)[:SIG_LEN]
            if len(sig) < 20:
                continue
            # Store the FULL lesson. Each consumer applies its own cap at its own call
            # site -- the table's display width must never reach the dream() prompt.
            g = groups.setdefault(sig, {"count": 0, "stores": set(), "text": lt})
            g["count"] += 1
            g["stores"].add(store)
    return {sig: g for sig, g in groups.items() if g["count"] >= RECUR_THRESHOLD}


def load_config():
    try:
        return json.load(open(CONFIG, encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {"llm_consolidate": False, "model": "claude-haiku-4-5",
                "throttle_hours": DEFAULT_THROTTLE_H}


def load_state():
    try:
        return json.load(open(STATE, encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def save_state(state):
    try:
        _paths.ensure_state_dir()
        _paths.assert_in_claude(STATE)
        json.dump(state, open(STATE, "w", encoding="utf-8"))
    except (OSError, ValueError):
        pass


def throttled(state, hours):
    last = state.get("last_scan")
    if not last:
        return False
    try:
        return datetime.now() - datetime.fromisoformat(last) < timedelta(hours=hours)
    except ValueError:
        return False


LEDGER = os.path.join(BASE, "ledger.jsonl")
HALF_LIFE_DAYS = 30.0


def ledger_sections(now=None):
    """Lines rendered from ledger.jsonl (written by rollup-runlog.py):
    candidates ranked by hits * 0.5^(age_days/30), promoted rules still recurring, near-dups."""
    now = now or datetime.now()
    rows = []
    try:
        with open(LEDGER, encoding="utf-8") as fh:
            for line in fh:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        return []

    def score(r):
        try:
            age = (now - datetime.fromisoformat(r.get("last_seen") or r.get("first_seen"))).days
        except (TypeError, ValueError):
            age = 0
        return r.get("hits", 1) * 0.5 ** (max(age, 0) / HALF_LIFE_DAYS)

    def cell(t):
        t = " ".join((t or "").split())
        return (t[:CELL_CAP].rstrip() + " ...") if len(t) > CELL_CAP else t

    out = ["", "## Promotion candidates from the ledger (score = hits x 0.5^(age_days/30))", ""]
    cands = sorted((r for r in rows if r.get("status") == "candidate" and r.get("hits", 1) >= 2),
                   key=score, reverse=True)
    if cands:
        out += ["| Score | Hits | Store | Lesson |", "|------:|-----:|-------|--------|"]
        out += ["| %.2f | %d | %s | %s |" % (score(r), r["hits"], r.get("dest", "?"),
                                              cell(r.get("norm_text")).replace("|", "\\|")) for r in cands[:15]]
    else:
        out.append("No repeated candidate lessons yet.")
    failing = [r for r in rows if r.get("status") == "promoted" and r.get("hits_since_promotion", 0) >= 2]
    out += ["", "## PROMOTED RULES STILL FAILING (rewrite or turn into a hook)", ""]
    out += (["- (%d repeats since promotion) %s" % (r["hits_since_promotion"], cell(r.get("norm_text")))
             for r in sorted(failing, key=lambda r: -r["hits_since_promotion"])] or ["None."])
    near = [r for r in rows if r.get("near_dups")]
    out += ["", "## Near-duplicates (from the ledger)", ""]
    out += (["- %s \"%s\" <- %d near-duplicate(s), e.g. \"%s\"" % (
        r.get("status"), cell(r.get("norm_text")), len(r["near_dups"]), cell(r["near_dups"][-1]))
        for r in near] or ["None."])
    return out


def write_consolidation(candidates, llm_text):
    lines = ["# Memory Consolidation -- promotion candidates",
             "",
             "Facts that recur across dated lesson blocks. A recurring fact is a signal to either",
             "PROMOTE it to standing doctrine (above the marker in LESSONS.md / the domain file) or",
             "FIX THE SOURCE so agents stop rediscovering it. Reviewed by memory-curator / you --",
             "this file is a queue, not an auto-edit.",
             "",
             "_Updated: %s_" % datetime.now().isoformat(timespec="seconds"),
             ""]
    if not candidates:
        lines.append("No recurring facts above threshold. Memory is lean.")
    else:
        lines.append("| Count | Stores | Recurring fact (clipped for width; full text goes to the model) |")
        lines.append("|------:|--------|-------------------------|")
        for g in sorted(candidates.values(), key=lambda x: -x["count"]):
            cell = " ".join(g["text"].split())
            if len(cell) > CELL_CAP:
                cell = cell[:CELL_CAP].rstrip() + " ..."
            lines.append("| %d | %s | %s |" % (
                g["count"], ", ".join(sorted(g["stores"])),
                cell.replace("|", "\\|")))
    lines += ledger_sections()
    if llm_text:
        lines += ["", "## LLM promotion suggestions (draft -- review before applying)", "", llm_text]
    try:
        _paths.assert_in_claude(CONSOLIDATION)
        with open(CONSOLIDATION, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        _paths.note_write(CONSOLIDATION)
    except (OSError, ValueError):
        pass


def _cap(s, n):
    """Collapse whitespace and cap at n chars, marking the clip so a truncated fact
    reads as truncated rather than as a fact that simply ends mid-word."""
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[:n].rstrip() + " ... [truncated]"


def _ascii(s):
    """Fold the punctuation a model actually emits down to ASCII, then strip the rest.
    Mapping first matters: a bare ignore-strip deletes an em-dash and leaves the two
    spaces that flanked it, which reads as a typo rather than as a dash."""
    for bad, good in (("—", "-"), ("–", "-"), ("−", "-"),
                      ("‘", "'"), ("’", "'"),
                      ("“", '"'), ("”", '"'),
                      ("…", "..."), (" ", " ")):
        s = s.replace(bad, good)
    return s.encode("ascii", "ignore").decode("ascii")


def _valid_suggestions(out):
    """Grounding rules 5 and the output contract say the model returns EITHER the exact
    no-candidates sentinel OR plain markdown bullets. Anything else -- prose, a question,
    a complaint about the input -- is not a suggestion and must never be persisted under
    a heading that claims it is. Returns True only for the two contracted shapes."""
    if not out:
        return False
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    if not lines:
        return False
    if len(lines) == 1 and lines[0] == NO_CANDIDATES:
        return True
    # Every non-blank line must be a bullet. A single leading prose sentence is exactly
    # how the refusal case presents, so "contains bullets" is not a sufficient test.
    return all(ln.startswith("- ") or ln.startswith("* ") for ln in lines)


def _find_claude():
    import shutil
    exe = shutil.which("claude.exe")
    if exe:
        return exe
    cand = os.path.join(os.environ.get("APPDATA", ""), "npm", "node_modules",
                        "@anthropic-ai", "claude-code", "bin", "claude.exe")
    return cand if os.path.isfile(cand) else shutil.which("claude")


def dream(candidates, cfg):
    """Opt-in: ask a model to draft which candidates deserve promotion to doctrine.
    Recursion-guarded; returns suggestion text or None."""
    exe = _find_claude()
    if not exe or not candidates:
        return None
    facts = "\n".join("- (seen %dx) %s" % (g["count"], _cap(g["text"], LLM_FACT_CAP))
                      for g in sorted(candidates.values(), key=lambda x: -x["count"]))
    _GROUND = [
        "You are a memory-consolidation assistant. Below are facts that recur across an agent",
        "team's lesson log, each with the number of times it was seen. For each that is a durable,",
        "cross-cutting rule worth promoting to STANDING DOCTRINE, draft one crisp doctrine bullet.",
        "",
        "GROUNDING RULES. These override any instinct to be helpful or comprehensive:",
        "1. Every bullet must be supported by a fact listed below. Do NOT introduce rules, causes,",
        "   mechanisms, tool names, file paths, numbers or version strings that are not in the",
        "   input. If it is not below, it does not go in.",
        "2. End every bullet with a parenthetical quoting 3 to 8 words VERBATIM from the fact it",
        "   came from, so a reader can trace it back to its source.",
        "3. Do not generalize past what the fact states. A fact about one tool yields a bullet",
        "   about that tool, not about tools in general.",
        "4. Skip anything engagement-specific, one-off, or already obvious.",
        "5. If NOTHING here qualifies, output exactly this and nothing else:",
        "   (no promotion candidates this pass)",
        "6. These are PROPOSALS for human review, not adopted doctrine. Do not write as though",
        "   they are already in force.",
        "Do NOT use any tools. Output plain markdown bullets only, ASCII.",
        "",
        "RECURRING FACTS:",
    ]
    prompt = chr(10).join(_GROUND) + chr(10) + facts
    env = dict(os.environ)
    env["TEAM_MONITOR_ACTIVE"] = "1"   # recursion guard for the nested session
    try:
        proc = subprocess.run(
            [exe, "-p", prompt, "--model", cfg.get("model", "claude-haiku-4-5"),
             "--dangerously-skip-permissions"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env, timeout=int(cfg.get("timeout_s", 60)),
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = _ascii((proc.stdout or "").strip())
        if not _valid_suggestions(out):
            return None
        return out
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def main():
    if os.environ.get("TEAM_MONITOR_ACTIVE") == "1":
        return  # recursion guard: a nested dream call must not re-trigger consolidation
    try:
        sys.stdin.buffer.read()
    except Exception:
        pass

    removed = 0
    for path in stores():
        removed += dedup_file(path)

    cfg = load_config()
    state = load_state()
    hours = int(cfg.get("throttle_hours", DEFAULT_THROTTLE_H))

    did_scan = False
    candidates = {}
    if removed > 0 or not throttled(state, hours):
        candidates = gather_candidates()
        llm_text = None
        if cfg.get("llm_consolidate") and candidates:
            llm_text = dream(candidates, cfg)
        write_consolidation(candidates, llm_text)
        state["last_scan"] = datetime.now().isoformat(timespec="seconds")
        save_state(state)
        did_scan = True

    if removed > 0 or (did_scan and candidates):
        bits = []
        if removed > 0:
            bits.append("deduped %d block(s)" % removed)
        if candidates:
            bits.append("%d promotion candidate(s) in CONSOLIDATION.md" % len(candidates))
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": "Memory consolidation: " + "; ".join(bits) + ".",
            },
        }))


if __name__ == "__main__":
    _paths.utf8_stdio()
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
