@echo off
cd /d "%~dp0"
title Skydive AI - GitHub Guncelleyici

echo ============================================================
echo   SKYDIVE AI - GitHub Guncelleme Araci
echo ============================================================
echo Calisma dizini: %CD%
echo.

where git >nul 2>&1
if errorlevel 1 goto :err_no_git

if not exist ".git" goto :err_no_repo

echo [1/3] GitHub uzerinden son surum indiriliyor...
git pull --ff-only origin main
if errorlevel 1 goto :err_pull

if exist ".venv\Scripts\python.exe" goto :update_deps
echo [BILGI] Sanal ortam bulunamadi, once install_windows.bat calistiriliyor...
call "%~dp0install_windows.bat"
if errorlevel 1 exit /b 1
goto :done_ok

:update_deps
echo.
echo [2/3] Paket bagimliliklari guncelleniyor...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 echo [UYARI] Bazi paketler guncellenirken uyari olustu; yukaridaki ciktiyi kontrol edin.

:done_ok
echo.
echo [3/3] Guncel surum kontrol ediliyor...
".venv\Scripts\python.exe" -c "import skydive; print('Skydive AI Surumu:', skydive.__version__)"
echo.
echo ============================================================
echo   GUNCELLEME TAMAMLANDI!
echo   Baslatmak icin run_skydive.bat dosyasini acabilirsiniz.
echo ============================================================
pause
exit /b 0

:err_no_git
echo [HATA] git komutu bulunamadi!
echo Git kurmak icin: https://git-scm.com/download/win
echo Alternatif olarak GitHub Releases sayfasindan yeni ZIP arsivini indirebilirsiniz.
echo.
pause
exit /b 1

:err_no_repo
echo [HATA] Bu klasor bir git deposu degil.
echo GitHub Releases sayfasindan en son ZIP surumunu indirip uzerine cikarabilir
echo veya "git clone https://github.com/coderyemre/skydive-ai.git" kullanabilirsiniz.
echo.
pause
exit /b 1

:err_pull
echo.
echo [HATA] GitHub guncellemesi cekilemedi!
echo Yerel degisiklikleriniz varsa once "git status" ve "git stash" ile kontrol edin.
echo.
pause
exit /b 1
