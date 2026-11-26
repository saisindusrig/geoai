# PREPARATION SOURCE ONLY. Do not execute on the host or before independent acceptance.
[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)][ValidateSet('NativeAudit','PrepareShim','Typegen','Build','TypeScript','Start','GenerateFixtures','Gateway','VerifyDenials','ObserveHomepage')][string]$Operation,
  [Parameter(Mandatory=$true)][string]$ApprovalFile
)
$ErrorActionPreference='Stop'
if($PSVersionTable.PSVersion.Major -lt 7){throw 'Reviewed PowerShell 7+ guest runtime required'}
if(-not $IsWindows){throw 'Windows guest only'}
$guestBase='C:\StruvoOffline'
$appRoot=Join-Path $guestBase 'app\frontend'
$prepRoot=Join-Path $guestBase 'prep'
$nodeRoot=Join-Path $guestBase 'tools\node-v24.22.1-win-x64'
$nodeExe=Join-Path $nodeRoot 'node.exe'
# One cumulative admission budget, including repeated checks. No partial digest is accepted.
# OS-level I/O hangs/termination still require the independently approved process watchdog.
$admissionClock=[Diagnostics.Stopwatch]::StartNew()
function Get-BoundedSha256([string]$LiteralPath){
  $deadline=[Math]::Min(900000, $admissionClock.ElapsedMilliseconds+30000)
  $cancel=[Threading.CancellationTokenSource]::new();$stream=$null;$hash=$null
  try{
    if($admissionClock.ElapsedMilliseconds -ge $deadline){throw 'Admission hashing budget exhausted; no Node start permitted'}
    $stream=[IO.FileStream]::new($LiteralPath,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read,65536,([IO.FileOptions]::Asynchronous -bor [IO.FileOptions]::SequentialScan))
    $hash=[Security.Cryptography.IncrementalHash]::CreateHash([Security.Cryptography.HashAlgorithmName]::SHA256)
    $buffer=[byte[]]::new(65536)
    while($true){
      $remaining=[int]($deadline-$admissionClock.ElapsedMilliseconds)
      if($remaining -le 0){throw 'Admission file/total hashing timeout'}
      if($approval -and [DateTimeOffset]::UtcNow -ge [DateTimeOffset]::Parse($approval.expiresUtc)){throw 'Approval expired during admission'}
      $cancel.CancelAfter($remaining)
      $read=$stream.ReadAsync($buffer,0,$buffer.Length,$cancel.Token)
      if(!$read.Wait($remaining)){throw 'Admission read timed out'}
      $count=$read.GetAwaiter().GetResult()
      if($count -eq 0){break}
      $hash.AppendData($buffer,0,$count)
    }
    if($admissionClock.ElapsedMilliseconds -ge $deadline){throw 'Admission digest exceeded budget'}
    return [Convert]::ToHexString($hash.GetHashAndReset()).ToLowerInvariant()
  }catch{throw ('Admission hashing failed closed; no file accepted: '+$LiteralPath+' ['+$_.Exception.GetType().Name+']')}
  finally{$cancel.Cancel();if($stream){$stream.Dispose()};if($hash){$hash.Dispose()};$cancel.Dispose()}
}
function Assert-GuestPath([string]$Value){
  $full=[IO.Path]::GetFullPath($Value)
  if(-not $full.StartsWith($guestBase+'\',[StringComparison]::OrdinalIgnoreCase)){throw 'Outside guest namespace'}
  if($Value.StartsWith('\\') -or $full.Substring(2).Contains(':')){throw 'Unsafe namespace'}
  $current=$guestBase
  foreach($part in @('')+$full.Substring($guestBase.Length+1).Split('\')){
    if($part){if($part -match '[. ]$|^(?i:CON|PRN|AUX|NUL|COM\d|LPT\d)(\.|$)'){throw 'Unsafe path segment'};$current=Join-Path $current $part}
    if(Test-Path -LiteralPath $current){$item=Get-Item -LiteralPath $current -Force;if(($item.Attributes -band [IO.FileAttributes]::ReparsePoint)-or $item.LinkType){throw 'Linked/reparse guest path'}}
  }
  return $full
}
if((Assert-GuestPath $ApprovalFile) -ne "$guestBase\control\approval.json"){throw 'Wrong approval location'}
$approval=Get-Content -LiteralPath $ApprovalFile -Raw|ConvertFrom-Json -AsHashtable
if($approval.admissionWatchdogAccepted -ne $true){throw 'Independent outer watchdog required for synchronous filesystem/open/metadata stalls and admission-process termination'}
if(!$approval.powerShellRuntimeAccepted -or $approval.powerShellVersion -notmatch '^7[.][0-9]+[.][0-9]+$' -or $PSVersionTable.PSVersion.ToString() -cne $approval.powerShellVersion){throw 'Exact independently admitted PowerShell 7 runtime required; Windows PowerShell 5.1 is unsupported'}
$pwshExe=Assert-GuestPath (Join-Path $PSHOME 'pwsh.exe')
if($pwshExe -cne "$guestBase\tools\powershell\pwsh.exe" -or $approval.powerShellExeSha256 -notmatch '^[a-f0-9]{64}$' -or (Get-BoundedSha256 $pwshExe) -cne $approval.powerShellExeSha256){throw 'Unqualified PowerShell runtime; no host/system fallback'}
if($approval.schemaVersion -ne 1 -or $approval.vmName -ne 'StruvoCivil-TestVM' -or !$approval.independentReviewAccepted -or !$approval.isolationAccepted -or !$approval.osNetworkConfinementAccepted -or !$approval.guestWritesApproved){throw 'Independent review, isolation and guest-write approval required'}
if($approval.runId -notmatch '^[A-Za-z0-9_-]{16,80}$' -or [string]::IsNullOrWhiteSpace($approval.reviewer)){throw 'Reviewer/run binding missing'}
if([DateTimeOffset]::Parse($approval.expiresUtc) -le [DateTimeOffset]::UtcNow){throw 'Approval expired'}
if(!(Test-Path -LiteralPath (Assert-GuestPath $nodeExe))){throw 'Admitted Node missing; no fallback'}
if($approval.nodeExeSha256 -notmatch '^[a-f0-9]{64}$' -or (Get-BoundedSha256 $nodeExe) -ne $approval.nodeExeSha256){throw 'Unqualified Node executable hash'}
if((Get-Item -LiteralPath $nodeExe).VersionInfo.ProductVersion -notmatch '^24\.22\.1(?:\.|$)'){throw 'Wrong Node PE version'}
if($approval.nodeArchiveSha256 -ne 'd2046d28c2c3dcd211ac5145c0bf30e2047ef9dfb306693c8c6e2eccd8b95fa5'){throw 'Wrong archive evidence'}
$npmMetadata=Assert-GuestPath (Join-Path $nodeRoot 'node_modules/npm/package.json')
if((Get-Content -LiteralPath $npmMetadata -Raw|ConvertFrom-Json -AsHashtable).version -ne '11.19.1'){throw 'Exact npm 11.19.1 required'}
$operationKeys=@{NativeAudit='nativeAudit';PrepareShim='prepareShim';Typegen='typegen';Build='build';TypeScript='typeScript';Start='start';GenerateFixtures='generateFixtures';Gateway='gateway';VerifyDenials='verifyDenials';ObserveHomepage='observeHomepage'}
if($approval.operations[$operationKeys[$Operation]] -ne $true){throw 'Operation not approved'}
$requiredSupport=@('guest-guard.mjs','fixture-models.mjs','fixture-assertions.mjs','generate-fixtures.mjs','synthetic-gateway.mjs','Invoke-Guest.ps1','verify-denials.mjs','passive-homepage.mjs')
if(!$approval.supportSources -or $approval.supportSources.Count -ne $requiredSupport.Count){throw 'Exact eight executable support source bindings required'}
$supportNames=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
foreach($entry in $approval.supportSources){
  if($requiredSupport -cnotcontains $entry.name -or !$supportNames.Add($entry.name) -or $entry.sha256 -notmatch '^[a-f0-9]{64}$'){throw 'Malformed/duplicate support binding'}
  $source=Assert-GuestPath (Join-Path $prepRoot $entry.name)
  if((Get-BoundedSha256 $source) -ne $entry.sha256){throw 'Support source changed'}
}
if(-not ($approval.supportSources.name -contains 'Invoke-Guest.ps1')){throw 'Launcher not bound'}
# VM model/name assertions alone are spoofable. Independent OS isolation evidence is mandatory.
$identity=Get-CimInstance -ClassName Win32_ComputerSystem -Property Model,Manufacturer
if($identity.Manufacturer -ne 'Microsoft Corporation' -or $identity.Model -ne 'Virtual Machine'){throw 'Expected guest virtualization identity unavailable'}
$evidenceParent=Assert-GuestPath (Join-Path $guestBase ('evidence\'+$approval.runId))
if(!(Test-Path -LiteralPath $evidenceParent -PathType Container)){throw 'Operator-approved empty evidence directory required'}
foreach($forbidden in @('.env','.env.local','.env.production','.env.production.local','.npmrc')){if(Test-Path -LiteralPath (Join-Path $appRoot $forbidden)){throw 'Unapproved environment/config file in guest application root'}}
function Assert-AdmittedFile([string]$File){
  $p=Assert-GuestPath $File
  if(!$p.StartsWith($guestBase+'\app\',[StringComparison]::OrdinalIgnoreCase)){throw 'Admission path outside guest application'}
  if(!(Test-Path -LiteralPath $p -PathType Leaf)){throw 'Admitted input is not a regular file'}
  $rel=$p.Substring(($guestBase+'\app\').Length).Replace('\','/')
  $entry=@($approval.inputFiles|Where-Object {$_.path -ceq $rel})
  if($entry.Count -ne 1 -or $entry[0].sha256 -notmatch '^[a-f0-9]{64}$'){throw ('Missing exact admission: '+$rel)}
  if((Get-BoundedSha256 $p) -ne $entry[0].sha256){throw ('Changed admitted input: '+$rel)}
  return $p
}
function Assert-ApplicationAdmission {
  if(!$approval.applicationInputsAccepted -or !$approval.rcApplicationJsonAccepted -or !$approval.vendorDeclarationsAccepted -or !$approval.syntheticFixtureCompatibilityAccepted -or !$approval.nativePrerequisitesAccepted){throw 'Application/RC/vendor/fixture/native admission incomplete'}
  if(!$approval.inputFiles -or $approval.inputFiles.Count -lt 20){throw 'Complete independently approved input manifest required'}
  $inputNames=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
  foreach($e in $approval.inputFiles){
    # @ is permitted only as the immediate npm scope segment followed by a package.
    # Every file still requires a unique exact, case-sensitive admission and hash.
    if($e.path -notmatch '^(frontend|backend/app/core|docs)/[A-Za-z0-9_@./\[\]-]+$' -or $e.path.Split('/') -contains '..' -or $e.path.Split('/') -contains '.' -or $e.path.Contains('//') -or $e.path -match '(?i)(^|/)(\.env[^/]*|dev\.db|credentials|backups?|\.git|\.next[^/]*)(/|$)'){throw 'Unsafe application admission entry'}
    $segments=$e.path.Split('/')
    for($i=0;$i -lt $segments.Length;$i++){
      if($segments[$i].Contains('@')){
        if($segments[0] -cne 'frontend' -or $segments[1] -cne 'node_modules' -or $i -lt 2 -or $i+2 -ge $segments.Length -or $segments[$i-1] -cne 'node_modules' -or $segments[$i] -cnotmatch '^@[a-z0-9][a-z0-9._-]*$' -or $segments[$i+1] -cnotmatch '^[a-z0-9][a-z0-9._-]*$'){throw 'Invalid scoped package file path'}
      }
    }
    if(!$inputNames.Add($e.path)){throw 'Duplicate/case-colliding application admission'}
    [void](Assert-AdmittedFile (Join-Path "$guestBase\app" $e.path))
  }
  foreach($required in @('package.json','package-lock.json','tsconfig.json','next-env.d.ts','next.config.ts','scripts/sync-asset-catalogue.js','scripts/copy-cesium.js')){[void](Assert-AdmittedFile (Join-Path $appRoot $required))}
}
function Assert-CesiumResources([switch]$Copied){
  if(!$approval.cesiumResourcesAccepted -or @($approval.cesiumResources).Count -ne 392){throw 'Exact independently admitted 392-file Cesium manifest required'}
  $seen=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
  foreach($entry in $approval.cesiumResources){
    $prefix='frontend/node_modules/cesium/Build/Cesium/'
    if(!$entry.path.StartsWith($prefix,[StringComparison]::Ordinal) -or $entry.path -notmatch '^[A-Za-z0-9_./-]+$' -or $entry.path.Split('/') -contains '..' -or $entry.path.Split('/') -contains '.' -or $entry.path.Contains('//') -or !$seen.Add($entry.path) -or $entry.sha256 -notmatch '^[a-f0-9]{64}$' -or ($entry.size -isnot [long] -and $entry.size -isnot [int])){throw 'Malformed/duplicate Cesium resource admission'}
    if($entry.size -lt 0){throw 'Invalid resource size'}
    $p=Assert-AdmittedFile (Join-Path "$guestBase\app" $entry.path)
    if((Get-Item -LiteralPath $p).PSIsContainer -or (Get-Item -LiteralPath $p).Length -ne $entry.size -or (Get-BoundedSha256 $p) -cne $entry.sha256){throw 'Cesium source resource mismatch'}
    if($Copied){
      $dest=Assert-GuestPath (Join-Path "$appRoot\public\cesium" $entry.path.Substring($prefix.Length))
      if(!(Test-Path -LiteralPath $dest -PathType Leaf) -or (Get-Item -LiteralPath $dest).Length -ne $entry.size -or (Get-BoundedSha256 $dest) -cne $entry.sha256){throw 'Copied Cesium resource missing/changed; Cesium.js alone is insufficient'}
    }
  }
}
function Invoke-BoundedNode([string[]]$NodeArguments,[int]$Seconds=600,[switch]$WithGateway){
  if($admissionClock.Elapsed.TotalSeconds -ge 900 -or [DateTimeOffset]::UtcNow -ge [DateTimeOffset]::Parse($approval.expiresUtc)){throw 'Admission deadline expired; no Node process may start'}
  $logPath=Join-Path $evidenceParent ($Operation+'.log')
  if(Test-Path -LiteralPath $logPath){throw 'Operation replay/log overwrite refused'}
  $start=[Diagnostics.ProcessStartInfo]::new();$start.FileName=$nodeExe;$start.WorkingDirectory=$appRoot;$start.UseShellExecute=$false;$start.CreateNoWindow=$true;$start.RedirectStandardOutput=$true;$start.RedirectStandardError=$true
  $start.RedirectStandardInput=($Operation -eq 'Gateway')
  foreach($argument in $NodeArguments){$start.ArgumentList.Add($argument)}
  $start.Environment.Clear()
  $start.Environment['SystemRoot']='C:\Windows';$start.Environment['WINDIR']='C:\Windows';$start.Environment['COMSPEC']='C:\Windows\System32\cmd.exe';$start.Environment['PATHEXT']='.COM;.EXE;.BAT;.CMD'
  $temp=Assert-GuestPath (Join-Path $guestBase ('temp\'+$approval.runId));if(!(Test-Path -LiteralPath $temp)){throw 'Approved guest temp root missing'}
  $start.Environment['PATH']=$nodeRoot+';C:\Windows\System32;C:\Windows'
  $start.Environment['TEMP']=$temp;$start.Environment['TMP']=$temp;$start.Environment['USERPROFILE']=Assert-GuestPath "$guestBase\profile"
  $start.Environment['LOCALAPPDATA']=Assert-GuestPath "$guestBase\profile\LocalAppData";$start.Environment['APPDATA']=Assert-GuestPath "$guestBase\profile\AppData"
  $start.Environment['NEXT_TELEMETRY_DISABLED']='1';$start.Environment['NODE_ENV']='production';$start.Environment['NODE_OPTIONS']='--max-old-space-size=2048'
  # NODE_OPTIONS above is launcher-authored for build workers, never inherited. JS support rejects it.
  if($Operation -in @('GenerateFixtures','Gateway','VerifyDenials','ObserveHomepage')){$start.Environment.Remove('NODE_OPTIONS')|Out-Null}
  $start.Environment['GEOAI_LOCAL_REVIEW']='true';$start.Environment['GEOAI_LOCAL_API_PORT']='18001'
  $start.Environment['NEXT_PUBLIC_AUTH_REQUIRE_JWT']='true';$start.Environment['NEXT_PUBLIC_FIREBASE_AUTH_ENABLED']='false'
  $start.Environment['NEXT_PUBLIC_FIREBASE_PASSWORD_PROVIDER_ENABLED']='false';$start.Environment['NEXT_PUBLIC_FIREBASE_GOOGLE_PROVIDER_ENABLED']='false';$start.Environment['NEXT_PUBLIC_FIREBASE_RECOVERY_ENABLED']='false'
  # Registration/password authority is also explicitly denied by GET /api/auth/config.
  $start.Environment['npm_config_offline']='true';$start.Environment['npm_config_audit']='false';$start.Environment['npm_config_fund']='false';$start.Environment['npm_config_update_notifier']='false'
  $start.Environment['npm_config_cache']=$temp
  $emptyConfig=Assert-GuestPath "$guestBase\control\empty.npmrc";if(!(Test-Path -LiteralPath $emptyConfig) -or (Get-Item -LiteralPath $emptyConfig).Length -ne 0){throw 'Reviewed empty guest npm config required'}
  $start.Environment['npm_config_userconfig']=$emptyConfig;$start.Environment['npm_config_globalconfig']=$emptyConfig
  $log=[IO.StreamWriter]::new([IO.File]::Open($logPath,[IO.FileMode]::CreateNew))
  $process=[Diagnostics.Process]::new();$process.StartInfo=$start;$timer=[Diagnostics.Stopwatch]::StartNew();$written=0L;$started=$false
  $buffers=@{stdout=[char[]]::new(4096);stderr=[char[]]::new(4096)}
  $gateway=$null;$gatewayStarted=$false;$gatewayBuffer=[char[]]::new(4096);$gatewayErrorBuffer=[char[]]::new(4096);$gatewayRead=$null;$gatewayErrorRead=$null
  try{
    if($WithGateway){
      if($approval.operations.start -ne $true -or $approval.operations.gateway -ne $true -or $approval.operations.supervise -ne $true -or !$approval.processTreeContainmentAccepted){throw 'Separate server, gateway, concurrent supervision and OS process-tree containment approvals required'}
      $gs=[Diagnostics.ProcessStartInfo]::new();$gs.FileName=$nodeExe;$gs.WorkingDirectory=$appRoot;$gs.UseShellExecute=$false;$gs.CreateNoWindow=$true;$gs.RedirectStandardOutput=$true;$gs.RedirectStandardError=$true;$gs.RedirectStandardInput=$true
      $gs.Environment.Clear();foreach($key in $start.Environment.Keys){$gs.Environment[$key]=$start.Environment[$key]};[void]$gs.Environment.Remove('NODE_OPTIONS')
      foreach($a in @((Join-Path $prepRoot 'synthetic-gateway.mjs'),'--approval',$ApprovalFile)){$gs.ArgumentList.Add($a)}
      $gateway=[Diagnostics.Process]::new();$gateway.StartInfo=$gs;[void]$gateway.Start();$gatewayStarted=$true
      $ready=$gateway.StandardOutput.ReadLineAsync()
      if(!$ready.Wait(10000) -or $ready.GetAwaiter().GetResult() -cne 'Synthetic disabled gateway bound to guest loopback only' -or $gateway.HasExited){throw 'Gateway bind/readiness failed; production server not started'}
      $log.WriteLine('GATEWAY_READY 127.0.0.1:18001; /local-api/api/auth/config -> /api/auth/config');$log.Flush()
      $gatewayRead=$gateway.StandardOutput.ReadAsync($gatewayBuffer,0,4096);$gatewayErrorRead=$gateway.StandardError.ReadAsync($gatewayErrorBuffer,0,4096)
    }
    if($admissionClock.Elapsed.TotalSeconds -ge 900 -or [DateTimeOffset]::UtcNow -ge [DateTimeOffset]::Parse($approval.expiresUtc)){throw 'Pre-start approval/admission deadline expired'}
    [void]$process.Start();$started=$true;$stdout=$process.StandardOutput.ReadAsync($buffers.stdout,0,4096);$stderr=$process.StandardError.ReadAsync($buffers.stderr,0,4096)
    while(!$process.HasExited -or $stdout -or $stderr){
      if($WithGateway){
        if($gateway.HasExited -or $process.HasExited){throw 'Supervised peer exited; shutting down both trees; no automatic restart'}
        foreach($s in @('gatewayRead','gatewayErrorRead')){
          $pending=Get-Variable -Name $s -ValueOnly
          if($pending -and $pending.IsCompleted){$n=$pending.GetAwaiter().GetResult();if($n -eq 0){Set-Variable -Name $s -Value $null}else{$b=if($s -eq 'gatewayRead'){$gatewayBuffer}else{$gatewayErrorBuffer};$chunk=[string]::new($b,0,$n);$written+=[Text.Encoding]::UTF8.GetByteCount($chunk);if($written -gt 16777216){throw 'Combined output bound exceeded'};$log.Write($chunk);$log.Flush();$r=if($s -eq 'gatewayRead'){$gateway.StandardOutput}else{$gateway.StandardError};Set-Variable -Name $s -Value $r.ReadAsync($b,0,4096)}}
        }
      }
      foreach($streamName in @('stdout','stderr')){
        $task=Get-Variable -Name $streamName -ValueOnly
        if($task -and $task.IsCompleted){$count=$task.GetAwaiter().GetResult();if($count -eq 0){Set-Variable -Name $streamName -Value $null}else{$chunk=[string]::new($buffers[$streamName],0,$count);$written+=[Text.Encoding]::UTF8.GetByteCount($chunk);if($written -gt 16777216){throw 'Build output bound exceeded'};$log.Write($chunk);$log.Flush();$reader=if($streamName -eq 'stdout'){$process.StandardOutput}else{$process.StandardError};Set-Variable -Name $streamName -Value $reader.ReadAsync($buffers[$streamName],0,4096)}}
      }
      if($timer.Elapsed.TotalSeconds -gt $Seconds){throw 'Bounded operation timed out'}
      if([DateTimeOffset]::UtcNow -ge [DateTimeOffset]::Parse($approval.expiresUtc)){throw 'Execution approval expired'}
      if(!$process.HasExited){$process.Refresh();if($process.WorkingSet64 -gt 2684354560){throw 'Main process memory bound exceeded'}}
      Start-Sleep -Milliseconds 50
    }
    if($process.ExitCode -ne 0){throw ('Guest command failed: exit '+$process.ExitCode)}
  }finally{
    # Cooperative gateway close (stdin control only, never an HTTP administration route).
    if($gatewayStarted -and !$gateway.HasExited){try{$gateway.StandardInput.WriteLine('STOP');$gateway.StandardInput.Flush()}catch{}}
    try{if($started -and !$process.HasExited){$process.Kill($true);if(!$process.WaitForExit(5000)){throw 'Server tree shutdown not confirmed; operator intervention required'}}}
    finally{
      try{if($gatewayStarted -and !$gateway.HasExited){if(!$gateway.WaitForExit(2000)){$gateway.Kill($true);if(!$gateway.WaitForExit(5000)){throw 'Gateway shutdown not confirmed; operator intervention required'}}}}
      finally{if($gateway){$gateway.Dispose()};$log.Dispose();$process.Dispose()}
    }
  }
  # Main-process checks are not total-tree memory or OS network limits. Reviewer must qualify both.
}
switch($Operation){
 'NativeAudit'{
   $rows=@();foreach($name in @('VCRUNTIME140.dll','VCRUNTIME140_1.dll')){$p=Join-Path 'C:\Windows\System32' $name;if(!(Test-Path -LiteralPath $p)){throw ('Guest prerequisite absent: '+$name)};$rows+=@{file=$name;sha256=(Get-BoundedSha256 $p);version=(Get-Item -LiteralPath $p).VersionInfo.FileVersion;trust='INDEPENDENT_REVIEW_REQUIRED'}}
   foreach($name in @('libvips-42.dll','libvips-cpp-8.18.7.dll','sharp-win32-x64-0.35.5.node')){[void](Assert-AdmittedFile (Join-Path $appRoot ('node_modules/@img/sharp-win32-x64/lib/'+$name)))}
   $p=Join-Path $evidenceParent 'native-audit.json';if(Test-Path -LiteralPath $p){throw 'Replay refused'};$rows|ConvertTo-Json|Set-Content -LiteralPath $p -Encoding utf8
 }
 'PrepareShim'{
   [void](Assert-AdmittedFile (Join-Path $appRoot 'node_modules/next/dist/bin/next'))
   $bin=Assert-GuestPath (Join-Path $appRoot 'node_modules/.bin');if(!(Test-Path -LiteralPath $bin)){New-Item -ItemType Directory -Path $bin|Out-Null}
   $shim=Join-Path $bin 'next.cmd';if(Test-Path -LiteralPath $shim){throw 'Existing shim cannot be overwritten'}
   $content="@echo off`r`nsetlocal`r`nif not exist `"$nodeExe`" exit /b 91`r`n`"$nodeExe`" `"%~dp0..\next\dist\bin\next`" %*`r`nexit /b %errorlevel%`r`n"
   [IO.File]::WriteAllText($shim,$content,[Text.ASCIIEncoding]::new());(Get-BoundedSha256 $shim)|Write-Output
 }
 'Typegen'{Assert-ApplicationAdmission;if(!$approval.nextTypegenCliReviewed){throw 'Next typegen command not independently reviewed'};Invoke-BoundedNode @((Join-Path $appRoot 'node_modules/next/dist/bin/next'),'typegen') 180}
 'Build'{
   Assert-ApplicationAdmission
   Assert-CesiumResources
   if(!$approval.shimAccepted -or !(Test-Path -LiteralPath (Join-Path $appRoot 'node_modules/.bin/next.cmd'))){throw 'Reviewed shim missing'}
   Invoke-BoundedNode @((Join-Path $nodeRoot 'node_modules/npm/bin/npm-cli.js'),'--offline','--no-audit','--no-fund','run','build') 600
   Assert-CesiumResources -Copied
   foreach($required in @('lib/asset-types.generated.json','public/cesium/Cesium.js','.next-phase1/BUILD_ID')){if(!(Test-Path -LiteralPath (Assert-GuestPath (Join-Path $appRoot $required)))){throw ('Missing guest-generated build output: '+$required)}}
   $declarations=Get-Content -LiteralPath (Join-Path $appRoot 'next-env.d.ts') -Raw
   foreach($m in [regex]::Matches($declarations,'["''](\./[^"'']+\.d\.ts)["'']')){if(!(Test-Path -LiteralPath (Assert-GuestPath (Join-Path $appRoot $m.Groups[1].Value)))){throw 'Next generated declaration unresolved; do not fabricate it'}}
 }
 'TypeScript'{Assert-ApplicationAdmission;Invoke-BoundedNode @((Join-Path $appRoot 'node_modules/typescript/bin/tsc'),'--project','tsconfig.json','--noEmit','--incremental','false') 300}
 'Start'{
   Assert-CesiumResources -Copied
   if(!$approval.productionBuildAccepted -or !$approval.gatewayImplementationAccepted -or !$approval.generatedBuildFiles -or $approval.generatedBuildFiles.Count -lt 3){throw 'Production build/gateway and generated-file manifest acceptance required'}
   $generatedNames=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
   foreach($entry in $approval.generatedBuildFiles){
     if($entry.path -notmatch '^(?:[.]next-phase1/[A-Za-z0-9_./\[\]-]+|public/cesium/[A-Za-z0-9_./-]+|lib/asset-types[.]generated[.]json|next-env[.]d[.]ts|package[.]json)$' -or $entry.path.Split('/') -contains '..' -or $entry.path.Split('/') -contains '.' -or $entry.path.Contains('//') -or !$generatedNames.Add($entry.path) -or $entry.sha256 -notmatch '^[a-f0-9]{64}$'){throw 'Invalid/duplicate generated build admission'}
     $p=Assert-GuestPath (Join-Path $appRoot $entry.path)
     if(!(Test-Path -LiteralPath $p -PathType Leaf)){throw 'Generated admission is not a regular file'}
     if((Get-BoundedSha256 $p) -ne $entry.sha256){throw 'Generated build changed'}
   }
   if($approval.generatedBuildFiles.path -notcontains '.next-phase1/BUILD_ID' -or $approval.generatedBuildFiles.path -notcontains 'package.json'){throw 'Missing build/package identity'}
   # Explicit loopback/port; unchanged production build and Next configuration.
   [void](Assert-AdmittedFile (Join-Path $appRoot 'node_modules/next/dist/bin/next'))
   Invoke-BoundedNode @((Join-Path $appRoot 'node_modules/next/dist/bin/next'),'start','--hostname','127.0.0.1','--port','3001') 900 -WithGateway
 }
 'GenerateFixtures'{Invoke-BoundedNode @((Join-Path $prepRoot 'generate-fixtures.mjs'),'--approval',$ApprovalFile) 120}
 'Gateway'{Invoke-BoundedNode @((Join-Path $prepRoot 'synthetic-gateway.mjs'),'--approval',$ApprovalFile) 900}
 'VerifyDenials'{Invoke-BoundedNode @((Join-Path $prepRoot 'verify-denials.mjs'),'--approval',$ApprovalFile) 30}
 'ObserveHomepage'{Invoke-BoundedNode @((Join-Path $prepRoot 'passive-homepage.mjs'),'--approval',$ApprovalFile) 180}
}
