@echo off
REM Usage: run_windows.bat 192.168.0.232   (the LAN IP of THIS PC, as seen by the TV)
if "%1"=="" (
  echo Usage: run_windows.bat ^<PC-LAN-IP^>
  exit /b 1
)

cd /d "%~dp0src"

REM Create the virtual environment on first run
if not exist .venv (
  echo Creating virtual environment...
  python -m venv .venv
  if errorlevel 1 (
    echo Could not create the virtual environment. Is Python 3.12+ installed and on PATH?
    exit /b 1
  )
)
call .venv\Scripts\activate

REM This project needs Python 3.12 or newer
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)"
if errorlevel 1 (
  echo Python 3.12 or newer is required.
  exit /b 1
)

REM Only run pip when something from requirements.txt is missing
python check_requirements.py
if errorlevel 1 (
  echo Installing missing requirements...
  python -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Installing the requirements failed - see the error above. Make sure you are online and use Python 3.12 or newer.
    exit /b 1
  )
) else (
  echo Requirements already installed.
)

set MSX_URL=http://%1:8000
set SESSION_FILE_STORAGE_PATH=%~dp0jmsx_session
REM Jellyfin address used by the TV web page (change if Jellyfin runs on another machine)
if not defined JELLYFIN_URL set JELLYFIN_URL=http://%1:8096
REM Quality: allow up to 120 Mbps (the highest option in Jellyfin's own apps) so that high-bitrate H.264 is copied, not re-encoded
if not defined MAX_BITRATE_MBPS set MAX_BITRATE_MBPS=120
REM Keep 5.1 sound instead of mixing down to stereo (if the TV browser has no sound or crackles, remove this line)
REM if not defined MAX_AUDIO_CHANNELS set MAX_AUDIO_CHANNELS=6
echo Starting bridge at %MSX_URL%   (TV page: %MSX_URL%/tv/)
python -m uvicorn app.app:app --host 0.0.0.0 --port 8000
