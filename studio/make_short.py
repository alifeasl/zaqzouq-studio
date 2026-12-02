"""Auto-Short pipeline (test on the pilot):
 1. music on real instruments: MIDI (mido) -> FluidSynth + FluidR3_GM (MIT soundfont)
 2. vertical 9:16 render of the same episode world
 3. bilingual burned-in captions (ASS via libass, Arabic shaped) + sidecar .srt files for YouTube
 4. beat check with librosa (are the jumps on the beat?)
 5. best thumbnail frame picked by OpenCV (sharpness x colorfulness), then text added
"""
import math
import os
import subprocess
import sys

import cairo
import cv2
import librosa
import mido
import numpy as np
from scipy.io import wavfile

sys.path.insert(0, os.path.dirname(__file__))
import audio as A
import ep_pilot as EP
from scenes import Garden

OUT = EP.OUTDIR
SF2 = "/usr/share/sounds/sf2/FluidR3_GM.sf2"
VW, VH = 1080, 1920

CAPTIONS = [  # start, end, Arabic, English
    (0.3, 2.6, "مين هذا؟!", "Who's that?!"),
    (2.7, 6.0, "لولو: مرحبا زقزوق!", "Lulu: Hi Zaqzouq!"),
    (6.0, 9.2, "تيمو جاب الكورة!", "Timo brought the ball!"),
    (9.2, 12.0, "وين راحت الكورة؟", "Where did the ball go?"),
    (12.0, 14.6, "بونك! أوووه!", "BONK! Oh no!"),
    (14.6, 16.4, "نلعب بالكورة بحذر!", "Play ball carefully!"),
    (16.4, 20.4, "يلا نقفز سوا! ١ ٢ ٣ ٤", "Let's jump! 1 2 3 4"),
    (20.4, 23.6, "باي باي! نشوفكم بالحلقة الجاية", "Bye bye! See you next time"),
]


# ---------- 1. music with real instruments ----------
def fluid_song(path_wav, duration, bpm=120):
    mid = mido.MidiFile(ticks_per_beat=480)
    tr = mido.MidiTrack()
    mid.tracks.append(tr)
    tr.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm)))
    for ch, prog in ((0, 12), (1, 24), (2, 32)):  # marimba, nylon guitar, acoustic bass
        tr.append(mido.Message("program_change", channel=ch, program=prog, time=0))
    events = []  # (beat, type, ch, note, vel)
    prog_ch = ["C", "G", "Am", "F"]
    mel = [72, 76, 79, 76, 77, 76, 74, None, 71, 74, 79, 77, 76, 74, 72, None,
           69, 72, 76, 72, 74, 72, 71, 72, 77, 76, 74, 71, 72, None, 79, None]
    bars = int(math.ceil(duration * bpm / 60 / 4))
    for bar in range(bars):
        b0 = bar * 4
        root = A.CHORDS[prog_ch[bar % 4]]
        for q in range(4):
            n = mel[(bar * 4 + q) % len(mel)]
            if n:
                events += [(b0 + q, "on", 0, n, 92), (b0 + q + 0.9, "off", 0, n, 0)]
        for bb in (0, 1, 2, 3):  # guitar chord on every beat, lighter off-beats
            for k, n in enumerate(root):
                events += [(b0 + bb + k * 0.02, "on", 1, n + 12, 70 if bb % 2 == 0 else 50),
                           (b0 + bb + 0.9, "off", 1, n + 12, 0)]
        for bb, n in ((0, root[0] - 12), (2, root[2] - 12)):
            events += [(b0 + bb, "on", 2, n, 100), (b0 + bb + 1.8, "off", 2, n, 0)]
        for bb in range(4):  # drums on channel 10
            if bb in (0, 2):
                events += [(b0 + bb, "on", 9, 36, 100), (b0 + bb + 0.2, "off", 9, 36, 0)]
            else:
                events += [(b0 + bb, "on", 9, 39, 85), (b0 + bb + 0.2, "off", 9, 39, 0)]
            for e in (0, 0.5):
                events += [(b0 + bb + e, "on", 9, 54, 55), (b0 + bb + e + 0.1, "off", 9, 54, 0)]
    events.sort(key=lambda e: (e[0], e[1] == "on"))
    last = 0
    for beat, typ, ch, n, v in events:
        tick = int(beat * 480)
        msg = "note_on" if typ == "on" else "note_off"
        tr.append(mido.Message(msg, channel=ch, note=n, velocity=v, time=tick - last))
        last = tick
    midp = path_wav.replace(".wav", ".mid")
    mid.save(midp)
    subprocess.run(["fluidsynth", "-ni", "-g", "0.8", "-r", str(A.SR), "-F", path_wav, SF2, midp],
                   check=True, capture_output=True)
    sr, data = wavfile.read(path_wav)
    if data.ndim > 1:
        data = data.mean(axis=1)
    data = data.astype(np.float64) / 32768
    n = int(duration * A.SR)
    data = np.pad(data, (0, max(0, n - len(data))))[:n]
    return data


