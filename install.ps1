$ErrorActionPreference = "Stop"
chcp 65001 > $null
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$base = $PSScriptRoot
$dyDir = Join-Path $base "douyin-downloader"
$ksDir = Join-Path $base "ks-polydl"
$venvDir = Join-Path $dyDir ".venv"
$venvPy = Join-Path $venvDir "Scripts\python.exe"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host " 视频批量下载器 - 依赖安装 (Windows)" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

# 1) 找 Python
function Find-Python {
    foreach ($cmd in @("py -3.11", "py -3", "python", "python3")) {
        try {
            $parts = $cmd.Split(" ")
            $out = & $parts[0] @($parts[1..($parts.Length-1)]) -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $out) { return $out.Trim() }
        } catch { }
    }
    return $null
}

$py = Find-Python
if (-not $py) {
    Write-Host "未找到 Python。请先安装 Python 3.10+：https://www.python.org/downloads/" -ForegroundColor Red
    Write-Host "安装时务必勾选 'Add Python to PATH'。" -ForegroundColor Red
    Read-Host "按回车退出"; exit 1
}
Write-Host "使用 Python: $py" -ForegroundColor Green

# 2) 创建虚拟环境
if (-not (Test-Path $venvPy)) {
    Write-Host "正在创建虚拟环境..." -ForegroundColor Yellow
    & $py -m venv $venvDir
    if (-not (Test-Path $venvPy)) {
        Write-Host "虚拟环境创建失败。可能缺少 venv 模块，请重新安装 Python 并勾选可选组件。" -ForegroundColor Red
        Read-Host "按回车退出"; exit 1
    }
}
Write-Host "虚拟环境就绪" -ForegroundColor Green

# 3) 安装 Python 依赖
Write-Host "正在安装抖音下载器依赖（可能需要几分钟）..." -ForegroundColor Yellow
& $venvPy -m pip install --upgrade pip
& $venvPy -m pip install -r (Join-Path $dyDir "requirements.txt")
if ($LASTEXITCODE -ne 0) { Write-Host "依赖安装失败，请检查网络。" -ForegroundColor Red; Read-Host "按回车退出"; exit 1 }

# 4) 安装 Playwright 浏览器（扫码登录需要）
Write-Host "正在安装扫码登录所需的浏览器组件..." -ForegroundColor Yellow
& $venvPy -m pip install "playwright>=1.40.0"
& $venvPy -m playwright install chromium
if ($LASTEXITCODE -ne 0) { Write-Host "浏览器组件安装失败，可稍后手动执行: playwright install chromium" -ForegroundColor Yellow }

# 5) 安装 Node.js 依赖
$node = Get-Command node -ErrorAction SilentlyContinue
if (-not $node) {
    Write-Host "未检测到 Node.js。快手下载需要 Node.js 18+：https://nodejs.org/" -ForegroundColor Yellow
    Write-Host "安装后重新运行本脚本即可补全快手依赖。" -ForegroundColor Yellow
} else {
    Write-Host "正在安装快手驱动依赖..." -ForegroundColor Yellow
    Push-Location $ksDir
    & npm install
    Pop-Location
    if ($LASTEXITCODE -ne 0) { Write-Host "快手依赖安装失败，可稍后重新运行本脚本。" -ForegroundColor Yellow }
}

# 6) 生成默认配置
foreach ($pair in @(
    @((Join-Path $dyDir "config.example.yml"), (Join-Path $dyDir "config.yml")),
    @((Join-Path $base "config\kuaishou.example.yaml"), (Join-Path $base "config\kuaishou.yaml"))
)) {
    if ((Test-Path $pair[0]) -and -not (Test-Path $pair[1])) {
        Copy-Item -LiteralPath $pair[0] -Destination $pair[1]
        Write-Host "已生成默认配置: $($pair[1])" -ForegroundColor Green
    }
}

Write-Host ""
Write-Host "安装完成！现在可以双击【视频下载器GUI.bat】启动。" -ForegroundColor Cyan
Read-Host "按回车退出"
