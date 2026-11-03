# rollup-runlog.ps1 - Stop-hook: roll agent run-log entries into RESUME.md + LESSONS.md.
# BULLETPROOF: always exit 0, never block, no-op when idle, skip malformed files. Append-only.
# NOT a domains writer. This script has never written team-memory\domains\ - a 'domain:' field in
# a run-log routes to that PROJECT's knowledge board (see the routing block below), not to
# domains\. Files under domains\ are hand-authored, are not capped or archived by this script,
# and are surfaced to sessions as a filename manifest by inject-lessons.ps1.
# PER-PROJECT: scans team-memory\projects\<slug>\inbox\*.md; RESUME/LESSONS stay top-level;
# processed entries move to that project's inbox\processed\. Write-guarded to the team-memory root.
# NOTE FOR NEW MACHINE: update the hardcoded fallback path below to the new username.

$ErrorActionPreference = 'Stop'
$base         = if ($env:TEAM_MEMORY_DIR) { $env:TEAM_MEMORY_DIR } else { (Join-Path $env:USERPROFILE '.claude\team-memory') }
$projectsRoot = Join-Path $base 'projects'
$resume       = Join-Path $base 'RESUME.md'
$lessons      = Join-Path $base 'LESSONS.md'

function Test-InBase($p) { return ([System.IO.Path]::GetFullPath($p)).StartsWith($base, [System.StringComparison]::OrdinalIgnoreCase) }

try {
    if (-not (Test-Path $projectsRoot)) { exit 0 }
    # run-logs live in projects\<slug>\inbox\*.md (NOT the processed\ subfolder)
    $entries = @(Get-ChildItem -Path $projectsRoot -Recurse -File -Filter '*.md' -ErrorAction SilentlyContinue |
                 Where-Object { $_.DirectoryName -match '[\\/]inbox$' })
    if ($entries.Count -eq 0) { exit 0 }                      # silent no-op when idle

    foreach ($f in $entries) {
        try {
            $h = @{}
            foreach ($line in (Get-Content -LiteralPath $f.FullName -Encoding UTF8)) {
                if ($line -match '^\s*([A-Za-z_]+)\s*:\s*(.*)$') { $h[$matches[1].ToLower()] = $matches[2].Trim() }
            }
            $date  = Get-Date -Format 'yyyy-MM-dd'
            $proj  = if ($h.project)      { $h.project }      else { Split-Path -Leaf (Split-Path -Parent $f.DirectoryName) }
            # no role: line -> filename prefix before the first '__' (log_lesson names files
            # <role>__<ts>__<sha8>.md), never the full basename
            $role  = if ($h.role)         { $h.role }         else { ($f.BaseName -split '__', 2)[0] }
            $task  = if ($h.task)         { $h.task }         else { '' }
            $dlv   = if ($h.deliverables) { $h.deliverables } else { '' }
            $stat  = if ($h.status)       { $h.status }       else { '' }

            if (Test-InBase $resume) {
                Add-Content -LiteralPath $resume -Encoding UTF8 -Value ("| {0} | {1} | {2} | {3} | {4} | {5} |" -f $date,$proj,$role,$task,$dlv,$stat)
            }

            if ($h.lesson) {
                $block = "`r`n### $date - $proj / $role`r`nlesson: $($h.lesson)"
                if ($h.friction -and $h.friction.ToLower() -ne 'none') { $block += "`r`nfriction: $($h.friction)" }
                # Routing: a 'domain:' field marks this as PROJECT KNOWLEDGE (a fact) -> that
                # project's per-project knowledge board. Untagged = cross-cutting PROCESS doctrine -> LESSONS.
                $target = $lessons
                if ($h.domain) {
                    $pslug = ($proj -replace '\s+', '-')
                    $kdir  = Join-Path $base ("projects\{0}\knowledge" -f $pslug)
                    if (-not (Test-Path $kdir)) { New-Item -ItemType Directory -Path $kdir -Force | Out-Null }
                    $kb = Join-Path $kdir 'KNOWLEDGE_BOARD.md'
                    if (-not (Test-Path $kb)) {
                        Set-Content -LiteralPath $kb -Encoding UTF8 -Value ("# Knowledge board -- {0}`r`n`r`n---`r`n<!-- AUTO-APPENDED LESSONS BELOW (rollup-runlog.ps1) -->" -f $pslug)
                    }
                    $target = $kb
                }
                if (Test-InBase $target) { Add-Content -LiteralPath $target -Encoding UTF8 -Value $block }
            }

            $processed = Join-Path $f.DirectoryName 'processed'
            if (-not (Test-Path $processed)) { New-Item -ItemType Directory -Path $processed -Force | Out-Null }
            $dest = Join-Path $processed ("{0}__{1}.md" -f $f.BaseName, (Get-Date -Format 'yyyyMMddHHmmss'))
            if (Test-InBase $dest) { Move-Item -LiteralPath $f.FullName -Destination $dest -Force }
        } catch { continue }                                   # skip a malformed entry, keep going
    }

    # --- Cap LESSONS.md + every project KNOWLEDGE_BOARD.md: keep curated doctrine (above the ---
    # --- marker) + newest. domains\*.md is deliberately NOT in $capFiles - those are curated  ---
    # --- by hand and have no marker, so a cap pass would have nothing to split on anyway.     ---
    # --- $cap dated blocks; archive the rest. Own try/catch so a cap failure never breaks the turn. ---
    try {
        $cap    = 20
        $marker = '<!-- AUTO-APPENDED LESSONS BELOW (rollup-runlog.ps1) -->'
        $capFiles = @($lessons)
        $kbGlob = Join-Path $base 'projects\*\knowledge\KNOWLEDGE_BOARD.md'
        $capFiles += @(Get-ChildItem -Path $kbGlob -File -ErrorAction SilentlyContinue |
                       ForEach-Object { $_.FullName })
        foreach ($lf in $capFiles) {
            if (-not (Test-Path $lf)) { continue }
            $stem    = [System.IO.Path]::GetFileNameWithoutExtension($lf)
            $archive = Join-Path (Split-Path -Parent $lf) ($stem + '-archive.md')
            $raw = Get-Content -LiteralPath $lf -Raw -Encoding UTF8
            $mi  = $raw.IndexOf($marker)
            if ($mi -ge 0) {
                $head   = $raw.Substring(0, $mi + $marker.Length)
                $tail   = $raw.Substring($mi + $marker.Length)
                $blocks = @($tail -split '(?m)(?=^###\s)' | Where-Object { $_ -match '^\s*###\s' })
                if ($blocks.Count -gt $cap) {
                    $drop = $blocks[0..($blocks.Count - $cap - 1)]
                    $keep = $blocks[($blocks.Count - $cap)..($blocks.Count - 1)]
                    if (-not (Test-Path $archive)) {
                        Set-Content -LiteralPath $archive -Encoding UTF8 -Value "# $stem archive (older auto-appended entries rolled off by rollup-runlog.ps1)`r`n"
                    }
                    Add-Content -LiteralPath $archive -Encoding UTF8 -Value (($drop -join '').TrimEnd())
                    $newContent = $head.TrimEnd() + "`r`n" + (($keep -join '').TrimEnd()) + "`r`n"
                    Set-Content -LiteralPath $lf -Encoding UTF8 -Value $newContent -NoNewline
                }
            }
        }
    } catch { }
} catch { } finally { exit 0 }                                 # never break a turn
