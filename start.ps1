# Beyonders NRW Command Platform - one-click runner for Windows (PowerShell 5.1+ or 7+)
#
#   .\start.ps1              set up (first time only) and run the platform, open the browser
#   .\start.ps1 -Mode test   run all automated checks (tests + validation)
#   .\start.ps1 -Mode load   run the load test against a platform that is already running
#   .\start.ps1 -Mode reset  delete the local database so the next start is completely fresh
#   .\start.ps1 -Mode docker run the official way: docker compose up --build
#
# Double-clicking start.bat / run_tests.bat does the same thing without typing.

param(
    [ValidateSet("run", "test", "load", "reset", "docker")]
    [string]$Mode = "run"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

function Say($msg)  { Write-Host "==> $msg" -ForegroundColor Cyan }
function Ok($msg)   { Write-Host "    $msg" -ForegroundColor Green }
function Fail($msg) { Write-Host "ERROR: $msg" -ForegroundColor Red; exit 1 }

# ---------------------------------------------------------------- docker / reset
if ($Mode -eq "docker") {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        Fail "Docker is not installed. Install Docker Desktop (https://www.docker.com/products/docker-desktop/) or use .\start.ps1 without -Mode docker."
    }
    Say "Starting with Docker Compose (first build takes a few minutes). Press Ctrl+C to stop."
    Start-Job { Start-Sleep 45; Start-Process "http://localhost:8000" } | Out-Null
    docker compose up --build
    exit $LASTEXITCODE
}

if ($Mode -eq "reset") {
    if (Test-Path "$Root\var") { Remove-Item "$Root\var" -Recurse -Force }
    Ok "Local database deleted. The next start loads the baseline again."
    exit 0
}

# ---------------------------------------------------------------- find Python 3.11+
function Find-Python {
    $candidates = @(
        @("py", "-3.12"), @("py", "-3.13"), @("py", "-3.11"), @("py", "-3"),
        @("python", $null), @("python3", $null)
    )
    foreach ($c in $candidates) {
        if (-not (Get-Command $c[0] -ErrorAction SilentlyContinue)) { continue }
        $args_ = @(); if ($c[1]) { $args_ += $c[1] }
        try {
            $v = & $c[0] @args_ -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        } catch { continue }
        if ($LASTEXITCODE -ne 0 -or -not $v) { continue }
        $parts = "$v".Trim().Split(".")
        if ([int]$parts[0] -eq 3 -and [int]$parts[1] -ge 11) { return ,@($c[0], $c[1], "$v".Trim()) }
    }
    return $null
}

$VenvPy = "$Root\.venv\Scripts\python.exe"
if (-not (Test-Path $VenvPy)) {
    Say "First-time setup: looking for Python 3.11 or newer"
    $py = Find-Python
    if (-not $py) {
        Fail ("Python 3.11+ was not found. Install Python 3.12 from https://www.python.org/downloads/ " +
              "and TICK 'Add python.exe to PATH' on the first installer screen. Then open a NEW PowerShell window and run this again.")
    }
    Ok "Found Python $($py[2])"
    Say "Creating a private Python environment in .venv"
    $args_ = @(); if ($py[1]) { $args_ += $py[1] }
    & $py[0] @args_ -m venv "$Root\.venv"
    if ($LASTEXITCODE -ne 0) { Fail "Could not create the virtual environment." }
}

# install / update packages only when requirements.txt changed
$ReqHash = (Get-FileHash "$Root\requirements.txt" -Algorithm SHA256).Hash
$Marker = "$Root\.venv\.requirements.sha256"
$OldHash = if (Test-Path $Marker) { (Get-Content $Marker -Raw).Trim() } else { "" }
if ($ReqHash -ne $OldHash) {
    Say "Installing packages (one time, needs internet, 1-3 minutes)"
    & $VenvPy -m pip install --upgrade pip --quiet
    & $VenvPy -m pip install -r "$Root\requirements.txt"
    if ($LASTEXITCODE -ne 0) { Fail "Package install failed. Check your internet connection and run again." }
    Set-Content -Path $Marker -Value $ReqHash
    Ok "Packages installed"
}

