"""Pilot: "الكورة الطايرة!" — Zaqzouq, Lulu and Timo in the garden (~24 s, no dialogue).

Story beats
 0.0-2.6  HOOK: Zaqzouq pops out of the grass right at the camera, surprised "!"
 2.6-6.0  Lulu walks in and waves; Zaqzouq hops over happily
 6.0-9.2  Timo walks in rolling his ball, then kicks it high
 9.2-12.0 Everyone looks up; Zaqzouq shuffles left/right under the ball
12.0-14.6 BONK! The ball lands on Zaqzouq: he flattens, dizzy birdies
14.6-16.4 He shakes it off and bursts out laughing
16.4-20.4 All three jump together on the beat
20.4-24.0 Bye-bye wave + title card
"""
import math
import os
import subprocess
import sys

import cairo
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(__file__))
from core import seg, ease_in_out, ease_out_back, ease_out_bounce, blink_at, clamp, lerp, star, fill_stroke, hexc
from characters import draw_kid, draw_zaqzouq, draw_ball, dizzy_stars
from scenes import Garden, W, H
import audio as A

FPS = 24
DUR = 24.0
GY = 622
OUTDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(OUTDIR, exist_ok=True)


def spring(t, t0, amp, freq=2.6, damp=5.0):
    if t < t0:
        return 0.0
    d = t - t0
    return amp * math.exp(-damp * d) * math.cos(2 * math.pi * freq * d)


def hop(t, t0, dur, height):
    """Returns (bob, squash) for a hop with anticipation, stretch and landing squash."""
    if t0 - 0.12 <= t < t0:
        return 0.0, 1 - 0.22 * seg(t, t0 - 0.12, t0)
    if t0 <= t < t0 + dur:
        u = (t - t0) / dur
        return height * 4 * u * (1 - u), 1.0 + 0.18 * math.cos(math.pi * u) * (1 if u < 0.5 else -0.3)
    if t >= t0 + dur:
        return 0.0, 1.0 - spring(t, t0 + dur, 0.22, 3.0, 7.0)
    return 0.0, 1.0


def walk(t, t_start, t_end, x0, x1, stride=0.9):
    u = ease_in_out(seg(t, t_start, t_end)) if t_end > t_start else 1
    x = lerp(x0, x1, u)
    moving = t_start <= t < t_end
    ph = (t - t_start) * 2 * math.pi / stride * 2 if moving else 0
    s = math.sin(ph) if moving else 0
    pose = dict(leg_l=0.42 * s, leg_r=-0.42 * s, arm_l=0.18 + 0.35 * s, arm_r=0.18 + 0.35 * s,
                bob=7 * abs(math.sin(ph)) if moving else 0, hair_sway=-0.6 * math.sin(ph) if moving else 0)
    return x, pose, moving


