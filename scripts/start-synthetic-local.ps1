#requires -Version 7.0
param([switch]$BackendOnly,[switch]$FrontendOnly,[switch]$OpenBrowser,[switch]$CheckOnly,[switch]$AuthEmulator,[switch]$ProvisionEmulator,[switch]$Postgres,[switch]$MemberBenchmark,[switch]$CantileverBenchmark,
 [ValidatePattern('^synthetic_[a-f0-9]{16}$')][string]$Namespace='synthetic_2026102700010001')
$ErrorActionPreference='Stop'
$repo=Split-Path $PSScriptRoot
if($AuthEmulator -and $Namespace -eq 'synthetic_2026102700010001'){throw 'Select a NEW explicit disposable namespace for Auth Emulator; normal JWT data stays unchanged.'}
$run=Join-Path (Join-Path $repo '.local-development') $Namespace
if($Postgres -and $Namespace -eq 'synthetic_2026102700010001'){throw 'PostgreSQL requires a new disposable namespace; normal data stays unchanged.'}
if(-not (Test-Path -LiteralPath (Join-Path $run 'source-before.json'))){throw 'Verified source backup missing'}
foreach($p in @($run,(Split-Path $run))){if((Get-Item -LiteralPath $p).Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Linked data namespace forbidden'}}
$node=Join-Path $repo '.local-tooling/node-24.22.1-validation/runtime/node-v24.22.1-win-x64/node.exe'
if((Get-FileHash -LiteralPath $node -Algorithm SHA256).Hash -ne 'D702DAA815EABBFF763C7D3808E235CF031CF2CA70211B56847BC72F51E240E5'){throw 'Node identity mismatch'}
foreach($p in @('backend/.venv/Scripts/python.exe','frontend/node_modules/next/dist/bin/next','scripts/serve_synthetic_local.py','scripts/synthetic_local_node_guard.cjs')){if(-not(Test-Path -LiteralPath (Join-Path $repo $p) -PathType Leaf)){throw "Required local dependency missing: $p"}}
$postgresUrl=$null
if($Postgres){
 $configuration=Join-Path $run 'postgres-runtime.json'
 $entry=Get-Item -LiteralPath $configuration
 if($entry.Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Linked PostgreSQL configuration forbidden'}
 $postgresConfig=Get-Content -LiteralPath $configuration -Raw|ConvertFrom-Json
 $suffix=$Namespace.Substring(10)
 $expected='^postgresql\+psycopg2://struvocivil_app_'+$suffix+':[a-f0-9]{64}@127\.0\.0\.1:5547/struvocivil_'+$suffix+'$'
 if($postgresConfig.namespace -ne $Namespace -or $postgresConfig.database_url -cnotmatch $expected){throw 'Exact disposable PostgreSQL identity required; no fallback.'}
 $postgresUrl=$postgresConfig.database_url
}
if($CheckOnly){Write-Host 'PASS: pinned Node SHA-256, local dependencies and disposable namespace preflight. No services started. Website: http://127.0.0.1:3047/';return}
New-Item -ItemType Directory -Force -Path "$run/temp","$run/private-files"|Out-Null
New-Item -ItemType Directory -Force -Path "$run/temp/home/config"|Out-Null
$base=@{LOCAL_SYNTHETIC_DATA_ROOT=$run;ENVIRONMENT='development';DATABASE_URL=('sqlite:///'+($run.Replace('\','/')+'/application.sqlite'));LOCAL_STORAGE_DIR="$run/private-files";ASSISTANT_HISTORY_DB="$run/assistant.sqlite";AUTH_REQUIRE_JWT='true';FIREBASE_AUTH_ENABLED='false';AI_PROVIDER='nebius';ENGINEERING_AI_MODE='nebius';ASSISTANT_INFERENCE_APPROVED='false';ENGINEERING_AI_BUDGET_APPROVED='false';GEOAI_OFFLINE_PLATFORM_DEMO='false';USE_ARQ_WORKER='false';REDIS_URL='';APP_SECRET=[Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(48));PUBLIC_API_URL='http://127.0.0.1:8047';NEXT_PUBLIC_APP_URL='http://127.0.0.1:3047';CORS_ALLOWED_ORIGINS='http://127.0.0.1:3047';NEXT_TELEMETRY_DISABLED='1';NEXT_PUBLIC_AUTH_REQUIRE_JWT='true';NEXT_PUBLIC_FIREBASE_AUTH_ENABLED='false';NEXT_PUBLIC_API_URL='/local-api';GEOAI_LOCAL_REVIEW='true';GEOAI_LOCAL_API_PORT='8047';PYTHONDONTWRITEBYTECODE='1';TEMP="$run/temp";TMP="$run/temp";PATH=((Split-Path $node)+';C:\Windows\System32')}
$base['STRUVOCIVIL_LOCAL_INSTANCE']=[Guid]::NewGuid().ToString('N')
$base['GEOAI_ENGINEERING_ARTIFACT_ROOT']=Join-Path $run 'member-benchmark/artifacts' # Read retained local trial evidence after solver permission is removed.
if($Postgres){$base['DATABASE_URL']=$postgresUrl}
if($MemberBenchmark -and $CantileverBenchmark){throw 'Only one exact benchmark permission can be selected'}
if($MemberBenchmark -or $CantileverBenchmark){
 if(-not $Postgres -or $AuthEmulator -or $Namespace -ne 'synthetic_20261027b0000001'){throw 'Member benchmark requires the exact existing disposable PostgreSQL/JWT namespace'}
 $base['STRUVOCIVIL_MEMBER_BENCHMARK']=Join-Path $run $(if($CantileverBenchmark){'cantilever-benchmark/admission.json'}else{'member-benchmark/admission.json'})
 $base['GEOAI_ENGINEERING_ARTIFACT_ROOT']=Join-Path $run 'member-benchmark/artifacts'
 $base['GEOAI_OPENSEES_EXECUTABLE']=Join-Path $repo '.cache/opensees/OpenSees3.8.0/bin/OpenSees.exe'
 $base['ENGINEERING_AI_MODE']='mock' # Existing deterministic proposal only; no inference.
}
if($AuthEmulator){
 $tools=Join-Path $env:APPDATA 'npm/node_modules/firebase-tools'
 if(-not(Test-Path -LiteralPath (Join-Path $tools 'lib/emulator/auth/index.js'))){throw 'Installed official Auth Emulator not available; no download attempted.'}
 $base['STRUVOCIVIL_FIREBASE_TOOLS']=$tools
 $base['LOCAL_FIREBASE_EMULATOR']='true';$base['FIREBASE_AUTH_ENABLED']='true'
 $base['FIREBASE_AUTH_CREDENTIAL_MODE']='emulator';$base['FIREBASE_PROJECT_ID']='demo-struvocivil-local'
 $base['FIREBASE_AUTH_EMULATOR_HOST']='127.0.0.1:9099'
 $base['NEXT_PUBLIC_FIREBASE_AUTH_ENABLED']='true';$base['NEXT_PUBLIC_FIREBASE_AUTH_EMULATOR']='true'
 $base['NEXT_PUBLIC_FIREBASE_PASSWORD_PROVIDER_ENABLED']='true';$base['NEXT_PUBLIC_FIREBASE_GOOGLE_PROVIDER_ENABLED']='false'
 $base['NEXT_PUBLIC_FIREBASE_PROJECT_ID']='demo-struvocivil-local';$base['NEXT_PUBLIC_FIREBASE_API_KEY']='synthetic-emulator-key-no-cloud-access'
 $base['NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN']='demo-struvocivil-local.firebaseapp.com';$base['NEXT_PUBLIC_FIREBASE_APP_ID']='1:100000000001:web:abcdef0123456789'
}
function Start-Owned($exe,$arguments,$cwd,$log,$frontend){
 $start=[Diagnostics.ProcessStartInfo]::new($exe);$start.UseShellExecute=$false;$start.CreateNoWindow=$true;$start.WorkingDirectory=$cwd;$start.Environment.Clear();foreach($name in @('SystemRoot','WINDIR','COMSPEC','PATHEXT')){$start.Environment[$name]=[Environment]::GetEnvironmentVariable($name)};foreach($key in $base.Keys){$start.Environment[$key]=$base[$key]};if($frontend){$start.Environment['NODE_OPTIONS']='--require="'+((Join-Path $PSScriptRoot 'synthetic_local_node_guard.cjs').Replace('\','/'))+'"'};foreach($arg in $arguments){$start.ArgumentList.Add($arg)}
 $start.RedirectStandardOutput=$true;$start.RedirectStandardError=$true
 $start.Environment['USERPROFILE']="$run/temp/home";$start.Environment['HOME']="$run/temp/home";$start.Environment['XDG_CONFIG_HOME']="$run/temp/home/config"
 $p=[Diagnostics.Process]::Start($start)
 # Async streams avoid pipe deadlock. Only this run's files are writable.
 $outFile=[IO.FileStream]::new($log+'.log',[IO.FileMode]::Create,[IO.FileAccess]::Write,[IO.FileShare]::ReadWrite)
 $errFile=[IO.FileStream]::new($log+'.err.log',[IO.FileMode]::Create,[IO.FileAccess]::Write,[IO.FileShare]::ReadWrite)
 $stdout=$p.StandardOutput.BaseStream.CopyToAsync($outFile);$stderr=$p.StandardError.BaseStream.CopyToAsync($errFile)
 return @{process=$p;stdout=$stdout;stderr=$stderr;outFile=$outFile;errFile=$errFile;log=$log}
}
function Test-ExistingPair {
 $receipt=Join-Path $run 'owned-processes.json'
 if(-not(Test-Path -LiteralPath $receipt -PathType Leaf)){return $false}
 $entries=@(Get-Content -LiteralPath $receipt -Raw|ConvertFrom-Json)
 if($entries.Count -ne $(if($AuthEmulator){3}else{2})){return $false}
 $instance=$entries[0].instance
 if($instance -notmatch '^[a-f0-9]{32}$' -or $entries[1].instance -ne $instance){return $false}
 foreach($kind in @('backend','frontend')){
  $entry=@($entries|Where-Object log -eq (Join-Path $run $kind))
  if($entry.Count -ne 1){return $false}
  $record=Get-CimInstance Win32_Process -Filter "ProcessId=$([int]$entry[0].pid)"
  $expected=if($kind -eq 'backend'){Join-Path $repo 'backend/.venv/Scripts/python.exe'}else{$node}
  $script=if($kind -eq 'backend'){Join-Path $repo 'scripts/serve_synthetic_local.py'}else{Join-Path $repo 'frontend/node_modules/next/dist/bin/next'}
  if(-not $record -or $record.ExecutablePath -ne $expected -or -not $record.CommandLine.Contains($script)){return $false}
 }
 try{
  $response=Invoke-WebRequest 'http://127.0.0.1:3047/local-api/api/health' -TimeoutSec 5
  return $response.StatusCode -eq 200 -and [string]$response.Headers['X-StruvoCivil-Local-Instance'] -eq $instance -and ($response.Content|ConvertFrom-Json).status -eq 'ok' -and (($MemberBenchmark.IsPresent -or $CantileverBenchmark.IsPresent) -eq $response.Headers.ContainsKey('X-StruvoCivil-Member-Benchmark'))
 }catch{return $false}
}
$owned=@()
try{
 if($ProvisionEmulator){
  if(-not $AuthEmulator){throw 'Fixture provisioning requires explicit emulator mode.'}
  $fixture=Start-Owned (Join-Path $repo 'backend/.venv/Scripts/python.exe') @('-I','-S','-B',(Join-Path $PSScriptRoot 'provision-local-emulator-fixtures.py')) $repo (Join-Path $run 'fixture-provision') $false
  $owned+= $fixture
  if(-not $fixture.process.WaitForExit(60000)){throw 'Synthetic fixture provisioning timed out.'}
  if($fixture.process.ExitCode -ne 0){throw 'Synthetic fixture provisioning failed; inspect fixture-provision.err.log.'}
  Write-Host 'Explicit synthetic fixture provisioning completed.'
  return
 }
 if(-not $AuthEmulator -and -not $BackendOnly -and -not $FrontendOnly -and (Test-ExistingPair)){
  Write-Host 'StruvoCivil is already running: http://127.0.0.1:3047/. Reusing the verified disposable instance; nothing restarted.'
  if($OpenBrowser){Start-Process 'http://127.0.0.1:3047/'}
  return
 }
 foreach($port in $(if($BackendOnly){@(8047)}elseif($FrontendOnly){@(3047)}else{@(8047,3047)})){$listener=[Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,$port);try{$listener.Start()}finally{$listener.Stop()}}
 if($AuthEmulator -and -not $FrontendOnly){
  $listener=[Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,9099);try{$listener.Start()}finally{$listener.Stop()}
  $owned+=Start-Owned $node @((Join-Path $repo 'scripts/serve-local-auth-emulator.cjs')) $repo (Join-Path $run 'auth-emulator') $false
 }
 if(-not $FrontendOnly){$owned+=Start-Owned (Join-Path $repo 'backend/.venv/Scripts/python.exe') @('-I','-S','-B',(Join-Path $PSScriptRoot 'serve_synthetic_local.py')) $repo (Join-Path $run 'backend') $false}
 if(-not $BackendOnly){$owned+=Start-Owned $node @((Join-Path $repo 'frontend/node_modules/next/dist/bin/next'),'dev','--webpack','-H','127.0.0.1','-p','3047') (Join-Path $repo 'frontend') (Join-Path $run 'frontend') $true}
 Write-Host 'StruvoCivil: http://127.0.0.1:3047/. The API runs internally on loopback; use only the website address. Synthetic stores only; paid providers disabled.'
 if($MemberBenchmark -or $CantileverBenchmark){Write-Host 'Exact synthetic member trial permission active; all other solver routes and native processes remain denied.'}else{Write-Host 'Solver execution disabled; retained local calculation evidence is read-only.'}
 $owned|ForEach-Object{[pscustomobject]@{pid=$_.process.Id;log=$_.log;instance=$base['STRUVOCIVIL_LOCAL_INSTANCE']}}|ConvertTo-Json|Set-Content -LiteralPath "$run/owned-processes.json"
 if($OpenBrowser -and -not $BackendOnly){
  $ready=$false
  for($i=0;$i -lt 90;$i++){
   foreach($item in $owned){if($item.process.HasExited){throw "Service '$([IO.Path]::GetFileName($item.log))' exited (code $($item.process.ExitCode)). Inspect $($item.log).err.log"}}
   try{$health=Invoke-WebRequest 'http://127.0.0.1:3047/local-api/api/health' -TimeoutSec 5;if(($health.Content|ConvertFrom-Json).status -eq 'ok' -and [string]$health.Headers['X-StruvoCivil-Local-Instance'] -eq $base['STRUVOCIVIL_LOCAL_INSTANCE']){$ready=$true;break}}catch{}
   Start-Sleep -Seconds 1
  }
  if(-not $ready){throw 'Website/API readiness timed out. Inspect disposable launcher logs; no other port or database was selected.'}
  Start-Process 'http://127.0.0.1:3047/'
 }
 while($true){foreach($item in $owned){if($item.process.HasExited){throw "Service '$([IO.Path]::GetFileName($item.log))' exited (code $($item.process.ExitCode)). Inspect $($item.log).err.log"}};Start-Sleep -Milliseconds 300}
}finally{foreach($item in $owned){if(-not $item.process.HasExited){$item.process.Kill($true);$item.process.WaitForExit()};$null=$item.stdout.GetAwaiter().GetResult();$null=$item.stderr.GetAwaiter().GetResult();$item.outFile.Dispose();$item.errFile.Dispose()}}
