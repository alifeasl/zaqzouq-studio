"""Minimal YouTube Data API v3 client (stdlib only). Credentials come from env, never from files:
YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN (OAuth for the channel owner), optional YT_PRIVACY (public|unlisted|private)."""
import json
import os
import urllib.parse
import urllib.request
import uuid

CH = os.environ.get("YT_CHANNEL_ID", "UCv-CEBh4qrO7xo8V6rFFO0A")


def configured():
    return all(os.environ.get(k) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))


def _token():
    body = urllib.parse.urlencode(dict(client_id=os.environ["YT_CLIENT_ID"], client_secret=os.environ["YT_CLIENT_SECRET"],
                                       refresh_token=os.environ["YT_REFRESH_TOKEN"], grant_type="refresh_token")).encode()
    with urllib.request.urlopen("https://oauth2.googleapis.com/token", body, timeout=30) as r:
        return json.loads(r.read())["access_token"]


def _req(method, url, tok, data=None, headers=None):
    h = {"Authorization": "Bearer " + tok, **(headers or {})}
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    with urllib.request.urlopen(req, timeout=600) as r:
        raw = r.read()
        return (json.loads(raw) if raw else {}), r.headers


def channel_stats():
    tok = _token()
    j, _ = _req("GET", f"https://www.googleapis.com/youtube/v3/channels?part=statistics&id={CH}", tok)
    s = j["items"][0]["statistics"]
    import datetime as dt
    return dict(views=int(s["viewCount"]), subscribers=int(s.get("subscriberCount", 0)), public_videos=int(s["videoCount"]),
                as_of=dt.date.today().isoformat(), source="YouTube Data API channels.list")


def video_stats(ids):
    """Views, likes and comments for our own uploads (videos.list, 1 quota unit per call of up to 50 ids)."""
    ids = [i for i in ids if i][:50]
    if not ids:
        return []
    tok = _token()
    j, _ = _req("GET", "https://www.googleapis.com/youtube/v3/videos?part=statistics,contentDetails,snippet&id=" + ",".join(ids), tok)
    out = []
    for it in j.get("items", []):
        st = it.get("statistics", {})
        out.append(dict(id=it["id"], title=it["snippet"]["title"], published_at=it["snippet"]["publishedAt"],
                        duration=it["contentDetails"]["duration"], views=int(st.get("viewCount", 0)),
                        likes=int(st.get("likeCount", 0)), comments=int(st.get("commentCount", 0))))
    return out


def verify_channel():
    """(ok, message): the token must provably control the Zaqzouq channel before anything is uploaded.
    Needs a read scope (youtube.force-ssl or youtube.readonly); an upload-only token cannot prove which channel it is."""
    try:
        tok = _token()
        j, _ = _req("GET", "https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true", tok)
    except Exception as e:
        return False, f"cannot verify the channel ({str(e)[:160]}); the token needs the youtube.force-ssl scope"
    items = j.get("items", [])
    if not items:
        return False, "the token controls no YouTube channel"
    if items[0]["id"] != CH:
        return False, f"the token belongs to another channel ({items[0]['snippet']['title']}), not Zaqzouq"
    return True, f"verified: {items[0]['snippet']['title']} ({CH})"


def upload(video, meta, thumb=None, srts=(), log=print):
    tok = _token()
    body = dict(snippet=dict(title=meta["title"][:100], description=meta["description"][:4900], tags=meta.get("tags", [])[:30],
                             categoryId="27", defaultLanguage="ar", defaultAudioLanguage="ar"),
                status=dict(privacyStatus=os.environ.get("YT_PRIVACY", "public"), selfDeclaredMadeForKids=True, embeddable=True))
    if meta.get("publish_at"):
        body["status"].update(privacyStatus="private", publishAt=meta["publish_at"])
    size = os.path.getsize(video)
    _, hd = _req("POST", "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status", tok,
                 json.dumps(body).encode(), {"Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Length": str(size),
                                             "X-Upload-Content-Type": "video/mp4"})
    loc = hd["Location"]
    log(f"رفع الفيديو ({size / 1e6:.1f} MB)")
    j, _ = _req("PUT", loc, tok, open(video, "rb").read(), {"Content-Type": "video/mp4"})
    vid = j["id"]
    log(f"تم الرفع: {vid} — الحالة {j['status'].get('privacyStatus')} — للأطفال {j['status'].get('selfDeclaredMadeForKids')}")
    if thumb and os.path.exists(thumb):
        try:
            _req("POST", f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={vid}", tok, open(thumb, "rb").read(),
                 {"Content-Type": "image/jpeg"})
            log("وُضعت الصورة المصغرة")
        except Exception as e:  # needs a verified channel; not fatal
            log(f"تعذّر وضع الصورة المصغرة: {e}")
    for srt in srts:
        lang = "ar" if ".ar." in srt else "en"
        try:
            b = "zq" + uuid.uuid4().hex
            meta_part = json.dumps(dict(snippet=dict(videoId=vid, language=lang, name="العربية" if lang == "ar" else "English")))
            data = (f"--{b}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{meta_part}\r\n--{b}\r\n"
                    f"Content-Type: application/octet-stream\r\n\r\n").encode() + open(srt, "rb").read() + f"\r\n--{b}--".encode()
            _req("POST", "https://www.googleapis.com/upload/youtube/v3/captions?uploadType=multipart&part=snippet", tok, data,
                 {"Content-Type": f"multipart/related; boundary={b}"})
            log(f"أضيفت ترجمة {lang}")
        except Exception as e:
            log(f"تعذّرت إضافة ترجمة {lang}: {e}")
    if meta.get("playlist"):
        try:
            _req("POST", "https://www.googleapis.com/youtube/v3/playlistItems?part=snippet", tok,
                 json.dumps(dict(snippet=dict(playlistId=meta["playlist"], resourceId=dict(kind="youtube#video", videoId=vid)))).encode(),
                 {"Content-Type": "application/json"})
            log("أضيف إلى قائمة التشغيل")
        except Exception as e:
            log(f"تعذّرت الإضافة لقائمة التشغيل: {e}")
    return vid
