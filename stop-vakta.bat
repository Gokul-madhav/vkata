@echo off
rem Stop every Vakta service and the ngrok tunnel. Your data (database, recordings) is kept.
setlocal
title Vakta - stopping
cd /d "%~dp0"

echo Stopping the ngrok tunnel (if running)...
taskkill /IM ngrok.exe /F >nul 2>&1

echo Stopping all services...
docker compose --profile tools --profile legacy down
if not %errorlevel%==0 (
  echo Docker did not respond. Is Docker Desktop running?
  pause
  exit /b 1
)

echo.
echo Vakta is stopped. Your data is kept. Start again with start-vakta.bat
pause
