"""Select speech by the custom stadium package, never by its borrowed slot ID."""
from __future__ import annotations
import hashlib,json,os,re,struct,unicodedata
from pathlib import Path
_cache={}

def normalize(name):
    name=Path(str(name).replace('\\','/')).name
    if name.casefold().endswith(('.rar','.zip','.7z')):name=name.rsplit('.',1)[0]
    return ' '.join(re.sub(r'[^\w]+',' ',''.join(c for c in unicodedata.normalize('NFKD',name).casefold() if not unicodedata.combining(c))).split())

def remap_package(data,indices):
    """Change only placeholder mappings; preserve all pool bytes and other rows."""
    out=bytearray(data)
    if out[:8]!=b'F16NPK3\0':raise ValueError('Unsupported stadium narration package')
    def integer(p):return struct.unpack_from('<I',out,p)[0]
    count=integer(8);pos=12
    if any(min(a,b)<0 or max(a,b)>=count for a,b in indices.items()):raise ValueError('Stadium audio index outside pool')
    for _ in range(count):pos+=4+integer(pos)
    banks=integer(pos);pos+=4;changed=0
    for _ in range(banks):
        chars=integer(pos);pos+=4
        bank=bytes(out[pos:pos+chars*2]).decode('utf-16le');pos+=chars*2
        rows=integer(pos);pos+=4
        for __ in range(rows):
            index=integer(pos+8)
            if bank=='audiodata/speechdata/por_br/por_br_bank.sbs' and index in indices:
                struct.pack_into('<I',out,pos+8,indices[index]);changed+=1
            pos+=12
    if pos!=len(out) or not changed:raise ValueError('Stadium placeholders missing from package')
    return bytes(out)

def select_package(base,stadium_name,slot):
    base=Path(base).resolve();routes=base.parent/'stadium_routes.json'
    if not stadium_name or str(slot) not in ('176','261') or not routes.exists():return base
    a=base.stat();b=routes.stat();name=normalize(stadium_name)
    key=(str(base),a.st_mtime_ns,a.st_size,b.st_mtime_ns,b.st_size,name)
    previous=_cache.get(key)
    if previous is not None and previous.exists():return previous
    config=json.loads(routes.read_text(encoding='utf8'))
    route=config['aliases'].get(name)
    if route is None:_cache[key]=base;return base
    original=config['placeholder_pool_indices'];selected=route['pool_indices']
    if len(original)!=5 or len(selected)!=5 or len(set(original))!=5:raise ValueError('Expected five stadium variations')
    data=base.read_bytes()
    # A Studio export may reorder its pool. Never apply stale numeric indices.
    if hashlib.sha256(data).hexdigest()!=config.get('base_package_sha256'):
        _cache[key]=base;return base
    data=remap_package(data,dict(zip(original,selected)))
    folder=base.parent/'.stadium_cache';folder.mkdir(exist_ok=True)
    target=folder/(hashlib.sha256(repr(key).encode()).hexdigest()[:24]+'.npack')
    temporary=target.with_suffix('.tmp');temporary.write_bytes(data);os.replace(temporary,target)
    # The resident plugin keeps the selected audio alive. Only disposable disk
    # copies are trimmed; packages and source recordings are never removed.
    files=sorted(folder.glob('*.npack'),key=lambda p:p.stat().st_mtime_ns,reverse=True)
    for path in files[2:]:
        if path.resolve().parent==folder.resolve() and path!=target:
            try:path.unlink()
            except OSError:pass
    _cache[key]=target
    return target
