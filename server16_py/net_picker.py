"""Visual pack browser shared by models, mesh patterns and support colors."""
from PIL import Image
from .overlay_canvas import OverlayDraw, draw_focus_ring, fit_text
from .input_hints import action_label, navigation_hint, footer_y, panel_function_key

class NetAssetPicker:
    def __init__(self, owner, category):
        self.owner=owner;self.category=category;self.options=list(owner.options[category])
        current=getattr(owner.choice,category)
        self.index=next((i for i,(key,_) in enumerate(self.options) if key==current),0)
    def choose(self):
        setattr(self.owner.choice,self.category,self.options[self.index][0]);self.owner.picker=None;self.owner.message='';self.owner.selector.render()
    def back(self):self.owner.picker=None;self.owner.selector.render()
    def handle(self, kind, value):
        if kind==11:self.owner.selector.close();return
        if kind==7:self.back();return
        if kind==16:
            if value==1:self.choose()
            elif value==2:self.back()
            return
        if kind in (2,3,4,5,9,13,14):
            delta={2:-1,3:1,4:-3,5:3,9:1,13:-3,14:3}[kind];self.index=max(0,min(len(self.options)-1,self.index+delta))
        elif kind==6:self.choose();return
        elif kind in (8,15):
            x,y=value&65535,(value>>16)&65535
            if 24<=x<=292 and 670<=y<=712:
                if kind==8:self.back()
                return
            if 308<=x<=576 and 670<=y<=712:
                if kind==8:self.choose()
                return
            for index,rect in self.tiles():
                if rect[0]<=x<=rect[2] and rect[1]<=y<=rect[3]:
                    self.index=index
                    if kind==8:self.choose();return
        self.owner.selector.render()
    def tiles(self):
        first=max(0,(self.index//3-3)*3)
        for position,index in enumerate(range(first,min(len(self.options),first+12))):
            left=24+position%3*186;top=108+position//3*133
            yield index,(left,top,left+176,top+121)
    def render(self):
        owner=self.owner;image=Image.new('RGBA',(1200,owner.HEIGHT*2));draw=OverlayDraw(image)
        draw.rounded_rectangle((0,0,599,owner.HEIGHT-1),18,fill='white',outline='#e0e6ee')
        title={'pitch':'Estilos de gramado','shape':'Formatos da rede','goal':'Modelos de trave','pattern':'Malhas da rede','frame_texture':'Cores dos suportes','color':'Cores e estampas da rede'}[self.category]
        draw.text((24,23),title,font=owner.selector.font(23,True),fill='#344651')
        draw.text((24,63),f'{len(self.options)-1} opções + padrão do estádio',font=owner.selector.font(14),fill='#718697')
        for index,rect in self.tiles():
            key,label=self.options[index];selected=index==self.index
            draw.rounded_rectangle(rect,10,fill='#fbf8ef' if selected else '#f4f7fa',outline='#b8a06a' if selected else '#dce5ee')
            if selected:draw_focus_ring(draw,rect)
            owner.draw_asset(image,draw,self.category,key,(rect[0]+6,rect[1]+6,rect[2]-6,rect[1]+87))
            font=owner.selector.font(13,True);draw.text((rect[0]+8,rect[1]+96),fit_text(draw,label,font,160),font=font,fill='#344651')
        if len(self.options)>12:
            draw.text((24,638),f'{self.index+1} / {len(self.options)} · Setas ou rolagem para ver mais.',font=owner.selector.font(12),fill='#718697')
        for rect,label,key,pad,primary in [(owner.BACK,'Voltar',panel_function_key(2),'B',False),(owner.SAVE,'Selecionar',panel_function_key(1),'A',True)]:
            draw.rounded_rectangle(rect,10,fill='#b8a06a' if primary else 'white',outline='#c9d3df')
            action_label(draw,owner.selector,rect,label,key,pad,'#344651')
        navigation_hint(draw,owner.selector,footer_y(owner.HEIGHT),'Selecionar','Voltar')
        return image
