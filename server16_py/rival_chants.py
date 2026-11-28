from __future__ import annotations

from pathlib import Path

from .derby_rules import CHANTS_SECTION, assignments, fixture_teams


class RivalChants:
    """Optional Support pool; playback and match lifecycle remain in ChantsRuntime."""

    CHANCE = 0.25

    def __init__(self, app):
        self.app = app
        self.context = None
        self.cache = {}
        self.failed = set()

    def _sync(self):
        context = (getattr(self.app, '_kickoff_generation', 0),
                   getattr(self.app, 'HID', ''), getattr(self.app, 'AID', ''),
                   getattr(self.app, 'TOURNAME', ''),
                   str(getattr(self.app, 'exedir', '')))
        if context != self.context:
            self.context = context
            self.cache.clear()
            self.failed.clear()

    def _tracks(self, folder: Path, under: Path) -> tuple[Path, ...]:
        try:
            stamp = folder.stat().st_mtime_ns
            cached = self.cache.get(folder)
            if cached is None or cached[0] != stamp:
                root = folder.resolve()
                if not root.is_relative_to(under.resolve()):
                    return ()
                tracks = tuple(sorted(p for p in folder.glob('*.mp3')
                    if p.is_file() and p.stat().st_size > 0
                    and not p.name.casefold().endswith('.original.mp3')
                    and p.resolve().parent == root))
                self.cache[folder] = (stamp, tracks)
            return tuple(p for p in self.cache[folder][1] if p not in self.failed)
        except OSError:
            return ()

    def tracks(self, support: Path, opponent) -> tuple[Path, ...]:
        self._sync()
        tokens = str(opponent or '').split()
        team_id = tokens[0] if tokens else ''
        if not team_id.isascii() or not team_id.isdecimal():
            return ()
        return self._tracks(support / 'Rivals' / team_id, support)

    def _derby_candidates(self, opponent, away, last_track):
        home, visitor = fixture_teams(self.app)
        team, other = (visitor, home) if away else (home, visitor)
        if not team or other != str(opponent):
            return []
        game = getattr(self.app, 'exedir', None)
        if game is None:
            return []
        root = Path(game) / 'FSW' / 'Chants' / 'Derbies'
        for _, group in assignments(self.app, CHANTS_SECTION):
            if '/' in group or '\\' in group or ':' in group or group in {'.', '..'}:
                continue
            candidates = [p for p in self._tracks(root / group / team, root) if p != last_track]
            if candidates:
                return candidates
        return []

    def pick(self, support, opponent, last_track=None, *, away=False):
        self._sync()
        candidates = self._derby_candidates(opponent, away, last_track)
        if not candidates:
            candidates = [p for p in self.tracks(support, opponent) if p != last_track]
        if not candidates or self.app._chants_rng.random() >= self.CHANCE:
            return None
        return self.app._chants_rng.choice(candidates)

    def reject(self, track):
        self._sync()
        self.failed.add(track)
