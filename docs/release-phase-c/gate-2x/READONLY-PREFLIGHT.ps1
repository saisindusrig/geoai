# Audit transcript of the two read-only PowerShell probes executed for Gate 2X.
# Saved after inspection; this file was not itself executed. No app/container/VM
# start, external executable, credential read, protected-path probe or feature change.

$commands = foreach ($name in @('docker','podman','wsl','WindowsSandbox','Get-VM','Get-WindowsOptionalFeature')) {
    $found = Get-Command $name -ErrorAction SilentlyContinue
    [pscustomobject]@{
        command=$name; available=[bool]$found
        kind=if($found){[string]$found.CommandType}else{$null}
        path=if($found){[string]$found.Source}else{$null}
    }
}
$commands | ConvertTo-Json
$services = foreach ($name in @('vmcompute','vmms','com.docker.service','LxssManager','WslService','hns')) {
    $service = Get-Service -Name $name -ErrorAction SilentlyContinue
    [pscustomobject]@{
        service=$name; present=[bool]$service
        status=if($service){[string]$service.Status}else{$null}
    }
}
$services | ConvertTo-Json
[pscustomobject]@{
    powershell=$PSVersionTable.PSVersion.ToString(); edition=$PSVersionTable.PSEdition
    process64bit=[Environment]::Is64BitProcess; os64bit=[Environment]::Is64BitOperatingSystem
    administrator=([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
} | ConvertTo-Json

$wslKey='HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss'
$registered=@()
if(Test-Path -LiteralPath $wslKey){
    foreach($key in Get-ChildItem -LiteralPath $wslKey){
        $properties=Get-ItemProperty -LiteralPath $key.PSPath
        $registered += [pscustomobject]@{distribution=$properties.DistributionName;version=$properties.Version}
    }
}
[pscustomobject]@{registeredDistributionCount=$registered.Count;distributions=$registered} | ConvertTo-Json -Depth 4
try {
    $vms=@(Get-VM -ErrorAction Stop)
    [pscustomobject]@{hyperVInventory='accessible';count=$vms.Count;running=@($vms | Where-Object State -eq 'Running').Count} | ConvertTo-Json
} catch {
    [pscustomobject]@{
        hyperVInventory='unavailable';exceptionType=$_.Exception.GetType().FullName
        category=[string]$_.CategoryInfo.Category;errorId=$_.FullyQualifiedErrorId
    } | ConvertTo-Json
}
[pscustomobject]@{
    sandboxBinaryPresent=(Test-Path -LiteralPath 'C:\Windows\System32\WindowsSandbox.exe')
    hyperVAdministratorsRole=([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole('S-1-5-32-578')
} | ConvertTo-Json
