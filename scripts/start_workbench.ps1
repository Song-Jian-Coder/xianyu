<#
.SYNOPSIS
  一键启动 / 停止「闲鱼搬运工作台」（后端 API + 前端 Vite）。

.DESCRIPTION
  后端：scripts/serve_workbench.py（默认 127.0.0.1:5190，日志写 data/backend_*.log）
  前端：web/ 下的 Vite dev server（默认 http://localhost:5180，新窗口便于看日志）

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start_workbench.ps1
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start_workbench.ps1 -Stop
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start_workbench.ps1 -BackendPort 5190 -FrontendPort 5180
#>
param(
  [switch]$Stop,
  [int]$BackendPort = 5190,
  [int]$FrontendPort = 5180
)

$ErrorActionPreference = 'SilentlyContinue'
$Root = Split-Path -Parent $PSScriptRoot
$DataDir = Join-Path $Root 'data'
$WebDir = Join-Path $Root 'web'
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null

function Stop-Port([int]$Port) {
  $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($conn) {
    Stop-Process -Id $conn.OwningProcess -Force -ErrorAction SilentlyContinue
    Write-Host "  已停止占用端口 $Port 的进程 (PID $($conn.OwningProcess))"
  }
}

function Find-Python {
  if (Get-Command py -ErrorAction SilentlyContinue) { return @('py', '-3.13') }
  if (Get-Command python -ErrorAction SilentlyContinue) { return @('python') }
  return $null
}

function Test-Url([string]$Url) {
  try {
    $null = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
    return $true
  } catch {
    return $false
  }
}

function Test-Health([int]$Port) {
  try {
    $null = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 2
    return $true
  } catch {
    return $false
  }
}

# ---------------- 停止 ----------------
if ($Stop) {
  Write-Host '== 停止闲鱼搬运工作台 =='
  Stop-Port $BackendPort
  Stop-Port $FrontendPort
  Write-Host '已停止。'
  exit 0
}

# ---------------- 环境检查 ----------------
Write-Host '== 启动闲鱼搬运工作台 =='

$python = Find-Python
if (-not $python) {
  Write-Host '[FAIL] 找不到 Python（需要 py -3.13 或 python，且已安装 requests）'
  exit 1
}
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
  Write-Host '[FAIL] 找不到 Node.js（需要 Node 20+）'
  exit 1
}
$backend = Join-Path $Root 'scripts\serve_workbench.py'
if (-not (Test-Path $backend)) {
  Write-Host "[FAIL] 找不到后端脚本: $backend"
  exit 1
}
if (-not (Test-Path (Join-Path $WebDir 'package.json'))) {
  Write-Host "[FAIL] 找不到前端工程: $WebDir\package.json"
  exit 1
}

# ---------------- 清理旧进程 ----------------
Write-Host '-- 清理旧进程'
Stop-Port $BackendPort
Stop-Port $FrontendPort

# ---------------- 启动后端 ----------------
Write-Host "-- 启动后端 (端口 $BackendPort)"
$pyExe = $python[0]
$pyArgs = @()
if ($python.Count -gt 1) { $pyArgs += $python[1] }
$pyArgs += @($backend, '--port', "$BackendPort")
Start-Process -FilePath $pyExe -ArgumentList $pyArgs `
  -WorkingDirectory $Root -WindowStyle Hidden `
  -RedirectStandardOutput (Join-Path $DataDir 'backend_out.log') `
  -RedirectStandardError (Join-Path $DataDir 'backend_err.log')

# ---------------- 前端依赖 ----------------
if (-not (Test-Path (Join-Path $WebDir 'node_modules'))) {
  Write-Host '-- 首次运行：安装前端依赖（npm install）…'
  Push-Location $WebDir
  npm install --no-audit --no-fund
  Pop-Location
}

# ---------------- 启动前端（新窗口，可关窗停止） ----------------
Write-Host "-- 启动前端 (端口 $FrontendPort)"
Start-Process -FilePath 'cmd.exe' -ArgumentList '/k', 'npm run dev' -WorkingDirectory $WebDir

# ---------------- 等待就绪 ----------------
Write-Host '-- 等待服务就绪…'
$backendOk = $false
$frontendOk = $false
for ($i = 0; $i -lt 40; $i++) {
  Start-Sleep -Milliseconds 700
  if (-not $backendOk) { $backendOk = Test-Health $BackendPort }
  if (-not $frontendOk) { $frontendOk = Test-Url "http://localhost:$FrontendPort/" }
  if ($backendOk -and $frontendOk) { break }
}

# ---------------- 汇总 ----------------
Write-Host ''
if ($backendOk) {
  $health = Invoke-RestMethod -Uri "http://127.0.0.1:$BackendPort/api/health" -TimeoutSec 3
  $login = if ($health.loggedIn) { "已登录：$($health.nickname)" } else { '未登录（打开页面扫码）' }
  Write-Host "  [OK] 后端 API : http://127.0.0.1:$BackendPort  ($login)"
} else {
  Write-Host '  [FAIL] 后端未就绪，查看 data\backend_err.log'
}
if ($frontendOk) {
  Write-Host "  [OK] 工作台   : http://localhost:$FrontendPort/"
} else {
  Write-Host '  [FAIL] 前端未就绪，查看新开的 npm 窗口输出'
}
Write-Host ''
if ($backendOk -and $frontendOk) {
  Write-Host '  停止服务: powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start_workbench.ps1 -Stop'
} else {
  exit 1
}
