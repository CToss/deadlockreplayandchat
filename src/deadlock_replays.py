"""Deadlock replay finder/downloader. Search recent matches by rank range (with sub-tiers) and hero,
see win/loss, score and hero icons, copy/save match IDs, and download the replays you pick.
Uses the public deadlock-api.com API. Stdlib only (Python 3.8+)."""
import bz2, json, os, re, threading, time, tkinter as tk, urllib.parse, urllib.request
import tkinter.font as tkfont
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from palette import SCALE, sc, F, SEL, BG, PANEL, ROW, ROW_SEL, FG, DIM, WIN, LOSS, ACCENT, INGAME, BTN, BTN_HOT, FIELD, DEEP, INK, FOREST
from widgets import ModernScrollbar
from inputs import ModernEntry, ModernCombo, ModernSpin, ModernCheck, ModernButton, ModernProgress, rescale_all
from tutorial import Tutorial, load_settings, save_settings
import updater
from version import APP_VERSION
from paths import DATA, BUNDLE, FROZEN, find_replay_dir
from chat_tab import csc, cF, CS, ChatTab, TEAM_TITLE, TEAM_COL, BUBBLE_ALL, rrect

DIM_TEAM = {"Team0": "#6b5128", "Team1": "#2f5578"}     # losing side: same hue, dimmed

API = "https://api.deadlock-api.com"
UA = {"User-Agent": "deadlock-replay-downloader/1.0"}
REPLAY_DIR = find_replay_dir()
RANKS_FILE = os.path.join(DATA, "ranks.json")
RANK_TTL = 12 * 3600
NAMES_FILE = os.path.join(DATA, "names.json")
LIB_FILE = os.path.join(DATA, "library.json")
ICON_DIR = os.path.join(DATA, "icons")
RANK_ICON_DIR = os.path.join(ICON_DIR, "ranks96")
RIS = 96                                                 # stored emblem size (px); shown at a scaled size
# Fallback names; the app refreshes these from the API's rank assets at startup (see apply_rank_names).
TIERS = ["Initiate", "Seeker", "Acolyte", "Sentinel", "Mystic", "Ritualist",
         "Emissary", "Oracle", "Phantom", "Ascendant", "Eternus"]
BADGES = {f"{t} {s}": (i + 1) * 10 + s for i, t in enumerate(TIERS) for s in range(1, 7)}
BADGE_NAMES = list(BADGES)



def accuracy(p):
    """Bullet accuracy 0-1 from final stats (needs >= 50 shots), else None."""
    f = p.get("final_stats") or {}
    n = f.get("shots_hit", 0) + f.get("shots_missed", 0)
    return f["shots_hit"] / n if n >= 50 else None


def compact(m):
    """Small JSON-friendly copy of a match for the downloads library."""
    d = {k: m.get(k) for k in ("match_id", "start_time", "duration_s", "winning_team", "average_badge", "match_mode")}
    if "low_pri_pool" in m: d["low_pri"] = bool(m["low_pri_pool"])       # the API's own low priority flag
    elif "low_pri" in m: d["low_pri"] = m["low_pri"]
    d["players"] = [{**{k: p.get(k) for k in ("account_id", "hero_id", "team", "player_slot", "kills", "deaths", "assists")},
                     "final_stats": {k: (p.get("final_stats") or {}).get(k, 0) for k in ("shots_hit", "shots_missed")}}
                    for p in m.get("players", [])]
    if m.get("_focus"): d["focus_slot"] = m["_focus"].get("player_slot")
    return d


def is_lowpri(m):
    """True only if the match really was in the low priority pool (the API's flag)."""
    for k in ("low_pri", "low_pri_pool"):
        if m.get(k) is not None: return bool(m[k])
    return False                    # unknown (old library entry): don't claim low priority until refreshed


def resolve(m):
    """Library entry -> displayable match (featured player = saved one, else most accurate)."""
    c = dict(m)
    ps = m.get("players", [])
    fs = m.get("focus_slot")
    c["_focus"] = next((p for p in ps if p.get("player_slot") == fs), None) if fs is not None else None
    if not c["_focus"] and any(accuracy(p) for p in ps):
        c["_focus"] = max(ps, key=lambda p: accuracy(p) or -1)
    return c


def avg_badge(badges):
    """Average of badge codes on a linear scale (tier*6+sub); None if no ranked players."""
    lin = []
    for b in badges:
        t, sub = divmod(int(b or 0), 10)
        if 1 <= t <= 11 and 1 <= sub <= 6: lin.append((t - 1) * 6 + sub - 1)
    if not lin: return None
    v = round(sum(lin) / len(lin))
    return (v // 6 + 1) * 10 + v % 6 + 1


def badge_name(b):
    if not b: return "Low priority"
    t, s = divmod(int(b or 0), 10)
    return f"{TIERS[t - 1]} {s}" if 1 <= t <= 11 and 1 <= s <= 6 else str(b)


def open_compressed(path):
    """Replays are named .bz2 but Valve serves some as zstd; sniff the real format."""
    with open(path, "rb") as f:
        magic = f.read(4)
    if magic[:3] == b"BZh":
        return bz2.open(path, "rb")
    if magic == b"\x28\xb5\x2f\xfd":
        try:
            from compression import zstd            # Python 3.14+
            return zstd.open(path, "rb")
        except ImportError:
            try:
                import zstandard                    # pip install zstandard
                return zstandard.ZstdDecompressor().stream_reader(open(path, "rb"))
            except ImportError:
                raise RuntimeError("replay is zstd-compressed: use Python 3.14+ or run 'pip install zstandard'")
    raise RuntimeError(f"unknown compression (first bytes {magic!r})")


def get_json(url, timeout=30):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.load(r)


_FONTS = {}


def cfont(spec):
    if spec not in _FONTS: _FONTS[spec] = tkfont.Font(font=spec)
    return _FONTS[spec]


def fit(text, font, maxw):
    """Shorten text with an ellipsis so it fits maxw pixels (a canvas has no clipping boxes like a Label does)."""
    if not maxw or font.measure(text) <= maxw: return text
    while text and font.measure(text + "…") > maxw: text = text[:-1]
    return text + "…"


_BTN_IMG = {}


def btn_image(kind, hot, w, h):
    """Rounded, anti-aliased action button (chat bubble / trash can), drawn at 4x and shrunk. Transparent corners, so it
    sits on a normal or selected row alike."""
    key = (kind, hot, w, h)
    if key in _BTN_IMG: return _BTN_IMG[key]
    from PIL import Image, ImageDraw
    import base64, io
    k = 4; W, H = w * k, h * k
    col = (0xef, 0x6b, 0x70) if kind == "trash" else (0xda, 0xb8, 0xb1)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, W - 1, H - 1), radius=H * 0.32, fill=col + ((70 if hot else 34),), outline=col + ((200 if hot else 105),), width=k)
    cx, cy, u = W / 2, H / 2, H / 30.0
    if kind == "chat":
        d.rounded_rectangle((cx - 9 * u, cy - 7.5 * u, cx + 9 * u, cy + 5 * u), radius=3.6 * u, fill=col + (255,))
        d.polygon([(cx - 5.5 * u, cy + 4 * u), (cx - 5.5 * u, cy + 9.5 * u), (cx + 0.5 * u, cy + 4 * u)], fill=col + (255,))
        for yy, x2 in ((cy - 3.2 * u, 5.5), (cy + 0.6 * u, 1.5)):
            d.rounded_rectangle((cx - 5.5 * u, yy - 0.9 * u, cx + x2 * u, yy + 0.9 * u), radius=0.9 * u, fill=(0x2d, 0x20, 0x1d, 255))
    else:
        c = col + (255,)
        g = Image.new("RGBA", (W, H), (0, 0, 0, 0)); gd = ImageDraw.Draw(g)           # solid bin: rim, tapered body, 3 slots
        gd.rectangle((cx - 6.4 * u, cy - 2.6 * u, cx + 6.4 * u, cy - 1.2 * u), fill=c)
        gd.polygon([(cx - 5.5 * u, cy - 1.2 * u), (cx + 5.5 * u, cy - 1.2 * u), (cx + 4.4 * u, cy + 9.4 * u), (cx - 4.4 * u, cy + 9.4 * u)], fill=c)
        for xx in (-2.4, 0, 2.4): gd.rectangle((cx + (xx - 0.6) * u, cy + 1.2 * u, cx + (xx + 0.6) * u, cy + 6.8 * u), fill=(0, 0, 0, 0))
        lid = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ld = ImageDraw.Draw(lid)
        ld.rectangle((cx - 7.4 * u, cy - 5.2 * u, cx + 7.4 * u, cy - 3.7 * u), fill=c)                # lid
        ld.rectangle((cx - 2.2 * u, cy - 7.6 * u, cx + 2.2 * u, cy - 5.2 * u), fill=c)                # knob
        if hot:                                                                                       # mouse over: lid tips open
            lid = lid.rotate(26, center=(cx - 7.4 * u, cy - 4.4 * u), resample=Image.BICUBIC).transform((W, H), Image.AFFINE, (1, 0, 3 * u, 0, 1, 1.4 * u), resample=Image.BICUBIC)
        im = Image.alpha_composite(Image.alpha_composite(im, g), lid); d = ImageDraw.Draw(im)
    out = im.resize((w, h), Image.LANCZOS); buf = io.BytesIO(); out.save(buf, "PNG")
    _BTN_IMG[key] = tk.PhotoImage(data=base64.b64encode(buf.getvalue()))
    return _BTN_IMG[key]


