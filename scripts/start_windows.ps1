$ErrorActionPreference = "Stop"

function Write-Section($Text) {
    Write-Host ""
    Write-Host "==============================================="
    Write-Host "  $Text"
    Write-Host "==============================================="
    Write-Host ""
}

function Find-Python {
    $candidates = @(
        @{ Command = "py"; Args = @("-3", "-c", "import sys; print(sys.executable)") },
        @{ Command = "python"; Args = @("-c", "import sys; print(sys.executable)") },
        @{ Command = "python3"; Args = @("-c", "import sys; print(sys.executable)") }
    )

    foreach ($candidate in $candidates) {
        try {
            $exe = (& $candidate.Command @($candidate.Args) 2>$null | Select-Object -First 1)
            if ($LASTEXITCODE -eq 0 -and $exe -and (Test-Path $exe)) {
                return $exe
            }
        } catch {
            continue
        }
    }
    return $null
}

function Ensure-Ffmpeg($ProjectDir) {
    $binDir = Join-Path $ProjectDir "bin"
    $ffmpeg = Join-Path $binDir "ffmpeg.exe"
    $ffprobe = Join-Path $binDir "ffprobe.exe"

    if ((Test-Path $ffmpeg) -and (Test-Path $ffprobe)) {
        Write-Host "[检测] ffmpeg / ffprobe 已存在"
        return
    }

    New-Item -ItemType Directory -Force -Path $binDir | Out-Null
    $tmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("helloaudio2srt-ffmpeg-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Force -Path $tmpDir | Out-Null
    $zipPath = Join-Path $tmpDir "ffmpeg.zip"

    Write-Host "[首次运行] 下载 Windows 版 ffmpeg（约 100MB）..."
    Invoke-WebRequest `
        -Uri "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" `
        -OutFile $zipPath `
        -UseBasicParsing

    Write-Host "[首次运行] 解压 ffmpeg..."
    Expand-Archive -Path $zipPath -DestinationPath $tmpDir -Force

    $foundFfmpeg = Get-ChildItem -Path $tmpDir -Recurse -Filter "ffmpeg.exe" | Select-Object -First 1
    $foundFfprobe = Get-ChildItem -Path $tmpDir -Recurse -Filter "ffprobe.exe" | Select-Object -First 1

    if (-not $foundFfmpeg -or -not $foundFfprobe) {
        throw "ffmpeg 下载包里没有找到 ffmpeg.exe 或 ffprobe.exe"
    }

    Copy-Item $foundFfmpeg.FullName $ffmpeg -Force
    Copy-Item $foundFfprobe.FullName $ffprobe -Force
    Remove-Item $tmpDir -Recurse -Force
    Write-Host "[检测] ffmpeg / ffprobe 安装完成"
}

Write-Section "本地音频转字幕 - Windows 启动中"

$projectDir = Split-Path -Parent $PSScriptRoot
Set-Location $projectDir

$python = Find-Python
if (-not $python) {
    Write-Host "未找到 Python。请先安装 Python 3.10 或 3.11，然后重新双击 启动Windows.bat。"
    Write-Host "下载地址：https://www.python.org/downloads/windows/"
    throw "Python 未安装"
}

$version = & $python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
Write-Host "[检测] Python $version"

Ensure-Ffmpeg $projectDir
$env:PATH = (Join-Path $projectDir "bin") + ";" + $env:PATH

$venvPython = Join-Path $projectDir ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Write-Host "[首次运行] 创建虚拟环境..."
    & $python -m venv ".venv"
    if ($LASTEXITCODE -ne 0) { throw "创建虚拟环境失败" }

    Write-Host "[首次运行] 安装 Python 依赖（会下载较多文件，请耐心等待）..."
    & $venvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw "升级 pip 失败" }

    & $venvPython -m pip install -r "requirements.txt"
    if ($LASTEXITCODE -ne 0) { throw "安装依赖失败" }
} else {
    Write-Host "[检测] Python 虚拟环境已存在"
}

$env:PYTHONWARNINGS = "ignore"
$env:HF_HUB_DISABLE_XET = "1"
$env:NO_PROXY = "127.0.0.1,localhost,*.local"
$env:no_proxy = "127.0.0.1,localhost,*.local"

if (-not $env:HF_ENDPOINT) {
    try {
        Invoke-WebRequest -Uri "https://huggingface.co/" -Method Head -TimeoutSec 3 -UseBasicParsing | Out-Null
        Write-Host "[网络] huggingface.co 直连可用"
    } catch {
        Write-Host "[网络] 直连不通，切换到 hf-mirror.com 镜像"
        $env:HF_ENDPOINT = "https://hf-mirror.com"
    }
}

Write-Section "正在启动，浏览器会自动打开"
Write-Host "首次使用模型会自动下载到本机，关闭此窗口即可停止服务。"
Write-Host ""

& $venvPython "app.py"
