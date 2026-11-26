param([switch]$Build)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if ($Build) {
    & "$PSScriptRoot\backend\.venv\Scripts\python.exe" "$PSScriptRoot\scripts\run_fresh_preview.py" --build
} else {
    & "$PSScriptRoot\backend\.venv\Scripts\python.exe" "$PSScriptRoot\scripts\run_fresh_preview.py"
}
exit $LASTEXITCODE
