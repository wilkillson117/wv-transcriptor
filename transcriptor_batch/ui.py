from __future__ import annotations

import ctypes
import json
import os
import queue
import threading
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any, Callable

import customtkinter as ctk
from CTkToolTip import CTkToolTip
from tkfontawesome import icon_to_image
from tksvg import SvgImage

from . import __version__
from .core import AppConfig, MEDIA_EXTENSIONS, safe_name
from .context_menu import register_context_menu, unregister_context_menu
from .processor import BatchProcessor, RunSummary


LANGUAGES = {"Español": "es", "Inglés": "en", "Detectar automáticamente": "auto"}
MODELS = {"Automático": "auto", "Tiny": "tiny", "Base": "base", "Small": "small", "Medium": "medium", "Turbo": "turbo"}
DEVICES = {"Automático": "auto", "CPU": "cpu", "CUDA (NVIDIA)": "cuda"}

PALETTE = {
    "dark": {
        "window": "#0B1118",
        "sidebar": "#0D1722",
        "surface": "#111C28",
        "surface_alt": "#0D1722",
        "border": "#243243",
        "text": "#F0F5FA",
        "muted": "#93A4B7",
        "accent": "#278CEB",
        "accent_hover": "#1F78CC",
        "success": "#70C83B",
        "input": "#0D1722",
        "hover": "#192838",
    },
    "light": {
        "window": "#F5F7FA",
        "sidebar": "#EAF0F6",
        "surface": "#FFFFFF",
        "surface_alt": "#F5F7FA",
        "border": "#D8E0E9",
        "text": "#182331",
        "muted": "#64748B",
        "accent": "#147DCE",
        "accent_hover": "#0E69B0",
        "success": "#4AAB24",
        "input": "#F8FAFC",
        "hover": "#E3EBF3",
    },
}


