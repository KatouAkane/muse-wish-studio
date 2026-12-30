[CmdletBinding()]
param(
    [switch]$SkipPreflight
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$Stopwatch = [System.Diagnostics.Stopwatch]::StartNew()
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

function Resolve-PythonExe {
    $candidates = @()
    if (-not [string]::IsNullOrWhiteSpace($env:MUSEWISH_PYTHON)) {
        $candidates += $env:MUSEWISH_PYTHON
    }
    $candidates += (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe")
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($null -ne $cmd -and -not [string]::IsNullOrWhiteSpace($cmd.Source)) {
        $candidates += $cmd.Source
    }
    foreach ($candidate in $candidates) {
        if (-not [string]::IsNullOrWhiteSpace($candidate) -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            return $candidate
        }
    }
    throw "Python 3.12+ executable not found. Set MUSEWISH_PYTHON or install Python 3.12."
}

$PythonExe = Resolve-PythonExe
Write-Host "[1/5] git diff --check ($ProjectRoot)"
& git -C $ProjectRoot diff --check
if ($LASTEXITCODE -ne 0) {
    throw "git diff --check failed with exit code $LASTEXITCODE."
}

Write-Host "[2/5] PowerShell AST syntax verification (*.ps1)"
$psFiles = @(Get-ChildItem -LiteralPath $ProjectRoot -Recurse -Filter "*.ps1" -File)
foreach ($file in $psFiles) {
    $tokens = $null
    $parseErrors = $null
    [void][System.Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$tokens, [ref]$parseErrors)
    if ($null -ne $parseErrors -and $parseErrors.Count -gt 0) {
        $firstErr = $parseErrors[0]
        throw "PowerShell syntax error in '$($file.FullName)' at line $($firstErr.Extent.StartLineNumber): $($firstErr.Message)"
    }
}

$TempWorkDir = Join-Path ([System.IO.Path]::GetTempPath()) ("mws_check_" + [guid]::NewGuid().ToString("N"))
$IsolatedData = Join-Path $TempWorkDir "data"
$IsolatedControl = Join-Path $TempWorkDir "control"
New-Item -ItemType Directory -Path (Join-Path $IsolatedData "projects") -Force | Out-Null
New-Item -ItemType Directory -Path $IsolatedControl -Force | Out-Null

$PrevBytecode = $env:PYTHONDONTWRITEBYTECODE
$PrevPythonPath = $env:PYTHONPATH
$PrevDataRoot = $env:MUSEWISH_DATA_ROOT
$PrevProjectsDir = $env:MUSEWISH_PROJECTS_DIR
$PrevControlDir = $env:MUSEWISH_CONTROL_DIR

$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTHONPATH = $ProjectRoot
$env:MUSEWISH_DATA_ROOT = $IsolatedData
$env:MUSEWISH_PROJECTS_DIR = (Join-Path $IsolatedData "projects")
$env:MUSEWISH_CONTROL_DIR = $IsolatedControl

try {
    if (-not $SkipPreflight) {
        Write-Host "[3/5] Frontend typecheck, bundle parity, JS syntax, CC0 recordings, genre packs and Phase 2 lock"
        $previousMcpPython = $env:MUSEWISH_PYTHON
        try {
            $env:MUSEWISH_PYTHON = $PythonExe
            & node (Join-Path $ProjectRoot "plugin\scripts\check-frontends.mjs")
            if ($LASTEXITCODE -ne 0) { throw "Frontend type/build verification failed." }
        } finally {
            $env:MUSEWISH_PYTHON = $previousMcpPython
        }
        $jsTargets = @(
            "frontend\studio.js",
            "frontend\web_synth.js",
            "frontend\mv_exporter.js",
            "frontend\performance.js",
            "frontend\capture.js",
            "plugin\server\index.mjs",
            "plugin\scripts\build-ui.mjs",
            "plugin\tests\smoke_mcp.mjs"
        )
        foreach ($rel in $jsTargets) {
            $fullJs = Join-Path $ProjectRoot $rel
            & node --check $fullJs
            if ($LASTEXITCODE -ne 0) {
                throw "node --check failed on '$rel' (exit code $LASTEXITCODE)."
            }
        }
        & $PythonExe -B (Join-Path $ProjectRoot "scripts\build_cc0_sample_bank.py") --verify
        if ($LASTEXITCODE -ne 0) { throw "CC0 sample bank verify failed." }
        & $PythonExe -B (Join-Path $ProjectRoot "studio_cli.py") validate-pack | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "studio_cli.py validate-pack failed." }
        & $PythonExe -B (Join-Path $ProjectRoot "scripts\verify_phase2_lock.py") --check-install | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "verify_phase2_lock.py --check-install failed." }
    } else {
        Write-Host "[3/5] Skipping preflight (-SkipPreflight)"
    }

    Write-Host "[4/5] Offline unit test suite from isolated system temp CWD"
    Push-Location -LiteralPath $TempWorkDir
    try {
        $TestsDir = Join-Path $ProjectRoot "tests"
        & $PythonExe -B -m unittest discover -s $TestsDir -p "test_*.py" -v
        if ($LASTEXITCODE -ne 0) {
            throw "Unit test suite failed with exit code $LASTEXITCODE."
        }
    } finally {
        Pop-Location
    }
} finally {
    $env:PYTHONDONTWRITEBYTECODE = $PrevBytecode
    $env:PYTHONPATH = $PrevPythonPath
    $env:MUSEWISH_DATA_ROOT = $PrevDataRoot
    $env:MUSEWISH_PROJECTS_DIR = $PrevProjectsDir
    $env:MUSEWISH_CONTROL_DIR = $PrevControlDir
    if (Test-Path -LiteralPath $TempWorkDir) {
        Remove-Item -LiteralPath $TempWorkDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}

Write-Host "[5/5] Bytecode & source-repo hygiene check (zero __pycache__ / *.pyc / projects / .musewish-control)"
$pycacheDirs = @(Get-ChildItem -LiteralPath $ProjectRoot -Recurse -Directory -Filter "__pycache__" -Force -ErrorAction SilentlyContinue)
$pycFiles = @(
    Get-ChildItem -LiteralPath $ProjectRoot -Recurse -File -Force -ErrorAction SilentlyContinue |
        Where-Object { $_.Extension -in @(".pyc", ".pyo") }
)
if ($pycacheDirs.Count -gt 0 -or $pycFiles.Count -gt 0) {
    throw "Bytecode residue detected under '$ProjectRoot' (__pycache__=$($pycacheDirs.Count), pyc/pyo=$($pycFiles.Count)). Always invoke Python with -B."
}
foreach ($forbiddenDir in @("projects", ".musewish-control", "_handoff")) {
    if (Test-Path -LiteralPath (Join-Path $ProjectRoot $forbiddenDir)) {
        throw "Worktree hygiene violation: '$forbiddenDir' must not exist inside source repository '$ProjectRoot'."
    }
}

$Stopwatch.Stop()
$elapsed = [Math]::Round($Stopwatch.Elapsed.TotalSeconds, 2)
Write-Host "[CHECK PASS] muse-wish-studio all gates green (${elapsed}s)"
exit 0
