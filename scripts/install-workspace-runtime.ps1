param([Parameter(Mandatory)][string]$Python, [string]$Proxy = '', [string]$Wheelhouse = '')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$runtime = Join-Path $projectRoot '.ui-runtime/site-packages'
$lock = Join-Path $projectRoot 'requirements-ui.txt'
$launcher = Join-Path $PSScriptRoot 'run_workspace.py'
$pipArgs = @('-m', 'pip', 'install', '--disable-pip-version-check', '--timeout', '120', '--upgrade', '--no-deps', '--target', $runtime)
if ($Wheelhouse) {
    $pipArgs += @('--no-index', '--find-links', (Resolve-Path -LiteralPath $Wheelhouse).Path)
} elseif ($Proxy) {
    $pipArgs += @('--proxy', $Proxy)
}
& $Python @pipArgs '-r' $lock
if ($LASTEXITCODE -ne 0) { throw 'Piano Workspace Qt dependency installation failed' }
& $Python '-B' $launcher '--check-runtime'
if ($LASTEXITCODE -ne 0) { throw 'Piano Workspace release runtime check failed' }
