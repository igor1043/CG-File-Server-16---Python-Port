"""Scene controls shared by the pre-match and in-match overlays."""
from PIL import Image
from .cloth_motion_switch import SCENES
from .input_hints import controller_connected, footer_y, navigation_hint, panel_function_key
from .overlay_canvas import OverlayDraw, draw_focus_ring


class ClothSettingsPanel:
    WIDTH = 600
    LABELS = ("Habilitar física de roupas", *(label for _, label in SCENES), "Voltar")
    DETAILS = ("Camisas e calções", "Enquanto você controla os jogadores",
               "Cortes automáticos da partida", "Replay que você abre pelo menu")

    def __init__(self, parent, state, toggle, back, *, prematch=False):
        self.parent = parent
        self.selector = parent.selector
        self.HEIGHT = parent.HEIGHT
        self.state, self.toggle, self.back = state, toggle, back
        self.prematch = prematch
        self.focus = 0

    def targets(self):
        return [(24, 90+i*62, 576, 144+i*62) for i in range(len(self.LABELS))]

    def activate(self, index):
        if index == 4:
            self.back()
        elif 0 <= index < 4:
            self.toggle(index)
            self.selector.render()

    def handle(self, kind, value):
        if kind == 11:
            self.selector.close()
        elif kind == 7:
            self.back()
        elif kind == 16 and 1 <= value <= 5:
            self.activate(value-1)
        elif kind in (4, 5, 9):
            self.focus = (self.focus + (-1 if kind == 4 else 1)) % len(self.LABELS)
            self.selector.render()
        elif kind in (2, 3, 6):
            self.activate(self.focus)
        elif kind in (8, 15):
            x, y = value & 65535, value >> 16 & 65535
            for i, (left, top, right, bottom) in enumerate(self.targets()):
                if left <= x <= right and top <= y <= bottom:
                    self.focus = i
                    if kind == 8:
                        self.activate(i)
                    else:
                        self.selector.render()
                    break

    def render(self):
        image = Image.new("RGBA", (self.WIDTH*2, self.HEIGHT*2))
        draw = OverlayDraw(image)
        font = self.selector.font
        ink, blue, muted = "#344651", "#0968f8", "#65768b"
        draw.rounded_rectangle((0, 0, 599, self.HEIGHT-1), 18, fill="white", outline="#e0e6ee")
        draw.text((24, 20), "Física de roupas", font=font(24, True), fill=ink)
        caption = "Escolha as cenas. Confirme em Aplicar na tela anterior." if self.prematch else "As alterações valem para esta partida e ficam salvas."
        draw.text((24, 57), caption, font=font(15), fill=muted, max_width=552)
        master, mask = self.state()
        values = [master, *(bool(mask & bit) for bit, _ in SCENES)]
        for i, (label, rect) in enumerate(zip(self.LABELS, self.targets())):
            y = rect[1]
            draw.rounded_rectangle(rect, 10, fill="#f4f7fb", outline="#dbe3ed")
            if self.focus == i:
                draw_focus_ring(draw, rect)
            draw.text((39, y+(7 if i < 4 else 15)), label, font=font(17, True), fill=ink, max_width=365)
            if i < 4:
                draw.text((39, y+30), self.DETAILS[i], font=font(13), fill=muted, max_width=365)
                active = values[i]
                draw.rounded_rectangle((425, y+15, 467, y+39), 12, fill=blue if active else "#c3ccd6")
                cx = 455 if active else 437
                draw.ellipse((cx-9, y+18, cx+9, y+36), fill="white")
                draw.text((476, y+17), "Sim" if active else "Não", font=font(13), fill=ink)
            if not controller_connected(self.selector):
                draw.text((529, y+17), panel_function_key(i+1) if i < 4 else "Esc", font=font(13, True), fill=blue)
        if self.parent.message:
            draw.text((24, self.HEIGHT-68), self.parent.message, font=font(12), fill=muted, max_width=552)
        navigation_hint(draw, self.selector, footer_y(self.HEIGHT), "Alterar")
        return image
