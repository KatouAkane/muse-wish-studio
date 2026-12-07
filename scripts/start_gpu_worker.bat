@echo off
setlocal EnableExtensions

for %%I in ("%~dp0..") do set "REPO_ROOT=%%~fI"
if defined MUSEWISH_GPU_VENV (
    set "GPU_VENV=%MUSEWISH_GPU_VENV%"
) else (
    set "GPU_VENV=%REPO_ROOT%\.venv-gpu"
)
if defined MUSEWISH_MODELS_DIR (
    set "MODELS_DIR=%MUSEWISH_MODELS_DIR%"
) else (
    set "MODELS_DIR=%REPO_ROOT%\.phase2_models"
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
        "%GPU_PY%" "%WORKER_SCRIPT%" --models-dir "%MODELS_DIR%" --workspace-root "%REPO_ROOT%" --check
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

set "PRELOAD_ARGS="
if not "%PRELOAD%"=="" set "PRELOAD_ARGS=--preload %PRELOAD%"

cd /d "%REPO_ROOT%"
"%GPU_PY%" "%WORKER_SCRIPT%" --host %HOST% --port %PORT% --models-dir "%MODELS_DIR%" --workspace-root "%REPO_ROOT%" %PRELOAD_ARGS%
exit /b %ERRORLEVEL%
