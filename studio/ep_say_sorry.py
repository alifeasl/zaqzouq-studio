"""«زقزوق يقول آسف!» / "Zaqzouq Says Sorry!" — a short dialogue episode (~54 s).

Story, acting, camera and sound are hand-timed here; the characters are the fixed rigs from characters.py and the
set is the shared Garden. Output goes to out/say-sorry/ so earlier episodes are never touched.

usage: python ep_say_sorry.py frames 0.5 3 6 ...   # preview stills (contact sheet)
       python ep_say_sorry.py render [--fast]       # picture + sound -> out/say-sorry/say-sorry.mp4
"""
import json
import math
import os
import subprocess
import sys

import cairo
import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from core import seg, ease_in_out, ease_out_back, blink_at, clamp, lerp, fill_stroke, hexc, rrect, star, OUT  # noqa: E402
from characters import draw_kid, draw_zaqzouq, draw_ball  # noqa: E402
from scenes import Garden, W, H  # noqa: E402

FPS = 24
GY = 622              # kids' feet line (same as the engine)
G0 = GY + 4           # where props rest
SC = 1.15             # character scale used across the channel
SLUG = "say-sorry"
TITLE_AR, TITLE_EN = "زقزوق يقول آسف!", "Zaqzouq Says Sorry!"
OUT_DIR = os.environ.get("ZQ_OUT", os.path.join(HERE, "out", SLUG))
VOX = os.environ.get("ZQ_VOX", os.path.join(HERE, "voices", SLUG))
FONTS = os.path.expanduser("~/.fonts")
D = json.load(open(os.path.join(VOX, "durs.json")))

# ------------------------------------------------------------------ dialogue
LINES = [  # id, who, caption parts (ar, en) — long lines are split into two captions at the sentence break
    ("z1_wait", "zaq", [("لا، لا… انتظري!", "No, no… wait!")]),
    ("l1_alone", "lulu", [("بقيتِ أنتِ فقط…", "Only you are left…")]),
    ("z2_sorry", "zaq", [("أنا آسف يا لولو.", "I'm sorry, Lulu."), ("ركلتُ الكرة قريبًا من برجكِ.", "I kicked the ball too close to your tower.")]),
    ("l2_sad", "lulu", [("حزنتُ حين وقع.", "I was sad when it fell."), ("أخذ مني وقتًا طويلًا.", "It took me a long time.")]),
    ("z3_help", "zaq", [("هل أساعدكِ في بنائه من جديد؟", "Can I help you build it again?")]),
    ("l3_yes", "lulu", [("نعم! نضع الكبير أولًا.", "Yes! The big one goes first.")]),
    ("z4_where", "zaq", [("أين المكعّب الأصفر؟", "Where is the yellow block?")]),
    ("l4_found", "lulu", [("وجدتُه!", "Found it!")]),
    ("z5_there", "zaq", [("وهذه المرّة… نلعب هناك!", "And this time… we play over there!")]),
    ("l5_pass", "lulu", [("مرّرها إليّ!", "Pass it to me!")]),
]

# ------------------------------------------------------------------ timeline (seconds); dialogue lengths drive the rest
T = {}
T["kick"], T["run"], T["z1"], T["hit"] = 0.8, 1.6, 2.0, 4.3
T["hat"], T["l1"] = 6.6, 8.3
T["look"] = T["l1"] + D["l1_alone"] + 0.1          # Zaqzouq's eyes go to Lulu
T["slide"] = T["look"] + 0.9                       # the hat-block slides off
T["s3"] = T["slide"] + 0.8                         # puts the ball aside
T["walk"] = T["s3"] + 0.9
T["hopon"] = T["walk"] + 1.2                       # sits on the big block, eye level with Lulu
T["z2"] = T["hopon"] + 0.55
T["l2"] = T["z2"] + D["z2_sorry"] + 0.35
T["z3"] = T["l2"] + D["l2_sad"] + 0.45
T["l3"] = T["z3"] + D["z3_help"] + 0.85            # he waits for her answer
B = T["l3"]                                       # building starts on "نعم!"
T["s5"] = B + 6.3
T["z4"] = T["s5"] + 2.3
T["point"] = T["z4"] + D["z4_where"] + 0.1
T["spin1"] = T["point"] + 0.5
T["spin2"] = T["spin1"] + 0.45 + 0.55
T["laugh"] = T["spin2"] + 0.3
T["grab"] = T["laugh"] + 1.2
T["l4"] = T["grab"] + 0.5
T["s6"] = T["l4"] + D["l4_found"] + 0.15
T["place"] = T["s6"] + 1.0                         # Zaqzouq hops up with the last block
T["flag"] = T["place"] + 0.75
T["ball"] = T["flag"] + 0.75
T["z5"] = T["ball"] + 0.75
T["runr"] = T["z5"] + D["z5_there"] - 0.4
T["l5"] = T["runr"] + 0.8
T["pass"] = T["l5"] + D["l5_pass"] + 0.15
T["end"] = T["pass"] + 1.7
DUR = T["end"]
SAY = {"z1_wait": T["z1"], "l1_alone": T["l1"], "z2_sorry": T["z2"], "l2_sad": T["l2"], "z3_help": T["z3"],
       "l3_yes": T["l3"], "z4_where": T["z4"], "l4_found": T["l4"], "z5_there": T["z5"], "l5_pass": T["l5"]}


def K(t, keys):
    """Keyframes [(t, value[, ease])]; value may be a number or tuple. Ease applies on the way into that key."""
    if t <= keys[0][0]:
        return keys[0][1]
    for a, b in zip(keys, keys[1:]):
        if t < b[0]:
            e = b[2] if len(b) > 2 else ease_in_out
            u = e(seg(t, a[0], b[0]))
            if isinstance(a[1], tuple):
                return tuple(lerp(x, y, u) for x, y in zip(a[1], b[1]))
            return lerp(a[1], b[1], u)
    return keys[-1][1]


LIN = (lambda u: u)


def env(name, t):
    """Mouth opening (0..1) from the real voice track (RMS at 48 frames/s)."""
    t0 = SAY[name]
    e = ENV[name]
    i = int((t - t0) * 48)
    if i < 0 or i >= len(e):
        return 0.0
    return float(e[i])


def talk(who, t):
    return max((env(n, t) for n, w, _ in LINES if w == who), default=0.0)


def load_envelopes():
    out = {}
    for n, _, _ in LINES:
        y, sr = sf.read(os.path.join(VOX, n + ".wav"))
        hop = sr // 48
        frames = len(y) // hop + 1
        r = np.array([np.sqrt(np.mean(y[k * hop:(k + 1) * hop] ** 2) + 1e-12) for k in range(frames)])
        r = r / (np.percentile(r, 95) + 1e-9)
        r = np.clip((r - 0.12) / 0.88, 0, 1)
        r = np.convolve(r, np.ones(3) / 3, mode="same")  # smooth so the mouth doesn't flicker
        out[n] = r
    return out


ENV = load_envelopes()

# ------------------------------------------------------------------ props
TX = 595
BLK = dict(red=dict(w=64, h=50, col="#FF5A5A", sh="#D93C3C"), blue=dict(w=56, h=44, col="#4DA3FF", sh="#2F7FD6"),
           green=dict(w=50, h=40, col="#5CC85C", sh="#3E9E3E"), purple=dict(w=44, h=36, col="#A47BFF", sh="#7D55DB"),
           yellow=dict(w=38, h=32, col="#FFC21A", sh="#E39A00"))
ORDER = ["red", "blue", "green", "purple", "yellow"]


def stack_cy(name):
    y = G0
    for n in ORDER:
        if n == name:
            return y - BLK[n]["h"] / 2
        y -= BLK[n]["h"]


TOWER_TOP = G0 - sum(BLK[n]["h"] for n in ORDER)


def rest_cy(name, rot):
    b = BLK[name]
    side = abs(math.sin(rot)) > 0.7
    return G0 - (b["w"] if side else b["h"]) / 2


def draw_block(ctx, name, cx, cy, rot, sq=1.0):
    b = BLK[name]
    w, h = b["w"], b["h"]
    ctx.save()
    ctx.translate(cx, cy + h / 2)
    ctx.scale(1 / math.sqrt(sq), sq)
    ctx.translate(0, -h / 2)
    ctx.rotate(rot)
    rrect(ctx, -w / 2, -h / 2, w, h, 7)
    fill_stroke(ctx, hexc(b["col"]), 3.4)
    rrect(ctx, -w / 2 + 5, h / 2 - 11, w - 10, 6, 3)
    ctx.set_source_rgba(*hexc(b["sh"]), 0.8)
    ctx.fill()
    rrect(ctx, -w / 2 + 6, -h / 2 + 5, w * 0.35, 5, 2.5)
    ctx.set_source_rgba(1, 1, 1, 0.55)
    ctx.fill()
    if name == "yellow":
        star(ctx, 0, 1, h * 0.27, 5, 0.48)
        fill_stroke(ctx, (1, 1, 1), 2.2)
    else:
        ctx.arc(0, 1, min(w, h) * 0.16, 0, 2 * math.pi)
        ctx.set_source_rgba(1, 1, 1, 0.75)
        ctx.fill()
    ctx.restore()


def draw_flag(ctx, x, y, rot=0.0, wave=0.0, s=1.0):
    """(x, y) = bottom of the stick."""
    ctx.save()
    ctx.translate(x, y)
    ctx.rotate(rot)
    ctx.scale(s, s)
    ctx.move_to(0, 0)
    ctx.line_to(0, -62)
    ctx.set_source_rgb(*OUT)
    ctx.set_line_width(6)
    ctx.set_line_cap(1)
    ctx.stroke()
    ctx.move_to(0, 0)
    ctx.line_to(0, -62)
    ctx.set_source_rgb(*hexc("#B57A4A"))
    ctx.set_line_width(3)
    ctx.stroke()
    ctx.move_to(1, -62)
    ctx.curve_to(14, -64 + wave * 3, 26, -58 - wave * 3, 40, -52 + wave * 2)
    ctx.line_to(1, -38)
    ctx.close_path()
    fill_stroke(ctx, hexc("#FF5FA2"), 3)
    ctx.arc(1, -64, 4, 0, 2 * math.pi)
    fill_stroke(ctx, hexc("#FFD93B"), 2)
    ctx.restore()


# ------------------------------------------------------------------ rig geometry (mirrors the transforms in characters.py)
def kid_m(x, y, p):
    m = cairo.Matrix()
    m.translate(x, y)
    m.scale(SC * p.get("facing", 1), SC)
    m.translate(0, -p.get("bob", 0))
    sq = p.get("squash", 1.0)
    m.scale(1 / math.sqrt(sq), sq)
    m.rotate(p.get("lean", 0))
    return m


def kid_hand(x, p, side, y=GY):
    ang = p.get("arm_r" if side > 0 else "arm_l", 0.15)
    return kid_m(x, y, p).transform_point(side * 33 + math.sin(ang) * side * 60, -146 + math.cos(ang) * 60)


