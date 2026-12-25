# Operations: deploy, rollback, re-point

How I run team-memory day to day. The [README](../README.md) covers what the plugin does; this
page covers how a change gets from an edit to the hooks a session runs, and how to undo it.

## Two clones, one runtime

| Clone | Path | Role |
|---|---|---|
| DEV | `%USERPROFILE%\dev\team-memory-plugin` | where you edit and test. Sessions NEVER load it. |
| LIVE | `%USERPROFILE%\.claude\team-memory-plugin-live` | the local marketplace points here. Hooks execute from here. Never edit it by hand. |
| cache | `~/.claude/plugins/cache/team-memory-local/team-memory/<version>` | an install record written by `claude plugin update`. **Never used** to run hooks. Do not edit or rely on it. |

**Hooks run from wherever the local marketplace points** (`claude plugin list` "Read from", and
the startup banner's `scripts at ...` line names the copy that actually ran). Measured
2026-11-03: with the marketplace on a folder, hooks ran from that folder before and after
`claude plugin update`, and a commit without a version bump left the cache untouched. With the
marketplace on LIVE, an uncommitted edit in DEV did not reach a new session.

## Deploy procedure (the only supported way)

1. Edit and commit in DEV; `py tests\smoke.py <scratch>` passes (needs `tests\local_fixtures.json`).
2. Bump `version` in `.claude-plugin\plugin.json` and commit (DEV must be clean).
3. From DEV: `powershell -File tools\deploy-plugin.ps1`. It refuses on a dirty DEV, an un-bumped
   version or a failing smoke run. It then pushes, fast-forwards LIVE to that commit (refusing if
   LIVE was edited or diverged), runs `claude plugin update`, checks the install record, checks a
   fresh session runs hooks from LIVE, runs the canary, and tags the commit `deploy-YYYYMMDD-N`
   (pushed to GitHub and fetched into LIVE).
4. New sessions pick the change up; running sessions keep their hooks until restart.

The old pre-cutover `deploy-to-bin.ps1` is retired: nothing executes `team-memory\bin` hook
scripts any more.

## Two rollbacks, for two different failures

| Failure | Rollback |
|---|---|
| **A bad deploy** (hooks load, but the new code misbehaves) | `git -C "$env:USERPROFILE\.claude\team-memory-plugin-live" checkout <previous deploy-YYYYMMDD-N tag>` then `powershell -File "$env:USERPROFILE\.claude\team-memory-plugin-live\tools\canary.ps1"`. deploy-plugin.ps1 prints the previous tag. Then fix forward in DEV and deploy again (the next deploy fast-forwards LIVE off the detached checkout). |
| **The plugin fails to LOAD** (no banner, hooks silent) | `powershell -File "$env:USERPROFILE\.claude\team-memory-plugin-live\tools\revert-to-settings-hooks.ps1"`: wires `settings.json` hooks directly to LIVE's scripts (the currently deployed code) and disables the plugin in the same write, after a `settings.json.pre-revert-*` backup. It refuses if any command would point at `team-memory\bin` or DEV. Undo it by restoring that backup. |

## Moving LIVE

Clone it to the new place, `claude plugin marketplace remove team-memory-local` (this also
uninstalls the plugin), `add` the new path, `install`, start a session so bootstrap.py repoints the
bin/ forwarders, check `claude plugin list`, and update `-Live` in deploy-plugin.ps1.

`settings.json` must hold **no** team-memory hooks while the plugin is enabled: both sets would fire
(the banner shows `DOUBLE`). `team-memory\bin` holds only the three CLI forwarders; the hook-script
copies that used to live there were deleted 2026-11-03.

## Why shims

The agent role files and `HANDOFF.md` call `~/.claude/team-memory/bin/{flow-board,log_lesson,set-tiers}.py`.
The plugin's install path is versioned and changes on update, so `bootstrap.py` rewrites those three
files on every session start as small forwarders to the installed copy. The original scripts get
copied once to `bin/pre-plugin/` first.
