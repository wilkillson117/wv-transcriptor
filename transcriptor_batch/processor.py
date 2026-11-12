from __future__ import annotations

import gc
import os
import shutil
import sys
import tempfile
import threading
import warnings
import wave
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .core import AppConfig, DiarizationTurn, MEDIA_EXTENSIONS, TranscriptWord, VIDEO_EXTENSIONS, assign_speakers_and_group, format_timestamp, safe_name
from .media import CancelledError, FrameCapture, extract_audio, extract_frames, probe_media, require_executable

EventCallback = Callable[[dict[str, Any]], None]
_DLL_HANDLES: list[Any] = []
_DLL_PATHS: set[str] = set()


def application_root() -> Path:
    if getattr(sys, "frozen", False):
        executable_dir = Path(sys.executable).resolve().parent
        # PyInstaller 6 uses an _internal directory for onedir resources.
        # Keep compatibility with older distributions that placed resources
        # beside the executable.
        internal_dir = executable_dir / "_internal"
        if (internal_dir / "models").is_dir():
            return internal_dir
        return executable_dir
    return Path(__file__).resolve().parent.parent


def models_root() -> Path:
    return application_root() / "models"


def configure_cuda_dll_paths() -> None:
    if os.name != "nt":
        return
    candidates = [
        Path(sys.prefix) / "Lib" / "site-packages" / "torch" / "lib",
        Path(sys.prefix) / "Lib" / "site-packages" / "nvidia" / "cublas" / "bin",
        Path(sys.prefix) / "Lib" / "site-packages" / "nvidia" / "cudnn" / "bin",
    ]
    valid = [path for path in candidates if path.is_dir()]
    if valid:
        os.environ["PATH"] = os.pathsep.join([*(str(path) for path in valid), os.environ.get("PATH", "")])
    for path in valid:
        key = str(path.resolve()).casefold()
        if key not in _DLL_PATHS:
            try:
                _DLL_HANDLES.append(os.add_dll_directory(str(path)))
                _DLL_PATHS.add(key)
            except (AttributeError, OSError):
                pass


def load_pcm_waveform(audio: Path) -> dict[str, Any]:
    """Load the normalized PCM file without TorchCodec."""
    import torch
    with wave.open(str(audio), "rb") as wav_file:
        if (wav_file.getnchannels(), wav_file.getframerate(), wav_file.getsampwidth()) != (1, 16000, 2):
            raise RuntimeError("El audio temporal no tiene el formato PCM mono de 16 kHz esperado.")
        raw = wav_file.readframes(wav_file.getnframes())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        waveform = torch.frombuffer(raw, dtype=torch.int16).to(dtype=torch.float32)
    del raw
    waveform.div_(32768.0)
    return {"waveform": waveform.unsqueeze(0), "sample_rate": 16000}


@dataclass
class RunSummary:
    total: int = 0
    completed: int = 0
    skipped: int = 0
    failed: int = 0
    cancelled: bool = False


