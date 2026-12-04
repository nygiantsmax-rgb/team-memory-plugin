#!/usr/bin/env python3
"""score-subagent.py -- SubagentStop hook: monitor what a subagent actually did.

A local, file-based agent-monitoring layer (CASA / LLM-as-judge style):
locate the finished subagent's own JSONL transcript, compute per-run metrics, apply
deterministic Tier-0 discipline flags (wandering / repeat-search / question-answerable-from-
givens / self-report miss), optionally run a Tier-1 Haiku judge, append one line to
monitor/runs.jsonl, and -- only on a flag -- nudge the main session via additionalContext.

BULLETPROOF: always exit 0; silent no-op on any failure or when the transcript is missing.
Windows: stdin decoded utf-8-sig (PowerShell pipes prepend a BOM). Pure stdlib.
Recursion guard: no-ops if TEAM_MONITOR_ACTIVE == "1" (set around the Tier-1 claude -p call).
"""
import json
import os
import re
import subprocess
import sys
import glob as _glob
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths

PROJECTS = _paths.HARNESS_PROJECTS      # harness-written subagent transcripts (read-only)
CONFIG = _paths.config("monitor-config.json")

SEARCH_TOOLS = {"Grep", "Glob", "ToolSearch"}
READ_TOOLS = {"Read", "NotebookRead"}
WANDER_THRESHOLD = 4        # >= N searches before first Read
HUB = "main"                # the only SendMessage target a spoke may use (user ruling 2026-11-02)
DETERMINISTIC_ONLY_TAIL = 40


def slugify_cwd(cwd):
    """Claude's project-dir slug: every non-alphanumeric run -> single '-'."""
    return re.sub(r"[^A-Za-z0-9]", "-", cwd or "")


def locate_transcript(agent_id, session_id, cwd, payload=None):
    """THIS agent's own transcript, or None. Never another agent's: the old 'last resort'
    (newest agent-*.jsonl in the session) scored phantom events with a neighbour's metrics and
    made ~71% of SCORECARD.md copied rows."""
    if payload:
        own = _paths.own_transcript(payload)
        if own:
            return own
    if not agent_id:
        return None
    slug = slugify_cwd(cwd)
    candidates = []
    if slug and session_id:
        candidates.append(os.path.join(PROJECTS, slug, session_id, "subagents",
                                       "agent-%s.jsonl" % agent_id))
        candidates.append(os.path.join(PROJECTS, slug, session_id, "subagents",
                                       "workflows", "*", "agent-%s.jsonl" % agent_id))
    # global fallback: agent_id is unique
    candidates.append(os.path.join(PROJECTS, "**", "agent-%s.jsonl" % agent_id))
    for pat in candidates:
        for hit in _glob.glob(pat, recursive=True):
            if os.path.isfile(hit):
                return hit
    return None  # last resort REMOVED: never score another agent's transcript


def parse_transcript(path):
    """Read the JSONL line-by-line, tolerating a truncated async tail."""
    rows = []
    try:
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except (ValueError, json.JSONDecodeError):
                    continue  # truncated / partial tail line
    except OSError:
        return None
    return rows


def _content_blocks(msg):
    c = (msg or {}).get("content")
    if isinstance(c, list):
        return c
    return []


def _text_of(msg):
    c = (msg or {}).get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    return ""


def _search_key(block):
    name = block.get("name", "")
    inp = block.get("input", {}) or {}
    keys = ("pattern", "path", "glob", "query", "output_mode")
    sub = {k: inp.get(k) for k in keys if k in inp}
    return name + "|" + json.dumps(sub, sort_keys=True)


