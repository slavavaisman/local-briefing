# Start Local Briefing on Windows.
#
# The first run creates .venv and installs the dependencies.
#
#   .\run.ps1
#   .\run.ps1 -Port 9000
#   .\run.ps1 -BindAddress 0.0.0.0
#
# If PowerShell blocks the script, run:
#   powershell -ExecutionPolicy Bypass -File .\run.ps1
#
param(
    [int]$Port = 0,
    [string]$BindAddress = ""
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

# Read APP_HOST / APP_PORT from .env when present, so this launcher behaves
# like run.sh. Command-line parameters still take precedence.
if (Test-Path -LiteralPath ".env") {
    foreach ($line in Get-Content -LiteralPath ".env") {
        if ($line -match '^\s*APP_HOST\s*=\s*"?([^"#]+)"?\s*$') {
            if (-not $env:APP_HOST) { $env:APP_HOST = $Matches[1].Trim() }
        }
        elseif ($line -match '^\s*APP_PORT\s*=\s*"?(\d+)"?\s*$') {
            if (-not $env:APP_PORT) { $env:APP_PORT = $Matches[1].Trim() }
        }
    }
}

if ($Port -le 0) {
    $Port = if ($env:APP_PORT) { [int]$env:APP_PORT } else { 8000 }
}
if ([string]::IsNullOrWhiteSpace($BindAddress)) {
    $BindAddress = if ($env:APP_HOST) { $env:APP_HOST } else { "127.0.0.1" }
}

# Prefer the Windows py launcher, then python on PATH.
$py = $null
$pyArgs = @()
if (Get-Command py -ErrorAction SilentlyContinue) {
    $py = "py"
    $pyArgs = @("-3")
}
elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $py = "python"
}
else {
    throw "Python 3 was not found. Install Python 3.11 or newer from https://www.python.org/downloads/"
}

& $py @pyArgs -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if ($LASTEXITCODE -ne 0) {
    throw "Local Briefing needs Python 3.11 or newer. Install it from https://www.python.org/downloads/"
}

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $venvPython)) {
    Write-Host "Creating .venv..."
    & $py @pyArgs -m venv .venv
    if ($LASTEXITCODE -ne 0) {
        throw "Could not create .venv."
    }
}

$stamp = Join-Path $PSScriptRoot ".venv\.requirements-stamp"
$requirements = Join-Path $PSScriptRoot "requirements.txt"
$needsInstall = -not (Test-Path -LiteralPath $stamp)
if (-not $needsInstall) {
    $needsInstall = (Get-Item -LiteralPath $requirements).LastWriteTimeUtc -gt (Get-Item -LiteralPath $stamp).LastWriteTimeUtc
}

if ($needsInstall) {
    Write-Host "Installing dependencies..."
    & $venvPython -m pip install --disable-pip-version-check -r requirements.txt
    if ($LASTEXITCODE -ne 0) {
        throw "Dependency installation failed."
    }
    Set-Content -LiteralPath $stamp -Value (Get-Date -Format o) -NoNewline
}

# Friendly message if the port is already taken. This only works for literal
# IP addresses; hostnames are left to uvicorn.
[System.Net.IPAddress]$ip = $null
if ([System.Net.IPAddress]::TryParse($BindAddress, [ref]$ip)) {
    $listener = $null
    try {
        $listener = [System.Net.Sockets.TcpListener]::new($ip, $Port)
        $listener.Start()
    }
    catch {
        Write-Host "Port $Port is not available. Try: .\run.ps1 -Port 8001" -ForegroundColor Red
        exit 1
    }
    finally {
        if ($listener) { $listener.Stop() }
    }
}

$urlHost = if ($BindAddress -eq "0.0.0.0") { "<this-computer-IP>" } else { $BindAddress }
Write-Host "Local Briefing -> http://${urlHost}:${Port}"
Write-Host "Daily refresh scheduled in-app. Press Ctrl+C to stop."

& $venvPython -m uvicorn app.main:app --host $BindAddress --port $Port
