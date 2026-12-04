"""Stage runner for one episode: every stage's outputs go to the private store the moment it finishes, and the stage
state (projects/<slug>/state.json + the control room's projects record) is written right after. A fresh runner resumes
from the first unfinished stage, downloading only the inputs that stage needs. Nothing is rendered or uploaded twice:
each stored file is recorded with its sha256 and skipped when unchanged.
"""
import glob
import json
import os
import time

import creative_qc as CQ

# stage -> files it produces: (local name, content type, role, label, kind). {s} = slug
OUTPUTS = {
    "design": [("design_sheet.jpg", "image/jpeg", "sheet", "معاينة التصميم", "image")],
    "animate": [("{s}_picture.mp4", "video/mp4", "original", "الحلقة قبل الصوت", "video")],
    "sound": [("{s}.mp4", "video/mp4", "final", "الحلقة النهائية", "video"),
              ("premix_audio.m4a", "audio/mp4", "before_mix", "الصوت قبل الماستر", "audio"),
              ("master_audio.m4a", "audio/mp4", "after_mix", "الصوت بعد الماستر -14 LUFS", "audio"),
              ("sound_map.json", "application/json", "sound_map", "خريطة المؤثرات: توقيت كل مؤثر ومساره وترخيصه", "file"),
              ("stem_01_Dialogue.m4a", "audio/mp4", "stem", "مسار: الحوار وأصوات زقزوق", "audio"),
              ("stem_02_Vocals.m4a", "audio/mp4", "stem", "مسار: الغناء", "audio"),
              ("stem_03_Music.m4a", "audio/mp4", "stem", "مسار: الموسيقى", "audio"),
              ("stem_04_Foley.m4a", "audio/mp4", "stem", "مسار: الفولي (خطوات وحركة)", "audio"),
              ("stem_05_CartoonSFX.m4a", "audio/mp4", "stem", "مسار: المؤثرات الكرتونية", "audio"),
              ("stem_06_Ambience.m4a", "audio/mp4", "stem", "مسار: أجواء البيئة", "audio"),
              ("stem_07_Transitions.m4a", "audio/mp4", "stem", "مسار: الانتقالات", "audio")],
    "package": [("{s}_thumb.jpg", "image/jpeg", "thumbnail", "الصورة المصغرة", "image"),
                ("{s}.ar.srt", "text/plain", "subtitle", "ترجمة عربية", "file"),
                ("{s}.en.srt", "text/plain", "subtitle", "ترجمة إنكليزية", "file"),
                ("meta.json", "application/json", "meta", "بيانات النشر", "file")],
    "short1": [("{s}_short1.mp4", "video/mp4", "final", "الشورت 1", "video")],
    "short2": [("{s}_short2.mp4", "video/mp4", "final", "الشورت 2", "video")],
    "qc": [("qc.json", "application/json", "qc", "تقرير الجودة التقنية", "file"),
           ("creative_qc.json", "application/json", "qc", "تقرير الجودة الإبداعية", "file"),
           ("creative_sheet.jpg", "image/jpeg", "sheet", "لقطات فحص الحركة", "image")],
}
ORDER = ["script", "design", "animate", "sound", "package", "short1", "short2", "qc", "store"]
SECONDARY = {"subtitle", "meta", "qc", "sheet"}  # failing to store these never fails the episode


class Paused(Exception):
    pass


AUDIO_V = 4  # 4: impact cues snapped to motion peaks; 3: 3: m4a before/after + stems + sound map; 2: 2: -1.6 dBTP master ceiling so the AAC file stays under -1 dBTP


