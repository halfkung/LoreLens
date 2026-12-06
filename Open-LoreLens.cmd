@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1"
set "LORELENS_EXIT=%ERRORLEVEL%"
if not "%LORELENS_EXIT%"=="0" pause
exit /b %LORELENS_EXIT%
