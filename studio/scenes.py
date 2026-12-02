"""Zaqzouq Studio backgrounds: reusable sets. Static layers are cached, animated details drawn per frame."""
import math
import cairo
from core import hexc, ellipse, fill_stroke, star

W, H = 1280, 720
GROUND_Y = 620


def _hill(ctx, pts, color, lw=0):
    ctx.move_to(-50, H + 10)
    for (x, y) in pts:
        ctx.line_to(x, y)
    ctx.line_to(W + 50, H + 10)
    ctx.close_path()
    ctx.set_source_rgb(*color)
    ctx.fill()


def _smooth_hill(ctx, base, amp, waves, phase, color):
    ctx.move_to(-60, H + 10)
    for i in range(0, W + 121, 8):
        x = i - 60
        y = base - amp * (0.6 * math.sin(x / W * math.pi * waves + phase) + 0.4 * math.sin(x / W * math.pi * waves * 2.3 + phase * 1.7))
        ctx.line_to(x, y)
    ctx.line_to(W + 60, H + 10)
    ctx.close_path()
    ctx.set_source_rgb(*color)
    ctx.fill()


def _tree(ctx, x, y, s):
    ctx.save()
    ctx.translate(x, y)
    ctx.scale(s, s)
    ctx.move_to(-16, 0)
    ctx.curve_to(-12, -60, -14, -120, -8, -170)
    ctx.line_to(10, -170)
    ctx.curve_to(14, -120, 12, -60, 18, 0)
    ctx.close_path()
    fill_stroke(ctx, hexc("#9C6B43"), 4)
    for (cx, cy, r) in ((-60, -190, 62), (55, -195, 60), (0, -250, 75), (-35, -150, 50), (40, -150, 52)):
        ellipse(ctx, cx, cy, r, r * 0.9)
        fill_stroke(ctx, hexc("#5DBB4E"), 4)
    for (cx, cy, r) in ((-20, -270, 26), (30, -215, 20), (-55, -205, 18)):
        ellipse(ctx, cx, cy, r, r * 0.7)
        ctx.set_source_rgba(1, 1, 1, 0.22)
        ctx.fill()
    for (cx, cy) in ((-50, -200), (20, -240), (50, -170), (-10, -165)):  # little red fruits
        ellipse(ctx, cx, cy, 8, 8)
        fill_stroke(ctx, hexc("#FF5A5A"), 2.5)
    ctx.restore()


def _bush(ctx, x, y, s, color="#4FAE45"):
    ctx.save()
    ctx.translate(x, y)
    ctx.scale(s, s)
    for (cx, cy, r) in ((-40, -20, 34), (0, -38, 42), (42, -20, 34)):
        ellipse(ctx, cx, cy, r, r * 0.85)
        fill_stroke(ctx, hexc(color), 4)
    ctx.restore()


