# deploy-plugin.ps1 -- the ONLY way to change what Claude Code sessions run.
#
# Layout (2026-11-03):
#   DEV   C:\Users\nygia\dev\team-memory-plugin          where you edit; NEVER loaded by sessions
#   LIVE  C:\Users\nygia\.claude\team-memory-plugin-live  the local marketplace points HERE; hooks
#                                                         execute from whatever is on disk here
#   cache ~/.claude/plugins/cache/...                     an install record; NEVER executed
# Hooks run from wherever the local marketplace points (measured: the banner's "scripts at" line).
# So LIVE only ever moves by fast-forward to a pushed, smoke-green commit, via this script.
#
# Run from DEV:  powershell -File tools\deploy-plugin.ps1
# Refuses (exit 1) on: dirty DEV; version not bumped vs the installed record; smoke failure;
# DEV's injection_check.py failing against the LIVE data (e.g. no signed approval); a
# non-fast-forward push; dirty or diverged LIVE; install record != deployed commit; hooks not
# running from LIVE in a fresh session; canary failure. ASCII output.
param([string]$Scratch = (Join-Path $env:TEMP 'tm-deploy-smoke'),
      [string]$Live = (Join-Path $env:USERPROFILE '.claude\team-memory-plugin-live'))
$ErrorActionPreference = 'Stop'
$dev = Split-Path -Parent $PSScriptRoot
function Fail($m) { Write-Output "FAIL $m"; exit 1 }
function Clean($repo) { @(& git -C $repo status --porcelain | Where-Object { $_ -notmatch '__pycache__' }) }

if ((Resolve-Path $dev).Path -eq (Resolve-Path $Live -ErrorAction SilentlyContinue).Path) { Fail "run this from the DEV clone, not from LIVE" }

# 1. DEV clean + version bumped
$d = Clean $dev
if ($d.Count) { $d | Select-Object -First 10 | ForEach-Object { Write-Output "  $_" }; Fail "DEV has $($d.Count) uncommitted change(s): commit or revert first" }
$head = (& git -C $dev rev-parse HEAD).Trim()
$ver = (Get-Content (Join-Path $dev '.claude-plugin\plugin.json') -Raw | ConvertFrom-Json).version
$ipFile = Join-Path $env:USERPROFILE '.claude\plugins\installed_plugins.json'
$rec = (Get-Content $ipFile -Raw | ConvertFrom-Json).plugins.'team-memory@team-memory-local'[0]
if ($rec -and $rec.version -eq $ver -and $rec.gitCommitSha -ne $head) { Fail "version $ver is already installed at $($rec.gitCommitSha.Substring(0,7)): bump plugin.json and commit" }
Write-Output "OK DEV clean at $($head.Substring(0,7)), version $ver (installed: $($rec.version) @ $($rec.gitCommitSha.Substring(0,7)))"

# 2. smoke gate on DEV
& py (Join-Path $dev 'tests\smoke.py') $Scratch | Select-String -Pattern '^FAIL' | ForEach-Object { Write-Output "  $_" }
if ($LASTEXITCODE -ne 0) { Fail "smoke.py failed: nothing pushed, LIVE untouched" }
Write-Output "OK smoke.py 0 failures"

# 2b. the new code against the LIVE data (read-only): since v2.1.0 the injectors load only what the
# approval key signed, so deploying before both repos carry a signed approval would start every
# session with no doctrine, no boards and no role memory. Refuse unless the check passes.
$saved = @{}
foreach ($k in 'TEAM_MEMORY_DIR', 'AGENT_MEMORY_DIR', 'AGENTS_DIR') {
    $saved[$k] = [Environment]::GetEnvironmentVariable($k); [Environment]::SetEnvironmentVariable($k, $null) }
try { $ic = & py (Join-Path $dev 'scripts\injection_check.py'); $icRc = $LASTEXITCODE }
finally { foreach ($k in $saved.Keys) { [Environment]::SetEnvironmentVariable($k, $saved[$k]) } }
$ic | ForEach-Object { Write-Output "  $_" }
if ($icRc -ne 0) { Fail ("injection_check.py fails against the LIVE data: nothing pushed, LIVE untouched. " +
                         "Sign approvals first: tools\memory-signing.ps1 -Status / -Approve, with and without -Repo team-memory") }
Write-Output "OK injection_check.py passes against the LIVE data"

