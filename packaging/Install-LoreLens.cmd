@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-LoreLens.ps1" %*
set "LORELENS_EXIT=%ERRORLEVEL%"
pause
exit /b %LORELENS_EXIT%
