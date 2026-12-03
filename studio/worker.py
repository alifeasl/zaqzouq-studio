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
import random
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
        self.pending, self.all_events = {}, []
        import atexit
        atexit.register(self.close)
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

    def call(self, path, body=None, timeout=60, retries=3):
        if not self.enabled:
            return None
        # circuit breaker: after 5 failures in a row, stop calling for 2 minutes (no hammering a sick service)
        if getattr(self, "cb_open_until", 0) > time.time():
            return None
        req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": "Bearer " + self.auth(), "Content-Type": "application/json"},
                                     method="POST" if body is not None else "GET")
        err = None
        for attempt in range(retries):
            try:
                with urllib.request.urlopen(req, timeout=timeout if retries > 1 else min(timeout, 20)) as r:
                    self.cb_fails = 0
                    return json.loads(r.read() or b"{}")
            except Exception as e:  # network hiccup: retry, never crash production over the dashboard
                err = e
                if attempt < retries - 1:
                    time.sleep(min(30, 2 ** (attempt + 1)) + random.random())  # exponential backoff with jitter
        print("control-room call failed:", path, err, file=sys.stderr)
        self.cb_fails = getattr(self, "cb_fails", 0) + 1
        if self.cb_fails >= 5:
            self.cb_open_until, self.cb_fails = time.time() + 120, 0
            print("control-room circuit open for 120 s", file=sys.stderr)
        return None

    def event(self, agent, kind, msg, tool=None, detail=None, stage=None):
        e = dict(at=now(), agent=AGENTS.get(agent, agent), kind=kind, msg=msg, tool=tool, detail=detail, stage=stage, run_id=self.run_id)
        e = {k: v for k, v in e.items() if v is not None}
        self.buf.append(e)
        self.all_events.append(e)
        self.logf.write(json.dumps(e, ensure_ascii=False) + "\n")
        self.logf.flush()
        print(f"[{e['agent']}] {kind}: {msg}" + (f" ({detail})" if detail else ""), flush=True)
        self.flush()

    def state(self, **kw):
        self.run.update(kw)
        self.run.update(run_id=self.run_id, heartbeat_at=now())
        self.flush(force=kw.get("force", False))

    # One database write per flush (free-tier budget): state, events and any queued records travel together,
    # at most every 20 s while working, immediately when forced (stage ends, run end).
    FLUSH_EVERY = 20

    def flush(self, force=False):
        if not self.enabled or (not force and time.time() - self.last < self.FLUSH_EVERY):
            return
        self.last = time.time()
        body = dict(self.pending, run=self.run, events=self.buf)
        # a failing control room must never slow production: periodic flushes try once, forced ones retry
        if self.call("/api/worker/push", body, retries=3 if force else 1) is not None:
            self.buf, self.pending = [], {}
            self.fails = 0
        else:
            self.fails = getattr(self, "fails", 0) + 1
            if len(self.buf) > 2000:
                self.buf = self.buf[-2000:]

    def push(self, now=False, **kw):
        """Queue records for the next flush (lists append, dicts merge)."""
        for k, v in kw.items():
            if v is None or v == [] or v == {}:
                continue
            if isinstance(v, list):
                self.pending.setdefault(k, []).extend(v)
            elif isinstance(v, dict):
                cur = self.pending.setdefault(k, {})
                for kk, vv in v.items():
                    cur[kk] = {**cur.get(kk, {}), **vv} if isinstance(vv, dict) and isinstance(cur.get(kk), dict) else vv
            else:
                self.pending[k] = v
        if now:
            self.flush(force=True)

    def close(self):
        """End of run: last state + everything queued, and the run's full event log archived once."""
        if not self.enabled or getattr(self, "_closed", False):
            return
        self._closed = True
        self.pending["archive"] = self.all_events
        self.flush(force=True)

    def list(self, prefix):
        r = self.call("/api/worker/list", dict(prefix=prefix)) or {}
        return r.get("items", [])

    def signed(self, pathname):
        r = self.call("/api/worker/geturl", dict(pathname=pathname)) or {}
        return r.get("url")

    def download(self, pathname, dest):
        u = self.signed(pathname)
        if not u:
            raise RuntimeError("not in store: " + pathname)
        with urllib.request.urlopen(u, timeout=600) as r, open(dest, "wb") as f:
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
        return dest

    def get_json(self, pathname):
        try:
            u = self.signed(pathname)
            if not u:
                return None
            with urllib.request.urlopen(u, timeout=60) as r:
                return json.loads(r.read())
        except Exception:
            return None

    def upload(self, path, pathname, content_type):
        """Upload a file to the private store with a presigned PUT from the control room."""
        if not self.enabled:
            return None
        LIMIT = 50 * 1024 * 1024  # free Supabase plan: 50 MB per file
        if os.path.getsize(path) > LIMIT - (1 << 20) and content_type == "video/mp4":
            # shrink to fit (same picture, stronger compression) rather than lose the file
            small = path[:-4] + ".fit.mp4"
            for crf in (24, 27, 30):
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", path, "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
                                "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", small], check=True)
                if os.path.getsize(small) < LIMIT - (1 << 20):
                    break
            self.event("dev", "fix", f"ضُغط {os.path.basename(path)} إلى {os.path.getsize(small) / 1e6:.1f} MB ليناسب حد 50 MB للملف")
            path = small
        if os.path.getsize(path) > LIMIT:
            raise RuntimeError(f"{os.path.basename(path)} is {os.path.getsize(path) / 1e6:.1f} MB, over the 50 MB per-file limit")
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