# ---------------------------------------------------------------- test / load
if ($Mode -eq "test") {
    Say "Running automated tests (about 1 minute)"
    & $VenvPy -m pytest -q tests
    $t = $LASTEXITCODE
    Say "Re-running the validation report (docs\VALIDATION.md)"
    & $VenvPy scripts\validate.py
    if ($t -eq 0 -and $LASTEXITCODE -eq 0) { Ok "ALL CHECKS PASSED" } else { Fail "Some checks failed - read the output above." }
    exit 0
}

if ($Mode -eq "load") {
    Say "Running the load test against http://localhost:8000 (the platform must be running in another window)"
    & $VenvPy loadtest\loadtest.py --base http://localhost:8000
    exit $LASTEXITCODE
}

# ---------------------------------------------------------------- run
function Test-PortBusy($port) {
    try { $c = New-Object Net.Sockets.TcpClient; $c.Connect("127.0.0.1", $port); $c.Close(); return $true } catch { return $false }
}
foreach ($p in 8000, 8001) {
    if (Test-PortBusy $p) {
        Fail "Port $p is already in use. Close the other window that runs the platform (or 'docker compose down'), then try again."
    }
}

function Wait-Url($url, $seconds) {
    $deadline = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $deadline) {
        try { Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 2 | Out-Null; return $true } catch { Start-Sleep -Milliseconds 500 }
    }
    return $false
}

New-Item -ItemType Directory -Force "$Root\var" | Out-Null
$env:PYTHONUNBUFFERED = "1"
$env:PYTHONIOENCODING = "utf-8"

Say "Starting the intelligence service on port 8001"
$intel = Start-Process -FilePath $VenvPy -ArgumentList "-m", "intel.service" -WorkingDirectory $Root `
    -RedirectStandardOutput "$Root\var\intel.log" -RedirectStandardError "$Root\var\intel.err.log" `
    -WindowStyle Hidden -PassThru
$api = $null
try {
    # Use 127.0.0.1, not "localhost": the services listen on IPv4 only, and on Windows "localhost" tries IPv6 first,
    # which takes ~2 s to fall back - longer than the health-check timeout, so the check never succeeded.
    if (-not (Wait-Url "http://127.0.0.1:8001/health" 60)) { Fail "Intel service did not start. See var\intel.err.log" }
    Ok "intel is up"

    Say "Starting the API + operator UI on port 8000"
    $env:INTEL_URL = "http://127.0.0.1:8001"
    $api = Start-Process -FilePath $VenvPy -ArgumentList "-m", "app.main" -WorkingDirectory $Root `
        -RedirectStandardOutput "$Root\var\api.log" -RedirectStandardError "$Root\var\api.err.log" `
        -WindowStyle Hidden -PassThru
    if (-not (Wait-Url "http://127.0.0.1:8000/ready" 90)) { Fail "API did not start. See var\api.err.log" }
    Ok "api is up"

    Start-Process "http://localhost:8000"
    Write-Host ""
    Write-Host "  Platform running:  http://localhost:8000" -ForegroundColor Green
    Write-Host "  Health:            http://localhost:8000/ready"
    Write-Host "  Logs:              var\api.log  var\intel.log"
    Write-Host "  Demo 'intel down': run  Stop-Process -Id $($intel.Id)  in another PowerShell window"
    Write-Host ""
    Write-Host "  Leave this window open. Press Ctrl+C here to stop everything." -ForegroundColor Yellow
    while (-not $api.HasExited) { Start-Sleep -Seconds 1 }
    Write-Host "API process exited. See var\api.err.log" -ForegroundColor Yellow
}
finally {
    Say "Stopping services"
    foreach ($p in @($api, $intel)) {
        if ($p -and -not $p.HasExited) { try { Stop-Process -Id $p.Id -Force } catch {} }
    }
    Remove-Item Env:INTEL_URL -ErrorAction SilentlyContinue
}
