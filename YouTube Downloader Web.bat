@echo off
setlocal
cd /d "%~dp0"

:: Find Python
where python >nul 2>&1
if errorlevel 1 (
    where py >nul 2>&1
    if errorlevel 1 (
        echo ERROR: Python not found. Install from https://python.org
        pause
        exit /b 1
    ) else (
        set "PY_CMD=py"
    )
) else (
    set "PY_CMD=python"
)

:: Install dependencies
echo Installing/updating dependencies...
"%PY_CMD%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: pip install failed. Check your internet connection.
    pause
    exit /b 1
)

:: Start server in a window that stays open (so you can see errors)
echo Starting YouTube Downloader server...
start "YouTube Downloader Server" cmd /k "%PY_CMD% web_downloader.py --host 127.0.0.1 --port 5000"

:: Wait for server to come up
echo Waiting for server to start...
ping -n 6 127.0.0.1 >nul

:: Open browser
echo Opening http://localhost:5000 ...
start "" "http://localhost:5000"

echo.
echo Server running in "YouTube Downloader Server" window.
echo Close that window to stop the server.
echo.

pause
endlocal
