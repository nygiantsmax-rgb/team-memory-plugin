# memory-signing.ps1 -- the user's approval key for everything the hooks inject.
#
# The injectors read ONLY from the newest commit signed by the key pinned in
# team-memory\config\memory-signing.json (scripts\gate.py):
#   -Repo agent-memory (default)  role memory            (subagent-memory.py)
#   -Repo team-memory             LESSONS.md head        (inject-lessons.py, subagent-doctrine.py)
#                                 projects\*\knowledge   (inject-knowledge.py)
# In team-memory only LESSONS.md, projects\*\knowledge\*.md and the pin config\memory-signing.json
# are shown and staged; anything
# else already staged there makes -Approve refuse (an approval never signs unrelated changes).
# This script makes the key and signs approvals.
#
#   -Setup     one time: dedicated GNUPGHOME (default ~\.claude\memory-signing-gnupg) with
#              default-cache-ttl 0 / max-cache-ttl 0, so EVERY signature asks for the passphrase
#              (no agent can ride a cached unlock); generates an ed25519 signing key (passphrase
#              asked in a Windows dialog); writes the fingerprint + home to the config.
#              Your normal GPG home and git config are not touched; commit.gpgsign is never set.
#   -Status    pending (unapproved) changes in the repo and its last approved commit (FULL diff).
#   -Approve   commit everything pending (team-memory: only the injected files), signed with the
#              approval key. The passphrase dialog IS the approval: only type it for an approval
#              you started.
#
# Usage:  powershell -File memory-signing.ps1 -Setup -Uid "Your Name <you@example.com>"
#         powershell -File memory-signing.ps1 -Status  [-Repo team-memory]
#         powershell -File memory-signing.ps1 -Approve [-Repo team-memory] -Message "approve curator pass 2026-12-04"
param([switch]$Setup, [switch]$Status, [switch]$Approve, [string]$Uid = '', [string]$Message = '',
      [ValidateSet('agent-memory', 'team-memory')][string]$Repo = 'agent-memory',
      [string]$GnuPgHome = (Join-Path $env:USERPROFILE '.claude\memory-signing-gnupg'),
      [string]$AgentMemory = (Join-Path $env:USERPROFILE '.claude\agent-memory'),
      [string]$TeamMemory = (Join-Path $env:USERPROFILE '.claude\team-memory'),
      [string]$Config = (Join-Path $env:USERPROFILE '.claude\team-memory\config\memory-signing.json'))
$ErrorActionPreference = 'Stop'
$gpg = 'C:\Program Files\Git\usr\bin\gpg.exe'
if (-not (Test-Path -LiteralPath $gpg)) { Write-Output "FAIL Git for Windows gpg not found at $gpg"; exit 1 }
$am = if ($Repo -eq 'team-memory') { $TeamMemory } else { $AgentMemory }
# what the injectors read, plus the pin itself (so the first approval commits the config that -Setup
# wrote: an untracked file would block the rollup's daily save, and a tracked pin makes any later
# rewrite of it visible as an unsaved change); empty = the whole repo (agent-memory)
$spec = if ($Repo -eq 'team-memory') { @('LESSONS.md', ':(glob)projects/*/knowledge/*.md', 'config/memory-signing.json') } else { @() }
$cfgPath = $Config

function Get-MsysHome([string]$p) { $h = $p -replace '\\', '/'; return '/' + $h.Substring(0, 1).ToLower() + $h.Substring(2) }

function Read-Cfg {
    if (-not (Test-Path -LiteralPath $cfgPath)) { Write-Output "FAIL no $cfgPath - run -Setup first"; exit 1 }
    return Get-Content -LiteralPath $cfgPath -Raw | ConvertFrom-Json
}

