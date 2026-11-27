@echo off
setlocal EnableExtensions
title QQBot Desktop Launcher

cd /d "%~dp0"
if errorlevel 1 (
    echo ERROR: Cannot enter the project folder.
    pause
    exit /b 1
)

if not exist "admin\desktop\package.json" (
    echo ERROR: admin\desktop\package.json was not found.
    echo Keep this file in the project root, beside the admin folder.
    pause
    exit /b 1
)

if not exist "admin\desktop\node_modules\electron\dist\electron.exe" (
    echo ERROR: Electron is not installed.
    echo Open a terminal in admin\desktop and run: npm install
    pause
    exit /b 1
)

if not exist "scripts\stop-existing-desktop.ps1" (
    echo ERROR: scripts\stop-existing-desktop.ps1 was not found.
    pause
    exit /b 1
)

where npm >nul 2>&1
if errorlevel 1 (
    echo ERROR: npm was not found. Install Node.js, then try again.
    pause
    exit /b 1
)

cd /d "%~dp0admin\desktop"
if errorlevel 1 (
    echo ERROR: Cannot enter admin\desktop.
    pause
    exit /b 1
)

echo Closing any existing QQBot Desktop process...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\stop-existing-desktop.ps1" -ExecutablePath "%CD%\node_modules\electron\dist\electron.exe"
if errorlevel 1 (
    echo.
    echo ERROR: Could not close the existing QQBot Desktop process.
    pause
    exit /b 1
)

set "ELECTRON_RUN_AS_NODE="

echo Building the desktop panel...
call npm run build:panel
if errorlevel 1 (
    echo.
    echo ERROR: Panel build failed. See the output above.
    pause
    exit /b 1
)

echo.
echo Starting QQBot Desktop...
".\node_modules\electron\dist\electron.exe" .
set "APP_EXIT=%ERRORLEVEL%"

echo.
echo QQBot Desktop exited with code %APP_EXIT%.
pause
exit /b %APP_EXIT%
