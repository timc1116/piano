param([string]$Out = 'work/releases')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$version = & "$projectRoot/.venv/Scripts/python.exe" -c "import piano_assistant; print(piano_assistant.__version__)"
if ($LASTEXITCODE -ne 0) { throw 'Cannot read application version' }
$destinationRoot = Join-Path $projectRoot $Out
$name = "piano-assistant-$version-windows-source"
$stage = Join-Path $destinationRoot $name
$archive = Join-Path $destinationRoot ($name + '.zip')
$resolvedRoot = [IO.Path]::GetFullPath($projectRoot).TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
$resolvedStage = [IO.Path]::GetFullPath($stage)
if (-not ($resolvedStage + [IO.Path]::DirectorySeparatorChar).StartsWith($resolvedRoot, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Release stage must stay inside the project workspace: $resolvedStage"
}
if ((Test-Path -LiteralPath $stage) -or (Test-Path -LiteralPath $archive)) {
    throw "Release target already exists: $stage or $archive"
}
New-Item -ItemType Directory -Path $stage -Force | Out-Null
$files = @(
    'Piano 钢琴工作区.vbs', '启动钢琴创作助手.vbs', '诊断钢琴创作助手.vbs', '安装或修复钢琴创作助手.vbs',
    '卸载或清理钢琴创作助手.vbs',
    'README.md', 'README_EN.md', 'README-教师版.md', 'docs/WINDOWS_WORKSPACE.md', 'USER_GUIDE.md', '使用指南.md',
    'requirements.txt', 'requirements-chatgpt-auth.txt', 'requirements-windows-py39.lock.txt', 'requirements-ui.txt',
    'docs/v0.6/CLEAN_WINDOWS_ACCEPTANCE_CONTRACT.md', 'docs/v0.6/WINDOWS_DATA_MIGRATION_CONTRACT.md',
    'docs/v0.6/WINDOWS_RELEASE_CONTRACT.md',
    'piano_assistant', 'release/windows',
    'scripts/inspect_suno_mcp.py', 'scripts/install.ps1', 'scripts/install-workspace-runtime.ps1', 'scripts/run_workspace.py', 'scripts/manage-windows-data.ps1', 'scripts/start-review.ps1', 'scripts/transkun_worker.py'
)
foreach ($relative in $files) {
    $source = Join-Path $projectRoot $relative
    if (-not (Test-Path -LiteralPath $source)) { throw "Missing release input: $relative" }
    $target = Join-Path $stage $relative
    $parent = Split-Path $target -Parent
    New-Item -ItemType Directory -Path $parent -Force | Out-Null
    if ($relative -eq 'piano_assistant') {
        foreach ($file in Get-ChildItem -LiteralPath $source -Recurse -File) {
            if ($file.Name -eq 'unnamed_phrase_v3.json' -or $file.FullName -match '\b__pycache__\b' -or $file.Extension -in '.pyc', '.pyo') { continue }
            $dest = Join-Path $target $file.FullName.Substring($source.Length + 1)
            New-Item -ItemType Directory -Force -Path (Split-Path $dest -Parent) | Out-Null
            Copy-Item -LiteralPath $file.FullName -Destination $dest
        }
    } else {
        Copy-Item -LiteralPath $source -Destination $target -Recurse
    }
}
& "$projectRoot/.venv/Scripts/python.exe" "$projectRoot/scripts/build_release_archive.py" $stage $archive
if ($LASTEXITCODE -ne 0) { throw 'UTF-8 release archive creation failed' }
Write-Output ([PSCustomObject]@{ stage = $stage; archive = $archive; version = $version } | ConvertTo-Json)
