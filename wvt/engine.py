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


def intel_gpu_name() -> str | None:
    """Nombre de la GPU Intel si OpenVINO la ve (Iris Xe, Arc...), si no None."""
    try:
        import openvino as ov

        core = ov.Core()
        if "GPU" in core.available_devices:
            name = core.get_property("GPU", "FULL_DEVICE_NAME")
            if "intel" in name.lower():
                return name
    except Exception:
        pass
    return None


def detect_device() -> str:
    """'cuda' (NVIDIA), 'intel' (GPU Intel con OpenVINO) o 'cpu'."""
    if C.MOTOR == "cpu":
        return "cpu"
    _add_cuda_dll_dirs()
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda"
    except Exception:
        pass
    if (C.OV_WHISPER_DIR / "openvino_encoder_model.xml").exists() and intel_gpu_name():
        return "intel"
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


PROMPT = "Transcripción en español, con puntuación y tildes correctas."
_PROMPT_RE = None
_PROMPT_WORDS = ["transcripción", "en", "español", "con", "puntuación", "y", "tildes", "correctas"]


def _norm(w: str) -> str:
    import re

    return re.sub(r"[^\wáéíóúñü]", "", w.lower())


def _strip_prompt_echo(text: str) -> str:
    """Quita el prompt cuando el modelo lo repite como si fuera habla (al menos sus 3 primeras palabras)."""
    import re

    global _PROMPT_RE
    if _PROMPT_RE is None:
        tail = "".join(rf"(?:[\s,]+{w}" for w in _PROMPT_WORDS[3:]) + ")?" * len(_PROMPT_WORDS[3:])
        _PROMPT_RE = re.compile(rf"transcripci[oó]n\s+en\s+espa[nñ]ol{tail}[\s.,]*", re.IGNORECASE)
    return _PROMPT_RE.sub("", text)


def _drop_prompt_words(ws: list) -> list:
    """Igual que _strip_prompt_echo, pero sobre la lista de palabras con tiempos."""
    out, i = [], 0
    norm = [_norm(w.word) for w in ws]
    while i < len(ws):
        if norm[i : i + 3] == _PROMPT_WORDS[:3]:
            j = i + 3
            while j < len(ws) and j - i < len(_PROMPT_WORDS) and norm[j] == _PROMPT_WORDS[j - i]:
                j += 1
            i = j
            continue
        out.append(ws[i])
        i += 1
    return out


def _lower_words(text: str) -> set[str]:
    import re

    return set(re.findall(r"(?<!\w)[a-záéíóúñü]+(?!\w)", text))


def _fix_boundary_case(prev: str, text: str, known: set[str] | None = None) -> str:
    """Al cortar el audio en ventanas, Whisper empieza cada una con mayúscula aunque siga la frase
    anterior («para el cliente, Realmente...»). Si lo anterior no terminó en punto, se pasa a
    minúscula la primera palabra si es común: Mayúscula + minúsculas (no siglas) y, si se da
    `known`, solo si esa palabra aparece en minúscula en otra parte del texto (así «Luis» queda)."""
    import re

    if not prev.strip() or prev.rstrip()[-1] in ".?!…:»\"":
        return text
    m = re.match(r"(\s*[¿¡]?)([A-ZÁÉÍÓÚÑÜ])([a-záéíóúñü]+\b)", text)
    if not m or (known is not None and (m.group(2).lower() + m.group(3)) not in known):
        return text
    return m.group(1) + m.group(2).lower() + m.group(3) + text[m.end():]


