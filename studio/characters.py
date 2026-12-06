"""Zaqzouq Studio character rigs: Zaqzouq, Lulu, Timo.

Each draw function takes ctx, ground position (x, y), a scale and a pose dict.
Origin is the point between the feet on the ground. Missing pose keys use defaults.
Colors follow the channel character sheet.
"""
import math
from core import (hexc, ellipse, fill_stroke, eye, blush, mouth, star, shadow, OUT, rrect)

SKIN = hexc("#FFDDC4")
SKIN_SH = hexc("#F2BFA0")

LULU = dict(hair=hexc("#6B3E26"), hair_hi=hexc("#8E5A3B"), clip=hexc("#FF5FA2"), iris=hexc("#E39A2D"),
            shirt=hexc("#FF8DB8"), shirt_sh=hexc("#E9709F"), pants=hexc("#4A7FD4"), pants_sh=hexc("#3966B4"),
            shoe=hexc("#FFFFFF"), sole=hexc("#D9D9E3"), logo=hexc("#FFD43B"))
TIMO = dict(hair=hexc("#25221F"), hair_hi=hexc("#45403A"), iris=hexc("#8A5A2B"),
            shirt=hexc("#FF8A2A"), shirt_sh=hexc("#E06E12"), pants=hexc("#4CAF50"), pants_sh=hexc("#3A8E3E"),
            shoe=hexc("#E53935"), sole=hexc("#FFFFFF"))
ZAQ = dict(body=hexc("#FFD93B"), body_sh=hexc("#F5B90F"), body_hi=hexc("#FFF2A8"), beak=hexc("#FF8C1A"),
           scarf=hexc("#7FE3C4"), scarf_sh=hexc("#4FC7A3"), feet=hexc("#FF9A2E"), iris=hexc("#3B2A20"))

KID_DEFAULT = dict(bob=0.0, squash=1.0, lean=0.0, head_tilt=0.0, blink=0.0, look=(0.0, 0.0), mood="happy",
                   mouth_open=0.0, mouth_shape="smile", arm_l=0.15, arm_r=0.15, leg_l=0.0, leg_r=0.0,
                   facing=1, hair_sway=0.0, brows=0.0, brow_tilt=0.0)


def _limb(ctx, x0, y0, ang, length, width, color, outline_w, side, tip_color=None, tip_r=0.0, upper_frac=1.0,
          upper_color=None):
    """A rounded limb hanging from (x0,y0). ang 0 = straight down, positive swings toward `side`."""
    ex = x0 + math.sin(ang) * side * length
    ey = y0 + math.cos(ang) * length
    # outline pass
    ctx.set_line_cap(1)
    ctx.set_source_rgb(*OUT)
    ctx.set_line_width(width + outline_w * 2)
    ctx.move_to(x0, y0)
    ctx.line_to(ex, ey)
    ctx.stroke()
    ctx.set_source_rgb(*color)
    ctx.set_line_width(width)
    ctx.move_to(x0, y0)
    ctx.line_to(ex, ey)
    ctx.stroke()
    if upper_color is not None and upper_frac < 1:
        mx = x0 + (ex - x0) * upper_frac
        my = y0 + (ey - y0) * upper_frac
        ctx.set_source_rgb(*upper_color)
        ctx.set_line_width(width + 4)
        ctx.move_to(x0, y0)
        ctx.line_to(mx, my)
        ctx.stroke()
    if tip_color is not None:
        ellipse(ctx, ex, ey, tip_r, tip_r)
        fill_stroke(ctx, tip_color, outline_w)
    return ex, ey


def _shoe(ctx, x, y, side_dir, pal, lw):
    ctx.save()
    ctx.translate(x, y)
    ellipse(ctx, side_dir * 6, 2, 19, 11)
    fill_stroke(ctx, pal["shoe"], lw)
    ctx.move_to(side_dir * 6 - 17, 7)
    ctx.line_to(side_dir * 6 + 17, 7)
    ctx.set_source_rgb(*pal["sole"])
    ctx.set_line_width(3)
    ctx.stroke()
    ctx.restore()


