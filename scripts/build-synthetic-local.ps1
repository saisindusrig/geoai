#requires -Version 7.0
# Original application, disposable build output, existing admitted runtime.
$ErrorActionPreference='Stop'
$repo=Split-Path $PSScriptRoot
$root=Join-Path $repo '.local-development/synthetic_20261027b0000001'
$node=Join-Path $repo '.local-tooling/node-24.22.1-validation/runtime/node-v24.22.1-win-x64/node.exe'
if((Get-FileHash -LiteralPath $node -Algorithm SHA256).Hash -ne 'D702DAA815EABBFF763C7D3808E235CF031CF2CA70211B56847BC72F51E240E5'){throw 'Node identity mismatch'}
if(-not(Test-Path -LiteralPath (Join-Path $root 'source-before.json'))){throw 'Disposable namespace backup marker missing'}
# Check the legitimate current public catalogue; never manufacture an input.
if((Get-FileHash -LiteralPath (Join-Path $repo 'backend/app/core/asset-types.json')).Hash -ne (Get-FileHash -LiteralPath (Join-Path $repo 'frontend/lib/asset-types.generated.json')).Hash){throw 'Canonical catalogue differs; run separately reviewed catalogue generation before building'}
if(-not(Test-Path -LiteralPath (Join-Path $repo 'frontend/public/cesium/Cesium.js'))){throw 'Existing Cesium resources missing; no download attempted'}
$info=[Diagnostics.ProcessStartInfo]::new($node)
$info.UseShellExecute=$false;$info.CreateNoWindow=$true;$info.WorkingDirectory=Join-Path $repo 'frontend';$info.Environment.Clear()
foreach($key in @('SystemRoot','WINDIR','COMSPEC','PATHEXT')){$info.Environment[$key]=[Environment]::GetEnvironmentVariable($key)}
$values=@{LOCAL_SYNTHETIC_DATA_ROOT=$root;STRUVOCIVIL_LOCAL_PRODUCTION_BUILD='true';NEXT_TELEMETRY_DISABLED='1';NEXT_PUBLIC_FIREBASE_AUTH_ENABLED='false';NEXT_PUBLIC_AUTH_REQUIRE_JWT='true';GEOAI_LOCAL_REVIEW='true';GEOAI_LOCAL_API_PORT='8047';TEMP="$root/temp";TMP="$root/temp";USERPROFILE="$root/temp/home";HOME="$root/temp/home";PATH=((Split-Path $node)+';C:\Windows\System32');NODE_OPTIONS=('--max-old-space-size=6144 --require="'+((Join-Path $PSScriptRoot 'synthetic_local_node_guard.cjs').Replace('\','/'))+'"')}
foreach($key in $values.Keys){$info.Environment[$key]=$values[$key]}
$info.ArgumentList.Add((Join-Path $repo 'frontend/node_modules/next/dist/bin/next'))
$info.ArgumentList.Add('build');$info.ArgumentList.Add('--webpack')
$info.RedirectStandardOutput=$true;$info.RedirectStandardError=$true
$process=[Diagnostics.Process]::Start($info)
$stdout=[IO.FileStream]::new((Join-Path $root 'stabilization/build.log'),[IO.FileMode]::Create,[IO.FileAccess]::Write,[IO.FileShare]::ReadWrite);$stderr=[IO.FileStream]::new((Join-Path $root 'stabilization/build.err.log'),[IO.FileMode]::Create,[IO.FileAccess]::Write,[IO.FileShare]::ReadWrite)
$outTask=$process.StandardOutput.BaseStream.CopyToAsync($stdout);$errTask=$process.StandardError.BaseStream.CopyToAsync($stderr)
try{
 if(-not $process.WaitForExit(300000)){$process.Kill($true);$process.WaitForExit();throw 'Production Webpack build exceeded 300-second bound; only its owned process tree stopped'}
 $null=$outTask.GetAwaiter().GetResult();$null=$errTask.GetAwaiter().GetResult()
 Write-Host "Original production Webpack build exit: $($process.ExitCode)"
 exit $process.ExitCode
}finally{if(-not $process.HasExited){$process.Kill($true);$process.WaitForExit()};$stdout.Dispose();$stderr.Dispose()}
