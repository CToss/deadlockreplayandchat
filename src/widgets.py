"""Custom flat widgets: a thin rounded scrollbar and a slider whose knob is the app icon."""
import os, tkinter as tk
from palette import BG, PANEL, DEEP, FOREST, BTN_HOT, ACCENT, SAGE

from paths import BUNDLE as HERE


class ModernScrollbar(tk.Canvas):
    """Thin, rounded, arrow-less scrollbar. Drop-in for ttk.Scrollbar (set() / command=view.yview)."""

    def __init__(self, master, command, bg=BG, width=12, **kw):
        super().__init__(master, width=width, bg=bg, highlightthickness=0, bd=0, **kw)
        self.command, self.lo, self.hi = command, 0.0, 1.0
        self.hover = self.drag = False
        self.grab_off = 0.0
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Enter>", lambda e: self.set_hover(True))
        self.bind("<Leave>", lambda e: self.set_hover(False))
        self.bind("<ButtonPress-1>", self.press)
        self.bind("<B1-Motion>", self.motion)
        self.bind("<ButtonRelease-1>", self.release)

    def set(self, lo, hi):
        self.lo, self.hi = float(lo), float(hi)
        self.redraw()

    def set_hover(self, on):
        self.hover = on; self.redraw()

    def thumb(self):
        h = max(1, self.winfo_height())
        top = self.lo * h
        bot = max(self.hi * h, top + 36)                       # never smaller than a grabbable nub
        if bot > h: top, bot = max(0, h - (bot - top)), h
        return top, bot

    def redraw(self):
        self.delete("all")
        if self.lo <= 0.0 and self.hi >= 1.0: return          # everything fits: no thumb
        w, (top, bot) = self.winfo_width(), self.thumb()
        col = ACCENT if self.drag else (BTN_HOT if self.hover else FOREST)
        tw = 6 if not (self.hover or self.drag) else 8         # thumb widens slightly under the cursor
        r = tw / 2
        x = w / 2
        # a fat round-capped line = a pill
        self.create_line(x, top + r + 1, x, max(top + r + 1, bot - r - 1), width=tw, capstyle="round", fill=col)

    def press(self, e):
        top, bot = self.thumb()
        if top <= e.y <= bot:
            self.drag, self.grab_off = True, e.y - top
        else:                                                   # click in the trough: jump there
            h = max(1, self.winfo_height())
            self.command("moveto", max(0.0, min(1.0, (e.y - (bot - top) / 2) / h)))
        self.redraw()

    def motion(self, e):
        if not self.drag: return
        h = max(1, self.winfo_height())
        self.command("moveto", max(0.0, min(1.0, (e.y - self.grab_off) / h)))

    def release(self, e):
        self.drag = False; self.redraw()


class IconSlider(tk.Canvas):
    """Horizontal slider with the app icon as the knob. Calls command(value) as it moves."""

    def __init__(self, master, lo, hi, value, command, bg=PANEL, length=150, step=0.05):
        self.K = 26                                             # knob size
        super().__init__(master, width=length, height=self.K + 4, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.lo, self.hi, self.step, self.command, self.value, self.length = lo, hi, step, command, value, length
        self.hover = False
        self.knob = self.make_knob(self.K)
        self.bind("<Button-1>", self.on_mouse); self.bind("<B1-Motion>", self.on_mouse)
        self.bind("<Enter>", lambda e: self.set_hover(True)); self.bind("<Leave>", lambda e: self.set_hover(False))
        self.redraw()

    def make_knob(self, size):
        try:
            from PIL import Image
            import base64, io
            im = Image.open(os.path.join(HERE, "assets", "app_preview.png")).convert("RGBA").resize((size, size), Image.LANCZOS)
            buf = io.BytesIO(); im.save(buf, "PNG")
            return tk.PhotoImage(data=base64.b64encode(buf.getvalue()))
        except Exception:
            return None

    def set_hover(self, on):
        self.hover = on; self.redraw()

    def set(self, v, notify=False):
        self.value = max(self.lo, min(self.hi, round(v / self.step) * self.step))
        self.redraw()
        if notify: self.command(self.value)

    def x_of(self, v):
        pad = self.K / 2 + 2
        return pad + (v - self.lo) / (self.hi - self.lo) * (self.length - 2 * pad)

    def on_mouse(self, e):
        pad = self.K / 2 + 2
        frac = (e.x - pad) / max(1, self.length - 2 * pad)
        new = max(self.lo, min(self.hi, self.lo + frac * (self.hi - self.lo)))
        new = round(new / self.step) * self.step
        if abs(new - self.value) > 1e-9:
            self.value = new; self.redraw(); self.command(new)

    def redraw(self):
        self.delete("all")
        cy, x = (self.K + 4) / 2, self.x_of(self.value)
        x0 = self.x_of(self.lo)
        self.create_line(x0, cy, self.x_of(self.hi), cy, width=5, capstyle="round", fill=DEEP)       # track
        self.create_line(x0, cy, x, cy, width=5, capstyle="round", fill=ACCENT if self.hover else FOREST)  # filled part
        if self.knob:
            self.create_image(x, cy, image=self.knob)
        else:
            self.create_oval(x - 9, cy - 9, x + 9, cy + 9, fill=ACCENT, outline="")