class Garden:
    """Sunny garden set (reused across episodes)."""

    def __init__(self):
        self.static = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
        c = cairo.Context(self.static)
        g = cairo.LinearGradient(0, 0, 0, H)
        g.add_color_stop_rgb(0, *hexc("#7CC8FF"))
        g.add_color_stop_rgb(0.65, *hexc("#CDEEFF"))
        g.add_color_stop_rgb(1, *hexc("#E9F8FF"))
        c.set_source(g)
        c.paint()
        _smooth_hill(c, 470, 40, 2.2, 0.4, hexc("#A8DE8C"))
        _smooth_hill(c, 540, 30, 1.6, 2.0, hexc("#86CE6A"))
        _tree(c, 140, 560, 1.0)
        _bush(c, 1150, 575, 1.0, "#5CB850")
        _bush(c, 980, 580, 0.6, "#4FAE45")
        # ground
        g2 = cairo.LinearGradient(0, 560, 0, H)
        g2.add_color_stop_rgb(0, *hexc("#7DD35F"))
        g2.add_color_stop_rgb(1, *hexc("#5DBB45"))
        c.move_to(0, 575)
        c.curve_to(400, 560, 900, 590, W, 568)
        c.line_to(W, H)
        c.line_to(0, H)
        c.close_path()
        c.set_source(g2)
        c.fill()
        # path stones
        for i, x in enumerate(range(60, W, 130)):
            ellipse(c, x + (i % 2) * 30, 680 + (i % 3) * 8, 34, 10)
            c.set_source_rgba(1, 1, 1, 0.25)
            c.fill()

    def draw(self, ctx, t):
        ctx.set_source_surface(self.static, 0, 0)
        ctx.get_source().set_extend(cairo.EXTEND_PAD)  # no seams when the camera shows beyond the set
        ctx.paint()
        # sun with rotating rays
        ctx.save()
        ctx.translate(1110, 105)
        ctx.rotate(t * 0.25)
        for i in range(12):
            ctx.save()
            ctx.rotate(i * math.pi / 6)
            ctx.move_to(62, -8)
            ctx.line_to(92 + 6 * math.sin(t * 3 + i), 0)
            ctx.line_to(62, 8)
            ctx.close_path()
            ctx.set_source_rgba(1, 0.85, 0.2, 0.85)
            ctx.fill()
            ctx.restore()
        ctx.restore()
        ellipse(ctx, 1110, 105, 52, 52)
        fill_stroke(ctx, hexc("#FFD84A"), 4)
        for s in (-1, 1):  # smiling sun
            ellipse(ctx, 1110 + s * 17, 98, 5, 7 if (t % 4) > 0.15 else 1)
            ctx.set_source_rgb(0.35, 0.2, 0.05)
            ctx.fill()
        ctx.arc(1110, 110, 16, 0.2 * math.pi, 0.8 * math.pi)
        ctx.set_source_rgb(0.35, 0.2, 0.05)
        ctx.set_line_width(4)
        ctx.stroke()
        # drifting clouds
        for i, (y, sp, sc) in enumerate(((90, 14, 1.0), (170, 9, 0.75), (60, 6, 0.6))):
            x = ((i * 470 + t * sp) % (W + 400)) - 200
            ctx.save()
            ctx.translate(x, y)
            ctx.scale(sc, sc)
            for (cx, cy, r) in ((-50, 10, 38), (0, -10, 52), (55, 8, 40), (10, 22, 40)):
                ellipse(ctx, cx, cy, r, r * 0.8)
                ctx.set_source_rgb(1, 1, 1)
                ctx.fill()
            ctx.restore()
        # swaying flowers
        cols = ["#FF6FAE", "#FFD23F", "#B37BFF", "#FF8A3D", "#5EC8FF"]
        for i, x in enumerate(range(40, W, 95)):
            y = 600 + (i * 37 % 40)
            sway = math.sin(t * 2.2 + i) * 0.12
            ctx.save()
            ctx.translate(x, y)
            ctx.rotate(sway)
            ctx.move_to(0, 0)
            ctx.line_to(0, -26)
            ctx.set_source_rgb(*hexc("#3E9B3A"))
            ctx.set_line_width(3)
            ctx.stroke()
            for k in range(5):
                a = k * 2 * math.pi / 5 + t * 0.3
                ellipse(ctx, math.cos(a) * 7, -26 + math.sin(a) * 7, 6, 6)
                ctx.set_source_rgb(*hexc(cols[i % len(cols)]))
                ctx.fill()
            ellipse(ctx, 0, -26, 4.5, 4.5)
            ctx.set_source_rgb(*hexc("#FFF3A0"))
            ctx.fill()
            ctx.restore()
        # butterflies
        for i in range(2):
            bx = 300 + i * 600 + math.sin(t * 0.7 + i * 2) * 140
            by = 300 + math.sin(t * 1.3 + i) * 50
            fl = abs(math.sin(t * 14 + i))
            for s in (-1, 1):
                ellipse(ctx, bx + s * 7 * fl, by, 7 * fl + 1, 9)
                ctx.set_source_rgb(*hexc("#FF8FC8" if i else "#8FD3FF"))
                ctx.fill()
