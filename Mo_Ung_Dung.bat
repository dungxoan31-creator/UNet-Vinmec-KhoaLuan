@echo off
cd /d "%~dp0"
title Sieu am Buong trung AI - Vinmec HITL Workstation

:START_SERVER
echo ======================================================================
echo  [AI WORKSTATION] HE THONG CHAN DOAN SIEU AM BUONG TRUNG (HUMAN-IN-THE-LOOP)
echo  Trang thai: Tu dong khoi dong va duy tri lien tuc (Auto-restart on reset)
echo ======================================================================
echo [%DATE% %TIME%] Dang khoi chay may chu...

if exist "%~dp0.env.local" (
  "%~dp0.venv\Scripts\python.exe" -m dotenv -f "%~dp0.env.local" run -- "%~dp0.venv\Scripts\python.exe" "%~dp0scripts\serve.py"
) else (
  "%~dp0.venv\Scripts\python.exe" "%~dp0scripts\serve.py"
)

echo.
echo ======================================================================
echo  [CANH BAO] May chu da ngung hoat dong hoac vua reset!
echo  Tu dong ket noi va chay tiep sau 2 giay... (Nhan Ctrl+C neu muon thoat)
echo ======================================================================
timeout /t 2 /nobreak >nul
goto START_SERVER
