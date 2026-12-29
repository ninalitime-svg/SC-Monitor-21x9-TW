@echo off
cd /d "%~dp0"
title SC Desktop Monitor 21x9 (8955)
if exist "C:\Python314\python.exe" (
    "C:\Python314\python.exe" app.py --port 8955
) else (
    where python >nul 2>nul
    if errorlevel 1 (
        py app.py --port 8955
    ) else (
        python app.py --port 8955
    )
)
pause
