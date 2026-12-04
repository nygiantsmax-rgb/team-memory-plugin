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

## Step 3: ledger / dedup / lock / boards / resolver
- [x] Pre-step: private local git repos in ~/.claude/agents (4c8876f) and ~/.claude/agent-memory (e8db843)
- [x] 3a: _paths.project_root/project_name (CLAUDE_PROJECT_DIR or cwd -> git common-dir parent);
      callers: log_lesson, flow-board, inject-knowledge, hook-status, score-subagent
- [x] 3a: inbox names <role>__<ts>__<sha8>.md via temp + os.replace; score-subagent self-report globs them
- [x] 3a: rollup role fallback = filename prefix before first '__'
- [x] 3a: rename guard (4 real projects), worktree/subfolder/CLAUDE_PROJECT_DIR tests; banner warns unknown slug
- [x] 3a: LESSONS head slug rule rewritten (head 6,851 chars)
- [x] 3b: rollup-runlog.py (ps1 = UTF-8 wrapper): lock, ledger + first-run seed, exact + 3-gram
      Jaccard dedup, atomic writes, divider fallback, cap 20, daily commit of 3 repos (10s timeout)
- [x] 3b: consolidate ranks from ledger (hits x 0.5^(age/30)), PROMOTED RULES STILL FAILING, near-dups
- [x] 3b: side-agent finding: 13 role files default run-log path -> inbox\<role>__<6 random>.md (agents e06b429)
- [x] 3b: tests redirect AGENTS_DIR / AGENT_MEMORY_DIR; live repo HEADs asserted unchanged
- [x] 3c: inject-knowledge injects HEAD only (above === CANDIDATES ===, legacy marker fallback), 5,000
- [x] 3c: board CANDIDATES cap 30 -> -archive.md
- [x] 3c: boards split: Volitility (HEAD 4,469 whole), Claude-setup (## heading), finance-tracker
      (recovery playbook promoted to HEAD section 2; HEAD over budget, bottom sections trimmed),
      risk-model (9 tail blocks -> 7 verbatim HEAD bullets in 5 sections, 3,614 chars; originals archived)
- [x] Move the contaminated-workbook recovery playbook into the finance-tracker HEAD
- [ ] Curator: trim finance-tracker HEAD under 5,000 (its Build status section is not loaded today)
- [ ] Curator: trim domain-reviewer, interface-designer, oracle-verifier, qa under 9k, then drop their item 4

## Step 3 follow-ups (done 2026-11-02)
- [x] finance-tracker HEAD 2,722 chars (sections archived verbatim)
- [x] subagent-doctrine.py: LESSONS head to named custom roles (no-tools quote test PASS)
- [x] 4 role folders trimmed (user-approved proposals; 6.1k / 6.2k / 4.7k / 6.1k), item 4 removed; one startup hash
- [x] Daily save commits hook-written paths only; agents/agent-memory warn-only
- [x] deploy-to-bin refuses a dirty tree (snapshot-before-edits rule; retired 2026-11-03 for tools\deploy.ps1)

## Deploy path (2026-11-03)
- [x] Measured: cache refreshes only on bump + plugin update; hooks execute from the dev folder
- [x] tools\deploy.ps1: refuses dirty tree / un-bumped version / failing smoke; push, update, record check, canary
- [x] Comment probe reverted; deployed as 2.0.2 via deploy.ps1

## LIVE copy (2026-11-03)
- [x] LIVE clone at ~/.claude/team-memory-plugin-live; marketplace re-pointed; plugin list "Read from" = LIVE
- [x] Check 1: fresh session hooks run from LIVE\scripts
- [x] Check 2: bin forwarders (log_lesson, flow-board, set-tiers) point at LIVE
- [x] Check 3: uncommitted DEV edit (banner DEVTEST) did not reach a new session
- [x] tools\deploy-plugin.ps1 (replaces deploy.ps1): + LIVE fast-forward, fresh-session ran-from check
- [x] Check 4: deploy 2.0.3 moved LIVE b2b8bf8 -> b66d3d0; hooks from LIVE; canary PASS
- [ ] Items 2 (stray project folders) and 3 (off-machine backup) from the user's earlier message: text not received

## Step 4: plugin cutover
- [x] Gate: smoke + test_isolated 0 failures; validate passed; v2.0.0 pushed (c087cbb)
- [x] Revert script tested on a copy
- [x] settings.json backed up (settings.json.pre-plugin-20261102-222602), plugin installed + enabled,
      settings hooks removed in one Edit, JSON valid
- [x] Banner from plugin: all OK, no DOUBLE, nothing not loaded
- [x] Headless session: exactly 1 inject-knowledge.log line; Stop rollup processed the inbox; shims 3/3
- [x] SubagentStart via plugin: canary PASS
- [x] HANDOFF.md + domains/memory-system.md: wiring lives in the plugin

## Token-cost audit (2026-12-03; rule: token cost per agent decides)
Step 1 - measure
- [x] 1A tokens injected at spawn per role: doctrine / role memory / board (no LLM)
- [x] 1A double-load test: OFF arm NO CANARY (hook chars=0), ON arm PASS -> no double load
- [x] 1B rank roles by total tokens + spawn count (transcripts); judge ~3.6M tok, 0 verdicts acted on
- [x] 1C propose plain-vs-full comparison with cost estimate (do not run)
- [x] Report bloat candidates (C:\Users\nygia\dev\team-memory-token-audit.md)
Step 2 - fixes (deploy process; report token cost each adds)
- [x] 1 commit-gated role memory built + smoke (8 gate checks, 6 seen red pre-gate); tools/memory-signing.ps1; ttl-0 measured
- [ ] 1 BLOCKED on user: memory-signing.ps1 -Setup (passphrase dialog) + first -Approve
- [x] 2 injection_check.py + banner CHECK line + smoke (3 mutations + unconfigured gate red); finance-tracker was never missing
- [x] 3 canary run 2026-12-03 (pre-gate): PASS; canary.ps1 rewritten for the gate (runs at deploy)
- [x] domains/memory-system.md updated (gate marked NOT DEPLOYED)
Round 2 - user answers (2026-12-03)
- [x] Cuts: startup item 1 removed x13 (agents abff815); judge off + dream off (team-memory 3782b67)
- [x] Judge replaced by deterministic non-hub-message flag in score-subagent.py (v2.0.7, deployed)
- [x] runs.jsonl per-spawn token logging at SubagentStop (v2.0.7, deployed, live row verified)
- [x] Retention answer: cleanupPeriodDays in settings.json (min 1); not changed
- [x] Gate extended to LESSONS.md head + board HEADs (gate.py shared); injection_check/banner/smoke/test_isolated updated;
      seen red under 2 gate.py mutations; signed-memory c57579b pushed
- [x] memory-signing.ps1 -Repo team-memory (stages only LESSONS.md + boards; refuses unrelated staged) - scratch test 8/8
- [x] deploy-plugin.ps1 step 2b: refuse unless injection_check passes on LIVE data (seen red today: no config)
- [x] Q6 workflow subagents: one deep-research run, 54.3M tok, 82% Verify, ran twice (gemma -> opus) - audit file section Q6
- [x] domains/memory-system.md updated (team-memory 85c56ab; gate still NOT DEPLOYED)
- [ ] BLOCKED on user: -Setup, then -Status/-Approve for agent-memory AND -Repo team-memory
- [ ] Merge signed-memory, bump 2.1.0, deploy-plugin.ps1 (guard enforces the approvals), check banner CHECK line + canary, flip doc status line
- [ ] HELD until the cuts + gate are live: 1C plain-vs-full comparison
