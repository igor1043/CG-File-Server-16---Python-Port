"""Visual pitch picker with a small image cache and background previews."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from PIL import Image
from .net_settings_panel import NetSettingsPanel
from .net_picker import NetAssetPicker
from .net_customization import scope_for_app,atomic
from .pitch_customization import PitchProfiles,PitchLibrary
from .pitch_preview import preview_path,render_preview
from .overlay_canvas import OverlayDraw,draw_focus_ring,fit_text
from .input_hints import action_label,navigation_hint,footer_y,panel_function_key

_PREVIEWS=ThreadPoolExecutor(max_workers=1,thread_name_prefix='pitch-preview')
class PitchSettingsPanel(NetSettingsPanel):
    ROW_IDS=(0,);ROWS=((24,450,576,504),);CATEGORIES={0:'pitch'}
    def __init__(self,selector,back=None):
        self.selector=selector;self.on_back=back;self.focus=0;self.message='';self.invalid=False;self.picker=None
        self.store=PitchProfiles(selector.app.exedir);self.library=PitchLibrary(selector.app.exedir)
        self.options={'pitch':self.library.options()};self.images=OrderedDict();self.pending={};self.failed=set()
        self.key=self.title='';self.slot=0;self.initial_error=''
        try:
            self.key,self.title,self.slot=scope_for_app(selector.app);value=self.store.choice(self.key)
        except Exception as error:
            value=None;self.invalid=True;self.message=self.initial_error=str(error)
        self.choice=SimpleNamespace(pitch=value)
    def tick(self):
        completed=[key for key,job in self.pending.items() if job.done()]
        for key in completed:
            try:self.pending.pop(key).result()
            except Exception as error:self.failed.add(key);self.selector.app.log('Pitch preview unavailable',error)
        if completed:self.selector.render()
    def image_path(self,category,key):
        if key is None:return None
        try:
            source=self.library.source(key);path=preview_path(self.store.root,source)
            if path.is_file():return path
            if key not in self.pending and key not in self.failed and len(self.pending)<12:
                self.pending[key]=_PREVIEWS.submit(render_preview,self.store.root,source)
        except (OSError,ValueError):pass
        return None
    def activate(self,focus):
        if focus==0:self.picker=NetAssetPicker(self,'pitch');self.selector.render();return
        if focus==3:self.choice.pitch=None;self.message='Padrão selecionado. Salve para restaurar este estádio.'
        elif focus==4:
            for job in self.pending.values():job.cancel()
            self.go_back();return
        elif self.invalid:self.message=self.initial_error
        else:
            try:
                if self.selector.context!=self.selector._context() or scope_for_app(self.selector.app)!=(self.key,self.title,self.slot):
                    raise ValueError('O estádio mudou. Volte e abra novamente esta opção.')
                if not self.selector.app.module_enabled('Stadium'):raise ValueError('Ative o módulo de estádios antes de salvar.')
                previous=self.store.path.read_bytes() if self.store.path.exists() else None
                self.store.save(self.key,self.title,self.choice.pitch)
                try:self.store.publish(self.selector.app,strict=True)
                except Exception:
                    if previous is None:self.store.path.unlink(missing_ok=True)
                    else:atomic(self.store.path,previous)
                    raise
                self.message='Salvo neste estádio. Será usado ao carregar a partida.'
                self.selector.app.log(f'Pitch style saved: {self.key}; style={self.choice.pitch}')
            except Exception as error:self.message=str(error)
        self.selector.render()
    def render(self):
        if self.picker:return self.picker.render()
        image=Image.new('RGBA',(1200,self.HEIGHT*2));draw=OverlayDraw(image);font=self.selector.font
        draw.rounded_rectangle((0,0,599,self.HEIGHT-1),18,fill='white',outline='#e0e6ee')
        def text(x,y,value,size=15,bold=False,color='#344651'):
            f=font(size,bold);draw.text((x,y),fit_text(draw,value,f,552),font=f,fill=color)
        text(24,22,'Gramado',23,True);text(24,58,self.title or 'Aguarde a identificação do estádio',15,color='#718697')
        draw.line((24,86,576,86),fill='#b8a06a',width=2)
        self.draw_asset(image,draw,'pitch',self.choice.pitch,(24,105,576,417))
        text(24,425,'Prévia 3D do corte · a iluminação varia conforme o estádio.',11,color='#718697')
        draw.rounded_rectangle(self.ROWS[0],10,fill='#f5f8fc',outline='#dce5ee')
        if self.focus==0:draw_focus_ring(draw,self.ROWS[0])
        text(39,466,'‹',20,color='#0968f8');text(551,466,'›',20,color='#0968f8')
        text(69,458,'Estilo do gramado',12,color='#718697');text(69,479,self.label('pitch',self.choice.pitch),15,True)
        text(24,530,f'{len(self.options["pitch"])-1} estilos instalados. Abra a galeria para comparar.',14,color='#718697')
        text(24,556,'A opção padrão mantém o gramado próprio do estádio.',13,color='#718697')
        for rect,label,focus,key,pad,primary in [(self.RESET,'Restaurar padrão do estádio',3,panel_function_key(3),'Y',False),(self.BACK,'Voltar',4,panel_function_key(2),'B',False),(self.SAVE,'Salvar neste estádio',5,panel_function_key(1),'A',True)]:
            draw.rounded_rectangle(rect,10,fill='#b8a06a' if primary else 'white',outline='#c9d3df')
            if self.focus==focus:draw_focus_ring(draw,rect)
            action_label(draw,self.selector,rect,label,key,pad,'#344651',size=15)
        if self.message:text(24,footer_y(self.HEIGHT),self.message,11,color='#718697')
        else:navigation_hint(draw,self.selector,footer_y(self.HEIGHT),'Ver estilos / salvar','Voltar')
        return image
