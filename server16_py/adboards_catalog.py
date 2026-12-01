"""Compile club adboard registrations from an editable INI into a separate FIFA 16 database."""

from __future__ import annotations

import argparse
import configparser
import os
import re
import struct
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

def _source_module(name, relative):
    from importlib.util import module_from_spec, spec_from_file_location

    spec = spec_from_file_location(f'{__package__}.{name}', Path(__file__).resolve().parents[1] / relative)
    module = module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


if not getattr(sys, 'frozen', False):
    for name, path in (
        ('_adboards_fifa_db', 'club_environment/market/fifa_db.py'),
        ('_adboards_fifa_db_crc', 'club_environment/market/fifa_db_crc.py'),
        ('_adboards_containers', 'club_environment/vendor/containers.py'),
    ):
        _source_module(name, path)

from ._adboards_fifa_db import FifaDatabase
from ._adboards_fifa_db_crc import crc32, issues, regions, update_tables
from ._adboards_containers import big_entries


SPONSOR = 'sponsors'
LINK = 'teamsponsorlinks'
DB_PATH = Path('data/db/fifa_ng_db.db')
META_PATH = DB_PATH.with_name('fifa_ng_db-meta.xml')
BIG_DIR = Path('data/ui/game/adboards')


def apt_length(path):
    """Read the frame count from the same APT structures exposed by Adboard Studio."""
    members = {name: (offset, size) for name, offset, size in big_entries(path) if name in ('0', '1')}
    if set(members) != {'0', '1'}:
        raise ValueError(f'{path.name}: falta a animação APT.')
    with path.open('rb') as stream:
        parts = []
        for offset, size in (members['0'], members['1']):
            if size < 24 or size > 64 * 1024 * 1024 or offset + size > path.stat().st_size:
                raise ValueError(f'{path.name}: registro APT inválido.')
            stream.seek(offset)
            parts.append(stream.read(size))
    apt, constants = parts
    tag = re.match(rb'Apt Data:1:[0-9]+:([48])', apt)
    if not tag or not constants.startswith((b'Apt1', b'Apt constant')):
        raise ValueError(f'{path.name}: APT incompatível com a detecção automática de duração.')
    width = int(tag[1])
    fmt = '<Q' if width == 8 else '<I'
    align = lambda offset: (offset + width - 1) // width * width
    u32 = lambda data, offset: struct.unpack_from('<I', data, offset)[0]
    ptr = lambda data, offset: struct.unpack_from(fmt, data, align(offset))[0]

    def body(offset):
        next_offset = align(offset + 4) + width
        return align(next_offset + 4) + width

    root = ptr(constants, 20)
    if u32(apt, root) != 9:
        raise ValueError(f'{path.name}: a raiz do APT não é uma animação.')
    header = body(root)
    frame_count = u32(apt, header)
    characters_field = align(header + 4) + 2 * width
    count = u32(apt, characters_field)
    start = ptr(apt, characters_field + 4)
    if count >= 20000 or start + count * width > len(apt):
        raise ValueError(f'{path.name}: personagens APT fora do arquivo.')
    for index in range(count):
        character = ptr(apt, start + index * width)
        if character and character != root and u32(apt, character) == 5:
            frame_count = max(frame_count, u32(apt, body(character)))
    if not 1 <= frame_count <= 16383:
        raise ValueError(f'{path.name}: duração inválida (1–16383 quadros).')
    return frame_count


