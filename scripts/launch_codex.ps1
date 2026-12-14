# Launch OpenAI Codex CLI with the detected local proxy.
# ASCII only: Windows PowerShell 5.1 reads .ps1 as ANSI.

$node = Join-Path $env:LOCALAPPDATA 'Programs\node'
$env:PATH = "$node;$env:PATH"

$candidates = @(
  @{ Port = 7897;  Url = 'http://127.0.0.1:7897' },
  @{ Port = 7890;  Url = 'http://127.0.0.1:7890' },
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
} else {
  Write-Host '  [!] No local proxy. api.openai.com is unreachable without one.' -ForegroundColor Yellow
  Write-Host ''
}

Write-Host '============================================================'
Write-Host ('  Codex CLI   dir: ' + (Get-Location).Path)
Write-Host ('  proxy: ' + $(if ($proxy) { $proxy } else { 'none detected' }))
Write-Host '============================================================'
Write-Host ''

& (Join-Path $node 'codex.cmd') @args
exit $LASTEXITCODE
