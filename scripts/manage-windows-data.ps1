param(
    [ValidateSet('Menu', 'Status', 'ClearCache', 'ClearCredentials', 'UninstallInstructions')]
    [string]$Action = 'Menu',
    [switch]$Yes
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$dataRoot = if ($env:PIANO_ASSISTANT_DATA_ROOT) {
    [IO.Path]::GetFullPath($env:PIANO_ASSISTANT_DATA_ROOT)
} else {
    [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'PianoAssistant'))
}
$cacheRoot = Join-Path $dataRoot '.cache'
$credentialRoot = Join-Path $dataRoot 'work\.chatgpt-auth'
$projectDataRoot = Join-Path $dataRoot 'work\user-projects'
$sampleDataRoot = Join-Path $dataRoot 'work\user-samples'

function Confirm-Explicit([string]$Message) {
    if ($Yes) { return $true }
    $answer = Read-Host "$Message Type DELETE to continue"
    return $answer -ceq 'DELETE'
}

function Show-Status {
    Write-Host 'Piano Assistant local data'
    Write-Host "Program folder: $projectRoot"
    Write-Host "Data root:      $dataRoot"
    Write-Host "Projects:       $projectDataRoot"
    Write-Host "Imported audio: $sampleDataRoot"
    Write-Host "Credentials:    $credentialRoot"
    Write-Host "Cache:          $cacheRoot"
    Write-Host ''
    Write-Host 'Projects and imported audio are never removed by this tool.'
}

function Clear-SelectedRoot([string]$Target, [string]$Label) {
    $fullTarget = [IO.Path]::GetFullPath($Target)
    $fullDataRoot = [IO.Path]::GetFullPath($dataRoot).TrimEnd('\')
    if (-not $fullTarget.StartsWith($fullDataRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to remove a path outside the application data root: $fullTarget"
    }
    if (-not (Test-Path -LiteralPath $fullTarget)) {
        Write-Host "$Label is already empty: $fullTarget"
        return
    }
    if (-not (Confirm-Explicit "Remove $Label only from $fullTarget?")) {
        Write-Host 'Canceled. Nothing was removed.'
        return
    }
    Remove-Item -LiteralPath $fullTarget -Recurse -Force
    Write-Host "Removed $Label. Projects and imported audio were preserved."
}

function Show-UninstallInstructions {
    Show-Status
    Write-Host ''
    Write-Host 'To uninstall the source bundle:'
    Write-Host '1. Close every Piano Assistant window.'
    Write-Host "2. Delete only the program folder shown above: $projectRoot"
    Write-Host "3. Keep the separate data root unless you intentionally manage its categories."
    Write-Host '4. Use ClearCredentials before uninstalling only if you want to sign out on this Windows account.'
    Write-Host '5. Use ClearCache at any time; it does not remove projects, imported audio, or credentials.'
    Write-Host ''
    Write-Host 'This tool deliberately has no delete-all-user-data action.'
}

if ($Action -eq 'Menu') {
    Show-Status
    Write-Host ''
    Write-Host '[1] Show uninstall instructions'
    Write-Host '[2] Clear rebuildable cache'
    Write-Host '[3] Remove encrypted ChatGPT credentials (sign out)'
    Write-Host '[Q] Quit without changes'
    $choice = Read-Host 'Choose an action'
    $Action = switch ($choice.ToUpperInvariant()) {
        '1' { 'UninstallInstructions' }
        '2' { 'ClearCache' }
        '3' { 'ClearCredentials' }
        default { 'Status' }
    }
}

switch ($Action) {
    'Status' { Show-Status }
    'ClearCache' { Clear-SelectedRoot $cacheRoot 'rebuildable cache' }
    'ClearCredentials' { Clear-SelectedRoot $credentialRoot 'encrypted ChatGPT credentials' }
    'UninstallInstructions' { Show-UninstallInstructions }
}
