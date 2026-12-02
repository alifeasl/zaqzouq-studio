"""Draw every episode spec at small size every 0.5 s (horizontal and vertical) to catch engine errors before a long render."""
import sys, glob, json, os, traceback, cairo
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import engine
bad = 0
for p in sorted(glob.glob(os.path.join(HERE, "specs", "*.json"))):
    spec = json.load(open(p))
    try:
        ep = engine.Episode(spec, os.path.join(os.environ.get("TMPDIR", "/tmp"), "val_" + spec["slug"]))
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 320, 180)
        n = 0; t = 0.0
        while t < ep.dur:
            for vert in (False, True):
                w, h = (180, 320) if vert else (320, 180)
                s2 = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
                ep.draw(cairo.Context(s2), t, w, h, vert)
                n += 1
            t += 0.5
        print("OK ", spec["slug"], f"{ep.dur:.1f}s", n, "frames")
    except Exception as e:
        bad += 1; print("BAD", spec["slug"], repr(e)); traceback.print_exc(limit=3)
sys.exit(1 if bad else 0)
