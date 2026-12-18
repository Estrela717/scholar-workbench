param([switch]$Temporary, [string]$ReviewHost = '')
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if ($Temporary -and $ReviewHost) { throw 'Choose a single review mode.' }
if ($Temporary) {
    & .\.venv-national\Scripts\python.exe -X utf8 tools\temporary_review.py --publish-temporarily
    exit $LASTEXITCODE
}
if ($ReviewHost) {
    & .\start-review.ps1 -ReviewHost $ReviewHost -NoBrowser
    exit $LASTEXITCODE
}
Write-Host 'No public service started. For a loopback preview run start-review.cmd.'
Write-Host 'For a fixed HTTPS reverse proxy use start-online.ps1 -ReviewHost your.hostname'
Write-Host 'For a temporary test only use start-online.ps1 -Temporary. See docs/online-review.md.'