class TranscriptorApp(ctk.CTk):
    def __init__(self) -> None:
        self.settings_path = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "TranscriptorBatch" / "settings.json"
        self.preferences = self._load_preferences()
        self.theme_mode = self.preferences.get("theme", "dark") if self.preferences.get("theme") in {"dark", "light"} else "dark"
        ctk.set_appearance_mode(self.theme_mode)
        ctk.set_default_color_theme("blue")
        ctk.ThemeManager.theme["CTkFont"]["family"] = "Segoe UI"
        if os.name == "nt":
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("WV.TranscriptorConocimiento")
            except (AttributeError, OSError):
                pass
        super().__init__()

        self.title("Transcriptor de conocimiento de WV")
        self.geometry("1220x820")
        self.minsize(680, 560)
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        self.events: queue.Queue[dict[str, Any]] = queue.Queue()
        self.cancel_event = threading.Event()
        self.worker: threading.Thread | None = None
        self.icon_cache: dict[tuple[str, int, str], Any] = {}
        self.logo_cache: dict[tuple[int, str], Any] = {}
        self.logo_source = (
            Path(__file__).resolve().parent.parent / "assets" / "logo_susintec.svg"
        ).read_text(encoding="utf-8")
        self.assets_dir = Path(__file__).resolve().parent.parent / "assets"
        self.native_icon_path: Path | None = None
        self.icon_bindings: list[tuple[Any, str, int, bool]] = []
        self.tooltips: list[Any] = []
        self.layout_mode: str | None = None
        self.sidebar_visible: bool | None = None
        self.advanced_open = False
        self.resize_job: str | None = None

        self._build_variables()
        self._set_window_logo("#000000")
        self._build_ui()
        self._preload_theme_assets()
        self._apply_palette()
        self.bind("<Configure>", self._schedule_responsive_layout)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._drain_queue)
        self.after(150, self._apply_responsive_layout)

    @property
    def colors(self) -> dict[str, str]:
        return PALETTE[self.theme_mode]

    def _load_preferences(self) -> dict[str, Any]:
        try:
            data = json.loads(self.settings_path.read_text(encoding="utf-8-sig"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_theme(self) -> None:
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            self.preferences.update({
                "theme": self.theme_mode,
                "language": self.language_var.get(),
                "model": self.model_var.get(),
                "device": self.device_var.get(),
            })
            self.settings_path.write_text(json.dumps(self.preferences, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def _build_variables(self) -> None:
        self.source_var = ctk.StringVar()
        self.output_var = ctk.StringVar(value=str(Path.home() / "Downloads"))
        self.language_var = ctk.StringVar(value=self.preferences.get("language", "Español"))
        self.model_var = ctk.StringVar(value=self.preferences.get("model", "Automático"))
        self.device_var = ctk.StringVar(value=self.preferences.get("device", "Automático"))
        self.theme_switch_var = ctk.BooleanVar(value=self.theme_mode == "dark")

    def _icon(self, name: str, size: int = 18, muted: bool = False) -> Any:
        color = self.colors["muted" if muted else "text"]
        return self._icon_with_color(name, size, color)

    def _icon_with_color(self, name: str, size: int, color: str) -> Any:
        key = (name, size, color)
        if key not in self.icon_cache:
            self.icon_cache[key] = icon_to_image(name, fill=color, scale_to_width=size)
        return self.icon_cache[key]

    def _logo(self, size: int, color: str) -> Any:
        key = (size, color)
        if key not in self.logo_cache:
            svg = self.logo_source.replace("currentColor", color)
            self.logo_cache[key] = SvgImage(master=self, data=svg, scaletowidth=size)
        return self.logo_cache[key]

    def _set_window_logo(self, color: str) -> None:
        self.window_logo = self._logo(64, color)
        self.iconphoto(True, self.window_logo)
        icon_path = self.assets_dir / "logo_wv_black.ico"
        if os.name == "nt" and icon_path != self.native_icon_path:
            self.iconbitmap(str(icon_path))
            self.native_icon_path = icon_path

    def _update_brand_logos(self, color: str) -> None:
        if hasattr(self, "brand_icon"):
            self.brand_icon.configure(image=self._logo(48, color))
        if hasattr(self, "title_label"):
            self.title_label.configure(image=self._logo(27, color))

    def _preload_theme_assets(self) -> None:
        for palette in PALETTE.values():
            self._logo(48, palette["text"])
            self._logo(27, palette["text"])
            for widget, name, size, muted in self.icon_bindings:
                names = ("moon", "sun") if widget in (self.theme_icon, self.compact_theme_button) else (name,)
                color = palette["muted" if muted else "text"]
                for icon_name in names:
                    self._icon_with_color(icon_name, size, color)

    def _bind_icon(self, widget: Any, name: str, size: int = 18, muted: bool = False) -> None:
        self.icon_bindings.append((widget, name, size, muted))
        widget.configure(image=self._icon(name, size, muted))

    def _tooltip(self, widget: Any, message: str) -> None:
        self.tooltips.append(CTkToolTip(widget, message=message, delay=0.35))

    def _section_label(self, parent: Any, text: str, icon: str, row: int) -> ctk.CTkLabel:
        label = ctk.CTkLabel(parent, text=f"  {text}", font=ctk.CTkFont(size=19, weight="bold"), anchor="w", compound="left")
        label.grid(row=row, column=0, sticky="w", padx=16, pady=(15, 12))
        self._bind_icon(label, icon, 21)
        return label

    def _build_ui(self) -> None:
        self.sidebar = ctk.CTkFrame(self, width=205, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_rowconfigure(3, weight=1)

        self.brand_icon = ctk.CTkLabel(self.sidebar, text="", width=50, height=50)
        self.brand_icon.grid(row=0, column=0, padx=22, pady=(32, 8), sticky="w")
        self.brand_icon.configure(image=self._logo(48, self.colors["text"]))
        self.brand_label = ctk.CTkLabel(
            self.sidebar,
            text="Transcriptor de\nconocimiento de WV",
            font=ctk.CTkFont(size=17, weight="bold"),
            justify="left",
            anchor="w",
        )
        self.brand_label.grid(row=1, column=0, padx=22, sticky="w")
        self.brand_subtitle = ctk.CTkLabel(
            self.sidebar,
            text=(
                "Convierte videos y audios en conocimiento estructurado con "
                "hablantes, marcas de tiempo y evidencia visual."
            ),
            font=ctk.CTkFont(size=12),
            anchor="w",
            justify="left",
            wraplength=158,
        )
        self.brand_subtitle.grid(row=2, column=0, padx=22, pady=(8, 0), sticky="w")

        context_box = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        context_box.grid(row=3, column=0, padx=18, pady=18, sticky="new")
        ctk.CTkLabel(context_box, text="Integración con Windows", anchor="w").pack(fill="x", pady=(0, 7))
        ctk.CTkButton(context_box, text="Registrar menú contextual", height=32, command=self._register_context).pack(fill="x", pady=3)
        ctk.CTkButton(context_box, text="Quitar menú contextual", height=32, command=self._unregister_context, fg_color="transparent").pack(fill="x", pady=3)

        theme_box = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        theme_box.grid(row=4, column=0, padx=18, pady=(0, 12), sticky="ew")
        self.theme_icon = ctk.CTkLabel(theme_box, text="", width=24)
        self.theme_icon.pack(side="left", padx=(2, 5))
        self._bind_icon(self.theme_icon, "moon" if self.theme_mode == "dark" else "sun", 18, True)
        self.theme_text = ctk.CTkLabel(theme_box, text="Tema oscuro" if self.theme_mode == "dark" else "Tema claro", anchor="w")
        self.theme_text.pack(side="left", fill="x", expand=True)
        self.theme_switch = ctk.CTkSwitch(
            theme_box,
            text="",
            width=42,
            variable=self.theme_switch_var,
            command=self._toggle_theme,
        )
        self.theme_switch.pack(side="right")

        self.version_label = ctk.CTkLabel(self.sidebar, text=f"●   v{__version__}", font=ctk.CTkFont(size=12))
        self.version_label.grid(row=5, column=0, padx=22, pady=(0, 24), sticky="w")

        self.main = ctk.CTkFrame(self, corner_radius=0)
        self.main.grid(row=0, column=1, sticky="nsew")
        self.main.grid_rowconfigure(1, weight=1)
        self.main.grid_columnconfigure(0, weight=1)

        self.topbar = ctk.CTkFrame(self.main, height=58, corner_radius=0)
        self.topbar.grid(row=0, column=0, sticky="ew")
        self.topbar.grid_columnconfigure(0, weight=1)
        self.title_label = ctk.CTkLabel(
            self.topbar,
            text="  Transcriptor de conocimiento de WV",
            font=ctk.CTkFont(size=17, weight="bold"),
            anchor="w",
            compound="left",
        )
        self.title_label.grid(row=0, column=0, padx=20, pady=15, sticky="w")
        self.title_label.configure(image=self._logo(27, self.colors["text"]))
        self.compact_theme_button = ctk.CTkButton(
            self.topbar,
            text="",
            width=38,
            height=34,
            command=self._toggle_theme_from_button,
        )
        self._bind_icon(self.compact_theme_button, "moon" if self.theme_mode == "dark" else "sun", 17)
        self._tooltip(self.compact_theme_button, "Cambiar tema claro/oscuro")
        self.open_output_button = ctk.CTkButton(
            self.topbar,
            text="  Abrir salida",
            width=128,
            height=34,
            command=self._open_output,
            compound="left",
        )
        self.open_output_button.grid(row=0, column=2, padx=(6, 18), pady=12, sticky="e")
        self._bind_icon(self.open_output_button, "folder-open", 17)

        self.scroll = ctk.CTkScrollableFrame(self.main, corner_radius=0, fg_color="transparent")
        self.scroll.grid(row=1, column=0, sticky="nsew")
        self.scroll.grid_columnconfigure(0, weight=1)

        self.config_card = ctk.CTkFrame(self.scroll)
        self.config_card.grid(row=0, column=0, padx=18, pady=(16, 10), sticky="ew")
        self.config_card.grid_columnconfigure(0, weight=1)
        self._section_label(self.config_card, "Configuración", "gear", 0)
        self.config_open_output_button = ctk.CTkButton(
            self.config_card,
            text="  Abrir salida",
            width=126,
            height=34,
            command=self._open_output,
            compound="left",
            fg_color="transparent",
        )
        self.config_open_output_button.grid(row=0, column=1, padx=(0, 16), pady=(12, 8), sticky="e")
        self._bind_icon(self.config_open_output_button, "folder-open", 16)

        self.paths_container = ctk.CTkFrame(self.config_card, fg_color="transparent")
        self.paths_container.grid(row=1, column=0, padx=16, sticky="ew")
        self.paths_container.grid_columnconfigure(1, weight=1)
        self.video_path_widgets = self._make_path_row(
            self.paths_container,
            0,
            "Carpeta de medios",
            "folder-open",
            self.source_var,
            self._choose_source,
            "Seleccionar carpeta de videos y audios",
        )
        self.output_path_widgets = self._make_path_row(
            self.paths_container,
            1,
            "Carpeta de salida",
            "folder-open",
            self.output_var,
            self._choose_output,
            "Seleccionar carpeta de salida",
        )

        self.options_container = ctk.CTkFrame(self.config_card, fg_color="transparent")
        self.options_container.grid(row=2, column=0, padx=16, pady=(8, 0), sticky="ew")
        for column in range(4):
            self.options_container.grid_columnconfigure(column, weight=1, uniform="options")
        self.option_fields: list[ctk.CTkFrame] = []
        self.option_controls: list[Any] = []
        self.option_fields.append(self._make_option_menu("Idioma", "globe", self.language_var, list(LANGUAGES)))
        self.option_fields.append(self._make_option_menu("Modelo Whisper", "wave-square", self.model_var, list(MODELS)))
        self.option_fields.append(self._make_option_menu("Dispositivo", "desktop", self.device_var, list(DEVICES)))

        self.advanced_button = ctk.CTkButton(
            self.config_card,
            text="Opciones avanzadas",
            height=40,
            anchor="w",
            command=self._toggle_advanced,
            compound="left",
        )
        self.advanced_button.grid(row=3, column=0, padx=16, pady=(13, 13), sticky="ew")
        self._bind_icon(self.advanced_button, "sliders", 17, True)
        self.advanced_frame = ctk.CTkFrame(self.config_card, fg_color="transparent")
        ctk.CTkLabel(
            self.advanced_frame,
            text="Los modelos se leen exclusivamente desde la carpeta local models/. La app no requiere token ni conexión.",
            justify="left",
            wraplength=700,
        ).pack(anchor="w", padx=6, pady=(0, 12))

        self.process_card = ctk.CTkFrame(self.scroll)
        self.process_card.grid(row=1, column=0, padx=18, pady=(0, 18), sticky="ew")
        self.process_card.grid_columnconfigure(0, weight=1)
        self.process_header = ctk.CTkFrame(self.process_card, fg_color="transparent")
        self.process_header.grid(row=0, column=0, padx=16, pady=(13, 8), sticky="ew")
        self.process_header.grid_columnconfigure(0, weight=1)
        self.process_title = ctk.CTkLabel(
            self.process_header,
            text="  Proceso",
            font=ctk.CTkFont(size=19, weight="bold"),
            anchor="w",
            compound="left",
        )
        self.process_title.grid(row=0, column=0, sticky="w")
        self._bind_icon(self.process_title, "play", 19)
        self.cancel_button = ctk.CTkButton(
            self.process_header,
            text="Cancelar",
            width=105,
            height=38,
            command=self._cancel,
            compound="left",
        )
        self._bind_icon(self.cancel_button, "stop", 15)
        self.start_button = ctk.CTkButton(
            self.process_header,
            text="  Iniciar lote",
            width=150,
            height=40,
            command=self._start,
            font=ctk.CTkFont(size=14, weight="bold"),
            compound="left",
        )
        self.start_button.grid(row=0, column=2, sticky="e")
        self._bind_icon(self.start_button, "play", 16)

        self.status_frame = ctk.CTkFrame(self.process_card)
        self.status_frame.grid(row=1, column=0, padx=16, pady=(0, 8), sticky="ew")
        for column in range(3):
            self.status_frame.grid_columnconfigure(column, weight=1, uniform="status")
        self.file_metric = self._make_metric(self.status_frame, 0, "Archivo actual", "Sin iniciar")
        self.state_metric = self._make_metric(self.status_frame, 1, "Estado", "Listo")
        self.frames_metric = self._make_metric(self.status_frame, 2, "Salida", "Solo TXT")

        self.progress_content = ctk.CTkFrame(self.process_card, fg_color="transparent")
        self.progress_content.grid(row=2, column=0, padx=22, pady=(3, 7), sticky="ew")
        self.progress_content.grid_columnconfigure(0, weight=1)
        self.file_progress_label = ctk.CTkLabel(self.progress_content, text="Progreso del archivo", anchor="w")
        self.file_progress_label.grid(row=0, column=0, sticky="w")
        self.file_percent = ctk.CTkLabel(self.progress_content, text="0%", anchor="e")
        self.file_percent.grid(row=0, column=1, sticky="e")
        self.file_progress = ctk.CTkProgressBar(self.progress_content, height=9)
        self.file_progress.grid(row=1, column=0, columnspan=2, pady=(3, 9), sticky="ew")
        self.file_progress.set(0)
        self.overall_label = ctk.CTkLabel(self.progress_content, text="Progreso del lote · 0/0", anchor="w")
        self.overall_label.grid(row=2, column=0, sticky="w")
        self.overall_percent = ctk.CTkLabel(self.progress_content, text="0%", anchor="e")
        self.overall_percent.grid(row=2, column=1, sticky="e")
        self.overall_progress = ctk.CTkProgressBar(self.progress_content, height=9)
        self.overall_progress.grid(row=3, column=0, columnspan=2, pady=(3, 5), sticky="ew")
        self.overall_progress.set(0)

        self.log_header = ctk.CTkFrame(self.process_card, fg_color="transparent")
        self.log_header.grid(row=3, column=0, padx=20, pady=(2, 4), sticky="ew")
        self.log_header.grid_columnconfigure(0, weight=1)
        self.log_label = ctk.CTkLabel(self.log_header, text="  Registro", anchor="w", compound="left")
        self.log_label.grid(row=0, column=0, sticky="w")
        self._bind_icon(self.log_label, "list", 16, True)
        self.clear_log_button = ctk.CTkButton(
            self.log_header,
            text="",
            width=34,
            height=30,
            command=self._clear_log,
        )
        self.clear_log_button.grid(row=0, column=1, sticky="e")
        self._bind_icon(self.clear_log_button, "trash", 14, True)
        self._tooltip(self.clear_log_button, "Limpiar registro visible")
        self.log_text = ctk.CTkTextbox(self.process_card, height=180, wrap="word", font=ctk.CTkFont(family="Consolas", size=12))
        self.log_text.grid(row=4, column=0, padx=16, pady=(0, 16), sticky="ew")
        self.log_text.configure(state="disabled")

    def _make_path_row(
        self,
        parent: ctk.CTkFrame,
        row: int,
        label_text: str,
        icon: str,
        variable: ctk.StringVar,
        command: Callable[[], None],
        tooltip: str,
    ) -> tuple[Any, Any, Any]:
        label = ctk.CTkLabel(parent, text=f"  {label_text}", anchor="w", compound="left")
        label.grid(row=row, column=0, padx=(0, 12), pady=5, sticky="w")
        self._bind_icon(label, icon, 17, True)
        entry = ctk.CTkEntry(parent, textvariable=variable, height=38)
        entry.grid(row=row, column=1, pady=5, sticky="ew")
        button = ctk.CTkButton(parent, text="", width=40, height=38, command=command)
        button.grid(row=row, column=2, padx=(7, 0), pady=5)
        self._bind_icon(button, "folder-open", 16)
        self._tooltip(button, tooltip)
        return label, entry, button

    def _option_shell(self, title: str, icon: str) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.options_container, fg_color="transparent")
        label = ctk.CTkLabel(frame, text=f"  {title}", anchor="w", compound="left")
        label.pack(fill="x", pady=(0, 4))
        self._bind_icon(label, icon, 15, True)
        return frame

    def _make_option_entry(self, title: str, icon: str, variable: ctk.StringVar) -> ctk.CTkFrame:
        frame = self._option_shell(title, icon)
        control = ctk.CTkEntry(frame, textvariable=variable, height=36)
        control.pack(fill="x")
        self.option_controls.append(control)
        return frame

    def _make_option_switch(
        self,
        title: str,
        icon: str,
        variable: ctk.BooleanVar,
        command: Callable[[], None],
    ) -> ctk.CTkFrame:
        frame = self._option_shell(title, icon)
        control = ctk.CTkSwitch(frame, text="", variable=variable, command=command)
        control.pack(anchor="w", pady=(3, 0))
        self.option_controls.append(control)
        return frame

    def _make_option_menu(self, title: str, icon: str, variable: ctk.StringVar, values: list[str]) -> ctk.CTkFrame:
        frame = self._option_shell(title, icon)
        control = ctk.CTkOptionMenu(frame, variable=variable, values=values, height=36)
        control.pack(fill="x")
        self.option_controls.append(control)
        return frame

    def _make_metric(self, parent: ctk.CTkFrame, column: int, title: str, value: str) -> ctk.CTkLabel:
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.grid(row=0, column=column, padx=12, pady=10, sticky="ew")
        ctk.CTkLabel(frame, text=title, font=ctk.CTkFont(size=12), anchor="w").pack(fill="x")
        label = ctk.CTkLabel(frame, text=value, font=ctk.CTkFont(size=14, weight="bold"), anchor="w")
        label.pack(fill="x", pady=(2, 0))
        return label

    def _schedule_responsive_layout(self, event: Any) -> None:
        if event.widget is not self:
            return
        if self.resize_job:
            self.after_cancel(self.resize_job)
        self.resize_job = self.after(90, self._apply_responsive_layout)

    def _apply_responsive_layout(self) -> None:
        self.resize_job = None
        # CustomTkinter reports scaled Tk units on high-DPI Windows displays.
        # Convert back to effective window pixels before choosing breakpoints.
        width = self.winfo_width() / max(self._get_window_scaling(), 0.1)
        show_sidebar = width >= 1000
        mode = "wide" if width >= 1500 else ("medium" if width >= 800 else "narrow")
        if show_sidebar != self.sidebar_visible:
            self.sidebar_visible = show_sidebar
            if show_sidebar:
                self.sidebar.grid()
                self.grid_columnconfigure(0, weight=0, minsize=205)
                self.compact_theme_button.grid_remove()
                self.topbar.grid_remove()
                self.scroll.grid(row=0, column=0, rowspan=2, sticky="nsew")
                self.config_open_output_button.grid()
            else:
                self.sidebar.grid_remove()
                self.grid_columnconfigure(0, minsize=0)
                self.topbar.grid()
                self.scroll.grid(row=1, column=0, rowspan=1, sticky="nsew")
                self.compact_theme_button.grid(row=0, column=1, padx=(4, 0), pady=12)
                self.config_open_output_button.grid_remove()
        if mode == self.layout_mode:
            return
        self.layout_mode = mode
        self._layout_paths(mode == "narrow")
        self._layout_options(mode)
        self._layout_status(mode == "narrow")

    def _layout_paths(self, compact: bool) -> None:
        for widgets in (self.video_path_widgets, self.output_path_widgets):
            for widget in widgets:
                widget.grid_forget()
        self.paths_container.grid_columnconfigure(0, weight=0)
        self.paths_container.grid_columnconfigure(1, weight=1)
        self.paths_container.grid_columnconfigure(2, weight=0)
        if compact:
            for block, widgets in enumerate((self.video_path_widgets, self.output_path_widgets)):
                label, entry, button = widgets
                base = block * 2
                label.grid(row=base, column=0, columnspan=3, pady=(7, 1), sticky="w")
                entry.grid(row=base + 1, column=0, columnspan=2, pady=(0, 5), sticky="ew")
                button.grid(row=base + 1, column=2, padx=(7, 0), pady=(0, 5))
        else:
            for row, widgets in enumerate((self.video_path_widgets, self.output_path_widgets)):
                label, entry, button = widgets
                label.grid(row=row, column=0, padx=(0, 12), pady=5, sticky="w")
                entry.grid(row=row, column=1, pady=5, sticky="ew")
                button.grid(row=row, column=2, padx=(7, 0), pady=5)

    def _layout_options(self, mode: str) -> None:
        for frame in self.option_fields:
            frame.grid_forget()
        columns = {"wide": 4, "medium": 2, "narrow": 1}[mode]
        for column in range(4):
            self.options_container.grid_columnconfigure(
                column,
                weight=1 if column < columns else 0,
                uniform="options" if columns > 1 and column < columns else "",
                minsize=0,
            )
        for index, frame in enumerate(self.option_fields):
            frame.grid(
                row=index // columns,
                column=index % columns,
                padx=(0 if index % columns == 0 else 6, 6 if index % columns < columns - 1 else 0),
                pady=5,
                sticky="ew",
            )

    def _layout_status(self, compact: bool) -> None:
        metric_frames = [widget.master for widget in (self.file_metric, self.state_metric, self.frames_metric)]
        for frame in metric_frames:
            frame.grid_forget()
        if compact:
            for row, frame in enumerate(metric_frames):
                frame.grid(row=row, column=0, columnspan=3, padx=12, pady=(7, 2), sticky="ew")
        else:
            for column, frame in enumerate(metric_frames):
                frame.grid(row=0, column=column, padx=12, pady=10, sticky="ew")

    def _walk_widgets(self, parent: Any) -> list[Any]:
        widgets: list[Any] = []
        for child in parent.winfo_children():
            widgets.append(child)
            widgets.extend(self._walk_widgets(child))
        return widgets

    def _apply_palette(self) -> None:
        c = self.colors
        self.configure(fg_color=c["window"])
        self.sidebar.configure(fg_color=c["sidebar"])
        self.main.configure(fg_color=c["window"])
        self.topbar.configure(fg_color=c["sidebar"])
        self.scroll.configure(fg_color=c["window"])
        for card in (self.config_card, self.process_card, self.status_frame):
            card.configure(fg_color=c["surface"], border_color=c["border"], border_width=1)
        self.log_text.configure(fg_color=c["surface_alt"], border_color=c["border"], border_width=1, text_color=c["text"])
        for entry in (self.video_path_widgets[1], self.output_path_widgets[1]):
            entry.configure(fg_color=c["input"], border_color=c["border"], text_color=c["text"])
        for control in self.option_controls:
            if isinstance(control, ctk.CTkEntry):
                control.configure(fg_color=c["input"], border_color=c["border"], text_color=c["text"])
            elif isinstance(control, ctk.CTkOptionMenu):
                control.configure(
                    fg_color=c["input"],
                    button_color=c["input"],
                    button_hover_color=c["hover"],
                    text_color=c["text"],
                    dropdown_fg_color=c["surface"],
                    dropdown_hover_color=c["hover"],
                    dropdown_text_color=c["text"],
                )
            elif isinstance(control, ctk.CTkSwitch):
                control.configure(progress_color=c["accent"], fg_color=c["border"], button_color=c["text"], button_hover_color=c["muted"])
        for widget in (self.advanced_button, self.clear_log_button, self.compact_theme_button):
            widget.configure(fg_color="transparent", hover_color=c["hover"], text_color=c["text"])
        for widget in (self.open_output_button, self.config_open_output_button):
            widget.configure(fg_color="transparent", hover_color=c["hover"], text_color=c["text"])
        self.start_button.configure(fg_color=c["accent"], hover_color=c["accent_hover"], text_color="#FFFFFF")
        self.cancel_button.configure(fg_color="transparent", hover_color=c["hover"], border_width=1, border_color=c["border"], text_color=c["text"])
        for progress in (self.file_progress, self.overall_progress):
            progress.configure(progress_color=c["accent"], fg_color=c["border"])
        self.scroll._scrollbar.configure(
            button_color=c["border"],
            button_hover_color=c["muted"],
        )
        self.log_text.configure(
            scrollbar_button_color=c["border"],
            scrollbar_button_hover_color=c["muted"],
        )
        for widget in self._walk_widgets(self):
            if isinstance(widget, ctk.CTkLabel):
                widget.configure(text_color=c["text"])
        self.theme_switch.configure(
            progress_color=c["accent"],
            fg_color=c["border"],
            button_color=c["text"],
            button_hover_color=c["muted"],
        )
        self.version_label.configure(text_color=c["success"])
        self.brand_subtitle.configure(text_color=c["muted"])
        self._update_brand_logos(c["text"])
        for widget, name, size, muted in self.icon_bindings:
            if widget.winfo_exists():
                if widget in (self.theme_icon, self.compact_theme_button):
                    name = "moon" if self.theme_mode == "dark" else "sun"
                widget.configure(image=self._icon(name, size, muted))

    def _toggle_theme(self) -> None:
        target_mode = "dark" if self.theme_switch_var.get() else "light"
        if target_mode == self.theme_mode:
            return
        self.theme_mode = target_mode
        self.theme_text.configure(text="Tema oscuro" if target_mode == "dark" else "Tema claro")
        self._save_theme()
        self._apply_palette()

    def _toggle_theme_from_button(self) -> None:
        self.theme_switch_var.set(not self.theme_switch_var.get())
        self._toggle_theme()

    def _toggle_advanced(self) -> None:
        self.advanced_open = not self.advanced_open
        if self.advanced_open:
            self.advanced_frame.grid(row=4, column=0, padx=16, sticky="ew")
            self.advanced_button.configure(text="Ocultar opciones avanzadas")
        else:
            self.advanced_frame.grid_remove()
            self.advanced_button.configure(text="Opciones avanzadas")

    def _choose_source(self) -> None:
        selected = filedialog.askdirectory(title="Selecciona la carpeta de videos y audios")
        if selected:
            self.source_var.set(selected)
            if not self.output_var.get():
                self.output_var.set(str(Path(selected) / "resultados_transcripcion"))

    def _choose_output(self) -> None:
        selected = filedialog.askdirectory(title="Selecciona la carpeta de salida", mustexist=False)
        if selected:
            self.output_var.set(selected)

    def _register_context(self) -> None:
        try:
            register_context_menu()
            messagebox.showinfo("Windows", "Menú contextual registrado para este usuario.")
        except Exception as exc:
            messagebox.showerror("Windows", str(exc))

    def _unregister_context(self) -> None:
        try:
            unregister_context_menu()
            messagebox.showinfo("Windows", "Menú contextual eliminado.")
        except Exception as exc:
            messagebox.showerror("Windows", str(exc))

    def _existing_result_policy(self, config: AppConfig) -> str:
        if not config.output_dir.exists():
            return "replace"
        conflicts = [
            path for path in config.source_dir.iterdir()
            if path.is_file() and path.suffix.lower() in MEDIA_EXTENSIONS
            and (config.output_dir / f"{safe_name(path.stem)}.txt").exists()
        ]
        if not conflicts:
            return "replace"
        choice = messagebox.askyesnocancel(
            "Resultados existentes",
            f"Hay {len(conflicts)} resultado(s) en la carpeta de salida.\n\n"
            "Sí: omitir los existentes.\n"
            "No: reemplazarlos.\n"
            "Cancelar: crear copias numeradas.",
        )
        return "skip" if choice is True else ("replace" if choice is False else "copy")

    def _open_output(self) -> None:
        output = Path(self.output_var.get().strip())
        if not output.exists():
            messagebox.showinfo("Salida", "La carpeta de salida todavía no existe.")
            return
        os.startfile(output)

    def _start(self) -> None:
        if self.worker and self.worker.is_alive():
            return
        try:
            config = AppConfig(
                source_dir=Path(self.source_var.get().strip()),
                output_dir=Path(self.output_var.get().strip()),
                language=LANGUAGES[self.language_var.get()],
                model=MODELS[self.model_var.get()],
                device=DEVICES[self.device_var.get()],
            )
            self._save_theme()
            config.validate()
            config = AppConfig(
                source_dir=config.source_dir,
                output_dir=config.output_dir,
                extract_frames=config.extract_frames,
                frame_interval=config.frame_interval,
                language=config.language,
                model=config.model,
                device=config.device,
                existing_result=self._existing_result_policy(config),
            )
        except (ValueError, KeyError) as exc:
            messagebox.showerror("Configuración inválida", str(exc))
            return

        self.cancel_event.clear()
        self.start_button.configure(state="disabled", text="  Procesando...")
        self.cancel_button.grid(row=0, column=1, padx=(0, 8), sticky="e")
        self.file_progress.set(0)
        self.overall_progress.set(0)
        self.file_percent.configure(text="0%")
        self.overall_percent.configure(text="0%")
        self.frames_metric.configure(text="Solo TXT")
        self.state_metric.configure(text="Preparando")
        self._append_log("Iniciando lote...")

        def work() -> None:
            try:
                processor = BatchProcessor(config, self.events.put, self.cancel_event)
                summary = processor.run()
                self.events.put({"type": "done", "summary": summary})
            except Exception as exc:
                self.events.put({"type": "fatal", "message": str(exc)})

        self.worker = threading.Thread(target=work, name="batch-processor", daemon=True)
        self.worker.start()

    def _cancel(self) -> None:
        self.cancel_event.set()
        self.cancel_button.configure(state="disabled", text="Cancelando...")
        self.state_metric.configure(text="Cancelando")
        self._append_log("Cancelación solicitada.")

    def _drain_queue(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                kind = event.get("type")
                if kind == "log":
                    self._append_log(event.get("message", ""))
                elif kind == "file":
                    self.file_metric.configure(text=f"{event['index']}/{event['total']} · {event['name']}")
                    self.file_progress.set(0)
                    self.file_percent.configure(text="0%")
                    self.frames_metric.configure(text="Solo TXT")
                elif kind == "stage":
                    self.state_metric.configure(text=event.get("message", ""))
                    if "progress" in event:
                        self._set_file_progress(event["progress"])
                elif kind == "file_progress":
                    self._set_file_progress(event.get("value", 0))
                elif kind == "frames":
                    self.frames_metric.configure(text="Solo TXT")
                elif kind == "overall":
                    current, total = event.get("current", 0), event.get("total", 0)
                    percent = (current / total * 100) if total else 0
                    self.overall_label.configure(text=f"Progreso del lote · {current}/{total}")
                    self.overall_progress.set(percent / 100)
                    self.overall_percent.configure(text=f"{round(percent)}%")
                elif kind == "done":
                    self._finish(event["summary"])
                elif kind == "fatal":
                    self._fatal(event.get("message", "Error desconocido"))
        except queue.Empty:
            pass
        self.after(100, self._drain_queue)

    def _set_file_progress(self, value: float) -> None:
        value = max(0, min(100, value))
        self.file_progress.set(value / 100)
        self.file_percent.configure(text=f"{round(value)}%")

    def _append_log(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", message + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _reset_actions(self) -> None:
        self.start_button.configure(state="normal", text="  Iniciar lote")
        self.cancel_button.configure(state="normal", text="Cancelar")
        self.cancel_button.grid_remove()

    def _finish(self, summary: RunSummary) -> None:
        self._reset_actions()
        state = "Cancelado" if summary.cancelled else "Finalizado"
        self.state_metric.configure(text=state)
        message = (
            f"Total: {summary.total}\nCompletados: {summary.completed}\n"
            f"Omitidos: {summary.skipped}\nFallidos: {summary.failed}"
        )
        messagebox.showinfo(state, message)

    def _fatal(self, message: str) -> None:
        self._reset_actions()
        self.state_metric.configure(text="Error")
        self._append_log(f"ERROR FATAL: {message}")
        messagebox.showerror("No se pudo iniciar", message)

    def _on_close(self) -> None:
        if self.worker and self.worker.is_alive():
            if not messagebox.askyesno("Salir", "Hay un lote en ejecución. ¿Cancelar y cerrar?"):
                return
            self.cancel_event.set()
        self.destroy()
