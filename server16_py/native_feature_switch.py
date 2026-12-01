"""Small persistent switches for native features owned by the shared mod host."""
from pathlib import Path
import os
import re
from threading import Lock

_ultrawide_lock = Lock()

class NativeFeatureSwitch:
    feature = ''
    module = ''
    def __init__(self, game_directory):
        self.mods = Path(game_directory) / 'ModCarrerMode' / 'mods'
        self.ini = self.mods / self.feature / (self.feature + '.ini')
    def available(self):
        return self.ini.is_file() and (self.mods / self.module).is_file()
    def enabled(self):
        try:
            text = self.ini.read_text(encoding='utf-8-sig')
            section = re.search(r'(?mis)^\s*\[' + re.escape(self.feature) + r'\]\s*\n(.*?)(?=^\s*\[|\Z)', text)
            value = re.search(r'(?mi)^\s*enabled\s*=\s*([01])\s*(?:[;#].*)?$', section[1]) if section else None
            return bool(self.available() and value and value[1] == '1')
        except (OSError, UnicodeError):
            return False
    def set_enabled(self, enabled):
        if not self.available():
            raise FileNotFoundError('O recurso não está instalado nesta pasta do FIFA.')
        data = self.ini.read_bytes()
        text = data.decode('utf-8-sig')
        section = re.search(r'(?mis)(^\s*\[' + re.escape(self.feature) + r'\][^\r\n]*\r?\n)(.*?)(?=^\s*\[|\Z)', text)
        if not section:
            raise ValueError('Configuração do recurso não encontrada.')
        body = section[2]
        pattern = r'(?mi)^([ \t]*enabled[ \t]*=[ \t]*)[01]([^\r\n]*)'
        if not re.search(pattern, body):
            raise ValueError('Configuração enabled não encontrada.')
        body = re.sub(pattern, lambda m: m[1] + str(int(bool(enabled))) + m[2], body)
        output = (text[:section.start(2)] + body + text[section.end(2):]).encode('utf-8')
        if data.startswith(b'\xef\xbb\xbf'):output = b'\xef\xbb\xbf' + output
        temporary = self.ini.with_name(self.ini.name + f'.{os.getpid()}.tmp')
        try:
            temporary.write_bytes(output)
            os.replace(temporary, self.ini)
        finally:
            if temporary.exists():temporary.unlink()

class UltrawideSwitch(NativeFeatureSwitch):
    feature = 'ultrawide'
    module = 'server16_overlay/cgfs16_overlay.dll'

    def sync_background(self):
        from .ultrawide_background import apply_background
        with _ultrawide_lock:
            return apply_background(self.mods.parent.parent, self.enabled())

    def set_enabled(self, enabled):
        from .ultrawide_background import apply_background
        setter = super().set_enabled
        with _ultrawide_lock:
            apply_background(self.mods.parent.parent, enabled, commit=lambda: setter(enabled))

class LowDrivenShotSwitch(NativeFeatureSwitch):
    feature = 'low_driven_shot'
    module = 'low_driven_shot/low_driven_shot.dll'

class VarOpeningSwitch(NativeFeatureSwitch):
    """Only the pre-match VAR room cut; keep reviews and other scenes intact."""
    feature = 'var_opening'
    module = 'extra_scenes/extra_scenes.dll'

    def __init__(self, game_directory):
        super().__init__(game_directory)
        self.ini = self.mods.parent / 'config' / 'extra_scenes.ini'

    def available(self):
        return (self.mods / self.module).is_file() and (self.mods / 'server16_overlay/cgfs16_overlay.dll').is_file()

    def _document(self):
        data = self.ini.read_bytes() if self.ini.exists() else b''
        encoding = 'utf-8-sig' if data.startswith(b'\xef\xbb\xbf') else 'utf-8'
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            return data.decode('cp1252'), 'cp1252'

    def enabled(self):
        try:
            text, _ = self._document()
            section = re.search(r'(?mis)^\s*\[var_opening\][^\r\n]*(?:\r?\n|$)(.*?)(?=^\s*\[|\Z)', text)
            value = re.search(r'(?mi)^[ \t]*enabled[ \t]*=[ \t]*1[ \t]*(?:[;#][^\r\n]*)?\r?$', section[1]) if section else None
            return bool(self.available() and value)
        except (OSError, UnicodeError):
            return False

    def set_enabled(self, enabled):
        if not self.available():
            raise FileNotFoundError('O módulo da abertura do VAR não está instalado nesta pasta do FIFA.')
        text, encoding = self._document()
        newline = '\r\n' if '\r\n' in text else '\n'
        section = re.search(r'(?mis)^\s*\[var_opening\][^\r\n]*(?:\r?\n|$)(.*?)(?=^\s*\[|\Z)', text)
        value = str(int(bool(enabled)))
        if section:
            body = section[1]
            key = r'(?mi)^([ \t]*enabled[ \t]*=[ \t]*)[01]([^\r\n]*)'
            if re.search(key, body):
                body = re.sub(key, lambda m: m[1] + value + m[2], body)
            else:
                if re.search(r'(?mi)^[ \t]*enabled[ \t]*=', body):
                    raise ValueError('O valor enabled da abertura do VAR deve ser 0 ou 1.')
                body = 'enabled=' + value + newline + body
            text = text[:section.start(1)] + body + text[section.end(1):]
        else:
            text += (newline if text and not text.endswith(('\r', '\n')) else '') + '[var_opening]' + newline + 'enabled=' + value + newline
        self.ini.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.ini.with_name(self.ini.name + f'.{os.getpid()}.tmp')
        try:
            temporary.write_bytes(text.encode(encoding))
            os.replace(temporary, self.ini)
        finally:
            if temporary.exists(): temporary.unlink()


class DynamicBroadcastSwitch(NativeFeatureSwitch):
    feature = 'dynamic_broadcast'
    module = 'dynamic_broadcast/dynamic_broadcast.dll'
