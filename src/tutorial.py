"""First-run guided tour: dims the app, spotlights one part at a time, and a card with Abrams / Solomon explains it."""
import ctypes, json, os, tkinter as tk
from inputs import ModernCheck
from palette import PANEL, BG, FG, DIM, ACCENT, INK, BTN, BTN_HOT, FOREST, DEEP, sc, F

from paths import DATA
SETTINGS_FILE = os.path.join(DATA, "settings.json")
KEY = "#ff00fe"                                  # overlay: this colour is the transparent spotlight hole
KEY2 = "#010101"                                 # card: near-black, so soft head edges blend into the dimmed app, not pink
HEAD = 72                                        # speaker head size (px, before scale)


def load_settings():
    try:
        return json.load(open(SETTINGS_FILE, encoding="utf-8"))
    except Exception:
        return {}


def save_settings(d):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f: json.dump(d, f)
    except OSError:
        pass


def round_rect(cv, x0, y0, x1, y1, r, **kw):
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return cv.create_polygon(pts, smooth=True, **kw)


class Tutorial:
    def __init__(self, app):
        self.app, self.i, self.alive = app, 0, False
        self.phase, self.tilt_after, self.cfg_after, self.start_mode = 0, None, None, "normal"
        self.head_item, self.frames, self.head_hid, self.head_blank = None, [], None, False
        self.ov_geo = self.card_geo = None
        # (tab to show, widget to spotlight, title, text) -- speakers alternate Abrams, Solomon, Abrams ...
        self.steps = []
        self.hero_ids = ("Abrams", "Solomon")

    def build_steps(self):
        a = self.app

        def cells(f, row, *cols):                           # label + control living in those grid cells
            return [w for c in cols for w in f.grid_slaves(row=row, column=c)]

        def row_part(attr):                                 # a button / tag on the first visible Downloads row
            v = a.views["downloads"]
            for i in v.shown:
                w = getattr(v.rows[i][0], attr, None)
                if w is not None: return [w]
            return v.matches and [v.rows[v.shown[0]][0]] or [a.wrap]

        f = a.filter_f
        checks = lambda: [w for w in a.chat_bar.winfo_children() if isinstance(w, ModernCheck) and w is not a.chat_tr_cb]
        self.steps = [
            (None, None, "Welcome to Replay Finder",
             "I'm Abrams. This app finds Deadlock matches at the rank you want and downloads their replays, "
             "so you can watch them in the game. Want a quick tour?"),
            # --- Matches ---
            ("normal", lambda: [f], "Matches: set your filters",
             "Pick a rank range (From / To), optionally a hero, how many results and how many days back, then press "
             "Search. Min accuracy and Sort by help you find players with sharp aim."),
            ("normal", lambda: [a.wrap], "Matches: your results",
             "Each row shows who won, the player's K/D/A, accuracy and rank, and both teams' heroes: orange is "
             "Hidden King, blue is Archmother. Click a row to select it, Ctrl-click for several."),
            # --- Low Priority ---
            ("lowpri", lambda: [a.tab_btns["lowpri"]], "Low Priority: the penalty queue",
             "This tab searches low-priority matches. Players here have no ranked rating, so their ranks are "
             "estimates, marked with ~."),
            ("lowpri", lambda: cells(f, 1, 4, 5) + cells(f, 2, 4, 5), "Low Priority: hunt for great aim",
             "Raise Min accuracy, or set Sort by to Highest accuracy, to find players with suspiciously good aim. "
             "That sort scans more matches, so it's slower."),
            # --- Downloads ---
            ("downloads", lambda: [a.tab_btns["downloads"], a.dl_bar], "Downloads: everything you have",
             "Every replay you've saved, including ones the game saved itself. Filter by type (normal / low "
             "priority) and by where it came from (this app or in-game)."),
            ("downloads", lambda: row_part("_tag") + row_part("_chat") + row_part("_trash"), "Downloads: tags and buttons",
             "IN-GAME marks replays the game saved itself. The chat bubble jumps to that match's chat, and the red "
             "trash button deletes the replay (it asks first)."),
            # --- Chat ---
            ("chat", lambda: [a.chat_left, a.chat_text], "Chat: read it like in the game",
             "Pick a replay on the left (Read all pulls chat from every replay). Pink bubbles are all chat and "
             "cream ones are team chat, with the player's hero head on the side."),
            ("chat", lambda: [a.chat_search, *checks(), a.chat_tr_cb, a.zoom_frame], "Chat: search, translate, zoom",
             "Search for words, switch All / Team chat, turn on Translate for other languages (it asks first, "
             "since the text goes to Google), and drag the logo knob to make bubbles bigger."),
            # --- General ---
            ("normal", lambda: [*a.bar_btns.values(), a.btn_dl, a.btn_stop], "Selecting and downloading",
             "Download grabs the selected matches (or all of them). Copy IDs and Save IDs export match IDs. "
             "Copy playdemo copies \"playdemo replays/<id>\": paste it into Deadlock's console to watch that replay."),
            ("normal", lambda: [a.out_bar, a.refresh_btn, a.help_btn], "Folder, Refresh and help",
             "Replays save into your Deadlock replays folder so the game can find them. Refresh re-checks it and "
             "redoes the current tab. Click ? any time to see this tour again. Good luck out there!"),
        ]

    # ---------- life cycle ----------
    def start(self):
        if self.alive: return
        a = self.app
        self.build_steps()
        self.alive, self.i, self.start_mode = True, 0, a.mode.get()
        self.ov = self.make_window(KEY)
        self.ov.attributes("-alpha", 0.62)
        self.ov_cv = tk.Canvas(self.ov, bg="#000000", highlightthickness=0, bd=0)
        self.ov_cv.pack(fill="both", expand=True)
        self.card = self.make_window(KEY2)
        self.card_cv = tk.Canvas(self.card, bg=KEY2, highlightthickness=0, bd=0)
        self.card_cv.pack(fill="both", expand=True)
        self.keys = [(k, a.bind(k, f, "+")) for k, f in (("<Escape>", lambda e: self.finish()),
                     ("<Right>", lambda e: self.go(1)), ("<Return>", lambda e: self.go(1)), ("<Left>", lambda e: self.go(-1)))]
        self.cfg_id = a.bind("<Configure>", self.on_configure, "+")
        self.tick()
        self.show()

    def make_window(self, key=KEY):
        w = tk.Toplevel(self.app)
        w.overrideredirect(True); w.transient(self.app)
        w.attributes("-transparentcolor", key)
        w.update_idletasks()
        try:                                                  # make the app the window's owner => always drawn above it
            u = ctypes.windll.user32
            u.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
            u.GetParent.restype = ctypes.c_void_p
            u.SetWindowLongPtrW(u.GetParent(w.winfo_id()), -8, u.GetParent(self.app.winfo_id()))
        except Exception:
            pass
        return w

    def finish(self, done=True):
        if not self.alive: return
        self.alive = False
        for t in (self.tilt_after, self.cfg_after):
            if t: self.app.after_cancel(t)
        for k, fid in self.keys:
            try: self.app.unbind(k, fid)
            except tk.TclError: pass
        try: self.app.unbind("<Configure>", self.cfg_id)
        except tk.TclError: pass
        self.ov.destroy(); self.card.destroy()
        s = load_settings(); s["tutorial_done"] = True; save_settings(s)
        if self.app.mode.get() != self.start_mode: self.app.set_mode(self.start_mode)

    def raise_all(self):
        """Card above the dimming overlay. Z-order only: no moving or resizing, so nothing flickers."""
        try:
            u = ctypes.windll.user32
            u.GetParent.restype = ctypes.c_void_p
            u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
            for w in (self.ov, self.card):                    # HWND_TOP among the app's owned windows; NOSIZE|NOMOVE|NOACTIVATE
                u.SetWindowPos(u.GetParent(w.winfo_id()), 0, 0, 0, 0, 0, 0x13)
        except Exception:
            pass

    def fix_pos(self):
        """A brand-new borderless window can ignore its first position; re-apply only if it really is in the wrong place."""
        if not self.alive: return
        for w, geo in ((self.ov, self.ov_geo), (self.card, self.card_geo)):
            try:
                x, y = (int(v) for v in geo.split("+")[1:3])
                if (w.winfo_rootx(), w.winfo_rooty()) != (x, y): w.geometry(geo)
            except (tk.TclError, ValueError, AttributeError):
                pass

    def go(self, d):
        if not self.alive: return
        n = self.i + d
        if n >= len(self.steps): self.finish(); return
        if n < 0: return
        self.i = n; self.show()

    def on_configure(self, e):
        if e.widget is not self.app or not self.alive: return
        if self.cfg_after: self.app.after_cancel(self.cfg_after)
        self.cfg_after = self.app.after(120, lambda: self.alive and self.show(switch=False))

    # ---------- drawing ----------
    def head(self, who):
        a = self.app
        want = self.hero_ids[who]
        hid = next((i for i, n in a.hero_names.items() if n == want), (6, 85)[who])
        self.head_hid = hid
        self.head_blank = hid not in a.hero_icon_files
        return a.tilt_frames(hid, sc(HEAD))

    def show(self, switch=True):
        a = self.app
        mode, target, title, text = self.steps[self.i]
        if switch and mode and a.mode.get() != mode: a.set_mode(mode)
        a.update_idletasks()
        rx, ry, rw, rh = a.winfo_rootx(), a.winfo_rooty(), a.winfo_width(), a.winfo_height()
        self.ov_geo = f"{rw}x{rh}+{rx}+{ry}"; self.ov.geometry(self.ov_geo)
        cv = self.ov_cv; cv.delete("all")
        holes, p = [], sc(6)
        t = target() if target else None
        for w in (t if isinstance(t, (list, tuple)) else [t]):
            if w is None or not w.winfo_exists() or not w.winfo_ismapped(): continue
            holes.append((w.winfo_rootx() - rx - p, w.winfo_rooty() - ry - p,
                          w.winfo_rootx() - rx + w.winfo_width() + p, w.winfo_rooty() - ry + w.winfo_height() + p))
        for h in holes:
            cv.create_rectangle(*h, fill=KEY, outline=ACCENT, width=sc(3))
        hole = (min(h[0] for h in holes), min(h[1] for h in holes), max(h[2] for h in holes), max(h[3] for h in holes)) if holes else None
        self.raise_all()
        self.draw_card(rx, ry, rw, rh, holes, title, text)

    def draw_card(self, rx, ry, rw, rh, holes, title, text):
        who = self.i % 2                                           # 0 = Abrams (bottom-left), 1 = Solomon (top-right)
        cv = self.card_cv; cv.delete("all")
        M, CW = sc(44), sc(430)                                    # margin for the heads that overhang the card
        tf, bf, sf = F(13, "bold"), F(10), F(9)
        # measure text height with a hidden item
        t_id = cv.create_text(0, 0, text=text, font=bf, width=CW - sc(40), anchor="nw")
        x0, y0, x1, y1 = cv.bbox(t_id); cv.delete(t_id)
        th = y1 - y0
        CH = sc(24) + sc(26) + th + sc(18) + sc(40) + sc(16)       # pad + title + text + gap + buttons + pad
        W, H = CW + 2 * M, CH + 2 * M
        cv.configure(width=W, height=H)
        round_rect(cv, M + 4, M + 6, M + CW + 4, M + CH + 6, sc(14), fill="#0e0d0e", outline="")       # soft shadow
        round_rect(cv, M, M, M + CW, M + CH, sc(14), fill=PANEL, outline=ACCENT, width=2)
        cv.create_text(M + sc(22), M + sc(20), text=title, font=tf, fill=ACCENT, anchor="nw", width=CW - sc(110))
        cv.create_text(M + sc(22), M + sc(20) + sc(30), text=text, font=bf, fill=FG, anchor="nw", width=CW - sc(44))
        by = M + CH - sc(34)
        # buttons: Skip beside Abrams (bottom-left); Back / Next on the right
        sx = M + sc(72) if who == 0 else M + sc(22)
        self.button(cv, sx, by, "Skip tutorial", self.finish, flat=True, anchor="w")
        last = self.i == len(self.steps) - 1
        self.button(cv, M + CW - sc(22), by, "Done" if last else "Next  ▸", lambda: self.go(1), anchor="e", accent=True)
        if self.i > 0:
            self.button(cv, M + CW - sc(22) - sc(96 if not last else 80), by, "◂  Back", lambda: self.go(-1), anchor="e")
        cx, anc = (M + CW - sc(16), "ne") if who == 0 else (M + CW - sc(86), "e")      # step counter, clear of Solomon's head
        cv.create_text(cx, M + sc(10) + (0 if who == 0 else 0), text=f"{self.i + 1} / {len(self.steps)}", font=sf, fill=DIM, anchor=anc)
        # the speaker's head overlaps the card corner like a chat bubble
        self.head_item = None
        self.frames = self.head(who)
        hx, hy = (M + sc(8), M + CH - sc(10)) if who == 0 else (M + CW - sc(8), M + sc(10))
        self.head_item = cv.create_image(hx, hy, image=self.frames[self.phase % len(self.frames)])
        # place the card: next to the spotlight, never on top of it
        px, py = (int(v) for v in self.place(rx, ry, rw, rh, holes, W, H, M))
        geo = f"{W}x{H}+{px}+{py}"
        self.card_geo = geo; self.card.geometry(geo); self.raise_all()
        # a freshly created borderless window can ignore its first position, so apply it again once it is mapped
        for ms in (40, 250): self.app.after(ms, self.fix_pos)

    def button(self, cv, x, y, text, cmd, anchor="w", accent=False, flat=False):
        fg = INK if accent else (DIM if flat else FG)
        bg = ACCENT if accent else (PANEL if flat else BTN)
        b = tk.Label(cv, text=text, bg=bg, fg=fg, font=F(10, "bold" if accent else ""), cursor="hand2",
                     padx=sc(12), pady=sc(5))
        hot = "#e6b45f" if accent else (PANEL if flat else BTN_HOT)
        b.bind("<Enter>", lambda e: b.config(bg=hot, fg=FG if flat else fg)); b.bind("<Leave>", lambda e: b.config(bg=bg, fg=fg))
        b.bind("<Button-1>", lambda e: cmd())
        cv.create_window(x, y, window=b, anchor=anchor)

    def place(self, rx, ry, rw, rh, holes, W, H, M):
        """Top-left of the card window in screen coords: the spot nearest the spotlights that covers none of them."""
        cw, ch = W - 2 * M, H - 2 * M
        if not holes:
            return rx + (rw - cw) / 2 - M, ry + (rh - ch) / 2 - M
        gx = sum((h[0] + h[2]) / 2 for h in holes) / len(holes)
        gy = sum((h[1] + h[3]) / 2 for h in holes) / len(holes)
        gap = sc(14)
        best = None
        for y in range(8, int(rh - ch - 8) + 1, 20):
            for x in range(8, int(rw - cw - 8) + 1, 20):
                if any(x < h[2] + gap and x + cw > h[0] - gap and y < h[3] + gap and y + ch > h[1] - gap for h in holes):
                    continue                                          # would cover a spotlight
                dist = (x + cw / 2 - gx) ** 2 + (y + ch / 2 - gy) ** 2
                if best is None or dist < best[0]: best = (dist, x, y)
        x, y = (best[1], best[2]) if best else (rw - cw - 8, rh - ch - 8)
        return rx + x - M, ry + y - M

    def tick(self):
        """Head tilts left / right every half second, like in the chat."""
        if not self.alive: return
        self.phase ^= 1
        a = self.app
        if self.head_blank and self.head_hid in a.hero_icon_files:      # head's icon was still downloading (first run): redraw now
            self.show(switch=False); return
        try:
            if self.head_item and len(self.frames) > 1:
                self.card_cv.itemconfig(self.head_item, image=self.frames[self.phase])
        except tk.TclError:
            pass
        self.tilt_after = self.app.after(500, self.tick)