class Runner:
    def __init__(self, W, L, spec, spec_path, control, reset=(), scene=None):
        self.W, self.L, self.spec = W, L, spec
        self.slug = spec["slug"]
        self.wd = os.path.join(W.WORK, self.slug)
        os.makedirs(self.wd, exist_ok=True)
        self.sp = os.path.join(self.wd, "state.json")
        self.prefix = f"projects/{self.slug}/"
        local = json.load(open(self.sp)) if os.path.exists(self.sp) else None
        remote = L.get_json(self.prefix + "state.json") if L.enabled else None
        self.st = self._newer(local, remote) or dict(slug=self.slug, stages={}, stored={}, started_at=W.now())
        self.st.setdefault("stored", {})
        # uploads made outside the engine (owner's verified YouTube connection) are recorded in published.json so no run uploads them again
        try:
            reg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "published.json"), encoding="utf-8"))
            rec = reg.get(self.slug)
            if rec and not self.st.get("youtube_id"):
                self.st["youtube_id"] = rec["youtube_id"]
                self.st["stages"]["publish"] = "done"
        except FileNotFoundError:
            pass
        if not remote and L.enabled and not local:
            self._recover()
        # self-healing: a failed QC that names a stage to redo (e.g. loudness -> sound) is fixed by redoing only that stage and what follows
        heal = tuple(self.st.pop("heal", ()) or ())
        # mastering version: when the sound chain changes, stored audio made with the old chain is redone once (picture is kept)
        if self.st["stages"].get("sound") and self.st.get("audio_v", 1) != AUDIO_V:
            heal = tuple(dict.fromkeys(heal + ("sound", "short1", "short2", "qc")))
        self.st["audio_v"] = AUDIO_V
        for k in tuple(reset) + heal:
            self.st["stages"].pop(k, None)
        if heal:
            L.event("dev", "fix", f"إصلاح ذاتي: إعادة المراحل {', '.join(heal)} فقط بعد فشل الفحص السابق")
        self.st.update(spec=os.path.basename(spec_path), title_ar=spec["title_ar"], title_en=spec["title_en"])
        self.control = control
        self.scene = scene  # index of one beat to re-render and splice in (rerender_scene)

    @staticmethod
    def _newer(a, b):
        if not a or not b:
            return a or b
        return a if a.get("saved_at", "") >= b.get("saved_at", "") else b

    def _recover(self):
        """Files already in the store from an earlier run (state not recorded) are adopted, not re-made."""
        have = {x["pathname"]: x for x in self.L.list(self.prefix)}
        f = lambda n: self.prefix + n.format(s=self.slug)
        adopted = []
        for stage_ in ("animate", "sound", "short1", "short2"):
            main = OUTPUTS[stage_][0]
            if f(main[0]) in have:
                self.st["stages"][stage_] = "done"
                self.st["stored"][main[0].format(s=self.slug)] = dict(size=have[f(main[0])]["size"], recovered=True)
                adopted.append(main[0].format(s=self.slug))
        if adopted:
            self.L.event("exec", "fix", f"استُرجعت ملفات منتجة سابقاً من المخزن دون إعادة إنتاج: {len(adopted)}", detail=", ".join(adopted))
            for name in adopted:  # make them visible in the control room right away
                spec_ = next(o for outs in OUTPUTS.values() for o in outs if o[0].format(s=self.slug) == name)
                self._register(name, spec_, have[self.prefix + name]["size"], None)
            self.save()

    # ---------- persistence ----------
    def done(self, k):
        return self.st["stages"].get(k) == "done"

    def save(self, stage_=None):
        self.st["saved_at"] = self.W.now()
        json.dump(self.st, open(self.sp, "w"), ensure_ascii=False, indent=1)
        if self.L.enabled:
            try:
                self.L.upload(self.sp, self.prefix + "state.json", "application/json")
            except Exception as e:
                self.L.event("dev", "error", "تعذّر حفظ حالة المراحل في المخزن", detail=str(e)[:300])
            self.L.push(projects={self.slug: dict(id=self.slug, title_ar=self.spec["title_ar"], title_en=self.spec["title_en"],
                                                  spec=self.st["spec"], stages=self.st["stages"], started_at=self.st["started_at"],
                                                  qc=self.st.get("qc"), creative=self.st.get("creative_summary"), scenes=self.st.get("scenes"),
                                                  qc_detail=self.st.get("qc_detail"),
                                                  youtube_id=self.st.get("youtube_id"), updated_at=self.W.now())})
            self.L.flush(force=True)  # stage boundary: one database write carries state, events, media and the project record

    def begin(self, key, agent, label, tool):
        pulled = self.L.call("/api/worker/pull") if self.L.enabled else None
        if pulled and (pulled.get("control") or {}).get("paused"):
            self.L.event("exec", "stage", f"إيقاف مؤقت بطلب من لوحة التحكم قبل مرحلة «{label}»؛ حُفظت الحالة")
            raise Paused()
        self.t0 = time.time()
        self.L.state(status="running", agent=self.W.AGENTS[agent], stage=label, tool=tool, stage_key=key,
                     task=f"«{self.spec['title_ar']}» — {label}", progress=None, stage_started_at=self.W.now(), force=True)
        self.L.event(agent, "stage", f"بدء: {label}", tool=tool, stage=key)

    def finish(self, key, msg, detail=None, agent="exec"):
        self.st["stages"][key] = "done"
        self.st.setdefault("durations", {})[key] = round(time.time() - self.t0, 1)
        for o in OUTPUTS.get(key, []):
            self.store(o)
        self.save(key)
        self.L.event(agent, "stage", f"اكتمل: {msg}", detail=(detail or "") + f" · {self.st['durations'][key]:.0f} ث", stage=key)

    def store(self, o):
        name = o[0].format(s=self.slug)
        p = os.path.join(self.wd, name)
        if not os.path.exists(p):
            return
        if getattr(self.W, "BUDGET_LEVEL", "ok") == "reduce" and o[2] in ("stem", "before_mix"):
            self.L.event("dev", "stage", f"تخطي رفع {name} لتوفير المساحة (الموارد عند 85%)")
            return
        digest = self.W.sha256(p)
        prev = self.st["stored"].get(name)
        if prev and prev.get("sha256") == digest:
            return  # same bytes already stored: never upload twice
        size = os.path.getsize(p)
        if self.L.enabled:
            try:
                self.L.upload(p, self.prefix + name, o[1])
            except Exception as e:
                self.L.event("dev", "error", f"تعذّر رفع {name}" + (" (ثانوي — لا يوقف الحلقة)" if o[2] in SECONDARY else ""), detail=str(e)[:300])
                if o[2] in SECONDARY:
                    return
                raise
        self.st["stored"][name] = dict(sha256=digest, size=size, at=self.W.now())
        self._register(name, o, size, digest)
        self.L.event("exec", "file", (f"رُفع إلى المخزن الخاص: {self.prefix + name}" if self.L.enabled else f"محفوظ محلياً: {name}"),
                     detail=f"{size / 1e6:.2f} MB" + (f" · sha256 {digest[:12]}…" if digest else ""))

    def _register(self, name, o, size, digest):
        if not self.L.enabled or o[4] == "file":
            return
        order = ORDER.index(next(k for k, outs in OUTPUTS.items() if o in outs)) if any(o in v for v in OUTPUTS.values()) else 9
        self.L.push(media=[dict(id=f"{self.slug}:{name}", order=int(self.st["started_at"][:10].replace("-", "")) * 100 + order,
                                kind=o[4], role=o[2], label=f"{self.spec['title_ar']} — {o[3]}", pathname=self.prefix + name,
                                project=self.spec["title_ar"], size=size, sha256=digest, created_at=self.W.now())])

    def need(self, name):
        """Make sure an input from an earlier stage is on disk (download it on a fresh runner)."""
        p = os.path.join(self.wd, name)
        if not os.path.exists(p):
            if not self.L.enabled:
                raise RuntimeError(f"missing {name} and no store to fetch it from")
            self.L.download(self.prefix + name, p)
            self.L.event("exec", "download", f"نُزّل من المخزن للاستئناف: {name}", detail=f"{os.path.getsize(p) / 1e6:.2f} MB")
        return p

    # ---------- the stages ----------
    def run(self):
        import engine as E
        import engine_audio as EA
        W, L, spec, slug, wd = self.W, self.L, self.spec, self.slug, self.wd
        try:
            self.begin("script", "writer", "السيناريو", "spec JSON")
            ep = E.Episode(spec, wd)
            L.event("writer", "file", f"سيناريو «{spec['title_ar']}»: {len(ep.beats)} مشهداً، {ep.dur:.1f} ث، {len(ep.captions)} ترجمة",
                    detail=spec.get("lesson_ar"))
            self.st["scenes"] = [dict(i=b["i"], type=b["type"], t0=round(b["t0"], 2), t1=round(b["t1"], 2),
                                      caption=b.get("caption_ar") or "") for b in ep.beats]
            self.finish("script", "السيناريو", f"{ep.dur:.1f} ث", agent="writer")

            if not self.done("design"):
                self.begin("design", "design", "معاينة التصميم", "pycairo")
                CQ.contact_sheet_from_episode(ep, os.path.join(wd, "design_sheet.jpg"))
                self.finish("design", "معاينة التصميم", f"{min(12, len(ep.beats))} لقطة", agent="design")

            pic = os.path.join(wd, f"{slug}_picture.mp4")
            if self.scene is not None and not self.done("animate") and self.st["stored"].get(f"{slug}_picture.mp4"):
                b = ep.beats[self.scene]
                self.begin("animate", "anim", f"إعادة إنتاج المشهد {self.scene + 1} ({b['type']}) فقط", "pycairo → ffmpeg")
                self.need(f"{slug}_picture.mp4")
                seg_ = os.path.join(wd, "scene_new.mp4")
                ep.render(seg_, b["t0"], b["t1"], progress=self._progress(f"رندر المشهد {self.scene + 1}", snapshot=True), label="scene")
                old = os.path.join(wd, "picture_old.mp4")
                os.replace(pic, old)
                W.sh(["ffmpeg", "-y", "-loglevel", "error", "-i", old, "-i", seg_, "-filter_complex",
                      f"[0:v]trim=0:{b['t0']:.4f},setpts=PTS-STARTPTS[a];[1:v]setpts=PTS-STARTPTS[b];"
                      f"[0:v]trim=start={b['t1']:.4f},setpts=PTS-STARTPTS[c];[a][b][c]concat=n=3:v=1:a=0[v]",
                      "-map", "[v]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", pic])
                self.finish("animate", f"المشهد {self.scene + 1} أعيد ودُمج", f"{b['dur']:.1f} ث", agent="anim")
            if not self.done("animate"):
                self.begin("animate", "anim", "التحريك والرندر 1080p", "pycairo → ffmpeg libx264")
                ep.render(pic, progress=self._progress("رندر الحلقة", snapshot=True), label="episode")
                self.finish("animate", "الرندر", f"{int(ep.dur * E.FPS)} إطاراً", agent="anim")

            final = os.path.join(wd, f"{slug}.mp4")
            if not self.done("sound"):
                self.begin("sound", "sound", "المؤثرات والمكساج والماستر", "CC0 library + pedalboard + pyloudnorm")
                self.need(f"{slug}_picture.mp4")
                from sound_library import Library
                L.event("sound", "search", f"بحث في مكتبة المؤثرات: {len(Library().cat)} صوتاً CC0", tool="catalog.json")
                try:  # sound follows picture: snap impact effects onto the real motion peaks of the render
                    import creative_qc as CQ
                    moved, n = CQ.snap_cues_to_motion(ep, pic)
                    L.event("sound", "fix", f"مزامنة المؤثرات مع الحركة الفعلية: نُقل {moved} من {n} مؤثر اصطدام/قفز إلى قمة الحركة الأقرب", tool="OpenCV motion peaks")
                except Exception as e:
                    L.event("sound", "error", "تعذّرت مزامنة المؤثرات مع الحركة (يُكمل بالتوقيت الأصلي)", detail=str(e)[:200])
                r = EA.build(ep, pic, final, os.path.join(wd, "audio"), log=lambda m: L.event("sound", "search", m))
                for sid, n in sorted(r["used"].items(), key=lambda x: -x[1]):
                    m = r["meta"][sid]
                    L.event("sound", "file", f"تركيب {sid} × {n}", detail=f"{m['license']} — {m.get('author')}")
                self.st["sfx_used"] = {sid: dict(count=n, license=r["meta"][sid]["license"], author=r["meta"][sid].get("author"))
                                       for sid, n in r["used"].items()}
                self.st["cues"] = [dict(t=c["t"], sid=c["sid"], track=c["track"], label=c["label"]) for c in r["cues"]]
                # before/after and the separate tracks as AAC audio (small enough for the free store, plays on phones)
                jobs = [(os.path.join(wd, "audio", "premix.wav"), "premix_audio.m4a", "160k"), (os.path.join(wd, "audio", "master.wav"), "master_audio.m4a", "160k")]
                for f in sorted(glob.glob(os.path.join(r["stems"], "*.wav"))):
                    jobs.append((f, "stem_" + os.path.basename(f)[:-4] + ".m4a", "96k"))
                for src, out, br in jobs:
                    W.sh(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-c:a", "aac", "-b:a", br, "-movflags", "+faststart", os.path.join(wd, out)])
                json.dump(dict(duration=ep.dur, cues=self.st["cues"], sfx=self.st["sfx_used"]), open(os.path.join(wd, "sound_map.json"), "w"), ensure_ascii=False)
                i, tp = W.loudness(final)
                self.finish("sound", "الصوت", f"{i:.1f} LUFS / {tp:.1f} dBTP", agent="sound")

            if not self.done("package"):
                self.begin("package", "seo", "الترجمات والصورة المصغرة والبيانات", "Pillow + raqm")
                ep.write_srt(os.path.join(wd, f"{slug}.ar.srt"), os.path.join(wd, f"{slug}.en.srt"))
                ep.thumbnail(os.path.join(wd, f"{slug}_thumb.jpg"))
                meta = dict(title=f"{spec['title_ar']} | {spec['title_en']} | زقزوق Zaqzouq Kids",
                            description=f"{spec['lesson_ar']}\n{spec['lesson_en']}\n\nزقزوق ولولو وتيمو: أغاني ومغامرات تعليمية للأطفال الصغار "
                                        "(1-4 سنوات) بالعربي مع كلمات إنكليزية.\nOriginal animation, music and sound by Zaqzouq Kids. "
                                        "Sound effects: CC0.",
                            tags=spec.get("tags", []), playlist=spec.get("playlist"), made_for_kids=True, language="ar")
                json.dump(meta, open(os.path.join(wd, "meta.json"), "w"), ensure_ascii=False, indent=1)
                self.finish("package", "الترجمات والصورة المصغرة", agent="seo")

            master_wav = os.path.join(wd, "audio", "master.wav")
            for k, sp in enumerate(spec.get("shorts", [])[:2], 1):
                key = f"short{k}"
                if self.done(key):
                    continue
                self.begin(key, "edit", f"الشورت {k}: {sp['hook_ar']}", "ffmpeg 1080x1920")
                if not os.path.exists(master_wav):  # fresh runner: take the finished mix from the stored episode
                    self.need(f"{slug}.mp4")
                    os.makedirs(os.path.dirname(master_wav), exist_ok=True)
                    W.sh(["ffmpeg", "-y", "-loglevel", "error", "-i", final, "-vn", "-ac", "2", "-ar", "48000", master_wav])
                b0, b1 = ep.beats[sp["beats"][0]], ep.beats[sp["beats"][1]]
                t0, t1 = b0["t0"], b1["t1"]
                spic = os.path.join(wd, f"{slug}_short{k}_picture.mp4")
                ep.render(spic, t0, t1, (1080, 1920), True, progress=self._progress(f"رندر الشورت {k}"), label=f"short{k}")
                wav = EA.cut_short_audio(master_wav, t0, t1, os.path.join(wd, f"short{k}.wav"))
                W.sh(["ffmpeg", "-y", "-loglevel", "error", "-i", spic, "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                      "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-shortest", "-movflags", "+faststart", os.path.join(wd, f"{slug}_short{k}.mp4")])
                self.finish(key, f"الشورت {k}", f"{t1 - t0:.1f} ث", agent="edit")

            if not self.done("qc"):
                self.begin("qc", "qc", "فحص الجودة التقنية والإبداعية", "ffprobe + ebur128 + OpenCV")
                results, ok_all = {}, True
                names = [(f"{slug}.mp4", "episode")] + [(f"{slug}_short{k}.mp4", "short") for k in range(1, min(2, len(spec.get("shorts", []))) + 1)]
                for name, kind in names:
                    p = self.need(name)
                    ok, res = W.qc(p, kind)
                    results[name] = dict(ok=ok, **res)
                    ok_all &= ok
                    L.event("qc", "qc" if ok else "error", f"{name}: {'ناجح' if ok else 'فشل'}",
                            detail=f"{res['duration_s']} ث · {res['resolution']} · {res['lufs']} LUFS / {res['true_peak_dbtp']} dBTP · "
                                   f"سواد {res['black_segments']} · تجمد {res['frozen_segments']}")
                json.dump(results, open(os.path.join(wd, "qc.json"), "w"), ensure_ascii=False, indent=1)
                cr = CQ.review(ep, spec, self.need(f"{slug}.mp4"), self.st.get("cues") or [], wd)
                for c in cr["checks"]:
                    L.event("qc", "qc" if c["ok"] else ("error" if c["gate"] else "stage"),
                            f"إبداعي: {c['name']} — {'ناجح' if c['ok'] else ('فشل' if c['gate'] else 'ملاحظة')}", detail=c["detail"])
                self.st["qc"] = {k: v["ok"] for k, v in results.items()}
                self.st["creative_summary"] = dict(ok=cr["ok"], score=cr["score"], notes=cr["notes"], at=W.now(),
                                                   checks=[dict(name=c["name"], ok=c["ok"], gate=c["gate"], detail=c["detail"]) for c in cr["checks"]])
                self.st["qc_detail"] = {k: {x: v.get(x) for x in ("ok", "duration", "lufs", "true_peak_dbtp", "black_segments", "frozen_segments")}
                                        for k, v in results.items()}
                if not (ok_all and cr["ok"]):
                    self.st["stages"]["qc"] = "failed"
                    sync_failed = any(c["gate"] and not c["ok"] and "تزامن" in c["name"] for c in cr["checks"])
                    if sync_failed or any(not r.get("loudness_ok", True) for r in results.values()):
                        self.st["heal"] = ["sound", "short1", "short2", "qc"]
                    for o in OUTPUTS["qc"]:
                        self.store(o)
                    self.save()
                    L.event("qc", "error", "لم تجتز الحلقة الفحص؛ لن تُنشر. المشكلة مسجلة لمهمة التحسين القادمة")
                    L.push(notify=[dict(level="bad", title=f"«{spec['title_ar']}» لم تجتز الفحص",
                                        body="; ".join(cr["notes"][:3]) or "فشل فحص تقني (الصوت أو الصورة)", slug=slug)])
                    L.push(ai_tasks=[dict(id=f"fix-{slug}-{W.now()}", kind="fix_episode", slug=slug, created_at=W.now(),
                                          status="pending", notes=cr["notes"])])
                    return "qc_failed"
                L.push(ai_tasks=[dict(id=f"review-{slug}", kind="creative_review", slug=slug, created_at=W.now(), status="pending",
                                      sheet=self.prefix + "creative_sheet.jpg", metrics=cr["score"])])
                self.finish("qc", "الفحص التقني والإبداعي", f"إبداعي {cr['score']}", agent="qc")
            self.st["stages"]["store"] = "done"
            self.save()
            return "ready"
        except Paused:
            self.save()
            return "paused"

    def publish(self):
        """YouTube upload once per episode: the video id is recorded and a second run never uploads again."""
        import youtube as YT
        W, L, slug = self.W, self.L, self.slug
        if self.st.get("youtube_id"):
            L.event("pub", "stage", f"منشور سابقاً: youtu.be/{self.st['youtube_id']} — لا رفع مكرر")
            return self.st["youtube_id"]
        if self.control.get("publish_hold"):
            L.event("pub", "stage", "النشر موقوف من لوحة التحكم؛ الحلقة جاهزة ومحفوظة")
            return None
        if not YT.configured():
            L.event("pub", "stage", "لا توجد صلاحية يوتيوب (OAuth) بعد؛ الحلقة جاهزة ومحفوظة بانتظار المصادقة")
            return None
        ok, why = YT.verify_channel()  # never upload unless the token provably belongs to the Zaqzouq channel
        if not ok:
            L.event("pub", "error", "لم يُرفع شيء: تعذّر التحقق من أن الحساب هو قناة زقزوق", detail=why)
            L.push(notify=[dict(level="warn", title="النشر متوقف: قناة يوتيوب غير مؤكدة", body=why[:300], slug=slug)])
            return None
        L.event("pub", "stage", "قناة يوتيوب مؤكدة: " + why)
        files = [self.need(n) for n in (f"{slug}.mp4", f"{slug}_thumb.jpg", "meta.json")]
        srts = []
        for n in (f"{slug}.ar.srt", f"{slug}.en.srt"):
            try:
                srts.append(self.need(n))
            except Exception as e:
                L.event("pub", "stage", f"ترجمة غير متاحة ({n}) — يُنشر بدونها", detail=str(e)[:200])
        self.begin("publish", "pub", "النشر على يوتيوب", "YouTube Data API v3")
        meta = json.load(open(files[2], encoding="utf-8"))
        vid = YT.upload(files[0], meta, files[1], srts, log=lambda m: L.event("pub", "cmd", m))
        self.st["youtube_id"] = vid
        self.st["stages"]["publish"] = "done"
        self.save()
        L.event("pub", "fix", f"نُشر: https://youtu.be/{vid}")
        return vid

    def _progress(self, label, snapshot=False):
        W, L = self.W, self.L
        t_start = time.time()

        def prog(d, n, lbl, frame):
            el = time.time() - t_start
            eta = el / d * (n - d) if d else None
            L.state(progress=dict(done=d, total=n, unit="إطار", label=label, at=W.now(), fps=round(d / el, 1) if el else None,
                                  eta_s=round(eta) if eta is not None else None))
            if snapshot and frame and L.enabled:
                try:
                    L.upload(frame, "live/latest.jpg", "image/jpeg")
                    L.state(snapshot_pathname="live/latest.jpg", snapshot_at=W.now(), snapshot_label=f"إطار {d} من {n}")
                except Exception as e:
                    print("snapshot upload failed:", e)
        return prog
