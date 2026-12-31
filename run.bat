@echo off
chcp 65001 >nul 2>&1
title دوا 1.1.0
echo دوا — النسخة 1.1.0
echo Dawa 1.1.0
echo.
cd /d "%~dp0"

if not exist "%~dp0dawa.py" goto NOAPP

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

:NOAPP
echo   مش لاقي dawa.py جنب run.bat.
echo   حط الملفين في فولدر واحد، أو فك ضغط النسخة كلها في فولدر، وجرب تاني.
echo.
echo   dawa.py is not next to run.bat. Put both files in the same folder and try again.
echo.
pause
exit /b 1

:NOPYTHON
echo.
echo   بايثون مش متثبت على الجهاز.
echo   نزّله من: https://www.python.org/downloads/windows/
echo   ومهم: علّم على "Add python.exe to PATH" وانت بتثبت، وبعدين شغل run.bat تاني.
echo.
echo   Python is not installed. Install it from python.org and tick "Add python.exe to PATH".
echo.
pause
exit /b 1