def kid_pocket(x, p, y=GY):
    return kid_m(x, y, p).transform_point(14, -98)


def zaq_m(x, y, p):
    m = cairo.Matrix()
    m.translate(x, y)
    m.scale(SC * p.get("facing", 1), SC)
    m.translate(0, -8 - p.get("bob", 0))
    sq = p.get("squash", 1.0) * (1 - 0.55 * p.get("flat", 0))
    m.scale(1 / math.sqrt(sq), sq)
    m.rotate(p.get("lean", 0))
    return m


def zaq_head(x, p, y=GY + 6):
    return zaq_m(x, y, p).transform_point(0, -118)


def zaq_tail(x, p, y=GY + 6):
    return zaq_m(x, y, p).transform_point(-80, -40)


# ------------------------------------------------------------------ characters
def run_cycle(t, t0, t1, x0, x1, period=0.28, lift=12):
    u = seg(t, t0, t1)
    x = lerp(x0, x1, ease_in_out(u) if (t1 - t0) > 1.2 else u)
    if not (t0 <= t < t1):
        return x, 0.0, 1.0, 0.0
    ph = (t - t0) / period
    f = ph % 1.0
    bob = lift * math.sin(math.pi * f)
    squash = 1.0 + 0.06 * math.cos(2 * math.pi * f)          # stretch in the air, squash on contact
    feet = 1.0 if int(ph) % 2 == 0 else -1.0
    return x, bob, squash, feet


def zaq(t):
    """Zaqzouq's world position, ground line and pose at time t."""
    p = dict(blink=blink_at(t, 2.7, 0.3), tuft=0.15 * math.sin(t * 3), scarf_wave=math.sin(t * 2.5),
             wing_l=0.2 + 0.05 * math.sin(t * 4), wing_r=0.2 + 0.05 * math.sin(t * 4 + 1),
             squash=1.0 + 0.02 * math.sin(t * 2 * math.pi * 0.8), facing=-1, look=(0.5, 0.2), mood="happy", tail=0.9)
    y = GY + 6
    x = 1040.0
    # --- scene 1: kick, realise, run, reach, skid
    if t < T["run"]:
        p["lean"] = K(t, [(0.3, 0.0), (0.72, -0.2), (0.84, 0.24, ease_out_back), (1.15, 0.0)])
        p["squash"] = K(t, [(0.3, 1.0), (0.72, 0.9), (0.84, 1.08), (1.1, 1.0)])
        p["feet"] = K(t, [(0.7, 0.0), (0.84, 1.4), (1.1, 0.0)])
        p["beak_open"] = 0.5 if 0.8 < t < 0.95 else 0.0
        p["look"] = (0.7, 0.45)
        if t > 1.3:  # eyes first...
            p["mood"], p["look"] = "surprised", (0.8, -0.2)
        if t > 1.42:  # ...then the head (tuft) ...
            p["tuft"] = 0.5 * math.exp(-6 * (t - 1.42)) * math.cos(18 * (t - 1.42))
        if t > 1.5:  # ...then the body leans in
            p["lean"] = 0.12 * seg(t, 1.5, 1.6)
    elif t < T["hit"] + 0.1:
        x, bob, sq, ft = run_cycle(t, T["run"], 4.0, 1040, 880)
        if t >= 4.0:  # skid: feet planted, body leans back, weight squashes down
            x = K(t, [(4.0, 880), (4.38, 862, ease_out_back)])
            p.update(lean=-0.26 * (1 - seg(t, 4.25, 4.4)), squash=0.88, feet=0.6)
        else:
            p.update(bob=bob, squash=sq, feet=ft, lean=0.16)
        p.update(mood="surprised", look=(0.9, 0.1), wing_r=1.55 + 0.15 * math.sin(t * 20) if t > 1.9 else 0.8,
                 wing_l=0.4 + 0.4 * math.sin(t * 22))
    else:
        x = 862.0
    # --- scene 2: watches the fall, the hat lands, looks up, hears Lulu, smile fades, hat slides off
    if T["hit"] + 0.1 <= t < T["s3"]:
        p.update(mood="surprised", look=(0.9, -0.3), squash=1.0 + 0.12 * math.exp(-5 * (t - 4.4)) * math.cos(14 * (t - 4.4)))
        if t < 5.0:  # traps the rebounding ball with his front wing
            p["wing_r"] = K(t, [(4.4, 0.3), (4.75, 1.0), (5.0, 0.5)])
        for tl in BLOCK_LAND:
            if 0 <= t - tl < 0.25:
                p["blink"] = max(p["blink"], 0.6)  # winces at every landing
        if t >= T["hat"]:
            k = t - T["hat"]
            p["squash"] = 1.0 - 0.16 * math.exp(-6 * k) * math.cos(16 * k)
            p["blink"] = 1.0 if k < 0.12 else p["blink"]
            p["look"] = (0.0, -1.0) if k > 0.4 else (0.6, 0.0)
            p["mood"] = "happy" if k > 0.7 else "surprised"
            p["wing_l"] = p["wing_r"] = 0.55 + 0.25 * math.sin(k * 6) * seg(k, 0.5, 0.8) * (1 - seg(t, T["look"] - 0.3, T["look"]))
            p["lean"] = 0.05 * math.sin(k * 5) * (1 - seg(t, T["look"], T["look"] + 0.3))
        if t >= T["look"]:  # eyes go to Lulu, then the head, then the body follows; the smile goes
            k = t - T["look"]
            p["look"] = K(k, [(0, (0.0, -1.0)), (0.18, (0.9, -0.05))])
            p["tuft"] = -0.25 * seg(k, 0.2, 0.4)
            p["lean"] = K(k, [(0.25, 0.0), (0.55, 0.1)])
            p["squash"] = K(k, [(0.4, 1.0), (0.75, 0.95)])
            p["mood"] = "happy" if k < 0.3 else "worried"
            p["sad"] = seg(k, 0.3, 0.8)
            p["wing_l"] = p["wing_r"] = K(k, [(0.3, 0.55), (0.8, 0.08)])
            if T["slide"] <= t < T["slide"] + 0.35:
                p["lean"] = 0.1 + 0.18 * math.sin(math.pi * seg(t, T["slide"], T["slide"] + 0.35))
    # --- scene 3: ball aside, walk, hop onto the big block, apologise, offer help, wait
    if T["s3"] <= t < B + 0.4:
        p.update(mood="happy", sad=1.0, blink=blink_at(t, 2.9, 0.4), look=(0.6, 0.35), wing_l=0.08, wing_r=0.08)
        u = t - T["s3"]
        if u < 0.9:  # bend, scoop the ball with both wings, lift it over and set it down behind
            p["lean"] = K(u, [(0, 0.0), (0.25, 0.35), (0.45, -0.1), (0.75, -0.25), (0.9, 0.0)])
            p["wing_l"] = p["wing_r"] = K(u, [(0, 0.1), (0.25, 1.0), (0.5, 2.4), (0.75, 2.1), (0.9, 0.2)])
            p["squash"] = K(u, [(0, 1.0), (0.25, 0.88), (0.5, 1.06), (0.9, 1.0)])
            p["look"] = (0.6, 0.6) if u < 0.3 else (-0.2, -0.8)
        elif t < T["hopon"]:
            x, bob, sq, ft = run_cycle(t, T["walk"], T["hopon"] - 0.05, 862, 610, period=0.34, lift=7)
            p.update(bob=bob, squash=sq, feet=ft, lean=0.06, look=(0.8, 0.1))
        else:
            k = t - T["hopon"]
            x = K(k, [(0, 610.0), (0.32, 540.0, LIN)])
            topy = G0 - BLK["red"]["w"] + 6  # the big block lies on its side
            if k < 0.32:
                y = lerp(GY + 6, topy, seg(k, 0, 0.32))
                p["bob"] = 60 * 4 * seg(k, 0, 0.32) * (1 - seg(k, 0, 0.32))
                p["squash"] = 1.1
            else:
                y = topy
                p["squash"] = 1.0 - 0.16 * math.exp(-7 * (k - 0.32)) * math.cos(15 * (k - 0.32))
            p["look"] = (0.85, 0.05)
            sp = talk("zaq", t)
            if T["z2"] <= t < T["l2"]:  # apology: soft, wings folded in front, small lean toward her
                p.update(lean=0.08 + 0.03 * math.sin(t * 2), wing_l=0.02, wing_r=-0.05 + 0.15 * sp, sad=1.0)
            elif T["l2"] <= t < T["z3"]:  # listens: beak closed, a slow nod at the end
                p.update(lean=0.05 + 0.06 * math.sin(math.pi * seg(t, T["z3"] - 0.9, T["z3"] - 0.4)), sad=1.0)
            elif T["z3"] <= t < B:  # offers to help: hopeful, front wing opens toward the blocks
                p.update(sad=lerp(1.0, 0.2, seg(t, T["z3"], T["z3"] + 1.2)), lean=0.06,
                         wing_r=K(t, [(T["z3"] + 0.6, 0.1), (T["z3"] + 1.2, 1.1), (T["z3"] + 2.6, 0.9), (T["z3"] + 3.3, 0.2)]))
                if t > T["z3"] + D["z3_help"]:  # waits: still, eyes on her
                    p.update(blink=blink_at(t, 1.6, 0.1), look=(0.9, 0.0))
            else:
                y = topy
        if t >= B:  # "نعم!" — he hops off the block to make room
            k = t - B
            x = K(k, [(0.2, 540.0), (0.6, 640.0, LIN)])
            yy = G0 - BLK["red"]["w"] + 6
            y = lerp(yy, GY + 6, seg(k, 0.2, 0.6))
            p.update(bob=50 * 4 * seg(k, 0.2, 0.6) * (1 - seg(k, 0.2, 0.6)), sad=0.0, mood="happy", look=(0.6, -0.3))
            if k >= 0.6:
                p["squash"] = 1.0 - 0.15 * math.exp(-7 * (k - 0.6)) * math.cos(15 * (k - 0.6))
    # --- scene 4: building together
    if B + 0.4 <= t < T["s5"]:
        p.update(mood="happy", look=(0.7, -0.2), facing=-1)
        x = 640.0
        k = t - B
        # blue: lift (0.9-1.3), carry up (1.3-1.6), hold up for Lulu (1.6-2.75)
        if 0.9 <= k < 1.3:
            x = 668 + 0 * k
            p.update(lean=0.35 * math.sin(math.pi * seg(k, 0.9, 1.3)), squash=0.92)
        if 0.9 <= k < 2.8:
            x = K(k, [(0.9, 640.0), (1.1, 668.0), (1.4, 668.0), (1.7, 680.0)])
            p["wing_l"] = p["wing_r"] = K(k, [(1.1, 0.3), (1.35, 2.6), (2.7, 2.6), (2.9, 0.4)])
            p["look"] = (0.5, -0.9)
        # green: walk (2.8-3.1), lift (3.1-3.4), hop and place (3.6-4.3) while Lulu holds the tower
        if 2.8 <= k < 4.6:
            x = K(k, [(2.8, 680.0), (3.1, 712.0), (3.5, 712.0), (3.65, 700.0), (4.25, 662.0, LIN), (4.5, 668.0)])
            p["wing_l"] = p["wing_r"] = K(k, [(3.1, 0.3), (3.35, 2.6), (4.15, 2.7), (4.35, 0.6)])
            if 3.65 <= k < 4.25:
                v = seg(k, 3.65, 4.25)
                p["bob"] = 95 * 4 * v * (1 - v)
                p["squash"] = 1.08
            elif k >= 4.25:
                p["squash"] = 1.0 - 0.16 * math.exp(-7 * (k - 4.25)) * math.cos(15 * (k - 4.25))
            p["look"] = (0.6, -0.8)
        # purple: walk (4.6-4.9), lift (4.9-5.2), carry back (5.2-5.5), hold up for Lulu (5.5-5.75)
        if 4.6 <= k:
            x = K(k, [(4.6, 668.0), (4.9, 750.0), (5.2, 750.0), (5.55, 680.0)])
            p["wing_l"] = p["wing_r"] = K(k, [(4.9, 0.3), (5.15, 2.6), (5.75, 2.6), (5.95, 0.3)])
            p["look"] = (0.5, -0.9) if k > 5.2 else (0.6, 0.5)
        if 4.6 <= k < 5.55 or 2.8 <= k < 3.1 or 0.6 <= k < 0.9:
            _, bob, sq, ft = run_cycle(t, t - 0.01, t + 1, 0, 0, period=0.3, lift=6)
            ph = ((t - B) / 0.3) % 1.0
            p.update(bob=6 * math.sin(math.pi * ph), feet=1 if int((t - B) / 0.3) % 2 else -1)
    # --- scene 5: the yellow block sticks to his tail
    if T["s5"] <= t < T["s6"]:
        k = t - T["s5"]
        p.update(mood="happy", look=(0.8, 0.6), facing=-1)
        x = K(k, [(0.0, 680.0), (0.7, 872.0, LIN), (1.6, 872.0), (2.1, 862.0, LIN)])
        if k < 0.7 or 1.6 <= k < 2.1:
            ph = (k / 0.3) % 1.0
            p.update(bob=6 * math.sin(math.pi * ph), feet=1 if int(k / 0.3) % 2 else -1, lean=0.08)
        if 0.7 <= k < 1.6:  # crouches to look on the ground in front; the tail dips onto the block behind him
            c = math.sin(math.pi * seg(k, 0.7, 1.6))
            p.update(squash=1 - 0.2 * c, lean=0.12 * c, look=(0.7, 0.9))
        if k >= 2.1:  # turns to face the open field to search there
            f = K(k, [(2.1, -1.0), (2.4, 1.0)])
            p["facing"] = f
            p["look"] = (0.6, 0.0)
        if t >= T["z4"]:  # "أين؟" — looks around, little shrug
            kk = t - T["z4"]
            p["look"] = (0.8 * math.sin(kk * 2.6), -0.1)
            p["wing_l"] = p["wing_r"] = 0.6 + 0.5 * math.sin(math.pi * seg(kk, 0.6, 1.6))
            p["mood"] = "surprised" if kk > 1.2 else "happy"
        if t >= T["spin1"]:  # turn to look behind: the block whips round with the tail
            p["facing"] = K(t, [(T["spin1"], 1.0), (T["spin1"] + 0.45, -1.0)])
            p["look"] = (0.4, 0.8)
            p["tail_wag"] = 0.6 * math.sin(math.pi * seg(t, T["spin1"], T["spin1"] + 0.45))
            p["mood"] = "surprised"
        if t >= T["spin1"] + 0.45:  # the pause: nothing there?
            p["blink"] = blink_at(t, 0.5, 0.1) if t < T["spin2"] else p["blink"]
        if t >= T["spin2"]:  # faster the other way
            p["facing"] = K(t, [(T["spin2"], -1.0), (T["spin2"] + 0.25, 1.0)])
            p["tail_wag"] = -0.7 * math.sin(math.pi * seg(t, T["spin2"], T["spin2"] + 0.25))
            p["squash"] = 1 + 0.1 * math.exp(-6 * (t - T["spin2"] - 0.25)) * math.cos(16 * (t - T["spin2"])) if t > T["spin2"] + 0.25 else 1.0
            p["look"] = (0.2, 0.6)
        if t >= T["laugh"]:
            p["mood"] = "happy"
            p["look"] = (-0.7, 0.0)  # looks over at laughing Lulu, puzzled
            p["lean"] = -0.08
        if t >= T["grab"]:
            p["look"] = (-0.9, 0.3)
            p["tail_wag"] = 0.4 * math.exp(-6 * (t - T["grab"] - 0.3)) * math.sin(20 * (t - T["grab"])) if t > T["grab"] + 0.3 else 0
        if t >= T["l4"]:
            p.update(mood="laugh", look=(-0.7, -0.3))
    # --- scene 6: last block, flag, ball, point to open space, pass
    if t >= T["s6"]:
        k = t - T["s6"]
        p.update(mood="happy")
        x = K(k, [(0.0, 862.0), (0.55, 700.0, LIN)])
        p["facing"] = K(k, [(0.0, 1.0), (0.3, -1.0)])
        p["look"] = (0.6, -0.4)
        if k < 0.55:
            p.update(bob=6 * math.sin(math.pi * ((k / 0.28) % 1.0)), feet=1 if int(k / 0.28) % 2 else -1)
        p["wing_l"] = p["wing_r"] = K(k, [(0.1, 0.3), (0.35, 2.6), (1.55, 2.7), (1.75, 0.4)])
        if k >= 1.0:  # hop up and set the last block on top
            x = K(k, [(1.0, 700.0), (1.55, 655.0, LIN), (1.8, 672.0)])
            v = seg(k, 1.0, 1.55)
            p["bob"] = 100 * 4 * v * (1 - v) if k < 1.55 else 0
            p["squash"] = 1.08 if k < 1.55 else 1 - 0.16 * math.exp(-7 * (k - 1.55)) * math.cos(15 * (k - 1.55))
            p["look"] = (0.4, -0.9) if k < 1.6 else (-0.3, -0.6)
    if t >= T["ball"]:
        k = t - T["ball"]
        x = K(k, [(0.0, 672.0), (0.75, 940.0, LIN)])
        p["facing"] = K(k, [(0.0, -1.0), (0.25, 1.0)])
        if k < 0.65:
            p.update(bob=6 * math.sin(math.pi * ((k / 0.26) % 1.0)), feet=1 if int(k / 0.26) % 2 else -1, look=(0.7, 0.6))
        p["wing_l"] = p["wing_r"] = K(k, [(0.6, 0.2), (0.75, 1.4)])  # holds the ball in front
        if t >= T["z5"]:  # points with his front wing to the open space, far from the tower
            kk = t - T["z5"]
            p["wing_r"] = K(kk, [(0.9, 0.3), (1.15, 1.0, ease_out_back), (2.5, 1.0), (2.8, 0.3)]) + 0.06 * math.sin(kk * 14) * seg(kk, 1.15, 1.3) * (1 - seg(kk, 2.4, 2.5))
            p["wing_l"] = 0.3
            p["look"] = (0.95, -0.25) if kk > 1.0 else (-0.6, 0.0)
            p["lean"] = 0.14 * math.sin(math.pi * seg(kk, 1.0, 2.6))
        if t >= T["pass"] - 0.6:
            kk = t - (T["pass"] - 0.6)
            p["wing_l"] = p["wing_r"] = K(kk, [(0.0, 1.4), (0.2, 0.3)])
            p["lean"] = K(kk, [(0.15, 0.0), (0.45, -0.18), (0.6, 0.24, ease_out_back), (0.9, 0.0)])
            p["feet"] = K(kk, [(0.45, 0.0), (0.6, 1.4), (0.9, 0.0)])
            p["look"] = (0.9, 0.2)
            if kk > 1.2:
                p.update(mood="laugh", wing_l=1.6 + 0.3 * math.sin(t * 14), wing_r=1.6 + 0.3 * math.sin(t * 14 + 1))
    f = p.get("facing", -1)  # turning: the body narrows but never vanishes; it flips side at the middle of the turn
    p["facing"] = (1 if f >= 0 else -1) * max(abs(f), 0.4)
    # beak follows his own voice; closed while listening
    sp = talk("zaq", t)
    if sp > 0.02:
        p["beak_open"] = max(p.get("beak_open", 0), 0.15 + 0.85 * sp)
    return x, y, p


