param([switch]$NoBrowser, [int]$Port = 8775)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonPath = Join-Path $PSScriptRoot '.venv-national\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Run setup.ps1 first.' }
$arguments = @('-X','utf8','tools\serve.py','--port',"$Port")
if (-not $NoBrowser) { $arguments += '--open' }
& $pythonPath @arguments
exit $LASTEXITCODE
