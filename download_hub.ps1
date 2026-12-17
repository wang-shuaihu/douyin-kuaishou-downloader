$ErrorActionPreference = "Stop"
chcp 65001 > $null
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$base = $PSScriptRoot
$dyCfg = Join-Path $base "douyin-downloader\config.yml"
$ksCfg = Join-Path $base "config\kuaishou.yaml"

function Get-DyPath {
    if (-not (Test-Path $dyCfg)) { return "(未找到配置)" }
    $line = Get-Content -LiteralPath $dyCfg -Encoding UTF8 | Where-Object { $_ -match '^path:' } | Select-Object -First 1
    if ($line -match "^path:\s*'([^']*)'") { return ($Matches[1] -replace '/', '\') }
    if ($line -match '^path:\s*(.+)$') { return ($Matches[1] -replace '/', '\') }
    return "(未设置)"
}

function Get-KsPath {
    if (-not (Test-Path $ksCfg)) { return "(未找到配置)" }
    $lines = Get-Content -LiteralPath $ksCfg -Encoding UTF8
    $rootLine = ($lines | Where-Object { $_ -match "^download_root:" } | Select-Object -First 1) -replace "^download_root:\s*'?|'?$", ''
    if ($rootLine) { return ($rootLine -replace '/', '\') }
    $wp = (($lines | Where-Object { $_ -match '^work_path:' } | Select-Object -First 1) -replace '^work_path:\s*', '') -replace '/', '\'
    $fn = (($lines | Where-Object { $_ -match '^folder_name:' } | Select-Object -First 1) -replace '^folder_name:\s*', '')
    return "$wp$fn"
}

function Normalize-Path($p, $name) {
    $p = $p.Trim().Trim('"').Trim("'")
    $p = $p -replace '\\', '/'
    $p = $p.TrimEnd('/')
    if (-not $p) { throw "$name 路径不能为空" }
    if ($p -notmatch '^[A-Za-z]:/') { throw "$name 路径需以盘符开头，例如 D:\$name" }
    return $p
}

function Set-DyPath($newPath) {
    $norm = Normalize-Path $newPath "抖音"
    $content = [System.IO.File]::ReadAllText($dyCfg)
    $content = [regex]::Replace($content, '(?m)^path:.*$', ("path: '" + $norm + "'"))
    [System.IO.File]::WriteAllText($dyCfg, $content, (New-Object System.Text.UTF8Encoding $false))
    $actual = $norm -replace '/', '\'
    if (-not (Test-Path -LiteralPath $actual)) { New-Item -ItemType Directory -Path $actual -Force | Out-Null }
    Write-Host "  抖音下载地址已改为: $actual" -ForegroundColor Green
}

function Set-KsPath($newPath) {
    $norm = Normalize-Path $newPath "快手"
    $parts = $norm -split '/'
    if ($parts.Count -lt 2) { throw "快手路径需含文件夹名，例如 D:\快手" }
    $folderName = $parts[-1]
    $workPath = ($parts[0..($parts.Count - 2)] -join '/')
    if ($workPath -match '^[A-Za-z]:$') { $workPath = $workPath + '/' }
    $content = [System.IO.File]::ReadAllText($ksCfg)
    $rootLine = "download_root: '" + $norm + "'"
    if ($content -match '(?m)^download_root:') {
        $content = [regex]::Replace($content, '(?m)^download_root:.*$', $rootLine)
    } else {
        $content = $rootLine + "`r`n" + $content
    }
    $content = [regex]::Replace($content, '(?m)^work_path:.*$', ("work_path: " + $workPath))
    $content = [regex]::Replace($content, '(?m)^folder_name:.*$', ("folder_name: " + $folderName))
    [System.IO.File]::WriteAllText($ksCfg, $content, (New-Object System.Text.UTF8Encoding $true))
    $actual = $norm -replace '/', '\'
    if (-not (Test-Path -LiteralPath $actual)) { New-Item -ItemType Directory -Path $actual -Force | Out-Null }
    Write-Host "  快手下载地址已改为: $actual" -ForegroundColor Green
}

while ($true) {
    Write-Host ""
    Write-Host "============================================" -ForegroundColor Cyan
    Write-Host "       视频批量下载器 - 统一入口" -ForegroundColor Cyan
    Write-Host "============================================" -ForegroundColor Cyan
    Write-Host ""
    $dy = Get-DyPath
    $ks = Get-KsPath
    Write-Host "  [1] 抖音下载器   当前地址: $dy\作者名"
    Write-Host "  [2] 快手下载器   当前地址: $ks\作者名"
    Write-Host "  [3] 修改下载地址"
    Write-Host "  [0] 退出"
    Write-Host ""
    $c = Read-Host "请选择 (1/2/3/0)"
    switch ($c) {
        "1" {
            $script = Join-Path $base "douyin-downloader\launch.ps1"
            if (Test-Path $script) { & powershell -NoProfile -ExecutionPolicy Bypass -File $script }
            else { Write-Host "未找到抖音启动器" -ForegroundColor Red }
        }
        "2" {
            Write-Host "请使用【视频下载器GUI.bat】图形界面进行快手下载（功能更完整）。" -ForegroundColor Yellow
            $gui = Join-Path $base "视频下载器GUI.bat"
            if (Test-Path $gui) { Start-Process -FilePath $gui }
            else { Write-Host "未找到 GUI 启动器" -ForegroundColor Red }
        }
        "3" {
            Write-Host ""
            Write-Host "----- 修改下载地址 -----" -ForegroundColor Yellow
            Write-Host "  [1] 抖音   当前: $dy"
            Write-Host "  [2] 快手   当前: $ks"
            Write-Host "  [0] 返回主菜单"
            $t = Read-Host "请选择平台 (1/2/0)"
            if ($t -eq "1") {
                $p = Read-Host "请输入抖音新地址(完整路径，如 E:\抖音)"
                try { Set-DyPath $p } catch { Write-Host "  修改失败: $_" -ForegroundColor Red }
                Read-Host "  按回车返回主菜单"
            } elseif ($t -eq "2") {
                $p = Read-Host "请输入快手新地址(完整路径，如 E:\快手)"
                try { Set-KsPath $p } catch { Write-Host "  修改失败: $_" -ForegroundColor Red }
                Read-Host "  按回车返回主菜单"
            }
        }
        "0" { exit }
        default { Write-Host "无效选择，请重新输入" -ForegroundColor Yellow }
    }
}
