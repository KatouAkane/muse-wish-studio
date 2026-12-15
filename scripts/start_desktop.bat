@echo off
setlocal EnableExtensions
set "PYTHONDONTWRITEBYTECODE=1"
cd /d "%~dp0.."
set "MUSEWISH_ROOT=%CD%"
set "MUSEWISH_PYTHON=python"
if exist ".venv\Scripts\python.exe" set "MUSEWISH_PYTHON=%CD%\.venv\Scripts\python.exe"
if /i "%~1"=="--check" goto check
if /i "%~1"=="--edge" goto edge
where cargo >nul 2>&1
if errorlevel 1 goto edge
if /i "%~1"=="--build" (
  cargo build --release --manifest-path desktop-tauri\Cargo.toml
  exit /b
)
cargo run --manifest-path desktop-tauri\Cargo.toml -- %*
exit /b %errorlevel%
:edge
"%MUSEWISH_PYTHON%" scripts\desktop_host.py %*
exit /b %errorlevel%
:check
"%MUSEWISH_PYTHON%" scripts\desktop_host.py --check
if errorlevel 1 exit /b 1
where cargo >nul 2>&1
if errorlevel 1 exit /b 0
cargo check --manifest-path desktop-tauri\Cargo.toml
exit /b %errorlevel%
