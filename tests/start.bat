@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title ClipCut v1.3.4
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" (
  where py >nul 2>&1
  if errorlevel 1 (
    python -m venv .venv
  ) else (
    py -3 -m venv .venv
  )
  if errorlevel 1 goto fail
)
set "PATH=%CD%\.venv\Scripts;%PATH%"
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import flask, requests, waitress, yt_dlp, static_ffmpeg, shutil; assert shutil.which('node') or shutil.which('deno')" >nul 2>&1
if errorlevel 1 (
  "%PY%" -m pip install --disable-pip-version-check -r requirements.txt
  if errorlevel 1 goto fail
)
"%PY%" -c "import yt_dlp, curl_cffi; from yt_dlp.extractor.youtube import YoutubeIE, YoutubeTabIE" >nul 2>&1
if errorlevel 1 (
  echo [ClipCut] yt-dlp ve ek paketler kuruluyor...
  "%PY%" -m pip install --force-reinstall --no-cache-dir "yt-dlp[default,curl-cffi]" --disable-pip-version-check --retries 1 --timeout 10
  if errorlevel 1 (
    "%PY%" -c "import yt_dlp; from yt_dlp.extractor.youtube import YoutubeIE, YoutubeTabIE" >nul 2>&1
    if errorlevel 1 goto fail
    echo [ClipCut] Ek paketler indirilemedi. Kurulu yt-dlp ile devam ediliyor.
  )
)
"%PY%" -u app.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo ClipCut başlatılamadı. Python sürümünü, internet bağlantınızı ve 9000 numaralı bağlantı noktasını kontrol edin.
pause
exit /b 1
