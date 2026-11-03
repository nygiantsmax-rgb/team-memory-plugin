# revert-to-settings-hooks.ps1 -- rollback for "the PLUGIN fails to load" (not for a bad deploy).
#
# Wires settings.json hooks directly to the LIVE clone's scripts
# (~/.claude/team-memory-plugin-live\scripts, the currently deployed code) and disables the plugin
# in the same write, so sessions keep their memory hooks without the plugin loader.
# Never points at team-memory\bin (deleted 2026-11-03) or at the DEV clone.
# For a bad DEPLOY use instead:  git -C <live> checkout <previous deploy-YYYYMMDD-N tag>  + canary.
#
# Undo this revert: restore the settings.json.pre-revert-* backup it prints (or set the plugin's
# enabledPlugins entry back to true and delete the "hooks" key), then start a new session.
# -ClaudeDir / -Live exist so the script can be tested on a COPY. ASCII output.
param([string]$ClaudeDir = '', [string]$Live = '')
$ErrorActionPreference = 'Stop'
$args2 = @()
if ($ClaudeDir) { $args2 += @('--claude-dir', $ClaudeDir) }
if ($Live)      { $args2 += @('--live', $Live) }
& py (Join-Path $PSScriptRoot 'wire_settings_hooks.py') @args2
if ($LASTEXITCODE -ne 0) { Write-Output 'FAIL revert refused; settings.json unchanged'; exit 1 }
Write-Output 'Start a new session for the change to take effect.'
exit 0
