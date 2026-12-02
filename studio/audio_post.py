"""Zaqzouq audio post-production (mandatory stage for every video).

Pipeline
 1. analyze_video   - OpenCV motion energy per frame -> peaks used to snap impact cues onto the exact frame
 2. cue sheet       - the sound map: every cue = (track, time, sound, gain, pan); built from the episode timeline
 3. stems           - Dialogue, Vocals, Music, Foley, CartoonSFX, Ambience, Transitions (48 kHz stereo)
 4. per-track chain - EQ / compression / limiting with pedalboard; light noise reduction on recorded foley
 5. ducking         - music dips under dialogue and big SFX (sidechain envelope)
 6. master          - glue compression, gentle high shelf, limiter, -14 LUFS integrated, <= -1 dBTP true peak
 7. report + exports- stems WAV, master WAV, final MP4 (video stream copied), sound-map PNG, cue sheet JSON
"""
import json
import os
import subprocess
import sys
from collections import defaultdict

import cv2
import numpy as np
import noisereduce as nr
import pyloudnorm as pyln
import soundfile as sf
from pedalboard import (Compressor, Gain, HighpassFilter, HighShelfFilter, Limiter, LowpassFilter, Pedalboard,
                        PeakFilter)
from scipy.signal import resample_poly

sys.path.insert(0, os.path.dirname(__file__))
from sound_library import Library, SR

TRACKS = ["Dialogue", "Vocals", "Music", "Foley", "CartoonSFX", "Ambience", "Transitions"]

CHAINS = {
    "Dialogue": Pedalboard([HighpassFilter(140), PeakFilter(3200, -2.0, 1.2), Compressor(-22, 3, 5, 120)]),
    "Vocals": Pedalboard([HighpassFilter(100), PeakFilter(6500, -3.0, 2.0), Compressor(-20, 3, 5, 150)]),
    "Music": Pedalboard([HighpassFilter(45), Compressor(-18, 2, 15, 200)]),
    "Foley": Pedalboard([HighpassFilter(70), LowpassFilter(12000), Compressor(-24, 2.5, 3, 80)]),
    "CartoonSFX": Pedalboard([HighpassFilter(90), LowpassFilter(13000), HighShelfFilter(8000, -2.0),
                              Compressor(-20, 3, 2, 100)]),
    "Ambience": Pedalboard([HighpassFilter(200), LowpassFilter(9000)]),
    "Transitions": Pedalboard([HighpassFilter(150), LowpassFilter(14000), Compressor(-22, 2, 5, 100)]),
}
MASTER = Pedalboard([Compressor(-14, 1.5, 20, 200), HighShelfFilter(10000, -1.5)])
# NOTE: pedalboard's Limiter adds input gain equal to -threshold (JUCE behaviour), so it is NOT used as a ceiling.
# brickwall() below is the ceiling: look-ahead, 4x oversampled peak detection, smooth release.


def brickwall(x, ceiling_db=-1.2, lookahead=0.003, release=0.08):
    ceil = 10 ** (ceiling_db / 20)
    up = np.abs(resample_poly(x, 4, 1, axis=0)).max(axis=1)
    peak = up[: len(up) // 4 * 4].reshape(-1, 4).max(axis=1)
    peak = np.pad(peak, (0, len(x) - len(peak)), mode="edge")
    need = np.minimum(1.0, ceil / np.maximum(peak, 1e-9))
    la = max(1, int(lookahead * SR))
    from scipy.ndimage import minimum_filter1d
    need = minimum_filter1d(need, size=2 * la + 1, origin=0)  # look-ahead: start reducing before the peak
    g = np.empty_like(need)
    r = np.exp(-1 / (release * SR))
    a = np.exp(-1 / (lookahead * SR / 2))
    v = 1.0
    for k, n_ in enumerate(need):
        v = a * v + (1 - a) * n_ if n_ < v else r * v + (1 - r) * n_
        g[k] = min(v, n_ if n_ < v else v)
    return x * g[:, None]


# ---------- 1. video analysis ----------
def analyze_video(path):
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS)
    prev, energy = None, []
    while True:
        ok, img = cap.read()
        if not ok:
            break
        g = cv2.cvtColor(cv2.resize(img, (270, 480)), cv2.COLOR_BGR2GRAY).astype(np.float32)
        energy.append(0.0 if prev is None else float(np.mean(np.abs(g - prev))))
        prev = g
    cap.release()
    e = np.array(energy)
    peaks = [i for i in range(1, len(e) - 1) if e[i] > e[i - 1] and e[i] >= e[i + 1] and e[i] > np.median(e) * 1.5]
    return fps, e, np.array(peaks) / fps