def lulu(t):
    p = dict(blink=blink_at(t, 3.1, 1.1), look=(0.6, 0), facing=1, mood="happy",
             bob=2.0 * math.sin(t * 2 * math.pi * 0.9), arm_l=0.2, arm_r=0.25, mouth_shape="smile")
    x = 505.0
    # --- scene 1: reaching up to plant the flag, on tiptoe
    if t < T["hit"] + 0.03:
        p.update(arm_r=K(t, [(0.0, 1.75), (1.2, 1.95), (2.6, 2.05), (4.2, 2.12)]), arm_l=-0.45, lean=0.12,
                 bob=6 + 1.5 * math.sin(t * 5), look=(0.55, -0.85), mouth_shape="o", mouth_open=0.1,
                 head_tilt=-0.08, brows=0.3)
    # --- scene 2: flinches back, watches the fall, then looks at the flag in her hand
    elif t < T["s3"] + 0.2:
        k = t - T["hit"]
        p["mood"] = "surprised" if k > 0.03 else "happy"                         # eyes first
        p["head_tilt"] = K(k, [(0.06, 0.0), (0.2, -0.16), (1.2, -0.05)])        # then head
        x = K(k, [(0.15, 505.0), (0.75, 360.0)])                                 # then body: two quick steps back
        if 0.15 <= k < 0.75:
            ph = ((k - 0.15) / 0.3) % 1.0
            p.update(leg_l=0.35 * math.sin(2 * math.pi * ph), leg_r=-0.35 * math.sin(2 * math.pi * ph),
                     bob=5 * abs(math.sin(math.pi * ph)), lean=-0.1)
        p["arm_r"] = K(k, [(0.05, 2.12), (0.35, 0.95)])
        p["arm_l"] = K(k, [(0.05, -0.45), (0.35, 0.6), (1.0, 0.3)])
        p["look"] = (0.8, K(t, [(4.6, -0.6), (5.8, 0.6), (6.6, 0.2)]))
        p["mouth_shape"], p["mouth_open"] = "o", 0.35 * (1 - seg(t, 5.4, 6.0))
        if t >= T["hat"]:
            p["look"] = (0.9, -0.2)
        if t >= 7.1:  # looks down at the flag; the sadness arrives slowly
            v = seg(t, 7.1, 8.0)
            p.update(mood="happy", look=(0.5, 0.9 * v), head_tilt=0.14 * v, brow_tilt=1.3 * v,
                     mouth_shape="frown", mouth_open=0, arm_r=0.95)
        sp = talk("lulu", t)
        if sp > 0.02:
            p.update(mouth_shape="open", mouth_open=0.12 + 0.45 * sp)
        if t >= T["look"]:
            p["look"] = (0.5, 0.9)
        if t >= T["slide"] + 0.4:  # sits down on the grass; tucks the flag in her pocket
            v = seg(t, T["slide"] + 0.4, T["s3"] + 0.2)
            p.update(bob=lerp(0, -60, ease_in_out(v)), leg_l=1.3 * v, leg_r=1.3 * v, arm_r=lerp(0.95, 0.5, v),
                     arm_l=lerp(0.3, 0.55, v), lean=-0.05 * v)
        x = x if t < T["hit"] + 0.75 else 360.0
    # --- scene 3: sitting, listening, speaking, then smiling at the offer
    elif t < B:
        x = 360.0
        p.update(bob=-60, leg_l=1.3, leg_r=1.3, arm_l=0.55, arm_r=0.5, lean=-0.05, brow_tilt=1.3, mood="happy",
                 head_tilt=0.08, look=(0.95, 0.15), mouth_shape="frown",
                 hair_sway=0.3 * math.sin(t * 1.3))
        if T["l2"] <= t < T["z3"]:
            k = t - T["l2"]
            p["look"] = (0.6, 0.6) if k < 1.6 else (0.95, 0.15)   # at the fallen blocks, then back to him
            p["head_tilt"] = 0.14 if k < 1.6 else 0.06
        if T["z3"] <= t:
            k = t - T["z3"]
            p["brow_tilt"] = lerp(1.3, 0.25, seg(k, 0.8, 2.6))
            p["mouth_shape"] = "flat" if k > 1.0 else "frown"
            if t > T["z3"] + D["z3_help"]:  # thinks: eyes to the blocks, back to him, the smile comes
                w = t - (T["z3"] + D["z3_help"])
                p["look"] = (0.6, 0.6) if w < 0.35 else (0.95, 0.0)
                p["brow_tilt"] = lerp(0.25, -0.1, seg(w, 0.4, 0.8))
                p["blink"] = blink_at(t, 3.1, 1.1)
                p["mouth_shape"] = "smile" if w > 0.45 else "flat"
                p["head_tilt"] = lerp(0.06, -0.06, seg(w, 0.4, 0.8))
        sp = talk("lulu", t)
        if sp > 0.02:
            p.update(mouth_shape="open", mouth_open=0.12 + 0.5 * sp)
    # --- scene 4: up! the big block first; takes blue; holds the tower; takes purple
    elif t < T["s5"]:
        k = t - B
        p.update(mood="happy", look=(0.8, 0.3), brow_tilt=0.0)
        up = seg(k, 0.0, 0.45)
        p["bob"] = lerp(-60, 0, ease_out_back(up)) if k < 0.45 else 2.0 * math.sin(t * 5.6)
        p["leg_l"] = p["leg_r"] = lerp(1.3, 0, up)
        x = K(k, [(0.45, 360.0), (0.95, 470.0), (1.45, 470.0), (2.0, 505.0)])
        if 0.45 <= k < 0.95 or 1.45 <= k < 2.0:
            ph = (k / 0.25) % 1.0
            p.update(leg_l=0.3 * math.sin(2 * math.pi * ph), leg_r=-0.3 * math.sin(2 * math.pi * ph))
        # bend for the big block (0.95-1.25), lift it upright (1.25-1.5), carry and set it down (1.5-2.3)
        bend = math.sin(math.pi * seg(k, 0.95, 1.5)) if k < 1.5 else math.sin(math.pi * seg(k, 1.95, 2.45)) * 0.8
        p["lean"] = 0.32 * bend
        p["bob"] -= 28 * bend
        if 0.95 <= k < 2.45:
            p["arm_r"] = lerp(0.9, 0.55, bend)
            p["arm_l"] = lerp(-0.9, -0.55, bend)
            p["look"] = (0.7, 0.9)
        # reaches up for blue (2.55-3.05), sets it on top (3.05-3.45)
        if 2.45 <= k < 3.5:
            p["arm_r"] = K(k, [(2.45, 0.5), (2.75, 2.3), (3.05, 2.2), (3.45, 1.7), (3.6, 0.6)])
            p["arm_l"] = K(k, [(2.45, 0.2), (2.75, -0.3)])
            p["look"] = (0.6, -0.7)
        # holds the tower steady with both hands while he hops (3.5-4.5)
        if 3.5 <= k < 4.6:
            p["arm_r"] = K(k, [(3.5, 0.6), (3.7, 1.35)])
            p["arm_l"] = K(k, [(3.5, 0.2), (3.7, -1.25)])
            p["lean"] = 0.12
            p["look"] = (0.6, -0.9)
            p["mouth_shape"] = "o"
        # takes purple (5.35-5.6) and sets it on top (5.6-5.95)
        if k >= 4.6:
            p["arm_r"] = K(k, [(4.6, 1.35), (4.8, 0.4), (5.25, 0.6), (5.5, 2.3), (5.75, 2.4), (5.95, 1.8), (6.1, 0.4)])
            p["arm_l"] = K(k, [(4.6, -1.25), (4.8, 0.2)])
            p["look"] = (0.8, 0.0) if k < 5.2 else (0.6, -0.8)
        sp = talk("lulu", t)
        if sp > 0.02:
            p.update(mouth_shape="open", mouth_open=0.15 + 0.55 * sp)
        p["blink"] = blink_at(t, 3.1, 1.1)
    # --- scene 5: walks round to help, points at the tail, laughs, grabs it
    elif t < T["s6"]:
        k = t - T["s5"]
        p.update(mood="happy", look=(0.8, 0.2))
        x = K(k, [(0.4, 505.0), (1.9, 690.0, LIN)])
        if 0.4 <= k < 1.9:
            ph = ((k - 0.4) / 0.3) % 1.0
            p.update(leg_l=0.34 * math.sin(2 * math.pi * ph), leg_r=-0.34 * math.sin(2 * math.pi * ph),
                     arm_l=0.2 - 0.25 * math.sin(2 * math.pi * ph), arm_r=0.2 + 0.25 * math.sin(2 * math.pi * ph),
                     bob=4 * abs(math.sin(2 * math.pi * ph)))
        if t >= T["z4"]:
            p["look"] = (0.9, 0.3)
            p["mouth_shape"] = "smile"
        if t >= T["point"]:  # points at the block on his tail, holding back a giggle
            p["arm_r"] = K(t, [(T["point"], 0.25), (T["point"] + 0.25, 1.25, ease_out_back)])
            p["mouth_shape"], p["mouth_open"] = "open", 0.25
            p["brows"] = 0.4
        if t >= T["spin1"]:
            p["arm_r"] = 1.2 + 0.1 * math.sin(t * 9)
        if t >= T["laugh"]:  # laughs: eyes squeeze, shoulders bounce
            kk = t - T["laugh"]
            p.update(mood="laugh", mouth_shape="open", mouth_open=0.55 + 0.25 * abs(math.sin(kk * 11)),
                     bob=6 * abs(math.sin(kk * 11)), lean=-0.06 + 0.04 * math.sin(kk * 11), arm_r=0.5,
                     arm_l=-0.6, head_tilt=-0.08)
        if t >= T["grab"]:  # steps in, bends and plucks the block off the tail
            kk = t - T["grab"]
            x = K(kk, [(0.0, 690.0), (0.3, 702.0)])
            c = math.sin(math.pi * seg(kk, 0.0, 0.5))
            p.update(mood="happy", lean=0.3 * c, bob=-22 * c, arm_r=K(kk, [(0.0, 0.5), (0.25, 1.05), (0.5, 1.2)]),
                     look=(0.8, 0.7), mouth_shape="smile", mouth_open=0, arm_l=-0.3)
        if t >= T["l4"]:  # holds it up high
            kk = t - T["l4"]
            p.update(arm_r=K(kk, [(0.0, 1.2), (0.25, 2.65, ease_out_back)]), lean=-0.05, bob=8 * math.sin(math.pi * seg(kk, 0, 0.4)),
                     look=(0.5, -0.8), mood="happy")
        sp = talk("lulu", t)
        if sp > 0.02:
            p.update(mouth_shape="open", mouth_open=0.2 + 0.6 * sp)
    # --- scene 6: hands it over, back to plant the flag, runs to the open space
    else:
        k = t - T["s6"]
        x = K(k, [(0.35, 702.0), (1.0, 505.0, LIN)])
        p.update(mood="happy", look=(0.8, -0.2))
        p["facing"] = K(k, [(0.25, 1.0), (0.4, -1.0), (0.95, -1.0), (1.1, 1.0)])
        p["arm_r"] = K(k, [(0.0, 2.65), (0.3, 2.0), (0.5, 0.25)])
        if 0.4 <= k < 1.0:
            ph = ((k - 0.4) / 0.28) % 1.0
            p.update(leg_l=0.34 * math.sin(2 * math.pi * ph), leg_r=-0.34 * math.sin(2 * math.pi * ph), bob=4 * abs(math.sin(2 * math.pi * ph)))
        if t >= T["place"]:
            p["look"] = (0.5, -0.8)
        if t >= T["flag"] - 0.35:  # flag out of the pocket, up, and in!
            kk = t - (T["flag"] - 0.35)
            p["arm_r"] = K(kk, [(0.0, 0.25), (0.15, 0.6), (0.45, 2.5), (0.6, 2.58), (0.75, 2.5), (1.0, 1.0)])
            p["lean"] = 0.12 * math.sin(math.pi * seg(kk, 0.3, 0.9))
            p["bob"] = 6 * math.sin(math.pi * seg(kk, 0.3, 0.9))
            p["look"] = (0.55, -0.85)
            if kk > 0.65:
                p.update(mood="laugh", mouth_shape="open", mouth_open=0.4)
        if t >= T["ball"]:
            p.update(mood="happy", look=(0.9, 0.0), mouth_shape="smile", mouth_open=0)
        if t >= T["runr"]:  # runs past him to the open space, then turns to receive
            kk = t - T["runr"]
            x = K(kk, [(0.0, 505.0), (1.35, 1140.0)])
            if kk < 1.35:
                ph = (kk / 0.24) % 1.0
                p.update(leg_l=0.55 * math.sin(2 * math.pi * ph), leg_r=-0.55 * math.sin(2 * math.pi * ph),
                         arm_l=0.3 - 0.6 * math.sin(2 * math.pi * ph), arm_r=0.3 + 0.6 * math.sin(2 * math.pi * ph),
                         bob=9 * abs(math.sin(2 * math.pi * ph)), lean=0.14, hair_sway=-0.8)
            else:  # plants her feet, turns to him, arms open
                p["facing"] = K(kk, [(1.35, 1.0), (1.6, -1.0)])
                p.update(arm_l=K(kk, [(1.4, 0.3), (1.7, 1.2)]), arm_r=K(kk, [(1.4, 0.3), (1.7, 1.2)]),
                         lean=-0.12 * (1 - seg(kk, 1.35, 1.7)), look=(0.8, 0.1))
        if t >= T["pass"] + 0.45:  # traps the ball under her foot
            kk = t - (T["pass"] + 0.45)
            p["leg_r"] = K(kk, [(0.0, 0.0), (0.12, 0.5), (0.5, 0.35)])
            p.update(mood="laugh", mouth_shape="open", mouth_open=0.45, arm_l=1.5, arm_r=1.5, bob=4 * abs(math.sin(kk * 9)))
        sp = talk("lulu", t)
        if sp > 0.02:
            p.update(mouth_shape="open", mouth_open=0.2 + 0.6 * sp)
    f = p.get("facing", 1)
    p["facing"] = (1 if f >= 0 else -1) * max(abs(f), 0.4)
    return x, p


