@echo off
title Empire: Total War - Borderless Launcher
echo Launching Empire: Total War in Borderless Fullscreen mode...
echo Global hotkey Ctrl+Shift+U: release mouse cursor
echo Global hotkey Ctrl+Shift+B: re-apply borderless fullscreen
echo.

where py >nul 2>nul
if %ERRORLEVEL%==0 (
    set "PY_CMD=py"
) else (
    where python >nul 2>nul
    if %ERRORLEVEL%==0 (
        set "PY_CMD=python"
    ) else (
        echo [ERROR] Python 3 was not found in PATH.
        echo Install Python 3.10+ from https://www.python.org/downloads/
        pause
        exit /b 1
    )
)

"%PY_CMD%" "%~dp0borderless_etw.py" --launch
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
    echo [ERROR] borderless_etw.py exited with code %RC%.
    pause
    exit /b %RC%
)
