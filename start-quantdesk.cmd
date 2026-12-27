@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
title QuantDesk V3.1
rem Packaged EXE must run from an ASCII-only path: PyInstaller onefile fails to extract
rem when the exe path contains non-ASCII characters (e.g. a Chinese Windows user name).
rem Install a copy under C:\Users\Public\QuantDesk and launch that copy; data lives beside it.
if exist "dist\QuantDesk.exe" (
  set "PUBDIR=%PUBLIC%\QuantDesk"
  set "PUBEXE=!PUBDIR!\QuantDesk.exe"
  if not exist "!PUBDIR!" mkdir "!PUBDIR!" >nul 2>nul
  if not exist "!PUBEXE!" (
    copy /Y "dist\QuantDesk.exe" "!PUBEXE!" >nul
  ) else (
    xcopy /D /Y /Q "dist\QuantDesk.exe" "!PUBDIR!\" >nul
  )
  start "" "!PUBEXE!" %*
  exit /b 0
)
rem Fallback: run from Python source (requires Python 3.11+ and pip install -r requirements.txt).
set "PY=python"
where python >nul 2>nul
if errorlevel 1 (
  where py >nul 2>nul
  if errorlevel 1 (
    echo [ERROR] QuantDesk.exe was not found and Python 3.11+ is not installed.
    pause
    exit /b 1
  )
  set "PY=py -3"
)
echo Starting QuantDesk V3.1 from Python source at http://127.0.0.1:8765 ...
echo Keep this window open. Press Ctrl+C to stop the server.
start "" powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 2; Start-Process 'http://127.0.0.1:8765'"
%PY% -m quantdesk %*
if errorlevel 1 (
  echo.
  echo Server exited with an error. Check the messages above.
  pause
)
