"""Colours for the whole app. The five base colours are the Deadlock palette; the rest are shades built from them."""
# --- the palette ---
CREAM = "#efdebf"
SAGE = "#72947f"
FOREST = "#3f5d4d"
TEAL = "#2f4442"
INK = "#222021"

# --- surfaces (dark -> light) ---
DEEP = "#1a191a"                 # text areas: log, chat transcript
BG = INK                         # window
PANEL = "#273836"                # filter bars, side panes (between INK and TEAL)
ROW = TEAL                       # list rows
ROW_SEL = FOREST                 # selected row
BTN = FOREST                     # buttons / segmented toggles
BTN_HOT = "#4c705c"              # button hover
SEL = "#6a9378"                  # the chosen option in a toggle group
FIELD = INK                      # text boxes / dropdown fields

# --- text ---
FG = CREAM
DIM = SAGE

# --- accents ---
ACCENT = "#d4a24c"               # amber: active tab, ranks, main action buttons
WIN, LOSS = "#5fd39a", "#ef5b5b"
INGAME = "#4cc9c0"               # IN-GAME tag


# --- UI scale: follows the window size (1.0 = the default 990x720 window) ---
SCALE = [1.0]


def sc(n):
    """A pixel size scaled to the current window size."""
    return max(1, round(n * SCALE[0]))


def F(size, *style, family="Segoe UI"):
    """A Tk font tuple scaled to the current window size."""
    return (family, max(6, round(size * SCALE[0])), *style)
