"""Offline contract tests for Douyin single video and photo shares."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

import douyin_public as d

ID = "7791234567890123456"
URL = "https://www.douyin.com/video/" + ID
NOTE = "https://www.douyin.com/note/" + ID
SHORT = "https://v.douyin.com/AbC-xy_zz/"
VIDEO = "https://aweme.snssdk.com/aweme/v1/playwm/?video_id=test"
PICTURE = "https://p.example.douyinpic.com/img.webp?value=demo"
MP4 = b"\x00\x00\x00\x18ftypisom" + b"\0"*800


def html(item):
    data = dict(loaderData={"layout":None, "video":dict(videoInfoRes=dict(item_list=[item]))})
    return "<script>window._ROUTER_DATA = "+json.dumps(data)+";</script>"


class DouyinTests(unittest.TestCase):
    def setUp(self):
        self.stage = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.video = dict(aweme_id=ID, desc="../示例#话题", video=dict(play_addr=dict(url_list=[VIDEO])))
        d._page.cache_clear()
        self.addCleanup(d._page.cache_clear)

    def mock(self, reply):
        client = httpx.Client
        self.enterContext(patch.object(d.web, "_public", return_value=True))
        self.enterContext(patch.object(d.httpx, "Client",
                                 side_effect=lambda **kwargs:client(transport=httpx.MockTransport(reply),**kwargs)))

    def test_accept_only_one_official_post(self):
        for u in [URL, SHORT, NOTE, "https://www.iesdouyin.com/share/video/"+ID+"/",
                  "https://www.douyin.com/?modal_id="+ID]:
            self.assertTrue(d.match(u),u)
        for bad in ["https://example.org/?v="+URL, "https://www.douyin.com.evil.local/video/"+ID,
                    "https://x@www.douyin.com/video/"+ID, URL+"/x","http://v.douyin.com/abc123",
                    "https://www.douyin.com/user/userid", "https://www.douyin.com/?modal_id="+ID+"&modal_id="+ID,
                    "https://v.douyin.com:443/abc123",None]:
            self.assertFalse(d.match(bad),bad)

    def test_short_link_and_preserved_media_url(self):
        visited=[]
        def reply(req):
            visited.append(str(req.url))
            if req.url.host=="v.douyin.com":
                return httpx.Response(302,headers={"location":URL})
            if req.url.host=="www.iesdouyin.com":
                return httpx.Response(200,headers={"content-type":"text/html"},text=html(self.video))
            if req.url.host=="aweme.snssdk.com":
                self.assertEqual(str(req.url),VIDEO)
                return httpx.Response(302,headers={"location":"https://v1.douyinvod.com/video1"})
            return httpx.Response(200,content=MP4,headers={"content-type":"video/mp4"})
        self.mock(reply)
        self.assertEqual(d.rows(SHORT),[])
        file=d.fetch(SHORT,self.stage,lambda _:None)
        self.assertEqual(file.parent,self.stage)
        self.assertEqual(file.read_bytes(),MP4)
        self.assertEqual(len(visited),4)

    def test_reject_short_link_leaving_site(self):
        visited=[]
        def reply(req):
            visited.append(req.url.host)
            return httpx.Response(302,headers={"location":"https://localhost/p"})
        self.mock(reply)
        with self.assertRaises(d.Problem):
            d.rows(SHORT)
        self.assertEqual(visited,["v.douyin.com"])

    def test_only_requested_post(self):
        for data in [html(dict(self.video,aweme_id="123")), html(dict(self.video,is_private=True)),
                     html(dict(self.video,video_control={"allow_download":False})),
                     html(dict(self.video,allow_download=0)),html(dict(self.video,status={"is_delete":True})),
                     "<html>need verification</html>","window._ROUTER_DATA = broken"]:
            with self.assertRaises(d.Problem):
                d._decode(data,ID)

    def test_note_prefers_platform_download_and_skips_untrusted(self):
        note = dict(aweme_id=ID,images=[dict(width=600,height=500,download_url_list=[PICTURE],
                                          url_list=["https://p.douyinpic.com/display.jpg"]),
                                      dict(url_list=["https://evil.local/photo.webp"])])
        with patch.object(d,"_page",return_value=note):
            rows=d.rows(NOTE)
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]["url"],PICTURE)
            self.assertEqual(rows[0]["width"],600)
            self.assertEqual(rows[0]["kind"],"image")
            self.assertTrue(rows[0]["name"].endswith("01.webp"))
            with self.assertRaises(d.Problem):
                d.fetch(NOTE,self.stage,lambda _:None)

    def test_reject_untrusted_media_redirect_before_io(self):
        visited=[]
        def reply(req):
            visited.append(req.url.host)
            return httpx.Response(302,headers={"location":"https://localhost/bad"})
        self.mock(reply)
        with patch.object(d,"_page",return_value=self.video),self.assertRaises(d.Problem):
            d.fetch(URL,self.stage,lambda _:None)
        self.assertEqual(visited,["aweme.snssdk.com"])
        self.assertFalse(list(self.stage.iterdir()))

    def test_invalid_body(self):
        self.mock(lambda req:httpx.Response(200,content=b"x"*64,headers={"content-type":"video/mp4"}))
        with patch.object(d,"_page",return_value=self.video),self.assertRaises(d.Problem):
            d.fetch(URL,self.stage,lambda _:None)
