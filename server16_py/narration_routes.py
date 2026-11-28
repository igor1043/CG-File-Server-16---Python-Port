"""Choose small immutable speech overlays from the confirmed match context."""
from __future__ import annotations
import hashlib,json,os,struct
from pathlib import Path
from functools import lru_cache
from .competition_catalog import nodes
from .narration_stadium import normalize

@lru_cache(maxsize=8)
def _config(path,stamp,size):return json.loads(Path(path).read_text(encoding='utf8'))

def root(objects,ident):
    try:ident=int(ident or 0)
    except (TypeError,ValueError):return None
    seen=set()
    for _ in range(64):
        if ident in seen:return None
        seen.add(ident);row=objects.get(ident)
        if row is None or row[0]<3:return None
        if row[0]==3:return ident
        ident=row[3]
    return None

def select_package(base,game,competition='',round_id='',stadium='',stadium_confirmed=False):
    base=Path(base).resolve();path=base.parent/'custom_routes.json'
    if not path.is_file():return base
    stat=path.stat();config=_config(str(path),stat.st_mtime_ns,stat.st_size);parts=[base]
    objects=nodes(game);identities={r for r in (root(objects,competition),root(objects,round_id)) if r is not None}
    selected=[]
    if len(identities)==1:
        ident=identities.pop();route=config.get('competitions',{}).get(str(ident))
        if route and tuple(route.get('identity',()))==objects[ident][1:3]:selected.append(route)
    for raw in (round_id,competition):
        try:ident=int(raw or 0)
        except (TypeError,ValueError):continue
        route=config.get('stages',{}).get(str(ident))
        if route and tuple(route.get('identity',()))==objects.get(ident):
            selected.append(route);break
    if stadium_confirmed and stadium:
        route=config.get('stadiums',{}).get(normalize(stadium))
        if route:selected.append(route)
    for route in selected:
        part=(base.parent/route['package']).resolve()
        if not part.is_relative_to(base.parent) or part.suffix!='.npack' or not part.is_file():raise ValueError('Pacote de contexto ausente ou inválido')
        parts.append(part)
    if len(parts)==1:return base
    u32=lambda n:struct.pack('<I',n)
    data=b'F16NPM1\0'+u32(len(parts))+b''.join(u32(len(str(p).encode('utf-16le'))//2)+str(p).encode('utf-16le') for p in parts)
    folder=base.parent/'.context_cache';folder.mkdir(exist_ok=True)
    target=folder/(hashlib.sha256(data).hexdigest()[:24]+'.npack')
    if not target.exists():
        temporary=target.with_suffix('.'+str(os.getpid())+'.tmp');temporary.write_bytes(data);os.replace(temporary,target)
    return target