def draw_kid(ctx, who, x, y, scale, pose, t=0.0):
    p = dict(KID_DEFAULT)
    p.update(pose or {})
    pal = LULU if who == "lulu" else TIMO
    lw = 3.6
    ctx.save()
    ctx.translate(x, y)
    shadow(ctx, 0, 2, 62 * scale, 0.16)
    ctx.scale(scale * p["facing"], scale)
    ctx.translate(0, -p["bob"])
    ctx.scale(1 / math.sqrt(p["squash"]), p["squash"])
    ctx.rotate(p["lean"])

    # legs (hips at y=-72)
    for side, ang in ((-1, p["leg_l"]), (1, p["leg_r"])):
        hx = side * 15
        if who == "lulu":
            ex, ey = _limb(ctx, hx, -74, ang * side, 58, 22, pal["pants"], lw, side)
        else:
            _limb(ctx, hx, -74, ang * side, 58, 15, SKIN, lw, side)
            # shorts cuff
            cx = hx + math.sin(ang * side) * side * 14
            cy = -74 + math.cos(ang * side) * 14
            ctx.set_source_rgb(*OUT)
            ctx.set_line_width(26)
            ctx.move_to(hx, -80)
            ctx.line_to(cx, cy)
            ctx.stroke()
            ctx.set_source_rgb(*pal["pants"])
            ctx.set_line_width(19)
            ctx.move_to(hx, -80)
            ctx.line_to(cx, cy)
            ctx.stroke()
            ex = hx + math.sin(ang * side) * side * 58
            ey = -74 + math.cos(ang * side) * 58
        _shoe(ctx, ex, ey - 2, 1, pal, lw)

    # back arm (left, screen-left when facing right)
    def arm(side, ang):
        sx, sy = side * 33, -146
        ex = sx + math.sin(ang) * side * 60
        ey = sy + math.cos(ang) * 60
        _limb(ctx, sx, sy, ang, 60, 15, SKIN, lw, side)
        # sleeve
        mx = sx + math.sin(ang) * side * 22
        my = sy + math.cos(ang) * 22
        ctx.set_source_rgb(*OUT)
        ctx.set_line_width(29)
        ctx.move_to(sx, sy)
        ctx.line_to(mx, my)
        ctx.stroke()
        ctx.set_source_rgb(*pal["shirt"])
        ctx.set_line_width(22)
        ctx.move_to(sx, sy)
        ctx.line_to(mx, my)
        ctx.stroke()
        ellipse(ctx, ex, ey, 10, 10)
        fill_stroke(ctx, SKIN, lw)

    arm(-1, p["arm_l"])

    # torso
    if who == "lulu":
        rrect(ctx, -38, -160, 76, 60, 22)
        fill_stroke(ctx, pal["shirt"], lw)
        # overalls
        ctx.move_to(-26, -132)
        ctx.line_to(26, -132)
        ctx.line_to(30, -96)
        ctx.curve_to(36, -78, 30, -70, 26, -66)
        ctx.line_to(-26, -66)
        ctx.curve_to(-30, -70, -36, -78, -30, -96)
        ctx.close_path()
        fill_stroke(ctx, pal["pants"], lw)
        for s in (-1, 1):  # straps + buttons
            ctx.move_to(s * 20, -132)
            ctx.line_to(s * 30, -158)
            ctx.set_source_rgb(*pal["pants_sh"])
            ctx.set_line_width(8)
            ctx.stroke()
            ellipse(ctx, s * 18, -126, 4.5, 4.5)
            fill_stroke(ctx, pal["logo"], 2)
        # pocket
        rrect(ctx, -12, -120, 24, 18, 5)
        fill_stroke(ctx, pal["pants_sh"], 2.5)
        # little yellow bird logo on the tee
        ellipse(ctx, 0, -146, 7, 6)
        fill_stroke(ctx, pal["logo"], 2)
        ctx.move_to(6, -146)
        ctx.line_to(10, -144)
        ctx.line_to(6, -142)
        ctx.set_source_rgb(*ZAQ["beak"])
        ctx.fill()
    else:
        # hood behind neck
        ellipse(ctx, 0, -160, 40, 14)
        fill_stroke(ctx, pal["shirt_sh"], lw)
        rrect(ctx, -40, -162, 80, 92, 26)
        fill_stroke(ctx, pal["shirt"], lw)
        rrect(ctx, -24, -112, 48, 24, 8)  # kangaroo pocket
        fill_stroke(ctx, pal["shirt_sh"], 2.5)
        for s in (-1, 1):  # drawstrings
            ctx.move_to(s * 9, -158)
            ctx.line_to(s * 11 + math.sin(t * 6 + s) * 2, -132)
            ctx.set_source_rgb(1, 1, 1)
            ctx.set_line_width(3)
            ctx.stroke()
        ctx.move_to(-40, -86)
        ctx.line_to(40, -86)
        ctx.set_source_rgb(*pal["shirt_sh"])
        ctx.set_line_width(5)
        ctx.stroke()

    arm(1, p["arm_r"])

    # head
    ctx.save()
    ctx.translate(0, -168)
    ctx.rotate(p["head_tilt"])
    ctx.translate(0, -50)
    hs = p["hair_sway"]
    if who == "lulu":
        # back hair: a wavy bob
        ctx.move_to(-80, -10)
        ctx.curve_to(-86, -80, 86, -80, 80, -10)
        ctx.curve_to(84 + hs * 3, 10, 82 + hs * 4, 28, 78 + hs * 5, 40)
        for i in range(5):
            x0 = 78 - i * 31.2
            ctx.curve_to(x0 - 6 + hs * 5, 54, x0 - 24 + hs * 5, 54, x0 - 31.2 + hs * 5, 40)
        ctx.curve_to(-82 + hs * 4, 28, -84 + hs * 3, 10, -80, -10)
        ctx.close_path()
        fill_stroke(ctx, pal["hair"], lw)
    # face
    ellipse(ctx, 0, 0, 70, 64)
    fill_stroke(ctx, SKIN, lw)
    # ears
    for s in (-1, 1):
        ellipse(ctx, s * 68, 6, 10, 13)
        fill_stroke(ctx, SKIN, lw)
    # eyes / features
    ex_off, ey_off = 27, 6
    brow_up = p["brows"] * 8 + (10 if p["mood"] == "surprised" else 0)
    for s in (-1, 1):
        eye(ctx, s * ex_off, ey_off, 17, 21, pal["iris"], p["blink"], p["look"], p["mood"])
        bt = p["brow_tilt"] * 9  # worry: inner ends up, outer ends down
        y_l = ey_off - 30 - brow_up + (4 if s * p["brows"] < -0.5 else 0) + (bt * 0.5 if s < 0 else -bt)
        y_r = ey_off - 31 - brow_up + (-bt if s < 0 else bt * 0.5)
        ctx.move_to(s * ex_off - 12, y_l)
        ctx.curve_to(s * ex_off - 4, ey_off - 36 - brow_up + (y_l - (ey_off - 30 - brow_up)) * 0.6,
                     s * ex_off + 4, ey_off - 36 - brow_up + (y_r - (ey_off - 31 - brow_up)) * 0.6,
                     s * ex_off + 12, y_r)
        ctx.set_source_rgb(*pal["hair"])
        ctx.set_line_width(4)
        ctx.stroke()
    for s in (-1, 1):
        blush(ctx, s * 44, 30, 15)
    mouth(ctx, 0, 34, 24, p["mouth_open"], p["mouth_shape"])
    # front hair
    if who == "lulu":
        ctx.move_to(-74, 8)
        ctx.curve_to(-82, -74, 82, -74, 74, 8)
        ctx.curve_to(66, -14, 54, -26, 44, -30)
        ctx.curve_to(36, -16, 22, -20, 18, -30)
        ctx.curve_to(8, -16, -10, -18, -14, -30)
        ctx.curve_to(-24, -16, -40, -18, -44, -30)
        ctx.curve_to(-56, -24, -66, -10, -74, 8)
        ctx.close_path()
        fill_stroke(ctx, pal["hair"], lw)
        ctx.move_to(-30, -52)
        ctx.curve_to(-10, -60, 14, -60, 30, -52)
        ctx.set_source_rgb(*pal["hair_hi"])
        ctx.set_line_width(5)
        ctx.stroke()
        star(ctx, 50, -44, 15, rot=-math.pi / 2 + 0.3 + hs * 0.2)
        fill_stroke(ctx, pal["clip"], 3)
    else:
        # spiky hair
        pts = [(-74, 4), (-80, -30), (-92, -40), (-70, -52), (-74, -82), (-48, -70), (-36, -102), (-16, -78),
               (4, -108), (16, -80), (40, -100), (44, -72), (72, -84), (66, -54), (90, -44), (74, -26), (74, 4)]
        ctx.move_to(*pts[0])
        for (px, py) in pts[1:]:
            ctx.line_to(px + hs * (abs(py) / 25), py)
        ctx.curve_to(58, -26, 36, -30, 22, -24)
        ctx.line_to(14, -38)
        ctx.line_to(2, -22)
        ctx.line_to(-12, -36)
        ctx.line_to(-24, -22)
        ctx.curve_to(-44, -30, -64, -24, -74, 4)
        ctx.close_path()
        fill_stroke(ctx, pal["hair"], lw)
        ctx.move_to(-20, -70)
        ctx.line_to(-6, -86)
        ctx.move_to(22, -74)
        ctx.line_to(34, -88)
        ctx.set_source_rgb(*pal["hair_hi"])
        ctx.set_line_width(4)
        ctx.stroke()
    ctx.restore()
    ctx.restore()


