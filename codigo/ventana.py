"""Integración con Windows: título/ícono de consola, notificaciones, mutex y cola de trabajos."""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import time
from pathlib import Path

from . import configuracion as C

IS_WIN = os.name == "nt"


# ---------------------------------------------------------------- consola

def set_title(text: str) -> None:
    if IS_WIN:
        try:
            ctypes.windll.kernel32.SetConsoleTitleW(text)
        except Exception:
            pass


def set_window_icon() -> None:
    """Logo en barra de título y de tareas (requiere ventana clásica conhost)."""
    if not IS_WIN or not C.ICON_PATH.exists():
        return
    try:
        u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
        k32.GetConsoleWindow.restype = ctypes.c_void_p
        u32.LoadImageW.restype = ctypes.c_void_p
        u32.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        u32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        hwnd = k32.GetConsoleWindow()
        if not hwnd:
            return
        for which, size in ((0, 16), (1, 32)):  # ICON_SMALL, ICON_BIG
            h = u32.LoadImageW(None, str(C.ICON_PATH), 1, size, size, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
            if h:
                u32.SendMessageW(hwnd, 0x80, which, h)  # WM_SETICON
    except Exception:
        pass


def notify(title: str, message: str) -> None:
    """Notificación nativa (toast) con el nombre y logo de la app."""
    if not IS_WIN:
        return
    t, m = title.replace("'", "''"), message.replace("'", "''")
    ps = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime] > $null;"
        "$x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
        f"$n = $x.GetElementsByTagName('text'); $n.Item(0).AppendChild($x.CreateTextNode('{t}')) > $null;"
        f"$n.Item(1).AppendChild($x.CreateTextNode('{m}')) > $null;"
        f"$aid = '{C.AUMID}';"
        f"if (-not (Test-Path 'HKCU:\\Software\\Classes\\AppUserModelId\\{C.AUMID}')) "
        "{ $aid = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe' };"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($aid).Show([Windows.UI.Notifications.ToastNotification]::new($x))"
    )
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], creationflags=0x08000000)
    except Exception:
        pass


def disable_power_throttling() -> None:
    """Evita que Windows 11 (EcoQoS) mande el proceso a los núcleos de eficiencia
    cuando su ventana no está en primer plano: la transcripción iría hasta 2x más lenta."""
    if not IS_WIN:
        return
    try:
        class PPTS(ctypes.Structure):
            _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong), ("StateMask", ctypes.c_ulong)]

        PROCESS_POWER_THROTTLING_EXECUTION_SPEED = 0x1
        state = PPTS(1, PROCESS_POWER_THROTTLING_EXECUTION_SPEED, 0)  # control=velocidad, estado=0 (desactivado)
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong]
        k.SetProcessInformation(k.GetCurrentProcess(), 4, ctypes.byref(state), ctypes.sizeof(state))  # ProcessPowerThrottling
    except Exception:
        pass


# ---------------------------------------------------------------- barra de tareas

_TB = {"obj": None, "failed": False}
TB_NONE, TB_NORMAL, TB_ERROR = 0, 2, 4  # TBPF_NOPROGRESS, TBPF_NORMAL, TBPF_ERROR


def _taskbar():
    """ITaskbarList4 (COM) para pintar el progreso en el botón de la ventana. None si no se puede."""
    if _TB["obj"] is not None or _TB["failed"] or not IS_WIN:
        return _TB["obj"]
    try:
        from ctypes import POINTER, WINFUNCTYPE, byref, c_int, c_long, c_ulonglong, c_void_p, cast

        k = ctypes.windll.kernel32
        k.GetConsoleWindow.restype = c_void_p
        hwnd = k.GetConsoleWindow()
        if not hwnd:
            raise OSError("sin ventana de consola")
        ole = ctypes.windll.ole32
        ole.CoInitialize(None)
        clsid = _GUID.parse("56fdf344-fd6d-11d0-958a-006097c9a090")  # CLSID_TaskbarList
        iid = _GUID.parse("c43dc798-95d1-4bea-9030-bb99e2983a1a")    # IID_ITaskbarList4 (incluye la 3)
        ptr = c_void_p()
        if ole.CoCreateInstance(byref(clsid), None, 1, byref(iid), byref(ptr)) != 0 or not ptr:
            raise OSError("CoCreateInstance")
        vt = cast(ptr, POINTER(POINTER(c_void_p)))[0]
        WINFUNCTYPE(c_long, c_void_p)(vt[3])(ptr)  # HrInit
        value = WINFUNCTYPE(c_long, c_void_p, c_void_p, c_ulonglong, c_ulonglong)(vt[9])  # SetProgressValue
        state = WINFUNCTYPE(c_long, c_void_p, c_void_p, c_int)(vt[10])                    # SetProgressState
        _TB["obj"] = (ptr, hwnd, value, state)
    except Exception as e:
        _TB["failed"] = True
        _TB["error"] = repr(e)
    return _TB["obj"]


def taskbar_progress(frac: float) -> None:
    tb = _taskbar()
    if tb:
        ptr, hwnd, value, _ = tb
        try:
            value(ptr, hwnd, int(max(0.0, min(frac, 1.0)) * 1000), 1000)
        except Exception:
            pass


def taskbar_state(st: int) -> None:
    tb = _taskbar()
    if tb:
        ptr, hwnd, _, state = tb
        try:
            state(ptr, hwnd, st)
        except Exception:
            pass


def free_ram_gb() -> float | None:
    if not IS_WIN:
        return None
    try:
        class MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        m = MS()
        m.dwLength = ctypes.sizeof(MS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.ullAvailPhys / 2**30
    except Exception:
        return None


# ---------------------------------------------------------------- modo de energía

class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort),
                ("Data3", ctypes.c_ushort), ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, s: str) -> "_GUID":
        import uuid

        b = uuid.UUID(s).bytes_le
        return cls.from_buffer_copy(b)

    def __str__(self) -> str:
        import uuid

        return str(uuid.UUID(bytes_le=bytes(self)))


