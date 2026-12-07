@echo off
chcp 65001 >nul
cd /d "%~dp0"
set CF=%LOCALAPPDATA%\Programs\cloudflared\cloudflared.exe
if not exist "%CF%" (
  echo 未找到 cloudflared，请先安装：%CF%
  pause
  exit /b 1
)
echo 检查本地服务...
powershell -NoProfile -Command "try{(Invoke-WebRequest 'http://127.0.0.1:8000/api/health' -TimeoutSec 4).StatusCode|Out-Null;Write-Host ' 本地服务正常' -ForegroundColor Green}catch{Write-Host ' 本地 8000 端口没起来，先双击 启动服务.bat' -ForegroundColor Red;exit 1}"
if errorlevel 1 pause & exit /b 1

del /q cf.log 2>nul
echo 正在建立 Cloudflare 隧道（约 15 秒）...
start "" /min cmd /c ""%CF%" tunnel --url http://127.0.0.1:8000 --protocol http2 --no-autoupdate --logfile cf.log"
timeout /t 15 >nul
powershell -NoProfile -Command "$m=Select-String -Path 'cf.log' -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' -ErrorAction SilentlyContinue | Select-Object -Last 1; if($m){$u=$m.Matches[0].Value; Set-Clipboard $u; Write-Host ''; Write-Host ('  公网地址  ' + $u) -ForegroundColor Green; Write-Host '  已复制到剪贴板，手机可直接打开' -ForegroundColor DarkGray; Write-Host '  注意：这个地址每次重启都会变' -ForegroundColor DarkGray; Write-Host ''} else {Write-Host ' 未取到地址，看 cf.log' -ForegroundColor Red}}"
pause