ZAQ_DEFAULT = dict(bob=0.0, squash=1.0, lean=0.0, blink=0.0, look=(0.0, 0.0), mood="happy", beak_open=0.0,
                   wing_l=0.2, wing_r=0.2, facing=1, tuft=0.0, scarf_wave=0.0, feet=0.0, flat=0.0, tail=0.0, tail_wag=0.0, sad=0.0)


def draw_zaqzouq(ctx, x, y, scale, pose, t=0.0):
    p = dict(ZAQ_DEFAULT)
    p.update(pose or {})
    lw = 3.6
    ctx.save()
    ctx.translate(x, y)
    shadow(ctx, 0, 2, 50 * scale * (1 + p["flat"] * 0.5), 0.16)
    ctx.scale(scale * p["facing"], scale)
    # feet follow the body when it leaves the ground; while he ducks below the ground line (bob < -20) they hide with him
    for s in ((-1, 1) if p["bob"] > -20 else ()):
        fx = s * 18 + (p["feet"] * s * 6)
        ctx.save()
        ctx.translate(fx, -4 - max(0.0, p["bob"]))
        for a in (-0.5, 0, 0.5):
            ctx.move_to(0, -6)
            ctx.line_to(math.sin(a) * 13, 3)
        ctx.set_source_rgb(*OUT)
        ctx.set_line_width(8)
        ctx.set_line_cap(1)
        ctx.stroke()
        for a in (-0.5, 0, 0.5):
            ctx.move_to(0, -6)
            ctx.line_to(math.sin(a) * 13, 3)
        ctx.set_source_rgb(*ZAQ["feet"])
        ctx.set_line_width(4.5)
        ctx.stroke()
        ctx.restore()
    ctx.translate(0, -8 - p["bob"])
    sq = p["squash"] * (1 - 0.55 * p["flat"])
    ctx.scale(1 / math.sqrt(sq), sq)
    ctx.rotate(p["lean"])
    cy = -58
    if p["tail"] > 0:  # small tail feathers on the back (episodes that need them set tail > 0)
        ctx.save()
        ctx.translate(-50, cy + 26)
        ctx.rotate(-0.35 + p["tail_wag"])
        ctx.scale(p["tail"], p["tail"])
        for a, h in ((-0.55, 26), (-0.1, 32), (0.35, 24)):
            ctx.save()
            ctx.rotate(-math.pi / 2 - 0.9 + a)
            ctx.move_to(0, -6)
            ctx.curve_to(h * 0.5, -10, h, -4, h, 0)
            ctx.curve_to(h, 4, h * 0.5, 10, 0, 6)
            ctx.close_path()
            fill_stroke(ctx, ZAQ["body_sh"], 3)
            ctx.restore()
        ctx.restore()
    # wings behind body edges
    for s, ang in ((-1, p["wing_l"]), (1, p["wing_r"])):
        ctx.save()
        ctx.translate(s * 50, cy + 8)
        ctx.rotate(-s * ang)
        ctx.move_to(0, -14)
        ctx.curve_to(s * 34, -18, s * 40, 14, s * 8, 22)
        ctx.curve_to(s * 4, 10, 0, 0, 0, -14)
        ctx.close_path()
        fill_stroke(ctx, ZAQ["body_sh"], lw)
        ctx.restore()
    # body
    ellipse(ctx, 0, cy, 58, 58)
    fill_stroke(ctx, ZAQ["body"], lw)
    ctx.save()
    ellipse(ctx, 0, cy, 58, 58)
    ctx.clip()
    ellipse(ctx, 10, cy + 40, 70, 34)
    ctx.set_source_rgba(*ZAQ["body_sh"], 0.55)
    ctx.fill()
    ellipse(ctx, -20, cy - 30, 22, 14)
    ctx.set_source_rgba(*ZAQ["body_hi"], 0.9)
    ctx.fill()
    ctx.restore()
    # head tuft (secondary motion)
    ctx.save()
    ctx.translate(0, cy - 56)
    ctx.rotate(p["tuft"])
    for a, h in ((-0.45, 20), (0.0, 28), (0.45, 18)):
        ctx.save()
        ctx.rotate(a)
        ctx.move_to(-5, 4)
        ctx.curve_to(-8, -h * 0.6, 6, -h, 4, -h)
        ctx.curve_to(8, -h * 0.5, 6, 0, 5, 4)
        ctx.close_path()
        fill_stroke(ctx, ZAQ["body"], 3)
        ctx.restore()
    ctx.restore()
    # eyes, blush, beak
    for s in (-1, 1):
        eye(ctx, s * 21, cy - 14, 13, 17, ZAQ["iris"], p["blink"], p["look"], p["mood"], lw=3.2)
        blush(ctx, s * 38, cy + 6, 11)
    if p["sad"] > 0.02:  # worried brows: inner ends lifted
        k = p["sad"]
        for s in (-1, 1):
            ctx.move_to(s * 34, cy - 33 + 4 * k)
            ctx.curve_to(s * 27, cy - 36, s * 17, cy - 40 - 8 * k, s * 9, cy - 40 - 14 * k)
            ctx.set_source_rgba(*OUT, min(1, k * 2))
            ctx.set_line_width(3.6)
            ctx.set_line_cap(1)
            ctx.stroke()
    bo = p["beak_open"]
    ctx.move_to(-10, cy + 2)
    ctx.line_to(10, cy + 2)
    ctx.line_to(0, cy + 14 - bo * 3)
    ctx.close_path()
    fill_stroke(ctx, ZAQ["beak"], 3)
    if bo > 0.05:
        ctx.move_to(-8, cy + 6 + bo * 8)
        ctx.line_to(8, cy + 6 + bo * 8)
        ctx.line_to(0, cy + 13 + bo * 10)
        ctx.close_path()
        fill_stroke(ctx, hexc("#E36A00"), 3)
    # scarf: band + hanging tail
    ctx.save()
    ellipse(ctx, 0, cy, 58, 58)
    ctx.clip()
    ctx.move_to(-62, cy + 22)
    ctx.curve_to(-20, cy + 40, 20, cy + 40, 62, cy + 22)
    ctx.line_to(62, cy + 38)
    ctx.curve_to(20, cy + 56, -20, cy + 56, -62, cy + 38)
    ctx.close_path()
    fill_stroke(ctx, ZAQ["scarf"], lw)
    ctx.restore()
    w = p["scarf_wave"]
    ctx.move_to(24, cy + 40)
    ctx.curve_to(32 + w * 6, cy + 52, 30 + w * 10, cy + 60, 40 + w * 14, cy + 68)
    ctx.line_to(52 + w * 14, cy + 60)
    ctx.curve_to(44 + w * 9, cy + 54, 46 + w * 6, cy + 48, 40, cy + 36)
    ctx.close_path()
    fill_stroke(ctx, ZAQ["scarf_sh"], 3)
    ctx.restore()