class ModelBundle:
    def __init__(self, requested_device: str, requested_model: str, emit: EventCallback, diarize: bool = True):
        self.enable_diarization = diarize
        self.requested_device = requested_device
        self.requested_model = requested_model
        self.emit = emit
        self.device = "cpu"
        self.model_name = "small"
        self.compute_type = "int8"
        self.whisper: Any = None
        self.diarizer: Any = None

    def _cuda_available(self) -> bool:
        configure_cuda_dll_paths()
        try:
            import ctranslate2
            import torch
            return bool(torch.cuda.is_available() and ctranslate2.get_cuda_device_count() > 0)
        except Exception as exc:
            self.emit({"type": "log", "message": f"CUDA no disponible: {exc}"})
            return False

    def _local_model_paths(self) -> tuple[Path, Path]:
        root = models_root()
        whisper = root / "whisper" / self.model_name
        pyannote_config = root / "pyannote" / "config.yaml"
        required = (whisper, pyannote_config) if self.enable_diarization else (whisper,)
        missing = [str(path.relative_to(application_root())) for path in required if not path.exists()]
        if missing:
            raise RuntimeError("Faltan modelos locales: " + ", ".join(missing) + ". Restaura la carpeta models; la app no descarga modelos ni solicita token.")
        return whisper, pyannote_config

    def load(self) -> None:
        cuda_available = self._cuda_available()
        if self.requested_device == "cuda" and not cuda_available:
            raise RuntimeError("Se solicitó CUDA, pero esta versión portable o el equipo no pueden usarla.")
        self.device = "cuda" if self.requested_device == "cuda" or (self.requested_device == "auto" and cuda_available) else "cpu"
        if self.requested_model == "auto":
            preferred = "turbo" if self.device == "cuda" else "small"
            fallback = "small" if preferred == "turbo" else "turbo"
            self.model_name = preferred if (models_root() / "whisper" / preferred).is_dir() else fallback
        else:
            self.model_name = self.requested_model
        # INT8 is substantially lighter on CPU. On CUDA, int8_float16 keeps
        # most of the FP16 accuracy while reducing VRAM on smaller GPUs.
        self.compute_type = "float16" if self.device == "cuda" else "int8"
        whisper_path, pyannote_config = self._local_model_paths()
        self.emit({"type": "log", "message": f"Motor local: {self.device.upper()}, Whisper {self.model_name}, {self.compute_type}."})
        self.emit({"type": "stage", "message": "Cargando modelos locales...", "progress": 1})
        os.environ.update({"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1"})
        configure_cuda_dll_paths()
        from faster_whisper import WhisperModel
        cpu_threads = max(1, min(8, os.cpu_count() or 1))
        self.whisper = WhisperModel(
            str(whisper_path), device=self.device, compute_type=self.compute_type,
            cpu_threads=cpu_threads if self.device == "cpu" else 0,
            num_workers=1,
        )
        if self.enable_diarization:
            import torch
            from pyannote.audio import Pipeline
            self.diarizer = Pipeline.from_pretrained(str(pyannote_config))
            if self.diarizer is None:
                raise RuntimeError("No se pudo abrir el modelo local de Pyannote.")
            if self.device == "cuda":
                self.diarizer.to(torch.device("cuda"))

    def diarize(self, audio: Path) -> list[DiarizationTurn]:
        in_memory_audio = load_pcm_waveform(audio)
        try:
            result = self.diarizer(in_memory_audio)
        finally:
            del in_memory_audio
            gc.collect()
        annotation = getattr(result, "exclusive_speaker_diarization", None) or getattr(result, "speaker_diarization", None) or result
        return [DiarizationTurn(float(segment.start), float(segment.end), str(label)) for segment, _, label in annotation.itertracks(yield_label=True)]

    def transcribe(self, audio: Path, language: str, duration: float, progress: Callable[[float], None], cancel_event: threading.Event) -> tuple[list[TranscriptWord], str]:
        segments, info = self.whisper.transcribe(
            str(audio), language=None if language == "auto" else language,
            task="transcribe", beam_size=5, word_timestamps=True,
            vad_filter=True, condition_on_previous_text=True,
            vad_parameters={"min_silence_duration_ms": 500},
        )
        words: list[TranscriptWord] = []
        for segment in segments:
            if cancel_event.is_set():
                raise CancelledError("Proceso cancelado por el usuario.")
            for word in segment.words or []:
                words.append(TranscriptWord(float(word.start), float(word.end), str(word.word), float(word.probability) if word.probability is not None else None))
            if not segment.words and str(segment.text).strip():
                words.append(TranscriptWord(float(segment.start), float(segment.end), str(segment.text)))
            progress(min(1.0, float(segment.end) / max(duration, 0.001)))
        return words, str(info.language or language)


