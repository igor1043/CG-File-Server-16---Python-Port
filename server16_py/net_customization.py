"""Per-stadium goal presentation; never overwrite shared RevMod assets."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from pathlib import Path
import json, os, re, tempfile, unicodedata

COLOR_NAMES = ('Branca','Vermelha e branca · diagonal','Tricolor · diagonal','Azul e branca · diagonal',
 'Vermelha e branca · vertical','Azul e branca · vertical','EA Sports','Adidas','Preta e branca · diagonal',
 'Preta','Verde','HSV','Amarela e preta · diagonal','Vermelha','Azul','Vermelha e branca · xadrez',
 'Laranja e preta','Vermelha e preta','Branca · faixa tricolor','Preta e branca · horizontal',
 'Internacional','Verde e vermelha','Azul e branca','Azul, branca e vermelha','Vermelha, branca e preta',
 'Rubro-negra · diagonal','Azul e branca · faixas largas','Vermelha e amarela · xadrez',
 'Verde e amarela','Azul, branca e vermelha · diagonal','Vasco','Azul e amarela','Preta e branca',
 'Rosa, branca e azul','Azul · faixa tricolor','Amarela, vermelha e azul','Verde e branca · diagonal')

def atomic(path, data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    if path.is_file() and path.read_bytes()==data:return
    fd,name=tempfile.mkstemp(prefix=path.name+'.',suffix='.tmp',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as handle:handle.write(data)
        os.replace(name,path)
    finally:Path(name).unlink(missing_ok=True)

@dataclass
class NetChoice:
    pattern: int | str | None = None
    goal: int | str | None = None
    color: int | None = None
    frame_texture: str | None = None
    shape: str | None = None
    def validate(self, colors, library=None):
        if self.shape not in (None,'veil','box'):raise ValueError('Formato de rede inválido')
        for category in ('pattern','goal','frame_texture'):
            value=getattr(self,category)
            if value is None:continue
            if category!='frame_texture' and type(value) is int and value in (0,1):continue
            if not isinstance(value,str) or not value.startswith('pack:') or not 0<len(value[5:])<=200 or any(c in value[5:] for c in '/\\:\0') or value[5:] in ('.','..'):raise ValueError('Pacote de rede inválido')
            if library is not None:library.pack(category,value)
        if self.color is not None and (type(self.color) is not int or self.color not in colors):raise ValueError('Cor de rede indisponível')
    def default(self):return all(value is None for value in asdict(self).values())

def scope_for_app(app):
    name=str(getattr(app,'curstad','') or '').strip()
    slot=str(getattr(app,'STADID','') or '')
    if name:
        injected=str(getattr(app,'injID','') or '')
        slot=slot if slot in ('176','261') else injected
        if slot not in ('176','261'):raise ValueError('Aguarde o estádio terminar de carregar no Server.')
        key='custom:'+unicodedata.normalize('NFC',name).casefold()
        return key,name,int(slot)
    if not slot.isdigit() or not 0<int(slot)<100000:raise ValueError('Escolha o estádio antes de personalizar as redes.')
    if slot in ('176','261') and not getattr(app,'_stadium_assets_native',False):raise ValueError('Aguarde o Server identificar o estádio personalizado.')
    title=f'Estádio {slot}'
    catalog=Path(app.exedir)/'ModCarrerMode/data/catalogs/club_stadium_fallback.tsv'
    if catalog.is_file():
        for line in catalog.read_text(encoding='utf-8-sig').splitlines():
            row=line.split('|')
            if len(row)>3 and row[1]==slot and row[3]:title=row[3];break
    return 'native:'+slot,title,int(slot)

class NetProfiles:
    def __init__(self, root):
        self.root=Path(root)
        self.path=self.root/'ModCarrerMode/config/stadium_nets.json'
        self.route=self.root/'data/fifarna/lua/assets/server16_nets.lua'
    def colors(self):
        result=[]
        for p in (self.root/'FSW/Nets').glob('netcolor_*_textures.rx3'):
            match=re.fullmatch(r'netcolor_(\d+)_textures\.rx3',p.name)
            if match and p.stat().st_size>=32:result.append(int(match[1]))
        return sorted(set(result))
    def load(self):
        if not self.path.exists():return {'version':1,'stadiums':{}}
        value=json.loads(self.path.read_text(encoding='utf-8-sig'))
        if value.get('version')!=1 or not isinstance(value.get('stadiums'),dict):raise ValueError('Cadastro de redes inválido')
        return value
    def choice(self, key, app=None, title=''):
        entries=self.load()['stadiums'];entry=entries.get(key,{})
        if key not in entries and app is not None and key.startswith('custom:'):
            settings=getattr(app,'settings_ini',None)
            if settings is not None:
                for section,field,module in (('stadiumgoalpost','goal','Goalposts'),('stadiumgoalposttexture','frame_texture','Goalposts'),('stadiumnetmesh','pattern','NetMesh')):
                    if settings.key_exists(module,'modules') and settings.read(module,'modules').strip()=='0':continue
                    if settings.key_exists(title,section):
                        value=settings.read(title,section).strip()
                        if value and value.casefold()!='none':entry[field]='pack:'+value
        choice=NetChoice(**{field:entry.get(field) for field in ('pattern','goal','color','frame_texture','shape')})
        choice.validate(self.colors())
        from .net_assets import NetLibrary
        library=NetLibrary(self.root)
        for category in ('pattern','goal','frame_texture'):
            value=getattr(choice,category)
            if isinstance(value,str):
                try:setattr(choice,category,library.pack(category,value).key)
                except FileNotFoundError:pass
        return choice
    def save(self, key, title, choice):
        from .net_assets import NetLibrary
        choice.validate(self.colors(),NetLibrary(self.root));value=self.load()
        if choice.default():value['stadiums'].pop(key,None)
        else:value['stadiums'][key]={'name':title,**asdict(choice)}
        atomic(self.path,json.dumps(value,ensure_ascii=False,indent=2).encode('utf8'))
    def publish(self, app, strict=False):
        from .net_assets import NetLibrary
        value=self.load();colors=self.colors();routes={};library=NetLibrary(self.root)
        manual_enabled=app.module_enabled('StadiumNet')
        if manual_enabled:
            for key,entry in value['stadiums'].items():
                if not re.fullmatch(r'native:[1-9]\d{0,4}',key):continue
                choice=NetChoice(**{field:entry.get(field) for field in ('pattern','goal','color','frame_texture','shape')});choice.validate(colors)
                if not choice.default():routes[int(key.split(':')[1])]=(choice,None,{})
        try:
            key,title,slot=scope_for_app(app)
        except ValueError:routes.pop(176,None);routes.pop(261,None)
        else:
            if key.startswith('custom:'):
                routes.pop(176,None);routes.pop(261,None)
                bundle=getattr(app,'_net_bundled',{})
                fixture=(getattr(app,'_kickoff_generation',None),str(app.HID),str(app.AID))
                bundled=bundle.get('assets',{}) if bundle.get('key')==key and bundle.get('fixture')==fixture else {}
                # The switch controls manual customization, not the stadium
                # author's own GoalpostGBD assets.
                choice=self.choice(key,app=app,title=title) if manual_enabled else NetChoice()
                if not choice.default() or bundled:routes[slot]=(choice,(int(app.HID),int(app.AID)),bundled)
        lines=['-- Server16 stadium-specific nets v1','Server16NetProfiles = {']
        for slot,(choice,fixture,bundled) in sorted(routes.items()):
            # Explicit frame overrides replace the stadium's bundled frame set;
            # mesh and net color remain independent, as in CGFS folder packs.
            try:
                assets=dict(bundled) if choice.goal is None and choice.frame_texture is None else {}
                for category in ('goal','pattern','frame_texture'):
                    selection=getattr(choice,category)
                    if selection is not None:assets.update(library.resolve(category,selection))
                if choice.color is not None:
                    path=f'data/sceneassets/server16_nets/netcolor_{choice.color}_textures.rx3'
                    if not (self.root/path).is_file():raise FileNotFoundError('Textura da rede não instalada')
                    assets.update(color=path,color_id=choice.color)
            except (OSError,ValueError) as error:
                if strict:raise
                app.log(f'Stadium net pack unavailable for slot {slot}; original assets retained',error)
                continue
            fields=[f'{key}='+ (str(value) if type(value) is int else json.dumps(value)) for key,value in sorted(assets.items())]
            if fixture:fields.extend((f'home={fixture[0]}',f'away={fixture[1]}'))
            lines.append(f' [{slot}] = {{'+', '.join(fields)+'},')
        lines.append('}\n');atomic(self.route,'\n'.join(lines).encode('ascii'))

def publish_for_app(app):
    try:NetProfiles(app.exedir).publish(app)
    except Exception as error:
        app.log('Stadium net profile could not be prepared',error)
        try:atomic(NetProfiles(app.exedir).route,b'Server16NetProfiles = {}\n')
        except OSError:pass

def prepare_bundled(app, stadium, name):
    """Observe only this resolved package; no full StadiumGBD scan per match."""
    from .net_assets import NetLibrary
    key='custom:'+unicodedata.normalize('NFC',name).casefold()
    record={'key':key,'fixture':(getattr(app,'_kickoff_generation',None),str(getattr(app,'HID','0')),str(getattr(app,'AID','0'))),'assets':{}}
    folder=Path(stadium)/'GoalpostGBD'
    if folder.is_dir():
        categories={'goal':[],'texture':[],'support':[],'mesh':[],'color':[]}
        for path in sorted(folder.rglob('*.rx3')):
            if path.is_symlink() or not path.resolve().is_relative_to(folder.resolve()):continue
            file=path.name.casefold()
            identity=re.search(r'_(\d+)_(\d+)(?:_(\d+))?',path.stem)
            if file.startswith('specific') and identity:
                if identity[1] not in ('0',str(getattr(app,'HID','0'))):continue
                competition=identity[3]
                if competition and competition not in ('0',str(getattr(app,'TOURNAME','')),str(getattr(app,'TOURROUNDID',''))):continue
            category='mesh' if file.startswith(('specificgoalnet_','goalnet_')) else 'color' if file.startswith(('specificnetcolor_','netcolor_')) else 'support' if file.startswith('specificnetsupportpost_') else 'texture' if file.startswith(('specificgoalpost_','goalpost_')) and 'textures' in file else 'goal' if file.startswith(('specificgoalpost_','goalpost_')) else None
            if category:categories[category].append(path)
        library=NetLibrary(app.exedir)
        for category,candidates in categories.items():
            if not candidates:continue
            def priority(path):
                match=re.search(r'_(\d+)_(\d+)',path.stem)
                return (0 if match and match[1]==str(getattr(app,'HID','0')) else 1 if match and match[1]=='0' else 2,path.name.casefold())
            try:record['assets'][category]=library.materialize(min(candidates,key=priority).read_bytes())
            except (OSError,ValueError) as error:app.log(f'GoalpostGBD {name}: {category} unavailable',error)
    app._net_bundled=record

LUA = '''-- Server16 stadium-specific nets v1 BEGIN
function Server16NetUpdate(idx)
    local net = db.goalnet[idx]
    net.server16Net = nil
    Server16NetProfiles = {}
    local ok = pcall(function()
        local script = gSportsRNA:LoadScriptAsync("data/fifarna/lua/assets/server16_nets.lua")
        gSportsRNA:LoadScriptAsyncComplete(script)
    end)
    if not ok then return end
    local profile = Server16NetProfiles[net.stadiumID]
    if type(profile) ~= "table" then return end
    if profile.home then
        local stadium = db.stadium[math.floor(idx/2)]
        if not stadium or stadium.homeKitTeamID ~= profile.home or stadium.awayKitTeamID ~= profile.away then return end
    end
    if profile.mesh_id then net.netID = profile.mesh_id end
    if profile.color_id then net.netColorID = profile.color_id end
    if profile.goal_id then net.goalType = profile.goal_id end
    net.server16Net = profile
end
function Server16NetValue(idx, field)
    local profile = db.goalnet[idx].server16Net
    if profile and type(profile[field]) == "string" then return profile[field] .. ";" end
    return ""
end
function Server16NetMesh(idx) return Server16NetValue(idx, "mesh") end
function Server16NetColor(idx) return Server16NetValue(idx, "color") end
function Server16GoalModel(idx) return Server16NetValue(idx, "goal") end
function Server16GoalTexture(idx) return Server16NetValue(idx, "texture") end
function Server16GoalSupport(idx)
    local value = Server16NetValue(idx, "support")
    if value ~= "" then return value end
    return Server16GoalTexture(idx)
end
-- Server16 stadium-specific nets v1 END
'''

def install_routing(root):
    root=Path(root);path=root/'data/fifarna/lua/assets/goalnet.lua';body=path.read_text(encoding='utf-8-sig')
    marker='-- Server16 stadium-specific nets v1 BEGIN'
    if marker in body:
        end=body.index('-- Server16 stadium-specific nets v1 END')+len('-- Server16 stadium-specific nets v1 END')
        body=body[end:].lstrip('\r\n')
        body=body.replace('${Server16GoalTexture(?)}${GetRMSupportPost(?)}','${Server16GoalSupport(?)}${GetRMSupportPost(?)}')
        atomic(path,(LUA+'\n'+body).encode('utf8'))
    else:
        anchor='function GoalNetAssetBind(goalnet)'
        at=body.index(anchor);before=body[:at];end=before.rfind('end')
        body=before[:end]+'    Server16NetUpdate(idx)\n'+before[end:]+body[at:]
        for original,replacement in [('${GetRMNetShape(?)}','${Server16NetMesh(?)}${GetRMNetShape(?)}'),
          ('${GetRMNetColour(?)}','${Server16NetColor(?)}${GetRMNetColour(?)}'),
          ('${GetRMGoalPost(?)}','${Server16GoalModel(?)}${GetRMGoalPost(?)}'),
          ('${GetRMGoalPostTex(?)}','${Server16GoalTexture(?)}${GetRMGoalPostTex(?)}'),
          ('${GetRMSupportPost(?)}','${Server16GoalSupport(?)}${GetRMSupportPost(?)}')]:
            if original not in body:raise ValueError('Unsupported goalnet asset routing')
            body=body.replace(original,replacement)
        atomic(path,(LUA+'\n'+body).encode('utf8'))
    for color in NetProfiles(root).colors():
        source=root/f'FSW/Nets/netcolor_{color}_textures.rx3'
        atomic(root/f'data/sceneassets/server16_nets/{source.name}',source.read_bytes())
    if not NetProfiles(root).route.exists():atomic(NetProfiles(root).route,b'Server16NetProfiles = {}\n')
