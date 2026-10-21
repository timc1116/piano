param([string]$Project)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $projectRoot
try {
    if ($Project) {
        & "$projectRoot/.venv/Scripts/python.exe" -m piano_assistant review-ui $Project
    } else {
        & "$projectRoot/.venv/Scripts/python.exe" -m piano_assistant review-ui
    }
} finally {
    Pop-Location
}
