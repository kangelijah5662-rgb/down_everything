"""Pure offline checks for feed_engine."""
import unittest

from feed_engine import MAX_BYTES, collect


URL = "https://example.org/feeds/show.xml"


def rss(content):
    return f"<rss><channel><item>{content}</item></channel></rss>".encode()


class FeedChecks(unittest.TestCase):
    def test_podcast(self):
        data = rss('<title><![CDATA[第 1 集 / 预告]]></title><enclosure type="audio/mpeg" '
                   'url="../track?id=12&amp;part=5" length="12032"/><enclosure url="../track?id=12&amp;part=5#cover"/>')
        self.assertEqual(collect(URL, data),
                         [dict(url="https://example.org/track?id=12&part=5", kind="audio",
                               name="第 1 集 _ 预告.mp3", label="第 1 集 / 预告", size=12032)])

    def test_atom(self):
        data = b"""<feed xmlns="http://www.w3.org/2005/Atom" xml:base="../">
        <entry xml:base="materials/"><title>Preview</title>
        <link href="index.html" rel="alternate"/>
        <link href="download" rel="enclosure" type="application/pdf"/>
        <link href="preview.mp4#t=5" rel="enclosure" length="-123"/></entry></feed>"""
        docs, video = collect(URL, bytearray(data))
        self.assertEqual(docs["url"], "https://example.org/materials/download")
        self.assertEqual(docs["name"], "Preview.pdf")
        self.assertEqual((video["kind"], video["name"], video["size"]), ("video","Preview.mp4",0))

    def test_mrss(self):
        data = rss('<media:group xmlns:media="http://search.yahoo.com/mrss/">'
                   '<media:content url="//cdn.example/cover.jpg" fileSize="8000"/>'
                   '<media:content url="episode.m4a" type="audio/mp4"/>'
                   '<media:content url="file.zip"/></media:group>')
        rows = collect(URL, data)
        self.assertEqual([r["kind"] for r in rows], ["image","audio","other"])
        self.assertEqual(rows[0]["size"], 8000)
        self.assertEqual(rows[1]["name"], "episode.m4a")

    def test_skip(self):
        bad = ["#intro", "data:text/plain,abc", "file:///etc/passwd", "javascript:alert(1)",
               "https://a:b@host/track", "https://host:99999/abc", "https://[bad"]
        self.assertFalse(collect(URL, rss("".join(f'<enclosure url="{u}"/>' for u in bad))))
        for data in [b'not XML', b'<xml><enclosure url="track.mp3"/></xml>', b'<rss>',
                     b'<?xml version="1.0" encoding="xx-invalid"?><rss/>',
                     rss('<enclosure type="text/html" url="login"/>')]:
            self.assertEqual(collect(URL,data), [])

    def test_dtd_and_limits(self):
        attack = b'<!DOCTYPE rss [<!ENTITY foo "large">]>' + rss('<title>&foo;</title><enclosure url="t.mp3"/>')
        for data in (attack, attack.decode().encode("utf-16"),
                     rss("<g>"*65+"</g>"*65+'<enclosure url="t.mp3"/>'),
                     rss('<enclosure url="t.mp3"/>') + b" "*MAX_BYTES):
            self.assertEqual(collect(URL, data), [])
        entries = rss("".join(f'<enclosure url="{n}.mp3"/>' for n in range(80)))
        rows = collect(URL, entries)
        self.assertEqual(len(rows), 60)
        self.assertEqual(rows[-1]["name"], "59.mp3")


if __name__ == "__main__":
    unittest.main()
