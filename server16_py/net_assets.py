"""Goalpost/NetMesh folder packs compatible with the CGFS library layout.

Textures are compiled locally with Pillow, including BC5 normals and every
native mip header. No x86 worker, database edits or shared-file replacement.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import hashlib, io, json, math, re, struct, zlib
from PIL import Image, ImageFilter
from .net_customization import atomic

TEXTURE=0x7A0B60DA
NAMES=0x4C9B9EB2
MODEL_LABELS={str(i):f'Modelo {i:02d}' for i in range(1,12)}
MESH_LABELS={'Hex 1':'Hexagonal · tipo 1','Hex 2':'Hexagonal · tipo 2',
 'Hex Default':'Hexagonal clássica','Hex Small':'Hexagonal fina',
 'Square Default':'Quadrada clássica','Square Small':'Quadrada fina','Square':'Quadrada larga'}
COLOR_LABELS={'Dark Green':'Verde escuro','Grey':'Cinza','black':'Preto','blue':'Azul',
 'red':'Vermelho','sky blue':'Azul claro','white':'Branco','yellow':'Amarelo','Leeds United':'Leeds United'}

def unpack(raw):
    if not raw.startswith(b'chunkzip'):return raw
    if len(raw)<32:raise ValueError('Contêiner RX3 truncado')
    _,total,_,count,alignment=struct.unpack_from('>5I',raw,8)
    if not 0<total<=64*1024*1024 or not 0<count<=16384 or not 1<=alignment<=65536:raise ValueError('Contêiner RX3 inválido')
    at=32;result=bytearray()
    for _ in range(count):
        at=((at+8+alignment-1)//alignment)*alignment-8
        if at+8>len(raw):raise ValueError('Bloco RX3 truncado')
        size,kind=struct.unpack_from('>2I',raw,at);at+=8
        if at+size>len(raw):raise ValueError('Bloco RX3 inválido')
        data=raw[at:at+size];at+=size
        if kind==1:
            decoder=zlib.decompressobj(-15);data=decoder.decompress(data,total-len(result)+1)
            if not decoder.eof:raise ValueError('Bloco RX3 comprimido inválido')
        result.extend(data)
        if len(result)>total:raise ValueError('Contêiner RX3 excedeu o tamanho')
    if len(result)!=total:raise ValueError('Tamanho RX3 incorreto')
    return bytes(result)

def sections(raw):
    raw=unpack(raw)
    if len(raw)<32 or raw[:4]!=b'RX3l' or len(raw)>64*1024*1024:raise ValueError('Pacote RX3 incompatível')
    count=struct.unpack_from('<I',raw,12)[0]
    if not 0<count<=20000 or 16+count*16>len(raw):raise ValueError('Diretório RX3 inválido')
    result=[]
    for i in range(count):
        kind,at,size,reserved=struct.unpack_from('<4I',raw,16+i*16)
        if at<16+count*16 or size<4 or at+size>len(raw):raise ValueError('Recurso RX3 truncado')
        result.append([kind,raw[at:at+size],reserved])
    return result

def texture_names(parts):
    result=[]
    for kind,data,_ in parts:
        if kind!=NAMES:continue
        count=struct.unpack_from('<I',data,4)[0];at=16
        for _ in range(count):
            typ,length=struct.unpack_from('<2I',data,at);at+=8
            if not 0<length<=4096 or at+length>len(data):raise ValueError('Nome RX3 inválido')
            if typ==TEXTURE:result.append(data[at:at+length].split(b'\0')[0].decode('utf8'))
            at+=length
    return result

def texture_image(raw, name=None):
    parts=sections(raw);names=texture_names(parts);textures=[p[1] for p in parts if p[0]==TEXTURE]
    if not textures:raise ValueError('Pacote sem textura')
    index=names.index(name) if name in names else 0;data=textures[index]
    fmt=data[5];w,h=struct.unpack_from('<HH',data,8)
    codes={0:b'DXT1',1:b'DXT3',2:b'DXT5',7:b'ATI2'}
    if fmt not in codes or not 0<w<=4096 or not 0<h<=4096:raise ValueError('Textura RX3 incompatível')
    size=max(1,(w+3)//4)*max(1,(h+3)//4)*(8 if fmt==0 else 16)
    if 32+size>len(data):raise ValueError('Pixels RX3 truncados')
    header=[124,0x81007,h,w,size,0,0]+[0]*11+[32,4,int.from_bytes(codes[fmt],'little'),0,0,0,0,0]+[0x1000,0,0,0,0]
    with Image.open(io.BytesIO(b'DDS '+struct.pack('<31I',*header)+data[32:32+size])) as image:return image.convert('RGBA')

def _normal_map(image):
    height=image.getchannel('A').filter(ImageFilter.GaussianBlur(1.5))
    def channel(kernel):return height.filter(ImageFilter.Kernel((3,3),kernel,scale=8,offset=128))
    return Image.merge('RGB',(channel((1,0,-1,2,0,-2,1,0,-1)),channel((1,2,1,0,0,0,-1,-2,-1)),Image.new('L',image.size,255)))

def _encode_texture(image, original, normal=False):
    width,height=struct.unpack_from('<HH',original,8);levels=struct.unpack_from('<H',original,14)[0]
    if not 0<levels<=1+int(math.log2(max(width,height))):raise ValueError('Mipmaps RX3 inválidos')
    image=image.convert('RGB' if normal else 'RGBA').resize((width,height),Image.Resampling.LANCZOS)
    result=bytearray(original[:32]);result[5]=7 if normal else 2
    for level in range(levels):
        w,h=max(1,width>>level),max(1,height>>level);scaled=image.resize((w,h),Image.Resampling.LANCZOS)
        stream=io.BytesIO();scaled.save(stream,format='DDS',pixel_format='BC5' if normal else 'DXT5')
        raw=stream.getvalue();offset=148 if raw[84:88]==b'DX10' else 128;pixels=raw[offset:]
        pitch=max(1,(w+3)//4)*16;rows=max(1,(h+3)//4)
        if len(pixels)!=pitch*rows:raise ValueError('Compressão de textura incompleta')
        if level:result.extend(struct.pack('<4I',pitch,rows,len(pixels),0))
        else:struct.pack_into('<3I',result,16,pitch,rows,len(pixels))
        result.extend(pixels)
    struct.pack_into('<I',result,0,len(result));return bytes(result)

def compile_mesh(template, diffuse, normal=None):
    template=unpack(template)
    parts=sections(template);names=texture_names(parts)
    if names!=['goalborder_cm','goalnet_cm','goalrope_cm','goalnet_nm']:raise ValueError('Modelo de malha incompatível')
    with Image.open(diffuse) as source:image=source.convert('RGBA')
    if normal:
        with Image.open(normal) as source:normals=source.convert('RGB')
    else:normals=_normal_map(image)
    index=0
    for part in parts:
        if part[0]!=TEXTURE:continue
        if index==1:part[1]=_encode_texture(image,part[1])
        elif index==3:part[1]=_encode_texture(normals,part[1],True)
        index+=1
    output=bytearray((16+len(parts)*16+15)//16*16);output[:16]=template[:16]
    for i,(kind,data,reserved) in enumerate(parts):
        output.extend(bytes((-len(output))%16));at=len(output);output.extend(data)
        struct.pack_into('<4I',output,16+i*16,kind,at,len(data),reserved)
    output.extend(bytes((-len(output))%16));struct.pack_into('<I',output,8,len(output))
    built=bytes(output);sections(built);return built

@dataclass(frozen=True)
class Pack:
    key: str
    label: str
    folder: Path
    category: str
    def files(self):
        return sorted((p for p in self.folder.rglob('*.rx3') if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(self.folder.resolve())),key=lambda p:p.name.casefold())
    def model(self):
        candidates=[p for p in self.files() if 'textures' not in p.name.casefold()]
        return next((p for p in candidates if 'goalpost' in p.name.casefold()),candidates[0] if len(candidates)==1 else None)
    def pattern(self):
        for stem in ('net.png','net.bmp','net.jpg','net.jpeg'):
            p=self.folder/stem
            if p.is_file() and not p.is_symlink():return p
        images=[p for p in self.folder.iterdir() if p.is_file() and not p.is_symlink() and p.suffix.lower() in ('.png','.bmp','.jpg','.jpeg') and p.stem.lower() not in ('net_nm','normal','preview','preview_server16')]
        return images[0] if len(images)==1 else None
    def preview(self):
        for name in ('preview_server16.png','preview.png','preview.jpg','preview.webp'):
            p=self.folder/name
            if p.is_file():return p
        return self.pattern() if self.category=='pattern' else None

class NetLibrary:
    def __init__(self, root):self.root=Path(root)
    def packs(self, category):
        relative={'goal':'Goalpost/GoalpostModel','frame_texture':'Goalpost/GoalpostColor','pattern':'NetMesh'}[category]
        parent=self.root/'FSW'/relative;result=[]
        if not parent.is_dir():return result
        labels={'goal':MODEL_LABELS,'frame_texture':COLOR_LABELS,'pattern':MESH_LABELS}[category]
        for folder in parent.iterdir():
            if not folder.is_dir() or folder.is_symlink() or not folder.resolve().is_relative_to(parent.resolve()):continue
            pack=Pack('pack:'+folder.name,labels.get(folder.name,folder.name),folder,category)
            usable=pack.model() if category=='goal' else pack.pattern() or next(iter(pack.files()),None) if category=='pattern' else next(iter(pack.files()),None)
            if usable:result.append(pack)
        return sorted(result,key=lambda p:(0,int(p.folder.name)) if p.folder.name.isdigit() else (1,p.label.casefold()))
    def pack(self, category, key):
        value=next((p for p in self.packs(category) if p.key.casefold()==str(key).casefold()),None)
        if value is None:raise FileNotFoundError('Pacote não encontrado: '+str(key))
        return value
    def options(self, category):
        natives=[(0,'Original · reta'),(1,'Original · com recuo')] if category=='goal' else [(0,'Quadrada original'),(1,'Hexagonal original')] if category=='pattern' else []
        return [(None,'Padrão do estádio'),*natives,*[(p.key,p.label) for p in self.packs(category)]]
    def label(self, category, key):return next((label for value,label in self.options(category) if value==key),'Pacote ausente: '+str(key).removeprefix('pack:'))
    def materialize(self, raw):
        sections(raw);digest=hashlib.sha256(raw).hexdigest()
        path=self.root/f'data/sceneassets/server16_nets/packs/{digest}.rx3';atomic(path,raw)
        return path.relative_to(self.root).as_posix()
    def resolve(self, category, key):
        if key is None:return {}
        if type(key) is int:
            if key not in (0,1):raise ValueError('Modelo nativo inválido')
            return {'mesh':f'data/sceneassets/goalnet/goalnet_{key}.rx3','mesh_id':key} if category=='pattern' else {'goal':f'data/sceneassets/goalnet/goalpost_{key}.rx3','texture':f'data/sceneassets/goalnet/goalpost_{key}_textures.rx3','goal_id':key}
        pack=self.pack(category,key)
        if category=='pattern':
            ready=next(iter(pack.files()),None)
            if ready:raw=ready.read_bytes()
            else:
                template=self.root/'FSW/GoalNet/goalnet_0.rx3';diffuse=pack.pattern();normal=next((p for p in (pack.folder/'net_nm.png',pack.folder/'normal.png') if p.is_file()),None)
                stamp=hashlib.sha256(template.read_bytes()+diffuse.read_bytes()+(normal.read_bytes() if normal else b'')+b'net-compiler-v1').hexdigest()
                cache=self.root/f'data/sceneassets/server16_nets/compiled/{stamp}.rx3'
                if not cache.is_file():atomic(cache,compile_mesh(template.read_bytes(),diffuse,normal))
                raw=cache.read_bytes()
            if 'goalnet_cm' not in texture_names(sections(raw)):raise ValueError('Pacote não contém malha de rede')
            return {'mesh':self.materialize(raw),'mesh_id':0}
        if category=='goal':
            model=pack.model();raw=model.read_bytes();parts=sections(raw)
            if not any(kind==0x00587AA1 for kind,_,_ in parts):raise ValueError('Pacote sem modelo 3D')
            return {'goal':self.materialize(raw)}
        assets={}
        for file in pack.files():
            name=file.name.casefold()
            if 'textures' not in name:continue
            if 'netsupportpost' in name:assets['support']=self.materialize(file.read_bytes())
            elif 'goalpost' in name:assets['texture']=self.materialize(file.read_bytes())
        if not assets:raise ValueError('Pacote sem textura de suporte ou trave')
        return assets
