"""Publish one complete scoreboard instead of merging successive packages."""
from pathlib import Path
import hashlib, json, shutil
from .file_tools import _files_match
from .stadium_transaction import StadiumAssetTransaction


def digest(path):
    value=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):value.update(chunk)
    return value.hexdigest()


def publish(root, package, log, progress=None):
    root=Path(root).resolve()
    baseline=root/'FSW/ScoreBoard'
    # A partial/missing distribution must never trigger a destructive reset.
    for name in ('overlays','globalcomponents'):
        if not any((baseline/name).rglob('*.big')):
            raise ValueError('Base nativa do placar incompleta em FSW/ScoreBoard/'+name)
    desired={};custom={}
    def add(folder, destination, owned=False):
        folder=Path(folder)
        for item in folder.rglob('*'):
            if not item.is_file() or item.suffix.lower()=='.png':continue
            if item.is_symlink() or not item.resolve().is_relative_to(folder.resolve()):
                raise ValueError('Arquivo de placar fora do pacote: '+str(item))
            relative=destination/item.relative_to(folder)
            desired[relative]=item
            if owned:custom[relative.as_posix()]=digest(item)
    add(baseline,Path('data/ui/game'))
    if package is not None:add(package,Path('data/ui'),True)
    state=Path('runtime/presentation_assets.json')
    old={}
    if (root/state).is_file():
        old=json.loads((root/state).read_text(encoding='utf8')).get('custom',{})
    stale=set()
    # These are dedicated scoreboard folders. Preserve the independent TV logo
    # and non-BIG files; other game UI directories are never swept.
    for name in ('overlays','globalcomponents'):
        for item in (root/'data/ui/game'/name).rglob('*.big'):
            relative=item.relative_to(root)
            if item.name.casefold()=='overlay_9105.big':continue
            if relative not in desired:stale.add(relative)
    # Fonts outside those folders are removed only when owned and unchanged.
    for name,expected in old.items():
        relative=Path(name)
        if relative.is_absolute() or '..' in relative.parts or not relative.parts[:2]==('data','ui'):
            raise ValueError('Registro de placar inválido: '+name)
        path=root/relative
        if relative not in desired and path.is_file() and digest(path)==expected:stale.add(relative)
    for relative in stale|set(desired):
        if not (root/relative).resolve().is_relative_to(root):
            raise ValueError('Destino do placar fora da instalação')
    transaction=StadiumAssetTransaction(root,log)
    try:
        signatures={str(p):(p.stat().st_size,p.stat().st_mtime_ns) for p in desired.values()}
        for index,(relative,source) in enumerate(desired.items(),1):
            if not _files_match(source,root/relative):
                target=transaction.stage/relative;target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(source,target)
            if progress:progress(index,len(desired),relative.name)
        manifest={'package':str(package) if package is not None else 'native','custom':custom,
                  'files':len(desired),'removed':len(stale)}
        target=transaction.stage/state;target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
        def validate():
            for path,signature in signatures.items():
                info=Path(path).stat()
                if (info.st_size,info.st_mtime_ns)!=signature:
                    raise RuntimeError('O pacote do placar mudou durante a preparação')
        validate()
        transaction.commit(stale,lambda:None)
        validate()
        for relative,source in desired.items():
            if digest(root/relative)!=digest(source):
                raise RuntimeError('Falha na verificação do placar: '+relative.as_posix())
        if any((root/relative).exists() for relative in stale):
            raise RuntimeError('Um arquivo do placar anterior não foi removido')
        backup=root/'ModCarrerMode/backups/scoreboard-cleanup/initial'
        if not backup.exists() and transaction.backup.is_dir():
            shutil.copytree(transaction.backup,backup)
    except BaseException:
        transaction.rollback();raise
    transaction.accept()
    log(f'Scoreboard publication verified: {len(desired)} files, {len(stale)} stale BIG/assets removed; package={manifest["package"]}')
    return manifest
