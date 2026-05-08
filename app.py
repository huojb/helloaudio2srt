import glob
import os
import shutil
import tempfile
from pathlib import Path
from typing import Optional

# === gradio_client 1.3.0 在 Python 3.9 上 schema 解析的已知 bug ===
# 当 JSON schema 里有 boolean 值（如 additionalProperties: True）时，
# `if "const" in schema` 会因为 schema 是 bool 不是 dict 而抛 TypeError。
# 在 import gradio 之前先打补丁。
import gradio_client.utils as _gcu
_orig = _gcu._json_schema_to_python_type
def _patched(schema, defs=None):
    if isinstance(schema, bool):
        return "Any"
    return _orig(schema, defs)
_gcu._json_schema_to_python_type = _patched

import gradio as gr

from core.srt_writer import _format_ts, to_srt
from core.transcribe import Segment, ensure_model_downloaded, transcribe


LANG_CHOICES = [
    ("中文", "zh"),
    ("英文", "en"),
    ("日文", "ja"),
    ("自动检测", None),
]

# 全局缓存。只有勾选说话人分离时才会真正 import speechbrain（避免不需要时被坏的可选依赖污染日志）。
_diarizer = None


def _get_diarizer():
    global _diarizer
    if _diarizer is None:
        from core.diarize import Diarizer  # 延迟加载
        _diarizer = Diarizer()
    return _diarizer


def _diarize_audio(audio_path, num_speakers):
    diarizer = _get_diarizer()
    from core.diarize import merge_diarization  # 延迟加载
    speaker_segments = diarizer.diarize(audio_path, num_speakers=num_speakers or None)
    return speaker_segments, merge_diarization


def _make_speaker_srt(merged: list[dict]) -> str:
    """为带说话人标签的文本生成 SRT 格式。"""
    lines = []
    for i, item in enumerate(merged, start=1):
        speaker = item.get("speaker", "UNKNOWN")
        lines.append(str(i))
        lines.append(f"{_format_ts(item['start'])} --> {_format_ts(item['end'])}")
        lines.append(f"[{speaker}] {item['text']}")
        lines.append("")
    return "\n".join(lines)


def _make_diarized_txt(merged: list[dict]) -> str:
    """生成按说话人聚合的对话稿。"""
    lines = []
    for item in merged:
        speaker = item.get("speaker", "UNKNOWN")
        ts = _format_ts(item["start"])
        lines.append(f"[{ts}] [{speaker}] {item['text']}")
    return "\n".join(lines)


def _make_plain_txt(segments) -> str:
    return "\n".join(seg.text for seg in segments)


def run(
    audio_path: str,
    model_size: str,
    language_label: str,
    enable_diarization: bool,
    num_speakers: Optional[int],
    progress=gr.Progress(),
):
    if not audio_path:
        raise gr.Error("请先上传音频文件")

    language = dict(LANG_CHOICES)[language_label]
    out_dir = Path(tempfile.gettempdir()) / "helloaudio2srt"
    out_dir.mkdir(exist_ok=True)
    base_name = Path(audio_path).stem
    diarize_error_msg = None

    # ---------- 0. 先确保模型已下载，期间持续给前端反馈进度 ----------
    progress(0, desc=f"准备模型 {model_size}…")
    ensure_model_downloaded(model_size, progress=lambda f, d: progress(f, desc=d))

    # ---------- 1. 转录 ----------
    progress(0.4, desc=f"加载模型 {model_size}…")
    segments = []
    for seg in transcribe(audio_path, model_size=model_size, language=language or "zh"):
        segments.append(seg)
        progress(min(0.85, 0.45 + 0.4 * (seg.end / max(seg.end + 1, 1))), desc=f"转录中… {seg.end:.1f}s")

    # ---------- 2. 说话人分离（可选）----------
    if enable_diarization:
        progress(0.5, desc="加载说话人分离模型（首次会下载）…")
        try:
            speaker_segments, merge_diarization = _diarize_audio(audio_path, num_speakers)
            progress(0.7, desc="合并转录与说话人信息…")
            merged = merge_diarization(iter(segments), speaker_segments)

            srt_text = _make_speaker_srt(merged)
            diarized_txt = _make_diarized_txt(merged)
            plain_txt = _make_plain_txt(segments)

            srt_path = out_dir / (base_name + ".srt")
            txt_path = out_dir / (base_name + ".diarized.txt")
            plain_srt_path = out_dir / (base_name + ".plain.srt")
            plain_txt_path = out_dir / (base_name + ".txt")

            srt_path.write_text(srt_text, encoding="utf-8")
            txt_path.write_text(diarized_txt, encoding="utf-8")
            plain_srt_path.write_text(to_srt(segments), encoding="utf-8")
            plain_txt_path.write_text(plain_txt, encoding="utf-8")

            progress(1.0, desc="完成！")

            file_outputs = [
                str(srt_path),
                str(txt_path),
                str(plain_srt_path),
                str(plain_txt_path),
            ]
            return srt_text, diarized_txt, plain_txt, file_outputs
        except Exception as e:
            diarize_error_msg = f"⚠️ 说话人分离失败: {e}\n已回退到纯转录模式。"
            enable_diarization = False

    # ---------- 3. 纯转录输出 ----------
    progress(0.9, desc="生成 SRT…")
    srt_text = to_srt(segments)
    plain_txt = _make_plain_txt(segments)

    srt_path = out_dir / (base_name + ".srt")
    plain_txt_path = out_dir / (base_name + ".txt")
    srt_path.write_text(srt_text, encoding="utf-8")
    plain_txt_path.write_text(plain_txt, encoding="utf-8")
    progress(1.0, desc="完成！")

    diarized_txt_out = diarize_error_msg if diarize_error_msg else "（未启用说话人分离）"
    return srt_text, diarized_txt_out, plain_txt, [str(srt_path), str(plain_txt_path)]


