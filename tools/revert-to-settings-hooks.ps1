# revert-to-settings-hooks.ps1 -- undo the plugin cutover.
# Disables the team-memory plugin, then restores the settings.json backup taken at cutover
# (the version that wired the 7 hooks directly to ~/.claude/team-memory/bin). Restores the CLI
# scripts that bootstrap.py replaced with shims from bin\pre-plugin\. ASCII-only output.
param([string]$Backup = '')
$ErrorActionPreference = 'Stop'
$claude = Join-Path $env:USERPROFILE '.claude'
$settings = Join-Path $claude 'settings.json'
if (-not $Backup) {
    $Backup = Get-ChildItem -LiteralPath $claude -Filter 'settings.json.pre-plugin-*' |
              Sort-Object Name -Descending | Select-Object -First 1 -ExpandProperty FullName
}
if (-not $Backup -or -not (Test-Path -LiteralPath $Backup)) { Write-Output "FAIL no settings.json.pre-plugin-* backup found"; exit 1 }

& claude plugin disable team-memory@team-memory-local
Write-Output ("plugin disable exit code: {0}" -f $LASTEXITCODE)

Copy-Item -LiteralPath $settings -Destination ($settings + '.reverted-from-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
Copy-Item -LiteralPath $Backup -Destination $settings -Force
$null = Get-Content -LiteralPath $settings -Raw | ConvertFrom-Json   # throws if invalid
Write-Output "OK settings.json restored from $Backup (JSON valid)"

$bin = Join-Path $claude 'team-memory\bin'
$pre = Join-Path $bin 'pre-plugin'
if (Test-Path -LiteralPath $pre) {
    Get-ChildItem -LiteralPath $pre -File | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $bin $_.Name) -Force
        Write-Output ("OK restored bin\{0}" -f $_.Name)
    }
}
Write-Output "Start a new session for the change to take effect."
exit 0
