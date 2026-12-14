# Launch Claude Code for this project.
# ASCII only: Windows PowerShell 5.1 reads .ps1 as ANSI, so avoid non-ASCII text here.

$node = Join-Path $env:LOCALAPPDATA 'Programs\node'
$git  = Join-Path $env:LOCALAPPDATA 'Programs\PortableGit'
$keyFile = Join-Path (Split-Path -Parent $PSScriptRoot) 'deepseek_key.txt'

$env:PATH = "$node;$git\bin;$env:PATH"
$env:CLAUDE_CODE_GIT_BASH_PATH = Join-Path $git 'bin\bash.exe'

# --- detect a local proxy ---
$candidates = @(
  @{ Port = 7890;  Url = 'http://127.0.0.1:7890' },
  @{ Port = 7897;  Url = 'http://127.0.0.1:7897' },
  @{ Port = 7891;  Url = 'http://127.0.0.1:7891' },
  @{ Port = 10808; Url = 'socks5://127.0.0.1:10808' },
  @{ Port = 2080;  Url = 'http://127.0.0.1:2080' }
)
$proxy = $null
foreach ($c in $candidates) {
  $client = New-Object System.Net.Sockets.TcpClient
  try {
    $iar = $client.BeginConnect('127.0.0.1', $c.Port, $null, $null)
    if ($iar.AsyncWaitHandle.WaitOne(400) -and $client.Connected) {
      $proxy = $c.Url
      break
    }
  } catch { }
  finally { $client.Close() }
}

if ($proxy) {
  $env:HTTPS_PROXY = $proxy
  $env:HTTP_PROXY  = $proxy
  $env:ALL_PROXY   = $proxy
}

# --- choose backend ---
if (Test-Path $keyFile) {
  $key = (Get-Content -LiteralPath $keyFile -Raw).Trim()
  if ($key) {
    $env:ANTHROPIC_BASE_URL   = 'https://api.deepseek.com/anthropic'
    $env:ANTHROPIC_AUTH_TOKEN = $key
    $env:ANTHROPIC_MODEL = 'deepseek-flash[1m]'
    $env:ANTHROPIC_DEFAULT_OPUS_MODEL = 'deepseek-flash[1m]'
    $env:ANTHROPIC_DEFAULT_SONNET_MODEL = 'deepseek-flash[1m]'
    $env:ANTHROPIC_DEFAULT_HAIKU_MODEL = 'deepseek-flash'
    $env:CLAUDE_CODE_SUBAGENT_MODEL = 'deepseek-flash'
    $env:CLAUDE_CODE_EFFORT_LEVEL = 'max'
    $backend = 'DeepSeek (Anthropic-compatible endpoint)'
  } else {
    Write-Host '  deepseek_key.txt is empty - delete it or put your key inside.' -ForegroundColor Red
    exit 1
  }
} else {
  $backend = 'Anthropic official'
  if (-not $proxy) {
    Write-Host '  [!] No local proxy found. The official endpoint returns 403 from CN IPs.' -ForegroundColor Yellow
    Write-Host '      Start your proxy client first, or create deepseek_key.txt to switch backend.' -ForegroundColor Yellow
    Write-Host ''
  }
}

Write-Host '============================================================'
Write-Host ('  Claude Code   dir: ' + (Get-Location).Path)
Write-Host ('  proxy:   ' + $(if ($proxy) { $proxy } else { 'none detected' }))
Write-Host ('  backend: ' + $backend)
Write-Host '============================================================'
Write-Host ''

$claude = Join-Path $node 'claude.cmd'
& $claude @args
exit $LASTEXITCODE
