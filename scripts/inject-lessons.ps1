# inject-lessons.ps1 -- SessionStart hook: surface the team's standing doctrine into the session.
# Prints ONLY the curated doctrine (everything ABOVE the AUTO-APPENDED marker) -- small, bounded,
# high-value -- NOT the growing dated-lesson list, to keep per-session token cost minimal.
# This is the READ side of non-agentic learning: the main session becomes lesson-aware automatically.
# Bulletproof: always exits 0, never blocks session start, no-op if the file is missing.
# Data root: $env:TEAM_MEMORY_DIR if set (isolated tests), else ~/.claude/team-memory.
$ErrorActionPreference = 'Stop'
try {
    $base    = if ($env:TEAM_MEMORY_DIR) { $env:TEAM_MEMORY_DIR } else { (Join-Path $env:USERPROFILE '.claude\team-memory') }
    $lessons = (Join-Path $base 'LESSONS.md')
    $marker  = '<!-- AUTO-APPENDED LESSONS BELOW (rollup-runlog.ps1) -->'
    if (-not (Test-Path $lessons)) { exit 0 }
    $raw = Get-Content -LiteralPath $lessons -Raw -Encoding UTF8
    $i = $raw.IndexOf($marker)
    $doctrine = if ($i -ge 0) { $raw.Substring(0, $i) } else { $raw }
    $doctrine = $doctrine.Trim()
    if ($doctrine) {
        Write-Output "## Team standing doctrine (apply this session; source: ~/.claude/team-memory/LESSONS.md)"
        Write-Output $doctrine
    }
    # Domain stores are deliberately NOT injected (a domain ruling is long and rarely relevant to
    # a given task). Emit a MANIFEST of filenames instead, so the session knows what exists and can
    # read one on demand. Filenames only -- no judgment call about which "applies", because a
    # selection rule an agent evaluates in its own head is a gate that can never be observed to fail.
    $ddir = (Join-Path $base 'domains')
    if (Test-Path $ddir) {
        $names = @(Get-ChildItem -LiteralPath $ddir -Filter '*.md' -File -ErrorAction SilentlyContinue |
                   Where-Object { $_.Name -notlike '*-archive.md' } |
                   ForEach-Object { [System.IO.Path]::GetFileNameWithoutExtension($_.Name) } | Sort-Object)
        if ($names.Count -gt 0) {
            Write-Output ""
            Write-Output ("Domain stores available (read on demand, not injected): " +
                          ($names -join ', ') + " -- at ~/.claude/team-memory/domains/<name>.md")
        }
    }
} catch { } finally { exit 0 }
