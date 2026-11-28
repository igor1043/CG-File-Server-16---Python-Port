"""Stadium appearance submenus, sharing the current match/stadium context."""
from PIL import Image,ImageOps
from .overlay_canvas import OverlayDraw,draw_focus_ring
from .input_hints import action_label,navigation_hint,footer_y,panel_function_key
from .panel_navigation import move_focus

class StadiumDetailsPanel:
    WIDTH,HEIGHT=600,460
    CARDS=((24,103,576,203),(24,219,576,319))
    BACK=(24,358,576,400)
    def __init__(self,selector):self.selector=selector;self.focus=0;self.images={}
    def show(self):self.selector.prematch_panel=self;self.selector.render()
    def tick(self):pass
    def activate(self,focus):
        if focus==0:
            from .pitch_settings_panel import PitchSettingsPanel
            self.selector.prematch_panel=PitchSettingsPanel(self.selector,back=self.show)
        elif focus==1:
            from .net_settings_panel import NetSettingsPanel
            self.selector.prematch_panel=NetSettingsPanel(self.selector,back=self.show)
        else:self.selector.show_menu();return
        self.selector.render()
    def handle(self,kind,value):
        if kind==11:self.selector.close();return
        if kind==7:self.selector.show_menu();return
        if kind==16:
            if value in (1,2,3):self.activate(value-1)
            return
        targets=[*enumerate(self.CARDS),(2,self.BACK)]
        if kind in (2,3,4,5,9):self.focus=move_focus(self.focus,kind,targets)
        elif kind==6:self.activate(self.focus);return
        elif kind in (8,15):
            x,y=value&65535,value>>16&65535
            for focus,(left,top,right,bottom) in targets:
                if left<=x<=right and top<=y<=bottom:
                    self.focus=focus
                    if kind==8:self.activate(focus);return
        self.selector.render()
    def render(self):
        image=Image.new('RGBA',(1200,self.HEIGHT*2));draw=OverlayDraw(image);font=self.selector.font
        draw.rounded_rectangle((0,0,599,self.HEIGHT-1),18,fill='white',outline='#e0e6ee')
        draw.text((24,22),'Detalhes do estádio',font=font(23,True),fill='#344651')
        draw.text((24,58),'Personalize o campo e os gols deste estádio.',font=font(15),fill='#718697')
        draw.line((24,86,576,86),fill='#b8a06a',width=2)
        for focus,(rect,title,detail) in enumerate(zip(self.CARDS,('Gramado','Redes e traves'),('Estilos e desenho do corte','Formato, malha, modelo e cores'))):
            draw.rounded_rectangle(rect,12,fill='#f5f8fc',outline='#dce5ee')
            if self.focus==focus:draw_focus_ring(draw,rect)
            left,top,_,_=rect
            if focus==0:
                draw.rounded_rectangle((left+18,top+19,left+108,top+80),4,fill='#356747')
                for i in (0,2,4):draw.rounded_rectangle((left+20+i*14,top+21,left+32+i*14,top+78),0,fill='#407b50')
                draw.rounded_rectangle((left+24,top+25,left+102,top+74),0,outline='#e8eee2',width=1)
                draw.line((left+63,top+25,left+63,top+74),fill='#e8eee2');draw.ellipse((left+54,top+41,left+72,top+59),outline='#e8eee2')
            else:
                draw.line(((left+28,top+78),(left+28,top+28),(left+99,top+28),(left+99,top+78)),fill='#3d6c95',width=3)
                for x in range(left+36,left+100,9):draw.line((x,top+29,x,top+77),fill='#99b2c8')
                for y in range(top+38,top+78,10):draw.line((left+29,y,left+98,y),fill='#99b2c8')
            draw.text((left+132,top+24),title,font=font(20,True),fill='#344651')
            draw.text((left+132,top+54),detail,font=font(14),fill='#718697')
        draw.rounded_rectangle(self.BACK,10,fill='white',outline='#c9d3df')
        if self.focus==2:draw_focus_ring(draw,self.BACK)
        action_label(draw,self.selector,self.BACK,'Voltar',panel_function_key(3),'B','#344651')
        navigation_hint(draw,self.selector,footer_y(self.HEIGHT),'Abrir','Voltar');return image
