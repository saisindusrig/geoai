# PURE SOURCE CONTRACT: no filesystem, extraction, process or network operations.
# Must be dot-sourced only after separate source/execution approval.
function Test-CanaryMediaNames {
 param([Parameter(Mandatory=$true)][object[]]$Entries,[Parameter(Mandatory=$true)][string[]]$ApprovedPaths)
 $seen=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
 $approved=[Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
 foreach($name in $ApprovedPaths){if(-not $approved.Add($name)){return 'FAIL'}}
 if($Entries.Count -lt 1 -or $Entries.Count -gt 128 -or $Entries.Count -ne $approved.Count){return 'UNQUALIFIED'}
 foreach($entry in $Entries){
  if(-not $entry -or -not ($entry.PSObject.Properties.Name -ccontains 'path')){return 'UNQUALIFIED'}
  $path=$entry.path
  if($path -isnot [string] -or $path.Length -gt 240 -or $path -notmatch '^[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*$'){return 'FAIL'}
  foreach($part in $path.Split('/')){
   if($part -in @('.','..') -or $part.EndsWith('.') -or $part.Length -gt 80 -or $part -match '^(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])($|\.)'){return 'FAIL'}
  }
  if(-not $seen.Add($path) -or -not $approved.Contains($path)){return 'FAIL'}
  # Provenance of these measurements is independently qualified, never inferred
  # from names. No provider's LinkType property alone establishes hardlink safety.
  foreach($field in @('kind','size','sha256','reparse','link_count','volume_identity_attested')){if(-not ($entry.PSObject.Properties.Name -ccontains $field)){return 'UNQUALIFIED'}}
  if($entry.kind -cne 'REGULAR_FILE' -or $entry.reparse -isnot [bool] -or $entry.reparse -or $entry.link_count -ne 1){return 'FAIL'}
  if($entry.volume_identity_attested -isnot [bool] -or -not $entry.volume_identity_attested -or $entry.size -lt 0 -or $entry.size -gt 8388608 -or $entry.sha256 -cnotmatch '^[a-f0-9]{64}$'){return 'UNQUALIFIED'}
 }
 return 'PASS' # namespace/input-metadata policy only; NOT media integrity or VM isolation
}
