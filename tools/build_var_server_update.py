"""Build the stable VAR update from the public 0.2.37 frozen Server16."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import zlib

from PyInstaller.archive.readers import CArchiveReader
from PyInstaller.archive.writers import CArchiveWriter
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_frontend_server_update import build

ROOT = Path(__file__).resolve().parents[1]
MODULES = ('server16_py', 'server16_py.app', 'server16_py.native_feature_switch', 'server16_py.startup_diagnostics')
METHODS = ('_apply_module_labels', '_build_modules_card', '_load_module_states', 'module_enabled', '_on_module_toggle')


def build_var(server, output, overlay):
    output = Path(output).resolve()
    intermediate = output.with_name(output.stem + '.python.exe')
    report = build(server, intermediate, MODULES, function_overrides={'server16_py.app': ['Server16App.' + name for name in METHODS]})
    archive = CArchiveReader(str(intermediate))
    original = intermediate.read_bytes()
    replacements = {'bin\\cgfs16_overlay.dll': Path(overlay).read_bytes()}
    for language in ('en', 'pt', 'es'):
        name = f'server16_py\\locales\\{language}.json'
        catalog = json.loads(archive.extract(name))
        updated = json.loads((ROOT / f'server16_py/locales/{language}.json').read_text(encoding='utf8'))
        catalog['module.var_opening'] = updated['module.var_opening']
        replacements[name] = (json.dumps(catalog, ensure_ascii=False, indent=2) + '\n').encode('utf8')
    cookie = struct.unpack(CArchiveWriter._COOKIE_FORMAT, original[-CArchiveWriter._COOKIE_LENGTH:])
    packed = bytearray()
    toc = []
    for name, (offset, length, unpacked, compressed, kind) in archive.toc.items():
        chunk = original[archive._start_offset + offset:archive._start_offset + offset + length]
        if name in replacements:
            data = replacements[name]
            unpacked = len(data)
            chunk = zlib.compress(data, 9) if compressed else data
        toc.append((len(packed), len(chunk), unpacked, compressed, kind, name))
        packed.extend(chunk)
    if not replacements.keys() <= archive.toc.keys():
        raise ValueError('The stable executable is missing required native/locale payloads')
    for option in archive.options:
        toc.append((0, 0, 0, 0, 'o', option))
    table = CArchiveWriter._serialize_toc(toc)
    tail = struct.pack(CArchiveWriter._COOKIE_FORMAT, cookie[0], len(packed) + len(table) + CArchiveWriter._COOKIE_LENGTH, len(packed), len(table), cookie[4], cookie[5])
    output.write_bytes(original[:archive._start_offset] + packed + table + tail)
    updated = CArchiveReader(str(output))
    assert updated.toc.keys() == archive.toc.keys() and updated.options == archive.options
    for name in archive.toc:
        assert updated.extract(name) == replacements.get(name, archive.extract(name)), name
    report.update(output=str(output), stable_base_sha256=hashlib.sha256(Path(server).read_bytes()).hexdigest(),
                  resources={name: hashlib.sha256(data).hexdigest() for name, data in replacements.items()},
                  sha256=hashlib.sha256(output.read_bytes()).hexdigest())
    output.with_suffix('.build.json').write_text(json.dumps(report, indent=2), encoding='utf8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--overlay', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build_var(args.server, args.output, args.overlay), indent=2))
