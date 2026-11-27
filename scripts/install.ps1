param([string]$Python = '', [string]$Proxy = '', [string]$FailureReport = '')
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


$step = 'Prepare application data'
$exitCode = 1
$next = 'Extract the complete release to a writable folder and retry.'
$marker = Join-Path $projectRoot '.ui-runtime/installed-release'
Push-Location $projectRoot
try {
    if (Test-Path -LiteralPath $marker) { Remove-Item -LiteralPath $marker }
    $cache = Join-Path $dataRoot '.cache'
    New-Item -ItemType Directory -Force -Path $cache | Out-Null
    if (-not $FailureReport) { $FailureReport = Join-Path $cache 'last-install-error.txt' }
    if (Test-Path -LiteralPath $FailureReport) { Remove-Item -LiteralPath $FailureReport }
    $env:PIANO_ASSISTANT_DATA_ROOT = $dataRoot
    $step = 'Locate 64-bit CPython 3.9'
    $next = 'For a computer without Python, extract the portable team ZIP and double-click Open Piano.vbs.'
    $selected = Resolve-Python
    $exe = $selected.Executable
    $prefix = @($selected.Prefix)
    function Run-Step([string]$Label, [string]$Program, [string[]]$Arguments) {
        $script:step = $Label
        Write-Host $Label
        $firstError = ''
        $lastLine = ''
        $ErrorActionPreference = 'Continue'
        & $Program @Arguments 2>&1 | ForEach-Object {
            $line = "$_" -replace '(?i)https?://\S+', '[URL]'
            if ($line.Trim()) { $lastLine = $line.Trim() }
            if (-not $firstError -and $line -match '(?i)\b(error|exception|fatal)\b|[A-Za-z]+Error:') {
                $firstError = $line.Trim()
            }
            Write-Host $line
        }
        if ($LASTEXITCODE -ne 0) {
            $script:exitCode = $LASTEXITCODE
            if ($firstError) { throw $firstError }
            if ($lastLine) { throw $lastLine }
            throw 'The process exited without an error message.'
        }
    }
    $next = 'Keep the original data and send this report to the team before retrying.'
    Run-Step 'Migrate local data' $exe ($prefix + @('-m','piano_assistant.windows_data',$projectRoot,$dataRoot,'--out',(Join-Path $cache 'migration.json')))
    $venv = Join-Path $projectRoot '.venv/Scripts/python.exe'
    $next = 'Extract a fresh copy of the portable team ZIP to a writable folder and open it there.'
    if (-not (Test-Path -LiteralPath $venv)) { Run-Step 'Create virtual environment' $exe ($prefix + @('-m','venv','.venv')) }
    Run-Step 'Validate virtual environment' $venv @('-c', "import sys,platform,struct; sys.exit(0 if sys.version_info[:2]==(3,9) and struct.calcsize('P')*8==64 and platform.python_implementation()=='CPython' else 2)")
    $pipArgs = @('-m','pip','install','--disable-pip-version-check','--timeout','120')
    if ($Proxy) { $pipArgs += @('--proxy',$Proxy) }
    Run-Step 'Install pip' $venv ($pipArgs + @('--upgrade','pip==25.3'))
    Run-Step 'Install transcription dependencies' $venv ($pipArgs + @('-r','requirements-windows-py39.lock.txt'))
    Run-Step 'Check dependency versions' $venv @('-m','pip','check')
    Run-Step 'Check desktop components' $venv @('-m','piano_assistant','desktop-diagnostics','--out',(Join-Path $cache 'desktop-diagnostics.txt'))
    $runtime = Join-Path $projectRoot '.ui-runtime/site-packages'
    Run-Step 'Install Qt and score renderer' $venv ($pipArgs + @('--upgrade','--no-deps','--target',$runtime,'-r','requirements-ui.txt'))
    Run-Step 'Validate Qt and score renderer' $venv @('-B',(Join-Path $PSScriptRoot 'run_workspace.py'),'--check-runtime')
    $step = 'Save successful install status'
    Set-Content -LiteralPath $marker -Value 'workspace' -Encoding Ascii
    Write-Host 'Piano installation completed.'
} catch {
    $message = "Installation stopped at: $step (exit $exitCode)" + [Environment]::NewLine + $_.Exception.Message + [Environment]::NewLine + "Next: $next"
    if ($FailureReport) { [IO.File]::WriteAllText($FailureReport, $message, [Text.Encoding]::Unicode) }
    [Console]::Error.WriteLine($message)
    exit $exitCode
} finally { Pop-Location }
