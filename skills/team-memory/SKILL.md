---
name: team-memory
description: How to write to this machine's persistent team memory - log a lesson after a bug fix or wrong-approach correction, post to or read the live flow board during a multi-agent flow, and know which memory files are hand-curated vs auto-written. Use when finishing a fix, when a role must record a takeaway, or when asked where lessons/knowledge/scorecards live.
---

# Team memory (plugin)

Data lives in `~/.claude/team-memory/` (or `$TEAM_MEMORY_DIR`). This plugin's hooks read and
roll it up automatically; you only WRITE through the two CLI tools below. The project is resolved
as --project NAME, else $CLAUDE_PROJECT_DIR or cwd mapped to its git repo root (a worktree maps to
its parent repo). Pass --project when unsure; the startup banner warns when the resolved project
has no folder. Each log_lesson call writes its own inbox/<role>__<ts>__<sha8>.md, so nothing is
overwritten.

## Log a lesson (mandatory after every bug fix or wrong-approach correction)

```powershell
py "$env:USERPROFILE\.claude\team-memory\bin\log_lesson.py" --lesson "what happened; root cause. Rule: ..." --project "<slug>" --role main-session --task "what you did" --deliverables "a,b"
```

It lands in `projects/<slug>/inbox/`; the Stop hook rolls it into `RESUME.md`, the `LESSONS.md`
tail, and (with `--domain`) the project's knowledge board, then moves it to `inbox/processed/`.
Write a log once; a rewritten log rolls up again as a duplicate block.

## Flow board (multi-agent flows only)

```powershell
py "$env:USERPROFILE\.claude\team-memory\bin\flow-board.py" --show
py "$env:USERPROFILE\.claude\team-memory\bin\flow-board.py" --note "<fact> + where it lives" --role <role>
```

Use forward slashes or quoted paths; the first call with an unquoted backslash path has failed before.

## What is hand-edited vs auto-written

| Hand-edit | Auto (do not hand-edit) |
|---|---|
| `LESSONS.md` head (above the AUTO-APPENDED marker) | `LESSONS.md` tail, `RESUME.md` |
| `domains/*.md` | `SCORECARD.md`, `CONSOLIDATION.md`, `projects/*/runs.jsonl` |
| `projects/<slug>/knowledge/KNOWLEDGE_BOARD.md` curated head | inbox files after you write them |

## Hooks this plugin runs

- SessionStart: `bootstrap` (seed config, refresh CLI shims), `hook-status` (banner),
  `consolidate-memory`, `inject-lessons` (doctrine head + domains manifest), `inject-knowledge`
  (cwd project's board, 6000-char cap).
- SubagentStop: `score-subagent` (runs.jsonl + optional LLM judge, `config/monitor-config.json`).
- Stop: `rollup-runlog`, `rollup-scorecard`.

If the startup banner shows `DOUBLE`, the same hook is also wired in `~/.claude/settings.json`;
remove those entries (see the plugin README) - double rollups duplicate lessons.