# ------------------------------------------------------------------ ball and blocks
BLOCK_LAND = []  # filled by plan_blocks(); also used for sounds


def ball(t):
    """(x, y_center, rotation, squash)."""
    r = 24
    x0 = 975.0
    hitx = TX + BLK["red"]["w"] / 2 + r - 2
    if t < T["kick"]:
        return x0, G0 - r, 0.0, 1.0
    if t < T["hit"]:  # rolls with two shrinking hops, slowing a little
        u = seg(t, T["kick"], T["hit"])
        x = lerp(x0, hitx, 1 - (1 - u) ** 1.08)
        hopv = 0.0
        for a, b2, h in ((0.0, 0.3, 46), (0.3, 0.52, 18), (0.52, 0.64, 6)):
            if a <= u < b2:
                v = (u - a) / (b2 - a)
                hopv = h * 4 * v * (1 - v)
        return x, G0 - r - hopv, -(x0 - x) / r, 1.0
    if t < T["hit"] + 0.08:  # squash against the block
        return hitx, G0 - r, -(x0 - hitx) / r, 0.82
    if t < T["s3"]:  # rebound toward Zaqzouq, trapped by his wing
        u = seg(t, T["hit"] + 0.08, T["hit"] + 0.7)
        x = lerp(hitx, 806, 1 - (1 - u) ** 2)
        h = 30 * 4 * seg(u, 0, 0.5) * (1 - seg(u, 0, 0.5))
        return x, G0 - r - h, -(x0 - hitx) / r + (x - hitx) / r, 1.0
    rot0 = -(x0 - hitx) / r + (806 - hitx) / r
    if t < T["s3"] + 0.9:  # scooped up and set down behind him
        u = t - T["s3"]
        x = K(u, [(0.25, 806.0), (0.75, 1010.0)])
        y = K(u, [(0.25, G0 - r), (0.45, G0 - r - 150.0), (0.75, G0 - r)])
        return x, y, rot0 + 2 * seg(u, 0.25, 0.75), 1.0
    if t < T["ball"] + 0.6:
        return 1010.0, G0 - r, rot0 + 2, 1.0
    if t < T["pass"]:  # held in front of him
        zx, zy, zp = zaq(t)
        hx = zx + zp["facing"] * 70
        return hx, K(t, [(T["ball"] + 0.6, G0 - r), (T["ball"] + 0.75, G0 - r - 30)]) if t < T["pass"] - 0.45 else lerp(G0 - r - 30, G0 - r, seg(t, T["pass"] - 0.45, T["pass"] - 0.3)), rot0 + 2, 1.0
    # pass: kicked along the grass to Lulu, stops at her foot
    u = seg(t, T["pass"], T["pass"] + 0.5)
    x = lerp(1010, 1097, 1 - (1 - u) ** 1.6)
    return x, G0 - r, rot0 + 2 + (x - 1010) / r, 1.0


