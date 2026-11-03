# inject-lessons.ps1 -- compatibility wrapper. The logic lives in inject-lessons.py (budgeted,
# section-aware trimming). Kept so the pre-plugin settings.json wiring still works; the plugin's
# hooks.json calls the .py directly. Console encoding forced to UTF-8 both ways so non-ASCII
# doctrine passes through unmangled. Always exits 0.
try {
    $utf8 = New-Object System.Text.UTF8Encoding $false
    [Console]::OutputEncoding = $utf8
    $OutputEncoding = $utf8
    $py = Join-Path $PSScriptRoot 'inject-lessons.py'
    $null | & py $py   # empty stdin: the .py reads stdin and must not wait on the console
} catch { } finally { exit 0 }
