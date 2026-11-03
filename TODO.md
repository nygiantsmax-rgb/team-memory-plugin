# team-memory plugin -- checklist

- [x] Inventory live system (~/.claude/team-memory/bin, config, settings.json hooks)
- [x] Scaffold repo, copy machinery only (no .bak, pycache, state, data)
- [x] plugin.json + marketplace.json + hooks/hooks.json (same 7 hooks, same timeouts)
- [x] bootstrap.py: seed config defaults if missing; write CLI shims into team-memory/bin
- [x] hook-status.py: read plugin hooks.json; warn on double-wiring with settings.json
- [x] inject-lessons.ps1: honor TEAM_MEMORY_DIR
- [x] skill: how to log a lesson / use the flow board
- [x] Isolated test (TEAM_MEMORY_DIR copy, LLM off, live mtimes unchanged) -- 31/31 on run 2
- [x] claude plugin validate -- passed
- [x] README
- [x] Commit
- [ ] ASK: cutover approval + private remote URL
- [ ] Cutover: backup settings.json, install plugin, remove 7 hooks via Edit, revert script
- [ ] Verify live: headless claude -p, inject-knowledge.log gains exactly 1 line
- [ ] Update HANDOFF.md section 3 + domains/memory-system.md store table
- [ ] git push (confirmed)