BUDGET_LEVEL = "ok"
FROM_ANIMATE = ["animate", "sound", "package", "short1", "short2", "qc", "store"]
RESET = dict(rerender_scene=FROM_ANIMATE, reanimate=FROM_ANIMATE, rerender=FROM_ANIMATE,
             recut=["sound", "package", "short1", "short2", "qc", "store"],      # re-edit: new mux/edit on the kept picture
             remix=["sound", "short1", "short2", "qc", "store"], retry_errors=["qc", "store"])
WORK_ACTIONS = ("start", "resume", "new_project", "rerender_scene", "reanimate", "rerender", "recut", "remix", "retry_errors")


def baghdad_today():
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=3)).date().isoformat()


def check():
    """Cheap decision for the scheduler: is there work? Prints run=true|false for GitHub Actions."""
    L = Link("check")
    L._closed = True  # a check only reads: no state write, no log archive
    p = L.call("/api/worker/pull")
    if p is None:  # control room / store unreachable: producing now would only lose the work, so wait for the next check
        print("run=false\nreason=control-room-unreachable")
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a") as f:
                f.write("run=false\nreason=control-room-unreachable\n")
        return 0
    run = p.get("run") or {}
    reqs = [q for q in p.get("requests", []) if q["action"] in WORK_ACTIONS]
    bud = p.get("budget") or {}
    if bud.get("level") == "stop":  # 90% of a free-plan limit: no work that would consume more
        print(f"run=false\nreason=budget-stop {bud.get('ratios')}")
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a") as f:
                f.write("run=false\nreason=budget-stop\n")
        return 0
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


def learn_from_youtube(L, YT):
    """Programmatic learning, no AI: per-episode views next to the beat types the episode used, so the
    next specs (written weekly by the AI creative task) and the spec order can lean on what works."""
    projects = (L.call("/api/worker/pull") or {}).get("projects") or {}
    ids = {p.get("youtube_id"): slug for slug, p in projects.items() if p.get("youtube_id")}
    stats = YT.video_stats(list(ids))
    rows, by_type = [], {}
    for s_ in stats:
        slug = ids.get(s_["id"])
        _, spec = spec_by_slug(slug) if slug else (None, None)
        types = sorted({b["type"] for b in (spec or {}).get("beats", [])})
        rows.append(dict(s_, slug=slug, beat_types=types))
        for t in types:
            by_type.setdefault(t, []).append(s_["views"])
    learn = dict(as_of=now(), source="YouTube Data API videos.list", episodes=rows,
                 beat_type_avg_views={t: round(sum(v) / len(v)) for t, v in by_type.items()})
    L.push(catalog=dict(performance=learn))
    if rows:
        best = max(rows, key=lambda r: r["views"])
        L.event("analyst", "file", f"أفضل حلقة منشورة: «{best['title']}» ({best['views']} مشاهدة)")


