"""Descarga los modelos a ./models (una sola vez; después todo funciona sin internet).

- Whisper large-v3-turbo (público).
- Si hay GPU Intel: el mismo Whisper convertido para OpenVINO (público).
- pyannote speaker-diarization-community-1 (requiere token gratuito de Hugging Face
  y aceptar sus condiciones en https://huggingface.co/pyannote/speaker-diarization-community-1).

El token se pide de forma oculta y NO se guarda en disco.
Uso:  .venv\\Scripts\\python.exe tools\\descargar_modelos.py [--solo-whisper]
"""

from __future__ import annotations

import getpass
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wvt.config import OV_WHISPER_DIR, OV_WHISPER_REPO, PYANNOTE_DIR, PYANNOTE_REPO, WHISPER_DIR  # noqa: E402

os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"


def whisper() -> None:
    if (WHISPER_DIR / "model.bin").exists():
        print("Whisper: ya presente.")
        return
    from faster_whisper.utils import download_model

    print("Whisper large-v3-turbo (~1,6 GB)...", flush=True)
    download_model("large-v3-turbo", output_dir=str(WHISPER_DIR))
    print("Whisper: listo.")


def openvino_whisper() -> None:
    """Si hay GPU Intel (Iris Xe, Arc), baja Whisper ya convertido para OpenVINO (~0,8 GB, público)."""
    if (OV_WHISPER_DIR / "openvino_encoder_model.xml").exists():
        print("Whisper para GPU Intel: ya presente.")
        return
    from wvt.engine import intel_gpu_name

    gpu = intel_gpu_name()
    if not gpu:
        print("Sin GPU Intel compatible: se omite el modelo de OpenVINO.")
        return
    from huggingface_hub import snapshot_download

    print(f"Whisper para GPU Intel ({gpu}, ~0,8 GB)...", flush=True)
    snapshot_download(OV_WHISPER_REPO, local_dir=str(OV_WHISPER_DIR))
    print("Whisper para GPU Intel: listo.")


def pyannote() -> bool:
    if (PYANNOTE_DIR / "config.yaml").exists():
        print("pyannote: ya presente.")
        return True
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import GatedRepoError, HfHubHTTPError

    token = os.environ.get("HF_TOKEN", "")
    if not token:
        print(
            "\nPara identificar hablantes se necesita el modelo pyannote community-1:\n"
            "  1. Crea una cuenta gratis en https://huggingface.co\n"
            f"  2. Acepta las condiciones en https://huggingface.co/{PYANNOTE_REPO}\n"
            "  3. Crea un token de lectura en https://huggingface.co/settings/tokens\n"
            "Deja vacío y Enter para omitir (podrás instalarlo luego)."
        )
        try:
            token = getpass.getpass("Pega tu token (no se mostrará ni se guardará) y Enter: ").strip()
        except (EOFError, KeyboardInterrupt):
            token = ""
    if not token:
        print("Sin token: se omite pyannote (la transcripción con hablantes no estará disponible).")
        return False
    print("pyannote community-1 (~30 MB)...", flush=True)
    try:
        snapshot_download(PYANNOTE_REPO, local_dir=str(PYANNOTE_DIR), token=token)
    except GatedRepoError:
        print(
            "\nAcceso denegado: abre https://huggingface.co/" + PYANNOTE_REPO
            + " con tu cuenta, acepta las condiciones y vuelve a ejecutar.\n"
            "Si ya las aceptaste: el token debe ser de tipo 'Read' (o, si es 'Fine-grained', tener marcado\n"
            "'Read access to contents of all public gated repos you can access')."
        )
        return False
    except HfHubHTTPError as e:
        print(f"\nError descargando pyannote: {e}")
        return False
    print("pyannote: listo.")
    return True


if __name__ == "__main__":
    whisper()
    openvino_whisper()
    ok = True if "--solo-whisper" in sys.argv else pyannote()
    sys.exit(0 if ok else 2)
