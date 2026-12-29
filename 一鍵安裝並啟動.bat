@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title 星際公民桌機第二螢幕資訊視窗 V1.0 (8955)

echo ============================================================
echo   星際公民桌機第二螢幕資訊視窗 V1.0 — 一鍵安裝與啟動工具
echo ============================================================

set "PY_CMD="
where python >nul 2>nul
if %errorlevel%==0 (
    set "PY_CMD=python"
) else (
    where py >nul 2>nul
    if %errorlevel%==0 (
        set "PY_CMD=py -3"
    )
)

if "%PY_CMD%"=="" (
    echo [錯誤] 尚未安裝 Python 3。
    echo.
    echo   請先至 https://www.python.org/downloads/
    echo   安裝 Python 3.10 以上版本（安裝時務必勾選 Add Python to PATH）。
    echo.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] 首次使用：正在建立獨立 Python 虛擬環境 (.venv)...
    %PY_CMD% -m venv .venv
    if errorlevel 1 (
        echo [錯誤] 建立虛擬環境失敗，請確認 Python 安裝完整。
        pause
        exit /b 1
    )
)

if not exist ".venv\.deps_installed" (
    echo [2/3] 首次使用：正在自動安裝必要套件 (requirements.txt)...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>nul
    ".venv\Scripts\pip.exe" install -r requirements.txt
    if errorlevel 1 (
        echo [錯誤] 套件安裝失敗，請檢查網路連線或防毒／AdGuard 是否擋住 pip。
        pause
        exit /b 1
    )
    echo ok> ".venv\.deps_installed"
)

echo [3/3] 正在啟動 21:9 純顯示第二螢幕伺服器 (埠號 8955)...
echo   提示：若手機／平板掃碼連不上或畫面被攔截，請確認 AdGuard 與防火牆已放行 8955 埠。
echo.
".venv\Scripts\python.exe" app.py --port 8955
pause
