"""Zaqzouq Studio audio: original procedural kids music + cartoon sound effects (no samples, no copyright)."""
import numpy as np
from scipy.io import wavfile

SR = 44100


def note_freq(n):
    """MIDI note number -> Hz."""
    return 440.0 * 2 ** ((n - 69) / 12)


def env(n, a=0.005, d=0.25, sustain=0.0, sr=SR):
    t = np.arange(n) / sr
    e = np.minimum(1, t / max(a, 1e-4)) * (sustain + (1 - sustain) * np.exp(-t / max(d, 1e-4)))
    return e


def xylo(freq, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    s = np.sin(2 * np.pi * freq * t) + 0.35 * np.sin(2 * np.pi * freq * 4.0 * t) * np.exp(-t * 18)
    return s * env(n, 0.002, 0.28)


def pluck_bass(freq, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    s = np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(2 * np.pi * freq * 2 * t)
    return s * env(n, 0.004, 0.22, 0.25)


def ukulele(freqs, dur):
    """Soft strummed chord (Karplus-Strong)."""
    n = int(dur * SR)
    out = np.zeros(n)
    rng = np.random.default_rng(7)
    for k, f in enumerate(freqs):
        period = int(SR / f)
        buf = rng.uniform(-1, 1, period)
        y = np.zeros(n)
        off = int(k * 0.012 * SR)
        for i in range(off, n):
            j = (i - off) % period
            y[i] = buf[j]
            buf[j] = 0.497 * (buf[j] + buf[(j + 1) % period])
        out += y
    return out * env(n, 0.002, 0.6, 0.0)


def kick(dur=0.25):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 120 * np.exp(-t * 25) + 45
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 12)


def clap(dur=0.18, seed=1):
    n = int(dur * SR)
    t = np.arange(n) / SR
    noise = np.random.default_rng(seed).uniform(-1, 1, n)
    e = np.exp(-t * 30) + 0.5 * np.exp(-((t - 0.012) ** 2) / 1e-5)
    return np.convolve(noise, [1, -0.6], "same") * e * 0.6


def shaker(dur=0.08, seed=2):
    n = int(dur * SR)
    t = np.arange(n) / SR
    noise = np.random.default_rng(seed).uniform(-1, 1, n)
    hp = np.diff(noise, prepend=0)
    return hp * np.exp(-t * 60) * 0.25


def place(buf, clip, t, gain=1.0):
    i = int(t * SR)
    if i >= len(buf):
        return
    j = min(len(buf), i + len(clip))
    buf[i:j] += clip[: j - i] * gain


# ---------- music ----------
CHORDS = {"C": [48, 52, 55], "G": [43, 47, 50], "Am": [45, 48, 52], "F": [41, 45, 48], "Dm": [50, 53, 57]}


def kids_song(duration, bpm=120, seed=3, melody=None, progression=("C", "G", "Am", "F")):
    """Bouncy original tune: xylophone melody, ukulele strums, bass, claps, shaker."""
    beat = 60 / bpm
    buf = np.zeros(int(duration * SR) + SR)
    rng = np.random.default_rng(seed)
    if melody is None:
        # an original 8-bar motif in C major (scale degrees), two beats per note pair
        melody = [72, 76, 79, 76, 77, 76, 74, None, 71, 74, 79, 77, 76, 74, 72, None,
                  69, 72, 76, 72, 74, 72, 71, 72, 77, 76, 74, 71, 72, None, 79, None]
    bar = 0
    t = 0.0
    while t < duration:
        ch = progression[bar % len(progression)]
        root = CHORDS[ch]
        # strum on beats 1 and 3 (and an off-beat skip)
        for b in (0, 2, 2.5):
            place(buf, ukulele([note_freq(n + 12) for n in root], beat * 1.5), t + b * beat, 0.22)
        # bass: root on 1, fifth on 3
        place(buf, pluck_bass(note_freq(root[0] - 12), beat * 0.9), t, 0.55)
        place(buf, pluck_bass(note_freq(root[2] - 12), beat * 0.9), t + 2 * beat, 0.45)
        place(buf, kick(), t, 0.5)
        place(buf, kick(), t + 2 * beat, 0.35)
        for b in (1, 3):
            place(buf, clap(seed=int(rng.integers(1, 99))), t + b * beat, 0.35)
        for e in range(8):
            place(buf, shaker(seed=int(rng.integers(1, 99))), t + e * beat / 2, 0.5 if e % 2 else 0.3)
        # melody: 8 eighth-notes... 4 notes per bar here (quarter notes)
        for q in range(4):
            idx = (bar * 4 + q) % len(melody)
            n = melody[idx]
            if n is not None:
                place(buf, xylo(note_freq(n), beat * 1.2), t + q * beat, 0.42)
        bar += 1
        t += 4 * beat
    return buf[: int(duration * SR)]


# ---------- sound effects ----------
def sfx_boing(dur=0.35, f0=180, f1=520):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = f0 + (f1 - f0) * (1 - np.exp(-t * 14)) + 25 * np.sin(2 * np.pi * 18 * t)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 7) * 0.6


