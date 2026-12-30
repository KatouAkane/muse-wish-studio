@echo off
setlocal EnableExtensions

for %%I in ("%~dp0..") do set "REPO_ROOT=%%~fI"
if defined MUSEWISH_GPU_VENV (
    set "GPU_VENV=%MUSEWISH_GPU_VENV%"
) else (
    set "GPU_VENV=%REPO_ROOT%\.venv-gpu"
)
if defined MUSEWISH_PHASE2_LOCK (
    set "LOCK_FILE=%MUSEWISH_PHASE2_LOCK%"
) else (
    set "LOCK_FILE=%REPO_ROOT%\scripts\phase2_lock.json"
)
if defined MUSEWISH_MODELS_DIR (
    set "MODELS_DIR=%MUSEWISH_MODELS_DIR%"
) else (
    set "MODELS_DIR=%REPO_ROOT%\.phase2_models"
)
if defined MUSEWISH_PYTORCH_INDEX_URL (
    set "PYTORCH_INDEX_URL=%MUSEWISH_PYTORCH_INDEX_URL%"
) else (
    set "PYTORCH_INDEX_URL=https://download.pytorch.org/whl/cu128"
)
set "VERIFIER=%REPO_ROOT%\scripts\verify_phase2_lock.py"
set "DRY_RUN=0"

if /I "%~1"=="--dry-run" set "DRY_RUN=1"
if /I "%~1"=="--check" set "DRY_RUN=1"

if "%GPU_VENV%"=="" (
    echo [ERROR] GPU_VENV path resolved empty. Aborting safely.
    exit /b 1
)

if not exist "%LOCK_FILE%" (
    echo [ERROR] Phase 2 lock manifest not found: %LOCK_FILE%
    exit /b 1
)

echo ============================================================================
echo   MuseWish Studio - Phase 2 Local 8GB GPU Commercial Setup ^(Pinned Lock^)
echo   Commercial Clean-Room Green-List ONLY ^(MIT / Apache-2.0^)
echo ============================================================================
echo   Target Venv : %GPU_VENV%
echo   Models Dir  : %MODELS_DIR%
echo   Lock File   : %LOCK_FILE%
echo   Green-List  :
echo     1. ACE-Step 1.5  ^(MIT^)        - Pinned commit + LICENSE + weight SHA-256
echo     2. OpenVoice V2  ^(MIT^)        - Pinned commit + LICENSE + weight SHA-256
echo     3. CosyVoice 2   ^(Apache-2.0^) - Pinned commit + LICENSE + weight SHA-256
echo     4. demucs==4.0.1 ^(MIT^)        - Exact pinned stem separator ^(clean deps^)
echo     5. basic-pitch==0.4.0 ^(Apache-2.0^) - Exact pinned ONNX audio-to-MIDI
echo ============================================================================

where nvidia-smi >nul 2>&1
if errorlevel 1 (
    echo [WARN] nvidia-smi not detected. CUDA GPU acceleration requires an 8GB+ NVIDIA GPU.
) else (
    echo [INFO] Detected NVIDIA GPU:
    nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader
)

if "%DRY_RUN%"=="1" (
    echo [CHECK] Dry-run mode enabled. No virtual environment or model downloads performed.
    python "%VERIFIER%" --lock "%LOCK_FILE%" --check-install
    if errorlevel 1 (
        echo [ERROR] Phase 2 lock manifest validation failed.
        exit /b 1
    )
    if exist "%GPU_VENV%\Scripts\python.exe" (
        echo [CHECK] Existing GPU venv detected at: %GPU_VENV%
    ) else (
        echo [CHECK] GPU venv not created yet. Run without --check to provision %GPU_VENV%.
    )
    exit /b 0
)

python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python 3.10-3.12 not found in PATH.
    exit /b 1
)

python "%VERIFIER%" --lock "%LOCK_FILE%" --check-install
if errorlevel 1 (
    echo [ERROR] Phase 2 lock manifest validation failed. Aborting install.
    exit /b 1
)

if not exist "%GPU_VENV%\Scripts\python.exe" (
    echo [Step 1/5] Creating isolated GPU virtual environment at %GPU_VENV% ...
    python -m venv "%GPU_VENV%"
    if errorlevel 1 (
        echo [ERROR] Failed to create %GPU_VENV%.
        exit /b 1
    )
)

set "GPU_PY=%GPU_VENV%\Scripts\python.exe"

