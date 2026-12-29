@echo off
setlocal enabledelayedexpansion
title Insta360 Studio Mod Launcher
cd /d "%~dp0"

set "INSTALL=%LOCALAPPDATA%\Insta360\Apps\Insta360 Studio\current"
if not exist "%INSTALL%\Insta360 Studio.exe" set "INSTALL=C:\Program Files\Insta360 Studio"
set "EXE=%INSTALL%\Insta360 Studio.exe"
set "DLL=%INSTALL%\studio_worker.dll"
set "LUTDIR=%INSTALL%\data\i_log"
set "PYTHONW="
if exist "%LOCALAPPDATA%\Python\pythoncore-3.14-64\pythonw.exe" set "PYTHONW=%LOCALAPPDATA%\Python\pythoncore-3.14-64\pythonw.exe"
if not defined PYTHONW if exist "%LOCALAPPDATA%\Python\bin\pythonw.exe" set "PYTHONW=%LOCALAPPDATA%\Python\bin\pythonw.exe"
if not defined PYTHONW set "PYTHONW=pythonw.exe"

:MENU
cls
echo ==========================================================
echo              INSTA360 STUDIO MOD LAUNCHER
echo ==========================================================
echo.
echo     [1] Launch App
echo     [2] Start Server
echo     [3] Stop Server
echo     [4] Apply Tweaks
echo     [5] Restore to Stock
echo     [6] Export Debug Window
echo.
echo     [0] Exit
echo.
set "opt="
set /p "opt=Select an option [0-6]: "
if "%opt%"=="" set "opt=1"

if "%opt%"=="1" goto LAUNCH
if "%opt%"=="2" goto SERVER
if "%opt%"=="3" goto STOP_SERVER
if "%opt%"=="4" goto TWEAKS
if "%opt%"=="5" goto STOCK
if "%opt%"=="6" goto DEBUG_WIN
if "%opt%"=="0" exit /b
goto MENU

:LAUNCH
echo.
call :ENSURE_SERVER
echo [*] Launching Insta360 Studio...
start "" "%EXE%"
echo [OK] Launched.
ping -n 3 127.0.0.1 >nul
goto MENU

:SERVER
echo.
call :ENSURE_SERVER
pause
goto MENU

:STOP_SERVER
echo.
echo [*] Stopping LUT server...
powershell -NoProfile -Command "$procs = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*lut_service.py*' }; if ($procs) { $procs | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }; exit 0 } else { exit 1 }" >nul 2>&1
if !errorlevel! equ 0 (
    echo [OK] LUT server stopped.
) else (
    echo [i] LUT server is not running.
)
pause
goto MENU

:DEBUG_WIN
echo.
call :ENSURE_SERVER
echo [*] Opening Export Debug Window (http://127.0.0.1:8999/debug)...
start "" "http://127.0.0.1:8999/debug"
goto MENU

:TWEAKS
echo.
echo [*] Applying tweaks...
taskkill /F /IM "Insta360 Studio.exe" >nul 2>&1
taskkill /F /IM "studio-exporter-service.exe" >nul 2>&1
taskkill /F /IM "studio-thumbnail-service.exe" >nul 2>&1
ping -n 4 127.0.0.1 >nul
set "OK=1"
copy /y "%~dp0Insta360 Studio_lutmod.exe" "%EXE%" >nul || set "OK=0"
copy /y "%~dp0studio_worker_nodenoise.dll" "%DLL%" >nul || set "OK=0"
copy /y "%~dp0L.qml" "C:\Users\Public\L.qml" >nul || set "OK=0"
copy /y "%~dp0T.qml" "C:\Users\Public\T.qml" >nul || set "OK=0"
if "!OK!"=="0" (
    echo [X] Could not write to "%INSTALL%".
    echo     Close Studio and retry, or run the launcher as administrator.
) else (
    echo [OK] Tweaks applied:
    echo      - Custom LUT selector + universal LUT engine
    echo      - Export noise-reduction toggle, default OFF
    echo      - Motion ND toggle, default OFF, export follows switch
    echo      - Colour adjustments unlocked with LUT off
)
pause
goto MENU

:STOCK
echo.
echo [*] Restoring stock...
taskkill /F /IM "Insta360 Studio.exe" >nul 2>&1
taskkill /F /IM "studio-exporter-service.exe" >nul 2>&1
taskkill /F /IM "studio-thumbnail-service.exe" >nul 2>&1
ping -n 4 127.0.0.1 >nul
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*lut_service.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1
set "OK=1"
copy /y "%~dp0Insta360 Studio_stock.exe" "%EXE%" >nul || set "OK=0"
copy /y "%~dp0studio_worker_stock.dll" "%DLL%" >nul || set "OK=0"
for %%L in ("X5_I-Log_To_Rec.709_V1.0.cube" "AcePro2_I-Log_To_Rec.709_V1.0.cube" "X6_I-Log_To_Rec.709_V1.4.cube" "Luna_I-Log_to_Rec709.cube") do (
    copy /y "%~dp0Custom_LUTs\00_Stock_Rec709.cube" "%LUTDIR%\%%~L" >nul || set "OK=0"
)
if exist "C:\Users\Public\L.qml" del /f /q "C:\Users\Public\L.qml" >nul 2>&1
if exist "C:\Users\Public\T.qml" del /f /q "C:\Users\Public\T.qml" >nul 2>&1
if exist "C:\Users\Public\export_debug.flag" del /f /q "C:\Users\Public\export_debug.flag" >nul 2>&1
if "!OK!"=="0" (
    echo [X] Could not write to "%INSTALL%".
    echo     Close Studio and retry, or run the launcher as administrator.
) else (
    echo [OK] Restored to stock.
)
pause
goto MENU

:ENSURE_SERVER
curl.exe -s --max-time 1 http://127.0.0.1:8999/ping | findstr "ok" >nul 2>&1
if !errorlevel! equ 0 (
    echo [i] LUT and debug server already active on port 8999.
    exit /b 0
)
echo [*] Starting LUT and export-debug server...
start "" "%PYTHONW%" "%~dp0lut_service.py"
ping -n 3 127.0.0.1 >nul
exit /b 0
