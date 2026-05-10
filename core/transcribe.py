from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Callable, Iterator, Optional

from faster_whisper import WhisperModel


@dataclass
class Segment:
    start: float
    end: float
    text: str


def ensure_model_downloaded(
    model_size: str,
    progress: Optional[Callable[[float, str], None]] = None,
) -> str:
    """显式下载（或确认本地已有）faster-whisper 模型。
    返回本地目录路径。可传 progress(frac, desc) 在下载期间持续给上层反馈，
    避免长时间下载让 Gradio 的 SSE 连接超时断开。
    """
    from huggingface_hub import snapshot_download
    from huggingface_hub.utils import tqdm as hf_tqdm

    repo_id = f"Systran/faster-whisper-{model_size}"

    if progress is not None:
        progress(0.02, f"准备下载模型 {model_size}（首次需要几分钟）…")

    class _ProgressTqdm(hf_tqdm):
        def update(self, n=1):
            super().update(n)
            try:
                if progress and self.total:
                    frac = min(0.4, 0.05 + 0.35 * (self.n / self.total))
                    mb_done = self.n / (1024 * 1024)
                    mb_total = self.total / (1024 * 1024)
                    progress(frac, f"下载模型 {model_size}: {mb_done:.0f} / {mb_total:.0f} MB")
            except Exception:
                pass

    local_dir = snapshot_download(repo_id, tqdm_class=_ProgressTqdm)
    return local_dir


@lru_cache(maxsize=2)
def _load_model(model_size: str, compute_type: str = "int8") -> WhisperModel:
    # 先确保模型已经在本地，再传本地路径给 WhisperModel（避免重复探测）
    local_dir = ensure_model_downloaded(model_size)
    return WhisperModel(local_dir, device="cpu", compute_type=compute_type)


def transcribe(
    audio_path: str,
    model_size: str = "large-v3",
    language: str = "zh",
    beam_size: int = 5,
) -> Iterator[Segment]:
    model = _load_model(model_size)
    segments, _info = model.transcribe(
        audio_path,
        language=language,
        beam_size=beam_size,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
    )
    for s in segments:
        yield Segment(start=s.start, end=s.end, text=s.text.strip())