def load_catalog(path, *, game=None, db=None, require_assets=False):
    config = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=('#', ';'))
    config.optionxform = str
    config.BOOLEAN_STATES = {**config.BOOLEAN_STATES, 'sim': True, 'nao': False, 'não': False}
    config.read_string(path.read_text(encoding='utf-8-sig'), source=str(path))
    if config.defaults():
        raise ValueError('Use uma seção [time:ID] para cada clube no INI.')
    known_lengths = {} if db is None else {row['name'].casefold(): row['length'] for row in db.rows(SPONSOR, ['name', 'length'])}
    entries, assets, pending, seen_teams = [], {}, [], set()
    seen_general = False
    for section in config.sections():
        general = section.casefold() == 'geral'
        match = re.fullmatch(r'time:([1-9][0-9]{0,5})', section, re.IGNORECASE)
        if not match and not general:
            raise ValueError(f'Seção fora do formato [time:ID]: {section}')
        if general:
            if seen_general:
                raise ValueError('Seção [geral] repetida.')
            seen_general = True
            label = 'Geral'
        else:
            team = int(match[1])
            if team in seen_teams:
                raise ValueError(f'Seção repetida para o clube {team}.')
            seen_teams.add(team)
            label = f'Time {team}'
        if not config[section].getboolean('ativo', fallback=True):
            continue
        if general:
            if db is None:
                raise ValueError('A seção [geral] precisa da base instalada para identificar os times.')
            targets = sorted({row['teamid'] for row in db.rows('teams', ['teamid']) if row['teamid'] > 0})
        else:
            targets = [team]
        configured = config[section].get('pasta', '').strip().strip('"')
        choices = [(name, duration) for name, duration in config.items(section) if name not in ('pasta', 'ativo')]
        default_folder = 'FSW/Adboards/comuns' if general else f'FSW/Adboards/{team}'
        folder = (game / configured if configured else game / default_folder) if game else None
        if not configured and choices and folder is not None and not folder.is_dir():
            folder = game / BIG_DIR
        available = {} if folder is None or not folder.is_dir() else {
            f.name.casefold(): f for f in sorted(folder.iterdir())
            if f.is_file() and f.name.casefold().startswith('adboard_') and f.suffix.casefold() == '.big'
        }
        if not choices:
            choices = [(file.stem[8:], 'auto') for file in available.values()]
            if not choices:
                pending.append(f'{label}: nenhum adboard_*.big em {folder}.')
                continue
        keys = [name.casefold() for name, _ in choices]
        if len(keys) != len(set(keys)):
            raise ValueError(f'O time {team} tem anúncios com nomes repetidos.')
        missing = [f'adboard_{name}.big' for name, _ in choices if f'adboard_{name}.big'.casefold() not in available]
        if require_assets and missing:
            pending.append(f'{label}: faltam {", ".join(missing)} em {folder}.')
            continue
        for name, duration in choices:
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_]{0,30}', name):
                raise ValueError(f'Nome de anúncio inválido: {name}')
            filename = f'adboard_{name}.big'.casefold()
            source = available.get(filename)
            if duration.casefold() == 'auto':
                length = known_lengths.get(name.casefold())
                if length is None:
                    if source is None:
                        raise ValueError(f'{name}: coloque o BIG na pasta ou informe a duração.')
                    length = apt_length(source)
            elif re.fullmatch(r'[0-9]{1,5}', duration) and 1 <= int(duration) <= 16383:
                length = int(duration)
            else:
                raise ValueError(f'{name}: informe a duração exportada pelo Studio em quadros (1–16383).')
            if source is not None:
                if not big_entries(source):
                    raise ValueError(f'{source.name}: BIG vazio ou inválido.')
                previous = assets.get(filename)
                if previous and previous.resolve() != source.resolve() and previous.read_bytes() != source.read_bytes():
                    raise ValueError(f'{source.name} tem conteúdos diferentes em duas pastas. Use nomes únicos.')
                assets[filename] = source
            entries.extend((team, name, length) for team in targets)
    unique = {}
    for team, name, length in entries:
        key = (team, name.casefold())
        if key in unique and unique[key][2] != length:
            raise ValueError(f'{team}/{name}: durações diferentes no cadastro geral e no clube.')
        unique.setdefault(key, (team, name, length))
    return list(unique.values()), assets, pending


def next_id(used, spec):
    kind, _, depth, low = spec
    if kind != 3 or not 1 <= depth <= 16:
        raise ValueError('Campo de ID fora do formato esperado.')
    limit = low + (1 << depth) - 1
    following = max(max(used, default=0) + 1, low)
    value = following if following <= limit else next((n for n in range(max(1, low), limit + 1) if n not in used), 0)
    if not value:
        raise ValueError('IDs disponíveis esgotados na tabela de anúncios.')
    used.add(value)
    return value


