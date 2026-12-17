param([switch]$NoLaunch, [switch]$NoPause)

$ErrorActionPreference = "Continue"
try { chcp 65001 > $null } catch {}
try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $OutputEncoding = [System.Text.Encoding]::UTF8
} catch {}
$env:PYTHONIOENCODING = "utf-8"
$ProgressPreference = "SilentlyContinue"

$base = $PSScriptRoot
$dyDir = Join-Path $base "douyin-downloader"
$ksDir = Join-Path $base "ks-polydl"
$venvDir = Join-Path $dyDir ".venv"
$venvPy = Join-Path $venvDir "Scripts\python.exe"
$venvPyW = Join-Path $venvDir "Scripts\pythonw.exe"
$PYPI_MIRROR = "https://pypi.tuna.tsinghua.edu.cn/simple"
$PYPI_HOST = "pypi.tuna.tsinghua.edu.cn"
$NPM_MIRROR = "https://registry.npmmirror.com"
$PW_MIRROR = "https://npmmirror.com/mirrors/playwright"

function Step([string]$n, [string]$msg) {
    Write-Host ""
    Write-Host "[$n] $msg" -ForegroundColor Cyan
}
function Ok([string]$msg) { Write-Host "     $msg" -ForegroundColor Green }
function Warn([string]$msg) { Write-Host "     $msg" -ForegroundColor Yellow }
function Fail([string]$msg, [string]$url) {
    Write-Host ""
    Write-Host "[失败] $msg" -ForegroundColor Red
    if ($url) {
        try { Start-Process $url } catch {}
    }
    if (-not $NoPause) {
        Write-Host ""
        Read-Host "按回车键退出"
    }
    exit 1
}

function Refresh-Path {
    $m = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $u = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = (@($m, $u) | Where-Object { $_ }) -join ";"
}

function Test-PythonExe([string]$exe) {
    if (-not $exe -or -not (Test-Path -LiteralPath $exe)) { return $false }
    try {
        $out = & $exe -c "import sys; print(1 if sys.version_info >= (3, 10) else 0)" 2>$null
        if ($LASTEXITCODE -eq 0 -and "$out".Trim() -eq "1") { return $true }
    } catch {}
    return $false
}

function Find-Python {
    $cands = New-Object System.Collections.Generic.List[string]
    foreach ($spec in @(@("py", @("-3")), @("py", @("-3.12")), @("py", @("-3.11")), @("py", @("-3.10")), @("python", @()), @("python3", @()))) {
        $cmd = $spec[0]
        $pre = $spec[1]
        if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { continue }
        try {
            $out = & $cmd @pre -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $out) { $cands.Add("$out".Trim()) }
        } catch {}
    }
    $globs = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python3*\python.exe"),
        "C:\Python3*\python.exe",
        "C:\Program Files\Python3*\python.exe"
    )
    foreach ($g in $globs) {
        try {
            Get-ChildItem -Path $g -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | ForEach-Object { $cands.Add($_.FullName) }
        } catch {}
    }
    foreach ($c in ($cands | Select-Object -Unique)) {
        if (Test-PythonExe $c) { return $c }
    }
    return $null
}

function Test-NodeExe([string]$exe) {
    if (-not $exe -or -not (Test-Path -LiteralPath $exe)) { return $false }
    try {
        $out = & $exe -p "parseInt(process.versions.node)" 2>$null
        if ($LASTEXITCODE -eq 0 -and "$out".Trim() -ne "" -and [int]"$out".Trim() -ge 18) { return $true }
    } catch {}
    return $false
}

function Find-Node {
    $cands = New-Object System.Collections.Generic.List[string]
    $c = Get-Command node -ErrorAction SilentlyContinue
    if ($c) { $cands.Add($c.Source) }
    $std = @("C:\Program Files\nodejs\node.exe")
    $x86 = [Environment]::GetEnvironmentVariable("ProgramFiles(x86)")
    if ($x86) { $std += (Join-Path $x86 "nodejs\node.exe") }
    if ($env:LOCALAPPDATA) {
        $std += (Join-Path $env:LOCALAPPDATA "Programs\nodejs\node.exe")
        $std += (Join-Path $env:LOCALAPPDATA "nodejs\node.exe")
    }
    foreach ($p in $std) { $cands.Add($p) }
    foreach ($cand in ($cands | Select-Object -Unique)) {
        if (Test-NodeExe $cand) { return $cand }
    }
    return $null
}