def snap(t, peaks, window=0.09):
    if len(peaks) == 0:
        return t, 0.0
    i = np.argmin(np.abs(peaks - t))
    return (peaks[i], peaks[i] - t) if abs(peaks[i] - t) <= window else (t, 0.0)


# ---------- helpers ----------
def pan_stereo(y, pan):
    """Constant-power pan, pan in [-1, 1]."""
    a = (pan + 1) * np.pi / 4
    mono = y.mean(axis=1)
    return np.stack([mono * np.cos(a), mono * np.sin(a)], axis=1) * np.sqrt(2)


def repitch(y, factor):
    """Speed/pitch change by resampling (factor > 1 = higher and shorter)."""
    if abs(factor - 1) < 1e-3:
        return y
    up, down = 100, int(round(100 * factor))
    return resample_poly(y, up, down, axis=0)


def place(buf, clip, t, sync_at=0.0, gain_db=0.0):
    i = int(round((t - (sync_at or 0.0)) * SR))
    if i < 0:
        clip, i = clip[-i:], 0
    j = min(len(buf), i + len(clip))
    if j > i:
        buf[i:j] += clip[: j - i] * 10 ** (gain_db / 20)


def envelope(x, attack=0.01, release=0.25):
    mono = np.abs(x).max(axis=1)
    env = np.zeros_like(mono)
    a, r = np.exp(-1 / (attack * SR)), np.exp(-1 / (release * SR))
    v = 0.0
    for k, s in enumerate(mono):
        v = a * v + (1 - a) * s if s > v else r * v + (1 - r) * s
        env[k] = v
    return env


def true_peak_db(x):
    up = resample_poly(x, 4, 1, axis=0)
    return 20 * np.log10(np.max(np.abs(up)) + 1e-12)


# ---------- original garden ambience (generated: no CC0 bird/garden recordings reachable) ----------
def garden_ambience(dur, seed=11):
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    noise = rng.standard_normal((n, 2))
    b = np.cumsum(noise, axis=0)  # brownish
    b -= np.convolve(b[:, 0], np.ones(4800) / 4800, "same")[:, None]
    wind = b / (np.max(np.abs(b)) + 1e-9)
    t = np.arange(n) / SR
    wind *= (0.55 + 0.45 * np.sin(2 * np.pi * 0.11 * t + 1.3))[:, None]
    amb = wind * 0.08
    k = 0.8
    while k < dur - 0.5:  # distant little birds, panned wide, different from Zaqzouq's voice
        f0 = rng.uniform(3200, 4600)
        ln = rng.uniform(0.06, 0.11)
        for rep in range(int(rng.integers(2, 4))):
            m = int(ln * SR)
            tt = np.arange(m) / SR
            f = f0 + 900 * np.sin(np.pi * tt / ln) * (1 if rep % 2 else -0.5)
            s = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * tt / ln) ** 2
            pan = rng.choice([-0.8, -0.6, 0.6, 0.8])
            st = pan_stereo(np.stack([s, s], 1), pan) * 0.05
            i0 = int((k + rep * (ln + 0.05)) * SR)
            amb[i0:i0 + m] += st[: max(0, min(m, n - i0))]
        k += rng.uniform(2.2, 4.5)
    return amb


# ---------- music (FluidSynth, kept stereo at 48 kHz) ----------
def music_stereo(dur, workdir):
    import make_short as MS
    wav = os.path.join(workdir, "music_fluid.wav")
    MS.fluid_song(wav, dur)  # writes stereo wav at audio.SR (44.1k)
    y, sr = sf.read(wav, always_2d=True)
    y = resample_poly(y, 160, 147, axis=0) if sr == 44100 else y
    n = int(dur * SR)
    y = np.pad(y, ((0, max(0, n - len(y))), (0, 0)))[:n]
    return y / (np.max(np.abs(y)) + 1e-9) * 0.7


# ---------- the episode sound map ----------
class Rotator:
    """Round-robin through variants so repeated actions never use the identical sample."""

    def __init__(self, lib):
        self.lib, self.i = lib, defaultdict(int)

    def pick(self, ids):
        k = tuple(ids)
        sid = ids[self.i[k] % len(ids)]
        self.i[k] += 1
        return sid


