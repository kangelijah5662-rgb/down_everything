"""Offline gallery adapter tests using the same Python as the application."""
import unittest
from unittest.mock import Mock

import gallery_engine as gallery


WIKI = "https://commons.wikimedia.org/wiki/File:Example.jpg"
IMGUR = "https://imgur.com/a/title-X12YZab"


class GalleryTests(unittest.TestCase):
    def test_detail_pages(self):
        for page in (
            WIKI, IMGUR, "https://imgur.com/gallery/X12YZ", "https://imgur.com/X12YZab",
            "https://www.reddit.com/gallery/abcd12", "https://reddit.com/r/pics/comments/abcde/name/",
            "https://www.flickr.com/photos/12345@N02/albums/72157698765432109/",
            "https://www.flickr.com/photos/nasacommons/1234567890",
            "https://pixiv.net/en/artworks/45678901", "https://www.artstation.com/artwork/AA12",
            "https://www.behance.net/gallery/12345/Portraits", "https://unsplash.com/photos/view-abcde1234",
            "https://www.pexels.com/photo/lake-123/", "https://500px.com/photo/12345/view",
            "https://www.pinterest.com/pin/12345/", "https://www.instagram.com/p/abcd/",
            "https://weibo.com/12345/aBcDe1", "https://x.com/user/status/1234567890/photo/1",
        ):
            with self.subTest(page=page):
                self.assertTrue(gallery.supports(page))

    def test_no_profiles_or_unsafe_sources(self):
        execute = Mock()
        for page in (
            "https://commons.wikimedia.org/wiki/Category:Cats", "https://www.pixiv.net/users/123",
            "https://www.reddit.com/r/nature/", "https://www.flickr.com/photos/nasa/",
            "https://x.com/person", "https://www.instagram.com/person/", "https://imgur.com/gallery",
            "https://imgur.com/user/abc", "https://imgur.com/a/12345/other", "https://imgur.com/search",
            "https://imgur.com.invalid/a/abcde", "https://a@imgur.com/a/abcde",
            "https://imgur.com:8080/a/abcde", "https://www.flickr.com/photos/../123",
            "https://[bad", "https://imgur.com/a/abcde\n--exec", WIKI + "%0A", "--exec", None,
        ):
            with self.subTest(page=page):
                self.assertFalse(gallery.supports(page))
                self.assertEqual(gallery.discover(page, execute), [])
        execute.assert_not_called()

    def test_config_and_current_revision(self):
        run = Mock(return_value=(0, "https://upload.wikimedia.org/a/Example.jpg\n"
                                    "https://upload.wikimedia.org/archive/other.jpg\n", ""))
        rows = gallery.discover(WIKI + "?private=123#image", run)
        self.assertEqual([(x["name"], x["kind"]) for x in rows], [("Example.jpg", "image")])
        args = run.call_args.args[0]
        self.assertEqual(args[-2:], ["--", WIKI])
        self.assertEqual(args[args.index("--cache-file") + 1], ":memory:")
        self.assertEqual(args[args.index("--range") + 1], "1-1")
        for opt in ("--config-ignore", "--get-urls", "--no-download", "--no-input"):
            self.assertIn(opt, args)
        self.assertNotIn("--resolve-urls", args)
        self.assertGreater(run.call_args.kwargs["timeout"], 0)

    def test_cdn_filtering_dedup_limit(self):
        lines = ["https://localhost/p.jpg", "http://i.imgur.com/b.jpg",
                 "https://i.imgur.com.invalid/p.jpg", "https://i.imgur.com@localhost/p.jpg",
                 "https://i.imgur.com/a.mp4", "https://i.imgur.com/foo.gif#one",
                 "https://i.imgur.com/foo.gif#two", "https://imgur.com/gallery/abcde",
                 "file:///private/secret.jpg", "| https://i.imgur.com/fallback.jpg",
                 "https://i.imgur.com/flower.png?color=%23aaf"]
        lines.extend(f"https://i.imgur.com/{i}.jpg" for i in range(100))
        run = Mock(return_value=(0, "\n".join(lines), ""))
        rows = gallery.discover(IMGUR, run)
        self.assertEqual(len(rows), gallery.MAX_IMAGES)
        self.assertEqual(rows[0]["url"], "https://i.imgur.com/foo.gif")
        self.assertEqual(rows[1]["url"], "https://i.imgur.com/flower.png?color=%23aaf")
        self.assertEqual(rows[1]["name"], "flower.png")
        self.assertEqual(rows[2]["name"], "0.jpg")

    def test_query_image(self):
        run = Mock(return_value=(0, "https://pbs.twimg.com/media/foo?format=png&name=orig", ""))
        rows = gallery.discover("https://x.com/example/status/123456", run)
        self.assertEqual(rows[0]["name"], "foo.png")

    def test_safe_failure(self):
        for reason in (FileNotFoundError(), gallery.Problem("timeout"), TimeoutError()):
            self.assertEqual(gallery.discover(WIKI, Mock(side_effect=reason)), [])
        self.assertEqual(gallery.discover(WIKI, Mock(return_value=(1, "", "failed"))), [])


if __name__ == "__main__":
    unittest.main()
