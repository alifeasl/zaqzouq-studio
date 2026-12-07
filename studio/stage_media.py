"""Copy finished episodes from the private store to the branch `publish-media`, so the owner's verified YouTube
connection can fetch them by URL. Only projects named in studio/publish_request.json are staged (they are about to
go public anyway). Runs on GitHub Actions (OIDC -> control room -> short-lived signed URLs).
usage: python stage_media.py OUTDIR"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import worker as WK

out = sys.argv[1]
req = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "publish_request.json"), encoding="utf-8"))
L = WK.Link("stage")
manifest = {}
for slug in req["slugs"]:
    items = L.list(f"projects/{slug}")
    os.makedirs(os.path.join(out, slug), exist_ok=True)
    got = []
    for it in items:
        name = it["pathname"].rsplit("/", 1)[-1]
        keep = name.endswith((".mp4", "_thumb.jpg", ".srt")) or name in ("meta.json", "qc.json", "creative_qc.json")
        if not keep or it.get("size", 0) > 95 * 1024 * 1024:
            continue
        L.download(it["pathname"], os.path.join(out, slug, name))
        got.append({"name": name, "size": os.path.getsize(os.path.join(out, slug, name))})
    manifest[slug] = got
    print(slug, [g["name"] for g in got], flush=True)
json.dump(manifest, open(os.path.join(out, "manifest.json"), "w"), ensure_ascii=False, indent=1)
