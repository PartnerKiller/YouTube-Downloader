@echo off
:: YouTube Downloader Web - Windows Launcher
:: Double-click this file to start the localhost web server.

setlocal enabledelayedexpansion

:: Find the folder where this .bat file is located
set "BAT_DIR=%~dp0"

:: Change to the script's directory so relative paths (requirements.txt, etc.) work
cd /d "%BAT_DIR%"

:: Check if Python is available
where python >nul 2>&1
if errorlevel 1 (
    where py >nul 2>&1
    if errorlevel 1 (
        echo ERROR: Python is not installed or not on your PATH.
        echo Please install Python from https://python.org and try again.
        pause
        exit /b 1
    ) else (
        set "PY_CMD=py"
    )
) else (
    set "PY_CMD=python"
)

:: Check if required packages are installed
%PY_CMD% -c "import flask, yt_dlp" >nul 2>&1
if errorlevel 1 (
    echo Installing required packages (flask, yt-dlp)...
    %PY_CMD% -m pip install flask yt-dlp
    if errorlevel 1 (
        echo ERROR: Failed to install packages. Check your internet connection.
        pause
        exit /b 1
    )
)

:: Check ffmpeg (warn only - downloader still works without it, just with limited features)
%PY_CMD% -c "import shutil; import sys; sys.exit(0 if shutil.which('ffmpeg') else 1)" >nul 2>&1
if errorlevel 1 (
    echo.
    echo NOTE: ffmpeg was not found on your PATH.
    echo       MP3 conversion, metadata embedding, subtitles, and video+audio
    echo       merging will be limited until you install ffmpeg.
    echo       Get it from: https://ffmpeg.org/download.html
    echo.
)

echo.
echo ============================================
echo  Starting YouTube Downloader Web Server...
echo ============================================
echo.
echo  Browser will open automatically at http://localhost:5000
echo  Press Ctrl+C in this window to stop the server.
echo.

:: Run the web server (it auto-opens your browser)
%PY_CMD% web_downloader.py --host 127.0.0.1 --port 5000

endlocal
