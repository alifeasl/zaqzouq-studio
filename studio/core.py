"""Zaqzouq Studio core: easing, colors and cairo drawing helpers."""
import math
import cairo

OUT = (0.16, 0.11, 0.10)  # warm dark outline


def hexc(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def clamp(v, a=0.0, b=1.0):
    return max(a, min(b, v))


def lerp(a, b, t):
    return a + (b - a) * t


def ease_in_out(t):
    t = clamp(t)
    return t * t * (3 - 2 * t)


def ease_out_back(t, s=1.70158):
    t = clamp(t) - 1
    return t * t * ((s + 1) * t + s) + 1


def ease_out_bounce(t):
    t = clamp(t)
    n, d = 7.5625, 2.75
    if t < 1 / d:
        return n * t * t
    if t < 2 / d:
        t -= 1.5 / d
        return n * t * t + 0.75
    if t < 2.5 / d:
        t -= 2.25 / d
        return n * t * t + 0.9375
    t -= 2.625 / d
    return n * t * t + 0.984375


def seg(t, a, b):
    """0..1 progress of t inside [a, b]."""
    if b <= a:
        return 1.0 if t >= b else 0.0
    return clamp((t - a) / (b - a))


def blink_at(t, period=3.1, offset=0.0, dur=0.14):
    """Natural blinking: returns eyelid closure 0..1, with an occasional double blink."""
    p = (t + offset) % period
    c = 0.0
    for start in (0.0, 0.32 if int((t + offset) / period) % 3 == 1 else -9):
        q = p - start
        if 0 <= q < dur:
            c = max(c, math.sin(math.pi * q / dur))
    return c


def fill_stroke(ctx, fill, lw=4.0, outline=OUT):
    ctx.set_source_rgb(*fill)
    ctx.fill_preserve()
    ctx.set_source_rgb(*outline)
    ctx.set_line_width(lw)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.stroke()


def ellipse(ctx, x, y, rx, ry):
    ctx.save()
    ctx.translate(x, y)
    ctx.scale(max(rx, 0.01), max(ry, 0.01))
    ctx.arc(0, 0, 1, 0, 2 * math.pi)
    ctx.restore()


def rrect(ctx, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    ctx.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    ctx.close_path()


def star(ctx, x, y, r, points=5, inner=0.45, rot=-math.pi / 2):
    for i in range(points * 2):
        rr = r if i % 2 == 0 else r * inner
        a = rot + i * math.pi / points
        (ctx.move_to if i == 0 else ctx.line_to)(x + rr * math.cos(a), y + rr * math.sin(a))
    ctx.close_path()


def shadow(ctx, x, y, w, alpha=0.18):
    ctx.save()
    ellipse(ctx, x, y, w, w * 0.18)
    ctx.set_source_rgba(0.1, 0.25, 0.1, alpha)
    ctx.fill()
    ctx.restore()


def eye(ctx, x, y, rx, ry, iris, closure=0.0, look=(0.0, 0.0), mood="happy", lw=3.5, skin=None):
    """Big sparkling anime eye with blinking eyelid and gaze."""
    closure = clamp(closure)
    if mood == "dizzy":
        ctx.save()
        ctx.set_source_rgb(*OUT)
        ctx.set_line_width(lw)
        ctx.translate(x, y)
        ctx.rotate(look[0] * 6)
        for k in range(18):
            a = k * 0.6
            rr = 2 + k * rx / 22
            (ctx.move_to if k == 0 else ctx.line_to)(rr * math.cos(a), rr * math.sin(a))
        ctx.stroke()
        ctx.restore()
        return
    if mood == "laugh" or closure > 0.92:
        # closed happy arc  ^ ^
        ctx.save()
        ctx.set_source_rgb(*OUT)
        ctx.set_line_width(lw * 1.3)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        if mood == "laugh":
            ctx.move_to(x - rx, y + ry * 0.15)
            ctx.curve_to(x - rx * 0.5, y - ry * 0.7, x + rx * 0.5, y - ry * 0.7, x + rx, y + ry * 0.15)
        else:
            ctx.move_to(x - rx, y)
            ctx.curve_to(x - rx * 0.5, y + ry * 0.35, x + rx * 0.5, y + ry * 0.35, x + rx, y)
        ctx.stroke()
        ctx.restore()
        return
    open_ry = ry * (1 - closure)
    if mood == "surprised":
        open_ry *= 1.12
    ctx.save()
    ellipse(ctx, x, y, rx, open_ry)
    ctx.clip()
    # white
    ellipse(ctx, x, y, rx, ry * 1.2)
    ctx.set_source_rgb(1, 1, 1)
    ctx.fill()
    lx, ly = look[0] * rx * 0.28, look[1] * ry * 0.22
    irr = rx * (0.62 if mood == "surprised" else 0.82)
    # iris gradient
    g = cairo.RadialGradient(x + lx, y + ly - irr * 0.3, irr * 0.1, x + lx, y + ly, irr * 1.1)
    g.add_color_stop_rgb(0, *[min(1, c * 1.35) for c in iris])
    g.add_color_stop_rgb(1, *[c * 0.55 for c in iris])
    ellipse(ctx, x + lx, y + ly + ry * 0.08, irr, irr * ry / rx * 0.95)
    ctx.set_source(g)
    ctx.fill()
    ellipse(ctx, x + lx, y + ly + ry * 0.1, irr * 0.5, irr * ry / rx * 0.5)
    ctx.set_source_rgb(0.08, 0.05, 0.05)
    ctx.fill()
    # sparkles
    ctx.set_source_rgb(1, 1, 1)
    ellipse(ctx, x + lx - irr * 0.35, y + ly - irr * 0.38, irr * 0.32, irr * 0.36)
    ctx.fill()
    ellipse(ctx, x + lx + irr * 0.38, y + ly + irr * 0.42, irr * 0.14, irr * 0.14)
    ctx.fill()
    ctx.restore()
    # upper lash line
    ctx.save()
    ctx.set_source_rgb(*OUT)
    ctx.set_line_width(lw * 1.25)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.save()
    ctx.translate(x, y)
    ctx.scale(rx, max(open_ry, 0.5))
    ctx.arc(0, 0, 1, math.pi * 1.08, math.pi * 1.92)
    ctx.restore()
    ctx.stroke()
    ctx.restore()


def blush(ctx, x, y, r, alpha=0.45):
    ctx.save()
    g = cairo.RadialGradient(x, y, 0, x, y, r)
    g.add_color_stop_rgba(0, 1, 0.45, 0.55, alpha)
    g.add_color_stop_rgba(1, 1, 0.45, 0.55, 0)
    ellipse(ctx, x, y, r, r * 0.65)
    ctx.set_source(g)
    ctx.fill()
    ctx.restore()


def mouth(ctx, x, y, w, open_amt=0.0, shape="smile", lw=3.5):
    """Mouth shapes: smile, open (D-shaped with tongue), o, flat, grin."""
    ctx.save()
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    if shape == "o":
        r = w * (0.22 + 0.18 * open_amt)
        ellipse(ctx, x, y + r * 0.3, r * 0.8, r)
        fill_stroke(ctx, (0.55, 0.12, 0.15), lw)
    elif shape == "frown":
        ctx.move_to(x - w * 0.38, y + w * 0.16)
        ctx.curve_to(x - w * 0.15, y - w * 0.1, x + w * 0.15, y - w * 0.1, x + w * 0.38, y + w * 0.16)
        ctx.set_source_rgb(*OUT)
        ctx.set_line_width(lw)
        ctx.stroke()
    elif shape == "flat":
        ctx.move_to(x - w * 0.35, y)
        ctx.line_to(x + w * 0.35, y)
        ctx.set_source_rgb(*OUT)
        ctx.set_line_width(lw)
        ctx.stroke()
    elif open_amt < 0.08:
        ctx.move_to(x - w / 2, y - w * 0.05)
        ctx.curve_to(x - w * 0.2, y + w * 0.32, x + w * 0.2, y + w * 0.32, x + w / 2, y - w * 0.05)
        ctx.set_source_rgb(*OUT)
        ctx.set_line_width(lw)
        ctx.stroke()
    else:
        h = w * (0.25 + 0.55 * open_amt)
        ctx.move_to(x - w / 2, y - w * 0.04)
        ctx.curve_to(x - w * 0.25, y - w * 0.02, x + w * 0.25, y - w * 0.02, x + w / 2, y - w * 0.04)
        ctx.curve_to(x + w * 0.45, y + h, x - w * 0.45, y + h, x - w / 2, y - w * 0.04)
        ctx.close_path()
        ctx.save()
        ctx.clip_preserve()
        ctx.set_source_rgb(0.55, 0.12, 0.15)
        ctx.fill_preserve()
        ellipse(ctx, x, y + h * 0.85, w * 0.28, h * 0.45)
        ctx.set_source_rgb(1, 0.45, 0.5)
        ctx.fill()
        ctx.restore()
        ctx.set_source_rgb(*OUT)
        ctx.set_line_width(lw)
        ctx.stroke()
    ctx.restore()
