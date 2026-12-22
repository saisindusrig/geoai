@echo off
setlocal
cd /d "%~dp0backend" || exit /b 1
echo Checking Google Geocoding directly with the saved server configuration...
set "DATABASE_URL=sqlite://"
".venv\Scripts\python.exe" -B -m scripts.check_google_geocoding 2>nul
if errorlevel 1 echo Google lookup failed. Report only the diagnostic code above.
pause
