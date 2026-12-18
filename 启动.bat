@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>&1
if %errorlevel%==0 (
    python launcher.py
) else (
    where py >nul 2>&1
    if errorlevel 1 (
        echo Python not found. Install Python 3.10+ from https://www.python.org/downloads/ and enable PATH.
    ) else (
        py -3 launcher.py
    )
)
pause
