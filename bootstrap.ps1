param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$AppArgs
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONIOENCODING = "utf-8"
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new()
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()
$OutputEncoding = [Console]::OutputEncoding
$DefaultPipIndexUrl = "https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple"

function Read-YesNo {
    param(
        [string]$Prompt,
        [bool]$DefaultYes = $true
    )

    $suffix = if ($DefaultYes) { " [Y/n]" } else { " [y/N]" }
    $answer = Read-Host ($Prompt + $suffix)
    if ([string]::IsNullOrWhiteSpace($answer)) {
        return $DefaultYes
    }

    $normalized = $answer.Trim().ToLowerInvariant()
    return $normalized -in @("y", "yes")
}

function New-PythonInfo {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Exe,
        [string[]]$Prefix = @(),
        [Parameter(Mandatory = $true)]
        [string]$Label
    )

    return [pscustomobject]@{
        Exe = $Exe
        Prefix = $Prefix
        Label = $Label
    }
}

function Test-PythonLaunch {
    param(
        [Parameter(Mandatory = $true)]
        $PythonInfo
    )

    try {
        & $PythonInfo.Exe @($PythonInfo.Prefix + @("--version")) | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

function Invoke-Python {
    param(
        [Parameter(Mandatory = $true)]
        $PythonInfo,
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments
    )

    & $PythonInfo.Exe @($PythonInfo.Prefix + $Arguments)
}

function Invoke-PythonScript {
    param(
        [Parameter(Mandatory = $true)]
        $PythonInfo,
        [Parameter(Mandatory = $true)]
        [string]$Script
    )

    $Script | & $PythonInfo.Exe @($PythonInfo.Prefix + @("-"))
}

function Test-FreeThreaded {
    param(
        [Parameter(Mandatory = $true)]
        $PythonInfo
    )

    $checkCode = @'
import sys
is_free_threaded = "free-threading build" in sys.version or sys.executable.lower().endswith("t.exe")
raise SystemExit(0 if is_free_threaded else 1)
'@

    Invoke-PythonScript $PythonInfo $checkCode | Out-Null
    return ($LASTEXITCODE -eq 0)
}

function Get-ProjectVenvPythonInfo {
    $venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
    if (Test-Path $venvPython) {
        return (New-PythonInfo -Exe $venvPython -Label ".venv")
    }

    return $null
}

function Get-PyLauncherPythonInfo {
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        try {
            $rawList = & $pyLauncher.Source -0p 2>$null
            $fallback = $null
            foreach ($line in $rawList) {
                if ($line -match '^\s*-V:([^\s]+)\s+\*?\s*(.+)$') {
                    $tag = $matches[1]
                    $path = $matches[2].Trim()
                    if (-not (Test-Path $path)) {
                        continue
                    }

                    $candidate = New-PythonInfo -Exe $path -Label "py $tag"
                    if (-not $fallback) {
                        $fallback = $candidate
                    }

                    if ($tag -notlike "*t") {
                        return $candidate
                    }
                }
            }

            if ($fallback) {
                return $fallback
            }
        } catch {
        }
    }

    return $null
}

function Get-SystemPythonInfo {
    $fallback = $null

    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($python) {
        $pythonInfo = New-PythonInfo -Exe $python.Source -Label "python"
        if (Test-PythonLaunch -PythonInfo $pythonInfo) {
            if (-not (Test-FreeThreaded -PythonInfo $pythonInfo)) {
                return $pythonInfo
            }
            $fallback = $pythonInfo
        }
    }

    $pyInfo = Get-PyLauncherPythonInfo
    if ($pyInfo) {
        if (-not (Test-FreeThreaded -PythonInfo $pyInfo)) {
            return $pyInfo
        }
        if (-not $fallback) {
            $fallback = $pyInfo
        }
    }

    return $fallback
}

function Ensure-PythonInstalled {
    $pythonInfo = Get-SystemPythonInfo
    if ($pythonInfo) {
        return $pythonInfo
    }

    Write-Host "[!] 当前机器未检测到 Python 3。" -ForegroundColor Yellow
    if (-not (Read-YesNo "现在使用 winget 安装 Python 3.12 吗？")) {
        throw "已取消 Python 安装。"
    }

    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if (-not $winget) {
        throw "当前系统没有可用的 winget。请手动安装 Python，然后重新运行本脚本。可参考：https://www.python.org/downloads/windows/ 或 https://mirrors.tuna.tsinghua.edu.cn/python/"
    }

    & $winget.Source install --id Python.Python.3.12 -e --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) {
        throw "winget 安装 Python 失败。请改为手动安装后再重试。"
    }

    $pythonInfo = Get-SystemPythonInfo
    if (-not $pythonInfo) {
        throw "Python 安装完成，但当前终端尚未识别到新解释器。请关闭终端后重新运行 `run.bat`。"
    }

    return $pythonInfo
}

