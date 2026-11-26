@echo off
chcp 65001 >nul
setlocal DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
title Sieu am Buong trung AI - Vinmec HITL Workstation

echo ======================================================================
echo  [AI WORKSTATION] HE THONG CHAN DOAN SIEU AM BUONG TRUNG (VINMEC HITL)
echo  Khoa luan Tot nghiep MIS / ITBA - Truong CNTT ^& Kinh te so (NEU)
echo ======================================================================

REM 1. Kiem tra va xac dinh moi truong Python
set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" (
    where python >nul 2>&1
    if not errorlevel 1 (
        set "PYTHON_EXE=python"
    ) else (
        echo.
        echo [LOI] Khong tim thay moi truong ao .venv hoac Python tren he thong!
        echo Vui long tao moi truong: python -m venv .venv va cai dat dependencies.
        echo.
        pause
        exit /b 1
    )
)

REM serve.py kiem tra workspace va khoi dong Ollama neu can.
echo [%DATE% %TIME%] Dang khoi chay may chu...

if exist "%~dp0.env.local" (
    "%PYTHON_EXE%" -m dotenv -f "%~dp0.env.local" run -- "%PYTHON_EXE%" "%~dp0scripts\serve.py"
) else (
    "%PYTHON_EXE%" "%~dp0scripts\serve.py"
)

set "EXIT_CODE=%ERRORLEVEL%"
if "%EXIT_CODE%"=="0" exit /b 0

echo.
echo [LOI] May chu da dung. Ma thoat: %EXIT_CODE%
pause
exit /b %EXIT_CODE%
