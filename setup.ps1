param([switch]$Models, [switch]$Samples, [switch]$Review, [switch]$SkipBuild)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:UV_CACHE_DIR = Join-Path $PSScriptRoot '.cache\uv'
$env:PIP_CACHE_DIR = Join-Path $PSScriptRoot '.cache\pip312'
$env:PYTHONUTF8 = '1'
$python = Join-Path $PSScriptRoot '.venv-national\Scripts\python.exe'
function Invoke-ScholarPython {
    & $python -X utf8 @args
    if ($LASTEXITCODE -ne 0) { throw "Python step failed. $args" }
}
if (-not (Test-Path -LiteralPath $python)) {
    if ((Get-Command py.exe -ErrorAction SilentlyContinue) -and (py.exe -0p | Select-String '3\.12')) {
        py.exe -3.12 -m venv .venv-national
    } elseif ([System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture -eq 'X64') {
        & .\tools\bootstrap_windows.ps1
    } else {
        throw 'Please create .venv-national with Python 3.12 on this architecture.'
    }
    if (-not (Test-Path -LiteralPath $python)) { throw 'Install Python 3.12 x64 first.' }
}
Invoke-ScholarPython -c "import sys; assert sys.version_info[:2] == (3, 12)"
Invoke-ScholarPython -m ensurepip --upgrade
Invoke-ScholarPython -m pip install --disable-pip-version-check --only-binary=:all: -r requirements.lock.txt
Invoke-ScholarPython -m pip check
& $python -X utf8 tools\install_ocr.py
if ($LASTEXITCODE -ne 0) { Write-Warning 'RapidOCR only. Retry tools/install_ocr.py later for English scans.' }
if (-not $SkipBuild) {
    npm.cmd ci --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw 'npm ci failed.' }
    npm.cmd run build
    if ($LASTEXITCODE -ne 0) { throw 'UI build failed.' }
}
if ($Models) { Invoke-ScholarPython tools\pull_model.py }
if ($Samples) {
    Invoke-ScholarPython tools\national_samples.py --download --scan
    Invoke-ScholarPython tools\benchmark_corpus.py --embed
}
if ($Review) { Invoke-ScholarPython tools\prepare_review.py }
Write-Host 'Ready. Start the private workspace with start.cmd.'
