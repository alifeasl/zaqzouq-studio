"""Zaqzouq production worker. Runs with no AI and no open chat: GitHub Actions (cron + on-demand) or any PC.

  python worker.py            -> pull control + requests, produce the next spec in specs/, publish if allowed
  python worker.py --local    -> same, without the control-room API (files only)

Env: ZQ_API_URL, ZQ_WORKER_SECRET (control room), YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN (YouTube),
     ZQ_SOUND_LIB (sound library dir), ZQ_WORK (work dir).
Every stage writes a real event; progress numbers are frames actually encoded.
"""
import datetime as dt
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
WORK = os.environ.get("ZQ_WORK", os.path.join(HERE, "work"))
API = os.environ.get("ZQ_API_URL", "").rstrip("/")
SECRET = os.environ.get("ZQ_WORKER_SECRET", "")
AGENTS = dict(exec="المدير التنفيذي", research="الباحث", writer="الكاتب", director="المخرج", design="المصمم",
              anim="المحرك", sound="مهندس الصوت", edit="المونتير", seo="خبير SEO", pub="مدير النشر",
              analyst="محلل البيانات", qc="مراقب الجودة", dev="المطور التقني")


def now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


# ---------------- control-room link ----------------
class Link:
    def __init__(self, run_id):
        self.run_id, self.buf, self.last, self.run = run_id, [], 0.0, {}
        self.enabled = bool(API and (SECRET or os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL")))
        self._oidc, self._oidc_at = None, 0
        os.makedirs(WORK, exist_ok=True)
        self.logf = open(os.path.join(WORK, f"{run_id}.events.jsonl"), "a", encoding="utf-8")

    def auth(self):
        """GitHub Actions: short-lived OIDC token for this repo (no stored secret). Elsewhere: ZQ_WORKER_SECRET."""
        if SECRET:
            return SECRET
        if not self._oidc or time.time() - self._oidc_at > 240:
            u = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"] + "&audience=zaqzouq-control"
            r = urllib.request.Request(u, headers={"Authorization": "Bearer " + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]})
            with urllib.request.urlopen(r, timeout=30) as resp:
                self._oidc, self._oidc_at = json.loads(resp.read())["value"], time.time()
        return self._oidc

    def call(self, path, body=None, timeout=60):
        if not self.enabled:
            return None
        req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": "Bearer " + self.auth(), "Content-Type": "application/json"},
                                     method="POST" if body is not None else "GET")
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    return json.loads(r.read() or b"{}")
            except Exception as e:  # network hiccup: retry, never crash production over the dashboard
                err = e
                time.sleep(2 * (attempt + 1))
        print("control-room call failed:", path, err, file=sys.stderr)
        return None

    def event(self, agent, kind, msg, tool=None, detail=None, stage=None):
        e = dict(at=now(), agent=AGENTS.get(agent, agent), kind=kind, msg=msg, tool=tool, detail=detail, stage=stage, run_id=self.run_id)
        e = {k: v for k, v in e.items() if v is not None}
        self.buf.append(e)
        self.logf.write(json.dumps(e, ensure_ascii=False) + "\n")
        self.logf.flush()
        print(f"[{e['agent']}] {kind}: {msg}" + (f" ({detail})" if detail else ""), flush=True)
        self.flush()

    def state(self, **kw):
        self.run.update(kw)
        self.run.update(run_id=self.run_id, heartbeat_at=now())
        self.flush(force=kw.get("force", False))

    def flush(self, force=False):
        if not self.enabled or (not force and time.time() - self.last < 8):
            return
        self.last = time.time()
        body = dict(run=self.run, events=self.buf)
        if self.call("/api/worker/push", body) is not None:
            self.buf = []

    def push(self, **kw):
        return self.call("/api/worker/push", kw)

    def upload(self, path, pathname, content_type):
        """Upload a file to the private store with a presigned PUT from the control room."""
        if not self.enabled:
            return None
        data = open(path, "rb").read()
        tried = []
        # the store checks the declared type against the file; text formats get a few accepted spellings
        alts = {"text/plain": ["application/x-subrip", "text/plain", "text/plain; charset=utf-8", "application/octet-stream"],
                "application/json": ["application/json", "text/plain", "application/octet-stream"]}.get(content_type, [content_type])
        for ct in alts:
            r = self.call("/api/worker/presign", dict(pathname=pathname, content_type=ct))
            if not r or "url" not in r:
                tried.append(f"{ct}: presign failed")
                continue
            req = urllib.request.Request(r["url"], data=data, method="PUT", headers={"Content-Type": ct, **r.get("headers", {})})
            try:
                with urllib.request.urlopen(req, timeout=600) as resp:
                    resp.read()
                return pathname
            except urllib.error.HTTPError as e:
                tried.append(f"{ct}: HTTP {e.code} {e.read()[:200]!r}")
        raise RuntimeError(f"upload refused for {pathname}: " + " | ".join(tried))


