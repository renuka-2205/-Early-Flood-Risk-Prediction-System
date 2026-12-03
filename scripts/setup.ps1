# One-time setup on Windows. Run from the project folder:
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
# Kept outside the project: TensorFlow's file paths are too long for deep folders.
$venv = Join-Path $env:LOCALAPPDATA "floodrisk\venv"
$python = Join-Path $venv "Scripts\python.exe"

function Confirm-Step($what) {
    if ($LASTEXITCODE -ne 0) { throw "$what failed." }
}

if (-not (Test-Path $python)) {
    py -3.13 -m venv $venv
    Confirm-Step "Creating the Python environment"
}
& $python -m pip install -r (Join-Path $root "requirements.txt")
Confirm-Step "Installing Python packages"

Push-Location (Join-Path $root "frontend")
npm install
Confirm-Step "npm install"
npm run build
Confirm-Step "Building the web interface"
Pop-Location

& $python (Join-Path $root "scripts\download_data.py")
Confirm-Step "Downloading data"
& $python (Join-Path $root "scripts\train_models.py")
Confirm-Step "Training"
Write-Host "Setup finished. Start the application with start.bat"
