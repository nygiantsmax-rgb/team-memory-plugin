# deploy.ps1 -- the ONLY way to deploy the team-memory plugin.
#
# Measured 2026-11-03 (local-directory marketplace): hooks EXECUTE from this repo folder; the copy
# in ~/.claude/plugins/cache/team-memory-local/team-memory/<version> is a record refreshed only by
# `claude plugin update` after a version bump. So this folder must only ever hold committed,
# smoke-green code, and every deploy bumps the version so the install record matches HEAD.
#
# Order: refuse-dirty -> version-bumped check -> smoke -> push -> plugin update -> record check -> canary.
# Refuses (exit 1) when: the repo has uncommitted changes; plugin.json's version equals the
# installed version while HEAD differs (bump it); smoke.py fails; push fails; the install record
# does not match HEAD after the update; the canary fails. ASCII output.
param([string]$Scratch = (Join-Path $env:TEMP 'tm-deploy-smoke'))
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
function Fail($m) { Write-Output "FAIL $m"; exit 1 }

# 1. clean tree (an uncommitted edit here is already live: never deploy around it)
$dirty = @(& git -C $repo status --porcelain | Where-Object { $_ -notmatch '__pycache__' })
if ($dirty.Count) { $dirty | Select-Object -First 10 | ForEach-Object { Write-Output "  $_" }; Fail "repo has $($dirty.Count) uncommitted change(s): commit or revert first" }
$head = (& git -C $repo rev-parse HEAD).Trim()

# 2. version must be bumped relative to the installed record
$ver = (Get-Content (Join-Path $repo '.claude-plugin\plugin.json') -Raw | ConvertFrom-Json).version
$ipFile = Join-Path $env:USERPROFILE '.claude\plugins\installed_plugins.json'
$rec = (Get-Content $ipFile -Raw | ConvertFrom-Json).plugins.'team-memory@team-memory-local'[0]
if ($rec -and $rec.version -eq $ver -and $rec.gitCommitSha -ne $head) { Fail "plugin.json version $ver is already installed at $($rec.gitCommitSha.Substring(0,7)); bump the version and commit" }
Write-Output "OK clean tree at $($head.Substring(0,7)), version $ver (installed: $($rec.version) @ $($rec.gitCommitSha.Substring(0,7)))"

# 3. smoke gate
& py (Join-Path $repo 'tests\smoke.py') $Scratch | Select-String -Pattern 'FAIL|failure\(s\)' | ForEach-Object { Write-Output "  $_" }
if ($LASTEXITCODE -ne 0) { Fail "smoke.py failed: nothing pushed or updated" }
Write-Output "OK smoke.py 0 failures"

# 4. push
& git -C $repo push -q origin HEAD:main
if ($LASTEXITCODE -ne 0) { Fail "git push failed" }
$remote = ((& git -C $repo ls-remote origin main) -split '\s')[0]
if ($remote -ne $head) { Fail "remote main $remote does not match HEAD $head" }
Write-Output "OK pushed, remote main = $($head.Substring(0,7))"

# 5. plugin update + record check
& claude plugin update team-memory@team-memory-local
$rec = (Get-Content $ipFile -Raw | ConvertFrom-Json).plugins.'team-memory@team-memory-local'[0]
if ($rec.version -ne $ver -or $rec.gitCommitSha -ne $head) { Fail "install record is $($rec.version) @ $($rec.gitCommitSha); expected $ver @ $head" }
Write-Output "OK installed record $ver @ $($head.Substring(0,7)) ($($rec.installPath))"

# 6. canary (headless spawn: SubagentStart role memory must reach the subagent)
Push-Location $env:TEMP
try { & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'canary.ps1') } finally { Pop-Location }
if ($LASTEXITCODE -ne 0) { Fail "canary failed after update (revert: git revert HEAD, bump, deploy again)" }
Write-Output "OK deployed $ver ($($head.Substring(0,7))). New sessions pick it up; running sessions keep their hooks until restart."
exit 0
