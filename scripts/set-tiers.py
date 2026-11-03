#!/usr/bin/env python3
"""set-tiers.py -- turn the optional heavy components on/off for a task (task-triage helper).

The system has two opt-in, cost-bearing tiers (default OFF):
  - monitor LLM judge   (config/monitor-config.json     -> llm_judge)      semantic on-task/pertinence scoring of each flagged/sampled subagent
  - consolidation dream (config/consolidate-config.json -> llm_consolidate) LLM drafts doctrine-promotion suggestions at session start

At the start of a MAJOR task, the orchestrator triages the task (see team-memory/TASK-TRIAGE.md)
and sets the tiers it warrants. Reversible: --reset restores defaults (both off).

Usage:
  py set-tiers.py --show
  py set-tiers.py --judge on --dream off
  py set-tiers.py --reset
Guarded to the ~/.claude safe zone; preserves all other config keys. ASCII only; exit 0.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths

MONITOR = _paths.config("monitor-config.json")
CONSOL = _paths.config("consolidate-config.json")


def _load(path):
    try:
        return json.load(open(path, encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def _save(path, data):
    _paths.assert_in_claude(path)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def _set(path, key, val):
    d = _load(path)
    d[key] = val
    _save(path, d)


def state():
    j = bool(_load(MONITOR).get("llm_judge"))
    d = bool(_load(CONSOL).get("llm_consolidate"))
    return j, d


def show():
    j, d = state()
    print("Task tiers:  LLM judge = %s   dream = %s" % ("ON" if j else "off", "ON" if d else "off"))


def main():
    ap = argparse.ArgumentParser(description="Set optional task tiers (judge / dream).")
    ap.add_argument("--judge", choices=["on", "off"])
    ap.add_argument("--dream", choices=["on", "off"])
    ap.add_argument("--reset", action="store_true", help="restore defaults (both off)")
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args()

    if a.reset:
        _set(MONITOR, "llm_judge", False)
        _set(CONSOL, "llm_consolidate", False)
    if a.judge:
        _set(MONITOR, "llm_judge", a.judge == "on")
    if a.dream:
        _set(CONSOL, "llm_consolidate", a.dream == "on")
    show()


if __name__ == "__main__":
    _paths.utf8_stdio()
    try:
        main()
    except Exception as e:
        sys.stderr.write("set-tiers error: %s\n" % e)
    sys.exit(0)