class CItem:
    """A canvas item (or group of items sharing a tag) that answers the few widget methods the app uses on a row's
    labels: config(text/fg/image), pack/pack_forget/winfo_manager (show/hide), winfo_* (for the tutorial spotlight)."""
    def __init__(self, cv, tag, font=None, maxw=None):
        self.cv, self.tag, self.font, self.maxw = cv, tag, font, maxw

    def winfo_exists(self):
        try: return bool(self.cv.winfo_exists()) and bool(self.cv.find_withtag(self.tag))
        except tk.TclError: return False

    def config(self, **kw):
        if "text" in kw:
            t = kw.pop("text")
            self.cv.itemconfigure(self.tag, text=fit(t, self.font, self.maxw) if self.font else t)
        if "fg" in kw: self.cv.itemconfigure(self.tag, fill=kw.pop("fg"))
        if "image" in kw: self.cv.itemconfigure(self.tag, image=kw.pop("image"))
    configure = config

    def pack(self, **kw): self.cv.itemconfigure(self.tag, state="normal")
    def pack_forget(self): self.cv.itemconfigure(self.tag, state="hidden")
    def winfo_manager(self): return "pack" if self.cv.itemcget(self.cv.find_withtag(self.tag)[0], "state") != "hidden" else ""

    def box(self): return self.cv.bbox(self.tag) or (0, 0, 0, 0)
    def winfo_ismapped(self): return bool(self.cv.winfo_ismapped() and self.cv.bbox(self.tag))
    def winfo_rootx(self): return self.cv.winfo_rootx() + int(self.box()[0])
    def winfo_rooty(self): return self.cv.winfo_rooty() + int(self.box()[1])
    def winfo_width(self): b = self.box(); return int(b[2] - b[0])
    def winfo_height(self): b = self.box(); return int(b[3] - b[1])


class View:
    """One list tab's state (Matches / Low Priority / Downloads). Rows stay built while you're on another tab, so
    switching is instant and every tab remembers its own results, selection and scroll position."""
    def __init__(self, canvas, kind):
        self.kind, self.inner = kind, tk.Frame(canvas, bg=BG)
        self.matches, self.rows, self.selected = [], {}, set()
        self.name_labels, self.rank_labels, self.rank_icon_labels = [], [], []
        self.dl_pills, self.id_labels = {}, {}
        self.search_state, self.scroll, self.sig, self.scale = None, 0.0, None, 1.0
        self.items, self.cards, self.order, self.shown = {}, {}, [], []     # Downloads tab bookkeeping


def _current(name):
    """App attribute that reads/writes the same-named field of whichever tab is showing."""
    return property(lambda self: getattr(self.view, name), lambda self, v: setattr(self.view, name, v))


