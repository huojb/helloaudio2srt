#!/usr/bin/env bash
# 双击此文件即可启动「本地音频转字幕」。
# 首次启动会自动检测并安装所需环境（Python / ffmpeg / 模型），约需 10–20 分钟。
# 之后每次启动只需 10 秒左右。

set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

dialog() {
  /usr/bin/osascript -e "display dialog \"$1\" buttons {\"确定\"} default button \"确定\" with icon $2 with title \"音频转字幕\""
}

echo "==============================================="
echo "  本地音频转字幕 — 启动中"
echo "==============================================="
echo

# 清理上一次崩溃/异常退出残留的 python app.py，避免新旧版本冲突
for PID in $(ps -axo pid,command | grep -E "Python +app\.py" | grep -v grep | awk '{print $1}'); do
  echo "[清理] 杀掉残留进程 PID=$PID"
  kill -9 $PID 2>/dev/null || true
done
sleep 1

# ---------- 1. 检测 python3 ----------
if ! command -v python3 >/dev/null 2>&1; then
  dialog "首次运行需要先安装 macOS 命令行工具 (Command Line Tools)。\\n\\n点 [确定] 后会弹出系统安装窗口，按提示点 [安装]，等待约 5 分钟。\\n\\n安装完成后，请重新双击本文件启动。" caution
  /usr/bin/xcode-select --install 2>/dev/null || true
  exit 0
fi

PY_VER=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null || echo "0.0")
echo "[检测] Python $PY_VER ✓"

# ---------- 2. 检测 ffmpeg & ffprobe ----------
# 把常见 brew 路径加进来：双击 .command 时默认 PATH 不含这些
export PATH="/opt/homebrew/bin:/usr/local/bin:$SCRIPT_DIR/bin:$PATH"

mkdir -p bin

# ffmpeg
if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "[首次运行] 下载 ffmpeg（约 50MB）…"
  if ! curl -L --fail -o /tmp/ffmpeg-mac.zip "https://evermeet.cx/ffmpeg/getrelease/zip"; then
    dialog "ffmpeg 下载失败，请检查网络连接后重试。" stop
    exit 1
  fi
  /usr/bin/unzip -o -q /tmp/ffmpeg-mac.zip -d ./bin/ && chmod +x ./bin/ffmpeg && rm -f /tmp/ffmpeg-mac.zip
fi

# ffprobe（pydub/Gradio 解析音频元信息要用，独立二进制）
if ! command -v ffprobe >/dev/null 2>&1; then
  echo "[首次运行] 下载 ffprobe（约 20MB）…"
  if ! curl -L --fail -o /tmp/ffprobe-mac.zip "https://evermeet.cx/ffmpeg/getrelease/ffprobe/zip"; then
    dialog "ffprobe 下载失败，请检查网络连接后重试。" stop
    exit 1
  fi
  /usr/bin/unzip -o -q /tmp/ffprobe-mac.zip -d ./bin/ && chmod +x ./bin/ffprobe && rm -f /tmp/ffprobe-mac.zip
fi

echo "[检测] ffmpeg  ✓ $(command -v ffmpeg)"
echo "[检测] ffprobe ✓ $(command -v ffprobe)"

# ---------- 3. 创建 venv 并安装依赖 ----------
if [ ! -d ".venv" ] || [ ! -f ".venv/bin/python" ]; then
  dialog "首次运行需要安装 Python 依赖（约 5–10 分钟，下载约 1GB）。\\n\\n点 [确定] 后请保持终端窗口打开，期间字会一直滚动，是正常的。\\n安装完成后浏览器会自动弹出。" note
  echo "[首次运行] 创建虚拟环境并安装依赖…"
  python3 -m venv .venv
  source .venv/bin/activate
  pip install --upgrade pip --quiet
  pip install -r requirements.txt
else
  source .venv/bin/activate
fi
echo "[检测] Python 依赖 ✓"

# ---------- 4. 启动 ----------
echo
echo "==============================================="
echo "  正在启动… 浏览器将自动打开"
echo "  首次使用会下载语音识别模型（约 3GB）"
echo "  关闭此终端窗口即停止服务"
echo "==============================================="
echo

export PYTHONWARNINGS="ignore"
# Hugging Face 的 Xet 存储后端经常 503，强制走传统 LFS 通道更稳
export HF_HUB_DISABLE_XET=1
# 关键：让 localhost 不走系统代理（VPN/Clash 等会劫持 127.0.0.1 导致 Gradio 自检失败）
export NO_PROXY="127.0.0.1,localhost,*.local"
export no_proxy="127.0.0.1,localhost,*.local"
# 自动探测 HF 直连：通就用官方（更快），不通才切镜像（国内友好）
if [ -z "$HF_ENDPOINT" ]; then
  if /usr/bin/curl -s --head --max-time 3 https://huggingface.co/ -o /dev/null 2>/dev/null; then
    echo "[网络] huggingface.co 直连可用 ✓"
  else
    echo "[网络] 直连不通，切换到 hf-mirror.com 镜像"
    export HF_ENDPOINT="https://hf-mirror.com"
  fi
fi
exec python app.py
