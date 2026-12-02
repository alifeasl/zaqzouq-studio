"""Sound for engine episodes: maps the engine's cue kinds to real library sounds, mixes stems, masters to -14 LUFS / -1 dBTP."""
import os
import subprocess
import sys

import numpy as np
import soundfile as sf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audio_post as AP
from sound_library import Library, SR

# kind -> (category, id contains) ; variants rotate so repeats never use the identical sample
KINDS = {
    "whistle_rise": ("cartoon/slide_whistle", "whistle_quick_rise"), "whistle_drop": ("cartoon/slide_whistle", "whistle_fast_drop"),
    "pop_large": ("cartoon/pops", "pop-large"), "pop_medium": ("cartoon/pops", "pop-medium"), "pop_small": ("cartoon/pops", "pop-small"),
    "spring": ("cartoon/springs", "spring"), "step_grass": ("foley/footsteps", "grass"), "soft_land": ("foley/impacts_soft", "medium"),
    "kick": ("foley/impacts_soft", "heavy"), "bonk": ("cartoon/bonks", "wood_impactwood_medium"), "confetti": ("cartoon/celebration", "confetti"),
    "shimmer_short": ("cartoon/shimmers", "short"), "shimmer_medium": ("cartoon/shimmers", "medium"),
    "whoosh": ("transitions/whooshes", "whoosh"), "chirp_surprised": ("zaqzouq_voice", "chirp_surprised"),
    "chirps_happy": ("zaqzouq_voice", "chirps_happy"), "chirp_question": ("zaqzouq_voice", "chirp_question"),
    "chirps_laugh": ("zaqzouq_voice", "chirps_laugh"), "dizzy": ("zaqzouq_voice", "dizzy"),
}


def resolve(ep, lib, log=None):
    R = AP.Rotator(lib)
    out, used = [], {}
    for c in ep.cues:
        cat, sub = KINDS[c["kind"]]
        ids = [x["id"] for x in lib.find(cat, sub)]
        if c["kind"] == "spring":
            ids = [x["id"] for x in sorted(lib.find(cat, sub), key=lambda x: x["duration"]) if x["duration"] <= 0.8] or ids
        if not ids:
            raise RuntimeError(f"no library sound for {c['kind']} ({cat}/{sub})")
        sid = R.pick(ids)
        used[sid] = used.get(sid, 0) + 1
        out.append(dict(track=c["track"], t=c["t"], sid=sid, gen=None, gain=c["gain"], pan=c["pan"], pitch=1.0,
                        label=c["label"] or c["kind"], snapped_ms=0))
    if log:
        log(f"اختير {len(used)} مؤثراً مختلفاً لـ {len(out)} موضعاً من مكتبة CC0")
    return out, used


def build(ep, video_in, video_out, workdir, log=None):
    os.makedirs(workdir, exist_ok=True)
    lib = Library()
    cues, used = resolve(ep, lib, log)
    dips = [c["t"] + 0.25 for c in cues if c["label"] == "BONK"]
    stems, mix = AP.render(cues, lib, ep.dur, workdir, dips=dips)
    final = AP.master(mix, tp_limit=-1.6)  # AAC encoding adds ~0.3-0.5 dB of peak; leave room so the delivered file stays <= -1 dBTP
    stem_dir = os.path.join(workdir, "stems")
    os.makedirs(stem_dir, exist_ok=True)
    for k, v in stems.items():
        sf.write(os.path.join(stem_dir, f"{AP.TRACKS.index(k) + 1:02d}_{k}.wav"), v.astype(np.float32), SR, subtype="PCM_24")
    premix = os.path.join(workdir, "premix.wav")
    sf.write(premix, (mix / (np.max(np.abs(mix)) + 1e-9) * 0.5).astype(np.float32), SR, subtype="PCM_24")
    master_wav = os.path.join(workdir, "master.wav")
    sf.write(master_wav, final.astype(np.float32), SR, subtype="PCM_24")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video_in, "-i", master_wav, "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2", "-shortest",
                    "-movflags", "+faststart", video_out], check=True)
    meta = {sid: lib.cat[sid] for sid in used}
    return dict(cues=cues, used=used, master=master_wav, premix=premix, stems=stem_dir, meta=meta)


def cut_short_audio(master_wav, t0, t1, out_wav):
    """A Short's sound is cut from the finished episode mix, faded, then re-mastered to -14 LUFS."""
    y, sr = sf.read(master_wav, always_2d=True)
    seg_ = y[int(t0 * sr):int(t1 * sr)].copy()
    f = int(0.25 * sr)
    seg_[:f] *= np.linspace(0, 1, f)[:, None]
    seg_[-f * 3:] *= np.linspace(1, 0, f * 3)[:, None]
    sf.write(out_wav, AP.master(seg_, tp_limit=-1.6).astype(np.float32), sr, subtype="PCM_24")
    return out_wav