def pilot_cues(lib, peaks):
    """Sound map for the pilot 'The Flying Ball' (times from ep_pilot.py)."""
    import ep_pilot as EP
    R = Rotator(lib)
    steps_grass = [c["id"] for c in lib.find("foley/footsteps", "grass")]
    soft = [c["id"] for c in lib.find("foley/impacts_soft", "soft_impactsoft_medium")]
    soft_h = [c["id"] for c in lib.find("foley/impacts_soft", "soft_impactsoft_heavy")]
    springs = sorted([c for c in lib.find("cartoon/springs")], key=lambda c: c["duration"])
    springs = [c["id"] for c in springs if c["duration"] <= 0.8] or [c["id"] for c in springs]
    bonks = [c["id"] for c in lib.find("cartoon/bonks", "wood_impactwood_medium")]
    cues = []

    def cue(track, t, sid=None, gain=0.0, pan=0.0, pitch=1.0, gen=None, label="", snap_to=False):
        dt = 0.0
        if snap_to:
            t, dt = snap(t, peaks)
        cues.append(dict(track=track, t=round(float(t), 3), sid=sid, gen=gen, gain=gain, pan=round(pan, 2),
                         pitch=pitch, label=label, snapped_ms=round(dt * 1000)))

    def xpan(x):  # world x -> stereo pan (vertical framing centred on 640)
        return float(np.clip((x - 640) / 520, -0.7, 0.7))

    # HOOK: Zaqzouq pops out of the grass
    cue("CartoonSFX", 0.15, "whistle_quick_rise", -10, 0, label="pop-up rise")
    cue("CartoonSFX", 0.45, "pop-large-in", -6, 0, label="pops out", snap_to=True)
    cue("CartoonSFX", 0.62, R.pick(springs), -14, 0, 1.15, label="landing wobble")
    cue("CartoonSFX", 0.70, "pop-medium-in", -8, 0.25, label="'!' appears")
    cue("Dialogue", 0.78, "chirp_surprised", -4, 0, label="Zaqzouq: surprised chirp")
    cue("Transitions", 2.0, "move-zoom-out", -12, 0, label="camera zooms out")
    # footsteps: one contact every 0.225 s while walking
    for (who, ts_, te_, fn) in (("Lulu", 2.4, 4.6, EP.lulu_state), ("Timo", 5.8, 8.0, EP.timo_state)):
        t = ts_ + 0.11
        while t < te_ - 0.05:
            x, _ = fn(t)
            cue("Foley", t, R.pick(steps_grass), -15, xpan(x), 1.12, label=f"{who} step")
            t += 0.225
    # Zaqzouq hops to Lulu and back
    for t0 in (3.4, 4.2, 5.4):
        x, _ = EP.zaq_state(t0 + 0.2)
        cue("CartoonSFX", t0, R.pick(springs), -13, xpan(x), 1.35, label="Zaqzouq hop")
        cue("Foley", t0 + 0.42, R.pick(soft), -16, xpan(x), 1.4, label="tiny landing", snap_to=True)
    cue("Dialogue", 3.5, "chirps_happy", -6, -0.1, label="Zaqzouq: happy chirps")
    cue("CartoonSFX", 4.62, "shimmer-short-soft", -16, -0.35, label="Lulu waves hello")
    # kick + ball flight
    cue("Foley", 8.62, R.pick(soft_h), -6, 0.3, 1.1, label="Timo kicks the ball", snap_to=True)
    cue("CartoonSFX", 8.64, "whistle_fast_rise", -9, 0.2, label="ball flies up")
    cue("Transitions", 8.70, "whoosh-medium-soft", -14, 0.1, label="ball whoosh")
    # Zaqzouq shuffles under the ball: tiny quick patters
    t = 9.62
    while t < 11.9:
        x, _ = EP.zaq_state(t)
        cue("Foley", t, R.pick(steps_grass), -22, xpan(x), 1.9, label="Zaqzouq shuffle")
        t += 0.17
    cue("Dialogue", 10.2, "chirp_question", -5, 0, label="Zaqzouq: where is it?")
    # the fall and the BONK
    cue("CartoonSFX", 12.0, "whistle_fast_drop", -10, 0, label="falling whistle (ends on impact)")
    cue("CartoonSFX", 12.0, R.pick(bonks), -3, 0, label="BONK", snap_to=True)
    cue("CartoonSFX", 12.08, R.pick(springs), -10, 0, 0.9, label="cartoon boing")
    cue("Foley", 12.91, R.pick(soft), -14, 0.25, 1.25, label="ball bounce 1", snap_to=True)
    cue("Foley", 13.82, R.pick(soft), -18, 0.5, 1.3, label="ball bounce 2", snap_to=True)
    cue("Dialogue", 12.3, "dizzy_birdies", -9, 0, label="dizzy birdies")
    # shake off + laugh
    for k, tt in enumerate((14.62, 14.74, 14.86)):
        cue("Transitions", tt, "swish-soft", -15, 0.2 if k % 2 else -0.2, label="shake off")
    cue("Dialogue", 15.05, "chirps_laugh", -4, 0, label="Zaqzouq laughs")
    # group jumps on the beat (three characters, slightly offset)
    for t0 in (16.5, 17.5, 18.5, 19.5):
        cue("CartoonSFX", t0, R.pick(springs), -13, 0, 1.2, label="everyone jumps")
        for who, off, x in (("Zaqzouq", 0.45, 640), ("Lulu", 0.49, 410), ("Timo", 0.53, 900)):
            cue("Foley", t0 + off, R.pick(soft), -17, xpan(x), 1.3 if who == "Zaqzouq" else 1.05,
                label=f"{who} lands", snap_to=(who == "Zaqzouq"))
    # bye-bye
    cue("CartoonSFX", 20.42, "celebration-confetti", -14, 0, label="bye-bye sparkle")
    cue("CartoonSFX", 21.2, "shimmer-medium-soft", -15, 0, label="ending shimmer")
    cue("Dialogue", 21.4, "chirps_happy", -7, 0, label="Zaqzouq: bye chirps")
    # caption pops (skip the BONK caption: the impact already carries it)
    import make_short as MS
    for a, _, _, _ in MS.CAPTIONS:
        if abs(a - 12.0) > 0.05:
            cue("Transitions", a, "pop-small-in", -18, 0, label="caption appears")
    return cues


