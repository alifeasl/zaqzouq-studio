"""YouTube link check, run on GitHub Actions with the YT_* secrets. Prints facts only — never a token or a secret.
  python studio/yt_check.py                 -> refresh the token, show which channel it controls and the granted scopes
  python studio/yt_check.py --upload-test   -> also upload the 2-second self-test clip as PRIVATE (made for kids) and
                                               read it back from the API to verify privacy, kids flag and processing
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import youtube as YT  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


class ApiError(Exception):
    pass


def get(url, tok):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:  # Google error bodies carry the reason, never a credential
        try:
            err = json.loads(e.read()).get("error", {})
            reasons = ", ".join(x.get("reason", "") for x in err.get("errors", [])) or err.get("status", "")
            raise ApiError(f"{e.code} {reasons}: {err.get('message', '')[:300]}")
        except ValueError:
            raise ApiError(f"{e.code}")


def summary(lines):
    print("\n".join(lines))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write("### YouTube link check\n" + "\n".join("- " + x for x in lines) + "\n")


def main():
    out = []
    missing = [k for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN") if not os.environ.get(k)]
    if missing:
        summary([f"FAIL: GitHub secrets missing: {', '.join(missing)}"])
        return 1
    try:
        tok = YT._token()
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:300]
        summary([f"FAIL: token refresh refused ({e.code}): {body}",
                 "invalid_grant = the refresh token was revoked/expired or belongs to another OAuth client; "
                 "invalid_client = client id/secret do not match"])
        return 1
    out.append("OK: OAuth refresh token works (a fresh access token was issued)")
    info = get("https://oauth2.googleapis.com/tokeninfo?access_token=" + urllib.parse.quote(tok), tok)
    scopes = info.get("scope", "").split()
    out.append("scopes: " + (", ".join(s.rsplit("/", 1)[-1] for s in scopes) or "(none)"))
    print("\n".join(out), flush=True)
    ch = get("https://www.googleapis.com/youtube/v3/channels?part=snippet,statistics,status&mine=true", tok)
    items = ch.get("items", [])
    if not items:
        summary(out + ["FAIL: the token controls no YouTube channel (signed in with the wrong Google account?)"])
        return 1
    c = items[0]
    out.append(f"channel: {c['snippet']['title']} ({c['id']}) — subscribers {c['statistics'].get('subscriberCount')}, "
               f"videos {c['statistics'].get('videoCount')}, made-for-kids default {c.get('status', {}).get('madeForKids')}")
    if c["id"] != YT.CH:
        summary(out + [f"FAIL: expected the Zaqzouq channel {YT.CH}; this token belongs to another channel — nothing uploaded"])
        return 1
    out.append("OK: token belongs to the Zaqzouq channel")
    if "--upload-test" in sys.argv:
        if not any(s.endswith("youtube.upload") or s.endswith("/youtube") or s.endswith("youtube.force-ssl") for s in scopes):
            summary(out + ["FAIL: no upload scope granted"])
            return 1
        os.environ["YT_PRIVACY"] = "private"  # this test never publishes
        clip = os.path.join(HERE, "..", "web", "selftest", "test.mp4")
        meta = dict(title="زقزوق — اختبار رفع تلقائي خاص (private test)",
                    description="فيديو اختبار خاص من نظام استوديو زقزوق للتحقق من الرفع الآلي. غير منشور.",
                    tags=["test"])
        vid = YT.upload(clip, meta, log=lambda m: out.append("upload: " + m))
        for _ in range(10):
            v = get(f"https://www.googleapis.com/youtube/v3/videos?part=status,processingDetails&id={vid}", tok)["items"][0]
            if v.get("processingDetails", {}).get("processingStatus") in ("succeeded", "failed", "terminated"):
                break
            time.sleep(15)
        st = v["status"]
        out.append(f"read back: id {vid}, privacy {st.get('privacyStatus')}, upload {st.get('uploadStatus')}, "
                   f"made for kids {st.get('madeForKids')}, processing {v.get('processingDetails', {}).get('processingStatus')}")
        ok = st.get("privacyStatus") == "private"
        out.append("OK: private upload verified" if ok else "FAIL: video is not private")
        summary(out)
        return 0 if ok else 1
    summary(out)
    return 0


def run():
    try:
        return main()
    except ApiError as e:
        hint = ""
        m = str(e)
        if "accessNotConfigured" in m or "SERVICE_DISABLED" in m or "has not been used" in m:
            hint = " -> enable 'YouTube Data API v3' in the same Google Cloud project as the OAuth client"
        elif "insufficientPermissions" in m or "ACCESS_TOKEN_SCOPE_INSUFFICIENT" in m:
            hint = " -> the refresh token lacks YouTube scopes; create it again with youtube.upload + youtube.force-ssl"
        elif "quotaExceeded" in m:
            hint = " -> daily API quota used up; retry tomorrow"
        summary([f"FAIL: YouTube API refused: {m}{hint}"])
        return 1


if __name__ == "__main__":
    sys.exit(run())
