@echo off
setlocal
cd /d "%~dp0"
set "STRUVO_PWSH=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\native\powershell\pwsh.exe"
if exist "%STRUVO_PWSH%" goto start
set "STRUVO_PWSH=pwsh.exe"
where pwsh.exe >nul 2>nul
if errorlevel 1 (
  echo PowerShell 7 is required. Install it or run start-copilot-review.ps1 in PowerShell 7.
  pause
  exit /b 1
)
:start
echo Open http://127.0.0.1:3001
echo Uses the existing local development launcher.
echo Keep the server window open while using the website.
"%STRUVO_PWSH%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-copilot-review.ps1"
if errorlevel 1 pause