# ---------- render ----------
def render(cues, lib, dur, workdir, dips=(12.25,)):
    n = int(dur * SR)
    stems = {k: np.zeros((n, 2)) for k in TRACKS}
    for c in cues:
        y, meta = lib.load(c["sid"])
        if c["track"] == "Foley" and meta["category"].startswith("foley/footsteps"):
            y = np.stack([nr.reduce_noise(y=y[:, ch], sr=SR, prop_decrease=0.6, stationary=True) for ch in (0, 1)], 1)
        y = repitch(y, c["pitch"])
        sync = (meta.get("sync_at") or 0.0) / c["pitch"]
        if "drop" in c["sid"] and c["label"].startswith("falling"):
            sync = len(y) / SR - 0.02  # the whistle ends exactly on the impact
        y = pan_stereo(y, c["pan"]) if abs(c["pan"]) > 0.01 else y
        place(stems[c["track"]], y, c["t"], sync, c["gain"])
    stems["Music"] = music_stereo(dur, workdir)
    stems["Ambience"] = garden_ambience(dur)
    # per-track processing
    for k in TRACKS:
        if np.any(stems[k]):
            stems[k] = CHAINS[k](stems[k].T.astype(np.float32), SR).T.astype(np.float64)
    # ducking: music under dialogue (-7 dB) and big SFX (-4 dB); comedic dip right after the BONK
    d_env = envelope(stems["Dialogue"]) / (np.max(np.abs(stems["Dialogue"])) + 1e-9)
    s_env = envelope(stems["CartoonSFX"]) / (np.max(np.abs(stems["CartoonSFX"])) + 1e-9)
    duck_db = -7 * np.clip(d_env * 2, 0, 1) - 4 * np.clip(s_env * 1.5, 0, 1)
    t = np.arange(n) / SR
    for dt_ in dips:
        duck_db += -10 * np.exp(-((t - dt_) / 0.25) ** 2)
    stems["Music"] *= (10 ** (duck_db / 20))[:, None]
    stems["Ambience"] *= (10 ** ((duck_db * 0.5) / 20))[:, None]
    # end fade
    f = int(1.2 * SR)
    for k in TRACKS:
        stems[k][-f:] *= np.linspace(1, 0, f)[:, None]
    # track balance (dB)
    balance = dict(Dialogue=0, Vocals=0, Music=-3, Foley=-1, CartoonSFX=0, Ambience=-6, Transitions=-2)
    mix = sum(stems[k] * 10 ** (balance[k] / 20) for k in TRACKS)
    return stems, mix


