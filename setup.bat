@echo off
rem First-time setup: creates a Python environment, installs everything, runs the tests and builds
rem voicechanger\dist\VoiceChanger\VoiceChanger.exe. Run it again after pulling changes to rebuild.
rem Needs: Windows 10/11, Python 3.10-3.12 (3.11 recommended), ~12 GB free disk, internet.
setlocal
cd /d "%~dp0"

echo === Voice Changer setup ===
tasklist /FI "IMAGENAME eq VoiceChanger.exe" | find /I "VoiceChanger.exe" >nul
if not errorlevel 1 (
    echo VoiceChanger.exe is running. Close it first: the build replaces its folder.
    goto :fail
)

rem --- 1. Python ---------------------------------------------------------------
set "PY="
py -3.11 --version >nul 2>&1 && set "PY=py -3.11"
if not defined PY (
    python --version >nul 2>&1 && set "PY=python"
)
if not defined PY (
    echo Python not found. Install Python 3.11 from https://www.python.org/downloads/
    echo and tick "Add python.exe to PATH" in the installer.
    goto :fail
)
echo Using:
%PY% --version

rem --- 2. Private environment (.venv), so nothing clashes with other projects ---
if not exist ".venv\Scripts\python.exe" (
    echo Creating .venv ...
    %PY% -m venv .venv || goto :fail
)
set "VPY=%CD%\.venv\Scripts\python.exe"
"%VPY%" -m pip install --upgrade pip --quiet || goto :fail

rem --- 3. Packages ------------------------------------------------------------
echo Installing PyTorch with CUDA (about 2.5 GB, first time only) ...
"%VPY%" -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu118 || goto :fail
echo Installing the other packages ...
"%VPY%" -m pip install -r requirements.txt || goto :fail
rem its pinned versions don't install on Windows; the ones in requirements.txt work
"%VPY%" -m pip install infer-rvc-python --no-deps --quiet || goto :fail

rem --- 4. Tests --------------------------------------------------------------
echo Running tests ...
pushd voicechanger
"%VPY%" test_engine.py || (popd & goto :fail)

rem --- 5. Build (keeps your saved settings) -----------------------------------
if exist "dist\VoiceChanger\settings.json" copy /y "dist\VoiceChanger\settings.json" "%TEMP%\voicechanger-settings.json" >nul
echo Building the app (5-10 minutes) ...
"%VPY%" -m PyInstaller VoiceChanger.spec --noconfirm --log-level WARN || (popd & goto :fail)
if exist "%TEMP%\voicechanger-settings.json" move /y "%TEMP%\voicechanger-settings.json" "dist\VoiceChanger\settings.json" >nul
popd

rem --- 6. VB-Cable check --------------------------------------------------------
"%VPY%" -c "import sounddevice as sd, sys; sys.exit(0 if any('CABLE' in d['name'] for d in sd.query_devices()) else 1)"
if errorlevel 1 (
    echo.
    echo NOTE: VB-Cable is not installed. Get it from https://vb-audio.com/Cable/ and reboot,
    echo       otherwise games and Discord can't hear the changed voice.
)

echo.
echo === Done ===
echo Run: voicechanger\dist\VoiceChanger\VoiceChanger.exe
choice /C YN /M "Start it now"
if errorlevel 2 exit /b 0
start "" "voicechanger\dist\VoiceChanger\VoiceChanger.exe"
exit /b 0

:fail
echo.
echo Setup failed - see the messages above.
pause
exit /b 1