def plan_registrations(db, entries):
    teams = {row['teamid'] for row in db.rows('teams', ['teamid'])}
    sponsors = db.rows(SPONSOR, ['adsponserid', 'name', 'length'])
    by_name = {}
    for row in sponsors:
        by_name.setdefault(row['name'].casefold(), []).append(row)
    sponsor_ids = {row['adsponserid'] for row in sponsors}
    links = db.rows(LINK, ['artificialkey', 'adsponserid', 'teamid', 'isapproved', 'dynamicimageid'])
    link_ids = {row['artificialkey'] for row in links}
    if len(sponsor_ids) != len(sponsors) or len(link_ids) != len(links):
        raise ValueError('A base já contém IDs duplicados em sponsors ou teamsponsorlinks.')
    by_team_sponsor = {}
    for row in links:
        by_team_sponsor.setdefault((row['teamid'], row['adsponserid']), []).append(row)
    additions = {SPONSOR: [], LINK: []}
    resolved = []
    for team, name, length in entries:
        if team not in teams:
            raise ValueError(f'O clube {team} não existe nesta base do FIFA.')
        matches = by_name.get(name.casefold(), [])
        if len(matches) > 1:
            raise ValueError(f'O nome {name} já pertence a mais de um patrocinador.')
        if matches:
            row = matches[0]
            if row['length'] != length:
                raise ValueError(f'{name} já está registrado com {row["length"]} quadros. Use outro nome para a nova versão.')
        else:
            row = {
                'adsponserid': next_id(sponsor_ids, db.tables[SPONSOR]['fields']['adsponserid']),
                'name': name, 'length': length, 'basecolour': '0x000000', 'hasgambling': 0,
                'isfut': 0, 'hastabacco': 0, 'hasalcohol': 0, 'isea': 0,
            }
            additions[SPONSOR].append(row)
            by_name[name.casefold()] = [row]
        sponsor_id = row['adsponserid']
        pair = (team, sponsor_id)
        current = by_team_sponsor.get(pair, [])
        if current and not any(link['isapproved'] == 1 and link['dynamicimageid'] == 0 for link in current):
            raise ValueError(f'{team}/{name} já tem um vínculo com outra configuração.')
        if not current:
            new_link = {
                'artificialkey': next_id(link_ids, db.tables[LINK]['fields']['artificialkey']),
                'adsponserid': sponsor_id, 'teamid': team, 'isapproved': 1, 'dynamicimageid': 0,
            }
            additions[LINK].append(new_link)
            by_team_sponsor[pair] = [new_link]
        resolved.append((team, row['name'], sponsor_id, length))
    return additions, resolved


def encode_record(layout, values):
    if set(layout['fields']) != set(values):
        raise ValueError('Os campos da tabela não correspondem ao formato esperado.')
    record = bytearray(layout['stride'])
    for name, value in values.items():
        kind, bit, width, low = layout['fields'][name]
        offset, shift = divmod(bit, 8)
        if not 0 < width <= len(record) * 8 or bit + width > len(record) * 8:
            raise ValueError(f'Campo fora do registro: {name}')
        if kind == 0 and shift == 0 and width % 8 == 0:
            encoded = value.encode('ascii')
            if len(encoded) > width // 8:
                raise ValueError(f'{name} ultrapassa o tamanho permitido pela base.')
            record[offset:offset + len(encoded)] = encoded
        elif kind == 3 and 0 <= value - low < (1 << width):
            num_bytes = (shift + width + 7) // 8
            previous = int.from_bytes(record[offset:offset + num_bytes], 'little')
            mask = ((1 << width) - 1) << shift
            stored = (previous & ~mask) | ((value - low) << shift)
            record[offset:offset + num_bytes] = stored.to_bytes(num_bytes, 'little')
        else:
            raise ValueError(f'Valor ou formato inválido no campo {name}.')
    return bytes(record)


