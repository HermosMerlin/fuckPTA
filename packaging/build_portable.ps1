param(
    [string]$PythonExe = "python",
    [string]$Version = "dev"
)

$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$distRoot = Join-Path $projectRoot "dist"
$buildRoot = Join-Path $projectRoot "build"
$releaseRoot = Join-Path $projectRoot "release"
$portableDir = Join-Path $distRoot "FuckPTA"
$zipName = "FuckPTA-windows-portable-$Version.zip"
$zipPath = Join-Path $releaseRoot $zipName

Set-Location -LiteralPath $projectRoot

function Invoke-BuildPython {
    param(
        [Parameter(ValueFromRemainingArguments = $true)]
        [string[]]$Arguments
    )

    & $PythonExe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Python 命令执行失败：$PythonExe $($Arguments -join ' ')"
    }
}

if (Test-Path $distRoot) {
    Remove-Item -LiteralPath $distRoot -Recurse -Force
}

if (Test-Path $buildRoot) {
    Remove-Item -LiteralPath $buildRoot -Recurse -Force
}

New-Item -ItemType Directory -Force -Path $releaseRoot | Out-Null
if (Test-Path $zipPath) {
    Remove-Item -LiteralPath $zipPath -Force
}

$env:PLAYWRIGHT_BROWSERS_PATH = "0"
Invoke-BuildPython -m playwright install chromium
Invoke-BuildPython -m PyInstaller --noconfirm --clean packaging\FuckPTA.spec

if (-not (Test-Path $portableDir)) {
    throw "未生成绿色版输出目录：$portableDir"
}

$exePath = Join-Path $portableDir "FuckPTA.exe"
if (-not (Test-Path $exePath)) {
    throw "未生成绿色版可执行文件：$exePath"
}

& $exePath doctor
if ($LASTEXITCODE -ne 0) {
    throw "绿色版可执行文件的基础自检失败。"
}

& $exePath config
if ($LASTEXITCODE -ne 0) {
    throw "绿色版可执行文件的配置自检失败。"
}

$portableLocalState = Join-Path $portableDir ".local"
if (Test-Path $portableLocalState) {
    Remove-Item -LiteralPath $portableLocalState -Recurse -Force
}

Compress-Archive -LiteralPath $portableDir -DestinationPath $zipPath -Force
Write-Host "[OK] 绿色版压缩包已生成：$zipPath"
