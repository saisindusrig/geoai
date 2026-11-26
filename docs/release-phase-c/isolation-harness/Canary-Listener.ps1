# SOURCE ONLY. Separate signed approval required for each listener or local positive control.
# No service registration, firewall change, DNS, proxy, public bind or forwarding.
[CmdletBinding()]
param(
 [Parameter(Mandatory=$true)][ValidatePattern('^[a-f0-9]{32}$')][string]$Nonce,
 [Parameter(Mandatory=$true)][ValidateSet('host','guest')][string]$Side,
 [Parameter(Mandatory=$true)][ValidateSet('Serve','PositiveControl')][string]$Operation,
 [Parameter(Mandatory=$true)][ValidatePattern('^[a-f0-9]{64}$')][string]$ReviewerCertificateSha256,
 [switch]$Execute
)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
if(-not $Execute){throw 'DENY: separate listener execution approval required.'}
$root=if($Side -ceq 'host'){'D:\StruvoHostCanary\'+$Nonce}else{'C:\StruvoCanary\'+$Nonce}
if($PSCommandPath -cne ($root+'\tools\Canary-Listener.ps1')){throw 'DENY: unexpected admitted script path.'}
$paths=@(($root+'\control\listener-approval.json'),($root+'\control\listener-approval.p7s'),$PSCommandPath)
foreach($path in $paths){
 $cursor=$path.Substring(0,2)
 foreach($part in $path.Substring(3).Split('\')){if($part -notmatch '^[A-Za-z0-9_.-]+$' -or $part -in @('.','..')){throw 'DENY: path'};$cursor+='\'+$part;$entry=Get-Item -LiteralPath $cursor -Force;if(($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0){throw 'DENY: link'}}
 if($entry.PSIsContainer -or $entry.Length -gt 131072){throw 'DENY: input size/type'}
}
Add-Type -AssemblyName System.Security
$approvalBytes=[IO.File]::ReadAllBytes($paths[0]);$cms=[Security.Cryptography.Pkcs.SignedCms]::new([Security.Cryptography.Pkcs.ContentInfo]::new($approvalBytes),$true)
$cms.Decode([IO.File]::ReadAllBytes($paths[1]));$cms.CheckSignature($true)
if($cms.SignerInfos.Count -ne 1){throw 'DENY: reviewer signature'}
$sha=[Security.Cryptography.SHA256]::Create()
try{$pin=([BitConverter]::ToString($sha.ComputeHash($cms.SignerInfos[0].Certificate.RawData))).Replace('-','').ToLowerInvariant()}finally{$sha.Dispose()}
if($pin -cne $ReviewerCertificateSha256){throw 'DENY: reviewer certificate pin'}
$approval=[Text.Encoding]::UTF8.GetString($approvalBytes)|ConvertFrom-Json
if($approval.enabled -isnot [bool] -or -not $approval.enabled -or $approval.nonce -cne $Nonce -or $approval.side -cne $Side -or $Operation -cnotin $approval.operations -or $approval.script_sha256 -cne (Get-FileHash -LiteralPath $PSCommandPath -Algorithm SHA256).Hash.ToLowerInvariant()){throw 'DENY: operation binding'}
if($approval.media_hardlinks_acl_races_accepted -isnot [bool] -or -not $approval.media_hardlinks_acl_races_accepted -or $approval.operator_id -notmatch '^[A-Za-z0-9_-]{1,64}$' -or $approval.reviewer_id -notmatch '^[A-Za-z0-9_-]{1,64}$' -or $approval.operator_id -ceq $approval.reviewer_id){throw 'UNQUALIFIED: independent admission'}
$now=[DateTimeOffset]::UtcNow;$issued=[DateTimeOffset]::Parse($approval.issued_utc);$expires=[DateTimeOffset]::Parse($approval.expires_utc)
if($issued -gt $now -or $expires -le $now -or ($expires-$issued).TotalMinutes -gt 10){throw 'DENY: expiry'}
$ip=[Net.IPAddress]::Parse($approval.ipv4)
if($ip.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork -or $approval.ipv4 -cne $ip.ToString()){throw 'DENY: canonical numeric IPv4 only'}
$bytes=$ip.GetAddressBytes();$private=$bytes[0] -eq 10 -or ($bytes[0] -eq 172 -and $bytes[1] -ge 16 -and $bytes[1] -le 31) -or ($bytes[0] -eq 192 -and $bytes[1] -eq 168)
if(($Side -ceq 'guest' -and $ip.ToString() -cne '127.0.0.1') -or ($Side -ceq 'host' -and -not $private)){throw 'DENY: endpoint outside synthetic contract'}
$port=if($Side -ceq 'host'){49170}else{49171}
if($approval.port -ne $port -or $approval.duration_seconds -ne 30 -or $approval.max_connections -ne 8){throw 'DENY: listener limits'}
$marker=[Text.Encoding]::ASCII.GetBytes($Nonce);$verified=0;$rejected=0;$clock=[Diagnostics.Stopwatch]::StartNew()
function Exchange-Nonce([Net.Sockets.TcpClient]$Client,[bool]$SendFirst){
 $Client.ReceiveTimeout=250;$Client.SendTimeout=250;$stream=$Client.GetStream()
 if($SendFirst){$stream.Write($marker,0,32)}
 $buffer=New-Object byte[] 32;$received=0;$budget=[Diagnostics.Stopwatch]::StartNew()
 while($received -lt 32 -and $budget.ElapsedMilliseconds -lt 500){$n=$stream.Read($buffer,$received,32-$received);if($n -le 0){return $false};$received+=$n}
 if($received -ne 32 -or [Text.Encoding]::ASCII.GetString($buffer) -cne $Nonce){return $false}
 if(-not $SendFirst){$stream.Write($marker,0,32)}
 return $true
}
if($Operation -ceq 'PositiveControl'){
 $client=[Net.Sockets.TcpClient]::new()
 try{$task=$client.ConnectAsync($ip,$port);if(-not $task.Wait(500)){throw 'bounded connect timeout'};if(Exchange-Nonce $client $true){$verified++}else{$rejected++}}catch{$rejected++}finally{$client.Close()}
}else{
 $listener=[Net.Sockets.TcpListener]::new($ip,$port)
 try{$listener.Start(8);while($clock.Elapsed.TotalSeconds -lt 30 -and ($verified+$rejected) -lt 8){if(-not $listener.Pending()){[Threading.Thread]::Sleep(10);continue};$client=$listener.AcceptTcpClient();try{if(Exchange-Nonce $client $false){$verified++}else{$rejected++}}catch{$rejected++}finally{$client.Close()}}}finally{$listener.Stop()}
}
[ordered]@{schema_version=1;run_id=$Nonce;side=$Side;operation=$Operation;observed_utc=[DateTimeOffset]::UtcNow.ToString('o');verified_nonce_exchanges=$verified;rejected_exchanges=$rejected;duration_ms=$clock.ElapsedMilliseconds;outcome=$(if($verified -gt 0 -and $rejected -eq 0){'PASS'}else{'UNQUALIFIED'});scope='SYNTHETIC_ENDPOINT_ONLY_NOT_NETWORK_ISOLATION'}|ConvertTo-Json -Compress
