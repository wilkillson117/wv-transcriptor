"""Orquestación: cola de trabajos, ventana de progreso y escritura del .txt."""

from __future__ import annotations

import argparse
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

from . import config as C
from . import winutil as W
from .text import assign_speakers, build_paragraphs, build_speaker_paragraphs, fmt_ts, smooth_by_sentence


# ---------------------------------------------------------------- utilidades

def output_path(media: Path, mode: str) -> Path:
    stem = media.stem + (" (hablantes)" if mode == "hablantes" else "")
    candidate = media.with_name(stem + ".txt")
    n = 2
    while candidate.exists():
        candidate = media.with_name(f"{stem} ({n}).txt")
        n += 1
    return candidate


def valid_media(paths) -> list[Path]:
    out = []
    for p in paths:
        p = Path(p).resolve()
        if p.is_file() and p.suffix.lower() in C.AUDIO_EXTS:
            out.append(p)
    return out


class Bar:
    """Barra de progreso en una línea, con velocidad y tiempo restante."""

    def __init__(self, label: str, duration: float, title: str):
        self.label, self.duration, self.title = label, duration, title
        self.t0 = time.perf_counter()
        self.last = 0.0

    def __call__(self, frac: float) -> None:
        now = time.perf_counter()
        if now - self.last < 0.25 and frac < 1.0:
            return
        self.last = now
        el = now - self.t0
        eta = el * (1 - frac) / frac if frac > 0.01 else 0
        speed = (frac * self.duration) / el if el > 0 else 0
        bar = "#" * int(frac * 28)
        print(f"\r  {self.label:<10}[{bar:<28}] {frac * 100:5.1f}%  {speed:4.1f}x  restante ~{fmt_ts(eta)}  ",
              end="", flush=True)
        W.set_title(f"{C.APP_NAME} - {frac * 100:.0f}% - {self.title}")

    def done(self) -> None:
        self(1.0)
        print(flush=True)


# ---------------------------------------------------------------- un archivo

class Engines:
    """Carga perezosa: Whisper al primer archivo, pyannote solo si se piden hablantes."""

    def __init__(self):
        self.device = None
        self.whisper = None
        self.diarizer = None

    def get_whisper(self):
        if self.whisper is None:
            from .engine import Whisper, detect_device

            self.device = detect_device()
            print(f"Cargando Whisper ({'GPU' if self.device == 'cuda' else 'CPU'})...", flush=True)
            self.whisper = Whisper(self.device)
        return self.whisper

    def get_diarizer(self):
        if self.diarizer is None:
            from .engine import Diarizer

            self.get_whisper()
            print("Cargando modelo de hablantes (pyannote)...", flush=True)
            self.diarizer = Diarizer(self.device)
        return self.diarizer


def process(media: Path, mode: str, eng: Engines) -> tuple[Path, float, float]:
    from .engine import load_audio

    t0 = time.perf_counter()
    whisper = eng.get_whisper()
    diarizer = eng.get_diarizer() if mode == "hablantes" else None

    audio = load_audio(media)
    duration = len(audio) / 16000
    if duration < 0.5:
        raise ValueError("El archivo no tiene audio (o está vacío).")
    print(f"  Duración: {fmt_ts(duration)}", flush=True)

    header_extra: list[str] = []
    if diarizer:
        bar = Bar("Hablantes", duration, media.name)
        turns = diarizer(audio, bar)
        bar.done()
        bar = Bar("Texto", duration, media.name)
        _, words = whisper.transcribe(audio, words=True, progress=bar)
        bar.done()
        assign_speakers(words, turns)
        smooth_by_sentence(words)
        paragraphs, n_spk = build_speaker_paragraphs(words)
        body = [f"[{fmt_ts(s)}] {label}: {text}\n" for s, label, text in paragraphs]
        title = f"# Transcripción con hablantes: {media.stem}"
        header_extra = [f"Hablantes detectados: {n_spk}"]
        motor = f"{whisper.label} + pyannote community-1"
        formato = "[hh:mm:ss] Hablante N: texto (un párrafo por turno de palabra)"
    else:
        bar = Bar("Texto", duration, media.name)
        segs, _ = whisper.transcribe(audio, words=False, progress=bar)
        bar.done()
        body = [f"[{fmt_ts(s)}] {text}\n" for s, text in build_paragraphs(segs)]
        title = f"# Transcripción: {media.stem}"
        motor = whisper.label
        formato = "[hh:mm:ss] texto (párrafos separados por pausas)"

    header = [
        title,
        f"Archivo: {media.name}",
        f"Duración: {fmt_ts(duration)}",
        "Idioma: español",
        *header_extra,
        f"Transcrito: {datetime.now():%Y-%m-%d %H:%M}",
        f"Motor: {motor}",
        f"Formato: {formato}",
        "---",
        "",
    ]
    if not body:
        body = ["(No se detectó habla transcribible.)\n"]
    out = output_path(media, mode)
    tmp = out.with_name(out.name + ".part")
    tmp.write_text("\n".join(header) + "\n" + "\n".join(body), encoding="utf-8")
    tmp.replace(out)
    return out, duration, time.perf_counter() - t0


