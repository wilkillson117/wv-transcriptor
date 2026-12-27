"""Orquestación: cola de trabajos, ventana de progreso y escritura del .txt."""

from __future__ import annotations

import argparse
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

from . import configuracion as C
from . import ventana as W
from .texto import assign_speakers, build_paragraphs, build_speaker_paragraphs, fmt_ts, smooth_by_sentence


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

    def __init__(self, label: str, duration: float, title: str, span: tuple[float, float] = (0.0, 1.0)):
        self.label, self.duration, self.title = label, duration, title
        self.span = span  # tramo de la barra de tareas que ocupa esta etapa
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
        a, b = self.span
        W.taskbar_progress(a + (b - a) * frac)

    def done(self) -> None:
        self(1.0)
        print(flush=True)


# ---------------------------------------------------------------- un archivo

class Engines:
    """Carga perezosa: Whisper al primer archivo, pyannote solo si se piden hablantes."""

    def __init__(self):
        self.device = None
        self.whisper = None
        self.precise_whisper = None
        self.diarizer = None
        self._loader: threading.Thread | None = None
        self._load_error: Exception | None = None

    def _detect(self) -> str:
        if self.device is None:
            from .motor import detect_device

            free = W.free_ram_gb()
            if free is not None and free < C.LOW_RAM_GB:
                print(f"Aviso: solo hay {free:.1f} GB de RAM libre. Cierra el navegador u otras apps "
                      "para que la transcripción vaya más rápido.", flush=True)
            self.device = detect_device()
        return self.device

    def get_whisper(self):
        """Whisper turbo: el más rápido. Se usa en «con hablantes» (y en todo si no hay GPU Intel)."""
        if self.whisper is None:
            from .motor import OVWhisper, Whisper

            self._detect()
            where = {"cuda": "GPU NVIDIA", "intel": "GPU Intel", "cpu": "CPU"}[self.device]
            print(f"Cargando Whisper ({where})...", flush=True)
            if self.device == "intel":
                try:
                    self.whisper = OVWhisper()
                except Exception as e:
                    print(f"  GPU Intel no disponible ({e}); se usa la CPU.", flush=True)
                    self.device = "cpu"
            if self.device == "cuda":
                self.whisper = Whisper()
            elif self.whisper is None:
                self.whisper = OVWhisper(C.OV_WHISPER_DIR, C.OV_CPU_LABEL, "CPU")
        return self.whisper

    def get_precise_whisper(self):
        """Para «Transcribir»: large-v3 completo en la GPU Intel. En NVIDIA o CPU, el turbo."""
        if self._detect() != "intel" or not (C.OV_PRECISE_DIR / "openvino_encoder_model.xml").exists():
            return self.get_whisper()
        if self.precise_whisper is None:
            from .motor import OVWhisper

            print("Cargando Whisper large-v3 (GPU Intel)...", flush=True)
            try:
                self.precise_whisper = OVWhisper(C.OV_PRECISE_DIR, C.OV_PRECISE_LABEL)
            except Exception as e:
                print(f"  large-v3 no disponible ({e}); se usa el turbo.", flush=True)
                self.precise_whisper = self.get_whisper()
        return self.precise_whisper

    def preload_diarizer(self) -> None:
        """Empieza a cargar pyannote (~11 s) en segundo plano, mientras Whisper ya transcribe."""
        from .motor import Diarizer

        Diarizer.check_model()  # si falta el modelo, avisa ahora y no al final
        if self.diarizer is not None or self._loader is not None:
            return
        device = self._detect()
        self._load_error = None

        def load():
            try:
                self.diarizer = Diarizer(device)
            except Exception as e:
                self._load_error = e

        self._loader = threading.Thread(target=load, daemon=True)
        self._loader.start()

    def get_diarizer(self):
        if self._loader is not None:
            self._loader.join()
            self._loader = None
        if self.diarizer is None:
            raise self._load_error or RuntimeError("No se pudo cargar el modelo de hablantes.")
        return self.diarizer


def process(media: Path, mode: str, eng: Engines) -> tuple[Path, float, float]:
    from .motor import load_audio

    t0 = time.perf_counter()
    if mode == "hablantes":
        eng.preload_diarizer()
    whisper = eng.get_whisper() if mode == "hablantes" else eng.get_precise_whisper()

    audio = load_audio(media)
    duration = len(audio) / 16000
    if duration < 0.5:
        raise ValueError("El archivo no tiene audio (o está vacío).")
    print(f"  Duración: {fmt_ts(duration)}", flush=True)

    header_extra: list[str] = []
    if mode == "hablantes":
        # Primero el texto (GPU) mientras pyannote termina de cargar; después los hablantes.
        bar = Bar("Texto", duration, media.name, (0.0, 0.7))
        _, words = whisper.transcribe(audio, words=True, progress=bar)
        bar.done()
        diarizer = eng.get_diarizer()
        bar = Bar("Hablantes", duration, media.name, (0.7, 1.0))
        turns = diarizer(audio, bar)
        bar.done()
        assign_speakers(words, turns)
        smooth_by_sentence(words)
        paragraphs, n_spk = build_speaker_paragraphs(words)
        body = [f"[{fmt_ts(s)}] {label}: {text}\n" for s, label, text in paragraphs]
        title = f"# Transcripción con hablantes: {media.stem}"
        header_extra = [f"Hablantes detectados: {n_spk}"]
        motor = f"{whisper.label} + pyannote community-1" + (" (GPU)" if diarizer.on_gpu else "")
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

