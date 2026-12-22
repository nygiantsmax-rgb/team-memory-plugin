# team-memory: persistent memory for Claude Code agent teams

Claude Code subagents start every task with a blank slate. They forget project rules, lose track of what other agents did, and can overwrite each other's notes. team-memory fixes that with hooks that give each agent the team's shared rules plus notes for its own role (planner, implementer, reviewer) when it starts, and save what it learned when it finishes.

**Built-in safeguards:** file locking so parallel agents can't clobber each other, deduplication of repeated lessons, size budgets that trim whole sections instead of cutting mid-sentence, filtering of empty "phantom" events, and a canary check that confirms memory actually reached the agent.

Built with Claude Code. Windows-oriented. MIT licensed.

---

## How it works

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

### Two clones, one runtime (2026-11-03)

| Clone | Path | Role |
|---|---|---|
| DEV | `C:\Users\nygia\dev\team-memory-plugin` | where you edit and test. Sessions NEVER load it. |
| LIVE | `C:\Users\nygia\.claude\team-memory-plugin-live` | the local marketplace points here. Hooks execute from here. Never edit it by hand. |
| cache | `~/.claude/plugins/cache/team-memory-local/team-memory/<version>` | an install record written by `claude plugin update`. **Never used** to run hooks. Do not edit or rely on it. |

**Hooks run from wherever the local marketplace points** (`claude plugin list` "Read from", and
the startup banner's `scripts at ...` line names the copy that actually ran). Measured
2026-11-03: with the marketplace on a folder, hooks ran from that folder before and after
`claude plugin update`, and a commit without a version bump left the cache untouched. With the
marketplace on LIVE, an uncommitted edit in DEV did not reach a new session.

### Deploy procedure (the only supported way)

1. Edit and commit in DEV; `py tests\smoke.py <scratch>` passes.
2. Bump `version` in `.claude-plugin\plugin.json` and commit (DEV must be clean).
3. From DEV: `powershell -File tools\deploy-plugin.ps1`. It refuses on a dirty DEV, an un-bumped
   version or a failing smoke run. It then pushes, fast-forwards LIVE to that commit (refusing if
   LIVE was edited or diverged), runs `claude plugin update`, checks the install record, checks a
   fresh session runs hooks from LIVE, runs the canary, and tags the commit `deploy-YYYYMMDD-N`
   (pushed to GitHub and fetched into LIVE).
4. New sessions pick the change up; running sessions keep their hooks until restart.

### Two rollbacks, for two different failures

| Failure | Rollback |
|---|---|
| **A bad deploy** (hooks load, but the new code misbehaves) | `git -C "$env:USERPROFILE\.claude\team-memory-plugin-live" checkout <previous deploy-YYYYMMDD-N tag>` then `powershell -File "$env:USERPROFILE\.claude\team-memory-plugin-live\tools\canary.ps1"`. deploy-plugin.ps1 prints the previous tag. Then fix forward in DEV and deploy again (the next deploy fast-forwards LIVE off the detached checkout). |
| **The plugin fails to LOAD** (no banner, hooks silent) | `powershell -File "$env:USERPROFILE\.claude\team-memory-plugin-live\tools\revert-to-settings-hooks.ps1"`: wires `settings.json` hooks directly to LIVE's scripts (the currently deployed code) and disables the plugin in the same write, after a `settings.json.pre-revert-*` backup. It refuses if any command would point at `team-memory\bin` or DEV. Undo it by restoring that backup. |

## Install / re-point (local marketplace)

```powershell
git clone https://github.com/nygiantsmax-rgb/team-memory-plugin.git "$env:USERPROFILE\.claude\team-memory-plugin-live"
claude plugin marketplace add "$env:USERPROFILE\.claude\team-memory-plugin-live"
claude plugin install team-memory@team-memory-local
```

To move LIVE: clone it to the new place, `claude plugin marketplace remove team-memory-local`
(this also uninstalls the plugin), `add` the new path, `install`, start a session so bootstrap.py
repoints the bin/ forwarders, check `claude plugin list`, and update `-Live` in deploy-plugin.ps1.

`settings.json` must hold **no** team-memory hooks while the plugin is enabled: both sets would fire
(the banner shows `DOUBLE`). `team-memory\bin` holds only the three CLI forwarders; the hook-script
copies that used to live there were deleted 2026-11-03.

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
- Deploy: `powershell -File tools\deploy-plugin.ps1` from DEV (see Deploy procedure). The old pre-cutover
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
