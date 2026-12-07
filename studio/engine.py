"""Zaqzouq episode engine: turns an episode spec (JSON) into a finished 1080p episode, Shorts, captions and a thumbnail.

AI writes specs (story, beats, words); this code does the repetitive work without AI.
Spec: {"slug","title_ar","title_en","lesson_ar","lesson_en","bpm", "beats":[{"type":..., "dur":..., ...}],
       "shorts":[{"beats":[i,j],"hook_ar","hook_en"}]}
Beat types: intro_pop, enter, hello, count, colors, ball_bonk, dance, lesson, peekaboo, goodbye.
Every render reports real progress through progress(done, total, label, frame_png_or_None).
"""
import json
import math
import os
import subprocess
import sys

import cairo
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from core import seg, ease_in_out, ease_out_back, blink_at, clamp, lerp, star, fill_stroke, hexc
from characters import draw_kid, draw_zaqzouq, draw_ball, dizzy_stars
from scenes import Garden, W, H

FPS = 24
GY = 622
SLOT = dict(lulu=390, zaq=640, timo=890)
FONTS = os.path.expanduser("~/.fonts")
AR_DIGITS = "٠١٢٣٤٥٦٧٨٩"
NUM_AR = ["صفر", "واحد", "اثنان", "ثلاثة", "أربعة", "خمسة", "ستة", "سبعة", "ثمانية", "تسعة", "عشرة"]
NUM_EN = ["zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"]
ITEMS_AR = dict(apple="تفاحة", star="نجمة", balloon="بالون", flower="وردة", heart="قلب", ball="كرة")


def spring(t, t0, amp, freq=2.6, damp=5.0):
    if t < t0:
        return 0.0
    d = t - t0
    return amp * math.exp(-damp * d) * math.cos(2 * math.pi * freq * d)


def hop(t, t0, dur, height):
    if t0 - 0.12 <= t < t0:
        return 0.0, 1 - 0.22 * seg(t, t0 - 0.12, t0)
    if t0 <= t < t0 + dur:
        u = (t - t0) / dur
        return height * 4 * u * (1 - u), 1.0 + 0.18 * math.cos(math.pi * u) * (1 if u < 0.5 else -0.3)
    if t >= t0 + dur:
        return 0.0, 1.0 - spring(t, t0 + dur, 0.22, 3.0, 7.0)
    return 0.0, 1.0


def walk_pose(t, t0, t1, x0, x1, stride=0.9):
    u = ease_in_out(seg(t, t0, t1)) if t1 > t0 else 1
    moving = t0 <= t < t1
    ph = (t - t0) * 2 * math.pi / stride * 2 if moving else 0
    s = math.sin(ph) if moving else 0
    pose = dict(leg_l=0.42 * s, leg_r=-0.42 * s, arm_l=0.18 + 0.35 * s, arm_r=0.18 + 0.35 * s,
                bob=7 * abs(math.sin(ph)) if moving else 0, hair_sway=-0.6 * math.sin(ph) if moving else 0)
    return lerp(x0, x1, u), pose


# ---------------- props ----------------
def draw_item(ctx, kind, x, y, r, t, color=None):
    ctx.save()
    ctx.translate(x, y)
    ctx.rotate(0.08 * math.sin(t * 3 + x))
    if kind == "apple":
        # one round body with a soft dip at the top and bottom (reads as an apple, not two balls)
        ctx.move_to(0, -r * 0.62)
        ctx.curve_to(r * 0.45, -r * 1.05, r * 1.15, -r * 0.55, r * 0.95, r * 0.25)
        ctx.curve_to(r * 0.8, r * 0.85, r * 0.3, r * 1.05, 0, r * 0.88)
        ctx.curve_to(-r * 0.3, r * 1.05, -r * 0.8, r * 0.85, -r * 0.95, r * 0.25)
        ctx.curve_to(-r * 1.15, -r * 0.55, -r * 0.45, -r * 1.05, 0, -r * 0.62)
        ctx.close_path()
        fill_stroke(ctx, hexc(color or "#FF4D4D"), 4)
        ctx.save()
        ctx.translate(-r * 0.42, -r * 0.25)
        ctx.rotate(-0.5)
        ctx.scale(1, 1.8)
        ctx.arc(0, 0, r * 0.13, 0, 2 * math.pi)
        ctx.restore()
        ctx.set_source_rgba(1, 1, 1, 0.55)
        ctx.fill()
        ctx.move_to(0, -r * 0.55)
        ctx.curve_to(r * 0.1, -r * 0.9, r * 0.2, -r, r * 0.25, -r * 1.05)
        ctx.set_line_width(5)
        ctx.set_source_rgb(*hexc("#6B3E26"))
        ctx.stroke()
        ctx.save()
        ctx.translate(r * 0.35, -r * 0.85)
        ctx.scale(1, 0.5)
        ctx.arc(0, 0, r * 0.3, 0, 2 * math.pi)
        ctx.restore()
        fill_stroke(ctx, hexc("#5CB850"), 3)
    elif kind == "star":
        star(ctx, 0, 0, r, 5, 0.48)
        fill_stroke(ctx, hexc(color or "#FFD93B"), 4)
    elif kind == "heart":
        ctx.move_to(0, r * 0.8)
        ctx.curve_to(-r * 1.3, -r * 0.1, -r * 0.6, -r * 1.1, 0, -r * 0.4)
        ctx.curve_to(r * 0.6, -r * 1.1, r * 1.3, -r * 0.1, 0, r * 0.8)
        fill_stroke(ctx, hexc(color or "#FF5FA2"), 4)
    elif kind == "flower":
        for k in range(6):
            a = k * math.pi / 3 + t * 0.5
            ctx.arc(math.cos(a) * r * 0.55, math.sin(a) * r * 0.55, r * 0.42, 0, 2 * math.pi)
            fill_stroke(ctx, hexc(color or "#FF8FC8"), 3)
        ctx.arc(0, 0, r * 0.35, 0, 2 * math.pi)
        fill_stroke(ctx, hexc("#FFD93B"), 3)
    elif kind == "balloon":
        ctx.move_to(0, r * 1.05)
        ctx.curve_to(r * 0.2, r * 1.5, -r * 0.2, r * 1.8, r * 0.05, r * 2.4)
        ctx.set_source_rgb(*hexc("#6B6B6B"))
        ctx.set_line_width(2.5)
        ctx.stroke()
        ctx.save()
        ctx.scale(0.85, 1.05)
        ctx.arc(0, 0, r, 0, 2 * math.pi)
        ctx.restore()
        fill_stroke(ctx, hexc(color or "#4DA3FF"), 4)
        ctx.arc(-r * 0.3, -r * 0.35, r * 0.18, 0, 2 * math.pi)
        ctx.set_source_rgba(1, 1, 1, 0.6)
        ctx.fill()
    else:  # ball
        draw_ball(ctx, 0, 0, r, t * 2)
    ctx.restore()


