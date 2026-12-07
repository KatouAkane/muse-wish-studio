@echo off
setlocal EnableExtensions

for %%I in ("%~dp0..") do set "REPO_ROOT=%%~fI"
set "PYTHONPATH=%REPO_ROOT%"
set "HOST=127.0.0.1"
set "PORT=8765"
set "OPEN_BROWSER=1"
set "CHECK_ONLY=0"

:parse_args
if "%~1"=="" goto after_args
if /I "%~1"=="--no-browser" (
    set "OPEN_BROWSER=0"
    shift
    goto parse_args
)
if /I "%~1"=="--check" (
    set "CHECK_ONLY=1"
    set "OPEN_BROWSER=0"
    shift
    goto parse_args
)
if /I "%~1"=="--host" (
    set "HOST=%~2"
    shift
    shift
    goto parse_args
)
if /I "%~1"=="--port" (
    set "PORT=%~2"
    shift
    shift
    goto parse_args
)
shift
goto parse_args

:after_args
set "PY_EXE=python"
if exist "%REPO_ROOT%\.venv\Scripts\python.exe" (
    set "PY_EXE=%REPO_ROOT%\.venv\Scripts\python.exe"
)

"%PY_EXE%" --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python 3.10+ not found in PATH. Please install Python 3.11 or 3.12 first.
    exit /b 1
)

echo ============================================================================
echo   MuseWish Studio - Local Full-Screen Workbench Launcher (100%% MIT)
echo ============================================================================
echo   Repo Root : %REPO_ROOT%
echo   Python    : %PY_EXE%
echo   Workbench : http://%HOST%:%PORT%
if defined MUSEWISH_LOCAL_GPU_URL (
    echo   Core 2 GPU: %MUSEWISH_LOCAL_GPU_URL%
) else (
    echo   Core 2 GPU: http://127.0.0.1:8019 ^(standby until Phase 2 GPU worker is running^)
)
echo ============================================================================

if "%CHECK_ONLY%"=="1" (
    echo [CHECK] Check mode passed. Entrypoint: "%REPO_ROOT%\studio_cli.py" serve --host %HOST% --port %PORT%
    exit /b 0
)

"%PY_EXE%" -c "import fastapi, uvicorn, multipart, numpy, scipy, soundfile" >nul 2>&1
if errorlevel 1 (
    echo [MuseWish] Installing missing core MIT/BSD/Apache runtime dependencies...
    "%PY_EXE%" -m pip install --upgrade fastapi uvicorn python-multipart numpy scipy soundfile
    if errorlevel 1 (
        echo [ERROR] Failed to install core Python dependencies.
        exit /b 1
    )
)

if "%OPEN_BROWSER%"=="1" (
    start "" cmd /c "timeout /t 2 /nobreak >nul & start http://%HOST%:%PORT%"
)

cd /d "%REPO_ROOT%"
"%PY_EXE%" "%REPO_ROOT%\studio_cli.py" serve --host %HOST% --port %PORT%
exit /b %ERRORLEVEL%