def plan_blocks():
    """Each block: list of (t0, t1, fn(t) -> (cx, cy, rot)). Before the first segment a block stands in the tower."""
    P = {}
    tw = {n: (TX, stack_cy(n), 0.0) for n in ORDER}
    hit = T["hit"]

    def ballistic(p0, p1, t0, t1, height, spin):
        def f(t):
            u = seg(t, t0, t1)
            return (lerp(p0[0], p1[0], u), lerp(p0[1], p1[1], u) - height * 4 * u * (1 - u), lerp(p0[2], p1[2] + spin, u))
        return f

    def bounce(p, t0, h=7):
        def f(t):
            u = seg(t, t0, t0 + 0.18)
            return (p[0], p[1] - h * 4 * u * (1 - u), p[2])
        return f

    # the fall: the tower wobbles, then topples one block after another toward the ball
    def wobble(n):
        def f(t):
            k = t - hit
            a = 0.07 * math.sin(k * 22) * math.exp(-2 * k) + 0.18 * seg(t, hit + 0.35, hit + 0.62)
            # rotate about the right edge of the base
            px, py = TX + BLK["red"]["w"] / 2, G0
            cx, cy = tw[n][0] - 6 * seg(t, hit, hit + 0.1), tw[n][1]
            dx, dy = cx - px, cy - py
            if n == "red":
                return (cx, cy, 0.0)
            return (px + dx * math.cos(a) - dy * math.sin(a), py + dx * math.sin(a) + dy * math.cos(a), a)
        return f

    land = dict(purple=(hit + 0.85, 752.0, math.pi / 2, 70), green=(hit + 1.15, 712.0, math.pi, 60),
                blue=(hit + 1.45, 668.0, math.pi / 2, 40))
    rels = dict(purple=hit + 0.62, green=hit + 0.82, blue=hit + 1.05, yellow=hit + 0.62)
    BLOCK_LAND.clear()
    for n in ("purple", "green", "blue"):
        tl, lx, lr, ht = land[n]
        r0 = rels[n]
        p0 = wobble(n)(r0)
        p1 = (lx, rest_cy(n, lr), lr)
        P[n] = [(hit, r0, wobble(n)), (r0, tl, ballistic(p0, p1, r0, tl, ht, 0.0)), (tl, tl + 0.18, bounce(p1, tl))]
        BLOCK_LAND.append(tl)
    # red tips onto its side toward Lulu
    def tip(t):
        u = ease_in_out(seg(t, hit + 1.2, hit + 1.65))
        a = -math.pi / 2 * u
        px, py = TX - 6 - BLK["red"]["w"] / 2, G0
        dx, dy = (TX - 6) - px, stack_cy("red") - py
        return (px + dx * math.cos(a) - dy * math.sin(a), py + dx * math.sin(a) + dy * math.cos(a), a)
    red_rest = tip(hit + 1.65)
    P["red"] = [(hit, hit + 1.2, wobble("red")), (hit + 1.2, hit + 1.65, tip), (hit + 1.65, hit + 1.8, bounce(red_rest, hit + 1.65, 4))]
    BLOCK_LAND.append(hit + 1.65)

    # yellow flies highest and lands on Zaqzouq's head like a hat
    def on_head(t):
        zx, zy, zp = zaq(t)
        hx, hy = zaq_head(zx, zp, zy)
        return (hx, hy - BLK["yellow"]["h"] / 2 + 2, 0.12 * math.sin((t - T["hat"]) * 6) * math.exp(-2 * (t - T["hat"])))
    y0 = wobble("yellow")(rels["yellow"])
    hat0 = on_head(T["hat"])
    yrest = (958.0, rest_cy("yellow", math.pi / 2), math.pi / 2)
    P["yellow"] = [(hit, rels["yellow"], wobble("yellow")),
                   (rels["yellow"], T["hat"], ballistic(y0, hat0, rels["yellow"], T["hat"], 210, 2 * math.pi)),
                   (T["hat"], T["slide"], on_head),
                   (T["slide"], T["slide"] + 0.45, lambda t: ballistic(on_head(T["slide"]), yrest, T["slide"], T["slide"] + 0.45, 30, 0)(t)),
                   (T["slide"] + 0.45, T["slide"] + 0.63, bounce(yrest, T["slide"] + 0.45, 5))]

    # rebuilding (B = "نعم!")
    def lulu_hands(t):
        lx, lp = lulu(t)
        a = kid_hand(lx, lp, 1)
        b = kid_hand(lx, lp, -1)
        return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)

    def carry_red(t):
        hx, hy = lulu_hands(t)
        k = t - B
        return (hx + 22, hy + 6, lerp(-math.pi / 2, 0.0, ease_in_out(seg(k, 1.25, 1.6))))

    def settle(fn, t0, t1, target):
        def f(t):
            a = fn(t0)
            u = ease_in_out(seg(t, t0, t1))
            return (lerp(a[0], target[0], u), lerp(a[1], target[1], u), lerp(a[2], target[2], u))
        return f

    def z_head(name):
        def f(t):
            zx, zy, zp = zaq(t)
            hx, hy = zaq_head(zx, zp, zy)
            return (hx, hy - BLK[name]["h"] / 2 - 4, 0.05 * math.sin(t * 7))
        return f

    def l_hand(name, dy=0):
        def f(t):
            lx, lp = lulu(t)
            hx, hy = kid_hand(lx, lp, 1)
            return (hx + 4, hy - BLK[name]["h"] / 2 + 6 + dy, 0.0)
        return f

    def lift_from(rest, fn, t0, t1):
        def f(t):
            a = fn(t)
            u = ease_in_out(seg(t, t0, t1))
            return (lerp(rest[0], a[0], u), lerp(rest[1], a[1], u), lerp(rest[2], a[2], u))
        return f

    def static(p):
        return lambda t: p

    def last(segs):
        return segs[-1][2](segs[-1][1])

    rp = last(P["red"])
    P["red"] += [(B + 1.25, B + 1.4, lift_from(rp, carry_red, B + 1.25, B + 1.4)), (B + 1.4, B + 2.15, carry_red),
                 (B + 2.15, B + 2.4, settle(carry_red, B + 2.15, B + 2.4, tw["red"]))]
    bp = last(P["blue"])
    P["blue"] += [(B + 1.1, B + 1.35, lift_from(bp, z_head("blue"), B + 1.1, B + 1.35)), (B + 1.35, B + 2.8, z_head("blue")),
                  (B + 2.8, B + 3.0, lift_from(z_head("blue")(B + 2.8), l_hand("blue"), B + 2.8, B + 3.0)), (B + 3.0, B + 3.3, l_hand("blue")),
                  (B + 3.3, B + 3.5, settle(l_hand("blue"), B + 3.3, B + 3.5, tw["blue"]))]
    gp = last(P["green"])
    P["green"] += [(B + 3.1, B + 3.35, lift_from(gp, z_head("green"), B + 3.1, B + 3.35)), (B + 3.35, B + 4.0, z_head("green")),
                   (B + 4.0, B + 4.3, settle(z_head("green"), B + 4.0, B + 4.3, tw["green"]))]
    pp = last(P["purple"])
    P["purple"] += [(B + 4.9, B + 5.15, lift_from(pp, z_head("purple"), B + 4.9, B + 5.15)), (B + 5.15, B + 5.6, z_head("purple")),
                    (B + 5.6, B + 5.75, lift_from(z_head("purple")(B + 5.6), l_hand("purple"), B + 5.6, B + 5.75)),
                    (B + 5.75, B + 5.95, l_hand("purple")), (B + 5.95, B + 6.15, settle(l_hand("purple"), B + 5.95, B + 6.15, tw["purple"]))]
    for tl in (B + 2.4, B + 3.5, B + 4.3, B + 6.15):
        BLOCK_LAND.append(tl)

    # the gag: yellow sticks to his tail while he crouches, Lulu plucks it off
    S5 = T["s5"]

    def on_tail(t):
        zx, zy, zp = zaq(t)
        tx_, ty_ = zaq_tail(zx, zp, zy)
        f = zp.get("facing", 1)
        return (tx_, ty_ + 10, -0.5 * f + zp.get("tail_wag", 0) * f)
    stick = S5 + 1.2
    P["yellow"] += [(stick, stick + 0.12, lift_from(yrest, on_tail, stick, stick + 0.12)), (stick + 0.12, T["grab"] + 0.32, on_tail),
                    (T["grab"] + 0.32, T["grab"] + 0.45, lift_from(on_tail(T["grab"] + 0.32), l_hand("yellow", 4), T["grab"] + 0.32, T["grab"] + 0.45)),
                    (T["grab"] + 0.45, T["s6"] + 0.3, l_hand("yellow", 4)),
                    (T["s6"] + 0.3, T["s6"] + 0.45, lift_from(l_hand("yellow", 4)(T["s6"] + 0.3), z_head("yellow"), T["s6"] + 0.3, T["s6"] + 0.45)),
                    (T["s6"] + 0.45, T["s6"] + 1.42, z_head("yellow")),
                    (T["s6"] + 1.42, T["s6"] + 1.62, settle(z_head("yellow"), T["s6"] + 1.42, T["s6"] + 1.62, tw["yellow"]))]
    BLOCK_LAND.append(T["s6"] + 1.62)
    return P


