"""Apply the clothes and bench update to the recipient's existing V12 files."""
from pathlib import Path
import re
import tempfile

from .cloth_motion_switch import _atomic
from .club_environment import runtime_update_lock
from .loose_ui import activate


PLAYER = "data/fifarna/lua/assets/player.lua"
PENDING = "ModCarrerMode/mods/cloth_motion/player.v12.pending"
MODULES = (b"bench_alignment\\bench_alignment_v7.dll",
           b"cloth_motion\\cloth_motion.dll", b"server16_overlay\\cgfs16_overlay.dll")


def module_list(data):
    bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
    newline = b"\r\n" if b"\r\n" in data else b"\n"
    seen = set()
    rows = []
    for row in data[len(bom):].splitlines(keepends=True):
        key = row.strip().lower().replace(b"/", b"\\")
        if re.fullmatch(rb"bench_alignment\\bench_alignment(?:_v\d+)?\.dll", key):
            key = MODULES[0]
        if key not in MODULES:
            rows.append(row)
        elif key not in seen:
            rows.append(row if row.strip().lower().replace(b"/", b"\\") == key else key + newline)
            seen.add(key)
    result = b"".join(rows)
    for key in MODULES:
        if key not in seen:
            if result and not result.endswith((b"\r", b"\n")):
                result += newline
            result += key + newline
    return bom + result


def player_fit(original, template):
    block = re.search(rb"(?ms)^\t-- CLOTH_MOTION_BEGIN\r?\n.*?^\t-- CLOTH_MOTION_END\r?$", template)
    if not block or template.count(b"CLOTH_MOTION_BEGIN") != 2:
        raise ValueError("O arquivo da física de roupas no ZIP está incompleto.")
    if original is None:
        return template
    marker = block[0].replace(b"\r", b"")
    if b"CLOTH_MOTION_BEGIN" in original:
        if original.replace(b"\r", b"").count(marker) != 2:
            raise ValueError("O ajuste de uniforme em player.lua está incompleto.")
        return original
    newline = b"\r\n" if b"\r\n" in original else b"\n"
    pattern = rb"(?m)^([ \t]*db\.player\[idx\]\.jerseyfit\s*=\s*getKitFit\([^\r\n]+\)\r?\n)"
    patched, count = re.subn(pattern, lambda m: m[0] + marker.replace(b"\n", newline) + newline, original)
    if count != 2:
        raise ValueError("O player.lua desta instalação não tem as duas configurações de uniforme do FIFA Friends V12.")
    return patched


def prepare(game):
    game = Path(game)
    pending = game / PENDING
    if not pending.is_file():
        return
    with runtime_update_lock(pending):
        if not pending.is_file():
            return
        mods = game / "ModCarrerMode/mods"
        for name in MODULES:
            if not (mods / name.decode("ascii").replace("\\", "/")).is_file():
                raise FileNotFoundError("Extraia todo o ZIP na pasta do FIFA 16.")
        player = game / PLAYER
        manifest = mods / "enabled.txt"
        old_lua = player.read_bytes() if player.exists() else None
        old_list = manifest.read_bytes() if manifest.exists() else None
        changes = [(player, old_lua, player_fit(old_lua, pending.read_bytes())),
                   (manifest, old_list, module_list(old_list or b""))]
        changes = [row for row in changes if row[1] != row[2]]
        backups = game / "ModCarrerMode/backups"
        if changes:
            backups.mkdir(parents=True, exist_ok=True)
            backup = Path(tempfile.mkdtemp(prefix="roupas-banco-", dir=backups))
            for path, old, _ in changes:
                if old is not None:
                    (backup / path.name).write_bytes(old)
        applied = []
        try:
            for path, old, new in changes:
                path.parent.mkdir(parents=True, exist_ok=True)
                _atomic(path, new)
                applied.append((path, old))
            result = activate(game, targets={PLAYER})
            if result["status"] != "ready" or not result["entries"]:
                raise ValueError("Confira o data_startup.big do FIFA Friends V12 e abra o Server16 com o jogo fechado.")
        except Exception:
            for path, old in reversed(applied):
                if old is None:
                    path.unlink()
                else:
                    _atomic(path, old)
            raise
        pending.unlink()
