@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0"
rem Never stop an interactive batch update inside Git's less/more pager.
set "GIT_PAGER=cat"
set "PAGER=cat"
if /i "%~1"=="--help" goto help
if not "%~2"=="" goto help
set "STRUVOCIVIL_COMMIT_MESSAGE=Update StruvoCivil website"
if not "%~1"=="" set "STRUVOCIVIL_COMMIT_MESSAGE=%~1"
where git >nul 2>&1
if errorlevel 1 goto failed
where powershell.exe >nul 2>&1
if errorlevel 1 (
  echo powershell.exe is required for the pre-commit security scan.
  goto failed
)
git --no-pager rev-parse --show-toplevel >nul 2>&1
if errorlevel 1 goto failed
git --no-pager symbolic-ref --quiet --short HEAD
if errorlevel 1 (
  echo Switch to a branch before updating GitHub.
  goto failed
)
git --no-pager remote get-url origin >nul 2>&1
if errorlevel 1 goto failed
if /i "%~1"=="--preview" goto previewOnly
if /i "%~1"=="--security-check" goto securityCheckOnly

set "STRUVOCIVIL_INDEX_LOCK="
for /f "delims=" %%L in ('git --no-pager rev-parse --git-path index.lock') do set "STRUVOCIVIL_INDEX_LOCK=%%L"
if defined STRUVOCIVIL_INDEX_LOCK if exist "%STRUVOCIVIL_INDEX_LOCK%" (
  echo Git's index is locked by another operation or an interrupted Git command.
  echo Close other Git operations before retrying. Lock: %STRUVOCIVIL_INDEX_LOCK%
  goto failed
)
rem Allow removal of previously tracked caches; block cache content being published.
git --no-pager diff --cached --quiet --diff-filter=ACMRTUXB -- "frontend/.next*" ".cache/**"
if errorlevel 2 goto failed
if errorlevel 1 (
  echo Generated cache additions or modifications are staged. Unstage those files before continuing.
  goto failed
)
git --no-pager config user.name >nul 2>&1
if errorlevel 1 (
  echo Git author name is missing. Configure git config user.name before publishing.
  goto failed
)
git --no-pager config user.email >nul 2>&1
if errorlevel 1 (
  echo Git author email is missing. Configure git config user.email before publishing.
  goto failed
)
set "STRUVOCIVIL_CONFLICTS="
for /f "delims=" %%F in ('git --no-pager diff --name-only --diff-filter^=U') do set "STRUVOCIVIL_CONFLICTS=1"
if defined STRUVOCIVIL_CONFLICTS (
  echo Resolve the existing merge conflicts before publishing.
  goto failed
)
echo Checking the current remote state...
git --no-pager fetch origin
if errorlevel 1 goto failed
set "STRUVOCIVIL_BRANCH="
for /f "delims=" %%B in ('git --no-pager symbolic-ref --quiet --short HEAD') do set "STRUVOCIVIL_BRANCH=%%B"
git --no-pager show-ref --verify --quiet "refs/remotes/origin/%STRUVOCIVIL_BRANCH%"
if errorlevel 1 goto publish
git --no-pager merge-base --is-ancestor "origin/%STRUVOCIVIL_BRANCH%" HEAD
if errorlevel 1 (
  echo The remote branch contains commits missing locally.
  echo Merge or rebase those changes before running this updater again.
  goto failed
)

:publish
echo Staging website changes. Large projects may take a moment...
rem .gitignore excludes generated files; explicit exclusions trigger ignored-path errors.
git -c core.safecrlf=false --no-pager add -A
if errorlevel 1 goto failed
rem Check again after staging in case tracked cache content was modified.
git --no-pager diff --cached --quiet --diff-filter=ACMRTUXB -- "frontend/.next*" ".cache/**"
if errorlevel 2 goto failed
if errorlevel 1 (
  echo Generated cache content is staged. Unstage it before publishing.
  goto failed
)
echo Running security scan on staged changes...
powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0scripts\git-security-check.ps1" -Mode staged
if errorlevel 1 goto failed
git --no-pager diff --cached --quiet
if errorlevel 2 goto failed
if not errorlevel 1 goto push
echo Committing website changes...
git --no-pager commit --quiet -m "%STRUVOCIVIL_COMMIT_MESSAGE%"
if errorlevel 1 goto failed

:push
echo Pushing code to GitHub...
git --no-pager push --progress -u origin HEAD
if errorlevel 1 goto failed
echo.
echo GitHub update complete.
echo Branch: %STRUVOCIVIL_BRANCH%
pause
exit /b 0

:securityCheckOnly
echo Running read-only security scan on working tree changes...
powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0scripts\git-security-check.ps1" -Mode working
exit /b %errorlevel%

:previewOnly
echo Local project changes:
git --no-pager diff HEAD --stat --stat-count=12 -- . ":(exclude)frontend/.next*" ":(exclude).cache/**"
if errorlevel 1 goto failed
echo New files and folders:
git --no-pager ls-files --others --exclude-standard --directory -- . ":(exclude)frontend/.next*" ":(exclude).cache/**"
if errorlevel 1 goto failed
echo.
echo Already staged changes:
git --no-pager diff --cached --stat --stat-count=8
exit /b %errorlevel%

:help
echo Usage: github-update.bat ["commit message" ^| --preview ^| --security-check ^| --help]
echo --preview shows local changes without fetching, staging, committing or pushing.
echo --security-check scans working changes for secrets and sensitive files without pushing.
echo Double-click to stage project changes, run security checks, commit, and push the current branch.
echo No confirmation is required. Requires GitHub authentication.
echo Blocks .env, private keys, credentials JSON, local DB/WAL/SHM files, logs, and API key patterns.
echo Generated Next.js caches are excluded; staged cache deletions are allowed.
echo No force push is used.
exit /b 0

:failed
echo.
echo GitHub update failed. Check the error above.
echo If the remote has newer commits, reconcile them before running this again.
pause
exit /b 1
