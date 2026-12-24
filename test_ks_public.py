"""Offline public Kuaishou share routing and verification."""
import contextlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
import ks_public as ks
from resources import Problem, filename


IDENT = "3x1234567891234"
SHORT = "https://v.kuaishou.com/xyz123"
FULL = "https://v.m.chenzhongtech.com/fw/photo/" + IDENT
VIDEO = "https://tymov2.a.kwimgs.com/upic/2026/01/01/13/abc_123.mp4?test=ok"


def data(**overrides):
    photo = dict(photoStatus=0, photoType="VIDEO", share_info="photoId=" + IDENT, caption="讲解 #测试",
                 mainMvUrls=[dict(url=VIDEO)], coverUrls=[dict(url="https://example.org/cover.jpg")])
    photo.update(overrides)
    return dict(result=1, photo=photo)


def page(*entries):
    state = {str(i): v for i, v in enumerate(entries)}
    return "<script>window.INIT_STATE = " + json.dumps(state) + "</script>"


class KuaishouTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(ks, "_public", return_value=True))
        self.stage = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_share_urls_only(self):
        for url in (SHORT, FULL, FULL + "?from=share", SHORT + "/",
                    FULL.replace("v.m.", "kphm5nf3.m.")):
            self.assertTrue(ks.match(url), url)
        for url in (None, "", "http://v.kuaishou.com/start", "https://user@v.kuaishou.com/code",
                    "https://v.kuaishou.com.invalid/code", SHORT + "/user", SHORT + "%00",
                    FULL.replace("photo", "profile"), FULL.replace("v.m.", "test."),
                    FULL.replace(".com/", ".com:80/"), FULL + "/../file", SHORT + "\n"):
            self.assertFalse(ks.match(url), url)

    def test_selects_target_video_only(self):
        other = data(share_info="photoId=OTHER", mainMvUrls=[{"url": VIDEO + "2"}])
        rows = ks._parse(page(other, data()), IDENT)
        self.assertEqual([r["url"] for r in rows], [VIDEO])
        self.assertEqual(rows[0]["kind"], "video")
        self.assertTrue(rows[0]["name"].endswith(f"[{IDENT}].mp4"))

    def test_reject_inaccessible_or_wrong_work(self):
        bad = [data(share_info="photoId=OTHER"), data(share_info=f"photoId={IDENT}&photoId=OTHER"),
               data(photoStatus=1), data(disableDownload=True), data(canDownload=False),
               data(allowDownload=0), data(isPrivate=True), data(paid=1), data(mainMvUrls=[])]
        for item in bad:
            with self.assertRaises(Problem):
                ks._parse(page(item), IDENT)

    def test_no_nonvideo_or_unknown_url(self):
        bad = [VIDEO.replace(".mp4", ".jpg"), VIDEO.replace("https", "http"),
               VIDEO.replace(".com/", ".com.other/"), VIDEO.replace("upic", "uhead"),
               VIDEO.replace("upic/", "upic/../"), VIDEO.replace("tymov2", "name@tymov2"),
               "https://localhost/file.mp4", "file:///tmp/mp4", "https://[invalid", {}, None]
        for url in bad:
            with self.assertRaises(Problem):
                ks._parse(page(data(mainMvUrls=[{"url": url}])), IDENT)

    def test_gallery_uses_only_gallery_photos_and_removes_duplicates(self):
        item = data(photoType="HORIZONTAL_ATLAS")
        item["atlas"] = {"cdn":["p2.a.yximgs.com"], "size":[{"w": 884, "h":1920}],
                         "list":["/ufile/atlas/A.jpg", "/ufile/atlas/A.jpg", "/ufile/atlas/B.png",
                                 "https://example.org/other.jpg", "/uhead/portrait.jpg",
                                 "/ufile/atlas/../../bad.jpg", "/ufile/atlas/audio.mp3"],
                         "music":"/ufile/atlas/audio.mp3"}
        rows = ks._parse(page(item), IDENT)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(x["kind"] == "image" and x["url"].startswith("https://p2.a.yximgs.com/ufile/atlas/") for x in rows))
        self.assertEqual(rows[0]["height"], 1920)
        self.assertEqual(filename(rows[0]["url"], suggested=rows[0]["name"], mime="image/jpeg"), rows[0]["name"])
        with self.assertRaises(Problem):
            ks.fetch(SHORT, self.stage, lambda _: None, items=rows)
        item["atlas"]["cdn"] = ["p2.a.yximgs.com.evil.org"]
        with self.assertRaises(Problem):
            ks._parse(page(item), IDENT)

    def test_share_redirect_is_confined_to_public_pages(self):
        seen = []
        def fake(request):
            seen.append(str(request.url))
            return httpx.Response(302, headers={"location": "https://example.org/bad"})
        with patch.object(ks.httpx, "Client", return_value=httpx.Client(transport=httpx.MockTransport(fake))):
            with self.assertRaises(Problem):
                ks.rows(SHORT)
        self.assertEqual(seen,[SHORT])

    def test_matching_share_redirect(self):
        def fake(request):
            if str(request.url) == SHORT:
                return httpx.Response(302,headers={"location": FULL})
            return httpx.Response(200,headers={"content-type": "text/html"},text=page(data()))
        with patch.object(ks.httpx, "Client", return_value=httpx.Client(transport=httpx.MockTransport(fake))):
            self.assertEqual(ks.rows(SHORT)[0]["url"], VIDEO)

    def test_bad_or_interactive_html_fails_closed(self):
        for payload in ("登录后查看", "<script>window.INIT_STATE = {broken</script>",
                        page({"photo":{},"result":2}), page({})):
            with patch.object(ks,"_read",return_value=(payload,IDENT)),self.assertRaises(Problem):
                ks.rows(SHORT)

    def test_no_redirect_no_html_no_truncated_video(self):
        items = ks._parse(page(data()), IDENT)
        for code, content, declared in [(302,b"",0),(200,b"web page",8),(200,b"",0),(200,b"0000ftyp",99)]:
            response=httpx.Response(code, headers={"content-type":"video/mp4","content-length":str(declared)},content=content)
            with tempfile.TemporaryDirectory() as temp, patch.object(ks.httpx,"stream",return_value=contextlib.nullcontext(response)),self.assertRaises(Problem):
                ks.fetch(SHORT, Path(temp), lambda _:None, items=items)
