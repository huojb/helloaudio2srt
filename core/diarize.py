"""说话人分离模块 — 使用 SpeechBrain ECAPA-TDNN，零 token，完全本地。"""

import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Optional

import numpy as np
import torch
import torchaudio
from speechbrain.inference.speaker import EncoderClassifier
from speechbrain.inference.VAD import VAD
from sklearn.cluster import AgglomerativeClustering


@dataclass
class SpeakerSegment:
    start: float
    end: float
    speaker: str


def _get_device() -> torch.device:
    """优先 MPS (Apple Silicon)，其次 CUDA，最后 CPU。"""
    if torch.backends.mps.is_available():
        return torch.device("mps")
    if torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


class Diarizer:
    """
    轻量级说话人分离器。

    流程：
    1. VAD 检测语音活动区间
    2. 对每个语音片段提取 speaker embedding
    3. 用层次聚类自动分簇（簇数=说话人数）
    4. 输出带 speaker 标签的时间片段

    模型来源：SpeechBrain（开源，无需 HF token）
    """

    def __init__(self):
        self._device = _get_device()
        self._encoder: Optional[EncoderClassifier] = None
        self._vad: Optional[VAD] = None

    def _load_encoder(self) -> EncoderClassifier:
        if self._encoder is not None:
            return self._encoder
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            # ECAPA-TDNN 说话人编码器，从 HuggingFace 自动下载（公开模型，无需 token）
            self._encoder = EncoderClassifier.from_hparams(
                source="speechbrain/ecapa-voxceleb",
                savedir=str(Path.home() / ".cache" / "speechbrain" / "ecapa-voxceleb"),
                run_opts={"device": str(self._device)},
            )
        return self._encoder

    def _load_vad(self) -> VAD:
        if self._vad is not None:
            return self._vad
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            # VAD 模型，公开模型，无需 token
            self._vad = VAD.from_hparams(
                source="speechbrain/vad-crdnn-libriparty",
                savedir=str(Path.home() / ".cache" / "speechbrain" / "vad-crdnn-libriparty"),
                run_opts={"device": str(self._device)},
            )
        return self._vad

    def diarize(
        self,
        audio_path: str,
        num_speakers: Optional[int] = None,
    ) -> list[SpeakerSegment]:
        """
        对音频进行说话人分离。

        Parameters
        ----------
        audio_path: str
            音频文件路径。
        num_speakers: Optional[int]
            指定说话人数量。不指定则自动估计（自动估计可能不准，建议已知时传入）。

        Returns
        -------
        list[SpeakerSegment]
            按时间排序的说话人片段列表。
        """
        # ---- 1. 加载音频 ----
        waveform, sample_rate = torchaudio.load(audio_path)
        # 转为单声道
        if waveform.shape[0] > 1:
            waveform = waveform.mean(dim=0, keepdim=True)

        # 重采样到 16kHz（SpeechBrain 模型要求）
        if sample_rate != 16000:
            resampler = torchaudio.transforms.Resample(sample_rate, 16000)
            waveform = resampler(waveform)
            sample_rate = 16000

        # 移到目标设备
        waveform = waveform.to(self._device)

        # ---- 2. VAD 检测语音段 ----
        vad = self._load_vad()
        # VAD 需要 numpy 数组
        boundaries = vad.get_speech_segments(
            audio_path,
            apply_energy_VAD=False,
            double_check=False,
        )

        # boundaries 是 tensor，形状 [N, 2]，单位秒
        if isinstance(boundaries, torch.Tensor):
            boundaries = boundaries.cpu().numpy()
        if boundaries.ndim == 1:
            boundaries = boundaries.reshape(-1, 2)

        # 合并过近的片段（<0.3s 间隔）
        boundaries = self._merge_boundaries(boundaries, gap_threshold=0.3)

        if len(boundaries) == 0:
            return []

        # ---- 3. 提取每个语音段的 speaker embedding ----
        encoder = self._load_encoder()
        embeddings = []
        valid_bounds = []

        for start, end in boundaries:
            start_s = int(start * sample_rate)
            end_s = int(end * sample_rate)
            if end_s <= start_s:
                continue
            segment = waveform[:, start_s:end_s]
            # 太短则跳过
            if segment.shape[-1] < sample_rate * 0.5:
                continue

            with torch.no_grad():
                emb = encoder.encode_batch(segment)
            embeddings.append(emb.squeeze().cpu().numpy())
            valid_bounds.append((float(start), float(end)))

        if len(embeddings) == 0:
            return []

        embeddings = np.stack(embeddings)

        # ---- 4. 聚类分簇 ----
        n_speakers = self._estimate_num_speakers(embeddings, num_speakers)
        labels = self._cluster(embeddings, n_speakers)

        # ---- 5. 组装结果 ----
        segs = []
        for (start, end), label in zip(valid_bounds, labels):
            segs.append(SpeakerSegment(start=start, end=end, speaker=f"SPEAKER_{label:02d}"))

        return segs

    @staticmethod
    def _merge_boundaries(boundaries: np.ndarray, gap_threshold: float = 0.3) -> np.ndarray:
        """合并间隔小于阈值的相邻 VAD 边界。"""
        if len(boundaries) == 0:
            return boundaries
        merged = [boundaries[0].tolist()]
        for b in boundaries[1:]:
            if b[0] - merged[-1][1] < gap_threshold:
                merged[-1][1] = max(merged[-1][1], b[1])
            else:
                merged.append(b.tolist())
        return np.array(merged)

    @staticmethod
    def _estimate_num_speakers(embeddings: np.ndarray, num_speakers: Optional[int]) -> int:
        """确定说话人数量。"""
        if num_speakers is not None:
            return min(num_speakers, len(embeddings))

        # 自动估计：用轮廓系数选最佳簇数（2~min(8, N-1)）
        from sklearn.metrics import silhouette_score

        n_samples = len(embeddings)
        if n_samples <= 2:
            return 1
        max_k = min(8, n_samples - 1)
        if max_k < 2:
            return 1

        best_k = 2
        best_score = -1
        for k in range(2, max_k + 1):
            labels = AgglomerativeClustering(n_clusters=k, metric="cosine", linkage="average").fit_predict(embeddings)
            if len(set(labels)) < 2:
                continue
            try:
                score = silhouette_score(embeddings, labels, metric="cosine")
            except Exception:
                continue
            if score > best_score:
                best_score = score
                best_k = k
        return best_k

    @staticmethod
    def _cluster(embeddings: np.ndarray, n_speakers: int) -> np.ndarray:
        """对 embeddings 进行层次聚类。"""
        if n_speakers >= len(embeddings):
            return np.arange(len(embeddings))
        clustering = AgglomerativeClustering(
            n_clusters=n_speakers,
            metric="cosine",
            linkage="average",
        )
        return clustering.fit_predict(embeddings)


def merge_diarization(
    whisper_segments: Iterator,
    speaker_segments: list[SpeakerSegment],
) -> list[dict]:
    """
    将 Whisper 转录片段与说话人分离结果合并。

    对每个 whisper segment，按时间重叠长度投票决定归属说话人。
    """
    from .transcribe import Segment

    merged = []
    for w_seg in whisper_segments:
        if isinstance(w_seg, Segment):
            w_start, w_end, text = w_seg.start, w_seg.end, w_seg.text
        else:
            w_start, w_end, text = w_seg["start"], w_seg["end"], w_seg["text"]

        best_speaker = "UNKNOWN"
        best_overlap = 0.0

        for s_seg in speaker_segments:
            overlap_start = max(w_start, s_seg.start)
            overlap_end = min(w_end, s_seg.end)
            overlap = max(0.0, overlap_end - overlap_start)

            if overlap > best_overlap:
                best_overlap = overlap
                best_speaker = s_seg.speaker

        merged.append({
            "start": w_start,
            "end": w_end,
            "text": text,
            "speaker": best_speaker,
        })
    return merged
