"""Discover compatible league DDS files without a hardcoded league catalog.

One small index and a reserved UI data field change only when IDs change.
A shared file-only monitor prepares them before the game starts; it performs
no database queries, image conversions, RAM access, or growing session logs.
"""
from __future__ import annotations

import configparser
import hashlib
import os
from pathlib import Path
import re
import struct
import threading
import time

from .competition_icons import atomic_write

FOLDER = Path('data/ui/imgAssets/backgroundleague')
INDEX = FOLDER / 'index.txt'
CONFIG = Path('ModCarrerMode/config/league_backgrounds.ini')
MAX_FILES = 1000
NAME = re.compile(r'(0|[1-9][0-9]{0,6})\.dds', re.IGNORECASE)
SLOT_PREFIX = b'@S16BGL2@|'
SLOT_SUFFIX = b'@END_S16BGL2@'
SLOT_SIZE = 8192
SCREEN = Path('data/ui/game/screens/playnow/selectteam.big')


def encode_slots(ids):
    numbers = sorted({int(value) for value in ids if 0 <= int(value) < 10000000})
    body = ('|'.join(map(str, numbers)) + ('|' if numbers else '')).encode('ascii')
    capacity = SLOT_SIZE-len(SLOT_PREFIX)-len(SLOT_SUFFIX)
    if len(numbers) > MAX_FILES or len(body) > capacity:
        raise ValueError('League ID table exceeds reserved capacity')
    return SLOT_PREFIX + body + b'.'*(capacity-len(body)) + SLOT_SUFFIX


def slot_position(raw):
    at = raw.find(SLOT_PREFIX)
    if at < 0 or raw.find(SLOT_PREFIX,at+1) >= 0:
        return None
    if raw[at+SLOT_SIZE-len(SLOT_SUFFIX):at+SLOT_SIZE] != SLOT_SUFFIX:
        return None
    return at


def structural_digest(raw):
    at=slot_position(raw)
    if at is None:return None
    return hashlib.sha256(raw[:at]+encode_slots(())+raw[at+SLOT_SIZE:]).hexdigest()


def compatible_header(header, size):
    """Accept the supported flat, single-level legacy DDS layouts."""
    if len(header) != 128 or header[:4] != b'DDS ':
        return False
    word = lambda at: struct.unpack_from('<I', header, at)[0]
    if (word(4) != 124 or word(12) != 1024 or word(16) != 2048
            or word(28) not in (0, 1)
            or word(76) != 32 or word(108) != 0x1000 or word(112) != 0):
        return False
    if header[84:88] == b'DXT5':
        # Some exporters record one level explicitly and write depth=1
        # without DDSD_DEPTH for a flat texture. The block layout is identical.
        flags = word(8)
        valid_flags = flags == 0x81007 or (flags == 0xA1007 and word(28) == 1)
        return (valid_flags and word(24) in (0, 1) and word(20) == 2097152
                and word(80) == 4 and word(88) == 0 and size == 2097280)
    return (word(8) == 0x100f and word(24) == 0 and word(20) == 8192 and word(80) == 0x41
            and word(84) == 0 and word(88) == 32
            and tuple(word(at) for at in (92, 96, 100, 104))
                == (0x00ff0000, 0x0000ff00, 0x000000ff, 0xff000000)
            and size == 8388736)