def analyze(rows):
    spawn_prompt = ""
    tool_uses = 0
    out_tokens = 0
    peak_context = 0
    histogram = {}
    ts_first = ts_last = None
    search_keys = {}
    questions = []
    first_read_idx = None
    tool_seq = []  # ordered tool names
    tool_calls_brief = []  # "name(key=val, ...)" for the judge
    usage_by_id = {}  # message id -> (usage, model)
    off_hub = []  # SendMessage targets other than the hub

    for i, r in enumerate(rows):
        if i == 0:
            spawn_prompt = _text_of(r.get("message"))
        ts = r.get("timestamp")
        if ts:
            try:
                dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                if ts_first is None:
                    ts_first = dt
                ts_last = dt
            except ValueError:
                pass
        msg = r.get("message") or {}
        usage = msg.get("usage") or {}
        if usage and r.get("type") == "assistant":
            # one API call is written as several rows (one per content block) that repeat the
            # SAME usage: count each message id once (summing rows over-counted before v2.0.7)
            usage_by_id[msg.get("id") or r.get("uuid") or i] = (usage, msg.get("model"))
        if r.get("type") == "assistant":
            for b in _content_blocks(msg):
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use":
                    name = b.get("name", "?")
                    tool_uses += 1
                    histogram[name] = histogram.get(name, 0) + 1
                    tool_seq.append(name)
                    inp = b.get("input", {}) or {}
                    if name == "SendMessage":
                        to = str(inp.get("to") or inp.get("recipient") or "").strip()
                        if to != HUB and inp.get("recipient_kind") != HUB:
                            off_hub.append(to or "(none)")
                    brief_args = ", ".join(
                        "%s=%s" % (k, str(v)[:60]) for k, v in list(inp.items())[:3])
                    tool_calls_brief.append("%s(%s)" % (name, brief_args))
                    if name in READ_TOOLS and first_read_idx is None:
                        first_read_idx = len(tool_seq) - 1
                    if name in SEARCH_TOOLS:
                        k = _search_key(b)
                        search_keys[k] = search_keys.get(k, 0) + 1
                elif b.get("type") == "text":
                    t = b.get("text", "")
                    for sent in re.split(r"(?<=[.!?\n])\s+", t):
                        if "?" in sent:
                            questions.append(sent.strip())

    duration_s = None
    if ts_first and ts_last:
        duration_s = round((ts_last - ts_first).total_seconds(), 1)

    tokens = {"input": 0, "cache_read": 0, "cache_write": 0, "output": 0, "api_calls": len(usage_by_id)}
    models = {}
    for u, model in usage_by_id.values():
        tokens["input"] += int(u.get("input_tokens", 0) or 0)
        tokens["cache_read"] += int(u.get("cache_read_input_tokens", 0) or 0)
        tokens["cache_write"] += int(u.get("cache_creation_input_tokens", 0) or 0)
        tokens["output"] += int(u.get("output_tokens", 0) or 0)
        ctx = (int(u.get("input_tokens", 0) or 0) + int(u.get("cache_read_input_tokens", 0) or 0)
               + int(u.get("cache_creation_input_tokens", 0) or 0))
        peak_context = max(peak_context, ctx)
        if model:
            models[model] = models.get(model, 0) + 1
    out_tokens = tokens["output"]

    flags = []
    # non-hub-message: a spoke messaged someone other than the hub (user ruling 2026-11-02:
    # spokes message ONLY the hub). Replaces the LLM judge's one useful catch (2026-12-03).
    if off_hub:
        flags.append("non-hub-message")
    # repeat-search: an identical Grep/Glob/ToolSearch issued 2+ times
    repeats = {k: n for k, n in search_keys.items() if n >= 2}
    if repeats:
        flags.append("repeat-search")
    # wandering: >= N searches before the first Read
    lead_searches = 0
    for name in tool_seq:
        if name in READ_TOOLS:
            break
        if name in SEARCH_TOOLS:
            lead_searches += 1
    if first_read_idx is None:
        lead_searches = sum(1 for n in tool_seq if n in SEARCH_TOOLS)
    if lead_searches >= WANDER_THRESHOLD:
        flags.append("wandering")
    # answerable-from-givens: a question whose gist already appears in the spawn prompt
    prompt_norm = re.sub(r"\s+", " ", spawn_prompt).lower()
    if prompt_norm:
        for q in questions:
            qn = re.sub(r"[^a-z0-9 ]", "", q.lower()).strip()
            if len(qn) >= 20 and qn[:40] in prompt_norm:
                flags.append("answerable-from-givens")
                break

    return {
        "spawn_prompt": spawn_prompt,
        "tool_uses": tool_uses,
        "out_tokens": out_tokens,
        "peak_context": peak_context,
        "tokens": tokens,
        "models": models,
        "off_hub_targets": sorted(set(off_hub)),
        "duration_s": duration_s,
        "tool_histogram": histogram,
        "det_flags": flags,
        "repeat_detail": repeats,
        "tool_calls_brief": tool_calls_brief,
    }


