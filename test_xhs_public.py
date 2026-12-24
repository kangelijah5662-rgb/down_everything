import unittest
from unittest.mock import patch

import xhs_public as x
from resources import Problem

NOTE="0abcde0000000000a5678abc"
URL="https://www.xiaohongshu.com/explore/"+NOTE
CDN="https://sns-webpic-qc.xhscdn.com/example/"
MP4="https://sns-video-v4.xhscdn.com/stream/public.mp4"
VIDEO=dict(id=NOTE, type="video", drm=0, unshare=False, url=MP4+"?share=1",
           player="https://sns-bak-v6.xhscdn.com/stream/public.mp4?player=1",
           streams=[dict(url=MP4.replace("https:", "http:")+"?master=1",size=321789,format="mp4")])


class XhsTests(unittest.TestCase):
    def test_one_note_only(self):
        for url in [URL,URL+"?xsec_token=public#fragment","https://xiaohongshu.com/discovery/item/"+NOTE,
                    "http://xhslink.com/o/AbCdEfGhIj","https://xhslink.com/abcdef"]:
            self.assertTrue(x.match(url),url)
        self.assertEqual(x._page(URL+"?xsec_token=public#f"),(URL+"?xsec_token=public",NOTE))
        self.assertEqual(x._page("http://xhslink.com/o/abc123"),("https://xhslink.com/o/abc123",""))

    def test_reject_untrusted_or_profile(self):
        for url in ["file://www.xiaohongshu.com/explore/"+NOTE,URL+"/more",URL+"a",None,
                    "https://www.xiaohongshu.com/user/profile/"+NOTE,"https://xhslink.com/m/AbCdEfGhIj",
                    "https://www.xiaohongshu.com:8080/explore/"+NOTE,"https://xhslink.com.example/o/abcdef",
                    "https://other@xhslink.com/o/abcdef","https://www.xiaohongshu.com.example/explore/"+NOTE]:
            self.assertFalse(x.match(url),url)

    def test_image_slides_in_page_order_skip_carousel_duplicates(self):
        slides=[["2",CDN+"c"],["0",CDN+"a"],["1",CDN+"b"],["2",CDN+"d"],["0",CDN+"a"]]
        with patch.object(x,"_read",return_value=(NOTE,"Title",slides)):
            rows=x.rows(URL)
        self.assertEqual([r["url"] for r in rows],[CDN+"a",CDN+"b",CDN+"d"])
        self.assertTrue(all(r["kind"]=="image" and r["route"]=="file" for r in rows))

    def test_never_treat_a_logo_or_untrusted_url_as_an_image(self):
        for invalid in ["http://sns-webpic-qc.xhscdn.com/a","https://sns-webpic-qc.xhscdn.com.evil.com/a",
                        "https://sns-webpic-qc.xhscdn.com@127.0.0.1/test","https://fe-static.xhscdn.com/logo",
                        "https://sns-avatar.xhscdn.com/abc","https://cdn.example.org/test",None,"data:image/jpeg,a"]:
            with self.assertRaises(Problem):
                x._images(NOTE,"Title",[["0",invalid]])

    def test_bounds(self):
        self.assertEqual(len(x._images(NOTE,"Title",[[str(n),CDN+str(n)] for n in range(100)])),40)
        with self.assertRaises(Problem):
            x._images(NOTE,"Title",[["-1",CDN+"a"],["-2",CDN+"b"]])

    def test_single_video_uses_unmodified_share_url(self):
        with patch.object(x,"_read",return_value=(NOTE,"Title",VIDEO)):
            item,=x.rows(URL)
        self.assertEqual(item["url"],VIDEO["url"])
        self.assertEqual((item["kind"],item["route"],item["size"]),("video","file",321789))
        self.assertEqual(item["name"],f"Title [{NOTE}].mp4")

    def test_unverified_videos_never_download_covers(self):
        for change in (dict(id="other"),dict(type="normal"),dict(drm=1),dict(drm=None),
                       dict(unshare=True),dict(unshare=None),dict(player="blob:local"),dict(url=CDN+"cover"),
                       dict(url=MP4.replace("https:", "http:")),
                       dict(url=MP4+"-other"),dict(player=MP4+"-other"),dict(streams=[]),
                       dict(streams=[dict(url=MP4+"-other",size=99,format="mp4")]),
                       dict(streams=[dict(url=MP4,size=99,format="hls")]),
                       dict(streams=[dict(url=MP4,size=0,format="mp4")])):
            with self.subTest(change=change), patch.object(x,"_read",return_value=(NOTE,"Title",VIDEO|change)):
                with self.assertRaises(Problem):
                    x.rows(URL)
