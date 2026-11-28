"""One path contract shared by the game server and Narration Studio.

The FIFA-facing layout intentionally stays simple:
    <game root>/Narrations/<narrator>/profile.npack

An editable snapshot and managed imported audio may also live in each
narrator's Studio subdirectory. The shared original-game catalogue and the
external source-audio libraries remain beside the editor. Only profile.json,
the referenced native package, narrator metadata and portrait are loaded by
the game server.
"""
from __future__ import annotations

from pathlib import Path
import json


def narration_root(game_root: str | Path) -> Path:
    return Path(game_root).expanduser().resolve() / "Narrations"


def profile_directory(game_root: str | Path, name: str) -> Path:
    """Return a narrator's install directory, rejecting path traversal."""
    name = str(name).strip()
    if (
        not name
        or name in {".", ".."}
        or name.endswith((".", " "))
        or any(char in name for char in '\\/:*?"<>|')
    ):
        raise ValueError("Nome de narrador inválido.")
    return narration_root(game_root) / name


def profile_directories(root: str | Path) -> list[Path]:
    """List only installable narrator folders; ignore workspace/cache files."""
    root = Path(root)
    if not root.is_dir():
        return []
    selected = None
    selection = root / 'selector_profiles.json'
    if selection.is_file():
        try:
            names = json.loads(selection.read_text(encoding='utf-8-sig'))['profiles']
            if not isinstance(names, list) or any(not isinstance(name, str) for name in names):
                raise ValueError('Lista de narradores inválida')
            selected = {name.casefold() for name in names}
        except (OSError, ValueError, KeyError, TypeError):
            # A damaged selection must not expose archived test profiles.
            selected = {'tiago leifert'}
    return sorted(
        (
            child
            for child in root.iterdir()
            if (selected is None or child.name.casefold() in selected)
            and child.is_dir() and (child / "profile.json").is_file()
        ),
        key=lambda child: child.name.casefold(),
    )
