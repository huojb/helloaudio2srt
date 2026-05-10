# Windows 使用说明

这个版本适合 Windows 10 / Windows 11。首次启动会自动准备运行环境，之后双击即可使用。

## 首次使用

1. 安装 Python 3.10 或 3.11，并在安装时勾选 **Add python.exe to PATH**。
2. 解压整个项目文件夹。
3. 双击 `启动Windows.bat`。
4. 等待自动下载 ffmpeg、创建 `.venv`、安装依赖。
5. 浏览器自动打开后，上传音频并开始转录。

首次安装会下载较多依赖和模型，可能需要 10-30 分钟，取决于网络速度。

## 日常启动

以后只需要双击：

```text
启动Windows.bat
```

关闭启动窗口即可停止服务。

## 常见问题

### 提示找不到 Python

请安装 Python 3.10 或 3.11：

```text
https://www.python.org/downloads/windows/
```

安装时务必勾选 **Add python.exe to PATH**。

### 模型下载慢

程序会自动检测 Hugging Face 是否可直连；如果不可用，会切换到 `hf-mirror.com`。

也可以在启动前手动设置环境变量：

```powershell
$env:HF_ENDPOINT="https://hf-mirror.com"
```

### ffmpeg 下载失败

可以手动下载 Windows 版 ffmpeg，把 `ffmpeg.exe` 和 `ffprobe.exe` 放到项目的 `bin` 文件夹里，然后重新双击 `启动Windows.bat`。

推荐下载地址：

```text
https://www.gyan.dev/ffmpeg/builds/
```

### 依赖安装失败

通常是网络问题。重新双击 `启动Windows.bat` 会继续安装。

如果多次失败，可以删除 `.venv` 文件夹后重新启动。
