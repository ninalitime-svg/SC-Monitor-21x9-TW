@echo off
chcp 65001 >nul
title 放行 Windows 防火牆 TCP 8955
net session >nul 2>nul
if %errorlevel% neq 0 (
    echo [提示] 需要系統管理員權限才能新增防火牆規則。
    echo 請在此檔案上按「右鍵 -^> 以系統管理員身分執行」。
    echo.
    pause
    exit /b 1
)

echo 正在新增 Windows 防火牆入站規則 (TCP 8955)...
netsh advfirewall firewall delete rule name="StarCitizen-Monitor-21x9-8955" >nul 2>nul
netsh advfirewall firewall add rule name="StarCitizen-Monitor-21x9-8955" dir=in action=allow protocol=TCP localport=8955 profile=private,public
if %errorlevel%==0 (
    echo.
    echo [完成] 已放行 TCP 8955 埠，現在手機或平板可以透過 Wi-Fi / 行動熱點掃碼觀看！
) else (
    echo.
    echo [失敗] 新增規則時發生錯誤，請改至 Windows 安全性手動放行 TCP 8955。
)
echo.
pause
