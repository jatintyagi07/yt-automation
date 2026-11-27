@echo off
setlocal EnableExtensions
title Antigravity Studio - Setup
cd /d "%~dp0"

echo ==============================================================
echo   Antigravity Studio - One-Click Setup
echo ==============================================================
echo.

choice /C YN /M "Do you have Python 3.10 or newer installed on this PC"
if errorlevel 2 goto no_python

rem ---------- find Python ----------
set "PY="
where py >nul 2>nul
if not errorlevel 1 set "PY=py"
if not defined PY (
    where python >nul 2>nul
    if not errorlevel 1 set "PY=python"
)
if not defined PY goto python_missing

%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
if errorlevel 1 goto python_old
echo.
echo [OK] Python found:
%PY% --version
goto step_venv

:no_python
echo.
echo Opening the official Python download page...
echo IMPORTANT: in the installer tick "Add python.exe to PATH" before clicking Install.
start "" "https://www.python.org/downloads/windows/"
echo.
echo After Python is installed, CLOSE this window and run setup.bat again.
pause
exit /b 0

:python_missing
echo.
echo [ERROR] Python is not reachable from this window (not in PATH).
echo Opening the official download page. Re-install with "Add python.exe to PATH" ticked,
echo then close this window and run setup.bat again.
start "" "https://www.python.org/downloads/windows/"
pause
exit /b 1

:python_old
echo.
echo [ERROR] Your Python is older than 3.10 (or only the Microsoft Store shortcut exists).
echo Opening the official download page. Install the latest Python 3, then run setup.bat again.
start "" "https://www.python.org/downloads/windows/"
pause
exit /b 1

rem ---------- virtual environment + packages ----------
:step_venv
echo.
echo [1/5] Creating virtual environment (.venv)...
if not exist ".venv\Scripts\python.exe" (
    %PY% -m venv .venv
    if errorlevel 1 goto fail
)

echo.
echo [2/5] Installing Python packages (this can take a few minutes)...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail

rem ---------- folders ----------
echo.
echo [3/5] Creating folders...
if not exist "videos" mkdir "videos"
if not exist "thumbnails" mkdir "thumbnails"
if not exist "music" mkdir "music"
echo Done. Put .mp3 / .wav files in the music folder for automatic background music.

rem ---------- Antigravity CLI ----------
echo.
echo [4/5] Checking Antigravity CLI (agy)...
where agy >nul 2>nul
if not errorlevel 1 goto agy_found

echo agy was not found on this PC.
choice /C YN /M "Install Antigravity CLI now"
if errorlevel 2 goto agy_skip
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://antigravity.google/cli/install.ps1 | iex"
echo.
echo If the install worked, CLOSE and REOPEN this window so PATH refreshes,
echo then run setup.bat again to continue with sign-in.
echo If it failed, install the CLI from https://antigravity.google/ and try again.
pause
exit /b 0

:agy_found
agy --version
echo.
choice /C YN /M "Sign in to your Google account in agy now (opens browser; type /exit when done)"
if errorlevel 2 goto agy_skip
agy
goto agy_done

:agy_skip
echo Skipped. You can sign in later by running:  agy
:agy_done

rem ---------- project files check ----------
echo.
echo [5/5] Checking project files...
if not exist "client_secrets.json" (
    echo [WARNING] client_secrets.json not found next to app.py.
    echo           Create it in Google Cloud Console: APIs and Services - Credentials - OAuth client ID - Desktop app.
    start "" "https://console.cloud.google.com/apis/credentials"
)
if not exist "faceless-shorts" (
    echo [NOTE] No faceless-shorts folder here. That is fine: in the app go to
    echo        Automation - Project Folder - Browse and select your template folder.
)

echo.
echo ==============================================================
echo   Setup complete.
echo   Start the app any time with:  run_app.bat
echo ==============================================================
choice /C YN /M "Launch the app now"
if errorlevel 2 goto end
".venv\Scripts\python.exe" app.py
goto end

:fail
echo.
echo [ERROR] A step failed. Scroll up to read the error, fix it, then run setup.bat again.
pause
exit /b 1

:end
endlocal
exit /b 0
