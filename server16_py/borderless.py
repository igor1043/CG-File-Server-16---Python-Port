"""Apply the windowed display mode when FIFA is launched from Server16."""

from __future__ import annotations

import ctypes
import os
import re
import tempfile
import time
import tkinter as tk
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path
from tkinter import ttk


_SETTING = "BORDERLESS"
_WINDOW_PROPERTY = "Server16.Borderless"
_FULLSCREEN = re.compile(rb"(?im)^([ \t]*(?:\xef\xbb\xbf)?FULLSCREEN[ \t]*=[ \t]*)([01])(?=[ \t]*(?:[;#]|\r?$))")
_GWL_STYLE = -16
_GWL_EXSTYLE = -20
_WINDOW_FRAME = 0x00C40000  # WS_CAPTION | WS_THICKFRAME
_EXTENDED_FRAME = 0x00020301  # WS_EX_DLGMODALFRAME | WINDOWEDGE | CLIENTEDGE | STATICEDGE
_POSITION_FLAGS = 0x0034  # SWP_FRAMECHANGED | SWP_NOACTIVATE | SWP_NOZORDER
_WINDOW_CALLBACK = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


class _MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("monitor", wintypes.RECT),
        ("work_area", wintypes.RECT),
        ("flags", wintypes.DWORD),
    ]


def _replace_fullscreen(data: bytes, value: bytes) -> bytes:
    updated, count = _FULLSCREEN.subn(lambda match: match[1] + value, data)
    if count != 1:
        raise ValueError("Expected exactly one FULLSCREEN setting in fifasetup.ini")
    return updated


def _atomic_write(path: Path, data: bytes) -> None:
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", delete=False) as file:
            temporary = Path(file.name)
            file.write(data)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _display_config_path() -> Path:
    documents = ctypes.create_unicode_buffer(32768)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, documents) != 0:
        raise OSError("Could not locate the Windows Documents folder")
    return Path(documents.value) / "FIFA 16" / "fifasetup.ini"


class _DisplayConfig:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.backup = path.with_name("fifasetup.server16-borderless")

    def prepare(self) -> None:
        data = self.path.read_bytes()
        windowed = _replace_fullscreen(data, b"0")
        if data != windowed:
            # Record the previous mode before replacing the profile. A later
            # launch can recover it even if the server was stopped abruptly.
            with self.backup.open("xb") as file:
                file.write(b"1")
            _atomic_write(self.path, windowed)

    def restore(self) -> None:
        if not self.backup.is_file():
            return
        if self.backup.read_bytes() != b"1":
            raise ValueError("Invalid Server16 display mode backup")
        data = self.path.read_bytes()
        restored = _replace_fullscreen(data, b"1")
        if restored != data:
            _atomic_write(self.path, restored)
        self.backup.unlink()


