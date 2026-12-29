param(
    [string]$InstallDir = "",
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"
$ScriptDir = $PSScriptRoot
$LocalInstall = Join-Path $env:LOCALAPPDATA "Insta360\Apps\Insta360 Studio\current"
$ProgramFilesInstall = "C:\Program Files\Insta360 Studio"

if ([string]::IsNullOrWhiteSpace($InstallDir)) {
    if (Test-Path (Join-Path $LocalInstall "Insta360 Studio.exe")) {
        $InstallDir = $LocalInstall
    } elseif (Test-Path (Join-Path $ProgramFilesInstall "Insta360 Studio.exe")) {
        $InstallDir = $ProgramFilesInstall
    } else {
        Write-Host "[!] Insta360 Studio 6.1.2 was not found in LocalAppData or Program Files." -ForegroundColor Red
        exit 1
    }
}

$ExePath = Join-Path $InstallDir "Insta360 Studio.exe"
if (-not (Test-Path $ExePath)) {
    Write-Host "[!] Insta360 Studio.exe not found at: $InstallDir" -ForegroundColor Red
    exit 1
}

# Only Program Files needs elevation. The normal 6.1.2 install lives in LocalAppData.
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$needsAdmin = $InstallDir.TrimEnd('\') -ieq "C:\Program Files\Insta360 Studio"
if ($needsAdmin -and -not $isAdmin) {
    $argList = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -InstallDir `"$InstallDir`""
    if ($Uninstall) { $argList += " -Uninstall" }
    Start-Process powershell.exe -ArgumentList $argList -Verb RunAs
    exit
}

function Find-Python {
    $candidates = @()
    $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike "*\WindowsApps\*") { $candidates += $cmd.Source }
    $candidates += (Join-Path $env:LOCALAPPDATA "Python\pythoncore-3.14-64\python.exe")
    $candidates += (Join-Path $env:LOCALAPPDATA "Python\pythoncore-3.13-64\python.exe")
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate)) { return $candidate }
    }
    throw "Python was not found. Install Python 3.8+ or add python.exe to PATH."
}

function Find-Pythonw([string]$PythonExe) {
    $sibling = Join-Path (Split-Path $PythonExe -Parent) "pythonw.exe"
    if (Test-Path $sibling) { return $sibling }
    $cmd = Get-Command pythonw.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $PythonExe
}

$PythonExe = Find-Python
$PythonwExe = Find-Pythonw $PythonExe
$ServiceScript = Join-Path $ScriptDir "lut_service.py"
$RegPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
$RegKey = "Insta360LutService"
$PublicQml = @("C:\Users\Public\L.qml", "C:\Users\Public\T.qml")

function Stop-ModServices {
    Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like "*lut_service.py*" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Get-Process -Name "Insta360 Studio", "studio-exporter-service", "studio-thumbnail-service" -ErrorAction SilentlyContinue |
        Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 800
}

Write-Host "===========================================================" -ForegroundColor Cyan
Write-Host "       Insta360 Studio 6.1.2 Mod Suite - Installer          " -ForegroundColor Cyan
Write-Host "===========================================================" -ForegroundColor Cyan
Write-Host "Install: $InstallDir"

if ($Uninstall) {
    Stop-ModServices
    Write-Host "[*] Restoring stock binaries and LUT profiles..." -ForegroundColor Yellow
    Copy-Item -LiteralPath (Join-Path $ScriptDir "Insta360 Studio_stock.exe") -Destination $ExePath -Force
    Copy-Item -LiteralPath (Join-Path $ScriptDir "studio_worker_stock.dll") -Destination (Join-Path $InstallDir "studio_worker.dll") -Force
    & $PythonExe -c "import os,sys; os.chdir(sys.argv[1]); import lut_service as s; sys.exit(0 if s.reset_to_stock() else 1)" "$ScriptDir"
    if ($LASTEXITCODE -ne 0) { Write-Warning "Could not reset the LUT profiles to stock." }
    foreach ($qml in $PublicQml) {
        if (Test-Path $qml) { Remove-Item -LiteralPath $qml -Force -ErrorAction SilentlyContinue }
    }
    Remove-ItemProperty -Path $RegPath -Name $RegKey -ErrorAction SilentlyContinue
    $desktop = [Environment]::GetFolderPath("Desktop")
    foreach ($name in @("Insta360 Mod Launcher.lnk", "Insta360 Live LUT Selector.lnk", "Insta360 Mod Manager & Denoise Switcher.lnk")) {
        $shortcut = Join-Path $desktop $name
        if (Test-Path $shortcut) { Remove-Item -LiteralPath $shortcut -Force -ErrorAction SilentlyContinue }
    }
    Write-Host "[OK] Stock binaries, LUTs, shortcuts, and autostart entry restored." -ForegroundColor Green
    exit 0
}

Stop-ModServices
Write-Host "[*] Building and deploying the 6.1.2 binaries and QML..." -ForegroundColor Yellow
& $PythonExe (Join-Path $ScriptDir "apply_all_patches.py")
if ($LASTEXITCODE -ne 0) { throw "Patch build/deploy failed." }

Write-Host "[*] Registering the startup service..." -ForegroundColor Yellow
Set-ItemProperty -Path $RegPath -Name $RegKey -Value "`"$PythonwExe`" `"$ServiceScript`""

$running = $false
try {
    $ping = Invoke-RestMethod -Uri "http://127.0.0.1:8999/ping" -TimeoutSec 2 -ErrorAction Stop
    if ($ping.status -eq "ok") { $running = $true }
} catch {}
if (-not $running) {
    Start-Process -FilePath $PythonwExe -ArgumentList "`"$ServiceScript`"" -WorkingDirectory $ScriptDir
    Start-Sleep -Seconds 2
}

$desktop = [Environment]::GetFolderPath("Desktop")
$shell = New-Object -ComObject WScript.Shell
$shortcutPath = Join-Path $desktop "Insta360 Mod Launcher.lnk"
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = Join-Path $ScriptDir "Insta360 Mod Launcher.bat"
$shortcut.WorkingDirectory = $ScriptDir
$shortcut.IconLocation = "$ExePath,0"
$shortcut.Description = "Insta360 Studio 6.1.2 Mod Launcher"
$shortcut.Save()

Write-Host "[OK] Installed. The launcher starts the local service automatically." -ForegroundColor Green
Write-Host "     Debug window: http://127.0.0.1:8999/debug" -ForegroundColor Cyan
