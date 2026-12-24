@echo off
cd /d "%~dp0"
title Skydive AI - Windows Kurulum Araci

echo ============================================================
echo   SKYDIVE AI v1.1.0 - Masaustu Kontrol Asistani Kurulumu
echo ============================================================
echo Calisma dizini: %CD%
echo.

if not exist "main.py" goto :err_not_extracted

REM Gercek Python 3.10+ kontrolu - Windows Store sahte python.exe takilmasini onler
set "PY_CMD="

python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 set "PY_CMD=python"
if defined PY_CMD goto :found_python

py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 set "PY_CMD=py -3"
if defined PY_CMD goto :found_python

goto :err_no_python

:found_python
echo [BILGI] Kullanilan Python komutu: %PY_CMD%
%PY_CMD% --version
echo.

if exist ".venv\Scripts\python.exe" goto :venv_ready
echo [1/4] Sanal ortam .venv olusturuluyor...
%PY_CMD% -m venv .venv
if errorlevel 1 goto :err_venv

:venv_ready
echo [2/4] pip paket yoneticisi guncelleniyor...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :err_pip

echo.
echo [3/4] Temel Skydive paketleri yukleniyor - 1-2 dk surebilir...
".venv\Scripts\python.exe" -m pip install PySide6 mss Pillow numpy google-genai httpx pydantic python-dotenv pyautogui pynput pyperclip sounddevice pyttsx3 edge-tts
if errorlevel 1 goto :err_deps

echo.
echo [4/4] Cevrimdisi ses tanima paketi faster-whisper yukleniyor...
".venv\Scripts\python.exe" -m pip install faster-whisper
if errorlevel 1 echo [UYARI] faster-whisper bu Python surumunde kurulamadi; Gemini Live, Edge TTS ve diger tum ozellikler sorunsuz calisacaktir.

if exist ".env" goto :finish_ok
if exist ".env.example" copy /y ".env.example" ".env" >nul
echo.
echo [BILGI] .env dosyasi olusturuldu. API anahtarinizi uygulama icindeki Ayarlar menusunden girebilirsiniz.

:finish_ok
if exist "assets\skydive.ico" (
    powershell -NoProfile -Command "$s = (New-Object -ComObject WScript.Shell).CreateShortcut('%CD%\Skydive AI.lnk'); $s.TargetPath = '%CD%\run_skydive.bat'; $s.WorkingDirectory = '%CD%'; $s.IconLocation = '%CD%\assets\skydive.ico,0'; $s.WindowStyle = 7; $s.Description = 'Skydive AI - Masaustu Kontrol Asistani'; $s.Save()" >nul 2>&1
    if not errorlevel 1 echo [BILGI] Logolu kisayol olusturuldu: Skydive AI.lnk
)
echo.
echo ============================================================
echo   KURULUM BASARIYLA TAMAMLANDI!
echo   Uygulamayi baslatmak icin "Skydive AI" kisayolunu veya run_skydive.bat dosyasini acin.
echo ============================================================
pause
exit /b 0

:err_not_extracted
echo [HATA] main.py bu klasorde bulunamadi!
echo Muhtemelen dosyayi ZIP arsivinin icinden cikarmadan calistirdiniz.
echo Lutfen once ZIP dosyasina sag tiklayip "Tumunu Ayikla / Klasore Cikart" yapin.
echo.
pause
exit /b 1

:err_no_python
echo [HATA] Bilgisayarinizda Python 3.10 veya uzeri bulunamadi!
echo Lutfen su adresten Python 3.12 surumunu indirip kurun:
echo   https://www.python.org/downloads/
echo ONEMLI: Kurulumun ilk ekraninda en alttaki "Add python.exe to PATH" kutusunu mutlaka isaretleyin!
echo.
pause
exit /b 1

:err_venv
echo.
echo [HATA] Sanal ortam .venv olusturulamadi!
pause
exit /b 1

:err_pip
echo.
echo [HATA] pip guncellenirken hata olustu!
pause
exit /b 1

:err_deps
echo.
echo [HATA] Temel paketler yuklenirken bir sorun olustu. Yukaridaki hata mesajini kontrol edin.
echo Not: Python 3.14+ kullaniyorsaniz bazi hazir paketler henuz cikmamis olabilir; Python 3.12 onerilir.
pause
exit /b 1
