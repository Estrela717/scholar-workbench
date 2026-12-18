@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" -Offline -Math -Rerank
if errorlevel 1 goto failed
call "%~dp0start.cmd"
exit /b
:failed
echo Offline setup did not finish. Please check the message above.
pause
exit /b 1
