"""Small software 3D renders from each real RX3 normal map, cached on disk."""
from pathlib import Path
import hashlib
import numpy as np
from PIL import Image,ImageDraw
from .net_assets import texture_image
from .net_customization import atomic

VERSION='pitch-render-3'
def preview_path(root,source):
    source=Path(source);stat=source.stat()
    key=hashlib.sha256(f'{VERSION}|{source.resolve()}|{stat.st_size}|{stat.st_mtime_ns}'.encode()).hexdigest()[:32]
    return Path(root)/f'ModCarrerMode/runtime/pitch_previews/{key}.png'

def render_preview(root,source):
    path=preview_path(root,source)
    if path.is_file():return path
    with texture_image(Path(source).read_bytes(),'grass_normal') as decoded:
        normals=np.asarray(decoded.resize((384,768),Image.Resampling.LANCZOS).convert('RGB'),dtype=np.float32)/127.5-1
    length=np.maximum(np.linalg.norm(normals,axis=2,keepdims=True),.01);normals=normals/length
    light=np.array((-.55,-.35,.76),dtype=np.float32);light/=np.linalg.norm(light)
    shade=.65+.45*np.clip(np.sum(normals*light,axis=2),-.65,1)
    noise=np.random.default_rng(16).normal(0,.016,shade.shape)
    pixels=np.clip((shade+noise)[...,None]*np.array((66,125,49)),0,255).astype(np.uint8)
    plane=Image.fromarray(pixels).convert('RGBA');d=ImageDraw.Draw(plane)
    def uv(x,y):return ((x+44)/88*384,(65-y)/130*768)
    def line(points,width=2):d.line([uv(*p) for p in points],fill=(229,237,211,235),width=width)
    line([(-34,-52.5),(34,-52.5),(34,52.5),(-34,52.5),(-34,-52.5)])
    line([(-34,0),(34,0)])
    a,b=uv(-9.15,9.15),uv(9.15,-9.15);d.ellipse((*a,*b),outline=(229,237,211,235),width=2)
    a,b=uv(-.3,.3),uv(.3,-.3);d.ellipse((*a,*b),fill=(229,237,211,235))
    for side in (-1,1):
        for half,depth in ((20.16,16.5),(9.16,5.5)):
            line([(-half,side*52.5),(-half,side*(52.5-depth)),(half,side*(52.5-depth)),(half,side*52.5)])
        a,b=uv(-.28,side*41.5+.28),uv(.28,side*41.5-.28);d.ellipse((*a,*b),fill=(229,237,211,235))
    size=(640,360);camera=np.array((90,-110,100),float);forward=np.array((0,2,0))-camera;forward/=np.linalg.norm(forward)
    right=np.cross(forward,(0,0,1));right/=np.linalg.norm(right);up=np.cross(right,forward)
    def project(p):
        v=np.array(p)-camera;z=np.dot(v,forward)
        return (320+500*np.dot(v,right)/z,175-500*np.dot(v,up)/z)
    out=Image.new('RGBA',size);draw=ImageDraw.Draw(out)
    for y in range(360):
        t=y/359;draw.line((0,y,640,y),fill=(int(69-43*t),int(85-44*t),int(95-52*t),255))
    # Neutral stepped stands provide scale without suggesting a real stadium.
    quads=[]
    for i in range(7):
        y=66+i*2;z=1.0+i*1.3
        quads.append((i,[(-52,y,z),(52,y,z),(52,y+2,z+1.3),(-52,y+2,z+1.3)]))
        for side in (-1,1):
            x=side*(45+i*2)
            quads.append((i,[(x,-63,z),(x,65,z),(x+side*2,65,z+1.3),(x+side*2,-63,z+1.3)]))
    for i,points in reversed(quads):
        color=(87+i*2,96+i*2,100+i*2,255);draw.polygon([project(p) for p in points],fill=color)
        draw.line([project(points[0]),project(points[1])],fill=(37,50,58,255),width=2)
    target=[project(p) for p in ((-44,65,0),(44,65,0),(44,-65,0),(-44,-65,0))]
    original=[(0,0),(384,0),(384,768),(0,768)];rows=[];values=[]
    for (x,y),(u,v) in zip(target,original):
        rows.extend(((x,y,1,0,0,0,-u*x,-u*y),(0,0,0,x,y,1,-v*x,-v*y)));values.extend((u,v))
    coefficients=np.linalg.solve(np.asarray(rows),np.asarray(values))
    warped=plane.transform(size,Image.Transform.PERSPECTIVE,coefficients,Image.Resampling.BICUBIC)
    out.alpha_composite(warped);draw=ImageDraw.Draw(out)
    for side in (1,-1):
        y=side*52.5;back=y+side*2
        # Mesh and frame are projected in the same 3D coordinate system.
        for x in np.linspace(-3.66,3.66,13):
            draw.line([project((x,back,0)),project((x,back,2.44)),project((x,y,2.44))],fill='#a8bcb1',width=1)
        for h in np.linspace(0,2.44,7):draw.line([project((-3.66,back,h)),project((3.66,back,h))],fill='#a8bcb1',width=1)
        draw.line([project((-3.66,y,0)),project((-3.66,y,2.44)),project((3.66,y,2.44)),project((3.66,y,0))],fill='#eff3e9',width=3)
    import io
    stream=io.BytesIO();out.convert('RGB').save(stream,format='PNG',optimize=True);atomic(path,stream.getvalue());return path
