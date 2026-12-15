"""Chat tab for the Deadlock replay app: read the in-game chat out of downloaded replays.
Mixed into App (see deadlock_replays.py)."""
import ctypes, json, os, re, threading, time, tkinter as tk, urllib.parse, urllib.request
import tkinter.font as tkfont
from tkinter import messagebox, ttk

from widgets import ModernScrollbar, IconSlider
from inputs import ModernEntry, ModernCheck, ModernButton
from palette import SEL, BG, PANEL, ROW, ROW_SEL, FG, DIM, WIN, LOSS, ACCENT, INGAME, BTN, BTN_HOT, FIELD, DEEP, INK, FOREST

import demochat

TEAM_COL = {"Team0": "#e0a145", "Team1": "#5aa9e6"}
TEAM_TITLE = {"Team0": "Hidden King", "Team1": "Archmother"}          # orange side / blue side
TEAM_NAME = {k: v.upper() for k, v in TEAM_TITLE.items()}
from paths import DATA
CHATS_FILE = os.path.join(DATA, "chats.json")
# In-game chat bubble look (colours sampled from a Deadlock screenshot; font = the game's own Reaver)
BUBBLE_ALL, BUBBLE_TEAM, BUBBLE_INK = "#dab8b1", "#dedacb", "#2d201d"   # all chat = pink, allies chat = cream
HILITE = "#f2c94c"
CS = [1.0]                                                           # chat zoom (the slider), independent of the window size
def csc(n): return max(1, round(n * CS[0]))
def cF(size, *style, family="Segoe UI"): return (family, max(6, round(size * CS[0])), *style)
def sc(n): return n                                                  # chat panels around the transcript don't zoom
def F(size, *style, family="Segoe UI"): return (family, size, *style)
TR_INK = "#6a5650"                                                       # translated text inside a bubble
TRANS_FILE = os.path.join(DATA, "translations.json")
# For Latin-script text the language is auto-detected, but only these are trusted (slang gets mislabelled otherwise)
TRUSTED_LATIN = {"es", "pt", "de", "fr", "tr", "pl", "it", "nl", "id", "ro", "cs", "sv", "fi", "hu", "da", "no", "vi", "tl", "sk", "hr"}
SCRIPTS = (("ru", "\u0400-\u04ff"), ("ko", "\uac00-\ud7af\u1100-\u11ff"), ("ja", "\u3040-\u30ff"),
           ("zh-CN", "\u4e00-\u9fff"), ("ar", "\u0600-\u06ff"), ("th", "\u0e00-\u0e7f"), ("he", "\u0590-\u05ff"),
           ("el", "\u0370-\u03ff"))


def script_hint(text):
    """Language code implied by the writing system (Cyrillic -> ru ...), or None for Latin script."""
    for lang, rng in SCRIPTS:
        if re.search(f"[{rng}]", text): return lang
    return None