function Install-WithWinget([string]$id, [string]$label) {
    $wg = Get-Command winget -ErrorAction SilentlyContinue
    if (-not $wg) {
        Warn "未检测到 winget，无法自动安装 $label。"
        return $false
    }
    Warn "未检测到 $label，正在用 winget 自动安装（可能需要几分钟；若弹出权限确认请点“是”）..."
    & winget install --id $id -e --silent --accept-package-agreements --accept-source-agreements --disable-interactivity
    Refresh-Path
    return $true
}

Write-Host "======================================================" -ForegroundColor Cyan
Write-Host "  视频批量下载器 - 一键安装 (Windows)" -ForegroundColor Cyan
Write-Host "  自动检测并安装 Python / Node.js 及全部依赖" -ForegroundColor Cyan
Write-Host "======================================================" -ForegroundColor Cyan

# ---------- 1. Python ----------
Step "1/6" "检查 Python 3.10+"
$py = Find-Python
if (-not $py) {
    Install-WithWinget "Python.Python.3.11" "Python 3.11" | Out-Null
    $py = Find-Python
}
if (-not $py) {
    Fail "未找到可用的 Python 3.10+。请手动安装 Python 3.10 或更高版本（安装时务必勾选 Add Python to PATH），然后重新运行本脚本。" "https://www.python.org/downloads/"
}
Ok "已找到 Python: $py"

# ---------- 2. Node.js ----------
Step "2/6" "检查 Node.js 18+（快手下载需要）"
$nodeExe = Find-Node
if (-not $nodeExe) {
    Install-WithWinget "OpenJS.NodeJS.LTS" "Node.js LTS" | Out-Null
    $nodeExe = Find-Node
}
if ($nodeExe) {
    $nodeDir = Split-Path -Parent $nodeExe
    $env:Path = "$nodeDir;$env:Path"
    Ok "已找到 Node.js: $nodeExe"
} else {
    $nodeDir = $null
    Warn "未检测到 Node.js 18+，快手下载将不可用（抖音不受影响）。"
    Warn "可安装 Node.js 后重新运行本脚本补全：https://nodejs.org/"
}

# ---------- 3. 虚拟环境 ----------
Step "3/6" "准备 Python 虚拟环境"
$needVenv = $true
if (Test-Path -LiteralPath $venvPy) {
    try {
        & $venvPy -c "import sys" > $null 2>&1
        if ($LASTEXITCODE -eq 0) { $needVenv = $false }
    } catch { $needVenv = $true }
}
if ($needVenv) {
    if (Test-Path -LiteralPath $venvDir) {
        Warn "现有虚拟环境不可用，正在重建..."
        Remove-Item -LiteralPath $venvDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    & $py -m venv $venvDir
    if (-not (Test-Path -LiteralPath $venvPy)) {
        Fail "创建虚拟环境失败。请重新安装 Python 并选择完整安装（包含 venv 组件）后重试。" "https://www.python.org/downloads/"
    }
}
Ok "虚拟环境就绪"

# ---------- 4. Python 依赖 ----------
Step "4/6" "安装 Python 依赖（首次可能需要几分钟）"
& $venvPy -m pip install --upgrade pip --disable-pip-version-check --quiet
$req = Join-Path $dyDir "requirements.txt"
& $venvPy -m pip install -r $req --disable-pip-version-check
if ($LASTEXITCODE -ne 0) {
    Warn "默认源安装失败，切换清华镜像重试..."
    & $venvPy -m pip install -r $req -i $PYPI_MIRROR --trusted-host $PYPI_HOST --disable-pip-version-check
    if ($LASTEXITCODE -ne 0) {
        Fail "Python 依赖安装失败，请检查网络连接后重新运行本脚本。" ""
    }
}
Ok "Python 依赖安装完成"

# ---------- 5. Playwright Chromium ----------
Step "5/6" "安装扫码登录所需的 Chromium"
& $venvPy -m pip install "playwright>=1.40.0" --disable-pip-version-check --quiet
if ($LASTEXITCODE -ne 0) {
    & $venvPy -m pip install "playwright>=1.40.0" -i $PYPI_MIRROR --trusted-host $PYPI_HOST --disable-pip-version-check --quiet
}
$chromiumOk = $false
& $venvPy -m playwright install chromium
if ($LASTEXITCODE -eq 0) {
    $chromiumOk = $true
} else {
    Warn "默认源下载 Chromium 失败，切换国内镜像重试..."
    $env:PLAYWRIGHT_DOWNLOAD_HOST = $PW_MIRROR
    & $venvPy -m playwright install chromium
    if ($LASTEXITCODE -eq 0) { $chromiumOk = $true }
    Remove-Item Env:PLAYWRIGHT_DOWNLOAD_HOST -ErrorAction SilentlyContinue
}
if ($chromiumOk) { Ok "Chromium 就绪" } else { Warn "Chromium 安装失败，扫码登录可能不可用；稍后重新运行本脚本即可补装。" }

# ---------- 6. 快手驱动 + 默认配置 ----------
Step "6/6" "安装快手驱动依赖并生成默认配置"
$npmOk = $false
if ($nodeExe -and (Test-Path -LiteralPath $ksDir)) {
    $npmCmd = Join-Path $nodeDir "npm.cmd"
    if (Test-Path -LiteralPath $npmCmd) {
        Push-Location $ksDir
        & $npmCmd install --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) {
            Warn "默认 npm 源失败，切换国内镜像重试..."
            & $npmCmd install --no-audit --no-fund --registry=$NPM_MIRROR
        }
        if ($LASTEXITCODE -eq 0) { $npmOk = $true }
        Pop-Location
    } else {
        Warn "未找到 npm.cmd，跳过快手驱动安装。"
    }
}
if ($npmOk) { Ok "快手驱动依赖安装完成" } elseif ($nodeExe) { Warn "快手驱动依赖安装失败，可稍后重试（不影响抖音下载）。" }