def append_records(db, metadata, additions):
    """Expand only the two uncompressed tables and preserve all other table bytes."""
    source = db.data
    if issues(source):
        raise ValueError('O banco de origem tem checksums inválidos. Use uma base íntegra.')
    sections = regions(source)
    layout = {element.attrib['shortname']: element.attrib['name'] for element in ET.parse(metadata).iter('table')}
    changes = {short: name for short, name in layout.items() if additions.get(name)}
    if not changes:
        return source
    header_spans = [r for r in sections if r.kind == 'header']
    table_spans = {r.table: r for r in sections if r.kind == 'data'}
    directory = {source[24 + i * 8:28 + i * 8].decode('ascii'): 28 + i * 8 for i in range(len(header_spans))}
    first = 28 + 8 * len(header_spans)
    output = bytearray(source[:header_spans[0].start])
    for header in header_spans:
        span = table_spans[header.table]
        struct.pack_into('<I', output, directory[header.table], len(output) - first)
        if header.table not in changes:
            output.extend(source[header.start:span.end + 4])
            continue
        name = changes[header.table]
        table = db.tables[name]
        rows = additions[name]
        allocated, valid = struct.unpack_from('<HH', source, header.start + 16)
        if table['block'] != span.end or table['length'] != 0 or allocated != valid:
            raise ValueError(f'Formato compactado ou reservado em {name}; base preservada.')
        total = table['rows'] + len(rows)
        if total > 65535:
            raise ValueError(f'Limite de registros excedido em {name}.')
        prefix = bytearray(source[header.start:span.start])
        struct.pack_into('<HH', prefix, 16, total, total)
        struct.pack_into('<I', prefix, 32, crc32(prefix[:32]))
        body = source[span.start:span.end] + b''.join(encode_record(table, row) for row in rows)
        output.extend(prefix)
        output.extend(body)
        output.extend(struct.pack('<I', crc32(body)))
    struct.pack_into('<I', output, 8, len(output))
    struct.pack_into('<I', output, 20, crc32(output[:20]))
    struct.pack_into('<I', output, first - 4, crc32(output[24:first - 4]))
    return bytes(output)


def without_managed_links(db, metadata, managed):
    """Restore native selection by removing only tracked custom team links."""
    sponsors={r['adsponserid']:r['name'].casefold() for r in db.rows(SPONSOR,['adsponserid','name'])}
    pairs={(team,name.casefold()) for team,name,_,_ in managed}
    rows=db.rows(LINK,['teamid','adsponserid'])
    kept=[i for i,row in enumerate(rows) if (row['teamid'],sponsors.get(row['adsponserid'],'')) not in pairs]
    if len(kept)==len(rows):return db.data
    if issues(db.data):raise ValueError('Banco de origem com checksums inválidos; base preservada.')
    source=db.data;sections=regions(source)
    short=next(t.get('shortname') for t in ET.parse(metadata).iter('table') if t.get('name')==LINK)
    headers=[r for r in sections if r.kind=='header'];spans={r.table:r for r in sections if r.kind=='data'}
    table=db.tables[LINK];span=spans[short]
    allocated,valid=struct.unpack_from('<HH',source,next(r.start for r in headers if r.table==short)+16)
    if table['length'] or table['block']!=span.end or allocated!=valid:
        raise ValueError('Formato reservado em teamsponsorlinks; base preservada.')
    directory={source[24+i*8:28+i*8].decode('ascii'):28+i*8 for i in range(len(headers))}
    first=28+8*len(headers);output=bytearray(source[:headers[0].start])
    for header in headers:
        span=spans[header.table]
        struct.pack_into('<I',output,directory[header.table],len(output)-first)
        if header.table!=short:
            output.extend(source[header.start:span.end+4]);continue
        prefix=bytearray(source[header.start:span.start])
        struct.pack_into('<HH',prefix,16,len(kept),len(kept))
        struct.pack_into('<I',prefix,32,crc32(prefix[:32]))
        body=source[span.start:table['records']]+b''.join(source[table['records']+i*table['stride']:table['records']+(i+1)*table['stride']] for i in kept)
        output.extend(prefix);output.extend(body);output.extend(struct.pack('<I',crc32(body)))
    struct.pack_into('<I',output,8,len(output));struct.pack_into('<I',output,20,crc32(output[:20]))
    struct.pack_into('<I',output,first-4,crc32(output[24:first-4]))
    result=bytes(output)
    checked=FifaDatabase(Path('.'),database_bytes=result,metadata_path=metadata,include_all_tables=True)
    fields=list(table['fields'])
    original_rows=db.rows(LINK,fields)
    if issues(result) or checked.rows(LINK,fields)!=[original_rows[i] for i in kept]:
        raise ValueError('Falha ao restaurar os vínculos nativos; banco preservado.')
    return result


