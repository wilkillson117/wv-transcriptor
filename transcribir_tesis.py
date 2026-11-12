"""Transcribe el curso con el motor y los modelos locales de este proyecto."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import signal
import threading

from transcriptor_batch.core import AppConfig, MEDIA_EXTENSIONS
from transcriptor_batch.processor import BatchProcessor


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entrada", type=Path, default=Path.home() / "Downloads" / "Tesis Online")
    parser.add_argument("--salida", type=Path, help="Por defecto: carpeta hermana Tesis Online Transcripciones.")
    parser.add_argument("--dispositivo", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--modelo", choices=("auto", "tiny", "base", "small", "medium", "turbo"), default="auto")
    parser.add_argument("--reemplazar", action="store_true", help="Reemplazar TXT existentes; por defecto se omiten.")
    parser.add_argument("--listar", action="store_true", help="Ver archivos y destinos sin cargar modelos ni transcribir.")
    args = parser.parse_args()
    source = args.entrada.resolve()
    output = args.salida.resolve() if args.salida else source.with_name(source.name + " Transcripciones")
    config = AppConfig(
        source_dir=source, output_dir=output, recursive=True,
        diarize=False, extract_frames=False,
        language="es", device=args.dispositivo, model=args.modelo,
        existing_result="replace" if args.reemplazar else "skip",
    )
    try:
        config.validate()
    except ValueError as exc:
        parser.error(str(exc))

    # Reutiliza los ejecutables de la distribución portable si no están en PATH.
    root = Path(__file__).resolve().parent
    bundled = (root / "dist" / "TranscriptorWV" / "_internal", root / "dist" / "TranscriptorWV", root)
    os.environ["PATH"] = os.pathsep.join([os.environ.get("PATH", ""), *(str(path) for path in bundled)])
    cancel = threading.Event()

    def on_interrupt(signum: int, frame: object) -> None:
        cancel.set()
        print("\nCancelación solicitada. Esperando a que el motor pueda detenerse...", flush=True)

    signal.signal(signal.SIGINT, on_interrupt)

    def show(event: dict) -> None:
        kind = event.get("type")
        if kind == "file":
            print(f"\n[{event['index']}/{event['total']}] {event['name']}", flush=True)
        elif kind in {"log", "stage"}:
            print(event.get("message", ""), flush=True)

    processor = BatchProcessor(config, show, cancel)
    print(f"Entrada: {source}\nSalida:  {output}", flush=True)
    if args.listar:
        files = sorted(path for path in source.rglob("*") if path.is_file() and path.suffix.lower() in MEDIA_EXTENSIONS)
        for media in files:
            target, _, skip = processor._destination(media)
            print(f"{'OMITIR' if skip else 'TRANSCRIBIR'}: {media.relative_to(source)} -> {target.relative_to(output)}")
        print(f"Total: {len(files)} archivos multimedia. No se inició la transcripción.")
        return 0
    try:
        summary = processor.run()
    except Exception as exc:
        print(f"ERROR: {exc}", flush=True)
        return 1
    print(f"\nTotal: {summary.total}; completados: {summary.completed}; omitidos: {summary.skipped}; errores: {summary.failed}.")
    if summary.cancelled:
        print("Lote cancelado. Ejecuta el mismo comando para reanudar.")
        return 130
    return 1 if summary.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