def title_card():
    path = os.path.join(OUTDIR, "title.png")
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    fa = ImageFont.truetype(os.path.expanduser("~/.fonts/Lalezar.ttf"), 150)
    fe = ImageFont.truetype(os.path.expanduser("~/.fonts/Fredoka-Bold.ttf"), 56)
    d.text((W // 2, 300), "زقزوق", font=fa, fill="#FFC400", anchor="ms", stroke_width=12, stroke_fill="white",
           direction="rtl", language="ar")
    d.text((W // 2, 380), "Zaqzouq Kids", font=fe, fill="#FF5FA2", anchor="ms", stroke_width=8, stroke_fill="white")
    img.save(path)
    return cairo.ImageSurface.create_from_png(path)


def zaq_state(t):
    p = dict(blink=blink_at(t, 2.7, 0.3), tuft=0.15 * math.sin(t * 3), scarf_wave=math.sin(t * 2.5),
             wing_l=0.2 + 0.05 * math.sin(t * 4), wing_r=0.2 + 0.05 * math.sin(t * 4 + 1))
    x = 640
    bob, sq = 0.0, 1.0 + 0.025 * math.sin(t * 2 * math.pi * 1.0)  # breathing
    # hook pop-up from the grass
    if t < 2.6:
        u = ease_out_back(seg(t, 0.15, 0.6), 2.2)
        bob = -140 * (1 - u)
        sq = 1 + spring(t, 0.6, 0.18, 3.2, 6)
        p.update(mood="surprised", look=(0, 0.2), beak_open=0.8 if 0.75 < t < 1.15 else 0.0,
                 wing_l=0.2 + 1.1 * seg(t, 0.7, 0.85) * (1 - seg(t, 1.3, 1.6)),
                 wing_r=0.2 + 1.1 * seg(t, 0.7, 0.85) * (1 - seg(t, 1.3, 1.6)))
        if 1.7 < t < 2.6:
            p.update(mood="happy", look=(-0.8, 0))
    # hops toward Lulu (3.4, 4.3) then back home (5.3)
    for t0, xa, xb in ((3.4, 640, 590), (4.2, 590, 545), (5.4, 545, 640)):
        if t >= t0 - 0.12:
            b, s = hop(t, t0, 0.42, 55)
            if t < t0 + 0.6:
                bob, sq = b, s
            x = lerp(xa, xb, ease_in_out(seg(t, t0, t0 + 0.42)))
    if 2.6 <= t < 6.2:
        p.update(facing=-1 if t < 5.3 else 1, look=(0.6, 0) if t < 5.3 else (0.5, 0),
                 beak_open=0.6 * max(0, math.sin(t * 18)) if 3.4 < t < 4.7 else 0)
        p["wing_l"] = p["wing_r"] = 0.3 + 0.6 * abs(math.sin(t * 9)) if 3.3 < t < 4.7 else 0.25
    if 6.2 <= t < 9.2:
        p.update(look=(0.8, 0.1))
    # look up and shuffle under the ball
    if 9.2 <= t < 12.0:
        sh = math.sin((t - 9.6) * 5.5) if t > 9.6 else 0
        x = 640 + 38 * sh * seg(t, 9.6, 10.0)
        p.update(look=(sh * 0.5, -1), feet=math.sin(t * 22), lean=-0.08 * sh,
                 beak_open=0.4 if 10.2 < t < 10.5 else 0)
        sq *= 1.04
    if t >= 9.2:
        x = x if t < 12.0 else 640
    # bonk
    if 12.0 <= t < 14.6:
        flat = clamp(1 - seg(t, 12.05, 12.5)) * 1.0 + spring(t, 12.5, 0.25, 3, 5)
        p.update(flat=clamp(flat, -0.2, 1), mood="dizzy", look=((t - 12) * 1.0, 0),
                 lean=0.12 * math.sin(t * 6) * seg(t, 12.4, 12.8), wing_l=0.1, wing_r=0.1)
    # shake off + laugh
    if 14.6 <= t < 16.4:
        shake = math.sin(t * 40) * 0.25 * (1 - seg(t, 14.6, 15.0)) if t < 15.0 else 0
        p.update(lean=shake, mood="laugh" if t > 15.0 else "happy",
                 beak_open=0.5 + 0.5 * math.sin(t * 22) if t > 15.0 else 0,
                 wing_l=0.5 + 0.4 * math.sin(t * 22), wing_r=0.5 + 0.4 * math.sin(t * 22 + 0.5))
        b = abs(math.sin((t - 15.0) * math.pi * 4)) * 14 if t > 15.0 else 0
        bob, sq = b, 1 + 0.06 * math.sin(t * 25)
    # group jumps on the beat
    for t0 in (16.5, 17.5, 18.5, 19.5):
        if t0 - 0.12 <= t < t0 + 0.9:
            bob, sq = hop(t, t0, 0.45, 70)
            p.update(mood="happy", wing_l=0.4 + 0.9 * seg(t, t0, t0 + 0.2), wing_r=0.4 + 0.9 * seg(t, t0, t0 + 0.2),
                     beak_open=0.5 if t0 < t < t0 + 0.3 else 0)
    if t >= 20.4:
        p.update(mood="happy", wing_r=1.4 + 0.5 * math.sin(t * 9), wing_l=0.25, beak_open=0.4 * max(0, math.sin(t * 6)))
    p.update(bob=bob, squash=sq)
    return x, p


def lulu_state(t):
    x, pose, moving = walk(t, 2.4, 4.6, -160, 410)
    pose.update(blink=blink_at(t, 3.3, 1.1), look=(0.7, 0))
    pose["bob"] = pose.get("bob", 0) + 2.5 * math.sin(t * 2 * math.pi * 0.9)
    if 4.6 <= t < 6.2:  # wave hello
        w = seg(t, 4.6, 4.85)
        pose.update(arm_r=lerp(0.18, 2.55, w) + 0.32 * math.sin(t * 12) * w, mouth_open=0.5 + 0.3 * math.sin(t * 9),
                    head_tilt=0.1 * w, mood="happy")
    if 6.2 <= t < 9.2:
        pose.update(look=(1, 0.1), head_tilt=0.05 * math.sin(t * 2))
    if 9.2 <= t < 12.0:
        pose.update(look=(0.3, -1), head_tilt=-0.15, arm_r=0.6, brows=0.6)
    if 12.0 <= t < 14.6:
        g = seg(t, 12.0, 12.2)
        pose.update(mood="surprised", mouth_shape="o", mouth_open=0.7, arm_l=2.3 * g, arm_r=2.3 * g,
                    look=(0.7, 0.3), squash=1 + spring(t, 12.0, 0.08, 3, 5), lean=0.05)
    if 14.6 <= t < 16.4:
        pose.update(mood="laugh" if t > 15.1 else "happy", mouth_open=0.6 + 0.3 * math.sin(t * 20),
                    arm_l=0.5, arm_r=0.5 + 0.2 * math.sin(t * 20), bob=6 * abs(math.sin(t * 10)) if t > 15.1 else 0,
                    head_tilt=0.12 * math.sin(t * 10) if t > 15.1 else 0)
    for t0 in (16.5, 17.5, 18.5, 19.5):
        if t0 - 0.12 <= t < t0 + 0.9:
            b, s = hop(t, t0 + 0.04, 0.45, 60)
            up = seg(t, t0, t0 + 0.15) * (1 - seg(t, t0 + 0.45, t0 + 0.6))
            pose.update(bob=b, squash=s, arm_l=0.2 + 2.4 * up, arm_r=0.2 + 2.4 * up, mood="happy",
                        mouth_open=0.6 * up, leg_l=-0.25 * up, leg_r=0.25 * up, hair_sway=1.2 * math.sin((t - t0) * 9))
    if t >= 20.4:
        pose.update(arm_r=2.5 + 0.35 * math.sin(t * 11), mouth_open=0.4 + 0.2 * math.sin(t * 7), look=(0, 0.1))
    return x, pose


def timo_state(t):
    x, pose, moving = walk(t, 5.8, 8.0, 1450, 900)
    pose.update(facing=-1, blink=blink_at(t, 2.9, 2.0), look=(0.6, 0.1))
    pose["bob"] = pose.get("bob", 0) + 2.5 * math.sin(t * 2 * math.pi * 0.85 + 1)
    if 8.0 <= t < 9.2:  # wind-up and kick
        k = seg(t, 8.45, 8.7)
        pose.update(leg_r=-0.5 * seg(t, 8.0, 8.45) + 1.4 * k * (1 - seg(t, 8.9, 9.2)), lean=-0.1 * seg(t, 8.0, 8.45),
                    arm_l=0.2 + 0.8 * k, arm_r=0.2 + 0.6 * k, mouth_open=0.5 * k, mood="happy", look=(0.2, -0.6 * k))
    if 9.2 <= t < 12.0:
        pose.update(look=(-0.2, -1), head_tilt=0.15, arm_l=0.3 + 0.2 * math.sin(t * 3), mouth_shape="o", mouth_open=0.3)
    if 12.0 <= t < 14.6:
        g = seg(t, 12.0, 12.2)
        pose.update(mood="surprised", mouth_shape="o", mouth_open=0.8, arm_l=2.2 * g, arm_r=1.0 * g, look=(0.7, 0.3),
                    squash=1 + spring(t, 12.0, 0.08, 3, 5))
    if 14.6 <= t < 16.4:
        pose.update(mood="laugh" if t > 15.2 else "happy", mouth_open=0.7 + 0.3 * math.sin(t * 18), lean=-0.1 if t > 15.2 else 0,
                    arm_l=1.2 if t > 15.2 else 0.3, bob=5 * abs(math.sin(t * 11)) if t > 15.2 else 0)
    for t0 in (16.5, 17.5, 18.5, 19.5):
        if t0 - 0.12 <= t < t0 + 0.9:
            b, s = hop(t, t0 + 0.08, 0.45, 60)
            up = seg(t, t0, t0 + 0.15) * (1 - seg(t, t0 + 0.45, t0 + 0.6))
            pose.update(bob=b, squash=s, arm_l=0.2 + 2.4 * up, arm_r=0.2 + 2.4 * up, mood="happy", mouth_open=0.6 * up,
                        leg_l=-0.25 * up, leg_r=0.25 * up)
    if t >= 20.4:
        pose.update(arm_l=2.5 + 0.35 * math.sin(t * 11 + 1), mouth_open=0.4 + 0.2 * math.sin(t * 7 + 1), look=(0, 0.1))
    return x, pose


def ball_state(t, zx):
    """Ball: rolls in with Timo, kicked at 8.6, flies off-screen, drops onto Zaqzouq at 12.0, bounces away."""
    if t < 5.8:
        return None
    if t < 8.6:
        tx, _, _ = walk(t, 5.8, 8.0, 1450, 900)
        bx = tx - 70
        return bx, GY - 30, -(bx - 1450) / 30
    if t < 9.4:  # up and out
        u = seg(t, 8.6, 9.4)
        return lerp(830, 700, u), lerp(GY - 30, -120, ease_in_out(u) ** 0.7), t * 12
    if t < 12.0:
        return None if t < 11.5 else (zx, lerp(-100, GY - 150, seg(t, 11.5, 12.0) ** 2), t * 8)
    # bounce off and roll away to the right
    u = seg(t, 12.0, 14.0)
    bx = lerp(zx, 1180, u)
    by = GY - 30 - 220 * abs(math.sin(u * math.pi * 2.2)) * (1 - u)
    if t > 14.0:
        bx, by = 1180, GY - 30
    return bx, by, u * 25


def camera(t):
    """zoom, cx, cy, shake."""
    if t < 2.0:
        z = 2.1
    else:
        z = lerp(2.1, 1.0, ease_in_out(seg(t, 2.0, 2.9)))
    cx, cy = 640, lerp(500, 360, ease_in_out(seg(t, 2.0, 2.9)))
    if 12.0 <= t < 13.6:  # punch-in on the bonk
        z = 1.0 + 0.35 * ease_in_out(seg(t, 12.0, 12.25)) * (1 - ease_in_out(seg(t, 13.2, 13.6)))
        cy = 360 + 120 * (z - 1) / 0.35
    if t >= 20.4:
        z = 1.0 + 0.08 * ease_in_out(seg(t, 20.4, 24))
    shake = 0
    if 12.0 <= t < 12.5:
        shake = 14 * (1 - seg(t, 12.0, 12.5))
        z += 0.05  # extra zoom so the shake never shows the frame edge
    # keep the view inside the set
    hw, hh = W / 2 / z, H / 2 / z
    cx = clamp(cx, hw + shake, W - hw - shake)
    cy = clamp(cy, hh + shake, H - hh - shake)
    return z, cx, cy, shake


def render_frame(ctx, t, bg, title, vertical=False):
    z, cx, cy, sh = camera(t)
    ctx.save()
    if vertical:
        # 9:16 Short: same world, framed tighter on the action; extra sky above and grass below
        s = 1.42 * (1 + (z - 1) * 0.35)
        ctx.translate(540 + math.sin(t * 90) * sh, 1700 + math.cos(t * 77) * sh)
        ctx.scale(s, s)
        ctx.translate(-clamp(cx, 640, 660), -GY)
        ctx.rectangle(-400, -1400, W + 800, 1400)
        ctx.set_source_rgb(*hexc("#7CC8FF"))
        ctx.fill()
        ctx.rectangle(-400, H - 2, W + 800, 600)
        ctx.set_source_rgb(*hexc("#5DBB45"))
        ctx.fill()
    else:
        ctx.translate(W / 2 + math.sin(t * 90) * sh, H / 2 + math.cos(t * 77) * sh)
        ctx.scale(z, z)
        ctx.translate(-cx, -cy)
    bg.draw(ctx, t)
    zx, zp = zaq_state(t)
    lx, lp = lulu_state(t)
    tx, tp = timo_state(t)
    draw_kid(ctx, "lulu", lx, GY, 1.15, lp, t)
    draw_kid(ctx, "timo", tx, GY, 1.15, tp, t)
    draw_zaqzouq(ctx, zx, GY + 6, 1.15, zp, t)
    b = ball_state(t, zx)
    if b:
        draw_ball(ctx, b[0], b[1], 30, b[2])
    if 12.1 <= t < 14.6:
        dizzy_stars(ctx, zx, GY - 120 + 40 * zp.get("flat", 0), 55, t)
    if 0.7 <= t < 1.9:  # "!" pop above Zaqzouq
        s = ease_out_back(seg(t, 0.7, 0.9))
        ctx.save()
        ctx.translate(zx + 70, GY - 170)
        ctx.scale(s, s)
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
    if 12.0 <= t < 12.35:  # impact burst
        s = ease_out_back(seg(t, 12.0, 12.12))
        ctx.save()
        ctx.translate(zx, GY - 90)
        ctx.scale(s, s)
        star(ctx, 0, 0, 70, points=9, inner=0.6, rot=t)
        ctx.set_source_rgba(1, 0.95, 0.4, 0.85 * (1 - seg(t, 12.15, 12.35)))
        ctx.fill()
        ctx.restore()
    ctx.restore()
    if t >= 21.2 and not vertical:
        a = seg(t, 21.2, 21.8)
        s = ease_out_back(seg(t, 21.2, 21.7))
        ctx.save()
        ctx.translate(W / 2, H / 2 - 60)
        ctx.scale(s, s)
        ctx.translate(-W / 2, -H / 2)
        ctx.set_source_surface(title, 0, -60)
        ctx.paint_with_alpha(a)
        ctx.restore()
    # fade in / out
    for (a0, a1, rev) in ((0, 0.25, True), (DUR - 0.5, DUR, False)):
        if a0 <= t < a1:
            v = seg(t, a0, a1)
            ctx.set_source_rgba(1, 1, 1, (1 - v) if rev else v)
            ctx.paint()


def build_audio(path):
    buf = A.kids_song(DUR, bpm=120)
    buf *= 0.55
    # duck the music a bit under the bonk
    i0, i1 = int(12.0 * A.SR), int(13.0 * A.SR)
    buf[i0:i1] *= np.linspace(0.35, 1.0, i1 - i0)
    P = A.place
    P(buf, A.sfx_pop(), 0.55, 0.9)
    P(buf, A.sfx_chirp(0.18, 1600, 3300), 0.78, 0.9)
    P(buf, A.sfx_sparkle(), 0.72, 0.5)
    for k in range(5):
        P(buf, A.sfx_step(k), 2.55 + k * 0.45, 0.6)
    for t0 in (3.4, 4.2, 5.4):
        P(buf, A.sfx_boing(0.3, 260, 640), t0, 0.5)
    P(buf, A.sfx_chirps(4, 0.12, 1900), 3.5, 0.6)
    for k in range(5):
        P(buf, A.sfx_step(k + 5), 5.9 + k * 0.45, 0.6)
    P(buf, A.sfx_kick_ball(), 8.62, 1.0)
    P(buf, A.sfx_whoosh(0.8, True), 8.6, 0.8)
    P(buf, A.sfx_chirp(0.15, 2200, 1500), 10.2, 0.6)
    P(buf, A.sfx_whoosh(0.5, False), 11.5, 0.8)
    P(buf, A.sfx_bonk(), 12.0, 1.3)
    P(buf, A.sfx_boing(0.45, 520, 160), 12.08, 0.6)
    P(buf, A.sfx_tweet_dizzy(2.2), 12.3, 0.9)
    P(buf, A.sfx_chirps(7, 0.1, 2000), 15.05, 0.8)
    for t0 in (16.5, 17.5, 18.5, 19.5):
        P(buf, A.sfx_boing(0.3, 300, 700), t0, 0.45)
    P(buf, A.sfx_sparkle(), 21.2, 0.7)
    P(buf, A.sfx_chirps(3, 0.14, 1900), 21.4, 0.6)
    # fade out
    n = int(1.2 * A.SR)
    buf[-n:] *= np.linspace(1, 0, n)
    A.save_mix(path, buf)


def main(preview_times=None):
    bg = Garden()
    title = title_card()
    if preview_times:
        for tt in preview_times:
            S = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
            render_frame(cairo.Context(S), tt, bg, title)
            S.write_to_png(os.path.join(OUTDIR, f"frame_{tt:05.2f}.png"))
        return
    wav = os.path.join(OUTDIR, "pilot.wav")
    build_audio(wav)
    out = os.path.join(OUTDIR, "zaqzouq_pilot.mp4")
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-i", wav, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", out],
                          stdin=subprocess.PIPE)
    S = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    ctx = cairo.Context(S)
    for f in range(int(DUR * FPS)):
        ctx.save()
        ctx.set_source_rgb(1, 1, 1)
        ctx.paint()
        ctx.restore()
        render_frame(ctx, f / FPS, bg, title)
        S.flush()
        ff.stdin.write(bytes(S.get_data()))
    ff.stdin.close()
    ff.wait()
    print("saved", out)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        main([float(a) for a in sys.argv[1:]])
    else:
        main()
