from __future__ import annotations

import os
import sys
import winreg
from pathlib import Path

from .core import MEDIA_EXTENSIONS


MENU_KEY = r"Software\Classes\SystemFileAssociations"
MENU_NAME = "TranscriptorWV"
MENU_LABEL = "Transcribir con TranscriptorWV"


def _command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}" --transcribe "%1"'
    app = Path(__file__).resolve().parent.parent / "app.py"
    return f'"{Path(sys.executable).resolve()}" "{app}" --transcribe "%1"'


def _set_value(root: int, path: str, name: str, value: str) -> None:
    with winreg.CreateKeyEx(root, path, 0, winreg.KEY_WRITE) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)


def register_context_menu() -> None:
    if os.name != "nt":
        raise RuntimeError("El menú contextual solo está disponible en Windows.")
    command = _command()
    for extension in sorted(MEDIA_EXTENSIONS):
        root = f"{MENU_KEY}\\{extension}\\shell\\{MENU_NAME}"
        _set_value(winreg.HKEY_CURRENT_USER, root, "MUIVerb", MENU_LABEL)
        _set_value(winreg.HKEY_CURRENT_USER, root, "Icon", str(Path(sys.executable).resolve()))
        _set_value(winreg.HKEY_CURRENT_USER, root + r"\command", "", command)


def unregister_context_menu() -> None:
    if os.name != "nt":
        return
    for extension in sorted(MEDIA_EXTENSIONS):
        path = f"{MENU_KEY}\\{extension}\\shell\\{MENU_NAME}"
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path + r"\command")
        except FileNotFoundError:
            pass
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
        except FileNotFoundError:
            pass
