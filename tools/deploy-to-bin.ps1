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

# 2. snapshot commit of team-memory (machinery + data) before touching bin
& git -C $tm add -A
& git -C $tm diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
    & git -C $tm commit -q -m ("{0} {1}" -f $Message, (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'))
    if ($LASTEXITCODE -ne 0) { Write-Output 'FAIL team-memory snapshot commit'; exit 1 }
}
$snap = (& git -C $tm rev-parse --short HEAD)
Write-Output "OK team-memory snapshot at $snap (revert: git -C `"$tm`" checkout $snap -- bin)"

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
Write-Output ("OK deployed {0} files to {1}" -f $files.Count, $bin)
exit 0
