@echo off
:: YouTube Downloader Web - Windows Launcher
:: Double-click to start the server and open your browser.

setlocal enabledelayedexpansion

:: Change to the script's folder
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
%PY_CMD% -m pip install -r requirements.txt >nul 2>&1
if errorlevel 1 (
    echo WARNING: pip install may have failed. Continuing anyway...
)

:: Check ffmpeg (warn only)
%PY_CMD% -c "import shutil; import sys; sys.exit(0 if shutil.which('ffmpeg') else 1)" >nul 2>&1
if errorlevel 1 (
    echo NOTE: ffmpeg not found on PATH. MP3, metadata, subtitles limited.
    echo       Install from: https://ffmpeg.org/download.html
    echo.
)

:: Start the server in a new window (so errors are visible)
echo Starting YouTube Downloader server...
start "" "YouTube Downloader Server" %PY_CMD% web_downloader.py --host 127.0.0.1 --port 5000

:: Wait for the server to come up
echo Waiting for server to start...
ping -n 5 127.0.0.1 >nul

:: Open the browser
echo Opening http://localhost:5000 ...
start "" "http://localhost:5000"

echo.
echo Server window: "YouTube Downloader Server" (close it to stop)
echo Browser: http://localhost:5000
echo.

pause
endlocal