class OVWhisper:
    """Whisper en la GPU Intel con OpenVINO GenAI (búsqueda simple: la GPU no admite beam).

    El audio se corta por silencios (VAD de faster-whisper) en ventanas de hasta ~29 s, sin
    quitar las pausas internas, y cada ventana se transcribe con sus tiempos desplazados.
    Usa el mismo prompt en español; si el modelo lo repite como texto, se quita."""

    MAX_WIN_S = 29.0

    def __init__(self):
        import openvino_genai as g

        C.OV_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        self.pipe = g.WhisperPipeline(
            str(C.OV_WHISPER_DIR), "GPU", CACHE_DIR=str(C.OV_CACHE_DIR), word_timestamps=True
        )
        self.label = "OpenVINO whisper-large-v3-turbo (int8, GPU Intel)"

    def _windows(self, audio: np.ndarray) -> list[tuple[int, int]]:
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        speech = get_speech_timestamps(
            audio, VadOptions(min_silence_duration_ms=500, max_speech_duration_s=self.MAX_WIN_S)
        )
        lim = int(self.MAX_WIN_S * SAMPLE_RATE)
        pad = int(0.2 * SAMPLE_RATE)
        wins: list[list[int]] = []
        for s in speech:
            a, b = max(0, s["start"] - pad), min(len(audio), s["end"] + pad)
            if wins and b - wins[-1][0] <= lim:
                wins[-1][1] = b
            else:
                wins.append([a, b])
        return [(a, b) for a, b in wins]

    def transcribe(self, audio: np.ndarray, words: bool, progress: Progress, beam: int = 1):
        cfg = self.pipe.get_generation_config()
        cfg.language = f"<|{C.LANGUAGE}|>"
        cfg.task = "transcribe"
        cfg.return_timestamps = True
        cfg.num_beams = 1
        cfg.word_timestamps = words
        cfg.initial_prompt = PROMPT
        wins = self._windows(audio)
        total = sum(b - a for a, b in wins) or 1
        done = 0
        segs: list[tuple[float, float, str]] = []
        wlist: list[Word] = []
        seg_starts: list[int] = []   # índices donde empieza una ventana (para las mayúsculas)
        word_starts: list[int] = []
        for a, b in wins:
            off = a / SAMPLE_RATE
            r = self.pipe.generate(audio[a:b], cfg)
            first = True
            for ch in r.chunks or []:
                t = _strip_prompt_echo(ch.text)
                if t.strip():
                    if first and segs:  # inicio de ventana: puede ser la mitad de una frase
                        seg_starts.append(len(segs))
                    first = False
                    segs.append((off + ch.start_ts, off + max(ch.end_ts, ch.start_ts), t))
            if words:
                ws = [w for w in (r.words or [])]
                for i, w in enumerate(_drop_prompt_words(ws)):
                    txt = w.word if w.word.startswith(" ") else " " + w.word
                    if i == 0 and wlist:
                        word_starts.append(len(wlist))
                    wlist.append(Word(off + w.start_ts, off + w.end_ts, txt))
            done += b - a
            progress(min(done / total, 1.0))
        known = _lower_words(" ".join(t for _, _, t in segs))
        for i in seg_starts:
            s0, e0, t = segs[i]
            segs[i] = (s0, e0, _fix_boundary_case(segs[i - 1][2], t, known))
        for i in word_starts:
            wlist[i].text = _fix_boundary_case(wlist[i - 1].text, wlist[i].text, known)
        return segs, wlist


def _ov_embedding(resnet, frames: int):
    """Compila en la GPU Intel (FP16) la red de huella de voz de pyannote (WeSpeaker ResNet34).
    Es el 95 % del tiempo de identificar hablantes y en la Iris Xe va ~4x más rápido."""
    import openvino as ov
    import torch

    xml = C.OV_CACHE_DIR / "wespeaker_resnet34_v2.xml"
    C.OV_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if not xml.exists():

        class Wrap(torch.nn.Module):
            def __init__(self, r):
                super().__init__()
                self.r = r

            def forward(self, f, w):
                return self.r(f, weights=w)[1]

        fb = torch.randn(2, frames, 80)
        # pesos con otra resolución que fbank (como los da pyannote): así se traza la interpolación
        wt = torch.ones(2, max(1, frames // 2 + 90))
        with torch.no_grad():
            m = ov.convert_model(
                Wrap(resnet).eval(), example_input=(fb, wt),
                input=[ov.PartialShape([-1, -1, 80]), ov.PartialShape([-1, -1])],
            )
        ov.save_model(m, str(xml), compress_to_fp16=False)
    core = ov.Core()
    core.set_property({"CACHE_DIR": str(C.OV_CACHE_DIR)})
    compiled = core.compile_model(str(xml), "GPU", {"INFERENCE_PRECISION_HINT": "f16"})

    class OVResNet:
        """Sustituye a resnet(fbank, weights=...) del modelo de pyannote."""

        def __call__(self, fbank, weights=None):
            if weights is None:
                weights = torch.ones(fbank.shape[:2])
            out = compiled([fbank.detach().cpu().numpy(), weights.detach().cpu().float().numpy()])[0]
            return None, torch.from_numpy(out)

        def __getattr__(self, name):  # embed_dim, num_frames, receptive_field...
            return getattr(resnet, name)

    return OVResNet()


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
        if device in ("cpu", "intel"):
            torch.set_num_threads(C.CPU_THREADS)
        import warnings

        warnings.filterwarnings("ignore", message=".*degrees of freedom.*")
        self.pipeline = Pipeline.from_pretrained(str(C.PYANNOTE_DIR))
        seg = self.pipeline._segmentation  # las incrustaciones (95 % del tiempo) escalan con 1/paso
        seg.step = C.DIAR_STEP * seg.duration
        self.on_gpu = False
        if device == "cuda" and torch.cuda.is_available():
            self.pipeline.to(torch.device("cuda"))
            self.on_gpu = True
        elif device == "intel":
            try:
                model = self.pipeline._embedding.model_
                frames = model.compute_fbank(torch.zeros(1, 1, int(seg.duration * SAMPLE_RATE))).shape[1]
                ovr = _ov_embedding(model.resnet, frames)
                del model.resnet  # nn.Module no acepta un objeto que no es Module como submódulo
                model.resnet = ovr
                self.on_gpu = True
            except Exception as e:  # si falla, pyannote sigue en la CPU
                print(f"  (huella de voz en CPU: {e})", flush=True)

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
