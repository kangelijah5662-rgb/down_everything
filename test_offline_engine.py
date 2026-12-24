"""Offline export tests. No live network, login or user profile is used."""
import asyncio
from email import policy
from email.parser import BytesParser
from pathlib import Path
import socket
import struct
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import httpx

import offline_engine as off
from resources import Problem


URL = "https://www.example.org/article"
PAGE = """<!doctype html><html><head><meta charset=utf-8><title>示例 / 标题</title>
<link rel=stylesheet href=/news.css></head><body><nav>导航栏</nav>
<main><h1>标题</h1><p>正文 <strong>加粗</strong> <a href="/note">文章</a></p>
<ul><li>第一行</li><li>第二行</li></ul><p hidden>隐藏</p><img alt="图例" src="/image.svg">
<form><button>发送</button></form>
<script>fetch('/tracking');document.body.textContent='BAD';</script>
<video src="/clip.mp4" autoplay></video><iframe src="/frame"></iframe>
<p id=bottom>末尾</p></main><footer>页脚</footer></body></html>""".encode()
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="40"><rect width="24" height="40" fill="red"/></svg>'


class Fixtures(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.requests = []
        self.pages = {
            "/article": (200, {"content-type": "text/html; charset=utf-8", "set-cookie": "x=offline"}, PAGE),
            "/news.css": (200, {"content-type": "text/css"}, b"#bottom {margin-top: 1300px}"),
            "/image.svg": (200, {"content-type": "image/svg+xml"}, SVG),
        }
        self.dns = self.enterContext(patch.object(socket, "getaddrinfo", return_value=[
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]))
        self.enterContext(patch.object(off, "_client", side_effect=lambda: httpx.AsyncClient(
            transport=httpx.MockTransport(self.handle), trust_env=False)))

    def handle(self, request):
        self.requests.append(request)
        status, headers, body = self.pages[request.url.path]
        return httpx.Response(status, headers=headers, content=body)

    def export(self, fmt="md", url=URL):
        return off.export(url, self.folder, fmt, lambda _: None)


class RulesTests(Fixtures):
    def test_reject_bad_inputs_before_loading(self):
        for url in ("file:///etc/hosts", "data:text/html,example", "http://localhost/a",
                    "http://[::1]/", "http://127.0.0.1", "https://169.254.169.254",
                    "http://10.0.0.1", "https://192.168.0.1/", "https://x@y.example/",
                    "http://[::ffff:192.168.1.1]/", "http://foo.local/",
                    "https://www.example.org:1234/article", "http://224.0.0.1"):
            with self.subTest(url=url), self.assertRaises(Problem):
                self.export(url=url)
        with self.assertRaises(Problem):
            self.export("../../bad")
        self.assertFalse(self.requests)

    def test_mixed_public_and_private_dns(self):
        self.dns.return_value.append((socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 0)))
        with self.assertRaises(Problem):
            self.export()
        self.assertFalse(self.requests)

    def test_redirect_cannot_access_lan(self):
        self.pages["/article"] = (302, {"location": "http://192.168.0.2/internal"}, b"")
        with self.assertRaises(Problem):
            self.export()
        self.assertEqual(len(self.requests), 1)

    def test_empty_error_download_and_large_response(self):
        for response in ((403, {}, b"login"),
                         (200, {"content-type":"text/html","content-disposition":"attachment"}, PAGE),
                         (200, {"content-type":"application/zip"}, b"zip"),
                         (200, {"content-type":"text/html"}, b""),
                         (200, {"content-type":"text/html"}, b"X"*(off.web.MAX_HTML+1))):
            self.pages["/article"] = response
            with self.assertRaises(Problem):
                self.export()
        self.assertFalse(list(self.folder.iterdir()))

    def test_invalid_data_never_published(self):
        for fmt in ("pdf", "png", "mhtml"):
            with patch.object(off, "_make", new=AsyncMock(return_value=("test", b"not a document"))):
                with self.assertRaises(Problem):
                    self.export(fmt)
        self.assertFalse(list(self.folder.iterdir()))

    def test_clean_file_name_and_no_overwrite(self):
        with patch.object(off, "_make", new=AsyncMock(return_value=("../../" + "中"*130, b"text"))):
            result = self.export()
            self.assertEqual(result.parent, self.folder)
            self.assertLess(len(result.name.encode()), 201)
            self.assertTrue(result.name.endswith(".md"))
            with self.assertRaises(Problem):
                self.export()
            self.assertEqual(result.read_bytes(), b"text")

    def test_cancel_closes_browser_and_client(self):
        browser, renderer = AsyncMock(), AsyncMock()
        renderer.chromium.launch.return_value = browser
        manager = AsyncMock()
        manager.__aenter__.return_value = renderer
        client = off._client()
        with patch.object(off, "_client", return_value=client), patch.object(off, "async_playwright", return_value=manager), \
                patch.object(off, "_render", side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                self.export()
        browser.close.assert_awaited_once()
        self.assertTrue(client.is_closed)
        self.assertFalse(list(self.folder.iterdir()))


@unittest.skipUnless(Path("/Applications/Google Chrome.app").is_dir(), "Requires installed Chrome")
class BrowserTests(Fixtures):
    def test_real_headless_formats_with_mock_web(self):
        for fmt in ("md", "png", "pdf", "mhtml"):
            self.requests.clear()
            with self.subTest(fmt=fmt):
                result = self.export(fmt)
                self.assertEqual(result.parent, self.folder)
                self.assertEqual(result.suffix, "."+fmt)
                data = result.read_bytes()
                if fmt == "md":
                    value = data.decode()
                    self.assertIn("# 标题", value)
                    self.assertIn("正文 **加粗**", value)
                    self.assertIn("https://www.example.org/note", value)
                    self.assertIn("- 第一行", value)
                    self.assertNotRegex(value, "导航栏|页脚|隐藏|BAD|发送")
                if fmt == "png":
                    width,height = struct.unpack(">II", data[16:24])
                    self.assertEqual(width, 1280)
                    self.assertGreater(height, 1300)
                if fmt == "pdf":
                    self.assertTrue(data.startswith(b"%PDF-"))
                    self.assertIn(b"%%EOF", data[-256:])
                if fmt == "mhtml":
                    archive = BytesParser(policy=policy.default).parsebytes(data)
                    types = [p.get_content_type() for p in archive.walk()]
                    self.assertIn("text/html", types)
                    self.assertIn("image/svg+xml", types)
                self.assertEqual({r.url.path for r in self.requests}, {"/article","/news.css","/image.svg"})
                for request in self.requests:
                    self.assertNotIn("authorization", request.headers)
                    self.assertNotIn("cookie", request.headers)
                    self.assertEqual(request.method, "GET")
                    self.assertEqual(request.headers["host"], "www.example.org")
                    self.assertEqual(request.url.host, "93.184.216.34")
                    self.assertEqual(request.extensions["sni_hostname"], "www.example.org")

    def test_login_prompt_refused(self):
        self.pages["/article"] = (200, {"content-type":"text/html"},
                                  b"<html><body>Account<input type=password></body></html>")
        with self.assertRaisesRegex(Problem, "登录"):
            self.export()
        self.assertFalse(list(self.folder.iterdir()))

    def test_refuse_oversized_screenshot(self):
        self.pages["/news.css"] = (200, {"content-type":"text/css"}, b"body{height:90000px}")
        with self.assertRaisesRegex(Problem, "像素"):
            self.export("png")
        self.assertFalse(list(self.folder.iterdir()))
