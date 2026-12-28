@echo off
:: YouTube Downloader Web - Windows Launcher
:: Double-click this file to start the localhost web server.

setlocal enabledelayedexpansion

:: Find the folder where this .bat file is located
set "BAT_DIR=%~dp0"

:: Change to the script's directory so relative paths work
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

:: Check ffmpeg (warn only)
%PY_CMD% -c "import shutil; import sys; sys.exit(0 if shutil.which('ffmpeg') else 1)" >nul 2>&1
if errorlevel 1 (
    echo.
    echo NOTE: ffmpeg was not found on your PATH.
    echo       MP3 conversion, metadata embedding, subtitles, and merging limited.
    echo       Get it from: https://ffmpeg.org/download.html
    echo.
)

echo.
echo ============================================
echo  Starting YouTube Downloader Web Server...
echo ============================================
echo.

:: Start the server in the background so we can open the browser after
start /b "" %PY_CMD% web_downloader.py --host 127.0.0.1 --port 5000

:: Wait for the server to be ready (poll the port)
echo Waiting for server to start...
for /L %%i in (1,1,30) do (
    %PY_CMD% -c "import socket; s=socket.socket(); s.settimeout(1); s.connect(('127.0.0.1',5000)); s.close()" >nul 2>&1 && goto :server_ready
    timeout /t 1 >nul
)
echo.
echo WARNING: Server did not respond in time. You can still open http://localhost:5000 manually.
goto :open_browser

:server_ready
echo Server is ready at http://localhost:5000

:open_browser
echo Opening browser...
start "" "http://localhost:5000"

echo.
echo Press Ctrl+C in this window to stop the server.
echo.

:: Wait for the server process to finish (keeps the window open)
pause

endlocal
