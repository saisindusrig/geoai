@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0"
if /i "%~1"=="--help" goto help
if not "%~1"=="" if /i not "%~1"=="--check-runtime" if /i not "%~1"=="--check-config" goto help
rem Use PowerShell 7 already installed on this PC; no installation or policy bypass.
set "STRUVOCIVIL_PWSH="
if exist "%ProgramFiles%\PowerShell\7\pwsh.exe" set "STRUVOCIVIL_PWSH=%ProgramFiles%\PowerShell\7\pwsh.exe"
if not defined STRUVOCIVIL_PWSH if exist "%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\native\powershell\pwsh.exe" set "STRUVOCIVIL_PWSH=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\native\powershell\pwsh.exe"
if not defined STRUVOCIVIL_PWSH (
  for /f "delims=" %%P in ('where pwsh.exe 2^>nul') do if not defined STRUVOCIVIL_PWSH set "STRUVOCIVIL_PWSH=%%P"
)
if not defined STRUVOCIVIL_PWSH (
  echo PowerShell 7 is missing. No fallback or installation was attempted.
  if "%~1"=="" pause
  exit /b 1
)
if /i "%~1"=="--check-runtime" goto check
if /i "%~1"=="--check-config" goto check
if not exist "%~dp0backend\.venv\Scripts\python.exe" (
  echo Backend virtual environment Python is missing: backend\.venv\Scripts\python.exe
  goto failed
)
echo StruvoCivil: http://127.0.0.1:3047/
echo Disposable local PostgreSQL data only. Firebase and paid AI remain disabled.
"%~dp0backend\.venv\Scripts\python.exe" -I -S -B "%~dp0scripts\local_postgres_trial.py" ensure
if errorlevel 1 goto failed
"%STRUVOCIVIL_PWSH%" -NoProfile -File "%~dp0scripts\start-synthetic-local.ps1" -Postgres -Namespace synthetic_20261027b0000001 -OpenBrowser
if errorlevel 1 goto failed
exit /b 0
:check
"%STRUVOCIVIL_PWSH%" -NoProfile -File "%~dp0scripts\start-synthetic-local.ps1" -Postgres -Namespace synthetic_20261027b0000001 -CheckOnly
exit /b %errorlevel%
:help
echo Usage: run-website.bat [--check-config^|--check-runtime^|--help]
echo Website and browser API traffic: http://127.0.0.1:3047/
echo Starts the original frontend and its internal loopback API with disposable stores.
echo Uses only the verified local PostgreSQL/PostGIS trial database on port 5547.
echo The backend port is internal; there is no second website to open.
echo Existing verified instances are reused. Unknown occupied ports are rejected.
echo Keep the launcher window open. Ctrl+C stops only services started by it.
exit /b 0
:failed
echo.
echo Startup failed. The error is shown above.
echo Logs: .local-development\synthetic_20261027b0000001\backend.err.log and frontend.err.log
pause
exit /b 1