def sfx_pop(dur=0.12):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 900 * np.exp(-t * 30) + 300
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 35)


def sfx_chirp(dur=0.16, f0=1800, f1=3200):
    n = int(dur * SR)
    t = np.arange(n) / SR
    u = t / dur
    f = f0 + (f1 - f0) * np.sin(np.pi * u) + 120 * np.sin(2 * np.pi * 40 * t)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * u) ** 0.7 * 0.5


def sfx_chirps(count=3, gap=0.13, base=1700):
    out = np.zeros(int((count * gap + 0.3) * SR))
    for k in range(count):
        place(out, sfx_chirp(0.12, base + 150 * (k % 2), base + 1300 + 100 * k), k * gap, 1.0)
    return out


def sfx_whoosh(dur=0.5, up=True):
    n = int(dur * SR)
    t = np.arange(n) / SR
    noise = np.random.default_rng(5).uniform(-1, 1, n)
    # moving one-pole lowpass
    cut = np.linspace(0.05, 0.4, n) if up else np.linspace(0.4, 0.05, n)
    y = np.zeros(n)
    acc = 0.0
    for i in range(n):
        acc += cut[i] * (noise[i] - acc)
        y[i] = acc
    return y * np.sin(np.pi * t / dur) * 1.4


def sfx_bonk(dur=0.4):
    n = int(dur * SR)
    t = np.arange(n) / SR
    thud = np.sin(2 * np.pi * np.cumsum(160 * np.exp(-t * 18) + 60) / SR) * np.exp(-t * 14)
    wood = (np.sin(2 * np.pi * 820 * t) + 0.6 * np.sin(2 * np.pi * 1340 * t)) * np.exp(-t * 40)
    return (thud + 0.5 * wood) * 0.9


def sfx_kick_ball(dur=0.18):
    n = int(dur * SR)
    t = np.arange(n) / SR
    noise = np.random.default_rng(9).uniform(-1, 1, n)
    return (np.sin(2 * np.pi * np.cumsum(220 * np.exp(-t * 30) + 90) / SR) + 0.4 * noise) * np.exp(-t * 28) * 0.8


def sfx_sparkle(dur=0.6):
    out = np.zeros(int(dur * SR))
    for k, n in enumerate([84, 88, 91, 96]):
        place(out, xylo(note_freq(n), 0.4), k * 0.07, 0.35)
    return out


def sfx_tweet_dizzy(dur=1.6):
    """Cartoon 'birdies around the head' warble."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 2400 + 500 * np.sin(2 * np.pi * 6 * t)
    s = np.sin(2 * np.pi * np.cumsum(f) / SR) * (0.5 + 0.5 * np.sin(2 * np.pi * 3 * t)) ** 2
    return s * np.minimum(1, t * 6) * np.minimum(1, (dur - t) * 6) * 0.22


def sfx_step(seed=0):
    n = int(0.07 * SR)
    t = np.arange(n) / SR
    noise = np.random.default_rng(seed).uniform(-1, 1, n)
    return (np.sin(2 * np.pi * 140 * t) * 0.6 + noise * 0.15) * np.exp(-t * 60) * 0.5


def save_mix(path, buf):
    peak = np.max(np.abs(buf)) or 1
    out = np.clip(buf / peak * 0.89, -1, 1)
    wavfile.write(path, SR, (out * 32767).astype(np.int16))
