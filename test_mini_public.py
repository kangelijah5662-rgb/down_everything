"""Offline mini program path, wrapper, WXML and file checks."""
from contextlib import nullcontext
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlencode

import httpx

import mini_public as mini
from resources import Problem


WRAPPER = "https://mp.weixin.qq.com/wxopen/demo"
WXML = "https://github.com/example/demo/blob/main/pages/view.wxml"
RAW = "https://raw.githubusercontent.com/example/demo/main/pages/view.wxml"
PATH = "/module/pages/course/watch?"
CLIP = "https://media.example/lesson.mp4?part=2&lang=zh"
STAGE = Path("offline-test")


def response(status=200, body="", **headers):
    return nullcontext(httpx.Response(status, content=body.encode(), headers=headers))


class MiniPublicTests(unittest.TestCase):
    def setUp(self):
        for name in ("socket.getaddrinfo", "socket.socket.connect"):
            guard = patch(name, side_effect=AssertionError("Unexpected network access"))
            guard.start()
            self.addCleanup(guard.stop)
        public = patch.object(mini.web, "_public", side_effect=lambda host: host == "media.example")
        public.start()
        self.addCleanup(public.stop)

    def test_supported_kinds(self):
        for link, expected in [
            (PATH + "scene=1", "path"), ("pages/view?x=1", "path"),
            (WXML, "wxml"), (RAW, "wxml"), (WRAPPER, "wrapper"),
            ("https://mp.weixin.qq.com/a/demo", "wrapper"), ("https://wxaurl.cn/demo", "wrapper"),
            ("https://www.wxmpurl.cn/demo", "wrapper"), ("#小程序://示例/测试", "card"),
            ("weixin://dl/business/demo", "card"), ("weixin://dl/launch", "card"),
            ("https://mp.weixin.qq.com/s/demo", ""), ("https://www.example/pages/item?x=1", ""),
            ("https://wxaurl.cn.example/demo", ""), (WRAPPER.replace(".com/", ".com:443/"), ""),
            (RAW.replace("https:", "http:"), ""), (WXML.replace("github.com", "github.com.example"), ""),
        ]:
            with self.subTest(link=link):
                self.assertEqual(mini.kind(link), expected)

    def test_path_and_wrapper_keep_video_query_and_order(self):
        second = "https://media.example/second.MOV"
        query = urlencode([("poster", "https://media.example/skip.mp4"), ("videoUrlHD", CLIP),
                           ("src", CLIP), ("video_src", second), ("video", "http://media.example/no.mp4")])
        with patch.object(mini, "_page") as page:
            for prefix in (PATH, WRAPPER + "?"):
                rows = mini.rows(prefix + query)
                self.assertEqual([row["url"] for row in rows], [CLIP, second])
                self.assertEqual([row["name"] for row in rows], ["lesson.mp4", "second.MOV"])
                self.assertTrue(all(row["route"] == "mini-file" and row["kind"] == "video" for row in rows))
            page.assert_not_called()

    def test_cards_and_unresolved_paths_never_contact_a_server(self):
        with patch.object(mini, "_page") as page:
            for link in ["#小程序://示例/测试", "weixin://dl/business/demo?src=" + CLIP,
                         "weixin://dl/launch", "pages/play?id=23", "pages/view?video={{videoUrl}}",
                         PATH + "src=/media/item.mp4", CLIP]:
                with self.subTest(link=link), self.assertRaises(Problem) as error:
                    mini.rows(link)
                self.assertEqual(str(error.exception), mini.OPAQUE)
            page.assert_not_called()

    def test_path_limits_count_unique_media_and_query_fields(self):
        def path_with(n):
            return PATH + urlencode([("video", f"https://media.example/{i}.mp4") for i in range(n)])
        self.assertEqual(len(mini.rows(path_with(40))), 40)
        with self.assertRaisesRegex(Problem, "视频过多"):
            mini.rows(path_with(41))
        self.assertEqual(len(mini.rows(PATH + urlencode([("src", CLIP)] * 80))), 1)
        with self.assertRaises(Problem):
            mini.rows(PATH + urlencode([("src", CLIP)] * 81))

    def test_wxml_conversion_strips_query_and_rejects_other_pages(self):
        self.assertEqual(mini.public_url(WXML + "?demo=1#L9"), RAW)
        self.assertEqual(mini.public_url(RAW + "?demo=1"), RAW)
        for link in (WXML.replace("/blob/", "/tree/"), WXML.replace(".wxml", ".js"),
                     RAW.replace("/pages/", "/../"), RAW.replace("/pages/", "/./"),
                     "https://outside.example/file.wxml"):
            with self.subTest(link=link), self.assertRaises(Problem):
                mini.public_url(link)

    def test_public_template_selects_only_static_video_sources(self):
        body = """
            <video src="https://media.example/lesson.mp4?part=2&amp;lang=zh" />
            <video src="{{url}}" poster="https://media.example/skip.mp4" />
            <source src="https://media.example/two.webm" />
            <xr-asset-load type="video-texture" src="https://media.example/three.m4v" />
            <xr-asset-load type="texture" src="https://media.example/skip.mp4" />
            <image src="https://media.example/skip.mp4" />
            <video src="https://127.0.0.1/private.mp4" />
            <video src="https://media.example/cover.jpg" />
            <video src="http://media.example/plain.mp4" />
        """
        with patch.object(httpx, "stream", return_value=response(body=body)) as stream:
            rows = mini.rows(WXML)
            self.assertEqual([r["url"] for r in rows], [CLIP, "https://media.example/two.webm",
                                                       "https://media.example/three.m4v"])
            self.assertEqual(stream.call_args.args, ("GET", RAW))
            self.assertFalse(stream.call_args.kwargs["follow_redirects"])

    def test_template_size_status_and_candidate_limit(self):
        with patch.object(httpx, "stream", return_value=response(403)):
            with self.assertRaisesRegex(Problem, "无法读取"):
                mini.rows(WXML)
        with patch.object(mini.web, "MAX_HTML", 4), patch.object(httpx, "stream", return_value=response(body="12345")):
            with self.assertRaisesRegex(Problem, "页面太大"):
                mini.rows(WXML)
        body = "".join(f'<video src="https://media.example/{i}.mp4" />' for i in range(41))
        with patch.object(httpx, "stream", return_value=response(body=body)):
            items = mini.rows(WXML)
            self.assertEqual(len(items), 40)
            self.assertEqual(items[-1]["url"], "https://media.example/39.mp4")

    def test_wrapper_only_accepts_direct_public_video_redirects(self):
        for loc in ("/relative.mp4", "http://media.example/demo.mp4", "https://media.example/login",
                    "https://127.0.0.1/test.mp4", "https://media.example:8443/demo.mp4", CLIP):
            with self.subTest(loc=loc), patch.object(httpx, "stream", return_value=response(302, location=loc)) as stream:
                if loc == CLIP:
                    self.assertEqual(mini.rows(WRAPPER)[0]["url"], CLIP)
                else:
                    with self.assertRaises(Problem):
                        mini.rows(WRAPPER)
                stream.assert_called_once()
                self.assertFalse(stream.call_args.kwargs["follow_redirects"])

    def test_download_rechecks_target_and_file_kind(self):
        emit = Mock()
        file = STAGE / "lesson.mp4"
        with patch.object(mini.web, "receive") as receive:
            for target in ("http://media.example/demo.mp4", "https://media.example/test.txt",
                           "https://127.0.0.1/demo.mp4", "https://media.example:443/demo.mp4"):
                with self.subTest(target=target), self.assertRaises(Problem):
                    mini.download(target, STAGE, emit)
            receive.assert_not_called()
            receive.return_value = ("file", None, (file, "video"))
            self.assertEqual(mini.download(CLIP, STAGE, emit), file)
            receive.assert_called_once_with(CLIP, "https://mp.weixin.qq.com/", "", STAGE, emit, True)
            for result in (("file", None, (file, "image")), ("page", None, None)):
                receive.return_value = result
                with self.assertRaisesRegex(Problem, "没有返回视频文件"):
                    mini.download(CLIP, STAGE, emit)


if __name__ == "__main__":
    unittest.main()
