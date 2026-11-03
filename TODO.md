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
- [ ] subagent-memory.py, canary, housekeeping, read-line removal (9 roles)

## Step 3: ledger / dedup / lock / boards / resolver
- [ ] see plan
- [ ] After the project_root() resolver ships, rewrite the LESSONS head rule "log_lesson.py and
      flow-board.py derive the slug from cwd; confirm cwd is the project root first" to match
      the resolver order (--project, CLAUDE_PROJECT_DIR, git common-dir parent, cwd)
- [ ] When splitting the finance-tracker board, move the contaminated-workbook recovery playbook
      (now a tail block, moved from the LESSONS head 2026-11-02) into that board's HEAD

## Step 4: plugin cutover
- [ ] see plan