if ($Setup) {
    if (-not $Uid) { Write-Output 'FAIL -Setup needs -Uid "Your Name <email>"'; exit 1 }
    if ((Test-Path -LiteralPath $cfgPath)) { Write-Output "FAIL $cfgPath exists; refusing to replace the approval key"; exit 1 }
    if ((Test-Path -LiteralPath $GnuPgHome) -and (Get-ChildItem -LiteralPath $GnuPgHome -Filter *.kbx)) {
        Write-Output "FAIL $GnuPgHome already holds a keyring; refusing to reuse it"; exit 1 }
    New-Item -ItemType Directory -Force $GnuPgHome | Out-Null
    # written BEFORE the first gpg call, so the agent starts with no passphrase cache
    [IO.File]::WriteAllText((Join-Path $GnuPgHome 'gpg-agent.conf'), "default-cache-ttl 0`nmax-cache-ttl 0`n")
    $env:GNUPGHOME = Get-MsysHome $GnuPgHome
    Write-Output "Generating the approval key in $GnuPgHome - a dialog will ask for a NEW passphrase."
    # --batch: no "Continue? (y/N)" console prompt (there may be no TTY). With no --passphrase
    # option, the agent still asks for the passphrase through the pinentry dialog.
    & $gpg --batch --quick-gen-key $Uid ed25519 sign never
    $fprLine = & $gpg --batch --with-colons --list-secret-keys $Uid | Where-Object { $_ -like 'fpr:*' } | Select-Object -First 1
    $fpr = if ($fprLine) { $fprLine.Split(':')[9] } else { '' }
    if (-not $fpr -or $fpr.Length -ne 40) { Write-Output 'FAIL key generation did not produce a fingerprint'; exit 1 }
    # the key MUST be passphrase-protected: an empty passphrase must not sign
    'probe' | & $gpg --batch --pinentry-mode loopback --passphrase '' --local-user $fpr --clearsign 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Write-Output "FAIL the new key $fpr signs with an EMPTY passphrase; delete $GnuPgHome and run -Setup again, entering a passphrase"
        exit 1
    }
    $cfg = [ordered]@{ gnupghome = ($GnuPgHome -replace '\\', '/'); fingerprint = $fpr }
    [IO.File]::WriteAllText($cfgPath, ($cfg | ConvertTo-Json))
    Write-Output "OK approval key $fpr pinned in $cfgPath"
    Write-Output 'Next, for BOTH repos (nothing is injected from a repo with no approval):'
    Write-Output '  -Status ; -Approve -Message "first approval"'
    Write-Output '  -Status -Repo team-memory ; -Approve -Repo team-memory -Message "first approval"'
    exit 0
}

if ($Status -or $Approve) {
    $cfg = Read-Cfg
    $env:GNUPGHOME = Get-MsysHome $cfg.gnupghome
    $gp = $gpg -replace '\\', '/'
    # same window as gate.py (SCAN = 400): team-memory gets unsigned daily-save commits
    $log = & git -C $am -c "gpg.program=$gp" -c gpg.format=openpgp log -n 400 '--format=%H%x09%G?%x09%GF%x09%GP%x09%s'
    $last = $log | Where-Object { $f = $_.Split("`t"); ($f[1] -eq 'G' -or $f[1] -eq 'U') -and ($f[2] -eq $cfg.fingerprint -or $f[3] -eq $cfg.fingerprint) } |
            Select-Object -First 1
    $none = if ($Repo -eq 'team-memory') { 'NONE (no doctrine and no boards are injected)' } else { 'NONE (no role memory is injected)' }
    Write-Output ("[$Repo] Last approved commit: " + $(if ($last) { $last.Split("`t")[0].Substring(0, 8) + '  ' + $last.Split("`t")[4] } else { $none }))
    Write-Output 'Pending (not injected until approved) - FULL diff, new files included:'
    & git -C $am status --short -- @spec
    & git -C $am add -A --intent-to-add -- @spec   # untracked files show up in the diff below
    $base = if ($last) { $last.Split("`t")[0] } else { '4b825dc642cb6eb9a060e54bf8d69288fbee4904' }  # empty tree
    & git -C $am --no-pager diff $base -- @spec
}

if ($Approve) {
    if (-not $Message) { Write-Output 'FAIL -Approve needs -Message'; exit 1 }
    if ($Repo -eq 'team-memory') {
        $other = & git -C $am diff --cached --name-only -- . ':(exclude)LESSONS.md' ':(exclude,glob)projects/*/knowledge/*.md' ':(exclude)config/memory-signing.json'
        if ($other) { Write-Output "FAIL team-memory has other staged changes; commit or unstage them first: $($other -join ', ')"; exit 1 }
    }
    & git -C $am add -A -- @spec
    & git -C $am -c "gpg.program=$gp" commit --allow-empty "-S$($cfg.fingerprint)" -m $Message
    if ($LASTEXITCODE -ne 0) { Write-Output 'FAIL signing commit failed (wrong passphrase or dialog cancelled)'; exit 1 }
    & git -C $am -c "gpg.program=$gp" log -n 1 '--format=OK approved %h  signature=%G?  key=%GF'
}
