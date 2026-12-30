@echo off
setlocal EnableExtensions
set "PYTHONDONTWRITEBYTECODE=1"

for %%I in ("%~dp0..") do set "REPO_ROOT=%%~fI"
set "PYTHONPATH=%REPO_ROOT%"
set "DATA_ROOT=%REPO_ROOT%"
if defined MUSEWISH_DATA_ROOT (
    set "DATA_ROOT=%MUSEWISH_DATA_ROOT%"
) else (
    for /f "usebackq delims=" %%D in (`python -B -c "from studio_core.safe_fs import resolve_data_root; print(resolve_data_root(r'%REPO_ROOT%'))"`) do set "DATA_ROOT=%%D"
)
if defined MUSEWISH_GPU_VENV (
    set "GPU_VENV=%MUSEWISH_GPU_VENV%"
) else (
    set "GPU_VENV=%DATA_ROOT%\.venv-gpu"
)
if defined MUSEWISH_MODELS_DIR (
    set "MODELS_DIR=%MUSEWISH_MODELS_DIR%"
) else (
    set "MODELS_DIR=%DATA_ROOT%\.phase2_models"
)
if defined MUSEWISH_PHASE2_LOCK (
    set "LOCK_FILE=%MUSEWISH_PHASE2_LOCK%"
) else (
    set "LOCK_FILE=%REPO_ROOT%\scripts\phase2_lock.json"
)

set "GPU_PY=%GPU_VENV%\Scripts\python.exe"
set "VERIFIER=%REPO_ROOT%\scripts\verify_phase2_lock.py"
set "WORKER_SCRIPT=%REPO_ROOT%\scripts\gpu_worker_server.py"
set "HOST=127.0.0.1"
set "PORT=8019"
set "PRELOAD="
set "IDLE_UNLOAD_SEC="
set "CHECK_ONLY=0"

:parse_args
if "%~1"=="" goto after_args
if /I "%~1"=="--check" (
    set "CHECK_ONLY=1"
    shift
    goto parse_args
)
if /I "%~1"=="--dry-run" (
    set "CHECK_ONLY=1"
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
if /I "%~1"=="--preload" (
    set "PRELOAD=%~2"
    shift
    shift
    goto parse_args
)
if /I "%~1"=="--idle-unload-sec" (
    set "IDLE_UNLOAD_SEC=%~2"
    shift
    shift
    goto parse_args
)
shift
goto parse_args

:after_args
echo ============================================================================
echo   MuseWish Studio - Phase 2 Local 8GB GPU REST Worker Launcher (:8019)
echo   Single-Slot VRAM Swap: ACE-Step 1.5 / OpenVoice V2 / CosyVoice 2
echo ============================================================================
echo   Repo Root  : %REPO_ROOT%
echo   GPU Venv   : %GPU_VENV%
echo   Models Dir : %MODELS_DIR%
echo   Endpoint   : http://%HOST%:%PORT%
echo ============================================================================

python "%VERIFIER%" --lock "%LOCK_FILE%" --check-install
if errorlevel 1 (
    echo [ERROR] Phase 2 lock manifest validation failed.
    exit /b 1
)

if "%CHECK_ONLY%"=="1" (
    if exist "%GPU_PY%" (
        "%GPU_PY%" "%WORKER_SCRIPT%" --models-dir "%MODELS_DIR%" --workspace-root "%DATA_ROOT%" --check
        if errorlevel 1 (
            echo [ERROR] GPU worker preflight check failed.
            exit /b 1
        )
    ) else (
        echo [CHECK] GPU venv not created yet; run scripts\setup_phase2_gpu.bat first.
    )
    echo [CHECK] Check mode passed. Entrypoint: "%WORKER_SCRIPT%" --host %HOST% --port %PORT%
    exit /b 0
)

if not exist "%GPU_PY%" (
    echo [ERROR] Isolated GPU virtual environment not found at %GPU_VENV%.
    echo         Run scripts\setup_phase2_gpu.bat first.
    exit /b 1
)

"%GPU_PY%" "%VERIFIER%" --lock "%LOCK_FILE%" --verify-packages build_tools pytorch runtime model_inference alchemy_deps alchemy
if errorlevel 1 (
    echo [ERROR] Pinned GPU package verification failed. Run scripts\setup_phase2_gpu.bat to repair.
    exit /b 1
)

if /i "%HOST%"=="127.0.0.1" if defined MUSEWISH_REMOTE_GPU_URL set "MUSEWISH_WORKER_TOKEN="
set "PRELOAD_ARGS="
if not "%PRELOAD%"=="" set "PRELOAD_ARGS=--preload %PRELOAD%"
set "IDLE_ARGS="
if not "%IDLE_UNLOAD_SEC%"=="" set "IDLE_ARGS=--idle-unload-sec %IDLE_UNLOAD_SEC%"

cd /d "%REPO_ROOT%"
"%GPU_PY%" "%WORKER_SCRIPT%" --host %HOST% --port %PORT% --models-dir "%MODELS_DIR%" --workspace-root "%DATA_ROOT%" %PRELOAD_ARGS% %IDLE_ARGS%
exit /b %ERRORLEVEL%
