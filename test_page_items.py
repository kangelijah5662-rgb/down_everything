"""Offline fixtures for page_items. Run with python3 -B -m unittest test_page_items."""
import unittest
from page_items import collect, guess_kind


BASE = "https://host.test/view/index.html?from=mail"


class PageItems(unittest.TestCase):
    def test_extensions(self):
        for path, kind in (
            ("a.MP4?tag=name.pdf", "video"), ("a.m3u8", "video"), ("film.mpd", "video"),
            ("intro%2Em4a", "audio"), ("a.OpUs#1", "audio"), ("a.AVIF", "image"),
            ("a.pptx", "document"), ("a.xls", "document"), ("a.docx", "document"),
            ("file.tar.gz", "other"), ("a.md", "document"), ("foo.css", ""),
            ("view?filename=handout.PDF", "document"), ("https://images.test/read?target=a.mp3", ""),
            ("https://files.test/get?response-content-disposition=attachment%3B+filename%3D%22a.zip%22", "other"),
            ("https://[bad", ""), ("pdf", ""), ("whatever.jpg/next", ""),
        ):
            with self.subTest(path=path):
                self.assertEqual(guess_kind(path), kind)

    def test_base_and_signed(self):
        data = collect("""
          <a href="notes.pdf#page=1">课程 <b>A</b></a>
          <base href="../assets/"><base href="https://wrong.test/">
          <a href="notes.pdf#page=5" download="../课堂.pdf"></a>
          <audio src="//cdn.test/foo.mp3?a=%2F&amp;b=3+4"></audio>
          <img alt="写真" src="一 张.png">
        """, BASE)
        self.assertEqual(data, [
            dict(url="https://host.test/assets/notes.pdf", kind="document", label="课程 A", name="课堂.pdf"),
            dict(url="https://cdn.test/foo.mp3?a=%2F&b=3+4", kind="audio", label="", name=""),
            dict(url="https://host.test/assets/%E4%B8%80%20%E5%BC%A0.png", kind="image", label="写真", name=""),
        ])

    def test_download_links(self):
        data = collect("""
            <a href="/get?id=42" download="资料.docx">资料</a>
            <a href="/export?f=5" download>链接</a><a href="/report" type="application/pdf">报告</a>
            <object data="./embedded.pdf"></object>
            <iframe src="viewer.html"></iframe><iframe src="table.xlsx"></iframe>
            <a href="./endpoint">立即下载</a>
            <link rel="alternate" type="application/pdf" href="print">
        """, BASE)
        self.assertEqual([e["kind"] for e in data], ["document", "", "document", "document", "document", "", "document"])
        self.assertEqual(data[0]["name"], "资料.docx")

    def test_sources(self):
        data = collect("""
            <video poster="poster.jpg"><source src="stream"><source src="movie.m3u8">
              <track src="sub.vtt"></video>
            <audio><source data-src="clip"></audio><source type="audio/flac" src="track">
            <picture>
              <source srcset="small.jpg 500w, big.jpg 1200w">
              <img src="small.jpg" data-srcset="hd.jpg 2x, data:image/gif;base64,AAA 1x" data-original="raw">
            </picture>
            <img src="img/a,b/c.jpg" data-lazy-src="sleep">
            <section style="background-image:url('bg.png')"></section>
        """, BASE)
        self.assertEqual([e["url"].split("/")[-1] for e in data], [
            "poster.jpg", "stream", "movie.m3u8", "sub.vtt", "clip", "track", "small.jpg", "big.jpg",
            "raw", "hd.jpg", "c.jpg", "sleep", "bg.png",
        ])
        self.assertEqual([e["kind"] for e in data[:6]], ["image", "video", "video", "document", "audio", "audio"])
        self.assertTrue(all(e["kind"] == "image" for e in data[6:]))

    def test_metadata(self):
        data = collect("""
          <meta property="og:video:secure_url" content="//cdn.test/media">
          <meta property="og:video:width" content="1080">
          <meta name="twitter:image" content="photo">
          <script type="application/ld+json">not JSON</script>
          <script type="application/ld+json">{"@graph":[
            {"@type":"VideoObject","contentUrl":"//cdn.test/media","name":"标题",
             "thumbnailUrl":["photo","thumb"],"url":"story"},
            {"@type":"AudioObject","contentUrl":"speech"},
            {"@type":"ImageObject","url":"picture"},
            {"@type":"DigitalDocument","contentUrl":"book.pdf"}
          ]}</script>
        """, BASE)
        self.assertEqual([e["kind"] for e in data], ["video", "image", "image", "audio", "image", "document"])
        self.assertEqual(data[0]["label"], "标题")

    def test_ignore(self):
        self.assertEqual(collect("""
          <a href="/about">about</a><a href="/">主页</a><a href="#">下载</a><a href="article.html">下载</a>
          <script src="doom.js">"<img src='test.png'>"</script>
          <img src="file:///tmp/secret.jpg"><source src="blob:abc">
          <img src="javascript:alert('x')"><img src="data:image/png;base64,abc">
          <img src="https://u:p@host.test/img.png"><img src="https://evil.test:abc/x.png">
          <img src="https://[bad"><a download href="http://foo bar/f"></a>
          <link href="favicon.ico" rel="icon"><img src="pixel.gif" width="1">
          <link rel="stylesheet" href="styles.css"><a href="alias.js"></a>
        """, BASE), [])


if __name__ == "__main__":
    unittest.main()