function Ensure-LocalVenv {
    param(
        [Parameter(Mandatory = $true)]
        $PythonInfo,
        [switch]$ForceRecreate
    )

    $venvRoot = Join-Path $PSScriptRoot ".venv"
    $venvPython = Join-Path $venvRoot "Scripts\python.exe"
    if ($ForceRecreate -and (Test-Path $venvRoot)) {
        Remove-Item -LiteralPath $venvRoot -Recurse -Force
    }

    if (Test-Path $venvPython) {
        return (New-PythonInfo -Exe $venvPython -Label ".venv")
    }

    Write-Host "[*] 正在创建隔离的 .venv..." -ForegroundColor Cyan
    Invoke-Python $PythonInfo @("-m", "venv", ".venv") | Out-Null
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $venvPython)) {
        throw "创建 .venv 失败。"
    }

    return (New-PythonInfo -Exe $venvPython -Label ".venv")
}

function Test-Requirements {
    param(
        [Parameter(Mandatory = $true)]
        $PythonInfo
    )

    $checkCode = @'
import importlib
import json

modules = ["dotenv", "openai", "playwright"]
missing = []
for name in modules:
    try:
        importlib.import_module(name)
    except Exception:
        missing.append(name)
print(json.dumps(missing))
raise SystemExit(0 if not missing else 1)
'@
    Invoke-PythonScript $PythonInfo $checkCode | Out-Null
    return ($LASTEXITCODE -eq 0)
}

function Get-MissingModules {
    param(
        [Parameter(Mandatory = $true)]
        $PythonInfo
    )

    $checkCode = @'
import importlib
import json

modules = ["dotenv", "openai", "playwright"]
missing = []
for name in modules:
    try:
        importlib.import_module(name)
    except Exception:
        missing.append(name)
print(json.dumps(missing))
'@

    $result = $checkCode | & $PythonInfo.Exe @($PythonInfo.Prefix + @("-"))
    if (-not $result) {
        return @()
    }

    try {
        return ($result | ConvertFrom-Json)
    } catch {
        return @()
    }
}

function Ensure-Requirements {
    param(
        [Parameter(Mandatory = $true)]
        $PythonInfo
    )

    if (Test-Requirements -PythonInfo $PythonInfo) {
        return $PythonInfo
    }

    $missingModules = @(Get-MissingModules -PythonInfo $PythonInfo)
    if ($missingModules.Count -gt 0) {
        Write-Host "[!] Python 依赖缺失：$($missingModules -join '、')。" -ForegroundColor Yellow
    } else {
        Write-Host "[!] Python 依赖不完整。" -ForegroundColor Yellow
    }

    if ($PythonInfo.Label -eq ".venv") {
        Write-Host "[*] 当前项目的 .venv 已存在但不完整，可能是之前安装中断导致的。" -ForegroundColor Yellow
    }

    if (-not (Read-YesNo "现在安装项目所需的 Python 依赖吗？")) {
        throw "已取消依赖安装。"
    }

    if (-not $env:PIP_INDEX_URL) {
        $env:PIP_INDEX_URL = $DefaultPipIndexUrl
        Write-Host "[*] 正在使用 PyPI 镜像：$env:PIP_INDEX_URL" -ForegroundColor Cyan
    }

    Invoke-Python $PythonInfo @("-m", "ensurepip", "--upgrade") | Out-Null
    Invoke-Python $PythonInfo @("-m", "pip", "install", "--disable-pip-version-check", "-r", "requirements.txt") | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "安装 Python 依赖失败。"
    }

    return $PythonInfo
}

function Test-PlaywrightChromium {
    param(
        [Parameter(Mandatory = $true)]
        $PythonInfo
    )

    $checkCode = @'
from playwright.sync_api import sync_playwright

playwright = sync_playwright().start()
browser = playwright.chromium.launch(headless=True)
browser.close()
playwright.stop()
'@

    Invoke-PythonScript $PythonInfo $checkCode | Out-Null
    return ($LASTEXITCODE -eq 0)
}

function Test-PlaywrightEdgeChannel {
    param(
        [Parameter(Mandatory = $true)]
        $PythonInfo
    )

    $checkCode = @'
from playwright.sync_api import sync_playwright

playwright = sync_playwright().start()
browser = playwright.chromium.launch(channel="msedge", headless=True)
browser.close()
playwright.stop()
'@

    Invoke-PythonScript $PythonInfo $checkCode | Out-Null
    return ($LASTEXITCODE -eq 0)
}

function Get-BrowserMode {
    param(
        [Parameter(Mandatory = $true)]
        $PythonInfo
    )

    if (Test-PlaywrightChromium -PythonInfo $PythonInfo) {
        return "chromium"
    }

    if (Test-PlaywrightEdgeChannel -PythonInfo $PythonInfo) {
        return "msedge"
    }

    return $null
}