class BatchProcessor:
    def __init__(self, config: AppConfig, callback: EventCallback, cancel_event: threading.Event):
        self.config = config
        self.callback = callback
        self.cancel_event = cancel_event
        self.models: ModelBundle | None = None

    def emit(self, event: dict[str, Any]) -> None:
        self.callback(event)

    def log(self, message: str) -> None:
        self.emit({"type": "log", "message": message})

    def run(self) -> RunSummary:
        self.config.validate()
        require_executable("ffmpeg")
        require_executable("ffprobe")
        self.config.output_dir.mkdir(parents=True, exist_ok=True)
        candidates = self.config.source_dir.rglob("*") if self.config.recursive else self.config.source_dir.iterdir()
        media_files = sorted((path for path in candidates if path.is_file() and path.suffix.lower() in MEDIA_EXTENSIONS), key=lambda path: path.relative_to(self.config.source_dir).as_posix().casefold())
        if not media_files:
            raise RuntimeError("No se encontraron videos ni audios compatibles en la carpeta seleccionada.")
        self.models = ModelBundle(self.config.device, self.config.model, self.emit, diarize=self.config.diarize)
        models_loaded = False
        summary = RunSummary(total=len(media_files))
        for index, media in enumerate(media_files, start=1):
            if self.cancel_event.is_set():
                summary.cancelled = True
                break
            self.emit({"type": "overall", "current": index - 1, "total": len(media_files)})
            if not self._destination(media)[2] and not models_loaded:
                self.models.load()
                models_loaded = True
            try:
                outcome = self._process_media(media, index, len(media_files))
                if outcome == "skipped": summary.skipped += 1
                else: summary.completed += 1
            except CancelledError:
                summary.cancelled = True
                self.log("Cancelación solicitada; se detuvo el lote.")
                break
            except Exception as exc:
                summary.failed += 1
                self.log(f"ERROR en {media.name}: {exc}")
        self.emit({"type": "overall", "current": summary.completed + summary.skipped + summary.failed, "total": len(media_files)})
        gc.collect()
        return summary

    def run_file(self, media: Path) -> str:
        """Transcribe exactly one media file into the configured output folder."""
        self.config.validate()
        if not media.is_file() or media.suffix.lower() not in MEDIA_EXTENSIONS:
            raise RuntimeError("El archivo no es un audio o video compatible.")
        require_executable("ffmpeg")
        require_executable("ffprobe")
        self.config.output_dir.mkdir(parents=True, exist_ok=True)
        _, _, skip = self._destination(media)
        if skip:
            self.emit({"type": "file", "name": media.name, "index": 1, "total": 1})
            self.log(f"Omitido (ya existe): {media.name}")
            self.emit({"type": "file_progress", "value": 100})
            return "skipped"
        self.models = ModelBundle(self.config.device, self.config.model, self.emit, diarize=self.config.diarize)
        self.models.load()
        outcome = self._process_media(media, 1, 1)
        gc.collect()
        return outcome

    def _destination(self, media: Path) -> tuple[Path, Path, bool]:
        base = safe_name(media.stem)
        output_dir = self.config.output_dir
        if self.config.recursive:
            output_dir = output_dir / media.relative_to(self.config.source_dir).parent
        text_path = output_dir / f"{base}.txt"
        jsonl_path = output_dir / f"{base}.jsonl" if self.config.write_jsonl else output_dir / "__never_exists__.jsonl"
        frames_path = output_dir / f"{base}_capturas"
        if not text_path.exists() and not jsonl_path.exists() and not frames_path.exists():
            return text_path, frames_path, False
        if self.config.existing_result == "skip":
            return text_path, frames_path, True
        if self.config.existing_result == "replace":
            return text_path, frames_path, False
        if self.config.existing_result == "ask":
            raise RuntimeError("Hay resultados existentes; elige qué hacer antes de iniciar el lote.")
        counter = 2
        while True:
            suffix = f" ({counter})"
            text_path = output_dir / f"{base}{suffix}.txt"
            jsonl_path = output_dir / f"{base}{suffix}.jsonl" if self.config.write_jsonl else output_dir / "__never_exists__.jsonl"
            frames_path = output_dir / f"{base}{suffix}_capturas"
            if not text_path.exists() and not jsonl_path.exists() and not frames_path.exists():
                return text_path, frames_path, False
            counter += 1

    @staticmethod
    def _remove_previous_output(text_path: Path, frames_path: Path) -> None:
        if text_path.exists():
            text_path.unlink()
        jsonl_path = text_path.with_suffix(".jsonl")
        if jsonl_path.exists():
            jsonl_path.unlink()
        if frames_path.exists():
            shutil.rmtree(frames_path)

    def _process_media(self, media: Path, index: int, total: int) -> str:
        text_path, frames_path, skip = self._destination(media)
        self.emit({"type": "file", "name": media.name, "index": index, "total": total})
        if skip:
            self.log(f"Omitido (ya existe): {media.name}")
            self.emit({"type": "file_progress", "value": 100})
            return "skipped"
        self.log(f"Iniciando {media.name} ({index}/{total}).")
        text_path.parent.mkdir(parents=True, exist_ok=True)
        # Keep temporary files on the destination volume for atomic replace.
        with tempfile.TemporaryDirectory(prefix=".transcriptor-wv-", dir=self.config.output_dir) as directory:
            temporary = Path(directory)
            audio_path = temporary / "audio_16khz_mono.wav"
            self.emit({"type": "stage", "message": "Validando archivo...", "progress": 2})
            info = probe_media(media, self.cancel_event)
            is_video = media.suffix.lower() in VIDEO_EXTENSIONS and info.has_video
            frames: list[FrameCapture] = []
            frame_source = temporary / "capturas"
            if is_video and self.config.extract_frames:
                self.emit({"type": "stage", "message": "Extrayendo capturas...", "progress": 8})
                frames = extract_frames(media, frame_source, self.config.frame_interval, info.duration, self.cancel_event)
                self.emit({"type": "frames", "count": len(frames), "applicable": True})
            else:
                self.emit({"type": "frames", "count": 0, "applicable": False})
            self.emit({"type": "stage", "message": "Preparando audio mono a 16 kHz...", "progress": 22})
            extract_audio(media, audio_path, self.cancel_event)
            assert self.models is not None
            turns: list[DiarizationTurn] = []
            if self.config.diarize:
                self.emit({"type": "stage", "message": "Identificando hablantes...", "progress": 32})
                turns = self.models.diarize(audio_path)
            self.emit({"type": "stage", "message": "Transcribiendo...", "progress": 60})
            words, language = self.models.transcribe(audio_path, self.config.language, info.duration, lambda value: self.emit({"type": "file_progress", "value": 60 + round(value * 35)}), self.cancel_event)
            segments, speakers = assign_speakers_and_group(words, turns)
            self.emit({"type": "stage", "message": "Guardando TXT...", "progress": 96})
            temporary_text = temporary / text_path.name
            temporary_jsonl = temporary / f"{text_path.stem}.jsonl"
            self._write_text(temporary_text, media, language, info.duration, segments, diarize=self.config.diarize)
            if self.config.write_jsonl:
                self._write_jsonl(temporary_jsonl, media, language, info.duration, segments)
            # Existing output is replaced only after the complete new result exists.
            if self.config.existing_result == "replace":
                self._remove_previous_output(text_path, frames_path)
            if frames:
                shutil.move(str(frame_source), str(frames_path))
            temporary_text.replace(text_path)
            if self.config.write_jsonl:
                temporary_jsonl.replace(text_path.with_suffix(".jsonl"))
        self.emit({"type": "file_progress", "value": 100})
        detail = f" ({len(speakers)} hablantes)" if self.config.diarize else ""
        self.log(f"Completado: {media.name}{detail}.")
        return "completed"

    @staticmethod
    def _write_text(destination: Path, media: Path, language: str, duration: float, segments: list[Any], diarize: bool = True) -> None:
        title = "TRANSCRIPCIÓN CON DIARIZACIÓN" if diarize else "TRANSCRIPCIÓN DE AUDIO"
        lines = [title, f"Archivo: {media.name}", f"Duración: {format_timestamp(duration)}", f"Idioma: {language}", "", "TRANSCRIPCIÓN", ""]
        if not segments:
            lines.append("No se detectó habla transcribible.")
        for segment in segments:
            speaker = f" {segment.speaker}:" if diarize else ""
            lines.extend([f"[{format_timestamp(segment.start)} --> {format_timestamp(segment.end)}]{speaker}", segment.text, ""])
        destination.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")

    @staticmethod
    def _write_jsonl(destination: Path, media: Path, language: str, duration: float, segments: list[Any]) -> None:
        with destination.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps({"type": "metadata", "file": media.name, "duration_ms": round(duration * 1000), "language": language}, ensure_ascii=False) + "\n")
            for index, segment in enumerate(segments, 1):
                handle.write(json.dumps({"id": f"seg_{index:05d}", "start_ms": round(segment.start * 1000), "end_ms": round(segment.end * 1000), "speaker": segment.speaker, "text": segment.text}, ensure_ascii=False) + "\n")