# ---------------- text overlays (Pillow + raqm for correct Arabic) ----------------
class TextCache:
    def __init__(self, workdir):
        self.dir = os.path.join(workdir, "text")
        os.makedirs(self.dir, exist_ok=True)
        self.cache = {}
        self.fa = lambda s: ImageFont.truetype(os.path.join(FONTS, "Lalezar.ttf"), s)
        self.fe = lambda s: ImageFont.truetype(os.path.join(FONTS, "Fredoka-Bold.ttf"), s)

    def caption(self, ar, en, width=1920):
        key = ("cap", ar, en, width)
        if key not in self.cache:
            img = Image.new("RGBA", (width, 260), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            size = 100
            while size > 50 and d.textlength(ar, font=self.fa(size), direction="rtl", language="ar") > width * 0.9:
                size -= 6
            d.text((width // 2, 110), ar, font=self.fa(size), fill="#FFC400", anchor="ms", stroke_width=10,
                   stroke_fill="#2A1A26", direction="rtl", language="ar")
            if en:
                d.text((width // 2, 205), en, font=self.fe(58), fill="white", anchor="ms", stroke_width=8, stroke_fill="#FF5FA2")
            self.cache[key] = self._surf(img, key)
        return self.cache[key]

    def big(self, ar, en, color="#FFC400"):
        key = ("big", ar, en, color)
        if key not in self.cache:
            img = Image.new("RGBA", (900, 520), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.text((450, 300), ar, font=self.fa(300), fill=color, anchor="ms", stroke_width=16, stroke_fill="#2A1A26",
                   direction="rtl", language="ar")
            if en:
                d.text((450, 440), en, font=self.fe(110), fill="white", anchor="ms", stroke_width=12, stroke_fill="#2A1A26")
            self.cache[key] = self._surf(img, key)
        return self.cache[key]

    def card(self, ar, en):
        key = ("card", ar, en)
        if key not in self.cache:
            img = Image.new("RGBA", (1500, 520), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.rounded_rectangle((20, 20, 1480, 500), 60, fill="#FFFFFFEE", outline="#2A1A26", width=10)
            size = 120
            while size > 60 and d.textlength(ar, font=self.fa(size), direction="rtl", language="ar") > 1340:
                size -= 6
            d.text((750, 250), ar, font=self.fa(size), fill="#FF5FA2", anchor="ms", direction="rtl", language="ar")
            d.text((750, 400), en, font=self.fe(70), fill="#2A6BD8", anchor="ms")
            self.cache[key] = self._surf(img, key)
        return self.cache[key]

    def _surf(self, img, key):
        p = os.path.join(self.dir, f"t{len(self.cache)}.png")
        img.save(p)
        return cairo.ImageSurface.create_from_png(p)


# ---------------- the episode ----------------
class Episode:
    def __init__(self, spec, workdir):
        self.spec, self.workdir = spec, workdir
        os.makedirs(workdir, exist_ok=True)
        self.bg = Garden()
        self.txt = TextCache(workdir)
        self.beats, t = [], 0.0
        present = set()
        for i, b in enumerate(spec["beats"]):
            b = dict(b)
            b["dur"] = float(b.get("dur") or self._default_dur(b))
            b["t0"], b["t1"], b["i"] = t, t + b["dur"], i
            if b["type"] in ("intro_pop", "peekaboo") or (i == 0 and b["type"] != "enter"):
                present.add("zaq")  # Zaqzouq is the host: an opening hook that is not an entrance brings him on
            b["present_before"] = set(present)
            if b["type"] == "enter":
                present.add(b["who"])
            self.beats.append(b)
            t += b["dur"]
        self.dur = t
        self.cues, self.captions = [], []
        for b in self.beats:
            self._plan(b)
        # beak lip-sync: every Zaqzouq voice cue opens and chatters his beak for the length of that sound
        TALK_LEN = dict(chirps_happy=0.9, chirps_laugh=1.0, chirp_surprised=0.35, chirp_question=0.45, dizzy=1.1)
        self._talk = sorted((c["t"], TALK_LEN.get(c["kind"], 0.5)) for c in self.cues if c["track"] == "Dialogue")

    @staticmethod
    def _default_dur(b):
        return dict(intro_pop=3.0, enter=3.4, hello=3.5, count=2.6 * int(b.get("n", 5)) + 2.5,
                    colors=3.0 * len(b.get("list", [])) + 2.0, ball_bonk=10.5, dance=2.0 * int(b.get("bars", 6)),
                    lesson=6.0, peekaboo=7.0, goodbye=5.0)[b["type"]]

    # ---- sound map + captions (planned once, from the same timeline the animation uses) ----
    def cue(self, track, t, kind, gain=0.0, pan=0.0, label=""):
        self.cues.append(dict(track=track, t=round(t, 3), kind=kind, gain=gain, pan=pan, label=label))

    def cap(self, a, b, ar, en):
        self.captions.append((a, b, ar, en))

    def _plan(self, b):
        t0, d, typ = b["t0"], b["dur"], b["type"]
        if b.get("caption_ar"):
            self.cap(t0 + 0.2, t0 + d - 0.2, b["caption_ar"], b.get("caption_en", ""))
        if typ == "intro_pop":
            self.cue("CartoonSFX", t0 + 0.15, "whistle_rise", -10, 0, "pop-up rise")
            self.cue("CartoonSFX", t0 + 0.5, "pop_large", -6, 0, "pops out")
            self.cue("Dialogue", t0 + 0.78, "chirp_surprised", -2, 0, "surprised chirp")
        elif typ == "enter":
            side = -1 if b.get("from", "left") == "left" else 1
            for k in range(int((d - 0.8) / 0.45)):
                self.cue("Foley", t0 + 0.1 + k * 0.45, "step_grass", -9, 0.5 * side * (1 - k / 8), "footstep")
            self.cue("Dialogue", t0 + d - 0.7, "chirps_happy", -4, 0, "happy chirps")
        elif typ == "hello":
            self.cue("CartoonSFX", t0 + 0.3, "pop_small", -8)
            self.cue("Dialogue", t0 + 0.6, "chirps_happy", -3)
            self.cue("CartoonSFX", t0 + 1.2, "shimmer_short", -10)
        elif typ == "count":
            n, item = int(b.get("n", 5)), b.get("item", "apple")
            name = ITEMS_AR.get(item, item)
            for k in range(1, n + 1):
                tk = t0 + 1.0 + (k - 1) * 2.6
                self.cue("CartoonSFX", tk, "pop_medium", -6, (k - (n + 1) / 2) / n, f"item {k}")
                self.cue("CartoonSFX", tk + 0.25, "spring", -9, 0, "zaq hop")
                self.cap(tk, tk + 2.4, f"{NUM_AR[k]} {name if k == 1 else ''}".strip(), NUM_EN[k])
            self.cue("CartoonSFX", t0 + d - 1.3, "confetti", -8, 0, "count done")
            self.cap(t0 + d - 1.4, t0 + d - 0.1, b.get("done_ar", "أحسنتم!"), b.get("done_en", "Well done!"))
        elif typ == "colors":
            for k, c in enumerate(b.get("list", [])):
                tk = t0 + 0.8 + k * 3.0
                self.cue("CartoonSFX", tk, "whoosh", -10, 0, "balloon rises")
                self.cue("CartoonSFX", tk + 0.9, "pop_small", -8)
                self.cap(tk + 0.3, tk + 2.8, c["ar"], c["en"])
        elif typ == "ball_bonk":
            self.cue("Foley", t0 + 1.62, "kick", 0, 0.4, "kick")
            self.cue("Transitions", t0 + 1.66, "whoosh", -6, 0.2, "ball up")
            self.cue("Dialogue", t0 + 3.4, "chirp_question", -3)
            self.cue("CartoonSFX", t0 + 4.4, "whistle_drop", -6, 0, "falling")
            self.cue("CartoonSFX", t0 + 5.0, "bonk", 0, 0, "BONK")
            self.cue("CartoonSFX", t0 + 5.08, "spring", -6)
            self.cue("Dialogue", t0 + 5.3, "dizzy", -2, 0, "dizzy")
            self.cue("Dialogue", t0 + 8.05, "chirps_laugh", -2, 0, "laugh")
        elif typ == "dance":
            for k in range(int(b.get("bars", 6)) * 2):
                self.cue("CartoonSFX", t0 + 0.5 + k * 1.0, "spring", -10, (-0.3 if k % 2 else 0.3), "dance hop")
                self.cue("Foley", t0 + 0.5 + k * 1.0 + 0.45, "soft_land", -8, 0, "landing")
        elif typ == "lesson":
            self.cue("CartoonSFX", t0 + 0.3, "shimmer_medium", -6, 0, "lesson card")
        elif typ == "peekaboo":
            f = min(1.0, d / 7.0)  # same scaling as the animation
            self.cue("Foley", t0 + 0.4 * f, "step_grass", -9)
            self.cue("CartoonSFX", t0 + 3.2 * f, "pop_large", -5, 0, "peekaboo!")
            self.cue("Dialogue", t0 + 3.35 * f, "chirps_laugh", -3)
        elif typ == "goodbye":
            self.cue("CartoonSFX", t0 + 0.8, "shimmer_medium", -6)
            self.cue("Dialogue", t0 + 1.0, "chirps_happy", -3)

    # ---- animation state ----
    def beat_at(self, t):
        for b in self.beats:
            if b["t0"] <= t < b["t1"]:
                return b
        return self.beats[-1]

    def actors(self, t):
        b = self.beat_at(t)
        u, d = t - b["t0"], b["dur"]
        A = {}
        for who in ("lulu", "timo"):
            if who in b["present_before"] or (b["type"] == "enter" and b["who"] == who):
                p = dict(blink=blink_at(t, 3.1 + (0.2 if who == "timo" else 0), 1.1 if who == "lulu" else 2.0),
                         look=(0.6 if who == "lulu" else -0.6, 0), facing=1 if who == "lulu" else -1)
                p["bob"] = 2.5 * math.sin(t * 2 * math.pi * (0.9 if who == "lulu" else 0.85))
                A[who] = [SLOT[who], p]
        if "zaq" in b["present_before"] or b["type"] == "intro_pop":
            A["zaq"] = [SLOT["zaq"], dict(blink=blink_at(t, 2.7, 0.3), tuft=0.15 * math.sin(t * 3), scarf_wave=math.sin(t * 2.5),
                                          wing_l=0.2 + 0.05 * math.sin(t * 4), wing_r=0.2 + 0.05 * math.sin(t * 4 + 1),
                                          squash=1.0 + 0.025 * math.sin(t * 2 * math.pi))]
        props, fx = [], []
        getattr(self, "_a_" + b["type"])(b, u, d, t, A, props, fx)
        if "zaq" in A:
            for c, ln in getattr(self, "_talk", ()):
                if c <= t < c + ln:
                    env = math.sin(math.pi * (t - c) / ln)
                    talk = env * (0.3 + 0.35 * abs(math.sin((t - c) * 2 * math.pi * 6)))
                    z = A["zaq"][1]
                    z["beak_open"] = max(z.get("beak_open", 0) or 0, talk)
                    break
        return A, props, fx

    def _a_intro_pop(self, b, u, d, t, A, props, fx):
        z = A["zaq"][1]
        k = ease_out_back(seg(u, 0.15, 0.6), 2.2)
        z.update(bob=-140 * (1 - k), squash=1 + spring(u, 0.6, 0.18, 3.2, 6), mood="surprised", look=(0, 0.2),
                 beak_open=0.8 if 0.75 < u < 1.15 else 0, wing_l=0.2 + 1.1 * seg(u, 0.7, 0.85) * (1 - seg(u, 1.3, 1.6)),
                 wing_r=0.2 + 1.1 * seg(u, 0.7, 0.85) * (1 - seg(u, 1.3, 1.6)))
        if u > 1.7:
            z.update(mood="happy", look=(-0.6, 0))
        if 0.7 <= u < 1.9:
            fx.append(("bang", SLOT["zaq"] + 70, GY - 170, ease_out_back(seg(u, 0.7, 0.9))))

    def _a_enter(self, b, u, d, t, A, props, fx):
        who = b["who"]
        side = -1 if b.get("from", "left") == "left" else 1
        x, pose = walk_pose(u, 0, d - 0.8, SLOT[who] + side * 900, SLOT[who])
        A[who][0] = x
        A[who][1].update(pose)
        A[who][1]["facing"] = -side
        if u > d - 0.8:
            w = seg(u, d - 0.8, d - 0.6)
            A[who][1].update(arm_r=lerp(0.18, 2.55, w) + 0.32 * math.sin(t * 12) * w, mouth_open=0.4 + 0.3 * math.sin(t * 9))
        for o, (ox, op) in A.items():
            if o != who:
                look = 0.8 if A[who][0] > ox else -0.8
                op["look"] = (look, 0)
                if o != "zaq":
                    op["facing"] = 1 if look > 0 else -1
                elif u > d - 0.8:
                    op.update(beak_open=0.5 * max(0, math.sin(t * 18)), wing_l=0.3 + 0.6 * abs(math.sin(t * 9)),
                              wing_r=0.3 + 0.6 * abs(math.sin(t * 9)))

    def _a_hello(self, b, u, d, t, A, props, fx):
        for who, (x, p) in A.items():
            w = seg(u, 0.2, 0.45) * (1 - seg(u, d - 0.4, d))
            p["look"] = (0, 0.1)
            if who == "zaq":
                p.update(wing_r=0.3 + 1.1 * w + 0.4 * math.sin(t * 10) * w, beak_open=0.5 * max(0, math.sin(t * 12)) * w)
                bb, sq = hop(u, 0.5, 0.42, 45)
                p.update(bob=bb, squash=sq)
            else:
                p.update(arm_r=0.18 + 2.4 * w + 0.32 * math.sin(t * 12 + len(who)) * w, mouth_open=0.4 + 0.3 * math.sin(t * 9) * w)

    def _a_count(self, b, u, d, t, A, props, fx):
        n, item = int(b.get("n", 5)), b.get("item", "apple")
        for k in range(1, n + 1):
            tk = 1.0 + (k - 1) * 2.6
            if u >= tk:
                s = ease_out_back(seg(u, tk, tk + 0.35))
                per = 5 if n > 5 else n
                row, col = (k - 1) // per, (k - 1) % per
                x = 640 + (col - (per - 1) / 2) * 125
                y = (215 if n <= 5 else 160 + row * 120) + 14 * math.sin(t * 2 + k)
                props.append((item, x, y, 52 * s, b.get("color")))
            if tk <= u < tk + 2.4:
                fx.append(("big", AR_DIGITS[k] if k < 10 else "١٠", str(k), seg(u, tk, tk + 0.3), 1 - seg(u, tk + 2.1, tk + 2.4)))
        kk = int((u - 1.0) // 2.6) + 1
        tk = 1.0 + (kk - 1) * 2.6
        z = A.get("zaq")
        if z and 1 <= kk <= n:
            bb, sq = hop(u, tk + 0.2, 0.42, 60)
            z[1].update(bob=bb, squash=sq, look=(0, -0.8), beak_open=0.5 if tk + 0.2 < u < tk + 0.5 else 0,
                        wing_l=0.3 + 0.9 * seg(u, tk + 0.2, tk + 0.35) * (1 - seg(u, tk + 0.6, tk + 0.8)),
                        wing_r=0.3 + 0.9 * seg(u, tk + 0.2, tk + 0.35) * (1 - seg(u, tk + 0.6, tk + 0.8)))
        for who in ("lulu", "timo"):
            if who in A:
                p = A[who][1]
                p.update(look=(0.2 if who == "lulu" else -0.2, -0.8), arm_l=0.4 + 1.6 * abs(math.sin((u - 1) * math.pi / 2.6)) * (u > 1),
                         mouth_open=0.3 + 0.3 * abs(math.sin(t * 8)) if (u - 1) % 2.6 < 1.2 else 0.1)
        if u > d - 1.4:
            self._cheer(A, t, u - (d - 1.4))

    def _cheer(self, A, t, v):
        for who, (x, p) in A.items():
            bb, sq = hop(v, 0.1 + (0.05 if who == "timo" else 0), 0.45, 55)
            p.update(bob=bb, squash=sq, mood="happy")
            if who == "zaq":
                p.update(wing_l=1.3, wing_r=1.3, beak_open=0.5)
            else:
                p.update(arm_l=2.5, arm_r=2.5, mouth_open=0.7)

    def _a_colors(self, b, u, d, t, A, props, fx):
        lst = b.get("list", [])
        for k, c in enumerate(lst):
            tk = 0.8 + k * 3.0
            if u >= tk:
                rise = ease_in_out(seg(u, tk, tk + 0.9))
                x = 640 + (k - (len(lst) - 1) / 2) * min(170, 1100 / max(1, len(lst)))
                y = lerp(700, 230, rise) + 10 * math.sin(t * 2 + k)
                props.append(("balloon", x, y, 58, c["hex"]))
        for who, (x, p) in A.items():
            p["look"] = (0, -0.8)
            if who != "zaq":
                k = int((u - 0.8) // 3.0)
                p.update(arm_r=0.2 + 2.0 * (0 <= k < len(lst) and (u - 0.8) % 3.0 > 0.9 and (u - 0.8) % 3.0 < 2.4) * 1.0,
                         mouth_open=0.3 + 0.2 * math.sin(t * 8))
            else:
                bb, sq = hop((u - 0.8) % 3.0, 1.0, 0.4, 40) if u > 0.8 else (0, 1)
                p.update(bob=bb, squash=sq)

    def _a_ball_bonk(self, b, u, d, t, A, props, fx):
        zx = SLOT["zaq"]
        tm = A.get("timo")
        if tm:
            p = tm[1]
            k = seg(u, 1.45, 1.7)
            if u < 2.2:
                p.update(leg_r=-0.5 * seg(u, 1.0, 1.45) + 1.4 * k * (1 - seg(u, 1.9, 2.2)), lean=-0.1 * seg(u, 1.0, 1.45),
                         arm_l=0.2 + 0.8 * k, mouth_open=0.5 * k, look=(0.2, -0.6 * k))
        # ball path
        bx0 = SLOT["timo"] - 70
        if u < 1.62:
            props.append(("ball", bx0, GY - 30, 30, None))
        elif u < 2.6:
            v = seg(u, 1.62, 2.6)
            props.append(("ball", lerp(bx0, zx + 60, v), lerp(GY - 30, -80, ease_in_out(v) ** 0.6), 30, None))
        elif 4.4 <= u < 5.0:
            v = seg(u, 4.4, 5.0)
            props.append(("ball", zx, lerp(-80, GY - 150, v * v), 30, None))
        elif 5.0 <= u < 6.6:
            v = seg(u, 5.0, 6.6)
            props.append(("ball", lerp(zx, zx + 520, v), GY - 150 + 120 * v - 160 * abs(math.sin(v * math.pi * 2)) * (1 - v), 30, None))
        z = A["zaq"][1]
        for who, (x, p) in A.items():
            if 2.0 <= u < 5.0:
                p["look"] = (0.2 if who == "lulu" else -0.2 if who == "timo" else 0.3 * math.sin(u * 5), -1)
        if 2.6 <= u < 5.0:
            sh = math.sin((u - 2.8) * 5.5) if u > 2.8 else 0
            A["zaq"][0] = zx + 38 * sh * seg(u, 2.8, 3.2)
            z.update(feet=math.sin(t * 22), lean=-0.08 * sh, beak_open=0.4 if 3.4 < u < 3.7 else 0)
        if 5.0 <= u < 7.6:
            flat = clamp(1 - seg(u, 5.05, 5.5)) + spring(u, 5.5, 0.25, 3, 5)
            z.update(flat=clamp(flat, -0.2, 1), mood="dizzy", look=((u - 5) * 1.0, 0), wing_l=0.1, wing_r=0.1)
            fx.append(("dizzy", zx, GY - 120 + 40 * z["flat"]))
            for who in ("lulu", "timo"):
                if who in A:
                    g = seg(u, 5.0, 5.2)
                    A[who][1].update(mood="surprised", mouth_shape="o", mouth_open=0.7, arm_l=2.2 * g, arm_r=2.2 * g, look=(0.7 if who == "lulu" else -0.7, 0.3))
        if 5.0 <= u < 5.35:
            fx.append(("burst", zx, GY - 90, ease_out_back(seg(u, 5.0, 5.12)), 1 - seg(u, 5.15, 5.35)))
        if u >= 7.6:
            v = u - 7.6
            z.update(mood="laugh" if v > 0.4 else "happy", beak_open=0.5 + 0.5 * math.sin(t * 22),
                     wing_l=0.5 + 0.4 * math.sin(t * 22), wing_r=0.5 + 0.4 * math.sin(t * 22 + 0.5),
                     bob=abs(math.sin(v * math.pi * 4)) * 14, lean=math.sin(t * 40) * 0.25 * (1 - seg(v, 0, 0.4)))
            for who in ("lulu", "timo"):
                if who in A:
                    A[who][1].update(mood="laugh", mouth_open=0.6 + 0.3 * math.sin(t * 20), bob=6 * abs(math.sin(t * 10)), arm_l=0.6)

    def _a_dance(self, b, u, d, t, A, props, fx):
        k = int((u - 0.5) // 1.0) if u >= 0.5 else -1
        t_k = 0.5 + k * 1.0
        for who, (x, p) in A.items():
            off = dict(lulu=0.0, zaq=0.04, timo=0.08)[who]
            bb, sq = hop(u, t_k + off, 0.45, 60) if k >= 0 else (0, 1)
            up = seg(u, t_k, t_k + 0.15) * (1 - seg(u, t_k + 0.45, t_k + 0.6)) if k >= 0 else 0
            side = 1 if k % 2 else -1
            A[who][0] = SLOT[who] + 30 * side * ease_in_out(seg(u, t_k, t_k + 0.4)) if k >= 0 else SLOT[who]
            p.update(bob=bb, squash=sq, mood="happy", lean=0.1 * side * up, look=(side * 0.5, 0))
            if who == "zaq":
                p.update(wing_l=0.4 + 1.0 * up, wing_r=0.4 + 1.0 * up, beak_open=0.5 * up)
            else:
                p.update(arm_l=0.2 + 2.4 * up * (side > 0) + 0.3, arm_r=0.2 + 2.4 * up * (side < 0) + 0.3, mouth_open=0.6 * up,
                         leg_l=-0.25 * up, leg_r=0.25 * up, hair_sway=1.2 * math.sin((u - t_k) * 9))

    def _a_lesson(self, b, u, d, t, A, props, fx):
        fx.append(("card", b["ar"], b["en"], ease_out_back(seg(u, 0.2, 0.6)), 1 - seg(u, d - 0.4, d)))
        for who, (x, p) in A.items():
            p["look"] = (0, -0.5)
            if who == "zaq":
                p.update(beak_open=0.3 * max(0, math.sin(t * 10)) * (u < 2.5))
            else:
                p.update(head_tilt=0.12 * math.sin(t * 4), mouth_open=0.4 * abs(math.sin(t * 7)) * (1 < u < 3.5),
                         arm_l=1.0 + 0.3 * math.sin(t * 9) * (u > 3.5), arm_r=1.0 - 0.3 * math.sin(t * 9) * (u > 3.5))

    def _a_peekaboo(self, b, u, d, t, A, props, fx):
        # the gag is timed for 7 s; a shorter beat (a 3.4 s hook) plays the same hide-and-pop faster
        if d < 7.0:
            u, d = u * 7.0 / d, 7.0
        z = A["zaq"]
        if u < 1.2:
            z[0] = lerp(SLOT["zaq"], 1150, ease_in_out(seg(u, 0.2, 1.2)))
        elif u < 3.2:
            z[0] = 1150
            z[1]["bob"] = -200
        else:
            z[0] = 1150
            k = ease_out_back(seg(u, 3.2, 3.6), 2.0)
            z[1].update(bob=-200 * (1 - k) + 75 * min(k, 1.0) * (1 - seg(u, 4.3, 4.8)), mood="laugh" if u > 3.6 else "surprised", beak_open=0.6, wing_l=1.3, wing_r=1.3)
        if 4.8 <= u:
            z[0] = lerp(1150, SLOT["zaq"], ease_in_out(seg(u, 4.8, d - 0.2)))
            z[1].update(mood="happy")
        for who in ("lulu", "timo"):
            if who in A:
                p = A[who][1]
                if 1.2 <= u < 3.2:
                    p.update(look=(-0.5 if who == "lulu" else 0.5, 0.1 * math.sin(t * 3)), mouth_shape="o", mouth_open=0.3, head_tilt=0.15 * math.sin(t * 2))
                elif u >= 3.2:
                    p.update(mood="laugh", mouth_open=0.7, look=(0.8, 0), facing=1, arm_l=1.5, arm_r=1.5)
        fx.append(("bush", 1150, GY - 10))

    def _a_goodbye(self, b, u, d, t, A, props, fx):
        for who, (x, p) in A.items():
            if who == "zaq":
                p.update(wing_r=1.4 + 0.5 * math.sin(t * 9), beak_open=0.4 * max(0, math.sin(t * 6)), look=(0, 0.1))
            else:
                p.update(arm_r=2.5 + 0.35 * math.sin(t * 11 + len(who)), mouth_open=0.4 + 0.2 * math.sin(t * 7), look=(0, 0.1))
        if u > 1.2:
            fx.append(("title", ease_out_back(seg(u, 1.2, 1.7)), seg(u, 1.2, 1.8)))

    def camera(self, t):
        b = self.beat_at(t)
        u = t - b["t0"]
        z, cx, cy, shake = 1.0, 640, 360, 0
        if b["type"] == "intro_pop":
            z = 2.1 if u < 2.0 else lerp(2.1, 1.0, ease_in_out(seg(u, 2.0, 2.9)))
            cy = lerp(500, 360, ease_in_out(seg(u, 2.0, 2.9)))
        elif b["type"] == "ball_bonk" and 5.0 <= u < 6.6:
            z = 1.0 + 0.35 * ease_in_out(seg(u, 5.0, 5.25)) * (1 - ease_in_out(seg(u, 6.2, 6.6)))
            cy = 360 + 120 * (z - 1) / 0.35
            if u < 5.5:
                shake = 14 * (1 - seg(u, 5.0, 5.5))
                z += 0.05
        elif b["type"] == "goodbye":
            z = 1.0 + 0.08 * ease_in_out(seg(u, 0, b["dur"]))
        hw, hh = W / 2 / z, H / 2 / z
        return z, clamp(cx, hw + shake, W - hw - shake), clamp(cy, hh + shake, H - hh - shake), shake

    # ---- drawing ----
    def draw(self, ctx, t, out_w=1920, out_h=1080, vertical=False):
        A, props, fx = self.actors(t)
        z, cx, cy, sh = self.camera(t)
        ctx.save()
        if vertical:
            # 9:16: bring the cast toward the middle (x only) so they can be drawn big instead of small at the bottom
            V = lambda x: 640 + (x - 640) * 0.62  # noqa: E731
            A = {k: [V(v[0])] + list(v[1:]) for k, v in A.items()}
            props = [(k_, V(x_), y_, r_, c_) for k_, x_, y_, r_, c_ in props]
            fx = [(f[0], V(f[1])) + tuple(f[2:]) if f[0] in ("bang", "dizzy", "burst", "bush") else f for f in fx]
            s = out_w / 1080 * 1.95 * (1 + (z - 1) * 0.35)
            ctx.translate(out_w / 2 + math.sin(t * 90) * sh, out_h * 0.80 + math.cos(t * 77) * sh)
            ctx.scale(s, s)
            ctx.translate(-clamp(cx, 640, 660), -GY)
            ctx.rectangle(-400, -1400, W + 800, 1400)
            ctx.set_source_rgb(*hexc("#7CC8FF"))
            ctx.fill()
            ctx.rectangle(-400, H - 2, W + 800, 600)
            ctx.set_source_rgb(*hexc("#5DBB45"))
            ctx.fill()
        else:
            k = out_w / W
            ctx.scale(k, k)
            ctx.translate(W / 2 + math.sin(t * 90) * sh, H / 2 + math.cos(t * 77) * sh)
            ctx.scale(z, z)
            ctx.translate(-cx, -cy)
        self.bg.draw(ctx, t)
        for kind, x, y, r, col in props:
            if kind == "balloon":
                draw_item(ctx, kind, x, y, max(r, 0.5), t, col)
        for who in ("lulu", "timo"):
            if who in A:
                draw_kid(ctx, who, A[who][0], GY, 1.15, A[who][1], t)
        bush_fx = [f for f in fx if f[0] == "bush"]
        if "zaq" in A:
            ducking = A["zaq"][1].get("bob", 0) < 0
            if ducking:  # hiding behind the bush: nothing of him shows below the ground line
                ctx.save()
                ctx.rectangle(-4000, -4000, 12000, 4000 + GY + 8)
                ctx.clip()
            draw_zaqzouq(ctx, A["zaq"][0], GY + 6, 1.15, A["zaq"][1], t)
            if ducking:
                ctx.restore()
        for f in bush_fx:
            from scenes import _bush
            _bush(ctx, f[1], f[2], 1.25, "#4FAE45")
        for kind, x, y, r, col in props:
            if kind != "balloon" and r > 0.5:
                draw_item(ctx, kind, x, y, r, t, col)
        for f in fx:
            if f[0] == "dizzy":
                dizzy_stars(ctx, f[1], f[2], 55, t)
            elif f[0] == "burst":
                ctx.save()
                ctx.translate(f[1], f[2])
                ctx.scale(max(f[3], 0.02), max(f[3], 0.02))
                star(ctx, 0, 0, 70, points=9, inner=0.6, rot=t)
                ctx.set_source_rgba(1, 0.95, 0.4, 0.85 * f[4])
                ctx.fill()
                ctx.restore()
            elif f[0] == "bang":
                ctx.save()
                ctx.translate(f[1], f[2])
                ctx.scale(max(f[3], 0.02), max(f[3], 0.02))
                ctx.rotate(0.15)
                ctx.move_to(-9, -50)
                ctx.line_to(9, -50)
                ctx.line_to(5, -8)
                ctx.line_to(-5, -8)
                ctx.close_path()
                fill_stroke(ctx, hexc("#FF4D4D"), 4)
                ctx.arc(0, 8, 8, 0, 2 * math.pi)
                fill_stroke(ctx, hexc("#FF4D4D"), 4)
                ctx.restore()
        ctx.restore()
        # screen-space overlays
        sw = out_w
        for f in fx:
            if f[0] == "big":
                surf = self.txt.big(f[1], f[2])
                s = max(0.02, ease_out_back(f[3])) * (sw / 1920) * (1.1 if vertical else 0.55)
                self._blit(ctx, surf, sw * (0.5 if vertical else 0.84), out_h * (0.085 if vertical else 0.36), s, f[4])
            elif f[0] == "card":
                surf = self.txt.card(f[1], f[2])
                s = max(0.02, f[3]) * (sw / 1920) * (0.68 if vertical else 0.8)
                self._blit(ctx, surf, sw / 2, out_h * (0.14 if vertical else 0.27), s, f[4])
            elif f[0] == "title":
                surf = self.txt.card(self.spec["title_ar"], self.spec["title_en"])
                s = max(0.02, f[1]) * (sw / 1920) * (0.68 if vertical else 0.8)
                self._blit(ctx, surf, sw / 2, out_h * (0.14 if vertical else 0.3), s, f[2])
        for a, b, ar, en in self.captions:
            if a <= t < b:
                surf = self.txt.caption(ar, en, 1080 if vertical else 1920)
                s = max(0.02, ease_out_back(seg(t, a, a + 0.25))) * (sw / (1080 if vertical else 1920))
                self._blit(ctx, surf, sw / 2, out_h * (0.245 if vertical else 0.115), s * (1 if vertical else 0.85), 1 - seg(t, b - 0.15, b))
        for (a0, a1, rev) in ((0, 0.25, True), (self.dur - 0.5, self.dur, False)):
            if a0 <= t < a1:
                v = seg(t, a0, a1)
                ctx.set_source_rgba(1, 1, 1, (1 - v) if rev else v)
                ctx.paint()

    @staticmethod
    def _blit(ctx, surf, cx, cy, s, alpha):
        ctx.save()
        ctx.translate(cx, cy)
        ctx.scale(s, s)
        ctx.translate(-surf.get_width() / 2, -surf.get_height() / 2)
        ctx.set_source_surface(surf, 0, 0)
        ctx.paint_with_alpha(clamp(alpha))
        ctx.restore()

    # ---- rendering with real progress ----
    def render(self, out_mp4, t0=0.0, t1=None, size=(1920, 1080), vertical=False, progress=None, label="render", snap_every=48):
        t1 = self.dur if t1 is None else t1
        w, h = size
        S = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        ctx = cairo.Context(S)
        n = int(round((t1 - t0) * FPS))
        ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{w}x{h}",
                               "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                               "-pix_fmt", "yuv420p", "-movflags", "+faststart", out_mp4], stdin=subprocess.PIPE)
        snap = os.path.join(self.workdir, f"latest_{label}.jpg")
        for f in range(n):
            ctx.save()
            ctx.set_source_rgb(1, 1, 1)
            ctx.paint()
            ctx.restore()
            self.draw(ctx, t0 + f / FPS, w, h, vertical)
            S.flush()
            ff.stdin.write(bytes(S.get_data()))
            if progress and (f % snap_every == 0 or f == n - 1):
                frame = None
                if f % (snap_every * 5) == 0 or f == n - 1:
                    arr = np.ndarray((h, w, 4), np.uint8, S.get_data())[:, :, [2, 1, 0]]
                    Image.fromarray(arr).resize((w // 3, h // 3)).save(snap, quality=80)
                    frame = snap
                progress(f + 1, n, label, frame)
        ff.stdin.close()
        if ff.wait() != 0:
            raise RuntimeError("ffmpeg failed while encoding " + out_mp4)
        return out_mp4

    def write_srt(self, path_ar, path_en, t0=0.0, t1=None):
        t1 = self.dur if t1 is None else t1

        def ts(x):
            ms = int(round(x * 1000))
            return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
        caps = [c for c in sorted(self.captions) if c[1] > t0 and c[0] < t1]
        for path, k in ((path_ar, 2), (path_en, 3)):
            with open(path, "w", encoding="utf-8") as f:
                for i, c in enumerate(caps, 1):
                    f.write(f"{i}\n{ts(max(0, c[0] - t0))} --> {ts(min(t1, c[1]) - t0)}\n{c[k]}\n\n")

    def thumbnail(self, path, t=None):
        t = t if t is not None else next((b["t0"] + 6.0 for b in self.beats if b["type"] == "ball_bonk"), self.dur * 0.3)
        S = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1280, 720)
        ctx = cairo.Context(S)
        self.draw(ctx, t, 1280, 720)
        S.write_to_png(path + ".png")
        img = Image.open(path + ".png").convert("RGB")
        d = ImageDraw.Draw(img)
        fa = ImageFont.truetype(os.path.join(FONTS, "Lalezar.ttf"), 120)
        d.text((640, 150), self.spec["title_ar"], font=fa, fill="#FFC400", anchor="ms", stroke_width=12, stroke_fill="#2A1A26",
               direction="rtl", language="ar")
        img.save(path, quality=90)
        os.remove(path + ".png")
        return path