def draw_ball(ctx, x, y, r, rot):
    ctx.save()
    ctx.translate(x, y)
    ctx.rotate(rot)
    cols = [hexc("#FF4D4D"), hexc("#FFFFFF"), hexc("#3D8BFF"), hexc("#FFFFFF"), hexc("#FFD23F"), hexc("#FFFFFF")]
    for i, c in enumerate(cols):
        ctx.move_to(0, 0)
        ctx.arc(0, 0, r, i * math.pi / 3, (i + 1) * math.pi / 3)
        ctx.close_path()
        ctx.set_source_rgb(*c)
        ctx.fill()
    ctx.arc(0, 0, r, 0, 2 * math.pi)
    ctx.set_source_rgb(*OUT)
    ctx.set_line_width(3.5)
    ctx.stroke()
    ellipse(ctx, -r * 0.35, -r * 0.4, r * 0.25, r * 0.15)
    ctx.set_source_rgba(1, 1, 1, 0.7)
    ctx.fill()
    ctx.restore()


def dizzy_stars(ctx, x, y, r, t):
    for i in range(3):
        a = t * 5 + i * 2 * math.pi / 3
        sx, sy = x + math.cos(a) * r, y + math.sin(a) * r * 0.35
        star(ctx, sx, sy, 10, rot=t * 4 + i)
        fill_stroke(ctx, hexc("#FFE14D"), 2.5)