def _find_claude():
    """Resolve the real claude.exe. Python subprocess (shell=False) can't run the npm
    claude.cmd/.ps1 wrapper, so locate the .exe directly."""
    import shutil
    exe = shutil.which("claude.exe")
    if exe:
        return exe
    appdata = os.environ.get("APPDATA", "")
    cand = os.path.join(appdata, "npm", "node_modules", "@anthropic-ai",
                        "claude-code", "bin", "claude.exe")
    if os.path.isfile(cand):
        return cand
    return shutil.which("claude")  # last resort (may be a wrapper; likely unusable)


def run_judge(task, tool_calls_brief, cfg):
    """Tier 1: LLM-as-judge via a headless, single-turn `claude -p`.
    Guarded by TEAM_MONITOR_ACTIVE so the nested call can never re-trigger this hook."""
    tmpl_path = _paths.config("judge-prompt.txt")
    try:
        with open(tmpl_path, encoding="utf-8-sig") as f:
            tmpl = f.read()
    except OSError:
        return None
    tools_block = "\n".join("%d. %s" % (i + 1, t) for i, t in enumerate(tool_calls_brief)) or "(none)"
    prompt = tmpl.replace("{TASK}", (task or "")[:2000]).replace("{TOOLS}", tools_block[:4000])
    exe = _find_claude()
    if not exe:
        return None
    env = dict(os.environ)
    env["TEAM_MONITOR_ACTIVE"] = "1"   # recursion guard for the nested session
    model = cfg.get("judge_model", "claude-haiku-4-5")
    timeout = int(cfg.get("judge_timeout_s", 60))
    try:
        proc = subprocess.run(
            [exe, "-p", prompt, "--model", model, "--dangerously-skip-permissions"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env, timeout=timeout,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = (proc.stdout or "").strip()
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    # extract the JSON object from the reply
    m = re.search(r"\{.*\}", out, re.DOTALL)
    if not m:
        return None
    try:
        j = json.loads(m.group(0))
    except (ValueError, json.JSONDecodeError):
        return None
    return {
        "on_task": j.get("on_task"),
        "pertinent": j.get("pertinent"),
        "rationale": str(j.get("rationale", ""))[:200],
    }


def should_judge(agent_id, has_flags, cfg):
    if not cfg.get("llm_judge"):
        return False
    if has_flags:
        return True
    rate = int(cfg.get("sample_rate", 20) or 20)
    if rate <= 1:
        return True
    # deterministic 1-in-rate sample keyed on agent_id (no randomness needed)
    return (sum(ord(c) for c in (agent_id or "")) % rate) == 0


def check_selfreport(project, role, has_flags):
    """selfreport-miss: a det flag fired but the role's run-log said friction: none."""
    if not has_flags or not project or not role:
        return None, False
    inbox = os.path.join(_paths.project_dir(project), "inbox")
    # legacy fixed name <role>.md, or log_lesson's <role>__<ts>__<sha8>.md (newest wins)
    hits = [h for h in [os.path.join(inbox, "%s.md" % role)] if os.path.isfile(h)]
    hits += _glob.glob(os.path.join(inbox, "%s__*.md" % _glob.escape(role)))
    if not hits:
        # may already be rolled up to processed/ -- best-effort, no-op if absent
        return None, False
    p = max(hits, key=os.path.getmtime)
    try:
        with open(p, encoding="utf-8-sig") as f:
            for line in f:
                m = re.match(r"\s*friction\s*:\s*(.*)$", line, re.IGNORECASE)
                if m:
                    fr = m.group(1).strip().lower()
                    return fr, (fr in ("", "none", "none.", "n/a"))
    except OSError:
        pass
    return None, False


def prior_flags(runs_path, agent_id):
    """Union of det_flags already recorded for this agent_id in runs.jsonl."""
    seen = set()
    if not agent_id or not os.path.isfile(runs_path):
        return seen
    try:
        with open(runs_path, encoding="utf-8") as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if rec.get("agent_id") == agent_id:
                    seen.update(rec.get("det_flags") or [])
    except OSError:
        pass
    return seen


def load_config():
    try:
        with open(CONFIG, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"llm_judge": False, "sample_rate": 20}


def main():
    if os.environ.get("TEAM_MONITOR_ACTIVE") == "1":
        return  # recursion guard: a nested judge call must never re-trigger monitoring

    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
    except Exception:
        payload = {}

    agent_id = payload.get("agent_id") or payload.get("agentId")
    session_id = payload.get("session_id") or payload.get("sessionId")
    cwd = payload.get("cwd") or os.getcwd()
    project = _paths.project_name(cwd)

    # Phantom first and cheap: no glob, no parse, no judge, no counter. Its
    # last_assistant_message is never read (it can carry text the user never typed, #88995).
    if _paths.is_phantom(payload):
        try:
            runs = _paths.assert_in_claude(
                os.path.join(_paths.project_dir(project, make=True), "runs.jsonl"))
            with open(runs, "a", encoding="utf-8") as f:
                f.write(json.dumps({"kind": "phantom", "agent_id": agent_id,
                                    "ts": datetime.now().isoformat(timespec="seconds"),
                                    "session_id": session_id}) + "\n")
            _paths.note_write(runs)
        except (OSError, ValueError):
            pass
        return

    agent_type = payload.get("agent_type") or payload.get("agentType") or "(unknown)"
    path = locate_transcript(agent_id, session_id, cwd, payload)
    if not path:
        return  # silent no-op: nothing to score
    rows = parse_transcript(path)
    if not rows:
        return

    a = analyze(rows)
    friction, miss = check_selfreport(project, agent_type, bool(a["det_flags"]))
    if miss:
        a["det_flags"].append("selfreport-miss")

    judge = None
    tier = 0
    cfg = load_config()
    if should_judge(agent_id, bool(a["det_flags"]), cfg):
        judge = run_judge(a["spawn_prompt"], a["tool_calls_brief"], cfg)
        if judge is not None:
            tier = 1

    record = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "session_id": session_id,
        "agent_id": agent_id,
        "agent_type": agent_type,
        "project": project,
        "task": (a["spawn_prompt"][:200] if a["spawn_prompt"] else ""),
        "out_tokens": a["out_tokens"],
        "peak_context": a["peak_context"],
        # cumulative for this agent at THIS stop (rows are snapshots: take the LAST row per agent_id)
        "tokens": a["tokens"],
        "models": a["models"],
        "tool_uses": a["tool_uses"],
        "duration_s": a["duration_s"],
        "tool_histogram": a["tool_histogram"],
        "det_flags": a["det_flags"],
        "off_hub_targets": a["off_hub_targets"],
        "friction_selfreport": friction,
        "selfreport_miss": miss,
        "judge": judge,
        "tier": tier,
        "kind": "real",
        "transcript": os.path.basename(path),
    }
    try:
        runs = os.path.join(_paths.project_dir(project, make=True), "runs.jsonl")
        _paths.assert_in_claude(runs)
        # Idempotency key (agent_id, flag set): flags are computed over the WHOLE transcript, so
        # without this every stop of a once-flagged agent re-nudges it and it never converges
        # (memory-curator looped ~every 30s on 2026-11-02). Nudge only on a flag not seen before.
        prior = prior_flags(runs, agent_id)
        new_flags = [f for f in a["det_flags"] if f not in prior]
        record["nudged"] = bool(new_flags)
        with open(runs, "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
        _paths.note_write(runs)
    except (OSError, ValueError):
        return

    if new_flags:
        msg = "MONITOR: %s flagged: %s" % (agent_type, ", ".join(a["det_flags"]))
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "SubagentStop",
                "additionalContext": msg,
            },
            "suppressOutput": True,
        }))


if __name__ == "__main__":
    _paths.utf8_stdio()
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