BEST_PERFORMANCE = "ded574b5-45a0-4f42-8737-46345c09c238"  # «Máximo rendimiento» de Configuración
POWER_STATE = C.QUEUE_DIR.parent / "modo_energia.json"


def _overlay_get() -> str | None:
    g = _GUID()
    if ctypes.windll.powrprof.PowerGetEffectiveOverlayScheme(ctypes.byref(g)) != 0:
        return None
    return str(g)


def _overlay_set(guid: str) -> bool:
    return ctypes.windll.powrprof.PowerSetActiveOverlayScheme(_GUID.parse(guid)) == 0


class PerformanceMode:
    """Pone «Máximo rendimiento» solo mientras se transcribe y deja el modo anterior al salir.

    El modo anterior se guarda en disco: si la ventana se cerró a la fuerza, el siguiente
    arranque lo restaura (restore_leftover). También evita que el equipo se suspenda."""

    def __init__(self):
        self.previous: str | None = None

    def __enter__(self):
        if not IS_WIN:
            return self
        try:
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
            cur = _overlay_get()
            if cur and cur != BEST_PERFORMANCE and _overlay_set(BEST_PERFORMANCE):
                self.previous = cur
                POWER_STATE.parent.mkdir(parents=True, exist_ok=True)
                POWER_STATE.write_text(json.dumps({"anterior": cur}), encoding="utf-8")
        except Exception:
            pass
        return self

    def __exit__(self, *exc):
        if not IS_WIN:
            return False
        try:
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)  # ES_CONTINUOUS: vuelve a lo normal
            if self.previous:
                _overlay_set(self.previous)
            POWER_STATE.unlink(missing_ok=True)
        except Exception:
            pass
        return False


def restore_leftover_power_mode() -> None:
    """Si una ejecución anterior se cortó con «Máximo rendimiento» puesto, restaura el modo de antes."""
    if not IS_WIN or not POWER_STATE.exists():
        return
    try:
        prev = json.loads(POWER_STATE.read_text(encoding="utf-8")).get("anterior")
        if prev and _overlay_get() == BEST_PERFORMANCE:
            _overlay_set(prev)
        POWER_STATE.unlink(missing_ok=True)
    except Exception:
        pass


# ---------------------------------------------------------------- mutex

class Mutex:
    """Mutex con nombre: garantiza un solo proceso trabajador."""

    def __init__(self, name: str = C.LEADER_MUTEX):
        self.handle = None
        self.owned = False
        if IS_WIN:
            k = ctypes.windll.kernel32
            k.CreateMutexW.restype = ctypes.c_void_p
            k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            k.ReleaseMutex.argtypes = [ctypes.c_void_p]
            k.CloseHandle.argtypes = [ctypes.c_void_p]
            self.k = k
            self.handle = k.CreateMutexW(None, False, name)

    def try_acquire(self) -> bool:
        if not self.handle:
            self.owned = True
            return True
        r = self.k.WaitForSingleObject(self.handle, 0)
        self.owned = r in (0, 0x80)  # WAIT_OBJECT_0, WAIT_ABANDONED
        return self.owned

    def release(self) -> None:
        if self.handle and self.owned:
            self.k.ReleaseMutex(self.handle)
        self.owned = False

    def close(self) -> None:
        self.release()
        if self.handle:
            self.k.CloseHandle(self.handle)
            self.handle = None


# ---------------------------------------------------------------- cola

def enqueue(files: list[Path], mode: str) -> None:
    """Escribe un trabajo en la cola (atómico: .tmp -> .json)."""
    C.QUEUE_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{time.time_ns()}-{os.getpid()}"
    tmp = C.QUEUE_DIR / f"{name}.tmp"
    tmp.write_text(json.dumps({"mode": mode, "files": [str(f) for f in files]}), encoding="utf-8")
    tmp.replace(C.QUEUE_DIR / f"{name}.json")


def dequeue_all() -> list[tuple[Path, str]]:
    """Saca todos los trabajos pendientes, en orden de llegada."""
    if not C.QUEUE_DIR.exists():
        return []
    items: list[tuple[Path, str]] = []
    for job in sorted(C.QUEUE_DIR.glob("*.json")):
        try:
            data = json.loads(job.read_text(encoding="utf-8"))
            job.unlink()
        except (OSError, ValueError):
            continue
        items += [(Path(f), data.get("mode", "texto")) for f in data.get("files", [])]
    return items


SPAWN_MARKER = C.QUEUE_DIR / "ventana.iniciando"


def claim_spawn(stale_s: float = 30.0) -> bool:
    """Solo un lanzamiento abre la ventana cuando el Explorador lanza varios a la vez."""
    C.QUEUE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        if SPAWN_MARKER.exists() and time.time() - SPAWN_MARKER.stat().st_mtime > stale_s:
            SPAWN_MARKER.unlink()  # marcador huérfano (la ventana nunca arrancó)
        fd = os.open(SPAWN_MARKER, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
        return True
    except OSError:
        return False


def clear_spawn() -> None:
    try:
        SPAWN_MARKER.unlink()
    except OSError:
        pass


def spawn_worker(python_exe: Path, script: Path) -> None:
    """Abre la ventana trabajadora (conhost clásico, para poder mostrar el logo)."""
    conhost = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "conhost.exe"
    args = [str(python_exe), str(script), "--worker"]
    if conhost.exists():
        args = [str(conhost)] + args
    subprocess.Popen(args, cwd=str(C.ROOT), creationflags=0x00000010)  # CREATE_NEW_CONSOLE
