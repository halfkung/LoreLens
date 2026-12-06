param(
    [switch]$InstallDependencies,
    [switch]$Interactive,
    [string]$WheelDirectory
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    if (-not (Get-Command py.exe -ErrorAction SilentlyContinue)) {
        throw 'Install Python 3.12 and its Windows launcher, then run Setup-LoreLens.cmd again.'
    }
    py.exe -3.12 --version
    if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.12, then run Setup-LoreLens.cmd again.' }
    py.exe -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the local Python environment. Extract LoreLens to a folder you can write to.' }
}
& $python -c 'import sys; raise SystemExit(sys.version_info[:2] != (3, 12))'
if ($LASTEXITCODE -ne 0) { throw 'The existing .venv must use Python 3.12. Move it aside before running setup again.' }

$packages = @('install', '--disable-pip-version-check', '--only-binary=:all:', '-r', 'requirements-lock.txt')
$packagesReady = & {
    $ErrorActionPreference = 'Continue'
    & $python -m pip --isolated @packages --dry-run --no-index --quiet 2>$null | Out-Null
    $LASTEXITCODE -eq 0
}
if (-not $packagesReady -and $WheelDirectory) {
    $wheels = Get-Item -LiteralPath $WheelDirectory
    if (-not $wheels.PSIsContainer) { throw 'WheelDirectory must point to a local folder.' }
    & $python -m pip --isolated @packages --no-index --find-links $wheels.FullName
    if ($LASTEXITCODE -ne 0) { throw 'Offline dependency installation failed. Check the pinned wheels in WheelDirectory.' }
} elseif (-not $packagesReady) {
    if ($Interactive -and -not $InstallDependencies) {
        Write-Host 'Download the required Python packages now? [y/N]'
        $InstallDependencies = (Read-Host) -in @('y', 'yes')
    }
    if (-not $InstallDependencies) {
        Write-Host 'Python packages are required. Run Setup-LoreLens.cmd and approve the download when ready.'
        exit 2
    }
    & $python -m pip --isolated @packages
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Check your connection and run Setup-LoreLens.cmd again.' }
}

& $python -c 'import PIL.Image, PySide6.QtWidgets, sqlite3'
if ($LASTEXITCODE -ne 0) { throw 'The Python packages are present but could not load. Check the error above.' }
Write-Host 'Setup complete. To start LoreLens, double-click Open-LoreLens.cmd.'