# ==================== 模型管理 ====================

_HF_CACHE = Path.home() / ".cache" / "huggingface" / "hub"


def _list_cached_models() -> list[str]:
    pattern = str(_HF_CACHE / "models--Systran--faster-whisper-*")
    dirs = glob.glob(pattern)
    names = []
    for d in sorted(dirs):
        name = Path(d).name.replace("models--Systran--faster-whisper-", "")
        size_mb = sum(f.stat().st_size for f in Path(d).rglob("*") if f.is_file()) / (1024 * 1024)
        names.append(f"{name}（{size_mb:.0f} MB）")
    return names if names else ["（无已下载的模型）"]


def delete_model(model_choice: str) -> str:
    if not model_choice or "（无已下载" in model_choice:
        return "没有可删除的模型。"
    model_name = model_choice.split("（")[0].strip()
    model_dir = _HF_CACHE / f"models--Systran--faster-whisper-{model_name}"
    if not model_dir.exists():
        return f"找不到模型目录：{model_dir}"
    shutil.rmtree(model_dir)
    # 同时清除 lru_cache，避免下次还用旧的内存对象
    from core.transcribe import _load_model
    _load_model.cache_clear()
    return (
        f"✅ 已删除模型 {model_name}（{model_dir}）\n\n"
        "⚠️ 下次选用此模型时需要重新下载（约需几分钟，取决于网速）。"
    )


def refresh_model_list() -> dict:
    return gr.update(choices=_list_cached_models(), value=None)


# ==================== Gradio UI ====================

with gr.Blocks(title="Audio → SRT (本地)") as demo:
    gr.Markdown(
        "# 本地音频转 SRT 字幕\n"
        "拖入音频文件，选模型，点开始转录。模型完全在本机运行，不调用任何外部 API。"
    )

    with gr.Row():
        # 左侧：输入区
        with gr.Column(scale=1):
            audio_in = gr.Audio(label="音频文件", type="filepath", sources=["upload"])

            model_size = gr.Dropdown(
                choices=["large-v3", "medium", "small", "base"],
                value="medium",
                label="模型规格（越大越准，越慢）",
            )
            lang = gr.Dropdown(
                choices=[c[0] for c in LANG_CHOICES],
                value="中文",
                label="语言",
            )

            enable_diarization = gr.Checkbox(
                label="启用说话人分离",
                value=False,
                info="模型自动下载到本地，无需注册任何账号",
            )
            num_speakers = gr.Number(
                label="说话人数量（0 = 自动估计）",
                value=0,
                precision=0,
                minimum=0,
                maximum=10,
            )

            btn = gr.Button("开始转录", variant="primary")

        # 右侧：输出区
        with gr.Column(scale=2):
            srt_box = gr.Textbox(label="SRT 内容（带说话人）", lines=12, show_copy_button=True)
            diarized_box = gr.Textbox(label="对话稿（按说话人聚合）", lines=6, show_copy_button=True)
            txt_box = gr.Textbox(label="纯文本（无时间戳）", lines=6, show_copy_button=True)
            files_out = gr.File(label="下载文件（SRT + TXT）", file_count="multiple")

    btn.click(
        run,
        inputs=[audio_in, model_size, lang, enable_diarization, num_speakers],
        outputs=[srt_box, diarized_box, txt_box, files_out],
    )

    gr.Markdown("---")
    gr.Markdown("### 🗑️ 删除已下载的模型（节省磁盘空间）")
    with gr.Row():
        model_list = gr.Dropdown(
            choices=_list_cached_models(),
            label="选择要删除的模型",
            value=None,
            scale=3,
        )
        refresh_btn = gr.Button("🔄 刷新列表", scale=1)
        delete_btn = gr.Button("删除所选模型", variant="stop", scale=1)
    delete_result = gr.Textbox(label="操作结果", lines=3, interactive=False)

    refresh_btn.click(refresh_model_list, outputs=model_list)
    delete_btn.click(delete_model, inputs=model_list, outputs=delete_result)


if __name__ == "__main__":
    # 启动前清理可能存在的端口残留（前一次崩溃留下的僵尸 gradio 服务）
    import socket as _sock
    def _port_busy(port: int) -> bool:
        with _sock.socket(_sock.AF_INET, _sock.SOCK_STREAM) as s:
            s.settimeout(0.5)
            return s.connect_ex(("127.0.0.1", port)) == 0

    target_port = 7860
    while _port_busy(target_port):
        print(f"[警告] 端口 {target_port} 被占用，换下一个…")
        target_port += 1
        if target_port > 7900:
            raise SystemExit("找不到可用端口，请重启电脑或手动结束占用进程。")

    # show_api=False 绕过 gradio_client 4.x 的 schema 解析 bug（"argument of type 'bool' is not iterable"）
    try:
        demo.launch(server_port=target_port, inbrowser=True, show_api=False)
    except Exception as e:
        # 任何启动失败（localhost 自检失败 / httpx 异常 / 未知错误）都退到 share 模式
        msg = f"{type(e).__name__}: {e}"
        print(f"[启动失败 → 切换到 share 模式] {msg}")
        demo.launch(server_name="0.0.0.0", server_port=target_port, share=True, inbrowser=False, show_api=False)