foreach ($pair in @(
    @((Join-Path $dyDir "config.example.yml"), (Join-Path $dyDir "config.yml")),
    @((Join-Path $base "config\kuaishou.example.yaml"), (Join-Path $base "config\kuaishou.yaml"))
)) {
    try {
        if ((Test-Path -LiteralPath $pair[0]) -and -not (Test-Path -LiteralPath $pair[1])) {
            Copy-Item -LiteralPath $pair[0] -Destination $pair[1]
            Ok "已生成默认配置: $(Split-Path -Leaf $pair[1])"
        }
    } catch {
        Warn "生成配置失败: $($pair[1])"
    }
}

# ---------- 自检汇总 ----------
$okPy = Test-Path -LiteralPath $venvPy
$okDy = $false
$okPw = $false
if ($okPy) {
    & $venvPy -c "import aiohttp, yaml, rich" > $null 2>&1
    $okDy = ($LASTEXITCODE -eq 0)
    & $venvPy -c "import playwright" > $null 2>&1
    $okPw = ($LASTEXITCODE -eq 0)
}
$okPolydl = Test-Path -LiteralPath (Join-Path $ksDir "node_modules\polydl\package.json")

Write-Host ""
Write-Host "==================== 安装结果 ====================" -ForegroundColor Cyan
function Show-Item([string]$name, [bool]$passed, [string]$hint) {
    if ($passed) { Write-Host ("  [ OK ]  " + $name) -ForegroundColor Green }
    else { Write-Host ("  [ -- ]  " + $name + "  " + $hint) -ForegroundColor Yellow }
}
Show-Item "Python 虚拟环境" $okPy ""
Show-Item "抖音下载依赖" $okDy ""
Show-Item "扫码登录 Chromium" ($okPw -and $chromiumOk) "可重新运行本脚本补装"
Show-Item "快手下载驱动" $okPolydl "安装 Node.js 后重新运行本脚本可补全"

if (-not ($okPy -and $okDy)) {
    Fail "核心依赖未装好，请检查上方提示与网络后重新运行本脚本。" ""
}

# ---------- 启动 GUI ----------
if ($NoLaunch) {
    Write-Host ""
    Write-Host "安装完成！双击【视频下载器GUI.bat】即可启动。" -ForegroundColor Green
    exit 0
}
$gui = Join-Path $base "video_gui.py"
$launcher = if (Test-Path -LiteralPath $venvPyW) { $venvPyW } else { $venvPy }
try {
    Start-Process -FilePath $launcher -ArgumentList @("`"$gui`"") -WorkingDirectory $base
    Write-Host ""
    Write-Host "安装完成，正在启动图形界面..." -ForegroundColor Green
    exit 0
} catch {
    Write-Host ""
    Write-Host "安装完成，但自动启动界面失败。请手动双击【视频下载器GUI.bat】。" -ForegroundColor Yellow
    exit 0
}
