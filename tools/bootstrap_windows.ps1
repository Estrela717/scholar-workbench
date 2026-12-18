# Windows x64 fallback for systems where uv cannot rename a downloaded interpreter.
# No execution until the archive hash matches Astral's published SHA256SUMS.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root
$destination = Join-Path $root 'runtime\py312'
$archive = Join-Path $root '.cache\python312.tar.gz'
$checksum = '24168aff2e7d93784c6a436124c4ebb79b076a4e289bde4902c08333507b71d0'
$sourceUrl = 'https://releases.astral.sh/github/python-build-standalone/releases/download/20260510/cpython-3.12.13%2B20260510-x86_64-pc-windows-msvc-install_only_stripped.tar.gz'
New-Item -ItemType Directory -Force -Path (Join-Path $root '.cache') | Out-Null
if (-not (Test-Path -LiteralPath $archive)) {
    curl.exe -L --fail --retry 2 --max-time 400 --proto '=https' $sourceUrl -o $archive
    if ($LASTEXITCODE -ne 0) { throw 'Could not download the Python runtime.' }
}
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $checksum) { throw 'Python runtime checksum mismatch.' }
if (-not (Test-Path -LiteralPath "$destination\python\python.exe")) {
    New-Item -ItemType Directory -Force -Path $destination | Out-Null
    tar.exe -xf $archive -C $destination
    if ($LASTEXITCODE -ne 0) { throw 'Cannot extract the Python 3.12 archive.' }
}
if (-not (Test-Path -LiteralPath '.venv-national\Scripts\python.exe')) {
    & "$destination\python\python.exe" -m venv .venv-national
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the national environment.' }
}
& .\.venv-national\Scripts\python.exe -V
