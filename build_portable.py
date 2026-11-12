"""Build the Windows portable folder. Run only on the release workstation."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
MODELS = ROOT / "models"
DIST = ROOT / "dist"


def require(path: Path, message: str) -> None:
    if not path.exists():
        raise SystemExit(message)


def main() -> None:
    require(MODELS / "pyannote" / "config.yaml", "Falta models/pyannote/config.yaml. Prepara los pesos locales autorizados antes de empaquetar.")
    require(MODELS / "whisper", "Falta models/whisper/. Incluye al menos el modelo que vaya a usarse por defecto.")
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise SystemExit("FFmpeg y FFprobe deben estar en PATH al empaquetar.")

    command = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir",
        "--name", "TranscriptorWV", "--windowed", "--icon", str(ROOT / "assets" / "logo_wv_black.ico"),
        "--add-data", f"{ROOT / 'assets' / 'logo_susintec.svg'};assets",
        "--add-data", f"{ROOT / 'assets' / 'logo_wv_black.ico'};assets",
        "--add-data", f"{MODELS};models",
        "--add-binary", f"{ffmpeg};.", "--add-binary", f"{ffprobe};.",
        "--exclude-module", "torchcodec",
    ]
    for package in ("pyannote.audio", "faster_whisper", "ctranslate2", "torch", "torchaudio", "customtkinter", "tksvg", "tkfontawesome", "CTkToolTip"):
        command.extend(["--collect-all", package])
    command.append(str(ROOT / "app.py"))
    subprocess.run(command, cwd=ROOT, check=True)
    print(f"Paquete portable creado en: {DIST / 'TranscriptorWV'}")


if __name__ == "__main__":
    main()
