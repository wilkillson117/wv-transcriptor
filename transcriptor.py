"""WV Transcriptor: convierte audio y video en transcripciones .txt (con hablantes opcional).

Uso:
    transcriptor.py archivo1.m4a [archivo2.mp4 ...] [--modo texto|hablantes]

Desde el menú contextual se lanza oculto (conhost --headless) con --cola: los archivos se encolan
y una sola ventana los procesa en orden, cargando los modelos una vez.
"""

import sys

from wvt.app import main

if __name__ == "__main__":
    sys.exit(main())
