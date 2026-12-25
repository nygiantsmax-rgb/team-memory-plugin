# team-memory: persistent memory for Claude Code agent teams

Claude Code subagents start every task with a blank slate. They forget project rules, lose track of what other agents did, and can overwrite each other's notes. team-memory fixes that with hooks that give each agent the team's shared rules plus notes for its own role (planner, implementer, reviewer) when it starts, and save what it learned when it finishes.

**Built-in safeguards:** file locking so parallel agents can't clobber each other, deduplication of repeated lessons, size budgets that trim whole sections instead of cutting mid-sentence, filtering of empty "phantom" events, and a canary check that confirms memory actually reached the agent.

Built with Claude Code. Windows-oriented. MIT licensed.

---

## Results

From my own use since 2026-11-02 (the plugin's scorecard, 2026-12-25):

- **308 real agent runs** scored, with output tokens, tool calls and time per role.
- **810 of 1,118 logged stop events (72.5%) were not real agents.** Claude Code fires its
  SubagentStop hook for things that are not agents. Without the phantom filter, these would have
  made up nearly three quarters of the scorecard.
- **32 runs (10.4%)** flagged by deterministic checks, all for an agent repeating the same search
  instead of reusing what it already found.
- Lessons logged twice are stored once. Near-duplicates of an existing rule only add a counter,
  which surfaces rules that keep getting broken.

## How it works

```mermaid
flowchart LR
    subgraph start[Session or agent starts]
        A[Team rules<br/>LESSONS.md] --> I[Injected into<br/>the agent's context]
        B[Project knowledge board] --> I
        C[Notes for the agent's role] --> I
    end
    I --> W[Agent works]
    W -->|logs a lesson| X[Inbox]
    W -->|finishes| S[Scorer: tokens, tools,<br/>flags; phantoms filtered]
    X -->|session ends| R[Rollup: file lock,<br/>dedup, size caps]
    R --> A
    R --> B
    S --> SC[Scorecard]
```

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

## Install (local marketplace)

```powershell
git clone https://github.com/nygiantsmax-rgb/team-memory-plugin.git "$env:USERPROFILE\.claude\team-memory-plugin-live"
claude plugin marketplace add "$env:USERPROFILE\.claude\team-memory-plugin-live"
claude plugin install team-memory@team-memory-local
```

`settings.json` must hold **no** team-memory hooks while the plugin is enabled, or both sets fire
(the startup banner shows `DOUBLE`). Deploy, rollback and moving the install are covered in
[docs/operations.md](docs/operations.md).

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

## Config (in the data root, not here)

`config/monitor-config.json` (`llm_judge`, `sample_rate`, `judge_model`), `config/consolidate-config.json`
(`llm_consolidate`, `throttle_hours`), `config/judge-prompt.txt`. The copies in `defaults/` only seed a fresh machine.

## Test

```powershell
copy tests\local_fixtures.example.json tests\local_fixtures.json   # then point it at your projects
py tests\smoke.py "$env:TEMP\tm-smoke"
py tests\test_isolated.py "$env:TEMP\tm-test"
```

These are integration tests: they run against a copy of your own `~/.claude/team-memory` data
tree, so `tests/local_fixtures.json` (gitignored) names projects that already have data there.
Without that file the tests fail instead of passing on nothing.

Each test copies the live tree to the scratch dir, points `TEAM_MEMORY_DIR` at the copy, and turns
the LLM calls off. It runs every hook, uses nonces to prove each reader read the copy, and asserts
that no live file's mtime changed. A different session's hooks writing to the live tree during the
run fails the last check; re-run if that happens.
