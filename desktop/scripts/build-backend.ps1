param(
  [string]$Python = "",
  [ValidateSet("mingw64", "msvc")] [string]$Compiler = "mingw64",
  [int]$Jobs = 10,
  [switch]$Standalone
)
$ErrorActionPreference = "Stop"
$Desktop = Split-Path $PSScriptRoot -Parent
if (-not $Python) { $Python = Join-Path $Desktop ".build/python/Scripts/python.exe" }
$Python = (Get-Command $Python -ErrorAction Stop).Source
& node (Join-Path $PSScriptRoot "stage-backend.cjs")
if ($LASTEXITCODE) { throw "Could not stage the backend" }
$Source = Join-Path $Desktop ".build/backend"
$Build = Join-Path $Desktop $(if ($Standalone) { ".build/nuitka" } else { ".build/native-app" })
$Release = Join-Path $Desktop ".release/backend"
New-Item -ItemType Directory -Path $Build -Force | Out-Null
$Toolchain = if ($Compiler -eq "msvc") { "--msvc=latest" } else { "--mingw64" }
Push-Location $Source
try {
  $Common = @($Toolchain, "--assume-yes-for-downloads", "--jobs=$Jobs", "--lto=no", "--output-dir=$Build")
  if ($Standalone) {
    $NuitkaArgs = @(
      "--mode=standalone", "--python-flag=isolated", "--output-filename=struvocivil-backend.exe",
      "--nofollow-import-to=pytest,IPython,jupyter,matplotlib,pandas.tests,scipy.tests,numpy.tests,tkinter",
      "--include-module=sqlalchemy.dialects.sqlite.pysqlite",
      "--include-module=uvicorn.loops.asyncio", "--include-module=uvicorn.lifespan.on",
      "--include-module=uvicorn.protocols.http.h11_impl",
      "--include-data-files=app/core/*.json=app/core/",
      "--include-module=app.services.design.catalog_worker",
      "--include-package-data=ifcopenshell",
      "--include-data-files=app/services/exports/assets/struvocivil-main-light.png=app/services/exports/assets/struvocivil-main-light.png",
      "--include-data-files=app/experimental/cad_review.html=app/experimental/cad_review.html"
    )
    $ExportFontFiles = @(
      "manifest.json",
      "Osifont.ttf",
      "Inter-Regular.ttf",
      "Inter-Medium.ttf",
      "Inter-SemiBold.ttf",
      "Inter-Bold.ttf",
      "JetBrainsMono-Regular.ttf",
      "JetBrainsMono-Medium.ttf",
      "JetBrainsMono-SemiBold.ttf",
      "JetBrainsMono-Bold.ttf",
      "NotoSans-Regular.ttf",
      "NotoSans-Bold.ttf",
      "NotoSansDevanagari-Regular.ttf",
      "NotoSansDevanagari-Bold.ttf",
      "NotoSansTelugu-Regular.ttf",
      "NotoSansTelugu-Bold.ttf",
      "NotoSansTamil-Regular.ttf",
      "NotoSansTamil-Bold.ttf",
      "NotoSansKannada-Regular.ttf",
      "NotoSansKannada-Bold.ttf",
      "NotoSansMalayalam-Regular.ttf",
      "NotoSansMalayalam-Bold.ttf",
      "NotoSansGujarati-Regular.ttf",
      "NotoSansGujarati-Bold.ttf",
      "NotoSansBengali-Regular.ttf",
      "NotoSansBengali-Bold.ttf",
      "NotoSansGurmukhi-Regular.ttf",
      "NotoSansGurmukhi-Bold.ttf"
    )
    foreach ($FontFile in $ExportFontFiles) {
      $RelFontPath = "app/services/exports/assets/fonts/$FontFile"
      if (Test-Path -LiteralPath (Join-Path $Source $RelFontPath)) {
        $NuitkaArgs += "--include-data-files=$RelFontPath=$RelFontPath"
      }
    }
    $NuitkaArgs += "desktop_api.py"
    & $Python -I -m nuitka @Common @NuitkaArgs
  } else {
    if ($Compiler -eq "mingw64" -and -not $env:CFLAGS) { $env:CFLAGS = "-O0" }
    & $Python -I -m nuitka @Common "--mode=package" "--nofollow-imports" "--no-pyi-file" app
  }
  if ($LASTEXITCODE) { throw "Nuitka build failed ($LASTEXITCODE)" }
} finally { Pop-Location }
if ($Standalone) {
  $Dist = Join-Path $Build "desktop_api.dist"
  $SourceFiles = Get-ChildItem -LiteralPath $Dist -Recurse -File | Where-Object { $_.Extension -in ".py", ".pyc", ".pyo" }
  if ($SourceFiles) { throw "Python source or bytecode found in standalone distribution: $($SourceFiles.Name -join ', ')" }
} else {
  & node (Join-Path $PSScriptRoot "stage-portable-backend.cjs") $Python
  if ($LASTEXITCODE) { throw "Could not assemble the portable backend" }
  $Dist = Join-Path $Desktop ".build/portable-backend"
}
if (-not (Test-Path -LiteralPath (Join-Path $Dist "struvocivil-backend.exe"))) { throw "Nuitka executable is missing" }
if (Test-Path -LiteralPath $Release) {
  if ((Resolve-Path -LiteralPath $Release).Path -ne $Release) { throw "Unexpected release path" }
  Remove-Item -LiteralPath $Release -Recurse -Force
}
New-Item -ItemType Directory -Path (Split-Path $Release -Parent) -Force | Out-Null
Copy-Item -LiteralPath $Dist -Destination $Release -Recurse