def _gtx(text, sl):
    q = {"client": "gtx", "sl": sl, "tl": "en", "dt": "t", "q": text[:500]}
    req = urllib.request.Request("https://translate.googleapis.com/translate_a/single?" + urllib.parse.urlencode(q),
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        d = json.load(r)
    return "".join(seg[0] for seg in d[0] if seg[0]).strip(), (d[2] or "")


def translate(text):
    """Translate one chat line to English via Google Translate's free web endpoint.
    Returns (translation, language) -- translation is "" when no translation is needed -- or raises on network errors."""
    hint = script_hint(text)
    out, lang = _gtx(text, hint or "auto")
    same = (not out) or out.lower() == text.strip().lower()
    if same and not hint and lang in TRUSTED_LATIN:
        # Mixed-language line ("qui r u from twitter"): the service gives it back untouched, so try forcing other languages.
        for sl in ("es", "pt", "fr", "de", "it", "tr"):
            if sl == lang and sl != "es": continue
            o2, _ = _gtx(text, sl)
            if o2 and o2.lower() != text.strip().lower():
                return o2, lang
            time.sleep(0.1)
    if same: return "", lang
    if not hint and lang not in TRUSTED_LATIN: return "", lang         # probably English slang, leave it
    return out, lang


def rrect(cv, x0, y0, x1, y1, r, **kw):
    """Rounded rectangle on a canvas."""
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
           x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return cv.create_polygon(pts, smooth=True, **kw)


def wrap_lines(text, font, width):
    """Greedy word wrap using real font metrics; very long words are broken."""
    lines, cur = [], ""
    for word in text.split(" "):
        trial = word if not cur else cur + " " + word
        if font.measure(trial) <= width:
            cur = trial; continue
        if cur: lines.append(cur)
        while font.measure(word) > width and len(word) > 1:      # break a word that can't fit on a line
            k = len(word)
            while k > 1 and font.measure(word[:k]) > width: k -= 1
            lines.append(word[:k]); word = word[k:]
        cur = word
    lines.append(cur)
    return lines


def fmt_time(tick, rate):
    s = int(tick / (rate or 64))
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


class ChatTab:
    # ---------- setup ----------
    def init_chat(self):
        try:
            self.chats = json.load(open(CHATS_FILE, encoding="utf-8"))
        except Exception:
            self.chats = {}
        self.chat_sel, self.chat_cards, self.chat_lines, self.chat_bubbles = None, {}, [], []
        self._chat_w = 0
        self.chat_tilts, self._tilt_phase = [], 0
        self.after(500, self.tilt_tick)
        self.chat_q = tk.StringVar()
        self.chat_all = tk.BooleanVar(value=True)
        self.chat_team = tk.BooleanVar(value=True)
        self.chat_src = tk.StringVar(value="all")        # all / ingame / tool
        self.chat_type = tk.StringVar(value="all")       # all / normal / lowpri
        self.chat_tr = tk.BooleanVar(value=False)        # show translations (opt-in: it sends the text to Google)
        self._tr_ok, self._tr_busy = False, False
        try:
            self.trans = json.load(open(TRANS_FILE, encoding="utf-8"))
        except Exception:
            self.trans = {}

    def build_chat_ui(self):
        f = self.chat_f = tk.Frame(self, bg=BG)
        f.columnconfigure(1, weight=1); f.rowconfigure(0, weight=1)

        # left column: downloaded replays
        left = self.chat_left = tk.Frame(f, bg=PANEL); left.grid(row=0, column=0, sticky="ns", padx=(0, 6))
        self.reg(left, lambda: dict(width=sc(300)))
        left.pack_propagate(False)
        hdr = tk.Frame(left, bg=PANEL); hdr.pack(fill="x", padx=10, pady=(10, 2))
        hl = tk.Label(hdr, text="Downloaded replays", bg=PANEL, fg=FG); hl.pack(side="left")
        self.reg(hl, lambda: dict(font=F(10, "bold")))
        ModernButton(hdr, "Read all", lambda: self.thread(self.chat_index_all)).pack(side="right")
        self.chat_status = tk.Label(left, text="", bg=PANEL, fg=DIM, anchor="w")
        self.reg(self.chat_status, lambda: dict(font=F(8)))
        self.chat_status.pack(fill="x", padx=10)
        for var, opts in ((self.chat_src, (("all", "All"), ("ingame", "In-game"), ("tool", "Downloaded"))),
                          (self.chat_type, (("all", "Any type"), ("normal", "Normal"), ("lowpri", "Low prio")))):
            row = tk.Frame(left, bg=PANEL); row.pack(fill="x", padx=8, pady=(4, 0))
            for val, text in opts:
                rb = tk.Radiobutton(row, text=text, value=val, variable=var, indicatoron=0, bg=BTN, fg=FG,
                                    selectcolor=SEL, activebackground=BTN_HOT, activeforeground=FG, relief="flat", bd=0,
                                    command=self.refresh_chat_list)
                self.reg(rb, lambda: dict(font=F(8), padx=sc(8), pady=sc(3)))
                rb.pack(side="left", padx=2)
        lw =tk.Frame(left, bg=PANEL); lw.pack(fill="both", expand=True, padx=4, pady=4)
        self.chat_canvas = tk.Canvas(lw, bg=PANEL, highlightthickness=0)
        sb = ModernScrollbar(lw, self.chat_canvas.yview, bg=PANEL)
        self.chat_list = tk.Frame(self.chat_canvas, bg=PANEL)
        self.chat_list.bind("<Configure>", lambda e: self.chat_canvas.configure(scrollregion=self.chat_canvas.bbox("all")))
        wid = self.chat_canvas.create_window((0, 0), window=self.chat_list, anchor="nw")
        self.chat_canvas.bind("<Configure>", lambda e: self.chat_canvas.itemconfig(wid, width=e.width))
        self.chat_canvas.configure(yscrollcommand=sb.set)
        self.chat_canvas.pack(side="left", fill="both", expand=True); sb.pack(side="right", fill="y")

        # right column: transcript
        right = tk.Frame(f, bg=PANEL); right.grid(row=0, column=1, sticky="nsew")
        self.chat_title = tk.Label(right, text="Pick a replay on the left", bg=PANEL, fg=FG, anchor="w")
        self.reg(self.chat_title, lambda: dict(font=F(12, "bold")))
        self.chat_title.pack(fill="x", padx=12, pady=(10, 0))
        self.chat_sub = tk.Label(right, text="Chat is read straight from the replay file (takes a few seconds the first time).",
                                 bg=PANEL, fg=DIM, anchor="w")
        self.reg(self.chat_sub, lambda: dict(font=F(9)))
        self.chat_sub.pack(fill="x", padx=12)
        self.chat_roster = tk.Frame(right, bg=PANEL); self.chat_roster.pack(fill="x", padx=12, pady=6)

        bar = self.chat_bar = tk.Frame(right, bg=PANEL); bar.pack(fill="x", padx=12, pady=(0, 4))
        tk.Label(bar, text="Search", bg=PANEL, fg=DIM).pack(side="left")
        self.chat_search = ModernEntry(bar, textvariable=self.chat_q, width=6); self.chat_search.pack(side="left", padx=6)
        for text, var in (("All chat", self.chat_all), ("Team chat", self.chat_team)):
            ModernCheck(bar, text, var, command=self.render_chat).pack(side="left", padx=6)
        self.chat_tr_cb = ModernCheck(bar, "Translate", self.chat_tr, command=self.on_translate_toggle)
        self.chat_tr_cb.pack(side="left", padx=6)
        ModernButton(bar, "Copy transcript", self.copy_chat).pack(side="right")
        # chat size: slider whose knob is the app icon (sits just left of Copy transcript)
        zf = self.zoom_frame = tk.Frame(bar, bg=PANEL); zf.pack(side="right", padx=(0, 8))
        self.zoom = IconSlider(zf, 0.7, 2.0, CS[0], self.on_zoom, bg=PANEL, length=96)
        self.zoom.pack(side="left")
        self.zoom_lbl = tk.Label(zf, text=f"{round(CS[0] * 100)}%", bg=PANEL, fg=FG, width=5, anchor="w")
        self.zoom_lbl.pack(side="left")
        self._zoom_after = None
        self.chat_q.trace_add("write", lambda *a: self.render_chat())

        tw = tk.Frame(right, bg=PANEL); tw.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.chat_text = t = tk.Text(tw, bg=DEEP, fg=FG, relief="flat", bd=0, wrap="word", cursor="arrow",
                                     state="disabled", selectbackground=ROW_SEL, insertwidth=0, height=1, width=10)   # tiny request: it fills the space, so zoom never pushes other widgets
        self.reg(t, lambda: dict(padx=csc(10), pady=csc(8), font=cF(10), spacing1=csc(4), spacing3=csc(4)))
        ts = ModernScrollbar(tw, t.yview, bg=PANEL); t.configure(yscrollcommand=ts.set)
        ts.pack(side="right", fill="y"); t.pack(side="left", fill="both", expand=True)
        self.init_chat_fonts()
        t.bind("<Configure>", self.on_chat_resize)
        t.tag_configure("empty", foreground=DIM)
        self.reg(t, lambda: (t.tag_configure("empty", font=F(10, "italic")), {})[1])

    # ---------- data ----------
    def save_chats(self):
        with open(CHATS_FILE, "w", encoding="utf-8") as f: json.dump(self.chats, f)

    def chat_cached(self, mid):
        c = self.chats.get(str(mid))
        try: size = os.path.getsize(os.path.join(self.outdir.get(), f"{mid}.dem"))
        except OSError: return None
        return c if c and c.get("size") == size else None

    def read_chat(self, mid):
        path = os.path.join(self.outdir.get(), f"{mid}.dem")
        try:
            r = demochat.parse_demo(path)
        except Exception as e:
            self.say(f"{mid}: couldn't read chat ({e})")
            self.after(0, lambda: self.chat_sub.config(text=f"Couldn't read this replay: {e}"))
            return
        r["size"] = os.path.getsize(path)
        self.chats[str(mid)] = r
        self.save_chats()
        self.after(0, lambda: self.chat_done(mid))

    def chat_done(self, mid):
        self.update_chat_count(mid)
        if self.chat_sel == mid and self.mode.get() == "chat":
            self.show_chat(mid)

    def chat_index_all(self):
        ids = [i for i in self.local_ids() if not self.chat_cached(i)]
        for k, mid in enumerate(ids, 1):
            self.after(0, lambda k=k, n=len(ids): self.chat_status.config(text=f"Reading replay {k} of {n}..."))
            self.read_chat(mid)
        self.after(0, self.update_chat_status)

    # ---------- left list ----------
    def update_chat_status(self):
        ids = self.local_ids()
        read = sum(1 for i in ids if self.chat_cached(i))
        shown = len(self.chat_cards)
        of = f"{shown} of {len(ids)}" if shown != len(ids) else f"{len(ids)}"
        self.chat_status.config(text=f"{of} replays  ·  {read} read")

    def update_chat_count(self, mid):
        card = self.chat_cards.get(mid)
        if card:
            c = self.chat_cached(mid)
            card[2].config(text=f"{len(c['msgs'])} messages" if c else "not read yet")
        self.update_chat_status()

    def refresh_chat_list(self):
        if not self.chat_f.winfo_manager(): return
        shown = []
        for mid in self.local_ids():
            m = self.lib.get(str(mid))
            src = m.get("src", "tool") if m else "ingame"
            low = bool(m and (m.get("low_pri") or m.get("low_pri_pool")))
            if self.chat_src.get() not in ("all", src): continue
            if self.chat_type.get() == "lowpri" and not low: continue
            if self.chat_type.get() == "normal" and (low or not m): continue
            shown.append((mid, m, src))
        # nothing changed since the last build (same replays, ranks, read-state): keep the cards that exist
        sig = tuple((mid, src, self.match_rank_text(m) if m else None, (c := self.chat_cached(mid)) and len(c["msgs"]))
                                  for mid, m, src in shown)
        if sig == getattr(self, "_chat_sig", None) and self.chat_cards:
            self.paint_chat_cards(); self.update_chat_status(); return
        self._chat_sig = sig
        for w in self.chat_list.winfo_children(): w.destroy()
        self.chat_cards = {}
        for mid, m, src in shown:
            card = tk.Frame(self.chat_list, bg=ROW, padx=sc(10), pady=sc(6), cursor="hand2")
            card.pack(fill="x", pady=2, padx=2)
            top = tk.Frame(card, bg=ROW); top.pack(fill="x")
            l1 = tk.Label(top, text=str(mid), bg=ROW, fg=FG, font=F(10, "bold")); l1.pack(side="left")
            parts = [card, top, l1]
            if src == "ingame":
                pill = tk.Label(top, text="IN-GAME", bg=INGAME, fg=INK, font=F(7, "bold"), padx=sc(5))
                pill.pack(side="right")
            if m:
                rank = self.match_rank_text(m)
                when = f"{str(m.get('start_time', ''))[:16]}  ·  {(m.get('duration_s') or 0) // 60}m"
            else:
                rank, when = "Unknown match", ""
            l2 = tk.Label(card, text=rank, bg=ROW, fg=ACCENT, anchor="w", font=F(9, "bold")); l2.pack(fill="x")
            l3 = tk.Label(card, text=when, bg=ROW, fg=DIM, anchor="w", font=F(8)); l3.pack(fill="x")
            c = self.chat_cached(mid)
            l4 = tk.Label(card, text=f"{len(c['msgs'])} messages" if c else "not read yet", bg=ROW,
                          fg=WIN if c else DIM, anchor="w", font=F(8))
            l4.pack(fill="x")
            parts += [l2, l3, l4]
            self.chat_cards[mid] = (card, parts, l4)
            for w in parts:
                w.bind("<Button-1>", lambda e, mid=mid: self.open_chat(mid))
        self.paint_chat_cards()
        self.update_chat_status()

    def paint_chat_cards(self):
        for mid, (card, parts, _) in self.chat_cards.items():
            col = ROW_SEL if mid == self.chat_sel else ROW
            for w in parts: w.configure(bg=col)

    # ---------- transcript ----------
    def open_chat(self, mid):
        self.chat_sel = mid
        self.paint_chat_cards()
        if self.chat_cached(mid):
            self.show_chat(mid); return
        self.chat_title.config(text=f"Match {mid}")
        self.chat_sub.config(text="Reading the replay... (a few seconds)")
        for w in self.chat_roster.winfo_children(): w.destroy()
        self.clear_chat_text()
        self.thread(lambda: self.read_chat(mid))

    def clear_chat_text(self):
        self.chat_text.config(state="normal"); self.chat_text.delete("1.0", "end"); self.chat_text.config(state="disabled")

    def players_by_account(self, mid):
        m = self.lib.get(str(mid))
        return {p["account_id"]: p for p in m.get("players", []) if p.get("account_id")} if m else {}

    def show_chat(self, mid):
        c = self.chat_cached(mid)
        if not c: return
        m = self.lib.get(str(mid))
        self.chat_title.config(text=f"Match {mid}")
        bits = []
        if m:
            bits.append(self.match_rank_text(m))
            if m.get("start_time"): bits.append(str(m["start_time"])[:16])
            if m.get("duration_s"): bits.append(f"{m['duration_s'] // 60}m")
        bits.append(f"{len(c['msgs'])} messages")
        bits.append("times = time into the replay")
        self.chat_sub.config(text="  ·  ".join(bits))
        self.build_roster(mid, c, m)
        self.render_chat()
        if self.chat_tr.get(): self.translate_current()

    def build_roster(self, mid, c, m):
        for w in self.chat_roster.winfo_children(): w.destroy()
        by = self.players_by_account(mid)
        cols = {}
        for slot, (name, aid) in sorted(c["players"].items(), key=lambda x: int(x[0])):
            pl = by.get(aid)
            cols.setdefault(pl["team"] if pl else "?", []).append((name, pl))
        for ci, team in enumerate(sorted(cols)):
            col = tk.Frame(self.chat_roster, bg=PANEL); col.grid(row=0, column=ci, sticky="n", padx=(0, sc(22)))
            head = TEAM_NAME.get(team, "PLAYERS")
            if m and m.get("winning_team") and team in TEAM_NAME:
                head += "  ·  " + ("Victory" if m["winning_team"] == team else "Defeat")
            tk.Label(col, text=head, bg=PANEL, fg=TEAM_COL.get(team, DIM),
                     font=F(8, "bold")).grid(row=0, column=0, columnspan=2, sticky="w")
            for k, (name, pl) in enumerate(cols[team]):
                cell = tk.Frame(col, bg=PANEL); cell.grid(row=1 + k % 3, column=k // 3, sticky="w", padx=(0, sc(12)), pady=1)
                if pl:
                    tk.Label(cell, image=self.icon(pl["hero_id"], sc(22)), bg=PANEL).pack(side="left", padx=(0, sc(4)))
                tk.Label(cell, text=name[:16], bg=PANEL, fg=TEAM_COL.get(team, FG), font=F(9)).pack(side="left")

    # ---------- translation ----------
    def on_translate_toggle(self):
        if self.chat_tr.get() and not self._tr_ok:
            if not messagebox.askokcancel("Translate chat",
                    "Turning this on sends the chat message text (not names) from the replay you're viewing to "
                    "Google Translate's free web service, to translate it to English.\n\nTranslations are saved on this "
                    "computer so each line is only sent once. Continue?"):
                self.chat_tr.set(False); return
            self._tr_ok = True
        self.render_chat()
        if self.chat_tr.get(): self.translate_current()

    def translate_current(self):
        mid = self.chat_sel
        c = self.chat_cached(mid) if mid else None
        if not c or self._tr_busy: return
        todo = []
        for _, _, text, _ in c["msgs"]:
            t = text.strip()
            if t and re.search(r"[^\W\d_]", t) and t not in self.trans and t not in todo: todo.append(t)
        if not todo: return
        self._tr_busy = True

        def work():
            done, failed = 0, False
            try:
                for t in todo:
                    if mid != self.chat_sel or not self.chat_tr.get(): break      # user moved on: stop, the new replay is next
                    try:
                        out, lang = translate(t)
                    except Exception as e:
                        self.say(f"Translation stopped: {e}"); failed = True; break
                    self.trans[t] = {"t": out, "l": lang}
                    done += 1
                    if done % 5 == 0: self.after(0, self.refresh_translations)
                    time.sleep(0.15)
            finally:
                self._tr_busy = False
                try:
                    with open(TRANS_FILE, "w", encoding="utf-8") as f: json.dump(self.trans, f, ensure_ascii=False)
                except OSError:
                    pass
                # Redraw only if something changed, and never auto-retry after an error: retrying instantly forever
                # (network down) redrew the whole transcript in a loop = the flicker.
                if done: self.after(0, self.refresh_translations)
                if self.chat_tr.get() and not failed and (done or mid != self.chat_sel):
                    self.after(0, self.translate_current)                         # picks up whatever replay is open now
        threading.Thread(target=work, daemon=True).start()
        self.say(f"Translating {len(todo)} new chat lines...")

    def translation_for(self, text):
        e = self.trans.get(text.strip()) if self.chat_tr.get() else None
        return (e or {}).get("t") or None

    # ---------- in-game style bubbles ----------
    def init_chat_fonts(self):
        """Register the game's own Reaver font (loose files in the Deadlock install) and build the chat fonts."""
        fam = "Segoe UI"
        fdir = os.path.join(os.path.dirname(self.outdir.get()), "panorama", "fonts")
        try:
            for name in ("reaver-regular.otf", "reaver-semibold.otf", "reaver-bold.otf"):
                p = os.path.join(fdir, name)
                if os.path.exists(p):
                    ctypes.windll.gdi32.AddFontResourceExW(p, 0x10, 0)      # FR_PRIVATE: only for this process
            found = [f for f in tkfont.families() if f.lower().startswith("reaver")]
            if found: fam = "Reaver" if "Reaver" in found else found[0]
        except Exception:
            pass
        self.chat_family = fam
        self.cf_bubble = tkfont.Font(family=fam, size=11, weight="bold")
        self.cf_name = tkfont.Font(family=fam, size=10, weight="bold")
        self.cf_small = tkfont.Font(family=fam, size=9)
        self.cf_tiny = tkfont.Font(family=fam, size=8, weight="bold")
        self.cf_tr = tkfont.Font(family=fam, size=10, slant="italic")
        self._cf_base = [(self.cf_bubble, 11), (self.cf_name, 10), (self.cf_small, 9), (self.cf_tiny, 8), (self.cf_tr, 10)]
        self.apply_chat_scale()

    def apply_chat_scale(self):
        for f, base in getattr(self, "_cf_base", []):
            f.configure(size=max(6, round(base * CS[0])))

    def on_chat_resize(self, e):
        if abs(e.width - self._chat_w) > 40 and self.chat_sel:
            self._chat_w = e.width
            if getattr(self, "_chat_after", None): self.after_cancel(self._chat_after)
            self._chat_after = self.after(250, self.render_chat)

    def tilt_frames(self, hid, size):
        """[left-tilt, right-tilt] images of a hero head. Needs Pillow; without it the head just stays still."""
        key = ("tilt", hid, size)
        if key in self.icon_cache: return self.icon_cache[key]
        frames = [self.icon(hid, size)]
        path = self.hero_icon_files.get(hid)
        if not path: return frames                      # icon not downloaded yet: blank for now, don't remember it
        try:
            from PIL import Image
            import base64, io
            if not (path and os.path.exists(path)): raise ValueError
            src = Image.open(path).convert("RGBA").resize((size * 3, size * 3), Image.LANCZOS)
            pad = Image.new("RGBA", (size * 4, size * 4), (0, 0, 0, 0))      # room so the corners don't get clipped
            pad.paste(src, (size // 2, size // 2))
            out, full = [], round(size * 4 / 3)
            for ang in (6, -6):
                im = pad.rotate(ang, resample=Image.BICUBIC).resize((full, full), Image.LANCZOS)
                buf = io.BytesIO(); im.save(buf, "PNG")
                out.append(tk.PhotoImage(data=base64.b64encode(buf.getvalue())))
            frames = out
        except Exception:
            pass
        self.icon_cache[key] = frames
        return frames

    def tilt_tick(self):
        self._tilt_phase ^= 1
        try:
            if self.chat_f.winfo_manager():
                t = self.chat_text; top = t.winfo_rooty(); bot = top + t.winfo_height()
                for cv, item, frames in self.chat_tilts:
                    y = cv.winfo_rooty()
                    if y + cv.winfo_height() > top and y < bot:             # only animate what's on screen
                        cv.itemconfig(item, image=frames[self._tilt_phase])
        except tk.TclError:
            pass
        self.after(500, self.tilt_tick)

    def make_bubble(self, parent, hid, team, name, hero, ts, allc, text, q, maxw, tr=None):
        """One chat message drawn like the game: hero icon over a pale rounded bubble, dark bold text."""
        ICON, X0, HEAD, PADX, PADY, EDGE = csc(48), csc(26), csc(28), csc(36), csc(9), csc(16)
        fb = self.cf_bubble
        lines = wrap_lines(text, fb, maxw - X0 - PADX - EDGE)
        lh = fb.metrics("linespace")
        bw = max(csc(80), max(fb.measure(l) for l in lines) + PADX + EDGE)
        bh = len(lines) * lh + 2 * PADY
        tr_lines, lh2 = [], self.cf_tr.metrics("linespace")
        if tr:                                               # translation goes under the original text
            tr_lines = wrap_lines("→ " + tr, self.cf_tr, maxw - X0 - PADX - EDGE)
            bw = max(bw, max(self.cf_tr.measure(l) for l in tr_lines) + PADX + EDGE)
            bh += len(tr_lines) * lh2 + csc(9)
        cy = HEAD + bh / 2                                   # icon is centred on the bubble's left edge
        H = int(max(HEAD + bh, cy + ICON / 2)) + csc(6)
        cv = tk.Canvas(parent, width=maxw, height=H, bg=parent.cget("bg"), highlightthickness=0, bd=0, cursor="arrow")
        col = TEAM_COL.get(team, DIM)
        fill = BUBBLE_ALL if allc else BUBBLE_TEAM
        # bubble + little speech tail
        rrect(cv, X0, HEAD, X0 + bw, HEAD + bh, csc(10), fill=fill, outline="")
        cv.create_polygon(X0 + csc(66), HEAD + 1, X0 + csc(74), HEAD - csc(8), X0 + csc(84), HEAD + 1, fill=fill, outline="")
        # text (with search hits highlighted)
        for i, line in enumerate(lines):
            y = HEAD + PADY + i * lh
            if q:
                low, k = line.lower(), 0
                while (j := low.find(q, k)) >= 0:
                    cv.create_rectangle(X0 + PADX + fb.measure(line[:j]), y + 1, X0 + PADX + fb.measure(line[:j + len(q)]),
                                        y + lh - 1, fill=HILITE, outline="")
                    k = j + len(q)
            cv.create_text(X0 + PADX, y, text=line, anchor="nw", font=fb, fill=BUBBLE_INK)
        if tr_lines:
            ty = HEAD + PADY + len(lines) * lh + csc(3)
            cv.create_line(X0 + PADX, ty, X0 + bw - EDGE, ty, fill=TR_INK, width=1, dash=(2, 3))
            for i, line in enumerate(tr_lines):
                cv.create_text(X0 + PADX, ty + csc(5) + i * lh2, text=line, anchor="nw", font=self.cf_tr, fill=TR_INK)
        # hero head overlapping the bubble's left edge (no box), tilting left/right every 0.5s like in game
        frames = self.tilt_frames(hid, ICON)
        item = cv.create_image(X0, cy, image=frames[0])
        if len(frames) > 1:
            self.chat_tilts.append((cv, item, frames))
        # header line: team pill, name, hero, time, channel
        hy = csc(11)
        x = X0 + csc(4)
        if team in TEAM_NAME:
            tw = self.cf_tiny.measure(TEAM_NAME[team]) + csc(12)
            rrect(cv, x, csc(3), x + tw, csc(19), csc(5), fill=col, outline="")
            cv.create_text(x + tw / 2, hy, text=TEAM_NAME[team], font=self.cf_tiny, fill=INK)
            x += tw + csc(6)
        cv.create_text(x, hy, text=name, anchor="w", font=self.cf_name, fill=col if team in TEAM_NAME else FG)
        x += self.cf_name.measure(name) + csc(6)
        tail = (f"({hero})  " if hero else "") + ts
        cv.create_text(x, hy, text=tail, anchor="w", font=self.cf_small, fill=DIM)
        x += self.cf_small.measure(tail) + csc(8)
        cv.create_text(x, hy, text="ALL" if allc else "TEAM", anchor="w", font=self.cf_tiny,
                       fill="#c9a227" if allc else "#6fb3a8")
        return cv

    def refresh_translations(self):
        """Swap in translations by rebuilding only the bubbles that changed (a full redraw flickered the whole transcript)."""
        t = self.chat_text
        recs = getattr(self, "chat_recs", [])
        if not recs: return
        t.config(state="normal")
        try:
            for rec in recs:
                new_tr = self.translation_for(rec["args"][6])
                if new_tr == rec["tr"]: continue
                old = rec["cv"]
                nb = self.make_bubble(t, *rec["args"], new_tr)
                t.window_configure(f"{rec['line']}.0", window=nb)
                self.chat_tilts[:] = [x for x in self.chat_tilts if x[0] is not old]
                self.chat_bubbles[:] = [nb if b is old else b for b in self.chat_bubbles]
                old.destroy()
                rec["cv"], rec["tr"] = nb, new_tr
                if rec.get("i") is not None and rec["i"] < len(self.chat_lines):           # keep "Copy transcript" in step
                    self.chat_lines[rec["i"]] = re.sub(r"  \[EN: .*\]$", "", self.chat_lines[rec["i"]]) + (f"  [EN: {new_tr}]" if new_tr else "")
        except tk.TclError:
            pass
        finally:
            t.config(state="disabled")

    def render_chat(self):
        t = self.chat_text; mid = self.chat_sel
        # re-rendering the same view (translation arriving, resize, zoom) must not throw you back to the top
        key = (mid, self.chat_q.get().strip().lower(), self.chat_all.get(), self.chat_team.get())
        top = t.index("@0,0") if key == getattr(self, "_rc_key", None) else None
        self._rc_key = key
        for b in self.chat_bubbles: b.destroy()
        self.chat_bubbles, self.chat_tilts, self.chat_recs = [], [], []
        c = self.chat_cached(mid) if mid else None
        t.config(state="normal"); t.delete("1.0", "end")
        self.chat_lines = []
        if not c:
            t.config(state="disabled"); return
        by = self.players_by_account(mid)
        rate = c.get("tick_rate", 64)
        q = self.chat_q.get().strip().lower()
        w = t.winfo_width()
        maxw = max(csc(320), min(csc(640), (w if w > 100 else csc(640)) - 36))
        self._chat_built_scale = CS[0]
        shown = 0
        for tick, slot, text, allc in c["msgs"]:
            if (allc and not self.chat_all.get()) or (not allc and not self.chat_team.get()): continue
            name, aid = c["players"].get(str(slot), [f"Player {slot}", None])
            pl = by.get(aid)
            team = pl["team"] if pl else None
            hero = self.hero_names.get(pl["hero_id"], "") if pl else ""
            if q and q not in text.lower() and q not in name.lower() and q not in hero.lower(): continue
            shown += 1
            ts = fmt_time(tick, rate)
            tr = self.translation_for(text)
            bargs = (pl["hero_id"] if pl else None, team, name, hero, ts, allc, text, q if q in text.lower() else "", maxw)
            b = self.make_bubble(t, *bargs, tr)
            t.window_create("end", window=b)
            t.insert("end", "\n")
            self.chat_bubbles.append(b)
            self.chat_recs.append({"line": shown, "args": bargs, "cv": b, "tr": tr})
            self.chat_lines.append(f"[{ts}] [{TEAM_NAME.get(team, '?')}] {name}" + (f" ({hero})" if hero else "")
                                   + f" {'(all)' if allc else '(team)'}: {text}" + (f"  [EN: {tr}]" if tr else ""))
            self.chat_recs[-1]["i"] = len(self.chat_lines) - 1
        if not shown:
            t.insert("end", "  No chat messages in this replay." if not c["msgs"] else "  No messages match the filters.", "empty")
        t.config(state="disabled")
        if top: t.update_idletasks(); t.yview(top)

    def copy_chat(self):
        if not self.chat_lines:
            self.say("Nothing to copy."); return
        self.clipboard_clear(); self.clipboard_append("\n".join(self.chat_lines))
        self.say(f"Copied {len(self.chat_lines)} chat lines.")
