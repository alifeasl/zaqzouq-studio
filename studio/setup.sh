#!/usr/bin/env bash
# Zaqzouq Studio: rebuild the production workspace in a fresh session (~2-3 min).
# Every tool here was tested on 2026-12-02. Licenses: see TOOLS.md.
set -e
export DEBIAN_FRONTEND=noninteractive
STUDIO="${1:-$(cd "$(dirname "$0")" && pwd)}"
LIB="${ZQ_SOUND_LIB:-$HOME/zaqzouq_sound_library}"
mkdir -p "$STUDIO/out" ~/.fonts /tmp/zq-fonts

echo "[setup] system packages"
# 1) system packages: FluidSynth + FluidR3 GM soundfont (MIT)
if ! command -v fluidsynth >/dev/null; then
  if sudo -n true 2>/dev/null; then S="sudo env DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a NEEDRESTART_SUSPEND=1"; else S="env NEEDRESTART_MODE=a NEEDRESTART_SUSPEND=1"; fi
  # the man-db trigger can take many minutes on Ubuntu 24.04 runners; it is not needed here
  $S rm -f /var/lib/man-db/auto-update 2>/dev/null || true
  timeout 300 $S apt-get -o DPkg::Lock::Timeout=180 update -qq && timeout 600 $S apt-get -o DPkg::Lock::Timeout=180 install -y -qq --no-install-recommends fluidsynth fluid-soundfont-gm ffmpeg libcairo2-dev pkg-config fontconfig libraqm0 libfribidi0 libharfbuzz0b >/dev/null
fi

echo "[setup] python libraries"
# 2) python libraries
timeout 600 pip install --break-system-packages -q pycairo numpy scipy "pillow>=12.3" fonttools brotli \
  librosa opencv-python-headless mido \
  pedalboard pyloudnorm noisereduce soundfile matplotlib --progress-bar off --timeout 60 --retries 3

echo "[setup] fonts"
# 3) fonts (OFL): Lalezar (Arabic + Latin merged), Cairo, Fredoka
cd /tmp/zq-fonts
timeout 180 npm pack -s @fontsource/lalezar @fontsource/cairo @fontsource/fredoka >/dev/null
for f in *.tgz; do mkdir -p "${f%.tgz}" && tar xzf "$f" -C "${f%.tgz}"; done
python3 - <<'EOF'
import glob, os
from fontTools.ttLib import TTFont
from fontTools.merge import Merger
H = os.path.expanduser("~/.fonts/")
def conv(src, dst):
    f = TTFont(src); f.flavor = None; f.save(dst); return dst
lz = glob.glob("/tmp/zq-fonts/fontsource-lalezar-*/package/files/")[0]
parts = [conv(lz + f"lalezar-{s}-400-normal.woff2", f"/tmp/zq-fonts/lz-{s}.ttf") for s in ("arabic", "latin")]
Merger().merge(parts).save(H + "Lalezar.ttf")
fr = glob.glob("/tmp/zq-fonts/fontsource-fredoka-*/package/files/")[0]
conv(fr + "fredoka-latin-700-normal.woff2", H + "Fredoka-Bold.ttf")
ca = glob.glob("/tmp/zq-fonts/fontsource-cairo-*/package/files/")[0]
conv(ca + "cairo-arabic-900-normal.woff2", H + "Cairo-Black.ttf")
print("fonts ok")
EOF
fc-cache -f >/dev/null

echo "[setup] sound library"
# 4) Zaqzouq Sound Library (CC0 sources on GitHub, sparse clone, ~70 MB) + catalog with licenses
[ -f "$LIB/catalog.json" ] || timeout 900 python3 "$STUDIO/sound_library.py" "$LIB"
python3 -c "import cairo, librosa, cv2, mido, pedalboard, pyloudnorm; from PIL import features; assert features.check(\"raqm\"), \"Pillow has no raqm (Arabic shaping)\"; print(\"studio ready\")"
