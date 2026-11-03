# rollup-runlog.ps1 -- compatibility wrapper. The rollup lives in rollup-runlog.py (lock, ledger,
# dedup, atomic writes, divider fallback, cap, daily commit). Kept so the pre-plugin settings.json
# wiring still works; the plugin's hooks.json calls the .py directly. Always exits 0.
try {
    $utf8 = New-Object System.Text.UTF8Encoding $false
    [Console]::OutputEncoding = $utf8
    $OutputEncoding = $utf8
    $null | & py (Join-Path $PSScriptRoot 'rollup-runlog.py')
} catch { } finally { exit 0 }