# 3. push (git refuses a non-fast-forward push by itself)
& git -C $dev push -q origin HEAD:main
if ($LASTEXITCODE -ne 0) { Fail "git push failed (non-fast-forward?)" }
Write-Output "OK pushed origin/main = $($head.Substring(0,7))"

# 4. LIVE: clean, then fast-forward only to the pushed commit
if (-not (Test-Path (Join-Path $Live '.git'))) { Fail "LIVE clone missing at $Live" }
$l = Clean $Live
if ($l.Count) { $l | Select-Object -First 10 | ForEach-Object { Write-Output "  $_" }; Fail "LIVE has local edits ($($l.Count)); it must never be edited by hand" }
& git -C $Live fetch -q origin
& git -C $Live merge -q --ff-only $head
if ($LASTEXITCODE -ne 0) { Fail "LIVE cannot fast-forward to $head (diverged?)" }
$lhead = (& git -C $Live rev-parse HEAD).Trim()
if ($lhead -ne $head) { Fail "LIVE is at $lhead, expected $head" }
Write-Output "OK LIVE fast-forwarded to $($head.Substring(0,7))"

# 5. refresh the install record (the cache it writes is never executed, but keep it consistent)
& claude plugin update team-memory@team-memory-local | Out-Null
$rec = (Get-Content $ipFile -Raw | ConvertFrom-Json).plugins.'team-memory@team-memory-local'[0]
if ($rec.version -ne $ver -or $rec.gitCommitSha -ne $head) { Fail "install record $($rec.version) @ $($rec.gitCommitSha) != $ver @ $head" }
Write-Output "OK install record $ver @ $($head.Substring(0,7))"

# 6. a fresh session must run its hooks from LIVE
$probe = Join-Path $env:TEMP ('tm-deploy-probe-' + (Get-Date -Format 'yyyyMMddHHmmss'))
New-Item -ItemType Directory -Force $probe | Out-Null
Push-Location $probe; $null = (& claude -p 'Reply with exactly: DEPLOY-PROBE' 2>&1 | Out-String); Pop-Location
$slug = ((Resolve-Path $probe).Path -replace '[^A-Za-z0-9]', '-')
$tr = Get-ChildItem (Join-Path $env:USERPROFILE ".claude\projects\$slug") -Filter *.jsonl -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1
$ran = $null
if ($tr) {
    foreach ($line in Get-Content $tr.FullName) {
        try { $r = $line | ConvertFrom-Json } catch { continue }
        if ($r.attachment -and "$($r.attachment.command)" -match 'hook-status' -and "$($r.attachment.stdout)" -match 'scripts at ([^\)]+)\)') { $ran = $matches[1] -replace '\\\\', '\'; break }
    }
}
$want = Join-Path $Live 'scripts'
if ($ran -ne $want) { Fail "fresh session ran hooks from '$ran', expected '$want'" }
Write-Output "OK fresh session hooks ran from $ran"

# 7. canary (SubagentStart role memory reaches a spawned subagent)
Push-Location $env:TEMP
try { & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Live 'tools\canary.ps1') } finally { Pop-Location }
if ($LASTEXITCODE -ne 0) { Fail "canary failed: roll back with  git -C `"$Live`" checkout <previous deploy-* tag>  then run tools\canary.ps1" }

# 8. tag the deploy (deploy-YYYYMMDD-N) so a bad deploy rolls back with one checkout
& git -C $dev fetch -q --tags origin
$day = Get-Date -Format 'yyyyMMdd'
$n = 1 + (@(& git -C $dev tag -l "deploy-$day-*") | ForEach-Object { [int]($_ -replace "^deploy-$day-", '') } | Measure-Object -Maximum).Maximum
$tag = "deploy-$day-$n"
$prev = @(& git -C $dev tag -l 'deploy-*' --sort=-creatordate --merged $head) | Where-Object { (& git -C $dev rev-parse "$_^{commit}").Trim() -ne $head } | Select-Object -First 1
& git -C $dev tag $tag $head
& git -C $dev push -q origin $tag
if ($LASTEXITCODE -ne 0) { Fail "deployed, but pushing tag $tag failed (create it by hand: git tag $tag $head; git push origin $tag)" }
& git -C $Live fetch -q --tags origin
Write-Output "OK tagged $tag -> $($head.Substring(0,7)) (previous deploy: $prev)"
Write-Output "OK deployed $ver ($($head.Substring(0,7))) to LIVE. Running sessions keep their hooks until restart."
Write-Output "   Bad deploy?  git -C `"$Live`" checkout $prev   then   powershell -File `"$Live\tools\canary.ps1`""
exit 0
