# deploy-to-bin.ps1 -- pre-cutover deploy: copy the plugin's scripts into ~/.claude/team-memory/bin
# (where settings.json still wires the hooks). Commits the team-memory git repo FIRST so every
# deploy can be reverted with `git -C ~/.claude/team-memory checkout <commit> -- bin`.
# Gates: py_compile of every .py must pass before anything is copied; after copying, every
# copied file's SHA256 must match its source. ASCII output. Exit 1 on any failure.
param([string]$Message = 'pre-deploy snapshot')
$ErrorActionPreference = 'Stop'
$src  = Join-Path (Split-Path -Parent $PSScriptRoot) 'scripts'
$tm   = Join-Path $env:USERPROFILE '.claude\team-memory'
$bin  = Join-Path $tm 'bin'

# 1. compile gate
$pys = Get-ChildItem -LiteralPath $src -Filter '*.py' -File
foreach ($f in $pys) {
    & py -m py_compile $f.FullName
    if ($LASTEXITCODE -ne 0) { Write-Output "FAIL py_compile $($f.Name)"; exit 1 }
}
Write-Output ("OK py_compile {0} files" -f $pys.Count)

# 2. team-memory must be CLEAN: a deploy never sweeps pending edits into its own commit.
#    Rule (2026-11-02): snapshot commits happen BEFORE edits and are never bundled with them, so
#    commit (or revert) any data edit with its own message first, then deploy.
$dirty = @(& git -C $tm status --porcelain | Where-Object { $_ -notmatch '__pycache__' })
if ($dirty.Count -gt 0) {
    Write-Output ("FAIL team-memory has {0} uncommitted change(s); commit them with their own message first:" -f $dirty.Count)
    $dirty | Select-Object -First 10 | ForEach-Object { Write-Output "  $_" }
    exit 1
}
$snap = (& git -C $tm rev-parse --short HEAD)
Write-Output "OK team-memory clean at $snap (pre-deploy state; revert bin: git -C `"$tm`" checkout $snap -- bin)"

# 3. copy + hash check
$files = Get-ChildItem -LiteralPath $src -File | Where-Object { $_.Extension -in '.py', '.ps1' }
$bad = 0
foreach ($f in $files) {
    $dst = Join-Path $bin $f.Name
    Copy-Item -LiteralPath $f.FullName -Destination $dst -Force
    $a = (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash
    $b = (Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash
    if ($a -ne $b) { Write-Output "FAIL hash mismatch $($f.Name)"; $bad++ } else { Write-Output ("  deployed {0} {1}" -f $f.Name, $a.Substring(0,8)) }
}
if ($bad) { exit 1 }
# 4. the deployed scripts get their OWN commit (code only, nothing else is pending by rule 2)
& git -C $tm add -- bin
& git -C $tm diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
    & git -C $tm commit -q -m ("deploy: {0} {1}" -f $Message, (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'))
    if ($LASTEXITCODE -ne 0) { Write-Output 'FAIL deploy commit'; exit 1 }
}
Write-Output ("OK deployed {0} files to {1}; deploy commit {2}" -f $files.Count, $bin, (& git -C $tm rev-parse --short HEAD))
exit 0
