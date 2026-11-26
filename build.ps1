# PlumbScout 1.0.0 Native PyInstaller Build Script
# Requires: PyInstaller, PySide6

param(
    [Parameter(Mandatory=$false)]
    [switch]$Clean,

    [Parameter(Mandatory=$false)]
    [switch]$OneFile
)

$ErrorActionPreference = "Stop"

Write-Host "=== PlumbScout 1.0.0 Native PyInstaller Build ===" -ForegroundColor Cyan

# Check Python
Write-Host "Checking Python..." -ForegroundColor Yellow
$pythonVersion = python --version 2>&1
Write-Host "Python: $pythonVersion" -ForegroundColor Green

# Check PyInstaller
Write-Host "Checking PyInstaller..." -ForegroundColor Yellow
if (-not (Get-Command pyinstaller -ErrorAction SilentlyContinue)) {
    Write-Host "Installing PyInstaller..." -ForegroundColor Yellow
    pip install pyinstaller
}

# Check PySide6
Write-Host "Checking PySide6..." -ForegroundColor Yellow
& python -c "import PySide6" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installing PySide6..." -ForegroundColor Yellow
    pip install PySide6
}

# Build command
$buildArgs = @(
    "plumbscout_app.py",
    "--noconfirm",
    "--windowed",
    "--name", "PlumbScout",
    "--add-data", "assets/logo.png;assets",
    "--add-data", "example;example",
    "--collect-all", "PySide6"
)

if ($Clean) {
    $buildArgs += "--clean"
}

if ($OneFile) {
    $buildArgs += "--onefile"
}

Write-Host "`nBuild command:" -ForegroundColor Yellow
Write-Host "pyinstaller $($buildArgs -join ' ')" -ForegroundColor Cyan

# Run build
& pyinstaller @buildArgs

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
    Write-Host "`nYou can run it with: $distPath" -ForegroundColor Cyan
} else {
    Write-Host "PlumbScout.exe not found at $distPath!" -ForegroundColor Red
    exit 1
}
