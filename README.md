# team-memory (Claude Code plugin)

Hook-driven persistent memory for agent teams, packaged as a plugin. This repo holds the
**machinery only**: scripts, hook wiring, default config. All data (lessons, knowledge boards,
run-logs, scorecards) stays in `~/.claude/team-memory/`, or `$TEAM_MEMORY_DIR` if you set it.
Business data never goes in this repo.

Windows-oriented: hooks call the `py` launcher and `powershell.exe`.

## What it does

| Event | Script | Effect |
|---|---|---|
| SessionStart | `bootstrap.py` | seeds `config/` from `defaults/config/` if a file is missing (never overwrites); refreshes CLI shims in `team-memory/bin/` |
| SessionStart | `hook-status.py` | startup banner; flags `DOUBLE` if a hook is also wired in `settings.json` |
| SessionStart | `consolidate-memory.py` | recurring-fact promotion queue -> `CONSOLIDATION.md` (optional LLM pass) |
| SessionStart | `inject-lessons.ps1` | injects the curated `LESSONS.md` head + a `domains/` filename manifest |
| SessionStart | `inject-knowledge.py` | injects the cwd project's `knowledge/*.md` (6000-char cap) |
| SubagentStop | `score-subagent.py` | appends to `projects/<slug>/runs.jsonl`; optional LLM judge |
| Stop | `rollup-runlog.ps1` | inbox run-logs -> `RESUME.md`, `LESSONS.md` tail, knowledge board |
| Stop | `rollup-scorecard.py` | `runs.jsonl` -> `SCORECARD.md` |

The `team-memory` skill tells the model how to log lessons and use the flow board.

## Why shims

The agent role files and `HANDOFF.md` call `~/.claude/team-memory/bin/{flow-board,log_lesson,set-tiers}.py`.
The plugin's install path is versioned and changes on update, so `bootstrap.py` rewrites those three
files on every session start as small forwarders to the installed copy. The original scripts get
copied once to `bin/pre-plugin/` first. The hook scripts in `bin/` are left alone; they are the rollback.

## Status

Installed and live since 2026-11-02 (v2.0.0, `team-memory@team-memory-local`, user scope).
Location: **`C:\Users\nygia\dev\team-memory-plugin`** (moved out of OneDrive 2026-11-03, so sync
can never lock or dehydrate a running hook script). A local-directory marketplace is read
**straight from this folder** (`claude plugin list` shows "Read from: C:\Users\nygia\dev\team-memory-plugin"):
a commit here is a deploy at the next session, and moving or deleting this folder disables every
hook. Gate every commit with `py tests\smoke.py <scratch>`.

## Install / re-point (local marketplace)

```powershell
claude plugin marketplace add "C:\Users\nygia\dev\team-memory-plugin"
claude plugin install team-memory@team-memory-local
```

To move the folder again: clone it to the new place, `claude plugin marketplace remove team-memory-local`
(this also uninstalls the plugin), `add` the new path, `install`, then start a session so
bootstrap.py repoints the bin/ forwarders, and check `claude plugin list`.

Then **remove the 7 team-memory hook entries from `~/.claude/settings.json`**. Hooks on one event
run in parallel, so if both copies are wired, two rollups read the same inbox file and write duplicate
lesson blocks. Those duplicates push real lessons out of the 20-block tail. The startup banner shows
`DOUBLE` until you remove them.

Revert: `powershell -File tools\revert-to-settings-hooks.ps1`. It disables the plugin, restores the
newest `settings.json.pre-plugin-*` backup, and restores the `bin/pre-plugin/` scripts.

## Budgets and phantoms

- Hook output over 10,000 chars is replaced by a 2KB preview, so every injector has a budget:
  doctrine 8,000 chars; board HEAD 5,000 (only the part above `=== CANDIDATES ===` is injected;
  rollup appends below it, capped at 30 blocks with overflow to `-archive.md`); role memory
  9,000 at SubagentStart. Over budget, the first line
  says so (`DOCTRINE OVER BUDGET (n/8000)`), and whole sections are dropped from the bottom
  and listed as `Not loaded (read the file): ...`. Nothing is cut mid-text (`_paths.trim_sections`).
  The startup banner shows the injected chars per block.
- Claude Code 2.1.x fires SubagentStop for things that are not agents (#87689, #87065, #88995).
  `_paths.is_phantom` (agent_type empty AND no own transcript) catches them, and they get a
  compact `kind: phantom` row and nothing else. The scorecard excludes them and reports their
  share. `tools/retag-phantoms.py` cleans up the history (by rule, with a backup).
- Pre-cutover deploy: `powershell -File tools\deploy-to-bin.ps1` (compile gate, team-memory
  snapshot commit, copy, hash check). Gate before every push: `py tests\smoke.py <scratch>`.

## Config (in the data root, not here)

`config/monitor-config.json` (`llm_judge`, `sample_rate`, `judge_model`), `config/consolidate-config.json`
(`llm_consolidate`, `throttle_hours`), `config/judge-prompt.txt`. The copies in `defaults/` only seed a fresh machine.

## Test

```powershell
py tests\test_isolated.py "$env:TEMP\tm-test"
```

The test copies the live tree to the scratch dir, points `TEAM_MEMORY_DIR` at the copy, and turns
the LLM calls off. It runs every hook, uses nonces to prove each reader read the copy, and asserts
that no live file's mtime changed. A different session's hooks writing to the live tree during the
run fails the last check; re-run if that happens.
