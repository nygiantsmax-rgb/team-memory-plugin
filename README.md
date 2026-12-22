# team-memory: persistent memory for Claude Code agent teams

Claude Code subagents start every task with a blank slate. They forget project rules, lose track of what other agents did, and can overwrite each other's notes. team-memory fixes that with hooks that give each agent the team's shared rules plus notes for its own role (planner, implementer, reviewer) when it starts, and save what it learned when it finishes.

**Built-in safeguards:** file locking so parallel agents can't clobber each other, deduplication of repeated lessons, size budgets that trim whole sections instead of cutting mid-sentence, filtering of empty "phantom" events, and a canary check that confirms memory actually reached the agent.

Built with Claude Code. Windows-oriented. MIT licensed.

---
