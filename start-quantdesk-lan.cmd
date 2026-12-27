@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title QuantDesk V3.1 LAN - Mobile Access
echo Starting QuantDesk in LAN mode for the packaged mobile app...
echo Phone and PC must be on the same Wi-Fi. Do NOT expose this port to the public internet.
echo If QuantDesk is already running in local-only mode, close that window first (Ctrl+C), then run this LAN launcher again.
echo The console will show: http://^<PC-LAN-IP^>:8765
call "%~dp0start-quantdesk.cmd" --lan
