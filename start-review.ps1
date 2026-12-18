param([switch]$NoBrowser, [string]$ReviewHost = '', [int]$Port = 8776)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$arguments = @('-X','utf8','tools\serve.py','--review','--port',"$Port")
if ($ReviewHost) { $arguments += @('--review-host',$ReviewHost) }
if (-not $NoBrowser) { $arguments += '--open' }
& .\.venv-national\Scripts\python.exe @arguments
exit $LASTEXITCODE