class DirectoryPublisher:
    def __init__(self, game, clock=time.monotonic):
        self.game = Path(game)
        self.clock = clock
        self.next_check = 0.0
        self.cache = {}
        self.last = None
        self._lock = threading.Lock()
        self._ui_stamp = None
        self._ui_revision = None

    def _prepare_screen(self, ids, revision):
        path=self.game/SCREEN
        try:
            stat=path.stat();stamp=(stat.st_size,stat.st_mtime_ns)
        except OSError:
            return False
        if revision==self._ui_revision and stamp==self._ui_stamp:
            return False
        raw=path.read_bytes();at=slot_position(raw)
        if at is None:
            self._ui_stamp=stamp;self._ui_revision=revision
            return False
        slot=encode_slots(ids)
        changed=raw[at:at+SLOT_SIZE]!=slot
        if changed:
            revised=raw[:at]+slot+raw[at+SLOT_SIZE:]
            assert len(revised)==len(raw) and structural_digest(revised)==structural_digest(raw)
            atomic_write(path,revised)
            stat=path.stat();stamp=(stat.st_size,stat.st_mtime_ns)
        self._ui_stamp=stamp;self._ui_revision=revision
        return changed

    def _enabled(self):
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read(self.game / CONFIG, encoding='utf-8-sig')
            return parser.getboolean('league_files', 'enabled', fallback=True)
        except (OSError, ValueError, configparser.Error):
            return False

    def publish(self, force=False):
        if not self._lock.acquire(blocking=False):
            return False
        try:
            return self._publish(force)
        finally:
            self._lock.release()

    def _publish(self, force=False):
        now = self.clock()
        if not force and now < self.next_check:
            return False
        self.next_check = now + 1.0
        folder = self.game / FOLDER
        # Windows may coalesce directory timestamps across quick add/remove
        # operations. Enumerate names once per second; cached per-file size/
        # mtime avoids re-reading any unchanged DDS data.
        enabled = self._enabled()
        files = []
        if enabled and folder.is_dir():
            with os.scandir(folder) as entries:
                for entry in entries:
                    match = NAME.fullmatch(entry.name)
                    if match and entry.is_file(follow_symlinks=False):
                        files.append((int(match[1]), Path(entry.path)))
                        if len(files) >= MAX_FILES:
                            break
        available, cache = [], {}
        for ident, path in sorted(files):
            try:
                stat = path.stat()
                signature = (stat.st_size, stat.st_mtime_ns)
                previous = self.cache.get(path.name)
                if previous and previous[0] == signature:
                    valid = previous[1]
                else:
                    with path.open('rb') as stream:
                        valid = compatible_header(stream.read(128), stat.st_size)
                cache[path.name] = (signature, valid)
                if valid:
                    available.append(ident)
            except OSError:
                continue
        self.cache = cache
        ids = sorted(set(available))
        revision = hashlib.sha256(','.join(map(str, ids)).encode('ascii')).hexdigest()[:16]
        screen_changed = self._prepare_screen(ids, revision+str(int(enabled)))
        content = ('schema=1&enabled=' + str(int(enabled)) + '&revision=' + revision
                   + ''.join('&l' + str(ident) + '=1' for ident in ids)).encode('ascii')
        target = self.game / INDEX
        if content == self.last and target.is_file():
            return screen_changed
        # Also avoid rewriting a shipped index at each Server16 startup.
        if target.is_file() and target.read_bytes() == content:
            self.last = content
            return screen_changed
        atomic_write(target, content)
        self.last = content
        return True


_publishers = {}
_publishers_lock = threading.Lock()
_monitor = None


def get_publisher(game):
    key=os.path.normcase(str(Path(game).resolve()))
    with _publishers_lock:
        if key not in _publishers:
            if len(_publishers)>=4:
                _publishers.pop(next(iter(_publishers)))
            _publishers[key]=DirectoryPublisher(game)
        return _publishers[key]


def prepare_game(game):
    """Prepare the installed selector and enable its loose UI on this PC."""
    from .loose_ui import activate

    root = Path(game)
    selector = root / SCREEN
    if not selector.is_file() or slot_position(selector.read_bytes()) is None:
        return {'status': 'package_missing'}
    get_publisher(root).publish(force=True)
    targets = {SCREEN.as_posix(), 'data/ui/game/screens/playnow/kickoffhub.big'}
    return activate(root, targets=targets)


def start_monitor(game):
    """Startup hook: prepare the screen before FIFA opens; watch only files."""
    global _monitor
    publisher=get_publisher(game)
    try:
        prepare_game(game)
    except (OSError, ValueError):
        # The league artwork is optional. An unavailable or incompatible
        # local index must never prevent the normal launcher from opening.
        pass
    with _publishers_lock:
        if _monitor is not None:return
        def run():
            while True:
                with _publishers_lock:publishers=list(_publishers.values())
                for current in publishers:
                    try:current.publish()
                    except (OSError,ValueError):pass
                time.sleep(1.0)
        _monitor=threading.Thread(target=run,name='Server16 league image files',daemon=True)
        _monitor.start()