# ---------- 3. captions ----------
def ts(t, srt=False):
    h, m = int(t // 3600), int(t % 3600 // 60)
    s = t % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", ",") if srt else f"{h}:{m:02d}:{s:05.2f}"


def write_captions():
    ass = os.path.join(OUT, "short.ass")
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {VW}
PlayResY: {VH}
WrapStyle: 1

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: AR,Lalezar,118,&H0000C4FF,&H00FFFFFF,&H00261A2A,&H64000000,0,0,0,0,100,100,0,0,1,9,4,8,60,60,330,1
Style: EN,Fredoka Light,64,&H00FFFFFF,&H00FFFFFF,&H00A25FFF,&H64000000,1,0,0,0,100,100,0,0,1,7,3,8,60,60,480,1
Style: BRAND,Lalezar,70,&H0000C4FF,&H00FFFFFF,&H00FFFFFF,&H00000000,0,0,0,0,100,100,0,0,1,6,0,8,60,60,110,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [f"Dialogue: 0,{ts(0)},{ts(EP.DUR)},BRAND,,0,0,0,,زقزوق • Zaqzouq Kids"]
    for a, b, ar, en in CAPTIONS:
        pop = r"{\fscx70\fscy70\t(0,160,\fscx100\fscy100)}"
        lines.append(f"Dialogue: 1,{ts(a)},{ts(b)},AR,,0,0,0,,{pop}{ar}")
        lines.append(f"Dialogue: 1,{ts(a)},{ts(b)},EN,,0,0,0,,{pop}{en}")
    with open(ass, "w", encoding="utf-8") as f:
        f.write(head + "\n".join(lines) + "\n")
    for lang, idx in (("ar", 2), ("en", 3)):
        with open(os.path.join(OUT, f"pilot.{lang}.srt"), "w", encoding="utf-8") as f:
            for i, c in enumerate(CAPTIONS, 1):
                f.write(f"{i}\n{ts(c[0], True)} --> {ts(c[1], True)}\n{c[idx]}\n\n")
    return ass


# ---------- 4. beat check ----------
def beat_report(wav):
    y, sr = librosa.load(wav, sr=22050)
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr)
    bt = librosa.frames_to_time(beats, sr=sr)
    jumps = [16.5, 17.5, 18.5, 19.5]
    err = [min(abs(bt - j)) * 1000 for j in jumps]
    return float(np.atleast_1d(tempo)[0]), err


# ---------- 5. best thumbnail frame ----------
def best_frame(video, step=0.5):
    cap = cv2.VideoCapture(video)
    fps = cap.get(cv2.CAP_PROP_FPS)
    best, best_t, best_img = -1, 0, None
    t = 1.0
    while t < EP.DUR - 3.5:  # skip fades and the title card
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
        ok, img = cap.read()
        if not ok:
            break
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        sharp = cv2.Laplacian(g, cv2.CV_64F).var()
        b, gg, r = [c.astype(float) for c in cv2.split(img)]
        rg, yb = np.abs(r - gg), np.abs(0.5 * (r + gg) - b)
        colorful = np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2)
        score = sharp ** 0.5 * colorful
        if score > best:
            best, best_t, best_img = score, t, img
        t += step
    cap.release()
    path = os.path.join(OUT, "thumb_frame.png")
    cv2.imwrite(path, best_img)
    return best_t, path


