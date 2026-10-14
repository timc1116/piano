param([string]$Python = 'python', [string]$Proxy = '')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
Push-Location $projectRoot
try {
    if (-not (Test-Path '.venv/Scripts/python.exe')) {
        & $Python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed' }
    }
    $pipArgs = @('-m', 'pip', 'install', '--timeout', '120')
    if ($Proxy) { $pipArgs += @('--proxy', $Proxy) }
    & '.\.venv\Scripts\python.exe' @pipArgs '--upgrade' 'pip==25.3'
    if ($LASTEXITCODE -ne 0) { throw 'pip upgrade failed; check the proxy argument' }
    & '.\.venv\Scripts\python.exe' @pipArgs '-r' 'requirements.txt'
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
    & '.\.venv\Scripts\python.exe' -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Dependency validation failed' }
} finally { Pop-Location }