# ---------------------------------------------------------------- trabajador

def run_worker(mutex: W.Mutex, interactive: bool = True) -> int:
    W.set_title(C.APP_NAME)
    W.set_window_icon()
    W.disable_power_throttling()
    print(f"{C.APP_NAME}\n", flush=True)
    eng = Engines()
    done: list[Path] = []
    errors = 0
    idx = 0
    pending: list[tuple[Path, str]] = []

    while True:
        pending += W.dequeue_all()
        if not pending:
            # Soltar el mutex y revisar de nuevo: así ningún trabajo encolado justo ahora se pierde.
            mutex.release()
            if any(C.QUEUE_DIR.glob("*.json")) and mutex.try_acquire():
                continue
            break
        media, mode = pending.pop(0)
        idx += 1
        total = idx + len(pending)
        print(f"\n[{idx}/{total}] {media.name}  -  {C.MODES.get(mode, mode)}", flush=True)
        try:
            out, dur, took = process(media, mode, eng)
            done.append(out)
            print(f"  Listo en {fmt_ts(took)} ({dur / took:.1f}x tiempo real) -> {out.name}", flush=True)
        except Exception as e:
            errors += 1
            print(f"\n  ERROR: {e}", flush=True)
            if not isinstance(e, (FileNotFoundError, ValueError)):
                traceback.print_exc()

    if done:
        msg = done[0].name if len(done) == 1 else f"{len(done)} transcripciones listas"
        W.notify("Transcripción completada", msg)
    if errors:
        W.notify("Transcripción con errores", f"{errors} archivo(s) fallaron")
        if interactive:
            input("\nPresiona Enter para cerrar...")
        return 1
    if interactive:
        time.sleep(3)
    return 0


# ---------------------------------------------------------------- entrada

def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure") and sys.stdout is not None:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(prog="transcriptor", description=C.APP_NAME)
    ap.add_argument("files", nargs="*")
    ap.add_argument("--modo", choices=list(C.MODES), default="texto")
    ap.add_argument("--cola", action="store_true", help="(menú contextual) encolar y abrir la ventana")
    ap.add_argument("--worker", action="store_true", help="(interno) procesar la cola")
    ap.add_argument("--no-pause", action="store_true", help="no esperar al terminar")
    args = ap.parse_args(argv)

    script = C.ROOT / "transcriptor.py"
    python_exe = Path(sys.executable).with_name("python.exe")

    if args.worker:
        mutex = W.Mutex()
        acquired = mutex.try_acquire()
        W.clear_spawn()
        if not acquired:
            return 0  # ya hay una ventana trabajando
        try:
            return run_worker(mutex, interactive=not args.no_pause)
        finally:
            mutex.close()

    files = valid_media(args.files)
    if not files:
        msg = "No se recibió ningún archivo de audio/video compatible."
        if args.cola:
            W.notify(C.APP_NAME, msg)
        else:
            print(msg)
        return 1
    W.enqueue(files, args.modo)

    mutex = W.Mutex()
    if args.cola:
        # Lanzado desde el Explorador (sin ventana): abrir la ventana si no hay una.
        if mutex.try_acquire():
            mutex.close()
            if W.claim_spawn():
                W.spawn_worker(python_exe, script)
        return 0

    # Línea de comandos: trabajar en esta misma consola si no hay otra ventana activa.
    if not mutex.try_acquire():
        print("Agregado a la cola de la ventana de WV Transcriptor que ya está abierta.")
        return 0
    try:
        return run_worker(mutex, interactive=not args.no_pause)
    finally:
        mutex.close()
