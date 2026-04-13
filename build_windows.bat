@echo off
setlocal

cd /d "%~dp0"

set "PYTHON_BIN=python"
set "APP_NAME=音声自動分割ツール"
set "SPEC_FILE=%~dp0音声自動分割ツール_windows.spec"

where %PYTHON_BIN% >nul 2>nul
if errorlevel 1 (
    echo Python not found in PATH.
    echo Install Python 3.11 and enable "Add python.exe to PATH".
    exit /b 1
)

%PYTHON_BIN% -c "import sys; assert sys.version_info[:2] == (3, 11), 'Python 3.11 required'"
if errorlevel 1 (
    echo Python 3.11 is required.
    exit /b 1
)

%PYTHON_BIN% -c "import PyInstaller" >nul 2>nul
if errorlevel 1 (
    echo PyInstaller is not installed.
    echo Run: py -3.11 -m pip install -r requirements.txt pyinstaller
    exit /b 1
)

if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

%PYTHON_BIN% -m PyInstaller --noconfirm "%SPEC_FILE%"
if errorlevel 1 (
    echo Build failed.
    exit /b 1
)

echo.
echo Build complete:
echo   %~dp0dist\%APP_NAME%\%APP_NAME%.exe
exit /b 0
