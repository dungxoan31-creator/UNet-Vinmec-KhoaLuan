@echo off
chcp 65001 >nul
setlocal DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
set "LAUNCH_MODE="
if /i "%~1"=="test" set "LAUNCH_MODE=test"
if /i "%~1"=="verify" set "LAUNCH_MODE=verify"
if /i "%~2"=="--updated" goto :chon_che_do
REM CMD parses the entire block before the updater can replace this file.
(
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\update_launcher.ps1" -Repository "%~dp0."
    if errorlevel 11 goto :chon_che_do
    if errorlevel 10 (
        "%ComSpec%" /d /c call "%~f0" "%LAUNCH_MODE%" --updated
        call exit /b %%errorlevel%%
    )
)
:chon_che_do
if /i "%LAUNCH_MODE%"=="test" goto :thu_nghiem_thu_cong
if /i "%LAUNCH_MODE%"=="verify" goto :xac_minh
title Sieu am Buong trung AI - Vinmec HITL Workstation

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

:thu_nghiem_thu_cong
title Sieu am Buong trung AI - Thu nghiem thu cong (du lieu tong hop)
echo ======================================================================
echo  [THU NGHIEM THU CONG] Du lieu tong hop, co lap, KHONG dung DB van hanh
echo  Mo trinh duyet: http://127.0.0.1:8000
echo  Du lieu tam nam trong thu muc tam Windows, tu xoa khi dung may chu.
echo  Chay: start.bat test
echo ======================================================================

if not exist "%~dp0.venv\Scripts\python.exe" (
    echo.
    echo [LOI] Khong tim thay .venv\Scripts\python.exe. Tao moi truong truoc.
    echo.
    pause
    exit /b 1
)

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\run_demo_workspace.ps1" -Port 8000

set "EXIT_CODE=%ERRORLEVEL%"
if "%EXIT_CODE%"=="0" exit /b 0

echo.
echo [LOI] May chu thu nghiem da dung. Ma thoat: %EXIT_CODE%
pause
exit /b %EXIT_CODE%


:xac_minh
if not exist "%~dp0.venv\Scripts\python.exe" (
    echo [LOI] Khong tim thay .venv\Scripts\python.exe.
    exit /b 1
)
(
    "%~dp0.venv\Scripts\python.exe" -B "%~dp0scripts\run_all_verifications.py"
    call exit /b %%errorlevel%%
)