function Ensure-PlaywrightBrowser {
    param(
        [Parameter(Mandatory = $true)]
        $PythonInfo
    )

    $browserMode = Get-BrowserMode -PythonInfo $PythonInfo
    if ($browserMode) {
        return $browserMode
    }

    Write-Host "[!] 未检测到可用的 Playwright 浏览器。" -ForegroundColor Yellow
    Write-Host "[*] 当前既未安装可用的 Playwright Chromium，也无法启动系统 Edge。" -ForegroundColor Yellow
    if (-not (Read-YesNo "现在安装 Playwright 自带 Chromium 吗？")) {
        throw "已取消 Playwright 浏览器安装。"
    }

    if (-not $env:PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST -and -not $env:PLAYWRIGHT_DOWNLOAD_HOST) {
        $customHost = Read-Host "如果网络受限，可选填写 PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST（留空则使用官方地址）"
        if (-not [string]::IsNullOrWhiteSpace($customHost)) {
            $env:PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST = $customHost.Trim()
            Write-Host "[*] 正在使用 Chromium 下载地址：$env:PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST" -ForegroundColor Cyan
        }
    }

    Invoke-Python $PythonInfo @("-m", "playwright", "install", "chromium") | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "安装 Playwright Chromium 失败。如果官方地址不可达，请设置 PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST 或 PLAYWRIGHT_DOWNLOAD_HOST 后重试。"
    }

    $browserMode = Get-BrowserMode -PythonInfo $PythonInfo
    if ($browserMode) {
        return $browserMode
    }

    throw "浏览器安装完成后仍无法正常启动 Playwright 浏览器。"
}

try {
    if ($env:OS -ne "Windows_NT") {
        throw "当前启动脚本仅支持 Windows。"
    }

    $systemPythonInfo = Ensure-PythonInstalled
    $venvPythonInfo = Get-ProjectVenvPythonInfo
    $venvCompatible = $false
    if ($venvPythonInfo -and -not (Test-FreeThreaded -PythonInfo $venvPythonInfo)) {
        $venvCompatible = $true
    }

    $systemRequirementsReady = Test-Requirements -PythonInfo $systemPythonInfo
    $systemBrowserMode = $null
    if ($systemRequirementsReady) {
        $systemBrowserMode = Get-BrowserMode -PythonInfo $systemPythonInfo
    }

    $venvRequirementsReady = $false
    $venvBrowserMode = $null
    if ($venvCompatible) {
        $venvRequirementsReady = Test-Requirements -PythonInfo $venvPythonInfo
        if ($venvRequirementsReady) {
            $venvBrowserMode = Get-BrowserMode -PythonInfo $venvPythonInfo
        }
    }

    if ($systemRequirementsReady -and $systemBrowserMode) {
        $pythonInfo = $systemPythonInfo
        $browserMode = $systemBrowserMode
        Write-Host "[*] 正在复用现有 Python 环境：$($pythonInfo.Label)" -ForegroundColor Cyan
    } elseif ($venvRequirementsReady -and $venvBrowserMode) {
        $pythonInfo = $venvPythonInfo
        $browserMode = $venvBrowserMode
        Write-Host "[*] 正在使用现成的项目环境：$($pythonInfo.Label)" -ForegroundColor Cyan
    } else {
        if ($venvPythonInfo -and -not $venvCompatible) {
            Write-Host "[!] 当前项目的 .venv 是用 free-threaded Python 创建的。" -ForegroundColor Yellow
            Write-Host "[!] 本机上的部分依赖（包括 OpenAI 相关依赖）在该环境中可能无法正常工作。" -ForegroundColor Yellow
            if (-not (Read-YesNo "现在用标准版 Python 重建 .venv 吗？")) {
                throw "已取消重建不兼容的 .venv。"
            }
            $pythonInfo = Ensure-LocalVenv -PythonInfo $systemPythonInfo -ForceRecreate
        } else {
            Write-Host "[!] 当前没有可直接运行本项目的完整 Python 环境。" -ForegroundColor Yellow
            if (-not (Read-YesNo "现在创建或修复项目本地 .venv，并继续完成安装吗？")) {
                throw "已取消项目环境安装。"
            }
            $pythonInfo = Ensure-LocalVenv -PythonInfo $systemPythonInfo
        }

        Write-Host "[*] 正在使用 Python：$($pythonInfo.Label)" -ForegroundColor Cyan
        $pythonInfo = Ensure-Requirements -PythonInfo $pythonInfo
        $browserMode = Ensure-PlaywrightBrowser -PythonInfo $pythonInfo
    }

    if (-not $browserMode) {
        Write-Host "[*] 正在使用 Python：$($pythonInfo.Label)" -ForegroundColor Cyan
        $browserMode = Ensure-PlaywrightBrowser -PythonInfo $pythonInfo
    }

    $browserLabel = if ($browserMode -eq "chromium") { "Playwright 自带 Chromium" } elseif ($browserMode -eq "msedge") { "系统 Edge" } else { $browserMode }
    Write-Host "[*] 浏览器模式：$browserLabel" -ForegroundColor Cyan

    $launchArguments = @("main.py") + @($AppArgs)
    & $pythonInfo.Exe @($pythonInfo.Prefix + $launchArguments)
    exit $LASTEXITCODE
} catch {
    Write-Host "[!] $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
