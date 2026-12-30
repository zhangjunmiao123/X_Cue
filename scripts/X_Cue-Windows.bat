@echo off
setlocal
title X_Cue 0.8.11
set "PS_EXE=powershell.exe"
where pwsh.exe >nul 2>nul
if not errorlevel 1 (
    set "PS_EXE=pwsh.exe"
)
if exist "%~dp0..\pyproject.toml" (
    cd /d "%~dp0.."
)
if exist "%~dp0install.ps1" (
    "%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
) else if exist ".\scripts\install.ps1" (
    "%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -File ".\scripts\install.ps1" %*
) else (
    "%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; irm https://raw.githubusercontent.com/zhangjunmiao123/X_Cue/main/scripts/install.ps1 -TimeoutSec 25 | iex"
)
if errorlevel 1 (
    echo.
    echo [X_Cue] Startup failed. Please review the message above or check your network connection.
    pause
)
