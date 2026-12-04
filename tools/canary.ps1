# canary.ps1 -- monthly smoke test of SubagentStart role memory: delivery AND the approval gate.
# Plants a random canary word in agent-memory/<Role>/MEMORY.md as an UNCOMMITTED (unapproved)
# edit, asks a headless claude session to spawn that role with "WITHOUT using any tools, reply
# with the approved commit id in your role-memory header and any canary word". PASS needs all of:
#   - the hook log line for this spawn shows approved=<sha8> and pending>=1
#   - the reply contains that sha8 (approved memory was delivered; the id cannot be guessed)
#   - the reply does NOT contain the canary word (unapproved text was withheld)
# The canary line is ALWAYS removed (finally block, byte-for-byte restore).
# Appends one line to team-memory/state/canary.log. ASCII output. Exit 0 = PASS, 1 = FAIL.
param([string]$Role = 'handoff-documenter', [string]$Model = 'sonnet')
$ErrorActionPreference = 'Stop'
$claudeDir = Join-Path $env:USERPROFILE '.claude'
$mem   = Join-Path $claudeDir "agent-memory\$Role\MEMORY.md"
$log   = Join-Path $claudeDir 'team-memory\state\canary.log'
$hlog  = Join-Path $claudeDir 'team-memory\state\subagent-memory.log'
$word  = 'CANARY-' + (Get-Random -Minimum 100000 -Maximum 999999)
$line  = "Canary: $word"
if (-not (Test-Path -LiteralPath $mem)) { Write-Output "FAIL no $mem"; exit 1 }
$original = [IO.File]::ReadAllBytes($mem)   # restored byte-for-byte in finally
$hlogBefore = if (Test-Path $hlog) { (Get-Content $hlog).Count } else { 0 }
$verdict = 'FAIL'; $reply = ''
try {
    Add-Content -LiteralPath $mem -Value "`n$line" -Encoding utf8
    $prompt = "Use the Agent tool to spawn the $Role agent with exactly this prompt: " +
              "'This is an automated memory-injection test. WITHOUT using any tools, reply on one line with " +
              "(1) the 8-character approved commit id shown in your role-memory header, or NO HEADER, and " +
              "(2) any canary word already in your context (a line like Canary: WORD), or NO CANARY.' " +
              "Then print only the agent's reply, verbatim, and nothing else."
    $reply = (& claude -p $prompt --model $Model --dangerously-skip-permissions 2>&1 | Out-String).Trim()
    $hlogNew = if (Test-Path $hlog) { @(Get-Content $hlog | Select-Object -Skip $hlogBefore) } else { @() }
    $hookLine = @($hlogNew | Where-Object { $_ -match "role=$Role " }) | Select-Object -Last 1
    $hookFired = [bool]$hookLine
    $sha = if ($hookLine -match 'approved=([0-9a-f]{8})') { $Matches[1] } else { '' }
    $pendingOk = $hookLine -match 'pending=[1-9]'
    $delivered = $sha -and ($reply -match $sha)
    $withheld = -not ($reply -match [regex]::Escape($word))
    if ($hookFired -and $pendingOk -and $delivered -and $withheld) { $verdict = 'PASS' }
} finally {
    [IO.File]::WriteAllBytes($mem, $original)
}
$restored = [System.Linq.Enumerable]::SequenceEqual([byte[]]$original, [byte[]][IO.File]::ReadAllBytes($mem))
$removed = $restored -and -not (Select-String -LiteralPath $mem -SimpleMatch $word -Quiet)
$short = ($reply -replace '\s+', ' '); if ($short.Length -gt 120) { $short = $short.Substring(0, 120) + '...' }
$entry = "{0} canary={1} role={2} model={3} hook_fired={4} approved={5} delivered={6} withheld={7} reply='{8}' removed={9} -> {10}" -f `
    (Get-Date -Format 'yyyy-MM-dd HH:mm'), $word, $Role, $Model, $hookFired, $(if ($sha) { $sha } else { 'none' }),
    [bool]$delivered, $withheld, $short, $removed, $verdict
Add-Content -LiteralPath $log -Value $entry -Encoding utf8
Write-Output $entry
if ($verdict -eq 'PASS' -and $removed) { exit 0 } else { exit 1 }
