"""Stadium-scoped mowing textures; original pitch files remain untouched."""
from pathlib import Path
import hashlib,json,re,unicodedata
from .net_assets import sections,texture_names
from .net_customization import atomic,scope_for_app

class PitchLibrary:
    def __init__(self,root):
        self.root=Path(root);self.files={}
        for relative in ('FSW/PitchMowPattern','FSW/Images/PitchMowPattern'):
            folder=self.root/relative
            if not folder.is_dir():continue
            for path in folder.glob('pitchmowpattern_*_textures.rx3'):
                match=re.fullmatch(r'pitchmowpattern_(\d+)_textures\.rx3',path.name)
                if match and path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(folder.resolve()):
                    self.files.setdefault(int(match[1]),path)
    def options(self):return [(None,'Padrão do estádio')]+[(i,f'Estilo {i:03d}') for i in sorted(self.files)]
    def source(self,index):
        if type(index) is not int or index not in self.files:raise ValueError('Estilo de gramado não instalado')
        return self.files[index]
    def resolve(self,index):
        raw=self.source(index).read_bytes()
        if 'grass_normal' not in texture_names(sections(raw)):raise ValueError('Arquivo sem padrão de gramado')
        path=self.root/f'data/sceneassets/server16_pitch/packs/{hashlib.sha256(raw).hexdigest()}.rx3'
        atomic(path,raw);return path.relative_to(self.root).as_posix()

class PitchProfiles:
    def __init__(self,root):
        self.root=Path(root);self.path=self.root/'ModCarrerMode/config/stadium_pitch.json'
        self.route=self.root/'data/fifarna/lua/assets/server16_pitch.lua'
    def load(self):
        if not self.path.exists():return {'version':1,'stadiums':{}}
        value=json.loads(self.path.read_text(encoding='utf-8-sig'))
        if value.get('version')!=1 or not isinstance(value.get('stadiums'),dict):raise ValueError('Cadastro de gramados inválido')
        return value
    def choice(self,key):
        value=self.load()['stadiums'].get(key,{}).get('pitch')
        if value is not None and (type(value) is not int or not 0<=value<=100000):raise ValueError('Estilo de gramado inválido')
        return value
    def save(self,key,title,index):
        if index is not None:PitchLibrary(self.root).source(index)
        value=self.load()
        if index is None:value['stadiums'].pop(key,None)
        else:value['stadiums'][key]={'name':title,'pitch':index}
        atomic(self.path,json.dumps(value,ensure_ascii=False,indent=2).encode('utf8'))
    def publish(self,app,scope=None,strict=False):
        routes={};library=PitchLibrary(self.root)
        if app.module_enabled('Stadium'):
            for key,entry in self.load()['stadiums'].items():
                if re.fullmatch(r'native:[1-9]\d{0,4}',key):routes[int(key.split(':')[1])]=(entry.get('pitch'),None)
            try:key,title,slot=scope or scope_for_app(app)
            except ValueError:routes.pop(176,None);routes.pop(261,None)
            else:
                if key.startswith('custom:'):
                    routes.pop(176,None);routes.pop(261,None)
                    index=self.choice(key)
                    if index is not None:routes[slot]=(index,(int(app.HID),int(app.AID)))
        lines=['-- Server16 per-stadium pitch styles','Server16PitchProfiles = {']
        for slot,(index,fixture) in sorted(routes.items()):
            if index is None:continue
            try:path=library.resolve(index)
            except (OSError,ValueError) as error:
                if strict:raise
                app.log(f'Pitch style {index} unavailable; original stadium retained',error);continue
            fields='path='+json.dumps(path)
            if fixture:fields+=f', home={fixture[0]}, away={fixture[1]}'
            lines.append(f' [{slot}] = {{'+fields+'},')
        atomic(self.route,('\n'.join(lines)+'\n}\n').encode('ascii'))

def custom_scope(name,slot):return 'custom:'+unicodedata.normalize('NFC',name).casefold(),name,int(slot)

def publish_for_app(app,scope=None):
    try:
        store=PitchProfiles(app.exedir)
        stat=store.path.stat() if store.path.exists() else None
        try:current=scope or scope_for_app(app)
        except ValueError:current=None
        key=(current,getattr(app,'_kickoff_generation',None),str(getattr(app,'HID','')),str(getattr(app,'AID','')),app.module_enabled('Stadium'),None if stat is None else (stat.st_size,stat.st_mtime_ns))
        if getattr(app,'_pitch_publication_key',None)==key and store.route.exists():return
        store.publish(app,scope=scope);app._pitch_publication_key=key
    except Exception as error:
        app.log('Pitch selection unavailable; original stadium retained',error)
        try:atomic(PitchProfiles(app.exedir).route,b'Server16PitchProfiles = {}\n')
        except OSError:pass

LUA='''-- Server16 pitch styles v1 BEGIN
function Server16PitchProfile(stadiumID, home, away)
    Server16PitchProfiles = {}
    local ok = pcall(function()
        local job = gSportsRNA:LoadScriptAsync("data/fifarna/lua/assets/server16_pitch.lua")
        gSportsRNA:LoadScriptAsyncComplete(job)
    end)
    if not ok then return nil end
    local profile = Server16PitchProfiles[stadiumID]
    if type(profile) ~= "table" or type(profile.path) ~= "string" then return nil end
    if profile.home and (profile.home ~= home or profile.away ~= away) then return nil end
    return profile
end
function Server16PitchMow(idx)
    local stadium = db.stadium[idx]
    local profile = Server16PitchProfile(stadium.stadiumID, stadium.homeKitTeamID, stadium.awayKitTeamID)
    if profile then return profile.path .. ";" end
    return ""
end
function Server16PitchSelected()
    local ok, result = pcall(function()
        local as = gSportsRNA
        local stadium = as:GetTable("wvStadium", 0)
        return Server16PitchProfile(as:GetInt(stadium,"stadID"), as:GetInt(stadium,"homeKitTeamID"), as:GetInt(stadium,"awayKitTeamID")) ~= nil
    end)
    return ok and result
end
-- Server16 pitch styles v1 END
'''

def install_routing(root):
    root=Path(root);path=root/'data/fifarna/lua/assets/stadium.lua';body=path.read_text(encoding='utf-8-sig')
    marker='-- Server16 pitch styles v1 BEGIN'
    if marker in body:
        end=body.index('-- Server16 pitch styles v1 END')+len('-- Server16 pitch styles v1 END')
        body=body[end:].lstrip('\r\n')
    else:
        original='"data/sceneassets/pitch/pitchmowpattern_${db.stadium[?].mowPattern}_textures.rx3"'
        if body.count(original)!=1:raise ValueError('Roteamento de gramado incompatível')
        body=body.replace(original,'"${Server16PitchMow(?)}data/sceneassets/pitch/pitchmowpattern_${db.stadium[?].mowPattern}_textures.rx3"')
        condition='if (levelOfDetail == "low" or levelOfDetail == "superlow") then'
        if body.count(condition)!=1:raise ValueError('Material de gramado incompatível')
        # Explicit choices use their selected normal map at every quality.
        # Unselected stadiums retain FIFA's dynamic mowing/footprint material.
        body=body.replace(condition,'if (levelOfDetail == "low" or levelOfDetail == "superlow" or Server16PitchSelected()) then')
    atomic(path,(LUA+'\n'+body).encode('utf8'))
    route=PitchProfiles(root).route
    if not route.exists():atomic(route,b'Server16PitchProfiles = {}\n')
