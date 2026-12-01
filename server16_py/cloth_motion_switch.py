"""Persistent pre-launch switch for the optional native cloth module."""
from pathlib import Path
import os
import re
import ctypes

SCENES = ((1, "Jogo ao vivo"), (2, "Cenas e replays da transmissão"), (4, "Replay instantâneo"))
ALL_SCENES = 7

MODULE = "cloth_motion/cloth_motion.dll"

def _atomic(path: Path, data: bytes) -> None:
    temporary=path.with_name(path.name+f".cloth-switch-{os.getpid()}.tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary,path)
    finally:
        if temporary.exists():temporary.unlink()

def _section(text: str):
    start=re.search(r"(?mi)^\s*\[cloth_motion\][^\r\n]*(?:\r?\n|$)",text)
    if not start:return None
    end=re.search(r"(?m)^\s*\[",text[start.end():])
    return start.end(),start.end()+end.start() if end else len(text)

def _ini_enabled(data: bytes) -> bool:
    text=data.decode("utf-8-sig");section=_section(text)
    if not section:return False
    value=re.search(r"(?mi)^\s*enabled\s*=\s*([^;#\r\n]+)",text[section[0]:section[1]])
    return bool(value and value[1].strip()=="1")

def _ini_update(data: bytes, enabled: bool) -> bytes:
    bom=data.startswith(b"\xef\xbb\xbf");text=data.decode("utf-8-sig");section=_section(text)
    if not section:raise ValueError("A configuração da física de roupas não contém a seção cloth_motion.")
    newline="\r\n" if "\r\n" in text else "\n"
    body=text[section[0]:section[1]]
    pattern=r"(?mi)^([ \t]*enabled[ \t]*=[ \t]*)[^\r\n]*"
    if re.search(pattern,body):body=re.sub(pattern,lambda m:m[1]+("1" if enabled else "0"),body)
    else:body=f"enabled={int(enabled)}{newline}"+body
    result=(text[:section[0]]+body+text[section[1]:]).encode("utf-8")
    return (b"\xef\xbb\xbf" if bom else b"")+result

class ClothMotionSwitch:
    def __init__(self,game_directory):
        self.mods=Path(game_directory)/"ModCarrerMode"/"mods"
        self.list_path=self.mods/"enabled.txt"
        self.ini_path=self.mods/"cloth_motion"/"cloth_motion.ini"
        self.dll_path=self.mods/"cloth_motion"/"cloth_motion.dll"
        self.state_path=self.mods/"cloth_motion"/"runtime_state.txt"

    @property
    def scope_path(self):
        return self.ini_path.with_name("scope.ini")

    def scene_mask(self):
        try:
            raw = self.scope_path.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            return ALL_SCENES
        section = _section(raw)
        body = raw[slice(*section)] if section else ""
        value = re.search(r"(?mi)^[ \t]*scene_mask[ \t]*=[ \t]*([0-7])[ \t]*$", body)
        if value:
            return int(value[1])
        legacy = re.search(r"(?mi)^[ \t]*replay_only[ \t]*=[ \t]*1[ \t]*$", body)
        return 6 if legacy else ALL_SCENES

    def set_options(self, *, master=None, changed=0, values=0):
        from .club_environment import runtime_update_lock

        if not self.available():
            raise FileNotFoundError("Módulo de física de roupas indisponível.")
        if (changed | values) & ~ALL_SCENES:
            raise ValueError("Seleção de cenas inválida.")
        with runtime_update_lock(self.scope_path):
            old_mask = self.scene_mask()
            new_mask = (old_mask & ~changed) | (values & changed)
            if new_mask != old_mask:
                before = self.scope_path.read_bytes() if self.scope_path.exists() else None
                payload = f"[cloth_motion]\r\nscene_mask={new_mask}\r\n".encode("ascii")
                _atomic(self.scope_path, payload)
            try:
                if master is not None and self.enabled() != master:
                    self.set_enabled(master)
            except Exception:
                if new_mask != old_mask:
                    if before is None:
                        self.scope_path.unlink()
                    else:
                        _atomic(self.scope_path, before)
                raise

    @classmethod
    def add_scope_menu(cls, app, parent, enabled):
        import tkinter as tk
        from tkinter import ttk, messagebox

        labels = {
            "pt": ("Quando aplicar", *(label for _, label in SCENES)),
            "en": ("Apply during", "Live gameplay", "Broadcast scenes and replays", "Instant replay"),
            "es": ("Cuándo aplicar", "Juego en vivo", "Escenas y repeticiones de TV", "Repetición instantánea"),
        }
        choices = [tk.BooleanVar(master=parent) for _ in SCENES]
        button = ttk.Menubutton(parent)
        menu = tk.Menu(button, tearoff=False)

        def language():
            return labels.get(str(app.settings.language).lower().split("-")[0], labels["en"])

        def switch():
            return cls(getattr(app, "exedir", app.base_dir))

        def refresh(*_):
            mask = switch().scene_mask()
            for (bit, _), choice in zip(SCENES, choices):
                choice.set(bool(mask & bit))
            button.configure(text=f"{language()[0]} · {mask.bit_count()}/3")
            if enabled.get():
                app.cloth_physics_note.grid_remove()
                button.grid(row=8, column=0, columnspan=2, padx=6, pady=(0,4), sticky="w")
            else:
                button.grid_remove()
                app.cloth_physics_note.grid()

        def save(bit, choice):
            try:
                switch().set_options(changed=bit, values=bit if choice.get() else 0)
            except (ValueError, OSError) as exc:
                messagebox.showerror(app.tr("module.cloth_physics"), str(exc), parent=app)
            refresh()

        def populate():
            refresh()
            menu.delete(0, "end")
            for (bit, _), choice, label in zip(SCENES, choices, language()[1:]):
                menu.add_checkbutton(label=label, variable=choice, command=lambda b=bit,c=choice: save(b,c))

        menu.configure(postcommand=populate)
        button.configure(menu=menu)
        enabled.trace_add("write", refresh)
        refresh()

    def available(self) -> bool:
        return self.dll_path.is_file() and self.ini_path.is_file() and self.list_path.is_file()

    def live_enabled(self, pid=None, now=None):
        """Confirmed native mode, or None for a missing/stale/other session."""
        try:
            fields=self.state_path.read_text(encoding='ascii').split()
            if len(fields)!=4 or fields[0]!='CM1':return None
            owner,stamp,value=map(int,fields[1:])
            if owner<=0 or value not in (0,1) or (pid is not None and owner!=pid):return None
            if now is None:
                clock=ctypes.windll.kernel32.GetTickCount64;clock.restype=ctypes.c_ulonglong
                now=clock()
            if not 0<=int(now)-stamp<=3000:return None
            return bool(value)
        except (OSError,ValueError,AttributeError,UnicodeError):return None

    def enabled(self) -> bool:
        try:
            present=any(row.strip().replace(b"\\",b"/").lower()==MODULE.encode() for row in self.list_path.read_bytes().splitlines())
            return present and self.dll_path.is_file() and _ini_enabled(self.ini_path.read_bytes())
        except (OSError,UnicodeError):return False

    def set_enabled(self,enabled: bool) -> None:
        # Keep unrelated modules byte-for-byte, including comments and order.
        before=self.list_path.read_bytes()
        if enabled and not self.dll_path.is_file():raise FileNotFoundError("O módulo de física de roupas não está instalado nesta pasta do FIFA.")
        ini_before=self.ini_path.read_bytes() if self.ini_path.exists() else None
        if enabled and ini_before is None:raise FileNotFoundError("A configuração da física de roupas não foi encontrada.")
        newline=b"\r\n" if b"\r\n" in before else b"\n"
        after=b"".join(row for row in before.splitlines(keepends=True) if row.strip().replace(b"\\",b"/").lower()!=MODULE.encode())
        # Keep the small native control bridge available when simulation is
        # off, so the user can turn physics back on during the same match.
        if self.dll_path.is_file() and ini_before is not None:
            after+=(b"" if not after or after.endswith(b"\n") else newline)+MODULE.replace("/","\\").encode()+newline
        ini_after=_ini_update(ini_before,enabled) if ini_before is not None else None
        changed=[]
        try:
            for path,old,new in [(self.ini_path,ini_before,ini_after),(self.list_path,before,after)]:
                if new is not None and new!=old:
                    _atomic(path,new);changed.append((path,old))
        except Exception:
            for path,old in reversed(changed):_atomic(path,old)
            raise
