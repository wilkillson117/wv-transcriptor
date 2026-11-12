from __future__ import annotations

import queue
import threading
from pathlib import Path
from typing import Any

import customtkinter as ctk
from tkinter import messagebox

from .core import AppConfig, MEDIA_EXTENSIONS
from .processor import BatchProcessor


class SingleTranscriptionApp(ctk.CTk):
    def __init__(self, media: Path) -> None:
        super().__init__()
        self.media = media
        self.title("Transcribiendo…")
        self.geometry("520x250")
        self.resizable(False, False)
        self.events: queue.Queue[dict[str, Any]] = queue.Queue()
        self.cancel_event = threading.Event()
        self.worker: threading.Thread | None = None
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(100, self._drain)
        self.after(150, self._start)

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.name_label = ctk.CTkLabel(self, text=self.media.name, anchor="w", wraplength=470)
        self.name_label.grid(row=0, column=0, padx=24, pady=(22, 5), sticky="ew")
        self.stage_label = ctk.CTkLabel(self, text="Preparando…", anchor="w")
        self.stage_label.grid(row=1, column=0, padx=24, pady=5, sticky="ew")
        self.progress = ctk.CTkProgressBar(self, height=12)
        self.progress.grid(row=2, column=0, padx=24, pady=(8, 12), sticky="ew")
        self.progress.set(0)
        self.detail_label = ctk.CTkLabel(self, text="Solo se creará un archivo TXT.", anchor="w")
        self.detail_label.grid(row=3, column=0, padx=24, pady=3, sticky="ew")
        self.cancel_button = ctk.CTkButton(self, text="Cancelar", command=self._cancel, width=110)
        self.cancel_button.grid(row=4, column=0, padx=24, pady=(12, 20), sticky="e")

    def _existing_policy(self) -> str:
        target = self.media.with_suffix(".txt")
        if not target.exists():
            return "replace"
        choice = messagebox.askyesnocancel(
            "TXT existente",
            f"Ya existe:\n{target.name}\n\nSí: omitir\nNo: reemplazar\nCancelar: crear una copia numerada",
            parent=self,
        )
        return "skip" if choice is True else ("replace" if choice is False else "copy")

    def _start(self) -> None:
        try:
            policy = self._existing_policy()
            config = AppConfig(
                source_dir=self.media.parent,
                output_dir=self.media.parent,
                language="es",
                model="auto",
                device="auto",
                existing_result=policy,
            )
            config.validate()
        except Exception as exc:
            messagebox.showerror("No se pudo iniciar", str(exc), parent=self)
            self.destroy()
            return

        def work() -> None:
            try:
                summary = BatchProcessor(config, self.events.put, self.cancel_event).run_file(self.media)
                self.events.put({"type": "done", "outcome": summary})
            except Exception as exc:
                self.events.put({"type": "error", "message": str(exc)})

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _drain(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                kind = event.get("type")
                if kind == "stage":
                    self.stage_label.configure(text=event.get("message", "Procesando…"))
                    self.progress.set(float(event.get("progress", 0)) / 100)
                elif kind == "file_progress":
                    self.progress.set(float(event.get("value", 0)) / 100)
                elif kind == "done":
                    outcome = event["outcome"]
                    if outcome == "skipped":
                        messagebox.showinfo("Transcripción", "El archivo fue omitido porque el TXT ya existía.", parent=self)
                    else:
                        messagebox.showinfo("Transcripción terminada", f"TXT creado en:\n{self.media.parent}", parent=self)
                    self.destroy()
                    return
                elif kind == "error":
                    messagebox.showerror("Error de transcripción", event["message"], parent=self)
                    self.destroy()
                    return
        except queue.Empty:
            pass
        self.after(100, self._drain)

    def _cancel(self) -> None:
        self.cancel_event.set()
        self.cancel_button.configure(state="disabled", text="Cancelando…")
        self.stage_label.configure(text="Cancelando…")

    def _close(self) -> None:
        if self.worker and self.worker.is_alive():
            self.cancel_event.set()
            return
        self.destroy()


def run_single(media: Path) -> None:
    if not media.is_file() or media.suffix.lower() not in MEDIA_EXTENSIONS:
        raise RuntimeError("El archivo no es un audio o video compatible.")
    SingleTranscriptionApp(media).mainloop()
