from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

from .core import format_frame_timestamp, format_timestamp


CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class CancelledError(RuntimeError):
    pass


@dataclass(frozen=True)
class MediaInfo:
    duration: float
    has_audio: bool
    has_video: bool


@dataclass(frozen=True)
class FrameCapture:
    filename: str
    timestamp: float


def require_executable(name: str) -> str:
    executable = shutil.which(name)
    if not executable and getattr(sys, "frozen", False):
        executable_dir = Path(sys.executable).resolve().parent
        for directory in (executable_dir, executable_dir / "_internal"):
            candidate = directory / f"{name}.exe"
            if candidate.is_file():
                executable = str(candidate)
                break
    if not executable:
        raise RuntimeError(f"No se encontró {name}. Verifica que la carpeta portable conserve {name}.exe.")
    return executable


def run_checked(command: list[str], cancel_event: threading.Event | None = None) -> str:
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=CREATE_NO_WINDOW,
    )
    while True:
        try:
            stdout, stderr = process.communicate(timeout=0.25)
            break
        except subprocess.TimeoutExpired:
            if cancel_event and cancel_event.is_set():
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                raise CancelledError("Proceso cancelado por el usuario.")
    if process.returncode != 0:
        detail = (stderr or stdout).strip()
        raise RuntimeError(detail[-4000:] or f"El comando terminó con código {process.returncode}.")
    return stdout


def probe_media(path: Path, cancel_event: threading.Event | None = None) -> MediaInfo:
    ffprobe = require_executable("ffprobe")
    output = run_checked(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,duration",
            "-of",
            "json",
            str(path),
        ],
        cancel_event,
    )
    data = json.loads(output)
    streams = data.get("streams", [])
    has_audio = any(item.get("codec_type") == "audio" for item in streams)
    has_video = any(item.get("codec_type") == "video" for item in streams)
    durations: list[float] = []
    for value in [data.get("format", {}).get("duration"), *(item.get("duration") for item in streams)]:
        try:
            durations.append(float(value))
        except (TypeError, ValueError):
            pass
    duration = max(durations, default=0.0)
    if not has_audio:
        raise RuntimeError("El archivo no contiene una pista de audio válida.")
    if duration <= 0:
        raise RuntimeError("No se pudo determinar una duración válida para el archivo.")
    return MediaInfo(duration=duration, has_audio=has_audio, has_video=has_video)


# Alias conservados para integraciones que usaban los nombres anteriores.
VideoInfo = MediaInfo
probe_video = probe_media


def extract_audio(media: Path, destination: Path, cancel_event: threading.Event | None = None) -> None:
    ffmpeg = require_executable("ffmpeg")
    destination.parent.mkdir(parents=True, exist_ok=True)
    run_checked(
        [
            ffmpeg,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(media),
            "-map",
            "0:a:0",
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(destination),
        ],
        cancel_event,
    )


def extract_frames(
    video: Path,
    destination: Path,
    interval: float,
    duration: float,
    cancel_event: threading.Event | None = None,
) -> list[FrameCapture]:
    ffmpeg = require_executable("ffmpeg")
    destination.mkdir(parents=True, exist_ok=True)
    raw_pattern = destination / "raw_%06d.jpg"
    run_checked(
        [
            ffmpeg,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(video),
            "-vf",
            f"fps=fps=1/{interval:.6f}:start_time=0:round=down:eof_action=pass",
            "-fps_mode",
            "vfr",
            "-q:v",
            "2",
            str(raw_pattern),
        ],
        cancel_event,
    )
    frames = sorted(destination.glob("raw_*.jpg"))
    captures: list[FrameCapture] = []
    for index, frame in enumerate(frames):
        timestamp = min(index * interval, duration)
        renamed = destination / f"frame_{index + 1:06d}__{format_frame_timestamp(timestamp)}.jpg"
        frame.replace(renamed)
        captures.append(FrameCapture(filename=renamed.name, timestamp=timestamp))
    return captures
