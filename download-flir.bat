@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
    echo Python launcher 'py' not found. Install Python 3.12 and retry.
    pause
    exit /b 1
)
py -3.12 "%~dp0tools\download_flir.py" %*
set "STATUS=%ERRORLEVEL%"
echo FLIR downloader exit code: %STATUS%
pause
exit /b %STATUS%
