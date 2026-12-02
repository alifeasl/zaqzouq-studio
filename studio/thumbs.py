"""Thumbnails composed straight from the character rigs (big, expressive, text on the left).

pilot_thumb(out) is the example; copy it for each episode and change the poses and text.
"""
import math
import os
import sys

import cairo
from PIL import Image, ImageDraw, ImageFont, ImageFilter

sys.path.insert(0, os.path.dirname(__file__))
from characters import draw_kid, draw_zaqzouq, draw_ball, dizzy_stars
from core import star, fill_stroke, hexc
from scenes import Garden

W, H = 1280, 720
FONTS = os.path.expanduser("~/.fonts")


def _text_layer(arabic, english, color="#FFC400"):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    fa_size = 170
    fa = ImageFont.truetype(os.path.join(FONTS, "Lalezar.ttf"), fa_size)
    while d.textlength(arabic, font=fa, direction="rtl", language="ar") > 600 and fa_size > 90:
        fa_size -= 8
        fa = ImageFont.truetype(os.path.join(FONTS, "Lalezar.ttf"), fa_size)
    fe = ImageFont.truetype(os.path.join(FONTS, "Fredoka-Bold.ttf"), 74)
    d.text((345, 330), arabic, font=fa, fill=color, anchor="ms", stroke_width=14, stroke_fill="#2A1A26",
           direction="rtl", language="ar")
    d.text((345, 450), english, font=fe, fill="white", anchor="ms", stroke_width=10, stroke_fill="#FF5FA2")
    return img


def compose(out, draw_scene, arabic, english, color="#FFC400"):
    S = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    c = cairo.Context(S)
    bg = Garden()
    c.save()
    c.translate(W / 2, H / 2)
    c.scale(1.25, 1.25)
    c.translate(-W / 2 - 80, -H / 2 + 40)
    bg.draw(c, 3.0)
    c.restore()
    # soft burst behind the characters on the right
    c.save()
    c.translate(930, 400)
    for i in range(16):
        c.rotate(math.pi / 8)
        c.move_to(0, 0)
        c.line_to(700, -70)
        c.line_to(700, 70)
        c.close_path()
        c.set_source_rgba(1, 1, 1, 0.22 if i % 2 else 0.0)
        c.fill()
    c.restore()
    draw_scene(c)
    S.write_to_png(out + ".tmp.png")
    base = Image.open(out + ".tmp.png").convert("RGBA")
    os.remove(out + ".tmp.png")
    text = _text_layer(arabic, english, color)
    glow = text.split()[3].filter(ImageFilter.GaussianBlur(14))
    shadow = Image.new("RGBA", (W, H), (255, 255, 255, 0))
    shadow.putalpha(glow.point(lambda v: int(v * 0.8)))
    base = Image.alpha_composite(base, shadow)
    base = Image.alpha_composite(base, text)
    d = ImageDraw.Draw(base)
    d.rounded_rectangle([6, 6, W - 7, H - 7], radius=36, outline="#FFC400", width=14)
    base.convert("RGB").save(out, quality=92)
    return out


def pilot_thumb(out):
    def scene(c):
        draw_kid(c, "lulu", 760, 760, 1.55, dict(mood="surprised", mouth_shape="o", mouth_open=0.8, arm_l=2.3,
                                                 arm_r=2.3, look=(0.8, 0.2), brows=0.5), 3.0)
        draw_kid(c, "timo", 1170, 770, 1.6, dict(facing=-1, mood="surprised", mouth_shape="o", mouth_open=0.9,
                                                 arm_l=2.2, arm_r=1.1, look=(0.8, 0.2)), 3.0)
        draw_zaqzouq(c, 965, 740, 2.35, dict(mood="dizzy", look=(0.6, 0), squash=0.9, wing_l=0.9, wing_r=0.9,
                                             beak_open=0.6), 3.0)
        draw_ball(c, 965, 395, 62, 0.4)
        dizzy_stars(c, 965, 470, 120, 0.8)
        c.save()  # impact star behind the ball
        star(c, 1040, 360, 40, points=8, inner=0.55)
        fill_stroke(c, hexc("#FFE14D"), 4)
        c.restore()
    return compose(out, scene, "الكورة الطايرة", "The Flying Ball!")


if __name__ == "__main__":
    print(pilot_thumb(sys.argv[1] if len(sys.argv) > 1 else "/home/claude/studio/out/thumb_test.jpg"))