def block_pose(P, n, t):
    segs = P[n]
    if t < segs[0][0]:
        return (TX, stack_cy(n), 0.0)
    cur = None
    for t0, t1, fn in segs:
        if t >= t0:
            cur = (t0, t1, fn)
            if t < t1:
                return fn(t)
    return cur[2](cur[1])


def flag_pose(t):
    """(x, y, rot, where) — in Lulu's hand, in her pocket, or planted on top of the tower."""
    lx, lp = lulu(t)
    if t < T["slide"] + 0.6 or (T["flag"] - 0.2 <= t < T["flag"] + 0.25):
        hx, hy = kid_hand(lx, lp, 1)
        if T["flag"] - 0.2 <= t:
            u = seg(t, T["flag"] + 0.05, T["flag"] + 0.25)
            return lerp(hx, TX, u), lerp(hy + 22, TOWER_TOP + 6, u), 0.0, "hand"
        return hx, hy + (8 if t < T["hit"] else 22), -0.1 if t < T["hit"] else 0.35, "hand"
    if t < T["flag"] - 0.2:
        px, py = kid_pocket(lx, lp)
        return px, py + 26, 0.2 * lp.get("facing", 1), "pocket"
    return TX, TOWER_TOP + 6, 0.04 * math.sin((t - T["flag"]) * 10) * math.exp(-3 * (t - T["flag"])), "tower"


# ------------------------------------------------------------------ camera
def camera(t):
    keys = [(0.0, (640.0, 360.0, 1.0)), (4.7, (640.0, 360.0, 1.0)), (6.8, (700.0, 360.0, 1.12)),
            (7.6, (820.0, 470.0, 1.4)), (8.1, (680.0, 360.0, 1.18)),
            (T["s3"], (680.0, 360.0, 1.15)), (T["hopon"] - 0.4, (560.0, 460.0, 1.35)),
            (T["z2"], (452.0, 470.0, 1.62)), (T["z3"], (452.0, 470.0, 1.72)),
            (B, (452.0, 470.0, 1.72)), (B + 0.6, (630.0, 455.0, 1.35)),
            (T["s5"], (640.0, 455.0, 1.35)), (T["s5"] + 0.9, (760.0, 460.0, 1.28)),
            (T["s6"], (760.0, 460.0, 1.28)), (T["s6"] + 0.6, (690.0, 360.0, 1.22)),
            (T["ball"], (700.0, 430.0, 1.18)), (T["runr"], (720.0, 360.0, 1.08)), (T["runr"] + 0.8, (640.0, 360.0, 1.0))]
    cx, cy, z = K(t, keys)
    shake = 0.0
    if T["hit"] <= t < T["hit"] + 0.3:
        shake = 7 * (1 - seg(t, T["hit"], T["hit"] + 0.3))
    if T["hat"] <= t < T["hat"] + 0.2:
        shake = 4 * (1 - seg(t, T["hat"], T["hat"] + 0.2))
    hw, hh = W / 2 / z, H / 2 / z
    return z, clamp(cx, hw, W - hw), clamp(cy, hh, H - hh), shake


# ------------------------------------------------------------------ captions (speaker-coloured)
class Caps:
    def __init__(self, workdir):
        self.dir = os.path.join(workdir, "text")
        os.makedirs(self.dir, exist_ok=True)
        self.cache = {}
        self.items = []
        for n, who, parts in LINES:
            t0, d = SAY[n], D[n]
            if len(parts) == 1:
                self.items.append((t0 - 0.05, t0 + d + 0.35, who, parts[0][0], parts[0][1]))
            else:  # split at the sentence break by text length
                a = len(parts[0][0]) / (len(parts[0][0]) + len(parts[1][0]))
                tm = t0 + d * a
                self.items.append((t0 - 0.05, tm + 0.05, who, parts[0][0], parts[0][1]))
                self.items.append((tm + 0.05, t0 + d + 0.35, who, parts[1][0], parts[1][1]))

    def surf(self, ar, en, who):
        key = (ar, en, who)
        if key not in self.cache:
            fa = ImageFont.truetype(os.path.join(FONTS, "Lalezar.ttf"), 88)
            fe = ImageFont.truetype(os.path.join(FONTS, "Fredoka-Bold.ttf"), 50)
            img = Image.new("RGBA", (1920, 230), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            col = "#FFC400" if who == "zaq" else "#FF7FC8"
            d.text((960, 100), ar, font=fa, fill=col, anchor="ms", stroke_width=9, stroke_fill="#2A1A26", direction="rtl", language="ar")
            d.text((960, 180), en, font=fe, fill="white", anchor="ms", stroke_width=7, stroke_fill="#2A1A26")
            p = os.path.join(self.dir, f"c{len(self.cache)}.png")
            img.save(p)
            self.cache[key] = cairo.ImageSurface.create_from_png(p)
        return self.cache[key]


# ------------------------------------------------------------------ drawing
class Film:
    def __init__(self, workdir=OUT_DIR):
        self.workdir = workdir
        os.makedirs(workdir, exist_ok=True)
        self.bg = Garden()
        self.P = plan_blocks()
        self.caps = Caps(workdir)
        self.dur = DUR

    def draw(self, ctx, t, out_w=1920, out_h=1080, cam=None):
        vertical = out_h > out_w
        z, cx, cy, sh = (cam or camera)(t)
        zx, zy, zp = zaq(t)
        lx, lp = lulu(t)
        ctx.save()
        k = out_h / H if vertical else out_w / W
        if vertical:  # 9:16: the visible world is narrower, keep the camera inside the set
            hw, hh = out_w / k / 2 / z, H / 2 / z
            cx, cy = clamp(cx, hw, W - hw), clamp(cy, hh, H - hh)
        ctx.scale(k, k)
        ctx.translate(out_w / k / 2 + math.sin(t * 90) * sh, H / 2 + math.cos(t * 77) * sh)
        ctx.scale(z, z)
        ctx.translate(-cx, -cy)
        self.bg.draw(ctx, t)
        bl = {n: block_pose(self.P, n, t) for n in ORDER}
        fx, fy, frot, fwhere = flag_pose(t)
        bx, by, brot, bsq = ball(t)
        carried = set()
        for n in ORDER:  # blocks being carried are drawn with their carrier
            c = bl[n]
            if abs(c[1] - rest_cy(n, c[2])) > 3 and not self._in_tower(n, c):
                carried.add(n)
        # back layer: tower and resting blocks
        lulu_front = T["s5"] + 0.4 <= t < T["s6"] + 1.0 or t >= T["runr"]  # walking round the tower to his side
        for n in ORDER:
            if n not in carried:
                draw_block(ctx, n, *bl[n])
        if fwhere == "tower":
            draw_flag(ctx, fx, fy, frot, math.sin(t * 6))
        if not lulu_front:
            self._lulu(ctx, lx, lp, t, fx, fy, frot, fwhere)
        for n in ORDER:
            if n in carried and self._holder(n, t) == "lulu" and not lulu_front:
                draw_block(ctx, n, *bl[n])
        # ball behind Zaqzouq while he holds it? it is held in front, drawn after him
        ball_front = T["ball"] + 0.6 <= t < T["pass"]
        if not ball_front:
            self._ball(ctx, bx, by, brot, bsq)
        draw_zaqzouq(ctx, zx, zy, SC, zp, t)
        if ball_front:
            self._ball(ctx, bx, by, brot, bsq)
        for n in ORDER:
            if n in carried and self._holder(n, t) != "lulu":
                draw_block(ctx, n, *bl[n])
        if lulu_front:
            self._lulu(ctx, lx, lp, t, fx, fy, frot, fwhere)
            for n in ORDER:
                if n in carried and self._holder(n, t) == "lulu":
                    draw_block(ctx, n, *bl[n])
        # sparkles when the last block and the flag go on
        for t0, x0, y0 in ((T["s6"] + 1.62, TX, TOWER_TOP + 10), (T["flag"] + 0.25, TX + 14, TOWER_TOP - 50)):
            if t0 <= t < t0 + 0.7:
                v = seg(t, t0, t0 + 0.7)
                for i in range(6):
                    a = i * math.pi / 3 + v
                    star(ctx, x0 + math.cos(a) * 60 * v, y0 + math.sin(a) * 40 * v, 10 * (1 - v) + 2, 5, 0.45)
                    ctx.set_source_rgba(1, 0.9, 0.3, 1 - v)
                    ctx.fill()
        # impact star where the ball meets the tower
        if T["hit"] <= t < T["hit"] + 0.25:
            v = seg(t, T["hit"], T["hit"] + 0.25)
            ctx.save()
            ctx.translate(TX + 40, G0 - 26)
            ctx.scale(0.4 + v, 0.4 + v)
            star(ctx, 0, 0, 34, 8, 0.5, rot=t * 3)
            ctx.set_source_rgba(1, 1, 1, 0.9 * (1 - v))
            ctx.fill()
            ctx.restore()
        ctx.restore()
        for a, b, who, ar, en in self.caps.items:
            if a <= t < b:
                s = self.caps.surf(ar, en, who)
                sc = (1.0 if vertical else (out_w / 1920) * 0.86) * max(0.02, ease_out_back(seg(t, a, a + 0.2)))
                ctx.save()
                ctx.translate(out_w / 2, out_h * (0.2 if vertical else 0.115))
                ctx.scale(sc, sc)
                ctx.translate(-s.get_width() / 2, -s.get_height() / 2)
                ctx.set_source_surface(s, 0, 0)
                ctx.paint_with_alpha(1 - seg(t, b - 0.15, b))
                ctx.restore()
        for (a0, a1, rev) in ((0, 0.2, True), (self.dur - 0.5, self.dur, False)):
            if a0 <= t < a1:
                v = seg(t, a0, a1)
                ctx.set_source_rgba(1, 1, 1, (1 - v) if rev else v)
                ctx.paint()

    def _in_tower(self, n, c):
        return abs(c[0] - TX) < 2 and abs(c[1] - stack_cy(n)) < 2 and abs(c[2]) < 0.01

    def _holder(self, n, t):
        if n == "red":
            return "lulu"
        if n == "yellow" and T["grab"] + 0.32 <= t < T["s6"] + 0.3:
            return "lulu"
        if n in ("blue", "purple") and (B + 2.8 <= t < B + 3.5 or B + 5.6 <= t < B + 6.15):
            return "lulu"
        return "zaq"

    def _lulu(self, ctx, lx, lp, t, fx, fy, frot, fwhere):
        if fwhere == "pocket":
            draw_flag(ctx, fx, fy, frot, 0.0, 0.7)
        draw_kid(ctx, "lulu", lx, GY, SC, lp, t)
        if fwhere == "hand":
            draw_flag(ctx, fx, fy, frot, math.sin(t * 6))

    @staticmethod
    def _ball(ctx, x, y, rot, sq):
        ctx.save()
        ctx.translate(x, y + 24)
        ctx.scale(1 / math.sqrt(sq), sq)
        draw_ball(ctx, 0, -24, 24, rot)
        ctx.restore()

    def frame(self, t, w=1280, h=720):
        S = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        ctx = cairo.Context(S)
        ctx.set_source_rgb(1, 1, 1)
        ctx.paint()
        self.draw(ctx, t, w, h)
        return S

    def render(self, out_mp4, size=(1920, 1080), t0=0.0, t1=None, crf=19):
        t1 = self.dur if t1 is None else t1
        w, h = size
        S = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        ctx = cairo.Context(S)
        n = int(round((t1 - t0) * FPS))
        ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{w}x{h}",
                               "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
                               "-pix_fmt", "yuv420p", "-movflags", "+faststart", out_mp4], stdin=subprocess.PIPE)
        for f in range(n):
            ctx.save()
            ctx.set_source_rgb(1, 1, 1)
            ctx.paint()
            ctx.restore()
            self.draw(ctx, t0 + f / FPS, w, h)
            S.flush()
            ff.stdin.write(bytes(S.get_data()))
            if f % 240 == 0:
                print(f"  frame {f}/{n}", flush=True)
        ff.stdin.close()
        if ff.wait() != 0:
            raise RuntimeError("ffmpeg failed")
        return out_mp4


