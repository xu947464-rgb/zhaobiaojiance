@echo off
chcp 65001 >nul
title   Ͷ     ϵͳ

echo.
echo ================================================
echo     Ͷ     ϵͳ -       
echo ================================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo δ  ⵽Python     Ȱ װ
    pause
    exit /b
)

echo    ڰ װ/        ...
python -m pip install flask flask-cors requests beautifulsoup4 lxml openpyxl -q

echo.
echo ================================================
echo            ɹ   
echo              : http://127.0.0.1:5000
echo    رմ˴  ڼ ֹͣ    
echo ================================================
echo.

start http://127.0.0.1:5000

python app.py
pause