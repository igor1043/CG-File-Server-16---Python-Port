"""Build identity and preferences, independent of the executable's filename."""
from pathlib import Path
import ctypes
from ctypes import wintypes
import hashlib
import os
import json


class InstanceAlreadyRunning(RuntimeError):
    pass


class ControllerLease:
    """One dashboard may write a game's assets; helper processes do not use this."""
    def __init__(self, root):
        key=hashlib.sha256(str(Path(root).resolve()).casefold().encode('utf8')).hexdigest()
        self.kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        self.kernel.CreateMutexW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR]
        self.kernel.CreateMutexW.restype=wintypes.HANDLE
        self.kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        ctypes.set_last_error(0)
        self.handle=self.kernel.CreateMutexW(None,False,'Local\\Server16Controller-'+key)
        error=ctypes.get_last_error()
        if not self.handle:
            raise ctypes.WinError(error)
        if error==183:
            self.close()
            raise InstanceAlreadyRunning('Já existe um Server16 aberto para esta pasta. Feche-o antes de trocar de edição.')

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle=None


def preferences(root):
    from . import EDITION_ID
    target=Path(root)/'runtime/editions'/EDITION_ID/'settings.json'
    if not target.exists():
        legacy=Path(root)/'runtime/settings.json'
        target.parent.mkdir(parents=True,exist_ok=True)
        if legacy.is_file():
            temporary=target.with_suffix('.tmp')
            try:
                data=json.loads(legacy.read_text(encoding='utf8'))
                if not isinstance(data,dict):data={}
            except (OSError,ValueError):data={}
            data['KEEP_OPEN_ON_GAME_CLOSE']=True
            temporary.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
            os.replace(temporary,target)
    return target


def activate(root):
    """Called before Popen, never change edition while FIFA is running."""
    from . import EDITION_ID, EDITION_NAME, HELPER_EXECUTABLE
    root=Path(root)
    path=root/'ModCarrerMode/config/edition.ini'
    path.parent.mkdir(parents=True,exist_ok=True)
    data=f'[edition]\nid={EDITION_ID}\nname={EDITION_NAME}\nhelper_executable={HELPER_EXECUTABLE}\n'.encode('utf8')
    if not path.exists() or path.read_bytes()!=data:
        temporary=path.with_suffix('.tmp');temporary.write_bytes(data);os.replace(temporary,path)
    # Selections remain saved. Only the generated routes are edition-specific.
    if EDITION_ID=='v12':
        for name,table in (('nets','Server16NetProfiles'),('pitch','Server16PitchProfiles')):
            route=root/f'data/fifarna/lua/assets/server16_{name}.lua'
            if route.is_file():
                data=(table+' = {}\n').encode('ascii')
                if route.read_bytes()!=data:
                    temporary=route.with_suffix('.tmp');temporary.write_bytes(data);os.replace(temporary,route)