def contact(film, times, path, cols=4):
    ims = []
    for t in times:
        S = film.frame(t, 640, 360)
        arr = np.ndarray((360, 640, 4), np.uint8, S.get_data())[:, :, [2, 1, 0]].copy()
        im = Image.fromarray(arr)
        ImageDraw.Draw(im).text((8, 6), f"{t:.2f}s", fill="black")
        ims.append(im)
    rows = math.ceil(len(ims) / cols)
    sheet = Image.new("RGB", (cols * 640, rows * 360), "white")
    for i, im in enumerate(ims):
        sheet.paste(im, ((i % cols) * 640, (i // cols) * 360))
    sheet.save(path, quality=88)
    return path


# ------------------------------------------------------------------ sound
def onset(y, sr):
    """Time of the first transient (first sample above 25% of the peak) — impact sounds are placed so this lands on contact."""
    m = np.abs(y).max(axis=1)
    return float(np.argmax(m > 0.25 * m.max())) / sr


def sound_cues():
    """(time, sound id, gain dB, pan, track) — impacts are placed by their transient, not their file start."""
    C = []

    def c(t, sid, g, pan=0.0, track="SFX"):
        C.append((t, sid, g, pan, track))

    def xp(x):
        return clamp((x - 640) / 700, -0.8, 0.8)

    def steps(t0, t1, every, g, x0, x1, kind="step_grass"):
        k = 0
        t = t0
        ids = ["step_grass_footstep_grass_000", "step_grass_footstep_grass_001", "step_grass_footstep_grass_002", "step_grass_footstep_grass_003", "step_grass_footstep_grass_004"]
        while t < t1:
            c(t, ids[k % 5], g, xp(lerp(x0, x1, seg(t, t0, t1))), "Foley")
            t += every
            k += 1
    wl = ["wood_impactwood_light_00%d" % i for i in range(5)]
    wm = ["wood_impactwood_medium_00%d" % i for i in range(5)]
    # scene 1
    c(T["kick"] + 0.04, "soft_impactsoft_heavy_001", -5, xp(1000), "Foley")
    c(T["kick"] + 0.06, "whoosh-fast-soft", -16, xp(960))
    for u in (0.3, 0.52, 0.64):
        c(T["kick"] + u * (T["hit"] - T["kick"]), "soft_impactsoft_medium_002", -14, xp(800), "Foley")
    steps(T["run"] + 0.1, 4.0, 0.28, -15, 1040, 880)
    c(4.0, "foley-wood-slide", -13, xp(880), "Foley")
    c(T["hit"], "soft_impactsoft_heavy_003", -2, xp(640), "Foley")
    c(T["hit"], "wood_impactwood_heavy_002", -3, xp(620))
    # the fall: a wooden clack for every block that lands
    for i, (tl, x) in enumerate(((T["hit"] + 0.85, 752), (T["hit"] + 1.15, 712), (T["hit"] + 1.45, 668), (T["hit"] + 1.65, 540))):
        c(tl, (wm if i % 2 else wl)[i], -6 - i, xp(x))
        c(tl + 0.17, wl[(i + 2) % 5], -16, xp(x))   # little second bounce
    c(T["hit"] + 0.62, "whoosh-medium-soft", -16, xp(700))
    c(T["hat"], "wood_impactwood_medium_003", -4, xp(862))
    c(T["hat"] + 0.02, "spring_spring_03", -16, xp(862))
    c(T["slide"] + 0.1, "foley-wood-slide", -16, xp(900), "Foley")
    c(T["slide"] + 0.45, wl[4], -10, xp(958))
    c(T["hit"] + 0.15, "step_grass_footstep_grass_002", -14, xp(480), "Foley")
    c(T["hit"] + 0.45, "step_grass_footstep_grass_004", -14, xp(450), "Foley")
    c(T["slide"] + 1.0, "foley-fabric-slide", -14, xp(360), "Foley")
    # scene 3
    c(T["s3"] + 0.3, "foley-plastic-touch", -12, xp(806), "Foley")
    c(T["s3"] + 0.45, "whoosh-medium-soft", -17, xp(900))
    c(T["s3"] + 0.75, "soft_impactsoft_medium_001", -12, xp(1010), "Foley")
    steps(T["walk"], T["hopon"], 0.34, -17, 862, 610)
    c(T["hopon"] + 0.02, "spring_spring_04", -17, xp(600))
    c(T["hopon"] + 0.32, "foley-wood-touch", -9, xp(540), "Foley")
    # scene 4: building (lifts, hand-overs, placements)
    c(B + 0.2, "spring_spring_04", -16, xp(560))
    c(B + 0.6, "soft_impactsoft_medium_000", -13, xp(640), "Foley")
    c(B + 0.1, "foley-fabric-touch", -14, xp(380), "Foley")
    for tt, x in ((B + 1.25, 540), (B + 1.1, 668), (B + 3.1, 712), (B + 4.9, 750), (B + 2.8, 610), (B + 5.6, 610)):
        c(tt, "foley-wood-touch", -11, xp(x), "Foley")
    for i, tt in enumerate((B + 2.4, B + 3.5, B + 4.3, B + 6.15)):
        c(tt, wl[i], -7, xp(TX))
    c(B + 3.65, "spring_spring_07", -15, xp(700))
    steps(B + 0.45, B + 0.95, 0.25, -18, 360, 470)
    # scene 5: the tail gag
    S5 = T["s5"]
    steps(S5 + 0.0, S5 + 0.7, 0.3, -18, 680, 872)
    steps(S5 + 0.4, S5 + 1.9, 0.3, -18, 505, 690)
    c(S5 + 1.2, "pop-small-bubble", -6, xp(950))
    c(S5 + 1.21, "foley-wood-touch", -10, xp(950), "Foley")
    c(T["spin1"] + 0.05, "whoosh-medium-medium", -9, xp(860))
    c(T["spin2"] + 0.02, "whoosh-fast-medium", -7, xp(860))
    c(T["grab"] + 0.32, "pop-small-out", -6, xp(760))
    # scene 6
    c(T["s6"] + 0.3, "foley-wood-touch", -11, xp(760), "Foley")
    c(T["s6"] + 1.0, "spring_spring_04", -15, xp(690))
    c(T["s6"] + 1.62, wl[3], -6, xp(TX))
    c(T["s6"] + 1.64, "shimmer-short-sparkle", -12, xp(TX))
    c(T["flag"] + 0.25, "foley-wood-touch", -8, xp(TX), "Foley")
    c(T["flag"] + 0.27, "shimmer-medium-bright", -9, xp(TX))
    c(T["flag"] + 0.35, "celebration-popper", -16, xp(TX))
    steps(T["ball"], T["ball"] + 0.65, 0.26, -18, 672, 940)
    c(T["ball"] + 0.62, "foley-plastic-touch", -12, xp(1010), "Foley")
    steps(T["runr"] + 0.05, T["runr"] + 1.35, 0.24, -15, 505, 1140)
    c(T["pass"], "soft_impactsoft_medium_003", -6, xp(1010), "Foley")
    c(T["pass"] + 0.5, "soft_impactsoft_medium_004", -9, xp(1140), "Foley")
    c(T["pass"] + 0.6, "celebration-confetti", -15, 0.4)
    return C


def tender_music(dur, wav):
    """Soft celesta + strings bed for the apology (original, FluidSynth)."""
    import mido
    bpm = 72
    mid = mido.MidiFile(ticks_per_beat=480)
    tr = mido.MidiTrack()
    mid.tracks.append(tr)
    tr.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm)))
    for ch, prog in ((0, 8), (1, 48), (2, 32)):  # celesta, strings, soft bass
        tr.append(mido.Message("program_change", channel=ch, program=prog, time=0))
    chords = [[60, 64, 67], [57, 60, 64], [53, 57, 60], [55, 59, 62]]   # C Am F G
    mel = [76, 74, 72, None, 72, 71, 69, None, 69, 67, 65, 67, 67, None, 71, None]
    ev = []
    bars = int(math.ceil(dur * bpm / 60 / 4)) + 1
    for bar in range(bars):
        b0 = bar * 4
        ch = chords[bar % 4]
        for n in ch:
            ev += [(b0, "on", 1, n, 38), (b0 + 3.95, "off", 1, n, 0)]
        ev += [(b0, "on", 2, ch[0] - 12, 45), (b0 + 3.9, "off", 2, ch[0] - 12, 0)]
        for q in range(4):
            n = mel[(bar * 4 + q) % len(mel)]
            if n:
                ev += [(b0 + q, "on", 0, n, 52), (b0 + q + 0.95, "off", 0, n, 0)]
    ev.sort(key=lambda e: (e[0], e[1] == "on"))
    last = 0
    for beat, typ, chn, n, v in ev:
        tick = int(beat * 480)
        tr.append(mido.Message("note_on" if typ == "on" else "note_off", channel=chn, note=n, velocity=v, time=tick - last))
        last = tick
    midp = wav.replace(".wav", ".mid")
    mid.save(midp)
    subprocess.run(["fluidsynth", "-ni", "-g", "0.7", "-r", "48000", "-F", wav, "/usr/share/sounds/sf2/FluidR3_GM.sf2", midp],
                   check=True, capture_output=True)
    y, sr = sf.read(wav, always_2d=True)
    n = int(dur * 48000)
    y = np.pad(y, ((0, max(0, n - len(y))), (0, 0)))[:n]
    return y / (np.max(np.abs(y)) + 1e-9) * 0.7


