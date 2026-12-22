@echo off
cd /d "%~dp0"
title Skydive AI

if exist ".venv\Scripts\python.exe" goto :launch
echo [BILGI] Kurulum bulunamadi, once install_windows.bat baslatiliyor...
call "%~dp0install_windows.bat"
if errorlevel 1 exit /b 1

:launch
if "%~1"=="--silent" goto :launch_silent

echo Skydive AI baslatiliyor... Bu pencereyi simge durumuna kucultebilirsiniz.
".venv\Scripts\python.exe" main.py %*
if errorlevel 1 goto :launch_err
exit /b 0

:launch_silent
start "" ".venv\Scripts\pythonw.exe" main.py
exit /b 0

:launch_err
echo.
echo [HATA] Skydive beklenmedik bir hata ile kapandi. Yukaridaki hata detayini inceleyin.
pause
exit /b 1
