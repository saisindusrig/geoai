param(
  [ValidateSet("staged", "working")]
  [string]$Mode = "staged"
)

$ErrorActionPreference = "Stop"

# 1. Verify origin URL is safe (GitHub HTTPS or SSH, no embedded credentials)
$origin = (git --no-pager remote get-url origin 2>$null)
if (-not $origin) {
  Write-Host "BLOCKED: Git remote 'origin' is missing."
  exit 1
}
if (($origin -notmatch '^https://github\.com/') -and ($origin -notmatch '^git@github\.com:')) {
  Write-Host "BLOCKED: unexpected origin URL: $origin"
  exit 1
}
if ($origin -match '://[^/@]+:[^/@]+@') {
  Write-Host "BLOCKED: origin URL contains embedded credentials."
  exit 1
}

# 2. Sensitive file blocklist (additions/modifications; deletions allowed)
$blockedFilePattern = '(?i)(^|/)(\.env($|\.(?!example$))|.*\.(pem|key|p12|pfx|db|db-shm|db-wal|db-journal|sqlite|sqlite-shm|sqlite-wal|sqlite3|sqlite3-shm|sqlite3-wal|log)$|.*(service-account|adminsdk|credentials).*\.json$)'

# 3. High-confidence secret content patterns (never print matched values)
$secretPatterns = @(
  @{ Name = "Google/Gemini API key"; Regex = 'AIza[0-9A-Za-z_-]{35}' },
  @{ Name = "Google AQ API key"; Regex = 'AQ\.[0-9A-Za-z_-]{25,}' },
  @{ Name = "Provider sk key"; Regex = '\bsk-[A-Za-z0-9_-]{20,}' },
  @{ Name = "GitHub token"; Regex = '\b(gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{22,})\b' },
  @{ Name = "AWS access key"; Regex = '\bAKIA[0-9A-Z]{16}\b' },
  @{ Name = "Slack token"; Regex = '\bxox[baprs]-[0-9A-Za-z-]{10,}\b' },
  @{ Name = "Private key block"; Regex = '-----BEGIN (RSA |EC |DSA |OPENSSH |PGP |)PRIVATE KEY-----' }
)

$failed = $false

if ($Mode -eq "staged") {
  $files = @(git --no-pager diff --cached --name-only --diff-filter=ACMRTUXB)
  $diffLines = @(git --no-pager diff --cached --unified=0 --no-color -- ':(exclude)*.test.*' ':(exclude)*.spec.*')
} else {
  $trackedModified = @(git --no-pager diff HEAD --name-only --diff-filter=ACMRTUXB)
  $untracked = @(git --no-pager ls-files --others --exclude-standard)
  $files = @($trackedModified + $untracked | Where-Object { $_ } | Sort-Object -Unique)
  $diffLines = @(git --no-pager diff HEAD --unified=0 --no-color -- ':(exclude)*.test.*' ':(exclude)*.spec.*')
}

foreach ($f in $files) {
  if (-not $f) { continue }
  if ($f -match $blockedFilePattern -and $f -notmatch '(?i)\.test\.') {
    Write-Host "BLOCKED sensitive file: $f"
    Write-Host "  To unstage: git restore --staged -- `"$f`""
    if ($f -match '(?i)\.(db-shm|db-wal|db-journal|sqlite.*-shm|sqlite.*-wal)$') {
      Write-Host "  If already tracked from earlier, untrack without deleting locally: git rm --cached -- `"$f`""
    }
    $failed = $true
  }
}

$currentFile = ""
foreach ($line in $diffLines) {
  if ($line -match '^\+\+\+ b/(.*)$') {
    $currentFile = $Matches[1]
    continue
  }
  if ($line -match '^\+[^\+]') {
    $content = $line.Substring(1)
    foreach ($p in $secretPatterns) {
      if ($content -match $p.Regex) {
        Write-Host "BLOCKED secret pattern ($($p.Name)) in: $currentFile"
        $failed = $true
      }
    }
  }
}

if ($Mode -ne "staged") {
  $binarySkip = '(?i)(\.test\.|\.spec\.|\.(png|jpg|jpeg|webp|gif|ico|webm|mp4|pdf|woff2?)$)'
  foreach ($f in $untracked) {
    if (-not $f -or $f -match $binarySkip) { continue }
    if (Test-Path -LiteralPath $f -PathType Leaf) {
      $raw = Get-Content -LiteralPath $f -Raw -ErrorAction SilentlyContinue
      if ($raw) {
        foreach ($p in $secretPatterns) {
          if ($raw -match $p.Regex) {
            Write-Host "BLOCKED secret pattern ($($p.Name)) in untracked file: $f"
            $failed = $true
          }
        }
      }
    }
  }
}

if ($failed) {
  exit 1
}

Write-Host "Security scan passed (0 blocked files, 0 secret patterns)."
exit 0
