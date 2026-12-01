"""Run the compiled GPU regression with a separately supplied SweetFX preset.

The filter is never installed in the game or included in the repository.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile


def run(filter_directory, binaries, assets, report):
    filter_directory = Path(filter_directory).resolve()
    binaries = Path(binaries).resolve()
    assets = Path(assets).resolve()
    if not (filter_directory / 'd3d11.dll').is_file():
        raise ValueError('The filter directory must contain d3d11.dll')
    with tempfile.TemporaryDirectory(prefix='Server16-VAR-filter-regression-') as temporary:
        lab = Path(temporary)
        shutil.copy2(filter_directory / 'd3d11.dll', lab / 'd3d11.dll')
        if (filter_directory / 'Sweet.fx').is_file():
            shutil.copy2(filter_directory / 'Sweet.fx', lab / 'd3d11.fx')
        if (filter_directory / 'SweetFX').is_dir():
            shutil.copytree(filter_directory / 'SweetFX', lab / 'SweetFX')
        for name in ('test_gpu.exe', 'extra_scenes.dll', 'var_cabin.dll'):
            shutil.copy2(binaries / name, lab / name)
        # Existing trace markers suppress the old beta's first-run greeting
        # in this disposable, unattended test process.
        (lab / 'd3d11.log').touch()
        (lab / 'd3d11.tracelog').touch()
        try:
            process = subprocess.run([str(lab / 'test_gpu.exe'), str(assets)], cwd=lab,
                                     capture_output=True, timeout=40,
                                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            result = {'exit_code': process.returncode,
                      'stdout': process.stdout.decode('utf8', errors='replace'),
                      'stderr': process.stderr.decode('utf8', errors='replace')}
        except subprocess.TimeoutExpired:
            result = {'exit_code': None, 'error': 'timeout'}
        result['filter_sha256'] = hashlib.sha256((filter_directory / 'd3d11.dll').read_bytes()).hexdigest()
        result['ok'] = result['exit_code'] == 0
        Path(report).write_text(json.dumps(result, indent=2), encoding='utf8')
        return 0 if result['ok'] else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--filter-directory', type=Path, required=True)
    parser.add_argument('--binaries', type=Path, required=True)
    parser.add_argument('--assets', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    raise SystemExit(run(args.filter_directory, args.binaries, args.assets, args.report))
