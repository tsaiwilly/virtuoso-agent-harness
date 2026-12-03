param(
    [Parameter(Mandatory = $true)][string]$Candidate,
    [Parameter(Mandatory = $true)][string]$ReleaseSkills,
    [string]$PatternsFile
)

$ErrorActionPreference = 'Stop'
$exe = (Resolve-Path -LiteralPath $Candidate).Path
$release = (Resolve-Path -LiteralPath $ReleaseSkills).Path
$scratch = Join-Path ([IO.Path]::GetTempPath()) ("opencode\console-bundle-test-" + [guid]::NewGuid().ToString('N'))
. (Join-Path $PSScriptRoot 'bundle-privacy.ps1') -PatternsFile $PatternsFile
$asm = [Reflection.Assembly]::LoadFile($exe)
$method = $asm.GetType('VirtuosoBridgeTool.MainForm', $true).GetMethod('InstallSkillBundle', [Reflection.BindingFlags]'NonPublic,Static')
if ($null -eq $method) { throw 'Missing installer entry point' }
$manifestName = 'OpenCodeSkillManifest.tsv'
$manifest = @{}
$ids = @()
$reader = [IO.StreamReader]::new($asm.GetManifestResourceStream($manifestName))
try {
    while ($null -ne ($line = $reader.ReadLine())) {
        $fields = $line -csplit "`t", 2
        if ($fields.Count -ne 2 -or $fields[0] -cnotmatch '^[A-F0-9]{64}$' -or $manifest.ContainsKey($fields[1])) { throw 'Invalid resource manifest' }
        $manifest.Add($fields[1], $fields[0])
        $id = $fields[1].Split('/')[0]
        if ($id -cnotin $ids) { $ids += $id }
    }
} finally { $reader.Dispose() }
if ($ids.Count -ne 6) { throw 'Expected six manifest folders' }
if (@(Compare-Object $ids @(Get-ChildItem -LiteralPath $release -Directory -Force | ForEach-Object Name) -CaseSensitive).Count) {
    throw 'Source folder inventory does not match manifest'
}

function Install-Bundle([string]$Root) {
    $argv = New-Object 'object[]' 1
    $argv[0] = $Root
    $method.Invoke($null, $argv)
}

