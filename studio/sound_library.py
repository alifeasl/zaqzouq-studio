"""Zaqzouq Sound Library: builds a categorized, license-tracked SFX library from CC0 GitHub sources.

Usage:  python3 sound_library.py [LIB_DIR]      (default /home/claude/zaqzouq_sound_library)
Every file keeps: source repo, original path, license, author, sync point (when known), duration, loudness.
Only GitHub is reachable from the workspace, so all sources are GitHub repos with a verified CC0 license file.
Zaqzouq's own voice (chirps, laughs) is generated in audio.py and catalogued as an original channel asset.
"""
import json
import os
import subprocess
import sys

import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from scipy.signal import resample_poly

SR = 48000
SRC = os.environ.get("ZQ_SFX_SRC", os.path.expanduser("~/sfx_src"))

SOURCES = {
    "sfx-kit": dict(repo="wyzowl/sfx-kit", license="CC0-1.0", author="Wyzowl SFX Kit", sparse=None),
    "lav": dict(repo="lavenderdotpet/CC0-Public-Domain-Sounds", license="CC0-1.0", author="see pack",
                sparse=["kenney_impactsounds", "bb - Slide Whistle (Aug 2021)", "100-CC0-SFX",
                        "40-cc0-water-splash-slime-sfx", "75-cc0-breaking-falling-hit-sfx", "LICENSE"]),
}

# category -> list of (source, path glob relative to repo, author, id prefix)
PICKS = {
    "foley/footsteps": [("lav", "kenney_impactsounds/Audio/footstep_grass_*.ogg", "Kenney", "step_grass"),
                        ("lav", "kenney_impactsounds/Audio/footstep_wood_*.ogg", "Kenney", "step_wood")],
    "foley/impacts_soft": [("lav", "kenney_impactsounds/Audio/impactSoft_*.ogg", "Kenney", "soft"),
                           ("lav", "kenney_impactsounds/Audio/impactGeneric_light_*.ogg", "Kenney", "generic")],
    "cartoon/bonks": [("lav", "kenney_impactsounds/Audio/impactWood_*.ogg", "Kenney", "wood"),
                      ("lav", "kenney_impactsounds/Audio/impactBell_heavy_*.ogg", "Kenney", "bell")],
    "cartoon/springs": [("lav", "100-CC0-SFX/spring_*.ogg", "rubberduck (OpenGameArt 100 CC0 SFX)", "spring")],
    "cartoon/slide_whistle": [("lav", "bb - Slide Whistle (Aug 2021)/*.wav", "Ben Burnes", "whistle")],
    "cartoon/pops": [("sfx-kit", "sounds/pops/*.wav", "Wyzowl SFX Kit", "")],
    "cartoon/bounce_spin_zoom": [("sfx-kit", "sounds/bounce-spin-zoom/*.wav", "Wyzowl SFX Kit", "")],
    "cartoon/appear_vanish": [("sfx-kit", "sounds/appear-and-vanish/*.wav", "Wyzowl SFX Kit", "")],
    "cartoon/celebration": [("sfx-kit", "sounds/celebration/*.wav", "Wyzowl SFX Kit", "")],
    "cartoon/shimmers": [("sfx-kit", "sounds/shimmers/*.wav", "Wyzowl SFX Kit", "")],
    "transitions/whooshes": [("sfx-kit", "sounds/whooshes/*.wav", "Wyzowl SFX Kit", ""),
                             ("sfx-kit", "sounds/swishes-and-zips/*.wav", "Wyzowl SFX Kit", "")],
    "transitions/risers": [("sfx-kit", "sounds/risers-and-fallers/*.wav", "Wyzowl SFX Kit", "")],
    "foley/props": [("sfx-kit", "sounds/foley/*.wav", "Wyzowl SFX Kit", ""),
                    ("sfx-kit", "sounds/everyday-props/*.wav", "Wyzowl SFX Kit", "")],
    "nature/water": [("lav", "40-cc0-water-splash-slime-sfx/*.ogg", "rubberduck (OpenGameArt)", "water")],
    "ui/tones": [("sfx-kit", "sounds/tones/*.wav", "Wyzowl SFX Kit", "")],
}


