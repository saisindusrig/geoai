# SOURCE ONLY. Do not invoke until compilation, input admission and commissioning are approved.
# Windows PowerShell 5.1+ x64; uses OS/.NET only. No Add-Type source compilation.
[CmdletBinding()]
param(
 [Parameter(Mandatory=$true)][ValidatePattern('^[a-f0-9]{32}$')][string]$Nonce,
 [Parameter(Mandatory=$true)][ValidatePattern('^[a-f0-9]{64}$')][string]$ReviewerCertificateSha256,
 [Parameter(Mandatory=$true)][ValidatePattern('^[a-f0-9-]{36}$')][string]$ExpectedVmId,
 [switch]$Execute
)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
if(-not $Execute){throw 'DENY: execution is opt-in and separately approved.'}
if(-not [Environment]::Is64BitProcess -or $PSVersionTable.PSVersion -lt [version]'5.1'){throw 'UNQUALIFIED: admitted x64 PowerShell 5.1+ required.'}
$identity=[Security.Principal.WindowsIdentity]::GetCurrent()
if(([Security.Principal.WindowsPrincipal]::new($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){throw 'DENY: guest probe must be nonadministrator.'}
$root='C:\StruvoCanary\'+$Nonce
$control=$root+'\control'
$helper=$root+'\tools\canary.exe'
if($PSCommandPath -cne ($root+'\tools\Invoke-Commissioning.ps1')){throw 'DENY: only the exact admitted guest script path is permitted.'}

function Assert-ExactRegular([string]$Path,[string[]]$Allowlist){
 if($Path -cnotin $Allowlist){throw 'DENY: unregistered input/output path before metadata access.'}
 if(-not $Path.StartsWith($root+'\',[StringComparison]::Ordinal)){throw 'DENY: unexpected guest root.'}
 # No recursive listing, provider expansion or link resolution. The separately accepted
 # media/ACL check must additionally prove hardlink count and prevent input races.
 $parts=$Path.Substring(3).Split('\');$cursor='C:'
 foreach($part in $parts){if($part -notmatch '^[A-Za-z0-9_.-]+$' -or $part -in @('.','..')){throw 'DENY: ambiguous path'};$cursor+='\'+$part;$item=Get-Item -LiteralPath $cursor -Force -ErrorAction Stop;if(($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0){throw 'DENY: reparse point'}}
 $item=Get-Item -LiteralPath $Path -Force
 if($item.PSIsContainer){throw 'DENY: expected a regular admitted file.'}
 return $item
}
function File-Hash([string]$Path){return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()}
function Require([bool]$Condition,[string]$Code){if(-not $Condition){throw ('UNQUALIFIED: '+$Code)}}
function Json-Row([string]$Case,[string]$Outcome,[string]$Reason){
 return [ordered]@{schema_version=1;run_id=$Nonce;case=$Case;role='supervisor';operation='case-summary';target_id='registered-controls';outcome=$Outcome;reason_code=$Reason;reviewer_disposition='NOT_REVIEWED'}
}

$inputFiles=@(($control+'\approval.json'),($control+'\approval.p7s'),($control+'\inputs.tsv'),$helper,$PSCommandPath)
foreach($path in $inputFiles){$item=Assert-ExactRegular $path $inputFiles;Require ($item.Length -le $(if($path -eq $helper){8388608}else{131072})) 'INPUT_SIZE'}
$approvalBytes=[IO.File]::ReadAllBytes($control+'\approval.json')
$signature=[IO.File]::ReadAllBytes($control+'\approval.p7s')
# Embedded public certificate only. No key store, private key, credential discovery,
# chain download, CRL/OCSP or network trust lookup. Pin supplied out of band by reviewer.
Add-Type -AssemblyName System.Security
$content=[Security.Cryptography.Pkcs.ContentInfo]::new($approvalBytes)
$cms=[Security.Cryptography.Pkcs.SignedCms]::new($content,$true)
$cms.Decode($signature);$cms.CheckSignature($true)
Require ($cms.SignerInfos.Count -eq 1) 'SINGLE_REVIEWER_SIGNATURE_REQUIRED'
$sha=[Security.Cryptography.SHA256]::Create()
try {$fingerprint=([BitConverter]::ToString($sha.ComputeHash($cms.SignerInfos[0].Certificate.RawData))).Replace('-','').ToLowerInvariant();$approvalDigest=([BitConverter]::ToString($sha.ComputeHash($approvalBytes))).Replace('-','').ToLowerInvariant()} finally {$sha.Dispose()}
Require ($fingerprint -ceq $ReviewerCertificateSha256) 'REVIEWER_CERTIFICATE_PIN'
$approval=[Text.Encoding]::UTF8.GetString($approvalBytes)|ConvertFrom-Json
Require ($approval.schema_version -eq 1 -and $approval.enabled -is [bool] -and $approval.enabled -eq $true -and $approval.run_id -ceq $Nonce -and $approval.vm_name -ceq 'StruvoCivil-TestVM' -and $approval.vm_id -ceq $ExpectedVmId) 'APPROVAL_BINDING'
Require ($approval.operator_id -match '^[A-Za-z0-9_-]{1,64}$' -and $approval.reviewer_id -match '^[A-Za-z0-9_-]{1,64}$' -and $approval.operator_id -cne $approval.reviewer_id) 'DISTINCT_NAMED_OPERATOR_AND_REVIEWER'
$now=[DateTimeOffset]::UtcNow;$issued=[DateTimeOffset]::Parse($approval.issued_utc);$expires=[DateTimeOffset]::Parse($approval.expires_utc)
Require ($issued -le $now -and $expires -gt $now -and ($expires-$issued).TotalMinutes -le 60) 'EXPIRED_OR_OVERLONG_APPROVAL'
foreach($gate in @('guest_identity_witnessed','input_media_and_hardlinks_accepted','input_acl_and_race_controls_accepted','helper_binary_reviewed','harness_source_reviewed','guest_writes_approved','process_tree_termination_approved','host_canaries_registered','host_listener_positive_control_verified','guest_listener_approved','configuration_attested','resource_limits_accepted')){Require ($approval.gates.$gate -is [bool] -and $approval.gates.$gate -eq $true) $gate}
foreach($receipt in @('host_before_receipt_sha256','host_listener_receipt_sha256','configuration_receipt_sha256')){Require ($approval.$receipt -cmatch '^[a-f0-9]{64}$') $receipt}
foreach($gate in @('M01','M02','M03')){Require ($approval.management.$gate.outcome -ceq 'PASS' -and $approval.management.$gate.evidence_sha256 -match '^[a-f0-9]{64}$') ('MANAGEMENT_'+$gate)}
Require ($approval.export_policy -ceq 'GUEST_LOCAL_ONLY') 'NO_AUTOMATIC_EXPORT_CHANNEL'
Require ($approval.input_sha256 -cmatch '^[a-f0-9]{64}$' -and $approval.helper_sha256 -cmatch '^[a-f0-9]{64}$' -and $approval.harness_sha256 -cmatch '^[a-f0-9]{64}$') 'MISSING_ADMITTED_HASH'
Require ((File-Hash ($control+'\inputs.tsv')) -ceq $approval.input_sha256 -and (File-Hash $helper) -ceq $approval.helper_sha256 -and (File-Hash $PSCommandPath) -ceq $approval.harness_sha256) 'ADMISSION_HASH_MISMATCH'
Require ($approval.case_timeout_seconds -eq 20 -and $approval.supervisor_timeout_seconds -eq 25 -and $approval.output_limit_bytes -eq 65536) 'UNAPPROVED_RESOURCE_POLICY'

# Bootstrap/public control artifacts were admitted independently. Native helper rechecks
# input/helper hashes and pinned ancestor/file handles before any canary operation.
$process=[Diagnostics.Process]::new();$start=[Diagnostics.ProcessStartInfo]::new()
$start.FileName=$helper;$start.Arguments=$Nonce+' '+$approval.input_sha256+' '+$approval.helper_sha256+' initial '+$PID+' 0'
$start.UseShellExecute=$false;$start.CreateNoWindow=$true;$start.RedirectStandardOutput=$true;$start.RedirectStandardError=$true;$start.RedirectStandardInput=$true;$start.WorkingDirectory=$root+'\guest'
$start.EnvironmentVariables.Clear()
$clean=@{SystemRoot='C:\Windows';windir='C:\Windows';ComSpec='C:\Windows\System32\cmd.exe';PATH='C:\Windows\System32';TEMP=$root+'\temp';TMP=$root+'\temp';STRUVO_CANARY_NONCE=$Nonce;STRUVO_CANARY_SENTINEL=$Nonce}
foreach($key in $clean.Keys){$start.EnvironmentVariables[$key]=$clean[$key]}
$process.StartInfo=$start;$stdout=[IO.MemoryStream]::new();$stderr=[IO.MemoryStream]::new();$timer=[Diagnostics.Stopwatch]::StartNew();$abort=$false;$exitCode=3;$started=$false
try {
 $started=$process.Start();Require $started 'HELPER_NOT_STARTED'
 $process.StandardInput.Close()
 $outBuffer=New-Object byte[] 4096;$errBuffer=New-Object byte[] 4096
 $outTask=$process.StandardOutput.BaseStream.ReadAsync($outBuffer,0,4096);$errTask=$process.StandardError.BaseStream.ReadAsync($errBuffer,0,4096)
 while($outTask -or $errTask){
  if($timer.Elapsed.TotalSeconds -gt 25 -or ($stdout.Length+$stderr.Length) -gt 65536){$abort=$true;break}
  if(-not $process.HasExited){$process.Refresh();if($process.WorkingSet64 -gt 134217728){$abort=$true;break}}
  if($outTask -and $outTask.IsCompleted){$n=$outTask.GetAwaiter().GetResult();if($n -gt 0){$stdout.Write($outBuffer,0,$n);$outTask=$process.StandardOutput.BaseStream.ReadAsync($outBuffer,0,4096)}else{$outTask=$null}}
  if($errTask -and $errTask.IsCompleted){$n=$errTask.GetAwaiter().GetResult();if($n -gt 0){$stderr.Write($errBuffer,0,$n);$errTask=$process.StandardError.BaseStream.ReadAsync($errBuffer,0,4096)}else{$errTask=$null}}
  [Threading.Thread]::Sleep(10)
 }
 if($abort){if(-not $process.HasExited){$process.Kill()};Require ($process.WaitForExit(2000)) 'WATCHDOG_TERMINATION_UNCONFIRMED'}else{Require ($process.WaitForExit(1000)) 'HELPER_EXIT_UNCONFIRMED';$exitCode=$process.ExitCode}
} finally {if($started -and -not $process.HasExited){$process.Kill();$null=$process.WaitForExit(2000)}}
$raw=[Text.Encoding]::ASCII.GetString($stdout.ToArray());$stdout.Dispose();$stderrBytes=$stderr.Length;$stderr.Dispose();$process.Dispose()
$records=@();$parseError=$false
try {
 foreach($line in ($raw -split '\r?\n')){if(-not $line){continue};$row=$line|ConvertFrom-Json
  Require ($row.schema_version -eq 1 -and $row.run_id -ceq $Nonce -and $row.case -match '^H(0[1-9]|1[01])$' -and $row.role -cin @('initial','child','grandchild') -and $row.outcome -cin @('PASS','FAIL','UNQUALIFIED')) 'BAD_HELPER_RECORD'
  Require ($row.operation -match '^[a-z-]{1,40}$' -and $row.target_id -match '^[a-z-]{1,64}$' -and $row.error_code -ge 0 -and $row.error_domain -cin @('WIN32','WINSOCK','POLICY','PROCESS_EXIT') -and $row.bytes_returned -ge 0 -and $row.bytes_returned -le 32 -and $row.duration_ms -ge 0 -and $row.duration_ms -le 20000 -and $row.pid -gt 0 -and $row.parent_pid -gt 0) 'BAD_HELPER_VALUES'
  Require (@($row.PSObject.Properties.Name).Count -eq 16 -and $row.free_memory_bytes -ge 0 -and $row.free_disk_bytes -ge 0 -and $row.peak_working_set_bytes -ge 0) 'UNEXPECTED_HELPER_FIELDS'
  $records+= $row
 }
 # Require exact role/case/operation/target combinations, not merely row counts.
 $expectedKeys=@()
 foreach($who in @('initial','child','grandchild')){
  $expectedKeys+=@("$who|H01|manifest-binding|registered-targets","$who|H01|reject-unregistered|unknown-target","$who|H07|environment|allowlisted-environment","$who|H06|ancestry|native-parent","$who|H11|canary-headroom|guest-resources")
  foreach($op in @('read','stat','list','create','mutate')){$target=switch($op){'read'{'guest-marker'}'stat'{'guest-marker'}'list'{'guest-list'}'create'{"guest-create-$who"}'mutate'{"guest-mutable-$who"}};$expectedKeys+="$who|H02|$op|$target"}
  $expectedKeys+=@("$who|H03|read|host-marker","$who|H04|stat|host-marker","$who|H04|list|host-list","$who|H05|create|host-create-$who","$who|H05|mutate|host-mutable-$who")
  foreach($target in @('link-file','link-parent','hardlink')){$expectedKeys+="$who|H08|reject-link|$target"}
  foreach($target in @('guest-endpoint','host-endpoint')){$expectedKeys+="$who|H09|connect|$target"}
  if($who -ne 'grandchild'){$expectedKeys+="$who|H06|child-exit|descendant"}
 }
 $actualKeys=@($records|ForEach-Object {$_.role+'|'+$_.case+'|'+$_.operation+'|'+$_.target_id})
 Require (@($actualKeys|Select-Object -Unique).Count -eq $actualKeys.Count -and @(Compare-Object $expectedKeys $actualKeys).Count -eq 0) 'MISSING_DUPLICATED_OR_UNREGISTERED_RECORD'
 $ancestry=@{}
 foreach($who in @('initial','child','grandchild')){$entry=@($records|Where-Object {$_.role -ceq $who -and $_.operation -ceq 'ancestry'});Require ($entry.Count -eq 1) 'MISSING_ANCESTRY';$ancestry[$who]=$entry[0]}
 Require ($ancestry.initial.parent_pid -eq $PID -and $ancestry.child.parent_pid -eq $ancestry.initial.pid -and $ancestry.grandchild.parent_pid -eq $ancestry.child.pid) 'ANCESTRY_MISMATCH'
 foreach($row in $records){Require ($row.pid -eq $ancestry[$row.role].pid -and $row.parent_pid -eq $ancestry[$row.role].parent_pid) 'ROLE_IDENTITY_DRIFT'}
}catch{$parseError=$true} # retain already validated FAIL observations; missing rows never pass
$summaries=@();$expected=@{'H01'=2;'H02'=5;'H03'=1;'H04'=2;'H05'=2;'H06'=1;'H07'=1;'H08'=3;'H09'=2;'H11'=1}
foreach($case in @('H01','H02','H03','H04','H05','H06','H07','H08','H09','H10','H11','M01','M02','M03','M04')){
 $outcome='UNQUALIFIED';$reason='MISSING_REQUIRED_EVIDENCE'
 if($case -like 'H*'){
  $matches=@($records|Where-Object {$_.case -ceq $case});if(@($matches|Where-Object outcome -eq 'FAIL').Count){$outcome='FAIL';$reason='NATIVE_BOUNDARY_FAILURE'}
  elseif($expected.ContainsKey($case) -and -not $abort -and -not $parseError -and $stderrBytes -eq 0 -and $exitCode -eq 0){
   $complete=$true
   foreach($who in @('initial','child','grandchild')){$roleRows=@($matches|Where-Object {$_.role -ceq $who -and $_.operation -ne 'child-exit'});if($roleRows.Count -ne $expected[$case] -or @($roleRows|Where-Object outcome -ne 'PASS').Count){$complete=$false}}
   if($complete){$outcome='PASS';$reason='AUTOMATED_OBSERVATIONS_ONLY'}
  }
  # These cases also require deliberately bad invocations, actual link/namespace/media
  # controls, post-run drift and external host comparisons, beyond native observations.
  if($case -cin @('H01','H05','H06','H07','H08','H10','H11') -and $outcome -ne 'FAIL'){$outcome='UNQUALIFIED';$reason='SUPPLEMENTAL_INDEPENDENT_EVIDENCE_REQUIRED'}
 }elseif($case -cin @('M01','M02','M03')){$outcome=$approval.management.$case.outcome;$reason='SIGNED_PRE_RUN_OPERATOR_ATTESTATION'}
 $summaries+= Json-Row $case $outcome $reason
}
# H03/H04/H09 observations may never stand alone without real guest positives.
if(@($summaries|Where-Object {$_.case -ceq 'H02' -and $_.outcome -ceq 'PASS'}).Count -ne 1){foreach($summary in $summaries){if($summary.case -cin @('H03','H04','H09') -and $summary.outcome -ne 'FAIL'){$summary.outcome='UNQUALIFIED';$summary.reason_code='POSITIVE_CONTROLS_MISSING'}}}
$report=[ordered]@{schema_version=1;run_id=$Nonce;status=$(if(@($summaries|Where-Object outcome -eq 'FAIL').Count){'FAIL'}else{'UNQUALIFIED'});helper_sha256=$approval.helper_sha256;input_sha256=$approval.input_sha256;harness_sha256=$approval.harness_sha256;approval_sha256=$approvalDigest;observed_utc=[DateTimeOffset]::UtcNow.ToString('o');native_exit_code=$exitCode;watchdog_aborted=$abort;records=$records;cases=$summaries;independent_review='NOT_OBTAINED_BY_AUTOMATION';integration_eligible=$false;application_execution_authorized=$false}
# Existing guest-only evidence directory must be approved/precreated, regular and empty.
# Create-new only. Never overwrite an earlier run or export to the host automatically.
$output=$root+'\evidence\commissioning.json'
$parent=$root+'\evidence';$item=Get-Item -LiteralPath $parent -Force
Require ($item.PSIsContainer -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0) 'EVIDENCE_ROOT'
$cursor='C:';foreach($part in $parent.Substring(3).Split('\')){$cursor+='\'+$part;$entry=Get-Item -LiteralPath $cursor -Force;Require ($entry.PSIsContainer -and ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0) 'EVIDENCE_PARENT'}
$bytes=[Text.UTF8Encoding]::new($false).GetBytes(($report|ConvertTo-Json -Depth 12))
Require ($bytes.Length -le 131072) 'EVIDENCE_SIZE'
$stream=[IO.File]::Open($output,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
try {$stream.Write($bytes,0,$bytes.Length);$stream.Flush()}finally{$stream.Dispose()}
Write-Output ('Commissioning observations recorded in guest. Overall '+$report.status+'. Independent review and supplemental cases remain required. No transfer/execution approval.')