def main():
    run_id = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    L = Link(run_id)
    pulled = L.call("/api/worker/pull") if L.enabled else {}
    if pulled is None:
        print("control room unreachable: not producing (work would be lost)", file=sys.stderr)
        return 1
    control = pulled.get("control", {})
    global BUDGET_LEVEL
    BUDGET_LEVEL = (pulled.get("budget") or {}).get("level", "ok")
    if BUDGET_LEVEL == "stop":
        L.event("dev", "error", "الموارد المجانية بلغت 90%: لا إنتاج جديد حتى تنخفض", detail=json.dumps((pulled.get("budget") or {}).get("ratios")))
        L.push(notify=[dict(level="bad", title="الإنتاج متوقف لحماية الحصة المجانية", body="بلغ أحد الموارد 90% من الحد")], now=True)
        return 0
    if BUDGET_LEVEL in ("warn", "reduce"):
        L.event("dev", "stage", f"تنبيه الموارد ({BUDGET_LEVEL}): " + json.dumps((pulled.get("budget") or {}).get("ratios")))
    reqs = pulled.get("requests", [])
    done_slugs = set(pulled.get("done_slugs", []))
    L.state(status="running", agent=AGENTS["exec"], stage="بدء التشغيل", tool="worker.py", task="استلام الطلبات", progress=None,
            started_at=now(), finished_at=None, run_url=(f"{os.environ.get('GITHUB_SERVER_URL')}/{os.environ.get('GITHUB_REPOSITORY')}/actions/runs/{os.environ.get('GITHUB_RUN_ID')}"
                                                         if os.environ.get("GITHUB_RUN_ID") else None), force=True)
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
    act = next((q for q in reqs if q["action"] in RESET and q.get("project")), None)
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
        stats = None
        if YT.configured():
            try:  # analytics are secondary: a refused read never stops production
                stats = YT.channel_stats()
            except Exception as e:
                L.event("analyst", "error", "تعذّرت قراءة إحصائيات يوتيوب (الإنتاج مستمر)", detail=str(e)[:200] + " — التوكن يحتاج صلاحية youtube.force-ssl")
        if stats:
            L.push(catalog=dict(channel=stats))
            L.event("analyst", "file", f"القناة: {stats['views']} مشاهدة · {stats['subscribers']} مشترك · {stats['public_videos']} فيديو")
            # learning loop: how each episode we published is doing, tied to the beat types it used
            try:
                learn_from_youtube(L, YT)
            except Exception as e:
                L.event("analyst", "error", f"تعذّرت قراءة أداء الحلقات: {e}")
        else:
            L.event("research", "stage", "إحصائيات يوتيوب غير متاحة الآن؛ تُستخدم آخر إحصائيات محفوظة")
        L.push(catalog=dict(targets=dict(
            projects=[dict(id=x["slug"], label=x["title_ar"]) for x in (json.load(open(p, encoding="utf-8")) for p in sorted(glob.glob(os.path.join(HERE, "specs", "*.json"))))],
            scenes=[dict(id=f"{spec['slug']}#{i}", label=f"{i + 1}. {b['type']} ({spec['title_ar']})") for i, b in enumerate(spec["beats"])])))
        from pipeline import Runner
        scene = None
        if act and act["action"] == "rerender_scene" and act.get("scene") and "#" in act["scene"]:
            scene = int(act["scene"].split("#")[1])
            reset = ("animate", "sound", "short1", "short2", "qc", "store")
        R = Runner(sys.modules[__name__], L, spec, spec_path, control, reset, scene)
        result = R.run()
        vid = R.publish() if result == "ready" else None
        final = dict(status="done" if result in ("ready",) else "failed" if result == "qc_failed" else result,
                     stage=None, agent=None, tool=None, progress=None,
                     task=f"«{spec['title_ar']}»: " + ({"ready": "جاهز" + (f" ومنشور youtu.be/{vid}" if vid else " ومحفوظ"),
                                                        "qc_failed": "لم يجتز فحص الجودة", "paused": "متوقف مؤقتاً"}[result]))
        L.push(notify=[dict(level="ok" if result == "ready" else "warn", slug=spec["slug"], title=f"«{spec['title_ar']}»: {final['task'].split(': ', 1)[-1]}",
                            body="الحلقة والشورتات في المعرض" if result == "ready" else "")] if result in ("ready", "paused") else [])
        L.push(done_slugs=[spec["slug"]] if result == "ready" else [],
               videos=[dict(title=spec["title_ar"], kind="طويل", state="published" if vid else "ready", date=now()[:10],
                            youtube_id=vid, note="" if vid else "بانتظار صلاحية النشر أو موقوف")] if result == "ready" else [],
               requests=[dict(id=h["id"], status="done", result=final["task"]) for h in handled])
        final["finished_at"] = now()
        if result == "ready":
            final["last_success_day"] = baghdad_today()
        L.state(**final, force=True)
        return 0 if result in ("ready", "paused") else 1
    except Exception as e:
        L.event("dev", "error", f"خطأ: {e}", detail=traceback.format_exc()[-600:])
        L.state(status="failed", task=f"فشل: {e}", progress=None, finished_at=now(), retries_today=int((pulled.get("run") or {}).get("retries_today", 0)) + 1, force=True)
        L.push(requests=[dict(id=h["id"], status="rejected", result=str(e)[:200]) for h in handled],
               notify=[dict(level="bad", title="توقف الإنتاج بخطأ", body=str(e)[:200])])
        return 1


if __name__ == "__main__":
    sys.modules.setdefault("worker", sys.modules[__name__])
    sys.exit(check() if "--check" in sys.argv else main())
