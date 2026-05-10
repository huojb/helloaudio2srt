# helloaudio2srt

本地音频转 SRT 字幕工具，基于 faster-whisper + SpeechBrain，全程离线推理。

## 安装（只需一次）

### Windows

先安装 Python 3.10 或 3.11，安装时勾选 **Add python.exe to PATH**。

然后双击：

```text
启动Windows.bat
```

首次启动会自动下载 Windows 版 ffmpeg、创建 `.venv`、安装依赖。详细说明见 [WINDOWS.md](WINDOWS.md)。

### macOS

```bash
brew install ffmpeg
```

> 其余依赖（Python 虚拟环境 + 各种模型库）首次双击启动时会自动安装。

## 启动方式

### Windows：双击 `启动Windows.bat`

首次启动会自动创建 `.venv` 并装依赖；之后每次启动会直接打开浏览器。

### macOS 方式 A：双击 `helloaudio2srt.command`（推荐）

在 Finder 里把整个项目文件夹拖到「应用程序」或任何你喜欢的位置，双击 `helloaudio2srt.command` 即可。
首次启动会自动创建 `.venv` 并装依赖，约 5–10 分钟；之后每次启动只需 10 秒左右。
浏览器会自动打开 `http://127.0.0.1:7860`，关闭终端窗口即停止服务。

> 第一次双击若被 macOS Gatekeeper 拦截，右键「打开」一次即可。

### macOS / Linux 方式 B：命令行

```bash
source .venv/bin/activate
python app.py
```

浏览器会自动打开 `http://127.0.0.1:7860`。拖入音频，选模型，点「开始转录」。

首次使用 `large-v3` 会下载约 3GB 模型到 `~/.cache/huggingface/`。国内网络慢可设：

```bash
export HF_ENDPOINT=https://hf-mirror.com
```

## 阶段二：说话人分离（可选）

在界面中勾选「启用说话人分离」即可。使用 **SpeechBrain ECAPA-TDNN** 模型，完全开源，**无需注册任何账号，无需任何 token**。

模型首次使用时会自动下载到 `~/.cache/speechbrain/`（约 100MB）。

开启后会输出：
- `*.srt` — 带 `[SPEAKER_00]` 标签的字幕文件
- `*.diarized.txt` — 按说话人聚合的对话稿
- `*.plain.srt` — 不含说话人标签的纯字幕（备用）

可手动指定说话人数量（推荐，更准确），留空则由模型自动估计。

### 性能预期

- Apple Silicon Mac 会自动使用 **MPS** 后端加速
- Windows 会自动使用 **CPU**；如果本机配置了 CUDA 版 PyTorch，部分步骤可使用 NVIDIA GPU
- 1 小时中文音频，`large-v3` 约 8–15 分钟转录
- 加上说话人分离额外约 3–8 分钟
- 全程内存占用约 4–6 GB
