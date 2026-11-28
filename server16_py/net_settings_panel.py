from collections import OrderedDict
from PIL import Image, ImageOps
from .overlay_canvas import OverlayDraw, draw_focus_ring, fit_text
from .input_hints import action_label, navigation_hint, footer_y, panel_function_key
from .net_customization import NetProfiles, NetChoice, COLOR_NAMES, scope_for_app
from .net_assets import NetLibrary
from .net_picker import NetAssetPicker
from .panel_navigation import move_focus

class NetSettingsPanel:
    WIDTH, HEIGHT=600,772
    ROW_IDS=(7,0,1,2,6)
    ROWS=((24,304,576,350),(24,358,576,404),(24,412,576,458),(24,466,576,512),(24,520,576,566))
    RESET=(24,610,576,652)
    BACK, SAVE=(24,670,292,712),(308,670,576,712)
    CATEGORIES={7:'shape',0:'pattern',1:'goal',2:'color',6:'frame_texture'}
    def __init__(self, selector,back=None):
        self.on_back=back
        self.selector=selector;self.focus=7;self.message='';self.invalid=False;self.picker=None
        self.store=NetProfiles(selector.app.exedir);self.library=NetLibrary(selector.app.exedir);self.images=OrderedDict()
        self.options={category:self.library.options(category) for category in ('goal','pattern','frame_texture')}
        self.options['shape']=[(None,'Padrão do estádio'),('veil','Véu de noiva'),('box','Caixote')]
        self.options['color']=[(None,'Padrão do estádio')]+[(color,COLOR_NAMES[color] if color<len(COLOR_NAMES) else f'Personalizada {color}') for color in self.store.colors()]
        self.colors=[value for value,_ in self.options['color']]
        self.key=self.title='';self.slot=0;self.initial_error=''
        try:
            self.key,self.title,self.slot=scope_for_app(selector.app);self.choice=self.store.choice(self.key,app=selector.app,title=self.title)
        except Exception as error:
            self.choice=NetChoice();self.invalid=True;self.message=self.initial_error=str(error)
    def tick(self):pass
    def cycle(self, row, direction):
        category=self.CATEGORIES[row];values=[key for key,_ in self.options[category]];current=getattr(self.choice,category)
        index=values.index(current) if current in values else 0
        setattr(self.choice,category,values[(index+direction)%len(values)]);self.message='';self.selector.render()
    def activate(self, focus):
        if focus in self.CATEGORIES:
            self.picker=NetAssetPicker(self,self.CATEGORIES[focus]);self.selector.render();return
        if focus==3:self.choice=NetChoice();self.message='Padrão selecionado. Salve para restaurar este estádio.'
        elif focus==4:self.go_back();return
        elif self.invalid:self.message=self.initial_error
        else:
            try:
                if self.selector.context!=self.selector._context() or scope_for_app(self.selector.app)!=(self.key,self.title,self.slot):
                    raise ValueError('O estádio mudou. Volte e abra novamente esta opção.')
                if not self.selector.app.module_enabled('StadiumNet'):raise ValueError('Ative o módulo StadiumNet no Server16 antes de salvar.')
                previous=self.store.path.read_bytes() if self.store.path.exists() else None
                self.store.save(self.key,self.title,self.choice)
                try:self.store.publish(self.selector.app,strict=True)
                except Exception:
                    if previous is None:self.store.path.unlink(missing_ok=True)
                    else:
                        from .net_customization import atomic
                        atomic(self.store.path,previous)
                    raise
                self.message='Salvo neste estádio. Será usado ao carregar a partida.'
                self.selector.app.log(f'Stadium net selection saved: {self.key}; {self.choice}')
            except Exception as error:self.message=str(error)
        self.selector.render()
    def handle(self, kind, value):
        if self.picker:self.picker.handle(kind,value);return
        if kind==11:self.selector.close();return
        if kind==7:self.go_back();return
        if kind==16:
            if value in (1,2,3):self.activate({1:5,2:4,3:3}[value])
            return
        if kind in (2,3) and self.focus in self.CATEGORIES:self.cycle(self.focus,-1 if kind==2 else 1);return
        targets=list(zip(self.ROW_IDS,self.ROWS))+[(3,self.RESET),(4,self.BACK),(5,self.SAVE)]
        if kind in (4,5,9,2,3):self.focus=move_focus(self.focus,kind,targets)
        elif kind==6:self.activate(self.focus);return
        elif kind in (8,15):
            x,y=value&65535,(value>>16)&65535
            for focus,rect in targets:
                if rect[0]<=x<=rect[2] and rect[1]<=y<=rect[3]:
                    self.focus=focus
                    if kind==8:
                        if focus in self.CATEGORIES and (x<90 or x>540):self.cycle(focus,-1 if x<90 else 1)
                        else:self.activate(focus)
                        return
        self.selector.render()
    def go_back(self):
        (self.on_back or self.selector.show_menu)()
    def label(self, category, key):
        return next((label for value,label in self.options[category] if value==key),'Pacote ausente: '+str(key).removeprefix('pack:'))
    def image_path(self, category, key):
        if key is None:return None
        if category=='shape':return self.store.root/f'FSW/Images/Goalnets/Shapes/{key}.png'
        if category=='color':return self.store.root/f'FSW/Images/Nets/{key}.png'
        if type(key) is int:
            if category=='goal':return self.store.root/f'FSW/Images/Goalnets/Models/native_{key}.png'
            return self.store.root/f'FSW/Images/Goalnets/Patterns/native_{key}.png'
        try:return self.library.pack(category,key).preview()
        except FileNotFoundError:return None
    def load_image(self, category, key):
        path=self.image_path(category,key)
        if not path or not path.is_file():return None
        token=str(path)
        if token not in self.images:
            with Image.open(path) as source:self.images[token]=source.convert('RGBA')
            if len(self.images)>12:self.images.popitem(last=False)
        return self.images[token]
    def draw_asset(self, image, draw, category, key, rect):
        source=self.load_image(category,key)
        draw.rounded_rectangle(rect,8,fill='#eaf0f2')
        if source:
            target=(int((rect[2]-rect[0])*2),int((rect[3]-rect[1])*2))
            preview=ImageOps.contain(source,target,Image.Resampling.LANCZOS)
            if category=='pattern':
                bg=Image.new('RGBA',target,'#46665a');patch=ImageOps.fit(source,target,Image.Resampling.LANCZOS);bg.alpha_composite(patch);preview=bg
            image.alpha_composite(preview,(int(rect[0]*2+(target[0]-preview.width)//2),int(rect[1]*2+(target[1]-preview.height)//2)))
        elif category=='frame_texture' and key is not None:
            colors={'Dark Green':'#214a36','Grey':'#a7afb5','black':'#242b31','blue':'#2865c7','red':'#b93139','sky blue':'#83bedc','white':'#edf2f3','yellow':'#dfc343','Leeds United':'#e9edf1'}
            color=colors.get(str(key).removeprefix('pack:'),'#b8a06a');x=(rect[0]+rect[2])/2;y=(rect[1]+rect[3])/2
            draw.rounded_rectangle((x-13,rect[1]+8,x+13,rect[3]-8),5,fill=color,outline='#596a74')
        else:
            caption='Padrão do estádio' if key is None else 'Sem prévia'
            font=self.selector.font(11);draw.text(((rect[0]+rect[2])/2,(rect[1]+rect[3])/2),caption,font=font,fill='#718697',anchor='mm')
    def render(self):
        if self.picker:return self.picker.render()
        image=Image.new('RGBA',(self.WIDTH*2,self.HEIGHT*2));draw=OverlayDraw(image);ink='#344651';muted='#718697'
        draw.rounded_rectangle((0,0,599,self.HEIGHT-1),18,fill='white',outline='#e0e6ee')
        def text(x,y,value,size=17,color=ink,bold=False,width=552):
            font=self.selector.font(size,bold);draw.text((x,y),fit_text(draw,value,font,width),font=font,fill=color)
        text(24,22,'Redes e traves',23,bold=True);text(24,58,self.title or 'Estádio ainda não identificado',15,color=muted)
        draw.line((24,85,576,85),fill='#b8a06a',width=2)
        preview_category='shape' if self.choice.shape else 'goal'
        self.draw_asset(image,draw,preview_category,getattr(self.choice,preview_category),(24,105,386,269))
        self.draw_asset(image,draw,'pattern',self.choice.pattern,(402,105,576,205))
        text(32,275,'Formato da rede' if self.choice.shape else 'Modelo da trave',11,color=muted);text(408,211,'Detalhe da malha',11,color=muted,width=166)
        self.draw_asset(image,draw,'color',self.choice.color,(402,233,482,283))
        self.draw_asset(image,draw,'frame_texture',self.choice.frame_texture,(496,233,576,283))
        for focus,rect in zip(self.ROW_IDS,self.ROWS):
            category=self.CATEGORIES[focus];name={'shape':'Formato da rede','pattern':'Malha da rede','goal':'Modelo da trave','color':'Cor e estampa da rede','frame_texture':'Cor dos suportes'}[category];value=self.label(category,getattr(self.choice,category))
            draw.rounded_rectangle(rect,10,fill='#f5f8fc',outline='#dce5ee')
            if self.focus==focus:draw_focus_ring(draw,rect)
            text(39,rect[1]+13,'‹',20,color='#0968f8');text(551,rect[1]+13,'›',20,color='#0968f8',width=20)
            text(69,rect[1]+7,name,12,color=muted,width=455);text(69,rect[1]+23,value,15,bold=True,width=455)
        for rect,label,focus,key,pad,primary in [(self.RESET,'Restaurar padrão do estádio',3,panel_function_key(3),'Y',False),(self.BACK,'Voltar',4,panel_function_key(2),'B',False),(self.SAVE,'Salvar neste estádio',5,panel_function_key(1),'A',True)]:
            draw.rounded_rectangle(rect,10,fill='#b8a06a' if primary else 'white',outline='#c9d3df')
            if self.focus==focus:draw_focus_ring(draw,rect)
            action_label(draw,self.selector,rect,label,key,pad,ink,size=15)
        if self.message:text(24,footer_y(self.HEIGHT),self.message,11,color=muted)
        else:navigation_hint(draw,self.selector,footer_y(self.HEIGHT),'Ver opções / salvar','Voltar')
        return image
