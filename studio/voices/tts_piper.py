"""Offline Arabic dialogue with Piper (fallback when the approved ElevenLabs voices are not connected).
Runs on the GitHub runner (the model host is not reachable from the chat workspace).
usage: python tts_piper.py LINES.json MODEL.onnx OUTDIR   -> OUTDIR/<id>__<take>.wav (raw, pitch is set in post)"""
import json, os, sys, wave
from piper import PiperVoice, SynthesisConfig

spec, model, out = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(out, exist_ok=True)
voice = PiperVoice.load(model)
TAKES = dict(a=dict(length_scale=1.08, noise_scale=0.6, noise_w_scale=0.75),
             b=dict(length_scale=1.18, noise_scale=0.7, noise_w_scale=0.85),
             c=dict(length_scale=0.98, noise_scale=0.55, noise_w_scale=0.7))
for ln in json.load(open(spec, encoding="utf-8"))["lines"]:
    for k, cfg in TAKES.items():
        p = os.path.join(out, f"{ln['id']}__{k}.wav")
        with wave.open(p, "wb") as wf:
            voice.synthesize_wav(ln["ar"], wf, syn_config=SynthesisConfig(sentence_silence=0.0, **cfg))
        with wave.open(p) as r:
            print(f"{p}: {r.getnframes() / r.getframerate():.2f}s")
