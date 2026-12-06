$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    Write-Host 'Run Setup-LoreLens.cmd first to create the local Python environment.'
    exit 2
}
& $python -m lorelens.app
if ($LASTEXITCODE -ne 0) {
    Write-Host 'LoreLens could not run. Check the error above or run Setup-LoreLens.cmd to check the installation.'
    exit $LASTEXITCODE
}
