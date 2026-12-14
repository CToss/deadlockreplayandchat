"""Builds app.ico from deadlock_logo.png: the logo's central eye is swapped for a play button. Needs Pillow."""
import math, os
from PIL import Image, ImageDraw

here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
src = Image.open(os.path.join(here, "deadlock_logo.png")).convert("RGBA")
K = 4                                                    # draw at 4x, shrink at the end for smooth edges
LIGHT = (176, 228, 156, 255)                             # the logo's cream becomes this light green
im = src.resize((src.width * K, src.height * K), Image.LANCZOS)
lum = im.getchannel("R").point(lambda v: min(255, round(v * 255 / 239)))     # 0 = black ink, 255 = cream
green = Image.merge("RGBA", [lum.point(lambda v, c=c: round(v * c / 255)) for c in LIGHT[:3]] + [im.getchannel("A")])
im = green
d = ImageDraw.Draw(im)
CREAM, BLACK = LIGHT, (0, 0, 0, 255)
cx, cy = 300 * K, 299 * K
LW = 10 * K                                              # spoke thickness in the original logo

# 1) wipe the eye (almond + ring + pupil) and the spoke stubs that touch it
box = (108 * K, 188 * K, 492 * K, 412 * K)
d.rectangle(box, fill=CREAM)

# 2) black disc where the eye was
R = 110 * K
d.ellipse((cx - R, cy - R, cx + R, cy + R), fill=BLACK)

# 3) spokes: horizontal / vertical / diagonals run from the disc out to the original lines
def spoke(angle_deg, r0, r1):
    a = math.radians(angle_deg)
    d.line((cx + math.cos(a) * r0, cy + math.sin(a) * r0, cx + math.cos(a) * r1, cy + math.sin(a) * r1), fill=BLACK, width=LW)
for ang in (0, 90, 180, 270):
    spoke(ang, R - 4 * K, 200 * K)
for ang in (45, 135, 225, 315):
    spoke(ang, R - 4 * K, 185 * K)

# 4) cream play triangle with softly rounded corners (inner triangle + round pen), nudged right to look centred
rad = 10 * K
pts = [(cx + x * K, cy + y * K) for x, y in ((-30, -46), (-30, 46), (54, 0))]
d.polygon(pts, fill=CREAM)
for i in range(3):
    a, b = pts[i], pts[(i + 1) % 3]
    d.line((*a, *b), fill=CREAM, width=int(rad * 2))
    d.ellipse((a[0] - rad, a[1] - rad, a[0] + rad, a[1] + rad), fill=CREAM)

out = im.resize(src.size, Image.LANCZOS)
out.save(os.path.join(here, "app_preview.png"))
out.resize((256, 256), Image.LANCZOS).save(os.path.join(here, "app.ico"),
    sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
print("app.ico written")