function Paths-In([string]$Root) {
    Get-ChildItem -LiteralPath $Root -File -Recurse -Force |
        ForEach-Object { $_.FullName.Substring($Root.Length + 1).Replace('\', '/') } |
        Where-Object { $_ -notmatch '(^|/)__pycache__(/|$)|\.pyc$' }
}

$fresh = Join-Path $scratch 'clean\skills'
$upgrade = Join-Path $scratch 'upgrade\skills'
$blocked = Join-Path $scratch 'blocked\skills'
if ($null -ne (Install-Bundle $fresh)) { throw 'Fresh install unexpectedly produced a backup' }
$delta = @(Compare-Object $ids @(Get-ChildItem -LiteralPath $fresh -Directory -Force | ForEach-Object Name))
if ($delta.Count) { throw 'Clean install folder list mismatch' }
$all = @($manifestName)
foreach ($id in $ids) {
    $before = Join-Path $release $id
    $after = Join-Path $fresh $id
    $expected = @(Paths-In $before)
    $delta = @(Compare-Object $expected @(Paths-In $after) -CaseSensitive)
    if ($delta.Count) { throw "File list mismatch for $id" }
    foreach ($rel in $expected) {
        $key = "$id/$rel"
        $all += "OpenCodeSkill/$key"
        $src = Join-Path $before $rel
        $dst = Join-Path $after $rel
        $actual = (Get-FileHash -LiteralPath $dst).Hash
        if ($actual -cne $manifest[$key] -or (Get-FileHash -LiteralPath $src).Hash -cne $actual) {
            throw "SHA-256 mismatch between source, manifest and install: $key"
        }
        Assert-PortableBundleText ([IO.File]::ReadAllText($dst)) $key
    }
    Write-Output "CLEAN_OK $id ($($expected.Count) files)"
    $null = New-Item -ItemType Directory -Path (Join-Path $upgrade $id) -Force
    [IO.File]::WriteAllText((Join-Path $upgrade "$id\legacy.txt"), $id)
}
$delta = @(Compare-Object $all ($asm.GetManifestResourceNames()) -CaseSensitive)
if ($delta.Count) { throw 'EXE resource inventory mismatch' }
$bytes = [IO.File]::ReadAllBytes($exe)
Assert-PortableBundleText ([Text.Encoding]::UTF8.GetString($bytes)) 'candidate EXE / UTF-8'
Assert-PortableBundleText ([Text.Encoding]::Unicode.GetString($bytes)) 'candidate EXE / UTF-16'
Assert-PortableBundleText ([Text.Encoding]::Unicode.GetString($bytes, 1, $bytes.Length - 1)) 'candidate EXE / UTF-16 offset'
Write-Output "PORTABLE_OK $($manifest.Count) payload files, all source/manifest/extracted hashes identical"

$null = New-Item -ItemType Directory -Path (Join-Path $upgrade 'unrelated')
[IO.File]::WriteAllText((Join-Path $upgrade 'unrelated\keep.txt'), 'unchanged')
$backup = Install-Bundle $upgrade
if (-not $backup -or (Split-Path -Parent $backup) -ne (Join-Path $scratch 'upgrade\.skill-backups')) {
    throw 'Upgrade did not create an external backup'
}
foreach ($id in $ids) {
    if ([IO.File]::ReadAllText((Join-Path $backup "$id\legacy.txt")) -ne $id -or (Test-Path -LiteralPath (Join-Path $upgrade "$id\legacy.txt"))) {
        throw "Upgrade backup/replace failed: $id"
    }
}
foreach ($rel in (Paths-In $fresh)) {
    if ((Get-FileHash -LiteralPath (Join-Path $fresh $rel)).Hash -ne (Get-FileHash -LiteralPath (Join-Path $upgrade $rel)).Hash) {
        throw "Upgrade differs from clean install: $rel"
    }
}
if ([IO.File]::ReadAllText((Join-Path $upgrade 'unrelated\keep.txt')) -ne 'unchanged') { throw 'Unrelated folder changed' }
Write-Output 'UPGRADE_OK all six backups, clean hashes, unrelated folder unchanged'

$null = New-Item -ItemType Directory -Path (Join-Path $blocked $ids[0]) -Force
[IO.File]::WriteAllText((Join-Path $blocked "$($ids[0])\legacy.txt"), 'preserve')
[IO.File]::WriteAllText((Join-Path $blocked 'vnc-connect'), 'blocking file')
try {
    $null = Install-Bundle $blocked
    throw 'Conflicting file unexpectedly accepted'
} catch {
    if ($_.Exception.InnerException -isnot [IO.IOException]) { throw }
}
if ([IO.File]::ReadAllText((Join-Path $blocked "$($ids[0])\legacy.txt")) -ne 'preserve' -or
    [IO.File]::ReadAllText((Join-Path $blocked 'vnc-connect')) -ne 'blocking file' -or
    (Test-Path -LiteralPath (Join-Path $scratch 'blocked\.skill-backups'))) { throw 'Conflict caused changes' }
Write-Output 'CONFLICT_OK no existing files moved or replaced'

& (Join-Path $PSScriptRoot 'verify-safety.ps1') -Candidate $exe

& python -B (Join-Path $fresh 'analog-design-methodology\scripts\skill_mcp_server.py') --selftest
$rc = $LASTEXITCODE
Write-Output "EXIT packaged MCP --selftest: $rc"
if ($rc -ne 0) { exit $rc }
$scripts = @(Paths-In $fresh | Where-Object { $_ -match '\.py$' })
& python -B -c "import ast,pathlib,sys; root=pathlib.Path(sys.argv[1]); [ast.parse((root/p).read_text(encoding='utf-8-sig'), filename=p) for p in sys.argv[2:]]; print('PYTHON_SYNTAX_OK',len(sys.argv)-2)" $fresh @scripts
$rc = $LASTEXITCODE
if ($rc -ne 0) { exit $rc }

$info = [Diagnostics.ProcessStartInfo]::new($exe)
$info.WorkingDirectory = Split-Path -Parent $exe
$info.UseShellExecute = $false
$gui = [Diagnostics.Process]::Start($info)
try {
    $idle = $gui.WaitForInputIdle(10000)
    $watch = [Diagnostics.Stopwatch]::StartNew()
    do {
        $gui.Refresh()
        if ($gui.HasExited -or $gui.MainWindowHandle -ne [IntPtr]::Zero) { break }
        Start-Sleep -Milliseconds 150
    } while ($watch.ElapsedMilliseconds -lt 5000)
    if (-not $idle -or $gui.HasExited -or $gui.MainWindowHandle -eq [IntPtr]::Zero) { throw 'Standalone GUI window not observed' }
    Write-Output "GUI_LAUNCH_OK $($gui.MainWindowTitle)"
    if (-not $gui.CloseMainWindow() -or -not $gui.WaitForExit(5000)) { throw 'Test GUI did not close normally' }
    Write-Output "EXIT standalone console: $($gui.ExitCode)"
    if ($gui.ExitCode -ne 0) { exit $gui.ExitCode }
} finally {
    if (-not $gui.HasExited) { $gui.Kill() }
    $gui.Dispose()
}
Write-Output "VERIFIED_SHA256 $((Get-FileHash -LiteralPath $exe).Hash)"