echo [Step 2/5] Installing exact pinned build tools ^(pip==24.3.1, setuptools==75.6.0, wheel==0.45.1^) and PyTorch CUDA wheels...
"%GPU_PY%" -m pip install pip==24.3.1 setuptools==75.6.0 wheel==0.45.1
if errorlevel 1 (
    echo [ERROR] Failed to install pinned build tools ^(pip/setuptools/wheel^).
    exit /b 1
)
"%GPU_PY%" -m pip install torch==2.8.0 torchaudio==2.8.0 torchvision==0.23.0 --index-url "%PYTORCH_INDEX_URL%"
if errorlevel 1 (
    echo [ERROR] Failed to install pinned PyTorch CUDA wheels.
    exit /b 1
)

echo [Step 3/5] Installing exact pinned REST worker ^& neural inference runtime...
"%GPU_PY%" -m pip install setuptools==75.6.0 fastapi==0.115.6 "uvicorn[standard]==0.34.0" numpy==2.1.3 scipy==1.14.1 soundfile==0.12.1 huggingface_hub==0.36.2 safetensors==0.4.5 einops==0.8.1 transformers==4.57.6 diffusers==0.37.1 accelerate==1.12.0 loguru==0.7.3 vector-quantize-pytorch==1.21.2 diskcache==5.6.3 toml==0.10.2 hyperpyyaml==1.2.2 ruamel.yaml==0.18.10 conformer==0.3.2 inflect==7.4.0 x-transformers==2.11.24 tiktoken==0.9.0 more-itertools==10.6.0
if errorlevel 1 (
    echo [ERROR] Failed to install pinned worker runtime packages.
    exit /b 1
)
"%GPU_PY%" -m pip install --no-build-isolation --no-deps openai-whisper==20240930
if errorlevel 1 (
    echo [ERROR] Failed to install pinned whisper mel frontend helper.
    exit /b 1
)

echo [Step 4/5] Installing exact pinned commercial green-list alchemy tools ^(demucs==4.0.1 MIT + basic-pitch==0.4.0 Apache-2.0^)...
"%GPU_PY%" -m pip install setuptools==75.6.0 numpy==2.1.3 scipy==1.14.1 onnxruntime==1.20.1 librosa==0.11.0 mir-eval==0.8.2 pretty-midi==0.2.11.post0 resampy==0.4.2 scikit-learn==1.6.1 dora-search==0.1.13 julius==0.2.8 openunmix==1.3.0 pyyaml==6.0.2 tqdm==4.67.1 treetable==0.2.6 retrying==1.3.4
if errorlevel 1 (
    echo [ERROR] Failed to install pinned alchemy runtime dependencies.
    exit /b 1
)
"%GPU_PY%" -m pip install --no-build-isolation --no-deps demucs==4.0.1 basic-pitch==0.4.0
if errorlevel 1 (
    echo [ERROR] Failed to install pinned demucs/basic-pitch packages.
    exit /b 1
)

"%GPU_PY%" "%VERIFIER%" --lock "%LOCK_FILE%" --verify-packages build_tools pytorch runtime model_inference alchemy_deps alchemy
if errorlevel 1 (
    echo [ERROR] Installed package versions did not match pinned phase2_lock.json. Aborting!
    exit /b 1
)

"%GPU_PY%" "%VERIFIER%" --lock "%LOCK_FILE%" --verify-alchemy-runtime
if errorlevel 1 (
    echo [ERROR] Clean commercial alchemy runtime verification failed. Aborting!
    exit /b 1
)

echo [Step 5/5] Syncing and verifying audited pinned model commits, licenses, and weight SHA-256 digests...
where git >nul 2>&1
if errorlevel 1 (
    echo [ERROR] git not found in PATH; cannot verify pinned model commits. Aborting!
    exit /b 1
)

"%GPU_PY%" "%VERIFIER%" --lock "%LOCK_FILE%" --sync-repos "%MODELS_DIR%"
if errorlevel 1 (
    echo [ERROR] Pinned repository commit, license, or weight SHA-256 verification failed. Aborting!
    exit /b 1
)

echo ============================================================================
echo   [DONE] Phase 2 isolated 8GB GPU environment verified and provisioned at %GPU_VENV%
echo   Run your decoupled REST GPU worker on http://127.0.0.1:8019
echo   ^(or set MUSEWISH_LOCAL_GPU_URL^) and MuseWish Studio will auto-detect Core 2.
echo ============================================================================
exit /b 0
