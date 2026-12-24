"""Offline routing checks for single public shares."""
from contextlib import nullcontext
from io import BytesIO
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import httpx

import public_shares as shares
from resources import Problem


BILI = "https://www.bilibili.com/video/BV1234567890/"
SHORT = "https://b23.tv/demo123"
KS = "https://www.kuaishou.com/short-video/3x1234567891234"
MOBILE = "https://v.m.chenzhongtech.com/fw/photo/3x1234567891234"
DOUYIN = "https://www.douyin.com/note/12345678901234567"
XHS = "https://www.xiaohongshu.com/explore/" + "a" * 24
MINI = "pages/video/view?src=https://media.example/lesson.mp4"
IMAGE = "https://img.a.kwimgs.com/ufile/atlas/demo.jpg"
STAGE = Path("offline-test")


def redirect(location):
    return nullcontext(httpx.Response(302, headers={"Location": location}))


class PublicSharesTests(unittest.TestCase):
    def setUp(self):
        for name in ("socket.getaddrinfo", "socket.socket.connect"):
            guard = patch(name, side_effect=AssertionError("Unexpected network access"))
            guard.start()
            self.addCleanup(guard.stop)
        self.emit = Mock()

    def test_sites(self):
        for url, site in [
            (BILI, "bili"), (SHORT, "bili"), ("https://m.bilibili.com/video/av12?p=2", "bili"),
            (KS, "ks"), (MOBILE, "ks"), ("https://v.kuaishou.com/demo123/", "ks"),
            (DOUYIN, "douyin"), ("https://v.douyin.com/demo123/", "douyin"),
            (XHS, "xhs"), ("https://xhslink.com/a/demo123", "xhs"),
            (MINI, "mini"), ("#小程序://示例/测试", "mini"),
        ]:
            with self.subTest(url=url):
                self.assertEqual(shares.site(url), site)

    def test_unrelated_pages_and_impostors(self):
        for url in (BILI.replace(".com", ".com.example"), SHORT.replace("tv", "tv.example"),
                    KS.replace(".com", ".com:443"), KS.replace("https:", "http:"),
                    "https://www.kuaishou.com/profile/demo123456",
                    "https://www.bilibili.com/video/BV123", "https://b23.tv/x",
                    "https://www.bilibili.com/bangumi/play/ep123", "https://media.example/file.mp4"):
            with self.subTest(url=url):
                self.assertEqual(shares.site(url), "")

    def test_bili_normalizes_episode(self):
        for src, expected in [(BILI + "?p=1&x=2#top", BILI),
                              ("https://m.bilibili.com/video/av12?x=a&p=12",
                               "https://www.bilibili.com/video/av12/?p=12")]:
            self.assertEqual(shares.parse("bili", src, self.emit), (expected, []))

    def test_bili_rejects_ambiguous_episode(self):
        for value in ("", "0", "-1", "01", "3.4", "10000", "1&p=2"):
            with self.subTest(value=value), self.assertRaisesRegex(Problem, "分集"):
                shares.bili_url(BILI + "?p=" + value)

    def test_bili_relative_redirect_then_video(self):
        with patch.object(httpx, "stream", side_effect=[
            redirect("/second?x=1"), redirect(BILI + "?p=3&from=demo#top")
        ]) as stream:
            self.assertEqual(shares.bili_url(SHORT + "?x=2"), BILI + "?p=3")
        self.assertEqual([c.args[1] for c in stream.call_args_list], [SHORT, "https://b23.tv/second"])
        for call in stream.call_args_list:
            self.assertFalse(call.kwargs["follow_redirects"])

    def test_bili_no_offsite_or_unbounded_redirects(self):
        for dest in ("https://outside.example/video/av12/", "//127.0.0.1/test",
                     "http://b23.tv/next", "https://www.bilibili.com/login"):
            with self.subTest(dest=dest), patch.object(httpx, "stream", return_value=redirect(dest)) as stream:
                with self.assertRaises(Problem):
                    shares.bili_url(SHORT)
                stream.assert_called_once()
        with patch.object(httpx, "stream", return_value=redirect(SHORT)) as stream:
            with self.assertRaises(Problem):
                shares.bili_url(SHORT)
            self.assertLessEqual(stream.call_count, 4)
        with patch.object(httpx, "stream", return_value=nullcontext(httpx.Response(200))):
            with self.assertRaises(Problem):
                shares.bili_url(SHORT)

    def test_parse_routes_to_expected_provider(self):
        for provider, link, expected, adapter in [
            ("ks", KS + "?from=demo", MOBILE, shares.ks_public),
            ("ks", MOBILE, MOBILE, shares.ks_public),
            ("douyin", DOUYIN, DOUYIN, shares.douyin_public),
            ("xhs", XHS, XHS, shares.xhs_public),
            ("mini", MINI, MINI, shares.mini_public),
        ]:
            items = [{"kind": "video", "url": "https://media.example/demo.mp4"}]
            with self.subTest(link=link), patch.object(adapter, "rows", return_value=items) as rows:
                self.assertEqual(shares.parse(provider, link, self.emit), (expected, items))
                rows.assert_called_once_with(expected)

    def test_album_routes_are_added_to_copies(self):
        for provider, host in (("ks", "img.a.kwimgs.com"), ("ks", "img.a.yximgs.com"),
                               ("douyin", "img.douyinpic.com"), ("xhs", "sns-img.xhscdn.com")):
            with self.subTest(host=host):
                row = {"kind": "image", "url": "https://" + host + "/demo.jpg"}
                self.assertEqual(shares.image_rows(provider, [row]), [dict(row, route="album-image")])
                self.assertNotIn("route", row)

    def test_album_rejects_mixed_or_invalid_items(self):
        valid = dict(kind="image", url=IMAGE)
        self.assertEqual(shares.image_rows("ks", []), [])
        self.assertEqual(shares.image_rows("ks", [valid, {"kind": "video"}]), [])
        for bad in ("https://img.xhscdn.com/demo.jpg", "https://fakekwimgs.com/demo.jpg",
                    "https://img.kwimgs.com.example/demo.jpg", IMAGE.replace("https:", "http:"),
                    IMAGE.replace(".com/", ".com:443/")):
            with self.subTest(url=bad), self.assertRaises(Problem):
                shares.image_rows("ks", [valid, dict(valid, url=bad)])

    def test_album_rechecks_domain_and_network_before_receiving(self):
        with patch.object(shares.web, "_public", return_value=False), patch.object(shares.web, "receive") as receive:
            for source in (DOUYIN, KS):
                with self.assertRaises(Problem):
                    shares.album_file(source, IMAGE, STAGE, self.emit, "demo")
            receive.assert_not_called()

    def test_album_uses_image_signature_and_rejects_other_content(self):
        with patch.object(shares.web, "_public", return_value=True), patch.object(shares.web, "receive") as receive:
            item = Mock(suffix=".tmp")
            item.with_suffix.side_effect = Path("demo.tmp").with_suffix
            item.rename.side_effect = lambda path: path
            receive.return_value = ("file", None, (item, "image"))
            for prefix, ext in [(b"\xff\xd8\xff", ".jpg"), (b"\x89PNG\r\n\x1a\n", ".png"),
                                (b"RIFF1234WEBP", ".webp"), (b"1234ftypavif", ".avif"), (b"GIF89a", ".gif")]:
                with self.subTest(ext=ext):
                    item.open.return_value = BytesIO(prefix)
                    result = shares.album_file(KS, IMAGE, STAGE, self.emit, "demo")
                    self.assertEqual(result, Path("demo" + ext))
            item.open.return_value = BytesIO(b"<html>login</html>")
            with self.assertRaises(Problem):
                shares.album_file(KS, IMAGE, STAGE, self.emit, "demo")
            receive.return_value = ("page", None, None)
            with self.assertRaises(Problem):
                shares.album_file(KS, IMAGE, STAGE, self.emit, "demo")

    def test_xhs_video_rechecks_source_and_type(self):
        item = dict(kind="video", url="https://sns-video.xhscdn.com/demo.mp4", name="demo")
        file = STAGE / "demo.mp4"
        with patch.object(shares.web, "_public", return_value=True) as public, patch.object(shares.web, "receive") as receive:
            for items in ([], [item, item], [dict(item, kind="image")], [dict(item, url=IMAGE)]):
                with self.subTest(items=items), self.assertRaises(Problem):
                    shares.video("xhs", XHS, items, STAGE, self.emit)
            public.return_value = False
            with self.assertRaises(Problem):
                shares.video("xhs", XHS, [item], STAGE, self.emit)
            receive.assert_not_called()
            public.return_value = True
            receive.return_value = ("file", None, (file, "video"))
            self.assertEqual(shares.video("xhs", XHS, [item], STAGE, self.emit), file)
            receive.assert_called_once_with(item["url"], XHS, "demo", STAGE, self.emit, True)
            receive.return_value = ("file", None, (file, "image"))
            with self.assertRaises(Problem):
                shares.video("xhs", XHS, [item], STAGE, self.emit)

    def test_video_dispatch_and_single_item_rule(self):
        media = "https://media.example/demo.mp4"
        items = [{"kind": "video", "url": media}]
        for site, link, adapter, method, expected, kwargs in [
            ("ks", MOBILE, shares.ks_public, "fetch", MOBILE, {"items": items}),
            ("douyin", DOUYIN, shares.douyin_public, "fetch", DOUYIN, {}),
            ("mini", MINI, shares.mini_public, "download", media, {}),
        ]:
            with self.subTest(site=site), patch.object(adapter, method) as fetch:
                self.assertIs(shares.video(site, link, items, STAGE, self.emit), fetch.return_value)
                fetch.assert_called_once_with(expected, STAGE, self.emit, **kwargs)
        for site, data in (("mini", []), ("mini", items * 2), ("bili", items)):
            with self.subTest(site=site), self.assertRaises(Problem):
                shares.video(site, MINI, data, STAGE, self.emit)


if __name__ == "__main__":
    unittest.main()