def master(mix, target_lufs=-14.0, tp_limit=-1.0):
    meter = pyln.Meter(SR)
    pre = MASTER(mix.T.astype(np.float32), SR).T.astype(np.float64)
    gain_db = target_lufs - meter.integrated_loudness(pre)
    for _ in range(8):  # raise gain until the limited signal hits the target loudness
        y = brickwall(pre * 10 ** (gain_db / 20), tp_limit - 0.4)
        err = target_lufs - meter.integrated_loudness(y)
        if abs(err) < 0.15:
            break
        gain_db += err
    tp = true_peak_db(y)
    if tp > tp_limit:  # final safety trim
        y *= 10 ** ((tp_limit - 0.05 - tp) / 20)
    return y


def sound_map_png(path, energy, fps, cues, dur):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(14, 5.2), dpi=110)
    tt = np.arange(len(energy)) / fps
    ax.fill_between(tt, 0, energy / (energy.max() + 1e-9) * 0.9, color="#cfe8ff", label="Motion in the frame (OpenCV)")
    rows = {k: i for i, k in enumerate(TRACKS[::-1])}
    colors = dict(Dialogue="#ff5fa2", Vocals="#b37bff", Music="#999999", Foley="#4caf50", CartoonSFX="#ff8a2a",
                  Ambience="#5ec8ff", Transitions="#ffc400")
    for c in cues:
        y = 1 + rows[c["track"]] * 0.5
        ax.plot([c["t"]], [y], "o", color=colors[c["track"]], ms=6, mec="#2a1a26", mew=0.6)
    for k, i in rows.items():
        ax.text(-0.2, 1 + i * 0.5, k, ha="right", va="center", fontsize=9)
    ax.set_xlim(0, dur)
    ax.set_ylim(0, 1 + len(TRACKS) * 0.5)
    ax.set_yticks([])
    ax.set_xlabel("Time (seconds)")
    ax.set_title("Zaqzouq sound map: each dot is a sound timed to an action in the video")
    ax.legend(loc="upper right", fontsize=8)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def run(video_in, video_out, cues_fn=pilot_cues, dur=None, workdir="/home/claude/studio/out/audio_post"):
    os.makedirs(workdir, exist_ok=True)
    lib = Library()
    fps, energy, peaks = analyze_video(video_in)
    dur = dur or len(energy) / fps
    cues = cues_fn(lib, peaks)
    stems, mix = render(cues, lib, dur, workdir)
    final = master(mix)
    stem_dir = os.path.join(workdir, "stems")
    os.makedirs(stem_dir, exist_ok=True)
    for k, v in stems.items():
        sf.write(os.path.join(stem_dir, f"{TRACKS.index(k) + 1:02d}_{k}.wav"), v.astype(np.float32), SR, subtype="PCM_24")
    sf.write(os.path.join(stem_dir, "08_Master.wav"), final.astype(np.float32), SR, subtype="PCM_24")
    master_wav = os.path.join(workdir, "master.wav")
    sf.write(master_wav, final.astype(np.float32), SR, subtype="PCM_24")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video_in, "-i", master_wav, "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2", "-shortest",
                    "-movflags", "+faststart", video_out], check=True)
    json.dump(cues, open(os.path.join(workdir, "cue_sheet.json"), "w"), ensure_ascii=False, indent=1)
    sound_map_png(os.path.join(workdir, "sound_map.png"), energy, fps, cues, dur)
    return dict(cues=cues, workdir=workdir, peaks=peaks)


if __name__ == "__main__":
    vin = sys.argv[1] if len(sys.argv) > 1 else "/home/claude/studio/out/original/zaqzouq_short_ORIGINAL.mp4"
    vout = sys.argv[2] if len(sys.argv) > 2 else "/home/claude/studio/out/zaqzouq_short_SOUND_DESIGN.mp4"
    r = run(vin, vout)
    sn = [c for c in r["cues"] if c["snapped_ms"]]
    print(f"cues: {len(r['cues'])} | snapped to motion peaks: {len(sn)} -> {[(c['label'], c['snapped_ms']) for c in sn]}")
    print("out:", vout)
