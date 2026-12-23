@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto setup
if not exist "models\hand_landmarker.task" goto setup
if not exist "models\face_landmarker.task" goto setup
goto launch

:setup
call setup.cmd
if errorlevel 1 (
    echo.
    echo VisionQ setup failed. Check the error above and retry when downloads are available.
    pause
    exit /b 1
)

:launch
".venv\Scripts\python.exe" visionq.py %*
set "VISIONQ_RESULT=%errorlevel%"
if not "%VISIONQ_RESULT%"=="0" pause
exit /b %VISIONQ_RESULT%
