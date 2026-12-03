# Rebuild the six-folder skills layout the console build expects from this repo's layout.
#   powershell -NoProfile -ExecutionPolicy Bypass -File console-src\stage-skills.ps1 -RepoRoot . -Out <new folder>
# The repo keeps the AGENTS template in templates/ and the OpenCode plugin in integrations/; build.ps1,
# verify-bundle.ps1 and the C# panel still read them from virtuoso-bridge-setup/, so this script puts
# them back there in a fresh folder. It never writes into the repo and stops if -Out already exists.
param(
    [Parameter(Mandatory = $true)][string]$RepoRoot,
    [Parameter(Mandatory = $true)][string]$Out
)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath $RepoRoot).Path
$dest = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out)
if (Test-Path -LiteralPath $dest) { throw 'Out already exists. Stage into a new folder.' }

$skills = Join-Path $repo 'skills'
$template = Join-Path $repo 'templates\AGENTS.template.md'
$plugin = Join-Path $repo 'integrations\opencode\design-flow\index.ts'
foreach ($p in @($skills, $template, $plugin)) {
    if (-not (Test-Path -LiteralPath $p)) { throw "Missing $p" }
}

$null = New-Item -ItemType Directory -Path $dest
foreach ($dir in (Get-ChildItem -LiteralPath $skills -Directory -Force)) {
    foreach ($file in (Get-ChildItem -LiteralPath $dir.FullName -File -Recurse -Force)) {
        $rel = $file.FullName.Substring($skills.Length + 1)
        if ($rel -match '(^|\\)__pycache__(\\|$)|\.pyc$') { continue }
        $target = Join-Path $dest $rel
        $null = New-Item -ItemType Directory -Path (Split-Path -Parent $target) -Force
        Copy-Item -LiteralPath $file.FullName -Destination $target
    }
}

$setup = Join-Path $dest 'virtuoso-bridge-setup'
Copy-Item -LiteralPath $template -Destination (Join-Path $setup 'AGENTS.template.md')
$pluginDir = Join-Path $setup 'opencode-plugin\design-flow'
$null = New-Item -ItemType Directory -Path $pluginDir -Force
Copy-Item -LiteralPath $plugin -Destination (Join-Path $pluginDir 'index.ts')
Write-Output "Staged console skills: $dest"