class _GameWindow:
    def __init__(self, user32) -> None:
        self.api = user32
        bindings = (
            ("EnumWindows", wintypes.BOOL, _WINDOW_CALLBACK, wintypes.LPARAM),
            ("IsWindowVisible", wintypes.BOOL, wintypes.HWND),
            ("IsIconic", wintypes.BOOL, wintypes.HWND),
            ("GetWindow", wintypes.HWND, wintypes.HWND, wintypes.UINT),
            ("GetClassNameW", ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int),
            ("GetWindowThreadProcessId", wintypes.DWORD, wintypes.HWND, ctypes.POINTER(wintypes.DWORD)),
            ("GetWindowRect", wintypes.BOOL, wintypes.HWND, ctypes.POINTER(wintypes.RECT)),
            ("GetWindowLongW", ctypes.c_long, wintypes.HWND, ctypes.c_int),
            ("SetWindowLongW", ctypes.c_long, wintypes.HWND, ctypes.c_int, ctypes.c_long),
            ("MonitorFromWindow", wintypes.HMONITOR, wintypes.HWND, wintypes.DWORD),
            ("GetMonitorInfoW", wintypes.BOOL, wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo)),
            ("SetWindowPos", wintypes.BOOL, wintypes.HWND, wintypes.HWND, *([ctypes.c_int] * 4), wintypes.UINT),
            ("GetPropW", wintypes.HANDLE, wintypes.HWND, wintypes.LPCWSTR),
            ("SetPropW", wintypes.BOOL, wintypes.HWND, wintypes.LPCWSTR, wintypes.HANDLE),
        )
        for name, result, *args in bindings:
            function = getattr(self.api, name)
            function.restype, function.argtypes = result, args
        self.set_dpi = getattr(self.api, "SetThreadDpiAwarenessContext", None)
        if self.set_dpi:
            self.set_dpi.argtypes = [wintypes.HANDLE]
            self.set_dpi.restype = wintypes.HANDLE

    def find(self, pid: int) -> int:
        matches = []

        @_WINDOW_CALLBACK
        def visit(hwnd, _):
            owner = wintypes.DWORD()
            self.api.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value != pid or not self.api.IsWindowVisible(hwnd):
                return True
            if self.api.IsIconic(hwnd) or self.api.GetWindow(hwnd, 4):  # GW_OWNER
                return True
            class_name = ctypes.create_unicode_buffer(256)
            self.api.GetClassNameW(hwnd, class_name, len(class_name))
            if class_name.value == "#32770":
                return True
            rect = wintypes.RECT()
            if self.api.GetWindowRect(hwnd, ctypes.byref(rect)):
                width, height = rect.right - rect.left, rect.bottom - rect.top
                if width >= 320 and height >= 200:
                    matches.append((width * height, hwnd))
            return True

        self.api.EnumWindows(visit, 0)
        return max(matches, default=(0, 0))[1]

    def applied_to(self, hwnd: int) -> bool:
        return bool(hwnd and self.api.GetPropW(hwnd, _WINDOW_PROPERTY))

    def _set_style(self, hwnd: int, index: int, value: int) -> None:
        ctypes.set_last_error(0)
        previous = self.api.SetWindowLongW(hwnd, index, value)
        if previous == 0 and ctypes.get_last_error():
            raise ctypes.WinError(ctypes.get_last_error())

    def _position(self, hwnd: int, rect: wintypes.RECT) -> None:
        if not self.api.SetWindowPos(
            hwnd, None, rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top,
            _POSITION_FLAGS,
        ):
            raise ctypes.WinError(ctypes.get_last_error())

    @contextmanager
    def _physical_coordinates(self):
        previous_dpi = self.set_dpi(wintypes.HANDLE(-4)) if self.set_dpi else None
        try:
            yield
        finally:
            if previous_dpi:
                self.set_dpi(previous_dpi)

    def _bounds(self, hwnd: int) -> tuple[wintypes.RECT, wintypes.RECT]:
        rect = wintypes.RECT()
        monitor = _MonitorInfo(ctypes.sizeof(_MonitorInfo))
        current = self.api.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        if not self.api.GetMonitorInfoW(current, ctypes.byref(monitor)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not self.api.GetWindowRect(hwnd, ctypes.byref(rect)):
            raise ctypes.WinError(ctypes.get_last_error())
        return rect, monitor.monitor

    def has_borderless_layout(self, hwnd: int) -> bool:
        if not self.applied_to(hwnd):
            return False
        with self._physical_coordinates():
            rect, monitor = self._bounds(hwnd)
            return (not self.api.GetWindowLongW(hwnd, _GWL_STYLE) & _WINDOW_FRAME
                    and not self.api.GetWindowLongW(hwnd, _GWL_EXSTYLE) & _EXTENDED_FRAME
                    and (rect.left, rect.top, rect.right, rect.bottom)
                    == (monitor.left, monitor.top, monitor.right, monitor.bottom))

    def apply(self, hwnd: int) -> None:
        with self._physical_coordinates():
            rect, monitor = self._bounds(hwnd)
            style = self.api.GetWindowLongW(hwnd, _GWL_STYLE)
            ex_style = self.api.GetWindowLongW(hwnd, _GWL_EXSTYLE)
            self._set_style(hwnd, _GWL_STYLE, style & ~_WINDOW_FRAME)
            try:
                self._set_style(hwnd, _GWL_EXSTYLE, ex_style & ~_EXTENDED_FRAME)
                self._position(hwnd, monitor)
                if not self.api.SetPropW(hwnd, _WINDOW_PROPERTY, 1):
                    raise ctypes.WinError(ctypes.get_last_error())
            except OSError:
                self._set_style(hwnd, _GWL_STYLE, style)
                self._set_style(hwnd, _GWL_EXSTYLE, ex_style)
                self._position(hwnd, rect)
                raise


class Borderless:
    def __init__(self, app, parent) -> None:
        self.app = app
        # Use separate bindings from the overlay, which uses its own RECT type.
        self.window = _GameWindow(ctypes.WinDLL("user32", use_last_error=True))
        self.enabled = tk.BooleanVar(master=app, value=app.settings.data.get(_SETTING) is True)
        self.control = ttk.Checkbutton(
            parent, variable=self.enabled, style="Switch.TCheckbutton",
            command=self._save,
        )
        self.localize()
        self.config: _DisplayConfig | None = None
        self.timer: str | None = None
        self.candidate = 0
        self.applied = False
        self.last_window_error: str | None = None

    def localize(self) -> None:
        self.control.configure(text=self.app.tr("module.borderless"))

    def _save(self) -> None:
        previous = self.app.settings.data.get(_SETTING, False)
        self.app.settings.data[_SETTING] = self.enabled.get()
        try:
            self.app.settings.save()
        except OSError as exc:
            self.app.settings.data[_SETTING] = previous
            self.enabled.set(previous is True)
            self.app.log("Borderless preference could not be saved", exc)

    def protects(self, hwnd: int) -> bool:
        return self.timer is not None or self.window.applied_to(hwnd)

    def launch(self, start):
        try:
            config = _DisplayConfig(_display_config_path())
            config.restore()
            if self.enabled.get():
                self.config = config
                config.prepare()
        except (OSError, ValueError) as exc:
            self.app.log("Borderless could not prepare FIFA's windowed mode", exc)
            self.close()
        try:
            process = start()
        except OSError:
            self.close()
            raise
        if self.config is not None:
            self.candidate = 0
            self.applied = False
            self.last_window_error = None
            deadline = time.monotonic() + 90
            self.timer = self.app.after(500, self._poll, process, deadline)
        return process

    def _poll(self, process, deadline: float) -> None:
        self.timer = None
        if process.poll() is not None or (not self.applied and time.monotonic() >= deadline):
            if not self.applied:
                self.app.log("Borderless did not find a FIFA game window")
            self.close()
            return
        hwnd = self.window.find(process.pid)
        if hwnd and hwnd == self.candidate:
            try:
                if not self.window.has_borderless_layout(hwnd):
                    self.window.apply(hwnd)
                    self.app.log("Borderless applied to FIFA on its current monitor")
                self.applied = True
                self.last_window_error = None
            except OSError as exc:
                if str(exc) != self.last_window_error:
                    self.app.log("Borderless could not adjust the FIFA window", exc)
                    self.last_window_error = str(exc)
        self.candidate = hwnd
        self.timer = self.app.after(1000 if self.applied else 500, self._poll, process, deadline)

    def close(self) -> None:
        if self.timer is not None:
            self.app.after_cancel(self.timer)
            self.timer = None
        if self.config is not None:
            try:
                self.config.restore()
            except (OSError, ValueError) as exc:
                self.app.log("Borderless could not restore FIFA's display setting", exc)
            finally:
                self.config = None
