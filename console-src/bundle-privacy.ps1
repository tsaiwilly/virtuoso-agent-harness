param([string]$PatternsFile)
$BundlePrivatePatterns = '(?i)\b(?:10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])|192\.168)(?:\.\d{1,3}){2}\b|[A-Z]:[\\/]+Users[\\/]+|-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----|\busername \(e\.g\., (?!eda_user\))'
$BundleExtraPatterns = @()
if ($PatternsFile) {
    $BundleExtraPatterns = @([IO.File]::ReadAllLines((Resolve-Path -LiteralPath $PatternsFile).Path, [Text.Encoding]::UTF8) |
        ForEach-Object { $_.Trim() } | Where-Object { $_ -and -not $_.StartsWith('#') } |
        ForEach-Object { [regex]::new($_, 'IgnoreCase') })
}
function Assert-PortableBundleText([string]$Text, [string]$Label) {
    if ($Text -match $BundlePrivatePatterns) { throw "Non-portable value in $Label" }
    foreach ($rx in $BundleExtraPatterns) {
        if ($rx.IsMatch($Text)) { throw "Private pattern in $Label" }
    }
}
