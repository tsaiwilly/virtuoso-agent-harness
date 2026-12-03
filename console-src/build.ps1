param(
    [Parameter(Mandatory = $true)][string]$SkillsRoot,
    [Parameter(Mandatory = $true)][string]$OutputPath,
    [string]$PatternsFile
)

$ErrorActionPreference = 'Stop'
$skills = (Resolve-Path -LiteralPath $SkillsRoot).Path
$out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputPath)
if (Test-Path -LiteralPath $out) { throw 'Output already exists. Build to a new candidate path; publish separately.' }
if (-not (Test-Path -LiteralPath (Split-Path -Parent $out) -PathType Container)) { throw 'Create the candidate output directory first.' }
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$stage = Join-Path ([IO.Path]::GetTempPath()) ('opencode\vb-build-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $stage -Force
$utf8 = New-Object System.Text.UTF8Encoding($false, $true)
. (Join-Path $PSScriptRoot 'bundle-privacy.ps1') -PatternsFile $PatternsFile
$roots = [ordered]@{
    'analog-design-methodology' = @('SKILL.md')
    'serdes-circuit-anatomy' = @('SKILL.md')
    'virtuoso-design-sim' = @('SKILL.md')
    'virtuoso-control' = @('SKILL.md')
    'virtuoso-bridge-setup' = @('SKILL.md', 'AGENTS.template.md',
        'opencode-plugin/design-flow/index.ts')
    'vnc-connect' = @('setup_ssh.py', 'setup_vnc.py', 'start_virtuoso.csh')
}
$extensible = @('analog-design-methodology', 'serdes-circuit-anatomy', 'virtuoso-design-sim')

try {
    if (-not (Test-Path -LiteralPath $csc -PathType Leaf)) { throw 'csc.exe not found' }
    $actualIds = @(Get-ChildItem -LiteralPath $skills -Directory -Force | ForEach-Object Name)
    if (@(Compare-Object @($roots.Keys) $actualIds -CaseSensitive).Count) { throw 'Expected exactly the six release folders' }
    if (Get-ChildItem -LiteralPath $skills -File -Force) { throw 'Unexpected loose file in SkillsRoot' }
    $manifestRows = [Collections.Generic.List[string]]::new()
    $resources = foreach ($id in $roots.Keys) {
        $dir = Join-Path $skills $id
        foreach ($rel in $roots[$id]) {
            if (-not (Test-Path -LiteralPath (Join-Path $dir $rel) -PathType Leaf)) { throw "Missing required $id/$rel" }
        }
        foreach ($file in (Get-ChildItem -LiteralPath $dir -File -Recurse -Force | Sort-Object FullName)) {
            $rel = $file.FullName.Substring($dir.Length + 1).Replace('\', '/')
            if ($rel -match '(^|/)__pycache__(/|$)|\.pyc$') { continue }
            if ($rel -cnotin $roots[$id] -and -not ($id -in $extensible -and
                $rel -cmatch '^(references|scripts|templates)/([A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.(md|py|json)$')) {
                throw "Unexpected payload file: $id/$rel"
            }
            if ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Linked payload file: $id/$rel" }
            $text = [IO.File]::ReadAllText($file.FullName, $utf8)
            Assert-PortableBundleText $text "$id/$rel"
            $asset = Join-Path $stage "$id/$rel"
            $null = New-Item -ItemType Directory -Path (Split-Path -Parent $asset) -Force
            [IO.File]::Copy($file.FullName, $asset)
            $hash = (Get-FileHash -LiteralPath $asset -Algorithm SHA256).Hash
            $manifestRows.Add("$hash`t$id/$rel")
            "/resource:$asset,OpenCodeSkill/$id/$rel"
        }
    }
    $manifest = Join-Path $stage 'manifest.tsv'
    [IO.File]::WriteAllLines($manifest, $manifestRows, $utf8)
    $exe = Join-Path $stage 'candidate.exe'
    $panel = Join-Path $PSScriptRoot 'VirtuosoBridgePanel.cs'
    $dpi = Join-Path $PSScriptRoot 'DpiScale.cs'
    Assert-PortableBundleText ([IO.File]::ReadAllText($panel, $utf8)) 'console source'
    & $csc /nologo /target:winexe /optimize+ /utf8output /codepage:65001 `
        "/out:$exe" /r:System.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll `
        /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll `
        "/resource:$manifest,OpenCodeSkillManifest.tsv" @resources $dpi $panel
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'Console compilation failed' }
    [IO.File]::Copy($exe, $out, $false)
    Write-Output "BUILD_OK $out ($((Get-Item -LiteralPath $out).Length) bytes; $($manifestRows.Count) payload files)"
}
finally {
    if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse }
}