def _git(args, tries=3, limit=300):
    """git with a hard time limit and retries: a partial clone can stall without output on a busy runner."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_HTTP_LOW_SPEED_LIMIT="1000", GIT_HTTP_LOW_SPEED_TIME="60")
    for i in range(tries):
        try:
            subprocess.run(["git", *args], check=True, timeout=limit, env=env)
            return
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as e:
            print(f"[sound-library] git {args[0]} failed ({type(e).__name__}), try {i + 1}/{tries}", flush=True)
            if i == tries - 1:
                raise


def fetch():
    import shutil
    os.makedirs(SRC, exist_ok=True)
    for key, s in SOURCES.items():
        d = os.path.join(SRC, "sfx-kit" if key == "sfx-kit" else "CC0-Public-Domain-Sounds")
        if os.path.isdir(os.path.join(d, ".git")) and os.path.exists(os.path.join(d, ".zq_ok")):
            continue
        shutil.rmtree(d, ignore_errors=True)
        url = f"https://github.com/{s['repo']}"
        print(f"[sound-library] cloning {s['repo']}", flush=True)
        if s["sparse"]:
            _git(["clone", "-q", "--depth", "1", "--filter=blob:none", "--sparse", url, d])
            _git(["-C", d, "sparse-checkout", "set", "--no-cone", *[f"/{p}" for p in s["sparse"]]], limit=600)
        else:
            _git(["clone", "-q", "--depth", "1", url, d], limit=600)
        open(os.path.join(d, ".zq_ok"), "w").close()


def _load(path):
    y, sr = sf.read(path, always_2d=True)
    y = y.astype(np.float64)
    if y.shape[1] == 1:
        y = np.repeat(y, 2, axis=1)
    if sr != SR:
        g = np.gcd(sr, SR)
        y = resample_poly(y, SR // g, sr // g, axis=0)
    return y


def build(lib):
    import glob
    fetch()
    kit = json.load(open(os.path.join(SRC, "sfx-kit", "sounds.json")))["sounds"]
    kit_by_file = {s["file"]: s for s in kit}
    meter = pyln.Meter(SR)
    catalog = []
    for cat, picks in PICKS.items():
        os.makedirs(os.path.join(lib, cat), exist_ok=True)
        for src, pattern, author, prefix in picks:
            root = os.path.join(SRC, "sfx-kit" if src == "sfx-kit" else "CC0-Public-Domain-Sounds")
            for p in sorted(glob.glob(os.path.join(root, pattern))):
                rel = os.path.relpath(p, root)
                base = os.path.splitext(os.path.basename(p))[0]
                sid = (prefix + "_" if prefix else "") + base.lower().replace(" ", "_").replace("'", "")
                out = os.path.join(lib, cat, sid + ".wav")
                y = _load(p)
                sf.write(out, y, SR, subtype="PCM_24")
                meta = kit_by_file.get(rel, {})
                try:
                    lufs = float(meter.integrated_loudness(y)) if len(y) > SR * 0.4 else None
                except Exception:
                    lufs = None
                catalog.append(dict(
                    id=sid, category=cat, file=os.path.relpath(out, lib), duration=round(len(y) / SR, 3),
                    peak_db=round(20 * np.log10(np.max(np.abs(y)) + 1e-9), 1),
                    lufs=None if lufs is None or not np.isfinite(lufs) else round(lufs, 1),
                    sync_at=(meta.get("sync") or {}).get("at"), description=meta.get("description"),
                    tags=meta.get("tags"), source_repo=SOURCES[src]["repo"], source_path=rel,
                    author=author, license=SOURCES[src]["license"], commercial_use=True, attribution_required=False))
    # original channel voice assets (generated, not downloaded)
    sys.path.insert(0, os.path.dirname(__file__))
    import audio as A
    os.makedirs(os.path.join(lib, "zaqzouq_voice"), exist_ok=True)
    gens = {"chirp_surprised": A.sfx_chirp(0.18, 1600, 3300), "chirp_question": A.sfx_chirp(0.16, 2200, 1500),
            "chirps_happy": A.sfx_chirps(4, 0.12, 1900), "chirps_laugh": A.sfx_chirps(7, 0.1, 2000),
            "dizzy_birdies": A.sfx_tweet_dizzy(2.2)}
    for k, v in gens.items():
        y = resample_poly(v, SR // 300, A.SR // 300)
        y = np.stack([y, y], axis=1)
        out = os.path.join(lib, "zaqzouq_voice", k + ".wav")
        sf.write(out, y, SR, subtype="PCM_24")
        catalog.append(dict(id=k, category="zaqzouq_voice", file=os.path.relpath(out, lib), duration=round(len(y) / SR, 3),
                            peak_db=None, lufs=None, sync_at=0.0, description="Zaqzouq's signature synthesized voice",
                            tags=["zaqzouq", "chirp", "original"], source_repo="studio/audio.py", source_path=k,
                            author="Zaqzouq Kids (original)", license="Original channel asset",
                            commercial_use=True, attribution_required=False))
    json.dump(catalog, open(os.path.join(lib, "catalog.json"), "w"), ensure_ascii=False, indent=1)
    with open(os.path.join(lib, "catalog.csv"), "w", encoding="utf-8") as f:
        f.write("id,category,duration,sync_at,license,author,source_repo,source_path\n")
        for c in catalog:
            f.write(f'{c["id"]},{c["category"]},{c["duration"]},{c["sync_at"]},{c["license"]},"{c["author"]}",'
                    f'{c["source_repo"]},"{c["source_path"]}"\n')
    return catalog


class Library:
    def __init__(self, lib=None):
        self.lib = lib = lib or os.environ.get("ZQ_SOUND_LIB", os.path.expanduser("~/zaqzouq_sound_library"))
        self.cat = {c["id"]: c for c in json.load(open(os.path.join(lib, "catalog.json")))}

    def find(self, category=None, contains=None):
        return [c for c in self.cat.values() if (not category or c["category"].startswith(category))
                and (not contains or contains in c["id"])]

    def load(self, sid):
        c = self.cat[sid]
        y, _ = sf.read(os.path.join(self.lib, c["file"]), always_2d=True)
        return y.astype(np.float64), c


if __name__ == "__main__":
    lib = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("ZQ_SOUND_LIB", os.path.expanduser("~/zaqzouq_sound_library"))
    cat = build(lib)
    from collections import Counter
    print(len(cat), "sounds")
    for k, v in sorted(Counter(c["category"] for c in cat).items()):
        print(f"  {k}: {v}")
