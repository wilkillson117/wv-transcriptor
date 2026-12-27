"""Configuración central de WV Transcriptor."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "WV Transcriptor"
AUMID = "WVTranscriptor"  # identidad para notificaciones (registrada por instalar.ps1)

ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT / "modelos"
WHISPER_DIR = MODELS_DIR / "large-v3-turbo"  # solo para GPU NVIDIA
PYANNOTE_DIR = MODELS_DIR / "pyannote-community-1"
PYANNOTE_REPO = "pyannote/speaker-diarization-community-1"
ICON_PATH = ROOT / "recursos" / "logo.ico"

# OpenVINO (GPU Intel, o CPU si no hay GPU): Whisper ya convertido.
OV_WHISPER_REPO = "OpenVINO/whisper-large-v3-turbo-int8-ov"
OV_WHISPER_DIR = MODELS_DIR / "ov-large-v3-turbo-int8"
OV_WHISPER_LABEL = "OpenVINO whisper-large-v3-turbo (int8, GPU Intel)"
OV_CPU_LABEL = "OpenVINO whisper-large-v3-turbo (int8, CPU)"
# «Transcribir» usa el modelo completo: más lento que el turbo, pero más preciso.
OV_PRECISE_REPO = "OpenVINO/whisper-large-v3-fp16-ov"
OV_PRECISE_DIR = MODELS_DIR / "ov-large-v3-fp16"
OV_PRECISE_LABEL = "OpenVINO whisper-large-v3 (fp16, GPU Intel)"
OV_CACHE_DIR = ROOT / "cache-gpu"  # se puede borrar: se vuelve a crear sola
# "auto": NVIDIA (CUDA) > GPU Intel > CPU. Para forzar la CPU: variable de entorno WVT_MOTOR=cpu.
MOTOR = os.environ.get("WVT_MOTOR", "auto").lower()

KEEP_ALIVE_S = int(os.environ.get("WVT_ESPERA_S", "180"))  # al terminar, 3 min con los modelos cargados por si llegan más
LOW_RAM_GB = 3.0     # por debajo, la ventana avisa que cierres otras apps

QUEUE_DIR = Path(os.environ.get("LOCALAPPDATA", ROOT)) / "WVTranscriptor" / "cola"
LEADER_MUTEX = "Local\\WVTranscriptorWorker"

LANGUAGE = "es"
WHISPER_LABEL = "faster-whisper large-v3-turbo"

# Rendimiento
CPU_THREADS = min(10, os.cpu_count() or 10)  # hilos para separar hablantes
GPU_BATCH = 16    # GPU NVIDIA
BEAM_SIZE = 5     # GPU NVIDIA (OpenVINO solo admite búsqueda simple en la GPU Intel)

# Párrafos
PARAGRAPH_PAUSE_S = 1.5         # sin hablantes: pausa que abre párrafo
SPEAKER_PARAGRAPH_PAUSE_S = 3.0  # con hablantes: pausa larga del mismo hablante
PARAGRAPH_SOFT_CHARS = 600
PARAGRAPH_HARD_CHARS = 1000

# Diarización
NEAREST_SPEAKER_MAX_GAP_S = 2.0  # palabra fuera de todo turno: hablante cercano solo si está a < 2 s
DIAR_STEP = 0.2                  # paso de la ventana de pyannote (fracción de 10 s). 0.1 original: 2x más lento,
                                 # 97,8 % de acuerdo con 0.1 en la prueba; 0.3 = 4,7x pero 96,9 %
SENTENCE_MAJORITY = 0.7         # si un hablante cubre >=70 % de una oración, se le asigna entera

AUDIO_EXTS = {
    # audio
    ".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac", ".wma", ".aiff", ".aif", ".mka", ".amr",
    # video
    ".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".mpeg", ".mpg", ".ts", ".3gp", ".wmv",
}

MODES = {"texto": "Transcripción", "hablantes": "Transcripción con hablantes"}
