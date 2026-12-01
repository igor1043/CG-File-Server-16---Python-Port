from __future__ import annotations

from pathlib import Path

from .ini_file import SessionIniFile


STADIUM_SECTION = "DerbyStadium"
CHANTS_SECTION = "DerbyChants"


def settings_for(app, section: str):
    settings = getattr(app, "settings_ini", None)
    game = getattr(app, "exedir", None)
    if section not in (STADIUM_SECTION, CHANTS_SECTION) or game is None:
        return settings
    path = Path(game) / "FSW" / "derbies.ini"
    if not path.is_file():
        return settings
    cached = getattr(app, "_derby_settings_ini", None)
    if cached is None or cached.path != path:
        cached = app._derby_settings_ini = SessionIniFile(path)
    return cached


def _match_id(value, *, allow_zero=False) -> str:
    value = str(value).strip()
    if not value.isascii() or not value.isdecimal() or len(value) > 10:
        return ""
    number = int(value)
    return str(number) if int(not allow_zero) <= number < 4294967295 else ""


def fixture_teams(app) -> tuple[str, str]:
    return _match_id(getattr(app, "HID", "")), _match_id(getattr(app, "AID", ""))


def assignments(app, section: str):
    """Yield the exact competition rule followed by the ordered fixture rule."""
    settings = settings_for(app, section)
    home, away = fixture_teams(app)
    if settings is None or not home or not away or home == away:
        return
    pair = f"{home}vs{away}"
    competition = _match_id(getattr(app, "TOURNAME", ""), allow_zero=True)
    keys = (f"{competition}.{pair}", pair) if competition else (pair,)
    for key in keys:
        value = settings.read(key, section)
        if value:
            yield key, value
