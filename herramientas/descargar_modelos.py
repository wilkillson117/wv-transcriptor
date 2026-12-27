"""Descarga los modelos a la carpeta modelos/ (una sola vez; después todo funciona sin internet).

Lo que ya está en modelos/ no se vuelve a descargar. Por eso, si copias esa carpeta desde
otra computadora, no hace falta ni descargar ni el token.

- Con GPU Intel: Whisper large-v3 (~3,1 GB) y large-v3-turbo (~0,8 GB), versión OpenVINO.
- Sin GPU: solo el turbo de OpenVINO.
- Con GPU NVIDIA: Whisper turbo de faster-whisper (~1,6 GB).
- Siempre: pyannote community-1 (~34 MB), que separa hablantes. Es el único que pide un token gratuito
  de Hugging Face. El token se escribe oculto y NO se guarda.

Uso:  .venv\\Scripts\\python.exe herramientas\\descargar_modelos.py
"""

from __future__ import annotations

import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

from codigo import configuracion as C  # noqa: E402


def bajar(repo: str, destino: Path, texto: str) -> None:
    if (destino / "openvino_encoder_model.xml").exists():
        print(f"{texto}: ya presente.")
        return
    from huggingface_hub import snapshot_download

    print(f"{texto}: descargando...", flush=True)
    snapshot_download(repo, local_dir=str(destino))


def whisper() -> None:
    from codigo.motor import detect_device

    device = detect_device()
    if device == "cuda":
        if not (C.WHISPER_DIR / "model.bin").exists():
            from faster_whisper.utils import download_model

            print("Whisper turbo para NVIDIA (~1,6 GB): descargando...", flush=True)
            download_model("large-v3-turbo", output_dir=str(C.WHISPER_DIR))
        return
    bajar(C.OV_WHISPER_REPO, C.OV_WHISPER_DIR, "Whisper turbo (~0,8 GB)")
    if device == "intel":
        bajar(C.OV_PRECISE_REPO, C.OV_PRECISE_DIR, "Whisper large-v3 (~3,1 GB)")


def pyannote() -> bool:
    if (C.PYANNOTE_DIR / "config.yaml").exists():
        print("Modelo de hablantes (pyannote): ya presente, no hace falta el token.")
        return True
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import GatedRepoError, HfHubHTTPError

    token = os.environ.get("HF_TOKEN", "")
    if not token:
        print(
            "\nPara identificar hablantes se necesita el modelo pyannote community-1:\n"
            "  1. Crea una cuenta gratis en https://huggingface.co\n"
            f"  2. Acepta las condiciones en https://huggingface.co/{C.PYANNOTE_REPO}\n"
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
    print("Modelo de hablantes (~34 MB): descargando...", flush=True)
    try:
        snapshot_download(C.PYANNOTE_REPO, local_dir=str(C.PYANNOTE_DIR), token=token)
    except GatedRepoError:
        print(
            f"\nAcceso denegado: abre https://huggingface.co/{C.PYANNOTE_REPO} con tu cuenta, acepta las\n"
            "condiciones y vuelve a ejecutar. Si ya las aceptaste: el token debe ser de tipo 'Read'."
        )
        return False
    except HfHubHTTPError as e:
        print(f"\nError descargando pyannote: {e}")
        return False
    print("Modelo de hablantes: listo.")
    return True


if __name__ == "__main__":
    whisper()
    sys.exit(0 if pyannote() else 2)
