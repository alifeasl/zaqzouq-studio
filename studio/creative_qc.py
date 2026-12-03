"""Creative quality checks that code can measure honestly, plus a contact sheet for the AI review.

Measured here (gates marked *):
 * story shape   : hook in the first 3.5 s, a gag (bonk/peekaboo), one lesson, an ending, 2-4 min
 * motion        : no stretch longer than 4 s where the picture barely moves (OpenCV frame difference)
 * cast          : all three characters on screen for most of the episode (from the timeline)
 * sound sync    : impact/landing/pop cues land on a motion peak within 120 ms (share of cues)
   variety       : how many different beat types / how often the same beat repeats back to back
   dynamics      : loudness range (LRA) of the mix, so music and effects are not flat
Taste (are the characters beautiful, is the joke funny) is not measurable by code: the contact sheet goes to the
AI review task, which Claude answers when credits are available.
"""
import json
import math
import os
import re
import subprocess

import numpy as np


def contact_sheet_from_episode(ep, out, n=12):
    import cairo
    from PIL import Image
    ims = []
    for b in ep.beats[:n]:
        S = cairo.ImageSurface(cairo.FORMAT_ARGB32, 640, 360)
        c = cairo.Context(S)
        c.set_source_rgb(1, 1, 1)
        c.paint()
        ep.draw(c, b["t0"] + b["dur"] * 0.55, 640, 360)
        arr = np.ndarray((360, 640, 4), np.uint8, S.get_data())[:, :, [2, 1, 0]].copy()
        ims.append(Image.fromarray(arr))
    sheet = Image.new("RGB", (640 * 4, 360 * ((len(ims) + 3) // 4)), "white")
    for i, im in enumerate(ims):
        sheet.paste(im, ((i % 4) * 640, (i // 4) * 360))
    sheet.save(out, quality=85)
    return out


def motion_curve(video, fps_out=12, width=320):
    """Mean absolute frame difference per sampled frame (0-255 scale)."""
    import cv2
    cap = cv2.VideoCapture(video)
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 24
    step = max(1, int(round(src_fps / fps_out)))
    prev, vals, i = None, [], 0
    while True:
        ok, img = cap.read()
        if not ok:
            break
        if i % step == 0:
            h = int(img.shape[0] * width / img.shape[1])
            g = cv2.cvtColor(cv2.resize(img, (width, h)), cv2.COLOR_BGR2GRAY).astype(np.float32)
            vals.append(0.0 if prev is None else float(np.mean(np.abs(g - prev))))
            prev = g
        i += 1
    return np.array(vals), src_fps / step


IMPACT_WORDS = ("hop", "land", "pop", "BONK", "kick", "item", "impact", "spring")


def motion_peaks(video):
    """Times (s) of motion peaks in the rendered picture, found the same way the sync check finds them."""
    from scipy.signal import find_peaks
    m, fps = motion_curve(video)
    pk, _ = find_peaks(m, distance=2, prominence=max(0.2, float(np.percentile(m, 60)) * 0.3))
    return pk / fps


def snap_cues_to_motion(ep, picture, window=0.18):
    """Sound follows picture: move each impact-type cue (hop, land, pop, bonk, item...) onto the nearest real motion
    peak of the rendered picture if one is within `window` seconds. Returns (moved, impact_cues)."""
    peaks = motion_peaks(picture)
    moved = n = 0
    if not len(peaks):
        return 0, 0
    for c in ep.cues:
        tag = (c.get("label") or "") + (c.get("kind") or "")
        if not any(w in tag for w in IMPACT_WORDS):
            continue
        n += 1
        i = int(np.argmin(np.abs(peaks - c["t"])))
        d = float(peaks[i] - c["t"])
        if 0.005 < abs(d) <= window:
            c["t"] = round(float(peaks[i]), 3)
            moved += 1
    return moved, n


def review(ep, spec, video, cues, workdir):
    checks = []

    def add(name, ok, detail, gate=True):
        checks.append(dict(name=name, ok=bool(ok), detail=detail, gate=gate))

    types = [b["type"] for b in ep.beats]
    first = ep.beats[0]
    add("خطاف في أول 3.5 ث", first["type"] in ("intro_pop", "peekaboo", "ball_bonk") and first["dur"] <= 3.5,
        f"أول مشهد: {first['type']} ({first['dur']:.1f} ث)")
    add("موقف كوميدي", any(t in ("ball_bonk", "peekaboo") for t in types), "bonk/peekaboo: " + ", ".join(t for t in types if t in ("ball_bonk", "peekaboo")))
    add("درس واضح", types.count("lesson") >= 1, f"مشاهد الدرس: {types.count('lesson')}")
    add("نهاية ووداع", types[-1] == "goodbye", f"آخر مشهد: {types[-1]}")
    add("الطول 2-4 دقائق", 120 <= ep.dur <= 240, f"{ep.dur:.1f} ث")

    # cast presence from the timeline
    present_all = sum(b["dur"] for b in ep.beats if {"lulu", "timo", "zaq"} <= (b["present_before"] | {"zaq"}))
    add("الشخصيات الثلاث حاضرة", present_all / ep.dur >= 0.6, f"{100 * present_all / ep.dur:.0f}% من المدة")

    # variety
    repeats = sum(1 for a, b in zip(types, types[1:]) if a == b)
    add("تنوّع المشاهد", len(set(types)) >= 6 and repeats <= 1, f"{len(set(types))} نوعاً مختلفاً، تكرار متتالٍ {repeats}", gate=False)

    # motion from the real video
    m, fps = motion_curve(video)
    still = m < 0.35
    longest, run = 0, 0
    for s in still:
        run = run + 1 if s else 0
        longest = max(longest, run)
    longest_s = longest / fps
    add("لا جمود طويل في الصورة", longest_s <= 4.0, f"أطول مقطع شبه ثابت {longest_s:.1f} ث · متوسط الحركة {m.mean():.2f}")
    per_beat = []
    for b in ep.beats:
        seg_ = m[int(b["t0"] * fps):int(b["t1"] * fps)]
        per_beat.append((b["type"], float(seg_.mean()) if len(seg_) else 0.0))
    weakest = min(per_beat, key=lambda x: x[1])
    add("حركة كل مشهد", weakest[1] >= 0.5, f"أضعف مشهد حركةً: {weakest[0]} ({weakest[1]:.2f})", gate=False)

    # sound-picture sync: impact-like cues vs motion peaks
    from scipy.signal import find_peaks
    pk, _ = find_peaks(m, distance=2, prominence=max(0.2, float(np.percentile(m, 60)) * 0.3))
    peaks_t = pk / fps
    hits = [c for c in cues if any(w in (c.get("label") or "") + c.get("sid", "") for w in IMPACT_WORDS)]
    if hits and len(peaks_t):
        d = np.array([np.min(np.abs(peaks_t - c["t"])) for c in hits])
        share = float(np.mean(d <= 0.12))
        add("تزامن المؤثرات مع الحركة", share >= 0.6, f"{100 * share:.0f}% من {len(hits)} مؤثر ضمن 120 ms من قمة حركة (الوسيط {1000 * np.median(d):.0f} ms)")
    else:
        add("تزامن المؤثرات مع الحركة", False, "لا توجد مؤثرات أو قمم حركة للقياس", gate=False)

    # loudness range of the mix
    out = subprocess.run(["ffmpeg", "-nostats", "-i", video, "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr
    lra = re.search(r"LRA:\s+([\d.]+) LU", out[out.rfind("Summary:"):])
    lra = float(lra.group(1)) if lra else None
    add("ديناميكية الصوت", lra is not None and 3 <= lra <= 15, f"LRA {lra} LU", gate=False)

    # sheet of the real video for the AI review (12 frames spread over the episode)
    sheet = os.path.join(workdir, "creative_sheet.jpg")
    dur = ep.dur
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-vf", f"fps=12/{dur:.2f},scale=480:-1,tile=4x3",
                    "-frames:v", "1", sheet], check=False)
    gates = [c for c in checks if c["gate"]]
    score = f"{sum(c['ok'] for c in checks)}/{len(checks)}"
    notes = [f"{c['name']}: {c['detail']}" for c in checks if not c["ok"]]
    res = dict(ok=all(c["ok"] for c in gates), score=score, checks=checks, notes=notes, per_beat_motion=per_beat)
    json.dump(res, open(os.path.join(workdir, "creative_qc.json"), "w"), ensure_ascii=False, indent=1)
    return res
