@echo off
rem ============================================================
rem  Start everything for Vakta: Docker Desktop, all services,
rem  (optionally) the ngrok tunnel for real phone calls, and the
rem  new web app in your browser.  Double-click to run.
rem  Stop everything with stop-vakta.bat (your data is kept).
rem ============================================================
setlocal
title Vakta - starting
cd /d "%~dp0"

echo.
echo [1/4] Checking Docker...
docker info >nul 2>&1
if %errorlevel%==0 goto docker_ready

echo       Docker is not running. Starting Docker Desktop...
set "DD=%LOCALAPPDATA%\Programs\DockerDesktop\Docker Desktop.exe"
if not exist "%DD%" set "DD=%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
if not exist "%DD%" (
  echo       Could not find Docker Desktop. Please start it yourself, then run this again.
  goto fail
)
start "" "%DD%"
set /a tries=0
:wait_docker
timeout /t 5 /nobreak >nul
docker info >nul 2>&1
if %errorlevel%==0 goto docker_ready
set /a tries+=1
if %tries% geq 36 (
  echo       Docker did not start within 3 minutes.
  goto fail
)
echo       ...still waiting for Docker
goto wait_docker

:docker_ready
echo       Docker is running.

echo.
echo [2/4] Building and starting all services (first run can take a few minutes)...
rem The old web app may still hold the web address of the new one.
docker compose --profile legacy rm -sf web >nul 2>&1
docker compose up -d --build --wait
if not %errorlevel%==0 (
  echo.
  echo       Some services did not start. See the messages above,
  echo       or run:  docker compose ps   and   docker compose logs
  goto fail
)

echo.
echo [3/4] Real phone calls need the ngrok tunnel (Plivo must reach your laptop).
choice /C YN /T 15 /D Y /M "      Start the tunnel now? (No in 15 seconds)"
if errorlevel 2 goto open_browser
start "Vakta tunnel - keep open for phone calls" cmd /k python scripts\tunnel.py --write-env
echo       The tunnel opens in its own window. Keep that window open during calls.

:open_browser
echo.
echo [4/4] Opening the web app...
start "" http://localhost:5174

echo.
echo ============================================================
echo  Vakta is running.
echo    Web app       http://localhost:5174
echo    API docs      http://localhost:8000/api/v1/docs
echo    Storage       http://localhost:9001   (MinIO console)
echo  To stop everything: double-click stop-vakta.bat
echo ============================================================
echo.
pause
exit /b 0

:fail
echo.
pause
exit /b 1