# ---------------- helpers ----------------
def sh(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def loudness(path):
    out = subprocess.run(["ffmpeg", "-nostats", "-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    summ = out[out.rfind("Summary:"):]
    i = float(re.search(r"I:\s+(-?[\d.]+) LUFS", summ).group(1))
    tp = float(re.search(r"Peak:\s+(-?[\d.]+) dBFS", summ).group(1))
    return i, tp


def probe(path):
    j = json.loads(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height,codec_type",
                       "-of", "json", path]).stdout)
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    return float(j["format"]["duration"]), v["width"], v["height"], any(s["codec_type"] == "audio" for s in j["streams"])


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def qc(path, kind, ep_dur=None):
    """Hard checks. Returns (ok, results)."""
    res = {}
    dur, w, h, has_a = probe(path)
    res["duration_s"] = round(dur, 2)
    res["resolution"] = f"{w}x{h}"
    if kind == "episode":
        res["duration_ok"] = 120 <= dur <= 240
        res["res_ok"] = (w, h) == (1920, 1080)
    else:
        res["duration_ok"] = 10 <= dur <= 60
        res["res_ok"] = (w, h) == (1080, 1920)
    res["audio_ok"] = has_a
    i, tp = loudness(path)
    res["lufs"], res["true_peak_dbtp"] = i, tp
    res["loudness_ok"] = abs(i + 14) <= 1.0 and tp <= -0.9
    bd = subprocess.run(["ffmpeg", "-nostats", "-i", path, "-vf", "blackdetect=d=0.6:pix_th=0.08", "-an", "-f", "null", "-"],
                        capture_output=True, text=True).stderr
    res["black_segments"] = len(re.findall(r"black_start", bd))
    fz = subprocess.run(["ffmpeg", "-nostats", "-i", path, "-vf", "freezedetect=n=0.001:d=4", "-an", "-f", "null", "-"],
                        capture_output=True, text=True).stderr
    res["frozen_segments"] = len(re.findall(r"freeze_start", fz))
    ok = all(res[k] for k in ("duration_ok", "res_ok", "audio_ok", "loudness_ok")) and res["black_segments"] == 0 and res["frozen_segments"] == 0
    return ok, res


# ---------------- the run ----------------
def next_spec(done_slugs):
    for p in sorted(glob.glob(os.path.join(HERE, "specs", "*.json"))):
        s = json.load(open(p, encoding="utf-8"))
        if s["slug"] not in done_slugs:
            return p, s
    return None, None


def spec_by_slug(slug):
    for p in sorted(glob.glob(os.path.join(HERE, "specs", "*.json"))):
        s = json.load(open(p, encoding="utf-8"))
        if s["slug"] == slug:
            return p, s
    return None, None


RESET = dict(recut=["animate", "sound", "package", "short1", "short2", "qc", "store"],
             rerender_scene=["animate", "sound", "package", "short1", "short2", "qc", "store"],
             remix=["sound", "short1", "short2", "qc", "store"], retry_errors=["qc", "store"])


def baghdad_today():
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=3)).date().isoformat()


