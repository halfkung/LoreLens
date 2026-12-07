# Per-user LoreLens installer. No administrator rights, no downloads.
# Copies the bundled app to %LOCALAPPDATA%\Programs\LoreLens, adds a Start menu shortcut and an entry in
# Settings > Apps. Translation data in %LOCALAPPDATA%\LoreLens is never touched.
param(
    [string]$InstallRoot = (Join-Path $env:LOCALAPPDATA 'Programs\LoreLens'),
    [string]$ShortcutDir = (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'),
    [string]$RegistryName = 'LoreLens',
    [switch]$Quiet
)
$ErrorActionPreference = 'Stop'
$source = Join-Path $PSScriptRoot 'LoreLens'
$exe = Join-Path $source 'LoreLens.exe'
if (-not (Test-Path -LiteralPath $exe)) {
    Write-Host 'ไม่พบ LoreLens.exe ข้างโฟลเดอร์นี้ แตก ZIP ให้ครบก่อนติดตั้ง'
    exit 2
}
$running = Get-Process -Name 'LoreLens' -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -and $_.Path.StartsWith($InstallRoot, [StringComparison]::OrdinalIgnoreCase) }
if ($running) {
    Write-Host 'LoreLens เปิดอยู่ ปิดแอปก่อนแล้วติดตั้งอีกครั้ง'
    exit 3
}

$version = [string](Get-Content -LiteralPath (Join-Path $PSScriptRoot 'VERSION.txt') -ErrorAction SilentlyContinue | Select-Object -First 1)  # plain text, not a PowerShell object, in install.json
if (-not $version) { $version = '0.0.0' }

# Never wipe a folder that holds something other than an earlier LoreLens install.
if ((Test-Path -LiteralPath $InstallRoot) -and (Get-ChildItem -LiteralPath $InstallRoot -Force | Select-Object -First 1) -and
        -not (Test-Path -LiteralPath (Join-Path $InstallRoot 'LoreLens.exe'))) {
    Write-Host "โฟลเดอร์ $InstallRoot มีไฟล์อื่นอยู่ เลือกโฟลเดอร์ว่างหรือโฟลเดอร์ที่ติดตั้ง LoreLens ไว้"
    exit 4
}

# Upgrade: replace only the program folder. User data lives elsewhere.
if (Test-Path -LiteralPath $InstallRoot) {
    Remove-Item -LiteralPath $InstallRoot -Recurse -Force
}
New-Item -ItemType Directory -Path $InstallRoot -Force | Out-Null
Copy-Item -Path (Join-Path $source '*') -Destination $InstallRoot -Recurse -Force
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'Uninstall-LoreLens.ps1') -Destination $InstallRoot -Force
Set-Content -LiteralPath (Join-Path $InstallRoot 'install.json') -Encoding utf8 -Value (@{
    shortcut = (Join-Path $ShortcutDir 'LoreLens.lnk'); registry = $RegistryName; version = $version
} | ConvertTo-Json)

New-Item -ItemType Directory -Path $ShortcutDir -Force | Out-Null
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut((Join-Path $ShortcutDir 'LoreLens.lnk'))
$shortcut.TargetPath = Join-Path $InstallRoot 'LoreLens.exe'
$shortcut.WorkingDirectory = $InstallRoot
$shortcut.Description = 'LoreLens - แปลซับเกมเป็นไทยด้วยโมเดลในเครื่อง'
$shortcut.Save()

$key = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$RegistryName"
New-Item -Path $key -Force | Out-Null
$size = [int]((Get-ChildItem -LiteralPath $InstallRoot -Recurse -File | Measure-Object Length -Sum).Sum / 1KB)
$uninstall = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $InstallRoot 'Uninstall-LoreLens.ps1')`""
$values = @{
    DisplayName = 'LoreLens'; DisplayVersion = $version; Publisher = 'LoreLens (personal project)'
    InstallLocation = $InstallRoot; DisplayIcon = (Join-Path $InstallRoot 'LoreLens.exe')
    UninstallString = $uninstall; QuietUninstallString = "$uninstall -Quiet"
}
foreach ($name in $values.Keys) { New-ItemProperty -Path $key -Name $name -Value $values[$name] -Force | Out-Null }
New-ItemProperty -Path $key -Name 'EstimatedSize' -Value $size -PropertyType DWord -Force | Out-Null
New-ItemProperty -Path $key -Name 'NoModify' -Value 1 -PropertyType DWord -Force | Out-Null
New-ItemProperty -Path $key -Name 'NoRepair' -Value 1 -PropertyType DWord -Force | Out-Null

Write-Host "ติดตั้ง LoreLens $version แล้วที่ $InstallRoot"
Write-Host 'เปิดได้จาก Start menu โดยค้นหาคำว่า LoreLens ต้องติดตั้ง Ollama และมีโมเดล Gemma ในเครื่อง LoreLens จะเปิด Ollama ให้เอง'
if (-not $Quiet) {
    Start-Process -FilePath (Join-Path $InstallRoot 'LoreLens.exe') -WorkingDirectory $InstallRoot
}
