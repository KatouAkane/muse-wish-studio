[CmdletBinding()]
param(
    [string]$TargetDir = (Join-Path $env:USERPROFILE ".gemini\config\plugins\muse-wish-studio"),
    [switch]$DryRun,
    [switch]$SkipSmoke
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$PluginSrc = Join-Path $ProjectRoot "plugin"

function Assert-NoReparsePoint([string]$PathToCheck) {
    if (-not (Test-Path -LiteralPath $PathToCheck)) { return }
    $item = Get-Item -LiteralPath $PathToCheck -Force
    if (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw "Security block: symlink or reparse point detected at '$PathToCheck'."
    }
}

Assert-NoReparsePoint $ProjectRoot
Assert-NoReparsePoint $PluginSrc
Assert-NoReparsePoint $TargetDir

$SyncEntries = @(
    "plugin.json",
    "mcp_config.json",
    "README.md",
    "package.json",
    "package-lock.json",
    "assets",
    "rules",
    "skills",
    "scripts",
    "server",
    "src",
    "tests"
)

foreach ($rel in $SyncEntries) {
    $s = Join-Path $PluginSrc $rel
    if (-not (Test-Path -LiteralPath $s)) {
        throw "Missing required plugin source entry: '$s'"
    }
    Assert-NoReparsePoint $s
}

if ($DryRun) {
    Write-Host "[DRY RUN] Would sync '$PluginSrc' -> '$TargetDir' and rebuild dist/app.html"
    foreach ($rel in $SyncEntries) {
        Write-Host "  ~ $rel"
    }
    exit 0
}

if (-not (Test-Path -LiteralPath $TargetDir)) {
    New-Item -ItemType Directory -Path $TargetDir -Force | Out-Null
}

foreach ($rel in $SyncEntries) {
    $srcPath = Join-Path $PluginSrc $rel
    $dstPath = Join-Path $TargetDir $rel
    Assert-NoReparsePoint $dstPath
    if (Test-Path -LiteralPath $srcPath -PathType Container) {
        if (Test-Path -LiteralPath $dstPath) {
            Remove-Item -LiteralPath $dstPath -Recurse -Force
        }
        Copy-Item -LiteralPath $srcPath -Destination $dstPath -Recurse -Force
    } else {
        $tmpFile = "$dstPath.sync.tmp"
        Copy-Item -LiteralPath $srcPath -Destination $tmpFile -Force
        Move-Item -LiteralPath $tmpFile -Destination $dstPath -Force
    }
}

if (-not (Test-Path -LiteralPath (Join-Path $TargetDir "node_modules\esbuild"))) {
    Write-Host "[sync-plugin] Installing plugin npm dependencies in '$TargetDir'..."
    & npm ci --prefix $TargetDir
    if ($LASTEXITCODE -ne 0) { throw "npm ci failed in '$TargetDir'." }
}

Write-Host "[sync-plugin] Building MCP App single-file bundle..."
& node (Join-Path $TargetDir "scripts\build-ui.mjs")
if ($LASTEXITCODE -ne 0) { throw "build-ui.mjs failed." }

& node --check (Join-Path $TargetDir "server\index.mjs")
if ($LASTEXITCODE -ne 0) { throw "server/index.mjs syntax check failed." }

if (-not $SkipSmoke) {
    Write-Host "[sync-plugin] Running isolated MCP stdio smoke verification..."
    $TempSmoke = Join-Path ([System.IO.Path]::GetTempPath()) ("mws_plugin_smoke_" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path (Join-Path $TempSmoke "projects") -Force | Out-Null
    $PrevProj = $env:MUSEWISH_PROJECTS_DIR
    $PrevData = $env:MUSEWISH_DATA_ROOT
    $PrevCtrl = $env:MUSEWISH_CONTROL_DIR
    $PrevWs = $env:MUSEWISH_WORKSPACE
    $PrevPyc = $env:PYTHONDONTWRITEBYTECODE
    $env:MUSEWISH_WORKSPACE = $ProjectRoot
    $env:MUSEWISH_DATA_ROOT = $TempSmoke
    $env:MUSEWISH_PROJECTS_DIR = (Join-Path $TempSmoke "projects")
    $env:MUSEWISH_CONTROL_DIR = (Join-Path $TempSmoke "control")
    $env:PYTHONDONTWRITEBYTECODE = "1"
    try {
        & node (Join-Path $PluginSrc "tests\smoke_mcp.mjs") $TargetDir
        if ($LASTEXITCODE -ne 0) { throw "Repo engine MCP smoke check failed." }
        & node (Join-Path $TargetDir "tests\smoke_mcp.mjs")
        if ($LASTEXITCODE -ne 0) { throw "Installed 6-stage MCP smoke check failed." }
    } finally {
        $env:MUSEWISH_PROJECTS_DIR = $PrevProj
        $env:MUSEWISH_DATA_ROOT = $PrevData
        $env:MUSEWISH_CONTROL_DIR = $PrevCtrl
        $env:MUSEWISH_WORKSPACE = $PrevWs
        $env:PYTHONDONTWRITEBYTECODE = $PrevPyc
        Get-ChildItem -LiteralPath $ProjectRoot -Recurse -Directory -Filter "__pycache__" -Force -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
        if (Test-Path -LiteralPath $TempSmoke) {
            Remove-Item -LiteralPath $TempSmoke -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

Write-Host "[SYNC PASS] muse-wish-studio mirrored and verified at '$TargetDir'."
exit 0
