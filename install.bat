@echo off
chcp 65001 >nul 2>&1
title تثبيت دوا
cd /d "%~dp0"
setlocal

set "PY="
where py >nul 2>&1 && set "PY=py"
if not defined PY where python >nul 2>&1 && set "PY=python"

if not defined PY goto NOPYTHON

"%PY%" -c "import sys" >nul 2>&1
if errorlevel 1 goto NOPYTHON

if not exist "%~dp0dawa.py" goto NOAPP
if not exist "%~dp0schedule.json" goto NOSCHEDULE

set "PYW="
for /f "delims=" %%I in ('where pythonw 2^>nul') do if not defined PYW set "PYW=%%I"
if not defined PYW set "PYW=%PY%"

echo.
echo   بايثون: %PY%
echo   البرنامج: %~dp0dawa.py
echo   المنبه: %PYW%
echo.

schtasks /Create /TN "DawaMedicineReminder" /TR "\"%PYW%\" \"%~dp0dawa.py\" --daemon" /SC ONLOGON /RL LIMITED /F >nul 2>&1
if errorlevel 1 goto FALLBACK

schtasks /Run /TN "DawaMedicineReminder" >nul 2>&1

echo   تم تثبيت دوا. المنبه هيشتغل لوحده مع كل تشغيل للجهاز، وهيفكرك بالأدوية بالصوت.
echo   Installed: scheduled task "DawaMedicineReminder" runs at logon.
echo.
echo   عايز تشغله دلوقتي؟ افتح run.bat
echo.
pause
exit /b 0

:FALLBACK
echo   الطريقة الأولى مشتغلتش. بجرب install.ps1 بدالها...
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
if errorlevel 1 goto FAILED
echo.
echo   تم التثبيت من install.ps1. Installed via install.ps1.
echo.
pause
exit /b 0

:FAILED
echo.
echo   التثبيت مكملش. جرب تشغل install.bat بالزر اليمين واختار Run as administrator.
echo   Install failed. Try right-click install.bat then Run as administrator.
echo.
pause
exit /b 1

:NOPYTHON
echo.
echo   بايثون مش متثبت على الجهاز.
echo   نزّله من: https://www.python.org/downloads/windows/
echo   ومهم: علّم على "Add python.exe to PATH" وانت بتثبت، وبعدين شغل install.bat تاني.
echo.
echo   Python is not installed. Install it from python.org, tick "Add python.exe to PATH", then run install.bat again.
echo.
pause
exit /b 1

:NOAPP
echo.
echo   مش لاقي dawa.py جنب الملف ده. فك الضغط كله في فولدر واحد وجرب تاني.
echo   dawa.py is not next to this file. Extract the whole ZIP into one folder and try again.
echo.
pause
exit /b 1

:NOSCHEDULE
echo.
echo   مش لاقي schedule.json جنب الملف ده. فك الضغط كله في فولدر واحد وجرب تاني.
echo   schedule.json is not next to this file. Extract the whole ZIP into one folder and try again.
echo.
pause
exit /b 1