def compile_catalog(game, ini):
    metadata = game / META_PATH
    original = FifaDatabase(game, include_all_tables=True)
    catalog, _, _ = load_catalog(ini, game=game, db=original)
    return compile_entries(original, game, metadata, catalog)


def enable_server_digital_slots(data, game, metadata):
    """Enable digital ads in the two Server slots without changing stadium models."""
    db = FifaDatabase(game, database_bytes=data, metadata_path=metadata, include_all_tables=True)
    table = db.tables['stadiums']
    kind, bit, width, low = table['fields']['adboardtype']
    if kind != 3 or not 0 <= 2 - low < (1 << width):
        raise ValueError('Formato de adboardtype incompatível; banco preservado.')
    output = bytearray(data)
    changed = False
    for index, row in enumerate(db.rows('stadiums', ['stadiumid', 'adboardtype'])):
        if row['stadiumid'] not in (176, 261) or row['adboardtype'] == 2:
            continue
        offset, shift = divmod(bit, 8)
        start = table['records'] + index * table['stride'] + offset
        size = (shift + width + 7) // 8
        previous = int.from_bytes(output[start:start + size], 'little')
        mask = ((1 << width) - 1) << shift
        value = (previous & ~mask) | ((2 - low) << shift)
        output[start:start + size] = value.to_bytes(size, 'little')
        changed = True
    if not changed:
        return data
    short = next(t.get('shortname') for t in ET.parse(metadata).iter('table') if t.get('name') == 'stadiums')
    return update_tables(bytes(output), {short})


def compile_entries(original, game, metadata, catalog):
    additions, resolved = plan_registrations(original, catalog)
    compiled = append_records(original, metadata, additions)
    if catalog:
        compiled = enable_server_digital_slots(compiled, game, metadata)
    if compiled != original.data and issues(compiled):
        raise ValueError('Falha ao verificar o banco gerado.')
    checked = FifaDatabase(game, database_bytes=compiled, include_all_tables=True)
    for name, added in additions.items():
        fields = list(original.tables[name]['fields'])
        if checked.rows(name, fields) != original.rows(name, fields) + added:
            raise ValueError(f'Registros alterados fora da importação em {name}.')
    return compiled, additions, resolved


def write_database(path, compiled):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + '.', suffix='.tmp', delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(compiled)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game', type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument('--ini', type=Path)
    parser.add_argument('--output', type=Path, help='Banco de saída para teste; por padrão apenas valida.')
    args = parser.parse_args()
    if args.output and args.output.resolve() == (args.game / DB_PATH).resolve():
        parser.error('Escolha um banco de saída fora da instalação de origem.')
    try:
        compiled, additions, resolved = compile_catalog(args.game, args.ini or args.game / 'FSW/Adboards/adboard.ini')
        print(f'{len(additions[SPONSOR])} propagandas novas, {len(additions[LINK])} vínculos novos.')
        for team, name, sponsor, length in resolved:
            asset = args.game / BIG_DIR / f'adboard_{name}.big'
            print(f'Time {team} · ID {sponsor} · {length} quadros · {asset.name}')
            if not asset.is_file():
                print(f'  BIG pendente na instalação: {asset.relative_to(args.game)}')
        if args.output:
            write_database(args.output, compiled)
            print(f'Banco de teste gerado em {args.output}')
    except (OSError, ValueError, KeyError, struct.error, configparser.Error) as exc:
        parser.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()
