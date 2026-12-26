@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if %ERRORLEVEL%==0 (
  py -3 -m localai
) else (
  python -m localai
)
if errorlevel 1 pause
