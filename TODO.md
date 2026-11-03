# team-memory -- checklist (plan: ~/.claude/plans/is-this-the-right-synthetic-perlis.md)

## v1.0.0 plugin packaging
- [x] Package machinery as plugin, isolated test, validate, push (0a67816)

## Step 1: doctrine budget + scorecard
- [x] _paths: utf8_stdio, trim_sections (+ list-item fallback), not_loaded_line, is_phantom
- [x] inject-lessons.py (8000 budget, JSON) + .ps1 UTF-8 wrapper
- [x] inject-knowledge: trim_sections, no text[:N]
- [x] hook-status: source + injected chars per block
- [x] score-subagent: phantom fast path, last-resort removed
- [x] rollup-scorecard: exclude phantoms + FIX data root
- [x] tests/smoke.py gate (0 failures); test_isolated (0 failures)
- [x] Commit + push (dc74325); deploy to bin (team-memory snapshot 29c506f)
- [x] retag-phantoms on live: 682 tagged, 284 real; backups *.pre-retag-*
- [x] Lesson logged (Claude-setup inbox)
- [x] USER REVIEW: curator head proposal approved with 4 edits
- [x] Apply head (6,691 chars, py-measured); 6 promoted tail copies removed; moves written;
      domains/windows-python.md created; team-memory commit 1aa46f2; banner 6691/6691, no OVER BUDGET

## Step 2: SubagentStart role memory + canary
- [x] subagent-memory.py (9k budget, trim_sections, footer, log line per spawn); hooks.json
- [x] smoke: custom / over-budget / prefixed / no-folder (<0.5s) / invalid roles; 0 failures
- [x] Wired in settings.json (backup settings.json.pre-step2-*); banner subagent-memory [OK], no DOUBLE
- [x] Canary PELICAN-7: handoff-documenter PASS, 0 tools; Explore control NO CANARY, 0 tools
- [x] domain-reviewer: 9,143 injected (9,219 rendered), 7 files, footer present; default model quotes it
- [x] MEMORY.md created for advisor, big-picture-strategist, env-doctor
- [x] Item 4 removed from 9 roles; kept in 4 over-budget; 2 startup-block hashes (1523a3099e / c8ba655c3a)
- [x] tools/canary.ps1 monthly rerun: PASS, byte-identical restore
- [x] domains/memory-system.md updated; lesson logged
- [ ] Curator: trim domain-reviewer, interface-designer, oracle-verifier, qa under 9k, then drop their item 4

## Step 3: ledger / dedup / lock / boards / resolver
- [ ] see plan
- [ ] After the project_root() resolver ships, rewrite the LESSONS head rule "log_lesson.py and
      flow-board.py derive the slug from cwd; confirm cwd is the project root first" to match
      the resolver order (--project, CLAUDE_PROJECT_DIR, git common-dir parent, cwd)
- [ ] When splitting the finance-tracker board, move the contaminated-workbook recovery playbook
      (now a tail block, moved from the LESSONS head 2026-11-02) into that board's HEAD

## Step 4: plugin cutover
- [ ] see plan
