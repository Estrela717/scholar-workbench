param(
    [switch]$Models, [switch]$Samples, [switch]$Demo, [switch]$Review,
    [switch]$Rerank, [switch]$Math, [switch]$Mirror, [switch]$Full,
    [switch]$SkipBuild, [switch]$Offline
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if ($Full) {
    $Models = $true
    $Rerank = $true
    $Math = $true
    $Review = $true
    $Samples = $true
}
if ($Demo) { $Models = $true }
if ($Offline) {
    if ($Models -or $Samples -or $Review) {
        throw 'Offline mode never downloads models, PDFs, or review materials. Use only -Offline -Math -Rerank with the local runtime kit.'
    }
    foreach ($item in 'dist\index.html','runtime\offline\wheels','runtime\tessdata\eng.traineddata') {
        if (-not (Test-Path -LiteralPath $item)) { throw "Missing local offline kit file. $item" }
    }
    $SkipBuild = $true
    $manifest = Join-Path $PSScriptRoot 'runtime\offline\manifest.json'
    if (-not (Test-Path -LiteralPath $manifest)) { throw 'Offline kit manifest missing.' }
    $entries = Get-Content -LiteralPath $manifest -Encoding UTF8 -Raw | ConvertFrom-Json
    Write-Host 'Checking local files ...'
    foreach ($entry in $entries) {
        $path = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot $entry.file))
        if (-not $path.StartsWith(($PSScriptRoot + '\'), [System.StringComparison]::OrdinalIgnoreCase)) {
            throw 'Invalid path in local manifest.'
        }
        if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $entry.sha256) {
            throw "Local file changed. Extract the original kit into a fresh folder. $($entry.file)"
        }
    }
}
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
        if ($Offline -and -not (Test-Path -LiteralPath '.cache\python312.tar.gz')) { throw 'Missing local Python archive.' }
        & .\tools\bootstrap_windows.ps1
    } else {
        throw 'Please create .venv-national with Python 3.12 on this architecture.'
    }
    if (-not (Test-Path -LiteralPath $python)) { throw 'Install Python 3.12 x64 first.' }
}
Invoke-ScholarPython -c "import sys; assert sys.version_info[:2] == (3, 12)"
Invoke-ScholarPython -m ensurepip --upgrade
$deps = if ($Math -or $Rerank) { 'requirements-rerank.txt' } else { 'requirements.lock.txt' }
if ($Offline) {
    Invoke-ScholarPython -m pip install --no-index --no-cache-dir --disable-pip-version-check --only-binary=:all: --find-links runtime\offline\wheels -r $deps
} else {
    Invoke-ScholarPython -m pip install --disable-pip-version-check --only-binary=:all: -r $deps
}
Invoke-ScholarPython -m pip check
$sourceOptions = @()
if ($Offline) { $sourceOptions = @('--offline') }
elseif ($Mirror) { $sourceOptions = @('--mirror') }
if ($Offline) {
    Invoke-ScholarPython -c "from app.scan import enabled; assert enabled(), 'English OCR data integrity check failed'"
} else {
    & $python -X utf8 tools\install_ocr.py
}
if ($LASTEXITCODE -ne 0) { Write-Warning 'RapidOCR only. Retry tools/install_ocr.py later for English scans.' }
if ($Math) { Invoke-ScholarPython tools\install_math_ocr.py @sourceOptions }
if ($Rerank) { Invoke-ScholarPython tools\install_reranker.py @sourceOptions }
if (-not $SkipBuild) {
    npm.cmd ci --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw 'npm ci failed.' }
    npm.cmd run build
    if ($LASTEXITCODE -ne 0) { throw 'UI build failed.' }
}
if (-not (Test-Path -LiteralPath 'dist\index.html')) { throw 'Missing frontend. Run npm ci and npm run build.' }
if ($Models) { Invoke-ScholarPython tools\pull_model.py }
if ($Samples) {
    Invoke-ScholarPython tools\national_samples.py --download --scan
    Invoke-ScholarPython tools\benchmark_corpus.py --embed
} elseif ($Demo) {
    $keys = @('1706.03762v7','1706.03762v1','1810.04805v2','gpt-1','gpt-2','2005.14165v4')
    Invoke-ScholarPython tools\national_samples.py --download --only @keys
    Invoke-ScholarPython tools\benchmark_corpus.py --embed --only @keys
}
if ($Samples -or $Demo) {
    Invoke-ScholarPython tools\verify_ai4s.py --download
    Invoke-ScholarPython tools\import_folder.py .cache\ai4s\pdf --library data-national
}
if ($Review) { Invoke-ScholarPython tools\prepare_review.py }
if ($Offline) { Invoke-ScholarPython tools\restore_seed.py }
Write-Host 'Ready. Start the private workspace with start.cmd.'
