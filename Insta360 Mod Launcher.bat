@echo off
setlocal enabledelayedexpansion
title Insta360 Studio Mod Launcher
cd /d "%~dp0"

set "INSTALL=%LOCALAPPDATA%\Insta360\Apps\Insta360 Studio\current"
if not exist "%INSTALL%\Insta360 Studio.exe" set "INSTALL=C:\Program Files\Insta360 Studio"
set "EXE=%INSTALL%\Insta360 Studio.exe"
set "DLL=%INSTALL%\studio_worker.dll"
set "LUTDIR=%INSTALL%\data\i_log"

:MENU
cls
echo ==========================================================
echo              INSTA360 STUDIO MOD LAUNCHER
echo ==========================================================
echo.
echo     [1] Launch App
echo     [2] Start Server
echo     [3] Apply Tweaks
echo     [4] Restore to Stock
echo.
echo     [0] Exit
echo.
set "opt="
set /p "opt=Select an option [0-4]: "
if "%opt%"=="" set "opt=1"

if "%opt%"=="1" goto LAUNCH
if "%opt%"=="2" goto SERVER
if "%opt%"=="3" goto TWEAKS
if "%opt%"=="4" goto STOCK
if "%opt%"=="0" exit /b
goto MENU

:LAUNCH
echo.
echo [*] Launching Insta360 Studio...
start "" "%EXE%"
echo [OK] Launched.
ping -n 3 127.0.0.1 >nul
goto MENU

:SERVER
echo.
curl.exe -s --max-time 1 http://127.0.0.1:8999/ping | findstr "ok" >nul 2>&1
if !errorlevel! equ 0 (
    echo [i] LUT server is already running on port 8999.
) else (
    echo [*] Starting LUT server...
    start "" pythonw.exe "%~dp0lut_service.py"
    ping -n 2 127.0.0.1 >nul
    echo [OK] LUT server started on port 8999.
)
pause
goto MENU

:TWEAKS
echo.
echo [*] Applying tweaks...
taskkill /F /IM "Insta360 Studio.exe" >nul 2>&1
ping -n 2 127.0.0.1 >nul
set "OK=1"
copy /y "%~dp0Insta360 Studio_lutmod.exe" "%EXE%" >nul || set "OK=0"
copy /y "%~dp0studio_worker_nodenoise.dll" "%DLL%" >nul || set "OK=0"
copy /y "%~dp0L.qml" "C:\Users\Public\L.qml" >nul || set "OK=0"
copy /y "%~dp0T.qml" "C:\Users\Public\T.qml" >nul || set "OK=0"
if "!OK!"=="0" (
    echo [X] Could not write to Program Files.
    echo     Right-click the launcher and choose "Run as administrator".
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
ping -n 2 127.0.0.1 >nul
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*lut_service.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1
set "OK=1"
copy /y "%~dp0Insta360 Studio_stock.exe" "%EXE%" >nul || set "OK=0"
copy /y "%~dp0studio_worker_stock.dll" "%DLL%" >nul || set "OK=0"
for %%L in ("X5_I-Log_To_Rec.709_V1.0.cube" "AcePro2_I-Log_To_Rec.709_V1.0.cube" "X6_I-Log_To_Rec.709_V1.4.cube" "Luna_I-Log_to_Rec709.cube") do (
    copy /y "%~dp0Custom_LUTs\00_Stock_Rec709.cube" "%LUTDIR%\%%~L" >nul || set "OK=0"
)
if exist "C:\Users\Public\L.qml" del /f /q "C:\Users\Public\L.qml" >nul 2>&1
if exist "C:\Users\Public\T.qml" del /f /q "C:\Users\Public\T.qml" >nul 2>&1
if "!OK!"=="0" (
    echo [X] Could not write to Program Files.
    echo     Right-click the launcher and choose "Run as administrator".
) else (
    echo [OK] Restored to stock.
)
pause
goto MENU
