# Removes the LoreLens program, its Start menu shortcut and its Settings > Apps entry.
# Translation data in %LOCALAPPDATA%\LoreLens (glossary, game library, settings) is kept.
param([switch]$Quiet)
$ErrorActionPreference = 'Stop'
$installRoot = $PSScriptRoot
$manifest = Join-Path $installRoot 'install.json'
if (-not (Test-Path -LiteralPath (Join-Path $installRoot 'LoreLens.exe')) -or -not (Test-Path -LiteralPath $manifest)) {
    Write-Host 'สคริปต์นี้ต้องอยู่ในโฟลเดอร์ที่ติดตั้ง LoreLens'
    exit 2
}
$running = Get-Process -Name 'LoreLens' -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -and $_.Path.StartsWith($installRoot, [StringComparison]::OrdinalIgnoreCase) }
if ($running) {
    Write-Host 'LoreLens เปิดอยู่ ปิดแอปก่อนแล้วถอนการติดตั้งอีกครั้ง'
    exit 3
}
$settings = Get-Content -LiteralPath $manifest -Raw -Encoding utf8 | ConvertFrom-Json
if ($settings.shortcut -and (Test-Path -LiteralPath $settings.shortcut)) {
    Remove-Item -LiteralPath $settings.shortcut -Force
}
if ($settings.registry) {
    $key = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$($settings.registry)"
    if (Test-Path -LiteralPath $key) { Remove-Item -LiteralPath $key -Recurse -Force }
}
# PowerShell has already read this script, so the folder, including this file, can be removed directly.
Set-Location -LiteralPath $env:TEMP
Remove-Item -LiteralPath $installRoot -Recurse -Force
Write-Host 'ถอนการติดตั้ง LoreLens แล้ว ข้อมูลคำศัพท์ คลังข้อมูลเกม และการตั้งค่ายังอยู่ที่'
Write-Host (Join-Path $env:LOCALAPPDATA 'LoreLens')
Write-Host 'ลบโฟลเดอร์นั้นเองได้ถ้าไม่ต้องการเก็บไว้'
