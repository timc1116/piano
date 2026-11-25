param([string]$Python = '', [string]$Proxy = '')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$dataRoot = if ($env:PIANO_ASSISTANT_DATA_ROOT) { $env:PIANO_ASSISTANT_DATA_ROOT } else { Join-Path $env:LOCALAPPDATA 'PianoAssistant' }

function Test-Python([string]$Executable, [string[]]$Prefix = @()) {
    try {
        $probe = & $Executable @Prefix -c "import json,platform,struct,sys; print(json.dumps({'version':list(sys.version_info[:3]),'bits':struct.calcsize('P')*8,'implementation':platform.python_implementation(),'executable':sys.executable}))" 2>$null
        if ($LASTEXITCODE -ne 0) { return $null }
        $value = $probe | ConvertFrom-Json
        if ($value.version[0] -eq 3 -and $value.version[1] -eq 9 -and $value.bits -eq 64 -and $value.implementation -eq 'CPython') {
            return [PSCustomObject]@{ Executable = $Executable; Prefix = $Prefix; Detail = $value }
        }
    } catch { return $null }
    return $null
}

function Resolve-Python {
    if ($Python) {
        $selected = Test-Python $Python
        if (-not $selected) { throw "The selected interpreter is not 64-bit CPython 3.9: $Python" }
        return $selected
    }
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($py) {
        $selected = Test-Python $py.Source @('-3.9-64')
        if ($selected) { return $selected }
    }
    foreach ($name in @('python.exe', 'python3.exe')) {
        $command = Get-Command $name -ErrorAction SilentlyContinue
        if ($command) {
            $selected = Test-Python $command.Source
            if ($selected) { return $selected }
        }
    }
    throw @'
64-bit CPython 3.9 was not found. Nothing was downloaded.
Install the official Windows x86-64 Python 3.9 release, then run this entry again.
You may also run: scripts\install.ps1 -Python "C:\Path\To\python.exe"
Do not select the Microsoft Store alias, 32-bit Python, or another Python version.
'@
}

$selectedPython = Resolve-Python
function Invoke-SelectedPython([Parameter(ValueFromRemainingArguments=$true)][object[]]$Arguments) {
    & $selectedPython.Executable @($selectedPython.Prefix) @Arguments
}
Push-Location $projectRoot
try {
    Write-Host 'Piano Assistant local install/repair'
    Write-Host "Validated interpreter: $($selectedPython.Detail.executable) · CPython $($selectedPython.Detail.version -join '.') · $($selectedPython.Detail.bits)-bit"
    Write-Host "Application data root: $dataRoot"
    $env:PIANO_ASSISTANT_DATA_ROOT = $dataRoot
    New-Item -ItemType Directory -Force -Path $dataRoot | Out-Null
    Invoke-SelectedPython @('-m', 'piano_assistant.windows_data', $projectRoot, $dataRoot, '--out', (Join-Path $dataRoot '.cache\migration.json'))
    if ($LASTEXITCODE -ne 0) { throw 'Legacy data migration failed; original data was preserved and installation stopped' }
    if (-not (Test-Path '.venv/Scripts/python.exe')) {
        Invoke-SelectedPython @('-m', 'venv', '.venv')
        if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed' }
    }
    $venvProbe = & '.\.venv\Scripts\python.exe' -c "import platform,struct,sys; print('%d.%d|%d|%s' % (sys.version_info[0],sys.version_info[1],struct.calcsize('P')*8,platform.python_implementation()))"
    if ($LASTEXITCODE -ne 0 -or $venvProbe -ne '3.9|64|CPython') { throw 'Existing .venv is not validated 64-bit CPython 3.9; it was not overwritten' }
    $pipArgs = @('-m', 'pip', 'install', '--timeout', '120')
    if ($Proxy) { $pipArgs += @('--proxy', $Proxy) }
    & '.\.venv\Scripts\python.exe' @pipArgs '--upgrade' 'pip==25.3'
    if ($LASTEXITCODE -ne 0) { throw 'pip upgrade failed; check the proxy argument' }
    & '.\.venv\Scripts\python.exe' @pipArgs '-r' 'requirements-windows-py39.lock.txt'
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
    & '.\.venv\Scripts\python.exe' -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Dependency validation failed' }
    & '.\.venv\Scripts\python.exe' -m piano_assistant desktop-diagnostics --out '.cache/desktop-diagnostics.txt'
    if ($LASTEXITCODE -ne 0) { throw 'Desktop diagnostics failed; open .cache/desktop-diagnostics.txt' }
    & (Join-Path $PSScriptRoot 'install-workspace-runtime.ps1') -Python (Join-Path $projectRoot '.venv/Scripts/python.exe') -Proxy $Proxy
    Set-Content -LiteralPath (Join-Path $projectRoot '.ui-runtime/installed-release') -Value 'workspace' -Encoding Ascii
    Write-Host 'Install/repair completed. No model was loaded and no account was accessed.'
} finally { Pop-Location }
