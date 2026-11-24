"""Configuración central de WV Transcriptor."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "WV Transcriptor"
AUMID = "WVTranscriptor"  # identidad para notificaciones (registrada por instalar.ps1)

ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT / "models"
WHISPER_DIR = MODELS_DIR / "large-v3-turbo"
PYANNOTE_DIR = MODELS_DIR / "pyannote-community-1"
PYANNOTE_REPO = "pyannote/speaker-diarization-community-1"
ICON_PATH = ROOT / "assets" / "logo.ico"

# GPU Intel (Iris Xe, Arc) con OpenVINO: Whisper ya convertido + caché de compilación.
OV_WHISPER_REPO = "OpenVINO/whisper-large-v3-turbo-int8-ov"
OV_WHISPER_DIR = MODELS_DIR / "ov-large-v3-turbo-int8"
OV_CACHE_DIR = MODELS_DIR / "ov-cache"
# "auto": NVIDIA (CUDA) > GPU Intel (OpenVINO) > CPU.  "cpu": fuerza la CPU (beam 5, algo más
# preciso pero ~2,5x más lento en texto). Se puede cambiar sin tocar el código con la variable
# de entorno WVT_MOTOR=cpu.
MOTOR = os.environ.get("WVT_MOTOR", "auto").lower()

KEEP_ALIVE_S = int(os.environ.get("WVT_ESPERA_S", "180"))  # al terminar, 3 min con los modelos cargados por si llegan más
LOW_RAM_GB = 3.0     # por debajo, la ventana avisa que cierres otras apps

QUEUE_DIR = Path(os.environ.get("LOCALAPPDATA", ROOT)) / "WVTranscriptor" / "cola"
LEADER_MUTEX = "Local\\WVTranscriptorWorker"

LANGUAGE = "es"
WHISPER_LABEL = "faster-whisper large-v3-turbo"

# Rendimiento en CPU (medido en i9-13900H): 10 hilos / lote 8 / beam 5 -> ~3-4x tiempo real.
# Beam 1 es más rápido pero alucina bucles. CTranslate2 4.9 en Windows se cae
# (stack overflow) si hilos x lote > ~80, por eso se limita.
CPU_THREADS = 10
CPU_BATCH = 8
GPU_BATCH = 16
BEAM_SIZE = 5
MAX_THREADS_X_BATCH = 80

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

MODES = {"texto": "Transcripción", "hablantes": "Transcripción con hablantes",
         "preciso": "Transcripción de máxima precisión (CPU)"}