def build_sound(workdir=OUT_DIR):
    import audio_post as AP
    from sound_library import Library, SR
    assert SR == 48000
    lib = Library()
    n = int(DUR * SR)
    tt = np.arange(n) / SR
    st = {k: np.zeros((n, 2)) for k in ("Dialogue", "Foley", "SFX", "Music", "Ambience")}
    # dialogue: each line levelled, Lulu's first line kept soft
    for name, who, _ in LINES:
        y, sr = sf.read(os.path.join(VOX, name + ".wav"))
        y = y / (np.sqrt(np.mean(y ** 2)) + 1e-9) * 0.1
        g = -3.0 if name == "l1_alone" else 0.0
        pan = -0.12 if who == "lulu" else 0.12
        AP.place(st["Dialogue"], AP.pan_stereo(np.stack([y, y], 1), pan), SAY[name], 0.0, g)
    used = {}
    for t, sid, g, pan, track in sound_cues():
        y, meta = lib.load(sid)
        sync = onset(y, SR)
        y = AP.pan_stereo(y, pan) if abs(pan) > 0.01 else y
        AP.place(st[track], y, t, sync, g)
        used[sid] = meta
    # music: playful theme stops dead on the crash, a tender bed under the apology, the theme returns while they build
    play = AP.music_stereo(DUR, workdir)
    tender = tender_music(DUR, os.path.join(workdir, "music_tender.wav"))
    gA = np.interp(tt, [0, T["hit"] - 0.02, T["hit"] + 0.1, B - 0.1, B + 0.6, B + 3.5, T["s5"], T["end"] - 1.0, T["end"]],
                   [-3, -3, -70, -70, -26, -10, -6, -4, -40])
    gB = np.interp(tt, [0, T["look"], T["s3"] + 1.5, B, B + 2.5, T["end"]], [-70, -70, -15, -15, -70, -70])
    d_env = AP.envelope(st["Dialogue"]) / (np.max(np.abs(st["Dialogue"])) + 1e-9)
    duck = -10 * np.clip(d_env * 2.2, 0, 1)
    st["Music"] = play * (10 ** ((gA + duck) / 20))[:, None] + tender * (10 ** ((gB + duck * 0.6) / 20))[:, None]
    st["Ambience"] = AP.garden_ambience(DUR) * (10 ** (np.interp(tt, [0, T["hit"], T["hit"] + 0.5, T["end"]], [-4, -4, 0, 0]) / 20))[:, None]
    for k in ("Dialogue", "Music"):
        st[k] = AP.CHAINS[k](st[k].T.astype(np.float32), SR).T.astype(np.float64)
    bal = dict(Dialogue=2.0, Foley=-1.0, SFX=-1.0, Music=-6.0, Ambience=-9.0)
    mix = sum(st[k] * 10 ** (bal[k] / 20) for k in st)
    f = int(0.6 * SR)
    mix[-f:] *= np.linspace(1, 0, f)[:, None]
    final = AP.master(mix, tp_limit=-1.6)
    os.makedirs(os.path.join(workdir, "stems"), exist_ok=True)
    for k, v in st.items():
        sf.write(os.path.join(workdir, "stems", f"{k}.wav"), (v * 10 ** (bal[k] / 20)).astype(np.float32), SR, subtype="PCM_24")
    mw = os.path.join(workdir, "master.wav")
    sf.write(mw, final.astype(np.float32), SR, subtype="PCM_24")
    json.dump({k: dict(file=v.get("file"), license=v.get("license"), author=v.get("author"), source=v.get("source"))
               for k, v in used.items()}, open(os.path.join(workdir, "sfx_credits.json"), "w"), ensure_ascii=False, indent=1)
    return mw


def write_srt(path_ar, path_en):
    def ts(x):
        ms = int(round(x * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    items = Caps(OUT_DIR).items
    for path, k in ((path_ar, 3), (path_en, 4)):
        with open(path, "w", encoding="utf-8") as f:
            for i, it in enumerate(items, 1):
                f.write(f"{i}\n{ts(it[0])} --> {ts(it[1])}\n{it[k]}\n\n")


# ------------------------------------------------------------------ vertical Short (9:16) cut from the episode
SHORT_SEGS = [(0.0, T["l1"] + D["l1_alone"] + 0.05),                 # crash, the hat, "only you are left…"
              (T["z2"] - 0.15, T["z2"] + D["z2_sorry"] + 0.25),       # "I'm sorry, Lulu…"
              (T["z3"] - 0.1, T["l3"] + D["l3_yes"] + 0.3),           # "can I help?" … "yes!"
              (T["flag"] + 0.0, T["flag"] + 1.6)]                     # payoff: the flag goes on


def camera_v(t):
    Z2, L2, Z3, L3 = T["z2"], T["l2"], T["z3"], T["l3"]
    zc = (548.0, 470.0, 1.75)   # close on Zaqzouq sitting on the block
    lc = (372.0, 455.0, 1.6)    # close on Lulu sitting
    keys = [(0.0, (575.0, 470.0, 1.5)), (0.5, (585.0, 470.0, 1.5)), (0.85, (990.0, 500.0, 1.45)),
            (1.5, (985.0, 500.0, 1.3)), (3.2, (850.0, 490.0, 1.18)), (4.1, (700.0, 490.0, 1.25)), (4.9, (640.0, 470.0, 1.35)),
            (6.3, (840.0, 480.0, 1.45)), (7.3, (862.0, 500.0, 1.75)), (8.2, (862.0, 500.0, 1.75)),
            (8.21, (400.0, 450.0, 1.55)), (T["l1"] + D["l1_alone"] + 0.1, (400.0, 450.0, 1.55)),
            (Z2 - 0.2, zc), (Z2 + D["z2_sorry"] + 0.2, zc),                       # he apologises (close on him)
            (Z3 - 0.11, zc), (Z3 + D["z3_help"] + 0.15, zc),                      # he offers help
            (Z3 + D["z3_help"] + 0.16, lc), (L3 + 0.35, lc),                       # her answer comes (close on her)
            (L3 + 0.9, (450.0, 440.0, 1.25)), (T["flag"] - 0.1, (560.0, 430.0, 1.45)), (T["end"], (560.0, 430.0, 1.45))]
    cx, cy, z = K(t, keys)
    sh = 7 * (1 - seg(t, T["hit"], T["hit"] + 0.3)) if T["hit"] <= t < T["hit"] + 0.3 else 0.0
    return z, cx, cy, sh


def render_short(film, out_mp4, w=1080, h=1920):
    S = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    ctx = cairo.Context(S)
    pic = out_mp4.replace(".mp4", "_picture.mp4")
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{w}x{h}", "-r", str(FPS),
                           "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", pic], stdin=subprocess.PIPE)
    for a, b in SHORT_SEGS:
        for f in range(int(round((b - a) * FPS))):
            t = a + f / FPS
            ctx.set_source_rgb(1, 1, 1)
            ctx.paint()
            film.draw(ctx, t, w, h, cam=camera_v)
            S.flush()
            ff.stdin.write(bytes(S.get_data()))
    ff.stdin.close()
    assert ff.wait() == 0
    # sound: the same cuts from the episode master, 25 ms fades at each join
    y, sr = sf.read(os.path.join(OUT_DIR, "master.wav"), always_2d=True)
    parts = []
    for a, b in SHORT_SEGS:
        n = int(round((b - a) * FPS)) * sr // FPS
        c = y[int(a * sr):int(a * sr) + n].copy()
        f = int(0.025 * sr)
        c[:f] *= np.linspace(0, 1, f)[:, None]
        c[-f:] *= np.linspace(1, 0, f)[:, None]
        parts.append(c)
    aw = out_mp4.replace(".mp4", "_audio.wav")
    sf.write(aw, np.concatenate(parts), sr, subtype="PCM_24")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", pic, "-i", aw, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
                    "-b:a", "256k", "-shortest", "-movflags", "+faststart", out_mp4], check=True)
    return out_mp4


if __name__ == "__main__":
    film = Film()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "info"
    if cmd == "info":
        for k, v in T.items():
            print(f"{k:7s} {v:6.2f}")
    elif cmd == "frames":
        ts = [float(x) for x in sys.argv[2:]]
        print(contact(film, ts, os.path.join(OUT_DIR, "preview.jpg")))
    elif cmd == "picture":
        print(film.render(os.path.join(OUT_DIR, "picture.mp4")))
    elif cmd == "short":
        print(render_short(film, os.path.join(OUT_DIR, SLUG + "_short1.mp4")))
    elif cmd == "sound":
        print(build_sound())
    elif cmd == "mux":
        mp4 = os.path.join(OUT_DIR, SLUG + ".mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", os.path.join(OUT_DIR, "picture.mp4"), "-i", os.path.join(OUT_DIR, "master.wav"),
                        "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
                        "-shortest", "-movflags", "+faststart", mp4], check=True)
        write_srt(os.path.join(OUT_DIR, SLUG + ".ar.srt"), os.path.join(OUT_DIR, SLUG + ".en.srt"))
        print(mp4)
