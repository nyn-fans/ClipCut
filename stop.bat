@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
if not exist ".runtime\pid" (
  echo ClipCut bu klasörden çalışmıyor.
  exit /b 0
)
echo ClipCut durduruluyor (9000)...
echo stop>".runtime\stop"
powershell.exe -NoProfile -Command "$limit=(Get-Date).AddSeconds(315); while ((Test-Path -LiteralPath '.runtime\pid') -and (Get-Date) -lt $limit) { Start-Sleep -Milliseconds 250 }; if (Test-Path -LiteralPath '.runtime\pid') { Write-Error 'Kapanış doğrulanamadı. ClipCut konsolunu kontrol edin.'; exit 1 }; Write-Output 'ClipCut durduruldu.'"
exit /b %errorlevel%
