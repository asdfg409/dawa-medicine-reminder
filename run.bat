@echo off
chcp 65001 >nul 2>&1
title دوا — منبه الأدوية
cd /d "%~dp0"

set "PY="
where py >nul 2>&1 && set "PY=py"
if not defined PY where python >nul 2>&1 && set "PY=python"

if not defined PY goto NOPYTHON

"%PY%" "%~dp0dawa.py"
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" exit /b 0
echo.
echo   البرنامج وقف. كود الخطأ: %RC%
echo   Program stopped with exit code %RC%.
echo.
pause
exit /b %RC%

:NOPYTHON
echo.
echo   بايثون مش متثبت على الجهاز.
echo   نزّله من: https://www.python.org/downloads/windows/
echo   ومهم: علّم على "Add python.exe to PATH" وانت بتثبت.
echo.
echo   Python is not installed. Install it from python.org and tick "Add python.exe to PATH".
echo.
pause
exit /b 1