def caption_surfaces():
    from PIL import Image, ImageDraw, ImageFont
    fa = ImageFont.truetype(os.path.expanduser("~/.fonts/Lalezar.ttf"), 112)
    fe = ImageFont.truetype(os.path.expanduser("~/.fonts/Fredoka-Bold.ttf"), 62)
    fb = ImageFont.truetype(os.path.expanduser("~/.fonts/Lalezar.ttf"), 64)
    out = []
    for i, (a, b, ar, en) in enumerate(CAPTIONS):
        img = Image.new("RGBA", (VW, 300), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.text((VW // 2, 130), ar, font=fa, fill="#FFC400", anchor="ms",
               stroke_width=10, stroke_fill="#2A1A26", direction="rtl", language="ar")
        d.text((VW // 2, 230), en, font=fe, fill="white", anchor="ms", stroke_width=8, stroke_fill="#FF5FA2")
        pth = os.path.join(OUT, f"cap_{i}.png")
        img.save(pth)
        out.append((a, b, cairo.ImageSurface.create_from_png(pth)))
    brand = Image.new("RGBA", (VW, 120), (0, 0, 0, 0))
    d = ImageDraw.Draw(brand)
    d.text((VW // 2, 85), "زقزوق • Zaqzouq Kids", font=fb, fill="#FFC400", anchor="ms", stroke_width=6,
           stroke_fill="white", direction="rtl", language="ar")
    bp = os.path.join(OUT, "cap_brand.png")
    brand.save(bp)
    out.append((-1, 1e9, cairo.ImageSurface.create_from_png(bp)))
    return out


def draw_caption(ctx, t, caps):
    from core import ease_out_back, seg
    for a, b, surf in caps:
        if not (a <= t < b):
            continue
        if a < 0:
            ctx.set_source_surface(surf, 0, 90)
            ctx.paint()
            continue
        s = max(0.02, ease_out_back(seg(t, a, a + 0.25)))
        alpha = 1 - seg(t, b - 0.15, b)
        ctx.save()
        ctx.translate(VW / 2, 760)
        ctx.scale(s, s)
        ctx.translate(-VW / 2, -150)
        ctx.set_source_surface(surf, 0, 0)
        ctx.paint_with_alpha(alpha)
        ctx.restore()


def main():
    os.makedirs(OUT, exist_ok=True)
    # audio: real-instrument music + the same cartoon SFX as the pilot
    music = fluid_song(os.path.join(OUT, "music_fluid.wav"), EP.DUR)
    orig = A.kids_song
    A.kids_song = lambda d, bpm=120, **k: music / (np.max(np.abs(music)) or 1)
    wav = os.path.join(OUT, "short.wav")
    EP.build_audio(wav)
    A.kids_song = orig

    write_captions()
    caps = caption_surfaces()
    bg = Garden()
    title = EP.title_card()
    raw = os.path.join(OUT, "short_nosubs.mp4")
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{VW}x{VH}",
                           "-r", str(EP.FPS), "-i", "-", "-i", wav, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", raw], stdin=subprocess.PIPE)
    S = cairo.ImageSurface(cairo.FORMAT_ARGB32, VW, VH)
    ctx = cairo.Context(S)
    for f in range(int(EP.DUR * EP.FPS)):
        ctx.set_source_rgb(1, 1, 1)
        ctx.paint()
        EP.render_frame(ctx, f / EP.FPS, bg, title, vertical=True)
        draw_caption(ctx, f / EP.FPS, caps)
        S.flush()
        ff.stdin.write(bytes(S.get_data()))
    ff.stdin.close()
    ff.wait()
    final = os.path.join(OUT, "zaqzouq_short_test.mp4")
    os.replace(raw, final)
    tempo, err = beat_report(wav)
    bt, frame = best_frame(os.path.join(OUT, "zaqzouq_pilot.mp4"))
    import thumbs
    thumbs.pilot_thumb(os.path.join(OUT, "thumb_test.jpg"))
    print(f"short: {final}")
    print(f"librosa tempo: {tempo:.1f} BPM | jump-to-beat error ms: {[round(e) for e in err]}")
    print(f"opencv best thumbnail frame at t={bt:.1f}s")


if __name__ == "__main__":
    main()
