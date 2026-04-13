@echo off
setlocal

cd /d "%~dp0"

set "APP_NAME=音声自動分割ツール"
set "SPEC_FILE=%~dp0音声自動分割ツール_windows.spec"
set "PYTHON_CMD="

py -3.11 -c "import sys" >nul 2>nul
if not errorlevel 1 (
    set "PYTHON_CMD=py -3.11"
)

if not defined PYTHON_CMD (
    where python >nul 2>nul
    if not errorlevel 1 (
        python -c "import sys; assert sys.version_info[:2] == (3, 11), 'Python 3.11 required'" >nul 2>nul
        if not errorlevel 1 (
            set "PYTHON_CMD=python"
        )
    )
)

if not defined PYTHON_CMD (
    echo Python 3.11 not found.
    echo Install Python 3.11, and enable either the py launcher or Add python.exe to PATH.
    exit /b 1
)

call %PYTHON_CMD% -c "import PyInstaller" >nul 2>nul
if errorlevel 1 (
    echo PyInstaller is not installed.
    echo Run: py -3.11 -m pip install -r requirements.txt pyinstaller
    exit /b 1
)

if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

call %PYTHON_CMD% -m PyInstaller --noconfirm "%SPEC_FILE%"
if errorlevel 1 (
    echo Build failed.
    exit /b 1
)

echo.
echo Build complete:
echo   %~dp0dist\%APP_NAME%\%APP_NAME%.exe
exit /b 0