def check():
    """Cheap decision for the scheduler: is there work? Prints run=true|false for GitHub Actions."""
    L = Link("check")
    p = L.call("/api/worker/pull") or {}
    run = p.get("run") or {}
    reqs = [q for q in p.get("requests", []) if q["action"] in ("start", "resume", "rerender_scene", "recut", "remix", "retry_errors")]
    hb = run.get("heartbeat_at")
    stale = (not hb) or (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(hb.replace("Z", "+00:00"))).total_seconds() > 1800
    busy = run.get("status") == "running" and not stale
    h_bag = (dt.datetime.now(dt.timezone.utc).hour + 3) % 24
    daily_due = run.get("last_success_day") != baghdad_today() and h_bag >= 1 and not (p.get("control") or {}).get("paused")
    retry_due = run.get("status") == "failed" and stale and run.get("retries_today", 0) < 3
    go = (not busy) and bool(reqs or daily_due or retry_due)
    why = "requests" if reqs else "daily" if daily_due else "retry" if retry_due else "nothing"
    print(f"run={'true' if go else 'false'}\nreason={why}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"run={'true' if go else 'false'}\nreason={why}\n")
    return 0


def produce(L, spec_path, spec, control, reset=()):
    import engine as E
    import engine_audio as EA
    from engine_audio import cut_short_audio
    slug = spec["slug"]
    wd = os.path.join(WORK, slug)
    os.makedirs(wd, exist_ok=True)
    state_p = os.path.join(wd, "state.json")
    st = json.load(open(state_p)) if os.path.exists(state_p) else dict(slug=slug, stages={}, files={})
    for k in reset:
        st["stages"].pop(k, None)
    save = lambda: json.dump(st, open(state_p, "w"), ensure_ascii=False, indent=1)
    done = lambda k: st["stages"].get(k) == "done"
    project = dict(id=slug, title_ar=spec["title_ar"], title_en=spec["title_en"], spec=os.path.basename(spec_path),
                   started_at=st.get("started_at") or now())
    st["started_at"] = project["started_at"]

    def stage(key, agent, label, tool):
        L.state(status="running", agent=AGENTS[agent], stage=label, tool=tool, task=f"«{spec['title_ar']}» — {label}", progress=None, force=True)
        L.event(agent, "stage", f"بدء: {label}", tool=tool, stage=key)

    def finish(key, msg, detail=None, agent="exec"):
        st["stages"][key] = "done"
        save()
        L.event(agent, "stage", f"اكتمل: {msg}", detail=detail, stage=key)
        L.push(projects={slug: dict(project, stages=st["stages"], files=st["files"], updated_at=now())})

    # 1. script (written by AI in advance; validated here)
    stage("script", "writer", "السيناريو", "spec JSON")
    ep = E.Episode(spec, wd)
    L.event("writer", "file", f"سيناريو «{spec['title_ar']}»: {len(ep.beats)} مشهداً، {ep.dur:.1f} ث، {len(ep.captions)} ترجمة",
            detail=spec.get("lesson_ar"))
    finish("script", "السيناريو", f"{ep.dur:.1f} ث")
    if control.get("paused"):
        L.event("exec", "stage", "توقف مؤقت بطلب من لوحة التحكم بعد مرحلة السيناريو")
        return "paused"

    # 2. design preview (real frames from the rigs)
    if not done("design"):
        stage("design", "design", "معاينة التصميم", "pycairo")
        import cairo
        from PIL import Image
        thumbs = []
        for b in ep.beats[:12]:
            S = cairo.ImageSurface(cairo.FORMAT_ARGB32, 640, 360)
            c = cairo.Context(S)
            c.set_source_rgb(1, 1, 1)
            c.paint()
            ep.draw(c, b["t0"] + b["dur"] * 0.55, 640, 360)
            p = os.path.join(wd, f"preview_{b['i']:02d}.png")
            S.write_to_png(p)
            thumbs.append(Image.open(p).convert("RGB"))
        sheet = Image.new("RGB", (640 * 4, 360 * ((len(thumbs) + 3) // 4)), "white")
        for i, im in enumerate(thumbs):
            sheet.paste(im, ((i % 4) * 640, (i // 4) * 360))
        st["files"]["design_sheet"] = os.path.join(wd, "design_sheet.jpg")
        sheet.save(st["files"]["design_sheet"], quality=85)
        finish("design", "معاينة التصميم", f"{len(thumbs)} لقطة")

    # 3. animate + render (real frame counts)
    ep_video = os.path.join(wd, f"{slug}_picture.mp4")
    if not done("animate"):
        stage("animate", "anim", "التحريك والرندر 1080p", "pycairo → ffmpeg libx264")
        t_start = time.time()

        def prog(d, n, label, frame):
            L.state(progress=dict(done=d, total=n, unit="إطار", label="رندر الحلقة", at=now()),
)
            if frame and L.enabled:
                try:
                    L.upload(frame, "live/latest.jpg", "image/jpeg")
                    L.state(snapshot_pathname="live/latest.jpg", snapshot_at=now(), snapshot_label=f"إطار {d} من {n}")
                except Exception as e:
                    print("snapshot upload failed:", e, file=sys.stderr)
        ep.render(ep_video, progress=prog, label="episode")
        finish("animate", "الرندر", f"{int(ep.dur * E.FPS)} إطاراً في {time.time() - t_start:.0f} ث", agent="anim")

    # 4. sound: library search + placement, mixing, mastering
    ep_final = os.path.join(wd, f"{slug}.mp4")
    if not done("sound"):
        stage("sound", "sound", "المؤثرات والمكساج والماستر", "CC0 library + pedalboard + pyloudnorm")
        from sound_library import Library
        lib = Library()
        L.event("sound", "search", f"بحث في مكتبة المؤثرات: {len(lib.cat)} صوتاً CC0", tool="catalog.json")
        r = EA.build(ep, ep_video, ep_final, os.path.join(wd, "audio"), log=lambda m: L.event("sound", "search", m))
        for sid, n in sorted(r["used"].items(), key=lambda x: -x[1]):
            m = r["meta"][sid]
            L.event("sound", "file", f"تركيب {sid} × {n}", detail=f"{m['license']} — {m.get('author')} — {m.get('source_repo') or ''}")
        st["files"]["master_wav"] = r["master"]
        st["files"]["premix_wav"] = r["premix"]
        st["sfx_used"] = {sid: dict(count=n, license=r["meta"][sid]["license"], author=r["meta"][sid].get("author"),
                                    file=r["meta"][sid]["file"]) for sid, n in r["used"].items()}
        st["cues"] = r["cues"]
        i, tp = loudness(ep_final)
        finish("sound", "الصوت", f"{i:.1f} LUFS / {tp:.1f} dBTP", agent="sound")

    # 5. captions + thumbnail + metadata
    if not done("package"):
        stage("package", "seo", "الترجمات والصورة المصغرة والبيانات", "Pillow + raqm")
        ep.write_srt(os.path.join(wd, f"{slug}.ar.srt"), os.path.join(wd, f"{slug}.en.srt"))
        ep.thumbnail(os.path.join(wd, f"{slug}_thumb.jpg"))
        meta = dict(title=f"{spec['title_ar']} | {spec['title_en']} | زقزوق Zaqzouq Kids",
                    description=f"{spec['lesson_ar']}\n{spec['lesson_en']}\n\nزقزوق ولولو وتيمو: أغاني ومغامرات تعليمية للأطفال الصغار (1-4 سنوات) بالعربي مع كلمات إنكليزية.\n"
                                "Original animation, music and sound by Zaqzouq Kids. Sound effects: CC0 (see licenses).",
                    tags=spec.get("tags", []), playlist=spec.get("playlist"), made_for_kids=True, language="ar")
        json.dump(meta, open(os.path.join(wd, "meta.json"), "w"), ensure_ascii=False, indent=1)
        finish("package", "الترجمات والصورة المصغرة", meta["title"], agent="seo")

    # 6. Shorts (vertical renders of real beats, sound cut from the finished mix)
    for k, sp in enumerate(spec.get("shorts", [])[:2], 1):
        key = f"short{k}"
        if done(key):
            continue
        b0, b1 = ep.beats[sp["beats"][0]], ep.beats[sp["beats"][1]]
        t0, t1 = b0["t0"], b1["t1"]
        stage(key, "edit", f"الشورت {k}: {sp['hook_ar']}", "ffmpeg 1080x1920")
        pic = os.path.join(wd, f"{slug}_short{k}_picture.mp4")

        def prog(d, n, label, frame, k=k):
            L.state(progress=dict(done=d, total=n, unit="إطار", label=f"رندر الشورت {k}", at=now()))
        ep.render(pic, t0, t1, (1080, 1920), True, progress=prog, label=f"short{k}")
        wav = cut_short_audio(st["files"]["master_wav"], t0, t1, os.path.join(wd, f"short{k}.wav"))
        out = os.path.join(wd, f"{slug}_short{k}.mp4")
        sh(["ffmpeg", "-y", "-loglevel", "error", "-i", pic, "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-shortest", "-movflags", "+faststart", out])
        ep.write_srt(os.path.join(wd, f"{slug}_short{k}.ar.srt"), os.path.join(wd, f"{slug}_short{k}.en.srt"), t0, t1)
        finish(key, f"الشورت {k}", f"{t1 - t0:.1f} ث", agent="edit")

    # 7. QC (hard gates)
    stage("qc", "qc", "فحص الجودة", "ffprobe + ebur128 + blackdetect + freezedetect")
    results, all_ok = {}, True
    for name, kind in [(f"{slug}.mp4", "episode"), (f"{slug}_short1.mp4", "short"), (f"{slug}_short2.mp4", "short")]:
        p = os.path.join(wd, name)
        if not os.path.exists(p):
            continue
        ok, res = qc(p, kind)
        results[name] = dict(ok=ok, **res)
        all_ok &= ok
        L.event("qc", "qc" if ok else "error", f"{name}: {'ناجح' if ok else 'فشل'}",
                detail=f"{res['duration_s']} ث · {res['resolution']} · {res['lufs']} LUFS / {res['true_peak_dbtp']} dBTP · سواد {res['black_segments']} · تجمد {res['frozen_segments']}")
    st["qc"] = results
    json.dump(results, open(os.path.join(wd, "qc.json"), "w"), ensure_ascii=False, indent=1)
    st["stages"]["qc"] = "done" if all_ok else "failed"
    save()
    if not all_ok:
        L.event("qc", "error", "لم يجتز الفحص؛ لن يُرفع ولن يُنشر")
        return "qc_failed"
    L.event("qc", "fix", "اجتاز كل الفحوص")

    # 8. store files (private store) + catalog
    stage("store", "exec", "حفظ الملفات", "Vercel Blob (خاص)")
    uploads = [(f"{slug}.mp4", "video/mp4", "final", "الحلقة النهائية"), (f"{slug}_picture.mp4", "video/mp4", "original", "الحلقة قبل الصوت"),
               (f"{slug}_short1.mp4", "video/mp4", "final", "الشورت 1"), (f"{slug}_short2.mp4", "video/mp4", "final", "الشورت 2"),
               (f"{slug}_thumb.jpg", "image/jpeg", "thumbnail", "الصورة المصغرة"), ("design_sheet.jpg", "image/jpeg", "sheet", "معاينة التصميم"),
               (f"{slug}.ar.srt", "text/plain", "subtitle", "ترجمة عربية"), (f"{slug}.en.srt", "text/plain", "subtitle", "ترجمة إنكليزية"),
               ("meta.json", "application/json", "meta", "بيانات النشر"), ("qc.json", "application/json", "qc", "تقرير الجودة")]
    for wav, label, role in [("premix.wav", "الصوت قبل الماستر", "before_mix"), ("master.wav", "الصوت بعد الماستر -14 LUFS", "after_mix")]:
        src = os.path.join(wd, "audio", wav)
        m4 = os.path.join(wd, wav.replace(".wav", "_audio.mp4"))
        sh(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=0x171e2e:s=64x64:r=10", "-i", src, "-map", "0:v", "-map", "1:a",
            "-shortest", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", m4])
        uploads.append((os.path.basename(m4), "video/mp4", role, label))
    media = []
    for i, (name, ct, role, label) in enumerate(uploads):
        p = os.path.join(wd, name)
        if not os.path.exists(p):
            continue
        pathname = f"projects/{slug}/{name}"
        size = os.path.getsize(p)
        if L.enabled:
            try:
                L.upload(p, pathname, ct)
            except Exception as e:  # a refused side file must not throw away a finished episode
                L.event("dev", "error", f"تعذّر رفع {name}", detail=str(e)[:400])
                continue
        kind = "image" if ct.startswith("image") else ("audio" if role in ("before_mix", "after_mix") else "video" if ct == "video/mp4" else "file")
        media.append(dict(id=f"{slug}-{i}", order=int(time.time()) * 100 + i, kind=kind, role=role, label=f"{spec['title_ar']} — {label}",
                          pathname=pathname, project=spec["title_ar"], size=size, sha256=sha256(p), created_at=now()))
        L.event("exec", "file", (f"رُفع إلى المخزن الخاص: {pathname}" if L.enabled else f"محفوظ محلياً فقط (لا اتصال بالخادم): {name}"),
                detail=f"{size / 1e6:.2f} MB · sha256 {media[-1]['sha256'][:12]}…")
    L.push(media=media, projects={slug: dict(project, stages=st["stages"], files={m["role"] + ":" + m["pathname"]: m["sha256"] for m in media},
                                              qc=results, sfx_used=st.get("sfx_used"), updated_at=now())})
    finish("store", "حفظ الملفات", f"{len(media)} ملفاً")
    st["media"] = media
    save()
    return "ready"


def publish(L, slug, control):
    """Upload to YouTube when credentials exist and publishing isn't held. Returns video id or None."""
    import youtube as YT
    wd = os.path.join(WORK, slug)
    if control.get("publish_hold"):
        L.event("pub", "stage", "النشر موقوف من لوحة التحكم؛ الفيديو جاهز ومحفوظ")
        return None
    if not YT.configured():
        L.event("pub", "stage", "لا توجد صلاحية يوتيوب (OAuth) بعد؛ الفيديو جاهز ومحفوظ بانتظار المصادقة")
        return None
    meta = json.load(open(os.path.join(wd, "meta.json"), encoding="utf-8"))
    L.state(stage="النشر على يوتيوب", agent=AGENTS["pub"], tool="YouTube Data API v3", progress=None, force=True)
    vid = YT.upload(os.path.join(wd, f"{slug}.mp4"), meta, os.path.join(wd, f"{slug}_thumb.jpg"),
                    [os.path.join(wd, f"{slug}.ar.srt"), os.path.join(wd, f"{slug}.en.srt")],
                    log=lambda m: L.event("pub", "cmd", m))
    L.event("pub", "fix", f"نُشر: https://youtu.be/{vid}")
    return vid


def seed_import(L):
    """One-time import of the channel's earlier real work (pilot videos, frames, audio, SFX, catalogs) — no re-production."""
    seed_dir = os.path.join(os.path.dirname(HERE), "seed")
    if not os.path.exists(os.path.join(seed_dir, "seed.json")):
        return
    seed = json.load(open(os.path.join(seed_dir, "seed.json"), encoding="utf-8"))
    L.event("exec", "cmd", f"استيراد الأعمال السابقة: {len(seed['media'])} ملف وسائط و{len(seed['catalog']['sfx']['items'])} مؤثراً")
    ct = lambda f: "image/jpeg" if f.endswith(".jpg") else "video/mp4"
    for m in seed["media"]:
        L.upload(os.path.join(seed_dir, "media", m["file"]), m["pathname"], ct(m["file"]))
    for s_ in seed["catalog"]["sfx"]["items"]:
        L.upload(os.path.join(seed_dir, "media", s_["file"]), s_["pathname"], "video/mp4")
    L.push(media=seed["media"], catalog=seed["catalog"], logs_seed=seed["logs"], logs_day="2026-12-02", seeded=True)
    L.event("exec", "fix", "اكتمل استيراد الأعمال السابقة إلى المخزن الخاص")


def main():
    run_id = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    L = Link(run_id)
    pulled = L.call("/api/worker/pull") or {}
    control = pulled.get("control", {})
    reqs = pulled.get("requests", [])
    done_slugs = set(pulled.get("done_slugs", []))
    L.state(status="running", agent=AGENTS["exec"], stage="بدء التشغيل", tool="worker.py", task="استلام الطلبات", progress=None, force=True)
    L.event("exec", "cmd", f"بدأ المحرك ({os.environ.get('GITHUB_WORKFLOW', 'local')}) — {len(reqs)} طلباً معلقاً",
            detail=f"run {run_id}")
    if L.enabled and not pulled.get("seeded"):
        try:
            seed_import(L)
        except Exception as e:
            L.event("dev", "error", f"تعذّر استيراد الأعمال السابقة: {e}")
    handled = []
    for q in reqs:
        handled.append(dict(id=q["id"], status="accepted", result=f"استلمه المحرك في {run_id}"))
    if handled:
        L.push(requests=handled)
    if control.get("paused") and not any(q["action"] in ("resume", "start") for q in reqs):
        L.event("exec", "stage", "النظام في وضع الإيقاف المؤقت؛ لم يبدأ أي إنتاج")
        L.state(status="paused", stage=None, agent=None, tool=None, task="متوقف مؤقتاً من لوحة التحكم", force=True)
        L.push(requests=[dict(id=h["id"], status="done", result="النظام متوقف مؤقتاً") for h in handled])
        return 0
    act = next((q for q in reqs if q["action"] in ("rerender_scene", "recut", "remix", "retry_errors") and q.get("project")), None)
    reset = ()
    if act and spec_by_slug(act["project"])[1]:
        spec_path, spec = spec_by_slug(act["project"])
        reset = RESET[act["action"]]
        L.event("exec", "cmd", f"تنفيذ طلب «{act['action']}» على «{spec['title_ar']}»",
                detail=(f"المشهد {act.get('scene')} — " if act.get("scene") else "") + "المحرك على GitHub لا يحتفظ بملفات وسيطة، فيعيد المراحل اللازمة كاملة")
    else:
        spec_path, spec = next_spec(done_slugs)
    if not spec:
        L.event("writer", "error", "لا توجد سيناريوهات جاهزة في specs/؛ أُضيفت مهمة ذكاء اصطناعي لكتابة دفعة جديدة")
        L.push(ai_tasks=[dict(id=f"specs-{run_id}", kind="write_specs", created_at=now(), status="pending")])
        L.state(status="idle", task="بانتظار سيناريوهات جديدة", force=True)
        return 0
    try:
        L.event("research", "search", "قراءة إحصائيات القناة", tool="YouTube Data API")
        import youtube as YT
        if YT.configured():
            stats = YT.channel_stats()
            L.push(catalog=dict(channel=stats))
            L.event("analyst", "file", f"القناة: {stats['views']} مشاهدة · {stats['subscribers']} مشترك · {stats['public_videos']} فيديو")
        else:
            L.event("research", "stage", "لا توجد صلاحية يوتيوب بعد؛ تُستخدم آخر إحصائيات محفوظة")
        L.push(catalog=dict(targets=dict(
            projects=[dict(id=x["slug"], label=x["title_ar"]) for x in (json.load(open(p, encoding="utf-8")) for p in sorted(glob.glob(os.path.join(HERE, "specs", "*.json"))))],
            scenes=[dict(id=f"{spec['slug']}#{i}", label=f"{i + 1}. {b['type']} ({spec['title_ar']})") for i, b in enumerate(spec["beats"])])))
        result = produce(L, spec_path, spec, control, reset)
        vid = publish(L, spec["slug"], control) if result == "ready" else None
        final = dict(status="done" if result in ("ready",) else "failed" if result == "qc_failed" else result,
                     stage=None, agent=None, tool=None, progress=None,
                     task=f"«{spec['title_ar']}»: " + ({"ready": "جاهز" + (f" ومنشور youtu.be/{vid}" if vid else " ومحفوظ"),
                                                        "qc_failed": "لم يجتز فحص الجودة", "paused": "متوقف مؤقتاً"}[result]))
        L.push(done_slugs=[spec["slug"]] if result == "ready" else [],
               videos=[dict(title=spec["title_ar"], kind="طويل", state="published" if vid else "ready", date=now()[:10],
                            youtube_id=vid, note="" if vid else "بانتظار صلاحية النشر أو موقوف")] if result == "ready" else [],
               requests=[dict(id=h["id"], status="done", result=final["task"]) for h in handled])
        if result == "ready":
            final["last_success_day"] = baghdad_today()
        L.state(**final, force=True)
        return 0 if result in ("ready", "paused") else 1
    except Exception as e:
        L.event("dev", "error", f"خطأ: {e}", detail=traceback.format_exc()[-600:])
        L.state(status="failed", task=f"فشل: {e}", progress=None, retries_today=int((pulled.get("run") or {}).get("retries_today", 0)) + 1, force=True)
        L.push(requests=[dict(id=h["id"], status="rejected", result=str(e)[:200]) for h in handled])
        return 1


if __name__ == "__main__":
    sys.exit(check() if "--check" in sys.argv else main())
