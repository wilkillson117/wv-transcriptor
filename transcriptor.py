"""WV Transcriptor: convierte audio y video en transcripciones .txt (con hablantes opcional).

Uso:
    transcriptor.py archivo1.m4a [archivo2.mp4 ...] [--modo texto|hablantes]

Desde el menú contextual se lanza oculto (conhost --headless) con --cola: los archivos se encolan
y una sola ventana los procesa en orden, cargando los modelos una vez.
"""

import os
import sys

from codigo.programa import main


def _hard_exit(rc: int) -> None:
    """Termina el proceso sin pasar por la descarga de DLL.

    Con OpenVINO (GPU Intel) cargado, tanto el cierre normal de Python como os._exit pueden quedar
    colgados al liberar el controlador de la GPU. A esta altura los .txt ya están escritos y el
    mutex liberado, así que se termina directamente."""
    sys.stdout.flush()
    sys.stderr.flush()
    if os.name == "nt":
        import ctypes

        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        k.TerminateProcess(k.GetCurrentProcess(), rc)
    os._exit(rc)


if __name__ == "__main__":
    _hard_exit(main() or 0)