class App(ChatTab, tk.Tk):
    matches, rows, selected, inner = _current("matches"), _current("rows"), _current("selected"), _current("inner")
    name_labels, rank_labels, rank_icon_labels = _current("name_labels"), _current("rank_labels"), _current("rank_icon_labels")
    dl_pills, id_labels, search_state = _current("dl_pills"), _current("id_labels"), _current("search_state")

    def match_rank_text(self, m):
        """Rank label for a match dict: its average rank, or the players' average for low priority matches."""
        return badge_name(m.get("average_badge")) if m.get("average_badge") else self.rank_text(m)

    def __init__(self):
        super().__init__()
        self.init_chat()
        self.title(f"Deadlock Replay Finder  v{APP_VERSION}")
        try:                                              # own taskbar identity + window icon
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DeadlockReplayFinder")
            ico = os.path.join(BUNDLE, "assets", "app.ico")
            if os.path.exists(ico): self.iconbitmap(ico)
        except Exception:
            pass
        self.geometry("990x720")
        self.configure(bg=BG)
        self.heroes = {"Any hero": None}
        self.hero_names, self.hero_icon_files = {}, {}
        self.icon_cache = {}
        self._rank_fetching, self._valid_cache = set(), {}
        try:
            self.names = json.load(open(NAMES_FILE, encoding="utf-8"))
        except Exception:
            self.names = {}
        try:
            self.ranks = json.load(open(RANKS_FILE, encoding="utf-8"))
        except Exception:
            self.ranks = {}
        self.names_tried, self._tip = set(), None
        self.dl_filter = tk.StringVar(value="all")
        self.src_filter = tk.StringVar(value="all")
        self.match_q = tk.StringVar()                  # Matches / Low Priority: look up by match id
        self.dl_q = tk.StringVar()                     # Downloads: filter the list by (part of) a match id
        try:
            self.lib = json.load(open(LIB_FILE, encoding="utf-8"))
        except Exception:
            self.lib = {}
        self.stop = False
        self.scalables, self._scale_after, self._last_size = [], None, None
        self._base_fonts = {n: tkfont.nametofont(n).cget("size")
                            for n in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkCaptionFont",
                                      "TkSmallCaptionFont", "TkFixedFont", "TkTooltipFont")}
        self.style_ui()
        for k, v in (("Background", FIELD), ("Foreground", FG), ("selectBackground", FOREST), ("selectForeground", FG)):
            self.option_add(f"*TCombobox*Listbox.{k}", v)

        self.mode = tk.StringVar(value="normal")
        tabs = tk.Frame(self, bg=BG); tabs.pack(fill="x", padx=10, pady=(10, 0))
        self.tab_btns = {}
        for key, text in (("normal", "Matches"), ("lowpri", "Low Priority"), ("downloads", "Downloads"), ("chat", "Chat")):
            b = tk.Label(tabs, text=text, cursor="hand2")
            self.reg(b, lambda: dict(padx=sc(18), pady=sc(7), font=F(10, "bold")))
            b.pack(side="left", padx=(0, 2)); b.bind("<Button-1>", lambda e, k=key: self.set_mode(k))
            self.tab_btns[key] = b
        rf = tk.Label(tabs, text="⟳  Refresh", bg=BTN, fg=FG, cursor="hand2")
        self.reg(rf, lambda: dict(padx=sc(14), pady=sc(5), font=F(9, "bold", family="Segoe UI Symbol")))   # has the ⟳ glyph
        rf.pack(side="right", pady=(0, 2))
        rf.bind("<Enter>", lambda e: rf.config(bg=BTN_HOT)); rf.bind("<Leave>", lambda e: rf.config(bg=BTN))
        rf.bind("<Button-1>", lambda e: self.refresh_all())
        self.refresh_btn = rf
        hb = tk.Label(tabs, text="?", bg=BTN, fg=FG, cursor="hand2")
        self.help_btn = hb
        self.reg(hb, lambda: dict(padx=sc(10), pady=sc(5), font=F(9, "bold")))
        hb.pack(side="right", padx=(0, 6), pady=(0, 2))
        hb.bind("<Enter>", lambda e: hb.config(bg=BTN_HOT)); hb.bind("<Leave>", lambda e: hb.config(bg=BTN))
        hb.bind("<Button-1>", lambda e: self.tutorial.start())
        self.tutorial = Tutorial(self)
        f = self.filter_f = ttk.Frame(self, style="P.TFrame"); f.pack(fill="x", padx=10, pady=(0, 4))
        self.min_b = ModernCombo(f, values=BADGE_NAMES, width=13); self.min_b.set("Eternus 4")
        self.max_b = ModernCombo(f, values=BADGE_NAMES, width=13); self.max_b.set("Eternus 6")
        self.hero = ModernCombo(f, values=["Any hero"], width=20); self.hero.current(0)
        self.count = tk.IntVar(value=25)
        self.days = tk.IntVar(value=7)
        self.ranked_only = tk.BooleanVar(value=False)
        self.min_acc = tk.IntVar(value=0)
        self.unzip = tk.BooleanVar(value=True)
        self.outdir = tk.StringVar(value=load_settings().get("outdir") or REPLAY_DIR)
        pad = {"padx": 6, "pady": 4}
        self.f_lbl = {}
        for t, w in (("From", self.min_b), ("To", self.max_b), ("Hero", self.hero)):
            self.f_lbl[t] = (ttk.Label(f, text=t, style="P.TLabel"), w)
        self.f_pad = pad
        self.lp_note = ttk.Label(f, text="Low priority matches have no rank data, so there's no rank filter here.",
                                 style="P.TLabel")
        self.layout_filters("normal")
        ttk.Label(f, text="Results", style="P.TLabel").grid(row=1, column=0, sticky="e", **pad)
        self.count_sp = ModernSpin(f, 1, 100, self.count, width=5); self.count_sp.grid(row=1, column=1, sticky="w", **pad)
        ttk.Label(f, text="Last days", style="P.TLabel").grid(row=1, column=2, sticky="e", **pad)
        self.days_sp = ModernSpin(f, 1, 30, self.days, width=5); self.days_sp.grid(row=1, column=3, sticky="w", **pad)
        ttk.Label(f, text="Min accuracy %", style="P.TLabel").grid(row=1, column=4, sticky="e", **pad)
        self.acc_sp = ModernSpin(f, 0, 100, self.min_acc, width=5); self.acc_sp.grid(row=1, column=5, sticky="w", **pad)
        self.ranked_cb = ModernCheck(f, "Ranked mode only", self.ranked_only)
        self.ranked_cb.grid(row=2, column=1, columnspan=3, sticky="w", **pad)
        self.sort_by = tk.StringVar(value="Newest")
        ttk.Label(f, text="Sort by", style="P.TLabel").grid(row=2, column=4, sticky="e", **pad)
        self.sort_cb = ModernCombo(f, values=["Newest", "Highest accuracy"], textvariable=self.sort_by, width=14)
        self.sort_cb.grid(row=2, column=5, sticky="w", **pad)
        ttk.Label(f, text="Match ID", style="P.TLabel").grid(row=3, column=0, sticky="e", **pad)
        self.id_entry = ModernEntry(f, textvariable=self.match_q, width=22); self.id_entry.grid(row=3, column=1, columnspan=2, sticky="w", **pad)
        self.id_entry.entry.bind("<Return>", lambda e: self.thread(self.search))
        ttk.Label(f, text="Paste one or more match IDs to find those replays; the other filters are ignored while this is filled.",
                  style="P.TLabel").grid(row=3, column=3, columnspan=4, sticky="w", padx=6)
        ttk.Label(f, text="Accuracy = bullets hit / fired, per player (needs 50+ shots). Highest accuracy scans many "
                          "recent matches, so it takes a bit longer.", style="P.TLabel").grid(row=4, column=0, columnspan=7, sticky="w", padx=12, pady=(0, 6))
        self.search_btn = ModernButton(f, "Search", lambda: self.thread(self.search), accent=True)
        self.search_btn.grid(row=0, column=6, rowspan=2, sticky="nsew", padx=12, pady=6)

        # scrollable result list
        wrap = self.wrap = tk.Frame(self, bg=BG); wrap.pack(fill="both", expand=True, padx=10, pady=4)
        self.canvas = tk.Canvas(wrap, bg=BG, highlightthickness=0)
        sb = ModernScrollbar(wrap, self.canvas.yview, bg=BG)
        self.views = {k: View(self.canvas, k) for k in ("normal", "lowpri", "downloads")}
        self.view = self.views["normal"]
        for v in self.views.values():
            v.inner.bind("<Configure>", lambda e, v=v: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
                         if v is self.view else None)
        self.win_id = self.canvas.create_window((0, 0), window=self.view.inner, anchor="nw")
        self._cw, self._cw_t, self._cw_after = 0, 0.0, None
        self.canvas.bind("<Configure>", self.on_canvas_cfg)
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True); sb.pack(side="right", fill="y")
        self.bind_all("<MouseWheel>", self.on_wheel)

        d = self.dl_bar = ttk.Frame(self, style="P.TFrame")
        def seg(label, var, opts, pad):
            ttk.Label(d, text=label, style="P.TLabel").pack(side="left", padx=(pad, 4), pady=8)
            for val, text in opts:
                rb = tk.Radiobutton(d, text=text, value=val, variable=var, indicatoron=0, bg=BTN, fg=FG,
                                    selectcolor=SEL, activebackground=BTN_HOT, activeforeground=FG, relief="flat", bd=0,
                                    command=self.apply_dl_filter)
                self.reg(rb, lambda: dict(padx=sc(10), pady=sc(5)))
                rb.pack(side="left", padx=2)
        seg("Show", self.dl_filter, (("all", "All"), ("normal", "Matches"), ("lowpri", "Low Priority")), 10)
        seg("From", self.src_filter, (("all", "Anywhere"), ("tool", "This app"), ("ingame", "In-game")), 14)
        ttk.Label(d, text="Match ID", style="P.TLabel").pack(side="left", padx=(14, 4), pady=8)
        ModernEntry(d, textvariable=self.dl_q, width=16).pack(side="left", padx=2)
        self.dl_q.trace_add("write", lambda *_: self.apply_dl_filter())
        self.dl_info = ttk.Label(d, text="", style="P.TLabel"); self.dl_info.pack(side="left", padx=12)
        ModernButton(d, "Delete selected", self.delete_selected).pack(side="right", padx=3)
        ModernButton(d, "Open folder", lambda: os.startfile(self.outdir.get())).pack(side="right", padx=3)

        b = self.btn_bar = ttk.Frame(self, style="P.TFrame"); b.pack(fill="x", padx=10, pady=2)
        self.bar_btns = {}
        for t, cmd in [("Select all", self.select_all), ("Copy IDs", self.copy_ids), ("Save IDs", self.save_ids),
                       ("Copy playdemo", self.copy_play)]:
            self.bar_btns[t] = ModernButton(b, t, cmd); self.bar_btns[t].pack(side="left", padx=3, pady=4)
        self.btn_stop = ModernButton(b, "Stop", lambda: setattr(self, "stop", True)); self.btn_stop.pack(side="right", padx=3)
        self.btn_dl = ModernButton(b, "Download selected (or all)", lambda: self.thread(self.download), accent=True); self.btn_dl.pack(side="right", padx=3)
        o = self.out_bar = ttk.Frame(self, style="P.TFrame"); o.pack(fill="x", padx=10)
        ttk.Label(o, text="Save to", style="P.TLabel").pack(side="left", padx=4)
        self.out_entry = ModernEntry(o, textvariable=self.outdir, width=58); self.out_entry.pack(side="left", padx=4, pady=4)
        ModernButton(o, "Browse", self.browse).pack(side="left", padx=2)
        ModernCheck(o, "Decompress to .dem", self.unzip).pack(side="left", padx=10)
        self.show_log = tk.BooleanVar(value=load_settings().get("show_log", True))
        ModernCheck(o, "Show log", self.show_log, command=self.apply_log_visibility).pack(side="right", padx=6)
        self.bar = ModernProgress(self); self.bar.pack(fill="x", padx=10, pady=6)
        self.log = tk.Text(self, height=5, state="disabled", bg=PANEL, fg=DIM, relief="flat", bd=0, padx=12, pady=8)
        self.log.pack(fill="x", padx=10, pady=(0, 10))
        if not self.show_log.get(): self.log.pack_forget()
        self.build_chat_ui()
        self.minsize(820, 560)
        self.bind("<Configure>", self.on_root_configure)
        self.set_mode("normal")
        self.thread(self.load_heroes)
        self.after(4000, lambda: self.thread(self.check_update))                  # quiet background check for a newer release
        if not load_settings().get("tutorial_done"):
            self.after(1500, self.tutorial.start)                   # first launch: offer the tour
    def chat_prepare(self):
        self.scan_downloads(then=lambda: None)           # fill the library for any new replays
        self.fetch_ranks([m for i in self.local_ids() if (m := self.lib.get(str(i)))])
        self.after(0, self.refresh_chat_list)

    def on_canvas_cfg(self, e):
        """Re-lay-out the rows at most ~7x a second while the window is dragged (each pass costs ~70 ms with many rows)."""
        self._cw = e.width
        if time.monotonic() - self._cw_t >= 0.045: self.apply_canvas_width()
        elif not self._cw_after: self._cw_after = self.after(45, self.apply_canvas_width)

    def apply_canvas_width(self):
        self._cw_after, self._cw_t = None, time.monotonic()
        self.canvas.itemconfig(self.win_id, width=self._cw)

    def on_wheel(self, e):
        try:
            w = self.winfo_containing(e.x_root, e.y_root)
        except KeyError:
            return
        step = -1 * (e.delta // 120)
        if self.chat_f.winfo_manager():                  # chat tab: scroll whichever pane the pointer is over
            while w is not None:
                if w is self.chat_canvas:
                    self.chat_canvas.yview_scroll(step, "units"); break
                if w is self.chat_text:
                    self.chat_text.yview_scroll(step * 3, "units"); break
                w = w.master
            return
        self.canvas.yview_scroll(step, "units")

    def layout_filters(self, mode):
        """Normal: From / To / Hero. Low priority has no rank data, so those (and Ranked only) go away."""
        pad = self.f_pad
        for lbl, w in self.f_lbl.values(): lbl.grid_remove(); w.grid_remove()
        order = ("From", "To", "Hero") if mode != "lowpri" else ("Hero",)
        for c, name in enumerate(order):
            lbl, w = self.f_lbl[name]
            lbl.grid(row=0, column=c * 2, sticky="e", **pad); w.grid(row=0, column=c * 2 + 1, **pad)
        cb = getattr(self, "ranked_cb", None)               # not built yet on the very first call
        if mode == "lowpri":
            self.lp_note.grid(row=0, column=2, columnspan=4, sticky="w", padx=14)
            if cb: cb.grid_remove()
        else:
            self.lp_note.grid_remove()
            if cb: cb.grid()

    def refresh_all(self):
        """Top-right Refresh: re-check the replays folder and redo whatever the current tab is showing."""
        mode = self.mode.get()
        if mode == "chat":
            self.say("Refreshing replays..."); self.thread(self.chat_prepare)
        elif mode == "downloads":
            self.show_downloads()
        elif self.matches:
            self.thread(self.search)                    # same filters, fresh results (also updates the ✓ marks)
        else:
            self.say("Nothing to refresh yet - run a search first.")

    def on_zoom(self, val):
        CS[0] = float(val); self.zoom_lbl.config(text=f"{round(CS[0] * 100)}%")
        if self._zoom_after: self.after_cancel(self._zoom_after)
        self._zoom_after = self.after(60, self.apply_chat_zoom)

    def apply_chat_zoom(self):
        """Zoom touches ONLY the transcript: the title, roster and left list are left alone (rebuilding them flickered)."""
        self._zoom_after = None
        self.apply_chat_scale()
        t = self.chat_text
        t.configure(padx=csc(10), pady=csc(8), font=cF(10), spacing1=csc(4), spacing3=csc(4))
        if self.chat_sel and self.chat_cached(self.chat_sel):
            self.render_chat()

    def set_mode(self, mode):
        self.mode.set(mode)
        for k, b in self.tab_btns.items():
            b.configure(bg=PANEL if k == mode else BG, fg=ACCENT if k == mode else DIM)
        was_chat = bool(self.chat_f.winfo_manager())
        if mode == "chat":
            for w in (self.filter_f, self.dl_bar, self.wrap, self.btn_bar): w.pack_forget()
            self.chat_f.pack(fill="both", expand=True, padx=10, pady=4, before=self.out_bar)
            self.refresh_chat_list()
            self.thread(self.chat_prepare)
            return
        if was_chat:
            self.chat_f.pack_forget()
            self.wrap.pack(fill="both", expand=True, padx=10, pady=4, before=self.out_bar)
            self.btn_bar.pack(fill="x", padx=10, pady=2, before=self.out_bar)
        self.switch_view(mode)
        if mode == "downloads":
            self.filter_f.pack_forget()
            self.dl_bar.pack(fill="x", padx=10, pady=(0, 4), before=self.wrap)
            self.btn_dl.pack_forget(); self.btn_stop.pack_forget()
            self.show_downloads()
            return
        self.dl_bar.pack_forget()
        self.filter_f.pack(fill="x", padx=10, pady=(0, 4), before=self.wrap)
        if not self.btn_dl.winfo_ismapped():
            self.btn_stop.pack(side="right", padx=3); self.btn_dl.pack(side="right", padx=3)
        self.layout_filters(mode)
        self.say("Low priority matches have no average rank, so the rank filter is off." if mode == "lowpri"
                 else "Normal matches: rank filter on.")

    # ---------- UI scale (everything draws bigger/smaller with the window) ----------
    def reg(self, w, fn):
        """Register a static widget whose size options depend on the scale; fn() returns the options to apply."""
        self.scalables.append((w, fn)); w.configure(**fn())

    def on_root_configure(self, e):
        if e.widget is not self or (e.width, e.height) == self._last_size: return
        self._last_size = (e.width, e.height)
        if self._scale_after: self.after_cancel(self._scale_after)
        self._scale_after = self.after(250, self.check_scale)          # wait for the drag to settle

    def check_scale(self):
        raw = min(self.winfo_width() / 990, self.winfo_height() / 640)
        if raw > 1: raw = 1 + (raw - 1) * 0.4        # growing: only 40% of the way, so full screen isn't huge (shrinking still fits fully)
        s = max(0.8, min(1.6, int(raw * 10 + 1e-6) / 10))
        if abs(s - SCALE[0]) >= 0.1: self.apply_scale(s)

    def apply_scale(self, s):
        SCALE[0] = s
        for n, base in self._base_fonts.items():
            tkfont.nametofont(n).configure(size=max(6, round(base * s)) if base > 0 else -round(abs(base) * s))
        self.style_ui()
        rescale_all()
        for w, fn in self.scalables:
            if w.winfo_exists(): w.configure(**fn())
        mode, frac = self.mode.get(), self.canvas.yview()[0]
        if mode in ("normal", "lowpri") and self.view.search_state:
            self.render(*self.view.search_state, view=self.view, chunked=True, keep_scroll=True)
        elif mode == "downloads":
            self.render_downloads()
        self.update_idletasks()
        if mode != "chat": self.canvas.yview_moveto(frac)

    def switch_view(self, mode):
        """Show another tab's already-built rows (no rebuild), keeping each tab's scroll position."""
        new = self.views[mode]
        if new is self.view: return
        self.view.scroll = self.canvas.yview()[0]
        self.view = new
        self.canvas.itemconfig(self.win_id, window=new.inner)
        if new.kind != "downloads" and new.search_state and new.scale != SCALE[0]:
            self.render(*new.search_state, view=new, chunked=True)   # built at an old window size: redraw at the current one
        self.canvas.update_idletasks()
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self.canvas.yview_moveto(new.scroll)

    def style_ui(self):
        s = ttk.Style(self); s.theme_use("clam")
        s.configure("P.TFrame", background=PANEL)
        s.configure("P.TLabel", background=PANEL, foreground=DIM)
        s.configure("P.TCheckbutton", background=PANEL, foreground=FG)
        s.map("P.TCheckbutton", background=[("active", PANEL)])
        s.configure("TButton", background=BTN, foreground=FG, borderwidth=0, padding=(sc(10), sc(5)))
        s.map("TButton", background=[("active", BTN_HOT)])
        s.configure("Accent.TButton", background=ACCENT, foreground=INK, font=F(9, "bold"))
        s.map("Accent.TButton", background=[("active", "#e6b45f")])
        s.configure("TEntry", fieldbackground=FIELD, foreground=FG, insertcolor=FG)
        s.configure("TCombobox", fieldbackground=FIELD, background=BTN, foreground=FG, arrowcolor=FG, bordercolor=BTN, arrowsize=sc(14))
        s.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", FG)], selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", FG)])
        s.configure("TSpinbox", fieldbackground=FIELD, background=BTN, foreground=FG, arrowcolor=FG, bordercolor=BTN, arrowsize=sc(14))
        # slim dark scrollbar: no arrow buttons, forest-green thumb that lights up amber (Deadlock's accent) on hover
        s.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        thumb = FOREST
        s.configure("Vertical.TScrollbar", background=thumb, troughcolor=BG, bordercolor=BG, lightcolor=thumb,
                    darkcolor=thumb, relief="flat", width=sc(10), gripcount=0)
        hot = [("pressed", "#e6b45f"), ("active", ACCENT)]
        s.map("Vertical.TScrollbar", background=hot, lightcolor=hot, darkcolor=hot, bordercolor=[("active", BG)])
        s.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=PANEL, thickness=sc(18))

    # ---------- helpers ----------
    def apply_log_visibility(self):
        if self.show_log.get(): self.log.pack(fill="x", padx=10, pady=(0, 10)); self.log.see("end")
        else: self.log.pack_forget()
        save_settings({**load_settings(), "show_log": bool(self.show_log.get())})

    def check_update(self):
        info = updater.latest_release()
        if updater.newer(info) and load_settings().get("skip_version") != info["version"]:
            self.after(0, lambda: self.offer_update(info))

    def offer_update(self, info):
        if self.tutorial.alive:                                   # don't interrupt the tour
            self.after(15000, lambda: self.offer_update(info)); return
        d = tk.Toplevel(self); d.title("Update available"); d.configure(bg=PANEL); d.transient(self); d.resizable(False, False)
        box = tk.Frame(d, bg=PANEL, padx=22, pady=16); box.pack()
        tk.Label(box, text=f"Version {info['version']} is available", bg=PANEL, fg=ACCENT, font=F(12, "bold"), anchor="w").pack(fill="x")
        tk.Label(box, text=f"You have {APP_VERSION}.", bg=PANEL, fg=DIM, anchor="w").pack(fill="x", pady=(2, 0))
        if info["notes"]:
            tk.Label(box, text=info["notes"][:600], bg=PANEL, fg=FG, anchor="w", justify="left", wraplength=sc(460)).pack(fill="x", pady=(10, 0))
        row = tk.Frame(box, bg=PANEL); row.pack(fill="x", pady=(16, 0))
        def skip(): save_settings({**load_settings(), "skip_version": info["version"]}); d.destroy()
        def go(): d.destroy(); self.thread(lambda: self.run_update(info))
        ModernButton(row, "Update now" if (FROZEN and info["asset_url"]) else "Open download page", go, accent=True).pack(side="right")
        ModernButton(row, "Later", d.destroy).pack(side="right", padx=6)
        ModernButton(row, "Skip this version", skip).pack(side="left")
        d.update_idletasks()
        d.geometry(f"+{self.winfo_rootx() + (self.winfo_width() - d.winfo_width()) // 2}+{self.winfo_rooty() + (self.winfo_height() - d.winfo_height()) // 3}")
        d.bind("<Escape>", lambda e: d.destroy())

    def run_update(self, info):
        if not (FROZEN and info["asset_url"]):                    # running from source: just open the release page
            import webbrowser; webbrowser.open(info["url"]); return
        try:
            self.say(f"Downloading update {info['version']}...")
            path = updater.download(info, os.path.join(DATA, "update"), lambda f: self.after(0, lambda: self.bar.config(value=f * 100)))
        except Exception as e:
            self.after(0, lambda: self.bar.config(value=0))
            self.say(f"Update failed: {e}")
            self.notice("Update", "The update couldn't be installed", [str(e), "You can download it manually from the releases page:\n" + info["url"]])
            return
        self.say("Update downloaded - restarting...")
        updater.swap_and_restart(path)
        self.after(0, self.destroy)

    def notice(self, title, heading, lines):
        """Small dark pop-up (instead of burying a problem in the log)."""
        def build():
            d = tk.Toplevel(self); d.title(title); d.configure(bg=PANEL); d.transient(self); d.resizable(False, False)
            box = tk.Frame(d, bg=PANEL, padx=22, pady=16); box.pack()
            tk.Label(box, text=heading, bg=PANEL, fg=ACCENT, font=F(12, "bold"), anchor="w", justify="left", wraplength=sc(460)).pack(fill="x")
            for t in lines:
                tk.Label(box, text=t, bg=PANEL, fg=FG, anchor="w", justify="left", wraplength=sc(460)).pack(fill="x", pady=(8, 0))
            ModernButton(box, "OK", d.destroy, accent=True).pack(anchor="e", pady=(16, 0))
            d.update_idletasks()
            d.geometry(f"+{self.winfo_rootx() + (self.winfo_width() - d.winfo_width()) // 2}+{self.winfo_rooty() + (self.winfo_height() - d.winfo_height()) // 3}")
            d.bind("<Escape>", lambda e: d.destroy()); d.bind("<Return>", lambda e: d.destroy()); d.focus_set()
        self.after(0, build)

    def thread(self, fn):
        self.stop = False
        def run():
            try: fn()
            except Exception as e: self.say(f"Error: {e}")
        threading.Thread(target=run, daemon=True).start()

    def say(self, msg):
        def f():
            self.log.config(state="normal"); self.log.insert("end", msg + "\n")
            self.log.see("end"); self.log.config(state="disabled")
        self.after(0, f)

    def browse(self):
        d = filedialog.askdirectory()
        if d: self.outdir.set(d); save_settings({**load_settings(), "outdir": d})

    def icon(self, hid, size):
        key = (hid, size)
        if key not in self.icon_cache:
            path = self.hero_icon_files.get(hid)
            img = None
            if path and os.path.exists(path):
                img = self.load_scaled(path, size)
            if not img: return tk.PhotoImage(width=size, height=size)     # not downloaded yet: blank, and ask again next time
            self.icon_cache[key] = img
        return self.icon_cache[key]

    @staticmethod
    def load_scaled(path, size):
        """PNG -> PhotoImage of exactly `size` px. Smooth with Pillow; otherwise a whole-number shrink."""
        try:
            from PIL import Image
            import base64, io
            im = Image.open(path).convert("RGBA").resize((size, size), Image.LANCZOS)
            buf = io.BytesIO(); im.save(buf, "PNG")
            return tk.PhotoImage(data=base64.b64encode(buf.getvalue()))
        except Exception:
            try:
                img = tk.PhotoImage(file=path)
                f = max(1, round(img.width() / size))
                return img.subsample(f) if f > 1 else img
            except tk.TclError:
                return None

    # ---------- data ----------
    def apply_rank_names(self, names):
        """Swap in the current tier names (tier 1..11) and re-label everything that shows a rank."""
        if names == TIERS: return
        lo, hi = BADGES.get(self.min_b.get()), BADGES.get(self.max_b.get())
        TIERS[:] = names
        BADGES.clear(); BADGES.update({f"{t} {s}": (i + 1) * 10 + s for i, t in enumerate(TIERS) for s in range(1, 7)})
        BADGE_NAMES[:] = list(BADGES)
        by_num = {v: k for k, v in BADGES.items()}
        self.min_b.config(values=BADGE_NAMES); self.max_b.config(values=BADGE_NAMES)
        if lo: self.min_b.set(by_num[lo])
        if hi: self.max_b.set(by_num[hi])
        for k in ("normal", "lowpri"):                    # cached rows hold old names: rebuild them from their results
            v = self.views[k]
            if v.search_state: self.render(*v.search_state, view=v)
        self.views["downloads"].items = {}                # force a rebuild with the new rank names
        if self.mode.get() == "downloads": self.render_downloads()

    def load_heroes(self):
        try:
            ranks = {r["tier"]: r["name"] for r in get_json(f"{API}/v1/assets/ranks")}
            names = [ranks[t] for t in range(1, 12)]
            self.after(0, lambda: self.apply_rank_names(names))
        except Exception as e:
            self.say(f"Using built-in rank names ({e})")
        hs = get_json(f"{API}/v1/assets/heroes")
        os.makedirs(ICON_DIR, exist_ok=True)
        self.hero_names = {h["id"]: h["name"] for h in hs}
        self.heroes.update({h["name"]: h["id"] for h in sorted(hs, key=lambda h: h["name"]) if h.get("player_selectable", True)})
        self.after(0, lambda: self.hero.config(values=list(self.heroes)))
        for h in hs:
            url = (h.get("images") or {}).get("icon_image_small")
            if not url: continue
            path = os.path.join(ICON_DIR, f"{h['id']}.png")
            if not os.path.exists(path):
                try:
                    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r, open(path, "wb") as f:
                        f.write(r.read())
                except Exception:
                    continue
            self.hero_icon_files[h["id"]] = path
        self.say("Hero icons ready.")

    @staticmethod
    def parse_ids(text):
        """Every run of 5+ digits in the text (so pasted lists, URLs or 'playdemo ...' lines all work), no repeats."""
        return list(dict.fromkeys(int(x) for x in re.findall(r"\d{5,}", text)))

    def search_ids(self, ids):
        view = self.views[self.mode.get()]
        self.say(f"Looking up {len(ids)} match ID{'s' if len(ids) != 1 else ''}...")
        ms = []
        for k in range(0, len(ids), 40):
            chunk = ids[k:k + 40]
            q = {"match_ids": ",".join(map(str, chunk)), "include_player_info": "true",
                 "include_player_final_stats": "true", "include_more_info": "true", "limit": len(chunk)}
            ms += get_json(f"{API}/v1/matches/metadata?" + urllib.parse.urlencode(q), timeout=120)
        order = {i: n for n, i in enumerate(ids)}
        ms.sort(key=lambda m: order.get(int(m["match_id"]), 0))
        self.after(0, lambda: self.render(ms, None, view=view))
        miss = [i for i in ids if i not in {int(m["match_id"]) for m in ms}]
        self.say(f"{len(ms)} of {len(ids)} matches found." + (f" Not found: {', '.join(map(str, miss))}." if miss else
                 " Click rows to select, then download."))

    def search(self):
        qt = self.match_q.get().strip()
        if qt:
            ids = self.parse_ids(qt)
            if not ids:
                self.say("That doesn't look like a match ID (expected a number of 5+ digits)."); return
            return self.search_ids(ids)
        lo, hi = BADGES[self.min_b.get()], BADGES[self.max_b.get()]
        if lo > hi: lo, hi = hi, lo
        thr = max(0, min(100, self.min_acc.get())) / 100
        by_acc = self.sort_by.get() == "Highest accuracy"
        limit = self.count.get() if not (thr or by_acc) else min(1000, self.count.get() * 20)
        q = {"include_player_info": "true", "include_player_final_stats": "true", "include_more_info": "true",
             "min_unix_timestamp": int(time.time()) - self.days.get() * 86400,
             "order_by": "match_id", "order_direction": "desc", "limit": limit}
        if self.mode.get() == "lowpri":
            q["is_low_pri_pool"] = "true"
        else:
            q["min_average_badge"], q["max_average_badge"] = lo, hi
            if self.ranked_only.get(): q["match_mode"] = "ranked"
        hid = self.heroes.get(self.hero.get())
        if hid: q["hero_ids"] = hid
        self.say("Searching...")
        view = self.views[self.mode.get()]
        ms = get_json(f"{API}/v1/matches/metadata?" + urllib.parse.urlencode(q), timeout=120)
        if thr or by_acc:
            kept = []
            for m in ms:
                cands = [p for p in m.get("players", []) if (not hid or p["hero_id"] == hid)
                         and accuracy(p) is not None and accuracy(p) >= thr]
                if cands:
                    m["_focus"] = max(cands, key=accuracy)
                    kept.append(m)
            if by_acc:                                    # best shot-making player of each match, highest first
                kept.sort(key=lambda m: accuracy(m["_focus"]), reverse=True)
            self.say(f"Scanned {len(ms)} matches, {len(kept)} had a player with 50+ shots" + (f" at {thr:.0%}+ accuracy." if thr else "."))
            ms = kept[:self.count.get()]
        self.after(0, lambda: self.render(ms, hid, view=view))
        self.say(f"{len(ms)} matches found. Click rows to select (Ctrl-click for several), then download.")

    # ---------- list UI ----------
    def bind_scroll(self, v):
        v.inner.bind("<Configure>", lambda e, v=v: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
                     if v is self.view else None)

    def render(self, ms, focus_hid, remember=True, view=None, chunked=False, done=None, keep_scroll=False):
        v = view or self.view
        if remember: v.search_state = (ms, focus_hid)
        if chunked and len(ms) > 6:
            return self.render_chunked(ms, focus_hid, v, done, keep_scroll)
        prev, self.view = self.view, v                    # build_row & co. write into self.view
        try:
            old = v.inner
            v.inner = new = tk.Frame(self.canvas, bg=BG)          # built hidden, swapped in below (no blank flash)
            self.bind_scroll(v)
            v.matches, v.rows, v.selected, v.name_labels, v.rank_labels = ms, {}, set(), [], []
            v.rank_icon_labels, v.dl_pills, v.id_labels = [], {}, {}
            v.scale = SCALE[0]
            for m in ms:
                self.build_row(m, focus_hid)
        finally:
            self.view = prev
        if v is self.view:
            self.canvas.itemconfig(self.win_id, window=new, width=self.canvas.winfo_width())
            self.canvas.update_idletasks()
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        old.destroy()
        if v is self.view: self.canvas.yview_moveto(0)
        else: v.scroll = 0.0
        self.thread(lambda: self.lookups(ms, v))
        if done: done()

    def reap(self, frame):
        """Destroy an old rows frame a couple of rows at a time, so tearing down ~100 widgets never stalls the window."""
        kids = list(frame.winfo_children())

        def step():
            for w in kids[:2]:
                try: w.destroy()
                except tk.TclError: pass
            del kids[:2]
            if kids: self.after(12, step)
            else:
                try: frame.destroy()
                except tk.TclError: pass
        step()

    def render_chunked(self, ms, focus_hid, v, done, keep_scroll):
        """Rebuild the rows a few at a time into a hidden frame while the old rows stay on screen, then swap.
        The window stays responsive and nothing flashes (a full rebuild of ~10 rows takes 0.3-1 s in one go)."""
        v._tok = tok = getattr(v, "_tok", 0) + 1
        tmp = View(self.canvas, v.kind)
        keep = set(v.selected)
        frac = self.canvas.yview()[0] if (keep_scroll and v is self.view) else 0.0
        i = [0]

        def step():
            if getattr(v, "_tok", 0) != tok:               # a newer rebuild took over
                tmp.inner.destroy(); return
            prev, self.view = self.view, tmp
            try:
                for _ in range(3):
                    if i[0] >= len(ms): break
                    self.build_row(ms[i[0]], focus_hid); i[0] += 1
            finally:
                self.view = prev
            self.after(1, step) if i[0] < len(ms) else commit()

        def commit():
            old = v.inner
            for k in ("rows", "name_labels", "rank_labels", "rank_icon_labels", "dl_pills", "id_labels"):
                setattr(v, k, getattr(tmp, k))
            v.matches, v.inner, v.scale = ms, tmp.inner, SCALE[0]
            v.selected = (keep & set(tmp.rows)) if v is self.view else set()
            self.bind_scroll(v)
            if v is self.view:
                self.canvas.itemconfig(self.win_id, window=v.inner, width=self.canvas.winfo_width())
                self.refresh_sel()
                self.after_idle(lambda: (self.canvas.configure(scrollregion=self.canvas.bbox("all")), self.canvas.yview_moveto(frac)))
            else:
                v.scroll = frac
            self.reap(old)
            self.thread(lambda: self.lookups(ms, v))
            if done: done()
        step()

    def show_chat_for(self, mid):
        """Jump from a Downloads row to that replay's transcript in the Chat tab."""
        self.chat_src.set("all"); self.chat_type.set("all")
        self.set_mode("chat")
        self.after(150, lambda: self.open_chat(mid))

    def build_row(self, m, focus_hid):
        """One row = ONE canvas drawing icons, text, the 12 team icons and the buttons. (It used to be ~14 widgets, each
        a native window: slow to build, slow to resize and the source of the flicker.)"""
        mid = m["match_id"]
        players = sorted(m.get("players", []), key=lambda p: p.get("player_slot", 0))
        me = m.get("_focus") or (next((p for p in players if p["hero_id"] == focus_hid), None) if focus_hid else None)
        if me: focus_hid = me["hero_id"]
        P, RH = sc(8), sc(68)
        H = RH + 2 * sc(6)
        W0 = max(self.canvas.winfo_width(), 900)             # right-hand items are laid out for this width, then follow resizes
        row = tk.Canvas(self.inner, bg=ROW, height=H, highlightthickness=0, bd=0)
        row.pack(fill="x", pady=sc(2))
        row._wd = W0
        cnt = [0]

        def txt(x, y, text, font, fill, maxw=None, anchor="nw"):
            cnt[0] += 1; tag = f"t{cnt[0]}"
            f = cfont(font)
            row.create_text(x, y, text=fit(text, f, maxw), font=font, fill=fill, anchor=anchor, tags=(tag,))
            return CItem(row, tag, f, maxw)

        x = P
        if me:
            won = me.get("team") == m.get("winning_team")
            row.create_image(x, H / 2, image=self.icon(focus_hid, sc(48)), anchor="w"); x += sc(48) + sc(8)
            f1, f2, f3 = F(10, "bold"), F(11, "bold"), F(9)
            acc = accuracy(me)
            lh = [cfont(f).metrics("linespace") for f in (f1, f2, f3)]
            y = (H - lh[0] - lh[1] - (lh[2] if acc is not None else 0)) / 2
            self.name_labels.append((txt(x, y, self.pname(me), f1, FG, maxw=sc(150)), me)); y += lh[0]
            res = "VICTORY" if won else "DEFEAT"
            txt(x, y, res, f2, WIN if won else LOSS)
            txt(x + cfont(f2).measure(res) + sc(8), y, f"{me['kills']} / {me['deaths']} / {me['assists']}", F(11), FG); y += lh[1]
            if acc is not None: txt(x, y, f"Accuracy {acc:.0%}", f3, ACCENT if acc >= 0.75 else DIM)
            x += sc(150) + sc(6)
        else:
            wt = m.get("winning_team")                      # no featured player: show the winning faction instead
            row.create_image(x, H / 2, image=self.faction_icon(wt, sc(48)), anchor="w"); x += sc(48) + sc(8)
            if wt:
                f1, f2 = F(11, "bold"), F(9)
                l1, l2 = cfont(f1).metrics("linespace"), cfont(f2).metrics("linespace")
                y = (H - l1 - l2) / 2
                txt(x, y, TEAM_TITLE.get(wt, wt), f1, TEAM_COL.get(wt, FG), maxw=sc(110)); txt(x, y + l1, "won the match", f2, DIM)
            x += sc(110) + sc(6)

        row.create_image(x, H / 2, image=self.rank_icon(self.row_badge(m)), anchor="w", tags=("ri",))      # rank emblem
        self.rank_icon_labels.append((CItem(row, "ri"), m)); x += sc(34) + sc(4)
        st = str(m.get("start_time", ""))[:16]
        dem = os.path.join(self.outdir.get(), f"{mid}.dem")
        have = f"  ✓ {os.path.getsize(dem) // 1048576} MB" if os.path.exists(dem) else ""
        lowpri = not m.get("_stub") and not m.get("average_badge")
        rank = "Unknown match" if m.get("_stub") else (self.rank_text(m) if lowpri else badge_name(m.get("average_badge")))
        lines = [(rank, ACCENT, F(10, "bold")),
                 (f"{st}  ·  {m.get('duration_s', 0) // 60}m" if st else "no match data", DIM, F(9)),
                 (f"{mid}{have}", WIN if have else DIM, F(9))]
        hs = [cfont(f).metrics("linespace") for _, _, f in lines]
        y = (H - sum(hs)) / 2
        for i, (t, col, font) in enumerate(lines):
            it = txt(x, y, t, font, col, maxw=sc(192)); y += hs[i]
            if i == 0 and lowpri: self.rank_labels.append((it, m))
            if i == 2: self.id_labels[mid] = it
        x += sc(192) + sc(4)

        # both teams' hero icons
        S = sc(24); gap = sc(30)
        groups = [[p for p in players if p.get("team") == t] for t in ("Team0", "Team1")]
        oy = (H - (S + sc(4))) / 2
        tx = x + 2
        for ti, (team, grp) in enumerate(zip(("Team0", "Team1"), groups)):
            if ti == 1:
                row.create_text(tx + gap // 2, oy + (S + sc(4)) / 2, text="vs", fill=DIM, font=F(9)); tx += gap
            winner = m.get("winning_team") == team
            for p in grp:
                hl = "#ffffff" if (focus_hid and p["hero_id"] == focus_hid) else (TEAM_COL if winner else DIM_TEAM)[team]
                tag = f"p{p.get('player_slot', tx)}"
                bw = max(1, sc(1))
                row.create_rectangle(tx, oy + bw, tx + S + 2 * bw, oy + S + 3 * bw, fill=hl, outline="", tags=tag)
                row.create_rectangle(tx + bw, oy + 2 * bw, tx + S + bw, oy + S + 2 * bw, fill=ROW, outline="", tags=(tag, "bgfill"))
                row.create_image(tx + bw + S // 2 + bw, oy + 2 * bw + S // 2, image=self.icon(p["hero_id"], S), tags=tag)
                row.tag_bind(tag, "<Enter>", lambda e, p=p: self.show_tip(e, p)); row.tag_bind(tag, "<Leave>", lambda e: self.hide_tip())
                tx += S + sc(4)

        # right edge (tag "R"): moves with the window width (never narrower than the content, so nothing overlaps)
        row._min = tx + sc(10) + (sc(40) + sc(36) + sc(12) if self.view.kind == "downloads" else sc(100))
        re = max(W0, row._min) - P
        row._wd = max(W0, row._min)
        def hover(tag, item, kind):
            row.tag_bind(tag, "<Enter>", lambda e: (row.itemconfigure(item, image=btn_image(kind, True, bw_, bh)), row.configure(cursor="hand2")))
            row.tag_bind(tag, "<Leave>", lambda e: (row.itemconfigure(item, image=btn_image(kind, False, bw_, bh)), row.configure(cursor="")))
        if self.view.kind == "downloads":
            ingame = m.get("src") == "ingame"
            bh, bw_, tg_h = sc(30), sc(36), (sc(15) + sc(4) if ingame else 0)
            y0 = (H - bh - tg_h) / 2 + tg_h
            i1 = row.create_image(re, y0, image=btn_image("trash", False, bw_, bh), anchor="ne", tags=("R", "btn", "trash"))
            hover("trash", i1, "trash"); row.tag_bind("trash", "<Button-1>", lambda e, mid=mid: self.delete_ids([mid]))
            i2 = row.create_image(re - bw_ - sc(6), y0, image=btn_image("chat", False, bw_, bh), anchor="ne", tags=("R", "btn", "chat"))
            hover("chat", i2, "chat"); row.tag_bind("chat", "<Button-1>", lambda e, mid=mid: self.show_chat_for(mid))
            row._chat, row._trash = CItem(row, "chat"), CItem(row, "trash")
            if ingame:
                f = cfont(F(7, "bold")); w = f.measure("IN-GAME") + 2 * sc(6)
                row.create_rectangle(re - w, y0 - tg_h, re, y0 - sc(4), fill="#4cc9c0", outline="", tags=("R", "tagbox"))
                row.create_text(re - w / 2, y0 - tg_h / 2 - sc(2), text="IN-GAME", font=F(7, "bold"), fill=INK, tags=("R", "tagbox"))
                row._tag = CItem(row, "tagbox")
        else:                                                  # search tabs: tag rows whose replay is already on disk
            f = cfont(F(7, "bold")); w = f.measure("DOWNLOADED") + 2 * sc(6); h = f.metrics("linespace") + 2 * sc(2)
            st_ = "normal" if os.path.exists(dem) else "hidden"
            row.create_rectangle(re - w, H / 2 - h / 2, re, H / 2 + h / 2, fill=WIN, outline="", tags=("R", "pill"), state=st_)
            row.create_text(re - w / 2, H / 2, text="DOWNLOADED", font=F(7, "bold"), fill=INK, tags=("R", "pill"), state=st_)
            self.dl_pills[mid] = CItem(row, "pill")

        def on_cfg(e):
            nw = max(e.width, row._min)
            dx = nw - row._wd
            if dx: row.move("R", dx, 0); row._wd = nw
        row.bind("<Configure>", on_cfg)
        self.rows[mid] = (row, [row])

        def click(e, mid=mid):
            if "btn" in row.gettags("current"): return          # a button was pressed, not the row
            if e.state & 0x4 or e.state & 0x1:      # ctrl/shift = toggle
                self.selected ^= {mid}
            else:
                self.selected = {mid} if self.selected != {mid} else set()
            self.refresh_sel()
        row.bind("<Button-1>", click)
        row.bind("<Double-Button-1>", lambda e, m=m: None if "btn" in row.gettags("current") else self.scoreboard(m))

    def mark_downloaded(self, mid):
        """Sync one match's DOWNLOADED tag (in every tab) with what's on disk; also right after a download/delete."""
        dem = os.path.join(self.outdir.get(), f"{mid}.dem")
        have = os.path.exists(dem)
        for v in self.views.values():
            pill, lab = v.dl_pills.get(mid), v.id_labels.get(mid)
            if pill and pill.winfo_exists():
                if have and not pill.winfo_manager(): pill.pack(side="right", padx=(sc(6), 0))
                elif not have and pill.winfo_manager(): pill.pack_forget()
            if lab and lab.winfo_exists():
                lab.config(text=f"{mid}  ✓ {os.path.getsize(dem) // 1048576} MB" if have else str(mid), fg=WIN if have else DIM)

    def faction_icon(self, team, size):
        """Hidden King (Team0, amber) / Archmother (Team1, blue) emblem from assets/; blank if unknown."""
        key = ("faction", team, size)
        if key in self.icon_cache: return self.icon_cache[key]
        fname = {"Team0": "hidden_king.png", "Team1": "archmother.png"}.get(team)
        path = os.path.join(BUNDLE, "assets", fname or "")
        img = None
        if fname and os.path.exists(path):
            try:
                from PIL import Image
                import base64, io
                im = Image.open(path).convert("RGBA")
                box = im.getchannel("A").getbbox()
                if box: im = im.crop(box)
                im.thumbnail((size, size), Image.LANCZOS)
                out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
                out.paste(im, ((size - im.width) // 2, (size - im.height) // 2))
                buf = io.BytesIO(); out.save(buf, "PNG")
                img = tk.PhotoImage(data=base64.b64encode(buf.getvalue()))
            except Exception:                                # no Pillow: plain integer shrink
                try:
                    img = tk.PhotoImage(file=path); img = img.subsample(max(1, round(img.width() / size)))
                except tk.TclError:
                    img = None
        self.icon_cache[key] = img or tk.PhotoImage(width=size, height=size)
        return self.icon_cache[key]

    # ---------- rank emblems ----------
    def row_badge(self, m):
        """Badge code to draw: the official average if there is one, else the average of the players' current ranks."""
        if m.get("_stub"): return None
        return m.get("average_badge") or avg_badge([self.player_badge(p) for p in m.get("players", [])])

    def blank_icon(self, size):
        key = ("blank", size)
        if key not in self.icon_cache: self.icon_cache[key] = tk.PhotoImage(width=size, height=size)
        return self.icon_cache[key]

    def rank_icon(self, badge):
        size = sc(34)
        t, s = divmod(int(badge or 0), 10)
        if not (1 <= t <= 11 and 1 <= s <= 6): return self.blank_icon(size)
        key = ("rank", t, s, size)
        if key in self.icon_cache: return self.icon_cache[key]
        path = os.path.join(RANK_ICON_DIR, f"{t}_{s}.png")
        if os.path.exists(path):
            img = self.load_scaled(path, size)
            if img:
                self.icon_cache[key] = img
                return img
        if (t, s) not in self._rank_fetching:              # first time: fetch + shrink in the background
            self._rank_fetching.add((t, s))
            threading.Thread(target=self.fetch_rank_icon, args=(t, s, path), daemon=True).start()
        return self.blank_icon(size)

    def fetch_rank_icon(self, t, s, path):
        try:
            from PIL import Image                          # Pillow is optional; without it rows just have no emblem
            import io
            with urllib.request.urlopen(urllib.request.Request(f"{API}/v1/assets/ranks/{t}/{s}/image", headers=UA), timeout=30) as r:
                im = Image.open(io.BytesIO(r.read())).convert("RGBA")
            box = im.getchannel("A").getbbox()
            if box: im = im.crop(box)
            im.thumbnail((RIS, RIS), Image.LANCZOS)
            out = Image.new("RGBA", (RIS, RIS), (0, 0, 0, 0))
            out.paste(im, ((RIS - im.width) // 2, (RIS - im.height) // 2))
            os.makedirs(RANK_ICON_DIR, exist_ok=True); out.save(path)
        except Exception:
            return
        self.after(0, self.refresh_rank_icons)

    def refresh_rank_icons(self):
        for v in self.views.values():
            for il, m in v.rank_icon_labels:
                if il.winfo_exists(): il.config(image=self.rank_icon(self.row_badge(m)))

    def refresh_sel(self):
        for mid, (row, parts) in self.rows.items():
            col = ROW_SEL if mid in self.selected else ROW
            try:
                row.configure(bg=col); row.itemconfigure("bgfill", fill=col)
            except tk.TclError:
                pass

    def ids(self):
        order = [m["match_id"] for m in self.matches]
        return [i for i in order if i in self.selected] or order

    def select_all(self):
        self.selected = {m["match_id"] for m in self.matches}; self.refresh_sel()

    def copy_ids(self):
        self.clipboard_clear(); self.clipboard_append("\n".join(map(str, self.ids())))
        self.say(f"Copied {len(self.ids())} match IDs.")

    def copy_play(self):
        if not self.selected:
            self.say("Select a match first."); return
        cmd = f"playdemo replays/{self.ids()[0]}"
        self.clipboard_clear(); self.clipboard_append(cmd)
        self.say(f"Copied: {cmd}  (paste in the Deadlock console; .dem must be in the replays folder)")

    def save_ids(self):
        p = filedialog.asksaveasfilename(defaultextension=".txt", initialfile="match_ids.txt")
        if p:
            open(p, "w").write("\n".join(map(str, self.ids())))
            self.say(f"Saved IDs to {p}")

    # ---------- download ----------
    def download(self):
        ids = self.ids()
        by_id = {m["match_id"]: m for m in self.matches}
        os.makedirs(self.outdir.get(), exist_ok=True)
        got = 0
        notready, errors = [], []
        for mid in ids:
            if self.stop: break
            try: url = get_json(f"{API}/v1/matches/{mid}/salts").get("demo_url")
            except Exception: url = None
            if not url:
                self.say(f"{mid}: replay not available, skipping"); notready.append(mid); continue
            dest = os.path.join(self.outdir.get(), f"{mid}.dem.bz2")
            dem = dest[:-4]
            if os.path.exists(dem) and self.valid_dem(dem):
                self.say(f"{mid}: already downloaded"); got += 1; self.remember(by_id.get(mid), "ingame")
                self.after(0, lambda mid=mid: self.mark_downloaded(mid)); continue
            try:
                self.say(f"{mid}: downloading...")
                self.fetch(url, dest)
                if self.unzip.get():
                    self.say(f"{mid}: decompressing...")
                    with open_compressed(dest) as src, open(dem + ".part", "wb") as out:
                        while chunk := src.read(1 << 20): out.write(chunk)
                    if not self.valid_dem(dem + ".part"):
                        raise RuntimeError("result is not a valid demo file")
                    os.replace(dem + ".part", dem)
                    os.remove(dest)
                got += 1
                self.remember(by_id.get(mid))
                self.after(0, lambda mid=mid: self.mark_downloaded(mid))
                self.say(f"{mid}: done")
            except Exception as e:
                self.say(f"{mid}: failed ({e})"); errors.append((mid, str(e)))
                for p in (dest, dem + ".part"):
                    if os.path.exists(p): os.remove(p)
        self.after(0, lambda: self.bar.config(value=0))
        self.say(f"Finished: {got}/{len(ids)} saved to {self.outdir.get()}")
        if notready or errors:
            lines = []
            if notready:
                lines.append("Not ready yet: " + ", ".join(map(str, notready)) + "\n\nDeadlock publishes a replay a while after the match ends (it can take a few "
                             "minutes to an hour), and very old replays are deleted. Try again a bit later.")
            if errors:
                lines.append("Failed: " + "\n".join(f"{m}: {e}" for m, e in errors[:6]) + (f"\n…and {len(errors) - 6} more" if len(errors) > 6 else ""))
            n = len(notready) + len(errors)
            self.notice("Download", f"{n} replay{'s' if n != 1 else ''} couldn't be downloaded", lines)

    # ---------- player ranks (low priority matches) ----------
    def player_badge(self, p):
        r = self.ranks.get(str(p.get("account_id")))
        return r[0] if r else None

    def rank_text(self, m):
        known = [self.player_badge(p) for p in m.get("players", [])]
        avg = avg_badge(known)
        mode = {"PrivateLobby": "Private lobby", "CoopBot": "Bot match"}.get(m.get("match_mode"), m.get("match_mode") or "Unranked")
        prefix = "Low priority" if is_lowpri(m) else mode
        if avg is None:
            return prefix + ("" if any(k is not None for k in known) else " · ranks...")
        return f"{prefix} · ~{badge_name(avg)}"             # ~ = estimated from the players' current ranks

    def lookups(self, ms, v=None):
        v = v or self.view
        self.fetch_names(ms, v)
        self.fetch_ranks(ms, v)

    def fetch_ranks(self, ms, v=None):
        v = v or self.view
        now = time.time()
        need = sorted({str(p["account_id"]) for m in ms if not m.get("average_badge") and not m.get("_stub")
                       for p in m.get("players", []) if p.get("account_id")
                       and now - self.ranks.get(str(p["account_id"]), [0, 0])[1] > RANK_TTL})
        for k in range(0, len(need), 50):
            chunk = need[k:k + 50]
            try:
                for r in get_json(f"{API}/v1/players/rank?account_ids=" + ",".join(chunk), timeout=60):
                    self.ranks[str(r["account_id"])] = [r.get("badge") or 0, now]
            except Exception as e:
                self.say(f"Couldn't load some player ranks: {e}")
        if need:
            try:
                with open(RANKS_FILE, "w", encoding="utf-8") as f: json.dump(self.ranks, f)
            except OSError:
                pass
            self.after(0, lambda: ([l.config(text=self.rank_text(m)) for l, m in v.rank_labels if l.winfo_exists()],
                                   self.refresh_rank_icons()))

    # ---------- player names ----------
    def pname(self, p):
        aid = str(p.get("account_id", ""))
        if aid in self.names: return self.names[aid]
        return f"Player {aid}" if aid in self.names_tried else "Loading name..."

    def fetch_names(self, ms, v=None):
        v = v or self.view
        need = sorted({str(p["account_id"]) for m in ms for p in m.get("players", [])
                       if p.get("account_id") and str(p["account_id"]) not in self.names
                       and str(p["account_id"]) not in self.names_tried})
        for k in range(0, len(need), 25):
            chunk = need[k:k + 25]
            try:
                for r in get_json(f"{API}/v1/players/steam?account_ids=" + ",".join(chunk), timeout=60):
                    if r.get("personaname"): self.names[str(r["account_id"])] = r["personaname"]
            except Exception as e:
                self.say(f"Couldn't load some player names: {e}")
            self.names_tried.update(chunk)
        if need:
            try:
                with open(NAMES_FILE, "w", encoding="utf-8") as f: json.dump(self.names, f)
            except OSError:
                pass
            self.after(0, lambda: [l.config(text=self.pname(p)) for l, p in v.name_labels if l.winfo_exists()])

    def tip(self, w, p):
        w.bind("<Enter>", lambda e: self.show_tip(e, p)); w.bind("<Leave>", lambda e: self.hide_tip())

    def show_tip(self, e, p):
        self.hide_tip()
        a = accuracy(p)
        text = (f"{self.pname(p)}\n{self.hero_names.get(p['hero_id'], p['hero_id'])}  ·  "
                f"{p['kills']}/{p['deaths']}/{p['assists']}" + (f"  ·  {a:.0%} acc" if a is not None else ""))
        t = self._tip = tk.Toplevel(self); t.overrideredirect(True); t.attributes("-topmost", True)
        t.geometry(f"+{e.x_root + 14}+{e.y_root + 16}")
        tk.Label(t, text=text, justify="left", bg=DEEP, fg=FG, padx=8, pady=5, bd=1, relief="solid",
                 font=F(9)).pack()

    def hide_tip(self):
        if self._tip:
            self._tip.destroy(); self._tip = None

    def scoreboard(self, m):
        self.hide_tip()
        ps = sorted(m.get("players", []), key=lambda p: p.get("player_slot", 0))
        if not ps: return
        w = tk.Toplevel(self); w.configure(bg=BG); w.title(f"Match {m['match_id']}")
        rank = self.rank_text(m) if not m.get("average_badge") else badge_name(m.get("average_badge"))
        if not m.get("average_badge"):
            n = sum(1 for p in ps if avg_badge([self.player_badge(p)]))
            rank += f" ({n}/{len(ps)} players ranked)"
        tk.Label(w, text=f"{rank}  ·  {str(m.get('start_time', ''))[:16]}  ·  {m.get('duration_s', 0) // 60}m  ·  {m['match_id']}",
                 bg=BG, fg=DIM, font=F(9)).pack(padx=14, pady=(10, 4), anchor="w")
        body = tk.Frame(w, bg=BG); body.pack(padx=10, pady=(0, 10))
        for ti, team in enumerate(("Team0", "Team1")):
            won = m.get("winning_team") == team
            col = tk.Frame(body, bg=PANEL, padx=10, pady=8); col.grid(row=0, column=ti, padx=4, sticky="n")
            tk.Label(col, text="VICTORY" if won else "DEFEAT", fg=WIN if won else LOSS, bg=PANEL,
                     font=F(11, "bold")).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 4))
            for r, p in enumerate([p for p in ps if p.get("team") == team], start=1):
                a = accuracy(p)
                tk.Label(col, image=self.icon(p["hero_id"], 30), bg=PANEL).grid(row=r, column=0, pady=2)
                nm = tk.Frame(col, bg=PANEL); nm.grid(row=r, column=1, sticky="w", padx=8)
                tk.Label(nm, text=self.pname(p), fg=FG, bg=PANEL, font=F(10, "bold"), anchor="w").pack(fill="x")
                pb = self.player_badge(p)
                sub = str(self.hero_names.get(p["hero_id"], "")) + (f"  ·  {badge_name(pb) if avg_badge([pb]) else 'Unranked'}" if pb is not None else "")
                tk.Label(nm, text=sub, fg=DIM, bg=PANEL, font=F(8), anchor="w").pack(fill="x")
                tk.Label(col, text=f"{p['kills']}/{p['deaths']}/{p['assists']}", fg=FG, bg=PANEL, width=10).grid(row=r, column=2)
                tk.Label(col, text=f"{a:.0%}" if a is not None else "-", bg=PANEL, width=5,
                         fg=ACCENT if (a or 0) >= 0.75 else DIM).grid(row=r, column=3)
        self.thread(lambda: self.lookups([m]))

    # ---------- downloads library ----------
    def remember(self, m, src="tool"):
        """Store a match in the library. src = how the replay got here: 'tool' (this app) or 'ingame'."""
        if m:
            k = str(m["match_id"]); old = self.lib.get(k)
            e = compact(m); e["src"] = old.get("src", src) if old else src
            self.lib[k] = e; self.save_lib()

    def save_lib(self):
        with open(LIB_FILE, "w", encoding="utf-8") as f: json.dump(self.lib, f)

    def local_ids(self):
        out = self.outdir.get()
        if not os.path.isdir(out): return []
        ok = []
        for n in os.listdir(out):
            if not (n.endswith(".dem") and n[:-4].isdigit()): continue
            path = os.path.join(out, n)
            try: st = os.stat(path)
            except OSError: continue
            key = (path, st.st_size, st.st_mtime_ns)      # header only re-checked if the file changed
            if key not in self._valid_cache: self._valid_cache[key] = self.valid_dem(path)
            if self._valid_cache[key]: ok.append(int(n[:-4]))
        return sorted(ok, reverse=True)

    def show_downloads(self):
        self.say("Reading downloads...")
        self.thread(self.scan_downloads)

    def scan_downloads(self, then=None):
        missing = [i for i in self.local_ids() if str(i) not in self.lib
                   or "low_pri" not in self.lib[str(i)]          # entries from before the low priority flag was stored
                   or any("account_id" not in p for p in self.lib[str(i)].get("players", []))]
        for k in range(0, len(missing), 40):
            chunk = missing[k:k + 40]
            q = {"match_ids": ",".join(map(str, chunk)), "include_player_info": "true",
                 "include_player_final_stats": "true", "include_more_info": "true", "limit": len(chunk)}
            try:
                for m in get_json(f"{API}/v1/matches/metadata?" + urllib.parse.urlencode(q), timeout=120):
                    # replays already in the library keep their source; ones we've never seen came from the game
                    old = self.lib.get(str(m["match_id"]))
                    e = compact(m); e["src"] = old.get("src", "tool") if old else "ingame"
                    self.lib[str(m["match_id"])] = e
            except Exception as e:
                self.say(f"Couldn't fetch stats for some replays: {e}")
        if missing: self.save_lib()
        self.after(0, then or self.render_downloads)

    def render_downloads(self):
        """Build a row for every downloaded replay once; the Show/From filters then only hide/show those rows
        (no destroy + rebuild, so no flicker). Rows are only touched when replays are added, removed or changed."""
        if self.mode.get() != "downloads": return
        v = self.views["downloads"]
        cards = {}
        for i in self.local_ids():
            m = self.lib.get(str(i))
            c = resolve(m) if m else {"match_id": i, "players": [], "_stub": True, "src": "ingame"}
            c.setdefault("src", "tool")                      # entries from before sources were tracked
            c["_low"] = is_lowpri(c) and not c.get("_stub")
            cards[i] = c
        items = {i: (c["src"], c["_low"], bool(c.get("_stub")), len(c.get("players", [])), (c.get("_focus") or {}).get("hero_id"))
                 for i, c in cards.items()}
        if items != v.items or not v.rows or v.scale != SCALE[0]:
            removed_only = bool(v.rows) and set(items) < set(v.items) and all(v.items[i] == it for i, it in items.items())
            if removed_only:                                 # e.g. after a delete: drop just those rows
                for i in set(v.items) - set(items): v.rows.pop(i)[0].destroy()
            else:
                if getattr(v, "_pending", None) == (items, SCALE[0]): return      # that rebuild is already under way

                def finish():
                    v.items, v.shown, v.cards, v.order = items, [], cards, list(cards)
                    self.apply_dl_filter()
                v._pending = (items, SCALE[0])
                self.render(list(cards.values()), None, remember=False, view=v, chunked=bool(v.rows), done=finish,
                            keep_scroll=True)
                return
            v.items, v.shown = items, [i for i in v.shown if i in items]
        v.cards, v.order = cards, list(cards)
        self.apply_dl_filter()

    def apply_dl_filter(self):
        if self.mode.get() != "downloads": return
        v = self.views["downloads"]
        want, srcf = self.dl_filter.get(), self.src_filter.get()
        idq = "".join(ch for ch in self.dl_q.get() if ch.isdigit())
        shown = []
        for i in v.order:
            c = v.cards[i]
            if want == "lowpri" and not c["_low"]: continue
            if want == "normal" and (c["_low"] or c.get("_stub")): continue
            if srcf not in ("all", c["src"]): continue
            if idq and idq not in str(i): continue
            shown.append(i)
        if shown != v.shown:
            for i in v.order:
                if i in v.rows: v.rows[i][0].pack_forget()
            for i in shown: v.rows[i][0].pack(fill="x", pady=2)
            v.shown = shown
            self.canvas.update_idletasks()
            self.canvas.configure(scrollregion=self.canvas.bbox("all")); self.canvas.yview_moveto(0)
        v.matches = [v.cards[i] for i in shown]
        v.selected &= set(shown); self.refresh_sel()
        out = self.outdir.get()
        total = sum(os.path.getsize(os.path.join(out, f"{i}.dem")) for i in shown if os.path.exists(os.path.join(out, f"{i}.dem")))
        self.dl_info.config(text=f"{len(shown)} of {len(v.order)} · {total / 1073741824:.1f} GB")
        self.say(f"{len(shown)} downloaded replays shown.")

    def delete_selected(self):
        self.delete_ids([i for i in (m["match_id"] for m in self.matches) if i in self.selected])

    def delete_ids(self, ids):
        if not ids:
            self.say("Select replays to delete first."); return
        what = f"replay {ids[0]}" if len(ids) == 1 else f"{len(ids)} replays"
        if not messagebox.askyesno("Delete replay", f"Permanently delete {what} from "
            f"{self.outdir.get()} ?"):
            return
        for i in ids:
            try: os.remove(os.path.join(self.outdir.get(), f"{i}.dem"))
            except OSError as e: self.say(f"{i}: {e}")
            self.lib.pop(str(i), None)
        self.save_lib()
        self.render_downloads()
        for i in ids: self.mark_downloaded(i)
        self.say(f"Deleted {what}.")

    @staticmethod
    def valid_dem(path):
        try:
            with open(path, "rb") as f: return f.read(8) == b"PBDEMS2\0"
        except OSError:
            return False

    def fetch(self, url, dest):
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r, open(dest, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0); done = 0
            while chunk := r.read(1 << 18):
                if self.stop: raise RuntimeError("stopped")
                f.write(chunk); done += len(chunk)
                if total: self.after(0, lambda p=done * 100 / total: self.bar.config(value=p))


if __name__ == "__main__":
    App().mainloop()
