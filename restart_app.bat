@echo off
echo ========================================
echo Restart Flask App
echo ========================================

echo Stopping old python processes...
taskkill /F /IM python.exe >nul 2>&1
ping 127.0.0.1 -n 3 >nul

echo Starting app...
cd /d D:\WORK\history-graph
start "" /b cmd /c "python app.py > app_runtime.log 2> app_runtime.err.log"

ping 127.0.0.1 -n 6 >nul

curl -s http://localhost:5000/api/stats >nul 2>&1
if %errorlevel%==0 (
    echo [OK] App started: http://localhost:5000
) else (
    echo [FAIL] App failed to start, check app_runtime.log / app_runtime.err.log
)

echo ========================================
if /I not "%~1"=="--no-pause" pause
