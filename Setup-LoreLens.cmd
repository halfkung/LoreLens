@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" -Interactive
set "LORELENS_EXIT=%ERRORLEVEL%"
pause
exit /b %LORELENS_EXIT%
