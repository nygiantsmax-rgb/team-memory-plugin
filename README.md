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

Installed and live since 2026-11-02 (`team-memory@team-memory-local`, user scope).
Location: **`C:\Users\nygia\dev\team-memory-plugin`** (moved out of OneDrive 2026-11-03).

### Where the hooks actually run (measured 2026-11-03)

- Claude Code keeps an install copy in `~/.claude/plugins/cache/team-memory-local/team-memory/<version>`
  and records `version` + `gitCommitSha` for it in `~/.claude/plugins/installed_plugins.json`. That
  copy is refreshed ONLY by `claude plugin update` after a version bump. A commit without a bump left
  the cache untouched.
- But for this local-directory marketplace the hooks **execute from this folder**: in fresh headless
  sessions the banner reported `scripts at C:\Users\nygia\dev\team-memory-plugin\scripts` both before
  and after the update. So any file SAVED here, committed or not, is live at the next session.
- Consequences: never leave work in progress in this folder (edit on a branch or in a second clone,
  bring only smoke-green commits here); deploy every change with `tools\deploy.ps1` so the install
  record and cache match HEAD; moving or deleting this folder disables every hook.

### Deploy procedure (the only supported way)

1. `py tests\smoke.py <scratch>` passes (0 failures).
2. Bump `version` in `.claude-plugin\plugin.json`.
3. Commit (the tree must be clean).
4. `powershell -File tools\deploy.ps1`. It refuses on a dirty tree, an un-bumped version, or a
   failing smoke run, then pushes, runs `claude plugin update`, checks that the install record
   equals HEAD, and runs `tools\canary.ps1` (headless SubagentStart check).
5. New sessions pick the change up; running sessions keep their hooks until restart.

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
- Deploy: `powershell -File tools\deploy.ps1` (see Deploy procedure). The old pre-cutover
  `deploy-to-bin.ps1` is retired: nothing executes `team-memory\bin` hook scripts any more (they
  are the rollback copy for `revert-to-settings-hooks.ps1`).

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
