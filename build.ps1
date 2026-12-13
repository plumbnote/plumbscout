# PlumbScout Native PyInstaller Build Script
# Requires: a .venv with the project installed (pip install -e .[dev]); PyInstaller is pinned below.

param(
    [Parameter(Mandatory=$false)]
    [switch]$Clean,

    [Parameter(Mandatory=$false)]
    [switch]$OneFile,

    [Parameter(Mandatory=$false)]
    [switch]$SmokeTest,

    # Interpreter to build with. Defaults to this repo's .venv so a stray `python` on PATH
    # (another project, another Python) never ends up inside the release.
    [Parameter(Mandatory=$false)]
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
# Windows PowerShell 5.1 has no $PSScriptRoot inside param() defaults.
if (-not $Python) { $Python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe" }
# Pinned so a release is reproducible; bump deliberately and re-run the smoke test.
$PyInstallerVersion = "6.22.3"

Write-Host "=== PlumbScout Native PyInstaller Build ===" -ForegroundColor Cyan

if (-not (Test-Path $Python) -and -not (Get-Command $Python -ErrorAction SilentlyContinue)) {
    Write-Host "Python not found: $Python" -ForegroundColor Red
    Write-Host "Create the venv first: py -3.11 -m venv .venv; .venv\Scripts\python -m pip install -e .[dev]" -ForegroundColor Yellow
    exit 1
}
$pythonVersion = & $Python --version 2>&1
Write-Host "Python: $pythonVersion ($Python)" -ForegroundColor Green

& $Python -c "import importlib.util, sys; sys.exit(importlib.util.find_spec('PySide6') is None)"
if ($LASTEXITCODE -ne 0) {
    Write-Host "PySide6 is missing from $Python; install the project first: $Python -m pip install -e .[dev]" -ForegroundColor Red
    exit 1
}

$installed = & $Python -c "import importlib.metadata as m`ntry: print(m.version('pyinstaller'))`nexcept m.PackageNotFoundError: print('')"
if ($installed -ne $PyInstallerVersion) {
    Write-Host "Installing PyInstaller $PyInstallerVersion..." -ForegroundColor Yellow
    & $Python -m pip install --disable-pip-version-check "pyinstaller==$PyInstallerVersion"
    if ($LASTEXITCODE -ne 0) { exit 1 }
}

# Verify icon asset
$iconPath = "assets/plumbscout.ico"
if (-not (Test-Path $iconPath)) {
    Write-Host "Missing icon file: $iconPath" -ForegroundColor Red
    exit 1
}

# Build command
$buildArgs = @(
    "plumbscout_app.py",
    "--noconfirm",
    "--windowed",
    "--name", "PlumbScout",
    "--icon", $iconPath,
    "--add-data", "assets/logo.png;assets",
    "--add-data", "assets/plumbscout.ico;assets",
    # `PlumbScout.exe skill path` prints this file; plumbscout_app.py pulls in the CLI and MCP server.
    "--add-data", "plumbscout/skill/SKILL.md;plumbscout/skill",
    "--add-data", "plumbscout/reference;plumbscout/reference",
    # Design system: bundled fonts, icons and their licence files.
    "--collect-data", "plumbnote_common",
    "--hidden-import", "PySide6.QtSvg",  # icons; imported inside a function, so make it explicit
    # The app uses only QtCore, QtGui and QtWidgets; PyInstaller's PySide6 hooks collect
    # those plus the platform plugins. Keep the rest of Qt out of the bundle.
    "--exclude-module", "PySide6.QtQml",
    "--exclude-module", "PySide6.QtQuick",
    "--exclude-module", "PySide6.QtQuickWidgets",
    "--exclude-module", "PySide6.QtNetwork",
    "--exclude-module", "PySide6.QtOpenGL",
    "--exclude-module", "PySide6.QtSql",
    "--exclude-module", "PySide6.QtTest",
    "--exclude-module", "PySide6.QtXml",
    "--exclude-module", "PySide6.QtDBus",
    "--exclude-module", "PySide6.QtConcurrent",
    "--exclude-module", "PySide6.QtDesigner",
    "--exclude-module", "PySide6.QtUiTools",
    "--exclude-module", "tkinter"
)

if ($Clean) {
    $buildArgs += "--clean"
}

if ($OneFile) {
    $buildArgs += "--onefile"
}

Write-Host "`nBuild command:" -ForegroundColor Yellow
Write-Host "$Python -m PyInstaller $($buildArgs -join ' ')" -ForegroundColor Cyan

# Run build
& $Python -m PyInstaller @buildArgs

if ($LASTEXITCODE -ne 0) {
    Write-Host "`nBuild failed!" -ForegroundColor Red
    exit 1
}

# Verify output
Write-Host "`nVerifying output..." -ForegroundColor Yellow
$distPath = if ($OneFile) { ".\dist\PlumbScout.exe" } else { ".\dist\PlumbScout\PlumbScout.exe" }
if (Test-Path $distPath) {
    $fileSize = (Get-Item $distPath).Length / 1MB
    Write-Host "PlumbScout.exe created at $distPath" -ForegroundColor Green
    Write-Host "  Size: $($fileSize.ToString('0.00')) MB" -ForegroundColor Green
} else {
    Write-Host "PlumbScout.exe not found at $distPath!" -ForegroundColor Red
    exit 1
}

if ($SmokeTest) {
    Write-Host "`nRunning offscreen executable smoke test..." -ForegroundColor Yellow
    & $Python scripts/smoke_test_exe.py $distPath
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Executable smoke test failed!" -ForegroundColor Red
        exit 1
    }
    Write-Host "Executable smoke test passed." -ForegroundColor Green
}

Write-Host "`nYou can run it with: $distPath" -ForegroundColor Cyan