def _key_pressed() -> bool:
    """True si se presionó una tecla en la ventana (sin bloquear)."""
    try:
        import msvcrt

        if msvcrt.kbhit():
            while msvcrt.kbhit():
                msvcrt.getwch()
            return True
    except Exception:
        pass
    return False


def _wait_key(msg: str) -> None:
    print(msg, end="", flush=True)
    try:
        import msvcrt

        while msvcrt.kbhit():  # descarta teclas presionadas antes
            msvcrt.getwch()
        msvcrt.getwch()
    except Exception:
        try:
            input()
        except Exception:
            pass
    print(flush=True)


def run_worker(mutex: W.Mutex, interactive: bool = True) -> int:
    W.set_title(C.APP_NAME)
    W.set_window_icon()
    W.disable_power_throttling()
    W.restore_leftover_power_mode()
    t_start = datetime.now()
    print(f"{C.APP_NAME}\nInicio: {t_start:%d/%m/%Y %H:%M:%S}\n", flush=True)
    log: list[tuple[str, datetime, datetime, str]] = []  # (archivo, inicio, fin, resultado)
    with W.PerformanceMode():
        errors, closed_by_key = _work_loop(mutex, interactive, log)
    # Los modelos ya se liberaron (salieron de _work_loop): la ventana puede quedar abierta sin ocupar RAM.
    t_end = datetime.now()
    if log:
        print(f"\n{'=' * 60}\nResumen", flush=True)
        for name, a, b, res in log:
            print(f"  {a:%H:%M:%S} - {b:%H:%M:%S}  ({fmt_ts((b - a).total_seconds())})  {name}  {res}")
        print(f"\nInicio: {t_start:%H:%M:%S}   Fin: {t_end:%H:%M:%S}   "
              f"Total: {fmt_ts((t_end - t_start).total_seconds())}", flush=True)
    if errors:
        W.taskbar_progress(1.0)
        W.taskbar_state(W.TB_ERROR)  # botón en rojo mientras la ventana sigue abierta
        W.notify("Transcripción con errores", f"{errors} archivo(s) fallaron")
    else:
        W.taskbar_state(W.TB_NONE)
    if interactive and not closed_by_key:
        W.set_title(f"{C.APP_NAME} - terminado")
        _wait_key("\nPresiona cualquier tecla para cerrar...")
    return 1 if errors else 0


def _work_loop(mutex: W.Mutex, interactive: bool, log: list) -> tuple[int, bool]:
    """Procesa la cola. Devuelve (errores, cerrado_con_tecla)."""
    eng = Engines()
    done: list[Path] = []
    errors = 0
    idx = 0
    pending: list[tuple[Path, str]] = []

    notified = 0
    while True:
        pending += W.dequeue_all()
        if not pending:
            if len(done) > notified:
                new = done[notified:]
                W.notify("Transcripción completada",
                         new[0].name if len(new) == 1 else f"{len(new)} transcripciones listas")
                notified = len(done)
            # Con los modelos ya cargados, esperar un rato por si llegan más archivos:
            # el siguiente empieza al instante, sin volver a cargar.
            W.taskbar_state(W.TB_NONE)
            if interactive and idx and C.KEEP_ALIVE_S > 0:
                wait = f"{C.KEEP_ALIVE_S // 60} min" if C.KEEP_ALIVE_S >= 60 else f"{C.KEEP_ALIVE_S} s"
                print(f"\nListo a las {datetime.now():%H:%M:%S}. Presiona cualquier tecla para cerrar.\n"
                      f"Durante {wait} la ventana mantiene los modelos cargados por si mandas más archivos.",
                      flush=True)
                W.set_title(f"{C.APP_NAME} - listo, esperando archivos")
                t_end = time.monotonic() + C.KEEP_ALIVE_S
                while time.monotonic() < t_end and not any(C.QUEUE_DIR.glob("*.json")):
                    if _key_pressed():
                        mutex.release()
                        if any(C.QUEUE_DIR.glob("*.json")) and mutex.try_acquire():
                            break  # llegó un archivo justo ahora: se procesa antes de cerrar
                        return errors, True
                    time.sleep(0.25)
                if any(C.QUEUE_DIR.glob("*.json")):
                    continue
            # Soltar el mutex y revisar de nuevo: así ningún trabajo encolado justo ahora se pierde.
            mutex.release()
            if any(C.QUEUE_DIR.glob("*.json")) and mutex.try_acquire():
                continue
            break
        media, mode = pending.pop(0)
        idx += 1
        total = idx + len(pending)
        t_a = datetime.now()
        print(f"\n[{idx}/{total}] {media.name}  -  {C.MODES.get(mode, mode)}\n  Inicio: {t_a:%H:%M:%S}",
              flush=True)
        try:
            out, dur, took = process(media, mode, eng)
            done.append(out)
            t_b = datetime.now()
            print(f"  Fin: {t_b:%H:%M:%S}  -  {fmt_ts(took)} ({dur / took:.1f}x tiempo real) -> {out.name}",
                  flush=True)
            log.append((media.name, t_a, t_b, f"-> {out.name}"))
        except Exception as e:
            errors += 1
            t_b = datetime.now()
            print(f"\n  ERROR: {e}\n  Fin: {t_b:%H:%M:%S}", flush=True)
            if not isinstance(e, (FileNotFoundError, ValueError)):
                traceback.print_exc()
            log.append((media.name, t_a, t_b, f"ERROR: {e}"))
    return errors, False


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
