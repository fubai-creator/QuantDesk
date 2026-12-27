@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title QuantDesk V3.6 - Public Remote Access (Tunnel + Access Token + Accounts)
echo Starting QuantDesk public remote mode: local backend + Cloudflare Tunnel + access token.
echo Keep this window open and the PC powered on/online. Press Ctrl+C to stop.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start_remote.ps1" %*
if errorlevel 1 (
  echo.
  echo Remote mode exited with an error. See messages above.
  pause
)
