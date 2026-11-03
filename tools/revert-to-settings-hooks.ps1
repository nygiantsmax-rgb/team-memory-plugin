# revert-to-settings-hooks.ps1 -- undo the plugin cutover.
# Disables the team-memory plugin, then restores the settings.json backup taken at cutover
# (settings.json.pre-plugin-*, which wires the hooks directly to ~/.claude/team-memory/bin), and
# restores the CLI scripts that bootstrap.py replaced with shims from bin\pre-plugin\.
# -ClaudeDir / -SkipPluginCommand exist so the script can be tested on a COPY. ASCII output.
param([string]$Backup = '', [string]$ClaudeDir = '', [switch]$SkipPluginCommand)
$ErrorActionPreference = 'Stop'
$claude = if ($ClaudeDir) { $ClaudeDir } else { Join-Path $env:USERPROFILE '.claude' }
$settings = Join-Path $claude 'settings.json'
if (-not $Backup) {
    $Backup = Get-ChildItem -LiteralPath $claude -Filter 'settings.json.pre-plugin-*' |
              Sort-Object Name -Descending | Select-Object -First 1 -ExpandProperty FullName
}
if (-not $Backup -or -not (Test-Path -LiteralPath $Backup)) { Write-Output "FAIL no settings.json.pre-plugin-* backup found in $claude"; exit 1 }
$null = Get-Content -LiteralPath $Backup -Raw | ConvertFrom-Json   # refuse to restore an invalid backup

if (-not $SkipPluginCommand) {
    & claude plugin disable team-memory@team-memory-local
    Write-Output ("plugin disable exit code: {0}" -f $LASTEXITCODE)
}

Copy-Item -LiteralPath $settings -Destination ($settings + '.reverted-from-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
Copy-Item -LiteralPath $Backup -Destination $settings -Force
$j = Get-Content -LiteralPath $settings -Raw | ConvertFrom-Json   # throws if invalid
$n = 0; foreach ($ev in $j.hooks.PSObject.Properties) { foreach ($e in $ev.Value) { $n += @($e.hooks).Count } }
Write-Output "OK settings.json restored from $Backup (JSON valid, $n hook commands wired)"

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
