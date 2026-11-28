"""Publish configured adboards before FIFA loads its native sponsor tables."""

from __future__ import annotations

import configparser
import hashlib
import json
import msvcrt
from pathlib import Path
import re
import struct

from .adboards_catalog import BIG_DIR, DB_PATH, META_PATH, FifaDatabase, compile_entries, enable_server_digital_slots, load_catalog, without_managed_links
from .file_tools import copy_asset_file
from .stadium_transaction import StadiumAssetTransaction


CONFIG = Path('FSW/Adboards/adboard.ini')
STATE = Path('ModCarrerMode/runtime/adboards/state.json')
BASE = STATE.with_name('base.db')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_digest(path):
    if not path.is_file():
        return None
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def publish(game, root, ini, log, is_running, *, enabled=True):
    database = root / DB_PATH
    metadata = root / META_PATH
    state_file = root / STATE
    previous = json.loads(state_file.read_text(encoding='utf8')) if state_file.is_file() else {}
    current = database.read_bytes()
    current_hash = digest(current)
    base = current
    if previous.get('compiled') == current_hash and previous.get('base') != current_hash:
        base = (root / BASE).read_bytes()
        if digest(base) != previous['base']:
            raise ValueError('A cópia-base dos anúncios não corresponde ao último banco validado.')
    original = FifaDatabase(root, database_bytes=base, include_all_tables=True)
    managed=previous.get('managed',previous.get('registered',[]))
    catalog, sources, pending = load_catalog(ini, game=game, db=original, require_assets=True) if enabled and ini.is_file() else ([], {}, [])
    for warning in pending:
        log('Placas animadas · ' + warning)
    missing_shared = bool(previous.get('registered')) and any(warning.startswith('Geral:') for warning in pending)
    pending_teams = {warning.split(':', 1)[0] + ':' for warning in pending}
    active_pairs = {(team, name.casefold()) for team, name, _ in catalog}
    missing_registered = any(f'Time {team}:' in pending_teams and (team, name.casefold()) not in active_pairs
                             for team, name, _, _ in previous.get('registered', []))
    if previous.get('compiled') == current_hash and (missing_shared or missing_registered):
        result = {}
        for team, name, _, _ in previous['registered']:
            result.setdefault(str(team), []).append(name)
        log('Placas animadas · mantendo a preparação anterior enquanto faltam arquivos.')
        return result

    owned = previous.get('owned', {})
    active = {}
    replacements = {}
    for filename, source in sources.items():
        target = root / BIG_DIR / filename
        expected = file_digest(source)
        existing = file_digest(target)
        if expected is None:
            raise ValueError(f'O arquivo mudou durante a preparação: {source}')
        if existing == expected:
            if owned.get(filename) == existing:
                active[filename] = existing
            continue
        if target.exists() and (existing is None or owned.get(filename) != existing):
            raise ValueError(f'{target.name} já existe com outro conteúdo. Use um nome único para o novo anúncio.')
        replacements[BIG_DIR / filename] = (source, expected, existing)
        active[filename] = expected

    layout_hash = digest(json.dumps(catalog, ensure_ascii=True).encode('ascii'))
    if not enabled:
        compiled,registered=without_managed_links(original,metadata,managed),[]
    elif (previous.get('enabled',True) and current_hash == previous.get('compiled') and digest(base) == previous.get('base')
            and layout_hash == previous.get('catalog') and file_digest(metadata) == previous.get('metadata')):
        compiled = enable_server_digital_slots(current, root, metadata) if catalog else current
        registered = previous['registered']
    else:
        compiled, _, registered = compile_entries(original, root, metadata, catalog) if catalog else (base, {}, [])

    registered_by_team = {}
    for team, name, _, _ in registered:
        registered_by_team.setdefault(str(team), []).append(name)

    base_names = {f"adboard_{row['name'].casefold()}.big" for row in original.rows('sponsors', ['name'])}
    removals = {
        BIG_DIR / filename: old for filename, old in owned.items()
        if re.fullmatch(r'adboard_[a-z0-9_]+\.big', filename) and filename not in active
        and filename not in sources and filename not in base_names and file_digest(root / BIG_DIR / filename) == old
    }
    state = {'base': digest(base), 'compiled': digest(compiled), 'catalog': layout_hash,
             'metadata': file_digest(metadata), 'owned': active, 'registered': registered}
    tracked={(row[0],row[1].casefold()):row for row in [*managed,*registered]}
    state.update(enabled=enabled,managed=list(tracked.values()))
    # JSON stores lists so an unchanged catalog stays on the cached path.
    packed = json.dumps(state, ensure_ascii=True, separators=(',', ':')).encode('ascii')
    if not replacements and not removals and compiled == current and state_file.is_file() and state_file.read_bytes() == packed:
        return registered_by_team
    if not catalog and not previous:
        return registered_by_team

    transaction = StadiumAssetTransaction(root, log)
    expected_files = {DB_PATH: current_hash, **{p: v[2] for p, v in replacements.items()}, **removals}

    def validate():
        if is_running():
            raise RuntimeError('O FIFA abriu durante a preparação das placas.')

    try:
        for relative, (source, expected, _) in replacements.items():
            prepared = transaction.stage / relative
            prepared.parent.mkdir(parents=True, exist_ok=True)
            copy_asset_file(source, prepared)
            if file_digest(prepared) != expected:
                raise ValueError(f'O arquivo mudou durante a preparação: {source}')
        generated = {STATE: packed}
        if compiled != current:
            generated[DB_PATH] = compiled
        if compiled != base and file_digest(root / BASE) != state['base']:
            generated[BASE] = base
        for relative, content in generated.items():
            prepared = transaction.stage / relative
            prepared.parent.mkdir(parents=True, exist_ok=True)
            prepared.write_bytes(content)
        if any(file_digest(root / path) != expected for path, expected in expected_files.items()):
            raise ValueError('Um arquivo dos anúncios mudou durante a preparação. Tente abrir o FIFA novamente.')
        transaction.commit(set(removals), validate)
    except Exception:
        transaction.rollback()
        raise
    transaction.accept()
    log(f'Placas personalizadas {"ativadas" if enabled else "desativadas"} · {len(registered_by_team)} time(s), {len(registered)} vínculo(s), {len(replacements)} BIG atualizado(s).')
    return registered_by_team


def prepare_server_adboards(app):
    from .ini_file import SessionIniFile, module_setting_enabled
    game = Path(app.exedir).resolve()
    ini = game / CONFIG
    root = (game / DB_PATH).resolve().parents[2]
    app._adboards_ready = {}
    if not ini.is_file() and not (root / STATE).is_file():
        return
    if (game / BIG_DIR).resolve() != (root / BIG_DIR).resolve():
        app.log('Placas animadas · o banco e os arquivos de publicidade ficam em instalações diferentes.')
        return
    lock_path = (root / STATE).with_name('update.lock')
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            if not app._is_target_process_running():
                try:
                    enabled=module_setting_enabled(SessionIniFile(game/'FSW/settings.ini'),'Adboards')
                    app._adboards_ready = publish(game, root, ini, app.log, app._is_target_process_running,enabled=enabled)
                except (OSError, ValueError, KeyError, struct.error, configparser.Error) as exc:
                    app.log('Placas animadas · preparação adiada', exc)
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
