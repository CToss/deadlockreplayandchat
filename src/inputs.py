"""Modern flat/rounded replacements for the boxy ttk controls: entry, dropdown, number box, checkbox, button, progress bar.
All of them redraw themselves when the UI scale changes (call rescale_all())."""
import tkinter as tk
import tkinter.font as tkfont
from palette import PANEL, BG, DEEP, FG, DIM, FIELD, FOREST, BTN, BTN_HOT, ACCENT, INK, sc, F
from widgets import ModernScrollbar

ACCENT_HOT = "#e6b45f"
_REG = []


def _track(w):
    _REG.append(w)


def rescale_all():
    for w in list(_REG):
        try:
            if w.winfo_exists(): w.rescale()
            else: _REG.remove(w)
        except tk.TclError:
            if w in _REG: _REG.remove(w)


def rrect(cv, x0, y0, x1, y1, r, **kw):
    r = max(1, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return cv.create_polygon(pts, smooth=True, **kw)


class Shell(tk.Canvas):
    """A rounded field background that hosts content. Border lights up amber when focused."""

    def __init__(self, master, bg, chars):
        super().__init__(master, bg=bg, highlightthickness=0, bd=0)
        self.chars, self.focus, self.hot = chars, False, False
        self.fnt = tkfont.Font(font=F(10))
        _track(self)
        self.bind("<Configure>", lambda e: self.paint())
        self.bind("<Enter>", lambda e: self.set_hot(True)); self.bind("<Leave>", lambda e: self.set_hot(False))

    def set_hot(self, on):
        self.hot = on; self.paint()

    def set_focus(self, on):
        self.focus = on; self.paint()

    def rescale(self):
        self.fnt.configure(size=F(10)[1])
        self.configure(width=self.fnt.measure("0") * self.chars + sc(40), height=self.fnt.metrics("linespace") + sc(14))
        self.layout_inner(); self.paint()

    def layout_inner(self): pass

    def size(self):
        return max(self.winfo_width(), 20), max(self.winfo_height(), 20)

    def frame(self):
        self.delete("frame")
        w, h = self.size()
        col = ACCENT if self.focus else (BTN_HOT if self.hot else FOREST)
        rrect(self, 1, 1, w - 1, h - 1, sc(8), fill=FIELD, outline=col, width=2 if self.focus else 1, tags="frame")
        self.tag_lower("frame")

    def paint(self):
        self.frame()


class ModernEntry(Shell):
    def __init__(self, master, textvariable=None, width=20, bg=PANEL):
        super().__init__(master, bg, width)
        self.entry = tk.Entry(self, textvariable=textvariable, relief="flat", bd=0, bg=FIELD, fg=FG, insertbackground=FG,
                              highlightthickness=0, selectbackground=FOREST, selectforeground=FG, font=self.fnt)
        self.win = self.create_window(0, 0, window=self.entry, anchor="w")
        self.entry.bind("<FocusIn>", lambda e: self.set_focus(True)); self.entry.bind("<FocusOut>", lambda e: self.set_focus(False))
        self.bind("<Button-1>", lambda e: self.entry.focus_set())
        self.rescale()

    def get(self): return self.entry.get()
    def focus_set(self): self.entry.focus_set()

    def paint(self):
        self.frame()
        w, h = self.size()
        self.coords(self.win, sc(11), h / 2); self.itemconfig(self.win, width=max(10, w - 2 * sc(11)))


class ModernSpin(Shell):
    def __init__(self, master, from_=0, to=100, textvariable=None, width=6, bg=PANEL):
        super().__init__(master, bg, width)
        self.lo, self.hi = from_, to
        self.var = textvariable or tk.IntVar(value=from_)
        self.entry = tk.Entry(self, textvariable=self.var, relief="flat", bd=0, bg=FIELD, fg=FG, insertbackground=FG,
                              highlightthickness=0, selectbackground=FOREST, selectforeground=FG, font=self.fnt)
        self.win = self.create_window(0, 0, window=self.entry, anchor="w")
        self.entry.bind("<FocusIn>", lambda e: self.set_focus(True))
        self.entry.bind("<FocusOut>", lambda e: (self.set_focus(False), self.fix()))
        self.entry.bind("<MouseWheel>", lambda e: (self.step(1 if e.delta > 0 else -1), "break")[1])
        self.entry.bind("<Up>", lambda e: self.step(1)); self.entry.bind("<Down>", lambda e: self.step(-1))
        self.bind("<Button-1>", self.click)
        self.rescale()

    def value(self):
        try: return int(self.var.get())
        except (ValueError, tk.TclError): return self.lo

    def fix(self):
        self.var.set(max(self.lo, min(self.hi, self.value())))

    def step(self, d):
        self.var.set(max(self.lo, min(self.hi, self.value() + d)))

    def click(self, e):
        w, h = self.size()
        if e.x > w - sc(26): self.step(1 if e.y < h / 2 else -1)
        else: self.entry.focus_set()

    def paint(self):
        self.frame()
        w, h = self.size()
        self.coords(self.win, sc(11), h / 2); self.itemconfig(self.win, width=max(10, w - sc(11) - sc(28)))
        self.delete("arrows")
        x, a = w - sc(15), sc(3.5)
        col = ACCENT if self.hot or self.focus else DIM
        self.create_line(x - a, h / 2 - sc(2), x, h / 2 - sc(2) - a, x + a, h / 2 - sc(2), fill=col, width=2, tags="arrows")
        self.create_line(x - a, h / 2 + sc(2), x, h / 2 + sc(2) + a, x + a, h / 2 + sc(2), fill=col, width=2, tags="arrows")


class ModernCombo(Shell):
    """Dropdown with the same basics as ttk.Combobox: get / set / current / configure(values=) / textvariable."""

    def __init__(self, master, values=(), textvariable=None, width=14, bg=PANEL, **_):
        super().__init__(master, bg, width)
        self.values = list(values)
        self.var = textvariable or tk.StringVar()
        self.var.trace_add("write", lambda *a: self.paint())
        self.pop = None
        tk.Canvas.configure(self, cursor="hand2")
        self.bind("<Button-1>", lambda e: self.toggle())
        self.rescale()

    def configure(self, cnf=None, **kw):
        if "values" in kw: self.values = list(kw.pop("values"))
        kw.pop("state", None)
        if cnf or kw: return super().configure(cnf, **kw)
    config = configure

    def get(self): return self.var.get()
    def set(self, v): self.var.set(v)

    def current(self, i=None):
        if i is None: return self.values.index(self.get()) if self.get() in self.values else -1
        self.var.set(self.values[i])

    def paint(self):
        self.frame()
        w, h = self.size()
        text = self.get()
        room = w - sc(40)
        while text and self.fnt.measure(text) > room: text = text[:-2]
        self.delete("t")
        self.create_text(sc(11), h / 2, text=text, anchor="w", font=self.fnt, fill=FG, tags="t")
        x, a = w - sc(16), sc(4)
        col = ACCENT if (self.pop or self.hot) else DIM
        self.create_line(x - a, h / 2 - a / 2, x, h / 2 + a / 2, x + a, h / 2 - a / 2, fill=col, width=2, tags="t")

    # ----- popup list -----
    def toggle(self):
        self.close() if self.pop else self.open()

    def open(self):
        if not self.values: return
        p = self.pop = tk.Toplevel(self)
        p.overrideredirect(True); p.configure(bg=FOREST); p.attributes("-topmost", True)
        n = len(self.values); vis = min(n, 10)
        lb = tk.Listbox(p, height=vis, width=1, font=self.fnt, activestyle="none", exportselection=False, bg=FIELD, fg=FG,
                        selectbackground=FOREST, selectforeground=FG, relief="flat", bd=0, highlightthickness=0)
        for v in self.values: lb.insert("end", v)
        cur = self.current()
        if cur >= 0: lb.selection_set(cur); lb.activate(cur); lb.see(cur)
        lb.pack(side="left", fill="both", expand=True, padx=(1, 0), pady=1)
        if n > vis:
            sb = ModernScrollbar(p, lb.yview, bg=FIELD, width=10)
            lb.configure(yscrollcommand=sb.set); sb.pack(side="right", fill="y", pady=1, padx=(0, 1))
        p.update_idletasks()
        w = self.winfo_width()
        p.geometry(f"{w}x{lb.winfo_reqheight() + 2}+{self.winfo_rootx()}+{self.winfo_rooty() + self.winfo_height() + 2}")

        def hover(e):
            i = lb.nearest(e.y); lb.selection_clear(0, "end"); lb.selection_set(i); lb.activate(i)

        def pick(e=None):
            sel = lb.curselection()
            if e is not None and e.type == "5" and sel is not None:         # ButtonRelease: pick what is under the cursor
                sel = (lb.nearest(e.y),)
            if sel:
                self.var.set(self.values[sel[0]]); self.close(); self.event_generate("<<ComboboxSelected>>")

        lb.bind("<Motion>", hover); lb.bind("<ButtonRelease-1>", pick); lb.bind("<Return>", pick)
        p.bind("<Escape>", lambda e: self.close())
        p.bind("<Button-1>", lambda e: self.close() if not (p.winfo_rootx() <= e.x_root < p.winfo_rootx() + p.winfo_width()
                                                         and p.winfo_rooty() <= e.y_root < p.winfo_rooty() + p.winfo_height()) else None)
        self.focus = True; self.paint()
        p.grab_set(); lb.focus_set()

    def close(self):
        p, self.pop = self.pop, None
        if p:
            try: p.grab_release(); p.destroy()
            except tk.TclError: pass
        self.focus = False; self.paint()


class ModernCheck(tk.Frame):
    """Rounded checkbox + label."""

    def __init__(self, master, text, variable, command=None, bg=PANEL, **_):
        super().__init__(master, bg=bg)
        self.var, self.command, self.hot, self.bgc = variable, command, False, bg
        self.box = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.lbl = tk.Label(self, text=text, bg=bg, fg=FG)
        self.box.pack(side="left"); self.lbl.pack(side="left", padx=(sc(8), 0))
        for w in (self, self.box, self.lbl):
            w.bind("<Button-1>", self.toggle); w.configure(cursor="hand2")
            w.bind("<Enter>", lambda e: self.set_hot(True)); w.bind("<Leave>", lambda e: self.set_hot(False))
        variable.trace_add("write", lambda *a: self.paint())
        _track(self); self.rescale()

    def set_hot(self, on):
        self.hot = on; self.paint()

    def toggle(self, e=None):
        self.var.set(not self.var.get())
        if self.command: self.command()

    def rescale(self):
        s = sc(20)
        self.box.configure(width=s, height=s); self.lbl.configure(font=F(10)); self.paint()

    def paint(self):
        try: on = bool(self.var.get())
        except tk.TclError: return
        b = self.box; b.delete("all")
        s = sc(20)
        rrect(b, 1, 1, s - 1, s - 1, sc(6), fill=ACCENT if on else FIELD, outline=ACCENT if (on or self.hot) else FOREST, width=2)
        if on:
            b.create_line(s * .26, s * .52, s * .43, s * .70, s * .76, s * .32, fill=INK, width=max(2, sc(2.5)),
                          capstyle="round", joinstyle="round")


class ModernButton(tk.Canvas):
    """Rounded flat button. accent=True is the amber primary style."""

    def __init__(self, master, text, command=None, accent=False, bg=PANEL, **_):
        super().__init__(master, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.text, self.command, self.accent, self.hot, self.down, self.disabled = text, command, accent, False, False, False
        self.fnt = tkfont.Font(font=F(9, "bold" if accent else "normal"))
        self.bind("<Configure>", lambda e: self.paint())
        self.bind("<Enter>", lambda e: self.set(hot=True)); self.bind("<Leave>", lambda e: self.set(hot=False, down=False))
        self.bind("<ButtonPress-1>", lambda e: self.set(down=True)); self.bind("<ButtonRelease-1>", self.release)
        _track(self); self.rescale()

    def set(self, **kw):
        for k, v in kw.items(): setattr(self, k, v)
        self.paint()

    def release(self, e):
        was = self.down
        self.set(down=False)
        if was and not self.disabled and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height() and self.command:
            self.command()

    def configure(self, cnf=None, **kw):
        if "text" in kw: self.text = kw.pop("text"); self.rescale()
        if "state" in kw: self.disabled = kw.pop("state") == "disabled"; self.paint()
        kw.pop("command", None)
        if cnf or kw: return super().configure(cnf, **kw)
    config = configure

    def rescale(self):
        self.fnt.configure(size=F(9)[1])
        tk.Canvas.configure(self, width=self.fnt.measure(self.text) + sc(30), height=self.fnt.metrics("linespace") + sc(16))
        self.paint()

    def paint(self):
        self.delete("all")
        w, h = max(self.winfo_width(), 10), max(self.winfo_height(), 10)
        if self.accent: fill, hot, fg = ACCENT, ACCENT_HOT, INK
        else: fill, hot, fg = BTN, BTN_HOT, FG
        col = hot if (self.hot and not self.disabled) else fill
        if self.down: col = fill
        if self.disabled: col, fg = DEEP, DIM
        rrect(self, 1, 1, w - 1, h - 1, sc(8), fill=col, outline="")
        self.create_text(w / 2, h / 2 + (1 if self.down else 0), text=self.text, font=self.fnt, fill=fg)


class ModernProgress(tk.Canvas):
    """Thin rounded progress bar; configure(value=0..100) like ttk.Progressbar."""

    def __init__(self, master, bg=BG, maximum=100):
        super().__init__(master, bg=bg, highlightthickness=0, bd=0)
        self.value, self.maximum = 0, maximum
        self.bind("<Configure>", lambda e: self.paint())
        _track(self); self.rescale()

    def configure(self, cnf=None, **kw):
        if "value" in kw: self.value = kw.pop("value"); self.paint()
        if cnf or kw: return super().configure(cnf, **kw)
    config = configure

    def rescale(self):
        tk.Canvas.configure(self, height=sc(10)); self.paint()

    def paint(self):
        self.delete("all")
        w, h = max(self.winfo_width(), 10), max(self.winfo_height(), 4)
        rrect(self, 0, 1, w, h - 1, h / 2, fill=PANEL, outline="")
        fw = w * max(0, min(1, self.value / self.maximum))
        if fw > 2: rrect(self, 0, 1, max(fw, h), h - 1, h / 2, fill=ACCENT, outline="")
