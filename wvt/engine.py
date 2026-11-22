"""Carga y ejecución de los modelos: Whisper (faster-whisper) y pyannote."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable

import numpy as np

from . import config as C
from .text import Turn, Word

SAMPLE_RATE = 16000
Progress = Callable[[float], None]  # recibe 0..1


def _add_cuda_dll_dirs() -> None:
    """Hace visibles las DLL de CUDA instaladas por pip (nvidia-cublas/cudnn, torch)."""
    if os.name != "nt":
        return
    site = Path(sys.prefix) / "Lib" / "site-packages"
    for sub in ("nvidia/cublas/bin", "nvidia/cudnn/bin", "torch/lib"):
        d = site / sub
        if d.is_dir():
            os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")
            try:
                os.add_dll_directory(str(d))
            except OSError:
                pass


def detect_device() -> str:
    _add_cuda_dll_dirs()
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda"
    except Exception:
        pass
    return "cpu"


def load_audio(path: Path) -> np.ndarray:
    """Decodifica cualquier audio/video a mono 16 kHz float32 (PyAV, sin FFmpeg externo)."""
    from faster_whisper import decode_audio

    return decode_audio(str(path), sampling_rate=SAMPLE_RATE)


# ---------------------------------------------------------------- Whisper

class Whisper:
    def __init__(self, device: str, threads: int = C.CPU_THREADS, batch: int | None = None):
        from faster_whisper import BatchedInferencePipeline, WhisperModel

        if not (C.WHISPER_DIR / "model.bin").exists():
            raise FileNotFoundError(
                f"Falta el modelo Whisper en {C.WHISPER_DIR}. Ejecuta instalar.ps1."
            )
        self.device = device
        if device == "cuda":
            self.model = WhisperModel(str(C.WHISPER_DIR), device="cuda", compute_type="float16")
            self.batch = batch or C.GPU_BATCH
            self.label = f"{C.WHISPER_LABEL} (GPU float16)"
        else:
            threads = max(1, threads)
            self.batch = max(1, min(batch or C.CPU_BATCH, C.MAX_THREADS_X_BATCH // threads))
            self.model = WhisperModel(
                str(C.WHISPER_DIR), device="cpu", compute_type="int8", cpu_threads=threads
            )
            self.label = f"{C.WHISPER_LABEL} (int8)"
        self.pipe = BatchedInferencePipeline(model=self.model) if self.batch > 1 else None

    def transcribe(self, audio: np.ndarray, words: bool, progress: Progress, beam: int = C.BEAM_SIZE):
        """Devuelve (segmentos [(ini, fin, texto)], palabras [Word])."""
        opts = dict(
            language=C.LANGUAGE,
            beam_size=beam,
            vad_filter=True,
            condition_on_previous_text=False,
            word_timestamps=words,
            initial_prompt="Transcripción en español, con puntuación y tildes correctas.",
        )
        if self.pipe:
            it, info = self.pipe.transcribe(audio, batch_size=self.batch, **opts)
        else:
            it, info = self.model.transcribe(
                audio, vad_parameters=dict(min_silence_duration_ms=500), **opts
            )
        duration = max(info.duration, 0.001)
        segs: list[tuple[float, float, str]] = []
        wlist: list[Word] = []
        for s in it:
            segs.append((s.start, s.end, s.text))
            if words:
                if s.words:
                    wlist.extend(Word(w.start, w.end, w.word) for w in s.words)
                else:  # segmento sin tiempos por palabra: se trata como una sola "palabra"
                    wlist.append(Word(s.start, s.end, " " + s.text.strip()))
            progress(min(s.end / duration, 1.0))
        return segs, wlist


# ---------------------------------------------------------------- pyannote

class Diarizer:
    def __init__(self, device: str):
        if not (C.PYANNOTE_DIR / "config.yaml").exists():
            raise FileNotFoundError(
                f"Falta el modelo de hablantes en {C.PYANNOTE_DIR}. "
                "Ejecuta: .venv\\Scripts\\python.exe tools\\descargar_modelos.py"
            )
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
        import torch
        from pyannote.audio import Pipeline

        self.torch = torch
        if device == "cpu":
            torch.set_num_threads(C.CPU_THREADS)
        import warnings

        warnings.filterwarnings("ignore", message=".*degrees of freedom.*")
        self.pipeline = Pipeline.from_pretrained(str(C.PYANNOTE_DIR))
        seg = self.pipeline._segmentation  # las incrustaciones (95 % del tiempo) escalan con 1/paso
        seg.step = C.DIAR_STEP * seg.duration
        if device == "cuda" and torch.cuda.is_available():
            self.pipeline.to(torch.device("cuda"))

    def __call__(self, audio: np.ndarray, progress: Progress) -> list[Turn]:
        # Se entrega la forma de onda en memoria: evita TorchCodec/FFmpeg en Windows.
        wav = {"waveform": self.torch.from_numpy(audio).unsqueeze(0), "sample_rate": SAMPLE_RATE}
        steps = {"segmentation": 0.0, "speaker_counting": 0.04, "embeddings": 0.05, "discrete_diarization": 0.98}

        def hook(step_name, step_artifact, file=None, total=None, completed=None):
            base = steps.get(step_name)
            if base is None:
                return
            nxt = min([v for v in steps.values() if v > base], default=1.0)
            frac = (completed / total) if total and completed is not None else 0.0
            progress(base + (nxt - base) * frac)

        with self.torch.inference_mode():
            result = self.pipeline(wav, hook=hook)
        progress(1.0)
        annot = getattr(result, "exclusive_speaker_diarization", None)
        if annot is None:
            annot = getattr(result, "speaker_diarization", result)
        return [Turn(seg.start, seg.end, str(spk)) for seg, _, spk in annot.itertracks(yield_label=True)]
